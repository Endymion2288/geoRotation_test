#!/usr/bin/env bash
# Build & verify the Stage 16B isolated 5-package Calypso WorkDir overlay
# (`exp_stage16_kf_merge_fix`) on top of frozen Tier-3 `17d5d485` + Stage 15
# complete FASERNU-04 material maps + `patches/stage16_kf_fix_17d5d485.patch`
# + `patches/stage16_merge_fix_delta.patch`.
#
# Strict isolation guarantees:
# - Self-contained 2-layer overlay (`TIER3_CALYPSO_RUN` + `exp_stage16_kf_merge_fix/run`).
# - NEVER mutates `/tmp/sazhang_mr_wt`, `/eos/home-x/xcheng/FASER/geoRotation_calypso`,
#   frozen Tier-3 `feat_georotation_tracking_mr/run`, frozen
#   `exp_stage15_fasernu04_material/run`, frozen `exp_stage16_kf_fix/run`, or
#   frozen official master `base_9efc808c/run`.
# - Uses a temporary `/dev/shm` base-run proxy ONLY during CMake configure/build
#   to work around the stale `/tmp/sazhang_mr_bld_full/.../libzstd.so` target path
#   in frozen Tier-3 `CalypsoConfig-targets.cmake`, then deletes the proxy before
#   running 5-library precedence checks, >=13 CTests (including both
#   `FaserActsKalmanFilter_KalmanFitterCovarianceTransport_test_ctest` and
#   `TrkAlgorithms_MergeTracksAlg_test_ctest`), and native ACTS material
#   verification against the REAL frozen Tier-3 `setup.sh`.
# - Reuses Stage 14/15 `.json.gz` material maps byte-for-byte from
#   `exp_stage15_fasernu04_material/run/data/FaserActsGeometry/` (ZERO regeneration).
# - Always sets `CCACHE_DISABLE=1` to protect AFS home quota.

set -euo pipefail
export CCACHE_DISABLE=1
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"

DEFAULT_CALYPSO_GIT_ORIGIN="/eos/home-x/xcheng/FASER/geoRotation_calypso"
DEFAULT_BASE_SHA="17d5d485789c67ff384141cfd1882231fce3e28f"
DEFAULT_FROZEN_BASE_RUN="/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run"
DEFAULT_FROZEN_STAGE15_RUN="/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/builds/exp_stage15_fasernu04_material/run"
FROZEN_STAGE16_KF_FIX_ROOT="/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix"
FROZEN_STAGE16_KF_FIX_RUN="${FROZEN_STAGE16_KF_FIX_ROOT}/run"
FROZEN_OFFICIAL_MASTER_ROOT="/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c"
FROZEN_OFFICIAL_MASTER_RUN="${FROZEN_OFFICIAL_MASTER_ROOT}/run"
DEFAULT_KF_PATCH_FILE="${REPO_ROOT}/patches/stage16_kf_fix_17d5d485.patch"
DEFAULT_MERGE_PATCH_FILE="${REPO_ROOT}/patches/stage16_merge_fix_delta.patch"
DEFAULT_TARGET_ROOT="/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix"
DEFAULT_PACKAGES="Control/CalypsoExample/Reconstruction,PhysicsAnalysis/NtupleDumper,Tracking/Acts/FaserActsGeometry,Tracking/Acts/FaserActsKalmanFilter,Tracking/TrkAlgorithms"
DEFAULT_JOBS=12

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Build and verify the isolated Stage 16B KF + MergeTracksAlg fix overlay
(exp_stage16_kf_merge_fix).

Options:
  --target-root <path>       Root dir for {src,build,run,logs,verify}
                             (default: ${DEFAULT_TARGET_ROOT})
  --build-dir <path>         Optional override for CMake build dir
                             (default: <target-root>/build)
  --calypso-origin <path>    Read-only git repo containing ${DEFAULT_BASE_SHA}
                             (default: ${DEFAULT_CALYPSO_GIT_ORIGIN})
  --base-sha <sha>           Frozen Calypso base commit SHA
                             (default: ${DEFAULT_BASE_SHA})
  --base-run <path>          Frozen Tier-3 base Calypso run/ dir
                             (default: ${DEFAULT_FROZEN_BASE_RUN})
  --stage15-run <path>       Frozen Stage 15 overlay run/ dir (source of .json.gz maps)
                             (default: ${DEFAULT_FROZEN_STAGE15_RUN})
  --kf-patch <path>          Cumulative Stage 16 KF patch from base-sha
                             (default: ${DEFAULT_KF_PATCH_FILE})
  --merge-patch <path>       Delta MergeTracksAlg BUG-M2..M5 patch on top of kf-patch
                             (default: ${DEFAULT_MERGE_PATCH_FILE})
  --packages <csv>           Comma-separated packages to build
                             (default: ${DEFAULT_PACKAGES})
  -j, --jobs <N>             Parallel compile jobs (default: ${DEFAULT_JOBS})
  --clean                    Remove existing {src,build,run,logs,verify} under target-root before building
  --skip-ctests              Skip post-install CTest suite (NOT recommended)
  --skip-native-material     Skip post-install native ACTS material verification (NOT recommended)
  -h, --help                 Show this help
EOF
}

TARGET_ROOT="$DEFAULT_TARGET_ROOT"
BUILD_DIR_OVERRIDE=""
CALYPSO_GIT_ORIGIN="$DEFAULT_CALYPSO_GIT_ORIGIN"
BASE_SHA="$DEFAULT_BASE_SHA"
FROZEN_BASE_RUN="$DEFAULT_FROZEN_BASE_RUN"
FROZEN_STAGE15_RUN="$DEFAULT_FROZEN_STAGE15_RUN"
KF_PATCH_FILE="$DEFAULT_KF_PATCH_FILE"
MERGE_PATCH_FILE="$DEFAULT_MERGE_PATCH_FILE"
PACKAGES="$DEFAULT_PACKAGES"
JOBS="$DEFAULT_JOBS"
CLEAN=0
SKIP_CTESTS=0
SKIP_NATIVE_MATERIAL=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --target-root) TARGET_ROOT="$2"; shift 2 ;;
        --build-dir) BUILD_DIR_OVERRIDE="$2"; shift 2 ;;
        --calypso-origin) CALYPSO_GIT_ORIGIN="$2"; shift 2 ;;
        --base-sha) BASE_SHA="$2"; shift 2 ;;
        --base-run) FROZEN_BASE_RUN="$2"; shift 2 ;;
        --stage15-run) FROZEN_STAGE15_RUN="$2"; shift 2 ;;
        --kf-patch) KF_PATCH_FILE="$2"; shift 2 ;;
        --merge-patch) MERGE_PATCH_FILE="$2"; shift 2 ;;
        --packages) PACKAGES="$2"; shift 2 ;;
        -j|--jobs) JOBS="$2"; shift 2 ;;
        --clean) CLEAN=1; shift ;;
        --skip-ctests) SKIP_CTESTS=1; shift ;;
        --skip-native-material) SKIP_NATIVE_MATERIAL=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "[stage16_merge_build] ERROR: Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

SRC_DIR="${TARGET_ROOT}/src"
BUILD_DIR="${BUILD_DIR_OVERRIDE:-${TARGET_ROOT}/build}"
RUN_DIR="${TARGET_ROOT}/run"
LOGS_DIR="${TARGET_ROOT}/logs"
VERIFY_DIR="${TARGET_ROOT}/verify"

VERIFY_SCRIPT="${REPO_ROOT}/scripts/verify_atomic_commit.sh"
M1_SCRIPT="${REPO_ROOT}/scripts/stage13_dump_geometry_material.py"
SYSTEM_LIBZSTD="/usr/lib64/libzstd.so"
STALE_ZSTD_TOKEN="/tmp/sazhang_mr_bld_full/x86_64-el9-gcc13-opt/lib/libzstd.so"

STAGE15_DATA_DIR="${FROZEN_STAGE15_RUN}/data/FaserActsGeometry"
STAGE15_MAPS_TO_COPY=(
    "material-maps-fasernu04-complete.json.gz"
    "material-maps-fasernu04-complete-rotated-rowmajor.json.gz"
    "material-maps-alma9-4st-fixed.json.gz"
    "material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz"
)
EXPECTED_ALL_MAPS=(
    "material-maps-alma9-rotated-rowmajor.json.gz"
    "${STAGE15_MAPS_TO_COPY[@]}"
)
EXPECTED_LIBS=(
    "libFaserActsGeometryLib.so"
    "libFaserActsGeometry.so"
    "libFaserActsKalmanFilter.so"
    "libNtupleDumper.so"
    "libTrkAlgorithms.so"
)

PROXY_DIR=""
TMP_SCRATCH=""
cleanup() {
    if [[ -n "$PROXY_DIR" && -d "$PROXY_DIR" ]]; then
        rm -rf "$PROXY_DIR"
    fi
    if [[ -n "$TMP_SCRATCH" && -d "$TMP_SCRATCH" ]]; then
        rm -rf "$TMP_SCRATCH"
    fi
}
trap cleanup EXIT

t_start=$(date +%s)
echo "================================================================================"
echo "[stage16_merge_build] Stage 16B Isolated 5-Package Overlay Build (exp_stage16_kf_merge_fix)"
echo "[stage16_merge_build] Target root  : ${TARGET_ROOT}"
echo "[stage16_merge_build] Source dir   : ${SRC_DIR}"
echo "[stage16_merge_build] Build dir    : ${BUILD_DIR}"
echo "[stage16_merge_build] Run dir      : ${RUN_DIR}"
echo "[stage16_merge_build] Base SHA     : ${BASE_SHA}"
echo "[stage16_merge_build] Frozen base  : ${FROZEN_BASE_RUN}"
echo "[stage16_merge_build] Stage15 maps : ${STAGE15_DATA_DIR}"
echo "[stage16_merge_build] KF patch     : ${KF_PATCH_FILE}"
echo "[stage16_merge_build] Merge patch  : ${MERGE_PATCH_FILE}"
echo "[stage16_merge_build] Packages     : ${PACKAGES}"
echo "[stage16_merge_build] Jobs         : ${JOBS} (CCACHE_DISABLE=${CCACHE_DISABLE})"
echo "================================================================================"

# ------------------------------------------------------------------------------
# Step 0: Preflight & immutability guards
# ------------------------------------------------------------------------------
echo "[stage16_merge_build] Step 0/5: Preflight & immutability checks"

for req_dir in "$CALYPSO_GIT_ORIGIN" "$FROZEN_BASE_RUN" "$FROZEN_STAGE15_RUN" "$STAGE15_DATA_DIR"; do
    if [[ ! -d "$req_dir" ]]; then
        echo "[stage16_merge_build] ERROR: Required directory missing: $req_dir" >&2
        exit 1
    fi
done

for req_file in \
    "$FROZEN_BASE_RUN/setup.sh" \
    "$FROZEN_BASE_RUN/cmake/CalypsoConfig.cmake" \
    "$FROZEN_BASE_RUN/cmake/CalypsoConfig-targets.cmake" \
    "$KF_PATCH_FILE" \
    "$MERGE_PATCH_FILE" \
    "$VERIFY_SCRIPT" \
    "$M1_SCRIPT" \
    "$SYSTEM_LIBZSTD"; do
    if [[ ! -f "$req_file" ]]; then
        echo "[stage16_merge_build] ERROR: Required file missing: $req_file" >&2
        exit 1
    fi
done

for map_name in "${STAGE15_MAPS_TO_COPY[@]}"; do
    if [[ ! -f "${STAGE15_DATA_DIR}/${map_name}" ]]; then
        echo "[stage16_merge_build] ERROR: Required Stage 15 material map missing: ${STAGE15_DATA_DIR}/${map_name}" >&2
        exit 1
    fi
done

RESOLVED_BASE_SHA="$(git -C "$CALYPSO_GIT_ORIGIN" rev-parse --verify "${BASE_SHA}^{commit}")"
if [[ "$RESOLVED_BASE_SHA" != "$BASE_SHA" ]]; then
    echo "[stage16_merge_build] ERROR: Base SHA mismatch: expected ${BASE_SHA}, resolved ${RESOLVED_BASE_SHA}" >&2
    exit 1
fi

# Hard-refuse if target/build paths ever overlap any frozen build, git repo, or worktree.
python3 - \
    "$TARGET_ROOT" \
    "$BUILD_DIR" \
    "$REPO_ROOT" \
    "$CALYPSO_GIT_ORIGIN" \
    "$FROZEN_BASE_RUN" \
    "$(dirname "$FROZEN_BASE_RUN")" \
    "$FROZEN_STAGE15_RUN" \
    "$(dirname "$FROZEN_STAGE15_RUN")" \
    "$FROZEN_STAGE16_KF_FIX_ROOT" \
    "$FROZEN_STAGE16_KF_FIX_RUN" \
    "$FROZEN_OFFICIAL_MASTER_ROOT" \
    "$FROZEN_OFFICIAL_MASTER_RUN" \
    "/tmp/sazhang_mr_wt" <<'PY'
from pathlib import Path
import sys

targets = [Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()]
frozen = [Path(p).resolve() for p in sys.argv[3:]]
for t in targets:
    if str(t) in {"/", "/tmp", "/dev/shm"}:
        raise SystemExit(f"[stage16_merge_build] ERROR: Refusing unsafe target path '{t}'!")
    for f in frozen:
        if t == f or f in t.parents or t in f.parents:
            raise SystemExit(
                f"[stage16_merge_build] ERROR: Target path '{t}' overlaps protected path '{f}'!"
            )
PY

if [[ "$CLEAN" -eq 1 ]]; then
    echo "[stage16_merge_build] --clean specified: removing existing target dirs"
    rm -rf "$SRC_DIR" "$BUILD_DIR" "$RUN_DIR" "$LOGS_DIR" "$VERIFY_DIR"
else
    for existing in "$SRC_DIR" "$BUILD_DIR" "$RUN_DIR"; do
        if [[ -e "$existing" ]]; then
            echo "[stage16_merge_build] ERROR: Target already exists: ${existing} (pass --clean to rebuild from scratch)" >&2
            exit 1
        fi
    done
fi

mkdir -p "$TARGET_ROOT" "$LOGS_DIR" "$VERIFY_DIR"

TMP_SCRATCH="$(mktemp -d /tmp/stage16_kf_merge_fix_scratch.XXXXXX)"

# ------------------------------------------------------------------------------
# Step 1: Isolated fresh checkout of 17d5d485 + KF patch + Merge delta + Stage 15 maps
# ------------------------------------------------------------------------------
echo "[stage16_merge_build] Step 1/5: Preparing isolated source tree at ${BASE_SHA}"

# `git clone --no-checkout --shared` is strictly read-only on $CALYPSO_GIT_ORIGIN
# and never creates worktree metadata under $CALYPSO_GIT_ORIGIN/.git.
git clone --quiet --no-checkout --shared "$CALYPSO_GIT_ORIGIN" "$SRC_DIR"
git -C "$SRC_DIR" checkout --quiet -b exp/stage16-kf-merge-fix "$BASE_SHA"

git -C "$SRC_DIR" apply --check "$KF_PATCH_FILE"
git -C "$SRC_DIR" apply --index "$KF_PATCH_FILE"
git -C "$SRC_DIR" \
    -c user.name="stage16-overlay-builder" \
    -c user.email="stage16@local" \
    commit --quiet -m "exp(stage16): apply cumulative Stage 16 KF covariance-inflation fix on top of Stage 15"

git -C "$SRC_DIR" apply --check "$MERGE_PATCH_FILE"
git -C "$SRC_DIR" apply --index "$MERGE_PATCH_FILE"
git -C "$SRC_DIR" \
    -c user.name="stage16-overlay-builder" \
    -c user.email="stage16@local" \
    commit --quiet -m "exp(stage16b): apply MergeTracksAlg BUG-M2..M5 delta fix and unit tests"

git -C "$SRC_DIR" diff --check "${BASE_SHA}..HEAD"
if [[ -n "$(git -C "$SRC_DIR" diff "${BASE_SHA}..HEAD" -- Tracking/TrkAlgorithms/src/MergeTracksAlg.h)" ]]; then
    echo "[stage16_merge_build] ERROR: Tracking/TrkAlgorithms/src/MergeTracksAlg.h changed (must remain ABI-unchanged)!" >&2
    exit 1
fi
SRC_HEAD_SHA="$(git -C "$SRC_DIR" rev-parse HEAD)"
echo "[stage16_merge_build]   Applied both patches cleanly (MergeTracksAlg.h ABI-unchanged); local commit = ${SRC_HEAD_SHA}"

SRC_DATA_DIR="${SRC_DIR}/Tracking/Acts/FaserActsGeometry/data"
mkdir -p "$SRC_DATA_DIR"
for map_name in "${STAGE15_MAPS_TO_COPY[@]}"; do
    cp -p "${STAGE15_DATA_DIR}/${map_name}" "${SRC_DATA_DIR}/${map_name}"
    cmp -s "${STAGE15_DATA_DIR}/${map_name}" "${SRC_DATA_DIR}/${map_name}"
done
echo "[stage16_merge_build]   Copied and byte-verified ${#STAGE15_MAPS_TO_COPY[@]} Stage 14/15 .json.gz material maps (zero regeneration)"

# ------------------------------------------------------------------------------
# Step 2: Temporary read-only base-run proxy for CMake libzstd target path
# ------------------------------------------------------------------------------
echo "[stage16_merge_build] Step 2/5: Creating temporary base-run proxy (frozen Tier-3 stays untouched)"

PROXY_PARENT="/dev/shm"
if [[ ! -d "$PROXY_PARENT" || ! -w "$PROXY_PARENT" ]]; then
    PROXY_PARENT="/tmp"
fi
PROXY_DIR="$(mktemp -d "${PROXY_PARENT}/stage16_merge_base_run_proxy.XXXXXX")"

for entry in "$FROZEN_BASE_RUN"/*; do
    base_name="$(basename "$entry")"
    if [[ "$base_name" == "cmake" ]]; then
        cp -a "$entry" "${PROXY_DIR}/cmake"
    else
        ln -s "$entry" "${PROXY_DIR}/${base_name}"
    fi
done

python3 - "${PROXY_DIR}/cmake/CalypsoConfig-targets.cmake" "$STALE_ZSTD_TOKEN" "$SYSTEM_LIBZSTD" <<'PY'
from pathlib import Path
import sys

cmake_file = Path(sys.argv[1])
stale = sys.argv[2]
replacement = sys.argv[3]
text = cmake_file.read_text(encoding="utf-8")
if stale in text:
    text = text.replace(stale, replacement)
    print(f"[stage16_merge_build]   Rewrote stale libzstd path in proxy copy -> {replacement}")
else:
    print("[stage16_merge_build]   Stale libzstd token not present in proxy CalypsoConfig-targets.cmake")

rel_ext_token = (
    "${Calypso_INSTALL_DIR}/../../../../AthenaExternals/"
    "${AthenaExternals_VERSION}/InstallArea/${AthenaExternals_PLATFORM}/"
)
if rel_ext_token in text:
    n_ext = text.count(rel_ext_token)
    text = text.replace(rel_ext_token, "${AthenaExternals_INSTALL_DIR}")
    print(
        f"[stage16_merge_build]   Rewrote {n_ext} relative Calypso_INSTALL_DIR/../../../../AthenaExternals "
        "path(s) in proxy copy -> ${AthenaExternals_INSTALL_DIR}"
    )

cmake_file.write_text(text, encoding="utf-8")
if "/tmp/sazhang_mr_bld_full" in text:
    raise SystemExit("[stage16_merge_build] ERROR: Remaining /tmp/sazhang_mr_bld_full path in proxy cmake!")
if rel_ext_token in text:
    raise SystemExit("[stage16_merge_build] ERROR: Remaining relative AthenaExternals path in proxy cmake!")
PY

if grep -rn "/tmp/sazhang_mr_bld_full" "${PROXY_DIR}/cmake/" >/dev/null 2>&1; then
    echo "[stage16_merge_build] ERROR: Stale /tmp/sazhang_mr_bld_full reference remains in proxy cmake!" >&2
    exit 1
fi

# ------------------------------------------------------------------------------
# Step 3: Build & install 5-package WorkDir overlay
# ------------------------------------------------------------------------------
echo "[stage16_merge_build] Step 3/5: Building & installing 5-package overlay"

"$VERIFY_SCRIPT" \
    --source-dir "$SRC_DIR" \
    --base-run "$PROXY_DIR" \
    --base-ref "$BASE_SHA" \
    --build-dir "$BUILD_DIR" \
    --install-prefix "$RUN_DIR" \
    --packages "$PACKAGES" \
    -j "$JOBS" \
    --component-check \
    --clean \
    2>&1 | tee "${LOGS_DIR}/verify_atomic_commit.log"

# Immediately destroy proxy so no downstream check can accidentally reference it.
rm -rf "$PROXY_DIR"
PROXY_DIR=""

echo "[stage16_merge_build]   Verifying installed overlay artifacts and zero proxy leakage..."
if grep -rn "stage16_merge_base_run_proxy" "${RUN_DIR}/setup.sh" "${RUN_DIR}/env_setup.sh" "${RUN_DIR}/cmake" >/dev/null 2>&1; then
    echo "[stage16_merge_build] ERROR: Proxy path leaked into installed ${RUN_DIR}!" >&2
    exit 1
fi

for lib_name in "${EXPECTED_LIBS[@]}"; do
    if [[ ! -f "${RUN_DIR}/lib/${lib_name}" ]]; then
        echo "[stage16_merge_build] ERROR: Expected installed library missing: ${RUN_DIR}/lib/${lib_name}" >&2
        exit 1
    fi
done

for pkg in $(printf '%s' "$PACKAGES" | tr ',' ' '); do
    if ! grep -Fxq "$pkg" "${RUN_DIR}/packages.txt"; then
        echo "[stage16_merge_build] ERROR: Expected package '${pkg}' missing from ${RUN_DIR}/packages.txt" >&2
        exit 1
    fi
done

for map_name in "${EXPECTED_ALL_MAPS[@]}"; do
    if [[ ! -f "${RUN_DIR}/data/FaserActsGeometry/${map_name}" ]]; then
        echo "[stage16_merge_build] ERROR: Expected installed material map missing: ${RUN_DIR}/data/FaserActsGeometry/${map_name}" >&2
        exit 1
    fi
done
for map_name in "${STAGE15_MAPS_TO_COPY[@]}"; do
    cmp -s "${STAGE15_DATA_DIR}/${map_name}" "${RUN_DIR}/data/FaserActsGeometry/${map_name}"
done
echo "[stage16_merge_build]   Installed 5 libs, packages.txt, and all 5 material maps verified!"

# Helper: run command in clean Athena 24.0.41 env (without pre-sourcing Calypso/WorkDir)
run_in_athena_env() {
    local work_cwd="$1"
    shift
    local -a _s16_cmd=("$@")
    if [[ ${#_s16_cmd[@]} -eq 0 ]]; then
        echo "[stage16_merge_build] ERROR: run_in_athena_env requires a command" >&2
        return 2
    fi
    local asetup_dir="${work_cwd}/_asetup_env"
    mkdir -p "$asetup_dir" "$work_cwd"
    (
        set +eu
        set --
        # shellcheck disable=SC1091
        source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null || exit 1
        cd "$asetup_dir" || exit 1
        # shellcheck disable=SC1091,SC2154
        source "${AtlasSetup}/scripts/asetup.sh" --input="${SRC_DIR}/asetup.faser" Athena,24.0.41 </dev/null >/dev/null || exit 1
        unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP
        unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP
        unset Calypso_DIR WorkDir_DIR
        unset FASER_ACTS_MATERIAL_MAP FASER_ACTS_UNROTATED_MATERIAL_MAP
        set -eu
        cd "$work_cwd"
        "${_s16_cmd[@]}"
    )
}

# Helper: run command in clean Athena 24.0.41 + REAL frozen Tier-3 + Stage 16B overlay env
run_in_real_chained_env() {
    local work_cwd="$1"
    shift
    local -a _s16_cmd=("$@")
    if [[ ${#_s16_cmd[@]} -eq 0 ]]; then
        echo "[stage16_merge_build] ERROR: run_in_real_chained_env requires a command" >&2
        return 2
    fi
    local asetup_dir="${work_cwd}/_asetup_env"
    mkdir -p "$asetup_dir" "$work_cwd"
    (
        set +eu
        set --
        # shellcheck disable=SC1091
        source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null || exit 1
        cd "$asetup_dir" || exit 1
        # shellcheck disable=SC1091,SC2154
        source "${AtlasSetup}/scripts/asetup.sh" --input="${SRC_DIR}/asetup.faser" Athena,24.0.41 </dev/null >/dev/null || exit 1
        unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP
        unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP
        unset Calypso_DIR WorkDir_DIR
        unset FASER_ACTS_MATERIAL_MAP FASER_ACTS_UNROTATED_MATERIAL_MAP
        # shellcheck disable=SC1091
        source "${FROZEN_BASE_RUN}/setup.sh" </dev/null || exit 1
        # shellcheck disable=SC1091
        source "${RUN_DIR}/setup.sh" </dev/null || exit 1
        set -eu
        cd "$work_cwd"
        "${_s16_cmd[@]}"
    )
}

# ------------------------------------------------------------------------------
# Step 4: 5-library precedence + full CTest suite against REAL frozen Tier-3
# ------------------------------------------------------------------------------
echo "[stage16_merge_build] Step 4/5: Real frozen Tier-3 chaining check & CTest suite"

CTEST_LOG="${LOGS_DIR}/ctest_real_frozen_base.log"
CTEST_STATUS="skipped"
CTEST_COUNT=0

run_in_real_chained_env "${TMP_SCRATCH}/libcheck" python3 - "$FROZEN_BASE_RUN" "$RUN_DIR" "${EXPECTED_LIBS[@]}" <<'PY'
import ctypes
import os
import sys
from pathlib import Path

base_run = Path(sys.argv[1]).resolve()
overlay_run = Path(sys.argv[2]).resolve()
expected_libs = sys.argv[3:]

ld_path = os.environ.get("LD_LIBRARY_PATH", "")
py_path = os.environ.get("PYTHONPATH", "")
calypso_dir = os.environ.get("Calypso_DIR", "")
workdir_dir = os.environ.get("WorkDir_DIR", "")

has_proxy_ld = int("proxy" in ld_path.lower())
has_proxy_py = int("proxy" in py_path.lower())
print(f"LD_LIBRARY_PATH_HAS_PROXY={has_proxy_ld}")
print(f"PYTHONPATH_HAS_PROXY={has_proxy_py}")
print(f"Calypso_DIR={calypso_dir}")
print(f"WorkDir_DIR={workdir_dir}")

assert has_proxy_ld == 0, f"Unexpected proxy path in LD_LIBRARY_PATH: {ld_path}"
assert has_proxy_py == 0, f"Unexpected proxy path in PYTHONPATH: {py_path}"
assert "exp_stage16_kf_fix" not in ld_path, f"Unexpected exp_stage16_kf_fix leakage in LD_LIBRARY_PATH: {ld_path}"
assert "base_9efc808c" not in ld_path, f"Unexpected base_9efc808c leakage in LD_LIBRARY_PATH: {ld_path}"
assert "FASER_ACTS_MATERIAL_MAP" not in os.environ, (
    f"FASER_ACTS_MATERIAL_MAP unexpectedly set: {os.environ['FASER_ACTS_MATERIAL_MAP']}"
)
assert "FASER_ACTS_UNROTATED_MATERIAL_MAP" not in os.environ, (
    "FASER_ACTS_UNROTATED_MATERIAL_MAP unexpectedly set: "
    f"{os.environ['FASER_ACTS_UNROTATED_MATERIAL_MAP']}"
)
assert Path(calypso_dir).resolve() == base_run, f"Calypso_DIR mismatch: {calypso_dir} != {base_run}"
assert Path(workdir_dir).resolve() == overlay_run, f"WorkDir_DIR mismatch: {workdir_dir} != {overlay_run}"

ld_entries = [Path(p).resolve() for p in ld_path.split(":") if p]
py_entries = [Path(p).resolve() for p in py_path.split(":") if p]

overlay_lib = (overlay_run / "lib").resolve()
base_lib = (base_run / "lib").resolve()
assert overlay_lib in ld_entries and base_lib in ld_entries, "Missing overlay or base lib dir in LD_LIBRARY_PATH"
assert ld_entries.index(overlay_lib) < ld_entries.index(base_lib), (
    "Overlay lib dir does not precede frozen base lib dir in LD_LIBRARY_PATH!"
)

overlay_py = (overlay_run / "python").resolve()
base_py = (base_run / "python").resolve()
assert overlay_py in py_entries and base_py in py_entries, "Missing overlay or base python dir in PYTHONPATH"
assert py_entries.index(overlay_py) < py_entries.index(base_py), (
    "Overlay python dir does not precede frozen base python dir in PYTHONPATH!"
)
assert overlay_lib in py_entries and base_lib in py_entries, "Missing overlay or base lib dir in PYTHONPATH"
assert py_entries.index(overlay_lib) < py_entries.index(base_lib), (
    "Overlay lib dir does not precede frozen base lib dir in PYTHONPATH!"
)

# Verify exact first-hit LD_LIBRARY_PATH precedence for all 5 expected .so libraries.
for lib_name in expected_libs:
    first_hit = None
    for d in ld_entries:
        cand = d / lib_name
        if cand.is_file():
            first_hit = cand.resolve()
            break
    expected_path = (overlay_lib / lib_name).resolve()
    assert first_hit == expected_path, (
        f"Precedence violation for {lib_name}: resolved {first_hit}, expected {expected_path}"
    )
    print(f"  [precedence OK] {lib_name} -> {first_hit}")

loaded = []
for so in sorted((overlay_run / "lib").glob("lib*.so")):
    ctypes.CDLL(str(so), mode=os.RTLD_GLOBAL)
    loaded.append(so.name)
for lib_name in expected_libs:
    assert lib_name in loaded, f"Expected library {lib_name} was not loaded!"
print(f"Loaded {len(loaded)} overlay shared lib(s): {', '.join(loaded)}")
PY

if [[ "$SKIP_CTESTS" -eq 0 ]]; then
    CTEST_LIST="$(run_in_real_chained_env "${TMP_SCRATCH}/ctest_list" ctest --test-dir "$BUILD_DIR" -N)"
    CTEST_COUNT="$(printf '%s\n' "$CTEST_LIST" | awk '/Total Tests:/ {print $3}')"
    if [[ "${CTEST_COUNT:-0}" -lt 13 ]]; then
        echo "[stage16_merge_build] ERROR: Expected at least 13 registered CTests, found ${CTEST_COUNT:-0}" >&2
        exit 1
    fi
    for req_ctest in \
        "FaserActsKalmanFilter_KalmanFitterCovarianceTransport_test_ctest" \
        "TrkAlgorithms_MergeTracksAlg_test_ctest"; do
        if ! printf '%s\n' "$CTEST_LIST" | grep -q "$req_ctest"; then
            echo "[stage16_merge_build] ERROR: Required CTest '${req_ctest}' not registered!" >&2
            exit 1
        fi
    done
    echo "[stage16_merge_build]   Running all ${CTEST_COUNT} CTest(s) against REAL frozen Tier-3..."
    run_in_real_chained_env "${TMP_SCRATCH}/ctest_run" \
        ctest --test-dir "$BUILD_DIR" --output-on-failure \
        2>&1 | tee "$CTEST_LOG"
    CTEST_STATUS="passed"
else
    echo "[stage16_merge_build]   CTests skipped (--skip-ctests)"
fi

# ------------------------------------------------------------------------------
# Step 5: Native ACTS material verification (rotated & unrotated, complete FASERNU-04)
# ------------------------------------------------------------------------------
echo "[stage16_merge_build] Step 5/5: Native ACTS material verification (--complete-fasernu04)"

NATIVE_ROT_JSON="${VERIFY_DIR}/acts_material_check_stage16b_rot.json"
NATIVE_UNROT_JSON="${VERIFY_DIR}/acts_material_check_stage16b_unrot.json"
WAFER_ROT_JSON="${VERIFY_DIR}/wafer_geometry_FASERNU04_rot.json"
WAFER_UNROT_JSON="${VERIFY_DIR}/wafer_geometry_FASERNU04_unrot.json"
NATIVE_STATUS="skipped"

if [[ "$SKIP_NATIVE_MATERIAL" -eq 0 ]]; then
    echo "[stage16_merge_build]   Running native material check (GeometryRotation=True)..."
    run_in_athena_env "${TMP_SCRATCH}/m1_rot" \
        python3 "$M1_SCRIPT" \
        --calypso-run "$FROZEN_BASE_RUN" \
        --calypso-overlay "$RUN_DIR" \
        --calypso-source "$SRC_DIR" \
        --output-dir "$VERIFY_DIR" \
        --wafer-output "$WAFER_ROT_JSON" \
        --material-check-output "$NATIVE_ROT_JSON" \
        --geometry-rotation \
        --complete-fasernu04 \
        --assert-zero-overlaps \
        2>&1 | tee "${LOGS_DIR}/native_material_rot.log"

    echo "[stage16_merge_build]   Running native material check (GeometryRotation=False)..."
    run_in_athena_env "${TMP_SCRATCH}/m1_unrot" \
        python3 "$M1_SCRIPT" \
        --calypso-run "$FROZEN_BASE_RUN" \
        --calypso-overlay "$RUN_DIR" \
        --calypso-source "$SRC_DIR" \
        --output-dir "$VERIFY_DIR" \
        --wafer-output "$WAFER_UNROT_JSON" \
        --material-check-output "$NATIVE_UNROT_JSON" \
        --no-geometry-rotation \
        --complete-fasernu04 \
        --assert-zero-overlaps \
        2>&1 | tee "${LOGS_DIR}/native_material_unrot.log"

    NATIVE_STATUS="passed"
else
    echo "[stage16_merge_build]   Native material verification skipped (--skip-native-material)"
fi

# ------------------------------------------------------------------------------
# Write compact build manifest
# ------------------------------------------------------------------------------
MANIFEST_JSON="${LOGS_DIR}/build_manifest.json"
t_end=$(date +%s)
python3 - "$MANIFEST_JSON" "$TARGET_ROOT" "$SRC_DIR" "$BUILD_DIR" "$RUN_DIR" \
    "$BASE_SHA" "$SRC_HEAD_SHA" "$FROZEN_BASE_RUN" "$FROZEN_STAGE15_RUN" \
    "$KF_PATCH_FILE" "$MERGE_PATCH_FILE" "$PACKAGES" "$CTEST_STATUS" "$CTEST_COUNT" \
    "$NATIVE_STATUS" "$NATIVE_ROT_JSON" "$NATIVE_UNROT_JSON" "$WAFER_ROT_JSON" "$WAFER_UNROT_JSON" \
    "$((t_end - t_start))" <<'PY'
from datetime import datetime, timezone
import hashlib
import json
import socket
import sys
from pathlib import Path

(
    manifest_path, target_root, src_dir, build_dir, run_dir,
    base_sha, src_head_sha, frozen_base_run, frozen_stage15_run,
    kf_patch_file, merge_patch_file, packages_csv, ctest_status, ctest_count,
    native_status, native_rot_json, native_unrot_json, wafer_rot_json, wafer_unrot_json,
    elapsed_sec,
) = sys.argv[1:]

kf_patch_path = Path(kf_patch_file)
merge_patch_path = Path(merge_patch_file)
kf_patch_sha256 = hashlib.sha256(kf_patch_path.read_bytes()).hexdigest()
merge_patch_sha256 = hashlib.sha256(merge_patch_path.read_bytes()).hexdigest()
run_path = Path(run_dir)

payload = {
    "stage": "stage16_kf_merge_fix",
    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    "hostname": socket.gethostname(),
    "elapsed_seconds": int(elapsed_sec),
    "target_root": target_root,
    "src_dir": src_dir,
    "build_dir": build_dir,
    "run_dir": run_dir,
    "base_sha": base_sha,
    "src_head_sha": src_head_sha,
    "frozen_base_run": frozen_base_run,
    "frozen_stage15_run": frozen_stage15_run,
    "kf_patch_file": str(kf_patch_path.resolve()),
    "kf_patch_sha256": kf_patch_sha256,
    "merge_patch_file": str(merge_patch_path.resolve()),
    "merge_patch_sha256": merge_patch_sha256,
    "patches": [
        {"path": str(kf_patch_path.resolve()), "sha256": kf_patch_sha256},
        {"path": str(merge_patch_path.resolve()), "sha256": merge_patch_sha256},
    ],
    "packages": [p.strip() for p in packages_csv.split(",") if p.strip()],
    "installed_libs": sorted(p.name for p in (run_path / "lib").glob("lib*.so")),
    "installed_material_maps": sorted(
        p.name for p in (run_path / "data" / "FaserActsGeometry").glob("*.json.gz")
    ),
    "ctest": {
        "status": ctest_status,
        "count": int(ctest_count),
        "required_tests": [
            "FaserActsKalmanFilter_KalmanFitterCovarianceTransport_test_ctest",
            "TrkAlgorithms_MergeTracksAlg_test_ctest",
        ],
    },
    "native_material": {
        "status": native_status,
        "rot_json": native_rot_json,
        "unrot_json": native_unrot_json,
        "wafer_rot_json": wafer_rot_json,
        "wafer_unrot_json": wafer_unrot_json,
    },
}
Path(manifest_path).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(f"[stage16_merge_build] Manifest written -> {manifest_path}")
PY

echo "================================================================================"
echo "[stage16_merge_build] PASS: exp_stage16_kf_merge_fix ready at ${RUN_DIR} ($((t_end - t_start))s)"
echo "================================================================================"
