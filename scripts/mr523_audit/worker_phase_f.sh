#!/usr/bin/env bash
# HTCondor worker for Phase F / F-v2 validation (1 job = 1 (arm, shard) pair).
# - Runs ALL Athena steps inside a SINGLE pristine Athena 24.0.41 subshell.
# - Runs forward, backward (all MC), 4-station `merge` (`--useIFT --CKFTrackType merge`),
#   and full bidirectional OFF<->ON cross-frame roundtrip on P3 (110038_f00) & P5 real data.
# - Extracts & saves a compact `log_summary.json` (ALL ERROR/WARNING/FATAL/overlap/refit/
#   CKF2 mutually exclusive counts + raw native CLI vs compat-shim status) BEFORE deleting
#   verbose logs in worker scratch.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_phase_f_${TASK_INDEX}_$$"
mkdir -p "${WORK_ROOT}/input" "${WORK_ROOT}/run"
cleanup() {
    local rc=$?
    cd / 2>/dev/null || true
    rm -rf "$WORK_ROOT"
    return "$rc"
}
trap cleanup EXIT

TASK_ENV="${WORK_ROOT}/task_env.sh"
python3 - "$TASKS_JSON" "$TASK_INDEX" "$TASK_ENV" <<'PY'
import json, shlex, sys
t = json.loads(open(sys.argv[1]).read())[int(sys.argv[2])]
lines = []
for key, envk in (
    ("task_id", "TASK_ID"),
    ("arm", "ARM"),
    ("group", "GROUP"),
    ("mode", "MODE"),
    ("dataset_id", "DATASET_ID"),
    ("shard_tag", "SHARD_TAG"),
    ("input_file", "INPUT_FILE"),
    ("skip", "SKIP_EVENTS"),
    ("nevents", "NEVENTS"),
    ("geom", "GEOM"),
    ("cond", "COND"),
    ("setup_sh", "ARM_SETUP"),
    ("out_dir", "OUT_DIR"),
    ("overlay_rot_arg", "OVERLAY_ROT_ARG"),
    ("flag_style", "FLAG_STYLE"),
    ("material_map", "MATERIAL_MAP"),
):
    lines.append(f"{envk}={shlex.quote(str(t.get(key, '')))}")
for key, envk, default in (
    ("is_mc", "IS_MC", True),
    ("use_ift", "USE_IFT", False),
    ("rotated", "ROTATED", False),
    ("b1_compat_ntup", "B1_COMPAT_NTUP", False),
    ("expect_merge_native", "EXPECT_MERGE_NATIVE", False),
    ("mrd_enabled", "MRD_ENABLED", False),
    ("run_bwd", "RUN_BWD", t.get("mode") in ("mc_3st", "mc_4st")),
    ("run_merge", "RUN_MERGE", t.get("mode") == "mc_4st"),
    ("run_roundtrip", "RUN_ROUNDTRIP", False),
    ("expect_poca_roundtrip", "EXPECT_POCA_ROUNDTRIP", False),
    ("expect_pixelps_roundtrip", "EXPECT_PIXELPS_ROUNDTRIP", False),
):
    lines.append(f"{envk}={1 if t.get(key, default) else 0}")
lines.append("RECO_EXTRA=(" + " ".join(shlex.quote(x) for x in t.get("reco_extra", [])) + ")")
lines.append("NTUP_EXTRA=(" + " ".join(shlex.quote(x) for x in t.get("ntup_extra", [])) + ")")
lines.append(f"RECO_EXTRA_JSON={shlex.quote(json.dumps(t.get('reco_extra', [])))}")
lines.append(f"NTUP_EXTRA_JSON={shlex.quote(json.dumps(t.get('ntup_extra', [])))}")
lines.append(f"EXPECTED_GIT_SHA={shlex.quote(str(t.get('expected_git_sha') or ''))}")
abl = t.get("ablation_switches") or {}
lines.append(f"ABLATION_SWITCHES_JSON={shlex.quote(json.dumps(abl))}")
if abl:
    lines.append(f"export MR523_ABLATION_JSON={shlex.quote(json.dumps(abl))}")
    lines.append(f"export MR523_B1_F2={1 if abl.get('F2_FullMatrixInflation') else 0}")
    lines.append(f"export MR523_B1_F3={1 if abl.get('F3_SwapSeedCovLoc01') else 0}")
    lines.append(f"export MR523_B1_F4={int(abl.get('F4_RefitTransportMode', 0))}")
    lines.append(f"export MR523_B1_F5={1 if abl.get('F5_IFTStationZeroId', True) else 0}")
    lines.append(f"export MR523_B1_F6={1 if abl.get('F6_PreUpdateOutlierChi2') else 0}")
mrd_sw = t.get("mrd_switches") or {}
lines.append(f"MRD_SWITCHES_JSON={shlex.quote(json.dumps(mrd_sw))}")
if mrd_sw:
    lines.append(f"export MR523_MRD_SWITCHES_JSON={shlex.quote(json.dumps(mrd_sw))}")
if t.get("mrd_enabled"):
    lines.append("export MR523_MRD_ENABLED=1")
if t.get("material_map"):
    lines.append(f"export MR523_MATERIAL_MAP={shlex.quote(str(t['material_map']))}")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

mkdir -p "$OUT_DIR"

# Skip cleanly ONLY if already completed with matching full provenance (summary.json + shard.npz + log_summary.json)
if [[ -s "${OUT_DIR}/summary.json" && -s "${OUT_DIR}/shard.npz" && -s "${OUT_DIR}/log_summary.json" ]]; then
    if python3 - "$SCRIPT_DIR" "${OUT_DIR}/summary.json" "${OUT_DIR}/log_summary.json" "$TASKS_JSON" "$TASK_INDEX" <<'PYCHK'
import json, pathlib, sys
script_dir, sj_p, lsj_p, tasks_p, idx_s = sys.argv[1:]
sys.path.insert(0, script_dir)
from prepare_phase_f import _read_build_manifest_sha, _sha_matches, _shard_provenance_matches
t = json.loads(pathlib.Path(tasks_p).read_text())[int(idx_s)]
s = json.loads(pathlib.Path(sj_p).read_text())
ls = json.loads(pathlib.Path(lsj_p).read_text())
if ls.get("any_log_missing") or ls.get("any_log_empty") or ls.get("any_terminal_failed"):
    sys.exit(1)
setup_sh = t.get("setup_sh", "")
bm_p = pathlib.Path(setup_sh).parent / "build_manifest.json" if setup_sh else None
live_sha = _read_build_manifest_sha(setup_sh) if setup_sh else None
task_exp_sha = t.get("expected_git_sha")
if bm_p is not None and bm_p.is_file():
    if not live_sha:
        sys.exit(1)
    if task_exp_sha and not _sha_matches(live_sha, task_exp_sha):
        sys.exit(1)
exp_sha = live_sha or task_exp_sha
exp_prov = {
    "git_sha": exp_sha,
    "arm": t["arm"],
    "shard_tag": t["shard_tag"],
    "input_file": t["input_file"],
    "skip": t["skip"],
    "nevents": t["nevents"],
    "mode": t["mode"],
    "rotated": bool(t.get("rotated", False)),
    "mrd_enabled": bool(t.get("mrd_enabled", False)),
    "mrd_switches": dict(t.get("mrd_switches", {})),
    "ablation_switches": dict(t.get("ablation_switches", {})),
    "material_map": str(t.get("material_map") or ""),
    "b1_compat_ntup": bool(t.get("b1_compat_ntup", False)),
}
ok, _ = _shard_provenance_matches(s, exp_prov, allow_unverified_baseline=(exp_sha is None))
sys.exit(0 if ok else 1)
PYCHK
    then
        echo "[worker_phase_f] ${TASK_ID} already complete with verified provenance; skipping."
        exit 0
    fi
fi

# Verify live installed build_manifest.json git_sha matches EXPECTED_GIT_SHA before running Athena (fail-closed!)
python3 - "$SCRIPT_DIR" "$ARM_SETUP" "$EXPECTED_GIT_SHA" <<'PYMAN'
import json, pathlib, sys
script_dir, setup_sh, exp_sha = sys.argv[1:]
sys.path.insert(0, script_dir)
from phase_f_config import sha_matches
exp_sha = exp_sha.strip()
if not setup_sh:
    sys.exit(0)
bm_p = pathlib.Path(setup_sh).parent / "build_manifest.json"
if not bm_p.is_file():
    # Legacy no-manifest build; extract_shard.py records installed_manifest_git_sha=None
    sys.exit(0)
try:
    bm = json.loads(bm_p.read_text())
except Exception as exc:
    print(f"[worker_phase_f] ERROR: Invalid build_manifest.json at {bm_p}: {exc}", file=sys.stderr)
    sys.exit(6)
live_sha = str(bm.get("git_sha") or "").strip() if isinstance(bm, dict) else ""
if not live_sha or not sha_matches(live_sha, live_sha):
    print(f"[worker_phase_f] ERROR: Missing or invalid git_sha in {bm_p}: {live_sha!r}", file=sys.stderr)
    sys.exit(6)
if exp_sha and not sha_matches(live_sha, exp_sha):
    print(
        f"[worker_phase_f] ERROR: Live build_manifest.json git_sha={live_sha} "
        f"does not match EXPECTED_GIT_SHA={exp_sha} ({bm_p})",
        file=sys.stderr,
    )
    sys.exit(6)
PYMAN

echo "[$(date -u +%FT%TZ)] [worker_phase_f] Start ${TASK_ID} arm=${ARM} mode=${MODE} ds=${DATASET_ID} skip=${SKIP_EVENTS} n=${NEVENTS} host=$(hostname -f)"

INPUT_LOCAL="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/input" 8)"
RUN_DIR="${WORK_ROOT}/run"

# Write an inner script executed ONCE inside run_in_calypso_env (single asetup!)
INNER_SH="${WORK_ROOT}/athena_steps.sh"
cat > "$INNER_SH" <<'INNER'
#!/usr/bin/env bash
set -euo pipefail
# shellcheck disable=SC1090
source "$1"
SCRIPT_DIR="$2"
INPUT_LOCAL="$3"
RUN_DIR="$4"
OUT_DIR="$5"

B1_RAW_RC=0
RAW_RECO_COND_BUG_RC=0
RAW_NTUP_OVERFLOW_BUG_RC=0
RAW_RECO_RC=0
RAW_RECO_ERROR_SIG=""
USED_RECO_COMPAT_SHIM=0
RAW_NTUP_FWD_RC=0
RAW_NTUP_FWD_ERROR_SIG=""
USED_NTUP_FWD_COMPAT_SHIM=0
RAW_NTUP_BWD_RC=0
RAW_NTUP_BWD_ERROR_SIG=""
USED_NTUP_BWD_COMPAT_SHIM=0
RAW_NTUP_MERGE_RC=0
RAW_NTUP_MERGE_ERROR_SIG=""
USED_NTUP_MERGE_COMPAT_SHIM=0
RAW_NTUP_RT_RC=0
RAW_NTUP_RT_ERROR_SIG=""
ROUNDTRIP_DIRECTION=""
NTUP_READOUT_MODE="native"
NTUP_READOUT_ACTS_ROTATION="${ROTATED}"
if [[ "$MODE" == "overlay" ]]; then
    NTUP_READOUT_MODE="overlay"
elif [[ "$B1_COMPAT_NTUP" == "1" ]]; then
    NTUP_READOUT_MODE="inject_b1_rot"
    NTUP_READOUT_ACTS_ROTATION=1
fi

extract_err_sig() {
    local logfile="$1"
    if [[ ! -f "$logfile" ]]; then
        printf ''
        return 0
    fi
    grep -E "(AttributeError:|RuntimeError:|ImportError:|ValueError:|TypeError:|FATAL|Segmentation violation)" "$logfile" 2>/dev/null \
        | head -n 1 \
        | LC_ALL=C tr '\t\r\n"' '    ' \
        | LC_ALL=C tr -cd '\040-\176' \
        | cut -c1-180 || true
}

write_rcs() {
    local _trap_rc=$?
    _RC_B1_RAW_RC="${B1_RAW_RC}" \
    _RC_RAW_RECO_COND_BUG_RC="${RAW_RECO_COND_BUG_RC}" \
    _RC_RAW_NTUP_OVERFLOW_BUG_RC="${RAW_NTUP_OVERFLOW_BUG_RC}" \
    _RC_RAW_RECO_RC="${RAW_RECO_RC}" \
    _RC_RAW_RECO_ERROR_SIG="${RAW_RECO_ERROR_SIG}" \
    _RC_USED_RECO_COMPAT_SHIM="${USED_RECO_COMPAT_SHIM}" \
    _RC_RAW_NTUP_FWD_RC="${RAW_NTUP_FWD_RC}" \
    _RC_RAW_NTUP_FWD_ERROR_SIG="${RAW_NTUP_FWD_ERROR_SIG}" \
    _RC_USED_NTUP_FWD_COMPAT_SHIM="${USED_NTUP_FWD_COMPAT_SHIM}" \
    _RC_RAW_NTUP_BWD_RC="${RAW_NTUP_BWD_RC}" \
    _RC_RAW_NTUP_BWD_ERROR_SIG="${RAW_NTUP_BWD_ERROR_SIG}" \
    _RC_USED_NTUP_BWD_COMPAT_SHIM="${USED_NTUP_BWD_COMPAT_SHIM}" \
    _RC_RAW_NTUP_MERGE_RC="${RAW_NTUP_MERGE_RC}" \
    _RC_RAW_NTUP_MERGE_ERROR_SIG="${RAW_NTUP_MERGE_ERROR_SIG}" \
    _RC_USED_NTUP_MERGE_COMPAT_SHIM="${USED_NTUP_MERGE_COMPAT_SHIM}" \
    _RC_RAW_NTUP_RT_RC="${RAW_NTUP_RT_RC}" \
    _RC_RAW_NTUP_RT_ERROR_SIG="${RAW_NTUP_RT_ERROR_SIG}" \
    _RC_ROUNDTRIP_DIRECTION="${ROUNDTRIP_DIRECTION}" \
    _RC_NTUP_READOUT_MODE="${NTUP_READOUT_MODE}" \
    _RC_NTUP_READOUT_ACTS_ROTATION="${NTUP_READOUT_ACTS_ROTATION}" \
    python3 - "${RUN_DIR}/compat_rcs.json" <<'PYRC' || true
import json, os, pathlib, sys
e = os.environ
payload = {
    "B1_RAW_RC": int(e.get("_RC_B1_RAW_RC", "0") or 0),
    "RAW_RECO_COND_BUG_RC": int(e.get("_RC_RAW_RECO_COND_BUG_RC", "0") or 0),
    "RAW_NTUP_OVERFLOW_BUG_RC": int(e.get("_RC_RAW_NTUP_OVERFLOW_BUG_RC", "0") or 0),
    "RAW_RECO_RC": int(e.get("_RC_RAW_RECO_RC", "0") or 0),
    "RAW_RECO_ERROR_SIG": e.get("_RC_RAW_RECO_ERROR_SIG", ""),
    "USED_RECO_COMPAT_SHIM": int(e.get("_RC_USED_RECO_COMPAT_SHIM", "0") or 0),
    "RAW_NTUP_FWD_RC": int(e.get("_RC_RAW_NTUP_FWD_RC", "0") or 0),
    "RAW_NTUP_FWD_ERROR_SIG": e.get("_RC_RAW_NTUP_FWD_ERROR_SIG", ""),
    "USED_NTUP_FWD_COMPAT_SHIM": int(e.get("_RC_USED_NTUP_FWD_COMPAT_SHIM", "0") or 0),
    "RAW_NTUP_BWD_RC": int(e.get("_RC_RAW_NTUP_BWD_RC", "0") or 0),
    "RAW_NTUP_BWD_ERROR_SIG": e.get("_RC_RAW_NTUP_BWD_ERROR_SIG", ""),
    "USED_NTUP_BWD_COMPAT_SHIM": int(e.get("_RC_USED_NTUP_BWD_COMPAT_SHIM", "0") or 0),
    "RAW_NTUP_MERGE_RC": int(e.get("_RC_RAW_NTUP_MERGE_RC", "0") or 0),
    "RAW_NTUP_MERGE_ERROR_SIG": e.get("_RC_RAW_NTUP_MERGE_ERROR_SIG", ""),
    "USED_NTUP_MERGE_COMPAT_SHIM": int(e.get("_RC_USED_NTUP_MERGE_COMPAT_SHIM", "0") or 0),
    "RAW_NTUP_RT_RC": int(e.get("_RC_RAW_NTUP_RT_RC", "0") or 0),
    "RAW_NTUP_RT_ERROR_SIG": e.get("_RC_RAW_NTUP_RT_ERROR_SIG", ""),
    "ROUNDTRIP_DIRECTION": e.get("_RC_ROUNDTRIP_DIRECTION", ""),
    "NTUP_READOUT_MODE": e.get("_RC_NTUP_READOUT_MODE", "native"),
    "NTUP_READOUT_ACTS_ROTATION": int(e.get("_RC_NTUP_READOUT_ACTS_ROTATION", "0") or 0),
}
p = pathlib.Path(sys.argv[1])
p.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
PYRC
    return "$_trap_rc"
}
trap write_rcs EXIT

if [[ "$MODE" == "overlay" ]]; then
    MC_ARGS=()
    [[ "$IS_MC" == "1" ]] && MC_ARGS=(--isMC)
    ABL_ARGS=()
    [[ -n "${ABLATION_SWITCHES_JSON}" && "${ABLATION_SWITCHES_JSON}" != "{}" ]] && ABL_ARGS=(--ablation-json "${ABLATION_SWITCHES_JSON}")
    MRD_ARGS=()
    [[ -n "${MRD_SWITCHES_JSON}" && "${MRD_SWITCHES_JSON}" != "{}" ]] && MRD_ARGS=(--mrd-switches-json "${MRD_SWITCHES_JSON}")
    set +e
    /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
        python3 "${SCRIPT_DIR}/overlay_phase_f.py" \
        "$INPUT_LOCAL" \
        --outfile "${RUN_DIR}/overlay_nt.root" \
        --geom "$GEOM" \
        --cond "$COND" \
        --nevents "$NEVENTS" \
        --rot-mode "$OVERLAY_ROT_ARG" \
        "${MC_ARGS[@]}" \
        "${ABL_ARGS[@]}" \
        "${MRD_ARGS[@]}" \
        > "${RUN_DIR}/reco.log" 2>&1
    RC=$?
    set -e
    RAW_RECO_RC=$RC
    if [[ $RC -ne 0 || ! -s "${RUN_DIR}/overlay_nt.root" ]]; then
        RAW_RECO_ERROR_SIG="$(extract_err_sig "${RUN_DIR}/reco.log")"
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        tail -n 50 "${RUN_DIR}/reco.log" >&2 || true
        exit $(( RC != 0 ? RC : 21 ))
    fi
else
    RECO_ARGS=("$INPUT_LOCAL" --geom "$GEOM" --cond "$COND" --skip "$SKIP_EVENTS" --nevents "$NEVENTS")
    [[ "$MODE" == "mc_3st" || "$MODE" == "mc_4st" ]] && RECO_ARGS+=(--isMC)
    [[ "$MODE" == "mc_3st" || ( "$MODE" == "real_data" && "$USE_IFT" == "0" ) ]] && RECO_ARGS+=(--noIFT)
    RECO_ARGS+=("${RECO_EXTRA[@]}")

    # Use explicit in-memory wrapper ONLY when MR D (B8/B8_tan/B8_tancov/B8_smooth),
    # Part 1 ablation JSON (F2..F6), or an explicit aligned material map is requested;
    # run completely unmodified native faser_reco.py for B0..B7 & B8_def!
    RECO_WRAP_ARGS=()
    [[ "$MRD_ENABLED" == "1" ]] && RECO_WRAP_ARGS+=(--mrd-enabled)
    [[ -n "${MRD_SWITCHES_JSON}" && "${MRD_SWITCHES_JSON}" != "{}" ]] && RECO_WRAP_ARGS+=(--mrd-switches-json "${MRD_SWITCHES_JSON}")
    [[ -n "${ABLATION_SWITCHES_JSON}" && "${ABLATION_SWITCHES_JSON}" != "{}" ]] && RECO_WRAP_ARGS+=(--ablation-json "${ABLATION_SWITCHES_JSON}")
    [[ -n "${MATERIAL_MAP}" ]] && RECO_WRAP_ARGS+=(--material-map "${MATERIAL_MAP}")

    set +e
    if [[ "${#RECO_WRAP_ARGS[@]}" -gt 0 ]]; then
        /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
            python3 "${SCRIPT_DIR}/run_phase_f_reco.py" "${RECO_WRAP_ARGS[@]}" -- "${RECO_ARGS[@]}" \
            > "${RUN_DIR}/reco.log" 2>&1
    else
        /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
            faser_reco.py "${RECO_ARGS[@]}" \
            > "${RUN_DIR}/reco.log" 2>&1
    fi
    RECO_RC=$?
    set -e
    RAW_RECO_RC=$RECO_RC
    if [[ $RECO_RC -ne 0 ]]; then
        RAW_RECO_ERROR_SIG="$(extract_err_sig "${RUN_DIR}/reco.log")"
    fi
    if [[ $RECO_RC -ne 0 ]] && grep -q "object has no attribute 'config'" "${RUN_DIR}/reco.log" 2>/dev/null; then
        RAW_RECO_COND_BUG_RC=$RECO_RC
        USED_RECO_COMPAT_SHIM=1
        mv -f "${RUN_DIR}/reco.log" "${RUN_DIR}/reco.raw_cond_bug.log"
        set +e
        /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
            python3 "${SCRIPT_DIR}/run_upstream_reco_compat.py" "${RECO_ARGS[@]}" \
            > "${RUN_DIR}/reco.log" 2>&1
        RECO_RC=$?
        set -e
    fi
    if [[ $RECO_RC -ne 0 ]]; then
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        tail -n 50 "${RUN_DIR}/reco.log" >&2 || true
        exit "$RECO_RC"
    fi

    shopt -s nullglob
    XAODS=("${RUN_DIR}"/*-xAOD.root)
    shopt -u nullglob
    if [[ "${#XAODS[@]}" -ne 1 || ! -s "${XAODS[0]}" ]]; then
        echo "[worker_phase_f] ERROR: Expected 1 *-xAOD.root, got ${#XAODS[@]}" >&2
        cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
        exit 18
    fi
    XAOD_FILE="${XAODS[0]}"

    # run_ntuple <dir_tag> <out_root> <log_file> <allow_legacy_fail> [extra_args...]
    run_ntuple() {
        local dir_tag="$1"
        local out_root="$2"
        local log_file="$3"
        local allow_legacy_fail="$4"
        shift 4
        local extra=("$@")
        rm -f "${RUN_DIR}"/PoolFileCatalog.xml*

        local base_args=("$XAOD_FILE" --geom "$GEOM" --cond "$COND" --CKFTrackType "$dir_tag" --outfile "$out_root")
        [[ "$MODE" == "mc_3st" || "$MODE" == "mc_4st" ]] && base_args+=(--isMC)
        [[ "$MODE" == "mc_4st" || ( "$MODE" == "real_data" && "$USE_IFT" == "1" ) ]] && base_args+=(--useIFT)
        base_args+=("${extra[@]}")

        # For b1_compat_ntup (B1 / B1_ift): ALWAYS run a quick native CLI probe to a throwaway
        # file (recording native CLI diagnostic status without using its unrotated output!),
        # and then UNCONDITIONALLY run run_upstream_ntuple_compat.py --inject-b1-rot so
        # TrackingGeometry.ActsGeometryRotation=True is ALWAYS active for analysis PHYS files!
        if [[ "$B1_COMPAT_NTUP" == "1" ]]; then
            local probe_root="${out_root}.native_probe.root"
            local probe_args=("$XAOD_FILE" --geom "$GEOM" --cond "$COND" --CKFTrackType "$dir_tag" --outfile "$probe_root" --nevents 1)
            [[ "$MODE" == "mc_3st" || "$MODE" == "mc_4st" ]] && probe_args+=(--isMC)
            [[ "$MODE" == "mc_4st" || ( "$MODE" == "real_data" && "$USE_IFT" == "1" ) ]] && probe_args+=(--useIFT)
            probe_args+=("${extra[@]}")

            set +e
            faser_ntuple_maker.py "${probe_args[@]}" > "${log_file}.raw" 2>&1
            local rc=$?
            set -e
            rm -f "$probe_root" "${RUN_DIR}"/PoolFileCatalog.xml*

            local raw_sig=""
            if [[ $rc -ne 0 ]]; then
                raw_sig="$(extract_err_sig "${log_file}.raw")"
            fi
            case "$log_file" in
                *ntup_fwd.log)   RAW_NTUP_FWD_RC=$rc;   RAW_NTUP_FWD_ERROR_SIG="$raw_sig";   USED_NTUP_FWD_COMPAT_SHIM=1 ;;
                *ntup_bwd.log)   RAW_NTUP_BWD_RC=$rc;   RAW_NTUP_BWD_ERROR_SIG="$raw_sig";   USED_NTUP_BWD_COMPAT_SHIM=1 ;;
                *ntup_merge.log) RAW_NTUP_MERGE_RC=$rc; RAW_NTUP_MERGE_ERROR_SIG="$raw_sig"; USED_NTUP_MERGE_COMPAT_SHIM=1 ;;
                *ntup_rt_*.log)  RAW_NTUP_RT_RC=$rc;    RAW_NTUP_RT_ERROR_SIG="$raw_sig" ;;
            esac
            B1_RAW_RC=$rc
            local _ntup_bin
            _ntup_bin="$(command -v faser_ntuple_maker.py || true)"
            if grep -q "has no attribute 'DoOverflowFilter'" "${log_file}.raw" 2>/dev/null; then
                RAW_NTUP_OVERFLOW_BUG_RC=$rc
            elif [[ "$MODE" == "real_data" && -n "$_ntup_bin" ]] && grep -qE "DoOverflowFilter[[:space:]]*=" "$_ntup_bin" 2>/dev/null; then
                RAW_NTUP_OVERFLOW_BUG_RC=$rc
            fi

            NTUP_READOUT_MODE="inject_b1_rot"
            NTUP_READOUT_ACTS_ROTATION=1
            set +e
            python3 "${SCRIPT_DIR}/run_upstream_ntuple_compat.py" --inject-b1-rot "${base_args[@]}" > "$log_file" 2>&1
            local crc=$?
            set -e
            if [[ $crc -eq 0 && -s "$out_root" ]]; then
                return 0
            fi
            if [[ "$allow_legacy_fail" == "1" ]]; then
                return 0
            fi
            cp -f "$log_file" "${OUT_DIR}/failed_ntup_${dir_tag}.log" 2>/dev/null || true
            tail -n 50 "$log_file" >&2 || true
            exit $(( crc != 0 ? crc : 22 ))
        fi

        # Standard arms (non-B1_COMPAT_NTUP): run unmodified native faser_ntuple_maker.py first
        set +e
        faser_ntuple_maker.py "${base_args[@]}" > "${log_file}.raw" 2>&1
        local rc=$?
        set -e

        local raw_sig=""
        if [[ $rc -ne 0 ]]; then
            raw_sig="$(extract_err_sig "${log_file}.raw")"
        fi

        case "$log_file" in
            *ntup_fwd.log)   RAW_NTUP_FWD_RC=$rc;   RAW_NTUP_FWD_ERROR_SIG="$raw_sig" ;;
            *ntup_bwd.log)   RAW_NTUP_BWD_RC=$rc;   RAW_NTUP_BWD_ERROR_SIG="$raw_sig" ;;
            *ntup_merge.log) RAW_NTUP_MERGE_RC=$rc; RAW_NTUP_MERGE_ERROR_SIG="$raw_sig" ;;
            *ntup_rt_*.log)  RAW_NTUP_RT_RC=$rc;    RAW_NTUP_RT_ERROR_SIG="$raw_sig" ;;
        esac

        if [[ $rc -eq 0 && -s "$out_root" ]]; then
            mv -f "${log_file}.raw" "$log_file"
            return 0
        fi

        local need_compat=0
        local compat_flags=()
        if grep -q "has no attribute 'DoOverflowFilter'" "${log_file}.raw" 2>/dev/null; then
            RAW_NTUP_OVERFLOW_BUG_RC=$rc
            need_compat=1
        fi

        if [[ $need_compat -eq 1 ]]; then
            NTUP_READOUT_MODE="compat_shim"
            case "$log_file" in
                *ntup_fwd.log)   USED_NTUP_FWD_COMPAT_SHIM=1 ;;
                *ntup_bwd.log)   USED_NTUP_BWD_COMPAT_SHIM=1 ;;
                *ntup_merge.log) USED_NTUP_MERGE_COMPAT_SHIM=1 ;;
            esac
            rm -f "${RUN_DIR}"/PoolFileCatalog.xml*
            set +e
            python3 "${SCRIPT_DIR}/run_upstream_ntuple_compat.py" "${compat_flags[@]}" "${base_args[@]}" > "$log_file" 2>&1
            local crc=$?
            set -e
            if [[ $crc -eq 0 && -s "$out_root" ]]; then
                return 0
            fi
            if [[ "$allow_legacy_fail" == "1" ]]; then
                return 0
            fi
            cp -f "$log_file" "${OUT_DIR}/failed_ntup_${dir_tag}.log" 2>/dev/null || true
            tail -n 50 "$log_file" >&2 || true
            exit $(( crc != 0 ? crc : 22 ))
        else
            mv -f "${log_file}.raw" "$log_file"
            if [[ "$allow_legacy_fail" == "1" ]]; then
                return 0
            fi
            cp -f "$log_file" "${OUT_DIR}/failed_ntup_${dir_tag}.log" 2>/dev/null || true
            tail -n 50 "$log_file" >&2 || true
            exit $(( rc != 0 ? rc : 22 ))
        fi
    }

    # 1. Forward tracks (all non-overlay shards)
    run_ntuple forward "${RUN_DIR}/phys_fwd.root" "${RUN_DIR}/ntup_fwd.log" 0 "${NTUP_EXTRA[@]}"

    # 2. Backward tracks (ALL MC shards: mc_3st + mc_4st, P1/P2/P3/P5)
    if [[ "$RUN_BWD" == "1" ]]; then
        run_ntuple backward "${RUN_DIR}/phys_bwd.root" "${RUN_DIR}/ntup_bwd.log" 0 "${NTUP_EXTRA[@]}"
    fi

    # 3. 4-station merged tracks (`--useIFT --CKFTrackType merge` on all 4-st shards!)
    # Fixed arms (EXPECT_MERGE_NATIVE=1) fail closed; legacy arms (B0/B1/B2/B3) record raw RC without losing fwd/bwd.
    if [[ "$RUN_MERGE" == "1" ]]; then
        local_allow_merge_fail=1
        [[ "$EXPECT_MERGE_NATIVE" == "1" ]] && local_allow_merge_fail=0
        run_ntuple merge "${RUN_DIR}/phys_merge.root" "${RUN_DIR}/ntup_merge.log" "$local_allow_merge_fail" "${NTUP_EXTRA[@]}"
    fi

    # 4. Full bidirectional cross-frame roundtrip on P3 (110038_f00 valid POCA) & P5 real data
    #    - Rotated xAOD (B5/B7/B8): read primary with --rotateACTS, opposite WITHOUT --rotateACTS
    #    - Unrotated xAOD (B4/B6):  read primary WITHOUT --rotateACTS, opposite WITH --rotateACTS
    if [[ "$RUN_ROUNDTRIP" == "1" && "$FLAG_STYLE" == "rotateACTS" && "$B1_COMPAT_NTUP" == "0" ]]; then
        if [[ "$ROTATED" == "1" ]]; then
            ROUNDTRIP_DIRECTION="reco_on__ntup_on_vs_off"
            run_ntuple forward "${RUN_DIR}/phys_rt_opp.root" "${RUN_DIR}/ntup_rt_opp.log" 0
        else
            ROUNDTRIP_DIRECTION="reco_off__ntup_off_vs_on"
            run_ntuple forward "${RUN_DIR}/phys_rt_opp.root" "${RUN_DIR}/ntup_rt_opp.log" 0 --rotateACTS
        fi
    fi

    rm -f "$XAOD_FILE" "${RUN_DIR}"/PoolFileCatalog.xml*
fi
INNER
chmod +x "$INNER_SH"

run_in_calypso_env "$ARM_SETUP" "$RUN_DIR" bash "$INNER_SH" "$TASK_ENV" "$SCRIPT_DIR" "$INPUT_LOCAL" "$RUN_DIR" "$OUT_DIR"

# Export safe integer RCs & roundtrip direction from compat_rcs.json and build log_summary.json
RCS_EXPORTS="${WORK_ROOT}/rcs_exports.sh"
python3 - "$SCRIPT_DIR" "$RUN_DIR" "${OUT_DIR}/log_summary.json" "${RUN_DIR}/compat_rcs.json" "$RCS_EXPORTS" <<'PY'
import datetime, json, pathlib, shlex, sys
script_dir = pathlib.Path(sys.argv[1])
run_dir = pathlib.Path(sys.argv[2])
out_path = pathlib.Path(sys.argv[3])
rcs_path = pathlib.Path(sys.argv[4])
exports_path = pathlib.Path(sys.argv[5])
sys.path.insert(0, str(script_dir))
from phase_f_config import atomic_write_json, parse_reco_log

rcs = json.loads(rcs_path.read_text()) if rcs_path.is_file() else {}
exports_path.write_text(
    f"B1_RAW_RC={int(rcs.get('B1_RAW_RC', 0))}\n"
    f"RAW_RECO_COND_BUG_RC={int(rcs.get('RAW_RECO_COND_BUG_RC', 0))}\n"
    f"RAW_NTUP_OVERFLOW_BUG_RC={int(rcs.get('RAW_NTUP_OVERFLOW_BUG_RC', 0))}\n"
    f"ROUNDTRIP_DIRECTION={shlex.quote(str(rcs.get('ROUNDTRIP_DIRECTION', '')))}\n"
    f"NTUP_READOUT_MODE={shlex.quote(str(rcs.get('NTUP_READOUT_MODE', 'native')))}\n"
    f"NTUP_READOUT_ACTS_ROTATION={int(rcs.get('NTUP_READOUT_ACTS_ROTATION', 0) or 0)}\n"
)

logs: dict[str, object] = {"reco": parse_reco_log(run_dir / "reco.log")}
for name, fname in (
    ("ntup_fwd", "ntup_fwd.log"),
    ("ntup_bwd", "ntup_bwd.log"),
    ("ntup_merge", "ntup_merge.log"),
    ("ntup_rt_opp", "ntup_rt_opp.log"),
):
    lp = run_dir / fname
    if lp.is_file():
        logs[name] = parse_reco_log(lp)

# Aggregate totals across reco + all executed ntuple logs
tot_err = 0
tot_fat = 0
tot_warn = 0
tot_pyexc = 0
any_missing = False
any_empty = False
any_terminal_failed = False
for lg in logs.values():
    if lg.get("log_missing"):
        any_missing = True
    elif lg.get("log_empty"):
        any_empty = True
        any_terminal_failed = True
    else:
        if lg.get("terminal_ok") is False:
            any_terminal_failed = True
        tot_err += int(lg.get("n_errors") or 0)
        tot_fat += int(lg.get("n_fatals") or 0)
        tot_warn += int(lg.get("n_warnings") or 0)
        tot_pyexc += int(lg.get("n_python_exc") or 0)

any_unreadable = any_missing or any_empty
payload = {
    "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "any_log_missing": any_missing,
    "any_log_empty": any_empty,
    "any_terminal_failed": any_terminal_failed,
    "totals": {
        "n_errors": None if any_unreadable else tot_err,
        "n_fatals": None if any_unreadable else tot_fat,
        "n_warnings": None if any_unreadable else tot_warn,
        "n_python_exc": None if any_unreadable else tot_pyexc,
    },
    "cli_status": {
        "raw_reco_rc": int(rcs.get("RAW_RECO_RC", 0) or 0),
        "raw_reco_error_sig": str(rcs.get("RAW_RECO_ERROR_SIG", "")),
        "used_reco_compat_shim": bool(int(rcs.get("USED_RECO_COMPAT_SHIM", 0) or 0)),
        "raw_ntup_fwd_rc": int(rcs.get("RAW_NTUP_FWD_RC", 0) or 0),
        "raw_ntup_fwd_error_sig": str(rcs.get("RAW_NTUP_FWD_ERROR_SIG", "")),
        "used_ntup_fwd_compat_shim": bool(int(rcs.get("USED_NTUP_FWD_COMPAT_SHIM", 0) or 0)),
        "raw_ntup_bwd_rc": int(rcs.get("RAW_NTUP_BWD_RC", 0) or 0),
        "raw_ntup_bwd_error_sig": str(rcs.get("RAW_NTUP_BWD_ERROR_SIG", "")),
        "used_ntup_bwd_compat_shim": bool(int(rcs.get("USED_NTUP_BWD_COMPAT_SHIM", 0) or 0)),
        "raw_ntup_merge_rc": int(rcs.get("RAW_NTUP_MERGE_RC", 0) or 0),
        "raw_ntup_merge_error_sig": str(rcs.get("RAW_NTUP_MERGE_ERROR_SIG", "")),
        "used_ntup_merge_compat_shim": bool(int(rcs.get("USED_NTUP_MERGE_COMPAT_SHIM", 0) or 0)),
        "raw_ntup_rt_rc": int(rcs.get("RAW_NTUP_RT_RC", 0) or 0),
        "raw_ntup_rt_error_sig": str(rcs.get("RAW_NTUP_RT_ERROR_SIG", "")),
        "b1_raw_ntup_rc": int(rcs.get("B1_RAW_RC", 0) or 0),
        "raw_reco_cond_bug_rc": int(rcs.get("RAW_RECO_COND_BUG_RC", 0) or 0),
        "raw_ntup_overflow_bug_rc": int(rcs.get("RAW_NTUP_OVERFLOW_BUG_RC", 0) or 0),
        "ntup_readout_mode": str(rcs.get("NTUP_READOUT_MODE", "native")),
        "ntup_readout_acts_rotation": bool(int(rcs.get("NTUP_READOUT_ACTS_ROTATION", 0) or 0)),
        "native_ntup_cli_status": {
            "fwd_rc": int(rcs.get("RAW_NTUP_FWD_RC", 0) or 0),
            "fwd_error_sig": str(rcs.get("RAW_NTUP_FWD_ERROR_SIG", "")),
            "bwd_rc": int(rcs.get("RAW_NTUP_BWD_RC", 0) or 0),
            "bwd_error_sig": str(rcs.get("RAW_NTUP_BWD_ERROR_SIG", "")),
            "merge_rc": int(rcs.get("RAW_NTUP_MERGE_RC", 0) or 0),
            "merge_error_sig": str(rcs.get("RAW_NTUP_MERGE_ERROR_SIG", "")),
            "rt_rc": int(rcs.get("RAW_NTUP_RT_RC", 0) or 0),
            "rt_error_sig": str(rcs.get("RAW_NTUP_RT_ERROR_SIG", "")),
        },
    },
    "logs": logs,
}
atomic_write_json(out_path, payload)
PY
# shellcheck disable=SC1090
source "$RCS_EXPORTS"

if [[ "$MODE" == "overlay" ]]; then
    PHYS_FWD="${RUN_DIR}/overlay_nt.root"
    EXTRA_EXTRACT_ARGS=()
else
    PHYS_FWD="${RUN_DIR}/phys_fwd.root"
    EXTRA_EXTRACT_ARGS=()
    [[ -s "${RUN_DIR}/phys_bwd.root" ]] && EXTRA_EXTRACT_ARGS+=(--phys-bwd "${RUN_DIR}/phys_bwd.root")
    [[ -s "${RUN_DIR}/phys_merge.root" ]] && EXTRA_EXTRACT_ARGS+=(--phys-merge "${RUN_DIR}/phys_merge.root")
    if [[ -s "${RUN_DIR}/phys_rt_opp.root" ]]; then
        EXTRA_EXTRACT_ARGS+=(--phys-roundtrip-opp "${RUN_DIR}/phys_rt_opp.root")
        [[ -n "${ROUNDTRIP_DIRECTION}" ]] && EXTRA_EXTRACT_ARGS+=(--roundtrip-direction "${ROUNDTRIP_DIRECTION}")
        [[ "${EXPECT_POCA_ROUNDTRIP}" == "1" ]] && EXTRA_EXTRACT_ARGS+=(--expect-poca-roundtrip)
        [[ "${EXPECT_PIXELPS_ROUNDTRIP}" == "1" ]] && EXTRA_EXTRACT_ARGS+=(--expect-pixelps-roundtrip)
    fi
fi

PROV_EXTRACT_ARGS=(
    --setup-sh "$ARM_SETUP"
    --mrd-switches-json "${MRD_SWITCHES_JSON}"
    --ablation-switches-json "${ABLATION_SWITCHES_JSON}"
    --reco-extra-json "${RECO_EXTRA_JSON}"
    --ntup-extra-json "${NTUP_EXTRA_JSON}"
    --ntup-readout-mode "${NTUP_READOUT_MODE}"
    --ntup-readout-acts-rotation "$([[ "${NTUP_READOUT_ACTS_ROTATION}" == "1" ]] && echo true || echo false)"
)
[[ -n "${EXPECTED_GIT_SHA}" ]] && PROV_EXTRACT_ARGS+=(--git-sha "${EXPECTED_GIT_SHA}")
[[ -n "${MATERIAL_MAP}" ]] && PROV_EXTRACT_ARGS+=(--material-map "${MATERIAL_MAP}")
[[ "${ROTATED}" == "1" ]] && PROV_EXTRACT_ARGS+=(--rotated)
[[ "${MRD_ENABLED}" == "1" ]] && PROV_EXTRACT_ARGS+=(--mrd-enabled)

run_in_lcg107 "$RUN_DIR" \
    python3 "${SCRIPT_DIR}/extract_shard.py" \
    --mode "$MODE" \
    --arm "$ARM" \
    --dataset-id "$DATASET_ID" \
    --shard-tag "$SHARD_TAG" \
    --input-file "$INPUT_FILE" \
    --skip "$SKIP_EVENTS" \
    --nevents "$NEVENTS" \
    --phys-fwd "$PHYS_FWD" \
    "${EXTRA_EXTRACT_ARGS[@]}" \
    "${PROV_EXTRACT_ARGS[@]}" \
    --reco-log "${RUN_DIR}/reco.log" \
    --log-summary "${OUT_DIR}/log_summary.json" \
    --reco-time "${RUN_DIR}/reco.time" \
    --b1-raw-ntup-rc "$B1_RAW_RC" \
    --raw-reco-cond-bug-rc "$RAW_RECO_COND_BUG_RC" \
    --raw-ntup-overflow-bug-rc "$RAW_NTUP_OVERFLOW_BUG_RC" \
    --out-npz "${OUT_DIR}/shard.npz" \
    --out-summary "${OUT_DIR}/summary.json"

echo "[$(date -u +%FT%TZ)] [worker_phase_f] Done ${TASK_ID}"
