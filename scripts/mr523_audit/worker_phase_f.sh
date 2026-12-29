#!/usr/bin/env bash
# HTCondor worker for Phase F validation (1 job = 1 (arm, shard) pair).
# - Runs ALL Athena steps inside a SINGLE pristine Athena 24.0.41 subshell
#   (1 asetup per job instead of 4-5, cutting startup overhead by ~4x!).
# - Stages input to local worker scratch; deletes xAOD/PHYS immediately after
#   vectorized NPZ/JSON extraction so EOS keeps only compact outputs.
# - Records raw upstream regression RCs (args.config in faser_reco.py,
#   DoOverflowFilter in faser_ntuple_maker.py, B1 !529 missing flag) before
#   in-memory compat shims (NEVER modifies installed binaries).

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
source "/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_round2/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_phase_f_${TASK_INDEX}_$$"
mkdir -p "${WORK_ROOT}/input" "${WORK_ROOT}/run"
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
    ("group", "GROUP"),
    ("mode", "MODE"),
    ("dataset_id", "DATASET_ID"),
    ("shard_tag", "SHARD_TAG"),
    ("input_file", "INPUT_FILE"),
    ("skip", "SKIP_EVENTS"),
    ("nevents", "NEVENTS"),
    ("geom", "GEOM"),
    ("cond", "COND"),
    ("setup_sh", "ARM_SETUP"),
    ("out_dir", "OUT_DIR"),
    ("overlay_rot_arg", "OVERLAY_ROT_ARG"),
):
    lines.append(f"{envk}={shlex.quote(str(t.get(key, '')))}")
lines.append(f"IS_MC={1 if t.get('is_mc', True) else 0}")
lines.append(f"USE_IFT={1 if t.get('use_ift', False) else 0}")
lines.append(f"B1_COMPAT_NTUP={1 if t.get('b1_compat_ntup', False) else 0}")
lines.append("RECO_EXTRA=(" + " ".join(shlex.quote(x) for x in t.get("reco_extra", [])) + ")")
lines.append("NTUP_EXTRA=(" + " ".join(shlex.quote(x) for x in t.get("ntup_extra", [])) + ")")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

mkdir -p "$OUT_DIR"

# Skip cleanly if already completed
if [[ -s "${OUT_DIR}/summary.json" && -s "${OUT_DIR}/shard.npz" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/summary.json"; then
        echo "[worker_phase_f] ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_phase_f] Start ${TASK_ID} arm=${ARM} mode=${MODE} ds=${DATASET_ID} skip=${SKIP_EVENTS} n=${NEVENTS} host=$(hostname -f)"

INPUT_LOCAL="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/input" 8)"
RUN_DIR="${WORK_ROOT}/run"

# Write an inner script executed ONCE inside run_in_calypso_env (single asetup!)
INNER_SH="${WORK_ROOT}/athena_steps.sh"
cat > "$INNER_SH" <<'INNER'
#!/usr/bin/env bash
set -euo pipefail
source "$1"
SCRIPT_DIR="$2"
INPUT_LOCAL="$3"
RUN_DIR="$4"
OUT_DIR="$5"

B1_RAW_RC=0
RAW_RECO_COND_BUG_RC=0
RAW_NTUP_OVERFLOW_BUG_RC=0

write_rcs() {
    cat > "${RUN_DIR}/compat_rcs.env" <<EOF
B1_RAW_RC=${B1_RAW_RC}
RAW_RECO_COND_BUG_RC=${RAW_RECO_COND_BUG_RC}
RAW_NTUP_OVERFLOW_BUG_RC=${RAW_NTUP_OVERFLOW_BUG_RC}
EOF
}
trap write_rcs EXIT

if [[ "$MODE" == "overlay" ]]; then
    MC_ARGS=()
    [[ "$IS_MC" == "1" ]] && MC_ARGS=(--isMC)
    set +e
    /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
        python3 "${SCRIPT_DIR}/overlay_phase_f.py" \
        "$INPUT_LOCAL" \
        --outfile "${RUN_DIR}/overlay_nt.root" \
        --cond "$COND" \
        --nevents "$NEVENTS" \
        --rot-mode "$OVERLAY_ROT_ARG" \
        "${MC_ARGS[@]}" \
        > "${RUN_DIR}/reco.log" 2>&1
    RC=$?
    set -e
    if [[ $RC -ne 0 || ! -s "${RUN_DIR}/overlay_nt.root" ]]; then
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        tail -n 50 "${RUN_DIR}/reco.log" >&2 || true
        exit "${RC:-21}"
    fi
else
    RECO_ARGS=("$INPUT_LOCAL" --geom "$GEOM" --cond "$COND" --skip "$SKIP_EVENTS" --nevents "$NEVENTS")
    [[ "$MODE" == "mc_3st" || "$MODE" == "mc_4st" ]] && RECO_ARGS+=(--isMC)
    [[ "$MODE" == "mc_3st" || ( "$MODE" == "real_data" && "$USE_IFT" == "0" ) ]] && RECO_ARGS+=(--noIFT)
    RECO_ARGS+=("${RECO_EXTRA[@]}")

    set +e
    /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
        faser_reco.py "${RECO_ARGS[@]}" \
        > "${RUN_DIR}/reco.log" 2>&1
    RECO_RC=$?
    set -e
    if [[ $RECO_RC -ne 0 ]] && grep -q "object has no attribute 'config'" "${RUN_DIR}/reco.log" 2>/dev/null; then
        RAW_RECO_COND_BUG_RC=$RECO_RC
        mv -f "${RUN_DIR}/reco.log" "${RUN_DIR}/reco.raw_cond_bug.log"
        set +e
        /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
            python3 "${SCRIPT_DIR}/run_upstream_reco_compat.py" "${RECO_ARGS[@]}" \
            > "${RUN_DIR}/reco.log" 2>&1
        RECO_RC=$?
        set -e
    fi
    if [[ $RECO_RC -ne 0 ]]; then
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        tail -n 50 "${RUN_DIR}/reco.log" >&2 || true
        exit "$RECO_RC"
    fi

    shopt -s nullglob
    XAODS=("${RUN_DIR}"/*-xAOD.root)
    shopt -u nullglob
    if [[ "${#XAODS[@]}" -ne 1 || ! -s "${XAODS[0]}" ]]; then
        echo "[worker_phase_f] ERROR: Expected 1 *-xAOD.root, got ${#XAODS[@]}" >&2
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        exit 18
    fi
    XAOD_FILE="${XAODS[0]}"

    run_ntuple() {
        local dir_tag="$1"
        local out_root="$2"
        local log_file="$3"
        shift 3
        local extra=("$@")
        rm -f "${RUN_DIR}"/PoolFileCatalog.xml*

        local base_args=("$XAOD_FILE" --geom "$GEOM" --cond "$COND" --CKFTrackType "$dir_tag" --outfile "$out_root")
        [[ "$MODE" == "mc_3st" || "$MODE" == "mc_4st" ]] && base_args+=(--isMC)
        [[ "$MODE" == "mc_4st" || ( "$MODE" == "real_data" && "$USE_IFT" == "1" ) ]] && base_args+=(--useIFT)
        base_args+=("${extra[@]}")

        # Always try unmodified faser_ntuple_maker.py first to record raw upstream RCs!
        set +e
        faser_ntuple_maker.py "${base_args[@]}" > "${log_file}.raw" 2>&1
        local rc=$?
        set -e
        if [[ $rc -eq 0 && -s "$out_root" ]]; then
            mv -f "${log_file}.raw" "$log_file"
            return 0
        fi

        local need_compat=0
        local compat_flags=()
        if grep -q "has no attribute 'DoOverflowFilter'" "${log_file}.raw" 2>/dev/null; then
            RAW_NTUP_OVERFLOW_BUG_RC=$rc
            need_compat=1
        fi
        if [[ "$B1_COMPAT_NTUP" == "1" ]]; then
            B1_RAW_RC=$rc
            need_compat=1
            compat_flags+=(--inject-b1-rot)
        fi

        if [[ $need_compat -eq 1 ]]; then
            rm -f "${RUN_DIR}"/PoolFileCatalog.xml*
            set +e
            python3 "${SCRIPT_DIR}/run_upstream_ntuple_compat.py" "${compat_flags[@]}" "${base_args[@]}" > "$log_file" 2>&1
            local crc=$?
            set -e
            if [[ $crc -ne 0 || ! -s "$out_root" ]]; then
                cp -f "$log_file" "${OUT_DIR}/failed_ntup_${dir_tag}.log" 2>/dev/null || true
                tail -n 50 "$log_file" >&2 || true
                exit "${crc:-22}"
            fi
        else
            cp -f "${log_file}.raw" "${OUT_DIR}/failed_ntup_${dir_tag}.log" 2>/dev/null || true
            tail -n 50 "${log_file}.raw" >&2 || true
            exit "${rc:-22}"
        fi
    }

    run_ntuple forward "${RUN_DIR}/phys_fwd.root" "${RUN_DIR}/ntup_fwd.log" "${NTUP_EXTRA[@]}"

    if [[ "$MODE" == "mc_4st" || "$GROUP" == "P1" ]]; then
        run_ntuple backward "${RUN_DIR}/phys_bwd.root" "${RUN_DIR}/ntup_bwd.log" "${NTUP_EXTRA[@]}"
    fi

    if [[ "$ARM" == "B5" && "$MODE" == "real_data" ]]; then
        run_ntuple forward "${RUN_DIR}/phys_rt_off.root" "${RUN_DIR}/ntup_rt_off.log"
    fi

    rm -f "$XAOD_FILE" "${RUN_DIR}"/PoolFileCatalog.xml*
fi
INNER
chmod +x "$INNER_SH"

run_in_calypso_env "$ARM_SETUP" "$RUN_DIR" bash "$INNER_SH" "$TASK_ENV" "$SCRIPT_DIR" "$INPUT_LOCAL" "$RUN_DIR" "$OUT_DIR"

# shellcheck disable=SC1090
source "${RUN_DIR}/compat_rcs.env"

if [[ "$MODE" == "overlay" ]]; then
    PHYS_FWD="${RUN_DIR}/overlay_nt.root"
    PHYS_BWD_ARG=()
    PHYS_RT_ARG=()
else
    PHYS_FWD="${RUN_DIR}/phys_fwd.root"
    PHYS_BWD_ARG=()
    [[ -s "${RUN_DIR}/phys_bwd.root" ]] && PHYS_BWD_ARG=(--phys-bwd "${RUN_DIR}/phys_bwd.root")
    PHYS_RT_ARG=()
    [[ -s "${RUN_DIR}/phys_rt_off.root" ]] && PHYS_RT_ARG=(--phys-roundtrip-off "${RUN_DIR}/phys_rt_off.root")
fi

run_in_lcg107 "$RUN_DIR" \
    python3 "${SCRIPT_DIR}/extract_shard.py" \
    --mode "$MODE" \
    --arm "$ARM" \
    --dataset-id "$DATASET_ID" \
    --shard-tag "$SHARD_TAG" \
    --skip "$SKIP_EVENTS" \
    --nevents "$NEVENTS" \
    --phys-fwd "$PHYS_FWD" \
    "${PHYS_BWD_ARG[@]}" \
    "${PHYS_RT_ARG[@]}" \
    --reco-log "${RUN_DIR}/reco.log" \
    --reco-time "${RUN_DIR}/reco.time" \
    --b1-raw-ntup-rc "$B1_RAW_RC" \
    --raw-reco-cond-bug-rc "$RAW_RECO_COND_BUG_RC" \
    --raw-ntup-overflow-bug-rc "$RAW_NTUP_OVERFLOW_BUG_RC" \
    --out-npz "${OUT_DIR}/shard.npz" \
    --out-summary "${OUT_DIR}/summary.json"

echo "[$(date -u +%FT%TZ)] [worker_phase_f] Done ${TASK_ID}"
