#!/usr/bin/env bash
# Shared pristine Athena 24.0.41 + Calypso EOS runtime & LCG_107 helpers for
# MR !523 audit HTCondor validation workers.
#
# Rules enforced:
# - NEVER name local variables `cmd` or `asetup_dir` (AtlasSetup aliases clobber them).
# - ALWAYS clear positional args (`set --`) before sourcing Athena/Calypso setup scripts.
# - ALWAYS verify `which faser_reco.py` resolves inside the requested EOS install prefix.
# - ALWAYS write large temporary xAOD/POOL/NTUP files to local worker scratch and clean up.

export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
export LCG_107_SETUP=/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export CCACHE_DISABLE=1

resolve_asetup_faser() {
    local _setup_sh="$1"
    local _p1 _p2 _p3
    _p1="$(dirname "$_setup_sh")/asetup.faser"
    _p2="$(dirname "$(dirname "$_setup_sh")")/asetup.faser"
    _p3="/eos/home-x/xcheng/FASER/calypso/asetup.faser"
    for _cand in "$_p1" "$_p2" "$_p3"; do
        if [[ -f "$_cand" ]]; then
            printf '%s' "$_cand"
            return 0
        fi
    done
    printf ''
}

# Run a command inside a pristine Athena 24.0.41 + EOS Calypso install environment.
# Usage: run_in_calypso_env <setup_sh> <work_cwd> <command...>
run_in_calypso_env() {
    local _env_setup_sh="$1"
    local _env_work_cwd="$2"
    shift 2
    local -a _env_argv=("$@")

    if [[ ! -r "$_env_setup_sh" ]]; then
        echo "[mr523_audit_env] ERROR: Missing or unreadable setup.sh: ${_env_setup_sh}" >&2
        return 3
    fi

    local _env_prefix
    _env_prefix="$(cd -- "$(dirname -- "$_env_setup_sh")" && pwd -P)"
    local _env_asetup_in
    _env_asetup_in="$(resolve_asetup_faser "$_env_setup_sh")"
    local _env_as_dir="${_env_work_cwd}/_asetup_tmp_$$_${RANDOM}"
    mkdir -p "$_env_work_cwd" "$_env_as_dir"

    local _rc=0
    (
        set +eu
        set --
        # shellcheck disable=SC1091
        source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet </dev/null >/dev/null || exit 11
        cd "$_env_as_dir" || exit 12
        if [[ -n "$_env_asetup_in" && -f "$_env_asetup_in" ]]; then
            # shellcheck disable=SC1091,SC2154
            source "${AtlasSetup}/scripts/asetup.sh" --input="$_env_asetup_in" Athena,24.0.41 </dev/null >/dev/null || exit 13
        else
            export ATLAS_POOLCOND_PATH=/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current
            # shellcheck disable=SC1091,SC2154
            source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 </dev/null >/dev/null || exit 13
        fi
        unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP
        unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP
        unset Calypso_DIR WorkDir_DIR
        unset FASER_ACTS_MATERIAL_MAP FASER_ACTS_UNROTATED_MATERIAL_MAP
        # shellcheck disable=SC1090
        source "$_env_setup_sh" </dev/null >/dev/null || exit 14
        set -eu

        local _resolved_reco
        _resolved_reco="$(command -v faser_reco.py || true)"
        if [[ -z "$_resolved_reco" ]]; then
            echo "[mr523_audit_env] ERROR: faser_reco.py not found in PATH after sourcing ${_env_setup_sh}" >&2
            exit 15
        fi
        local _resolved_real
        _resolved_real="$(readlink -f "$_resolved_reco")"
        if [[ "$_resolved_real" != "${_env_prefix}"/* ]]; then
            echo "[mr523_audit_env] ERROR: faser_reco.py resolved to '${_resolved_real}', outside '${_env_prefix}'" >&2
            exit 16
        fi

        cd "$_env_work_cwd"
        "${_env_argv[@]}"
    ) || _rc=$?
    rm -rf "$_env_as_dir"
    return "$_rc"
}

# Run a command inside a pristine LCG_107 environment (uproot, numpy, scipy, matplotlib).
# Usage: run_in_lcg107 <work_cwd> <command...>
run_in_lcg107() {
    local _lcg_cwd="$1"
    shift
    local -a _lcg_argv=("$@")
    (
        set +eu
        set --
        unset ATLAS_LOCAL_ROOT_BASE AtlasVersion Calypso_DIR WorkDir_DIR PYTHONPATH PYTHONHOME
        # shellcheck disable=SC1090
        source "$LCG_107_SETUP" </dev/null >/dev/null || exit 21
        set -eu
        cd "$_lcg_cwd"
        "${_lcg_argv[@]}"
    )
}

# Stage an RDO onto local scratch if free disk permits (preserving exact basename!),
# falling back cleanly to direct EOS or XRootD streaming.
# Usage: stage_rdo_local <src_rdo> <scratch_rdo_dir> <min_free_gb>
stage_rdo_local() {
    local _src="$1"
    local _dst_dir="$2"
    local _min_free_gb="${3:-8}"
    mkdir -p "$_dst_dir"
    local _dst="${_dst_dir}/$(basename "$_src")"

    if [[ -s "$_dst" ]]; then
        printf '%s' "$_dst"
        return 0
    fi

    local _src_bytes _free_kb _need_kb
    _src_bytes="$(stat -c%s "$_src" 2>/dev/null || echo 0)"
    _free_kb="$(df -Pk "$_dst_dir" 2>/dev/null | awk 'NR==2 {print $4}')"
    _need_kb=$(( (_min_free_gb * 1024 * 1024) + (_src_bytes / 1024) ))

    if [[ "$_src_bytes" -gt 0 && -n "$_free_kb" && "$_free_kb" -ge "$_need_kb" ]]; then
        if command -v xrdcp >/dev/null 2>&1; then
            if xrdcp --nopbar --force --streams 4 "root://eospublic.cern.ch/${_src}" "$_dst" >&2 && [[ -s "$_dst" ]]; then
                local _dst_bytes
                _dst_bytes="$(stat -c%s "$_dst" 2>/dev/null || echo 0)"
                if [[ "$_dst_bytes" -eq "$_src_bytes" ]]; then
                    printf '%s' "$_dst"
                    return 0
                fi
            fi
            rm -f "$_dst"
        fi
        if cp -f "$_src" "$_dst" >&2 && [[ -s "$_dst" ]]; then
            local _dst_bytes
            _dst_bytes="$(stat -c%s "$_dst" 2>/dev/null || echo 0)"
            if [[ "$_dst_bytes" -eq "$_src_bytes" ]]; then
                printf '%s' "$_dst"
                return 0
            fi
        fi
        rm -f "$_dst"
    fi

    if [[ -r "$_src" ]]; then
        printf '%s' "$_src"
    else
        printf 'root://eospublic.cern.ch/%s' "$_src"
    fi
}
