#!/usr/bin/env bash
# HTCondor worker for Stage 3: Single-Factor A0..A5 Ablation (18 parallel jobs: 9 arms x 2 datasets).
# Each job processes all 2,500 events of 100047 or 100048 (covering ALL 30 exact Round-1
# discordant events AND the 500-event aligned control shard [0:250] x 2 datasets + full
# 5,000-event ablation curve), deletes scratch xAOD immediately after compact NPZ extraction.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_round2/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_r2_stage3_${TASK_INDEX}_$$"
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
    ("mode", "ABLATION_MODE"),
    ("dataset_id", "DATASET_ID"),
    ("input_file", "INPUT_FILE"),
    ("skip", "SKIP_EVENTS"),
    ("nevents", "NEVENTS"),
    ("setup_sh", "CALYPSO_SETUP_SH"),
    ("output_dir", "OUT_DIR"),
):
    add(envk, t[key])
add("GEOMETRY_ROTATION", "1" if t.get("geometry_rotation", False) else "0")
lines.append("RECO_EXTRA_ARGS=(" + " ".join(shlex.quote(a) for a in t.get("reco_extra_args", [])) + ")")
lines.append("NTUP_EXTRA_ARGS=(" + " ".join(shlex.quote(a) for a in t.get("ntup_extra_args", [])) + ")")
ov = t.get("ablation_overrides", {})
ov_args = []
if "tracking_preset" in ov:
    ov_args += ["--tracking-preset", str(ov["tracking_preset"])]
if ov.get("refit_cov_scale") is not None:
    ov_args += ["--refit-cov-scale", str(ov["refit_cov_scale"])]
if ov.get("isolate_candidate_smoothing"):
    ov_args.append("--isolate-candidate-smoothing")
if ov.get("fix_seed_loc_covariance"):
    ov_args.append("--fix-seed-loc-covariance")
if ov.get("seed_b_field_tesla") is not None:
    ov_args += ["--seed-b-field", str(ov["seed_b_field_tesla"])]
if ov.get("use_local_tangent"):
    ov_args.append("--use-local-tangent")
if ov.get("fix_get_y_nan"):
    ov_args.append("--fix-get-y-nan")
lines.append("ABLATION_ARGS=(" + " ".join(shlex.quote(a) for a in ov_args) + ")")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

mkdir -p "$OUT_DIR"

if [[ -s "${OUT_DIR}/summary.json" && -s "${OUT_DIR}/shard_v1.npz" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/summary.json"; then
        echo "[worker_stage3] ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_stage3] Start ${TASK_ID} arm=${ARM} mode=${ABLATION_MODE} ds=${DATASET_ID} skip=${SKIP_EVENTS} n=${NEVENTS} host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 8)"
RUN_DIR="${WORK_ROOT}/run"

set +e
if [[ "$ABLATION_MODE" == "faser_reco_cli" ]]; then
    run_in_calypso_env "$CALYPSO_SETUP_SH" "$RUN_DIR" \
        /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
        faser_reco.py \
        "$RDO_USE" \
        --isMC \
        --geom TI12MC04 \
        --noIFT \
        --skip "$SKIP_EVENTS" \
        --nevents "$NEVENTS" \
        "${RECO_EXTRA_ARGS[@]}" \
        > "${RUN_DIR}/reco.log" 2>&1
    RECO_RC=$?
else
    AB_EXTRA=()
    [[ "$GEOMETRY_ROTATION" == "1" ]] && AB_EXTRA+=(--geometry-rotation)
    run_in_calypso_env "$CALYPSO_SETUP_SH" "$RUN_DIR" \
        /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
        python3 "${SCRIPT_DIR}/run_stage3_ablation_athena.py" \
        --input-file "$RDO_USE" \
        --skip "$SKIP_EVENTS" \
        --nevents "$NEVENTS" \
        --arm "$ARM" \
        --out-xaod "${RUN_DIR}/ablation_${ARM}_ds${DATASET_ID}-xAOD.root" \
        "${AB_EXTRA[@]}" \
        "${ABLATION_ARGS[@]}" \
        > "${RUN_DIR}/reco.log" 2>&1
    RECO_RC=$?
fi
set -e

rm -rf "${WORK_ROOT}/rdo"

if [[ $RECO_RC -ne 0 ]]; then
    echo "[worker_stage3] ERROR: reco failed rc=${RECO_RC}" >&2
    cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    tail -n 60 "${RUN_DIR}/reco.log" >&2 || true
    exit "$RECO_RC"
fi

shopt -s nullglob
XAODS=("${RUN_DIR}"/*-xAOD.root)
shopt -u nullglob
if [[ "${#XAODS[@]}" -ne 1 || ! -s "${XAODS[0]}" ]]; then
    echo "[worker_stage3] ERROR: Expected 1 non-empty *-xAOD.root, found ${#XAODS[@]}" >&2
    cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    exit 18
fi
XAOD_FILE="${XAODS[0]}"

# Produce 3-station backward & forward ntuples on the SAME xAOD
for dir_tag in backward forward; do
    short_tag="bwd"
    [[ "$dir_tag" == "forward" ]] && short_tag="fwd"
    rm -f "${RUN_DIR}"/PoolFileCatalog.xml*
    set +e
    run_in_calypso_env "$CALYPSO_SETUP_SH" "$RUN_DIR" \
        faser_ntuple_maker.py \
        "$XAOD_FILE" \
        --isMC \
        --geom TI12MC04 \
        --CKFTrackType "$dir_tag" \
        --outfile "${RUN_DIR}/phys_3st_${short_tag}.root" \
        "${NTUP_EXTRA_ARGS[@]}" \
        > "${RUN_DIR}/ntup_3st_${short_tag}.log" 2>&1
    NRC=$?
    set -e
    if [[ $NRC -ne 0 || ! -s "${RUN_DIR}/phys_3st_${short_tag}.root" ]]; then
        echo "[worker_stage3] ERROR: faser_ntuple_maker.py (${dir_tag}) failed rc=${NRC}" >&2
        cp -f "${RUN_DIR}/ntup_3st_${short_tag}.log" "${OUT_DIR}/failed_ntup_${short_tag}.log" 2>/dev/null || true
        tail -n 40 "${RUN_DIR}/ntup_3st_${short_tag}.log" >&2 || true
        exit "${NRC:-19}"
    fi
done

rm -f "$XAOD_FILE" "${RUN_DIR}"/PoolFileCatalog.xml*

run_in_lcg107 "$RUN_DIR" \
    python3 "${SCRIPT_DIR}/extract_v1.py" \
    --task-id "$TASK_ID" \
    --arm "$ARM" \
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

echo "[$(date -u +%FT%TZ)] [worker_stage3] Done ${TASK_ID}"
