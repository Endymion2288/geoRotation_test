#!/usr/bin/env bash
# Stage 13 HTCondor Worker: Clean Spectrometer-Entrance Mono-Energetic Muon Gun
# Runs unmodified Tier-3 feat/georotation-tracking-mr (17d5d485):
#   simulate -> digitize -> rm HITS -> reconstruct(rotated) -> reconstruct(unrotated)
#   -> rm RDO -> stage13_gun_reduce -> integrity verify -> atomic copy to EOS -> cleanup.
set -euo pipefail

if [[ $# -lt 2 ]]; then
    echo "Usage: $0 <tasks_json> <task_index>" >&2
    exit 2
fi

TASKS_JSON="$1"
TASK_INDEX="$2"
ARG_CALYPSO_OVERLAY_RUN="${3:-}"
ENV_CALYPSO_OVERLAY_RUN="${CALYPSO_OVERLAY_RUN:-}"
ENV_REQUIRE_CALYPSO_OVERLAY="${REQUIRE_CALYPSO_OVERLAY:-}"

export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export CCACHE_DISABLE=1

SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"
WORK_ROOT="${SCRATCH_BASE}/work_s13_${TASK_INDEX}_$$"
mkdir -p \
    "$WORK_ROOT/env_setup" \
    "$WORK_ROOT/sim" \
    "$WORK_ROOT/digi" \
    "$WORK_ROOT/reco" \
    "$WORK_ROOT/out_local"

cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

TASK_ENV_FILE="$WORK_ROOT/task_env.sh"
python3 - "$TASKS_JSON" "$TASK_INDEX" "$TASK_ENV_FILE" <<'PY'
import json
import shlex
import sys

tasks = json.loads(open(sys.argv[1]).read())
idx = int(sys.argv[2])
if idx < 0 or idx >= len(tasks):
    raise SystemExit(f"ERROR: task_index={idx} out of range (len={len(tasks)})")
t = tasks[idx]

required_keys = [
    "shard_id",
    "batch_id",
    "scan_mode",
    "pdg",
    "p_gev",
    "events",
    "seed",
    "run_number",
    "gun_z_mm",
    "radius_mm",
    "theta_half_rad",
    "include_prior_ablation",
    "arms_csv",
    "primary_hit_arm",
    "calypso_run",
    "calypso_git_sha",
    "asetup_faser",
    "runner_script",
    "reduce_bin",
    "wafer_geom_json",
    "output_dir",
]
optional_defaults = {
    "timeout_s": 0,
    "calypso_overlay_run": "",
    "require_calypso_overlay": "",
    "use_fixed_4st_material_map": "",
    "use_complete_fasernu04_material_map": "",
    "strip_ift_in_refit": "",
    "seed_bfield_4st": "",
    "material_map_rot": "",
    "material_map_unrot": "",
}

lines = []
for k in required_keys:
    if k not in t:
        raise SystemExit(f"ERROR: missing required task key {k!r} in task_index={idx}")
    v = t[k]
    if isinstance(v, bool):
        v = "1" if v else "0"
    lines.append(f"{k.upper()}={shlex.quote(str(v))}")

for k, default in optional_defaults.items():
    v = t.get(k, default)
    if v is None:
        v = ""
    elif isinstance(v, bool):
        v = "1" if v else "0"
    lines.append(f"{k.upper()}={shlex.quote(str(v))}")

open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV_FILE"

if [[ -n "$ARG_CALYPSO_OVERLAY_RUN" ]]; then
    CALYPSO_OVERLAY_RUN="$ARG_CALYPSO_OVERLAY_RUN"
elif [[ -z "${CALYPSO_OVERLAY_RUN:-}" && -n "$ENV_CALYPSO_OVERLAY_RUN" ]]; then
    CALYPSO_OVERLAY_RUN="$ENV_CALYPSO_OVERLAY_RUN"
fi
if [[ -z "${REQUIRE_CALYPSO_OVERLAY:-}" ]]; then
    if [[ -n "$ENV_REQUIRE_CALYPSO_OVERLAY" ]]; then
        REQUIRE_CALYPSO_OVERLAY="$ENV_REQUIRE_CALYPSO_OVERLAY"
    elif [[ -n "${CALYPSO_OVERLAY_RUN:-}" ]]; then
        REQUIRE_CALYPSO_OVERLAY="1"
    else
        REQUIRE_CALYPSO_OVERLAY="0"
    fi
fi

mkdir -p "$OUTPUT_DIR"
SUMMARY_JSON="${OUTPUT_DIR}/summary.json"
COMPACT_ROOT="${OUTPUT_DIR}/compact.root"

# Idempotent completion check: skip only if summary.json is ok AND all expected outputs exist & non-empty
if [[ -s "$SUMMARY_JSON" && -s "$COMPACT_ROOT" ]]; then
    ALREADY_OK=$(python3 - "$TASKS_JSON" "$TASK_INDEX" "$SUMMARY_JSON" <<'PY'
import json
import sys
from pathlib import Path

t = json.loads(Path(sys.argv[1]).read_text())[int(sys.argv[2])]
try:
    s = json.loads(Path(sys.argv[3]).read_text())
    expected = t.get("expected_outputs") or [
        str(Path(t["output_dir"]) / "summary.json"),
        str(Path(t["output_dir"]) / "compact.root"),
    ]
    ok = (
        s.get("status") == "ok"
        and all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in expected)
    )
    print("yes" if ok else "no")
except Exception:
    print("no")
PY
)
    if [[ "$ALREADY_OK" == "yes" ]]; then
        echo "[$(date -u +%FT%TZ)] Shard ${SHARD_ID} (${BATCH_ID}) already complete; skipping."
        exit 0
    fi
fi

WORKER_HOST="$(hostname -f 2>/dev/null || hostname)"
echo "[$(date -u +%FT%TZ)] Start Stage13 ${BATCH_ID} shard=${SHARD_ID} mode=${SCAN_MODE} pdg=${PDG} p=${P_GEV}GeV events=${EVENTS} z=${GUN_Z_MM}mm prior_ablation=${INCLUDE_PRIOR_ABLATION} seed=${SEED} host=${WORKER_HOST}"

# Pre-flight verification of frozen inputs and unmodified Tier-3 install (+ optional Stage 14 overlay)
for req_file in "${CALYPSO_RUN}/setup.sh" "$RUNNER_SCRIPT" "$WAFER_GEOM_JSON"; do
    if [[ ! -r "$req_file" ]]; then
        echo "ERROR: Missing or unreadable required file: ${req_file}" >&2
        exit 3
    fi
done
if [[ -n "${CALYPSO_OVERLAY_RUN:-}" ]]; then
    if [[ ! -r "${CALYPSO_OVERLAY_RUN}/setup.sh" ]]; then
        echo "ERROR: Missing or unreadable CALYPSO_OVERLAY_RUN setup.sh: ${CALYPSO_OVERLAY_RUN}/setup.sh" >&2
        exit 3
    fi
fi
if [[ ! -x "$REDUCE_BIN" ]]; then
    echo "ERROR: Missing or non-executable reduce binary: ${REDUCE_BIN}" >&2
    exit 3
fi

# Clear positional arguments BEFORE sourcing Athena / Calypso setup scripts (RU-05 mandatory)
set --
set +eu
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "$WORK_ROOT/env_setup"
source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$WORK_ROOT/env.log" 2>&1
ENV_RC=$?
if [[ $ENV_RC -eq 0 ]]; then
    if [[ -f "$ASETUP_FASER" ]]; then
        source "${AtlasSetup}/scripts/asetup.sh" --input="$ASETUP_FASER" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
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
    source "${CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 && -n "${CALYPSO_OVERLAY_RUN:-}" ]]; then
    source "${CALYPSO_OVERLAY_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
set -eu

if [[ $ENV_RC -ne 0 ]]; then
    echo "ERROR: Athena/Calypso environment setup failed rc=${ENV_RC}" >&2
    tail -n 60 "$WORK_ROOT/env.log" >&2 || true
    cp -f "$WORK_ROOT/env.log" "${OUTPUT_DIR}/failed_env.log" 2>/dev/null || true
    exit "$ENV_RC"
fi

if [[ -n "${CALYPSO_OVERLAY_RUN:-}" ]]; then
    export CALYPSO_OVERLAY_RUN
    export REQUIRE_CALYPSO_OVERLAY
    python3 - "$CALYPSO_OVERLAY_RUN" <<'PY'
import os
import sys
from pathlib import Path

ov_raw = sys.argv[1].rstrip("/")
ov_real = os.path.realpath(ov_raw).rstrip("/")
ld_paths = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
py_paths = [p for p in os.environ.get("PYTHONPATH", "").split(":") if p]

def under_overlay(path_s: str) -> bool:
    rp = os.path.realpath(path_s)
    return (
        path_s.startswith(ov_raw + "/")
        or rp.startswith(ov_real + "/")
    )

def find_first(search_dirs, rel_name: str) -> str:
    for d in search_dirs:
        cand = Path(d) / rel_name
        if cand.is_file():
            return str(cand)
    return ""

required_libs = (
    "libFaserActsGeometry.so",
    "libFaserActsGeometryLib.so",
    "libFaserActsKalmanFilter.so",
)
for lib in required_libs:
    first = find_first(ld_paths, lib)
    if not first or not under_overlay(first):
        raise SystemExit(
            f"ERROR: Overlay library precedence check failed for {lib}: "
            f"first match={first!r}, expected under {ov_raw!r}"
        )

required_py = (
    "FaserActsGeometry/ActsGeometryConfig.py",
    "FaserActsKalmanFilter/CKF2Config.py",
)
for mod_rel in required_py:
    first = find_first(py_paths, mod_rel)
    if not first or not under_overlay(first):
        raise SystemExit(
            f"ERROR: Overlay PYTHONPATH precedence check failed for {mod_rel}: "
            f"first match={first!r}, expected under {ov_raw!r}"
        )
PY
fi

export FASER_CALYPSO_GIT_SHA="$CALYPSO_GIT_SHA"

HAS_GNU_TIME=0
if [[ -x /usr/bin/time ]]; then
    HAS_GNU_TIME=1
fi

run_step() {
    local step_name="$1"
    local fail_rc="$2"
    local step_dir="$3"
    shift 3
    if [[ "${1:-}" == "--" ]]; then
        shift
    fi

    local log_file="${WORK_ROOT}/${step_name}.log"
    local time_file="${WORK_ROOT}/${step_name}.time"
    local t_start t_end rc
    t_start=$(date +%s)

    set +e
    (
        cd "$step_dir"
        if [[ "$HAS_GNU_TIME" == "1" ]]; then
            if [[ -n "${TIMEOUT_S:-}" && "${TIMEOUT_S}" -gt 0 ]]; then
                /usr/bin/time -v -o "$time_file" timeout --signal=TERM --kill-after=30 "${TIMEOUT_S}" "$@" > "$log_file" 2>&1
            else
                /usr/bin/time -v -o "$time_file" "$@" > "$log_file" 2>&1
            fi
        else
            if [[ -n "${TIMEOUT_S:-}" && "${TIMEOUT_S}" -gt 0 ]]; then
                timeout --signal=TERM --kill-after=30 "${TIMEOUT_S}" "$@" > "$log_file" 2>&1
            else
                "$@" > "$log_file" 2>&1
            fi
        fi
    )
    rc=$?
    set -e
    t_end=$(date +%s)
    STEP_WALL=$((t_end - t_start))

    if [[ $rc -ne 0 ]]; then
        echo "ERROR: Step ${step_name} failed rc=${rc} wall=${STEP_WALL}s shard=${SHARD_ID}" >&2
        tail -n 80 "$log_file" >&2 || true
        cp -f "$log_file" "${OUTPUT_DIR}/failed_${step_name}.log" 2>/dev/null || true
        if [[ -f "$time_file" ]]; then
            cp -f "$time_file" "${OUTPUT_DIR}/failed_${step_name}.time" 2>/dev/null || true
        fi
        exit "$fail_rc"
    fi
}

HITS_FILE="${WORK_ROOT}/sim/${SHARD_ID}.HITS.pool.root"
RDO_FILE="${WORK_ROOT}/digi/${SHARD_ID}.RDO.pool.root"
LOCAL_COMPACT_ROOT="${WORK_ROOT}/out_local/compact.root"
LOCAL_SUMMARY_JSON="${WORK_ROOT}/out_local/summary.json"

T0=$(date +%s)

# Step 1/5: Full FASERNU-04 Geant4 Particle-Gun Simulation (clean air-gap vertex)
echo "[$(date -u +%FT%TZ)] Step 1/5: G4 simulation (mode=${SCAN_MODE}, z_F=${GUN_Z_MM} mm, p=${P_GEV} GeV, pdg=${PDG}, N=${EVENTS})..."
run_step sim 11 "$WORK_ROOT/sim" -- \
    python3 "$RUNNER_SCRIPT" simulate \
        --scan-mode "$SCAN_MODE" \
        --pdg "$PDG" \
        --p-gev "$P_GEV" \
        --events "$EVENTS" \
        --seed "$SEED" \
        --run-number "$RUN_NUMBER" \
        --gun-z-mm "$GUN_Z_MM" \
        --radius-mm "$RADIUS_MM" \
        --theta-half-rad "$THETA_HALF_RAD" \
        --output "$HITS_FILE" \
        --meta-json "$WORK_ROOT/sim_meta.json" \
        --calypso-git-sha "$CALYPSO_GIT_SHA"
WALL_SIM="$STEP_WALL"

# Step 2/5: SCT Digitization
echo "[$(date -u +%FT%TZ)] Step 2/5: SCT digitization..."
run_step digi 12 "$WORK_ROOT/digi" -- \
    python3 "$RUNNER_SCRIPT" digitize \
        --input "$HITS_FILE" \
        --output "$RDO_FILE" \
        --events "$EVENTS" \
        --meta-json "$WORK_ROOT/digi_meta.json" \
        --calypso-git-sha "$CALYPSO_GIT_SHA"
WALL_DIGI="$STEP_WALL"

# Immediately delete large intermediate HITS file on local scratch
rm -f "$HITS_FILE"

# Optional Stage 14/15 overlay reconstruction flags (empty when running Stage 13 tasks)
STAGE14_RECO_FLAGS=()
if [[ "${USE_FIXED_4ST_MATERIAL_MAP:-}" == "1" || "${USE_FIXED_4ST_MATERIAL_MAP:-}" == "true" ]]; then
    STAGE14_RECO_FLAGS+=(--use-fixed-4st-material-map)
elif [[ "${USE_FIXED_4ST_MATERIAL_MAP:-}" == "0" || "${USE_FIXED_4ST_MATERIAL_MAP:-}" == "false" ]]; then
    STAGE14_RECO_FLAGS+=(--no-use-fixed-4st-material-map)
fi
if [[ "${USE_COMPLETE_FASERNU04_MATERIAL_MAP:-}" == "1" || "${USE_COMPLETE_FASERNU04_MATERIAL_MAP:-}" == "true" ]]; then
    STAGE14_RECO_FLAGS+=(--use-complete-fasernu04-material-map)
elif [[ "${USE_COMPLETE_FASERNU04_MATERIAL_MAP:-}" == "0" || "${USE_COMPLETE_FASERNU04_MATERIAL_MAP:-}" == "false" ]]; then
    STAGE14_RECO_FLAGS+=(--no-use-complete-fasernu04-material-map)
fi
if [[ "${STRIP_IFT_IN_REFIT:-}" == "1" || "${STRIP_IFT_IN_REFIT:-}" == "true" ]]; then
    STAGE14_RECO_FLAGS+=(--strip-ift-in-refit)
elif [[ "${STRIP_IFT_IN_REFIT:-}" == "0" || "${STRIP_IFT_IN_REFIT:-}" == "false" ]]; then
    STAGE14_RECO_FLAGS+=(--no-strip-ift-in-refit)
fi
if [[ -n "${SEED_BFIELD_4ST:-}" ]]; then
    STAGE14_RECO_FLAGS+=(--seed-bfield-4st "$SEED_BFIELD_4ST")
fi
if [[ -n "${MATERIAL_MAP_ROT:-}" ]]; then
    STAGE14_RECO_FLAGS+=(--material-map-rot "$MATERIAL_MAP_ROT")
fi
if [[ -n "${MATERIAL_MAP_UNROT:-}" ]]; then
    STAGE14_RECO_FLAGS+=(--material-map-unrot "$MATERIAL_MAP_UNROT")
fi

# Step 3/5: Pass R — Rotated Default ON Multi-Arm Reconstruction (CKF + KalmanFitterTool1)
echo "[$(date -u +%FT%TZ)] Step 3/5: Reconstruction Pass R (rotated, scan=${SCAN_MODE}, prior_ablation=${INCLUDE_PRIOR_ABLATION})..."
RECO_ROT_CMD=(
    python3 "$RUNNER_SCRIPT" reconstruct
    --frame rotated
    --scan-mode "$SCAN_MODE"
    --input "$RDO_FILE"
    --output-dir "$WORK_ROOT/reco"
    --events "$EVENTS"
    --meta-json "$WORK_ROOT/reco_rot_meta.json"
    --calypso-git-sha "$CALYPSO_GIT_SHA"
)
if [[ "$INCLUDE_PRIOR_ABLATION" == "1" ]]; then
    RECO_ROT_CMD+=(--include-prior-ablation)
fi
if [[ ${#STAGE14_RECO_FLAGS[@]} -gt 0 ]]; then
    RECO_ROT_CMD+=("${STAGE14_RECO_FLAGS[@]}")
fi
run_step reco_rot 13 "$WORK_ROOT/reco" -- "${RECO_ROT_CMD[@]}"
WALL_RECO_ROT="$STEP_WALL"

# Step 4/5: Pass U — Unrotated Baseline Reconstruction (--no-geometryRotation control)
echo "[$(date -u +%FT%TZ)] Step 4/5: Reconstruction Pass U (unrotated baseline, scan=${SCAN_MODE})..."
RECO_UNROT_CMD=(
    python3 "$RUNNER_SCRIPT" reconstruct
    --frame unrotated
    --scan-mode "$SCAN_MODE"
    --input "$RDO_FILE"
    --output-dir "$WORK_ROOT/reco"
    --events "$EVENTS"
    --meta-json "$WORK_ROOT/reco_unrot_meta.json"
    --calypso-git-sha "$CALYPSO_GIT_SHA"
)
if [[ ${#STAGE14_RECO_FLAGS[@]} -gt 0 ]]; then
    RECO_UNROT_CMD+=("${STAGE14_RECO_FLAGS[@]}")
fi
run_step reco_unrot 14 "$WORK_ROOT/reco" -- "${RECO_UNROT_CMD[@]}"
WALL_RECO_UNROT="$STEP_WALL"

# Immediately delete large intermediate RDO file on local scratch
rm -f "$RDO_FILE"

# Step 5/5: Compiled C++17 Worker Tuple & Microscopic Hit-Residual Reduction
TRUTH_JSON="${WORK_ROOT}/reco/truth_gun.json"
if [[ ! -s "$TRUTH_JSON" ]]; then
    echo "ERROR: Missing truth_gun.json from reconstruction pass: ${TRUTH_JSON}" >&2
    cp -f "$WORK_ROOT/reco_rot.log" "${OUTPUT_DIR}/failed_reco_rot.log" 2>/dev/null || true
    exit 15
fi

echo "[$(date -u +%FT%TZ)] Step 5/5: C++17 reduction (${ARMS_CSV}; primary=${PRIMARY_HIT_ARM}; expected_events=${EVENTS})..."
run_step reduce 15 "$WORK_ROOT/out_local" -- \
    "$REDUCE_BIN" \
        --reco-dir "$WORK_ROOT/reco" \
        --truth-json "$TRUTH_JSON" \
        --wafer-geom "$WAFER_GEOM_JSON" \
        --shard-id "$SHARD_ID" \
        --scan-mode "$SCAN_MODE" \
        --beam-p-gev "$P_GEV" \
        --pdg "$PDG" \
        --arms "$ARMS_CSV" \
        --primary-hit-arm "$PRIMARY_HIT_ARM" \
        --expected-events "$EVENTS" \
        --dataset-id "$BATCH_ID" \
        --calypso-git-sha "$CALYPSO_GIT_SHA" \
        --output-root "$LOCAL_COMPACT_ROOT" \
        --output-json "$LOCAL_SUMMARY_JSON"
WALL_REDUCE="$STEP_WALL"

# Immediately delete unreduced reco ROOT files on local scratch
rm -rf "$WORK_ROOT/reco"

T1=$(date +%s)
WALL_TOTAL=$((T1 - T0))

# Verify local compact ROOT + JSON integrity and enrich summary.json with worker telemetry
VERIFY_LOCAL=$(python3 - \
    "$LOCAL_COMPACT_ROOT" \
    "$LOCAL_SUMMARY_JSON" \
    "$WORK_ROOT" \
    "$WORKER_HOST" \
    "$BATCH_ID" \
    "$SHARD_ID" \
    "$SCAN_MODE" \
    "$GUN_Z_MM" \
    "$RADIUS_MM" \
    "$THETA_HALF_RAD" \
    "$SEED" \
    "$RUN_NUMBER" \
    "$INCLUDE_PRIOR_ABLATION" \
    "$CALYPSO_RUN" \
    "$CALYPSO_GIT_SHA" \
    "$WALL_SIM" \
    "$WALL_DIGI" \
    "$WALL_RECO_ROT" \
    "$WALL_RECO_UNROT" \
    "$WALL_REDUCE" \
    "$WALL_TOTAL" \
    "$EVENTS" <<'PY'
import datetime
import json
import os
import re
import sys
from pathlib import Path

import ROOT

(
    compact_p_s,
    summary_p_s,
    work_root_s,
    worker_host,
    batch_id,
    shard_id,
    scan_mode,
    gun_z_mm,
    radius_mm,
    theta_half_rad,
    seed,
    run_number,
    include_prior,
    calypso_run,
    calypso_git_sha,
    w_sim,
    w_digi,
    w_rot,
    w_unrot,
    w_red,
    w_tot,
    expected_events_s,
) = sys.argv[1:]

compact_p = Path(compact_p_s)
summary_p = Path(summary_p_s)
work_root = Path(work_root_s)
expected_events = int(expected_events_s)

if not (compact_p.is_file() and compact_p.stat().st_size > 0):
    print("FAIL:compact.root missing or empty")
    sys.exit(0)
if not (summary_p.is_file() and summary_p.stat().st_size > 0):
    print("FAIL:summary.json missing or empty")
    sys.exit(0)

# Validate compact ROOT readability and required TTrees
tf = ROOT.TFile.Open(str(compact_p), "READ")
if not tf or tf.IsZombie() or tf.TestBit(ROOT.TFile.kRecovered):
    print("FAIL:compact.root corrupted or zombie")
    sys.exit(0)

t_tracks = tf.Get("tracks_s13")
t_hits = tf.Get("hits_micro")
if not t_tracks or not t_hits:
    tf.Close()
    print("FAIL:compact.root missing tracks_s13 or hits_micro TTree")
    sys.exit(0)

n_track_rows = int(t_tracks.GetEntries())
n_hit_rows = int(t_hits.GetEntries())
tf.Close()

if n_track_rows <= 0:
    print("FAIL:tracks_s13 has 0 entries")
    sys.exit(0)
if n_hit_rows <= 0:
    print("FAIL:hits_micro has 0 entries")
    sys.exit(0)

try:
    summary = json.loads(summary_p.read_text())
except Exception as exc:
    print(f"FAIL:summary.json invalid JSON: {exc}")
    sys.exit(0)

if summary.get("status") != "ok":
    print(f"FAIL:summary status={summary.get('status')!r} != 'ok'")
    sys.exit(0)

n_events_summary = int(summary.get("n_events", -1))
if n_events_summary != expected_events:
    print(f"FAIL:summary n_events={n_events_summary} != expected_events={expected_events}")
    sys.exit(0)

ci = summary.get("cursor_integrity") or {}
desyncs = int(ci.get("total_cursor_desyncs", summary.get("refit_cursor_desyncs", 0)))
if desyncs != 0:
    print(f"FAIL:total_cursor_desyncs={desyncs} != 0")
    sys.exit(0)

# Collect peak RSS across all worker steps
step_rss_kb = {}
peak_rss_kb = 0
for step in ("sim", "digi", "reco_rot", "reco_unrot", "reduce"):
    tp = work_root / f"{step}.time"
    if tp.is_file():
        m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", tp.read_text(errors="replace"))
        if m:
            val = int(m.group(1))
            step_rss_kb[step] = val
            if val > peak_rss_kb:
                peak_rss_kb = val

# Capture loaded library and effective config provenance from M3 reco_*_meta.json
loaded_libs = {}
overlay_lib_checks = {}
for tag, fname in (("rotated", "reco_rot_meta.json"), ("unrotated", "reco_unrot_meta.json")):
    mp = work_root / fname
    if mp.is_file():
        try:
            meta = json.loads(mp.read_text())
            if "loaded_libs" in meta:
                loaded_libs[tag] = meta["loaded_libs"]
            if "overlay_lib_check" in meta:
                overlay_lib_checks[tag] = meta["overlay_lib_check"]
            if "effective_config" in meta:
                summary.setdefault("effective_config", {})[tag] = meta["effective_config"]
            else:
                eff_cfg = {
                    k: meta[k]
                    for k in (
                        "frame",
                        "geometry_rotation",
                        "material_source",
                        "resolved_material_map",
                        "use_complete_fasernu04_material_map",
                        "material_map_profile",
                        "scan_mode",
                        "include_prior_ablation",
                        "default_flags_snapshot",
                        "stage14_flags_snapshot",
                        "arms",
                    )
                    if k in meta
                }
                if eff_cfg:
                    summary.setdefault("effective_config", {})[tag] = eff_cfg
        except Exception:
            pass

calypso_overlay_run = os.environ.get("CALYPSO_OVERLAY_RUN", "").strip()
summary.update(
    {
        "batch_id": batch_id,
        "shard_id": summary.get("shard_id", shard_id),
        "scan_mode": summary.get("scan_mode", scan_mode),
        "worker_host": worker_host,
        "completed_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "calypso_run": calypso_run,
        "calypso_git_sha": calypso_git_sha,
        "gun_z_mm": float(gun_z_mm),
        "radius_mm": float(radius_mm),
        "theta_half_rad": float(theta_half_rad),
        "seed": int(seed),
        "run_number": int(run_number),
        "include_prior_ablation": include_prior == "1",
        "compact_root_bytes": int(compact_p.stat().st_size),
        "tracks_s13_entries": n_track_rows,
        "hits_micro_entries": n_hit_rows,
        "peak_rss_kb": int(peak_rss_kb),
        "step_rss_kb": step_rss_kb,
        "step_wall_seconds": {
            "sim": int(w_sim),
            "digi": int(w_digi),
            "reco_rot": int(w_rot),
            "reco_unrot": int(w_unrot),
            "reduce": int(w_red),
            "total": int(w_tot),
        },
    }
)
if calypso_overlay_run:
    summary["calypso_overlay_run"] = calypso_overlay_run
if overlay_lib_checks:
    summary["overlay_lib_check"] = overlay_lib_checks
if loaded_libs:
    summary["loaded_libs"] = loaded_libs

tmp_p = summary_p.with_name(summary_p.name + ".tmp")
tmp_p.write_text(json.dumps(summary, indent=2) + "\n")
tmp_p.replace(summary_p)
print(f"OK:{compact_p.stat().st_size}:{n_track_rows}:{n_hit_rows}:{peak_rss_kb}")
PY
)

if [[ "$VERIFY_LOCAL" != OK:* ]]; then
    echo "ERROR: Local output integrity verification failed for ${SHARD_ID}: ${VERIFY_LOCAL}" >&2
    cp -f "$WORK_ROOT/reduce.log" "${OUTPUT_DIR}/failed_reduce.log" 2>/dev/null || true
    exit 16
fi

LOCAL_BYTES=$(stat -c%s "$LOCAL_COMPACT_ROOT")

# Atomically publish compact.root FIRST and verify EOS byte integrity BEFORE committing summary.json
# (summary.json with status=="ok" is the atomic completion marker for idempotency & --retry-missing).
COMPACT_TMP="${COMPACT_ROOT}.tmp.$$"
SUMMARY_TMP="${SUMMARY_JSON}.tmp.$$"

rm -f "$COMPACT_TMP" "$SUMMARY_TMP"
cp -f "$LOCAL_COMPACT_ROOT" "$COMPACT_TMP"
mv -f "$COMPACT_TMP" "$COMPACT_ROOT"

EOS_COMPACT_BYTES=$(stat -c%s "$COMPACT_ROOT" 2>/dev/null || echo -1)
if [[ "$LOCAL_BYTES" -le 0 || "$EOS_COMPACT_BYTES" -ne "$LOCAL_BYTES" ]]; then
    echo "ERROR: EOS compact.root size mismatch for ${SHARD_ID} (got=${EOS_COMPACT_BYTES}, expected=${LOCAL_BYTES})" >&2
    rm -f "$SUMMARY_JSON" "$COMPACT_TMP" "$SUMMARY_TMP"
    exit 17
fi

# Commit completion marker summary.json only after compact.root is verified on EOS
cp -f "$LOCAL_SUMMARY_JSON" "$SUMMARY_TMP"
mv -f "$SUMMARY_TMP" "$SUMMARY_JSON"

# Final post-commit EOS integrity verification
EOS_VERIFY=$(python3 - "$COMPACT_ROOT" "$SUMMARY_JSON" "$LOCAL_BYTES" "$TASKS_JSON" "$TASK_INDEX" <<'PY'
import json
import sys
from pathlib import Path

compact_p = Path(sys.argv[1])
summary_p = Path(sys.argv[2])
expected_bytes = int(sys.argv[3])
t = json.loads(Path(sys.argv[4]).read_text())[int(sys.argv[5])]

if not compact_p.is_file() or compact_p.stat().st_size != expected_bytes or expected_bytes <= 0:
    print(f"FAIL:EOS compact.root size mismatch (got={compact_p.stat().st_size if compact_p.is_file() else -1}, expected={expected_bytes})")
    sys.exit(0)
try:
    s = json.loads(summary_p.read_text())
    if s.get("status") != "ok":
        print(f"FAIL:EOS summary.json status={s.get('status')!r}")
        sys.exit(0)
except Exception as exc:
    print(f"FAIL:EOS summary.json parse error: {exc}")
    sys.exit(0)

missing = [p for p in t.get("expected_outputs", []) if not (Path(p).is_file() and Path(p).stat().st_size > 0)]
if missing:
    print("FAIL:missing expected outputs:" + ",".join(missing))
    sys.exit(0)

print("OK")
PY
)

if [[ "$EOS_VERIFY" != "OK" ]]; then
    echo "ERROR: Post-copy EOS integrity check failed for ${SHARD_ID}: ${EOS_VERIFY}" >&2
    rm -f "$SUMMARY_JSON" "$COMPACT_TMP" "$SUMMARY_TMP"
    exit 17
fi

echo "[$(date -u +%FT%TZ)] Done Stage13 ${BATCH_ID} shard=${SHARD_ID} wall=${WALL_TOTAL}s (sim=${WALL_SIM}s digi=${WALL_DIGI}s rot=${WALL_RECO_ROT}s unrot=${WALL_RECO_UNROT}s red=${WALL_REDUCE}s) verify=${VERIFY_LOCAL}"
