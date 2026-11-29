#!/usr/bin/env bash
set -euo pipefail

OUT_ROOT="${1:-/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0}"
THREADS="${2:-8}"

export OMP_NUM_THREADS="$THREADS"
export OPENBLAS_NUM_THREADS="$THREADS"
export MKL_NUM_THREADS="$THREADS"
export PYTHONDONTWRITEBYTECODE=1
export CCACHE_DISABLE=1

echo "[$(date -u +%FT%TZ)] Starting Wave 4 Wrap-Up Analysis & faser-mpl-style Figures on $(hostname -f) (threads=${THREADS})"

set +eu
source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh
set -eu
export PYTHONPATH="/eos/home-x/xcheng/FASER/faser-mpl-style/src:/eos/home-x/xcheng/FASER/geoRotation_test:${PYTHONPATH:-}"

python3 -c "import matplotlib, faser_mpl_style; print('matplotlib:', matplotlib.__version__, 'faser_mpl_style OK')"

python3 /eos/home-x/xcheng/FASER/geoRotation_test/analysis/wave4_analyze_and_plot.py \
    --out-root "$OUT_ROOT" \
    --threads "$THREADS" \
    --n-boot 1000 \
    --reuse-existing

echo "[$(date -u +%FT%TZ)] Wave 4 Wrap-Up Analysis & Figures COMPLETE!"
