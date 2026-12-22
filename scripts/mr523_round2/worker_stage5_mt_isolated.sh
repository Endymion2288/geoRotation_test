#!/usr/bin/env bash
# HTCondor worker for Stage 5A-bis (`stage5_mt_isolated`, 1 job, 4 CPUs, 8 GB, 15 GB, longlunch).
# Cleanly isolates upstream `Tracker::SegmentFitAlg` race from MR !523's tracking stack:
#   Stage A: Runs upstream (Clusterization + SpacePoints + SegmentFitAlg) on 200 evts of 100047
#            at NumThreads=0 and NumThreads=4; confirms Clusters/SpacePoints = 0/200 diffs vs
#            SegmentFitAlg inter-station jumps (~4287.55 mm).
#   Stage B: Feeds clean `t0` upstream POOL into GhostBusters + 4x CKF2 at NumThreads=0 vs 4 for:
#            (1) 92edaf0d cand_unrot_legacy (expect 0/200 diffs, 0 bit diffs across 4 collections)
#            (2) 92edaf0d cand_rot_tuned    (expect 0/200 diffs, 0 bit diffs across 4 collections)
#            (3) master dbe925de            (records t0 rc=0 vs t4 crash rc + stack summary)
# Deletes all scratch POOL/xAOD files and writes single frozen `mt_isolated_summary.json` to EOS.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_round2/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_r2_mt_iso_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/rdo" "$WORK_ROOT/work"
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

if [[ -s "${OUT_DIR}/mt_isolated_summary.json" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/mt_isolated_summary.json"; then
        echo "[worker_stage5_mt_iso] ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_stage5_mt_iso] Start ${TASK_ID} n=${NEVENTS} host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 6)"
WDIR="${WORK_ROOT}/work"

# ---------------------------------------------------------------------------
# Stage A: Upstream RDO -> Clusters + SpacePoints + SegmentFit (t0 & t4)
# ---------------------------------------------------------------------------
for nthr in 0 4; do
    udir="${WDIR}/up_t${nthr}"
    mkdir -p "$udir"
    up_pool="${WDIR}/upstream_t${nthr}.pool.root"
    echo "[$(date -u +%FT%TZ)] [worker_stage5_mt_iso] Stage A: upstream t${nthr}..."
    run_in_calypso_env "$CAND_SETUP_SH" "$udir" \
        python3 "${SCRIPT_DIR}/run_stage5_mt_isolated.py" \
        --mode upstream \
        --input-file "$RDO_USE" \
        --skip "$SKIP_EVENTS" \
        --nevents "$NEVENTS" \
        --threads "$nthr" \
        --out-pool "$up_pool" \
        > "${WDIR}/upstream_t${nthr}.log" 2>&1

    ddir="${WDIR}/dump_up_t${nthr}"
    mkdir -p "$ddir"
    run_in_calypso_env "$CAND_SETUP_SH" "$ddir" \
        python3 "${SCRIPT_DIR}/run_stage5_mt_isolated.py" \
        --mode dump-upstream \
        --xaod "$up_pool" \
        --nevents "$NEVENTS" \
        --out-pkl "${WDIR}/upstream_t${nthr}.pkl" \
        > "${WDIR}/dump_up_t${nthr}.log" 2>&1
done

# Keep only clean t0 upstream POOL for Stage B; delete t4 upstream POOL and staged RDO immediately
rm -f "${WDIR}/upstream_t4.pool.root"
rm -rf "${WORK_ROOT}/rdo"
UPSTREAM_T0="${WDIR}/upstream_t0.pool.root"

# ---------------------------------------------------------------------------
# Stage B1 & B2: 92edaf0d post-SegmentFitAlg (cand_unrot_legacy & cand_rot_tuned)
# ---------------------------------------------------------------------------
for arm in cand_unrot_legacy cand_rot_tuned; do
    ROT_ARG=()
    PRESET="legacy"
    if [[ "$arm" == "cand_rot_tuned" ]]; then
        ROT_ARG=(--geometry-rotation)
        PRESET="tuned"
    fi
    for nthr in 0 4; do
        rdir="${WDIR}/${arm}_t${nthr}"
        mkdir -p "$rdir"
        xaod_out="${rdir}/postseg_${arm}_t${nthr}-xAOD.root"
        echo "[$(date -u +%FT%TZ)] [worker_stage5_mt_iso] Stage B (${arm} t${nthr})..."
        run_in_calypso_env "$CAND_SETUP_SH" "$rdir" \
            /usr/bin/time -v -o "${WDIR}/${arm}_t${nthr}.time" \
            python3 "${SCRIPT_DIR}/run_stage5_mt_isolated.py" \
            --mode post-segment \
            --input-file "$UPSTREAM_T0" \
            --nevents "$NEVENTS" \
            --threads "$nthr" \
            --tracking-preset "$PRESET" \
            --out-xaod "$xaod_out" \
            "${ROT_ARG[@]}" \
            > "${WDIR}/${arm}_t${nthr}.log" 2>&1

        ddir="${WDIR}/dump_${arm}_t${nthr}"
        mkdir -p "$ddir"
        run_in_calypso_env "$CAND_SETUP_SH" "$ddir" \
            python3 "${SCRIPT_DIR}/compare_stage5_mt_xaod.py" \
            --mode dump \
            --xaod "$xaod_out" \
            --nevents "$NEVENTS" \
            --out-pkl "${WDIR}/dump_${arm}_t${nthr}.pkl" \
            > "${WDIR}/dump_${arm}_t${nthr}.log" 2>&1
        rm -f "$xaod_out"
    done

    python3 "${SCRIPT_DIR}/compare_stage5_mt_xaod.py" \
        --mode compare \
        --pkl-t0 "${WDIR}/dump_${arm}_t0.pkl" \
        --pkl-t4 "${WDIR}/dump_${arm}_t4.pkl" \
        --log-t0 "${WDIR}/${arm}_t0.log" \
        --log-t4 "${WDIR}/${arm}_t4.log" \
        --time-t0 "${WDIR}/${arm}_t0.time" \
        --time-t4 "${WDIR}/${arm}_t4.time" \
        --task-id "stage5_mt_isolated_${arm}" \
        --arm "$arm" \
        --expected-nevents "$NEVENTS" \
        --out-json "${WDIR}/cmp_${arm}.json"
done

# ---------------------------------------------------------------------------
# Stage B3: master dbe925de post-SegmentFitAlg (t0 vs t4 crash capture)
# ---------------------------------------------------------------------------
MASTER_RC_T0=0
MASTER_RC_T4=0
for nthr in 0 4; do
    rdir="${WDIR}/master_t${nthr}"
    mkdir -p "$rdir"
    xaod_out="${rdir}/postseg_master_t${nthr}-xAOD.root"
    echo "[$(date -u +%FT%TZ)] [worker_stage5_mt_iso] Stage B (master dbe925de t${nthr})..."
    set +e
    run_in_calypso_env "$MASTER_SETUP_SH" "$rdir" \
        /usr/bin/time -v -o "${WDIR}/master_t${nthr}.time" \
        python3 "${SCRIPT_DIR}/run_stage5_mt_isolated.py" \
        --mode post-segment \
        --input-file "$UPSTREAM_T0" \
        --nevents "$NEVENTS" \
        --threads "$nthr" \
        --tracking-preset master \
        --out-xaod "$xaod_out" \
        > "${WDIR}/master_t${nthr}.log" 2>&1
    MRC=$?
    set -e
    echo "[worker_stage5_mt_iso] master t${nthr} exited rc=${MRC}"
    if [[ "$nthr" -eq 0 ]]; then
        MASTER_RC_T0="$MRC"
    else
        MASTER_RC_T4="$MRC"
    fi
    if [[ "$MRC" -eq 0 && -s "$xaod_out" ]]; then
        ddir="${WDIR}/dump_master_t${nthr}"
        mkdir -p "$ddir"
        run_in_calypso_env "$CAND_SETUP_SH" "$ddir" \
            python3 "${SCRIPT_DIR}/compare_stage5_mt_xaod.py" \
            --mode dump \
            --xaod "$xaod_out" \
            --nevents "$NEVENTS" \
            --out-pkl "${WDIR}/dump_master_t${nthr}.pkl" \
            > "${WDIR}/dump_master_t${nthr}.log" 2>&1 || true
    fi
    rm -f "$xaod_out"
done

if [[ "$MASTER_RC_T0" -eq 0 && "$MASTER_RC_T4" -eq 0 && -s "${WDIR}/dump_master_t0.pkl" && -s "${WDIR}/dump_master_t4.pkl" ]]; then
    python3 "${SCRIPT_DIR}/compare_stage5_mt_xaod.py" \
        --mode compare \
        --pkl-t0 "${WDIR}/dump_master_t0.pkl" \
        --pkl-t4 "${WDIR}/dump_master_t4.pkl" \
        --log-t0 "${WDIR}/master_t0.log" \
        --log-t4 "${WDIR}/master_t4.log" \
        --time-t0 "${WDIR}/master_t0.time" \
        --time-t4 "${WDIR}/master_t4.time" \
        --task-id "stage5_mt_isolated_master" \
        --arm "master" \
        --expected-nevents "$NEVENTS" \
        --out-json "${WDIR}/cmp_master.json" || true
fi

rm -f "$UPSTREAM_T0"

# Write single frozen summary JSON to EOS
python3 "${SCRIPT_DIR}/run_stage5_mt_isolated.py" \
    --mode summarize \
    --work-dir "$WDIR" \
    --nevents "$NEVENTS" \
    --master-rc-t0 "$MASTER_RC_T0" \
    --master-rc-t4 "$MASTER_RC_T4" \
    --out-json "${OUT_DIR}/mt_isolated_summary.json"

echo "[$(date -u +%FT%TZ)] [worker_stage5_mt_iso] Done ${TASK_ID}"
