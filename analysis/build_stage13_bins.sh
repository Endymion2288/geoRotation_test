#!/usr/bin/env bash
# Stage 13 C++17 Binary Builder (Modules M2 + M4).
#
# Compiles:
#   1. stage13_crlb_engine  (analysis/stage13_crlb_engine.cpp, Module M2)
#   2. stage13_gun_reduce   (analysis/stage13_gun_reduce.cpp,  Module M4)
# under Athena 24.0.41 / GCC 13 (x86_64-el9-gcc13-opt) with strict flags:
#   -O3 <ROOT -std=*, fallback -std=c++17> -march=x86-64-v3 -fopenmp -Wall -Wextra -Werror
# into /eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/bin/.
#
# Usage:
#   bash analysis/build_stage13_bins.sh [--out-dir DIR] [--target all|crlb|reduce]
#                                       [--env auto|setup_athena|active]
#                                       [--calypso-src DIR]

set -euo pipefail

export CCACHE_DISABLE=1

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/bin"
TARGET="all"
ENV_MODE="auto"
CALYPSO_SRC="/eos/home-x/xcheng/FASER/calypso"

usage() {
    cat <<'EOF'
Usage: build_stage13_bins.sh [options]
  --out-dir DIR           Output directory for compiled binaries
                          (default: /eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/bin)
  --target NAME           Which target(s) to build: all | crlb | reduce (default: all)
  --env MODE              Environment mode: auto | setup_athena | active (default: auto)
  --calypso-src DIR       Path containing asetup.faser (default: /eos/home-x/xcheng/FASER/calypso)
  -h, --help              Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out-dir)
            [[ $# -ge 2 ]] || { echo "[build_stage13_bins] ERROR: --out-dir requires a value" >&2; exit 2; }
            OUT_DIR="$2"
            shift 2
            ;;
        --target)
            [[ $# -ge 2 ]] || { echo "[build_stage13_bins] ERROR: --target requires a value" >&2; exit 2; }
            TARGET="$2"
            shift 2
            ;;
        --env)
            [[ $# -ge 2 ]] || { echo "[build_stage13_bins] ERROR: --env requires a value" >&2; exit 2; }
            ENV_MODE="$2"
            shift 2
            ;;
        --calypso-src)
            [[ $# -ge 2 ]] || { echo "[build_stage13_bins] ERROR: --calypso-src requires a value" >&2; exit 2; }
            CALYPSO_SRC="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "[build_stage13_bins] ERROR: Unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

case "$TARGET" in
    all|crlb|reduce) ;;
    *)
        echo "[build_stage13_bins] ERROR: Invalid --target '$TARGET' (expected all|crlb|reduce)" >&2
        exit 2
        ;;
esac

case "$ENV_MODE" in
    auto|setup_athena|active) ;;
    *)
        echo "[build_stage13_bins] ERROR: Invalid --env '$ENV_MODE' (expected auto|setup_athena|active)" >&2
        exit 2
        ;;
esac

mkdir -p "$OUT_DIR"

TMP_ENV=""
cleanup() {
    if [[ -n "$TMP_ENV" && -d "$TMP_ENV" ]]; then
        rm -rf "$TMP_ENV"
    fi
    rm -f "${OUT_DIR}"/.*.tmp.$$ 2>/dev/null || true
}
trap cleanup EXIT

USE_ACTIVE=0
if [[ "$ENV_MODE" == "active" ]]; then
    USE_ACTIVE=1
elif [[ "$ENV_MODE" == "auto" && "${AtlasVersion:-}" == "24.0.41" ]] && command -v root-config >/dev/null 2>&1; then
    USE_ACTIVE=1
fi

if [[ "$USE_ACTIVE" -eq 1 ]]; then
    echo "[build_stage13_bins] Using active Athena ${AtlasVersion:-unknown} environment"
else
    TMP_ENV="$(mktemp -d /tmp/s13_build_env_XXXXXX)"
    export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
    unset CXX
    set +euo pipefail
    set --
    pushd "$TMP_ENV" >/dev/null
    source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet
    if [[ -f "${CALYPSO_SRC}/asetup.faser" ]]; then
        source "${AtlasSetup}/scripts/asetup.sh" --input="${CALYPSO_SRC}/asetup.faser" Athena,24.0.41
    else
        source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41
    fi
    popd >/dev/null
    set -euo pipefail
fi

CXX="${CXX:-g++}"
if ! command -v "$CXX" >/dev/null 2>&1; then
    echo "[build_stage13_bins] ERROR: C++ compiler '$CXX' not found" >&2
    exit 1
fi
if ! command -v root-config >/dev/null 2>&1; then
    echo "[build_stage13_bins] ERROR: root-config not found in PATH" >&2
    exit 1
fi

# Convert ROOT -I paths to -isystem so strict -Wall -Wextra -Werror applies to
# our sources without tripping on CVMFS ROOT system headers; preserve ROOT's
# configured -std=* (e.g. -std=c++20 for Athena 24.0.41 ROOT 6.28/12 so
# RConfigure.h never emits a C++ standard mismatch #warning under -Werror=cpp),
# falling back to -std=c++17 only if root-config omits -std=*.
ROOT_CFLAGS_RAW="$(root-config --cflags)"
ROOT_LIBS_RAW="$(root-config --libs)"
ROOT_STD_FLAG=""
ROOT_CFLAGS_ARR=()
for tok in $ROOT_CFLAGS_RAW; do
    case "$tok" in
        -std=*)
            ROOT_STD_FLAG="$tok"
            ;;
        -I*)
            ROOT_CFLAGS_ARR+=("-isystem" "${tok#-I}")
            ;;
        *)
            ROOT_CFLAGS_ARR+=("$tok")
            ;;
    esac
done
CXX_STD_FLAG="${ROOT_STD_FLAG:--std=c++17}"

# Optional Eigen3 include path (used if stage13_crlb_engine includes Eigen headers)
EXTRA_SYS_INC=()
if [[ -n "${EIGEN_ROOT:-}" && -d "${EIGEN_ROOT}/include/eigen3" ]]; then
    EXTRA_SYS_INC+=("-isystem" "${EIGEN_ROOT}/include/eigen3")
elif [[ -n "${CMAKE_PREFIX_PATH:-}" ]]; then
    IFS=':' read -r -a _prefix_dirs <<< "$CMAKE_PREFIX_PATH"
    for _p in "${_prefix_dirs[@]}"; do
        if [[ -f "${_p}/include/eigen3/Eigen/Dense" ]]; then
            EXTRA_SYS_INC+=("-isystem" "${_p}/include/eigen3")
            break
        elif [[ -f "${_p}/include/Eigen/Dense" ]]; then
            EXTRA_SYS_INC+=("-isystem" "${_p}/include")
            break
        fi
    done
fi

CXXFLAGS=(
    -O3
    "$CXX_STD_FLAG"
    -march=x86-64-v3
    -fopenmp
    -Wall
    -Wextra
    -Werror
)

# shellcheck disable=SC2206
ROOT_LIBS_ARR=($ROOT_LIBS_RAW)
LDFLAGS=("${ROOT_LIBS_ARR[@]}" -lz -lm)

CXX_VER="$("$CXX" --version | head -n 1)"
ROOT_VER="$(root-config --version)"
HOST_NAME="$(hostname -f 2>/dev/null || hostname)"
BUILD_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
REPO_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || echo unknown)"

echo "[build_stage13_bins] Host:     ${HOST_NAME}"
echo "[build_stage13_bins] Athena:   ${AtlasVersion:-unknown}"
echo "[build_stage13_bins] Compiler: ${CXX_VER}"
echo "[build_stage13_bins] ROOT:     ${ROOT_VER}"
echo "[build_stage13_bins] Flags:    ${CXXFLAGS[*]}"
echo "[build_stage13_bins] OutDir:   ${OUT_DIR}"

compile_target() {
    local bin_name="$1"
    local src_path="$2"
    local out_path="${OUT_DIR}/${bin_name}"
    local tmp_path="${OUT_DIR}/.${bin_name}.tmp.$$"

    if [[ ! -f "$src_path" ]]; then
        echo "[build_stage13_bins] ERROR: Missing source file: $src_path" >&2
        exit 1
    fi

    echo "[build_stage13_bins] Compiling ${bin_name} from ${src_path} ..."
    "$CXX" "${CXXFLAGS[@]}" \
        "$src_path" \
        "${ROOT_CFLAGS_ARR[@]}" \
        ${EXTRA_SYS_INC[@]+"${EXTRA_SYS_INC[@]}"} \
        "${LDFLAGS[@]}" \
        -o "$tmp_path"

    chmod 755 "$tmp_path"
    mv -f "$tmp_path" "$out_path"
    ls -lh "$out_path"
}

BUILT_BINS=()
if [[ "$TARGET" == "all" || "$TARGET" == "crlb" ]]; then
    compile_target "stage13_crlb_engine" "${REPO_ROOT}/analysis/stage13_crlb_engine.cpp"
    BUILT_BINS+=("stage13_crlb_engine")
fi
if [[ "$TARGET" == "all" || "$TARGET" == "reduce" ]]; then
    compile_target "stage13_gun_reduce" "${REPO_ROOT}/analysis/stage13_gun_reduce.cpp"
    BUILT_BINS+=("stage13_gun_reduce")
fi

# Write compact build manifest alongside frozen binaries
MANIFEST_TMP="${OUT_DIR}/.build_manifest.json.tmp.$$"
MANIFEST_OUT="${OUT_DIR}/build_manifest.json"
{
    echo "{"
    echo "  \"schema_version\": 1,"
    echo "  \"built_utc\": \"${BUILD_UTC}\","
    echo "  \"hostname\": \"${HOST_NAME}\","
    echo "  \"athena_version\": \"${AtlasVersion:-unknown}\","
    echo "  \"compiler\": \"${CXX_VER//\"/\\\"}\","
    echo "  \"root_version\": \"${ROOT_VER}\","
    echo "  \"repo_git_sha\": \"${REPO_SHA}\","
    echo "  \"cxxflags\": \"${CXXFLAGS[*]}\","
    echo "  \"binaries\": {"
    for idx in "${!BUILT_BINS[@]}"; do
        bname="${BUILT_BINS[$idx]}"
        bpath="${OUT_DIR}/${bname}"
        bsize="$(stat -c%s "$bpath")"
        comma=","
        if [[ "$idx" -eq $((${#BUILT_BINS[@]} - 1)) ]]; then
            comma=""
        fi
        echo "    \"${bname}\": {\"path\": \"${bpath}\", \"size_bytes\": ${bsize}}${comma}"
    done
    echo "  }"
    echo "}"
} > "$MANIFEST_TMP"
mv -f "$MANIFEST_TMP" "$MANIFEST_OUT"

echo "[build_stage13_bins] Manifest: ${MANIFEST_OUT}"
echo "[build_stage13_bins] SUCCESS"
