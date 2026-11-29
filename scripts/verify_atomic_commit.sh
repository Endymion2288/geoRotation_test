#!/usr/bin/env bash
# Tier-2 Athena WorkDir overlay build & atomic-commit verification script.
#
# Designed to be run standalone or directly from `git rebase --exec`:
#   git rebase --exec "/eos/home-x/xcheng/FASER/geoRotation_test/scripts/verify_atomic_commit.sh \
#     --build-dir /dev/shm/mr_bld_mr1 -j 6 --ctest-if-present 'FaserActsFrameTransforms_test|FaserActsGeometryBoundary_test'" \
#     refs/remotes/official/upstream-master
#
# Always sets CCACHE_DISABLE=1 to protect AFS home quota.

set -euo pipefail
export CCACHE_DISABLE=1

DEFAULT_BASE_RUN="/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c/run"
DEFAULT_BASE_REF="refs/remotes/official/upstream-master"
ATLAS_PLATFORM_DEFAULT="x86_64-el9-gcc13-opt"

usage() {
    cat <<'EOF'
Usage: verify_atomic_commit.sh [OPTIONS]

Options:
  --source-dir <path>         Calypso worktree root (default: git rev-parse --show-toplevel)
  --base-run <path>           Tier-1 installed Calypso run/ dir
                              (default: /eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c/run)
  --base-ref <git-ref>        Git base ref for cumulative package detection (<base-ref>..HEAD)
                              (default: refs/remotes/official/upstream-master)
  --build-dir <path>          WorkDir build dir (default: /dev/shm/mr_bld_<worktree_name>)
  --install-prefix <path>     Optional install prefix (runs `cmake --install` if given)
  --packages <spec>           Comma-separated package paths relative to source-dir, or "auto" (default: auto)
  --no-abi-closure            Disable automatic downstream ABI closure expansion
  --force-abi-closure         Force full FaserActsGeometry ABI closure even if no headers changed
  -j, --jobs <N>              Parallel compile jobs (default: 6)
  --ctest <regex>             Run CTests matching regex (fails if 0 tests match)
  --ctest-if-present <regex>  Run CTests matching regex if any are registered; skip cleanly if 0 match
  --ctest-all                 Run all registered CTests in the overlay build
  --component-check           Verify rebuilt .so libraries load cleanly with chained setup.sh
  --skip-flake8               Skip flake8_atlas check on changed .py files
  --allow-dirty               Allow uncommitted changes in worktree (still runs git diff --check)
  --clean                     Remove existing build-dir before configuring
  -h, --help                  Show this help
EOF
}

SOURCE_DIR=""
BASE_RUN="$DEFAULT_BASE_RUN"
BASE_REF="$DEFAULT_BASE_REF"
BUILD_DIR=""
INSTALL_PREFIX=""
PACKAGES_SPEC="auto"
ENABLE_ABI_CLOSURE=1
FORCE_ABI_CLOSURE=0
JOBS=6
CTEST_REGEX=""
CTEST_MODE="none" # none | strict | if-present | all
COMPONENT_CHECK=0
SKIP_FLAKE8=0
ALLOW_DIRTY=0
CLEAN_BUILD=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --source-dir) SOURCE_DIR="$2"; shift 2 ;;
        --base-run) BASE_RUN="$2"; shift 2 ;;
        --base-ref) BASE_REF="$2"; shift 2 ;;
        --build-dir) BUILD_DIR="$2"; shift 2 ;;
        --install-prefix) INSTALL_PREFIX="$2"; shift 2 ;;
        --packages) PACKAGES_SPEC="$2"; shift 2 ;;
        --no-abi-closure) ENABLE_ABI_CLOSURE=0; shift ;;
        --force-abi-closure) FORCE_ABI_CLOSURE=1; shift ;;
        -j|--jobs) JOBS="$2"; shift 2 ;;
        --ctest) CTEST_REGEX="$2"; CTEST_MODE="strict"; shift 2 ;;
        --ctest-if-present) CTEST_REGEX="$2"; CTEST_MODE="if-present"; shift 2 ;;
        --ctest-all) CTEST_MODE="all"; shift ;;
        --component-check) COMPONENT_CHECK=1; shift ;;
        --skip-flake8) SKIP_FLAKE8=1; shift ;;
        --allow-dirty) ALLOW_DIRTY=1; shift ;;
        --clean) CLEAN_BUILD=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "[verify_atomic_commit] ERROR: Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

t_start=$(date +%s)

if [[ -z "$SOURCE_DIR" ]]; then
    SOURCE_DIR="$(git rev-parse --show-toplevel)"
fi
SOURCE_DIR="$(cd -- "$SOURCE_DIR" && pwd -P)"
BASE_RUN="$(cd -- "$BASE_RUN" && pwd -P)"

if [[ ! -f "$BASE_RUN/cmake/CalypsoConfig.cmake" || ! -f "$BASE_RUN/setup.sh" ]]; then
    echo "[verify_atomic_commit] ERROR: Base Calypso run dir incomplete: $BASE_RUN" >&2
    exit 1
fi

if [[ -z "$BUILD_DIR" ]]; then
    wt_tag="$(basename "$SOURCE_DIR" | tr -cs 'a-zA-Z0-9_-' '_')"
    BUILD_DIR="/dev/shm/mr_bld_${wt_tag}"
fi

HEAD_SHA="$(git -C "$SOURCE_DIR" rev-parse --short=12 HEAD)"
HEAD_SUBJ="$(git -C "$SOURCE_DIR" log -1 --format=%s HEAD)"
echo "================================================================================"
echo "[verify_atomic_commit] Commit : $HEAD_SHA  $HEAD_SUBJ"
echo "[verify_atomic_commit] Source : $SOURCE_DIR"
echo "[verify_atomic_commit] Base   : $BASE_RUN"
echo "[verify_atomic_commit] Build  : $BUILD_DIR (jobs=$JOBS, CCACHE_DISABLE=$CCACHE_DISABLE)"
echo "================================================================================"

# ------------------------------------------------------------------------------
# Step 1: Git hygiene checks
# ------------------------------------------------------------------------------
echo "[verify_atomic_commit] Step 1/5: git diff --check"
if [[ "$ALLOW_DIRTY" -eq 0 ]]; then
    dirty_out="$(git -C "$SOURCE_DIR" status --porcelain --untracked-files=no)"
    if [[ -n "$dirty_out" ]]; then
        echo "[verify_atomic_commit] ERROR: Worktree has uncommitted tracked changes (use --allow-dirty to override):" >&2
        echo "$dirty_out" >&2
        exit 1
    fi
fi

BASE_REF_SHA="$(git -C "$SOURCE_DIR" rev-parse --verify "$BASE_REF" 2>/dev/null || true)"
CUR_HEAD_SHA="$(git -C "$SOURCE_DIR" rev-parse HEAD)"
if [[ "$CUR_HEAD_SHA" != "$BASE_REF_SHA" ]] && git -C "$SOURCE_DIR" rev-parse --verify HEAD~1 >/dev/null 2>&1; then
    git -C "$SOURCE_DIR" diff --check HEAD~1..HEAD
else
    echo "  (HEAD matches base ref $BASE_REF; skipping upstream HEAD~1..HEAD diff check)"
fi
git -C "$SOURCE_DIR" diff --check
git -C "$SOURCE_DIR" diff --cached --check

# ------------------------------------------------------------------------------
# Step 2: Setup Athena 24.0.41 environment (in build scratch so source stays clean)
# ------------------------------------------------------------------------------
if [[ "$CLEAN_BUILD" -eq 1 && -d "$BUILD_DIR" ]]; then
    echo "[verify_atomic_commit] Cleaning build dir: $BUILD_DIR"
    rm -rf "$BUILD_DIR"
fi
mkdir -p "$BUILD_DIR/asetup_env" "$BUILD_DIR/workdir_src"

setup_athena() {
    local prev_cwd="$PWD"
    set +eu
    export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
    # shellcheck disable=SC1091
    source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet || { cd "$prev_cwd"; return 1; }
    cd "$BUILD_DIR/asetup_env" || return 1
    # shellcheck disable=SC1091
    source "${AtlasSetup}/scripts/asetup.sh" --input="$SOURCE_DIR/asetup.faser" Athena,24.0.41 >/dev/null || { cd "$prev_cwd"; return 1; }
    cd "$prev_cwd"
    set -eu
}

if [[ "${AtlasVersion:-}" != "24.0.41" ]] || ! command -v flake8_atlas >/dev/null 2>&1; then
    echo "[verify_atomic_commit] Setting up Athena 24.0.41..."
    setup_athena
fi

# ------------------------------------------------------------------------------
# Step 3: Python syntax & flake8_atlas on changed .py files in HEAD~1..HEAD
# ------------------------------------------------------------------------------
echo "[verify_atomic_commit] Step 2/5: Python compile & flake8_atlas checks"
CHANGED_PY_FILES=()
if [[ "$CUR_HEAD_SHA" != "$BASE_REF_SHA" ]] && git -C "$SOURCE_DIR" rev-parse --verify HEAD~1 >/dev/null 2>&1; then
    while IFS= read -r relpath; do
        [[ -z "$relpath" ]] && continue
        [[ "$relpath" == *.py ]] || continue
        [[ -f "$SOURCE_DIR/$relpath" ]] || continue
        CHANGED_PY_FILES+=("$SOURCE_DIR/$relpath")
    done < <(git -C "$SOURCE_DIR" diff --name-only --diff-filter=ACMR HEAD~1..HEAD)
fi
if [[ "$ALLOW_DIRTY" -eq 1 ]]; then
    while IFS= read -r relpath; do
        [[ -z "$relpath" ]] && continue
        [[ "$relpath" == *.py ]] || continue
        [[ -f "$SOURCE_DIR/$relpath" ]] || continue
        CHANGED_PY_FILES+=("$SOURCE_DIR/$relpath")
    done < <(git -C "$SOURCE_DIR" diff --name-only --diff-filter=ACMR)
fi

if [[ "${#CHANGED_PY_FILES[@]}" -gt 0 ]]; then
    # Deduplicate
    mapfile -t UNIQUE_PY_FILES < <(printf '%s\n' "${CHANGED_PY_FILES[@]}" | sort -u)
    for pyf in "${UNIQUE_PY_FILES[@]}"; do
        echo "  py_compile: ${pyf#"$SOURCE_DIR/"}"
        python3 -m py_compile "$pyf"
    done
    if [[ "$SKIP_FLAKE8" -eq 0 ]]; then
        if command -v flake8_atlas >/dev/null 2>&1; then
            echo "  flake8_atlas (${#UNIQUE_PY_FILES[@]} file(s))..."
            flake8_atlas "${UNIQUE_PY_FILES[@]}"
        else
            echo "[verify_atomic_commit] WARNING: flake8_atlas not found on PATH; py_compile passed."
        fi
    fi
else
    echo "  (no .py files modified in this commit)"
fi

# ------------------------------------------------------------------------------
# Step 4: Resolve package list & ABI closure, generate WorkDir overlay CMake
# ------------------------------------------------------------------------------
echo "[verify_atomic_commit] Step 3/5: Resolve overlay packages & configure/build WorkDir"

PKG_RESOLVE_JSON="$BUILD_DIR/resolved_packages.json"
python3 - "$SOURCE_DIR" "$BASE_REF" "$PACKAGES_SPEC" "$ENABLE_ABI_CLOSURE" "$FORCE_ABI_CLOSURE" "$ALLOW_DIRTY" "$PKG_RESOLVE_JSON" <<'PY'
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

source_dir = Path(sys.argv[1]).resolve()
base_ref = sys.argv[2]
packages_spec = sys.argv[3]
enable_abi = bool(int(sys.argv[4]))
force_abi = bool(int(sys.argv[5]))
allow_dirty = bool(int(sys.argv[6]))
out_json = Path(sys.argv[7])

def git_lines(*args: str) -> list[str]:
    res = subprocess.run(
        ["git", "-C", str(source_dir), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return []
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]

def find_package_for_file(rel_path: str) -> str | None:
    p = (source_dir / rel_path).parent
    while p != source_dir and source_dir in p.parents:
        if (p / "CMakeLists.txt").is_file():
            return p.relative_to(source_dir).as_posix()
        p = p.parent
    return None

# Determine cumulative diff range
merge_base = git_lines("merge-base", base_ref, "HEAD")
if merge_base:
    diff_range = f"{merge_base[0]}..HEAD"
else:
    diff_range = "HEAD~1..HEAD"

cumulative_files = git_lines("diff", "--name-only", diff_range)
if allow_dirty:
    cumulative_files += git_lines("diff", "--name-only")
    cumulative_files += git_lines("diff", "--cached", "--name-only")
cumulative_files = sorted(set(cumulative_files))

commit_status = git_lines("diff-tree", "--no-commit-id", "--name-status", "-r", "HEAD")
has_structural_change = any(
    line.split("\t", 1)[0][:1] in {"A", "D", "R"} or line.endswith("CMakeLists.txt")
    for line in commit_status
)

selected: set[str] = set()
if packages_spec != "auto":
    for item in packages_spec.replace(",", " ").split():
        pkg = item.strip().strip("/")
        if not pkg:
            continue
        if not (source_dir / pkg / "CMakeLists.txt").is_file():
            raise SystemExit(f"ERROR: Requested package has no CMakeLists.txt: {pkg}")
        selected.add(pkg)
else:
    for rel in cumulative_files:
        pkg = find_package_for_file(rel)
        if pkg:
            selected.add(pkg)

# ABI closure expansion
abi_reasons: list[str] = []
header_exts = (".h", ".hh", ".hpp", ".hxx", ".icc", ".ipp")

def has_header_change(pkg_prefix: str) -> bool:
    for rel in cumulative_files:
        if rel.startswith(pkg_prefix + "/") and rel.endswith(header_exts):
            return True
    return False

GEOM_ABI_CLOSURE = [
    "Tracking/Acts/FaserActsGeometryInterfaces",
    "Tracking/Acts/FaserActsGeometry",
    "Tracking/Acts/FaserActsKalmanFilter",
    "Tracking/Acts/FaserActsVertexing",
    "Tracking/Acts/RootWriterTools",
    "PhysicsAnalysis/NtupleDumper",
    "PhysicsAnalysis/TwoTrackOverlayStudies",
    "Tracking/Acts/FaserActsPatternRecognition",
]

if enable_abi:
    geom_pkgs_selected = (
        "Tracking/Acts/FaserActsGeometryInterfaces" in selected
        or "Tracking/Acts/FaserActsGeometry" in selected
    )
    geom_headers_changed = (
        has_header_change("Tracking/Acts/FaserActsGeometryInterfaces")
        or has_header_change("Tracking/Acts/FaserActsGeometry")
    )
    if force_abi or (geom_pkgs_selected and geom_headers_changed):
        for p in GEOM_ABI_CLOSURE:
            if (source_dir / p / "CMakeLists.txt").is_file():
                selected.add(p)
        abi_reasons.append("FaserActsGeometry(Interfaces) header change -> full ACTS ABI closure")

    if "Tracking/Acts/RootWriterTools" in selected and has_header_change("Tracking/Acts/RootWriterTools"):
        for p in ("Tracking/Acts/FaserActsKalmanFilter", "Tracking/Acts/TrackFinders"):
            if (source_dir / p / "CMakeLists.txt").is_file():
                selected.add(p)
        abi_reasons.append("RootWriterTools header change -> FaserActsKalmanFilter + TrackFinders")

    if "Tracking/Acts/FaserActsVertexing" in selected and has_header_change("Tracking/Acts/FaserActsVertexing"):
        for p in ("PhysicsAnalysis/NtupleDumper", "PhysicsAnalysis/TwoTrackOverlayStudies"):
            if (source_dir / p / "CMakeLists.txt").is_file():
                selected.add(p)
        abi_reasons.append("FaserActsVertexing header change -> NtupleDumper + TwoTrackOverlayStudies")

payload = {
    "diff_range": diff_range,
    "packages": sorted(selected),
    "abi_reasons": abi_reasons,
    "has_structural_change": has_structural_change,
    "cumulative_file_count": len(cumulative_files),
}
out_json.write_text(json.dumps(payload, indent=2) + "\n")
print(f"  Diff range : {diff_range} ({len(cumulative_files)} file(s))")
if abi_reasons:
    for r in abi_reasons:
        print(f"  ABI closure: {r}")
print(f"  Packages ({len(payload['packages'])}): {', '.join(payload['packages']) or '(none)'}")
PY

mapfile -t SELECTED_PACKAGES < <(python3 -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))["packages"]))' "$PKG_RESOLVE_JSON")
HAS_STRUCTURAL_CHANGE="$(python3 -c 'import json,sys; print(1 if json.load(open(sys.argv[1]))["has_structural_change"] else 0)' "$PKG_RESOLVE_JSON")"

if [[ "${#SELECTED_PACKAGES[@]}" -eq 0 || -z "${SELECTED_PACKAGES[0]}" ]]; then
    echo "[verify_atomic_commit] No CMake packages modified (docs/root-only commit); skipping WorkDir build."
    t_end=$(date +%s)
    echo "[verify_atomic_commit] PASS (non-package commit, $((t_end - t_start))s)"
    exit 0
fi

# Generate WorkDir CMakeLists.txt and package_filters.txt
WORKDIR_SRC="$BUILD_DIR/workdir_src"
FILTER_FILE="$BUILD_DIR/package_filters.txt"
FILTER_FILE_NEW="$BUILD_DIR/package_filters.txt.new"
CMAKELISTS_FILE="$WORKDIR_SRC/CMakeLists.txt"
CMAKELISTS_NEW="$WORKDIR_SRC/CMakeLists.txt.new"

{
    for pkg in "${SELECTED_PACKAGES[@]}"; do
        printf '+%s\n' "$pkg"
    done
    printf -- '-.*\n'
} > "$FILTER_FILE_NEW"

cat > "$CMAKELISTS_NEW" <<'EOF'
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

# Determine whether CMake configure is needed
NEED_CONFIGURE=0
STAMP_FILE="$BUILD_DIR/.overlay_config_stamp"
NEW_STAMP="${SOURCE_DIR}|${BASE_RUN}|${INSTALL_PREFIX}"

if [[ ! -f "$BUILD_DIR/CMakeCache.txt" ]]; then
    NEED_CONFIGURE=1
elif [[ ! -f "$STAMP_FILE" ]] || [[ "$(cat "$STAMP_FILE")" != "$NEW_STAMP" ]]; then
    NEED_CONFIGURE=1
elif [[ ! -f "$FILTER_FILE" ]] || ! cmp -s "$FILTER_FILE_NEW" "$FILTER_FILE"; then
    NEED_CONFIGURE=1
elif [[ ! -f "$CMAKELISTS_FILE" ]] || ! cmp -s "$CMAKELISTS_NEW" "$CMAKELISTS_FILE"; then
    NEED_CONFIGURE=1
elif [[ "$HAS_STRUCTURAL_CHANGE" -eq 1 ]]; then
    NEED_CONFIGURE=1
fi

mv "$FILTER_FILE_NEW" "$FILTER_FILE"
mv "$CMAKELISTS_NEW" "$CMAKELISTS_FILE"

EFFECTIVE_INSTALL_PREFIX="${INSTALL_PREFIX:-$BUILD_DIR/install_stage}"

if [[ "$NEED_CONFIGURE" -eq 1 ]]; then
    echo "[verify_atomic_commit] Running CMake configure..."
    t_cfg0=$(date +%s)
    CMAKE_LOG="$BUILD_DIR/cmake_configure.log"
    cmake -S "$WORKDIR_SRC" -B "$BUILD_DIR" \
        -DMR_CALYPSO_SOURCE="$SOURCE_DIR" \
        -DCalypso_DIR="$BASE_RUN/cmake" \
        -DCMAKE_PREFIX_PATH="$BASE_RUN" \
        -DCMAKE_INSTALL_PREFIX="$EFFECTIVE_INSTALL_PREFIX" \
        -DATLAS_PACKAGE_FILTER_FILE="$FILTER_FILE" \
        2>&1 | tee "$CMAKE_LOG"
    if ! grep -q "libchecker_gccplugins.so" "$CMAKE_LOG"; then
        echo "[verify_atomic_commit] WARNING: libchecker_gccplugins.so not observed in configure output!" >&2
    fi
    printf '%s' "$NEW_STAMP" > "$STAMP_FILE"
    t_cfg1=$(date +%s)
    echo "[verify_atomic_commit] Configure done ($((t_cfg1 - t_cfg0))s)"
else
    echo "[verify_atomic_commit] Reusing existing CMake configuration (incremental build)"
fi

echo "[verify_atomic_commit] Building with -j${JOBS}..."
t_bld0=$(date +%s)
(
    set +eu
    unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP
    # shellcheck disable=SC1091
    source "$BASE_RUN/setup.sh" || exit 1
    set -eu
    cmake --build "$BUILD_DIR" --parallel "$JOBS"
)
t_bld1=$(date +%s)
echo "[verify_atomic_commit] Build done ($((t_bld1 - t_bld0))s)"

OVERLAY_RUN_DIR="$BUILD_DIR/${ATLAS_PLATFORM:-$ATLAS_PLATFORM_DEFAULT}"
if [[ -n "$INSTALL_PREFIX" ]]; then
    echo "[verify_atomic_commit] Installing overlay -> $INSTALL_PREFIX"
    mkdir -p "$INSTALL_PREFIX"
    cmake --install "$BUILD_DIR"
    OVERLAY_RUN_DIR="$INSTALL_PREFIX"
fi

# ------------------------------------------------------------------------------
# Step 5: Optional component / library load check & CTests (chained setup.sh)
# ------------------------------------------------------------------------------
run_in_chained_env() {
    (
        set +eu
        unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP
        unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP
        # shellcheck disable=SC1091
        source "$BASE_RUN/setup.sh" || exit 1
        # shellcheck disable=SC1091
        source "$OVERLAY_RUN_DIR/setup.sh" || exit 1
        set -eu
        "$@"
    )
}

if [[ "$COMPONENT_CHECK" -eq 1 ]]; then
    echo "[verify_atomic_commit] Step 4/5: Component & shared library load verification"
    run_in_chained_env python3 - "$OVERLAY_RUN_DIR" <<'PY'
import ctypes
import os
import sys
from pathlib import Path

overlay = Path(sys.argv[1]).resolve()
lib_dir = overlay / "lib"
loaded = []
if lib_dir.is_dir():
    for so in sorted(lib_dir.glob("lib*.so")):
        ctypes.CDLL(str(so), mode=os.RTLD_GLOBAL)
        loaded.append(so.name)
print(f"  Loaded {len(loaded)} overlay shared lib(s): {', '.join(loaded) or '(none)'}")
print(f"  Calypso_DIR = {os.environ.get('Calypso_DIR')}")
print(f"  WorkDir_DIR = {os.environ.get('WorkDir_DIR')}")
assert str(overlay) in os.environ.get("LD_LIBRARY_PATH", ""), "Overlay lib dir missing from LD_LIBRARY_PATH"
assert os.environ.get("LD_LIBRARY_PATH", "").index(str(overlay / "lib")) < os.environ.get("LD_LIBRARY_PATH", "").index(os.environ.get("Calypso_DIR", "") + "/lib"), \
    "Overlay lib dir does not precede base Calypso lib dir in LD_LIBRARY_PATH!"
PY
else
    echo "[verify_atomic_commit] Step 4/5: Component check skipped (pass --component-check to enable)"
fi

echo "[verify_atomic_commit] Step 5/5: CTest verification (mode=$CTEST_MODE)"
case "$CTEST_MODE" in
    none)
        echo "  (no CTest requested)"
        ;;
    strict)
        run_in_chained_env ctest --test-dir "$BUILD_DIR" -R "$CTEST_REGEX" --no-tests=error --output-on-failure
        ;;
    if-present)
        matched_count="$(run_in_chained_env ctest --test-dir "$BUILD_DIR" -R "$CTEST_REGEX" -N | awk '/Total Tests:/ {print $3}')"
        if [[ "${matched_count:-0}" -gt 0 ]]; then
            echo "  Running ${matched_count} matching CTest(s) for regex: $CTEST_REGEX"
            run_in_chained_env ctest --test-dir "$BUILD_DIR" -R "$CTEST_REGEX" --no-tests=error --output-on-failure
        else
            echo "  (0 CTests match '$CTEST_REGEX' at commit $HEAD_SHA; skipping cleanly)"
        fi
        ;;
    all)
        matched_count="$(run_in_chained_env ctest --test-dir "$BUILD_DIR" -N | awk '/Total Tests:/ {print $3}')"
        if [[ "${matched_count:-0}" -gt 0 ]]; then
            echo "  Running all ${matched_count} registered overlay CTest(s)"
            run_in_chained_env ctest --test-dir "$BUILD_DIR" --output-on-failure
        else
            echo "  (0 CTests registered in selected packages)"
        fi
        ;;
esac

t_end=$(date +%s)
echo "================================================================================"
echo "[verify_atomic_commit] PASS: $HEAD_SHA ($((t_end - t_start))s total)"
echo "================================================================================"
