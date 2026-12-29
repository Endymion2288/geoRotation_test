# Merge Request Description: Core ACTS Geometry Rotation (`review/geometry-rotation-core`)

> **Target options**: This branch is stacked linearly on top of the exact 6-commit Draft `!529` prefix (`4af9b1df..da076044`, rebased onto `master` `43dc6000bddc02c05a5526e468edddfbd5855d93`) with 4 surgical commits (`C7..C10`, `c8b7c770..5c0ce397`). It can be submitted either:
> - directly against **`!529` (`da076044`)** as a 4-commit follow-up (same workflow as `!533`), OR
> - directly against **`master` (`43dc6000`)** as a 10-commit replacement once `!529` is merged or superseded.

---

## MR Title

`Complete ACTS geometry rotation support with GeoModel Trk::Track persistence and in-memory material rotation`

## Metadata

- **Source branch**: `review/geometry-rotation-core` (HEAD `5c0ce3973eda14c029f24598b3ab8da802dc3ac8`)
- **Base (`official/master`)**: `43dc6000bddc02c05a5526e468edddfbd5855d93`
- **Shared upstream prefix (`!529` / `!533`)**: `4af9b1df..da076044` (6 commits preserved verbatim with original authorship)
- **Incremental commits on `!529` (`C7..C10`)**: `c8b7c770..5c0ce397` (4 commits)
- **Diffstat vs `master` (`43dc6000`)**: `54 files changed, 2518 insertions(+), 666 deletions(-)` — **0 binary files** (`-87.3%` insertions vs original local `!523` `92edaf0d`: 104 files, `+19,862 / -2,892`, `+2.27 MB` binary; `-43.0%` vs pushed `!523` `ebadaa49`)
- **Diffstat vs Draft `!529` (`da076044`)**: `41 files changed, 1920 insertions(+), 687 deletions(-)` — production code `C7..C9` `+1,217 / -684` (34 files, `-93.9%` vs local `!523`) + compact tests & docs `C10` `+703 / -3` (7 files); `NtupleDumperAlg.cxx` is `+65 / -144` (`-79` net lines vs `master`, `-189` net lines vs `!529`, `0` rotation references)

---

## 1. Motivation

In the unrotated ACTS global frame, forward FASER tracks travel near the spherical coordinate pole ($\theta \approx 0$, along $+z_F$), where the azimuthal angle $\phi$ is ill-conditioned and small transverse perturbations amplify the $(\phi, \theta)$ covariance Jacobian. Rotating the internal ACTS global frame by $R_y(+\pi/2)$ — mapping $(x_A, y_A, z_A) = (z_F, y_F, -x_F)$ — places forward tracks on the spherical equator ($\theta_A \approx \pi/2$, $\phi_A \approx 0$), eliminating the polar singularity inside ACTS propagation, CKF, and Kalman filtering.

Draft `!529` (incorporating `!533`) established a clean, unified core transform architecture in `FaserActsGeometryContext` (`transformation()`, `beamAxis()`) and the `--rotateACTS` / `TrackingGeometry.ActsGeometryRotation` switch. This MR reconciles the essential geometry-rotation fixes from `!523` onto that exact `!529`/`!533` foundation while enforcing two architectural boundaries:

1. **Option A persistence contract**: ACTS geometry rotation stays strictly internal to ACTS. Persisted Athena `Trk::Track` objects (`Trk::CurvilinearParameters`, measurement positions, momentum, covariance) remain in the standard physical GeoModel frame regardless of `--rotateACTS`.
2. **Rotation-agnostic downstream analysis**: `NtupleDumperAlg` and `PointOfClosestApproachSearchTool` operate purely in GeoModel coordinates through a clean extrapolation facade on `IFaserActsExtrapolationTool`, requiring zero rotation branches in `NtupleDumperAlg.cxx`.

---

## 2. Problems Addressed (Gaps Closed on Top of Draft `!529`)

1. **Missing `AllConfigFlags` registration (`ActsGeometryConfig.py` / `faser_reco.py` / `FaserActsGeometryBoundary_test.py`)**:
   - In `!529`, `ActsGeometryConfig.py` raises `RuntimeError` if `TrackingGeometry.ActsGeometryRotation` was not manually added via `addFlag(...)`, breaking non-`faser_reco` workflows (`FaserActsWriteTrackingGeometryConfigNew.py`, `faser_ntuple_maker.py`, material-mapping jobs).
   - `C7` registers `TrackingGeometry.ActsGeometryRotation` (default `False`) in `FaserActsGeometryConfigFlags.py` / `AllConfigFlags.py`, removes the `RuntimeError`, replaces duplicate `addFlag` calls with direct assignment, and fixes the `{args.config}` -> `{args.cond}` typo in `faser_reco.py`.
2. **Magnetic-field linear rotation & null/finite guards (`FASERMagneticFieldWrapper.h`)**:
   - In `!529`, `getField()` and `getFieldGradient()` applied full affine `m_geomodelToActsTransform * geomodelBFieldVector` to a free vector (leaking any translation component into `B`) and contained an `actsBField = actsBField *= m_bFieldUnit` typo.
   - `C7` switches vector rotation to `.linear()`, computes the gradient as `(linear * grad * linear.transpose()) * m_bFieldUnit`, adds null `FaserFieldCacheCondObj` checks in `Cache`, and rejects non-finite inputs/outputs.
3. **Unrotated material map in rotated geometry (`TransformingJsonMaterialDecorator.h`, `FaserActsTrackingGeometrySvc.cxx`)**:
   - In `!529`, loading the standard CVMFS `material-maps-alma9.json` under `--rotateACTS` left surface material transforms unrotated (causing severe electron bremsstrahlung left tails where surfaces missed their mapped material).
   - `C7` adds a compact `TransformingJsonMaterialDecorator` that transforms unrotated `BinnedSurfaceMaterial` transforms in memory via `T_A = T_{F->A} * T_F`, preserves `splitFactor` and `mappingType`, tracks `m_decoratedSurfaceCount` (so `FaserActsTrackingGeometrySvc` counts actual decorated approach surfaces rather than sensitive-only `visitSurfaces()`), stays idempotent on already-rotated JSON, and rejects rotated maps in unrotated mode, column-major transposed $R^T$ matrices, and non-empty `Volumes` in rotated mode. **Zero binary `.json.gz` files are added to Git.**
   - `C7` also closes null-handle / failure-return holes in `FaserActsTrackingGeometryTool.cxx` and `FaserNominalAlignmentCondAlg.cxx`.
4. **Rotated `Trk::Track` output & covariance Jacobian (`CurvilinearCovarianceTransforms.h`, `CreateTrkTrackTool.cxx`, `KalmanFitterTool.cxx`)**:
   - In `!529`, `CreateTrkTrackTool` wrote rotated-frame parameters into `Trk::Track`, breaking downstream Athena consumers and cross-frame xAOD readback, and leaked `FitQualityOnSurface` on the heap with an unsigned `nMeasurements - 5` underflow.
   - `C8` adds `ActsInterop/CurvilinearCovarianceTransforms.h` (general $SO(3)$ parallactic angular Jacobian $J_{\text{ang}}$ and exact oblique-ray local projection $J_{\text{loc}}^{C \to D}$ satisfying $J^{C \to S} J^{S \to C} \equiv I_5$ to $10^{-15}$ and reducing identically to $I_5$ when $R = I_3$). `CreateTrkTrackTool` converts ACTS bound states back to GeoModel `Trk::CurvilinearParameters`, fixes the heap leak and `ndof` underflow, and `Measurement.h` stores `MeasurementCalibrator` by value (eliminating a dangling-reference UB).
   - `C9` adapts `KalmanFitterTool` to accept GeoModel `Trk::Track` inputs via the exact oblique-ray Jacobian and rotates `getUnbiasedResidualImpl` / `FaserActsKalmanFilterAlg`.
5. **Broken POCA vertexing & `NtupleDumper` extrapolations (`IFaserActsExtrapolationTool.h`, `FaserActsExtrapolationTool.{h,cxx}`, `FaserActsExtrapolationAlg.cxx`, `PointOfClosestApproachSearchTool.{h,cxx}`, `NtupleDumperAlg.cxx`, `NtupleDumperConfig.py`, `faser_ntuple_maker.py`)**:
   - `C8` adds `propagateToGeoModelPlane()` and `propagateToGeoModelZ()` (using sign-invariant navigation direction, exact `1_T` constant-field rotation, and frame-invariant `shouldEnableLoopProtection()` comparing $|\mathbf{p} \times \hat{\mathbf{b}}_{\text{dipole}}|$ against `m_ptLoopers`) on `IFaserActsExtrapolationTool`, plus `PerigeeSurface` rotation in `FaserActsExtrapolationAlg`.
   - `PointOfClosestApproachSearchTool` removes thread-unsafe `mutable` members, fixes `int z` stepping truncation and a heap out-of-bounds loop (`size() < 3`), validates positive-definite transverse covariance, and returns GeoModel-frame parameters via the facade.
   - `NtupleDumperAlg.cxx` removes all intrusive `!529` rotation branches and calls `propagateToGeoModelZ` / `propagateToGeoModelPlane` directly (covering `VetoNu`, `Veto1`, `Veto2`, `Trig`, `FASERNU-05` `PixelLayer` / `PreshowerScint`, `Preshower1/2`, and `Calo`) with zero rotation headers or `geometryRotation` checks. `NtupleDumperConfig.py` binds `VertexingTool` to the configured `TrackingGeometryTool` and `ExtrapolationTool`, and `faser_ntuple_maker.py` exposes `--rotateACTS` (default `False`).
6. **Polar `covPhi` mismatch in rotated seeding & inherited writer/seed safety (`CKF2Config.py`, `TI12CKF2Config.py`, `CKF2Alignment.py`, `CircleFitTrackSeedTool.cxx`, `RootTrajectoryStatesWriterTool.cxx`, `RootTrajectorySummaryWriterTool.cxx`, `RootAlignmentDerivativesWriterTool.cxx`, `TruthBasedInitialParameterTool.{h,cxx}`)**:
   - In `!529`, leaving the unrotated polar `sigma_phi = 3.3e-2 rad` (`covPhi = 1.089e-3 rad^2`) active on the rotated equator over-widened the CKF azimuthal search window by `~114x`, creating a deep two-track crosstalk efficiency dip around $|\Delta Y_0| \approx 16\text{ mm}$.
   - `C9` sets the zero-tuning equatorial isotropic equivalent `sigma_phi = sigma_theta` (`2.9e-4 rad`, `covPhi = 8.41e-6 rad^2`) when `TrackingGeometry.ActsGeometryRotation` is `True`, while leaving unrotated defaults completely unchanged. It constructs `CircleFitTrackSeedTool::m_initialSurface` via `FaserActs::makeTargetPlaneSurface(origin, fgctx.transformation())`, reverts `!529`'s accidental `writeMeasurements = True` default in `CKF2Config.py`, reverts the unused dead diff in `TruthBasedInitialParameterTool.{h,cxx}` (restoring 0 diff vs `master`), and applies minimal safety guards to inherited `!529` writers (`RootTrajectoryStatesWriterTool` `rMax_fit[eSize]` & duplicate `new TTree`, `RootTrajectorySummaryWriterTool` `tracks.hasColumn("trackGroup")` & `isMC && simData != nullptr`, and `RootAlignmentDerivativesWriterTool::initialize()` fail-fast if `m_writeAlignment && geometryRotation`).

---

## 3. Implementation Summary (Commit-by-Commit)

### Upstream `!529` / `!533` Prefix (Preserved Verbatim)
- **`C1` `4af9b1df`** (Saimeng Zhang): `Implement ACTS geometry rotation from z to x`
- **`C2` `af75819f`** (Pawan Johnson): `Add flag clean up MagneticFieldWrapper`
- **`C3` `39b9a80e`** (Pawan Johnson): `Clean up Geometry Builder`
- **`C4` `f4fb53f4`** (Pawan Johnson): `Cleanup Geometry`
- **`C5` `760078ef`** (Pawan Johnson): `Add Argument to faser_reco`
- **`C6` `da076044`** (Andrea Coccaro): `Test ACTS geometry with rotation off and on`

### Surgical Core Additions (`C7..C10`)
- **`C7` `c8b7c770`**: `Register ActsGeometryRotation flag, fix B-field linear transform, and rotate surface material in memory`
  - `FaserActsGeometryConfigFlags.py`, `AllConfigFlags.py`, `ActsGeometryConfig.py`, `faser_reco.py`, `FaserActsGeometryBoundary_test.py`, `FASERMagneticFieldWrapper.h`, `TransformingJsonMaterialDecorator.h` (with `m_decoratedSurfaceCount`), `FaserActsTrackingGeometrySvc.cxx`, `FaserActsTrackingGeometryTool.cxx`, `FaserNominalAlignmentCondAlg.cxx`.
- **`C8` `3f54154f`**: `Keep Trk::Track in GeoModel frame and add GeoModel extrapolation facade`
  - `CurvilinearCovarianceTransforms.h`, `Measurement.h`, `IFaserActsExtrapolationTool.h`, `FaserActsExtrapolationTool.{h,cxx}`, `FaserActsExtrapolationAlg.cxx`, `CreateTrkTrackTool.cxx`, `PointOfClosestApproachSearchTool.{h,cxx}`, `NtupleDumperAlg.cxx`, `NtupleDumperConfig.py`, `faser_ntuple_maker.py`.
- **`C9` `c459a110`**: `Use equatorial rotated covPhi, adapt KalmanFitterTool to GeoModel Trk::Track, and fix states-writer OOB`
  - `KalmanFitterTool.{h,cxx}`, `FaserActsKalmanFilterAlg.cxx`, `CircleFitTrackSeedTool.cxx`, `CKF2Config.py`, `TI12CKF2Config.py`, `CKF2Alignment.py`, `RootTrajectoryStatesWriterTool.cxx`, `RootTrajectorySummaryWriterTool.cxx`, `RootAlignmentDerivativesWriterTool.cxx`, `TruthBasedInitialParameterTool.{h,cxx}` (0 net diff vs `master`).
- **`C10` `5c0ce397`**: `Add compact frame-transform, rotated reco, and POCA/Ntuple roundtrip tests and docs`
  - `FaserActsFrameTransforms_test.cxx` (context/B-field linear rotation, curvilinear & oblique-ray covariance roundtrip + numerical Jacobian check, `TransformingJsonMaterialDecorator` closure & error guards with explicit row-major JSON fixtures), `test_reconstruction.py` (`ProdRecoPilotTracksRotated` CTest), `test_ntuple_frame_roundtrip.py` (invokes `NtupleDumperAlgCfg` directly with `ActsGeometryRotation = False` vs `True` on a rotated xAOD, verifying track, extrapolation, and POCA vertex branches end-to-end), `doc/geometry_rotation.md`, and CMake test registrations.

---

## 4. Scope & Intentional Exclusions

To keep this MR minimal, focused, and easy to review, all orthogonal fixes and optional tuning changes have been split out into separate branches:

- **MR B1 (`review/tracking-bugfix-fitter`, based on `master`)**: KalmanFitter double diagonal covariance inflation fix, 4-station `!530` IFT `station == 0` outlier exclusion and innovation $\chi^2$, target-plane 6x6 transport / native `TrackProxy` refit, and swapped seed `covLoc0` / `covLoc1` fix.
- **MR B2 (`review/tracking-bugfix-seeding`, based on `master`)**: `CircleFitTrackSeedTool` AthenaMT static-map crash fix, collinear NaN/infinite-loop fixes, `CKF2` `MinNumberMeasurements` secondary-pruning & `NaN`-sort fixes, and `OverlayRDO` / `SelectRDO` null-dereference guards.
- **MR B3 (`review/tracking-bugfix-writers`, based on `master`)**: Full `RootTrajectoryStatesWriterTool` / `RootTrajectorySummaryWriterTool` / `RootSeedWriteTool` / `RootAlignmentDerivativesWriterTool` unit, crash, and guard fixes, `TruthPDGHelpers`, and `faser_ntuple_maker.py` 4-station merge / `--overflowFilt` CLI fixes.
- **MR C (`review/material-map`, stacked on MR A)**: `FaserActsMaterialMapping` / JSON & track writer rotation + ACTS `v32.0.2` row-major JSON normalization + I/O hardening, `FaserActsLayerBuilder` / `CuboidVolumeBuilder` passive scintillator overlap + Veto Y half-length + Run-15000 IFT envelope fixes, multi-epoch silicon material remapping, and validator CLI.
- **MR D (`review/optional-features`, stacked on MR A + B)**: Opt-in `CircleFit` `UseLocalTangent` / `SeedBFieldTesla` / anisotropic rotated `sigma_phi = 1e-4` tuning and opt-in `CKF2::IsolateCandidateSmoothing` diagnostics.
- **Excluded from all upstream MRs (research archive only)**: `LegacyRotatedTrackInput`, rotated-frame `NtupleDumper` output, `TrackingPreset` abstraction layer, `FASER_EFFECTIVE_CONFIG_JSON`, and binary `.json.gz` material maps in Git.

---

## 5. Validation

- **Independent code reviews**: Passed pre-compilation source review and Phase G maintainer polish review (`review-mra-final`, `0 BLOCKER / 0 MAJOR / 0 MINOR` on `5c0ce397`; `0` binary files; `git diff --check da076044..5c0ce397` clean; `MR_A_vs_master_43dc6000` and `MR_A_vs_MR529_da076044` patches verified with `git apply --check`).
- **Compact CTest regression suite included in `C10`**:
  - `FaserActsGeometryBoundary_test` and `FaserActsGeometryBoundaryRotated_test` (from `!529`)
  - `FaserActsFrameTransforms_test` (B-field, $SO(3)$ curvilinear/oblique-ray covariance roundtrip, in-memory material decorator)
  - `ProdRecoPilotTracksRotated` (rotated reconstruction producing physical GeoModel `CKFTrackCollectionWithoutIFT` coordinates)
  - `NtupleFrameRoundtrip_test` (rotated xAOD read back via `NtupleDumperAlgCfg` with `ActsGeometryRotation` OFF and ON matching across track, extrapolation, and POCA vertex branches)
- **Live build, CTest, and full 9-arm HTCondor physics validation (`279/279` shards `status='ok'`, `0` failed, `0` duplicate keys, `0` refit fallbacks)**:
  - **CTest**: `mra` (`c4407a8c`, validated in Condor `B4`/`B5`) passed **`11/11` CTests** (`VERIFY_OK=true`, `0` `/tmp` leaks); `mra_final` (`5c0ce397`, adding strictly the targeted review polish above) compiled, installed cleanly (`719s`, `VERIFY_OK=true`, `0` `/tmp` leaks), and passed **`10/10` CTests** (`457s`, including `FaserActsFrameTransforms_test`, `NtupleFrameRoundtrip_test`, and all 6 `Reconstruction` tests; grand total across all 11 audit builds: **`179/179` CTests PASS**).
  - **Zero-drift gate (`B4` MR A OFF vs `B0` `master` `43dc6000`) — PASS**:
    - 3-st MC muons (`8,018` common): `0` gained, `0` lost, `max|dx|=0.0 mm`, `p95|dp/p|=0.0`, `max|dp/p|=9.34e-8` (1 ULP);
    - 4-st MC muons (`3,109` common): `0` gained, `0` lost, `max|dx|=0.0 mm`, `max|dp/p|=9.34e-8`;
    - 2-track overlay (`110,875` events): exact bit-for-bit match (`101,576 == 101,576`, `91.61%`, crater `92.68%`);
    - 2024–2026 real data (`015849`/`020012`/`022404`): exact track-count match (`69/50/48 == 69/50/48`);
    - Dark photons (`11,941` common): `0` gained, `0` lost, `p95|dp/p|=0.0`, identical `IQR68 = 0.4696`, `left<0.5 = 39.56%`, `qmis = 10.73%`, `eff = 76.33%`.
  - **Option A cross-frame real-data roundtrip (`B5` rotated xAOD read by OFF vs ON dumper)**: `015849` (`74` trk), `020012` `FASERNU-05` PixelPreshower (`53` trk), `022404` `FASERNU-05` PixelPreshower (`48` trk) — **`max|dx0|=max|dy0|=max|dz0|=max|dp0|=0.0`**, **`max|dExtrap| <= 3.98e-13 mm`** (double-precision machine epsilon).
  - **Headline physics comparison (`B0`, `B1`, `B4`, `B5`, and `B7` with MR B)**:

| Arm | 3-st Muons (`10k` ev) $\sigma$ / left`<0.5` / qmis (`>=1T`) | 4-st Muons (`4k` ev) $\sigma$ / qmis (`>=1T`) / IFT | Dark Photons (`8k` ev) $\sigma$ / left`<0.5` / qmis (`>=1T`) / POCA | 2-Track Overlay (`110,875` ev) global / 16 mm crater |
| --- | --- | --- | --- | --- |
| **`B0`** (`master` OFF) | `0.0823` / `5.21%` / `2.99%` (`7.41%`) | `0.0627` / `1.32%` (`2.32%`) / `91.67%` | `0.3502` / `39.56%` / `10.73%` (`17.75%`) / `5,717` | `91.61%` / `92.68%` |
| **`B1`** (`!529` ON) | `0.1846` / `10.07%` / `4.33%` (`13.02%`) | `0.0540` / `0.92%` (`2.22%`) / `91.81%` | `0.4295` / `33.10%` / `13.30%` (`19.93%`) / **`86`** | **`0.00%` / `0.00%`** |
| **`B4`** (MR A OFF) | `0.0823` / `5.21%` / `2.99%` (`7.41%`) | `0.0627` / `1.32%` (`2.32%`) / `91.67%` | `0.3775` / `39.56%` / `10.73%` (`17.75%`) / `5,695` | `91.61%` / `92.68%` |
| **`B5`** (**MR A ON**) | **`0.0614` / `1.93%` / `0.99%` (`1.99%`)** | **`0.0413` / `0.40%` (`0.93%`) / `91.94%`** | **`0.1634` / `11.97%` / `3.12%` (`4.70%`) / `6,062`** | **`92.53%` / `93.55%`** |
| **`B7`** (MR A+B ON) | `0.0619` / `1.35%` / `0.92%` (`1.69%`) | `0.0424` / `0.31%` (`0.35%`) / `92.00%` | `0.1595` / `11.42%` / `3.01%` (`4.70%`) / `6,122` | `92.86%` / `93.75%` |

---

## 6. Backward Compatibility

- **Default behavior (`--rotateACTS` OFF)**: `TrackingGeometry.ActsGeometryRotation` defaults to `False`. In this mode, `FaserActsGeometryContext::transformation()` is `Identity`, `TransformingJsonMaterialDecorator` leaves unrotated material maps untouched, `CurvilinearCovarianceTransforms` reduces to exact identity ($J_{\text{ang}} = I_2$), and all seed covariances (`sigma_phi = 3.3e-2`, `covLoc0/1`), `KalmanFitterTool` scaling, and `writeMeasurements = False` match `master` (`43dc6000`).
- **Explicit note on `shouldEnableLoopProtection()` in `FaserActsExtrapolationTool.cxx`**: On `master`, `options.loopProtection` compared `startParameters.transverseMomentum()` (transverse to global $+z$) against `m_ptLoopers` (`300 MeV`), which depended on the coordinate frame and could trigger loop protection on GeV forward tracks. MR A replaces this with frame-invariant `shouldEnableLoopProtection()` comparing $|\mathbf{p} \times \hat{\mathbf{b}}_{\text{dipole}}|$ (momentum perpendicular to the dipole field along $+x_F$, or to `ConstantFieldVector`) against `m_ptLoopers`. This applies consistently in both `--rotateACTS` OFF and ON modes so extrapolation behavior is physically invariant across frames.
- **Persistent EDM / xAOD compatibility**: Because Option A keeps persisted `Trk::Track` objects in the GeoModel frame, xAOD files produced with `--rotateACTS` ON can be read seamlessly by downstream `NtupleDumper` jobs running with `--rotateACTS` OFF or ON, and vice versa.
- **Configuration compatibility**: Registering `TrackingGeometry.ActsGeometryRotation` in `AllConfigFlags` restores compatibility for all jobs that do not invoke `faser_reco.py`.

---

## 7. Remaining Limitations

1. **Geometry-epoch material map GID remapping (`FASERNU-05` / 24-surface `FASERNU-04`)**: `TransformingJsonMaterialDecorator` in this MR matches surfaces by existing `GeometryIdentifier` (and logs a warning if `decoratedSurfaceCount() < 9`). Cross-epoch silicon GID handling and the fixed material-mapping toolchain for publishing epoch-specific maps to CVMFS DBRelease are handled in **MR C (`review/material-map`)**.
2. **Pre-existing tracking/seeding/writer defects**: Independent defects present on `master` (double diagonal covariance inflation in `KalmanFitterTool`, swapped seed `covLoc0/1`, `!530` IFT outlier cut, `CircleFitTrackSeedTool` MT static maps, full diagnostic writer fixes, and `faser_ntuple_maker.py:408 DoOverflowFilter`) are intentionally left out of MR A to preserve default zero-drift verification and are addressed in **MR B1/B2/B3**.
3. **Optional kinematic seed tuning**: This MR uses zero-tuning equatorial isotropic `sigma_phi = sigma_theta = 2.9e-4 rad` under `--rotateACTS`. Tighter anisotropic `sigma_phi = 1e-4 rad` paired with local-tangent angle estimation (`UseLocalTangent`) and effective dipole field (`SeedBFieldTesla`) is kept opt-in in **MR D (`review/optional-features`)**.
