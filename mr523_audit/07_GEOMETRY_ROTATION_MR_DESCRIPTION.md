# Merge Request Description: Core ACTS Geometry Rotation (`review/geometry-rotation-core`)

> **Merge topology & independence**: This branch (`MR A`, HEAD `3407af97`) is stacked linearly on top of the exact 6-commit Draft `!529` prefix (`4af9b1df..da076044`, rebased onto `official/master` `43dc6000`) with 4 incremental commits (`C7..C10`, `1991336e..3407af97`). **`MR A` is fully self-contained and independent of `MR B0`**: it carries both `CreateTrkTrackTool`'s `<5`-hit `nDoF` clamping and the matching `NtupleDumperAlg` R1 fix + `NtupleDumper_LowHitPurityAndBranchSync_test` (using identical hunks and `if(NOT TARGET NtupleDumperTestComponents)` in `CMakeLists.txt`). `MR A` (`3407af97`) and `MR B0` (`432aae34`) merge cleanly in **either order with 0 conflicts** (merged tree `895e37f124c5`, forming `BASE_A` `739978fe`, `17/17` CTests PASS).
>
> It can target either:
> - **`!529` (`da076044`)** as a 4-commit follow-up (`C7..C10`), or
> - **`master` (`43dc6000`)** as a 10-commit replacement once `!529` is merged or superseded.
>
> **Orthogonal Layer-1 companion (`MR B0`)**: `MR B0` (`review/prereq-cli-safety`, `432aae34`) can be merged before or after `MR A` with `0` conflicts; it separately delivers real-data `DoOverflowFilter` removal, 4-station `merge` CLI wiring, `faser_reco.py` `args.cond`, and 4-bucket CKF2 refit counters.

---

## MR Title

`Complete ACTS geometry rotation support with GeoModel Trk::Track persistence, in-memory material transform/audit, and ABI-safe extrapolation facade`

## Metadata

- **Source branch**: `review/geometry-rotation-core` (`3407af97`)
- **Base (`official/master`)**: `43dc6000`
- **Orthogonal Layer-1 MR (0 conflicts in either merge order)**: `MR B0` `review/prereq-cli-safety` (`432aae34`, merged tree `895e37f124c5` -> `BASE_A` `739978fe`)
- **Upstream `!529` / `!533` prefix**: `4af9b1df..da076044` (6 commits preserved verbatim with original authorship)
- **Incremental commits (`C7..C10`)**: `1991336e`, `f2d32cb3`, `79fa5866`, `3407af97`
- **Diffstat vs `!529` (`da076044..3407af97`)**: `4 commits, 69 files, +7,189 / -978` (net `+6,211`, `0` binaries)
  - Production code `C7..C9` (`da076044..79fa5866`): `3 commits, 49 files, +2,373 / -937` (net `+1,436`, `-88.1%` insertions vs local `!523`, `-46.3%` vs pushed `!523`)
  - Tests & docs `C10` (`79fa5866..3407af97`): `1 commit, 21 files, +4,816 / -41`
- **Diffstat vs `master` (`43dc6000..3407af97`)**: `10 commits, 73 files, +7,780 / -950` (net `+6,830`, `0` binaries)
- **`NtupleDumperAlg.cxx` delta**: `+100 / -160` (`-60` net vs `master`; `+146 / -316`, `-170` net vs `!529`; `0` rotation branches)
- **CTest suite**: `16/16` PASS on standalone `MR A` (`3407af97`); `17/17` PASS on `BASE_A` (`739978fe`); `27/27` PASS on `validation/fullstack-v3` (`e92eed79`); `289/289` PASS across all 13 active builds

---

## 1. Motivation

In the unrotated ACTS global frame, forward FASER tracks travel near the spherical coordinate pole ($\theta \approx 0$, along $+z_F$), where $\phi$ is ill-conditioned and small transverse deflections distort the $(\phi, \theta)$ covariance Jacobian. Rotating the internal ACTS global frame by $R_y(+\pi/2)$ — mapping $(x_A, y_A, z_A) = (z_F, y_F, -x_F)$ — moves forward tracks onto the spherical equator ($\theta_A \approx \pi/2$, $\phi_A \approx 0$).

Draft `!529` (incorporating `!533`) added `FaserActsGeometryContext` (`transformation()`, `beamAxis()`) and the `--rotateACTS` / `TrackingGeometry.ActsGeometryRotation` flag. This MR completes the core rotation contract on top of `!529` with three design rules:

1. **GeoModel `Trk::Track` persistence (Option II)**: ACTS rotation stays internal to ACTS. Persisted `Trk::Track` objects keep GeoModel coordinates, momentum, and local-frame covariance regardless of `--rotateACTS`, with an exact `!isRotated` bypass for unrotated runs.
2. **In-memory material transformation and audit (Option 2B-Slim)**: Unrotated CVMFS `material-maps-alma9.json` is transformed in memory with unified exact-GID and fallback silicon geometry checks, passive-surface mismatch rejection, wafer-collision blocking, and a fail-closed per-station positive-thickness audit — adding `0` binary `.json.gz` files to Git while covering `FASERNU-04`, `FASERNU-05`, and `FASER-01`.
3. **ABI-safe GeoModel extrapolation facade (Option 4C)**: Downstream consumers (`NtupleDumperAlg`, `PointOfClosestApproachSearchTool`) use non-virtual inline GeoModel helpers on unchanged `IFaserActsExtrapolationTool` v1.0, removing all rotation branches from `NtupleDumperAlg.cxx`.

---

## 2. Key Technical Changes on Top of Draft `!529`

### 2.1 Flag Registration, B-Field Rotation, and Unadapted-Tool Guards (`C7` `1991336e`)
- **Flag registration (`FaserActsGeometryConfigFlags.py`, `AllConfigFlags.py`, `ActsGeometryConfig.py`, `faser_reco.py`)**: Register `TrackingGeometry.ActsGeometryRotation` (default `False`) in `AllConfigFlags` and remove `ActsGeometryConfig.py`'s `RuntimeError` so non-`faser_reco` workflows (`FaserActsWriteTrackingGeometryConfigNew.py`, `faser_ntuple_maker.py`, material-mapping scripts) run without manual `addFlag`.
- **Magnetic field (`FASERMagneticFieldWrapper.h`)**: Rotate B-field vectors via `.linear()` (preventing translation leakage), transform gradients via `(linear * grad * linear.transpose()) * m_bFieldUnit`, fix `actsBField = actsBField *= m_bFieldUnit`, guard null `FaserFieldCacheCondObj`, and reject non-finite inputs/outputs.
- **Unadapted tool guards**: Fail fast in `initialize()` if `geometryRotation()` is enabled on the 9 unadapted legacy tools (`ActsTrackSeedTool`, `ClusterTrackSeedTool`, `MultiTrackFinderTool`, `MyTrackSeedTool`, `ThreeStationTrackSeedTool`, `SegmentFitClusterTrackFinderTool`, `SegmentFitTrackFinderTool`, `TruthSeededTrackFinderTool`, `TruthTrackFinderTool`). Close null-handle / failure paths in `FaserActsTrackingGeometryTool.cxx` and `FaserActsAlignmentCondAlg.cxx`, and drop `!529`'s unused diffs in `TruthBasedInitialParameterTool.{h,cxx}` and uncompiled `FaserNominalAlignmentCondAlg.cxx`.

### 2.2 In-Memory Material Decoration & Unified Silicon Validation (`C7` `1991336e`)
- In `!529`, loading CVMFS `material-maps-alma9.json` under `--rotateACTS` left surface material transforms unrotated, missed `9/12` silicon planes on `FASERNU-05` (`vol=26/28/30`), and matched wrong stations on `FASER-01` (`vol=25/27`).
- `TransformingJsonMaterialDecorator.h` and `FaserActsTrackingGeometrySvc.cxx` implement Option 2B-Slim with R4 / P1-2 hardening:
  1. Rotate unrotated `BinnedSurfaceMaterial` transforms in memory via $T_A = T_{F \to A} \cdot T_F$ preserving `splitFactor` and `mappingType`; remain idempotent on rotated JSON; reject rotated maps in unrotated mode, transposed column-major $R^\top$ matrices, duplicate GIDs, and non-empty `Volumes` in rotated mode.
  2. Block cross-geometry material attachment onto active silicon wafers (`sensitive != 0`, preventing `FASERNU-05` `vol=26/28|lay=2|sen=1` collisions) and reject mislocated passive surfaces whose map-vs-surface GeoModel `z` differs beyond tolerance (`4` all-zero passive entries on `FASERNU-04`: `(vol,lay,sen) = (4,1,1), (7,1,1), (8,2,1), (10,2,1)`, `dz = -21..-1604 mm`).
  3. **Unified exact-GID and fallback silicon validation (`P1-2`)**: Apply the same validity predicate to both exact-GID and cross-geometry fallback silicon `approach==1` planes — requiring finite centers, transverse centering `|x|, |y| <= 1.0 mm`, `|dz| <= 5.0 mm`, non-polar `PlaneSurface` binning (rejecting `DiscSurface` / polar binning and `ProtoSurfaceMaterial`), and explicit `HomogeneousSurfaceMaterial` support. Entries failing validation are rejected and excluded from fallback rather than silently attached.
  4. Audit every expected active silicon `approach==1` plane after decoration for non-null material, positive-thickness bins (`positiveBins > 0`), and valid finite slabs, failing closed with `ATH_MSG_FATAL` / `StatusCode::FAILURE` on missing, rejected, or zeroed planes.
- Native ACTS lookup verification (`material_v3.csv`): `FASERNU-03/04/CALONU` `12/12`, `FASERNU-05` `12/12`, `FASER-01` `9/9`, all `OFF == ON` (`max|raw - lookup X0| = 0.0`, `max|dtX0| = 0.0`, `wafer_attached_count = 0`).
- Fail-closed negative probes (`r4_negative_probes.txt`, `r3_mra_standalone_p1_1_p1_2.json`): `rc=1` on zeroed active plane, missing active plane, duplicate GID, and the `+250 mm` x-shifted `vol=25|lay=2|apr=1` map (`11/12` audited planes, `ATH_MSG_FATAL` in `FaserActsTrackingGeometrySvc`, also covered by `R4 neg3` in `FaserActsGeometryMultiEpochMaterial_test` and `Case N1..N5` in `FaserActsFrameTransforms_test`); `0` wafer attachments on injected `vol=26|lay=2|sen=1` collision.

### 2.3 GeoModel Persistence, Basis Helpers, Extrapolation Facade, and Standalone R1/R3 Safety (`C8` `f2d32cb3`)
- **Option II persistence (`ActsInterop/CurvilinearCovarianceTransforms.h`, `CreateTrkTrackTool.cxx`, `KalmanFitterTool.{h,cxx}`, `FaserActsKalmanFilterAlg.cxx`)**:
  - Under rigid global rotation $T_S^{\text{active}} = R \cdot T_S^{\text{GeoModel}}$, a bound surface's local axes rotate rigidly with the surface, keeping `(loc0, loc1)` invariant on the same physical surface.
  - `localPreservingActsToGeoModelCovariance` and `localPreservingGeoModelToActsCovariance` apply the exact $SO(3)$ parallactic angular Jacobian and `MeV`/`GeV` scaling while keeping an exact `!isRotated` bypass.
  - `CreateTrkTrackTool.cxx` fixes the `FitQualityOnSurface` leak and `<5`-hit unsigned `nDoF` underflow (`std::max(0, nMeasurements - 5)`).
- **ABI-safe facade (`IFaserActsExtrapolationTool.h`, `IFaserActsTrackingGeometrySvc.h`)**:
  - `propagateToGeoModelPlane()` and `propagateToGeoModelZ()` are non-virtual inline helpers on unchanged `IFaserActsExtrapolationTool` v1.0 (zero vtable shift).
  - `IFaserActsTrackingGeometrySvc` bumps to v1.1 with non-pure `virtual bool geometryRotation() const { return false; }` at the tail slot.
- **Extrapolation loop protection (`FaserActsExtrapolationTool.{h,cxx}`)**:
  - Uses sign-invariant navigation direction and clean constant-field rotation.
  - For loop protection (`shouldEnableLoopProtection()`): OFF (`!geometryRotation`) keeps upstream `master`'s `Acts::VectorHelpers::perp(mom)` fast-path bit-identically, while ON computes physical $|\mathbf{p} \times \hat{\mathbf{b}}_{\text{dipole}}|$.
- **POCA vertexing & basis option (`PointOfClosestApproachSearchTool.{h,cxx}`)**:
  - Removes thread-unsafe `mutable` members, fixes `int z` truncation and `size() < 3` OOB access, validates transverse 2×2 covariances with `isPositiveDefinite2x2` (`c00 > 0`, `c11 > 0`, `det > 0`), and retains `master`'s diagonal-weighting POCA formula.
  - Exposes `UseOriginSurfaceBasis` (default `false` to preserve `0.0` `master` POCA parity on legacy `Trk::Track` inputs; `true` applies explicit origin-surface basis projection for tilted wafer / target-plane states).
- **`NtupleDumper` R1 parity & Layer-1 writer safety (`NtupleDumperAlg.cxx`, `NtupleDumperConfig.py`, `faser_ntuple_maker.py`, `RootSeedWriteTool`, `RootTrajectorySummaryWriterTool`, `RootTrajectoryStatesWriterTool`)**:
  - `NtupleDumperAlg.cxx` removes all `!529` rotation branches (`0` rotation references), routes detector-plane extrapolations through `propagateToGeoModelZ/Plane`, and includes the complete R1 low-hit fix (direct `FaserSCT_ClusterOnTrack` measurement count matching `TrackTruthMatchingTool`, `m_DoF > 0` division guard, and post-filter `m_hitSet`/`m_nMeasurements` `push_back`). Live standalone `MR A` (`3407af97`) replays (`r3_mra_standalone_p1_1_p1_2.json`) verify `110038_f00:780` bwd cand 2 (`4` hits, `nDoF = 0`, `t_truthHitRatio = 3/4 = 0.75`), `100047:1712` bwd (`3` hits, `nDoF = 0`, `t_truthHitRatio = 1/3 = 0.333333`, OFF and ON), and `100047:1712` fwd (`longTracks = 0`, `0` mismatches across all 59 `Track_*` and 43 `t_*` vector branches).
  - `NtupleDumperConfig.py` wires `VertexingTool` to the configured `TrackingGeometryTool`/`ExtrapolationTool`; `faser_ntuple_maker.py` exposes `--rotateACTS` (default `False`).
  - Includes minimal Layer-1 safety guards in the 3 diagnostic writers (identical to `MR B0`, merging cleanly in either order).

### 2.4 Equatorial Rotated `covPhi`, Seed Surface, & Alignment Guard (`C9` `79fa5866`)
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
- **`C7` `1991336e`**: `Register ActsGeometryRotation flag, harden Option 2B-Slim material coverage/audit (R4/P1-2), bump TrackingGeometrySvc ABI, and guard unadapted tools`
- **`C8` `f2d32cb3`**: `Implement Option II GeoModel persistence contract, R2 origin-surface cov/POCA helpers, R5 OFF/ON loop protection, and full R1/R3 Layer-1 safety parity`
- **`C9` `79fa5866`**: `Use equatorial rotated covPhi, rotate CircleFitTrackSeedTool initialSurface, and align CKF2Alignment with rotation guard`
- **`C10` `3407af97`**: `Add R1 low-hit/branch-sync, R2 StoreGate/basis, R3 writer safety, R4/P1-2 negative material, R5 loop protection, and R6 /eos-free POCA CTests and update rotation docs`

---

## 4. Scope & Intentional Exclusions

Orthogonal work is kept in separate zero-conflict branches (documented in `08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md`):
- **MR B0 (`432aae34`, base `master`)**: Real-data `DoOverflowFilter`, 4-st `merge` CLI, `faser_reco` `args.cond`, R1 low-hit `nDoF`/purity/branch-sync (identical hunks to `MR A`, 0-conflict merge in either order), R3 Layer-1 writer guards, 4-bucket CKF2 refit counters, null/lifetime guards.
- **MR B3 (`77782ba2`) -> MR B2 (`d2f268ae`) -> MR B1 (`9fdbf53c`)** (base `BASE_A` `739978fe`): Full diagnostic writer hardening & `TruthPDGHelpers`, `CircleFit`/`CKF2` MT safety & `MinNumberMeasurements <= 12`, and 4-st IFT/innovation outlier fixes + rotation-gated fitter defaults & direct-`Trk` wafer-surface refit.
- **MR C1 (`8c44ff7f`) & MR C2 (`29849731`)** (base `BASE_A` `739978fe`, orthogonal): ACTS v32 material-map JSON normalization/validator and passive-overlap geometry fixes.
- **MR D (`172700e9`, base `MR B1` `9fdbf53c`)**: Opt-in `UseLocalTangent`, `SeedBFieldTesla`, anisotropic `covPhi`, and `IsolateCandidateSmoothing` (all default OFF).

---

## 5. Validation

### 5.1 CTests and Merge Matrix
- **Standalone `MR A` (`3407af97`) — `16/16` CTests PASS** (no `/eos` dependency in default CI):
  1. `FaserActsGeometry_FaserActsGeometryBoundary_test_ctest`
  2. `FaserActsGeometry_FaserActsGeometryBoundaryRotated_test_ctest`
  3. `FaserActsGeometry_FaserActsFrameTransforms_test_ctest` (Option II covariance, B-field linear transform, `isPositiveDefinite2x2`, R4 decorator guards, `P1-2` `Case N1..N5` exact-GID `+250 mm` x-shift / polar / `DiscSurface` / `HomogeneousSurfaceMaterial` / `ProtoSurfaceMaterial`, R5 loop-protection OFF/ON)
  4. `FaserActsGeometry_FaserActsGeometryMultiEpochMaterial_test_ctest` (`FASERNU-04 12/12`, `FASERNU-05 12/12`, `FASER-01 9/9` OFF==ON `0.0` + R4 negative probes: zeroed active plane `ATH_MSG_FATAL`, `FASERNU-05` `vol=26|lay=2|sen=1` wafer block, and `R4 neg3` `+250 mm` x-shifted `vol=25|lay=2|apr=1` fail-closed rejection)
  5. `FaserActsVertexing_PocaAndCovarianceBasis_test_ctest` (tilted wafer / target-plane / curvilinear basis projection & POCA legacy vs `UseOriginSurfaceBasis`)
  6. `FaserActsVertexing_TrkTrackCovarianceStoreGate_test_ctest` (Part B compares `3` POOL tracks per mode extrapolated to GeoModel `z = -500 mm`: 5×5 & 2×2 scaled covariance max diff `|a-b|/max(1,|a|,|b|) = 9.02e-16` `reco_off`, `1.78e-15` `reco_on`, plus synthetic `UseOriginSurfaceBasis=false/true` checks)
  7. `NtupleDumper_NtupleDumper_LowHitPurityAndBranchSync_test_ctest` (standalone `MR A` R1 low-hit `nDoF`, `t_truthHitRatio`, and `Track_*`/`t_*` vector length sync)
  8. `NtupleDumper_NtupleFrameRoundtrip_test_ctest` (in-repo real data `007833`, OFF vs ON)
  9. `NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest` (**`/eos`-free**: synthesizes 2-track MC RDO from in-repo `100012` HITS via `--synthesize-poca-from-hits --hits-pair 0,12`, verifies valid POCA in both directions, max diff `5.46e-12` `reco_off` / `7.62e-12` `reco_on`; optional `-DFASER_ENABLE_EOS_TESTS=OFF` gates `NtupleFrameRoundtripPOCA_EOS_110038_test`)
  10. `Reconstruction_WriterLayer1Safety_test_ctest` (real-data clusters, missing `SiHit`, failed truth extrapolation)
  11–16. All 6 `Reconstruction_ProdReco*` tests (`TI12`, `TI12-02-2022`, `TI12-03-2022`, `TestBeam`, `PilotTracks`, `PilotTracksRotated`)
- **`BASE_A` (`739978fe`)**: `17/17` PASS (adds `NtupleDumper_FaserNtupleMakerCLI_test` from `MR B0`).
- **`validation/fullstack-v3` (`e92eed79`, tree `ea5eb3d30545`)**: `27/27` PASS (`289/289` across all 13 active builds; `13/13` merge-tree checks verified `0` conflicts, `0` binaries; `git apply --check --whitespace=error` clean on all new commits `C7..C10`).

### 5.2 Phase F-v4 HTCondor Validation (`310/310` Shards `100%` SHA-Verified, `strict_gates.passed = true`, `0` Violations)

- **3-station & overlay OFF-mode closure (`B4` `BASE_A` OFF vs `B0_prereq` `432aae34`)**:
  - On all measured 3-station MC (`8,018` mu3 fwd, `8,132` bwd, `11,941` dark-photon fwd, `11,148` bwd, `2`/`6` hadronic P5) and 2-track overlay (`110,875` events, `101,576` c2R), start kinematics (`x0/y0/z0/p0/charge`), matched keys, POCA validity, and 2-track overlay are exact `0.0` (`+0/-0`, `max|dp/p| = 0.0`, `poca_drifted = 0`), while extrapolated plane positions (`<= 9.95e-14 mm`) and POCA `x/y/chi2` (`dx/dy <= 4.26e-14 mm`, `dchi2 <= 1.82e-12`) agree at machine-epsilon precision.
  - **Intentional `FASERNU-05` real-data fix (`020012` + `022404`)**: Restoring silicon material coverage `3/12 -> 12/12` changes reconstructed forward tracks from **`98 -> 113`** (`97 -> 113` events, `+17/-1`, `96` common).
- **4-station `FASERNU-04` OFF tail disclosure (`B4` vs `B0_prereq`) & 4,500-event aligned-material proof**:
  - Rejecting the 4 mislocated all-zero passive map entries on `FASERNU-04` (`(vol,lay,sen) = (4,1,1), (7,1,1), (8,2,1), (10,2,1)`, `dz = -21..-1604 mm`) shifts individual tracks in `B4 vs B0_prereq` as summarized across all 3 directions (`4,000` MC events, `purity >= 0.70`; directions share events and are not independent):

| Direction (`B4 vs B0_prereq`) | Common Matched | Gained / Lost | Median `|dp/p|` | Max `|dp/p|` | `>1%` / `>10%` | Charge Improved / Degraded | `st0 == 0` (6 MC shards) |
| --- | --: | :-: | --: | --: | :-: | :-: | --- |
| `fwd` | `3,108` | `+0 / -1` | `9.51e-8` | `65.59%` | `6 / 4` | `0 / 0` | `259/259` equal (`224` fiducial) |
| `bwd` | `3,219` | `+0 / -0` | `8.57e-8` | `86.97%` | `10 / 5` | `1 / 1` | `3/160` changed (`122` fid, max `2.88e-4`) |
| `merge` | `3,309` | `+0 / -0` | `9.45e-8` | `86.97%` | `9 / 5` | `0 / 1` | `1/66` changed (`49` fid, max `2.95e-5`) |

  - Zero Station-0 hits (`st0 == 0`) does not guarantee the trajectory never traversed the region, which explains the `3/160` `bwd` and `1/66` `merge` shifts. On Run `015849`, `69` fwd (`+0/-0`, med `2.74e-7`, max `2.16%`) and `77` merge (`+0/-0`, med `1.17e-7`, max `2.16%`) tracks are matched.
  - **Single-factor aligned-material control (`B4` vs `B0_prereq_aligned_mat`, `7` shards = `4,000` MC + `500` Run `015849` = `4,500` events)**: Running `B0_prereq` (`432aae34`) with `material-maps-alma9-no4passive.json` (identical to CVMFS except those 4 all-zero passive entries removed) produces **exact `0.0` start kinematics (`x0/y0/z0/p0`), `0` gained/lost, `0` charge flips, `0` extrap mask diffs (`max|dExtrap| <= 1.14e-13 mm`), and `0` POCA gained/lost/drifted** across all `3,108` fwd, `3,219` bwd, and `3,309` merge MC tracks as well as Run `015849` (`69/69` fwd and `77/77` merge). This proves the entire 4-station OFF tail comes solely from removing those 4 mislocated all-zero entries, with zero residual OFF drift in `MR A`.
- **Cross-frame roundtrip & covariance scope (`25/25` checks PASS across `B4..B8`)**:
  - Standard `PHYS` ntuples contain `0` covariance branches (`cov_status="not_in_ntuple"`), so the `25/25` Phase F-v4 roundtrips (`10` MC POCA + `15` real-data extrap-only) validate kinematics (`max|dx0| = max|dp0| = 0.0`), extrapolation (`max|dExtrap| <= 1.39e-12 mm`), and POCA (`max|dvtx_x| <= 1.78e-13 mm`, `max|dvtx_y| <= 4.26e-14 mm`, `max|dvtx_z| = 0.0 mm`, `max|dchi2| <= 9.09e-12`).
  - 5×5 and 2×2 covariance scaling parity (`9.02e-16` / `1.78e-15` on `3` POOL tracks extrapolated to `z = -500 mm`) and tilted-wafer / `UseOriginSurfaceBasis` projection are validated directly by `TrkTrackCovarianceStoreGate_test` and `PocaAndCovarianceBasis_test`.
  - Default `NtupleDumper` extrapolation runs with material interaction disabled (`MaterialSource='COOL'` is not implemented in `NtupleDumper`), while `faser_reco` and the POCA roundtrip tests explicitly load CVMFS `material-maps-alma9.json`.
- **Corrected `B1_ift` control (`phase_f_v4_b1ift`, `7` shards)**:
  - `B1_ift` (`!529 + B0` ON, `5d9e2b4d`) is read out with explicit rotation (`inject_b1_rot`, `ActsGeometryRotation = True`), verified exact `0.0` against `B1` on all `3,149` fwd + `3,040` bwd common tracks (`max|dx0|=max|dy0|=max|dz0|=max|dp/p|=0.0`) with `0.0%` all-sentinel extrapolations across all 7 shards (`rmax < 95 mm` fraction `70.5%–82.2%` MC, `47.4%–50.7%` real data).
- **Headline physics table (`phase_f_v4_core` + refreshed `B1_ift`)**:

| Arm | 3-st Muons fwd (`10k` ev) fid eff / $\sigma_G$ / left`<0.5` / qmis (`>=1T`) | 4-st Muons fwd (`4k` ev) fid eff / $\sigma_G$ / qmis (`>=1T`) / IFT | 4-st Muons merge (`4k` ev) fid eff / $\sigma_G$ / qmis (`>=1T`) | Dark Photons fwd (`8k` ev) fid eff / $\sigma_G$ / left`<0.5` / qmis (`>=1T`) / POCA | 2-Track Overlay (`110,875` ev) global / 16 mm / `<2 mm` |
| --- | --- | --- | --- | --- | --- |
| **`B0`** (`master` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `96.45%` / `0.0921` / `2.76%` (`6.42%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B0_prereq`** (`MR B0` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `95.88%` / `0.0661` / `1.03%` (`1.15%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B1`** (`!529` ON, no `B0`) | `93.73%` / `0.1908` / `10.07%` / `4.33%` (`13.02%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `96.31%` / `0.2032` / `4.96%` (`14.02%`) | `75.86%` / `0.4426` / `32.96%` / `13.19%` (`19.80%`) / `100` | `0.000%` / `0.00%` / `0.00%` |
| **`B1_ift`** (`!529+B0` ON, rotated readout) | — | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `94.12%` / `0.0624` / `0.77%` (`1.15%`) | — | — |
| **`B4`** (`BASE_A` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `95.88%` / `0.0662` / `1.06%` (`1.15%`) | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` |
| **`B5`** (**`BASE_A` ON**) | `94.15%` / `0.0674` / `1.94%` / `0.99%` (`1.99%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) / `91.93%` | `95.99%` / `0.0434` / `0.30%` (`0.46%`) | `77.64%` / `0.1762` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `92.528%` / `93.55%` / `86.92%` |

- **4-station attribution across all three controls** (two-sided exact McNemar):
  - **`B5 vs B4` (`MR A` ON vs OFF, same IFT merge)**: `merge` eff `95.88% -> 95.99%` (`+22/-19`, `p = 0.755`, no significant eff gain), `sigG 0.0662 -> 0.0434`, `qmis 1.06% -> 0.30%` (`24/3`, `p = 4.92e-5`; `>=1 TeV` `6/0`, `p = 0.0313`, exact `0.03125`); `fwd` eff `+4.47 pp` (`90.18% -> 94.65%`, `p = 4.92e-24`), `qmis 1.32% -> 0.37%` (`29/3`, `p = 2.56e-6`).
  - **`B5 vs B1_ift` (`MR A` ON vs corrected `!529+B0`, same IFT merge, `0` extrap mask diffs)**:
    - `fwd`: eff `92.36% -> 94.65%` (`+77/-12`, `p = 9.04e-13`), `sigG 0.0594 -> 0.0439`, `qmis 0.92% -> 0.37%` (`21/2`, `p = 6.60e-5`; `>=1 TeV` `2.22% -> 0.81%`, `14/2`, `p = 4.18e-3`).
    - `bwd`: eff `90.18% -> 94.65%` (`+134/-7`, `p = 1.43e-31`), `sigG 0.0633 -> 0.0422`, `qmis 0.72% -> 0.50%` (`14/3`, `p = 0.0127`; `>=1 TeV` `1.05% -> 0.92%`, `5/3`, `p = 0.727`).
    - `merge`: eff `94.12% -> 95.99%` (`+62/-9`, `p = 7.34e-11`), `sigG 0.0624 -> 0.0434`, `qmis 0.77% -> 0.30%` (`19/2`, `p = 2.21e-4`; `>=1 TeV` `1.15% -> 0.46%`, `8/2`, `p = 0.109`).
  - **Raw `B5 vs B1`**: `merge` `qmis 4.96% -> 0.30%` (`161/6`, `p = 3.05e-40`) additionally reflects `MR B0`'s IFT-container fix (`CKFTrackCollectionMergeWithoutIFT -> CKFTrackCollectionMerge`), so it is not attributable to `MR A` alone. On 3-station samples (`B5 vs B1`), `MR A` reduces 3-st muon `qmis` `281/9` (`p = 3.66e-71`; `>=1 TeV` `226/2`, `p = 1.21e-64`), dark-photon `qmis` `1,245/132` (`p = 2.01e-227`), restores POCA `100 -> 6,067` and overlay `0 -> 102,590/110,875`, and cuts ERROR logs from `308,221` to `7,342`.

---

## 6. Backward Compatibility & Limitations

- **Default OFF mode (`--rotateACTS` omitted)**: `ActsGeometryRotation` defaults to `False`. On measured 3-station MC and 2-track overlay (`110,875`), start kinematics (`x0/y0/z0/p0/charge`), matched keys, POCA validity, and overlay match `MR B0` to exact `0.0` (`+0/-0`, `max|dp/p| = 0.0`, `poca_drifted = 0`), with extrapolated plane positions (`<= 9.95e-14 mm`) and POCA `x/y/chi2` (`dx/dy <= 4.26e-14 mm`, `dchi2 <= 1.82e-12`) matching at machine-epsilon precision. On `FASERNU-05` real data, restoring `3/12 -> 12/12` silicon coverage changes forward tracks `98 -> 113`. On `FASERNU-04` 4-station data/MC, rejecting 4 mislocated all-zero passive entries causes the tail documented in §5.2; the aligned-material control (`B4 vs B0_prereq_aligned_mat`, `4,500` events) confirms exact `0.0` start kinematics, `0` charge flips, and `0` gained/lost tracks once those 4 entries are aligned.
- **POCA weighting & basis**: `PointOfClosestApproachSearchTool` enforces `isPositiveDefinite2x2` while keeping `master`'s diagonal-weighting POCA formula and `UseOriginSurfaceBasis = False` by default for `0.0` `master` POCA parity.
- **Deferred work**: Regenerating epoch-specific maps for CVMFS DBRelease and passive overlap fixes live in `MR C1` / `MR C2`; tracking/writer/seeding/fitter fixes live in `MR B0` / `B3` / `B2` / `B1`; optional tuning stays OFF-by-default in `MR D`.
