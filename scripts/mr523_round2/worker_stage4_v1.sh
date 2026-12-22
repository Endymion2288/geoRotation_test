#!/usr/bin/env bash
# HTCondor worker for Stage 4 V1 (3-station, 250 events/shard x ALL 5 arms on ONE worker).
# Stages RDO ONCE into $_CONDOR_SCRATCH_DIR, loops all 5 event-matched arms sequentially:
#   master, cand_unrot_legacy (EXACT default CLI, ZERO overrides), cand_rot_legacy,
#   cand_unrot_tuned, cand_rot_tuned
# Deletes scratch xAOD and PHYS ROOT files immediately after each arm's compact NPZ extraction!

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_round2/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_r2_v1_${TASK_INDEX}_$$"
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
lines.append("ARMS=(" + " ".join(shlex.quote(a) for a in t["arms"]) + ")")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

# Quick check if all 5 arms are already complete before staging 5 GB RDO
ALL_DONE=1
for arm in "${ARMS[@]}"; do
    out_dir="${STAGE_ROOT}/${arm}/${SHARD_TAG}"
    if [[ ! -s "${out_dir}/summary.json" || ! -s "${out_dir}/shard_v1.npz" ]]; then
        ALL_DONE=0
        break
    fi
    if ! python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${out_dir}/summary.json"; then
        ALL_DONE=0
        break
    fi
done
if [[ "$ALL_DONE" -eq 1 ]]; then
    echo "[worker_stage4_v1] ${TASK_ID} all 5 arms already complete; skipping."
    exit 0
fi

echo "[$(date -u +%FT%TZ)] [worker_stage4_v1] Start ${TASK_ID} ds=${DATASET_ID} skip=${SKIP_EVENTS} n=${NEVENTS} host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 8)"
echo "[worker_stage4_v1] Staged RDO once: ${RDO_USE}"

for arm in "${ARMS[@]}"; do
    OUT_DIR="${STAGE_ROOT}/${arm}/${SHARD_TAG}"
    mkdir -p "$OUT_DIR"

    if [[ -s "${OUT_DIR}/summary.json" && -s "${OUT_DIR}/shard_v1.npz" ]]; then
        if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/summary.json"; then
            echo "[worker_stage4_v1] ${TASK_ID} arm=${arm} already complete; skipping."
            continue
        fi
    fi

    ARM_SETUP="$CAND_SETUP_SH"
    RECO_EXTRA=()
    NTUP_EXTRA=()
    case "$arm" in
        master)
            ARM_SETUP="$MASTER_SETUP_SH"
            ;;
        cand_unrot_legacy)
            # EXACT default CLI with ZERO overrides!
            ;;
        cand_rot_legacy)
            RECO_EXTRA=(--geometryRotation)
            NTUP_EXTRA=(--geometryRotation)
            ;;
        cand_unrot_tuned)
            RECO_EXTRA=(--trackingPreset tuned)
            ;;
        cand_rot_tuned)
            RECO_EXTRA=(--geometryRotation --trackingPreset tuned)
            NTUP_EXTRA=(--geometryRotation)
            ;;
        *)
            echo "[worker_stage4_v1] ERROR: Unknown arm ${arm}" >&2
            exit 22
            ;;
    esac

    RUN_DIR="${WORK_ROOT}/run_${arm}"
    mkdir -p "$RUN_DIR"
    echo "[$(date -u +%FT%TZ)] [worker_stage4_v1] Running arm=${arm} extra=(${RECO_EXTRA[*]:-NONE})"

    set +e
    run_in_calypso_env "$ARM_SETUP" "$RUN_DIR" \
        /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
        faser_reco.py \
        "$RDO_USE" \
        --isMC \
        --geom TI12MC04 \
        --noIFT \
        --skip "$SKIP_EVENTS" \
        --nevents "$NEVENTS" \
        "${RECO_EXTRA[@]}" \
        > "${RUN_DIR}/reco.log" 2>&1
    RECO_RC=$?
    set -e

    if [[ $RECO_RC -ne 0 ]]; then
        echo "[worker_stage4_v1] ERROR: faser_reco.py failed arm=${arm} rc=${RECO_RC}" >&2
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        tail -n 50 "${RUN_DIR}/reco.log" >&2 || true
        exit "$RECO_RC"
    fi

    shopt -s nullglob
    XAODS=("${RUN_DIR}"/*-xAOD.root)
    shopt -u nullglob
    if [[ "${#XAODS[@]}" -ne 1 || ! -s "${XAODS[0]}" ]]; then
        echo "[worker_stage4_v1] ERROR: Expected 1 non-empty *-xAOD.root for arm=${arm}, found ${#XAODS[@]}" >&2
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        exit 18
    fi
    XAOD_FILE="${XAODS[0]}"

    for dir_tag in backward forward; do
        short_tag="bwd"
        [[ "$dir_tag" == "forward" ]] && short_tag="fwd"
        rm -f "${RUN_DIR}"/PoolFileCatalog.xml*
        set +e
        run_in_calypso_env "$ARM_SETUP" "$RUN_DIR" \
            faser_ntuple_maker.py \
            "$XAOD_FILE" \
            --isMC \
            --geom TI12MC04 \
            --CKFTrackType "$dir_tag" \
            --outfile "${RUN_DIR}/phys_3st_${short_tag}.root" \
            "${NTUP_EXTRA[@]}" \
            > "${RUN_DIR}/ntup_3st_${short_tag}.log" 2>&1
        NRC=$?
        set -e
        if [[ $NRC -ne 0 || ! -s "${RUN_DIR}/phys_3st_${short_tag}.root" ]]; then
            echo "[worker_stage4_v1] ERROR: faser_ntuple_maker.py (${dir_tag}) failed arm=${arm} rc=${NRC}" >&2
            cp -f "${RUN_DIR}/ntup_3st_${short_tag}.log" "${OUT_DIR}/failed_ntup_${short_tag}.log" 2>/dev/null || true
            tail -n 40 "${RUN_DIR}/ntup_3st_${short_tag}.log" >&2 || true
            exit "${NRC:-19}"
        fi
    done

    # Delete large xAOD immediately before LCG extraction
    rm -f "$XAOD_FILE" "${RUN_DIR}"/PoolFileCatalog.xml*

    run_in_lcg107 "$RUN_DIR" \
        python3 "${SCRIPT_DIR}/extract_v1.py" \
        --task-id "${TASK_ID}_${arm}" \
        --arm "$arm" \
        --dataset-id "$DATASET_ID" \
        --skip "$SKIP_EVENTS" \
        --nevents "$NEVENTS" \
        --phys-bwd "${RUN_DIR}/phys_3st_bwd.root" \
        --phys-fwd "${RUN_DIR}/phys_3st_fwd.root" \
        --reco-log "${RUN_DIR}/reco.log" \
        --ntup-bwd-log "${RUN_DIR}/ntup_3st_bwd.log" \
        --ntup-fwd-log "${RUN_DIR}/ntup_3st_fwd.log" \
        --reco-time "${RUN_DIR}/reco.time" \
        --out-dir "$OUT_DIR"

    rm -rf "$RUN_DIR"
done

echo "[$(date -u +%FT%TZ)] [worker_stage4_v1] Done ${TASK_ID} (all 5 arms)"
