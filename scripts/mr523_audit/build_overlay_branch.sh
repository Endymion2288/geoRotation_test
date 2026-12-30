#!/usr/bin/env bash
# Fast ccache + selective-overlay WorkDir build chained on b0_master_43dc6000/install
# Usage: bash build_overlay_branch.sh <name> <src_dir> [jobs=16] [base_install]
set -uo pipefail

NAME="${1:?Usage: $0 <name> <src_dir> [jobs] [base_install]}"
SRC="${2:?Usage: $0 <name> <src_dir> [jobs] [base_install]}"
JOBS="${3:-16}"
BASE_INSTALL="${4:-/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/b0_master_43dc6000/install}"

OUT_DIR="/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/${NAME}"
EOS_INSTALL="${OUT_DIR}/install"
BUILD_LOG="${OUT_DIR}/build.log"
CTEST_LOG="${OUT_DIR}/ctest.log"
VERIFY_LOG="${OUT_DIR}/verify_install.log"
SUMMARY_JSON="${OUT_DIR}/summary.json"
MANIFEST_JSON="${EOS_INSTALL}/build_manifest.json"
rm -f "${CTEST_LOG}" "${OUT_DIR}/LastTest.log" "${VERIFY_LOG}" "${SUMMARY_JSON}"

GIT_SHA="$(git -C "${SRC}" rev-parse HEAD 2>/dev/null || echo unknown)"
GIT_BRANCH="$(git -C "${SRC}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
BASE_SHA="$(python3 -c 'import json,pathlib,sys; p=pathlib.Path(sys.argv[1])/"build_manifest.json"; print(json.loads(p.read_text()).get("git_sha","unknown") if p.is_file() else "unknown")' "${BASE_INSTALL}" 2>/dev/null || echo unknown)"

BLD="/tmp/xcheng_mr523_build/${NAME}"
BASE_PROXY="/tmp/xcheng_mr523_build/${NAME}_base_proxy"
WORKDIR_SRC="${BLD}/workdir_src"
FILTER="${BLD}/package_filters.txt"
LOCAL_STAGE="/tmp/xcheng_mr523_build/${NAME}_stage"
AS_WORK="/tmp/xcheng_mr523_build/${NAME}_asetup"

if [[ ! -f "${BASE_INSTALL}/cmake/CalypsoConfig.cmake" ]]; then
    echo "ERROR: Base Calypso install missing CalypsoConfig.cmake at ${BASE_INSTALL}" >&2
    exit 10
fi

rm -rf "${BLD}" "${BASE_PROXY}"
mkdir -p "${OUT_DIR}" "${BLD}" "${BASE_PROXY}" "${WORKDIR_SRC}" "${LOCAL_STAGE}" "${AS_WORK}" /tmp/xcheng_ccache

# Relocate AthenaExternals relative references in CalypsoConfig-targets.cmake without modifying BASE_INSTALL
for _entry in "${BASE_INSTALL}"/*; do
    _base_name="$(basename "${_entry}")"
    if [[ "${_base_name}" == "cmake" ]]; then
        cp -a "${_entry}" "${BASE_PROXY}/cmake"
    else
        ln -s "${_entry}" "${BASE_PROXY}/${_base_name}"
    fi
done
python3 - "${BASE_PROXY}/cmake" "${BASE_INSTALL}" <<'PYEOF'
import pathlib, sys
cmake_dir = pathlib.Path(sys.argv[1])
base_install = sys.argv[2]
for name in ("CalypsoConfig-targets.cmake", "CalypsoConfig-targets-release.cmake"):
    p = cmake_dir / name
    if not p.is_file():
        continue
    txt = p.read_text()
    txt = txt.replace(
        "${Calypso_INSTALL_DIR}/../../../../AthenaExternals",
        "/cvmfs/atlas.cern.ch/repo/sw/software/24.0/AthenaExternals",
    )
    txt = txt.replace(
        "${Calypso_INSTALL_DIR}/../../../../Athena",
        "/cvmfs/atlas.cern.ch/repo/sw/software/24.0/Athena",
    )
    txt = txt.replace("${_IMPORT_PREFIX}", base_install)
    p.write_text(txt)
PYEOF

# Exact closed 15-package reverse-dependency set verified against
# b0_master_43dc6000/install/cmake/CalypsoConfig-targets.cmake and all repo CMakeLists.txt.
# NOTE on PhysicsAnalysis/NeutrinoSearch:
#   Verified incompatible with Athena 24.0.41 / ACTS v32.0.2 and intentionally excluded in
#   official CI/package_filters_CI.txt (-PhysicsAnalysis/.*). NeutrinoSearchAlg.cxx:636-638
#   calls removed pre-v32 ACTS APIs:
#     - Acts::BoundTrackParameters(surface, params, charge, cov) (removed in ACTS v32)
#     - Acts::backward (renamed to Acts::Direction::Backward in ACTS v32)
#   ABI compatibility for NeutrinoSearch (if ported later) is guaranteed by MR A Option 4C
#   keeping IFaserActsExtrapolationTool v1.0 vtable byte-identical to official/master.
cat > "${FILTER}" <<'EOF'
+Control/CalypsoConfiguration
+Control/CalypsoExample/Reconstruction
+PhysicsAnalysis/NtupleDumper
+PhysicsAnalysis/TwoTrackOverlayStudies
+Tracker/TrackerRecAlgs/OverlayRDO
+Tracking/Acts/ActsInterop
+Tracking/Acts/FaserActsGeometry
+Tracking/Acts/FaserActsGeometryInterfaces
+Tracking/Acts/FaserActsKalmanFilter
+Tracking/Acts/FaserActsPatternRecognition
+Tracking/Acts/FaserActsToolInterfaces
+Tracking/Acts/FaserActsVertexing
+Tracking/Acts/RootWriterTools
+Tracking/Acts/TrackFinders
+Tracking/Acts/TrackingTruthUtils
-.*
EOF
cp -f "${FILTER}" "${OUT_DIR}/package_filters.txt"

cat > "${WORKDIR_SRC}/CMakeLists.txt" <<'EOF'
cmake_minimum_required(VERSION 3.10)
set(CMAKE_POLICY_DEFAULT_CMP0074 NEW)

project(WorkDir VERSION 1.0.0 LANGUAGES C CXX Fortran)

find_package(Calypso REQUIRED)

set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
set(ATLAS_GEANT4_USE_LTO OFF)

atlas_ctest_setup()
atlas_project(PROJECT_ROOT "${MR_CALYPSO_SOURCE}/" USE Calypso ${Calypso_VERSION})

lcg_generate_env(SH_FILE ${CMAKE_BINARY_DIR}/${ATLAS_PLATFORM}/env_setup.sh)
install(FILES ${CMAKE_BINARY_DIR}/${ATLAS_PLATFORM}/env_setup.sh DESTINATION .)
EOF

export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
export CCACHE_DIR=/tmp/xcheng_ccache
export CCACHE_MAXSIZE=20G
export CCACHE_NOHASHDIR=1
export CCACHE_BASEDIR=/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees
export CCACHE_SLOPPINESS=time_macros,include_file_mtime,pch_defines
export PYTHONDONTWRITEBYTECODE=1

{
    echo "============================================================"
    echo "Overlay name : ${NAME}"
    echo "Source dir   : ${SRC}"
    echo "Commit SHA   : $(git -C "${SRC}" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "Base install : ${BASE_INSTALL}"
    echo "Build dir    : ${BLD}"
    echo "Install dir  : ${EOS_INSTALL}"
    echo "Jobs         : ${JOBS}"
    echo "Host         : $(hostname -f 2>/dev/null || hostname)"
    echo "Start UTC    : $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "============================================================"

    ccache -z || true

    T0=$(date +%s)
    set +eu
    set --
    source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null
    _rc=$?
    if [[ $_rc -ne 0 ]]; then
        echo "ERROR: atlasLocalSetup.sh failed (rc=${_rc})"
        exit 11
    fi
    cd "${AS_WORK}" || exit 11
    source "${AtlasSetup}/scripts/asetup.sh" --input="${SRC}/asetup.faser" Athena,24.0.41 </dev/null
    _rc=$?
    set -u
    if [[ $_rc -ne 0 ]]; then
        echo "ERROR: asetup.sh failed (rc=${_rc})"
        exit 12
    fi
    unset MAKEFLAGS MFLAGS CMAKE_BUILD_PARALLEL_LEVEL
    echo "Athena env: AtlasVersion=${AtlasVersion:-unknown} BINARY_TAG=${BINARY_TAG:-unknown}"

    T_CFG_START=$(date +%s)
    cmake -S "${WORKDIR_SRC}" -B "${BLD}" \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="${EOS_INSTALL}" \
        -DMR_CALYPSO_SOURCE="${SRC}" \
        -DCalypso_DIR="${BASE_PROXY}/cmake" \
        -DCMAKE_PREFIX_PATH="${BASE_PROXY}" \
        -DATLAS_PACKAGE_FILTER_FILE="${FILTER}" \
        -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
        -DCMAKE_C_COMPILER_LAUNCHER=ccache
    CFG_RC=$?
    T_CFG_END=$(date +%s)
    echo "[TIMING] configure_s=$((T_CFG_END - T_CFG_START)) rc=${CFG_RC}"
    [[ "${CFG_RC}" -eq 0 ]] || exit 20

    T_BLD_START=$(date +%s)
    export LD_LIBRARY_PATH="${BASE_INSTALL}/lib:${LD_LIBRARY_PATH:-}"
    export PYTHONPATH="${BASE_INSTALL}/python:${PYTHONPATH:-}"
    cmake --build "${BLD}" --parallel "${JOBS}"
    BLD_RC=$?
    T_BLD_END=$(date +%s)
    echo "[TIMING] build_s=$((T_BLD_END - T_BLD_START)) rc=${BLD_RC}"
    [[ "${BLD_RC}" -eq 0 ]] || exit 21

    T_INS_START=$(date +%s)
    rm -rf "${LOCAL_STAGE}"
    mkdir -p "${LOCAL_STAGE}" "${EOS_INSTALL}"
    DESTDIR="${LOCAL_STAGE}" cmake --install "${BLD}"
    INS_RC=$?
    if [[ "${INS_RC}" -eq 0 && -f "${LOCAL_STAGE}${EOS_INSTALL}/setup.sh" ]]; then
        mv "${LOCAL_STAGE}${EOS_INSTALL}/setup.sh" "${LOCAL_STAGE}${EOS_INSTALL}/overlay_setup.sh"
        cat > "${LOCAL_STAGE}${EOS_INSTALL}/setup.sh" <<WRAPPER_EOF
# Self-contained chained setup: base Calypso install + selective WorkDir overlay
_MR_OVERLAY_BASE="${BASE_INSTALL}"
if [ -n "\${BASH_SOURCE[0]:-}" ]; then
    _MR_OVERLAY_DIR="\$(cd -- "\$(dirname -- "\${BASH_SOURCE[0]}")" && pwd -P)"
else
    _MR_OVERLAY_DIR="${EOS_INSTALL}"
fi
source "\${_MR_OVERLAY_BASE}/setup.sh" "\$@" || return \$?
source "\${_MR_OVERLAY_DIR}/overlay_setup.sh" "\$@" || return \$?
unset _MR_OVERLAY_BASE _MR_OVERLAY_DIR
WRAPPER_EOF
        rsync -a --delete "${LOCAL_STAGE}${EOS_INSTALL}/" "${EOS_INSTALL}/"
        INS_RC=$?
    else
        echo "ERROR: staged WorkDir setup.sh missing at ${LOCAL_STAGE}${EOS_INSTALL}"
        INS_RC=23
    fi
    rm -rf "${LOCAL_STAGE}"
    cp -f "${SRC}/asetup.faser" "${EOS_INSTALL}/asetup.faser"
    T_INS_END=$(date +%s)
    echo "[TIMING] install_s=$((T_INS_END - T_INS_START)) rc=${INS_RC}"
    [[ "${INS_RC}" -eq 0 ]] || exit 22

    echo "=== CCACHE STATS ==="
    ccache -s || true
    T1=$(date +%s)
    echo "[TIMING] total_build_install_s=$((T1 - T0))"
} > "${BUILD_LOG}" 2>&1
MAIN_RC=$?
if [[ "${MAIN_RC}" -ne 0 ]]; then
    echo "OVERLAY BUILD FAILED for ${NAME} (rc=${MAIN_RC}); see ${BUILD_LOG}" >&2
    tail -n 40 "${BUILD_LOG}" >&2
    exit "${MAIN_RC}"
fi

# Verify installed chained EOS setup.sh in pristine env -i subshell (ZERO /tmp leakage!)
_VDIR="$(mktemp -d /tmp/verify_overlay_${NAME}_XXXXXX)"
env -i \
    HOME="${HOME}" \
    USER="${USER:-xcheng}" \
    PATH="/usr/local/bin:/usr/bin:/bin" \
    ${KRB5CCNAME:+KRB5CCNAME="${KRB5CCNAME}"} \
    ${X509_USER_PROXY:+X509_USER_PROXY="${X509_USER_PROXY}"} \
    ${EOS_MGM_URL:+EOS_MGM_URL="${EOS_MGM_URL}"} \
    ATLAS_LOCAL_ROOT_BASE="/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase" \
    EOS_INSTALL="${EOS_INSTALL}" \
    BASE_INSTALL="${BASE_INSTALL}" \
    VERIFY_DIR="${_VDIR}" \
    bash --noprofile --norc -c '
        set +eu
        set --
        source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null >/dev/null || exit 31
        cd "${VERIFY_DIR}" || exit 32
        source "${AtlasSetup}/scripts/asetup.sh" --input="${EOS_INSTALL}/asetup.faser" Athena,24.0.41 </dev/null >/dev/null || exit 33
        source "${EOS_INSTALL}/setup.sh" </dev/null >/dev/null || exit 34
        set -eu
        _pfx="$(cd -- "${EOS_INSTALL}" && pwd -P)"
        _base="$(cd -- "${BASE_INSTALL}" && pwd -P)"
        _reco="$(readlink -f "$(command -v faser_reco.py)")"
        echo "faser_reco.py -> ${_reco}"
        [[ "${_reco}" == "${_pfx}"/* ]] || { echo "ERROR: faser_reco.py outside EOS_INSTALL" >&2; exit 35; }
        _ntuple="$(readlink -f "$(command -v faser_ntuple_maker.py)")"
        echo "faser_ntuple_maker.py -> ${_ntuple}"
        [[ "${_ntuple}" == "${_pfx}"/* ]] || { echo "ERROR: faser_ntuple_maker.py outside EOS_INSTALL" >&2; exit 35; }
        for _var in PATH LD_LIBRARY_PATH PYTHONPATH; do
            _val="${!_var:-}"
            if [[ "${_val}" == *"/tmp/xcheng_mr523_build"* ]]; then
                echo "ERROR: /tmp/xcheng_mr523_build leaked into ${_var}" >&2
                exit 36
            fi
        done
        if grep -q "/tmp/xcheng_mr523_build" "${EOS_INSTALL}/setup.sh" "${EOS_INSTALL}/overlay_setup.sh" "${EOS_INSTALL}/env_setup.sh" 2>/dev/null; then
            echo "ERROR: /tmp/xcheng_mr523_build found in setup scripts" >&2
            exit 37
        fi
        for _lib in libActsInteropLib.so libFaserActsGeometryLib.so libFaserActsGeometry.so libFaserActsKalmanFilter.so libFaserActsVertexing.so libNtupleDumper.so libRootWriterToolsLib.so; do
            [[ -f "${_pfx}/lib/${_lib}" ]] || { echo "ERROR: missing ${_lib}" >&2; exit 38; }
            if ldd "${_pfx}/lib/${_lib}" | grep -q -E "/tmp/xcheng_mr523_build|not found"; then
                echo "ERROR: ldd issue on ${_lib}:" >&2
                ldd "${_pfx}/lib/${_lib}" | grep -E "/tmp/xcheng_mr523_build|not found" >&2
                exit 39
            fi
            echo "LDD OK: ${_lib}"
        done
        [[ -f "${_base}/lib/libFaserSCT_GeoModel.so" ]] || { echo "ERROR: missing base libFaserSCT_GeoModel.so" >&2; exit 40; }
        echo "OVERLAY_SO_COUNT=$(ls "${_pfx}/lib"/*.so | wc -l)"
        echo "VERIFY_OK=true"
    ' > "${VERIFY_LOG}" 2>&1
VERIFY_RC=$?
rm -rf "${_VDIR}"

# Run full overlay CTest (-j4) against the INSTALLED chained EOS prefix
# (catches missing install() rules while finding build-tree *_test.exe at tail of PATH).
T_CT_START=$(date +%s)
(
    set +eu
    set --
    source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null >/dev/null || exit 41
    cd "${AS_WORK}" || exit 41
    source "${AtlasSetup}/scripts/asetup.sh" --input="${EOS_INSTALL}/asetup.faser" Athena,24.0.41 </dev/null >/dev/null || exit 42
    source "${EOS_INSTALL}/setup.sh" </dev/null >/dev/null || exit 43
    _bld_bin="$(find "${BLD}" -maxdepth 2 -type d -name bin -print -quit)"
    if [[ -n "${_bld_bin}" ]]; then
        export PATH="${PATH}:${_bld_bin}"
    fi
    set -u
    cd "${BLD}" || exit 45
    ctest -j4 --output-on-failure
) > "${CTEST_LOG}" 2>&1
CTEST_RC=$?
T_CT_END=$(date +%s)
CTEST_S=$((T_CT_END - T_CT_START))
echo "[TIMING] ctest_s=${CTEST_S} rc=${CTEST_RC}" >> "${CTEST_LOG}"
if [[ -f "${BLD}/Testing/Temporary/LastTest.log" ]]; then
    cp -f "${BLD}/Testing/Temporary/LastTest.log" "${OUT_DIR}/LastTest.log"
fi

python3 - "${MANIFEST_JSON}" "${SUMMARY_JSON}" "${NAME}" "${SRC}" "${GIT_SHA}" "${GIT_BRANCH}" "${BASE_INSTALL}" "${BASE_SHA}" "${EOS_INSTALL}" "${VERIFY_RC}" "${CTEST_RC}" "${CTEST_S}" <<'PYEOF'
import datetime, json, pathlib, socket, sys
manifest_p, summary_p, name, src, sha, br, base_inst, base_sha, install_dir, vrc, crc, cs = sys.argv[1:]
payload = {
    "build_type": "overlay",
    "build_name": name,
    "source_dir": src,
    "git_sha": sha,
    "branch": br,
    "base_install": base_inst,
    "base_sha": base_sha,
    "install_dir": install_dir,
    "verify_rc": int(vrc),
    "ctest_rc": int(crc),
    "ctest_s": int(cs),
    "status": "ok" if int(vrc) == 0 and int(crc) == 0 else "failed",
    "host": socket.getfqdn(),
    "utc_timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
}
for out_p in (manifest_p, summary_p):
    p = pathlib.Path(out_p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2) + "\n")
PYEOF

echo "=== DONE OVERLAY ${NAME}: verify_rc=${VERIFY_RC} ctest_rc=${CTEST_RC} ctest_s=${CTEST_S} ==="
tail -n 15 "${BUILD_LOG}"
cat "${VERIFY_LOG}"
tail -n 25 "${CTEST_LOG}"
if [[ "${VERIFY_RC}" -ne 0 ]]; then
    exit "${VERIFY_RC}"
fi
exit "${CTEST_RC}"
