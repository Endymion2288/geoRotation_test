#!/usr/bin/env bash
# Reusable clean Release build + EOS install + env-i verification + CTest runner
# Usage: bash build_one_baseline.sh <name> <src_dir> [jobs=24] [--write-manifest-only]
set -uo pipefail

WRITE_MANIFEST_ONLY=0
POSITIONAL=()
for arg in "$@"; do
    case "${arg}" in
        --write-manifest-only)
            WRITE_MANIFEST_ONLY=1
            ;;
        --*)
            echo "ERROR: Unknown option: ${arg}" >&2
            exit 2
            ;;
        *)
            POSITIONAL+=("${arg}")
            ;;
    esac
done

NAME="${POSITIONAL[0]:?Usage: $0 <name> <src_dir> [jobs] [--write-manifest-only]}"
SRC="${POSITIONAL[1]:?Usage: $0 <name> <src_dir> [jobs] [--write-manifest-only]}"
JOBS="${POSITIONAL[2]:-24}"

OUT_DIR="${BUILD_OUT_DIR:-/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/${NAME}}"
EOS_INSTALL="${OUT_DIR}/install"
BUILD_LOG="${OUT_DIR}/build.log"
CTEST_LOG="${OUT_DIR}/ctest.log"
VERIFY_LOG="${OUT_DIR}/verify_install.log"
SUMMARY_JSON="${OUT_DIR}/summary.json"
MANIFEST_JSON="${EOS_INSTALL}/build_manifest.json"
[[ "${WRITE_MANIFEST_ONLY}" -eq 1 ]] || rm -f "${CTEST_LOG}" "${OUT_DIR}/LastTest.log" "${VERIFY_LOG}" "${SUMMARY_JSON}" "${MANIFEST_JSON}"

GIT_SHA="$(git -C "${SRC}" rev-parse HEAD 2>/dev/null || echo unknown)"
GIT_BRANCH="$(git -C "${SRC}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
SUBMOD_SHA="$(git -C "${SRC}/faser-common" rev-parse HEAD 2>/dev/null || echo unknown)"

if [[ "${WRITE_MANIFEST_ONLY}" -eq 1 ]]; then
    if [[ ! -f "${EOS_INSTALL}/setup.sh" || ! -f "${BUILD_LOG}" || ! -f "${VERIFY_LOG}" || ! -f "${CTEST_LOG}" ]]; then
        echo "ERROR: --write-manifest-only requires existing setup.sh, build.log, verify_install.log, and ctest.log in ${OUT_DIR}" >&2
        exit 13
    fi
    if [[ "${GIT_SHA}" == "unknown" ]]; then
        echo "ERROR: Could not resolve git SHA for ${SRC}" >&2
        exit 14
    fi
    BUILD_LOG_SHA="$(python3 - "${BUILD_LOG}" <<'PYSHA'
import pathlib, re, sys
txt = pathlib.Path(sys.argv[1]).read_text(errors="replace")
m = re.search(r"^Commit SHA\s*:\s*([0-9a-fA-F]{7,40})\s*$", txt, re.MULTILINE)
print(m.group(1) if m else "")
PYSHA
)"
    if [[ -z "${BUILD_LOG_SHA}" ]]; then
        echo "ERROR: Could not parse valid 'Commit SHA :' from ${BUILD_LOG}" >&2
        exit 15
    fi
    if [[ "${GIT_SHA,,}" != "${BUILD_LOG_SHA,,}" ]]; then
        echo "ERROR: git HEAD SHA (${GIT_SHA}) != build.log Commit SHA (${BUILD_LOG_SHA}) in ${BUILD_LOG}" >&2
        exit 16
    fi
    VERIFY_RC=1
    grep -q "^VERIFY_OK=true$" "${VERIFY_LOG}" && VERIFY_RC=0
    CTEST_RC="$(python3 -c 'import pathlib,re,sys; m=re.search(r"\[TIMING\]\s+ctest_s=(\d+)\s+rc=(\d+)", pathlib.Path(sys.argv[1]).read_text(errors="replace")); print(m.group(2) if m else "1")' "${CTEST_LOG}")"
    CTEST_S="$(python3 -c 'import pathlib,re,sys; m=re.search(r"\[TIMING\]\s+ctest_s=(\d+)\s+rc=(\d+)", pathlib.Path(sys.argv[1]).read_text(errors="replace")); print(m.group(1) if m else "0")' "${CTEST_LOG}")"
    python3 - "${MANIFEST_JSON}" "${SUMMARY_JSON}" "${NAME}" "${SRC}" "${GIT_SHA}" "${BUILD_LOG_SHA}" "${GIT_BRANCH}" "${SUBMOD_SHA}" "${EOS_INSTALL}" "${VERIFY_RC}" "${CTEST_RC}" "${CTEST_S}" <<'PYEOF'
import datetime, json, pathlib, socket, sys
manifest_p, summary_p, name, src, sha, log_sha, br, sub_sha, install_dir, vrc, crc, cs = sys.argv[1:]
lib_dir = pathlib.Path(install_dir) / "lib"
so_count = len(list(lib_dir.glob("*.so"))) if lib_dir.is_dir() else 0
payload = {
    "build_type": "full_baseline",
    "provenance_level": "retroactive_verified_from_build_logs",
    "build_name": name,
    "source_dir": src,
    "git_sha": sha,
    "build_log_git_sha": log_sha,
    "branch": br,
    "submodule_sha": sub_sha,
    "install_dir": install_dir,
    "so_count": so_count,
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
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n")
    tmp.replace(p)
PYEOF
    echo "=== WROTE MANIFEST ${NAME}: sha=${GIT_SHA} build_log_sha=${BUILD_LOG_SHA} verify_rc=${VERIFY_RC} ctest_rc=${CTEST_RC} ==="
    [[ "${VERIFY_RC}" -eq 0 && "${CTEST_RC}" -eq 0 ]] && exit 0
    exit 1
fi

BLD="/tmp/xcheng_mr523_build/${NAME}"
LOCAL_STAGE="/tmp/xcheng_mr523_build/${NAME}_stage"
AS_WORK="/tmp/xcheng_mr523_build/${NAME}_asetup"

mkdir -p "${OUT_DIR}" "${BLD}" "${LOCAL_STAGE}" "${AS_WORK}" /tmp/xcheng_ccache

export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
export CCACHE_DIR=/tmp/xcheng_ccache
export CCACHE_MAXSIZE=20G
export CCACHE_NOHASHDIR=1
export CCACHE_BASEDIR=/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees
export CCACHE_SLOPPINESS=time_macros,include_file_mtime,pch_defines
export PYTHONDONTWRITEBYTECODE=1

{
    echo "============================================================"
    echo "Build name : ${NAME}"
    echo "Source dir : ${SRC}"
    echo "Commit SHA : $(git -C "${SRC}" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "Submodule  : $(git -C "${SRC}/faser-common" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "Build dir  : ${BLD}"
    echo "Install dir: ${EOS_INSTALL}"
    echo "Jobs       : ${JOBS}"
    echo "Host       : $(hostname -f 2>/dev/null || hostname)"
    echo "Start UTC  : $(date -u +%Y-%m-%dT%H:%M:%SZ)"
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
    # Athena asetup injects MAKEFLAGS="-jN -lN", which throttles gmake to -j1
    # whenever shared lxplus load average exceeds N. Clear it so --parallel works.
    unset MAKEFLAGS MFLAGS CMAKE_BUILD_PARALLEL_LEVEL
    echo "Athena env: AtlasVersion=${AtlasVersion:-unknown} BINARY_TAG=${BINARY_TAG:-unknown}"

    FILTER="${SRC}/CI/package_filters_CI.txt"
    if [[ ! -f "${FILTER}" ]]; then
        FILTER="${SRC}/package_filters.txt"
    fi
    echo "Package filter: ${FILTER}"

    T_CFG_START=$(date +%s)
    cmake -S "${SRC}" -B "${BLD}" \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="${EOS_INSTALL}" \
        -DATLAS_PACKAGE_FILTER_FILE="${FILTER}" \
        -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
        -DCMAKE_C_COMPILER_LAUNCHER=ccache
    CFG_RC=$?
    T_CFG_END=$(date +%s)
    echo "[TIMING] configure_s=$((T_CFG_END - T_CFG_START)) rc=${CFG_RC}"
    [[ "${CFG_RC}" -eq 0 ]] || exit 20

    T_BLD_START=$(date +%s)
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
        rsync -a --delete "${LOCAL_STAGE}${EOS_INSTALL}/" "${EOS_INSTALL}/"
        INS_RC=$?
    elif [[ "${INS_RC}" -eq 0 ]]; then
        echo "WARN: staged setup.sh missing at ${LOCAL_STAGE}${EOS_INSTALL}; direct cmake --install"
        cmake --install "${BLD}"
        INS_RC=$?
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
    echo "BUILD FAILED for ${NAME} (rc=${MAIN_RC}); see ${BUILD_LOG}" >&2
    tail -n 40 "${BUILD_LOG}" >&2
    exit "${MAIN_RC}"
fi

# Verify installed EOS setup.sh in pristine env -i subshell (ZERO /tmp leakage!)
_VDIR="$(mktemp -d /tmp/verify_eos_${NAME}_XXXXXX)"
env -i \
    HOME="${HOME}" \
    USER="${USER:-xcheng}" \
    PATH="/usr/local/bin:/usr/bin:/bin" \
    ${KRB5CCNAME:+KRB5CCNAME="${KRB5CCNAME}"} \
    ${X509_USER_PROXY:+X509_USER_PROXY="${X509_USER_PROXY}"} \
    ${EOS_MGM_URL:+EOS_MGM_URL="${EOS_MGM_URL}"} \
    ATLAS_LOCAL_ROOT_BASE="/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase" \
    EOS_INSTALL="${EOS_INSTALL}" \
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
        _reco="$(readlink -f "$(command -v faser_reco.py)")"
        echo "faser_reco.py -> ${_reco}"
        [[ "${_reco}" == "${_pfx}"/* ]] || { echo "ERROR: faser_reco.py outside EOS_INSTALL" >&2; exit 35; }
        for _var in PATH LD_LIBRARY_PATH PYTHONPATH; do
            _val="${!_var:-}"
            if [[ "${_val}" == *"/tmp/xcheng_mr523_build"* ]]; then
                echo "ERROR: /tmp/xcheng_mr523_build leaked into ${_var}" >&2
                exit 36
            fi
        done
        if grep -q "/tmp/xcheng_mr523_build" "${EOS_INSTALL}/setup.sh" "${EOS_INSTALL}/env_setup.sh" 2>/dev/null; then
            echo "ERROR: /tmp/xcheng_mr523_build found in setup.sh or env_setup.sh" >&2
            exit 37
        fi
        for _lib in libFaserActsGeometryLib.so libFaserActsGeometry.so libFaserActsKalmanFilter.so libNtupleDumper.so; do
            [[ -f "${_pfx}/lib/${_lib}" ]] || { echo "ERROR: missing ${_lib}" >&2; exit 38; }
            if ldd "${_pfx}/lib/${_lib}" | grep -q -E "/tmp/xcheng_mr523_build|not found"; then
                echo "ERROR: ldd issue on ${_lib}:" >&2
                ldd "${_pfx}/lib/${_lib}" | grep -E "/tmp/xcheng_mr523_build|not found" >&2
                exit 39
            fi
            echo "LDD OK: ${_lib}"
        done
        echo "SO_COUNT=$(ls "${_pfx}/lib"/*.so | wc -l)"
        echo "VERIFY_OK=true"
    ' > "${VERIFY_LOG}" 2>&1
VERIFY_RC=$?
rm -rf "${_VDIR}"

# Run full CTest (-j4) against the INSTALLED EOS prefix (catching missing install() rules!)
T_CT_START=$(date +%s)
(
    set +eu
    set --
    source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null >/dev/null || exit 41
    cd "${AS_WORK}" || exit 41
    source "${AtlasSetup}/scripts/asetup.sh" --input="${EOS_INSTALL}/asetup.faser" Athena,24.0.41 </dev/null >/dev/null || exit 42
    source "${EOS_INSTALL}/setup.sh" </dev/null >/dev/null || exit 43
    # Append build-tree bin ONLY at tail so non-installed C++ *_test.exe binaries are found
    # while all installed .so, python/, and scripts resolve strictly from EOS_INSTALL.
    _bld_bin="$(find "${BLD}" -maxdepth 2 -type d -name bin -print -quit)"
    if [[ -n "${_bld_bin}" ]]; then
        export PATH="${PATH}:${_bld_bin}"
    fi
    set -u
    cd "${BLD}" || exit 44
    ctest -j4 --output-on-failure
) > "${CTEST_LOG}" 2>&1
CTEST_RC=$?
T_CT_END=$(date +%s)
CTEST_S=$((T_CT_END - T_CT_START))
echo "[TIMING] ctest_s=${CTEST_S} rc=${CTEST_RC}" >> "${CTEST_LOG}"
if [[ -f "${BLD}/Testing/Temporary/LastTest.log" ]]; then
    cp -f "${BLD}/Testing/Temporary/LastTest.log" "${OUT_DIR}/LastTest.log"
fi

python3 - "${MANIFEST_JSON}" "${SUMMARY_JSON}" "${NAME}" "${SRC}" "${GIT_SHA}" "${GIT_BRANCH}" "${SUBMOD_SHA}" "${EOS_INSTALL}" "${VERIFY_RC}" "${CTEST_RC}" "${CTEST_S}" <<'PYEOF'
import datetime, json, pathlib, socket, sys
manifest_p, summary_p, name, src, sha, br, sub_sha, install_dir, vrc, crc, cs = sys.argv[1:]
lib_dir = pathlib.Path(install_dir) / "lib"
so_count = len(list(lib_dir.glob("*.so"))) if lib_dir.is_dir() else 0
payload = {
    "build_type": "full_baseline",
    "provenance_level": "clean_build",
    "build_name": name,
    "source_dir": src,
    "git_sha": sha,
    "branch": br,
    "submodule_sha": sub_sha,
    "install_dir": install_dir,
    "so_count": so_count,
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
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n")
    tmp.replace(p)
PYEOF

echo "=== DONE ${NAME}: verify_rc=${VERIFY_RC} ctest_rc=${CTEST_RC} ctest_s=${CTEST_S} ==="
tail -n 15 "${BUILD_LOG}"
cat "${VERIFY_LOG}"
tail -n 20 "${CTEST_LOG}"
if [[ "${VERIFY_RC}" -ne 0 ]]; then
    exit "${VERIFY_RC}"
fi
exit "${CTEST_RC}"
