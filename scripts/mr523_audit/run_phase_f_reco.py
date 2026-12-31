#!/usr/bin/env python3
"""In-memory Athena faser_reco.py wrapper for Phase F-v2 arms requiring runtime
CKF2/TrackSeed/KalmanFitterTool switches (MR D arm B8 and Part 1 F2..F6 ablations).

- NEVER modifies any installed Calypso binary on disk.
- Used ONLY when MR D (`--mrd-enabled` / `B8`) or Part 1 ablation JSON
  (`--ablation-json` / `F2..F6`) is requested; all standard arms
  (`B0`, `B0_prereq`, `B1`, `B4`, `B5`, `B6`, `B7`) run native `faser_reco.py`.
- Fails CLOSED with `RuntimeError` if ANY requested MR D or ablation switch is
  missing/unapplied on CKF2 / TrackSeed / KalmanFitterTool, or if `CKF2Cfg` is
  never invoked during reconstruction.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Any

# Seed covariance values corresponding to F3_SwapSeedCovLoc01
# (initialVarianceInflation[0]=100, sigma_loc0=1.9e-2 -> 0.0361; sigma_loc1=9e-1 -> 81.0)
F3_COV_LOC0_FIXED = 0.0361
F3_COV_LOC1_FIXED = 81.0
# MR D rotated anisotropic covPhi = 100 * (1.0e-4)^2 = 1.0e-6 (vs default 8.41e-6)
MRD_ROTATED_COV_PHI_MAX = 1.1e-6

_BOOL_ABLATION_PROP_CANDIDATES: dict[str, tuple[str, ...]] = {
    "F2_FullMatrixInflation": ("F2_FullMatrixInflation", "FullMatrixSeedInflation"),
    "F5_IFTStationZeroId": ("F5_IFTStationZeroId", "UseStationIdForIFT"),
    "F6_PreUpdateOutlierChi2": ("F6_PreUpdateOutlierChi2", "UsePreUpdateInnovationChi2"),
}
_F4_PROP_CANDIDATES: tuple[str, ...] = ("F4_RefitTransportMode", "RefitTransportMode")
_FITTER_TOOL_ATTRS = (
    "KalmanFitterTool1",
    "KalmanFitterTool2",
    "fitterTool1",
    "fitterTool2",
)
VALID_MRD_SWITCHES: tuple[str, ...] = (
    "useLocalTangent",
    "anisotropicRotatedCovPhi",
    "IsolateCandidateSmoothing",
)


def normalize_mrd_switches(
    *,
    mrd_enabled: bool = False,
    mrd_switches: dict[str, Any] | None = None,
) -> dict[str, bool]:
    """Resolve effective MR D switches and enforce `CKF2Config.py:62` constraints."""
    resolved: dict[str, bool] = {}
    if mrd_enabled:
        resolved = {
            "useLocalTangent": True,
            "anisotropicRotatedCovPhi": True,
            "IsolateCandidateSmoothing": True,
        }
    if mrd_switches:
        unknown = sorted(set(mrd_switches.keys()) - set(VALID_MRD_SWITCHES))
        if unknown:
            raise RuntimeError(f"Unknown MR D switch(es): {unknown}")
        for k, v in mrd_switches.items():
            resolved[k] = bool(v)
    if resolved.get("anisotropicRotatedCovPhi") is True and not resolved.get("useLocalTangent", False):
        raise RuntimeError(
            "Invalid MR D switch combination: CKF2Config.py:62 requires "
            "useLocalTangent=True when anisotropicRotatedCovPhi=True"
        )
    return resolved


def prepare_ckf2_kwargs(
    ckf_kwargs: dict[str, Any],
    *,
    mrd_enabled: bool = False,
    mrd_switches: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Prepare kwargs passed into `CKF2Cfg(flags, **kwargs)`.

    Note: `covLoc0`/`covLoc1` belong on `ckf_alg.TrackSeed` (`CircleFitTrackSeedTool`),
    NOT on `CKF2`, so they are NEVER placed into `ckf_kwargs`.
    """
    out = dict(ckf_kwargs)
    resolved = normalize_mrd_switches(mrd_enabled=mrd_enabled, mrd_switches=mrd_switches)
    for key, val in resolved.items():
        out[key] = bool(val)
    return out


def apply_and_verify_ckf2_switches(
    ckf_alg: Any,
    *,
    ablation: dict[str, Any] | None = None,
    mrd_enabled: bool = False,
    mrd_switches: dict[str, Any] | None = None,
    rotated: bool = False,
) -> set[str]:
    """Apply and verify MR D and/or Part 1 F2..F6 switches directly on `ckf_alg`,
    `ckf_alg.TrackSeed`, and `ckf_alg.KalmanFitterTool*`.

    FAIL-CLOSED: Raises `RuntimeError` if ANY requested switch is missing or unapplied.
    """
    alg_name = getattr(ckf_alg, "name", None) or str(ckf_alg)
    applied: set[str] = set()
    resolved_mrd = normalize_mrd_switches(mrd_enabled=mrd_enabled, mrd_switches=mrd_switches)

    if resolved_mrd:
        if "IsolateCandidateSmoothing" in resolved_mrd:
            want_smooth = bool(resolved_mrd["IsolateCandidateSmoothing"])
            if not hasattr(ckf_alg, "IsolateCandidateSmoothing"):
                raise RuntimeError(
                    f"MR D switch 'IsolateCandidateSmoothing' not found on {alg_name}"
                )
            if getattr(ckf_alg, "IsolateCandidateSmoothing") is not want_smooth:
                ckf_alg.IsolateCandidateSmoothing = want_smooth
            if getattr(ckf_alg, "IsolateCandidateSmoothing") is not want_smooth:
                raise RuntimeError(
                    f"MR D switch 'IsolateCandidateSmoothing'={want_smooth} failed to apply on {alg_name}"
                )
            applied.add("IsolateCandidateSmoothing")

        track_seed = getattr(ckf_alg, "TrackSeed", None)
        if "useLocalTangent" in resolved_mrd:
            want_tan = bool(resolved_mrd["useLocalTangent"])
            if track_seed is None or not hasattr(track_seed, "UseLocalTangent"):
                raise RuntimeError(
                    f"MR D switch 'TrackSeed.UseLocalTangent' not found on {alg_name}"
                )
            if getattr(track_seed, "UseLocalTangent") is not want_tan:
                track_seed.UseLocalTangent = want_tan
            if getattr(track_seed, "UseLocalTangent") is not want_tan:
                raise RuntimeError(
                    f"MR D switch 'TrackSeed.UseLocalTangent'={want_tan} failed to apply on {alg_name}"
                )
            applied.add("UseLocalTangent")

        if "anisotropicRotatedCovPhi" in resolved_mrd and rotated:
            want_aniso = bool(resolved_mrd["anisotropicRotatedCovPhi"])
            if track_seed is None or not hasattr(track_seed, "covPhi"):
                raise RuntimeError(
                    f"MR D property 'TrackSeed.covPhi' not found on {alg_name}"
                )
            cov_phi = float(getattr(track_seed, "covPhi"))
            if want_aniso and cov_phi > MRD_ROTATED_COV_PHI_MAX:
                raise RuntimeError(
                    f"MR D switch 'anisotropicRotatedCovPhi'=True not applied on {alg_name}.TrackSeed: "
                    f"covPhi={cov_phi} > {MRD_ROTATED_COV_PHI_MAX}"
                )
            if (not want_aniso) and cov_phi <= MRD_ROTATED_COV_PHI_MAX:
                raise RuntimeError(
                    f"MR D switch 'anisotropicRotatedCovPhi'=False violated on {alg_name}.TrackSeed: "
                    f"covPhi={cov_phi} <= {MRD_ROTATED_COV_PHI_MAX}"
                )
            applied.add("anisotropicRotatedCovPhi")

    if ablation:
        fitter_tools = [
            getattr(ckf_alg, attr)
            for attr in _FITTER_TOOL_ATTRS
            if hasattr(ckf_alg, attr) and getattr(ckf_alg, attr) is not None
        ]

        for key, raw_val in ablation.items():
            if key == "F3_SwapSeedCovLoc01":
                track_seed = getattr(ckf_alg, "TrackSeed", None)
                if (
                    track_seed is None
                    or not hasattr(track_seed, "covLoc0")
                    or not hasattr(track_seed, "covLoc1")
                ):
                    raise RuntimeError(
                        f"Ablation switch 'F3_SwapSeedCovLoc01' could not be applied: "
                        f"TrackSeed.covLoc0/covLoc1 missing on {alg_name}"
                    )
                if bool(raw_val):
                    track_seed.covLoc0 = F3_COV_LOC0_FIXED
                    track_seed.covLoc1 = F3_COV_LOC1_FIXED
                else:
                    track_seed.covLoc0 = F3_COV_LOC1_FIXED
                    track_seed.covLoc1 = F3_COV_LOC0_FIXED
                applied.add(key)
            elif key == "F4_RefitTransportMode":
                val = int(raw_val)
                hit = False
                for prop in _F4_PROP_CANDIDATES:
                    if hasattr(ckf_alg, prop):
                        setattr(ckf_alg, prop, val)
                        hit = True
                    for ft in fitter_tools:
                        if hasattr(ft, prop):
                            setattr(ft, prop, val)
                            hit = True
                if hasattr(ckf_alg, "UseNativeTrackProxyRefit"):
                    setattr(ckf_alg, "UseNativeTrackProxyRefit", bool(val == 2))
                    hit = True
                if hit:
                    applied.add(key)
            elif key in _BOOL_ABLATION_PROP_CANDIDATES:
                val = bool(raw_val)
                hit = False
                for prop in _BOOL_ABLATION_PROP_CANDIDATES[key]:
                    if hasattr(ckf_alg, prop):
                        setattr(ckf_alg, prop, val)
                        hit = True
                    for ft in fitter_tools:
                        if hasattr(ft, prop):
                            setattr(ft, prop, val)
                            hit = True
                if hit:
                    applied.add(key)
            # Unknown switch keys intentionally remain unapplied and fail closed below.

        missing = sorted(set(ablation.keys()) - applied)
        if missing:
            raise RuntimeError(
                f"Requested ablation switch(es) were NOT found/applied on {alg_name}: {missing}"
            )

    return applied


def _find_ckf_algo(ckf_acc: Any, expected_name: str) -> Any:
    try:
        alg = ckf_acc.getEventAlgo(expected_name)
        if alg is not None:
            return alg
    except Exception:
        pass
    if hasattr(ckf_acc, "getEventAlgos"):
        for alg in ckf_acc.getEventAlgos():
            if hasattr(alg, "TrackSeed") or hasattr(alg, "KalmanFitterTool1"):
                return alg
    raise RuntimeError(f"Could not locate CKF2 algorithm '{expected_name}' in ComponentAccumulator")


def make_wrapped_ckf2_cfg(
    orig_ckf2_cfg: Any,
    *,
    mrd_enabled: bool = False,
    mrd_switches: dict[str, Any] | None = None,
    ablation: dict[str, Any] | None = None,
    tracker: dict[str, Any] | None = None,
):
    """Return a drop-in wrapper around `CKF2Cfg` that injects and verifies switches."""
    def _wrapped_ckf2_cfg(flags: Any, *args: Any, **kwargs: Any) -> Any:
        patched_kwargs = prepare_ckf2_kwargs(
            kwargs, mrd_enabled=mrd_enabled, mrd_switches=mrd_switches
        )
        ckf_acc = orig_ckf2_cfg(flags, *args, **patched_kwargs)
        alg_name = str(patched_kwargs.get("name", "CKF2"))
        ckf_alg = _find_ckf_algo(ckf_acc, alg_name)
        tg = getattr(flags, "TrackingGeometry", None)
        rotated = bool(getattr(tg, "ActsGeometryRotation", False))
        applied = apply_and_verify_ckf2_switches(
            ckf_alg,
            ablation=ablation,
            mrd_enabled=mrd_enabled,
            mrd_switches=mrd_switches,
            rotated=rotated,
        )
        if tracker is not None:
            tracker.setdefault("calls", []).append({
                "alg_name": alg_name,
                "rotated": rotated,
                "applied": sorted(applied),
            })
        print(
            f"[run_phase_f_reco] Applied switches to {alg_name} "
            f"(rotated={rotated}): {sorted(applied)}",
            flush=True,
        )
        return ckf_acc

    return _wrapped_ckf2_cfg


_RE_MATERIAL_SOURCE_ASSIGN = re.compile(
    r'^(?P<indent>[ \t]*)configFlags\.TrackingGeometry\.MaterialSource\s*=\s*(?P<rhs>.+)$',
    re.MULTILINE,
)


def patch_material_source_in_reco_src(src: str, material_map: Path | str) -> str:
    """Replace `configFlags.TrackingGeometry.MaterialSource = ...` in `faser_reco.py`
    source in memory (fail-closed if file does not exist or assignment is absent)."""
    mat_path = Path(material_map)
    if not mat_path.is_file():
        raise RuntimeError(f"Requested material map file does not exist: {mat_path}")
    mat_str = str(mat_path)

    def _repl(m: re.Match[str]) -> str:
        return f"{m.group('indent')}configFlags.TrackingGeometry.MaterialSource = {mat_str!r}"

    patched, n_sub = _RE_MATERIAL_SOURCE_ASSIGN.subn(_repl, src)
    if n_sub == 0:
        raise RuntimeError(
            "run_phase_f_reco.py: could not locate configFlags.TrackingGeometry.MaterialSource "
            "assignment in faser_reco.py"
        )
    return patched


def make_wrapped_tracking_geometry_svc_cfg(
    orig_svc_cfg: Any,
    *,
    material_map: str,
    tracker: dict[str, Any] | None = None,
):
    """Wrap `ActsTrackingGeometrySvcCfg` to fail-closed verify MaterialMapInputFile."""
    expected_mat = str(material_map)

    def _wrapped_svc_cfg(configFlags: Any, *args: Any, **kwargs: Any) -> Any:
        acc = orig_svc_cfg(configFlags, *args, **kwargs)
        svc = None
        try:
            svc = acc.getService("FaserActsTrackingGeometrySvc")
        except Exception:
            pass
        if svc is None and hasattr(acc, "getServices"):
            for s in acc.getServices():
                if hasattr(s, "MaterialMapInputFile"):
                    svc = s
                    break
        if svc is None:
            raise RuntimeError(
                "run_phase_f_reco.py: could not locate FaserActsTrackingGeometrySvc to verify material map"
            )
        obs_use = bool(getattr(svc, "UseMaterialMap", False))
        obs_file = str(getattr(svc, "MaterialMapInputFile", ""))
        if not obs_use or obs_file != expected_mat:
            raise RuntimeError(
                f"run_phase_f_reco.py: material map override verification failed: "
                f"UseMaterialMap={obs_use}, MaterialMapInputFile={obs_file!r}, expected={expected_mat!r}"
            )
        if tracker is not None:
            tracker.setdefault("material_map_calls", []).append({
                "UseMaterialMap": obs_use,
                "MaterialMapInputFile": obs_file,
            })
        print(
            f"[run_phase_f_reco] Verified FaserActsTrackingGeometrySvc.MaterialMapInputFile = {obs_file}",
            flush=True,
        )
        return acc

    return _wrapped_svc_cfg


def run_wrapped_reco(
    reco_argv: list[str],
    *,
    mrd_enabled: bool = False,
    mrd_switches: dict[str, Any] | None = None,
    ablation: dict[str, Any] | None = None,
    material_map: Path | str | None = None,
    reco_path: Path | str | None = None,
    ckf2_module: Any = None,
    acts_geo_module: Any = None,
) -> tuple[int, dict[str, Any]]:
    """Execute `faser_reco.py` in memory with wrapped `CKF2Cfg` and/or `MaterialSource`
    override and fail-closed verification."""
    resolved_mrd = normalize_mrd_switches(mrd_enabled=mrd_enabled, mrd_switches=mrd_switches)
    mat_str = str(material_map).strip() if material_map is not None else ""
    need_ckf_wrap = bool(resolved_mrd or ablation)
    if not need_ckf_wrap and not mat_str:
        raise RuntimeError(
            "run_phase_f_reco.py requires --mrd-enabled, --mrd-switches-json, --ablation-json, and/or --material-map"
        )

    if reco_path is None:
        found = shutil.which("faser_reco.py")
        if not found:
            raise RuntimeError("faser_reco.py not found in PATH")
        reco_path = Path(found)
    else:
        reco_path = Path(reco_path)

    src = reco_path.read_text()
    if mat_str:
        src = patch_material_source_in_reco_src(src, mat_str)

    tracker: dict[str, Any] = {"calls": [], "material_map_calls": []}

    orig_svc_cfg = None
    if mat_str:
        if acts_geo_module is None:
            from FaserActsGeometry import ActsGeometryConfig as acts_geo_module  # type: ignore[import-not-found]
        orig_svc_cfg = acts_geo_module.ActsTrackingGeometrySvcCfg
        acts_geo_module.ActsTrackingGeometrySvcCfg = make_wrapped_tracking_geometry_svc_cfg(
            orig_svc_cfg,
            material_map=mat_str,
            tracker=tracker,
        )

    orig_ckf2_cfg = None
    if need_ckf_wrap:
        if ckf2_module is None:
            from FaserActsKalmanFilter import CKF2Config as ckf2_module  # type: ignore[import-not-found]
        orig_ckf2_cfg = ckf2_module.CKF2Cfg
        ckf2_module.CKF2Cfg = make_wrapped_ckf2_cfg(
            orig_ckf2_cfg,
            mrd_enabled=mrd_enabled,
            mrd_switches=mrd_switches,
            ablation=ablation,
            tracker=tracker,
        )

    old_argv = list(sys.argv)
    sys.argv = [str(reco_path), *reco_argv]
    glb = {"__name__": "__main__", "__file__": str(reco_path)}

    rc = 0
    try:
        exec(compile(src, str(reco_path), "exec"), glb)
    except SystemExit as exc:
        if exc.code is None:
            rc = 0
        elif isinstance(exc.code, int):
            rc = exc.code
        else:
            print(exc.code, file=sys.stderr)
            rc = 1
    finally:
        if need_ckf_wrap and orig_ckf2_cfg is not None:
            ckf2_module.CKF2Cfg = orig_ckf2_cfg
        if mat_str and orig_svc_cfg is not None:
            acts_geo_module.ActsTrackingGeometrySvcCfg = orig_svc_cfg
        sys.argv = old_argv

    if rc == 0 and need_ckf_wrap and len(tracker["calls"]) == 0:
        raise RuntimeError(
            "run_phase_f_reco.py: CKF2Cfg was never invoked during faser_reco.py; "
            "requested MR D / ablation switches were NOT applied!"
        )
    if rc == 0 and mat_str and len(tracker["material_map_calls"]) == 0:
        raise RuntimeError(
            "run_phase_f_reco.py: ActsTrackingGeometrySvcCfg was never invoked during faser_reco.py; "
            "requested --material-map override was NOT verified!"
        )
    return rc, tracker


def main() -> int:
    parser = argparse.ArgumentParser(
        description="In-memory faser_reco.py wrapper for MR D (B8), Part 1 F2..F6 ablations, and aligned material map controls."
    )
    parser.add_argument("--mrd-enabled", action="store_true", help="Enable MR D optional features (all 3 D1+D2 ON)")
    parser.add_argument("--mrd-switches-json", default=None, help="JSON dict of individual MR D switches (useLocalTangent, anisotropicRotatedCovPhi, IsolateCandidateSmoothing)")
    parser.add_argument("--ablation-json", default=None, help="JSON dict of Part 1 B1 ablation switches (F2..F6)")
    parser.add_argument("--material-map", default=None, help="Explicit ACTS material map JSON path overriding TrackingGeometry.MaterialSource")
    parser.add_argument("--reco-script", default=None, help="Optional explicit path to faser_reco.py")
    parser.add_argument("reco_args", nargs=argparse.REMAINDER, help="Arguments forwarded verbatim to faser_reco.py")
    args = parser.parse_args()

    reco_argv = list(args.reco_args)
    if reco_argv and reco_argv[0] == "--":
        reco_argv = reco_argv[1:]

    mrd_enabled = bool(args.mrd_enabled or os.environ.get("MR523_MRD_ENABLED") == "1")
    mrd_sw_raw = (
        args.mrd_switches_json
        if args.mrd_switches_json is not None
        else os.environ.get("MR523_MRD_SWITCHES_JSON", "")
    )
    mrd_switches = json.loads(mrd_sw_raw) if mrd_sw_raw and mrd_sw_raw.strip() not in ("", "{}") else {}
    abl_raw = args.ablation_json if args.ablation_json is not None else os.environ.get("MR523_ABLATION_JSON", "")
    ablation = json.loads(abl_raw) if abl_raw and abl_raw.strip() not in ("", "{}") else {}
    material_map = (
        args.material_map
        if args.material_map is not None
        else (os.environ.get("MR523_MATERIAL_MAP", "").strip() or None)
    )

    rc, _ = run_wrapped_reco(
        reco_argv,
        mrd_enabled=mrd_enabled,
        mrd_switches=mrd_switches,
        ablation=ablation,
        material_map=material_map,
        reco_path=args.reco_script,
    )
    return rc


if __name__ == "__main__":
    sys.exit(main())
