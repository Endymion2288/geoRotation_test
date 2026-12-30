# Merge Request Description: Core ACTS Geometry Rotation (`review/geometry-rotation-core`)

> **Merge topology**: This branch (`MR A`, HEAD `a44e6faa`) is stacked linearly on top of the exact 6-commit Draft `!529` prefix (`4af9b1df..da076044`, rebased onto `official/master` `43dc6000`) with 4 incremental commits (`C7..C10`, `6cea44b9..a44e6faa`). It has **0 merge conflicts** with prerequisite **`MR B0`** (`review/prereq-cli-safety`, `5420395e`; merged tree `dd277dd6e8f9`, forming `BASE_A` `0f6000ac`).
>
> It can be submitted either:
> - against **`!529` (`da076044`)** as a 4-commit follow-up (matching the `!533` workflow), or
> - against **`master` (`43dc6000`)** as a 10-commit replacement once `!529` is merged or superseded.
>
> **Recommended prerequisite**: Merge **`MR B0`** (`review/prereq-cli-safety`, `5420395e`) first (or alongside MR A) so native real-data `faser_ntuple_maker.py`, 4-station `merge` CLI wiring, `faser_reco.py` `args.cond` printing, and closed mutually exclusive CKF2 refit counters are in place on `master`.

---

## MR Title

`Complete ACTS geometry rotation support with Option II GeoModel Trk::Track persistence, Option 2B-Slim material coverage, and v1.0 extrapolation facade`

## Metadata

- **Source branch**: `review/geometry-rotation-core` (HEAD `a44e6faab4edf9f804d0c827e045b2fb084724f6`)
- **Base (`official/master`)**: `43dc6000bddc02c05a5526e468edddfbd5855d93`
- **Prerequisite MR (0 conflicts)**: `MR B0` `review/prereq-cli-safety` (`5420395eda416a479b501732b580c88f1b5e9292`, forming `BASE_A` `0f6000ac9d7decde29997e96379c8ebba39de212`)
- **Shared upstream prefix (`!529` / `!533`)**: `4af9b1df..da076044` (6 commits preserved verbatim with original authorship)
- **Incremental commits on `!529` (`C7..C10`)**: `6cea44b9..a44e6faa` (4 commits)
- **Diffstat vs Draft `!529` (`da076044..a44e6faa`)**: `51 files changed, +3,276 / -827` (net `+2,449`, **0 binary files**)
  - Production code `C7..C9` (`da076044..7fae79ff`): `42 files changed, +1,797 / -787` (net `+1,010`, `-91.0%` insertions vs local `!523` `92edaf0d`, `-59.3%` vs pushed `!523` `ebadaa49`)
  - Tests & docs `C10` (`7fae79ff..a44e6faa`): `10 files changed, +1,479 / -40`
- **Diffstat vs `master` (`43dc6000..a44e6faa`)**: `62 files changed, +3,870 / -802` (net `+3,068`, **0 binary files**)
- **`NtupleDumperAlg.cxx` delta**: `+65 / -144` (`-79` net lines vs `master`; `+111 / -300`, `-189` net lines vs Draft `!529`; `0` rotation references)
- **CTest suite**: `12/12` CTests PASS on `MR A` (`a44e6faa`); `13/13` CTests PASS on `BASE_A` (`0f6000ac`)

---

## 1. Motivation

In the unrotated ACTS global frame, forward FASER tracks propagate near the spherical coordinate pole ($\theta \approx 0$, along $+z_F$), where $\phi$ is ill-conditioned and small transverse deflections distort the $(\phi, \theta)$ covariance Jacobian. Rotating the internal ACTS global frame by $R_y(+\pi/2)$ — mapping $(x_A, y_A, z_A) = (z_F, y_F, -x_F)$ — places forward tracks on the spherical equator ($\theta_A \approx \pi/2$, $\phi_A \approx 0$).

Draft `!529` (incorporating `!533`) introduced `FaserActsGeometryContext` (`transformation()`, `beamAxis()`) and the `--rotateACTS` / `TrackingGeometry.ActsGeometryRotation` flag. This MR completes the core geometry-rotation contract on top of that exact `!529` prefix with three explicit design choices:

1. **Option II GeoModel `Trk::Track` persistence contract**: ACTS rotation remains strictly internal to ACTS. Persisted Athena `Trk::Track` objects (`Trk::CurvilinearParameters`, measurement positions, momentum, covariance) remain in the physical GeoModel frame regardless of `--rotateACTS`, with exact `!isRotated` bypass so default OFF-mode output is bit-for-bit identical to `master` (and `MR B0`).
2. **Option 2B-Slim in-memory material decoration**: Standard unrotated CVMFS `material-maps-alma9.json` is rotated in memory with an exact-GID z-guard, unique centered `approach==1` z-fallback, and mandatory per-station `approach==1` coverage audit — adding **0 binary `.json.gz` files** to Git while covering `FASERNU-04`, `FASERNU-05`, and `FASER-01`.
3. **Option 4C ABI-safe extrapolation facade**: Downstream consumers (`NtupleDumperAlg`, `PointOfClosestApproachSearchTool`) operate purely in GeoModel coordinates through non-virtual inline helpers on unchanged `IFaserActsExtrapolationTool` v1.0, requiring zero rotation branches in `NtupleDumperAlg.cxx`.

---

## 2. Key Technical Changes on Top of Draft `!529`

### 2.1 Flag Registration, B-Field Linear Rotation, and Unadapted-Tool Guards (`C7` `6cea44b9`)
- **Flag registration (`FaserActsGeometryConfigFlags.py`, `AllConfigFlags.py`, `ActsGeometryConfig.py`, `faser_reco.py`)**: Register `TrackingGeometry.ActsGeometryRotation` (default `False`) in `AllConfigFlags`, removing `ActsGeometryConfig.py`'s `RuntimeError` so non-`faser_reco` workflows (`FaserActsWriteTrackingGeometryConfigNew.py`, `faser_ntuple_maker.py`, material-mapping jobs) run without manual `addFlag`. Replace `!529`'s `addFlag` call in `faser_reco.py` with direct assignment (the `{args.config}` -> `{args.cond}` fix lives in prerequisite `MR B0`).
- **Magnetic field (`FASERMagneticFieldWrapper.h`)**: Rotate free B-field vectors using `.linear()` (preventing any translation leakage), compute gradients via `(linear * grad * linear.transpose()) * m_bFieldUnit`, fix `actsBField = actsBField *= m_bFieldUnit`, guard null `FaserFieldCacheCondObj`, and reject non-finite inputs/outputs.
- **Unadapted legacy tool guards**: Fail fast during `initialize()` if `geometryRotation()` is enabled on the 9 unadapted legacy tools (`ActsTrackSeedTool`, `ClusterTrackSeedTool`, `MultiTrackFinderTool`, `MyTrackSeedTool`, `ThreeStationTrackSeedTool`, `SegmentFitClusterTrackFinderTool`, `SegmentFitTrackFinderTool`, `TruthSeededTrackFinderTool`, `TruthTrackFinderTool`) rather than silently mixing frames; also close null-handle / failure-return paths in `FaserActsTrackingGeometryTool.cxx` and `FaserActsAlignmentCondAlg.cxx` (while reverting `!529`'s unused diffs in `TruthBasedInitialParameterTool.{h,cxx}` and uncompiled `FaserNominalAlignmentCondAlg.cxx` to `0` diff vs `master`).

### 2.2 Option 2B-Slim Material Decorator & Per-Station Coverage Audit (`C7` `6cea44b9`)
- In `!529`, loading CVMFS `material-maps-alma9.json` under `--rotateACTS` left surface material transforms unrotated. In addition, strict GID-only lookup silently missed 9/12 silicon planes on `FASERNU-05` (`vol=26/28/30` in Stations 1–3) and matched wrong stations on `FASER-01` (`vol=25/27` shifted by `-1200 mm`).
- `TransformingJsonMaterialDecorator.h` implements **Option 2B-Slim**:
  1. Rotates unrotated `BinnedSurfaceMaterial` transforms in memory via $T_A = T_{F \to A} \cdot T_F$ while preserving `splitFactor` and `mappingType`; remains idempotent on already-rotated JSON; rejects rotated maps in unrotated mode, column-major transposed $R^\top$ matrices, and non-empty `Volumes` in rotated mode.
  2. Guards exact-GID hits on centered active silicon `approach==1` planes with `|z_map - z_srf| <= 5.0 mm` (`kMaxApproach1ZMatchMm = 5.0`), rejecting wrong-station GID collisions (such as `FASER-01` `vol=25/27`).
  3. Falls back to unique centered `approach==1` GeoModel-z matching (within `<= 5.0 mm`) when GID volume numbering shifts across epochs (restoring `FASERNU-05` Stations 1–3 and `FASER-01` Stations 1–3).
  4. `FaserActsTrackingGeometrySvc.cxx` executes a mandatory per-station `approach==1` coverage audit after material loading and fails cleanly with `ATH_MSG_FATAL` / `StatusCode::FAILURE` if active silicon planes remain undecorated (for example on unsupported `FASER-TB01`).
- Verified directly against native ACTS surface material lookups (`material_v2.csv`): `FASERNU-04` `12/12`, `FASERNU-05` `12/12`, `FASER-01` `9/9` with `OFF == ON` (`max|dz| = 0.0 mm`, `max|dtX0| = 0.0`), and `FASER-TB01` clean `StatusCode::FAILURE`. **Zero binary `.json.gz` files are added to Git.**

### 2.3 Option II GeoModel Persistence & Option 4C ABI (`C8` `96f0ec50`)
- **Option II local-preserving covariance transform (`ActsInterop/CurvilinearCovarianceTransforms.h`, `CreateTrkTrackTool.cxx`, `KalmanFitterTool.{h,cxx}`, `FaserActsKalmanFilterAlg.cxx`)**:
  - Under rigid global rotation $T_S^{\text{active}} = R \cdot T_S^{\text{GeoModel}}$, a bound surface's local axes $(\hat{u}_S, \hat{v}_S)$ rotate rigidly with the surface, so surface-local coordinates $(l_0, l_1)$ are invariant under $R$.
  - `localPreservingActsToGeoModelCovariance` and `localPreservingGeoModelToActsCovariance` transform bound/curvilinear covariance between the rotated ACTS frame and the GeoModel `Trk::CurvilinearParameters` representation using the exact $SO(3)$ parallactic angular Jacobian while preserving local-frame structure, and include an exact `!isRotated` bypass so unrotated runs execute zero additional floating-point operations relative to `master`.
  - This guarantees **exact `0.0` bit-identical OFF-mode backward compatibility** across all `FASERNU-04` samples, preserves **100% compatibility with existing official `master` xAODs**, and achieves machine-precision cross-frame roundtrip (`<= 1.39e-12 mm` extrapolation, `<= 1.78e-13 mm` POCA vertex position).
  - `CreateTrkTrackTool.cxx` also fixes the `FitQualityOnSurface` heap leak and `<5`-hit unsigned `ndof` underflow.
- **Option 4C ABI (`IFaserActsExtrapolationTool.h`, `IFaserActsTrackingGeometrySvc.h`)**:
  - `IFaserActsExtrapolationTool::propagateToGeoModelPlane()` and `propagateToGeoModelZ()` are implemented as **non-virtual inline helpers** on unchanged `DeclareInterfaceID(IFaserActsExtrapolationTool, 1, 0)` (zero vtable shift for existing downstream binary consumers).
  - `IFaserActsTrackingGeometrySvc` is bumped to `DeclareInterfaceID(IFaserActsTrackingGeometrySvc, 1, 1)` with a non-pure default `virtual bool geometryRotation() const { return false; }` at the tail vtable slot.
- **Extrapolation, POCA vertexing, and `NtupleDumper` (`FaserActsExtrapolationTool.{h,cxx}`, `FaserActsExtrapolationAlg.cxx`, `PointOfClosestApproachSearchTool.{h,cxx}`, `NtupleDumperAlg.cxx`, `NtupleDumperConfig.py`, `faser_ntuple_maker.py`)**:
  - `FaserActsExtrapolationTool` uses sign-invariant navigation direction, rotates the constant `1_T` field direction cleanly, and applies a frame-invariant `shouldEnableLoopProtection()` check comparing $|\mathbf{p} \times \hat{\mathbf{b}}_{\text{dipole}}|$ against `m_ptLoopers` (preserving `master` behavior when unrotated).
  - `PointOfClosestApproachSearchTool` removes thread-unsafe `mutable` members, fixes `int z` stepping truncation and a `size() < 3` heap out-of-bounds loop, returns GeoModel-frame parameters through the facade, and enforces full 2x2 symmetric positive-definite validation via `isPositiveDefinite2x2` (checking finite entries, `c00 > 0`, `c11 > 0`, and `det = c00*c11 - c01^2 > 0`, rejecting indefinite matrices such as `[[1, 2], [2, 1]]`), while preserving `master`'s historical diagonal-weighting POCA formula (off-diagonal correlations remain neglected in the vertex weight).
  - `NtupleDumperAlg.cxx` removes all `!529` rotation branches (`+65 / -144` vs `master`, `0` rotation references) and calls `propagateToGeoModelZ` / `propagateToGeoModelPlane` directly across `VetoNu`, `Veto1`, `Veto2`, `Trig`, `FASERNU-05` `PixelLayer` / `PreshowerScint`, `Preshower1/2`, and `Calo`. `NtupleDumperConfig.py` wires `VertexingTool` to the configured `TrackingGeometryTool` and `ExtrapolationTool`; `faser_ntuple_maker.py` exposes `--rotateACTS` (default `False`).

### 2.4 Equatorial Rotated `covPhi`, Seed Surface, & Alignment Guard (`C9` `7fae79ff`)
- **Seed covariance (`CKF2Config.py`, `TI12CKF2Config.py`)**:
  - With default `initial_variance_inflation = [100, 100, 100, 100, 1000]`:
    - When `ActsGeometryRotation = False` (OFF): pre-inflation `sigma_phi = 3.3e-2 rad` (`1.089e-3 rad^2`), giving post-inflation **`covPhi = 0.1089 rad^2`** (matching `master`).
    - When `ActsGeometryRotation = True` (ON): pre-inflation `sigma_phi = sigma_theta = 2.9e-4 rad` (`8.41e-8 rad^2`), giving post-inflation **`covPhi = 8.41e-6 rad^2`** (the isotropic equatorial equivalent, eliminating the `~114x` over-widened azimuthal window that caused `!529`'s 2-track crosstalk loss).
  - `MR A` intentionally keeps `master`'s `covLoc0` / `covLoc1` ordering (`sigma_loc1 = 0.9 mm`, `sigma_loc0 = 0.019 mm` pre-inflation -> post-inflation `covLoc0 = 81.0 mm^2`, `covLoc1 = 0.0361 mm^2`, effective `sigma_loc0/1 = 9.0 / 0.19 mm`) so the `B5 vs B4` comparison isolates geometry rotation + equatorial `covPhi`.
  - Note: `!529`'s `writeMeasurements = True` on `TrajectorySummaryWriterTool` in `CKF2Config.py` remains inherited and is inert under default `noDiagnostics = True`.
- **Seed surface & alignment guard (`CircleFitTrackSeedTool.cxx`, `RootAlignmentDerivativesWriterTool.cxx`, `CKF2Alignment.py`)**:
  - Constructs `CircleFitTrackSeedTool::m_initialSurface` via `FaserActs::makeTargetPlaneSurface(origin, fgctx.transformation())`.
  - Fails fast in `RootAlignmentDerivativesWriterTool::initialize()` (and raises `ValueError` in `CKF2Alignment.py`) if `ActsGeometryRotation = True`, since alignment-derivative extraction remains unrotated-only.

---

## 3. Commit-by-Commit Summary

### Upstream `!529` / `!533` Prefix (Preserved Verbatim)
- `C1` `4af9b1df` (Saimeng Zhang): `Implement ACTS geometry rotation from z to x`
- `C2` `af75819f` (Pawan Johnson): `Add flag clean up MagneticFieldWrapper`
- `C3` `39b9a80e` (Pawan Johnson): `Clean up Geometry Builder`
- `C4` `f4fb53f4` (Pawan Johnson): `Cleanup Geometry`
- `C5` `760078ef` (Pawan Johnson): `Add Argument to faser_reco`
- `C6` `da076044` (Andrea Coccaro): `Test ACTS geometry with rotation off and on`

### Incremental Core Commits (`C7..C10`)
- **`C7` `6cea44b9`**: `Register ActsGeometryRotation flag, add Option 2B-Slim material coverage, bump TrackingGeometrySvc ABI, and guard unadapted tools`
- **`C8` `96f0ec50`**: `Implement Option II GeoModel persistence contract, v1.0 non-virtual extrapolation facade, and frame-safe POCA/NtupleDumper/ExtrapolationAlg`
- **`C9` `7fae79ff`**: `Use equatorial rotated covPhi, rotate CircleFitTrackSeedTool initialSurface, and align CKF2Alignment with rotation guard`
- **`C10` `a44e6faa`**: `Add upgraded fail-closed frame, material, POCA roundtrip, and reconstruction CTests and update rotation docs`

---

## 4. Scope & Intentional Exclusions

To keep this MR strictly focused on core geometry rotation, all orthogonal work is separated into independent zero-conflict branches:

- **MR B0 (`review/prereq-cli-safety`, `5420395e`, base `master`)**: Real-data `DoOverflowFilter` fix, 4-station `merge` CLI fix, `faser_reco.py` `args.cond` fix, `Measurement.h` by-value calibrator, `OverlayRDO` / `SelectRDO` / `FaserActsLayerBuilder` / `KalmanFitterTool` null guards, and closed mutually exclusive CKF2 refit counters.
- **MR B3 (`review/tracking-bugfix-writers`, `5e9777c8`, base `BASE_A`)**: Diagnostic writers safety, branch-length sync, `TruthPDGHelpers`, alignment-derivative safety/180-deg flip fixes (unrotated-only), and rotated-frame GeoModel `pT`/`eta` in the other 3 writers.
- **MR B2 (`review/tracking-bugfix-seeding`, `6127061e`, base `MR B3`)**: `CircleFitTrackSeedTool` / `CKF2` AthenaMT safety, numerical hardening, post-validation station fallback, and `MinNumberMeasurements` `<=` pruning.
- **MR B1 (`review/tracking-bugfix-fitter`, `d7e13cca`, base `MR B2`)**: 4-station IFT `station == 0` and pre-update innovation $\chi^2$ outlier fixes, plus rotation-gated `FullMatrixSeedInflation`, `RefitTransportMode=2`, and `covLoc0/1=(0.0361, 81.0)`.
- **MR C1 (`review/material-map-mapping`, `cf4cf105`, base `BASE_A`)** and **MR C2 (`review/material-map-geometry`, `f7b2d67e`, base `BASE_A`)**: ACTS v32 material-mapping toolchain / JSON normalization and 4-approach-surface passive geometry overlap fixes.
- **MR D (`review/optional-features`, `74a3e030`, base `MR B1`)**: Opt-in `UseLocalTangent`, `SeedBFieldTesla`, anisotropic `covPhi`, and `IsolateCandidateSmoothing` (all OFF by default).

---

## 5. Validation

### 5.1 Build, CTest, and Merge Verification
- **CTests on `MR A` (`a44e6faa`)**: **`12/12` PASS** (`verify_rc=0`), including:
  - `FaserActsGeometry_FaserActsGeometryBoundary_test_ctest` and `FaserActsGeometry_FaserActsGeometryBoundaryRotated_test_ctest`
  - `FaserActsGeometry_FaserActsFrameTransforms_test_ctest` (Option II covariance roundtrip, B-field linear transform, `isPositiveDefinite2x2` indefinite matrix rejection, Option 2B-Slim decorator guards)
  - `FaserActsGeometry_FaserActsGeometryMultiEpochMaterial_test_ctest` (`FASERNU-04 12/12`, `FASERNU-05 12/12`, `FASER-01 9/9` OFF == ON `max|dz|=0`, `max|dtX0|=0`)
  - `NtupleDumper_NtupleFrameRoundtrip_test_ctest` and `NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest` (both `reco_off` and `reco_on` directions with valid 2-track POCA vertices, `max cross-frame diff <= 2.29e-10`)
  - All 6 `Reconstruction_ProdReco*` tests including `Reconstruction_ProdRecoPilotTracksRotated_ctest`
- **CTests on `BASE_A` (`0f6000ac` = `MR B0 + MR A`)**: **`13/13` PASS** (`verify_rc=0`, adding `NtupleDumper_FaserNtupleMakerCLI_test_ctest`).
- **Zero-conflict check**: `git merge-tree --write-tree` verified **0 conflicts** for `MR B0 x !529` (`79e831fce3be`) and `MR B0 x MR A` (`dd277dd6e8f9`); `0` binary files; `git apply --check --whitespace=error` clean on all new commits (`C7..C10`).

### 5.2 Phase F-v2 HTCondor Physics & Backward-Compatibility Validation (`248/248` Part 2 Shards `status='ok'`, `strict_gates.passed = true`, `0` violations)

- **Strict OFF-mode zero-drift gate (`B4` `BASE_A` OFF vs `B0_prereq` `5420395e`) — EXACT `0.0` BIT-IDENTICAL across all `FASERNU-04` samples**:
  - `mc_3st_muons` (`8,018` fwd / `8,132` bwd), `mc_4st_muons` (`3,109` fwd / `3,219` bwd / `3,309` merge), `mc_3st_dark_photon` (`11,941` fwd, `5,717` POCA / `11,148` bwd, `5,261` POCA), `mc_3st_hadronic_p5` (`2` fwd / `6` bwd), `P4` 2-track overlay (`110,875` events, `101,576` c2R), and `Run 015849` real data (`69` fwd / `77` merge): **`0` gained, `0` lost, `max|dp/p| = 0.0`, `max|dx| = 0.0 mm`, `0` charge flips, `0` POCA drift**.
  - **Documented intentional `FASERNU-05` real-data delta**: On 2025–2026 `FASERNU-05` runs (`020012` + `022404`), Option 2B-Slim restores the 9 missing silicon material surfaces (`3/12 -> 12/12`), increasing reconstructed events from **`97 -> 113`** (`+16` net: `17` gained, `1` lost; `020012`: `49 -> 56`, `022404`: `48 -> 57`; `96` common).
- **Cross-frame roundtrip (`B4` `reco_off` & `B5` `reco_on`, plus `B6..B8`; `25/25` checks PASS)**:
  - Tested in both directions (`ntup OFF` vs `ntup ON`) on `110038_f00` (`s0`, `s1`) and real data (`015849`, `020012`, `022404`).
  - `max|dx0| = max|dy0| = max|dz0| = max|dp0| = 0.0`, `0` validity-mask mismatches, `max|dExtrap| <= 1.39e-12 mm` (`<= 4.26e-13 mm` on `B5`), `713–752` valid common POCA vertices per `110038_f00` shard on `B4`/`B5` (`713–768` across `B4..B8`), `max|dvtx_x| <= 1.78e-13 mm`, `max|dvtx_y| <= 4.26e-14 mm`, `max|dvtx_z| = 0.0 mm`, `max|dchi2| <= 9.10e-12`.
- **Headline physics comparison (`B5` MR A ON vs `B1` Draft `!529` ON, `B4` MR A OFF, and `B0` `master`)**:

| Arm | 3-st Muons fwd (`10k` ev) fid eff / $\sigma$ / left`<0.5` / qmis (`>=1T`) | 4-st Muons fwd (`4k` ev) fid eff / $\sigma$ / qmis (`>=1T`) / IFT | 4-st Muons merge (`4k` ev) fid eff / $\sigma$ / qmis (`>=1T`) | Dark Photons fwd (`8k` ev) fid eff / $\sigma$ / left`<0.5` / qmis (`>=1T`) / POCA | 2-Track Overlay (`110,875` ev) global / 16 mm crater / `<2 mm` |
| --- | --- | --- | --- | --- | --- |
| **`B0`** (`master` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `96.45%` / `0.0921` / `2.76%` (`6.42%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B0_prereq`** (`MR B0` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `95.88%` / `0.0661` / `1.03%` (`1.15%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B1`** (`!529` ON) | `93.73%` / `0.1908` / `10.07%` / `4.33%` (`13.02%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `96.31%` / `0.2032` / `4.96%` (`14.02%`) | `75.86%` / `0.4426` / `32.96%` / `13.19%` (`19.80%`) / `86` | `0.000%` / `0.00%` / `0.00%` |
| **`B4`** (`BASE_A` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `95.88%` / `0.0661` / `1.03%` (`1.15%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B5`** (**`BASE_A` ON**) | `94.14%` / `0.0674` / `1.93%` / `0.99%` (`1.99%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) / `91.93%` | `95.99%` / `0.0433` / `0.30%` (`0.46%`) | `77.64%` / `0.1762` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `92.528%` / `93.55%` / `86.92%` |

Paired `B5 vs B1` McNemar charge-ID tests confirm statistically significant gains across all samples: 3-st muons fwd `281` improved vs `9` degraded (`p = 3.66e-71`; `>= 1 TeV` `226/2`, `p = 1.21e-64`), 4-st muons fwd `21/2` (`p = 6.60e-5`), 4-st muons merge `161/6` (`p = 3.05e-40`), and dark photons fwd `1,245/132` (`p = 2.01e-227`), while restoring 2-track overlay from `0` to `102,590/110,875` (`92.528%`) and POCA from `86` to `6,067` and reducing ERROR logs from `307,936` to `7,342`.

---

## 6. Backward Compatibility & Remaining Limitations

- **Default OFF mode (`--rotateACTS` omitted)**: `TrackingGeometry.ActsGeometryRotation` defaults to `False`. Under Option II (`!isRotated` bypass), all `FASERNU-04` MC and real-data outputs are bit-for-bit identical (`0.0` drift) to `MR B0`, and existing official `master` xAOD files remain 100% readable by both OFF and ON `NtupleDumper` jobs.
- **`FASERNU-05` real data under OFF mode**: Option 2B-Slim intentionally fixes the pre-existing `3/12 -> 12/12` missing silicon material coverage on `FASERNU-05`, causing the documented `97 -> 113` (`+16`) reconstructed-event change on runs `020012` + `022404`.
- **POCA weighting approximation**: `PointOfClosestApproachSearchTool` enforces full 2x2 SPD validation (`isPositiveDefinite2x2`) on transverse covariance inputs, while retaining `master`'s diagonal-weighting POCA formula (off-diagonal correlations remain neglected in the vertex weight).
- **Deferred work**: Regenerating native epoch-specific material maps for CVMFS DBRelease and resolving passive scintillator overlaps are handled in `MR C1` / `MR C2`; tracking/seeding/writer/fitter bugfixes are handled in `MR B0` / `MR B3` / `MR B2` / `MR B1`; optional kinematic seed tuning and isolated smoothing are kept OFF-by-default in `MR D`.
