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


def prepare_ckf2_kwargs(
    ckf_kwargs: dict[str, Any],
    *,
    mrd_enabled: bool = False,
) -> dict[str, Any]:
    """Prepare kwargs passed into `CKF2Cfg(flags, **kwargs)`.

    Note: `covLoc0`/`covLoc1` belong on `ckf_alg.TrackSeed` (`CircleFitTrackSeedTool`),
    NOT on `CKF2`, so they are NEVER placed into `ckf_kwargs`.
    """
    out = dict(ckf_kwargs)
    if mrd_enabled:
        out["anisotropicRotatedCovPhi"] = True
        out["useLocalTangent"] = True
        out["IsolateCandidateSmoothing"] = True
    return out


def apply_and_verify_ckf2_switches(
    ckf_alg: Any,
    *,
    ablation: dict[str, Any] | None = None,
    mrd_enabled: bool = False,
    rotated: bool = False,
) -> set[str]:
    """Apply and verify MR D and/or Part 1 F2..F6 switches directly on `ckf_alg`,
    `ckf_alg.TrackSeed`, and `ckf_alg.KalmanFitterTool*`.

    FAIL-CLOSED: Raises `RuntimeError` if ANY requested switch is missing or unapplied.
    """
    alg_name = getattr(ckf_alg, "name", None) or str(ckf_alg)
    applied: set[str] = set()

    if mrd_enabled:
        if not hasattr(ckf_alg, "IsolateCandidateSmoothing"):
            raise RuntimeError(
                f"MR D switch 'IsolateCandidateSmoothing' not found on {alg_name}"
            )
        if getattr(ckf_alg, "IsolateCandidateSmoothing") is not True:
            ckf_alg.IsolateCandidateSmoothing = True
        if getattr(ckf_alg, "IsolateCandidateSmoothing") is not True:
            raise RuntimeError(
                f"MR D switch 'IsolateCandidateSmoothing' failed to apply on {alg_name}"
            )
        applied.add("IsolateCandidateSmoothing")

        track_seed = getattr(ckf_alg, "TrackSeed", None)
        if track_seed is None or not hasattr(track_seed, "UseLocalTangent"):
            raise RuntimeError(
                f"MR D switch 'TrackSeed.UseLocalTangent' not found on {alg_name}"
            )
        if getattr(track_seed, "UseLocalTangent") is not True:
            track_seed.UseLocalTangent = True
        if getattr(track_seed, "UseLocalTangent") is not True:
            raise RuntimeError(
                f"MR D switch 'TrackSeed.UseLocalTangent' failed to apply on {alg_name}"
            )
        applied.add("UseLocalTangent")

        if rotated:
            if not hasattr(track_seed, "covPhi"):
                raise RuntimeError(
                    f"MR D property 'TrackSeed.covPhi' not found on {alg_name}"
                )
            cov_phi = float(getattr(track_seed, "covPhi"))
            if cov_phi > MRD_ROTATED_COV_PHI_MAX:
                raise RuntimeError(
                    f"MR D switch 'anisotropicRotatedCovPhi' not applied on {alg_name}.TrackSeed: "
                    f"covPhi={cov_phi} > {MRD_ROTATED_COV_PHI_MAX}"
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
    ablation: dict[str, Any] | None = None,
    tracker: dict[str, Any] | None = None,
):
    """Return a drop-in wrapper around `CKF2Cfg` that injects and verifies switches."""
    def _wrapped_ckf2_cfg(flags: Any, *args: Any, **kwargs: Any) -> Any:
        patched_kwargs = prepare_ckf2_kwargs(kwargs, mrd_enabled=mrd_enabled)
        ckf_acc = orig_ckf2_cfg(flags, *args, **patched_kwargs)
        alg_name = str(patched_kwargs.get("name", "CKF2"))
        ckf_alg = _find_ckf_algo(ckf_acc, alg_name)
        tg = getattr(flags, "TrackingGeometry", None)
        rotated = bool(getattr(tg, "ActsGeometryRotation", False))
        applied = apply_and_verify_ckf2_switches(
            ckf_alg,
            ablation=ablation,
            mrd_enabled=mrd_enabled,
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


def run_wrapped_reco(
    reco_argv: list[str],
    *,
    mrd_enabled: bool = False,
    ablation: dict[str, Any] | None = None,
    reco_path: Path | str | None = None,
    ckf2_module: Any = None,
) -> tuple[int, dict[str, Any]]:
    """Execute `faser_reco.py` in memory with wrapped `CKF2Cfg` and fail-closed verification."""
    if not mrd_enabled and not ablation:
        raise RuntimeError(
            "run_phase_f_reco.py requires --mrd-enabled and/or non-empty --ablation-json"
        )

    if reco_path is None:
        found = shutil.which("faser_reco.py")
        if not found:
            raise RuntimeError("faser_reco.py not found in PATH")
        reco_path = Path(found)
    else:
        reco_path = Path(reco_path)

    if ckf2_module is None:
        from FaserActsKalmanFilter import CKF2Config as ckf2_module  # type: ignore[import-not-found]

    orig_ckf2_cfg = ckf2_module.CKF2Cfg
    tracker: dict[str, Any] = {"calls": []}
    ckf2_module.CKF2Cfg = make_wrapped_ckf2_cfg(
        orig_ckf2_cfg,
        mrd_enabled=mrd_enabled,
        ablation=ablation,
        tracker=tracker,
    )

    old_argv = list(sys.argv)
    sys.argv = [str(reco_path), *reco_argv]
    src = reco_path.read_text()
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
        ckf2_module.CKF2Cfg = orig_ckf2_cfg
        sys.argv = old_argv

    if rc == 0 and len(tracker["calls"]) == 0:
        raise RuntimeError(
            "run_phase_f_reco.py: CKF2Cfg was never invoked during faser_reco.py; "
            "requested MR D / ablation switches were NOT applied!"
        )
    return rc, tracker


def main() -> int:
    parser = argparse.ArgumentParser(
        description="In-memory faser_reco.py wrapper for MR D (B8) and Part 1 F2..F6 ablations."
    )
    parser.add_argument("--mrd-enabled", action="store_true", help="Enable MR D optional features (D1+D2)")
    parser.add_argument("--ablation-json", default=None, help="JSON dict of Part 1 B1 ablation switches (F2..F6)")
    parser.add_argument("--reco-script", default=None, help="Optional explicit path to faser_reco.py")
    parser.add_argument("reco_args", nargs=argparse.REMAINDER, help="Arguments forwarded verbatim to faser_reco.py")
    args = parser.parse_args()

    reco_argv = list(args.reco_args)
    if reco_argv and reco_argv[0] == "--":
        reco_argv = reco_argv[1:]

    mrd_enabled = bool(args.mrd_enabled or os.environ.get("MR523_MRD_ENABLED") == "1")
    abl_raw = args.ablation_json if args.ablation_json is not None else os.environ.get("MR523_ABLATION_JSON", "")
    ablation = json.loads(abl_raw) if abl_raw and abl_raw.strip() not in ("", "{}") else {}

    rc, _ = run_wrapped_reco(
        reco_argv,
        mrd_enabled=mrd_enabled,
        ablation=ablation,
        reco_path=args.reco_script,
    )
    return rc


if __name__ == "__main__":
    sys.exit(main())
