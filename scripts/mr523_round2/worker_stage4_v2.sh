#!/usr/bin/env bash
# HTCondor worker for Stage 4 V2 (4-station + 3-station, 250 events/shard x ALL 5 arms on ONE worker).
# Stages RDO ONCE into $_CONDOR_SCRATCH_DIR, loops all 5 event-matched arms sequentially:
#   master, cand_unrot_legacy (EXACT default CLI, ZERO overrides), cand_rot_legacy,
#   cand_unrot_tuned, cand_rot_tuned
# Runs full 4-CKF reco (FASERNU-04, OFLCOND-FASER-06, NO --noIFT), 4 ntuples (4st/3st x bwd/fwd),
# optional 30-evt unbiased residual probe on shard 0, extracts compact shard_v2.npz + summary.json,
# and deletes scratch xAOD/PHYS ROOTs immediately after each arm.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_round2/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_r2_v2_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/rdo"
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
    ("dataset_id", "DATASET_ID"),
    ("shard_tag", "SHARD_TAG"),
    ("input_file", "INPUT_FILE"),
    ("skip", "SKIP_EVENTS"),
    ("nevents", "NEVENTS"),
    ("master_setup_sh", "MASTER_SETUP_SH"),
    ("cand_setup_sh", "CAND_SETUP_SH"),
    ("stage_root", "STAGE_ROOT"),
):
    lines.append(f"{envk}={shlex.quote(str(t[key]))}")
lines.append(f"RUN_UNBIASED_PROBE={'1' if t.get('run_unbiased_probe', False) else '0'}")
lines.append("ARMS=(" + " ".join(shlex.quote(a) for a in t["arms"]) + ")")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

ALL_DONE=1
for arm in "${ARMS[@]}"; do
    out_dir="${STAGE_ROOT}/${arm}/${SHARD_TAG}"
    if [[ ! -s "${out_dir}/summary.json" || ! -s "${out_dir}/shard_v2.npz" ]]; then
        ALL_DONE=0
        break
    fi
    if ! python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${out_dir}/summary.json"; then
        ALL_DONE=0
        break
    fi
done
if [[ "$ALL_DONE" -eq 1 ]]; then
    echo "[worker_stage4_v2] ${TASK_ID} all 5 arms already complete; skipping."
    exit 0
fi

echo "[$(date -u +%FT%TZ)] [worker_stage4_v2] Start ${TASK_ID} ds=${DATASET_ID} skip=${SKIP_EVENTS} n=${NEVENTS} host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 8)"
echo "[worker_stage4_v2] Staged RDO once: ${RDO_USE}"

for arm in "${ARMS[@]}"; do
    OUT_DIR="${STAGE_ROOT}/${arm}/${SHARD_TAG}"
    mkdir -p "$OUT_DIR"

    if [[ -s "${OUT_DIR}/summary.json" && -s "${OUT_DIR}/shard_v2.npz" ]]; then
        if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/summary.json"; then
            echo "[worker_stage4_v2] ${TASK_ID} arm=${arm} already complete; skipping."
            continue
        fi
    fi

    ARM_SETUP="$CAND_SETUP_SH"
    ARM_ROT="0"
    ARM_PRESET="legacy"
    RECO_EXTRA=()
    NTUP_EXTRA=()
    case "$arm" in
        master)
            ARM_SETUP="$MASTER_SETUP_SH"
            ARM_PRESET="master"
            ;;
        cand_unrot_legacy)
            # EXACT default CLI with ZERO overrides!
            ARM_PRESET="legacy"
            ;;
        cand_rot_legacy)
            ARM_ROT="1"
            ARM_PRESET="legacy"
            RECO_EXTRA=(--geometryRotation)
            NTUP_EXTRA=(--geometryRotation)
            ;;
        cand_unrot_tuned)
            ARM_PRESET="tuned"
            RECO_EXTRA=(--trackingPreset tuned)
            ;;
        cand_rot_tuned)
            ARM_ROT="1"
            ARM_PRESET="tuned"
            RECO_EXTRA=(--geometryRotation --trackingPreset tuned)
            NTUP_EXTRA=(--geometryRotation)
            ;;
        *)
            echo "[worker_stage4_v2] ERROR: Unknown arm ${arm}" >&2
            exit 22
            ;;
    esac

    RUN_DIR="${WORK_ROOT}/run_${arm}"
    PROBE_DIR="${WORK_ROOT}/probe_${arm}"
    mkdir -p "$RUN_DIR" "$PROBE_DIR"
    echo "[$(date -u +%FT%TZ)] [worker_stage4_v2] Running arm=${arm} extra=(${RECO_EXTRA[*]:-NONE})"

    set +e
    run_in_calypso_env "$ARM_SETUP" "$RUN_DIR" \
        /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
        faser_reco.py \
        "$RDO_USE" \
        --isMC \
        --geom TI12MC04 \
        --skip "$SKIP_EVENTS" \
        --nevents "$NEVENTS" \
        "${RECO_EXTRA[@]}" \
        > "${RUN_DIR}/reco.log" 2>&1
    RECO_RC=$?
    set -e

    if [[ $RECO_RC -ne 0 ]]; then
        echo "[worker_stage4_v2] ERROR: faser_reco.py failed arm=${arm} rc=${RECO_RC}" >&2
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        tail -n 50 "${RUN_DIR}/reco.log" >&2 || true
        exit "$RECO_RC"
    fi

    shopt -s nullglob
    XAODS=("${RUN_DIR}"/*-xAOD.root)
    shopt -u nullglob
    if [[ "${#XAODS[@]}" -ne 1 || ! -s "${XAODS[0]}" ]]; then
        echo "[worker_stage4_v2] ERROR: Expected 1 non-empty *-xAOD.root for arm=${arm}, found ${#XAODS[@]}" >&2
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        exit 18
    fi
    XAOD_FILE="${XAODS[0]}"

    PROBE_JSON_ARG=()
    if [[ "$RUN_UNBIASED_PROBE" == "1" ]]; then
        PROBE_ARGS=(
            --mode run
            --arm "$arm"
            --dataset-id "$DATASET_ID"
            --input-file "$RDO_USE"
            --skip "$SKIP_EVENTS"
            --nevents 30
            --tracking-preset "$ARM_PRESET"
        )
        [[ "$ARM_ROT" == "1" ]] && PROBE_ARGS+=(--geometry-rotation)
        set +e
        run_in_calypso_env "$ARM_SETUP" "$PROBE_DIR" \
            python3 "${SCRIPT_DIR}/run_v2_unbiased_probe.py" "${PROBE_ARGS[@]}" \
            > "${PROBE_DIR}/probe.log" 2>&1
        PRC=$?
        set -e
        if [[ $PRC -eq 0 && -s "${PROBE_DIR}/v2probe_4st_track_states_ckf.root" && -s "${PROBE_DIR}/v2probe_3st_track_states_ckf.root" ]]; then
            run_in_lcg107 "$PROBE_DIR" \
                python3 "${SCRIPT_DIR}/run_v2_unbiased_probe.py" \
                --mode analyze \
                --arm "$arm" \
                --dataset-id "$DATASET_ID" \
                --nevents 30 \
                --states-4st "${PROBE_DIR}/v2probe_4st_track_states_ckf.root" \
                --states-3st "${PROBE_DIR}/v2probe_3st_track_states_ckf.root" \
                --out-json "${PROBE_DIR}/unbiased_probe.json"
            PROBE_JSON_ARG=(--unbiased-probe-json "${PROBE_DIR}/unbiased_probe.json")
        else
            echo "[worker_stage4_v2] WARNING: unbiased probe exited rc=${PRC} for arm=${arm}" >&2
            cp -f "${PROBE_DIR}/probe.log" "${OUT_DIR}/probe_warn.log" 2>/dev/null || true
        fi
        rm -f "${PROBE_DIR}"/*.root
    fi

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
        [[ -n "$ift_flag" ]] && local_ntup_cmd+=("$ift_flag")
        local_ntup_cmd+=("${NTUP_EXTRA[@]}")

        set +e
        run_in_calypso_env "$ARM_SETUP" "$RUN_DIR" \
            "${local_ntup_cmd[@]}" \
            > "${RUN_DIR}/ntup_${mtag}.log" 2>&1
        NRC=$?
        set -e
        if [[ $NRC -ne 0 || ! -s "${RUN_DIR}/phys_${mtag}.root" ]]; then
            echo "[worker_stage4_v2] ERROR: faser_ntuple_maker.py (${mtag}) failed arm=${arm} rc=${NRC}" >&2
            cp -f "${RUN_DIR}/ntup_${mtag}.log" "${OUT_DIR}/failed_ntup_${mtag}.log" 2>/dev/null || true
            tail -n 40 "${RUN_DIR}/ntup_${mtag}.log" >&2 || true
            exit "${NRC:-19}"
        fi
        NTUP_LOGS+=("${RUN_DIR}/ntup_${mtag}.log")
    done

    rm -f "$XAOD_FILE" "${RUN_DIR}"/PoolFileCatalog.xml*

    run_in_lcg107 "$RUN_DIR" \
        python3 "${SCRIPT_DIR}/extract_v2.py" \
        --task-id "${TASK_ID}_${arm}" \
        --arm "$arm" \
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

    rm -rf "$RUN_DIR" "$PROBE_DIR"
done

echo "[$(date -u +%FT%TZ)] [worker_stage4_v2] Done ${TASK_ID} (all 5 arms)"
