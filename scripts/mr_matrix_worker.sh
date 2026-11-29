#!/usr/bin/env bash
set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"

export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 CCACHE_DISABLE=1

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-$PWD}/work_mr_matrix_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/env_setup" "$WORK_ROOT/reco" "$WORK_ROOT/reduce"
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
def add(k, v):
    lines.append(f"{k}={shlex.quote(str(v))}")
add("TASK_ID", t["task_id"])
add("TASK_KIND", t["task_kind"])
add("DATASET_ID", t.get("dataset_id", ""))
add("FILE_ID", t.get("file_id", t.get("dataset_id", "f00")))
add("INPUT_FILE", t["input_file"])
add("OUT_DIR", t["output_dir"])
add("CALYPSO_SRC", t["calypso_source"])
add("CALYPSO_RUN", t["calypso_run"])
add("OVERLAY_CALYPSO_RUN", t.get("overlay_calypso_run", ""))
add("CALYPSO_COMMIT", t.get("calypso_commit", "unknown"))
add("RUNNER_SCRIPT", t["runner_script"])
add("REDUCE_BIN", t.get("reduce_bin", ""))
add("ACTS_TO_FASER_BIN", t.get("acts_to_faser_bin", ""))
add("GEOM", t["geom"])
add("COND_TAG", t["cond_tag"])
add("NTP_GEOM", t.get("ntp_geom", ""))
add("NTP_COND", t.get("ntp_cond", ""))
add("TRACKING_MODE", t.get("tracking_mode", "3station_forward"))
add("GEOMETRY_ROTATION", "1" if t.get("geometry_rotation") else "0")
add("UNROT_MAT", t.get("unrotated_material_map", ""))
add("ROT_MAT", t.get("rotated_material_map", ""))
add("SKIP_EVENTS", t.get("skip_events", 0))
add("NEVENTS", t.get("nevents", -1))
add("ABS_PDG", t.get("abs_pdg", 13))
add("ARM_ID", t.get("arm_id", ""))
add("ARM_IDS_CSV", ",".join(t.get("arm_ids", [])))
add("SAVE_ARM_IDS_CSV", ",".join(t.get("save_arm_ids", t.get("arm_ids", []))))
add("REF_ARM_ID", t.get("ref_arm_id", ""))
add("SINGLE_ARM_MODE", "1" if t.get("single_arm_mode") else "0")
add("WRITE_STATES", "1" if t.get("write_states") else "0")
add("WRITE_SEEDS", "1" if t.get("write_seeds") else "0")
add("WRITE_MEAS", "1" if t.get("write_measurements") else "0")
add("IS_MC", "1" if t.get("is_mc", True) else "0")
add("POS_BIN", t.get("pos_bin", ""))
add("NEG_BIN", t.get("neg_bin", ""))
add("TIMING_PRESET", t.get("timing_preset", "data_default"))
add("INPUT_TYPE", t.get("input_type", "raw"))
add("RECO_DRIVER", t.get("reco_driver", "auto"))
add("UNBLIND", "1" if t.get("unblind") else "0")
add("ALLOW_NTUPLE_ONLY_ARM", "1" if t.get("allow_ntuple_only_arm") else "0")
add("OUTPUT_NTUPLE", t.get("output_ntuple", ""))
add("OUTPUT_PHYS", t.get("output_phys", ""))
add("UNROT_ARMS_CSV", ",".join(t.get("unrot_arm_ids", [])))
add("ROT_ARMS_CSV", ",".join(t.get("rot_arm_ids", [])))
add("CROSS_PAIRS_CSV", ",".join(f"{a}:{b}" for a, b in t.get("cross_pairs", [])))
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
source "$TASK_ENV_FILE"

mkdir -p "$OUT_DIR"
SUMMARY_JSON="${OUT_DIR}/summary.json"

# Idempotent completion check
if [[ -s "$SUMMARY_JSON" ]]; then
    ALREADY_OK=$(python3 - "$TASKS_JSON" "$TASK_INDEX" "$SUMMARY_JSON" <<'PY'
import json, sys
from pathlib import Path
t = json.loads(open(sys.argv[1]).read())[int(sys.argv[2])]
try:
    s = json.loads(Path(sys.argv[3]).read_text())
    ok = (s.get("status") == "ok") and all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in t.get("expected_outputs", []))
    print("yes" if ok else "no")
except Exception:
    print("no")
PY
)
    if [[ "$ALREADY_OK" == "yes" ]]; then
        echo "[$(date -u +%FT%TZ)] Task ${TASK_ID} already completed; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] Starting ${TASK_ID} (kind=${TASK_KIND}) on $(hostname -f)"

# Stage small local files (<= 2.2 GB) into scratch; stream larger files
INPUT_BYTES=$(stat -c%s "$INPUT_FILE" 2>/dev/null || echo 0)
STAGE_MODE="stream"
INPUT_ARG="$INPUT_FILE"
if [[ "$INPUT_BYTES" -gt 0 && "$INPUT_BYTES" -le 2362232012 ]]; then
    LOCAL_IN="${WORK_ROOT}/input_staged$(basename "$INPUT_FILE")"
    if cp -f "$INPUT_FILE" "$LOCAL_IN" && [[ -s "$LOCAL_IN" ]]; then
        INPUT_ARG="$LOCAL_IN"
        STAGE_MODE="local_cp"
    else
        rm -f "$LOCAL_IN"
        INPUT_ARG="root://eospublic.cern.ch/${INPUT_FILE}"
        STAGE_MODE="xrootd_fallback"
    fi
elif [[ ! -r "$INPUT_FILE" ]]; then
    INPUT_ARG="root://eospublic.cern.ch/${INPUT_FILE}"
    STAGE_MODE="xrootd_stream"
fi

# Athena 24.0.41 + Calypso base (+ optional Tier-2 overlay) environment setup
set +eu
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "$WORK_ROOT/env_setup"
source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$WORK_ROOT/env.log" 2>&1
ENV_RC=$?
if [[ $ENV_RC -eq 0 ]]; then
    if [[ -f "${CALYPSO_SRC}/asetup.faser" ]]; then
        source "${AtlasSetup}/scripts/asetup.sh" --input="${CALYPSO_SRC}/asetup.faser" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    else
        source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    fi
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 && -f "${CALYPSO_RUN}/setup.sh" ]]; then
    source "${CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 && -n "$OVERLAY_CALYPSO_RUN" && -f "${OVERLAY_CALYPSO_RUN}/setup.sh" ]]; then
    source "${OVERLAY_CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
set -eu

if [[ $ENV_RC -ne 0 ]]; then
    echo "ERROR: Environment setup failed rc=${ENV_RC}" >&2
    cp -f "$WORK_ROOT/env.log" "${OUT_DIR}/failed_env.log" 2>/dev/null || true
    exit "$ENV_RC"
fi

# Ensure frozen_code parent imports resolve cleanly
FROZEN_CODE_DIR="$(dirname "$RUNNER_SCRIPT")"
mkdir -p "$WORK_ROOT/pypkg/configs"
cp -f "$FROZEN_CODE_DIR"/*.py "$FROZEN_CODE_DIR"/*.json "$WORK_ROOT/pypkg/configs/" 2>/dev/null || true
export PYTHONPATH="${WORK_ROOT}/pypkg:${PYTHONPATH:-}"
export FASER_CALYPSO_GIT_SHA="$CALYPSO_COMMIT"

T0=$(date +%s)
RC_RECO=0
RC_REDUCE=0

if [[ "$TASK_KIND" == "mc_tracking" ]]; then
    RECO_CMD=(
        python3 "$WORK_ROOT/pypkg/configs/matrix_tracking_runner.py"
        "$INPUT_ARG"
        --output-dir "$WORK_ROOT/reco"
        --geom "$GEOM"
        --cond "$COND_TAG"
        --tracking-mode "$TRACKING_MODE"
        --abs-pdg "$ABS_PDG"
        --unrotated-material-map "$UNROT_MAT"
        --rotated-material-map "$ROT_MAT"
        --skip "$SKIP_EVENTS"
        --nevents "$NEVENTS"
        --write-summary 1
        --write-states "$WRITE_STATES"
        --write-seeds "$WRITE_SEEDS"
        --write-measurements "$WRITE_MEAS"
        --calypso-git-sha "$CALYPSO_COMMIT"
    )
    if [[ "$IS_MC" == "0" ]]; then
        RECO_CMD+=(--is-data)
    fi
    if [[ "$SINGLE_ARM_MODE" == "1" ]]; then
        RECO_CMD+=(--single-arm "$ARM_IDS_CSV")
    else
        RECO_CMD+=(--arms "$ARM_IDS_CSV")
    fi

    set +e
    ( cd "$WORK_ROOT/reco" && /usr/bin/time -v -o "$WORK_ROOT/reco.time" "${RECO_CMD[@]}" > "$WORK_ROOT/reco.log" 2>&1 )
    RC_RECO=$?
    set -e

    if [[ $RC_RECO -eq 0 ]]; then
        IFS=',' read -r -a SAVE_ARR <<< "$SAVE_ARM_IDS_CSV"
        REF_SUM_ROOT=""
        if [[ -n "$REF_ARM_ID" && -s "$WORK_ROOT/reco/${REF_ARM_ID}_summary.root" ]]; then
            REF_SUM_ROOT="$WORK_ROOT/reco/${REF_ARM_ID}_summary.root"
        fi
        IS_DATA_FLAG="0"
        if [[ "$IS_MC" == "0" ]]; then
            IS_DATA_FLAG="1"
        fi
        for AID in "${SAVE_ARR[@]}"; do
            SUM_ROOT="$WORK_ROOT/reco/${AID}_summary.root"
            OUT_JSON_LOCAL="$WORK_ROOT/reduce/${AID}_metrics.json"
            RED_CMD=(
                "$REDUCE_BIN"
                --summary-root "$SUM_ROOT"
                --output-json "$OUT_JSON_LOCAL"
                --dataset-id "$DATASET_ID"
                --file-id "$FILE_ID"
                --arm-id "$AID"
                --skip-events "$SKIP_EVENTS"
                --expected-events "$NEVENTS"
                --is-data "$IS_DATA_FLAG"
                --geometry-rotation "$GEOMETRY_ROTATION"
                --threads 1
            )
            if [[ "$WRITE_STATES" == "1" && -s "$WORK_ROOT/reco/${AID}_states.root" ]]; then
                RED_CMD+=(--states-root "$WORK_ROOT/reco/${AID}_states.root")
            fi
            if [[ "$WRITE_SEEDS" == "1" && -s "$WORK_ROOT/reco/${AID}_seeds.root" ]]; then
                RED_CMD+=(--seed-root "$WORK_ROOT/reco/${AID}_seeds.root")
            fi
            if [[ -n "$REF_SUM_ROOT" && "$AID" != "$REF_ARM_ID" ]]; then
                RED_CMD+=(--mode paired --ref-summary-root "$REF_SUM_ROOT" --ref-arm-id "$REF_ARM_ID" --ref-geometry-rotation "$GEOMETRY_ROTATION")
            else
                RED_CMD+=(--mode single)
            fi
            set +e
            "${RED_CMD[@]}" >> "$WORK_ROOT/reduce.log" 2>&1
            RC_ONE=$?
            set -e
            if [[ $RC_ONE -ne 0 || ! -s "$OUT_JSON_LOCAL" ]]; then
                RC_REDUCE=$RC_ONE
                break
            fi
            cp -f "$OUT_JSON_LOCAL" "${OUT_DIR}/${AID}_metrics.json.tmp"
            mv -f "${OUT_DIR}/${AID}_metrics.json.tmp" "${OUT_DIR}/${AID}_metrics.json"
        done
    fi
    # Delete bulky scratch ROOTs immediately
    rm -f "$WORK_ROOT/reco"/*.root
    cp -f "$WORK_ROOT/reco/run_manifest.json" "${OUT_DIR}/run_manifest.json" 2>/dev/null || true

elif [[ "$TASK_KIND" == "cross_frame_pair" ]]; then
    mkdir -p "$WORK_ROOT/reco_unrot" "$WORK_ROOT/reco_rot"
    COMMON_ARGS=(
        "$INPUT_ARG"
        --geom "$GEOM"
        --cond "$COND_TAG"
        --tracking-mode "$TRACKING_MODE"
        --abs-pdg "$ABS_PDG"
        --unrotated-material-map "$UNROT_MAT"
        --rotated-material-map "$ROT_MAT"
        --skip "$SKIP_EVENTS"
        --nevents "$NEVENTS"
        --write-summary 1
        --write-states 0
        --write-seeds 0
        --write-measurements "$WRITE_MEAS"
        --calypso-git-sha "$CALYPSO_COMMIT"
    )
    if [[ "$IS_MC" == "0" ]]; then
        COMMON_ARGS+=(--is-data)
    fi
    set +e
    ( cd "$WORK_ROOT/reco_unrot" && /usr/bin/time -v -o "$WORK_ROOT/reco.time" python3 "$WORK_ROOT/pypkg/configs/matrix_tracking_runner.py" "${COMMON_ARGS[@]}" --output-dir "$WORK_ROOT/reco_unrot" --arms "$UNROT_ARMS_CSV" > "$WORK_ROOT/reco.log" 2>&1 )
    RC_RECO=$?
    if [[ $RC_RECO -eq 0 ]]; then
        ( cd "$WORK_ROOT/reco_rot" && python3 "$WORK_ROOT/pypkg/configs/matrix_tracking_runner.py" "${COMMON_ARGS[@]}" --output-dir "$WORK_ROOT/reco_rot" --arms "$ROT_ARMS_CSV" >> "$WORK_ROOT/reco.log" 2>&1 )
        RC_RECO=$?
    fi
    set -e

    if [[ $RC_RECO -eq 0 ]]; then
        IS_DATA_FLAG="0"
        if [[ "$IS_MC" == "0" ]]; then
            IS_DATA_FLAG="1"
        fi
        IFS=',' read -r -a PAIR_ARR <<< "$CROSS_PAIRS_CSV"
        for SPEC in "${PAIR_ARR[@]}"; do
            REF_A="${SPEC%%:*}"
            TST_A="${SPEC##*:}"
            if [[ -s "$WORK_ROOT/reco_unrot/${REF_A}_summary.root" ]]; then
                REF_ROOT="$WORK_ROOT/reco_unrot/${REF_A}_summary.root"
                REF_ROT="0"
            else
                REF_ROOT="$WORK_ROOT/reco_rot/${REF_A}_summary.root"
                REF_ROT="1"
            fi
            if [[ -s "$WORK_ROOT/reco_rot/${TST_A}_summary.root" ]]; then
                TST_ROOT="$WORK_ROOT/reco_rot/${TST_A}_summary.root"
                TST_ROT="1"
            else
                TST_ROOT="$WORK_ROOT/reco_unrot/${TST_A}_summary.root"
                TST_ROT="0"
            fi
            PAIR_TAG="${REF_A}_vs_${TST_A}"
            OUT_JSON_LOCAL="$WORK_ROOT/reduce/${PAIR_TAG}_metrics.json"
            set +e
            "$REDUCE_BIN" \
                --mode paired \
                --summary-root "$TST_ROOT" \
                --ref-summary-root "$REF_ROOT" \
                --output-json "$OUT_JSON_LOCAL" \
                --dataset-id "$DATASET_ID" \
                --file-id "$FILE_ID" \
                --arm-id "$TST_A" \
                --ref-arm-id "$REF_A" \
                --skip-events "$SKIP_EVENTS" \
                --expected-events "$NEVENTS" \
                --is-data "$IS_DATA_FLAG" \
                --geometry-rotation "$TST_ROT" \
                --ref-geometry-rotation "$REF_ROT" \
                --threads 1 >> "$WORK_ROOT/reduce.log" 2>&1
            RC_ONE=$?
            set -e
            if [[ $RC_ONE -ne 0 || ! -s "$OUT_JSON_LOCAL" ]]; then
                RC_REDUCE=$RC_ONE
                break
            fi
            cp -f "$OUT_JSON_LOCAL" "${OUT_DIR}/${PAIR_TAG}_metrics.json.tmp"
            mv -f "${OUT_DIR}/${PAIR_TAG}_metrics.json.tmp" "${OUT_DIR}/${PAIR_TAG}_metrics.json"
        done
    fi
    rm -f "$WORK_ROOT/reco_unrot"/*.root "$WORK_ROOT/reco_rot"/*.root
    cp -f "$WORK_ROOT/reco_rot/run_manifest.json" "${OUT_DIR}/run_manifest_rot.json" 2>/dev/null || true
    cp -f "$WORK_ROOT/reco_unrot/run_manifest.json" "${OUT_DIR}/run_manifest_unrot.json" 2>/dev/null || true

elif [[ "$TASK_KIND" == "overlay" ]]; then
    OV_LOCAL="$WORK_ROOT/reduce/out_nt.root"
    OV_CMD=(
        python3 "$WORK_ROOT/pypkg/configs/matrix_overlay_runner.py"
        "$INPUT_ARG"
        --arm "$ARM_ID"
        --output "$OV_LOCAL"
        --manifest "${OUT_DIR}/run_manifest.json"
        --acts-to-faser-bin "$ACTS_TO_FASER_BIN"
        --geom "$GEOM"
        --cond "$COND_TAG"
        --dataset "$DATASET_ID"
        --pos-bin "$POS_BIN"
        --neg-bin "$NEG_BIN"
        --unrotated-material-map "$UNROT_MAT"
        --rotated-material-map "$ROT_MAT"
        --nevents "$NEVENTS"
        --calypso-git-sha "$CALYPSO_COMMIT"
    )
    if [[ "$IS_MC" == "1" ]]; then
        OV_CMD+=(--isMC)
    fi
    set +e
    ( cd "$WORK_ROOT/reco" && /usr/bin/time -v -o "$WORK_ROOT/reco.time" "${OV_CMD[@]}" > "$WORK_ROOT/reco.log" 2>&1 )
    RC_RECO=$?
    set -e
    if [[ $RC_RECO -eq 0 && -s "$OV_LOCAL" ]]; then
        cp -f "$OV_LOCAL" "${OUTPUT_NTUPLE}.tmp"
        mv -f "${OUTPUT_NTUPLE}.tmp" "$OUTPUT_NTUPLE"
    fi

elif [[ "$TASK_KIND" == "real_data" ]]; then
    PHYS_LOCAL="$WORK_ROOT/reduce/out_phys.root"
    RECO_PY="$(command -v faser_reco.py 2>/dev/null || true)"
    if [[ -z "$RECO_PY" || ! -f "$RECO_PY" ]]; then
        RECO_PY="${CALYPSO_SRC}/Control/CalypsoExample/Reconstruction/scripts/faser_reco.py"
    fi
    NTP_PY="$(command -v faser_ntuple_maker.py 2>/dev/null || true)"
    if [[ -z "$NTP_PY" || ! -f "$NTP_PY" ]]; then
        NTP_PY="${CALYPSO_SRC}/PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py"
    fi
    RD_CMD=(
        python3 "$WORK_ROOT/pypkg/configs/matrix_realdata_runner.py"
        "$INPUT_ARG"
        --input-type "$INPUT_TYPE"
        --reco-driver "$RECO_DRIVER"
        --arm "$ARM_ID"
        --output-phys "$PHYS_LOCAL"
        --manifest "${OUT_DIR}/run_manifest.json"
        --reco-script "$RECO_PY"
        --ntuple-script "$NTP_PY"
        --geom "$GEOM"
        --cond "$COND_TAG"
        --timing-preset "$TIMING_PRESET"
        --tracking-mode "$TRACKING_MODE"
        --nevents "$NEVENTS"
        --unrotated-material-map "$UNROT_MAT"
        --rotated-material-map "$ROT_MAT"
        --calypso-git-sha "$CALYPSO_COMMIT"
    )
    if [[ -n "$NTP_GEOM" ]]; then
        RD_CMD+=(--ntp-geom "$NTP_GEOM")
    fi
    if [[ -n "$NTP_COND" ]]; then
        RD_CMD+=(--ntp-cond "$NTP_COND")
    fi
    if [[ "$IS_MC" == "1" ]]; then
        RD_CMD+=(--isMC)
    fi
    if [[ "$UNBLIND" == "1" ]]; then
        RD_CMD+=(--unblind)
    fi
    if [[ "$ALLOW_NTUPLE_ONLY_ARM" == "1" ]]; then
        RD_CMD+=(--allow-ntuple-only-arm)
    fi
    set +e
    ( cd "$WORK_ROOT/reco" && /usr/bin/time -v -o "$WORK_ROOT/reco.time" "${RD_CMD[@]}" > "$WORK_ROOT/reco.log" 2>&1 )
    RC_RECO=$?
    set -e
    if [[ $RC_RECO -eq 0 && -s "$PHYS_LOCAL" ]]; then
        cp -f "$PHYS_LOCAL" "${OUTPUT_PHYS}.tmp"
        mv -f "${OUTPUT_PHYS}.tmp" "$OUTPUT_PHYS"
    fi
else
    echo "ERROR: Unknown TASK_KIND=${TASK_KIND}" >&2
    exit 2
fi

T1=$(date +%s)
WALL_S=$((T1 - T0))

if [[ $RC_RECO -ne 0 || $RC_REDUCE -ne 0 ]]; then
    echo "FAILED ${TASK_ID}: rc_reco=${RC_RECO} rc_reduce=${RC_REDUCE} wall=${WALL_S}s" >&2
    cp -f "$WORK_ROOT/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    cp -f "$WORK_ROOT/reduce.log" "${OUT_DIR}/failed_reduce.log" 2>/dev/null || true
    exit 1
fi

python3 - "$SUMMARY_JSON" "$TASK_ID" "$TASK_KIND" "$STAGE_MODE" "$WALL_S" "$WORK_ROOT/reco.time" <<'PY'
import datetime, json, re, socket, sys
from pathlib import Path
summary_p, tid, kind, stage_mode, wall_s, time_p = sys.argv[1:7]
rss = None
if Path(time_p).is_file():
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", Path(time_p).read_text(errors="replace"))
    if m:
        rss = int(m.group(1))
doc = {
    "status": "ok",
    "task_id": tid,
    "task_kind": kind,
    "stage_mode": stage_mode,
    "wall_s": int(wall_s),
    "peak_rss_kb": rss,
    "hostname": socket.getfqdn(),
    "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
tmp = Path(summary_p + ".tmp")
tmp.write_text(json.dumps(doc, indent=2) + "\n")
tmp.replace(Path(summary_p))
PY

echo "[$(date -u +%FT%TZ)] Completed ${TASK_ID} cleanly in ${WALL_S}s"
