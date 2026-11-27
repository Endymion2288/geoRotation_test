#!/usr/bin/env bash
set -euo pipefail

TASKS_JSON=$1
TASK_INDEX=$2

export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-$PWD}/work_sigma_scan_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/env_setup" "$WORK_ROOT/reco" "$WORK_ROOT/reduce"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

read -r TASK_ID POINT_LABEL DSID SIGMA_PHI SIGMA_THETA COV_PHI COV_THETA SKIP_EVENTS NEVENTS \
        INPUT_RDO OUT_DIR OUT_JSON COND_TAG GEOM MATERIAL_MAP CALYPSO_SRC CALYPSO_RUN \
        CALYPSO_COMMIT TRACK_SCRIPT REDUCE_BIN < <(
python3 - "$TASKS_JSON" "$TASK_INDEX" <<'PY'
import json, sys
tasks = json.loads(open(sys.argv[1]).read())
t = tasks[int(sys.argv[2])]
cphi = t.get("seed_cov_phi")
cth = t.get("seed_cov_theta")
fields = [
    t["task_id"],
    t["point_label"],
    str(int(t["dsid"])),
    repr(float(t["sigma_phi"])),
    repr(float(t["sigma_theta"])),
    "NONE" if cphi is None else repr(float(cphi)),
    "NONE" if cth is None else repr(float(cth)),
    str(int(t["skip_events"])),
    str(int(t["nevents"])),
    t["input_rdo"],
    t["output_dir"],
    t["output_json"],
    t["cond_tag"],
    t["geom"],
    t["material_map"],
    t["calypso_source"],
    t["calypso_run"],
    t["calypso_commit"],
    t["track_script"],
    t["reduce_bin"],
]
print("\t".join(fields))
PY
)

mkdir -p "$OUT_DIR"
SUMMARY_JSON="${OUT_DIR}/summary.json"

if [[ -s "$OUT_JSON" && -s "$SUMMARY_JSON" ]]; then
    ALREADY_OK=$(python3 - "$SUMMARY_JSON" <<'PY'
import json, sys
try:
    d = json.loads(open(sys.argv[1]).read())
    print("yes" if d.get("status") == "ok" else "no")
except Exception:
    print("no")
PY
)
    if [[ "$ALREADY_OK" == "yes" ]]; then
        echo "[$(date -u +%FT%TZ)] Shard ${TASK_ID} already completed (status=ok); skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] Starting ${TASK_ID} (${POINT_LABEL}, sp=${SIGMA_PHI}, st=${SIGMA_THETA}) on $(hostname -f)"

# Stage small RDOs (<= 2.2 GB) locally; stream larger RDOs directly
RDO_BYTES=$(stat -c%s "$INPUT_RDO" 2>/dev/null || echo 0)
STAGE_MODE="stream"
INPUT_ARG="$INPUT_RDO"
if [[ "$RDO_BYTES" -gt 0 && "$RDO_BYTES" -le 2362232012 ]]; then
    LOCAL_RDO="${WORK_ROOT}/input_rdo.root"
    if cp -f "$INPUT_RDO" "$LOCAL_RDO" && [[ -s "$LOCAL_RDO" ]]; then
        INPUT_ARG="$LOCAL_RDO"
        STAGE_MODE="local_cp"
    else
        rm -f "$LOCAL_RDO"
        INPUT_ARG="root://eospublic.cern.ch/${INPUT_RDO}"
        STAGE_MODE="xrootd_fallback"
    fi
elif [[ ! -r "$INPUT_RDO" ]]; then
    INPUT_ARG="root://eospublic.cern.ch/${INPUT_RDO}"
    STAGE_MODE="xrootd_stream"
fi

set +eu
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "$WORK_ROOT/env_setup"
source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$WORK_ROOT/env.log" 2>&1
ENV_RC=$?
if [[ $ENV_RC -eq 0 ]]; then
    source "${AtlasSetup}/scripts/asetup.sh" --input="${CALYPSO_SRC}/asetup.faser" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 ]]; then
    source "${CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
set -eu

if [[ $ENV_RC -ne 0 ]]; then
    echo "ERROR: Environment setup failed rc=${ENV_RC}" >&2
    cp -f "$WORK_ROOT/env.log" "${OUT_DIR}/failed_env.log" 2>/dev/null || true
    exit "$ENV_RC"
fi

export FASER_ACTS_MATERIAL_MAP="$MATERIAL_MAP"

RAW_SUM_ROOT="${WORK_ROOT}/reco/tracksummary_raw.root"
METRICS_TMP="${WORK_ROOT}/reduce/metrics.json"

RECO_CMD=(
    python3 "$TRACK_SCRIPT"
    "$INPUT_ARG"
    --output "$RAW_SUM_ROOT"
    --geom "$GEOM"
    --cond "$COND_TAG"
    --isMC
    --materialMap "$MATERIAL_MAP"
    --skip "$SKIP_EVENTS"
    --nevents "$NEVENTS"
)
if [[ "$COV_PHI" != "NONE" ]]; then
    RECO_CMD+=(--seed-cov-phi "$COV_PHI")
fi
if [[ "$COV_THETA" != "NONE" ]]; then
    RECO_CMD+=(--seed-cov-theta "$COV_THETA")
fi

T0=$(date +%s)
set +e
(
    cd "$WORK_ROOT/reco"
    /usr/bin/time -v -o "$WORK_ROOT/reco.time" "${RECO_CMD[@]}" > "$WORK_ROOT/reco.log" 2>&1
)
RC_RECO=$?
T1=$(date +%s)
RECO_WALL=$((T1 - T0))

RC_REDUCE=99
REDUCE_WALL=0
if [[ $RC_RECO -eq 0 && -s "$RAW_SUM_ROOT" ]]; then
    T2=$(date +%s)
    (
        cd "$WORK_ROOT/reduce"
        /usr/bin/time -v -o "$WORK_ROOT/reduce.time" "$REDUCE_BIN" \
            --input "$RAW_SUM_ROOT" \
            --output-json "$METRICS_TMP" \
            --dsid "$DSID" \
            --point-label "$POINT_LABEL" \
            --sigma-phi "$SIGMA_PHI" \
            --sigma-theta "$SIGMA_THETA" \
            --expected-events "$NEVENTS" \
            > "$WORK_ROOT/reduce.log" 2>&1
    )
    RC_REDUCE=$?
    T3=$(date +%s)
    REDUCE_WALL=$((T3 - T2))
fi
set -e

RAW_BYTES=0
if [[ -f "$RAW_SUM_ROOT" ]]; then
    RAW_BYTES=$(stat -c%s "$RAW_SUM_ROOT")
    rm -f "$RAW_SUM_ROOT"
fi

if [[ $RC_RECO -ne 0 || $RC_REDUCE -ne 0 || ! -s "$METRICS_TMP" ]]; then
    echo "FAILED ${TASK_ID}: rc_reco=${RC_RECO} (${RECO_WALL}s), rc_reduce=${RC_REDUCE} (${REDUCE_WALL}s)" >&2
    cp -f "$WORK_ROOT/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    cp -f "$WORK_ROOT/reco.time" "${OUT_DIR}/failed_reco.time" 2>/dev/null || true
    cp -f "$WORK_ROOT/reduce.log" "${OUT_DIR}/failed_reduce.log" 2>/dev/null || true
    exit 1
fi

# Atomic staging of compact JSON metrics to EOS (zero ROOT/xAOD retained on EOS!)
cp -f "$METRICS_TMP" "${OUT_JSON}.tmp"
mv -f "${OUT_JSON}.tmp" "$OUT_JSON"

python3 - "$SUMMARY_JSON" "$TASK_ID" "$POINT_LABEL" "$DSID" "$SIGMA_PHI" "$SIGMA_THETA" \
          "$COV_PHI" "$COV_THETA" "$SKIP_EVENTS" "$NEVENTS" "$INPUT_RDO" "$OUT_JSON" \
          "$STAGE_MODE" "$COND_TAG" "$GEOM" "$MATERIAL_MAP" "$CALYPSO_COMMIT" \
          "$RECO_WALL" "$REDUCE_WALL" "$RAW_BYTES" "$WORK_ROOT/reco.log" "$WORK_ROOT/reco.time" <<'PY'
import datetime, json, re, socket, sys
from pathlib import Path

(
    summary_path, task_id, point_label, dsid, sp, st, cphi, cth, skip_ev, nev,
    input_rdo, out_json, stage_mode, cond_tag, geom, mat_map, commit,
    reco_wall, reduce_wall, raw_bytes, reco_log_p, reco_time_p,
) = sys.argv[1:23]

reco_txt = Path(reco_log_p).read_text(errors="replace")
time_txt = Path(reco_time_p).read_text(errors="replace")
m_cov = re.search(r"CKF_woIFT TrackSeed covariance:.*", reco_txt)
m_mat = re.search(r"Configured to use material input:\s*(\S+)", reco_txt)
m_gt = re.search(r"Global tag:\s*(\S+)", reco_txt)
m_rss = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", time_txt)

summary = {
    "status": "ok",
    "task_id": task_id,
    "point_label": point_label,
    "dsid": int(dsid),
    "sigma_phi": float(sp),
    "sigma_theta": float(st),
    "seed_cov_phi": None if cphi == "NONE" else float(cphi),
    "seed_cov_theta": None if cth == "NONE" else float(cth),
    "seed_cov_log_line": m_cov.group(0).strip() if m_cov else None,
    "skip_events": int(skip_ev),
    "nevents_requested": int(nev),
    "input_rdo": input_rdo,
    "stage_mode": stage_mode,
    "output_json": out_json,
    "cond_tag_requested": cond_tag,
    "cond_tag_resolved": m_gt.group(1) if m_gt else None,
    "material_map_loaded": m_mat.group(1) if m_mat else None,
    "calypso_commit": commit,
    "reco_wall_s": int(reco_wall),
    "reduce_wall_s": int(reduce_wall),
    "peak_rss_kb": int(m_rss.group(1)) if m_rss else None,
    "raw_summary_root_bytes_deleted": int(raw_bytes),
    "hostname": socket.getfqdn(),
    "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
tmp = Path(summary_path + ".tmp")
tmp.write_text(json.dumps(summary, indent=2) + "\n")
tmp.replace(Path(summary_path))
PY

echo "[$(date -u +%FT%TZ)] Completed ${TASK_ID}: reco=${RECO_WALL}s reduce=${REDUCE_WALL}s raw_deleted=${RAW_BYTES}B"
