# Merge Request Description: Core ACTS Geometry Rotation (`review/geometry-rotation-core`)

> **Merge topology**: This branch (`MR A`, HEAD `e6134c62`) is stacked linearly on top of the exact 6-commit Draft `!529` prefix (`4af9b1df..da076044`, rebased onto `official/master` `43dc6000`) with 4 incremental commits (`C7..C10`, `5fcf7554..e6134c62`). It merges with **0 conflicts** against prerequisite **`MR B0`** (`review/prereq-cli-safety`, `432aae34`; merged tree `a82f1de2be8f`, forming `BASE_A` `3075acae`).
>
> It can target either:
> - **`!529` (`da076044`)** as a 4-commit follow-up (`C7..C10`), or
> - **`master` (`43dc6000`)** as a 10-commit replacement once `!529` is merged or superseded.
>
> **Recommended prerequisite**: Merge **`MR B0`** (`review/prereq-cli-safety`, `432aae34`) first so native real-data `faser_ntuple_maker.py`, 4-station `merge` CLI wiring, `faser_reco.py` `args.cond`, low-hit `nDoF`/purity/branch-sync fixes, Layer-1 writer safety, and 4-bucket CKF2 refit counters are already on `master`.

---

## MR Title

`Complete ACTS geometry rotation support with GeoModel Trk::Track persistence, in-memory material transform/audit, and ABI-safe extrapolation facade`

## Metadata

- **Source branch**: `review/geometry-rotation-core` (`e6134c62`)
- **Base (`official/master`)**: `43dc6000`
- **Prerequisite MR (0 conflicts)**: `MR B0` `review/prereq-cli-safety` (`432aae34`, merged into `BASE_A` `3075acae`)
- **Upstream `!529` / `!533` prefix**: `4af9b1df..da076044` (6 commits preserved verbatim with original authorship)
- **Incremental commits (`C7..C10`)**: `5fcf7554`, `47e43513`, `1b627b1b`, `e6134c62`
- **Diffstat vs `!529` (`da076044..e6134c62`)**: `4 commits, 65 files, +6,240 / -962` (net `+5,278`, `0` binaries)
  - Production code `C7..C9` (`da076044..1b627b1b`): `3 commits, 49 files, +2,326 / -921` (net `+1,405`, `-88.3%` insertions vs local `!523`, `-47.3%` vs pushed `!523`)
  - Tests & docs `C10` (`1b627b1b..e6134c62`): `1 commit, +3,914 / -41`
- **Diffstat vs `master` (`43dc6000..e6134c62`)**: `10 commits, 69 files, +6,831 / -934` (net `+5,897`, `0` binaries)
- **`NtupleDumperAlg.cxx` delta**: `+65 / -144` (`-79` net vs `master`; `+111 / -300`, `-189` net vs `!529`; `0` rotation branches)
- **CTest suite**: `15/15` PASS on `MR A` (`e6134c62`); `17/17` PASS on `BASE_A` (`3075acae`); `27/27` PASS on `validation/fullstack-v3` (`c1dbcfc9`)

---

## 1. Motivation

In the unrotated ACTS global frame, forward FASER tracks travel near the spherical coordinate pole ($\theta \approx 0$, along $+z_F$), where $\phi$ is ill-conditioned and small transverse deflections distort the $(\phi, \theta)$ covariance Jacobian. Rotating the internal ACTS global frame by $R_y(+\pi/2)$ — mapping $(x_A, y_A, z_A) = (z_F, y_F, -x_F)$ — moves forward tracks onto the spherical equator ($\theta_A \approx \pi/2$, $\phi_A \approx 0$).

Draft `!529` (incorporating `!533`) added `FaserActsGeometryContext` (`transformation()`, `beamAxis()`) and the `--rotateACTS` / `TrackingGeometry.ActsGeometryRotation` flag. This MR finishes the core rotation contract on top of `!529` with three design rules:

1. **GeoModel `Trk::Track` persistence (Option II)**: ACTS rotation stays internal to ACTS. Persisted `Trk::Track` objects keep GeoModel coordinates, momentum, and local-frame covariance regardless of `--rotateACTS`, with an exact `!isRotated` bypass for unrotated runs.
2. **In-memory material transformation and audit (Option 2B-Slim)**: Unrotated CVMFS `material-maps-alma9.json` is transformed in memory with active-silicon z-validation, passive-surface mismatch rejection, wafer-collision blocking, and a fail-closed per-station positive-thickness audit — adding `0` binary `.json.gz` files to Git while covering `FASERNU-04`, `FASERNU-05`, and `FASER-01`.
3. **ABI-safe GeoModel extrapolation facade (Option 4C)**: Downstream consumers (`NtupleDumperAlg`, `PointOfClosestApproachSearchTool`) use non-virtual inline GeoModel helpers on unchanged `IFaserActsExtrapolationTool` v1.0, removing all rotation branches from `NtupleDumperAlg.cxx`.

---

## 2. Key Technical Changes on Top of Draft `!529`

### 2.1 Flag Registration, B-Field Rotation, and Unadapted-Tool Guards (`C7` `5fcf7554`)
- **Flag registration (`FaserActsGeometryConfigFlags.py`, `AllConfigFlags.py`, `ActsGeometryConfig.py`, `faser_reco.py`)**: Register `TrackingGeometry.ActsGeometryRotation` (default `False`) in `AllConfigFlags` and remove `ActsGeometryConfig.py`'s `RuntimeError` so non-`faser_reco` workflows (`FaserActsWriteTrackingGeometryConfigNew.py`, `faser_ntuple_maker.py`, material-mapping scripts) run without manual `addFlag`.
- **Magnetic field (`FASERMagneticFieldWrapper.h`)**: Rotate B-field vectors via `.linear()` (preventing translation leakage), transform gradients via `(linear * grad * linear.transpose()) * m_bFieldUnit`, fix `actsBField = actsBField *= m_bFieldUnit`, guard null `FaserFieldCacheCondObj`, and reject non-finite inputs/outputs.
- **Unadapted tool guards**: Fail fast in `initialize()` if `geometryRotation()` is enabled on the 9 unadapted legacy tools (`ActsTrackSeedTool`, `ClusterTrackSeedTool`, `MultiTrackFinderTool`, `MyTrackSeedTool`, `ThreeStationTrackSeedTool`, `SegmentFitClusterTrackFinderTool`, `SegmentFitTrackFinderTool`, `TruthSeededTrackFinderTool`, `TruthTrackFinderTool`). Close null-handle / failure paths in `FaserActsTrackingGeometryTool.cxx` and `FaserActsAlignmentCondAlg.cxx`, and drop `!529`'s unused diffs in `TruthBasedInitialParameterTool.{h,cxx}` and uncompiled `FaserNominalAlignmentCondAlg.cxx`.

### 2.2 In-Memory Material Decoration & Hardened Audits (`C7` `5fcf7554`)
- In `!529`, loading CVMFS `material-maps-alma9.json` under `--rotateACTS` left surface material transforms unrotated, missed `9/12` silicon planes on `FASERNU-05` (`vol=26/28/30`), and matched wrong stations on `FASER-01` (`vol=25/27`).
- `TransformingJsonMaterialDecorator.h` and `FaserActsTrackingGeometrySvc.cxx` implement Option 2B-Slim with R4 hardening:
  1. Rotate unrotated `BinnedSurfaceMaterial` transforms in memory via $T_A = T_{F \to A} \cdot T_F$ preserving `splitFactor` and `mappingType`; remain idempotent on rotated JSON; reject rotated maps in unrotated mode, transposed column-major $R^\top$ matrices, duplicate GIDs, and non-empty `Volumes` in rotated mode.
  2. Block cross-geometry material attachment onto active silicon wafers (`sensitive != 0`, preventing `FASERNU-05` `vol=26/28|lay=2|sen=1` collisions) and reject mislocated passive surfaces whose map-vs-surface GeoModel `z` differs beyond tolerance (`4` all-zero passive entries on `FASERNU-04`: `vol=4, 7, 8, 10`, `dz = -21..-1604 mm`).
  3. Guard exact-GID active silicon `approach==1` matches with `|z_map - z_srf| <= 5.0 mm` and fall back to unique centered `approach==1` GeoModel-`z` matching when volume numbering shifts (`FASERNU-05`, `FASER-01`).
  4. Audit every expected active silicon `approach==1` plane after decoration for non-null material, positive-thickness bins (`positiveBins > 0`), and valid finite slabs, failing with `ATH_MSG_FATAL` / `StatusCode::FAILURE` on zeroed or missing planes.
- Native ACTS lookup verification (`material_v3.csv`): `FASERNU-03/04/CALONU` `12/12`, `FASERNU-05` `12/12`, `FASER-01` `9/9`, all `OFF == ON` (`max|raw - lookup X0| = 0.0`, `max|dtX0| = 0.0`, `wafer_attached_count = 0`). Negative probes (`r4_negative_probes.txt`) confirm fail-closed `rc=1` on zeroed active plane, missing active plane, duplicate GID, and `0` wafer attachments on injected `vol=26|lay=2|sen=1` collision.

### 2.3 GeoModel Persistence, Basis Helpers, Extrapolation Facade, and Layer-1 Safety (`C8` `47e43513`)
- **Option II persistence (`ActsInterop/CurvilinearCovarianceTransforms.h`, `CreateTrkTrackTool.cxx`, `KalmanFitterTool.{h,cxx}`, `FaserActsKalmanFilterAlg.cxx`)**:
  - Under rigid global rotation $T_S^{\text{active}} = R \cdot T_S^{\text{GeoModel}}$, a bound surface's local axes rotate rigidly with the surface, keeping `(loc0, loc1)` invariant on the same physical surface.
  - `localPreservingActsToGeoModelCovariance` and `localPreservingGeoModelToActsCovariance` apply the exact $SO(3)$ parallactic angular Jacobian and `MeV`/`GeV` scaling while keeping an exact `!isRotated` bypass.
  - `CreateTrkTrackTool.cxx` also fixes the `FitQualityOnSurface` leak and `<5`-hit unsigned `nDoF` underflow (`std::max(0, nMeasurements - 5)`).
- **ABI-safe facade (`IFaserActsExtrapolationTool.h`, `IFaserActsTrackingGeometrySvc.h`)**:
  - `propagateToGeoModelPlane()` and `propagateToGeoModelZ()` are non-virtual inline helpers on unchanged `IFaserActsExtrapolationTool` v1.0 (zero vtable shift).
  - `IFaserActsTrackingGeometrySvc` bumps to v1.1 with non-pure `virtual bool geometryRotation() const { return false; }` at the tail slot.
- **Extrapolation loop protection (`FaserActsExtrapolationTool.{h,cxx}`)**:
  - Uses sign-invariant navigation direction and clean constant-field rotation.
  - For loop protection (`shouldEnableLoopProtection()`): OFF (`!geometryRotation`) keeps upstream `master`'s `Acts::VectorHelpers::perp(mom)` fast-path bit-identically (live verified on `110038_f00:780` and `100047:1712` in `r1_r5_targeted_replays.json`), while ON computes physical $|\mathbf{p} \times \hat{\mathbf{b}}_{\text{dipole}}|$.
- **POCA vertexing & basis option (`PointOfClosestApproachSearchTool.{h,cxx}`)**:
  - Removes thread-unsafe `mutable` members, fixes `int z` truncation and `size() < 3` OOB access, validates transverse 2×2 covariances with `isPositiveDefinite2x2` (`c00 > 0`, `c11 > 0`, `det > 0`), and retains `master`'s diagonal-weighting POCA formula.
  - Exposes `UseOriginSurfaceBasis` (default `false` to preserve `0.0` `master` POCA parity on legacy `Trk::Track` inputs; `true` applies explicit origin-surface basis projection for tilted wafer / target-plane states).
- **`NtupleDumper` & Layer-1 writer parity (`NtupleDumperAlg.cxx`, `NtupleDumperConfig.py`, `faser_ntuple_maker.py`, `RootSeedWriteTool`, `RootTrajectorySummaryWriterTool`, `RootTrajectoryStatesWriterTool`)**:
  - `NtupleDumperAlg.cxx` removes all `!529` rotation branches (`0` rotation references) and routes all detector-plane extrapolations through `propagateToGeoModelZ/Plane`. `NtupleDumperConfig.py` wires `VertexingTool` to the configured `TrackingGeometryTool`/`ExtrapolationTool`; `faser_ntuple_maker.py` exposes `--rotateACTS` (default `False`).
  - Includes minimal Layer-1 safety guards in the 3 diagnostic writers (identical to `MR B0`, so `MR A` is safe standalone even if reviewed before `MR B3`).

### 2.4 Equatorial Rotated `covPhi`, Seed Surface, & Alignment Guard (`C9` `1b627b1b`)
- **Seed covariance (`CKF2Config.py`, `TI12CKF2Config.py`)**:
  - With default `initial_variance_inflation = [100, 100, 100, 100, 1000]`: OFF retains `master` `covPhi = 0.1089 rad^2` (`sigma_phi = 3.3e-2 rad` pre-inflation); ON sets isotropic equatorial `covPhi = 8.41e-6 rad^2` (`sigma_phi = sigma_theta = 2.9e-4 rad` pre-inflation), removing the `~114x` over-widened azimuthal window that broke 2-track reconstruction in `!529`.
  - `MR A` retains `master`'s `covLoc0/1 = (81.0, 0.0361) mm^2` ordering so `B5 vs B4` isolates rotation + equatorial `covPhi`.
- **Seed surface & alignment guard (`CircleFitTrackSeedTool.cxx`, `RootAlignmentDerivativesWriterTool.cxx`, `CKF2Alignment.py`)**:
  - Builds `CircleFitTrackSeedTool::m_initialSurface` via `FaserActs::makeTargetPlaneSurface(origin, fgctx.transformation())`.
  - Fails fast in `RootAlignmentDerivativesWriterTool::initialize()` and `CKF2Alignment.py` when `ActsGeometryRotation = True` (alignment extraction remains unrotated-only).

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
- **`C7` `5fcf7554`**: `Register ActsGeometryRotation flag, harden Option 2B-Slim material coverage/audit (R4), bump TrackingGeometrySvc ABI, and guard unadapted tools`
- **`C8` `47e43513`**: `Implement Option II GeoModel persistence contract, R2 origin-surface cov/POCA helpers, R5 OFF/ON loop protection, and R1/R3 Layer-1 safety parity`
- **`C9` `1b627b1b`**: `Use equatorial rotated covPhi, rotate CircleFitTrackSeedTool initialSurface, and align CKF2Alignment with rotation guard`
- **`C10` `e6134c62`**: `Add R2 StoreGate/basis, R3 writer safety, R4 negative material, R5 loop protection, and R6 /eos-free POCA CTests and update rotation docs`

---

## 4. Scope & Intentional Exclusions

Orthogonal work is kept in separate zero-conflict branches (documented in `08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md`):
- **MR B0 (`432aae34`, base `master`)**: Real-data `DoOverflowFilter`, 4-st `merge` CLI, `faser_reco` `args.cond`, R1 low-hit `nDoF`/purity/branch-sync, R3 Layer-1 writer guards, 4-bucket CKF2 refit counters, null/lifetime guards.
- **MR B3 (`d38b6be4`) -> MR B2 (`9665b214`) -> MR B1 (`1dfa6d01`)** (base `BASE_A`): Full diagnostic writer hardening & `TruthPDGHelpers`, `CircleFit`/`CKF2` MT safety & `MinNumberMeasurements <= 12`, and 4-st IFT/innovation outlier fixes + rotation-gated fitter defaults & direct-`Trk` wafer-surface refit.
- **MR C1 (`54bf3562`) & MR C2 (`3d562309`)** (base `BASE_A`, orthogonal): ACTS v32 material-map JSON normalization/validator and passive-overlap geometry fixes.
- **MR D (`5afc6279`, base `MR B1`)**: Opt-in `UseLocalTangent`, `SeedBFieldTesla`, anisotropic `covPhi`, and `IsolateCandidateSmoothing` (all default OFF).

---

## 5. Validation

### 5.1 CTests and Merge Matrix
- **`MR A` (`e6134c62`) — `15/15` CTests PASS** (no `/eos` dependency in default CI):
  1. `FaserActsGeometry_FaserActsGeometryBoundary_test_ctest`
  2. `FaserActsGeometry_FaserActsGeometryBoundaryRotated_test_ctest`
  3. `FaserActsGeometry_FaserActsFrameTransforms_test_ctest` (Option II covariance, B-field linear transform, `isPositiveDefinite2x2`, R4 decorator guards, R5 loop-protection OFF/ON)
  4. `FaserActsGeometry_FaserActsGeometryMultiEpochMaterial_test_ctest` (`FASERNU-04 12/12`, `FASERNU-05 12/12`, `FASER-01 9/9` OFF==ON `0.0` + R4 negative probes: zeroed active plane `ATH_MSG_FATAL` and `FASERNU-05` `vol=26|lay=2|sen=1` wafer block)
  5. `FaserActsVertexing_PocaAndCovarianceBasis_test_ctest` (tilted wafer / target-plane / curvilinear basis projection & POCA legacy vs `UseOriginSurfaceBasis`)
  6. `FaserActsVertexing_TrkTrackCovarianceStoreGate_test_ctest` (live StoreGate/POOL 5×5 covariance roundtrip: `9.02e-16` `reco_off`, `1.78e-15` `reco_on`, plus synthetic `UseOriginSurfaceBasis=false/true` checks)
  7. `NtupleDumper_NtupleFrameRoundtrip_test_ctest` (in-repo real data `007833`, OFF vs ON)
  8. `NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest` (**`/eos`-free**: synthesizes 2-track MC RDO from in-repo `100012` HITS via `--synthesize-poca-from-hits --hits-pair 0,12`, verifies valid POCA in both directions, max diff `5.46e-12` `reco_off` / `7.62e-12` `reco_on`; optional `-DFASER_ENABLE_EOS_TESTS=OFF` gates `NtupleFrameRoundtripPOCA_EOS_110038_test`)
  9. `Reconstruction_WriterLayer1Safety_test_ctest` (real-data clusters, missing `SiHit`, failed truth extrapolation)
  10–15. All 6 `Reconstruction_ProdReco*` tests (`TI12`, `TI12-02-2022`, `TI12-03-2022`, `TestBeam`, `PilotTracks`, `PilotTracksRotated`)
- **`BASE_A` (`3075acae`)**: `17/17` PASS (adds `FaserNtupleMakerCLI_test` and `NtupleDumper_LowHitPurityAndBranchSync_test`).
- **`validation/fullstack-v3` (`c1dbcfc9`, tree `8257c665bd11`)**: `27/27` PASS (`13/13` merge-tree checks verified `0` conflicts, `0` binaries; `git apply --check --whitespace=error` clean on all new commits `C7..C10`).

### 5.2 Phase F-v3 HTCondor Validation (`303/303` Shards `100%` SHA-Verified, `strict_gates.passed = true`, `0` Violations)

- **OFF-mode closure (`B4` `BASE_A` OFF vs `B0_prereq` `432aae34`)**:
  - **Exact `0.0` start kinematics & overlay + machine-epsilon extrap/POCA (`R10.1`)**: On all measured 3-station MC (`8,018` mu3 fwd, `8,132` bwd, `11,941` dark-photon fwd, `11,148` bwd, `2`/`6` hadronic P5) and 2-track overlay (`110,875` events, `101,576` c2R), start kinematics (`x0/y0/z0/p0/charge`), matched keys, POCA validity, and 2-track overlay (`110,875`) are exact `0.0` (`+0/-0`, `max|dp/p| = 0.0`, `poca_drifted = 0`), while extrapolated plane positions (`<= 9.95e-14 mm`) and POCA `x/y/chi2` (`dx/dy <= 4.26e-14 mm`, `dchi2 <= 1.82e-12`) agree at machine-epsilon floating-point precision (by contrast, `B0_prereq vs B0` non-merge, `B8_def vs B7`, `B8_smooth vs B8_def`, and `B8 vs B8_tancov` have `extrap = 0.0` and `poca_dchi2 = 0.0`).
  - **Intentional `FASERNU-05` real-data fix (`020012` + `022404`)**: Restoring silicon material coverage `3/12 -> 12/12` changes reconstructed forward tracks from **`98 -> 113`** (`97 -> 113` events, `+17/-1`, `96` common).
  - **Intentional `FASERNU-04` 4-station passive-surface guard**: On `st0 > 0` tracks traversing `z in [-1800.4, -1630.9] mm`, rejecting 4 mislocated all-zero passive map entries (`vol=4, 7, 8, 10`, `dz = -21..-1604 mm`) removes 4 bogus Navigator stops and shifts RK4 step boundaries by `median |dp/p| = 8.57e-8..2.74e-7`: `mc_4st_muons_merge` eff `95.88% -> 95.88%`, `sigG 0.0661 -> 0.0662`, `qmis 1.03% -> 1.06%` (`3,309` common `+0/-0`); `mc_4st_muons` fwd `3,108` common (`+0/-1`); bwd `3,219` common (`+0/-0`); Run `015849` `69` fwd / `77` merge (`+0/-0`). On `st0 == 0` fwd tracks (`161/161`), drift remains exact `0.0`.
- **Cross-frame roundtrip & covariance scope (`25/25` checks PASS across `B4..B8`)**:
  - Standard `PHYS` ntuples contain `0` covariance branches (`cov_status="not_in_ntuple"`), so the `25/25` Phase F-v3 roundtrips (`10` MC POCA + `15` real-data extrap-only) validate kinematics (`max|dx0| = max|dp0| = 0.0`), extrapolation (`max|dExtrap| <= 1.39e-12 mm`), and POCA (`max|dvtx_x| <= 1.78e-13 mm`, `max|dvtx_y| <= 4.26e-14 mm`, `max|dvtx_z| = 0.0 mm`, `max|dchi2| <= 9.09e-12`).
  - Full 5×5 covariance and tilted-wafer / `UseOriginSurfaceBasis` basis fidelity are validated directly at StoreGate/POOL level by `TrkTrackCovarianceStoreGate_test` (`9.02e-16` / `1.78e-15`) and `PocaAndCovarianceBasis_test`.
  - Default `NtupleDumper` extrapolation runs with material interaction disabled (`MaterialSource='COOL'` is not implemented in `NtupleDumper`), while `faser_reco` and the POCA roundtrip tests explicitly load CVMFS `material-maps-alma9.json`.
- **Headline physics table (`phase_f_v3_core` + `phase_f_v3_b1ift`)**:

| Arm | 3-st Muons fwd (`10k` ev) fid eff / $\sigma_G$ / left`<0.5` / qmis (`>=1T`) | 4-st Muons fwd (`4k` ev) fid eff / $\sigma_G$ / qmis (`>=1T`) / IFT | 4-st Muons merge (`4k` ev) fid eff / $\sigma_G$ / qmis (`>=1T`) | Dark Photons fwd (`8k` ev) fid eff / $\sigma_G$ / left`<0.5` / qmis (`>=1T`) / POCA | 2-Track Overlay (`110,875` ev) global / 16 mm / `<2 mm` |
| --- | --- | --- | --- | --- | --- |
| **`B0`** (`master` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `96.45%` / `0.0921` / `2.76%` (`6.42%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B0_prereq`** (`MR B0` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `95.88%` / `0.0661` / `1.03%` (`1.15%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B1`** (`!529` ON, no `B0`) | `93.73%` / `0.1908` / `10.07%` / `4.33%` (`13.02%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `96.31%` / `0.2032` / `4.96%` (`14.02%`) | `75.86%` / `0.4426` / `32.96%` / `13.19%` (`19.80%`) / `90` | `0.000%` / `0.00%` / `0.00%` |
| **`B1_ift`** (`!529+B0` ON, 4-st control) | — | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `94.12%` / `0.0624` / `0.77%` (`1.15%`) | — | — |
| **`B4`** (`BASE_A` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `95.88%` / `0.0662` / `1.06%` (`1.15%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B5`** (**`BASE_A` ON**) | `94.15%` / `0.0674` / `1.94%` / `0.99%` (`1.99%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) / `91.93%` | `95.99%` / `0.0434` / `0.30%` (`0.46%`) | `77.64%` / `0.1762` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `92.528%` / `93.55%` / `86.92%` |

- **4-station `merge` attribution across all three controls** (two-sided exact McNemar):
  - **`B5 vs B4` (MR A ON vs OFF, same IFT merge)**: `merge` eff `95.88% -> 95.99%` (`+22/-19`, `p = 0.755`, no significant eff gain), `sigG 0.0662 -> 0.0434`, `qmis 1.06% -> 0.30%` (`24/3`, `p = 4.92e-5`; `>=1 TeV` `6/0`, `p = 0.0313`, exact `0.03125`); `fwd` eff `+4.47 pp` (`90.18% -> 94.65%`, `p = 4.92e-24`), `qmis 1.32% -> 0.37%` (`29/3`, `p = 2.56e-6`).
  - **`B5 vs B1_ift` (MR A ON vs `!529+B0`, same IFT merge)**: `merge` eff `94.12% -> 95.99%` (`+62/-9`, `p = 7.34e-11`), `sigG 0.0624 -> 0.0434`, `qmis 0.77% -> 0.30%` (`19/2`, `p = 2.21e-4`; `>=1 TeV` `8/2`, `p = 0.109`); `fwd` eff `92.36% -> 94.65%` (`+77/-12`, `p = 9.04e-13`), `qmis 0.92% -> 0.37%` (`21/2`, `p = 6.60e-5`).
  - **Raw `B5 vs B1`**: `merge` `qmis 4.96% -> 0.30%` (`161/6`, `p = 3.05e-40`) additionally reflects `MR B0`'s IFT-container fix (`CKFTrackCollectionMergeWithoutIFT -> CKFTrackCollectionMerge`), so it is not attributable to `MR A` alone. On 3-station samples (`B5 vs B1`), MR A reduces 3-st muon `qmis` `281/9` (`p = 3.66e-71`; `>=1 TeV` `226/2`, `p = 1.21e-64`), dark-photon `qmis` `1,245/132` (`p = 2.01e-227`), restores POCA `90 -> 6,067` and overlay `0 -> 102,590/110,875`, and cuts ERROR logs from `308,100` to `7,342`.

---

## 6. Backward Compatibility & Limitations

- **Default OFF mode (`--rotateACTS` omitted)**: `ActsGeometryRotation` defaults to `False`. On measured 3-station MC and 2-track overlay (`110,875`), start kinematics (`x0/y0/z0/p0/charge`), matched keys, POCA validity, and overlay match `MR B0` to exact `0.0` (`+0/-0`, `max|dp/p| = 0.0`, `poca_drifted = 0`), with extrapolated plane positions (`<= 9.95e-14 mm`) and POCA `x/y/chi2` (`dx/dy <= 4.26e-14 mm`, `dchi2 <= 1.82e-12`) matching at machine-epsilon precision; `FASERNU-05` real data intentionally picks up the `3/12 -> 12/12` silicon material fix (`98 -> 113` fwd tracks), and `FASERNU-04` 4-station `st0 > 0` tracks show the `~1e-7` RK4 step-boundary shift from rejecting 4 mislocated all-zero passive map entries.
- **POCA weighting & basis**: `PointOfClosestApproachSearchTool` enforces `isPositiveDefinite2x2` while keeping `master`'s diagonal-weighting POCA formula and `UseOriginSurfaceBasis = False` by default for `0.0` `master` POCA parity.
- **Deferred work**: Regenerating epoch-specific maps for CVMFS DBRelease and passive overlap fixes live in `MR C1` / `MR C2`; tracking/writer/seeding/fitter fixes live in `MR B0` / `B3` / `B2` / `B1`; optional tuning stays OFF-by-default in `MR D`.
