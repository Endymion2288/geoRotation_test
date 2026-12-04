# Merge Request: Combined ACTS Geometry Rotation & Proven Tracking Improvements (Built on `sazhang/geometryRotation-beforeXingMerge`)

## Summary & Branch Topology

This Merge Request builds directly on top of Saimeng Zhang's branch **`sazhang/geometryRotation-beforeXingMerge`** (`5d881eb645791d710c498b94e80ded4a9eaa4c9f`, preserved **verbatim** as Commit 0 with full original author attribution and zero rebase/amend/squash) and adds **8 clean, atomic commits** (`C1`–`C8`, `HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`) to make **ACTS geometry rotation ($R_{F\to A}$) + proven tracking improvements production-ready and enabled by default**, while providing a safe, bit-exact `--no-geometryRotation` fallback.

- **Source branch**: `feat/georotation-tracking-mr` (`HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`)
- **Base commit preserved verbatim**: `5d881eb645791d710c498b94e80ded4a9eaa4c9f` (`sazhang/geometryRotation-beforeXingMerge`)
- **Upstream target**: `faser/calypso:master` (`9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Commit count above `master`**: **9 commits** (`C0` + `C1`–`C8`)
- **Net diffstat (`9efc808c..17d5d485`)**: **53 net files (`41M + 12A`, `+4010 / -1626` lines)** across 8 packages (`Control/CalypsoConfiguration`, `Control/CalypsoExample/Reconstruction`, `PhysicsAnalysis/NtupleDumper`, `Tracking/Acts/FaserActsGeometryInterfaces`, `Tracking/Acts/FaserActsGeometry`, `Tracking/Acts/FaserActsKalmanFilter`, `Tracking/Acts/FaserActsVertexing`, `Tracking/Acts/RootWriterTools`)

Rotating the internal ACTS tracking frame by $R_y(+\pi/2)$ ($\det = +1$, mapping physical FASER $(x_F, y_F, z_F) \mapsto (z_F, y_F, -x_F)$) moves forward tracks off the ACTS polar-angle singularity ($\theta_F \approx 0$) onto the smooth equatorial chart ($\theta_A \approx \pi/2, \phi_A \approx 0$). Combined with the six causally validated seeding/covariance/smoothing fixes, this reduces muon charge mis-ID by **7.3×–9.6×** (`0.314% -> 0.043%` for $\mu^+$, `0.601% -> 0.063%` for $\mu^-$), reduces Dark Photon `110051` low-momentum half-tail by **3.3×** (`37.84% -> 11.51%`) while boosting 2-track opposite-sign pair efficiency by **`+9.76 pp`** (`40.16% -> 49.92%`), and improves 2-track Overlay efficiency across `908,731` events (`92.22% -> 93.20%` global, `+2.34 pp` for close pairs $\Delta r_1 < 5\text{ mm}$).

---

## What Changed (Commit-by-Commit Guide for Reviewers)

| # | Commit SHA | Diffstat | Scope & Reviewer Guide |
| :-: | :-: | --- | --- |
| `C0` | `5d881eb6` | `21 files, +919/-323` | *(Preserved untouched from `sazhang/geometryRotation-beforeXingMerge`, Saimeng Zhang)* Core $R_{F\to A}$ geometry, B-field rotation, volume/layer builders, initial CKF2/KF/NtupleDumper/writer rotation. |
| `C1` | `2ded6fa8` | `7 files, +501/-52` | **Frame helpers & strict B-field**: Adds `FaserActsFrameTransforms.h` (explicit `bool rotated` on every helper, zero default-true footguns), `IFaserActsTrackingGeometrySvc::geometryRotation() const = 0`, `FaserActsAlignmentStore` rotation flag, deleted zero-arg `FASERMagneticFieldWrapper()`, and `FaserActsFrameTransforms_test.cxx` (including $R(\nabla B)R^T$ finite diff and native `Acts::Transform3JsonConverter`/`BinUtilityJsonConverter` row-major vs column-major checks). |
| `C2` | `6319bbd9` | `15 files, +399/-271` | **Runtime `GeometryRotation` propagation**: Wires `FaserActsTrackingGeometrySvc.GeometryRotation` (default `true`) through all 8 context sites, alignment CondAlgs, `TrackingGeometryTool`, `MaterialTrackWriterSvc`, `FaserActsDetectorElement` (fixes `storeTransform(gas)` and removes `static thread_local` aliasing UB), rotates `"World"` volume `trafo`, adapts `FaserActsGeometryBoundaryTestAlg`, and reverts `5d881eb6`'s 6 stray unused `#include`s in `TruthBasedInitialParameterTool.{h,cxx}` (restoring 0 net diff vs `master`). |
| `C3` | `63897010` | `9 files, +732/-34` | **ConfigFlag, bundled rotated material map & frame validator**: Adds `TrackingGeometry.GeometryRotation` (default `True`), bundles verified row-major `data/material-maps-alma9-rotated-rowmajor.json.gz` (`2.2 MB`, `atlas_install_data`), adds `<1 ms` fail-fast `verifyMaterialMapFrame()` (`RotatedMaterialMap.py`) rejecting mismatched or column-major maps with zero silent fallback, registers 4 `FaserActsGeometry` CTests (rotated & unrotated boundary), and documents frame conventions in `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md`. |
| `C4` | `97b3f452` | `4 files, +528/-181` | **Seeding fixes & proven calibration**: Removes thread-unsafe static maps (`s_indexMap`/`s_spacePointMap`), fixes 1-station uninitialized `Seed` scalar UB (**RF-02**) and unrotated `m_initialSurface`, wires `m_std_cluster = 0.0231`, enables `FixGetYNaN = true` + strict-weak-ordering seed sort, `UseLocalTangent = true` (forward & backward), and `SeedBFieldTesla = 0.473662` T (preserving `r * 0.3 * B * 1e-3`), adds C++ unrotated pole guard (`!rotated && m_covPhi < 1e-3`), and adds `CircleFitTrackSeedFixes_test.cxx`. |
| `C5` | `8cfca247` | `10 files, +541/-310` | **Kalman smoothing, unbiased residuals & rotated covariance defaults**: Enables non-aborting `CKF2.IsolateCandidateSmoothing = true` with atomic state rollback on RTS failure (**RF-01**), adapts all 3 `KalmanFitterTool::getUnbiasedResidual` overloads (`TSOS4Residual` in FASER frame), registers 5 `FaserActs.*` flags, configures `CKF2Config.py` (`covLoc0=0.0361`, `covLoc1=81.0`, `sigma_phi=1e-4` rotated / `3.3e-2` unrotated, `writeMeasurements=False`), cleans `CreateTrkTrackTool` `std::cout`, and adds `CandidateIsolatedSmoothing_test.cxx`. |
| `C6` | `5a5fff70` | `3 files, +333/-343` | **POCA vertexing & `FASERNU-05` PixelPreshower**: Adapts `PointOfClosestApproachSearchTool` to `GeometryRotation` (FASER-frame `IVertexingTool` contract, removes `mutable` members for MT safety, fixes `i + 1 < size()` heap OOB and `cov` `i < 5` loop, adds `initialize()` range validation) and adapts `m_usePixelPreshower` (`PixelLayer[0..3]` + `PreshowerScint[0..1]`) + vertex block in `NtupleDumperAlg.cxx` (keeping `NtupleDumperAlg.h` & `NtupleDumperConfig.py` at 0 diff). |
| `C7` | `0fe31d5e` | `7 files, +761/-852` | **Diagnostic ROOT writers hardening**: Adds `TruthPDGHelpers.h` (hadron/lepton charge & `ParticleHypothesis` lookup) and fixes real-data `*simData` segfaults, duplicate `TTree` leaks, stack OOB, branch desyncs, missing clears, multi-hit averaging bug, `navDir` backward-particle sign bug, and rotated truth consistency across `RootSeedWriteTool`, `RootTrajectorySummaryWriterTool`, and `RootTrajectoryStatesWriterTool` (**RF-03/04/05**). |
| `C8` | `17d5d485` | `2 files, +52/-16` | **CLI exposure & bugfixes**: Adds `--geometryRotation` / `--no-geometryRotation` (default `True`) and `--materialMap` to `faser_reco.py` and `faser_ntuple_maker.py`, fixes `{args.config}` -> `{args.cond}` crash in `faser_reco.py`, and fixes deprecated `--overflowFilt`, missing `f""`, and 4-station `--useIFT --CKFTrackType merge` `MergeTrackCfg` kwargs in `faser_ntuple_maker.py`. |

---

## Default Behavior & Safe Unrotated Fallback

Running `faser_reco.py` and `faser_ntuple_maker.py` with **zero extra flags** runs the full rotated tracking pipeline. Passing `--no-geometryRotation` to both scripts cleanly reverts to the unrotated frame, unrotated CVMFS material map, and safe unrotated angular prior (`sigma_phi = 3.3e-2`), backed by Python and C++ fail-fast guards.

| ConfigFlag / CLI Option | Gaudi Property | Default (`GeometryRotation = True`) | Unrotated (`--no-geometryRotation`) |
| --- | --- | :---: | :---: |
| `TrackingGeometry.GeometryRotation` / `--geometryRotation` (`--no-geometryRotation`) | `FaserActsTrackingGeometrySvc.GeometryRotation` | **`True`** | `False` |
| `TrackingGeometry.MaterialSource` / `--materialMap` | `FaserActsTrackingGeometrySvc.MaterialMapInputFile` | **`"RotatedInput"`** (bundled `material-maps-alma9-rotated-rowmajor.json.gz`; prioritizes `--materialMap` / `FASER_ACTS_MATERIAL_MAP` / CVMFS when deployed) | Auto-switches to CVMFS `material-maps-alma9.json` in `faser_reco.py` (`"COOL"` in `faser_ntuple_maker.py`) |
| `FaserActs.SeedBFieldTesla` | `CircleFitTrackSeedTool.SeedBFieldTesla` | **`0.473662` T** | `0.473662` T (legacy `0.55` T via flag override) |
| `FaserActs.UseLocalTangent` | `CircleFitTrackSeedTool.UseLocalTangent` | **`True`** | `True` (legacy `False` via flag override) |
| `FaserActs.FixGetYNaN` | `CircleFitTrackSeedTool.FixGetYNaN` | **`True`** | `True` (legacy `False` via flag override) |
| `FaserActs.FixSeedLocCovariance` | `CircleFitTrackSeedTool.covLoc0 / covLoc1` | **`True`** (`0.0361 / 81.0 mm²`) | `True` (`0.0361 / 81.0 mm²`; legacy `False` via flag) |
| Derived in `CKF2Config.py` | `CircleFitTrackSeedTool.covPhi / covTheta` | **`1.0e-6`** (`sigma_phi = 1.0e-4`) / **`8.41e-6`** (`2.9e-4`) | Auto-reverts to **`0.1089`** (`sigma_phi = 3.3e-2`) / **`8.41e-6`** |
| `FaserActs.IsolateCandidateSmoothing` | `CKF2.IsolateCandidateSmoothing` | **`True`** (non-aborting atomic rollback) | `True` (legacy `False` via flag override) |
| `CKF2Cfg(..., writeMeasurements=...)` | `RootTrajectorySummaryWriterTool.writeMeasurements` | **`False`** | `False` (`True` opt-in for diagnostics) |

**Fail-Fast Guards Verified (Smoke Gate S5)**:
1. `GeometryRotation=True` + unrotated `material-maps-alma9.json` -> immediate `ValueError: Illegal half-rotated state` before Athena starts.
2. `GeometryRotation=False` + `MaterialSource="RotatedInput"` -> immediate `ValueError: Illegal half-rotated state`.
3. `GeometryRotation=False` + sub-mrad `covPhi < 1e-3` -> immediate C++ `initialize()` failure (`Refusing sub-mrad static covPhi=1e-06 rad^2 with GeometryRotation=false`).
4. Column-major rotated material maps -> rejected by `verifyMaterialMapFrame()` and covered by both Python (`FaserActsRotatedMaterialMap_test`) and native ACTS C++ (`FaserActsFrameTransforms_test`) CTests.

---

## Critical Bugs Fixed (Beyond `5d881eb6` & Newly Caught `RF-01`–`RF-05`)

- **Dead-code & half-rotated geometry bugs in `5d881eb6`**: Wired `GeometryRotation` across all 8 context sites (previously hardcoded `false`), fixed `FaserActsDetectorElement::storeTransform(gas)` ignoring runtime rotation, eliminated `static thread_local` reference-aliasing UB in `FaserActsDetectorElement::transform()`, added `-opt`-active null/rotation guards, rotated `"World"` `CuboidVolumeBounds` `trafo`, bundled row-major rotated material map, and adapted `FaserActsGeometryBoundaryTestAlg`.
- **Downstream rotation gaps**: Completed `FASERNU-05` `m_usePixelPreshower` (`PixelLayer[0..3]` + `PreshowerScint[0..1]`) in `NtupleDumperAlg.cxx`, adapted `PointOfClosestApproachSearchTool` (removing `mutable` MT races, fixing `i + 1 < size()` heap OOB & `cov` `i < 5` loop), adapted all 3 `KalmanFitterTool::getUnbiasedResidual` overloads, and rotated `CircleFitTrackSeedTool::m_initialSurface`.
- **RF-01 (`CKF2.cxx`)**: Made `IsolateCandidateSmoothing` non-aborting on `GainMatrixSmoother` failure (`KalmanFitterError::SmoothFailed`), logging `ATH_MSG_WARNING` and atomically restoring pre-smoothing CKF states so downstream refit recovers instead of aborting Athena jobs (verified on outer-bore `100116` entries `[9247, 9495, 9637]`).
- **RF-02 (`CircleFitTrackSeedTool.{h,cxx}`)**: Zero-initialized all `Seed` scalar members (`c0, c1, cx, cy, r, chi2, momentum, charge, minZ`) fixing 1-station fallback UB, added empty-clusters guard, removed thread-unsafe `static` `s_indexMap`/`s_spacePointMap`, and added NaN-safe strict-weak-ordering comparator.
- **RF-03 (`RootSeedWriteTool.{h,cxx}`)**: Added missing `m_t_p.clear(); m_t_pT.clear();` (preventing cross-event branch corruption), guarded `*simData` and `siHitCollection` on real data, initialized `m_outputFile`/`m_outputTree`, fixed hadron charge signs (`TruthPDGHelpers.h`), rotated `pT`/`eta`, and fixed `navDir` for backward-going MC particles (`pz < 0`).
- **RF-04 (`RootTrajectorySummaryWriterTool.{h,cxx}`)**: Replaced `if (!truthParameters) { continue; }` (which desynchronized per-track TTree vector lengths) with `if (truthParameters) { ... }`, guarded both real-data `*simData` dereferences and `tracks.hasColumn("trackGroup")`, gated `measurement*` by `m_writeMeasurements`, removed duplicate `new TTree` leak, and fixed `navDir` for `pz < 0`.
- **RF-05 (`RootTrajectoryStatesWriterTool.{h,cxx}`)**: Fixed `std::array<double, 3> rMax_fit` stack buffer overflow (`eSize == 4`), fixed `siHitMap.count(...)` -> `hitIt->second.size()` multi-hit truth-averaging bug, fixed real-data `m_err_*/m_res_*/m_pull_*` vector desync, removed duplicate `new TTree` and duplicate `"chi2"` branch, while strictly preserving legacy `t_eQOP` (`1/MeV`) vs `eQOP_*` (`1/GeV`).

---

## Explicitly Excluded Out-of-Scope Changes

To keep this MR focused, minimal, and cleanly reviewable, the following changes are **100% excluded** (`0` occurrences verified across `git diff 9efc808c..HEAD`):

- **Zero exploratory seeding code**: No `SeedPreFilter`, `SeedImprovedDedup`, `SeedStripFieldFit`, `SeedMaxReducedChi2`, or `FaserFieldProfileGrid`.
- **Zero unrotated anisotropic Jacobian bloat**: No `UsePhysicalSlopeCovariance` or `UseAnisotropicSeedAngles` (rotated mode applies `sigma_phi = 1e-4` directly on the diagonal; unrotated mode reverts cleanly to `3.3e-2`).
- **Zero unrelated non-tracking physics/blinding changes**: No MR3 Reduced VetoNu Charge (`ReducedCharge`, `--timingPreset`, `NtupleDumperConfig.py`) and no MR4c Cable-Mapped Blinding (`BlindingVetoChargeThreshold`).
- **Zero diagnostic-only ablation scaffolding**: No `AbsPdgHypothesis`, `CkfMultipleScattering`, `CkfEnergyLoss`, or `OutputFaserFrame`.
- **8 neighbor files confirmed at `0` bytes net diff vs `master` (`9efc808c`)**: `NtupleDumperAlg.h`, `NtupleDumperConfig.py`, `TrackFinderFunction.{h,cxx}`, `CreateTrkTrackTool.h`, `KalmanFitterTool.h`, and `TruthBasedInitialParameterTool.{h,cxx}`.

---

## Pre-Compilation Code Review & Verification Summary

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, ACTS `v32.0.2`, `libchecker_gccplugins.so` enabled.

1. **Pre-Compilation Full-File Independent Review (16/16 Units PASS)**:
   - All 53 net files were audited line-1-to-EOF across 16 independent review units (`RU-01`–`RU-16`) before running `cmake`.
   - Caught **12 blocking P0/P1 findings (`2 P0 + 10 P1`, 11 distinct root-cause defects)** across 7 units (`RU-03`, `RU-04`, `RU-06`, `RU-08`, `RU-11`, `RU-13`, `RU-14`), including a `HEPMC3` raw-pointer `HepMC::barcode` compile error, an ACTS `v32.0.2` unit-test fixture mismatch proven via `libActsCore.so` disassembly, a missing `PathResolver.FindDataFile` method in Athena `24.0.41`, unretrieved `ServiceHandle` MT races, `-DNDEBUG`-stripped guards, and backward-particle `navDir` sign bugs. All 7 units passed independent Round-2 re-review (`0 P0 / 0 P1`).
2. **Tier-2 Per-Commit Atomic Build Gate (`C1`–`C8`)**: **8 / 8 commits PASS**, `0` thread-safety checker warnings, `0` new C++ compiler warnings (`2` pre-existing `Gaudi::Hive::currentContext()` hints in `C7`).
3. **Tier-3 Clean Full 236-Package Standalone Build**: **PASS** (`5,506 s`), **8 / 8 standalone CTests PASS**:
   - `GeoModelFaserUtilities_GeoGetIds_test_ctest` (`1.07 s`), `GeoModelFaserUtilities_GeoVisitVolumes_test_ctest` (`0.75 s`), `FaserActsGeometry_FaserActsFrameTransforms_test_ctest` (`0.73 s`), `FaserActsGeometry_FaserActsRotatedMaterialMap_test_ctest` (`1.95 s`), `FaserActsGeometry_FaserActsGeometryBoundary_test_ctest` (`10.82 s`), `FaserActsGeometry_FaserActsGeometryBoundaryUnrotated_test_ctest` (`7.78 s`), `FaserActsKalmanFilter_CandidateIsolatedSmoothing_test_ctest` (`0.45 s`), `FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest` (`0.46 s`).
4. **Local Smoke Gates (S1–S5)**: **5 / 5 PASS**:
   - **S1 (Default Rotated Parity vs internal `mr_integration` `R7`)**: **`0-ULP` bit-exact (`max_abs_diff = 0.0`)** across all 8 collections (`100116` & `110051`, 3-st/4-st × fwd/bwd); 3 outer-bore `100116` entries `[9247, 9495, 9637]` exit `rc = 0` (**RF-01**).
   - **S2 (`--no-geometryRotation` + legacy flags vs `official/master` `9efc808c`)**: **`0-ULP` bit-exact (`max_abs_diff = 0.0`)** across all 8 collections.
   - **S3 (Real Data `015849` & `020012` + MC `110051` + all 3 diagnostic writers + 4-station merge)**: `0` crashes, `0` branch desyncs, `0` `seed_summary` `m_t_p`/`m_t_QoverP` mismatches.
   - **S4 (`FASERNU-05` PixelPreshower & POCA Vertexing)**: End-to-end physical FASER coordinates verified on `TI12MC05` (`110051`) and `TI12Data05` (`020012`).
   - **S5 (Negative Fail-Fast Guards)**: `S5a`, `S5b`, `S5c` all fail cleanly (`rc = 1`) with explicit diagnostic errors.

---

## Full Physics Validation Results (HTCondor, 572 Shards)

All batch validation ran on CERN HTCondor using the standalone Tier-3 clean install with **default CLI ON** (zero extra tracking overrides; real-data controls additionally ran explicit `--no-geometryRotation`).

### 3-Way Physics Benchmark Scorecard

| Sample / Metric (Physical FASER Output) | `official/master` (`9efc808c`) | Stage-10 `mr_integration` (`R7`) | **This MR (Default ON)** | `Δ(New − R7)` |
| --- | ---: | ---: | ---: | ---: |
| Muon MC `100116` $\mu^+$ 3-st fwd Eff (`50,000` evts) [%] | `78.089` | `78.661` | **`78.661`** (`23,109/29,378`) | **`+0.000`** |
| Muon MC `100116` $\mu^+$ 3-st fwd Charge Mis-ID [%] | `0.314` | `0.043` | **`0.043`** (`10/23,109`) | **`+0.000`** |
| Muon MC `100117` $\mu^-$ 3-st fwd Charge Mis-ID (`50,000` evts) [%] | `0.601` | `0.063` | **`0.063`** (`15/23,936`) | **`+0.000`** |
| Muon `100116`/`100117` 3-st fwd `|Δ_asym|` [%] | `0.287` | `0.019` | **`0.019`** | **`+0.000`** |
| Dark Photon `110051` 3-st fwd Eff (`19,981/20,000` evts) [%] | `58.573` | `60.029` | **`61.375`** (`24,728/40,290`) | `+1.346`* |
| Dark Photon `110051` Half-Tail ($p_{\text{reco}}/p_{\text{truth}} < 0.5$) [%] | `37.837` | `11.696` | **`11.509`** (`2,846/24,728`) | `-0.187`* |
| Dark Photon `110051` 2-Track Pair OS Eff (`dp_pair`) [%] | `40.163` | `49.587` | **`49.919`** (`9,556/19,143`) | `+0.332`* |
| Dark Photon `110033` 3-st fwd Half-Tail (`10,000` evts) [%] | `12.361` | `7.886` | **`7.747`** (`920/11,875`) | `-0.138`* |
| Overlay Tier-2 Global C2R (`36` shards, `908,731` evts) [%] | `92.217` | `93.198` | **`93.198`** (`846,917/908,731`) | **`0.000`** |
| Overlay `16 mm` Crater `[13,21] mm` C2R [%] | `92.315` | `93.090` | **`93.090`** (`121,066/130,053`) | **`0.000`** |
| Overlay Close Pair $\Delta r_1 < 5\text{ mm}$ C2R [%] | `88.298` | `90.638` | **`90.638`** (`6,235/6,879`) | **`0.000`** |
| Real Data `015849` (2024) 4-st IFT Merge Tracks | `20,443` | `20,480` | **`20,478`** (`20,468` entries) | `-2`** |
| Real Data `020012` (2025 `FASERNU-05`) 4-st IFT Merge Tracks | `11,259` | `11,491` | **`11,491`** (`11,480` entries) | **`+0`** |

### Key Physics & Provenance Highlights

- **Exact Muon 6-Mode Coverage (`100116` & `100117`, `50k` each)**: Zero refit failures (`0`) and zero invalid `q/p` (`0`) across all 4 CKF modes (`3st/4st × fwd/bwd`) plus 3-st/4-st `merge` PHYS (`4st_merge`: Eff `87.08% / 87.15%`, cMis `0.0039% / 0.0113%`, `|Δ_asym| = 0.007%`, `q/p IQR68 = 0.0530 / 0.0543`).
- **`*` Dark Photon `110051`/`110033` Delta vs Stage-10 `R7` (`AbsPdgHypothesis = 11` vs `13`)**: Verified directly from Stage-10 `effective_config_json` that the internal Stage-10 `mr_integration` benchmark ran `110051`/`110033` with diagnostic electron hypothesis (`AbsPdgHypothesis = 11`), whereas this MR retains `official/master`'s standard production muon hypothesis (`13`), yielding `+1.35 pp` efficiency, `+0.33 pp` 2-track OS efficiency (`49.92%`, SS `2.18%`, swap `0.047%`), and `-0.19 pp` half-tail (`11.51%`). Under matched `muon=13`, Smoke Gate S1 confirms `0-ULP` bit-exact parity.
- **Dark Photon POCA Vertexing & Exact 9-Layer P/F/S**: POCA vertexing operates cleanly in physical FASER coordinates (`110051` 3-st fwd: `15,449` vertices, `77.32%`, `z_med = -198.8 mm`, `pz0_med = 248.1 GeV`, `chi2_med = 0.331`; `110033`: `5,544` vertices, `55.44%`, `z_POCA - z_truth` median `26.2 mm`, `IQR68 = 174.6 mm`). Exact `test_pResolution` 9-layer P/F/S distributions across `19,981/20,000` `110051` events (`70,221`–`67,753` raw entries/layer) show sharp zero-centered peaks at every layer, eliminating the broad unrotated low-momentum plateau.
- **Transparent Note on 19 Skipped Extreme `110051` EM-Shower Events (`0.095%`)**: During 4-CKF + backward reconstruction of the full 20-file `110051` sample, **19** single events (`0.095%`) exceeded a `1200 s` per-shard combinatorial shower timeout and were cleanly isolated in `skipped_extreme_events.json` while recovering 100% of all 76 clean neighbor events (`19,981 / 20,000 = 99.905%` coverage, zero duplicate EventKeys).
- **`**` Real Data `015849` `-2` Tracks (`-3` Entries) vs Stage-10 `R7` & `020012` PixelPreshower**: Stage-10 `mr_integration` included MR3 (`reduced_charge` `+4` branches: `595` vs `591` on `015849`, `622` vs `618` on `020012`) and MR4c (CaloNu cable-mapped blinding), both intentionally excluded from this MR to keep `NtupleDumperAlg` behavior aligned with `official/master`. On 2025 Run `020012` (`FASERNU-05`), parity is exact (`11,480 == 11,480` entries, `11,491 == 11,491` tracks); across `10,836` eventID-matched single-track events (`Rot Default ON` vs `--no-geometryRotation`), all 12 `PixelLayer[0..3]` and `Preshower{Front,Rear}` extrapolations agree to median `|ΔY| = 1.39–5.00 µm` and `|ΔX| = 0.127–0.152 mm`, while median track $\chi^2/\text{NDF}$ improves (`1.212` vs `1.368` on `020012`; `1.097` vs `1.176` on `015849`).

---

## Known Out-of-Scope Legacy Consumers

StoreGate `TrackCollection` stores tracks in the active ACTS frame (`(z_F, y_F, -x_F)` when `GeometryRotation = True`), and `NtupleDumperAlg` converts all `PHYS` ntuple outputs back to physical FASER coordinates. Legacy/offline consumers not used in standard `faser_reco.py` -> `faser_ntuple_maker.py` production (`faserMDC_reco.py`, `NeutrinoSearchAlg.cxx`, `TwoTrackOverlayNTuplerAlg`, `CKF2Alignment.py`, `CombinatorialKalmanFilterAlg`, standalone `FaserActsKalmanFilterAlg`, disabled `RootAlignmentDerivativesWriterTool` / `PerformanceWriterTool`, offline material-mapping tools, and legacy `FaserActsPatternRecognition` / `TrackFinders`) are explicitly catalogued in `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md` (§4).

---

*CERN EOS Validation Archives*:
- Full verification audit: [final_verification_audit.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/final_verification_audit.md)
- Merged validation summary & 6-figure report: [validation_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/validation_summary.json), [all_figures.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/all_figures.pdf)
- Detailed Chinese Stage-12 workbook: [2026-12-04_stage12_sazhang_combined_mr.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/workbook/2026-12-04_stage12_sazhang_combined_mr.md)
