#!/usr/bin/env bash
set -euo pipefail

export CCACHE_DISABLE=1

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_BIN="${1:-/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples/bin/stage11_tuple_reduce_athena24}"
USE_ATHENA="${2:-setup_athena}"
CALYPSO_SRC="${3:-/eos/home-x/xcheng/FASER/calypso}"

mkdir -p "$(dirname "$OUT_BIN")"

if [[ "$USE_ATHENA" == "athena" ]] || [[ "$USE_ATHENA" == "auto" && -n "${AtlasVersion:-}" ]]; then
    echo "[build_stage11_reducers] Using active Athena ${AtlasVersion:-} environment"
elif [[ "$USE_ATHENA" == "setup_athena" ]]; then
    TMP_ENV="$(mktemp -d /tmp/s11_reduce_env_XXXXXX)"
    trap 'rm -rf "$TMP_ENV"' EXIT
    export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
    set +eu
    cd "$TMP_ENV"
    source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet
    if [[ -f "${CALYPSO_SRC}/asetup.faser" ]]; then
        source "${AtlasSetup}/scripts/asetup.sh" --input="${CALYPSO_SRC}/asetup.faser" Athena,24.0.41
    else
        source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41
    fi
    set -eu
fi

CXX="${CXX:-g++}"
ROOT_CFLAGS="$(root-config --cflags)"
ROOT_LIBS="$(root-config --libs)"

echo "[build_stage11_reducers] Compiler: $($CXX --version | head -n 1)"
echo "[build_stage11_reducers] ROOT: $(root-config --version)"
echo "[build_stage11_reducers] Output: $OUT_BIN"

$CXX -O3 -std=c++17 -Wall -Wextra -Werror -Wno-unused-parameter -fopenmp \
    "$REPO_ROOT/analysis/stage11_tuple_reduce.cpp" \
    $ROOT_CFLAGS $ROOT_LIBS -lm \
    -o "$OUT_BIN"

chmod 755 "$OUT_BIN"
ls -lh "$OUT_BIN"
echo "[build_stage11_reducers] SUCCESS"
