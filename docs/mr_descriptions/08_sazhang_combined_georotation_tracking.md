# Enable ACTS Geometry Rotation by Default and Integrate Validated Tracking Improvements

## 1. Summary

This Merge Request builds directly on top of `sazhang/geometryRotation-beforeXingMerge` (`5d881eb645791d710c498b94e80ded4a9eaa4c9f`, preserved verbatim as the first commit) to complete the ACTS internal frame rotation ($R_{F\to A}$) and integrate the validated tracking, seeding, smoothing, vertexing, `FASERNU-05` PixelPreshower, and diagnostic-writer fixes required for production use.

In the unrotated ACTS frame, forward FASER tracks travel near the polar-angle coordinate singularity ($\theta \approx 0$), degrading angular covariance propagation, charge reconstruction, and multi-track efficiency. Rotating the internal ACTS tracking frame by $R_y(+\pi/2)$ ($\det = +1$, mapping physical FASER $(x_F, y_F, z_F) \mapsto (z_F, y_F, -x_F)$) places forward tracks on the smooth equatorial chart ($\theta_A \approx \pi/2, \phi_A \approx 0$).

With this MR merged, **rotated ACTS geometry and the validated tracking improvements are enabled by default** in `faser_reco.py` and `faser_ntuple_maker.py`, while `--no-geometryRotation` provides a safe, verified unrotated fallback.

### Metadata

| Field | Value |
| --- | --- |
| **Source Branch** | `xcheng/calypso:feat/georotation-tracking-mr` (`17d5d485789c67ff384141cfd1882231fce3e28f`) |
| **Preserved Base Commit** | `5d881eb645791d710c498b94e80ded4a9eaa4c9f` (`sazhang/geometryRotation-beforeXingMerge`, untouched) |
| **Target Branch** | `faser/calypso:master` (`9efc808c9b0e0ae1fe517268ef9b75980275b6ac`) |
| **Commit Count** | 9 commits above `master` (`C0` original + `C1`–`C8` atomic commits) |
| **Net Footprint** | 53 files (`41` modified, `12` added; `+4010 / -1626` lines) across 8 packages |
| **Affected Packages** | `Control/CalypsoConfiguration`, `Control/CalypsoExample/Reconstruction`, `PhysicsAnalysis/NtupleDumper`, `Tracking/Acts/FaserActsGeometryInterfaces`, `Tracking/Acts/FaserActsGeometry`, `Tracking/Acts/FaserActsKalmanFilter`, `Tracking/Acts/FaserActsVertexing`, `Tracking/Acts/RootWriterTools` |

---

## 2. Motivation

1. **Resolve the ACTS polar-angle singularity and complete runtime rotation support**: `5d881eb6` implemented the core rotation matrices and builder logic, but left `FaserActsGeometryContext::geometryRotation` hardcoded to `false`, lacked a rotated material map and frame validator, left `FaserActsDetectorElement` with a `storeTransform()` mismatch and `static thread_local` reference-aliasing UB, and left POCA vertexing, `FASERNU-05` PixelPreshower extrapolation, and `KalmanFitterTool::getUnbiasedResidual()` unadapted.
2. **Fix systematic tracking biases and instability**: Combine the rotation with six independently validated tracking fixes: effective 3-station dipole seed field calibration (`0.473662 T`), analytical local-tangent seed direction (forward & backward), corrected `covLoc0`/`covLoc1` axis assignment, rotated angular prior (`sigma_phi = 1.0e-4 rad`), NaN-safe circle evaluation/sorting, and non-aborting candidate-isolated CKF smoothing.
3. **Harden real-data safety and diagnostic writers**: Eliminate real-data null-pointer crashes, thread-safety hazards, stack/heap out-of-bounds accesses, duplicate `TTree` leaks, and per-event/per-track branch desynchronizations in POCA vertexing, seeding, and ROOT diagnostic writers.
4. **Keep scope strictly decoupled for review**: Separate unrelated non-tracking features (reduced VetoNu charge, cable-mapped blinding) and unvalidated exploratory seeding algorithms out of this MR.

---

## 3. Commit-by-Commit Overview

Every commit builds and passes its applicable CTests independently. Reviewers can audit the branch sequentially commit by commit:

| # | Commit | Summary |
| :-: | :-: | --- |
| `C0` | `5d881eb6` | *(Preserved verbatim from `sazhang/geometryRotation-beforeXingMerge`)* Core $R_{F\to A}$ geometry/B-field rotation, volume/layer builders, and initial tracking/ntuple/writer adaptations. |
| `C1` | `2ded6fa8` | Add `FaserActsFrameTransforms.h` (explicit `bool rotated` on all helpers, no default-true footguns), `IFaserActsTrackingGeometrySvc::geometryRotation()`, `FaserActsAlignmentStore` rotation flag, deleted default `FASERMagneticFieldWrapper()`, and `FaserActsFrameTransforms_test` (including $R(\nabla B)R^T$ finite-difference and native ACTS JSON row-major vs column-major checks). |
| `C2` | `6319bbd9` | Wire `FaserActsTrackingGeometrySvc.GeometryRotation` (default `true`) through all 8 context sites, alignment CondAlgs, `TrackingGeometryTool`, `MaterialTrackWriterSvc`, and `FaserActsExtrapolationTool`; fix `FaserActsDetectorElement::storeTransform(gas)` and replace `static thread_local` aliasing UB with per-element mutex-guarded caching; rotate `"World"` `CuboidVolumeBounds` transform; adapt `FaserActsGeometryBoundaryTestAlg`; remove 6 stray unused `#include`s in `TruthBasedInitialParameterTool.{h,cxx}` (restoring 0 diff vs `master`). |
| `C3` | `63897010` | Add `TrackingGeometry.GeometryRotation` ConfigFlag (default `True`), bundle verified row-major `data/material-maps-alma9-rotated-rowmajor.json.gz` (`2.2 MB`), add `<1 ms` fail-fast `verifyMaterialMapFrame()` (`RotatedMaterialMap.py`), register 4 `FaserActsGeometry` CTests (rotated & unrotated boundary), and document conventions in `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md`. |
| `C4` | `97b3f452` | Remove thread-unsafe static maps (`s_indexMap`/`s_spacePointMap`) from `CircleFitTrackSeedTool`; zero-initialize `Seed` scalars (fixing 1-station fallback UB) and guard empty cluster lists; rotate `m_initialSurface`; wire `m_std_cluster = 0.0231`; enable `FixGetYNaN = true` with strict-weak-ordering seed sort, `UseLocalTangent = true` (forward & backward), and `SeedBFieldTesla = 0.473662 T` (preserving `r * 0.3 * B * 1e-3`); add `!rotated && covPhi < 1e-3` guard in `initialize()`; add `CircleFitTrackSeedFixes_test`. |
| `C5` | `8cfca247` | Enable non-aborting `CKF2.IsolateCandidateSmoothing = true` with atomic state rollback on `GainMatrixSmoother` failure (`KalmanFitterError::SmoothFailed`); adapt all 3 `KalmanFitterTool::getUnbiasedResidual` overloads to output FASER-frame `TSOS4Residual`; register 5 `FaserActs.*` flags; set rotated `CKF2Config.py` defaults (`covLoc0=0.0361`, `covLoc1=81.0`, `sigma_phi=1e-4` rotated / `3.3e-2` unrotated, `writeMeasurements=False`); clean `CreateTrkTrackTool` stdout logging; add `CandidateIsolatedSmoothing_test`. |
| `C6` | `5a5fff70` | Adapt `PointOfClosestApproachSearchTool` to `GeometryRotation` (preserving physical FASER-frame `IVertexingTool` contract, removing `mutable` members for MT safety, fixing `i + 1 < size()` heap OOB and `cov` `i < 5` loop, adding `initialize()` parameter validation); adapt `FASERNU-05` `m_usePixelPreshower` (`PixelLayer[0..3]` & `PreshowerScint[0..1]`) and POCA vertex block in `NtupleDumperAlg.cxx`. |
| `C7` | `0fe31d5e` | Add `TruthPDGHelpers.h` and harden `RootSeedWriteTool`, `RootTrajectorySummaryWriterTool`, and `RootTrajectoryStatesWriterTool`: fix real-data `*simData` / invalid `siHitCollection` crashes, missing `m_t_p`/`m_t_pT` clears, `if (!truthParameters) continue` per-track vector desync, `rMax_fit[3]` stack OOB, `siHitMap.count()` multi-hit averaging bug, real-data `m_err_*/m_res_*/m_pull_*` desync, duplicate `TTree` leaks and duplicate `"chi2"` branch, backward-particle `navDir` sign bug, hadron charge signs, and rotated truth `pT`/`eta` consistency (preserving legacy `t_eQOP` in `1/MeV` vs `eQOP_*` in `1/GeV`). |
| `C8` | `17d5d485` | Add `--geometryRotation` / `--no-geometryRotation` (default `True`) and `--materialMap` to `faser_reco.py` and `faser_ntuple_maker.py`; fix `{args.config}` -> `{args.cond}` crash in `faser_reco.py`; fix deprecated `--overflowFilt`, missing `f""`, and 4-station `--useIFT --CKFTrackType merge` `MergeTrackCfg` kwargs in `faser_ntuple_maker.py`. |

---

## 4. Default Configuration, Compatibility & Safety Guards

### New Defaults vs Unrotated Fallback

Running `faser_reco.py` and `faser_ntuple_maker.py` with no additional tracking flags activates rotated geometry and all validated tracking improvements. Passing `--no-geometryRotation` safely reverts both the material map and the angular seed covariance:

| ConfigFlag / CLI Option | Gaudi Property | Default (`GeometryRotation = True`) | Fallback (`--no-geometryRotation`) |
| --- | --- | :---: | :---: |
| `TrackingGeometry.GeometryRotation` / `--geometryRotation` | `FaserActsTrackingGeometrySvc.GeometryRotation` | **`True`** | `False` |
| `TrackingGeometry.MaterialSource` / `--materialMap` | `FaserActsTrackingGeometrySvc.MaterialMapInputFile` | **`"RotatedInput"`** (bundled row-major `.json.gz`; respects `--materialMap` / `FASER_ACTS_MATERIAL_MAP` / CVMFS) | CVMFS `material-maps-alma9.json` in `faser_reco.py` (`"COOL"` in `faser_ntuple_maker.py`) |
| `FaserActs.SeedBFieldTesla` | `CircleFitTrackSeedTool.SeedBFieldTesla` | **`0.473662` T** | `0.473662` T (overridable to `0.55` T) |
| `FaserActs.UseLocalTangent` | `CircleFitTrackSeedTool.UseLocalTangent` | **`True`** | `True` (overridable to `False`) |
| `FaserActs.FixGetYNaN` | `CircleFitTrackSeedTool.FixGetYNaN` | **`True`** | `True` (overridable to `False`) |
| `FaserActs.FixSeedLocCovariance` | `CircleFitTrackSeedTool.covLoc0 / covLoc1` | **`True`** (`0.0361 / 81.0 mm²`) | `True` (overridable to `False`) |
| Derived in `CKF2Config.py` | `CircleFitTrackSeedTool.covPhi / covTheta` | **`1.0e-6`** (`sigma_phi = 1.0e-4`) / **`8.41e-6`** | Auto-reverts to **`0.1089`** (`sigma_phi = 3.3e-2`) / **`8.41e-6`** |
| `FaserActs.IsolateCandidateSmoothing` | `CKF2.IsolateCandidateSmoothing` | **`True`** (non-aborting atomic rollback) | `True` (overridable to `False`) |
| `CKF2Cfg(..., writeMeasurements=...)` | `RootTrajectorySummaryWriterTool.writeMeasurements` | **`False`** | `False` (`True` opt-in) |

### Backward Compatibility & Fail-Fast Guards

- **Output coordinate frame (`PHYS` ntuples)**: Unchanged. All `NtupleDumperAlg` branches (track parameters, scintillators, calorimeter, `FASERNU-05` PixelPreshower, and POCA vertices) remain in physical FASER coordinates.
- **StoreGate `TrackCollection` frame**: Tracks in xAOD `TrackCollection` are stored in the active ACTS frame (`(z_F, y_F, -x_F)` when rotated). Consumers reading raw `TrackCollection` must use `FaserActsGeometryContext::geometryRotation` / `FaserActsFrameTransforms.h` (see `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md`).
- **Fail-fast protection against misconfiguration** (zero silent fallback):
  - `GeometryRotation=True` + unrotated material map -> immediate `ValueError` at configuration time.
  - `GeometryRotation=False` + `MaterialSource="RotatedInput"` -> immediate `ValueError` at configuration time.
  - Column-major rotated material maps -> rejected by `verifyMaterialMapFrame()` and covered by native ACTS C++ CTest.
  - `GeometryRotation=False` + `covPhi < 1.0e-3` -> immediate `StatusCode::FAILURE` in `CircleFitTrackSeedTool::initialize()`.

---

## 5. Explicitly Out of Scope

The following items are **strictly excluded** from this MR (verified `0` occurrences across `git diff 9efc808c..HEAD`):

- **Non-tracking physics/blinding changes**: Reduced VetoNu charge (`ReducedCharge`, `--timingPreset`, `NtupleDumperConfig.py`) and cable-mapped blinding (`BlindingVetoChargeThreshold`).
- **Unvalidated / exploratory seeding options**: `SeedPreFilter`, `SeedImprovedDedup`, `SeedStripFieldFit`, `SeedMaxReducedChi2`, `UsePhysicalSlopeCovariance`, `UseAnisotropicSeedAngles`.
- **Diagnostic ablation flags**: `AbsPdgHypothesis`, `CkfMultipleScattering`, `CkfEnergyLoss`, `OutputFaserFrame`.
- **Untouched neighbor files (`0` net diff vs `master`)**: `NtupleDumperAlg.h`, `NtupleDumperConfig.py`, `TrackFinderFunction.{h,cxx}`, `CreateTrkTrackTool.h`, `KalmanFitterTool.h`, and `TruthBasedInitialParameterTool.{h,cxx}`.

---

## 6. Verification & Testing

**Software Environment**: Athena `24.0.41` (`x86_64-el9-gcc13-opt`, GCC `13.1.0`, C++20, ACTS `v32.0.2`, HepMC3 `3.2.7`, `libchecker_gccplugins.so` enabled).

### 6.1 Static Audit, Build & Unit Tests

- **Full-file pre-compilation review**: All 53 modified/added files were audited line 1 to EOF against `master` and ACTS `v32.0.2` headers/libraries before compilation (`0` open P0/P1 defects).
- **Per-commit build gate (`C1`–`C8`)**: `8 / 8` commits build cleanly with `0` whitespace errors (`git diff --check`), `0` Python lint/compile errors (`py_compile`/`flake8_atlas`), `0` thread-safety checker warnings, and `0` new C++ compiler warnings.
- **Clean full 236-package standalone build & CTests**: **`8 / 8` PASS**:
  - `GeoModelFaserUtilities_GeoGetIds_test_ctest` (`1.07 s`)
  - `GeoModelFaserUtilities_GeoVisitVolumes_test_ctest` (`0.75 s`)
  - `FaserActsGeometry_FaserActsFrameTransforms_test_ctest` (`0.73 s`)
  - `FaserActsGeometry_FaserActsRotatedMaterialMap_test_ctest` (`1.95 s`)
  - `FaserActsGeometry_FaserActsGeometryBoundary_test_ctest` (`10.82 s`)
  - `FaserActsGeometry_FaserActsGeometryBoundaryUnrotated_test_ctest` (`7.78 s`)
  - `FaserActsKalmanFilter_CandidateIsolatedSmoothing_test_ctest` (`0.45 s`)
  - `FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest` (`0.46 s`)

### 6.2 End-to-End Smoke & Regression Checks

- **Unrotated backward-compatibility parity**: Running `--no-geometryRotation` with legacy tracking flags on `100116` and `110051` (50 events each) matches `official/master` (`9efc808c`) to **`0-ULP` bit-exact precision** (`max_abs_diff = 0.0`) across all 8 track collections (`3-st`/`4-st` × `forward`/`backward`).
- **Real-data & diagnostic-writer stability**: Running `015849` (2024), `020012` (2025 `FASERNU-05`), and `110051` MC with all 3 diagnostic writers (`seed_summary`, `track_summary`, `track_states`, `writeMeasurements=True`) and `faser_ntuple_maker.py --useIFT --CKFTrackType merge` completes with `0` crashes, `0` vector-length desynchronizations, and exact `m_t_p.size() == m_t_pT.size() == m_t_QoverP.size()` per event.
- **Outer-bore smoothing rollback**: `100116` outer-bore stress events `[9247, 9495, 9637]` complete cleanly (`rc = 0`).
- **Fail-fast negative tests**: All 3 misconfiguration cases (`rotated + unrotated map`, `unrotated + RotatedInput`, `unrotated + covPhi=1e-6`) fail cleanly with explicit diagnostic messages (`rc = 1`).

### 6.3 Full-Statistics Physics Validation (HTCondor, 572 Shards, Default CLI ON)

| Sample & Physics Metric | `official/master` (`9efc808c`) | **This MR (Default ON)** | Delta / Improvement |
| --- | ---: | ---: | --- |
| Muon MC `100116` $\mu^+$ 3-st fwd Efficiency (`50,000` evts) | `78.089%` | **`78.661%`** (`23,109 / 29,378`) | **`+0.572 pp`** |
| Muon MC `100116` $\mu^+$ 3-st fwd Charge Mis-ID (`50,000` evts) | `0.314%` | **`0.043%`** (`10 / 23,109`) | **`-7.3×`** |
| Muon MC `100117` $\mu^-$ 3-st fwd Charge Mis-ID (`50,000` evts) | `0.601%` | **`0.063%`** (`15 / 23,936`) | **`-9.5×`** |
| Muon `100116`/`100117` Charge Asymmetry $|\Delta_{\text{asym}}|$ (3-st fwd) | `0.287%` | **`0.019%`** (`0.007%` in 4-st merge) | **`-15×`** |
| Dark Photon `110051` 3-st fwd Efficiency (`19,981 / 20,000` evts)\* | `58.573%` | **`61.375%`** (`24,728 / 40,290`) | **`+2.802 pp`** |
| Dark Photon `110051` Low-$p$ Half-Tail ($p_{\text{reco}}/p_{\text{truth}} < 0.5$) | `37.837%` | **`11.509%`** (`2,846 / 24,728`) | **`-3.3×`** |
| Dark Photon `110051` 2-Track Pair Opposite-Sign Efficiency | `40.163%` | **`49.919%`** (`9,556 / 19,143`) | **`+9.756 pp`** (SS `2.18%`, swap `0.047%`) |
| Dark Photon `110033` 3-st fwd Low-$p$ Half-Tail (`10,000` evts) | `12.361%` | **`7.747%`** (`920 / 11,875`) | **`-4.614 pp`** |
| Overlay Tier-2 Global 2-Track Efficiency (`36` shards, `908,731` evts) | `92.217%` | **`93.198%`** (`846,917 / 908,731`) | **`+0.981 pp`** |
| Overlay `16 mm` Crater `[13, 21] mm` 2-Track Efficiency | `92.315%` | **`93.090%`** (`121,066 / 130,053`) | **`+0.775 pp`** |
| Overlay Close Pair ($\Delta r_1 < 5\text{ mm}$) 2-Track Efficiency | `88.298%` | **`90.638%`** (`6,235 / 6,879`) | **`+2.340 pp`** |
| Real Data `015849` (2024 `FASERNU-04`, full segment, 4-st merge) | `20,443` tracks | **`20,478` tracks** (`0` crashes) | Median $\chi^2/\text{NDF}$ `1.176 -> 1.097` |
| Real Data `020012` (2025 `FASERNU-05`, full segment, 4-st merge) | `11,259` tracks | **`11,491` tracks** (`0` crashes) | Median $\chi^2/\text{NDF}$ `1.368 -> 1.212` |

Additional physics checks:
- **Muon 6-mode validation (`100116` & `100117`)**: `0` refit failures and `0` invalid `q/p` across all `3-st`/`4-st` × `forward`/`backward`/`merge` modes (`4-st merge`: Eff `87.08%` / `87.15%`, cMis `0.0039%` / `0.0113%`, `q/p IQR68 = 0.0530` / `0.0543`).
- **Dark Photon 9-layer P/F/S & POCA vertexing**: Exact `test_pResolution` 9-layer Predicted/Filtered/Smoothed distributions across `110051` (`70,221`–`67,753` entries/layer) show sharp zero-centered peaks at all 9 layers. POCA vertexing outputs physical FASER coordinates (`110051`: `15,449` vertices, `77.32%`, $z_{\text{med}} = -198.8\text{ mm}$, $p_{z0,\text{med}} = 248.1\text{ GeV}$, $\chi^2_{\text{med}} = 0.331$; `110033`: `5,544` vertices, `55.44%`, $z_{\text{POCA}} - z_{\text{truth}}$ median `26.2 mm`, `IQR68 = 174.6 mm`).
- **`FASERNU-05` PixelPreshower (`020012`)**: Across `10,836` event-matched single-track events comparing `Default ON` vs `--no-geometryRotation`, all 12 `PixelLayer[0..3]` and `Preshower{Front,Rear}` coordinates agree to median `|ΔY| = 1.39–5.00 µm` and `|ΔX| = 0.127–0.152 mm`.

*\*Note on `110051` coverage*: 19 individual dense EM-shower events (`0.095%` of 20,000) exceeded the `1200 s` per-shard combinatorial tracking timeout during 4-collection + backward reconstruction and were excluded from the batch merge while recovering all 76 clean neighboring events (`19,981 / 20,000 = 99.905%` coverage).

### 6.4 Incremental Comparison: Pure Geometry Rotation Baseline vs Combined Tracking Improvements

To separate the impact of **pure geometry rotation** (the foundation from `sazhang/geometryRotation-beforeXingMerge`) from the **tracking improvements added in this MR**, we compare against two explicit rotated baselines:
1. **Rotated + Legacy `5d881eb6` `sigma_phi = 3.3e-2 rad`** (`covPhi = 0.1089 rad²`, keeping the unrotated angular covariance from `5d881eb6` `CKF2Config.py` once rotation is wired).
2. **Pure Geometry Rotation (`R0`)**: rotated geometry + row-major rotated material map + symmetric `sigma_phi = sigma_theta = 2.9e-4 rad`, **without** the six tracking fixes (`SeedBFieldTesla = 0.55 T`, `UseLocalTangent = False`, swapped `covLoc0/1`, `FixGetYNaN = False`, `IsolateCandidateSmoothing = False`).

#### A. Traditional Reconstruction Metrics (`Pure Rotation R0` vs `Rotation + Tracking Improvements`)

*(Every row compares exact matched samples and identical particle hypotheses.)*

| Sample & Metric | Pure Geometry Rotation (`R0`) | **+ Tracking Improvements (This MR)** | Incremental Gain (`Δ`) |
| --- | ---: | ---: | ---: |
| Muon MC `100116` $\mu^+$ 3-st fwd Efficiency (`50,000` evts) | `78.467%` | **`78.661%`** | **`+0.194 pp`** |
| Muon MC `100116` $\mu^+$ 3-st fwd Median Track $\chi^2/\text{NDF}$ | `0.807` | **`0.699`** | **`-13.4%`** |
| Muon MC `100117` $\mu^-$ 3-st fwd Efficiency (`50,000` evts) | `78.531%` | **`78.708%`** | **`+0.177 pp`** |
| Muon MC `100117` $\mu^-$ 3-st fwd Median Track $\chi^2/\text{NDF}$ | `0.793` | **`0.693`** | **`-12.6%`** |
| Dark Photon `110051` 3-st fwd 2-Track OS Eff (`pair_eff_c2r_os`, matched hyp.) | `61.664%` | **`62.128%`** | **`+0.464 pp`** ($\chi^2/\text{NDF}$ `0.918 -> 0.891`) |
| Dark Photon `110033` 3-st fwd Efficiency / 2-Track OS Eff (matched hyp., `10k`) | `68.010%` / `63.678%` | **`68.301%` / `64.099%`** | **`+0.291 pp` / `+0.421 pp`** ($\chi^2/\text{NDF}$ `0.924 -> 0.817`, `-11.6%`) |
| Overlay Tier-2 Global 2-Track C2R (`36` shards, `908,731` evts) | `92.983%` | **`93.198%`** | **`+0.215 pp`** (`+1,954` pairs) |
| Overlay Small Vertical Separation $|\Delta y_0| < 8\text{ mm}$ (`155,257` evts) | `91.563%` | **`92.407%`** | **`+0.844 pp`** |
| Overlay Close-Pair Multi-Track Split Rate (`lt >= 3`, $\Delta r_1 < 5\text{ mm}$) | `4.725%` | **`4.463%`** | **`-0.262 pp`** |
| Real Data `015849` (2024 `FASERNU-04`) 3-st fwd / 4-st IFT fwd Tracks | `19,326` / `19,094` | **`19,486` / `19,240`** | **`+160` (`+0.83%`) / `+146` (`+0.76%`)** |
| Real Data `020012` (2025 `FASERNU-05`) 3-st fwd / 4-st IFT fwd Tracks | `10,600` / `7,889` | **`11,166` / `8,243`** | **`+566` (`+5.34%`) / `+354` (`+4.49%`)** |

#### B. Targeted Necessity Metrics (Why Each Addition Beyond `5d881eb6` Is Required)

| Improvement Added on Top of `5d881eb6` | Targeted Diagnostic / Stress Metric | Before Improvement (Rotated Baseline) | **After Improvement (This MR)** | Physical / Engineering Necessity |
| --- | --- | --- | --- | --- |
| **Rotated `sigma_phi = 1.0e-4 rad`** (`CKF2Config.py`, replacing `5d881eb6`'s `3.3e-2 rad`) | Full `6.34M`-event Overlay (`322` file pairs) 2-track C2R in $|\Delta y_0| \in [12.5, 18.5]\text{ mm}$ crater & $\Delta r_1 < 5\text{ mm}$ | `All3Data` (`3.49M`): crater **`80.232%`** (min bin `71.01%`), `Δr1<5`: `88.458%`; `10004X` (`2.85M`): crater **`81.460%`** (min bin `66.24%`), `Δr1<5`: `85.558%` | `All3Data`: crater **`94.462%`** (`+14.231 pp`, min bin `94.33%`, gain/loss `1,028:1`), `Δr1<5`: **`93.615%`** (`+5.16 pp`); `10004X`: crater **`93.404%`** (`+11.945 pp`, gain/loss `727:1`), `Δr1<5`: **`91.080%`** (`+5.52 pp`) | Leaving `5d881eb6`'s unrotated `covPhi = 0.1089` in the rotated frame opens a `-14` to `-27 pp` efficiency crater around $|\Delta y_0| \approx 16\text{ mm}$; `1.0e-4 rad` eliminates it completely and boosts `110038` truth-acceptance OS eff (`62.751% -> 63.056%`, `+0.89 pp` in `Δr1 ∈ [5, 10] mm`). |
| **`UseLocalTangent = True`** (forward & backward seeding) | Low-$p$ seed chord-angle bias (`100116`/`110051`) & unconditional charge ID (`uQID`) under tight `sigma_phi = 1e-4` | Chord bias `±85.6 MeV·rad/p` (`-1.169 mrad` med on `100116`); tightening `sigma_phi = 1e-4` *without* `UseLocalTangent` **loses** efficiency (`100116` `77.62%`, `100117` `77.54%`, `110033` `65.87%`, OS `57.06%`) | Chord bias compressed **`18–40×`** (`+0.063 mrad` on `100116`, `0.003 mrad` on `110051`); recovers `uQID`: `100116` **`+1.01 pp`** ($p=3.4\times 10^{-82}$), `100117` **`+1.12 pp`** ($p=1.1\times 10^{-96}$), `110033` **`+2.08 pp`** ($p=2.1\times 10^{-61}$) & OS **`+2.89 pp`** ($p=2.5\times 10^{-35}$) | Required companion to tight `sigma_phi = 1e-4`: without local tangent direction, low-$p$ chord bias falls outside the tightened vertical search window. |
| **`SeedBFieldTesla = 0.473662 T`** (replacing `0.55 T`) | Held-out seed momentum residual $(p_{\text{seed}}-p_{\text{truth}})/p_{\text{truth}}$ (`60,634` seeds / `101k` evts) & magnetic field closure | Median **`+15.69%`**, `Q95(|r|) = 31.88%`, tail `f(|r|>0.20) = 17.72%` | Median **`-0.37%`**, `Q95(|r|) = 22.81%`, tail `f(|r|>0.20) = 5.94%` (**`3.0×`** reduction); `0.0017%` (`+8 µT`) agreement with zero-free-parameter gap-integral derivation (`0.473654 T`) | Removes systematic `+15.7%` dipole-gap overestimation in `CircleFitTrackSeedTool` (non-circularity verified on `224,910` seeds: `0-ULP` seed geometry invariance). |
| **`FixSeedLocCovariance = True`** (`covLoc0=0.0361`, `covLoc1=81.0 mm²`) | Overlay $|\Delta y_0| < 8\text{ mm}$ & `110051` OS pair efficiency (single-factor `R0 -> R5`) | Swapped axes (`loc0 = +y_F` fine axis given `81.0 mm²`, `loc1 = +x_F` coarse axis given `0.0361 mm²`); Overlay $|\Delta y_0|<8$: `91.563%`, `110051` OS: `61.664%` | Overlay $|\Delta y_0|<8$: **`92.122%`** (`+0.559 pp`, reaching **`92.407%`** combined); `110051` OS: **`61.992%`** (`+0.328 pp`) | Corrects inverted fine/coarse covariance assignment on `makeTargetPlaneSurface` in both rotated and unrotated frames. |
| **`IsolateCandidateSmoothing = True`** (non-aborting rollback) | Per-layer CKF smoothed states (`110051` 20k `RootTrajectoryStatesWriterTool`) & outer-bore job stability | Shared-ancestor `VectorMultiTrajectory` overwrite causes `S1L0` sign-flip tail **`26.73%`** and artificial **`-5.0 pp`** Station 2 dip; aborting on RTS failure crashes outer-bore events | `S1L0` sign-flip tail halved (`26.73% -> 12.31%`), `S1L0` `IQR68` reduced **`42%`**, Station 2 dip eliminated, final refit **`100.0%`** invariant, and atomic rollback yields `0` job aborts | Ensures accurate per-layer CKF smoothed states for alignment/resolution diagnostics without ever destabilizing production track refit. |
| **Runtime Wiring, Material Map, POCA, PixelPreshower & Writer Hardening** (`C1`–`C3`, `C6`–`C8`) | Production operability, `FASERNU-05` Run `020012`, real-data diagnostic writers | `5d881eb6` hardcodes `geometryRotation=false` (dead code), has no rotated material map, leaves `m_usePixelPreshower` `// TODO`, and crashes/desyncs on real-data writers & POCA OOB | Full runtime toggle + fail-fast guards; `020012` PixelPreshower `1.4–5.0 µm` Y agreement (`10,836` tracks); POCA FASER vertexing; `0` real-data crashes & `0` branch desyncs across all 3 writers | Strictly necessary for `sazhang/geometryRotation-beforeXingMerge` to run safely on 2024/2025/2026 real data and MC production. |

---

## 7. Known Limitations & Follow-Up Work

Legacy or offline consumers outside standard `faser_reco.py` -> `faser_ntuple_maker.py` production (`faserMDC_reco.py`, `NeutrinoSearchAlg.cxx`, `TwoTrackOverlayNTuplerAlg`, `CKF2Alignment.py`, `CombinatorialKalmanFilterAlg`, standalone `FaserActsKalmanFilterAlg`, disabled `RootAlignmentDerivativesWriterTool` / `PerformanceWriterTool`, offline material-mapping tools, and legacy `FaserActsPatternRecognition` / `TrackFinders`) are not modified in this MR and are explicitly catalogued in `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md` (§4).

---

## 8. Checklist

- [x] Original commit `5d881eb6` (`sazhang/geometryRotation-beforeXingMerge`) preserved intact with zero history rewrite
- [x] Atomic, single-responsibility commits (`C1`–`C8`), each verified to build cleanly
- [x] Unrelated features (reduced VetoNu charge, cable-mapped blinding, exploratory seeding) excluded
- [x] Clean full 236-package build and `8/8` CTests pass under Athena `24.0.41` with `libchecker_gccplugins.so`
- [x] Backward compatibility (`--no-geometryRotation`) and fail-fast misconfiguration guards verified
- [x] Full MC, Overlay, and Real Data (`FASERNU-04` & `FASERNU-05` PixelPreshower) physics validation completed
- [x] Architecture, frame conventions, and out-of-scope consumers documented in `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md`
