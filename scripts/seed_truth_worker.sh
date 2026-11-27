#!/usr/bin/env bash
set -euo pipefail

TASKS_JSON=$1
TASK_INDEX=$2

export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-$PWD}/work_seed_truth_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/env_setup" "$WORK_ROOT/reco" "$WORK_ROOT/reduce"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

# Parse frozen task metadata using system python3 before Athena setup
read -r SHARD_ID TASK_ID DSID DSID_INT SPECIES TRUTH_CLASS FILE_INDEX SKIP_EVENTS NEVENTS INPUT_RDO \
        OUT_DIR OUT_ROOT COND_TAG GEOM MATERIAL_MAP CALYPSO_SRC CALYPSO_RUN CALYPSO_COMMIT \
        EXTRACT_SCRIPT REDUCE_BIN SEED_COV_PHI SEED_COV_THETA < <(
python3 - "$TASKS_JSON" "$TASK_INDEX" <<'PY'
import json, sys
tasks = json.loads(open(sys.argv[1]).read())
t = tasks[int(sys.argv[2])]
scp = t.get("seed_cov_phi")
sct = t.get("seed_cov_theta")
fields = [
    str(int(t.get("shard_id", int(sys.argv[2])))),
    t["task_id"],
    str(t["dsid"]),
    str(int(t["dsid"])),
    t["species"],
    t["truth_class"],
    str(int(t["file_index"])),
    str(int(t["skip_events"])),
    str(int(t["nevents"])),
    t["input_rdo"],
    t["output_dir"],
    t["output_root"],
    t["cond_tag"],
    t["geom"],
    t["material_map"],
    t["calypso_source"],
    t["calypso_run"],
    t["calypso_commit"],
    t["extract_script"],
    t["reduce_bin"],
    "NONE" if scp is None else repr(float(scp)),
    "NONE" if sct is None else repr(float(sct)),
]
print("\t".join(fields))
PY
)

mkdir -p "$OUT_DIR"
SUMMARY_JSON="${OUT_DIR}/summary.json"

# Idempotent fast-exit if shard already completed cleanly
if [[ -s "$OUT_ROOT" && -s "$SUMMARY_JSON" ]]; then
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

echo "[$(date -u +%FT%TZ)] Starting ${TASK_ID} on $(hostname -f): dsid=${DSID} class=${TRUTH_CLASS} skip=${SKIP_EVENTS} n=${NEVENTS} rdo=${INPUT_RDO}"

# Stage small RDOs (<= 2.2 GB) locally to scratch; stream huge multi-GB RDOs (e.g. 100047/48 5-6 GB)
# directly so we avoid copying 96% unused events and keep scratch disk < 1 GB.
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
echo "[$(date -u +%FT%TZ)] Input mode=${STAGE_MODE} bytes=${RDO_BYTES} path=${INPUT_ARG}"

# Source Athena 24.0.41 + Calypso run/ inside private scratch cwd (isolates .asetup.save)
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

RAW_SEED_ROOT="${WORK_ROOT}/reco/seed_summary_raw.root"
COMPACT_ROOT="${WORK_ROOT}/reduce/seeds_compact.root"
REDUCE_STATS="${WORK_ROOT}/reduce/reduce_stats.json"

RECO_CMD=(
    python3 "$EXTRACT_SCRIPT"
    "$INPUT_ARG"
    --output "$RAW_SEED_ROOT"
    --geom "$GEOM"
    --cond "$COND_TAG"
    --isMC
    --materialMap "$MATERIAL_MAP"
    --skip "$SKIP_EVENTS"
    --nevents "$NEVENTS"
)
if [[ "$SEED_COV_PHI" != "NONE" ]]; then
    RECO_CMD+=(--seed-cov-phi "$SEED_COV_PHI")
fi
if [[ "$SEED_COV_THETA" != "NONE" ]]; then
    RECO_CMD+=(--seed-cov-theta "$SEED_COV_THETA")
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
if [[ $RC_RECO -eq 0 && -s "$RAW_SEED_ROOT" ]]; then
    T2=$(date +%s)
    REDUCE_CMD=(
        "$REDUCE_BIN"
        --input "$RAW_SEED_ROOT"
        --output "$COMPACT_ROOT"
        --stats-json "$REDUCE_STATS"
        --dsid "$DSID_INT"
        --truth-class "$TRUTH_CLASS"
        --shard-id "$SHARD_ID"
        --file-index "$FILE_INDEX"
        --skip-events "$SKIP_EVENTS"
        --expected-events "$NEVENTS"
        --meta-task-id "$TASK_ID"
        --meta-species "$SPECIES"
        --meta-source-rdo "$INPUT_RDO"
        --meta-calypso-commit "$CALYPSO_COMMIT"
        --meta-cond-tag "$COND_TAG"
        --meta-material-map "$MATERIAL_MAP"
    )
    (
        cd "$WORK_ROOT/reduce"
        /usr/bin/time -v -o "$WORK_ROOT/reduce.time" "${REDUCE_CMD[@]}" > "$WORK_ROOT/reduce.log" 2>&1
    )
    RC_REDUCE=$?
    T3=$(date +%s)
    REDUCE_WALL=$((T3 - T2))
fi
set -e

# Always remove bulky raw seed writer ROOT before staging or exit
RAW_BYTES=0
if [[ -f "$RAW_SEED_ROOT" ]]; then
    RAW_BYTES=$(stat -c%s "$RAW_SEED_ROOT")
    rm -f "$RAW_SEED_ROOT"
fi

if [[ $RC_RECO -ne 0 || $RC_REDUCE -ne 0 || ! -s "$COMPACT_ROOT" ]]; then
    echo "FAILED ${TASK_ID}: rc_reco=${RC_RECO} (${RECO_WALL}s), rc_reduce=${RC_REDUCE} (${REDUCE_WALL}s)" >&2
    cp -f "$WORK_ROOT/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    cp -f "$WORK_ROOT/reco.time" "${OUT_DIR}/failed_reco.time" 2>/dev/null || true
    cp -f "$WORK_ROOT/reduce.log" "${OUT_DIR}/failed_reduce.log" 2>/dev/null || true
    cp -f "$WORK_ROOT/reduce.time" "${OUT_DIR}/failed_reduce.time" 2>/dev/null || true
    cp -f "$REDUCE_STATS" "${OUT_DIR}/failed_reduce_stats.json" 2>/dev/null || true
    exit 1
fi

# Atomic staging of compact flat seeds ROOT to EOS (zero xAOD, zero raw writer ROOT on EOS)
COMPACT_BYTES=$(stat -c%s "$COMPACT_ROOT")
cp -f "$COMPACT_ROOT" "${OUT_ROOT}.tmp"
mv -f "${OUT_ROOT}.tmp" "$OUT_ROOT"

python3 - "$SUMMARY_JSON" "$TASK_ID" "$DSID" "$SPECIES" "$TRUTH_CLASS" "$FILE_INDEX" \
          "$SKIP_EVENTS" "$NEVENTS" "$INPUT_RDO" "$OUT_ROOT" "$STAGE_MODE" "$COND_TAG" "$GEOM" \
          "$MATERIAL_MAP" "$CALYPSO_COMMIT" "$RECO_WALL" "$REDUCE_WALL" "$RAW_BYTES" \
          "$COMPACT_BYTES" "$WORK_ROOT/reco.log" "$WORK_ROOT/reco.time" "$REDUCE_STATS" \
          "$SEED_COV_PHI" "$SEED_COV_THETA" <<'PY'
import datetime, json, re, socket, sys
from pathlib import Path

(
    summary_path, task_id, dsid, species, truth_class, file_index,
    skip_events, nevents, input_rdo, out_root, stage_mode, cond_tag, geom,
    material_map, calypso_commit, reco_wall, reduce_wall, raw_bytes,
    compact_bytes, reco_log_p, reco_time_p, reduce_stats_p,
    seed_cov_phi_s, seed_cov_theta_s,
) = sys.argv[1:25]

reco_txt = Path(reco_log_p).read_text(errors="replace")
time_txt = Path(reco_time_p).read_text(errors="replace")
reduce_stats = json.loads(Path(reduce_stats_p).read_text())

m_al = re.search(r"resolved to (\S+) for folder /Tracker/Align", reco_txt)
m_mat = re.search(r"Configured to use material input:\s*(\S+)", reco_txt)
m_gt = re.search(r"Global tag:\s*(\S+)", reco_txt)
m_ev = re.search(r"CKF_woIFT\s+INFO\s+(\d+)\s+events processed", reco_txt)
m_rss = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", time_txt)
m_athena = re.search(r"Finish execution in ([0-9.]+) seconds", reco_txt)
m_cov = re.search(r"CKF_woIFT TrackSeed covariance:.*", reco_txt)
m_cfg = re.search(r"CKF_woIFT TrackSeed settings:.*", reco_txt)

summary = {
    "status": "ok",
    "task_id": task_id,
    "dsid": int(dsid),
    "species": species,
    "truth_class": truth_class,
    "file_index": int(file_index),
    "skip_events": int(skip_events),
    "nevents_requested": int(nevents),
    "input_rdo": input_rdo,
    "stage_mode": stage_mode,
    "output_root": out_root,
    "frame": "ACTS_ROTATED",
    "geometry_rotation": True,
    "seed_cov_phi_override": None if seed_cov_phi_s == "NONE" else float(seed_cov_phi_s),
    "seed_cov_theta_override": None if seed_cov_theta_s == "NONE" else float(seed_cov_theta_s),
    "seed_cov_log_line": m_cov.group(0).strip() if m_cov else None,
    "seed_settings_log_line": m_cfg.group(0).strip() if m_cfg else None,
    "geom": geom,
    "cond_tag_requested": cond_tag,
    "cond_tag_resolved": m_gt.group(1) if m_gt else None,
    "align_tag": m_al.group(1) if m_al else None,
    "material_map_requested": material_map,
    "material_map_loaded": m_mat.group(1) if m_mat else None,
    "calypso_commit": calypso_commit,
    "ckf_events_processed": int(m_ev.group(1)) if m_ev else None,
    "reco_wall_s": int(reco_wall),
    "athena_wall_s": float(m_athena.group(1)) if m_athena else None,
    "reduce_wall_s": int(reduce_wall),
    "peak_rss_kb": int(m_rss.group(1)) if m_rss else None,
    "raw_seed_root_bytes_deleted": int(raw_bytes),
    "compact_root_bytes": int(compact_bytes),
    "reduce_stats": reduce_stats,
    "hostname": socket.getfqdn(),
    "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
tmp_path = Path(summary_path + ".tmp")
tmp_path.write_text(json.dumps(summary, indent=2) + "\n")
tmp_path.replace(Path(summary_path))
PY

echo "[$(date -u +%FT%TZ)] Completed ${TASK_ID}: reco=${RECO_WALL}s reduce=${REDUCE_WALL}s raw_deleted=${RAW_BYTES}B compact=${COMPACT_BYTES}B"
