#!/usr/bin/env bash
set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"

export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 CCACHE_DISABLE=1

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-/tmp}/work_s11b4_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/env_setup" "$WORK_ROOT/sim" "$WORK_ROOT/digi" "$WORK_ROOT/reco"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

TASK_ENV_FILE="$WORK_ROOT/task_env.sh"
python3 - "$TASKS_JSON" "$TASK_INDEX" "$TASK_ENV_FILE" <<'PY'
import json, shlex, sys
tasks = json.loads(open(sys.argv[1]).read())
t = tasks[int(sys.argv[2])]
lines = []
for k in [
    "shard_id", "pdg", "p_gev", "events", "seed", "run_number",
    "gun_z_mm", "radius_mm", "theta_half_rad",
    "base_calypso_run", "overlay_calypso_run", "calypso_src",
    "rotated_material_map", "repo_root", "output_dir",
]:
    lines.append(f"{k.upper()}={shlex.quote(str(t[k]))}")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
source "$TASK_ENV_FILE"

mkdir -p "$OUTPUT_DIR"
SUMMARY_JSON="${OUTPUT_DIR}/summary.json"
COMPACT_GZ="${OUTPUT_DIR}/events_compact.json.gz"

# Idempotent completion check
if [[ -s "$SUMMARY_JSON" && -s "$COMPACT_GZ" ]]; then
    ALREADY_OK=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("yes" if d.get("status")=="ok" else "no")' "$SUMMARY_JSON" 2>/dev/null || echo "no")
    if [[ "$ALREADY_OK" == "yes" ]]; then
        echo "[$(date -u +%FT%TZ)] Shard ${SHARD_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] Starting S11-B4 shard=${SHARD_ID} pdg=${PDG} p=${P_GEV} GeV events=${EVENTS} seed=${SEED} host=$(hostname -f)"

# Setup Athena 24.0.41 + read-only mr_integration/run + isolated diag_task4_g4/run overlay
# Clear positional args so sourced setup.sh / env_setup.sh never see worker CLI args!
set --
set +eu
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "$WORK_ROOT/env_setup"
source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$WORK_ROOT/env.log" 2>&1
ENV_RC=$?
if [[ $ENV_RC -eq 0 ]]; then
    if [[ -f "${CALYPSO_SRC}/asetup.faser" ]]; then
        source "${AtlasSetup}/scripts/asetup.sh" --input="${CALYPSO_SRC}/asetup.faser" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    else
        export ATLAS_RELEASEDATA=/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData
        export ATLAS_POOLCOND_PATH=/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current
        source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    fi
    ENV_RC=$?
fi
export ATLAS_RELEASEDATA="${ATLAS_RELEASEDATA:-/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData}"
export ATLAS_POOLCOND_PATH="${ATLAS_POOLCOND_PATH:-/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current}"
if [[ $ENV_RC -eq 0 ]]; then
    source "${BASE_CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 ]]; then
    source "${OVERLAY_CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
set -eu

if [[ $ENV_RC -ne 0 ]]; then
    echo "ERROR: Environment setup failed rc=${ENV_RC}" >&2
    cp -f "$WORK_ROOT/env.log" "${OUTPUT_DIR}/failed_env.log" || true
    exit "$ENV_RC"
fi

RUNNER="${REPO_ROOT}/configs/stage11_muon_gun_sim.py"
HITS_FILE="${WORK_ROOT}/sim/${SHARD_ID}.HITS.pool.root"
RDO_FILE="${WORK_ROOT}/digi/${SHARD_ID}.RDO.pool.root"
PLANE_CSV="${WORK_ROOT}/sim/plane_truth.csv"
SENSOR_CSV="${WORK_ROOT}/sim/sensor_truth.csv"

T0=$(date +%s)

# Step 1: Full FASERNU-04 Geant4 Simulation with local-truth plane + sensor logging
echo "[$(date -u +%FT%TZ)] Step 1/4: G4 simulation..."
(
    cd "$WORK_ROOT/sim"
    python3 "$RUNNER" simulate \
        --pdg "$PDG" \
        --p-gev "$P_GEV" \
        --events "$EVENTS" \
        --seed "$SEED" \
        --run-number "$RUN_NUMBER" \
        --gun-z-mm "$GUN_Z_MM" \
        --radius-mm "$RADIUS_MM" \
        --theta-half-rad "$THETA_HALF_RAD" \
        --output "$HITS_FILE" \
        --plane-truth-csv "$PLANE_CSV" \
        --sensor-truth-csv "$SENSOR_CSV" \
        --meta-json "${WORK_ROOT}/sim_meta.json" \
        > "$WORK_ROOT/sim.log" 2>&1
) || {
    echo "ERROR: Simulation failed" >&2
    tail -n 80 "$WORK_ROOT/sim.log" >&2 || true
    cp -f "$WORK_ROOT/sim.log" "${OUTPUT_DIR}/failed_sim.log" || true
    exit 11
}

# Step 2: SCT Digitization
echo "[$(date -u +%FT%TZ)] Step 2/4: Digitization..."
(
    cd "$WORK_ROOT/digi"
    python3 "$RUNNER" digitize \
        --input "$HITS_FILE" \
        --output "$RDO_FILE" \
        --events "$EVENTS" \
        --meta-json "${WORK_ROOT}/digi_meta.json" \
        > "$WORK_ROOT/digi.log" 2>&1
) || {
    echo "ERROR: Digitization failed" >&2
    tail -n 80 "$WORK_ROOT/digi.log" >&2 || true
    cp -f "$WORK_ROOT/digi.log" "${OUTPUT_DIR}/failed_digi.log" || true
    exit 12
}
# Immediately delete large intermediate HITS file on scratch!
rm -f "$HITS_FILE"

# Step 3: Multi-arm Reconstruction (R0_rot_only, R7_all_stage09, R7_eloss_off)
echo "[$(date -u +%FT%TZ)] Step 3/4: Reconstruction (R0, R7, R7_eloss_off)..."
(
    cd "$WORK_ROOT/reco"
    python3 "$RUNNER" reconstruct \
        --input "$RDO_FILE" \
        --output-dir "$WORK_ROOT/reco" \
        --events "$EVENTS" \
        --rotated-material-map "$ROTATED_MATERIAL_MAP" \
        --meta-json "${WORK_ROOT}/reco_meta.json" \
        > "$WORK_ROOT/reco.log" 2>&1
) || {
    echo "ERROR: Reconstruction failed" >&2
    tail -n 80 "$WORK_ROOT/reco.log" >&2 || true
    cp -f "$WORK_ROOT/reco.log" "${OUTPUT_DIR}/failed_reco.log" || true
    exit 13
}
# Immediately delete large intermediate RDO file on scratch!
rm -f "$RDO_FILE"

# Step 4: Compact worker-side reduction -> EOS
echo "[$(date -u +%FT%TZ)] Step 4/4: Compact reduction..."
python3 "$RUNNER" reduce \
    --shard-id "$SHARD_ID" \
    --pdg "$PDG" \
    --p-gev "$P_GEV" \
    --seed "$SEED" \
    --events "$EVENTS" \
    --plane-truth-csv "$PLANE_CSV" \
    --sensor-truth-csv "$SENSOR_CSV" \
    --reco-dir "$WORK_ROOT/reco" \
    --output-dir "$WORK_ROOT/out_local" \
    > "$WORK_ROOT/reduce.log" 2>&1 || {
    echo "ERROR: Reduction failed" >&2
    tail -n 80 "$WORK_ROOT/reduce.log" >&2 || true
    cp -f "$WORK_ROOT/reduce.log" "${OUTPUT_DIR}/failed_reduce.log" || true
    exit 14
}

# Atomically publish compact results to EOS
cp -f "${WORK_ROOT}/out_local/events_compact.json.gz" "${COMPACT_GZ}.tmp"
mv -f "${COMPACT_GZ}.tmp" "${COMPACT_GZ}"
cp -f "${WORK_ROOT}/out_local/summary.json" "${SUMMARY_JSON}.tmp"
mv -f "${SUMMARY_JSON}.tmp" "${SUMMARY_JSON}"
cp -f "${WORK_ROOT}/sim_meta.json" "${OUTPUT_DIR}/sim_meta.json" 2>/dev/null || true

T1=$(date +%s)
echo "[$(date -u +%FT%TZ)] Finished ${SHARD_ID} in $((T1 - T0))s -> ${COMPACT_GZ}"
