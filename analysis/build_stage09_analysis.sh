#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="/eos/home-x/xcheng/FASER/geoRotation_test"
OUT_BIN_DIR="${1:-/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/bin}"

mkdir -p "$OUT_BIN_DIR"

CXX="${CXX:-g++}"
ROOT_CFLAGS="$(root-config --cflags)"
ROOT_LIBS="$(root-config --libs)"

echo "[build_stage09_analysis] Compiler: $($CXX --version | head -n 1)"
echo "[build_stage09_analysis] ROOT: $(root-config --version)"
echo "[build_stage09_analysis] Output dir: $OUT_BIN_DIR"

set -x
$CXX -O3 -std=c++17 -Wall -Wextra -Wno-unused-parameter -fopenmp \
    "$REPO_ROOT/analysis/seed_residual_analyze.cpp" \
    $ROOT_CFLAGS $ROOT_LIBS -lm \
    -o "$OUT_BIN_DIR/seed_residual_analyze"

$CXX -O3 -std=c++17 -Wall -Wextra -Wno-unused-parameter -fopenmp \
    "$REPO_ROOT/analysis/phase3_overlay_scan_eval.cpp" \
    $ROOT_CFLAGS $ROOT_LIBS -lm \
    -o "$OUT_BIN_DIR/phase3_overlay_scan_eval"

$CXX -O3 -std=c++17 -Wall -Wextra -Wno-unused-parameter -fopenmp \
    "$REPO_ROOT/analysis/overlay_stage09_analyze.cpp" \
    $ROOT_CFLAGS $ROOT_LIBS -lm \
    -o "$OUT_BIN_DIR/overlay_stage09_analyze"

$CXX -O3 -std=c++17 -Wall -Wextra -Wno-unused-parameter -fopenmp \
    "$REPO_ROOT/analysis/overlay_signal_110038.cpp" \
    $ROOT_CFLAGS $ROOT_LIBS -lm \
    -o "$OUT_BIN_DIR/overlay_signal_110038"
set +x

ls -lh "$OUT_BIN_DIR/seed_residual_analyze" "$OUT_BIN_DIR/phase3_overlay_scan_eval" "$OUT_BIN_DIR/overlay_stage09_analyze" "$OUT_BIN_DIR/overlay_signal_110038"
echo "[build_stage09_analysis] SUCCESS"
