#!/usr/bin/env bash
# HTCondor worker for V3: Cross-Frame POOL-to-Ntuple Matrix + Mixed Input List (Blocker 1).
# For one dataset (100047 250 evts, 100048 250 evts, or 110051 100 evts for POCA):
#   1) Produces 3 full 4-CKF xAODs: master_dbe925de, cand_unrot_tuned, cand_rot_tuned.
#   2) Verifies POOL TrackCollection physical coordinates + 5x5 covariance persistence in BOTH
#      candidate reader frames (unrot & rot).
#   3) Runs Candidate `faser_ntuple_maker.py` across ALL 3 producers x 2 reader frames x 4 modes
#      (3st_fwd, 3st_bwd, 4st_fwd, 4st_bwd).
#   4) Combines ALL 3 xAODs (legacy master + cand_unrot + cand_rot) into ONE mixed input list
#      and runs `faser_ntuple_maker.py` in BOTH reader frames across all 4 modes.
#   5) Runs `extract_v3.py` to write compact `summary.json` to EOS and deletes ALL scratch ROOTs!

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_validation/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_v3_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/work" "$WORK_ROOT/rdo" "$WORK_ROOT/mixed_in"
CURRENT_STEP="init"
CURRENT_LOG=""
OUT_DIR=""

on_err() {
    local rc=$?
    local line_no=$1
    echo "[worker_v3] ERROR at line ${line_no} (step=${CURRENT_STEP}, rc=${rc})" >&2
    if [[ -n "$CURRENT_LOG" && -f "$CURRENT_LOG" ]]; then
        echo "--- tail -n 80 ${CURRENT_LOG} ---" >&2
        tail -n 80 "$CURRENT_LOG" >&2 || true
        if [[ -n "$OUT_DIR" && -d "$OUT_DIR" ]]; then
            cp -f "$CURRENT_LOG" "${OUT_DIR}/failed_${CURRENT_STEP}.log" 2>/dev/null || true
        fi
    fi
    return "$rc"
}
cleanup() {
    local rc=$?
    cd / 2>/dev/null || true
    rm -rf "$WORK_ROOT"
    return "$rc"
}
trap 'on_err $LINENO' ERR
trap cleanup EXIT

TASK_ENV="${WORK_ROOT}/task_env.sh"
python3 - "$TASKS_JSON" "$TASK_INDEX" "$TASK_ENV" <<'PY'
import json, shlex, sys
t = json.loads(open(sys.argv[1]).read())[int(sys.argv[2])]
lines = []
for key, envk in (
    ("task_id", "TASK_ID"),
    ("dataset_id", "DATASET_ID"),
    ("input_file", "INPUT_FILE"),
    ("skip", "SKIP_EVENTS"),
    ("nevents", "NEVENTS"),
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

if [[ -s "${OUT_DIR}/summary.json" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/summary.json"; then
        echo "[worker_v3] ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_v3] Start ${TASK_ID} ds=${DATASET_ID} skip=${SKIP_EVENTS} n=${NEVENTS} host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 8)"
WDIR="${WORK_ROOT}/work"

# 1) Produce 3 aligned 4-CKF xAODs in isolated subdirectories
declare -A PROD_XAOD=()
for prod in master_dbe925de cand_unrot_tuned cand_rot_tuned; do
    pdir="${WDIR}/reco_${prod}"
    mkdir -p "$pdir"
    local_setup="$CAND_SETUP_SH"
    local_reco_args=()
    if [[ "$prod" == "master_dbe925de" ]]; then
        local_setup="$MASTER_SETUP_SH"
    elif [[ "$prod" == "cand_unrot_tuned" ]]; then
        local_reco_args=(--no-geometryRotation --trackingPreset tuned)
    elif [[ "$prod" == "cand_rot_tuned" ]]; then
        local_reco_args=(--geometryRotation --trackingPreset tuned)
    fi

    CURRENT_STEP="reco_${prod}"
    CURRENT_LOG="${WDIR}/reco_${prod}.log"
    echo "[worker_v3] Producing xAOD: ${prod}"
    run_in_calypso_env "$local_setup" "$pdir" \
        faser_reco.py \
        "$RDO_USE" \
        --isMC \
        --geom TI12MC04 \
        --skip "$SKIP_EVENTS" \
        --nevents "$NEVENTS" \
        "${local_reco_args[@]}" \
        > "$CURRENT_LOG" 2>&1

    shopt -s nullglob
    matches=("${pdir}"/*-xAOD.root)
    shopt -u nullglob
    if [[ "${#matches[@]}" -ne 1 || ! -s "${matches[0]}" ]]; then
        echo "[worker_v3] ERROR: reco ${prod} did not produce 1 non-empty xAOD" >&2
        exit 18
    fi
    PROD_XAOD[$prod]="${matches[0]}"
done

rm -rf "${WORK_ROOT}/rdo"

# 2) POOL 5x5 covariance persistence & cross-reader readback check (Candidate env)
echo "[worker_v3] Step 2/5: POOL 5x5 covariance & physical-frame readback check"
for prod in master_dbe925de cand_unrot_tuned cand_rot_tuned; do
    for rframe in unrot rot; do
        cdir="${WDIR}/cov_${prod}_${rframe}"
        mkdir -p "$cdir"
        CURRENT_STEP="cov_${prod}_${rframe}"
        CURRENT_LOG="${WDIR}/cov_${prod}_${rframe}.log"
        cov_args=(--xaod "${PROD_XAOD[$prod]}" --producer "$prod" --nevents "$NEVENTS" --out-json "${WDIR}/pool_cov_${prod}_reader_${rframe}.json")
        [[ "$rframe" == "rot" ]] && cov_args+=(--reader-rot)
        run_in_calypso_env "$CAND_SETUP_SH" "$cdir" \
            python3 "${SCRIPT_DIR}/check_xaod_cov_v3.py" "${cov_args[@]}" \
            > "$CURRENT_LOG" 2>&1
    done
done

# 3) Single-file 3 producers x 2 reader frames x 4 modes (Candidate faser_ntuple_maker.py)
echo "[worker_v3] Step 3/5: Single-file 3x2x4 cross-frame ntuple matrix"
for prod in master_dbe925de cand_unrot_tuned cand_rot_tuned; do
    for rframe in unrot rot; do
        rflag="--no-geometryRotation"
        [[ "$rframe" == "rot" ]] && rflag="--geometryRotation"
        for mspec in "3st_fwd:forward:" "3st_bwd:backward:" "4st_fwd:forward:--useIFT" "4st_bwd:backward:--useIFT"; do
            IFS=':' read -r mtag dir_tag ift_flag <<< "$mspec"
            ndir="${WDIR}/nt_${prod}_${rframe}_${mtag}"
            mkdir -p "$ndir"
            CURRENT_STEP="nt_${prod}_${rframe}_${mtag}"
            CURRENT_LOG="${WDIR}/nt_${prod}_${rframe}_${mtag}.log"
            nt_cmd=(
                faser_ntuple_maker.py
                "${PROD_XAOD[$prod]}"
                --isMC
                --geom TI12MC04
                --CKFTrackType "$dir_tag"
                "$rflag"
                --outfile "${WDIR}/phys_${prod}_${rframe}_${mtag}.root"
            )
            [[ -n "$ift_flag" ]] && nt_cmd+=("$ift_flag")
            run_in_calypso_env "$CAND_SETUP_SH" "$ndir" \
                "${nt_cmd[@]}" \
                > "$CURRENT_LOG" 2>&1
        done
    done
done

# 4) Mixed Input List: combine legacy master + cand_unrot + cand_rot in ONE ntuple job!
# faser_ntuple_maker.py directory mode searches `FaserMC-*-{seg:05d}-*xAOD.root` for seg=0..2.
echo "[worker_v3] Step 4/5: Mixed input list (master + cand_unrot + cand_rot in ONE ntuple job)"
MIXED_DIR="${WORK_ROOT}/mixed_in"
ln -sf "${PROD_XAOD[master_dbe925de]}"  "${MIXED_DIR}/FaserMC-MIXED-${DATASET_ID}-00000-xAOD.root"
ln -sf "${PROD_XAOD[cand_unrot_tuned]}" "${MIXED_DIR}/FaserMC-MIXED-${DATASET_ID}-00001-xAOD.root"
ln -sf "${PROD_XAOD[cand_rot_tuned]}"   "${MIXED_DIR}/FaserMC-MIXED-${DATASET_ID}-00002-xAOD.root"

for rframe in unrot rot; do
    rflag="--no-geometryRotation"
    [[ "$rframe" == "rot" ]] && rflag="--geometryRotation"
    for mspec in "3st_fwd:forward:" "3st_bwd:backward:" "4st_fwd:forward:--useIFT" "4st_bwd:backward:--useIFT"; do
        IFS=':' read -r mtag dir_tag ift_flag <<< "$mspec"
        ndir="${WDIR}/nt_mixed_${rframe}_${mtag}"
        mkdir -p "$ndir"
        CURRENT_STEP="nt_mixed_${rframe}_${mtag}"
        CURRENT_LOG="${WDIR}/nt_mixed_${rframe}_${mtag}.log"
        nt_cmd=(
            faser_ntuple_maker.py
            "$MIXED_DIR"
            --isMC
            --geom TI12MC04
            --files 3
            --slice 0
            --CKFTrackType "$dir_tag"
            "$rflag"
            --outfile "${WDIR}/phys_mixed_${rframe}_${mtag}.root"
        )
        [[ -n "$ift_flag" ]] && nt_cmd+=("$ift_flag")
        run_in_calypso_env "$CAND_SETUP_SH" "$ndir" \
            "${nt_cmd[@]}" \
            > "$CURRENT_LOG" 2>&1
    done
done

# Delete all 3 xAODs immediately before LCG extraction
for prod in master_dbe925de cand_unrot_tuned cand_rot_tuned; do
    rm -f "${PROD_XAOD[$prod]}"
done

# 5) Run LCG_107 cross-frame verification and write compact JSON summary to EOS
echo "[worker_v3] Step 5/5: LCG_107 cross-frame matrix & mixed-input verification"
CURRENT_STEP="extract_v3"
CURRENT_LOG="${WDIR}/extract_v3.log"
run_in_lcg107 "$WDIR" \
    python3 "${SCRIPT_DIR}/extract_v3.py" \
    --task-id "$TASK_ID" \
    --dataset-id "$DATASET_ID" \
    --nevents "$NEVENTS" \
    --work-dir "$WDIR" \
    --out-dir "$OUT_DIR" \
    > "$CURRENT_LOG" 2>&1
cat "$CURRENT_LOG"

echo "[$(date -u +%FT%TZ)] [worker_v3] Done ${TASK_ID}"
