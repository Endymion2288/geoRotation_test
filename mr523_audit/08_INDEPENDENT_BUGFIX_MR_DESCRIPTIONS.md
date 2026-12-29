# Independent Tracking Bugfix Merge Request Descriptions

This document provides self-contained GitLab Merge Request descriptions for the three independent tracking bugfix branches split out of the ACTS geometry rotation effort (MR `!523`), plus two concise follow-up proposals for pre-existing upstream issues found during auditing that were intentionally kept out of `!523` scope.

All three bugfix branches (`review/tracking-bugfix-fitter`, `review/tracking-bugfix-seeding`, and `review/tracking-bugfix-writers`) are branched directly off `master` (`43dc6000bddc02c05a5526e468edddfbd5855d93`) with zero dependency on ACTS geometry rotation (`!529` / `review/geometry-rotation-core`) and zero cross-dependency on each other. They can be reviewed and merged independently in any order, or stacked linearly as `review/tracking-bugfixes` (`2835ca6f3b957d4fcb28cc7ba7fe67ac9e7dc4a2`, `39 files, +3,991 / -1,144`, `0` binaries).

---

## MR B1: `review/tracking-bugfix-fitter`

### Title
`Fix KalmanFitter double diagonal inflation, 4-station IFT outlier rejection, and swapped seed covLoc0/1`

### Metadata
- **Source branch**: `review/tracking-bugfix-fitter` (commit `c4526ccf2e3e805490c251d5845471bef77f2970`)
- **Target branch**: `master` (base `43dc6000bddc02c05a5526e468edddfbd5855d93`)
- **Diffstat**: `14 files changed, 1534 insertions(+), 309 deletions(-)` (0 binary files)

### Motivation / Problem Statement
Several independent defects in the ACTS Kalman refit and outlier-rejection path affect unrotated `master` as well as rotated geometries:

1. **Double diagonal covariance inflation in `KalmanFitterTool`**: `getParametersFromTrack()` scales only the diagonal entries of the input covariance by `SeedCovarianceScale` (default `10`), and `fit()` then scales the full matrix by `10` a second time. This applies a net `100x` scaling to diagonal elements versus `10x` to off-diagonals, artificially compressing the near-pole $(\phi, \theta)$ correlation by a factor of `10` and causing momentum/charge degradation in 4-station unrotated fits.
2. **Broken 4-station IFT exclusion and inactive outlier finder (`TrackFitterFunction`)**:
   - After `!530`, `FaserActsOutlierFinder::operator()` checks `z < -2000 mm` when `removeIFTClusters=true`, whereas the physical IFT layers sit around `z_F = -1860.15 mm`. As a result, `removeIFTClusters=true` (used e.g. for unbiased IFT residuals) fails to exclude IFT clusters.
   - `FaserActsOutlierFinder::operator()` reads `state.chi2()` before `GainMatrixUpdater` runs, when `state.chi2()` is still `0.0`, so the $\chi^2$ outlier cut is never triggered.
3. **Untransported target-plane shift and out-of-bounds IFT refit**: `KalmanFitterTool` shifts the target reference plane by `-10 mm` without transporting the seed state/covariance to that plane, and does not clamp the target coordinate to the confined tracking geometry (affecting 4-station tracks starting at Station 0). In addition, `CKF2` round-trips candidates through `Trk::Track` before refitting instead of refitting directly from the native ACTS `TrackProxy`.
4. **Dangling reference UB in `MeasurementCalibratorAdapter` (`ActsInterop/Measurement.h`)**: `m_calibrator` is stored as `const MeasurementCalibrator&`, while callers pass temporary `MeasurementCalibrator()` objects.
5. **Swapped seed local covariance defaults (`CKF2Config.py`, `TI12CKF2Config.py`, `CKF2Alignment.py`)**: `sigma_loc0` and `sigma_loc1` are inverted relative to the strip precision (`loc0`, `19 um` -> `sigma = 0.19 mm`) and coarse (`loc1`, `sigma = 9.0 mm`) axes on the seed target plane (`covLoc0/covLoc1 = 81.0 / 0.0361 mm^2` instead of `0.0361 / 81.0 mm^2`).

### Implementation Summary
- **`Tracking/Acts/ActsInterop/ActsInterop/Measurement.h`**: Store `MeasurementCalibrator m_calibrator` by value in `MeasurementCalibratorAdapter`, eliminating the dangling reference UB.
- **`Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsTrackTransport.h`** *(new, 256 lines)*: Add straight-line 6x6 bound-to-bound state and covariance transport (`transportBoundStateStraightLine`, `transportBoundCovarianceStraightLine`) and `Transform3`-parameterized `clampBeamCoordToConfinedGeometry` (no `bool rotated` coupling).
- **`Tracking/Acts/FaserActsKalmanFilter/src/TrackFinderFunction.h`**: Load Athena Eigen plugin headers (`EventPrimitives.h`, `GeoPrimitives.h`) before Eigen/ACTS headers to prevent include-order compilation issues.
- **`Tracking/Acts/FaserActsKalmanFilter/src/TrackFitterFunction.{h,cxx}`**: Inline `FaserActsOutlierFinder::operator()` in the header, remove the old 23-line `.cxx` definition, identify IFT hits via `FaserSCT_ID::station(id) == 0` (with a `z < -100 mm` fallback when `idHelper` is absent), decouple `excludeClusterByZ` from `excludedCluster`, and compute the pre-update innovation $\chi^2 = r^\top (V + H P H^\top)^{-1} r$ using `Acts::detail::radian_sym` for angular coordinates and `Eigen::LDLT` with singularity guards.
- **`Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterHelpers.h`** *(new, 47 lines)* & **`src/KalmanFitterTool.{h,cxx}`**: Replace the double diagonal inflation with a single full-matrix `cov *= scale` after target-plane transport and geometry clamping; add a native `TrackProxy` `fit()` overload and `minMeasurements()` accessor; wire `FaserSCT_ID` into all `FaserActsOutlierFinder` instances; guard against null cluster pointers.
- **`Tracking/Acts/FaserActsKalmanFilter/src/CKF2.cxx`**: Update the post-CKF refit loop to call the native `TrackProxy` `fit()` overload with a `minMeasurements()` guard and unified fallback handling.
- **`Tracking/Acts/FaserActsKalmanFilter/python/{CKF2Config.py,TI12CKF2Config.py,CKF2Alignment.py}`**: Fix the swapped `sigma_loc0` / `sigma_loc1` defaults (`0.19` and `9.0` mm, i.e. `covLoc0 = 0.0361`, `covLoc1 = 81.0`).
- **`Tracking/Acts/FaserActsKalmanFilter/{CMakeLists.txt,test/KalmanFitterCovarianceInflation_test.cxx}`**: Add unit tests covering ATLAS-to-ACTS covariance conversion, full-matrix vs diagonal inflation correlation preservation, 6x6 straight-line transport, confined-subvolume and rotated/translated clamping, 4-station `station == 0` IFT exclusion, 120-sigma innovation $\chi^2$ outlier rejection, and `MeasurementCalibratorAdapter` value lifetime.

### Scope, Dependencies & Reviewer-Friendly Split Option
- **Dependencies**: None beyond `master` (`43dc6000`). Contains zero ACTS geometry rotation symbols or config flags.
- **Touches**: 14 files across `ActsInterop`, `FaserActsGeometry`, and `FaserActsKalmanFilter`.
- **Optional split for faster review**: If maintainers prefer smaller diffs, this branch splits cleanly into:
  - **MR B1a (~150 lines core bugfix)**: single full-matrix `cov *= scale`, swapped `covLoc0/1` fix, `!530` IFT `station == 0` + innovation $\chi^2$ outlier finder, and `Measurement.h` by-value calibrator.
  - **MR B1b**: target-plane transport + native `TrackProxy` refit (optionally replacing the standalone straight-line transport helper with direct calls to `m_transportPropagator`).
- **Expected merge points**: `Measurement.h` is an identical 1-line fix alongside MR A; `KalmanFitterTool.cxx` and `CKF2Config.py`/`TI12CKF2Config.py`/`CKF2Alignment.py` merge cleanly with MR A; zero overlap with MR B2 or MR B3.

### Validation
- **Pre-compilation independent code review**: Passed (`0 BLOCKER / 0 MAJOR / 0 MINOR`).
- **Live overlay build & CTest (`builds/mrb_fitter`, `c4526ccf`)**: **PASS** — `total_build_install_s = 355s`, `VERIFY_OK=true` (`0` `/tmp` leaks), **`7/7` CTests PASS** (`223s`, including `KalmanFitterCovarianceInflation_test` and `ProdRecoPilotTracks`).
- **Measured physics impact** (on `mc24` single-muon & 4-station validation samples):
  - Replacing double diagonal inflation eliminated the unrotated `10–40 GeV` `4ST > 3ST` momentum resolution inversion (`U4/U3`: `1.094–1.235` -> `0.801–0.944`), reduced `>= 1 TeV` charge mis-ID by `7.64x` (`8.029%` -> `1.050%`), and reduced `[50, 100) GeV` 4-station unrotated charge mis-ID from `28/16,665` to `0/17,805`.
  - Native `TrackProxy` refit with target-plane transport achieved `0/37,469` refit fallbacks.
  - `MeasurementCalibratorAdapter` value ownership verified clean under ASan/UBSan (`-fsanitize-address-use-after-scope`).
- **Live Phase F HTCondor ablation (`279/279` shards `status='ok'`, `0` refit fallbacks)**:
  - **`A1` (MR B1 OFF) vs `B0` (`master` OFF)**: MR B1 alone captures virtually 100% of the OFF-mode tracking gains (`+46` 4-st muons; 3-st $\sigma$: `0.0823 -> 0.0666`, `left<0.5`: `5.21% -> 2.66%`, `qmis >= 1 TeV`: `7.41% -> 3.13%`; 4-st $\sigma$: `0.0627 -> 0.0481`, `qmis >= 1 TeV`: `2.32% -> 1.39%`; dark-photon `left<0.5`: `39.56% -> 30.18%`, `qmis >= 1 TeV`: `17.75% -> 15.41%`).
  - **`B7` (MR A+B ON) vs `B5` (MR A ON)**: adding MR B in the rotated frame yields `+15` 3-st muons (`left<0.5`: `1.93% -> 1.35%`, `qmis >= 1 TeV`: `1.99% -> 1.69%`), `+39` 4-st muons (`left<0.5`: `0.87% -> 0.61%`, **`qmis >= 1 TeV`: `0.93% -> 0.35%`**, 2.66x lower), dark-photon $\sigma$ `0.1634 -> 0.1595` (`left<0.5`: `11.97% -> 11.42%`, `qmis`: `3.12% -> 3.01%`), and 2-track overlay `+0.33 pp` (`92.53% -> 92.86%`, 16 mm crater `93.55% -> 93.75%`).

### Backward Compatibility
- No POOL/xAOD EDM or ntuple schema changes.
- Because this MR fixes active tracking bugs (double diagonal covariance inflation, broken IFT exclusion, inactive outlier rejection, and swapped `covLoc0/1`), reconstructed track parameters and momentum/charge performance intentionally improve relative to `master` on both 3-station and 4-station jobs.

### Remaining Limitations
- `KalmanFitterTool::fit(const Trk::Track*)` continues to assume GeoModel-frame `Trk::Track` inputs on unrotated `master`; rotated-frame input adaptation is handled in `review/geometry-rotation-core`.
- Default outlier threshold (`chi2Cut = 10000`) is intentionally left conservative so normal measurements are unaffected while gross outliers are rejected.

---

## MR B2: `review/tracking-bugfix-seeding`

### Title
`Fix CircleFitTrackSeedTool MT static crash, collinear NaN/loop bugs, CKF2 MinNumberMeasurements, and OverlayRDO null deref`

### Metadata
- **Source branch**: `review/tracking-bugfix-seeding` (commit `c18c6a53bfd3d63f0d97dda57e8e3f65d9290a74`)
- **Target branch**: `master` (base `43dc6000bddc02c05a5526e468edddfbd5855d93`)
- **Diffstat**: `11 files changed, 1076 insertions(+), 374 deletions(-)` (0 binary files)

### Motivation / Problem Statement
Several stability, thread-safety, and numerical defects exist in `CircleFitTrackSeedTool`, `CKF2`, and `OverlayRDO` on `master`:

1. **AthenaMT data races / crashes**:
   - `CircleFitTrackSeedTool` stores per-event `s_indexMap` and `s_spacePointMap` as mutable `static` members, causing cross-event state corruption and `SIGSEGV` under 4-thread AthenaMT.
   - `CKF2::TrackInfo` stores `nClusters` as a mutable `static size_t`, introducing another MT race inside `CKF2`.
2. **Numerical `NaN`s and strict-weak-ordering UB in seeding**:
   - Single-pass `CircleFit` loses precision and produces `NaN` radii/centers/`chi2` on near-collinear / multi-TeV tracks (750 `NaN`-`chi2` seeds observed in `mc24` `110051` dark-photon sample), violating strict weak ordering in `std::list::sort`.
   - `LinearFit` lacks zero-variance and near-vertical line guards.
   - `Seed::getY()` can evaluate `sqrt` of a negative discriminant when out of circle range, producing `NaN`.
   - Seed covariance properties (`covLoc0..covTime`, `std_cluster`) are not validated to be finite and strictly positive at `initialize()`, and `m_std_cluster` had a C++ default (`0.04`) inconsistent with the hardcoded `0.0231` variance used in `run()`.
3. **Greedy seed-deduplication infinite loop and sparse cluster indexing**:
   - When a seed has `>= 10` clusters with `<= 6` bits set, the greedy overlap removal loop can fail to pop the front element and spin indefinitely.
   - Unmapped or duplicate clusters can leave `indexMap` indices out of sync with dense measurement/cluster vectors.
4. **`CKF2` dead code, ignored `MinNumberMeasurements` property, and `NaN` `chi2` sorting**:
   - `CKF2` constructs an unused `m_fitter` member (`CKF2.{h,cxx}`).
   - `m_minNumberMeasurements` (default `12`) is declared as a property in `CKF2.h` but ignored in `CKF2.cxx`, where secondary-track pruning hardcodes `<= 12`.
   - `allTracks.sort` does not guard against `NaN`/`Inf` `chi2`.
5. **Unchecked `dynamic_cast` null dereference in `OverlayRDOAlg` and `SelectRDOAlg`**:
   - Both algorithms dereference `dynamic_cast<const Trk::CurvilinearParameters*>(oldState->trackParameters())` without checking for `nullptr`.

### Implementation Summary
- **`Tracking/Acts/FaserActsKalmanFilter/src/CircleFit.cxx`**: Add null/finite guards, two-pass centered `Cov_xy` variance calculation, `DET`/Newton iteration stability checks, and explicit `r == 0` return for collinear/degenerate triplets without `NaN`.
- **`Tracking/Acts/FaserActsKalmanFilter/src/LinearFit.h`**: Include `<Eigen/Eigenvalues>`, use `Eigen::Matrix2d`, mark helpers `inline`, and reject degenerate/zero-z-span/near-vertical inputs in `fitLineVsZ`.
- **`Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedHelpers.h`** *(new, 277 lines)*: Extract stateless helpers for covariance validation (`validateSeedCovariances`), out-of-range circle evaluation (`evaluateCircleY` / `circleOutOfRangePenalty`), strict-weak-ordering seed comparison (`seedRankLess`), dense index registration (`registerDenseMeasurementIndex`), unconditional-pop deduplication (`selectNonOverlappingSeeds`), and `fitSeedKinematics` with a unified `20 TeV` straight-line fallback preserving bend charge sign and an `isValid` gate. Contains no physics-tuning options (`UseLocalTangent` / `SeedBFieldTesla` remain out of this MR).
- **`Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.{h,cxx}`**: Remove mutable `static` maps in favor of event-local maps passed by reference; validate positive/finite seed covariances and `m_std_cluster` (aligned to default `0.0231` and used directly in `run()`) in `initialize()`; push `used_clusters` strictly after `DenseIndexOutcome::Inserted` to keep `used_clusters`, `measurements`, `sourceLinks`, and `clusterSet` synchronized; gate invalid seeds before sorting; guard unsigned `ndof` subtraction; `std::move` local event vectors into shared outputs; preserve the exact `43dc6000` 3-argument `Seed::get_params` signature for `RootSeedWriteTool` compatibility.
- **`Tracking/Acts/FaserActsKalmanFilter/src/CKF2.{h,cxx}`**: Remove unused `m_fitter` and mutable `static size_t TrackInfo::nClusters` (passing `nClusters` into `TrackInfo` with bounds checks); wire `m_minNumberMeasurements` into secondary-track pruning (`(p.nMeasurements <= minMeasurements) || ((p.clusterSet & selected.clusterSet).count() > 6)`) — preserving leading 2-station / 2021 Pilot Data primary tracks, while `<5`-hit unsigned `ndof` underflow protection is handled in `CreateTrkTrackTool`; guard `allTracks.sort` against non-finite `chi2`.
- **`Tracker/TrackerRecAlgs/OverlayRDO/src/{OverlayRDOAlg.cxx,SelectRDOAlg.cxx}`**: Replace unchecked `dynamic_cast` dereferences with null-safe `oldState->trackParameters() ? oldState->trackParameters()->clone() : nullptr`.
- **`Tracking/Acts/FaserActsKalmanFilter/{CMakeLists.txt,test/CircleFitTrackSeedFixes_test.cxx}`**: Add unit tests covering `FixGetYNaN`, strict-weak-ordering axioms, positive/negative curved seeds, collinear and `> 20 TeV` straight-line fallback sign/slope preservation, 1-station/degenerate rejections, dense indexing, overlap-deduplication termination, and positive covariance validation.

### Scope, Dependencies & Reviewer-Friendly Split Option
- **Dependencies**: None beyond `master` (`43dc6000`). Zero geometry-rotation coupling.
- **Touches**: 11 files across `FaserActsKalmanFilter` and `OverlayRDO`.
- **Optional split**: The 2-file `OverlayRDO` (`OverlayRDOAlg.cxx`, `SelectRDOAlg.cxx`) null-dereference guard is completely independent and can be split into a tiny standalone MR if reviewers prefer strict single-package scope.
- **Expected merge points**: Zero conflict with MR B1 or MR B3; contextual merge point with MR A at `Seed::get_params(fgctx, ...)`.

### Validation
- **Pre-compilation independent code review**: Passed Round 2 fresh review (`0 BLOCKER / 0 MAJOR / 0 MINOR`).
- **Live overlay build & CTest (`builds/mrb_seeding`, `c18c6a53`)**: **PASS** — `total_build_install_s = 655s`, `VERIFY_OK=true` (`0` `/tmp` leaks), **`7/7` CTests PASS** (`218s`, including `CircleFitTrackSeedFixes_test` and `ProdRecoPilotTracks`).
- **Measured stability impact**: Removing `CircleFitTrackSeedTool` mutable `static` maps eliminated the 4-thread AthenaMT `SIGSEGV` crash observed on `master`, and centered `CircleFit` + collinear fallback eliminated the 750 `NaN`-`chi2` seeds seen in `mc24` `110051`.
- **Live Phase F HTCondor validation (`B6`, `B7` on `mra_plus_mrb` `dd7f9ae8`, `15/15` CTest PASS, `279/279` shards `status='ok'`)**:
  - Zero crashes and `0/0/0` upstream CLI failures across all 31 shards in both `B6` (OFF) and `B7` (ON); combined with MR B1/B3 on top of MR A (`B7 vs B5`), achieves `+39` 4-st muons (`qmis >= 1 TeV`: `0.93% -> 0.35%`), `+0.33 pp` 2-track overlay efficiency (`92.53% -> 92.86%`, 16 mm crater `93.75%`, `<2 mm` `86.92% -> 88.87%`), and best overall angular resolution (`3-st 0.517/0.744 mrad`, `4-st 0.326/0.396 mrad`).

### Backward Compatibility
- No EDM or ntuple schema changes.
- Well-conditioned curved seeds retain identical physics behavior; degenerate/collinear seeds cleanly fall back to a finite straight-line estimate instead of producing `NaN` or invalid sort orderings, and `m_minNumberMeasurements` defaults to `12` (matching the prior hardcoded secondary-pruning threshold so 2-station / 2021 Pilot Data primary tracks are preserved).

### Remaining Limitations
- Optional physics-tuning enhancements (`UseLocalTangent`, effective dipole field `SeedBFieldTesla`) and `IsolateCandidateSmoothing` are intentionally excluded from this bugfix MR.
- A separate pre-existing AthenaMT `static` race in `TrackerSegmentFit/SegmentFitAlg` is tracked independently in Follow-up Proposal F1 below.

---

## MR B3: `review/tracking-bugfix-writers`

### Title
`Fix ACTS diagnostic writer crashes/units, alignment derivatives guard, and 4-station ntuple merge CLI`

### Metadata
- **Source branch**: `review/tracking-bugfix-writers` (commit `dd6557953c4341d2403d95cc74c5f5cee2118cc1`)
- **Target branch**: `master` (base `43dc6000bddc02c05a5526e468edddfbd5855d93`)
- **Diffstat**: `16 files changed, 1381 insertions(+), 461 deletions(-)` (0 binary files)

### Motivation / Problem Statement
Several memory-safety, real-data crash, unit-mismatch, and CLI bugs affect the ACTS diagnostic writers and `faser_ntuple_maker.py` on `master`:

1. **`RootTrajectoryStatesWriterTool` stack buffer overflow, unit mismatches, and `eUnbiased` algebra**:
   - `std::array<double, 3> rMax_fit` is indexed by `ipar` up to `eSize == 4` (`eUnbiased == 3`), causing a deterministic stack out-of-bounds write on every track state with unbiased parameters.
   - `initialize()` allocates `new TTree(...)` twice (leaking the first tree and ignoring `m_treeName`), and registers `Branch("chi2", &m_chi2)` twice.
   - `res_eQOP` / `pull_eQOP` subtract legacy `t_eQOP` in `MeV^-1` directly from ACTS `eBoundQOverP` in `GeV^-1` (off by `10^3`), and `res_eT` / `pull_eT` subtract `FaserSiHit::meanTime()` in `ns` directly from ACTS `eBoundTime` in `c*t [mm]` (off by `299.79 mm/ns`).
   - The `eUnbiased` Kalman downdate calls `.inverse()` on `H * C_smt * H^T - V` without checking symmetry or positive-definiteness of the smoothed residual covariance $R_s = V - H C_{\text{smt}} H^\top \succ 0$.
   - Multi-hit truth averaging uses `siHitMap.count(...)` (always `0` or `1` for `std::map`), dividing multi-hit sums by `1`, uses an incomplete PDG charge list, and leaves zero-length `SiHit` steps with bogus `phi = 0, theta = 0`.
   - Real-data runs (`!isMC`) skip pushing `m_err_*` / `m_res_*` / `m_pull_*` when parameters exist, desynchronizing vector branch lengths; `std::numeric_limits<int>::quiet_NaN()` evaluates to `0`, risking spurious `trackNumber == 0` matches in `siHitMap`.
2. **`RootTrajectorySummaryWriterTool` and `RootSeedWriteTool` real-data crashes and vector corruption**:
   - Both tools leave `m_outputFile` / `m_outputTree` uninitialized, omit `m_extrapolationTool.retrieve()`, dereference `*simData` unconditionally on real data (`!isMC`), and throw `std::runtime_error` when `counts > 1` hits from a particle contribute to a cluster.
   - `RootTrajectorySummaryWriterTool` leaks a duplicate `new TTree("tree", "tree")`, skips pushing truth/fit branches via `if (!truthParameters) continue;` (desynchronizing per-track vectors), lacks periodic `phi` wrapping, and uses unguarded `1 / sqrt(var)`.
   - `RootSeedWriteTool` dereferences `*siHitCollection` even when `!siHitCollection.isValid()`, fails to fill reconstructed `track_*` seed parameters on data or when truth extrapolation fails, never calls `m_t_p.clear()` / `m_t_pT.clear()` (accumulating across events), and writes warnings to `std::cerr`.
   - Both duplicate truth extrapolation with hardcoded `pdg_id > 0 ? -1 : 1` charge signs (wrong for pions/kaons/protons/hyperons) and fixed particle hypotheses.
3. **`RootAlignmentDerivativesWriterTool` invalid-state filtering and zero-momentum guards**:
   - `m_outputTree` is uninitialized and `m_extrapolationTool`/`m_thistSvc` are not explicitly retrieved in `initialize()`.
   - Inside the state loop, every valid smoothed state resets `save = true`, overwriting `save = false` set by an earlier state with out-of-range derivatives.
   - Non-finite (`NaN`) parameter derivatives bypass `fabs(...) > ...`, and the 12 alignment derivatives are never checked for propagation-failure sentinels (`-9999.` / `-99999.`).
   - `case 4` in `getDerivationOnParam` does not guard against zero `q/p` or `tmp_momentum +/- delta[4] == 0`, and the `par_qop` branch convention (differentiating w.r.t. signed momentum $p/q$ in GeV rather than $q/p$) is undocumented.
4. **`faser_ntuple_maker.py` 4-station merge and CLI bugs**:
   - `--useIFT --CKFTrackType merge` sets wrong kwarg names (`CKFTrackCollection*` instead of `MergeTracksAlg`'s `TrackCollectionForward`/`TrackCollectionBackward`/`MergeTrackCollection`), does not unpack `**merge_kwargs` into `MergeTrackCfg`, and points `NtupleDumperAlg` at `CKFTrackCollectionMergeWithoutIFT` instead of `CKFTrackCollectionMerge`.
   - `--overflowFilt` passes `DoOverflowFilter`, which was removed upstream in `NtupleDumperAlg` (causing an immediate `AttributeError` on real-data runs).
   - Line 225 prints a literal `"{args.path}"` due to a missing `f` prefix.

### Implementation Summary
- **`Tracking/Acts/TrackingTruthUtils/{TrackingTruthUtils/TruthPDGHelpers.h,CMakeLists.txt,test/TruthPDGHelpers_test.cxx}`**: Add shared `FaserActsKalman` helpers (`pdgToCharge`, `actsParticleHypothesis` with exact $K^\pm$/$\tau^\pm$ masses, `periodicPhiDiff`, `safeFloat`, `safeError`, `safePull`, `truthQopMeVToGeV`) and unit test (`146` lines).
- **`Tracking/Acts/FaserActsKalmanFilter/src/TruthExtrapolationHelpers.h`** *(new, 127 lines)*: Unify truth extrapolation for `RootTrajectorySummaryWriterTool` and `RootSeedWriteTool` using `TruthPDGHelpers.h`, `globalToLocal`, and `signedPlaneNavigationDirection`.
- **`Tracking/Acts/RootWriterTools/{RootWriterTools/TrajectoryStateHelpers.h,RootWriterTools/RootTrajectoryStatesWriterTool.h,src/RootTrajectoryStatesWriterTool.cxx,CMakeLists.txt,test/RootTrajectoryStatesWriter_test.cxx}`**: Fix `rMax_fit[eSize]`, duplicate `new TTree`, duplicate `"chi2"` branch, null guards, `-9`/`-1` integer sentinels, multi-hit `hitIt->second.size()` & zero-length `SiHit` step handling, `q/p` (`MeV^-1 -> GeV^-1`) & `time` (`ns -> c*t [mm]`) residual/pull conversions (preserving legacy `t_eQOP` and `t_eT` branch units for backward compatibility), real-data branch sync, and `Eigen::LDLT` SPD-enforced `eUnbiased` downdate; share structs/declarations in `RootWriterTools/TrajectoryStateHelpers.h` and add `RootTrajectoryStatesWriter_test.cxx` (`273` lines, including non-SPD, singular, zero-variance, periodic-$\phi$, and data-mode tests).
- **`Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.{h,cxx}` & `RootSeedWriteTool.{h,cxx}`**: Fix null-init and guards, `m_extrapolationTool.retrieve()`, `isMC && simData != nullptr`, `siHitCollection.isValid()` with `ctx`, downgrade `counts > 1` throw to `ATH_MSG_WARNING`, fix `!truthParameters` vector desync, always fill `track_*` in `RootSeedWriteTool`, add missing `m_t_p.clear()`/`m_t_pT.clear()`, replace `std::cerr` with `ATH_MSG_WARNING`, use `safeFloat`/`safeError`/`safePull`/`periodicPhiDiff`, and delegate extrapolation to `TruthExtrapolationHelpers.h`.
- **`Tracking/Acts/FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.{h,cxx}`**: Fix Eigen plugin include order and `m_outputTree{nullptr}`; retrieve `m_extrapolationTool`/`m_thistSvc`; replace resetting `save = true` with `hasValidState && allStatesValid`; guard null `cluster`/`detectorElement`/`otherSide`, zero/non-finite `qOverP`/`pz`, finite + range checks on all 5 parameter derivatives, and finite + `< 9000.0` sentinel checks on all 12 alignment derivatives; guard `case 4` against division by zero with an explicit comment noting that `par_qop` differentiates w.r.t. $u = p/q$ (`mm/GeV`, matching Millepede); return `-99999.` in `default:` cases.
- **`PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py`**: Fix L225 `f""`, wire 4-station `merge_kwargs` (`TrackCollectionForward`, `TrackCollectionBackward`, `MergeTrackCollection`) + `merged_collection = "CKFTrackCollectionMerge"` into `MergeTrackCfg`, and log a deprecation warning for `--overflowFilt` without passing removed `DoOverflowFilter`.

### Scope, Dependencies & Optional Simplifications
- **Dependencies**: None beyond `master` (`43dc6000`). Contains zero ACTS geometry rotation symbols.
- **Touches**: 16 files across `TrackingTruthUtils`, `RootWriterTools`, `FaserActsKalmanFilter`, and `NtupleDumper`.
- **Optional reviewer-friendly cleanup notes**:
  - `faser_ntuple_maker.py` can be split into a small standalone CLI hotfix MR if reviewers prefer strict writer-only scope.
  - `TruthPDGHelpers.h` can optionally be slimmed by delegating PDG charge/mass lookups to upstream Athena `TruthUtils/AtlasPID.h` (`MC::charge`) and ACTS `Acts/Definitions/ParticleData.hpp` (`Acts::findCharge`/`findMass`).
  - Adding an explicit `cluster == nullptr` guard before `cluster->identify()` at `RootTrajectoryStatesWriterTool.cxx:479` is a clean 1-line hardening follow-up.
- **Expected merge points**: Zero overlap with MR B1 and MR B2; preserves 3-arg `Seed::get_params` matching both `43dc6000` and MR B2; clean contextual merge points with MR A in `RootTrajectoryStatesWriterTool.cxx`, `RootTrajectorySummaryWriterTool.cxx`, `RootAlignmentDerivativesWriterTool.cxx`, and `faser_ntuple_maker.py`.

### Validation
- **Pre-compilation independent code review**: Passed Round 2 fresh review (`0 BLOCKER / 0 MAJOR / 0 MINOR`).
- **Live overlay build & CTest (`builds/mrb_writers`, `dd655795`)**: **PASS** — `total_build_install_s = 502s`, `VERIFY_OK=true` (`0` `/tmp` leaks), **`8/8` CTests PASS** (`229s`, including `RootTrajectoryStatesWriter_test` and `TruthPDGHelpers_test`).
- **Real-data smoke verification (`mra_plus_mrb`, `dd7f9ae8`)**: Confirmed `faser_ntuple_maker.py` runs natively on 2024 real data (`015849`, 4-station) with zero `DoOverflowFilter` `AttributeError`.
- **Combined stack & Phase F HTCondor validation**:
  - `mrb_combined` (`2835ca6f`, `B1+B2+B3` on `master`): **`10/10` CTests PASS** (`366s`, `VERIFY_OK=true`, `0` `/tmp` leaks).
  - `mra_plus_mrb` (`dd7f9ae8`): **`15/15` CTests PASS** (`457s`), and across all `62` `B6`+`B7` Condor shards recorded **`0/0/0` upstream CLI crashes** (`raw_reco_cond=0`, `raw_ntup_overflow=0`, `b1_raw_ntup=0`, compared with `3/3` real-data `DoOverflowFilter` crashes on `B0`/`B4`/`B5`/`A1`).

### Backward Compatibility
- No reconstruction algorithm behavior is changed; only diagnostic ROOT trees and the `--useIFT --CKFTrackType merge` / `--overflowFilt` CLI options in `faser_ntuple_maker.py` are affected.
- Legacy branch units on `t_eQOP` (`MeV^-1`) and `t_eT` (`ns`) in `RootTrajectoryStatesWriterTool` are preserved so existing analysis scripts reading truth branches continue to work unchanged, while `res_eQOP`/`pull_eQOP` and `res_eT`/`pull_eT` now use consistent ACTS native units (`GeV^-1` and `c*t [mm]`).
- `--overflowFilt` remains accepted on the command line (with a deprecation warning) rather than failing argument parsing.

### Remaining Limitations
- `RootAlignmentDerivativesWriterTool` remains in the unrotated GeoModel frame on `master`; fail-fast gating under `--rotateACTS` is provided in `review/geometry-rotation-core` and `validation/mra-plus-mrb`.

---

## Follow-up Independent Bugfix Proposals (Out of `!523` Scope)

The following two pre-existing `master` defects were identified during the MR `!523` audit and validation campaign. Because neither file was modified in `!523`, both are intentionally kept out of MR A and MR B1-B3 and proposed as separate, self-contained future MRs directly on `master`:

### Proposal MR F1: `fix/segment-fit-mt-statics`
- **Title**: `Remove mutable static members in SegmentFitAlg to fix AthenaMT data races`
- **Motivation / Problem Statement**: `Tracker/TrackerRecAlgs/TrackerSegmentFit/src/SegmentFitAlg.{h,cxx}` (an `AthReentrantAlgorithm`) declares three mutable `static` members (`fitInfo::zCenter` at `.h:286`, `clusterInfo::nClusters` at `.h:188`, and `clusterInfo::nEdgeStrips` at `.h:187`). Under 4-thread AthenaMT execution, concurrent events overwrite these statics, causing non-deterministic segment-fit output in `46/200` events with position shifts up to `8,412 mm`.
- **Implementation Summary**: Convert all three `static` fields into ordinary non-static instance members (~15 lines across `SegmentFitAlg.{h,cxx}`).
- **Scope & Dependencies**: 2 files in `TrackerSegmentFit`; zero dependency on ACTS or geometry rotation.
- **Validation**: Single-thread vs 4-thread AthenaMT event-by-event bit/numerical equivalence check (`[to be executed in standalone MR F1]`).
- **Backward Compatibility**: Single-thread output is bit-for-bit identical; multi-thread output becomes deterministic.
- **Remaining Limitations**: None known.

### Proposal MR F2: `fix/merge-tracks-4st-bugs`
- **Title**: `Fix 4-station shared-hit matching, short-track dominance, SeenByBoth flow, and ndof guards in MergeTracksAlg`
- **Motivation / Problem Statement**: Four defects in `Tracking/TrkAlgorithms/src/MergeTracksAlg.cxx` (present on `master` `43dc6000` after `!530`) degrade 4-station track merging:
  - Shared-hit matching (L157–175) omits `phi_module` and `eta_module`, causing false shared-hit collisions across modules in the same layer.
  - Candidate ranking (L116–232) allows a short 4-station candidate (`IFT+S1+S2`) to eliminate a longer 3-station spectrometer track (`S1+S2+S3`).
  - Inner-loop `continue` misuse in `mergeMethodSeenByBothForwardAndBackward` (L275–286) and missing `TrackFitter::Unknown` tagging.
  - Unguarded `chi2 / ndof` division (L100–106, L310–315) when `ndof <= 0` or `NaN`.
- **Implementation Summary**: Fix all four defects (~100 lines in `MergeTracksAlg.cxx`) and add a focused unit/regression test.
- **Scope & Dependencies**: 1 production file (`Tracking/TrkAlgorithms/src/MergeTracksAlg.cxx`); zero dependency on ACTS geometry rotation.
- **Validation**: Prior 10k-event canary check showed fixing short-track dominance recovered `+86` (unrotated) / `+56` (rotated) valid long spectrometer tracks with `0` losses (`[full CI validation to be executed in standalone MR F2]`).
- **Backward Compatibility**: No EDM/schema changes; intentionally improves merged 4-station track retention and prevents invalid `chi2/ndof` divisions.
- **Remaining Limitations**: Requires coordination with 4-station merge analysis consumers before changing default `MergeTracksAlg` selection behavior.
