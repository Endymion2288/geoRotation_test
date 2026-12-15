#!/usr/bin/env bash
# Stage 16 High-CPU-Utilization 4-Core HTCondor Worker for Private Gun Studies
# (10x Muons 3ST+4ST, 10x Electrons 3ST, and 4ST Electron Pb-Absorption Canary).
#
# Execution Flow:
#   1. Parse task spec from AFS tasks.json[task_index]; idempotent skip if already ok.
#   2. Launch N_SUBCHUNKS (default 4) parallel single-core subchunks across N_CPUS (4)
#      cores via Python process-group coordinator (`start_new_session=True`, two-pass
#      `finished_slots`/`next_active`, `os.killpg` SIGTERM->5s->SIGKILL on failure,
#      POSIX signal exit `128 - rc`).
#   3. Inside each isolated `$WORK_TMP/sub_<c>/`:
#        a) Pristine Stage 16 overlay subshell (`TIER3_CALYPSO_RUN` + `CALYPSO_OVERLAY_RUN`):
#             simulate -> digitize -> rm HITS -> reco(rotated) -> reco(unrotated)
#        b) [3st mode ONLY] Pristine unmodified `base_9efc808c` subshell (zero overlay
#           LD_LIBRARY_PATH / PYTHONPATH / DATAPATH / CALIBPATH contamination!):
#             reco(official_master)
#        c) Immediately delete scratch RDO + temp/env dirs.
#   4. Reduce all N_SUBCHUNKS in one C++17 `stage16_gun_reduce` pass under pristine LCG_107
#      -> Zstd-9 `gun_compact.root` + atomic `summary.json` enriched with CPU telemetry.
#   5. Atomically publish `gun_compact.root` FIRST, then `summary.json` LAST to EOS;
#      `trap cleanup EXIT` deletes `$WORK_TMP`.
set -euo pipefail

DEFAULT_OVERLAY_RUN="/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix/run"
CLI_OVERLAY_RUN=""

POSITIONAL=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --calypso-overlay-run)
            if [[ $# -lt 2 ]]; then
                echo "ERROR: --calypso-overlay-run requires a path argument" >&2
                exit 2
            fi
            CLI_OVERLAY_RUN="$2"
            shift 2
            ;;
        *)
            POSITIONAL+=("$1")
            shift
            ;;
    esac
done
set -- "${POSITIONAL[@]}"

if [[ $# -lt 2 ]]; then
    echo "Usage: $0 [--calypso-overlay-run <path>] <tasks_json> <task_index>" >&2
    exit 2
fi

TASKS_JSON="$1"
TASK_INDEX="$2"

# Single-threaded BLAS/OpenMP inside every single-core Athena/ROOT worker process
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export CCACHE_DISABLE=1

SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"
WORK_TMP="${SCRATCH_BASE}/work_s16_gun_${TASK_INDEX}_$$"
mkdir -p "$WORK_TMP"

cleanup() {
    cd / 2>/dev/null || true
    rm -rf "$WORK_TMP"
}
trap cleanup EXIT

TASK_ENV_FILE="$WORK_TMP/task_env.sh"
TASK_SUBCHUNKS_JSON="$WORK_TMP/task_subchunks.json"
python3 - "$TASKS_JSON" "$TASK_INDEX" "$TASK_ENV_FILE" "$TASK_SUBCHUNKS_JSON" "$CLI_OVERLAY_RUN" "$DEFAULT_OVERLAY_RUN" <<'PY'
import json
import shlex
import sys
from pathlib import Path

tasks = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
idx = int(sys.argv[2])
if idx < 0 or idx >= len(tasks):
    raise SystemExit(f"ERROR: task_index={idx} out of range (len={len(tasks)})")
t = tasks[idx]
cli_overlay = sys.argv[5].strip()
default_overlay = sys.argv[6].strip()

required_keys = [
    "task_id",
    "batch_id",
    "shard_id",
    "scan_mode",
    "pdg",
    "n_events",
    "n_subchunks",
    "cpus",
    "output_dir",
    "arms",
    "gun_runner_py",
    "base_calypso_run",
    "tier3_calypso_run",
    "asetup_faser",
    "reduce_bin",
    "lcg_setup",
    "subchunks",
]
for k in required_keys:
    if k not in t:
        raise SystemExit(f"ERROR: missing required task key {k!r} in task_index={idx}")

overlay_run = cli_overlay or str(t.get("calypso_overlay_run") or "").strip() or default_overlay
scan_mode = str(t["scan_mode"]).strip()
if scan_mode not in ("3st", "4st"):
    raise SystemExit(f"ERROR: invalid scan_mode={scan_mode!r}")

run_official_master = 1 if (scan_mode == "3st" and bool(t.get("run_official_master", True))) else 0
if scan_mode == "4st" and run_official_master:
    raise SystemExit("ERROR: official_master is strictly forbidden in 4st mode")

arms = t["arms"]
arms_csv = ",".join(arms) if isinstance(arms, list) else str(arms)

env_map = {
    "TASK_ID": str(t["task_id"]),
    "BATCH_ID": str(t["batch_id"]),
    "SHARD_ID": str(t["shard_id"]),
    "SCAN_MODE": scan_mode,
    "PDG": str(t["pdg"]),
    "EXPECTED_ABS_PDG": str(abs(int(t["pdg"]))),
    "N_EVENTS": str(t["n_events"]),
    "N_SUBCHUNKS": str(t["n_subchunks"]),
    "CPUS": str(t["cpus"]),
    "OUTPUT_DIR": str(t["output_dir"]),
    "ARMS_CSV": arms_csv,
    "GUN_RUNNER_PY": str(t["gun_runner_py"]),
    "BASE_CALYPSO_RUN": str(t["base_calypso_run"]),
    "TIER3_CALYPSO_RUN": str(t["tier3_calypso_run"]),
    "CALYPSO_OVERLAY_RUN": overlay_run,
    "CALYPSO_GIT_SHA": str(t.get("calypso_git_sha", "unknown")),
    "MASTER_GIT_SHA": str(t.get("master_git_sha", "9efc808c")),
    "ASETUP_FASER": str(t["asetup_faser"]),
    "REDUCE_BIN": str(t["reduce_bin"]),
    "LCG_SETUP": str(t["lcg_setup"]),
    "RUN_OFFICIAL_MASTER": str(run_official_master),
    "RADIUS_MM": str(t.get("radius_mm", 85.0)),
    "THETA_HALF_RAD": str(t.get("theta_half_rad", 0.002)),
    "TIMEOUT_S": str(t.get("timeout_s", 0) or 0),
}

lines = [f"{k}={shlex.quote(v)}" for k, v in env_map.items()]
Path(sys.argv[3]).write_text("\n".join(lines) + "\n", encoding="utf-8")
Path(sys.argv[4]).write_text(json.dumps(t["subchunks"], indent=2) + "\n", encoding="utf-8")
PY
# shellcheck disable=SC1090
source "$TASK_ENV_FILE"

mkdir -p "$OUTPUT_DIR"
SUMMARY_JSON="${OUTPUT_DIR}/summary.json"
COMPACT_ROOT="${OUTPUT_DIR}/gun_compact.root"

# Idempotent completion check
if [[ -s "$SUMMARY_JSON" && -s "$COMPACT_ROOT" ]]; then
    ALREADY_OK=$(python3 - "$TASKS_JSON" "$TASK_INDEX" "$SUMMARY_JSON" <<'PY'
import json
import sys
from pathlib import Path

t = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))[int(sys.argv[2])]
try:
    s = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
    expected = t.get("expected_outputs") or [
        str(Path(t["output_dir"]) / "summary.json"),
        str(Path(t["output_dir"]) / "gun_compact.root"),
    ]
    ok = (
        s.get("status") == "ok"
        and int(s.get("n_events", -1)) == int(t["n_events"])
        and all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in expected)
    )
    print("yes" if ok else "no")
except Exception:
    print("no")
PY
)
    if [[ "$ALREADY_OK" == "yes" ]]; then
        echo "[$(date -u +%FT%TZ)] Task ${TASK_ID} (${BATCH_ID}) already complete; skipping."
        exit 0
    fi
fi

JOB_T0=$(python3 -c "import time; print(f'{time.monotonic():.6f}')")
WORKER_HOST="$(hostname -f 2>/dev/null || hostname)"
echo "[$(date -u +%FT%TZ)] Start ${TASK_ID} (${BATCH_ID}) mode=${SCAN_MODE} pdg=${PDG} nev=${N_EVENTS} subchunks=${N_SUBCHUNKS} cpus=${CPUS} master=${RUN_OFFICIAL_MASTER} host=${WORKER_HOST}"

# Pre-flight verification of frozen software setups, runner script, and reducer binary
REQ_FILES=(
    "${TIER3_CALYPSO_RUN}/setup.sh"
    "${CALYPSO_OVERLAY_RUN}/setup.sh"
    "$GUN_RUNNER_PY"
    "$LCG_SETUP"
)
if [[ "$RUN_OFFICIAL_MASTER" -eq 1 ]]; then
    REQ_FILES+=("${BASE_CALYPSO_RUN}/setup.sh")
fi
for req_file in "${REQ_FILES[@]}"; do
    if [[ ! -r "$req_file" ]]; then
        echo "ERROR: Missing or unreadable required file: ${req_file}" >&2
        exit 3
    fi
done
if [[ ! -x "$REDUCE_BIN" ]]; then
    echo "ERROR: Missing or non-executable reduce binary: ${REDUCE_BIN}" >&2
    exit 3
fi

# ---------------------------------------------------------------------------
# Step 1: Single-Core Isolated Subchunk Runner Script
# ---------------------------------------------------------------------------
SUBCHUNK_SCRIPT="$WORK_TMP/run_subchunk.sh"
cat > "$SUBCHUNK_SCRIPT" <<'SUBEOF'
#!/usr/bin/env bash
set -euo pipefail

SUB_IDX="$1"
SCAN_MODE="$2"
BEAM_P_GEV="$3"
PDG="$4"
SUB_NEV="$5"
SUB_SEED="$6"
SUB_RUN="$7"
RUN_OFFICIAL_MASTER="$8"
WORK_TMP="$9"
GUN_RUNNER_PY="${10}"
BASE_CALYPSO_RUN="${11}"
TIER3_CALYPSO_RUN="${12}"
CALYPSO_OVERLAY_RUN="${13}"
ASETUP_FASER="${14}"
CALYPSO_GIT_SHA="${15}"
MASTER_GIT_SHA="${16}"
RADIUS_MM="${17}"
THETA_HALF_RAD="${18}"
TIMEOUT_S="${19}"

export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export CCACHE_DISABLE=1

ABS_PDG="${PDG#-}"
SUB_DIR="${WORK_TMP}/sub_${SUB_IDX}"
RECO_DIR="${SUB_DIR}/reco"
mkdir -p "$SUB_DIR/tmp" "$RECO_DIR" "$SUB_DIR/env_overlay" "$SUB_DIR/env_master"

HAS_GNU_TIME=0
if [[ -x /usr/bin/time ]]; then
    HAS_GNU_TIME=1
fi

run_step() {
    local time_file="$1"
    local log_file="$2"
    shift 2
    if [[ "$TIMEOUT_S" -gt 0 ]]; then
        if [[ "$HAS_GNU_TIME" -eq 1 ]]; then
            /usr/bin/time -v -o "$time_file" timeout --signal=TERM --kill-after=30 "$TIMEOUT_S" "$@" > "$log_file" 2>&1
        else
            timeout --signal=TERM --kill-after=30 "$TIMEOUT_S" "$@" > "$log_file" 2>&1
        fi
    else
        if [[ "$HAS_GNU_TIME" -eq 1 ]]; then
            /usr/bin/time -v -o "$time_file" "$@" > "$log_file" 2>&1
        else
            "$@" > "$log_file" 2>&1
        fi
    fi
}

# ---------------------------------------------------------------------------
# Phase A: Pristine Stage 16 Overlay Subshell (sim -> digi -> rm HITS -> rot -> unrot)
# ---------------------------------------------------------------------------
(
    export TMPDIR="$SUB_DIR/tmp"
    unset LD_LIBRARY_PATH PYTHONPATH CMAKE_PREFIX_PATH ATLAS_LOCAL_ROOT_BASE AtlasSetup \
          WorkDir_DIR Calypso_DIR Athena_DIR CALIBPATH DATAPATH \
          Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP \
          WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP \
          FASER_ACTS_MATERIAL_MAP FASER_ACTS_UNROTATED_MATERIAL_MAP \
          JOBOPTSEARCHPATH ROOT_INCLUDE_PATH XMLPATH \
          BASE_CALYPSO_RUN REQUIRE_CALYPSO_OVERLAY || true

    set --
    set +eu
    export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
    cd "$SUB_DIR/env_overlay"
    source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$SUB_DIR/env_overlay.log" 2>&1
    ENV_RC=$?
    if [[ $ENV_RC -eq 0 ]]; then
        if [[ -f "$ASETUP_FASER" ]]; then
            source "${AtlasSetup}/scripts/asetup.sh" --input="$ASETUP_FASER" Athena,24.0.41 >> "$SUB_DIR/env_overlay.log" 2>&1
        else
            export ATLAS_RELEASEDATA=/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData
            export ATLAS_POOLCOND_PATH=/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current
            source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 >> "$SUB_DIR/env_overlay.log" 2>&1
        fi
        ENV_RC=$?
    fi
    export ATLAS_RELEASEDATA="${ATLAS_RELEASEDATA:-/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData}"
    export ATLAS_POOLCOND_PATH="${ATLAS_POOLCOND_PATH:-/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current}"

    if [[ $ENV_RC -eq 0 ]]; then
        source "${TIER3_CALYPSO_RUN}/setup.sh" >> "$SUB_DIR/env_overlay.log" 2>&1
        ENV_RC=$?
    fi
    if [[ $ENV_RC -eq 0 ]]; then
        source "${CALYPSO_OVERLAY_RUN}/setup.sh" >> "$SUB_DIR/env_overlay.log" 2>&1
        ENV_RC=$?
    fi
    set -eu

    if [[ $ENV_RC -ne 0 ]]; then
        echo "ERROR: Stage 16 overlay env setup failed for sub_${SUB_IDX} rc=${ENV_RC}" >&2
        tail -n 40 "$SUB_DIR/env_overlay.log" >&2 || true
        exit "$ENV_RC"
    fi

    export REQUIRE_CALYPSO_OVERLAY=1
    export CALYPSO_OVERLAY_RUN="$CALYPSO_OVERLAY_RUN"

    # Strict overlay library & PYTHONPATH precedence audit
    python3 - "$CALYPSO_OVERLAY_RUN" <<'PY'
import os
import sys
from pathlib import Path

ov_run = sys.argv[1].rstrip("/")
ld_paths = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
py_paths = [p for p in os.environ.get("PYTHONPATH", "").split(":") if p]

def under_root(path_s: str, root_raw: str) -> bool:
    rp = os.path.realpath(path_s)
    rr = os.path.realpath(root_raw).rstrip("/")
    return path_s.startswith(root_raw + "/") or rp.startswith(rr + "/")

def find_first(search_dirs, rel_name: str) -> str:
    for d in search_dirs:
        cand = Path(d) / rel_name
        if cand.is_file():
            return str(cand)
    return ""

for lib in (
    "libFaserActsGeometry.so",
    "libFaserActsGeometryLib.so",
    "libFaserActsKalmanFilter.so",
):
    first = find_first(ld_paths, lib)
    if not first or not under_root(first, ov_run):
        raise SystemExit(
            f"ERROR: Stage 16 overlay lib precedence failed for {lib}: "
            f"first={first!r}, expected under {ov_run!r}"
        )

for mod_rel in (
    "FaserActsGeometry/ActsGeometryConfig.py",
    "FaserActsKalmanFilter/CKF2Config.py",
):
    first = find_first(py_paths, mod_rel)
    if not first or not under_root(first, ov_run):
        raise SystemExit(
            f"ERROR: Stage 16 overlay PYTHONPATH precedence failed for {mod_rel}: "
            f"first={first!r}, expected under {ov_run!r}"
        )
PY

    cd "$SUB_DIR"

    # 1) Simulate
    run_step "$SUB_DIR/sim.time" "$SUB_DIR/sim.log" \
        python3 "$GUN_RUNNER_PY" simulate \
        --scan-mode "$SCAN_MODE" \
        --p-gev "$BEAM_P_GEV" \
        --pdg "$PDG" \
        --events "$SUB_NEV" \
        --seed "$SUB_SEED" \
        --run-number "$SUB_RUN" \
        --radius-mm "$RADIUS_MM" \
        --theta-half-rad "$THETA_HALF_RAD" \
        --output "$SUB_DIR/hits.pool.root" \
        --calypso-git-sha "$CALYPSO_GIT_SHA"

    # 2) Digitize
    run_step "$SUB_DIR/digi.time" "$SUB_DIR/digi.log" \
        python3 "$GUN_RUNNER_PY" digitize \
        --input "$SUB_DIR/hits.pool.root" \
        --output "$SUB_DIR/rdo.pool.root" \
        --events "$SUB_NEV" \
        --calypso-git-sha "$CALYPSO_GIT_SHA"

    # Immediately delete HITS to keep scratch footprint minimal
    rm -f "$SUB_DIR/hits.pool.root"

    # 3) Reconstruct: rotated
    run_step "$SUB_DIR/reco_rotated.time" "$SUB_DIR/reco_rotated.log" \
        python3 "$GUN_RUNNER_PY" reconstruct \
        --frame rotated \
        --scan-mode "$SCAN_MODE" \
        --expected-abs-pdg "$ABS_PDG" \
        --input "$SUB_DIR/rdo.pool.root" \
        --output-dir "$RECO_DIR" \
        --events "$SUB_NEV" \
        --calypso-git-sha "$CALYPSO_GIT_SHA"

    grep -Fq "material-maps-fasernu04-complete-rotated-rowmajor.json" "$SUB_DIR/reco_rotated.log" || {
        echo "ERROR: sub_${SUB_IDX} reco_rotated.log missing material-maps-fasernu04-complete-rotated-rowmajor.json" >&2
        exit 11
    }

    # 4) Reconstruct: unrotated
    run_step "$SUB_DIR/reco_unrotated.time" "$SUB_DIR/reco_unrotated.log" \
        python3 "$GUN_RUNNER_PY" reconstruct \
        --frame unrotated \
        --scan-mode "$SCAN_MODE" \
        --expected-abs-pdg "$ABS_PDG" \
        --input "$SUB_DIR/rdo.pool.root" \
        --output-dir "$RECO_DIR" \
        --events "$SUB_NEV" \
        --calypso-git-sha "$CALYPSO_GIT_SHA"

    grep -Fq "material-maps-fasernu04-complete.json" "$SUB_DIR/reco_unrotated.log" || {
        echo "ERROR: sub_${SUB_IDX} reco_unrotated.log missing material-maps-fasernu04-complete.json" >&2
        exit 12
    }
    if grep -Fq "rotated-rowmajor" "$SUB_DIR/reco_unrotated.log"; then
        echo "ERROR: sub_${SUB_IDX} reco_unrotated.log unexpectedly mentions rotated-rowmajor" >&2
        exit 13
    fi
)

# ---------------------------------------------------------------------------
# Phase B: Pristine Unmodified `base_9efc808c` Subshell (3ST ONLY!)
# ---------------------------------------------------------------------------
if [[ "$RUN_OFFICIAL_MASTER" -eq 1 ]]; then
    if [[ "$SCAN_MODE" != "3st" ]]; then
        echo "ERROR: Refusing official_master in scan_mode=${SCAN_MODE}" >&2
        exit 14
    fi
    (
        export TMPDIR="$SUB_DIR/tmp"
        unset LD_LIBRARY_PATH PYTHONPATH CMAKE_PREFIX_PATH ATLAS_LOCAL_ROOT_BASE AtlasSetup \
              WorkDir_DIR Calypso_DIR Athena_DIR CALIBPATH DATAPATH \
              Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP \
              WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP \
              FASER_ACTS_MATERIAL_MAP FASER_ACTS_UNROTATED_MATERIAL_MAP \
              JOBOPTSEARCHPATH ROOT_INCLUDE_PATH XMLPATH \
              CALYPSO_OVERLAY_RUN REQUIRE_CALYPSO_OVERLAY || true

        set --
        set +eu
        export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
        cd "$SUB_DIR/env_master"
        source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$SUB_DIR/env_master.log" 2>&1
        ENV_RC=$?
        if [[ $ENV_RC -eq 0 ]]; then
            if [[ -f "$ASETUP_FASER" ]]; then
                source "${AtlasSetup}/scripts/asetup.sh" --input="$ASETUP_FASER" Athena,24.0.41 >> "$SUB_DIR/env_master.log" 2>&1
            else
                export ATLAS_RELEASEDATA=/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData
                export ATLAS_POOLCOND_PATH=/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current
                source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 >> "$SUB_DIR/env_master.log" 2>&1
            fi
            ENV_RC=$?
        fi
        export ATLAS_RELEASEDATA="${ATLAS_RELEASEDATA:-/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData}"
        export ATLAS_POOLCOND_PATH="${ATLAS_POOLCOND_PATH:-/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current}"

        if [[ $ENV_RC -eq 0 ]]; then
            source "${BASE_CALYPSO_RUN}/setup.sh" >> "$SUB_DIR/env_master.log" 2>&1
            ENV_RC=$?
        fi
        set -eu

        if [[ $ENV_RC -ne 0 ]]; then
            echo "ERROR: official_master env setup failed for sub_${SUB_IDX} rc=${ENV_RC}" >&2
            tail -n 40 "$SUB_DIR/env_master.log" >&2 || true
            exit "$ENV_RC"
        fi

        export BASE_CALYPSO_RUN="$BASE_CALYPSO_RUN"

        # Strict anti-contamination & base_9efc808c precedence audit
        python3 - "$BASE_CALYPSO_RUN" <<'PY'
import os
import sys
from pathlib import Path

base_run = sys.argv[1].rstrip("/")
ld_paths = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
py_paths = [p for p in os.environ.get("PYTHONPATH", "").split(":") if p]
data_paths = [p for p in os.environ.get("DATAPATH", "").split(":") if p]
calib_paths = [p for p in os.environ.get("CALIBPATH", "").split(":") if p]

def under_root(path_s: str, root_raw: str) -> bool:
    rp = os.path.realpath(path_s)
    rr = os.path.realpath(root_raw).rstrip("/")
    return path_s.startswith(root_raw + "/") or rp.startswith(rr + "/")

def find_first(search_dirs, rel_name: str) -> str:
    for d in search_dirs:
        cand = Path(d) / rel_name
        if cand.is_file():
            return str(cand)
    return ""

for p in ld_paths + py_paths + data_paths + calib_paths:
    low = p.lower()
    if any(tok in low for tok in ("feat_georotation", "exp_stage15", "exp_stage16")):
        raise SystemExit(
            f"ERROR: Contamination detected in official_master environment: {p!r}"
        )

for lib in (
    "libFaserActsGeometry.so",
    "libFaserActsGeometryLib.so",
    "libFaserActsKalmanFilter.so",
):
    first = find_first(ld_paths, lib)
    if not first or not under_root(first, base_run):
        raise SystemExit(
            f"ERROR: official_master lib precedence failed for {lib}: "
            f"first={first!r}, expected under {base_run!r}"
        )
PY

        cd "$SUB_DIR"

        run_step "$SUB_DIR/reco_official_master.time" "$SUB_DIR/reco_official_master.log" \
            python3 "$GUN_RUNNER_PY" reconstruct \
            --frame official_master \
            --scan-mode 3st \
            --expected-abs-pdg "$ABS_PDG" \
            --input "$SUB_DIR/rdo.pool.root" \
            --output-dir "$RECO_DIR" \
            --events "$SUB_NEV" \
            --calypso-git-sha "$MASTER_GIT_SHA"

        grep -Fq "material-maps-alma9.json" "$SUB_DIR/reco_official_master.log" || {
            echo "ERROR: sub_${SUB_IDX} reco_official_master.log missing material-maps-alma9.json" >&2
            exit 15
        }
        if grep -Eq "feat_georotation|exp_stage15|exp_stage16|material-maps-fasernu04" "$SUB_DIR/reco_official_master.log"; then
            echo "ERROR: sub_${SUB_IDX} reco_official_master.log shows overlay contamination" >&2
            exit 16
        fi
    )
fi

# Immediately remove scratch RDO & temporary env directories
rm -f "$SUB_DIR/rdo.pool.root" "$SUB_DIR"/PoolFileCatalog.xml*
rm -rf "$SUB_DIR/tmp" "$SUB_DIR/env_overlay" "$SUB_DIR/env_master"

if [[ ! -s "$RECO_DIR/truth_gun.json" ]]; then
    echo "ERROR: Missing or empty truth_gun.json in ${RECO_DIR}" >&2
    exit 17
fi
SUBEOF
chmod +x "$SUBCHUNK_SCRIPT"

# ---------------------------------------------------------------------------
# Step 2: Parallel 4-Core Process-Group Coordinator (`start_new_session=True`)
# ---------------------------------------------------------------------------
SUBCHUNK_MANIFEST="$WORK_TMP/subchunk_manifest.json"
python3 - \
    "$SUBCHUNK_SCRIPT" "$TASK_SUBCHUNKS_JSON" "$WORK_TMP" "$OUTPUT_DIR" "$SUBCHUNK_MANIFEST" \
    "$SCAN_MODE" "$CPUS" "$RUN_OFFICIAL_MASTER" \
    "$GUN_RUNNER_PY" "$BASE_CALYPSO_RUN" "$TIER3_CALYPSO_RUN" "$CALYPSO_OVERLAY_RUN" \
    "$ASETUP_FASER" "$CALYPSO_GIT_SHA" "$MASTER_GIT_SHA" \
    "$RADIUS_MM" "$THETA_HALF_RAD" "$TIMEOUT_S" <<'PY'
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

(
    subchunk_script,
    subchunks_json_s,
    work_tmp_s,
    out_dir_s,
    manifest_path_s,
    scan_mode,
    cpus_s,
    run_master_s,
    gun_runner_py,
    base_run,
    tier3_run,
    ov_run,
    asetup_faser,
    calypso_sha,
    master_sha,
    radius_mm,
    theta_half_rad,
    timeout_s,
) = sys.argv[1:]

work_tmp = Path(work_tmp_s)
out_dir = Path(out_dir_s)
n_cpus = max(1, int(cpus_s))
run_master = int(run_master_s)
subchunks = json.loads(Path(subchunks_json_s).read_text(encoding="utf-8"))
if not subchunks:
    raise SystemExit("ERROR: Empty subchunks list in task")

def parse_gnu_time(path: Path):
    user_s = 0.0
    sys_s = 0.0
    rss_kb = 0
    if not path.is_file():
        return user_s, sys_s, rss_kb
    txt = path.read_text(errors="replace")
    m_u = re.search(r"User time \(seconds\):\s*([0-9.]+)", txt)
    m_s = re.search(r"System time \(seconds\):\s*([0-9.]+)", txt)
    m_r = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", txt)
    if m_u:
        user_s = float(m_u.group(1))
    if m_s:
        sys_s = float(m_s.group(1))
    if m_r:
        rss_kb = int(m_r.group(1))
    return user_s, sys_s, rss_kb

# Sort longest-first (highest energy first for multi-E Pb canary, preserves order on uniform)
pending = sorted(
    [dict(sc) for sc in subchunks],
    key=lambda sc: (-float(sc["beam_p_GeV"]), int(sc["subchunk_idx"])),
)
active = []
results = []
pool_t0 = time.monotonic()

def launch(sc):
    c = int(sc["subchunk_idx"])
    log_p = work_tmp / f"subchunk_{c}.log"
    fh = open(log_p, "w", encoding="utf-8")
    cmd = [
        subchunk_script,
        str(c),
        scan_mode,
        str(sc["beam_p_GeV"]),
        str(sc["pdg"]),
        str(sc["n_events"]),
        str(sc["seed"]),
        str(sc["run_number"]),
        str(run_master),
        str(work_tmp),
        gun_runner_py,
        base_run,
        tier3_run,
        ov_run,
        asetup_faser,
        calypso_sha,
        master_sha,
        radius_mm,
        theta_half_rad,
        timeout_s,
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except Exception:
        fh.close()
        raise
    print(
        f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] Launched sub_{c} "
        f"(p={sc['beam_p_GeV']} GeV, pdg={sc['pdg']}, nev={sc['n_events']}, seed={sc['seed']}, pid={proc.pid})",
        flush=True,
    )
    return {
        "sc": sc,
        "proc": proc,
        "fh": fh,
        "log_path": log_p,
        "t0": time.monotonic(),
    }

failed = None
try:
    while pending or active:
        while pending and len(active) < n_cpus:
            active.append(launch(pending.pop(0)))

        # Two-pass poll loop: separate still-running from finished slots cleanly
        next_active = []
        finished_slots = []
        progressed = False
        for slot in active:
            rc = slot["proc"].poll()
            if rc is None:
                next_active.append(slot)
            else:
                progressed = True
                finished_slots.append((slot, rc))

        for slot, rc in finished_slots:
            slot["fh"].close()
            wall_s = time.monotonic() - slot["t0"]
            sc = slot["sc"]
            c = int(sc["subchunk_idx"])
            sub_dir = work_tmp / f"sub_{c}"

            if rc != 0:
                if failed is None:
                    failed = (c, rc, slot["log_path"], sub_dir)
                continue

            if failed is not None:
                continue

            step_names = ["sim", "digi", "reco_rotated", "reco_unrotated"]
            if run_master:
                step_names.append("reco_official_master")

            tot_u, tot_s, peak_rss_kb = 0.0, 0.0, 0
            step_times = {}
            for st in step_names:
                u, s, rkb = parse_gnu_time(sub_dir / f"{st}.time")
                tot_u += u
                tot_s += s
                peak_rss_kb = max(peak_rss_kb, rkb)
                step_times[st] = {
                    "user_s": round(u, 3),
                    "sys_s": round(s, 3),
                    "max_rss_mb": round(rkb / 1024.0, 2),
                }

            results.append({
                "subchunk_idx": c,
                "sub_dir": str(sub_dir),
                "reco_dir": str(sub_dir / "reco"),
                "truth_json": str(sub_dir / "reco" / "truth_gun.json"),
                "beam_p_GeV": float(sc["beam_p_GeV"]),
                "pdg": int(sc["pdg"]),
                "n_events": int(sc["n_events"]),
                "seed": int(sc["seed"]),
                "run_number": int(sc["run_number"]),
                "wall_s": round(wall_s, 3),
                "user_s": round(tot_u, 3),
                "sys_s": round(tot_s, 3),
                "cpu_s": round(tot_u + tot_s, 3),
                "max_rss_kb": peak_rss_kb,
                "max_rss_mb": round(peak_rss_kb / 1024.0, 2),
                "steps": step_times,
            })
            print(
                f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] Completed sub_{c} "
                f"wall={wall_s:.1f}s cpu={tot_u + tot_s:.1f}s rss={peak_rss_kb / 1024.0:.0f}MB",
                flush=True,
            )

        active = next_active
        if failed is not None:
            for slot in active:
                try:
                    os.killpg(slot["proc"].pid, signal.SIGTERM)
                except OSError:
                    pass
            deadline = time.monotonic() + 5.0
            for slot in active:
                remaining = max(0.0, deadline - time.monotonic())
                try:
                    slot["proc"].wait(timeout=remaining)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(slot["proc"].pid, signal.SIGKILL)
                    except OSError:
                        pass
            for slot in active:
                try:
                    slot["proc"].wait(timeout=5.0)
                except Exception:
                    try:
                        os.killpg(slot["proc"].pid, signal.SIGKILL)
                    except OSError:
                        pass

            c, failed_rc, log_p, sub_dir = failed
            for src_name, dst_name in [
                (log_p, out_dir / f"failed_sub_{c}.log"),
                (sub_dir / "sim.log", out_dir / f"failed_sub_{c}_sim.log"),
                (sub_dir / "digi.log", out_dir / f"failed_sub_{c}_digi.log"),
                (sub_dir / "reco_rotated.log", out_dir / f"failed_sub_{c}_reco_rotated.log"),
                (sub_dir / "reco_unrotated.log", out_dir / f"failed_sub_{c}_reco_unrotated.log"),
                (sub_dir / "reco_official_master.log", out_dir / f"failed_sub_{c}_reco_official_master.log"),
            ]:
                if src_name.is_file():
                    shutil.copy2(src_name, dst_name)
            sys.stderr.write(f"ERROR: Subchunk sub_{c} failed with rc={failed_rc}\n")
            if log_p.is_file():
                tail = log_p.read_text(errors="replace").splitlines()[-40:]
                sys.stderr.write("\n".join(tail) + "\n")
            raise SystemExit((128 - failed_rc) if failed_rc < 0 else failed_rc)

        if not progressed:
            time.sleep(0.5)
finally:
    for slot in active:
        try:
            if slot["proc"].poll() is None:
                os.killpg(slot["proc"].pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            slot["fh"].close()
        except Exception:
            pass

results.sort(key=lambda r: int(r["subchunk_idx"]))
pool_wall_s = time.monotonic() - pool_t0
pool_user_s = sum(r["user_s"] for r in results)
pool_sys_s = sum(r["sys_s"] for r in results)
pool_cpu_s = sum(r["cpu_s"] for r in results)
pool_max_rss_kb = max((r["max_rss_kb"] for r in results), default=0)

manifest = {
    "n_subchunks": len(results),
    "n_cpus": n_cpus,
    "pool_wall_s": round(pool_wall_s, 3),
    "pool_user_s": round(pool_user_s, 3),
    "pool_sys_s": round(pool_sys_s, 3),
    "pool_cpu_s": round(pool_cpu_s, 3),
    "pool_cpu_efficiency_pct": round(100.0 * pool_cpu_s / max(pool_wall_s * n_cpus, 1e-6), 2),
    "pool_max_rss_kb": pool_max_rss_kb,
    "pool_max_rss_mb": round(pool_max_rss_kb / 1024.0, 2),
    "subchunks": results,
}
Path(manifest_path_s).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(
    f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] All {len(results)} subchunks finished: "
    f"pool_wall={pool_wall_s:.1f}s pool_cpu={pool_cpu_s:.1f}s "
    f"eff={manifest['pool_cpu_efficiency_pct']:.1f}% max_rss={manifest['pool_max_rss_mb']:.0f}MB",
    flush=True,
)
PY

# ---------------------------------------------------------------------------
# Step 3: Run C++17 `stage16_gun_reduce` Under Pristine LCG_107
# ---------------------------------------------------------------------------
LOCAL_COMPACT="$WORK_TMP/gun_compact.root"
LOCAL_SUMMARY="$WORK_TMP/summary.json"
REDUCE_TIME_FILE="$WORK_TMP/reduce.time"
REDUCE_LOG="$WORK_TMP/reduce.log"

echo "[$(date -u +%FT%TZ)] Running C++17 reducer (${REDUCE_BIN}) under LCG_107..."
(
    unset LD_LIBRARY_PATH PYTHONPATH CMAKE_PREFIX_PATH || true
    set --
    set +eu
    # shellcheck disable=SC1090
    source "$LCG_SETUP"
    set -eu
    REDUCE_CMD=(
        "$REDUCE_BIN"
        --subchunk-manifest "$SUBCHUNK_MANIFEST"
        --shard-id "$SHARD_ID"
        --scan-mode "$SCAN_MODE"
        --arms "$ARMS_CSV"
        --expected-events "$N_EVENTS"
        --calypso-git-sha "$CALYPSO_GIT_SHA"
        --master-git-sha "$MASTER_GIT_SHA"
        --output-root "$LOCAL_COMPACT"
        --output-json "$LOCAL_SUMMARY"
    )
    if [[ -x /usr/bin/time ]]; then
        /usr/bin/time -v -o "$REDUCE_TIME_FILE" "${REDUCE_CMD[@]}" > "$REDUCE_LOG" 2>&1
    else
        "${REDUCE_CMD[@]}" > "$REDUCE_LOG" 2>&1
    fi
) || {
    RC=$?
    echo "ERROR: stage16_gun_reduce failed rc=${RC}" >&2
    cp -f "$REDUCE_LOG" "${OUTPUT_DIR}/failed_reduce.log" 2>/dev/null || true
    tail -n 40 "$REDUCE_LOG" >&2 || true
    exit "$RC"
}

if [[ ! -s "$LOCAL_COMPACT" || ! -s "$LOCAL_SUMMARY" ]]; then
    echo "ERROR: Missing or empty reducer output in ${WORK_TMP}" >&2
    exit 21
fi

# Enrich summary.json with worker CPU telemetry (atomic replace)
JOB_T1=$(python3 -c "import time; print(f'{time.monotonic():.6f}')")
python3 - \
    "$LOCAL_SUMMARY" "$SUBCHUNK_MANIFEST" "$REDUCE_TIME_FILE" \
    "$TASK_ID" "$BATCH_ID" "$WORKER_HOST" "$CPUS" \
    "$JOB_T0" "$JOB_T1" "$CALYPSO_OVERLAY_RUN" "$RUN_OFFICIAL_MASTER" <<'PY'
import datetime
import json
import os
import re
import sys
from pathlib import Path

(
    summary_s,
    manifest_s,
    rtime_s,
    task_id,
    batch_id,
    host,
    cpus_s,
    t0_s,
    t1_s,
    overlay_run,
    run_master_s,
) = sys.argv[1:]

summary_p = Path(summary_s)
s = json.loads(summary_p.read_text(encoding="utf-8"))
m = json.loads(Path(manifest_s).read_text(encoding="utf-8"))

red_u = 0.0
red_s = 0.0
red_rss_kb = 0
rtime_p = Path(rtime_s)
if rtime_p.is_file():
    txt = rtime_p.read_text(errors="replace")
    mu = re.search(r"User time \(seconds\):\s*([0-9.]+)", txt)
    ms = re.search(r"System time \(seconds\):\s*([0-9.]+)", txt)
    mr = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", txt)
    if mu:
        red_u = float(mu.group(1))
    if ms:
        red_s = float(ms.group(1))
    if mr:
        red_rss_kb = int(mr.group(1))

n_cpus = max(1, int(cpus_s))
wall_s = max(1e-6, float(t1_s) - float(t0_s))
cpu_user_s = float(m.get("pool_user_s", 0.0)) + red_u
cpu_sys_s = float(m.get("pool_sys_s", 0.0)) + red_s
total_cpu_s = float(m.get("pool_cpu_s", 0.0)) + red_u + red_s
max_rss_kb = max(int(m.get("pool_max_rss_kb", 0)), red_rss_kb)
cpu_eff_pct = 100.0 * total_cpu_s / (wall_s * n_cpus)

s["task_id"] = task_id
s["batch_id"] = batch_id
s["worker_host"] = host
s["completed_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
s["calypso_overlay_run"] = overlay_run
s["run_official_master"] = bool(int(run_master_s))
s["n_cpus"] = n_cpus
s["wall_s"] = round(wall_s, 3)
s["cpu_user_s"] = round(cpu_user_s, 3)
s["cpu_sys_s"] = round(cpu_sys_s, 3)
s["cpu_total_s"] = round(total_cpu_s, 3)
s["cpu_efficiency_pct"] = round(cpu_eff_pct, 2)
s["max_rss_kb"] = max_rss_kb
s["max_rss_mb"] = round(max_rss_kb / 1024.0, 2)
s["pool_metrics"] = {
    "pool_wall_s": m.get("pool_wall_s"),
    "pool_cpu_s": m.get("pool_cpu_s"),
    "pool_cpu_efficiency_pct": m.get("pool_cpu_efficiency_pct"),
    "pool_max_rss_mb": m.get("pool_max_rss_mb"),
}
s["reduce_metrics"] = {
    "user_s": round(red_u, 3),
    "sys_s": round(red_s, 3),
    "cpu_s": round(red_u + red_s, 3),
    "max_rss_kb": red_rss_kb,
    "max_rss_mb": round(red_rss_kb / 1024.0, 2),
}

tmp_p = summary_p.with_name(f".{summary_p.name}.tmp.{os.getpid()}")
tmp_p.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
os.replace(tmp_p, summary_p)
print(
    f"Summary enriched: wall_s={s['wall_s']} cpu_total_s={s['cpu_total_s']} "
    f"cpu_efficiency_pct={s['cpu_efficiency_pct']}% max_rss_mb={s['max_rss_mb']}",
    flush=True,
)
PY

# ---------------------------------------------------------------------------
# Step 4: Atomic Publish to EOS (`gun_compact.root` FIRST, `summary.json` LAST)
# ---------------------------------------------------------------------------
publish_file_atomic() {
    local src="$1"
    local dst="$2"
    local dst_dir dst_base tmp_dst attempt
    dst_dir="$(dirname "$dst")"
    dst_base="$(basename "$dst")"
    mkdir -p "$dst_dir"
    tmp_dst="${dst_dir}/.${dst_base}.tmp.$$"
    for attempt in 1 2 3; do
        rm -f "$tmp_dst"
        if cp -f "$src" "$tmp_dst" && [[ -s "$tmp_dst" ]] && mv -f "$tmp_dst" "$dst"; then
            return 0
        fi
        echo "[WARN] publish_file_atomic retry ${attempt}/3 failed for ${src} -> ${dst}" >&2
        sleep 1
    done
    rm -f "$tmp_dst"
    echo "[ERROR] Failed atomic publish ${src} -> ${dst}" >&2
    return 1
}

publish_file_atomic "$LOCAL_COMPACT" "$COMPACT_ROOT"
publish_file_atomic "$LOCAL_SUMMARY" "$SUMMARY_JSON"

echo "[$(date -u +%FT%TZ)] Done ${TASK_ID} (${BATCH_ID}) -> ${OUTPUT_DIR}"
