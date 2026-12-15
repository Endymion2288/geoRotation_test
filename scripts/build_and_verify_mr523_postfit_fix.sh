#!/usr/bin/env bash
# Isolated 1-package 8-core build, CTest, ABI/precedence check, and 5,000-event
# MC24 3ST real-reco A/B verification for the MR !523 post-fit KalmanFitterTool
# covariance-inflation fix (`patches/mr523_postfit_covariance_fix_17d5d485.patch`).
#
# Strict isolation guarantees:
# - Builds ONLY `Tracking/Acts/FaserActsKalmanFilter` on top of frozen Tier-3
#   `17d5d485789c67ff384141cfd1882231fce3e28f` (`feat_georotation_tracking_mr/run`).
# - NEVER mutates `/tmp/sazhang_mr_wt`, `geoRotation_test`, `calypso` /
#   `geoRotation_calypso`, or any frozen Stage 15 / Stage 16 / master / Tier-3 build.
# - Uses a temporary `/dev/shm` base-run proxy ONLY during CMake configure/build
#   for the stale `/tmp/sazhang_mr_bld_full/.../libzstd.so` target path, destroys
#   the proxy immediately after install, and verifies zero proxy leakage before
#   running precedence, ABI, CTest, and 5k MC24 3ST A/B checks against the REAL
#   frozen `feat_georotation_tracking_mr/run`.
# - Deletes all scratch xAOD, staged RDO, and PHYS ntuple ROOT files immediately
#   after extracting compact JSON artifacts (`verify/mr523_ab_summary.json` and
#   `logs/build_manifest.json`).

set -euo pipefail
export CCACHE_DISABLE=1
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"

DEFAULT_TARGET_ROOT="/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_kf_cov_fix"
DEFAULT_CALYPSO_GIT_ORIGIN="/eos/home-x/xcheng/FASER/geoRotation_calypso"
DEFAULT_BASE_SHA="17d5d485789c67ff384141cfd1882231fce3e28f"
DEFAULT_FROZEN_BASE_RUN="/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run"
DEFAULT_PATCH_FILE="${REPO_ROOT}/patches/mr523_postfit_covariance_fix_17d5d485.patch"
DEFAULT_JOBS=8

PACKAGES="Tracking/Acts/FaserActsKalmanFilter"
LCG_SETUP="/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"
UNROT_MATERIAL_MAP="/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
SYSTEM_LIBZSTD="/usr/lib64/libzstd.so"
STALE_ZSTD_TOKEN="/tmp/sazhang_mr_bld_full/x86_64-el9-gcc13-opt/lib/libzstd.so"

DS100047_RDO="/eos/experiment/faser/data0/sim/mc24/particle_gun/100047/rdo/s0013/FaserMC-MC24_PG_mumi_fasernu_5mrad_flukaE-100047-00000-00049-s0013-RDO.root"
DS100048_RDO="/eos/experiment/faser/data0/sim/mc24/particle_gun/100048/rdo/s0013/FaserMC-MC24_PG_mupl_fasernu_5mrad_flukaE-100048-00000-00049-s0013-RDO.root"

# Protected immutable roots that target/build paths must NEVER overlap
PROTECTED_ROOTS=(
    "/eos/home-x/xcheng/FASER/calypso"
    "/eos/home-x/xcheng/FASER/geoRotation_calypso"
    "/tmp/sazhang_mr_wt"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c/run"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/builds/exp_stage15_fasernu04_material"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/builds/exp_stage15_fasernu04_material/run"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix/run"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix"
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix/run"
)

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Build and verify the MR !523 post-fit-only KalmanFitterTool covariance fix
(1-package isolated WorkDir overlay + 3/3 CTests + 5,000-event MC24 3ST A/B).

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
  --patch <path>             4-file MR !523 post-fit covariance patch
                             (default: ${DEFAULT_PATCH_FILE})
  -j, --jobs <N>             Parallel build / A/B worker slots (default: ${DEFAULT_JOBS})
  --clean                    Remove existing {src,build,run,logs,verify} before building
  --skip-ab                  Skip Step 5 (5k MC24 3ST A/B verification; build + CTest only)
  -h, --help                 Show this help
EOF
}

TARGET_ROOT="$DEFAULT_TARGET_ROOT"
BUILD_DIR_OVERRIDE=""
CALYPSO_GIT_ORIGIN="$DEFAULT_CALYPSO_GIT_ORIGIN"
BASE_SHA="$DEFAULT_BASE_SHA"
FROZEN_BASE_RUN="$DEFAULT_FROZEN_BASE_RUN"
PATCH_FILE="$DEFAULT_PATCH_FILE"
JOBS="$DEFAULT_JOBS"
CLEAN=0
SKIP_AB=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --target-root) TARGET_ROOT="$2"; shift 2 ;;
        --build-dir) BUILD_DIR_OVERRIDE="$2"; shift 2 ;;
        --calypso-origin) CALYPSO_GIT_ORIGIN="$2"; shift 2 ;;
        --base-sha) BASE_SHA="$2"; shift 2 ;;
        --base-run) FROZEN_BASE_RUN="$2"; shift 2 ;;
        --patch) PATCH_FILE="$2"; shift 2 ;;
        -j|--jobs) JOBS="$2"; shift 2 ;;
        --clean) CLEAN=1; shift ;;
        --skip-ab) SKIP_AB=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "[mr523_verify] ERROR: Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if ! [[ "$JOBS" =~ ^[1-9][0-9]*$ ]]; then
    echo "[mr523_verify] ERROR: --jobs must be a positive integer, got '${JOBS}'" >&2
    exit 2
fi

SRC_DIR="${TARGET_ROOT}/src"
BUILD_DIR="${BUILD_DIR_OVERRIDE:-${TARGET_ROOT}/build}"
RUN_DIR="${TARGET_ROOT}/run"
LOGS_DIR="${TARGET_ROOT}/logs"
VERIFY_DIR="${TARGET_ROOT}/verify"
VERIFY_SCRIPT="${REPO_ROOT}/scripts/verify_atomic_commit.sh"

PROXY_DIR=""
WORK_SCRATCH=""
cleanup() {
    local rc=$?
    cd / 2>/dev/null || true
    if [[ -n "$PROXY_DIR" && -d "$PROXY_DIR" ]]; then
        rm -rf "$PROXY_DIR"
    fi
    if [[ -n "$WORK_SCRATCH" && -d "$WORK_SCRATCH" ]]; then
        rm -rf "$WORK_SCRATCH"
    fi
    return "$rc"
}
trap cleanup EXIT

t_start=$(date +%s)
echo "================================================================================"
echo "[mr523_verify] MR !523 Post-Fit-Only KalmanFitterTool Covariance Fix Verification"
echo "[mr523_verify] Target root  : ${TARGET_ROOT}"
echo "[mr523_verify] Source dir   : ${SRC_DIR}"
echo "[mr523_verify] Build dir    : ${BUILD_DIR}"
echo "[mr523_verify] Run dir      : ${RUN_DIR}"
echo "[mr523_verify] Base SHA     : ${BASE_SHA}"
echo "[mr523_verify] Frozen base  : ${FROZEN_BASE_RUN}"
echo "[mr523_verify] Patch file   : ${PATCH_FILE}"
echo "[mr523_verify] Packages     : ${PACKAGES}"
echo "[mr523_verify] Jobs         : ${JOBS} (skip_ab=${SKIP_AB}, CCACHE_DISABLE=${CCACHE_DISABLE})"
echo "[mr523_verify] Hostname     : $(hostname -f 2>/dev/null || hostname)"
echo "================================================================================"

# ------------------------------------------------------------------------------
# Step 0: Preflight & strict canonicalized immutability guard
# ------------------------------------------------------------------------------
echo "[mr523_verify] Step 0/5: Preflight & strict immutability checks"

for req_dir in "$CALYPSO_GIT_ORIGIN" "$FROZEN_BASE_RUN"; do
    if [[ ! -d "$req_dir" ]]; then
        echo "[mr523_verify] ERROR: Required directory missing: $req_dir" >&2
        exit 1
    fi
done

REQ_FILES=(
    "$FROZEN_BASE_RUN/setup.sh"
    "$FROZEN_BASE_RUN/cmake/CalypsoConfig.cmake"
    "$FROZEN_BASE_RUN/cmake/CalypsoConfig-targets.cmake"
    "$FROZEN_BASE_RUN/bin/faser_reco.py"
    "$FROZEN_BASE_RUN/bin/faser_ntuple_maker.py"
    "$PATCH_FILE"
    "$VERIFY_SCRIPT"
    "$SYSTEM_LIBZSTD"
)
if [[ "$SKIP_AB" -eq 0 ]]; then
    REQ_FILES+=(
        "$LCG_SETUP"
        "$UNROT_MATERIAL_MAP"
        "$DS100047_RDO"
        "$DS100048_RDO"
    )
fi

for req_file in "${REQ_FILES[@]}"; do
    if [[ ! -r "$req_file" ]]; then
        echo "[mr523_verify] ERROR: Required file missing or unreadable: $req_file" >&2
        exit 1
    fi
done

RESOLVED_BASE_SHA="$(git -C "$CALYPSO_GIT_ORIGIN" rev-parse --verify "${BASE_SHA}^{commit}")"
if [[ "$RESOLVED_BASE_SHA" != "$BASE_SHA" ]]; then
    echo "[mr523_verify] ERROR: Base SHA mismatch: expected ${BASE_SHA}, resolved ${RESOLVED_BASE_SHA}" >&2
    exit 1
fi

# Hard-refuse any canonicalized overlap between TARGET_ROOT / BUILD_DIR and
# any protected repo, worktree, frozen build, or unsafe system root.
python3 - \
    "$TARGET_ROOT" \
    "$BUILD_DIR" \
    "$REPO_ROOT" \
    "$CALYPSO_GIT_ORIGIN" \
    "$FROZEN_BASE_RUN" \
    "$(dirname "$FROZEN_BASE_RUN")" \
    "${PROTECTED_ROOTS[@]}" <<'PY'
from pathlib import Path
import sys

targets = [Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()]
protected = [Path(p).resolve() for p in sys.argv[3:]]
unsafe_roots = {Path("/").resolve(), Path("/tmp").resolve(), Path("/dev/shm").resolve()}

for t in targets:
    if t in unsafe_roots:
        raise SystemExit(f"[mr523_verify] ERROR: Refusing unsafe target path '{t}'!")
    for p in protected:
        if t == p or p in t.parents or t in p.parents:
            raise SystemExit(
                f"[mr523_verify] ERROR: Target path '{t}' overlaps protected path '{p}'!"
            )
print(f"[mr523_verify]   Immutability guard PASS ({len(protected)} protected paths checked)")
PY

if [[ "$CLEAN" -eq 1 ]]; then
    echo "[mr523_verify]   --clean specified: removing existing {src,build,run,verify} and non-condor logs"
    rm -rf "$SRC_DIR" "$BUILD_DIR" "$RUN_DIR" "$VERIFY_DIR"
    if [[ -d "$LOGS_DIR" ]]; then
        find "$LOGS_DIR" -mindepth 1 -maxdepth 1 ! -name condor -exec rm -rf {} +
    fi
else
    for existing in "$SRC_DIR" "$BUILD_DIR" "$RUN_DIR"; do
        if [[ -e "$existing" ]]; then
            echo "[mr523_verify] ERROR: Target already exists: ${existing} (pass --clean to rebuild)" >&2
            exit 1
        fi
    done
fi

mkdir -p "$TARGET_ROOT" "$LOGS_DIR" "$VERIFY_DIR"

SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"
WORK_SCRATCH="$(mktemp -d "${SCRATCH_BASE}/mr523_kf_cov_fix_work.XXXXXX")"
echo "[mr523_verify]   Worker scratch : ${WORK_SCRATCH}"

# ------------------------------------------------------------------------------
# Step 1: Isolated checkout of 17d5d485 + 4-file patch scope gate
# ------------------------------------------------------------------------------
echo "[mr523_verify] Step 1/5: Isolated checkout at ${BASE_SHA} & 4-file patch scope gate"

git clone --quiet --no-checkout --shared "$CALYPSO_GIT_ORIGIN" "$SRC_DIR"
git -C "$SRC_DIR" checkout --quiet -b verify/mr523-postfit-cov-fix "$BASE_SHA"

git -C "$SRC_DIR" apply --check "$PATCH_FILE"
git -C "$SRC_DIR" apply --index "$PATCH_FILE"

ACTUAL_CHANGED="$(git -C "$SRC_DIR" diff --cached --name-only | LC_ALL=C sort)"
EXPECTED_CHANGED="$(printf '%s\n' \
    "Tracking/Acts/FaserActsKalmanFilter/CMakeLists.txt" \
    "Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterHelpers.h" \
    "Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx" \
    "Tracking/Acts/FaserActsKalmanFilter/test/KalmanFitterCovarianceInflation_test.cxx" \
    | LC_ALL=C sort)"

if [[ "$ACTUAL_CHANGED" != "$EXPECTED_CHANGED" ]]; then
    echo "[mr523_verify] ERROR: Patch modified unexpected file set!" >&2
    echo "--- Expected ---" >&2
    printf '%s\n' "$EXPECTED_CHANGED" >&2
    echo "--- Actual ---" >&2
    printf '%s\n' "$ACTUAL_CHANGED" >&2
    exit 1
fi

if [[ -n "$(git -C "$SRC_DIR" diff --cached -- Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.h)" ]]; then
    echo "[mr523_verify] ERROR: src/KalmanFitterTool.h must have 0 bytes changed!" >&2
    exit 1
fi

git -C "$SRC_DIR" diff --cached --check

git -C "$SRC_DIR" \
    -c user.name="mr523-verifier" \
    -c user.email="mr523-verify@local" \
    commit --quiet -m "fix(kalman): inflate full seed covariance in KalmanFitterTool and remove duplicate fit() scaling"

SRC_HEAD_SHA="$(git -C "$SRC_DIR" rev-parse HEAD)"
echo "[mr523_verify]   Exact 4-file patch applied cleanly (KalmanFitterTool.h 0 diff); local HEAD=${SRC_HEAD_SHA}"

# ------------------------------------------------------------------------------
# Step 2 & 3: Temporary /dev/shm base-run proxy + 1-package build + immediate cleanup
# ------------------------------------------------------------------------------
echo "[mr523_verify] Step 2/5: Creating temporary /dev/shm base-run proxy for CMake"

PROXY_PARENT="/dev/shm"
if [[ ! -d "$PROXY_PARENT" || ! -w "$PROXY_PARENT" ]]; then
    PROXY_PARENT="/tmp"
fi
PROXY_DIR="$(mktemp -d "${PROXY_PARENT}/mr523_base_run_proxy.XXXXXX")"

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
    print(f"[mr523_verify]   Rewrote stale libzstd path in proxy -> {replacement}")
else:
    print("[mr523_verify]   Stale libzstd token not present in proxy CalypsoConfig-targets.cmake")

rel_ext_token = (
    "${Calypso_INSTALL_DIR}/../../../../AthenaExternals/"
    "${AthenaExternals_VERSION}/InstallArea/${AthenaExternals_PLATFORM}/"
)
if rel_ext_token in text:
    n_ext = text.count(rel_ext_token)
    text = text.replace(rel_ext_token, "${AthenaExternals_INSTALL_DIR}")
    print(
        f"[mr523_verify]   Rewrote {n_ext} relative Calypso_INSTALL_DIR/../../../../AthenaExternals "
        "path(s) -> ${AthenaExternals_INSTALL_DIR}"
    )

cmake_file.write_text(text, encoding="utf-8")
if "/tmp/sazhang_mr_bld_full" in text:
    raise SystemExit("[mr523_verify] ERROR: Remaining /tmp/sazhang_mr_bld_full path in proxy cmake!")
if rel_ext_token in text:
    raise SystemExit("[mr523_verify] ERROR: Remaining relative AthenaExternals path in proxy cmake!")
PY

if grep -rn "/tmp/sazhang_mr_bld_full" "${PROXY_DIR}/cmake/" >/dev/null 2>&1; then
    echo "[mr523_verify] ERROR: Stale /tmp/sazhang_mr_bld_full reference remains in proxy cmake!" >&2
    exit 1
fi

echo "[mr523_verify] Step 3/5: Building & installing 1-package WorkDir overlay (${PACKAGES})"

"$VERIFY_SCRIPT" \
    --source-dir "$SRC_DIR" \
    --base-run "$PROXY_DIR" \
    --base-ref "$BASE_SHA" \
    --build-dir "$BUILD_DIR" \
    --install-prefix "$RUN_DIR" \
    --packages "$PACKAGES" \
    --no-abi-closure \
    -j "$JOBS" \
    --component-check \
    --clean \
    2>&1 | tee "${LOGS_DIR}/verify_atomic_commit.log"

if [[ ! -f "${BUILD_DIR}/cmake_configure.log" ]]; then
    echo "[mr523_verify] ERROR: Missing ${BUILD_DIR}/cmake_configure.log" >&2
    exit 1
fi
cp -p "${BUILD_DIR}/cmake_configure.log" "${LOGS_DIR}/cmake_configure.log"
if ! grep -Fq "libchecker_gccplugins.so" "${BUILD_DIR}/cmake_configure.log"; then
    echo "[mr523_verify] ERROR: Thread-safety checker libchecker_gccplugins.so not observed in cmake_configure.log!" >&2
    exit 1
fi
echo "[mr523_verify]   Verified libchecker_gccplugins.so active in cmake_configure.log"

# Immediately destroy proxy so NO downstream check can ever see it.
rm -rf "$PROXY_DIR"
PROXY_DIR=""

if grep -rn "mr523_base_run_proxy" "${RUN_DIR}/setup.sh" "${RUN_DIR}/env_setup.sh" "${RUN_DIR}/cmake" >/dev/null 2>&1; then
    echo "[mr523_verify] ERROR: Proxy path leaked into installed ${RUN_DIR}!" >&2
    exit 1
fi

INSTALLED_PKGS="$(awk 'NF && $1 !~ /^#/ {print $1}' "${RUN_DIR}/packages.txt" | LC_ALL=C sort)"
if [[ "$INSTALLED_PKGS" != "$PACKAGES" ]]; then
    echo "[mr523_verify] ERROR: ${RUN_DIR}/packages.txt must contain ONLY '${PACKAGES}', got:" >&2
    printf '%s\n' "$INSTALLED_PKGS" >&2
    exit 1
fi

INSTALLED_LIBS="$(find "${RUN_DIR}/lib" -maxdepth 1 -type f -name 'lib*.so' -printf '%f\n' | LC_ALL=C sort)"
if [[ "$INSTALLED_LIBS" != "libFaserActsKalmanFilter.so" ]]; then
    echo "[mr523_verify] ERROR: ${RUN_DIR}/lib must contain ONLY libFaserActsKalmanFilter.so, got:" >&2
    printf '%s\n' "$INSTALLED_LIBS" >&2
    exit 1
fi
echo "[mr523_verify]   Zero proxy leakage, exact 1 package, exact 1 installed .so verified!"

# ------------------------------------------------------------------------------
# Pristine Athena environment helpers (NEVER name locals `cmd` or `asetup_dir`
# because AtlasSetup's sys_exe-alias.sh can clobber them!)
# ------------------------------------------------------------------------------
run_in_unmod_17d5d485_env() {
    local _mr523_work_cwd="$1"
    shift
    local -a _mr523_cmd=("$@")
    if [[ ${#_mr523_cmd[@]} -eq 0 ]]; then
        echo "[mr523_verify] ERROR: run_in_unmod_17d5d485_env requires a command" >&2
        return 2
    fi
    local _mr523_asetup_dir="${_mr523_work_cwd}/_asetup_env"
    mkdir -p "$_mr523_asetup_dir" "$_mr523_work_cwd"
    (
        set +eu
        set --
        # shellcheck disable=SC1091
        source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null || exit 1
        cd "$_mr523_asetup_dir" || exit 1
        # shellcheck disable=SC1091,SC2154
        source "${AtlasSetup}/scripts/asetup.sh" --input="${SRC_DIR}/asetup.faser" Athena,24.0.41 </dev/null >/dev/null || exit 1
        unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP
        unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP
        unset Calypso_DIR WorkDir_DIR
        unset FASER_ACTS_MATERIAL_MAP FASER_ACTS_UNROTATED_MATERIAL_MAP
        # shellcheck disable=SC1091
        source "${FROZEN_BASE_RUN}/setup.sh" </dev/null || exit 1
        set -eu
        cd "$_mr523_work_cwd"
        "${_mr523_cmd[@]}"
    )
}

run_in_fixed_17d5d485_env() {
    local _mr523_work_cwd="$1"
    shift
    local -a _mr523_cmd=("$@")
    if [[ ${#_mr523_cmd[@]} -eq 0 ]]; then
        echo "[mr523_verify] ERROR: run_in_fixed_17d5d485_env requires a command" >&2
        return 2
    fi
    local _mr523_asetup_dir="${_mr523_work_cwd}/_asetup_env"
    mkdir -p "$_mr523_asetup_dir" "$_mr523_work_cwd"
    (
        set +eu
        set --
        # shellcheck disable=SC1091
        source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null || exit 1
        cd "$_mr523_asetup_dir" || exit 1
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
        cd "$_mr523_work_cwd"
        "${_mr523_cmd[@]}"
    )
}

# ------------------------------------------------------------------------------
# Step 4: Real frozen base precedence, ABI header check & 3/3 CTests
# ------------------------------------------------------------------------------
echo "[mr523_verify] Step 4/5: Real frozen Tier-3 precedence, ABI header check & 3/3 CTests"

run_in_fixed_17d5d485_env "${WORK_SCRATCH}/libcheck" python3 - "$FROZEN_BASE_RUN" "$RUN_DIR" <<'PY'
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

base_run = Path(sys.argv[1]).resolve()
overlay_run = Path(sys.argv[2]).resolve()

ld_path = os.environ.get("LD_LIBRARY_PATH", "")
py_path = os.environ.get("PYTHONPATH", "")
calypso_dir = os.environ.get("Calypso_DIR", "")
workdir_dir = os.environ.get("WorkDir_DIR", "")

assert "proxy" not in ld_path.lower(), f"Unexpected proxy in LD_LIBRARY_PATH: {ld_path}"
assert "proxy" not in py_path.lower(), f"Unexpected proxy in PYTHONPATH: {py_path}"
for forbidden in ("exp_stage16_", "exp_stage15_", "base_9efc808c"):
    assert forbidden not in ld_path, f"Forbidden '{forbidden}' leaked into LD_LIBRARY_PATH: {ld_path}"
    assert forbidden not in py_path, f"Forbidden '{forbidden}' leaked into PYTHONPATH: {py_path}"

assert "FASER_ACTS_MATERIAL_MAP" not in os.environ, "FASER_ACTS_MATERIAL_MAP unexpectedly set"
assert "FASER_ACTS_UNROTATED_MATERIAL_MAP" not in os.environ, "FASER_ACTS_UNROTATED_MATERIAL_MAP unexpectedly set"
assert Path(calypso_dir).resolve() == base_run, f"Calypso_DIR mismatch: {calypso_dir} != {base_run}"
assert Path(workdir_dir).resolve() == overlay_run, f"WorkDir_DIR mismatch: {workdir_dir} != {overlay_run}"

ld_entries = [Path(p).resolve() for p in ld_path.split(":") if p]
overlay_lib = (overlay_run / "lib").resolve()
base_lib = (base_run / "lib").resolve()
assert overlay_lib in ld_entries and base_lib in ld_entries, "Missing overlay or base lib dir in LD_LIBRARY_PATH"
assert ld_entries.index(overlay_lib) < ld_entries.index(base_lib), "Overlay lib dir does not precede base lib dir"

def first_hit(lib_name: str) -> Path | None:
    for d in ld_entries:
        cand = d / lib_name
        if cand.is_file():
            return cand.resolve()
    return None

kf_hit = first_hit("libFaserActsKalmanFilter.so")
kf_exp = (overlay_lib / "libFaserActsKalmanFilter.so").resolve()
assert kf_hit == kf_exp, f"libFaserActsKalmanFilter.so resolved to {kf_hit}, expected {kf_exp}"
print(f"  [precedence OK] libFaserActsKalmanFilter.so -> {kf_hit}")

for base_only_lib in (
    "libFaserActsGeometry.so",
    "libFaserActsGeometryLib.so",
    "libNtupleDumper.so",
    "libTrkAlgorithms.so",
):
    hit = first_hit(base_only_lib)
    exp = (base_lib / base_only_lib).resolve()
    assert hit == exp, f"{base_only_lib} resolved to {hit}, expected {exp}"
    print(f"  [base-only OK]  {base_only_lib} -> {hit}")

ctypes.CDLL(str(kf_exp), mode=os.RTLD_GLOBAL)
print(f"  [CDLL OK]       Loaded {kf_exp}")
PY

ABI_CHECK_TXT="${VERIFY_DIR}/abi_header_check.txt"
python3 - "$SRC_DIR" "$BASE_SHA" "$ABI_CHECK_TXT" <<'PY'
import hashlib
import subprocess
import sys
from pathlib import Path

src_dir = Path(sys.argv[1])
base_sha = sys.argv[2]
out_txt = Path(sys.argv[3])
rel_hdr = "Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.h"

base_bytes = subprocess.check_output(["git", "-C", str(src_dir), "show", f"{base_sha}:{rel_hdr}"])
cur_bytes = (src_dir / rel_hdr).read_bytes()
base_sha256 = hashlib.sha256(base_bytes).hexdigest()
cur_sha256 = hashlib.sha256(cur_bytes).hexdigest()
assert base_bytes == cur_bytes, f"ABI VIOLATION: {rel_hdr} changed! base={base_sha256} cur={cur_sha256}"

report = (
    f"header: {rel_hdr}\n"
    f"base_sha: {base_sha}\n"
    f"base_sha256: {base_sha256}\n"
    f"current_sha256: {cur_sha256}\n"
    f"byte_identical: true\n"
    f"bytes: {len(cur_bytes)}\n"
)
out_txt.write_text(report, encoding="utf-8")
print(f"[mr523_verify]   ABI header check PASS ({rel_hdr}: {cur_sha256[:16]}... byte-identical)")
PY

CTEST_LOG="${LOGS_DIR}/ctest_real_frozen_base.log"
CTEST_LIST="$(run_in_fixed_17d5d485_env "${WORK_SCRATCH}/ctest_list" ctest --test-dir "$BUILD_DIR" -N)"
CTEST_COUNT="$(printf '%s\n' "$CTEST_LIST" | awk '/Total Tests:/ {print $3}')"
if [[ "${CTEST_COUNT:-0}" -ne 3 ]]; then
    echo "[mr523_verify] ERROR: Expected exactly 3 registered CTests, found ${CTEST_COUNT:-0}" >&2
    printf '%s\n' "$CTEST_LIST" >&2
    exit 1
fi
for req_ctest in \
    "FaserActsKalmanFilter_CandidateIsolatedSmoothing_test_ctest" \
    "FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest" \
    "FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest"; do
    if ! printf '%s\n' "$CTEST_LIST" | grep -Fq "$req_ctest"; then
        echo "[mr523_verify] ERROR: Required CTest '${req_ctest}' not registered!" >&2
        exit 1
    fi
done

echo "[mr523_verify]   Running all ${CTEST_COUNT} FaserActsKalmanFilter CTests against REAL frozen base..."
run_in_fixed_17d5d485_env "${WORK_SCRATCH}/ctest_run" \
    ctest --test-dir "$BUILD_DIR" --output-on-failure \
    2>&1 | tee "$CTEST_LOG"

if ! grep -Fq "100% tests passed, 0 tests failed out of 3" "$CTEST_LOG"; then
    echo "[mr523_verify] ERROR: CTest log did not confirm 3/3 passed!" >&2
    exit 1
fi
echo "[mr523_verify]   CTest PASS (3/3)"

# ------------------------------------------------------------------------------
# Step 5: 8-Core Parallel 5,000-Event MC24 3ST Real-Reco A/B Verification
# ------------------------------------------------------------------------------
AB_SUMMARY_JSON="${VERIFY_DIR}/mr523_ab_summary.json"
AB_STATUS="skipped"

stage_rdo() {
    local src_rdo="$1"
    local dst_rdo="$2"
    local allow_stage="$3"
    local src_bytes dst_bytes

    src_bytes="$(stat -c%s "$src_rdo" 2>/dev/null || echo 0)"
    if [[ "$allow_stage" -eq 1 ]]; then
        if command -v xrdcp >/dev/null 2>&1; then
            if xrdcp --nopbar --force --streams 4 "root://eospublic.cern.ch/${src_rdo}" "$dst_rdo" >&2 && [[ -s "$dst_rdo" ]]; then
                dst_bytes="$(stat -c%s "$dst_rdo" 2>/dev/null || echo 0)"
                if [[ "$src_bytes" -eq 0 || "$dst_bytes" -eq "$src_bytes" ]]; then
                    printf '%s' "$dst_rdo"
                    return 0
                fi
                rm -f "$dst_rdo"
            else
                rm -f "$dst_rdo"
            fi
        fi
        if cp -f "$src_rdo" "$dst_rdo" && [[ -s "$dst_rdo" ]]; then
            dst_bytes="$(stat -c%s "$dst_rdo" 2>/dev/null || echo 0)"
            if [[ "$src_bytes" -eq 0 || "$dst_bytes" -eq "$src_bytes" ]]; then
                printf '%s' "$dst_rdo"
                return 0
            fi
            rm -f "$dst_rdo"
        else
            rm -f "$dst_rdo"
        fi
    fi
    printf '%s' "$src_rdo"
}

run_ab_subtask() {
    local dsid="$1"
    local chunk="$2"
    local sub_skip="$3"
    local sub_nev="$4"
    local arm="$5"
    local rdo_path="$6"
    local sub_dir="${WORK_SCRATCH}/ab/ds${dsid}_c${chunk}_${arm}"

    mkdir -p "$sub_dir"

    local env_fn=""
    local expected_kf_root=""
    local geo_flag=""
    local -a ntup_geo_args=()

    case "$arm" in
        unmod_rot)
            env_fn="run_in_unmod_17d5d485_env"
            expected_kf_root="$FROZEN_BASE_RUN"
            geo_flag="--geometryRotation"
            ntup_geo_args=(--geometryRotation)
            ;;
        fixed_rot)
            env_fn="run_in_fixed_17d5d485_env"
            expected_kf_root="$RUN_DIR"
            geo_flag="--geometryRotation"
            ntup_geo_args=(--geometryRotation)
            ;;
        unmod_unrot)
            env_fn="run_in_unmod_17d5d485_env"
            expected_kf_root="$FROZEN_BASE_RUN"
            geo_flag="--no-geometryRotation"
            ntup_geo_args=(--no-geometryRotation --materialMap "$UNROT_MATERIAL_MAP")
            ;;
        fixed_unrot)
            env_fn="run_in_fixed_17d5d485_env"
            expected_kf_root="$RUN_DIR"
            geo_flag="--no-geometryRotation"
            ntup_geo_args=(--no-geometryRotation --materialMap "$UNROT_MATERIAL_MAP")
            ;;
        *)
            echo "[mr523_verify] ERROR: Unknown A/B arm: ${arm}" >&2
            return 2
            ;;
    esac

    # Verify exact libFaserActsKalmanFilter.so first-hit in this subtask's env
    "$env_fn" "$sub_dir" python3 - "$expected_kf_root" "$RUN_DIR" "$arm" <<'PY' > "${sub_dir}/env_check.log" 2>&1
import os
import sys
from pathlib import Path

exp_root = Path(sys.argv[1]).resolve()
overlay_root = Path(sys.argv[2]).resolve()
arm = sys.argv[3]
ld_path = os.environ.get("LD_LIBRARY_PATH", "")
ld_entries = [Path(p).resolve() for p in ld_path.split(":") if p]
if arm.startswith("unmod_"):
    assert str(overlay_root) not in ld_path, f"Overlay leaked into {arm} LD_LIBRARY_PATH!"
hit = None
for d in ld_entries:
    cand = d / "libFaserActsKalmanFilter.so"
    if cand.is_file():
        hit = cand.resolve()
        break
exp = (exp_root / "lib" / "libFaserActsKalmanFilter.so").resolve()
assert hit == exp, f"{arm}: libFaserActsKalmanFilter.so first-hit={hit}, expected={exp}"
print(f"{arm} first-hit OK: {hit}")
PY

    # 1) Real 3ST reconstruction (`faser_reco.py`)
    "$env_fn" "$sub_dir" \
        "${FROZEN_BASE_RUN}/bin/faser_reco.py" \
        "$rdo_path" \
        --isMC \
        --geom TI12MC04 \
        --noIFT \
        --skip "$sub_skip" \
        --nevents "$sub_nev" \
        "$geo_flag" \
        > "${sub_dir}/reco.log" 2>&1

    # Strict reco.log assertions (-a handles any stray non-text bytes in Athena logs)
    if [[ "$arm" == *_rot ]]; then
        grep -aFq "GeometryRotation is: true" "${sub_dir}/reco.log" || {
            echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} reco.log missing 'GeometryRotation is: true'" >&2
            return 11
        }
        grep -aFq "material-maps-alma9-rotated-rowmajor.json" "${sub_dir}/reco.log" || {
            echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} reco.log missing material-maps-alma9-rotated-rowmajor.json" >&2
            return 12
        }
    else
        grep -aFq "GeometryRotation is: false" "${sub_dir}/reco.log" || {
            echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} reco.log missing 'GeometryRotation is: false'" >&2
            return 13
        }
        grep -aFq "material-maps-alma9.json" "${sub_dir}/reco.log" || {
            echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} reco.log missing material-maps-alma9.json" >&2
            return 14
        }
        if grep -aFq "rotated-rowmajor" "${sub_dir}/reco.log"; then
            echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} reco.log unexpectedly mentions rotated-rowmajor" >&2
            return 15
        fi
    fi
    if grep -aFq "Ignoring non-positive or non-finite SeedCovarianceScale" "${sub_dir}/reco.log"; then
        echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} reco.log emitted SeedCovarianceScale warning" >&2
        return 16
    fi
    if grep -aEq '(^|[[:space:]])FATAL([[:space:]]|$)' "${sub_dir}/reco.log"; then
        echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} reco.log contains FATAL" >&2
        return 17
    fi

    # Locate exact 1 non-empty *-xAOD.root
    local -a xaod_matches=()
    shopt -s nullglob
    xaod_matches=("${sub_dir}"/*-xAOD.root)
    shopt -u nullglob
    if [[ "${#xaod_matches[@]}" -ne 1 || ! -s "${xaod_matches[0]}" ]]; then
        echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} expected 1 non-empty *-xAOD.root, found ${#xaod_matches[@]}" >&2
        return 18
    fi
    local xaod_file="${xaod_matches[0]}"

    # 2) Ntuples on SAME xAOD (backward & forward), removing PoolFileCatalog.xml* before each call
    rm -f "${sub_dir}"/PoolFileCatalog.xml*
    "$env_fn" "$sub_dir" \
        "${FROZEN_BASE_RUN}/bin/faser_ntuple_maker.py" \
        "$xaod_file" \
        --isMC \
        --geom TI12MC04 \
        --CKFTrackType backward \
        --outfile "${sub_dir}/phys_3st_bwd.root" \
        "${ntup_geo_args[@]}" \
        > "${sub_dir}/ntup_3st_bwd.log" 2>&1

    if grep -aEq '(^|[[:space:]])FATAL([[:space:]]|$)' "${sub_dir}/ntup_3st_bwd.log"; then
        echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} ntup_3st_bwd.log contains FATAL" >&2
        return 19
    fi
    if [[ ! -s "${sub_dir}/phys_3st_bwd.root" ]]; then
        echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} missing/empty phys_3st_bwd.root" >&2
        return 20
    fi

    rm -f "${sub_dir}"/PoolFileCatalog.xml*
    "$env_fn" "$sub_dir" \
        "${FROZEN_BASE_RUN}/bin/faser_ntuple_maker.py" \
        "$xaod_file" \
        --isMC \
        --geom TI12MC04 \
        --CKFTrackType forward \
        --outfile "${sub_dir}/phys_3st_fwd.root" \
        "${ntup_geo_args[@]}" \
        > "${sub_dir}/ntup_3st_fwd.log" 2>&1

    if grep -aEq '(^|[[:space:]])FATAL([[:space:]]|$)' "${sub_dir}/ntup_3st_fwd.log"; then
        echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} ntup_3st_fwd.log contains FATAL" >&2
        return 21
    fi
    if [[ ! -s "${sub_dir}/phys_3st_fwd.root" ]]; then
        echo "[mr523_verify] ERROR: ${dsid}_c${chunk}_${arm} missing/empty phys_3st_fwd.root" >&2
        return 22
    fi

    # Immediately remove large scratch xAOD & catalog/asetup scratch
    rm -f "$xaod_file" "${sub_dir}"/PoolFileCatalog.xml*
    rm -rf "${sub_dir}/_asetup_env" "${sub_dir}/tmp"
    touch "${sub_dir}/subtask.ok"
    echo "[mr523_verify]   [subtask OK] ds${dsid}_c${chunk}_${arm} (skip=${sub_skip}, nev=${sub_nev})"
}

if [[ "$SKIP_AB" -eq 0 ]]; then
    echo "[mr523_verify] Step 5/5: 8-core parallel 5,000-event MC24 3ST real-reco A/B verification"

    mkdir -p "${WORK_SCRATCH}/rdo" "${WORK_SCRATCH}/ab"
    FREE_KB="$(df -Pk "$WORK_SCRATCH" | awk 'NR==2 {print $4}')"
    MIN_FREE_KB=$(( 18 * 1024 * 1024 ))
    ALLOW_STAGE=0
    if [[ -n "$FREE_KB" && "$FREE_KB" -ge "$MIN_FREE_KB" ]]; then
        ALLOW_STAGE=1
        echo "[mr523_verify]   Staging both MC24 RDOs onto scratch (free=$((FREE_KB / 1024 / 1024)) GB >= 18 GB)..."
    else
        echo "[mr523_verify]   Scratch free < 18 GB (free=$((${FREE_KB:-0} / 1024 / 1024)) GB); using direct EOS RDO paths"
    fi

    # Preserve original RDO basenames so faser_reco.py / faser_ntuple_maker.py
    # hyphen-delimited filename parsing (`firststem.split('-')[2]`) works identically.
    LOCAL_RDO_100047="$(stage_rdo "$DS100047_RDO" "${WORK_SCRATCH}/rdo/$(basename "$DS100047_RDO")" "$ALLOW_STAGE")"
    LOCAL_RDO_100048="$(stage_rdo "$DS100048_RDO" "${WORK_SCRATCH}/rdo/$(basename "$DS100048_RDO")" "$ALLOW_STAGE")"
    echo "[mr523_verify]   RDO 100047 -> ${LOCAL_RDO_100047}"
    echo "[mr523_verify]   RDO 100048 -> ${LOCAL_RDO_100048}"

    # Build 16 single-core subtask specs: 2 datasets x 2 subchunks (0..1249, 1250..2499) x 4 arms
    declare -a SUBTASK_PIDS=()
    declare -a SUBTASK_LABELS=()
    declare -a SUBTASK_DIRS=()
    ACTIVE_SLOTS=0
    SUBTASK_FAILED=0

    for dsid in 100047 100048; do
        rdo_use="$LOCAL_RDO_100047"
        if [[ "$dsid" == "100048" ]]; then
            rdo_use="$LOCAL_RDO_100048"
        fi
        for chunk in 0 1; do
            sub_skip=$(( chunk * 1250 ))
            for arm in unmod_rot fixed_rot unmod_unrot fixed_unrot; do
                while [[ "$ACTIVE_SLOTS" -ge "$JOBS" ]]; do
                    if ! wait -n; then
                        SUBTASK_FAILED=1
                    fi
                    ACTIVE_SLOTS=$(( ACTIVE_SLOTS - 1 ))
                done
                label="ds${dsid}_c${chunk}_${arm}"
                run_ab_subtask "$dsid" "$chunk" "$sub_skip" 1250 "$arm" "$rdo_use" &
                SUBTASK_PIDS+=("$!")
                SUBTASK_LABELS+=("$label")
                SUBTASK_DIRS+=("${WORK_SCRATCH}/ab/${label}")
                ACTIVE_SLOTS=$(( ACTIVE_SLOTS + 1 ))
            done
        done
    done

    for idx in "${!SUBTASK_PIDS[@]}"; do
        if ! wait "${SUBTASK_PIDS[$idx]}" || [[ ! -f "${SUBTASK_DIRS[$idx]}/subtask.ok" ]]; then
            SUBTASK_FAILED=1
            fail_label="${SUBTASK_LABELS[$idx]}"
            fail_dir="${SUBTASK_DIRS[$idx]}"
            echo "[mr523_verify] ERROR: Subtask failed: ${fail_label}" >&2
            mkdir -p "${LOGS_DIR}/failed_subtasks/${fail_label}"
            cp -f "${fail_dir}"/*.log "${LOGS_DIR}/failed_subtasks/${fail_label}/" 2>/dev/null || true
            for lf in "${fail_dir}/reco.log" "${fail_dir}/ntup_3st_bwd.log" "${fail_dir}/ntup_3st_fwd.log" "${fail_dir}/env_check.log"; do
                if [[ -f "$lf" ]]; then
                    echo "--- tail ${fail_label}/$(basename "$lf") ---" >&2
                    tail -n 25 "$lf" >&2 || true
                fi
            done
        fi
    done

    # Delete staged local RDOs immediately before reduction
    rm -rf "${WORK_SCRATCH}/rdo"

    if [[ "$SUBTASK_FAILED" -ne 0 ]]; then
        echo "[mr523_verify] ERROR: One or more A/B subtasks failed (logs saved under ${LOGS_DIR}/failed_subtasks/)" >&2
        exit 1
    fi
    echo "[mr523_verify]   All 16/16 A/B subtasks succeeded; reducing 5,000 aligned events under LCG_107..."

    # Run LCG_107 Python reduction & strict acceptance gate evaluation in a pristine subshell
    (
        set +eu
        unset ATLAS_LOCAL_ROOT_BASE AtlasVersion Calypso_DIR WorkDir_DIR PYTHONPATH
        # shellcheck disable=SC1090
        source "$LCG_SETUP" </dev/null >/dev/null || exit 1
        set -eu
        python3 - "$REPO_ROOT" "${WORK_SCRATCH}/ab" "$AB_SUMMARY_JSON" "$BASE_SHA" "$SRC_HEAD_SHA" <<'PY'
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import socket
import sys
from typing import Any

import numpy as np
import uproot

repo_root = Path(sys.argv[1]).resolve()
ab_root = Path(sys.argv[2]).resolve()
out_json = Path(sys.argv[3]).resolve()
base_sha = sys.argv[4]
src_head_sha = sys.argv[5]

if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from analysis.stage16_matrix_analyze import (  # noqa: E402
    compute_charge_misid_stats,
    compute_iqr68_stats,
    compute_paired_misid_ratio,
    compute_signed_qop_residual_from_qp,
    fit_truncated_poisson_gaussian,
)

ARMS = ("unmod_rot", "fixed_rot", "unmod_unrot", "fixed_unrot")
COLS = ("3st_bwd", "3st_fwd")
DATASETS = ((100047, 13, -1), (100048, -13, 1))
CHUNKS = ((0, 0, 1250), (1, 1250, 1250))

MASK_ST1 = 0x03F000
MASK_ST2 = 0x000FC0
MASK_ST3 = 0x00003F
MIN_PURITY = 0.70
MAX_ALIGN_DP_MEV = 1.0e-3

SLICES: tuple[tuple[str, float, float], ...] = (
    ("all_momenta", 0.0, float("inf")),
    ("ge_1TeV", 1000.0, float("inf")),
    ("100_300", 100.0, 300.0),
    ("300_1000", 300.0, 1000.0),
    ("1000_5000", 1000.0, 5000.0),
)


def _extract_primary_muon_event(
    pdg_arr: np.ndarray,
    p_arr: np.ndarray,
    bc_arr: np.ndarray | None,
) -> tuple[int, int, int, float]:
    n = int(len(pdg_arr))
    if n == 0 or len(p_arr) != n:
        return 0, 0, -1, -1.0
    chosen = -1
    best_bc = (1 << 62)
    has_bc = bc_arr is not None and len(bc_arr) == n
    if has_bc:
        for i in range(n):
            if abs(int(pdg_arr[i])) != 13:
                continue
            bc = int(bc_arr[i])
            if 0 < bc < 200000 and bc < best_bc:
                best_bc = bc
                chosen = i
    if chosen < 0:
        for i in range(n):
            if abs(int(pdg_arr[i])) == 13:
                chosen = i
                break
    if chosen < 0:
        return 0, 0, -1, -1.0
    pdg = int(pdg_arr[chosen])
    q_true = -1 if pdg == 13 else (1 if pdg == -13 else 0)
    barcode = int(bc_arr[chosen]) if has_bc else -1
    p_mev = float(p_arr[chosen])
    return pdg, q_true, barcode, p_mev


def _resolve_n_measurements(
    n_tracks: int,
    n_meas_ev: np.ndarray | None,
    hitset_ev: np.ndarray | None,
    ndof_ev: np.ndarray,
    counters: dict[str, int],
) -> list[int]:
    if n_tracks == 0:
        return []
    if n_meas_ev is not None and len(n_meas_ev) == n_tracks:
        return [int(x) for x in n_meas_ev]
    if (
        n_meas_ev is not None
        and hitset_ev is not None
        and len(hitset_ev) == len(n_meas_ev)
        and len(n_meas_ev) > n_tracks
    ):
        filtered: list[int] = []
        for j in range(len(n_meas_ev)):
            hs = int(hitset_ev[j])
            if (hs & MASK_ST1) and (hs & MASK_ST2) and (hs & MASK_ST3):
                filtered.append(int(n_meas_ev[j]))
        if len(filtered) == n_tracks:
            counters["n_nmeas_hitset_realigned"] += 1
            return filtered
    counters["n_nmeas_ndof_fallback"] += 1
    out: list[int] = []
    for i in range(n_tracks):
        nd = float(ndof_ev[i])
        out.append(int(round(nd)) + 5 if math.isfinite(nd) else 0)
    return out


def _read_phys_file(fpath: Path, expected_n: int) -> dict[str, Any]:
    with uproot.open(fpath) as rf:
        if "nt" not in rf:
            raise RuntimeError(f"Missing TTree 'nt' in {fpath}")
        tree = rf["nt"]
        avail = set(tree.keys())
        req = [
            "eventID",
            "longTracks",
            "truth_pdg",
            "truth_P",
            "Track_p0",
            "Track_px0",
            "Track_py0",
            "Track_pz0",
            "Track_Chi2",
            "Track_nDoF",
            "Track_nLayers",
            "Track_charge",
            "Track_InStation1",
            "Track_InStation2",
            "Track_InStation3",
            "Track_r_atMaxRadius",
        ]
        for b in req:
            if b not in avail:
                raise RuntimeError(f"Missing required branch '{b}' in {fpath}")

        bc_branch = "truth_barcode" if "truth_barcode" in avail else (
            "truthParticleBarcode" if "truthParticleBarcode" in avail else None
        )
        opt = [
            b
            for b in (
                bc_branch,
                "Track_nMeasurements",
                "Track_hitSet",
                "Track_X_atVetoNu",
                "Track_Y_atVetoNu",
                "t_barcode",
                "t_truthHitRatio",
            )
            if b is not None and b in avail
        ]
        data = tree.arrays(req + opt, library="np")

    n_ent = int(len(data["eventID"]))
    if n_ent != expected_n:
        raise RuntimeError(f"Entry count mismatch in {fpath}: got {n_ent}, expected {expected_n}")

    event_id = np.asarray(data["eventID"], dtype=np.int64)
    long_tracks = np.asarray(data["longTracks"], dtype=np.int64)
    truth_pdg = np.empty(n_ent, dtype=np.int32)
    q_true = np.empty(n_ent, dtype=np.int8)
    primary_bc = np.empty(n_ent, dtype=np.int64)
    p_gen_mev = np.empty(n_ent, dtype=np.float64)

    prl_pass = np.zeros(n_ent, dtype=np.bool_)
    prl_q = np.zeros(n_ent, dtype=np.int8)
    prl_p0_gev = np.full(n_ent, np.nan, dtype=np.float64)
    counters = {"n_nmeas_hitset_realigned": 0, "n_nmeas_ndof_fallback": 0}

    has_bc = bc_branch is not None and bc_branch in data
    has_nmeas = "Track_nMeasurements" in data
    has_hitset = "Track_hitSet" in data
    has_xvn = "Track_X_atVetoNu" in data
    has_yvn = "Track_Y_atVetoNu" in data
    has_tbc = "t_barcode" in data
    has_thr = "t_truthHitRatio" in data

    for ev in range(n_ent):
        pdg_v, qt_v, bc_v, p_v = _extract_primary_muon_event(
            data["truth_pdg"][ev],
            data["truth_P"][ev],
            data[bc_branch][ev] if has_bc else None,
        )
        truth_pdg[ev] = pdg_v
        q_true[ev] = qt_v
        primary_bc[ev] = bc_v
        p_gen_mev[ev] = p_v

        if int(long_tracks[ev]) != 1:
            continue

        p0_ev = data["Track_p0"][ev]
        n_tracks = int(len(p0_ev))
        if n_tracks == 0:
            continue

        px0_ev = data["Track_px0"][ev]
        py0_ev = data["Track_py0"][ev]
        pz0_ev = data["Track_pz0"][ev]
        chi2_ev = data["Track_Chi2"][ev]
        ndof_ev = data["Track_nDoF"][ev]
        nlay_ev = data["Track_nLayers"][ev]
        chg_ev = data["Track_charge"][ev]
        st1_ev = data["Track_InStation1"][ev]
        st2_ev = data["Track_InStation2"][ev]
        st3_ev = data["Track_InStation3"][ev]
        rmax_ev = data["Track_r_atMaxRadius"][ev]
        xvn_ev = data["Track_X_atVetoNu"][ev] if has_xvn else None
        yvn_ev = data["Track_Y_atVetoNu"][ev] if has_yvn else None
        tbc_ev = data["t_barcode"][ev] if has_tbc else None
        thr_ev = data["t_truthHitRatio"][ev] if has_thr else None

        nmeas_list = _resolve_n_measurements(
            n_tracks,
            data["Track_nMeasurements"][ev] if has_nmeas else None,
            data["Track_hitSet"][ev] if has_hitset else None,
            ndof_ev,
            counters,
        )

        best_key: tuple[int, float, int] | None = None
        best_q = 0
        best_p0 = float("nan")

        for i in range(n_tracks):
            nd_f = float(ndof_ev[i])
            nd_i = int(round(nd_f)) if math.isfinite(nd_f) else 0
            chi2_v = float(chi2_ev[i])
            if nd_i <= 0 or not math.isfinite(chi2_v):
                continue
            chi2_ndof = chi2_v / float(nd_i)
            if chi2_ndof >= 25.0:
                continue
            if int(nlay_ev[i]) < 7:
                continue
            nm_i = nmeas_list[i]
            if nm_i < 14:
                continue
            rmax_v = float(rmax_ev[i])
            if not (math.isfinite(rmax_v) and 0.0 <= rmax_v < 95.0):
                continue
            if xvn_ev is None or yvn_ev is None or i >= len(xvn_ev) or i >= len(yvn_ev):
                continue
            xvn_v = float(xvn_ev[i])
            yvn_v = float(yvn_ev[i])
            if not (
                math.isfinite(xvn_v)
                and math.isfinite(yvn_v)
                and abs(xvn_v) < 1.0e5
                and abs(yvn_v) < 1.0e5
                and math.hypot(xvn_v, yvn_v) < 120.0
            ):
                continue
            px_v = float(px0_ev[i])
            py_v = float(py0_ev[i])
            pz_v = float(pz0_ev[i])
            if not (
                math.isfinite(px_v)
                and math.isfinite(py_v)
                and math.isfinite(pz_v)
                and abs(pz_v) > 0.0
                and (math.hypot(px_v, py_v) / abs(pz_v)) < 0.025
            ):
                continue
            if not (int(st1_ev[i]) > 0 and int(st2_ev[i]) > 0 and int(st3_ev[i]) > 0):
                continue

            tbc_v = int(tbc_ev[i]) if (tbc_ev is not None and i < len(tbc_ev)) else -1
            thr_v = float(thr_ev[i]) if (thr_ev is not None and i < len(thr_ev)) else -1.0
            if not (bc_v > 0 and tbc_v == bc_v and (thr_v < 0.0 or thr_v >= MIN_PURITY)):
                continue

            q_raw = int(chg_ev[i])
            q_rec = 1 if q_raw > 0 else (-1 if q_raw < 0 else 0)
            if q_rec not in (-1, 1) or qt_v not in (-1, 1):
                continue

            key = (-nm_i, chi2_ndof, i)
            if best_key is None or key < best_key:
                best_key = key
                best_q = q_rec
                best_p0 = float(p0_ev[i]) * 1.0e-3

        if best_key is not None:
            prl_pass[ev] = True
            prl_q[ev] = best_q
            prl_p0_gev[ev] = best_p0

    return {
        "event_id": event_id,
        "truth_pdg": truth_pdg,
        "q_true": q_true,
        "primary_bc": primary_bc,
        "p_gen_mev": p_gen_mev,
        "prl_pass": prl_pass,
        "prl_q": prl_q,
        "prl_p0_gev": prl_p0_gev,
        "counters": counters,
    }


# Assemble and strictly cross-check exact 4-arm x 2-col alignment across all 5,000 events
ref_dataset_id: list[np.ndarray] = []
ref_source_entry: list[np.ndarray] = []
ref_event_id: list[np.ndarray] = []
ref_q_true: list[np.ndarray] = []
ref_p_gen_gev: list[np.ndarray] = []

stream_data: dict[tuple[str, str], dict[str, list[np.ndarray]]] = {
    (arm, col): {"prl_pass": [], "prl_q": [], "prl_p0_gev": []}
    for arm in ARMS
    for col in COLS
}
stream_counters: dict[tuple[str, str], dict[str, int]] = {
    (arm, col): {"n_nmeas_hitset_realigned": 0, "n_nmeas_ndof_fallback": 0}
    for arm in ARMS
    for col in COLS
}

max_align_dp_mev = 0.0
n_pdg_mismatch = 0

for dsid, expected_pdg, expected_q in DATASETS:
    for chunk_idx, skip_ev, nev in CHUNKS:
        chunk_records: dict[tuple[str, str], dict[str, Any]] = {}
        for arm in ARMS:
            for col in COLS:
                fpath = ab_root / f"ds{dsid}_c{chunk_idx}_{arm}" / f"phys_{col}.root"
                rec = _read_phys_file(fpath, nev)
                chunk_records[(arm, col)] = rec
                stream_counters[(arm, col)]["n_nmeas_hitset_realigned"] += rec["counters"]["n_nmeas_hitset_realigned"]
                stream_counters[(arm, col)]["n_nmeas_ndof_fallback"] += rec["counters"]["n_nmeas_ndof_fallback"]

        ref = chunk_records[(ARMS[0], COLS[0])]
        n_pdg_mismatch += int(np.sum(ref["truth_pdg"] != expected_pdg))
        if int(np.sum(ref["q_true"] != expected_q)) != 0:
            raise RuntimeError(f"Unexpected q_true in ds{dsid}_c{chunk_idx}")

        for (arm, col), rec in chunk_records.items():
            if not np.array_equal(rec["event_id"], ref["event_id"]):
                raise RuntimeError(f"eventID desync in ds{dsid}_c{chunk_idx} ({arm}, {col})")
            if not np.array_equal(rec["truth_pdg"], ref["truth_pdg"]):
                raise RuntimeError(f"truth_pdg desync in ds{dsid}_c{chunk_idx} ({arm}, {col})")
            if not np.array_equal(rec["primary_bc"], ref["primary_bc"]):
                raise RuntimeError(f"primary_bc desync in ds{dsid}_c{chunk_idx} ({arm}, {col})")
            if not (np.all(np.isfinite(rec["p_gen_mev"])) and np.all(np.isfinite(ref["p_gen_mev"]))):
                raise RuntimeError(f"Non-finite p_gen in ds{dsid}_c{chunk_idx} ({arm}, {col})")
            dp = float(np.max(np.abs(rec["p_gen_mev"] - ref["p_gen_mev"])))
            if dp > max_align_dp_mev:
                max_align_dp_mev = dp
            if dp >= MAX_ALIGN_DP_MEV:
                raise RuntimeError(
                    f"|Delta p_gen|={dp:.6g} MeV >= {MAX_ALIGN_DP_MEV} MeV in ds{dsid}_c{chunk_idx} ({arm}, {col})"
                )
            stream_data[(arm, col)]["prl_pass"].append(rec["prl_pass"])
            stream_data[(arm, col)]["prl_q"].append(rec["prl_q"])
            stream_data[(arm, col)]["prl_p0_gev"].append(rec["prl_p0_gev"])

        ref_dataset_id.append(np.full(nev, dsid, dtype=np.int32))
        ref_source_entry.append(np.arange(skip_ev, skip_ev + nev, dtype=np.int32))
        ref_event_id.append(ref["event_id"])
        ref_q_true.append(ref["q_true"])
        ref_p_gen_gev.append(ref["p_gen_mev"] * 1.0e-3)

dataset_id_all = np.concatenate(ref_dataset_id)
source_entry_all = np.concatenate(ref_source_entry)
event_id_all = np.concatenate(ref_event_id)
q_true_all = np.concatenate(ref_q_true)
p_gen_gev_all = np.concatenate(ref_p_gen_gev)
n_total_events = int(len(event_id_all))
assert n_total_events == 5000, f"Expected 5000 aligned events, got {n_total_events}"

streams_flat: dict[tuple[str, str], dict[str, np.ndarray]] = {}
for key, lists in stream_data.items():
    streams_flat[key] = {
        "prl_pass": np.concatenate(lists["prl_pass"]),
        "prl_q": np.concatenate(lists["prl_q"]),
        "prl_p0_gev": np.concatenate(lists["prl_p0_gev"]),
    }

rng = np.random.default_rng(20260417)
metrics_out: dict[str, dict[str, dict[str, Any]]] = {}

for arm in ARMS:
    metrics_out[arm] = {}
    for col in COLS:
        st = streams_flat[(arm, col)]
        prl_pass = st["prl_pass"]
        prl_q = st["prl_q"]
        prl_p0 = st["prl_p0_gev"]
        res_all, fin_all = compute_signed_qop_residual_from_qp(q_true_all, p_gen_gev_all, prl_q, prl_p0)

        col_slices: dict[str, Any] = {}
        for s_name, p_lo, p_hi in SLICES:
            if math.isinf(p_hi):
                s_mask = p_gen_gev_all >= p_lo
            else:
                s_mask = (p_gen_gev_all >= p_lo) & (p_gen_gev_all < p_hi)
            m = s_mask & prl_pass
            m_fin = m & fin_all
            n_prl = int(np.sum(m))
            n_fin = int(np.sum(m_fin))
            r_fin = res_all[m_fin]
            iqr68 = compute_iqr68_stats(r_fin, n_boot=2000, rng=rng)
            gauss = fit_truncated_poisson_gaussian(r_fin, include_brem_asym=False, n_boot=500, rng=rng)
            misid = compute_charge_misid_stats(q_true_all[m], prl_q[m])
            col_slices[s_name] = {
                "p_lo_GeV": p_lo,
                "p_hi_GeV": None if math.isinf(p_hi) else p_hi,
                "n_events_in_slice": int(np.sum(s_mask)),
                "n_prl_good": n_prl,
                "n_finite_qop": n_fin,
                "n_invalid_qop": int(n_prl - n_fin),
                "iqr68": iqr68,
                "gauss_fit": gauss,
                "charge_misid": misid,
            }
        metrics_out[arm][col] = {
            "nmeas_counters": stream_counters[(arm, col)],
            "slices": col_slices,
        }

# Paired comparisons across arms
PAIR_SPECS = (
    ("fixed_rot_vs_unmod_rot", "fixed_rot", "unmod_rot"),
    ("fixed_unrot_vs_unmod_unrot", "fixed_unrot", "unmod_unrot"),
    ("fixed_unrot_vs_fixed_rot", "fixed_unrot", "fixed_rot"),
)
paired_out: dict[str, dict[str, dict[str, Any]]] = {}
for pair_name, arm_num, arm_den in PAIR_SPECS:
    paired_out[pair_name] = {}
    for col in COLS:
        st_num = streams_flat[(arm_num, col)]
        st_den = streams_flat[(arm_den, col)]
        paired_out[pair_name][col] = {}
        for s_name, p_lo, p_hi in SLICES:
            if math.isinf(p_hi):
                s_mask = p_gen_gev_all >= p_lo
                p_hi_num = 5000.0
            else:
                s_mask = (p_gen_gev_all >= p_lo) & (p_gen_gev_all < p_hi)
                p_hi_num = p_hi
            p_vals = p_gen_gev_all[s_mask]
            p_ctr = float(np.mean(p_vals)) if p_vals.size > 0 else p_lo
            p_mis = compute_paired_misid_ratio(
                q_true_all,
                st_num["prl_pass"],
                st_num["prl_q"],
                st_den["prl_pass"],
                st_den["prl_q"],
                s_mask,
                bin_key=s_name,
                p_lo_gev=p_lo,
                p_hi_gev=p_hi_num,
                p_center_gev=p_ctr,
            )
            m_num = metrics_out[arm_num][col]["slices"][s_name]
            m_den = metrics_out[arm_den][col]["slices"][s_name]
            iqr_num = m_num["iqr68"]["val"]
            iqr_den = m_den["iqr68"]["val"]
            iqr_narrow_factor = (
                float(iqr_den) / float(iqr_num)
                if (iqr_num is not None and iqr_den is not None and iqr_num > 0.0)
                else None
            )
            gs_num = m_num["gauss_fit"]["sigma"]
            gs_den = m_den["gauss_fit"]["sigma"]
            gauss_narrow_factor = (
                float(gs_den) / float(gs_num)
                if (gs_num is not None and gs_den is not None and gs_num > 0.0)
                else None
            )
            r_num = m_num["charge_misid"]["rate"]
            r_den = m_den["charge_misid"]["rate"]
            if r_den is not None and r_num is not None:
                if r_num > 0.0:
                    misid_drop_factor: float | str | None = float(r_den) / float(r_num)
                elif r_den > 0.0:
                    misid_drop_factor = "inf"
                else:
                    misid_drop_factor = 1.0
            else:
                misid_drop_factor = None

            paired_out[pair_name][col][s_name] = {
                "n_prl_good_num": m_num["n_prl_good"],
                "n_prl_good_den": m_den["n_prl_good"],
                "delta_n_prl_good": int(m_num["n_prl_good"] - m_den["n_prl_good"]),
                "iqr68_narrowing_factor_den_over_num": iqr_narrow_factor,
                "gauss_sigma_narrowing_factor_den_over_num": gauss_narrow_factor,
                "misid_drop_factor_den_over_num": misid_drop_factor,
                "paired_misid": p_mis,
            }

# Strict acceptance gates per #799 §2
gates: dict[str, Any] = {}
all_gates_pass = True

def _record_gate(name: str, passed: bool, detail: str) -> None:
    global all_gates_pass
    gates[name] = {"passed": bool(passed), "detail": detail}
    if not passed:
        all_gates_pass = False

_record_gate(
    "exact_5000_aligned_events",
    n_total_events == 5000 and max_align_dp_mev < MAX_ALIGN_DP_MEV and n_pdg_mismatch == 0,
    f"n_events={n_total_events}, max_dp_MeV={max_align_dp_mev:.6g}, n_pdg_mismatch={n_pdg_mismatch}",
)

for col in COLS:
    u_rot = metrics_out["unmod_rot"][col]["slices"]["ge_1TeV"]
    f_rot = metrics_out["fixed_rot"][col]["slices"]["ge_1TeV"]
    p_rot = paired_out["fixed_rot_vs_unmod_rot"][col]["ge_1TeV"]

    n_tol_rot = max(5, int(0.01 * u_rot["n_prl_good"]))
    rot_n_ok = f_rot["n_prl_good"] >= (u_rot["n_prl_good"] - n_tol_rot)
    _record_gate(
        f"rot_no_regression_n_prl_good_{col}_ge1TeV",
        rot_n_ok,
        f"fixed_rot={f_rot['n_prl_good']} vs unmod_rot={u_rot['n_prl_good']} (tol=-{n_tol_rot})",
    )

    rot_iqr_ok = (
        f_rot["iqr68"]["val"] is not None
        and u_rot["iqr68"]["val"] is not None
        and f_rot["iqr68"]["val"] <= u_rot["iqr68"]["val"] * 1.05
    )
    _record_gate(
        f"rot_no_regression_iqr68_{col}_ge1TeV",
        rot_iqr_ok,
        f"fixed_rot={f_rot['iqr68']['val']} vs unmod_rot={u_rot['iqr68']['val']}",
    )

    if u_rot["gauss_fit"]["converged"]:
        rot_g_ok = (
            bool(f_rot["gauss_fit"]["converged"])
            and f_rot["gauss_fit"]["sigma"] is not None
            and u_rot["gauss_fit"]["sigma"] is not None
            and f_rot["gauss_fit"]["sigma"] <= u_rot["gauss_fit"]["sigma"] * 1.05
        )
    else:
        rot_g_ok = (
            f_rot["gauss_fit"]["sigma"] is not None
            and (
                u_rot["gauss_fit"]["sigma"] is None
                or f_rot["gauss_fit"]["sigma"] <= u_rot["gauss_fit"]["sigma"] * 1.05
            )
        )
    _record_gate(
        f"rot_no_regression_gauss_sigma_{col}_ge1TeV",
        rot_g_ok,
        (
            f"fixed_rot={f_rot['gauss_fit']['sigma']} (conv={f_rot['gauss_fit']['converged']}) vs "
            f"unmod_rot={u_rot['gauss_fit']['sigma']} (conv={u_rot['gauss_fit']['converged']})"
        ),
    )

    r_f = f_rot["charge_misid"]["rate"]
    r_u = u_rot["charge_misid"]["rate"]
    mc_p = p_rot["paired_misid"]["mcnemar_exact_p"]
    k_f = f_rot["charge_misid"]["k"]
    k_u = u_rot["charge_misid"]["k"]
    rot_mis_ok = (
        r_f is not None
        and r_u is not None
        and (r_f <= r_u + 0.005)
        and not (k_f > k_u and mc_p is not None and mc_p < 0.05)
    )
    _record_gate(
        f"rot_no_regression_misid_{col}_ge1TeV",
        rot_mis_ok,
        f"fixed_rot={k_f}/{f_rot['charge_misid']['n']} ({r_f}) vs unmod_rot={k_u}/{u_rot['charge_misid']['n']} ({r_u}), mcnemar_p={mc_p}",
    )

    # Unrotated dramatic improvement gates at >= 1 TeV
    u_unr = metrics_out["unmod_unrot"][col]["slices"]["ge_1TeV"]
    f_unr = metrics_out["fixed_unrot"][col]["slices"]["ge_1TeV"]
    p_unr = paired_out["fixed_unrot_vs_unmod_unrot"][col]["ge_1TeV"]

    n_tol_unr = max(5, int(0.01 * u_unr["n_prl_good"]))
    unr_n_ok = f_unr["n_prl_good"] >= (u_unr["n_prl_good"] - n_tol_unr)
    _record_gate(
        f"unrot_non_regressing_n_prl_good_{col}_ge1TeV",
        unr_n_ok,
        f"fixed_unrot={f_unr['n_prl_good']} vs unmod_unrot={u_unr['n_prl_good']} (tol=-{n_tol_unr})",
    )

    iqr_fac = p_unr["iqr68_narrowing_factor_den_over_num"]
    unr_iqr_ok = iqr_fac is not None and iqr_fac >= 2.0
    _record_gate(
        f"unrot_iqr68_narrows_ge_2x_{col}_ge1TeV",
        unr_iqr_ok,
        f"unmod_unrot={u_unr['iqr68']['val']} / fixed_unrot={f_unr['iqr68']['val']} = {iqr_fac}x (req >= 2.0x)",
    )

    mis_fac = p_unr["misid_drop_factor_den_over_num"]
    if mis_fac == "inf":
        unr_mis_ok = True
    elif isinstance(mis_fac, (int, float)):
        unr_mis_ok = mis_fac >= 2.5
    else:
        unr_mis_ok = False
    _record_gate(
        f"unrot_misid_drops_ge_2p5x_{col}_ge1TeV",
        unr_mis_ok,
        f"unmod_unrot={u_unr['charge_misid']['k']}/{u_unr['charge_misid']['n']} vs fixed_unrot={f_unr['charge_misid']['k']}/{f_unr['charge_misid']['n']} (drop={mis_fac}x, req >= 2.5x, mcnemar_p={p_unr['paired_misid']['mcnemar_exact_p']})",
    )

payload = {
    "schema_version": "mr523_postfit_ab_v1",
    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    "hostname": socket.gethostname(),
    "base_sha": base_sha,
    "src_head_sha": src_head_sha,
    "n_total_events": n_total_events,
    "datasets": {
        "100047": {"n_events": 2500, "pdg": 13, "q_true": -1},
        "100048": {"n_events": 2500, "pdg": -13, "q_true": 1},
    },
    "alignment": {
        "all_streams_aligned": True,
        "max_delta_p_gen_MeV": max_align_dp_mev,
        "n_primary_pdg_mismatch": n_pdg_mismatch,
        "n_unique_event_keys": int(
            len(set(zip(dataset_id_all.tolist(), source_entry_all.tolist(), event_id_all.tolist())))
        ),
    },
    "selection": "PRL 2412.03186 3ST single-track + primary muon match (t_barcode==primary_barcode & (t_truthHitRatio<0 or >=0.70))",
    "metrics": metrics_out,
    "paired_comparisons": paired_out,
    "acceptance_gates": {
        "all_passed": all_gates_pass,
        "checks": gates,
    },
}

tmp_out = out_json.with_suffix(".json.tmp")
tmp_out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
tmp_out.replace(out_json)

print("\n=== MR !523 5k MC24 3ST A/B Summary (>= 1 TeV) ===")
for col in COLS:
    print(f"  Collection: {col}")
    for arm in ARMS:
        s = metrics_out[arm][col]["slices"]["ge_1TeV"]
        iqr_v = s["iqr68"]["val"]
        g_v = s["gauss_fit"]["sigma"]
        cm = s["charge_misid"]
        rate_pct = (100.0 * cm["rate"]) if cm["rate"] is not None else float("nan")
        iqr_s = f"{iqr_v:.4f}" if iqr_v is not None else "None"
        g_s = f"{g_v:.4f}" if g_v is not None else "None"
        print(
            f"    {arm:12s}: n_prl={s['n_prl_good']:4d}, "
            f"IQR68={iqr_s}, Gauss={g_s}, "
            f"MisID={cm['k']:4d}/{cm['n']:4d} ({rate_pct:6.3f}%)"
        )
    pu = paired_out["fixed_unrot_vs_unmod_unrot"][col]["ge_1TeV"]
    print(
        f"    -> fixed_unrot vs unmod_unrot: IQR68 narrowing={pu['iqr68_narrowing_factor_den_over_num']}, "
        f"MisID drop={pu['misid_drop_factor_den_over_num']}, "
        f"McNemar p={pu['paired_misid']['mcnemar_exact_p']}"
    )

print(f"\n[mr523_verify] Summary written -> {out_json}")
print(f"[mr523_verify] Acceptance gates: all_passed={all_gates_pass}")
for gname, gval in gates.items():
    status_str = "PASS" if gval["passed"] else "FAIL"
    print(f"  [{status_str}] {gname}: {gval['detail']}")

if not all_gates_pass:
    raise SystemExit("[mr523_verify] ERROR: One or more A/B acceptance gates FAILED!")
PY
    )

    # Immediately delete all scratch PHYS ntuple ROOT files after extracting JSON summary
    rm -rf "${WORK_SCRATCH}/ab"
    AB_STATUS="passed"
else
    echo "[mr523_verify] Step 5/5: 5k MC24 3ST A/B verification skipped (--skip-ab)"
fi

# ------------------------------------------------------------------------------
# Write compact build & verification manifest
# ------------------------------------------------------------------------------
MANIFEST_JSON="${LOGS_DIR}/build_manifest.json"
t_end=$(date +%s)
python3 - \
    "$MANIFEST_JSON" \
    "$TARGET_ROOT" \
    "$SRC_DIR" \
    "$BUILD_DIR" \
    "$RUN_DIR" \
    "$BASE_SHA" \
    "$SRC_HEAD_SHA" \
    "$FROZEN_BASE_RUN" \
    "$PATCH_FILE" \
    "$PACKAGES" \
    "$CTEST_COUNT" \
    "$ABI_CHECK_TXT" \
    "$AB_STATUS" \
    "$AB_SUMMARY_JSON" \
    "$((t_end - t_start))" <<'PY'
from datetime import datetime, timezone
import hashlib
import json
import socket
import sys
from pathlib import Path

(
    manifest_path,
    target_root,
    src_dir,
    build_dir,
    run_dir,
    base_sha,
    src_head_sha,
    frozen_base_run,
    patch_file,
    packages_csv,
    ctest_count,
    abi_check_txt,
    ab_status,
    ab_summary_json,
    elapsed_sec,
) = sys.argv[1:]

patch_path = Path(patch_file)
patch_sha256 = hashlib.sha256(patch_path.read_bytes()).hexdigest()
run_path = Path(run_dir)
ab_path = Path(ab_summary_json)

ab_gates = None
if ab_status == "passed" and ab_path.is_file():
    ab_data = json.loads(ab_path.read_text(encoding="utf-8"))
    ab_gates = ab_data.get("acceptance_gates")

payload = {
    "stage": "mr523_postfit_covariance_fix",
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
    "patch_file": str(patch_path.resolve()),
    "patch_sha256": patch_sha256,
    "packages": [p.strip() for p in packages_csv.split(",") if p.strip()],
    "installed_libs": sorted(p.name for p in (run_path / "lib").glob("lib*.so")),
    "abi_header_check": abi_check_txt,
    "ctest": {
        "status": "passed",
        "count": int(ctest_count),
        "required_tests": [
            "FaserActsKalmanFilter_CandidateIsolatedSmoothing_test_ctest",
            "FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest",
            "FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest",
        ],
    },
    "ab_verification": {
        "status": ab_status,
        "summary_json": str(ab_path) if ab_status == "passed" else None,
        "acceptance_gates": ab_gates,
    },
}

out_p = Path(manifest_path)
tmp_p = out_p.with_suffix(".json.tmp")
tmp_p.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
tmp_p.replace(out_p)
print(f"[mr523_verify] Manifest written -> {out_p}")
PY

echo "================================================================================"
echo "[mr523_verify] PASS: MR !523 post-fit fix verified at ${RUN_DIR} (ab=${AB_STATUS}, $((t_end - t_start))s)"
echo "================================================================================"
