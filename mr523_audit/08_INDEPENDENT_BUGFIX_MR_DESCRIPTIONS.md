# Independent Bugfix, Material, and Optional-Feature Merge Request Descriptions

Standalone GitLab Merge Request descriptions for the seven branches split out of the MR `!523` audit. Together with **`MR A`** (`review/geometry-rotation-core`, `3407af97`, `16/16` CTests, in `07_GEOMETRY_ROTATION_MR_DESCRIPTION.md`), the eight branches form a verified **0-conflict DAG** (`12/12` pairwise + `1/1` full-stack = `13/13` `git merge-tree --write-tree` checks PASS, `0` conflicts, `0` binary files; `validation/fullstack-v3` `e92eed79`, tree `ea5eb3d30545`, `27/27` CTests PASS; `289/289` across all 13 active builds):

- **Layer 1 (base `master` `43dc6000`)**: `MR B0` (`432aae34`, `9/9` CTests) and `MR A` (`3407af97`, `16/16` CTests) are **mutually independent** and merge in either order with `0` conflicts into **`BASE_A`** (`739978fe`, tree `895e37f124c5`, `17/17` CTests PASS).
- **Layer 2a — Tracking bugfix & optional stack (base `BASE_A` `739978fe`)**: `MR B3` (`77782ba2`, `21/21`) -> `MR B2` (`d2f268ae`, `22/22`) -> `MR B1` (`9fdbf53c`, `23/23`) -> `MR D` (`172700e9`, `24/24`).
- **Layer 2b — Orthogonal material-map MRs (base `BASE_A` `739978fe`)**: `MR C1` (`8c44ff7f`, `20/20`) and `MR C2` (`29849731`, `17/17`), zero-conflict against each other and every branch in Layer 2a.

---

## 1. MR B0: `review/prereq-cli-safety`

### Title
`Fix real-data ntuple CLI, 4-station merge wiring, low-hit nDoF/purity/branch-sync, Layer-1 writer safety, and CKF2 refit counters`

### Metadata
- **Source branch**: `review/prereq-cli-safety` (`432aae34`)
- **Target branch**: `master` (`43dc6000`)
- **Diffstat**: `25 files changed, +1,624 / -223` (net `+1,401`, `0` binaries)
- **CTests**: `9/9` PASS (`NtupleDumper_FaserNtupleMakerCLI_test`, `NtupleDumper_LowHitPurityAndBranchSync_test`, `Reconstruction_WriterLayer1Safety_test`, `FaserActsGeometryBoundary_test`, and 5 `Reconstruction_ProdReco*` tests)
- **Merge conflicts with `!529` / `MR A`**: `0` in either merge order (`432aae34 x da076044` -> `be46fb67e065`; `432aae34 x 3407af97` -> `895e37f124c5`, forming `BASE_A` `739978fe`). `MR A` carries the identical R1 `NtupleDumperAlg` fix and `NtupleDumper_LowHitPurityAndBranchSync_test` (guarded via `if(NOT TARGET NtupleDumperTestComponents)`), so `MR B0` and `MR A` can be merged independently in either order.

### Problem Statement & Changes
1. **CLI crash fixes (`faser_ntuple_maker.py`, `faser_reco.py`)**:
   - Replaced removed `DoOverflowFilter` kwarg on `NtupleDumperAlg` with a deprecation warning (`3/3` real-data ntuple crashes on `master` -> `0`), added an empty-directory guard at `faser_ntuple_maker.py:160`, and fixed the missing `f`-prefix at `faser_ntuple_maker.py:225`.
   - Fixed `--useIFT --CKFTrackType merge` (`faser_ntuple_maker.py:368-383`) to pass `TrackCollectionForward`/`TrackCollectionBackward`/`MergeTrackCollection` to `MergeTrackCfg` and point `NtupleDumperAlg` at `CKFTrackCollectionMerge` instead of `CKFTrackCollectionMergeWithoutIFT`.
   - Fixed `{args.config}` -> `{args.cond}` in `faser_reco.py` (`27/27` raw CLI crashes on `master` -> `0`).
2. **Low-hit `nDoF` clamp, matcher-consistent purity, and branch-length sync (`CreateTrkTrackTool.cxx`, `NtupleDumperAlg.cxx`)**:
   - Clamped `nDoF = std::max(0, static_cast<int>(track.nMeasurements()) - 5)` in `CreateTrkTrackTool.cxx` to stop unsigned underflow to `-2147483648` on `<5`-hit tracks.
   - Counted `Tracker::FaserSCT_ClusterOnTrack` measurements directly (`nSctMeasurements`, matching `TrackTruthMatchingTool`), guarded `m_DoF > 0` before `chi2 / nDoF`, and moved `m_hitSet`/`m_nMeasurements` `push_back` after all track filters. This eliminates `5,169` branch-length-mismatched events in `B0` (`5,574` in `B1`) -> `0` across all 12 R1-fixed arms and corrects low-hit `t_truthHitRatio` (live verified on `110038_f00:780` bwd `3/4 = 0.75` and `100047:1712` bwd `1/3 = 0.333333`).
3. **Minimal Layer-1 diagnostic writer safety (`RootSeedWriteTool`, `RootTrajectorySummaryWriterTool`, `RootTrajectoryStatesWriterTool`)**:
   - Guarded real-data null `simData`, missing `SiHit`, and failed truth-extrapolation branch sync in Layer 1 (`WriterLayer1Safety_test`) so diagnostic runs cannot crash before `MR B3` lands.
4. **CKF2 4-bucket refit counter closure, `iseed`, and null/lifetime guards (`CKF2.{h,cxx}`, `Measurement.h`, `KalmanFitterTool.cxx`, `OverlayRDOAlg.cxx`, `SelectRDOAlg.cxx`, `FaserActsLayerBuilder.cxx`)**:
   - Added 4 mutually exclusive refit buckets (`not_attempted`, `succeeded`, `fallback_ckf`, `no_output`) with exact closure check `total == selected` and derived `failed = fallback_ckf + no_output`.
   - Fixed `seedNumber(track) = static_cast<unsigned int>(iseed)` in `CKF2.cxx` (replacing unincremented `nSeed - 1` `UINT_MAX`; this fix belongs to `MR B0`, not downstream branches) and guarded `allTracks.sort` against non-finite `chi2`.
   - Stored `MeasurementCalibrator` by value in `ActsInterop/Measurement.h` and added null guards in `KalmanFitterTool`, `OverlayRDOAlg`, `SelectRDOAlg`, and `FaserActsLayerBuilder`.

### Validation (`B0_prereq` vs `B0` in Phase F-v4)
- **Zero-drift gate**: Exact `0.0` (`+0/-0`, `max|dp/p| = 0.0`, `max|dx| = 0.0 mm`) on all non-merge samples: `mc_3st_muons` (`8,018` fwd / `8,132` bwd), `mc_4st_muons` (`3,109` fwd / `3,219` bwd), `mc_3st_dark_photon` (`11,941` fwd / `11,148` bwd), `mc_3st_hadronic_p5` (`2`/`6`), P4 overlay (`110,875`), `real_data_fasernu04_fwd` (`69`), and `real_data_fasernu05` (`97` events / `98` tracks).
- **4-station `merge` CLI fix (`mc_4st_muons_merge`) — charge-ID gain and disclosed efficiency trade-off**:
  - Switching from 3-station `MergeWithoutIFT` (`0.0%` IFT) to real 4-station `Merge` (`98.0%` IFT) improves momentum resolution `sigG 0.0921 -> 0.0661`, cuts `left<0.5` `4.72% -> 1.87%`, and improves charge ID **`81` vs `25` degraded (`p = 4.48e-8`, median improved `truth_p = 1.54 TeV`; `>=1 TeV`: `54/7`, `p = 4.32e-10`)**.
  - **Efficiency cost**: Fiducial efficiency changes `2,741 -> 2,725 / 2,842` (`96.45% -> 95.88%`, `-0.563 pp`, `+19/-35`, `p = 0.0402`), and Run `015849` real-data merged tracks move `82 -> 77` (`+1/-6`). Root-cause forensics (`stage21_forensics.md`) account for all `35` lost fiducial keys:
    - **`7/35`** (and `15/220` `bwd_only` events): pre-existing `MergeTracksAlg` ranking bug selects `{st0, st1, st2}` forward tracks over valid `{st1, st2, st3}` backward tracks by hit count before `NtupleDumperAlg` drops `st3 == 0` (tracked as a follow-up fix).
    - **`28/35`**: softer muons (overall lost median `truth_p = 53.5 GeV`, `24/35` in `p2_4st_100116/100117`) lost to deflection/scattering across the `1.9 m` IFT–St1 gap in 4-station CKF.
- **Closure**: `raw_reco_fail`: `27 -> 0`; `raw_ntup_fail`: `3 -> 0`; `4,656 + 279,600 + 1 + 0 = 284,257` exact 4-bucket CKF2 closure (`0` failures).

---

## 2. MR B3: `review/tracking-bugfix-writers`

### Title
`Harden ACTS diagnostic writers, unify TruthPDGHelpers via TruthUtils/ACTS, and fix alignment derivative bounds`

### Metadata
- **Source branch**: `review/tracking-bugfix-writers` (`77782ba2`)
- **Target branch**: `BASE_A` (`739978fe`)
- **Diffstat**: `21 files changed, +3,433 / -1,807` (net `+1,626`, `0` binaries)
- **CTests**: `21/21` PASS (adds `RootTrajectoryStatesWriter_test`, `RootSummaryAndSeedWriter_test`, `RootAlignmentDerivatives_test`, `TruthPDGHelpers_test`)
- **Merge conflicts with `MR C1` / `MR C2`**: `0` (`de228731588c` / `0f92ef3e2de1`)

### Problem Statement & Changes
1. **`RootTrajectoryStatesWriterTool`**: Fixed `rMax_fit[3]` stack OOB write (`eSize == 4`), duplicate `new TTree` leak, duplicate `"chi2"` branch, null cluster guards, integer sentinels (`-9`/`-1`), multi-hit `SiHit` averaging, `q/p` (`MeV^-1 -> GeV^-1`) and `time` (`ns -> c*t [mm]`) residual/pull units (keeping legacy `t_eQOP`/`t_eT` units), real-data branch alignment, and `Eigen::LDLT` SPD checks on `eUnbiased` downdates.
2. **`RootTrajectorySummaryWriterTool` & `RootSeedWriteTool`**: Wired `isMC` in `CKF2Config.py`/`TI12CKF2Config.py`; fixed uninitialized pointers, missing `m_extrapolationTool.retrieve()`, `!truthParameters` sync, missing `m_t_p.clear()`/`m_t_pT.clear()`, and `counts > 1` cluster exceptions; extracted `WriterDiagnosticHelpers.h` and `TruthExtrapolationHelpers.h`; added rotated-frame GeoModel `pT`/`eta` in the 3 diagnostic writers.
3. **`TruthPDGHelpers.h`**: Replaced ad-hoc charge sign heuristics with `MC::charge3(pdgId) / 3.0` (`TruthUtils/HepMCHelpers.h`) and `Acts::findMass`, covering neutral dark photons (`PDG=32`), mesons/baryons, and 10-digit nuclear codes (`+/-10LZZZAAAI`).
4. **`RootAlignmentDerivativesWriterTool`**: Widened `|deri_x_x - 1.0| <= 2.0` to symmetric `|deri_x_x| <= 3.0` (recovering 180-deg flipped modules at `deri_x_x ~ -1.0`), fixed `save = true` overwrite inside the state loop, added null/div-by-zero/sentinel (`-9999.`/`-99999.`) guards, and kept `MR A`'s rotated-mode `ATH_MSG_FATAL` guard.

### Validation
- `21/21` CTests PASS, covering real-data (`!isMC`), non-SPD `eUnbiased`, 180-deg flipped modules, `PDG=32`, and heavy nuclei.
- With `noDiagnostics = True`, default reconstruction is unchanged; live replay with all 3 writers enabled on `110038_f00:780` matches archived `B7` track kinematics identically.

---

## 3. MR B2: `review/tracking-bugfix-seeding`

### Title
`Fix CircleFitTrackSeedTool MT safety, numerical guards, O(N) extraction, station fallback, and CKF2 secondary pruning`

### Metadata
- **Source branch**: `review/tracking-bugfix-seeding` (`d2f268ae`)
- **Target branch**: `MR B3` (`77782ba2`)
- **Diffstat**: `10 files changed, +1,493 / -445` (net `+1,048`, `0` binaries)
- **CTests**: `22/22` PASS (adds `CircleFitTrackSeedFixes_test`)
- **Merge conflicts with `MR C1` / `MR C2`**: `0` (`d0336c8b3fb0` / `f8ac7e662049`)

### Problem Statement & Changes
1. **AthenaMT data races (`CircleFitTrackSeedTool.{h,cxx}`, `CKF2.{h,cxx}`)**: Removed mutable `static` maps `s_indexMap`/`s_spacePointMap` and `static size_t TrackInfo::nClusters`, replacing them with event-local state and bounds-checked bitsets.
2. **`CircleFit` / `LinearFit` numerical hardening (`CircleFitTrackSeedHelpers.h`)**: Added centered two-pass `Cov_xy`, finite/collinear `20 TeV` straight-track fallback (`r == 0`, eliminating `NaN` `chi2` seeds and strict-weak-ordering UB), unconditional negative-discriminant clamping in `getY()`, and positive-finite config validation in `initialize()`.
3. **Dense indexing, $O(N)$ extraction, and post-validation station fallback**: Kept `used_clusters`/`sourceLinks`/`measurements` 1-to-1 synchronized after null-cluster/masked-layer filters, hoisted segment `trackParameters` extraction to $O(N)$, fixed greedy deduplication termination (`selectNonOverlappingSeeds`), and filtered invalid seeds before checking `validSeeds.size() < 2`.
4. **`CKF2` `MinNumberMeasurements` wired with `<=`**: Preserves `master`'s `nMeasurements <= 12 || overlap > 6` pruning of `6+6=12` 2-station chimeric ghosts (earlier `<` caused `5.9x` `lt>=3` ghosts and dropped `<2 mm` close-pair efficiency `85.67% -> 73.04%`) while always keeping `allTracks.front()` for 2-station / Pilot Data primaries.

### Validation
- `22/22` CTests PASS (`CircleFitTrackSeedFixes_test` tests collinear `20 TeV` fallback, greedy termination, dense indexing, post-validation fallback, `6+6=12` ghost pruning vs 13-hit secondary & Pilot Data primary preservation, and 4-thread concurrency).

---

## 4. MR B1: `review/tracking-bugfix-fitter`

### Title
`Fix 4-station IFT and pre-update innovation outlier cuts, add direct-Trk wafer-surface refit, and gate rotated fitter defaults on ActsGeometryRotation`

### Metadata
- **Source branch**: `review/tracking-bugfix-fitter` (`9fdbf53c`)
- **Target branch**: `MR B2` (`d2f268ae`)
- **Diffstat**: `14 files changed, +2,252 / -189` (net `+2,063`, `0` binaries)
- **CTests**: `23/23` PASS (adds `KalmanFitterCovarianceInflation_test` including `testDirectTrkRefitTiltedWaferSurfaceBasis`)
- **Merge conflicts with `MR C1` / `MR C2`**: `0` (`f76d4faf4927` / `c56f07f61587`)

### Problem Statement & Changes
1. **4-station IFT exclusion & pre-update innovation $\chi^2$ (`TrackFitterFunction.{h,cxx}`, active in OFF and ON)**:
   - `UseStationIdForIFT` (default `true`): replaces `!530`'s dead `z < -2000 mm` check (IFT sits near `z_F = -1860.15 mm`) with `FaserSCT_ID::station(id) == 0` (`z_F < -100 mm` fallback).
   - `UsePreUpdateInnovationChi2` (default `true`): evaluates pre-update innovation $\chi^2 = r^\top (V + H P H^\top)^{-1} r$ with periodic `eBoundPhi` wrapping and unbiased-residual protection.
2. **Direct-`Trk` wafer-surface refit fix (`KalmanFitterTool.{h,cxx}`, `KalmanFitterHelpers.h`)**:
   - Added `buildDirectTrkRefitSourceParameters` so direct `Trk::Track*` refit (when `front()` is a silicon wafer state rather than a target-plane `fittedParams` state) projects the stored covariance from its actual wafer/origin basis instead of flipping `loc1` on a `(+y_F, +x_F, -z_F)` target plane. Verified by `testDirectTrkRefitTiltedWaferSurfaceBasis`.
3. **Rotation-gated refit transport, full-matrix seed inflation, and seed prior (`KalmanFitterTool.{h,cxx}`, `CKF2.{h,cxx}`, `CKF2Config.py`, `TI12CKF2Config.py`)**:
   - Reuses `KalmanFitterTool::m_transportPropagator`, clamps origin shifts without crossing hit 0, adds native `TrackProxy` refit (`RefitTransportMode=2`), fixes double diagonal `10x` seed-inflation scaling (`FullMatrixSeedInflation`), and sets precision/stereo `covLoc0/1 = (0.0361, 81.0) mm^2`.
   - Enabled **only when `ActsGeometryRotation = True`**; OFF keeps `master` defaults (`FullMatrixSeedInflation=False`, `RefitTransportMode=0`, `covLoc0/1 = (81.0, 0.0361)`).

### Validation & Ablation Scope
- **Part 1 ablation (`192/192` shards, `16` arms × `12` high-power shards)** motivated ON-only gating: in OFF mode, `F2` (`FullMatrixSeedInflation`) caused `-2,528` P4 overlay (`p = 0.0`) and `-250` P3 POCA, and `F3` (`covLoc0/1` swap) degraded 3-st `>=1 TeV` `qmis` (`6.38% -> 8.99%`); in ON mode, `F2` had no P4/POCA penalty (`+3`, `p = 0.508`) while lifting 4-st eff `93.53% -> 94.82%`, and `F3` drove `+322` P4 overlay (`p = 8.83e-14`, `<2 mm` `86.92% -> 88.83%`).
  - *Ablation scope caveat*: `F5` (`UseStationIdForIFT`) was `True` across all 16 arms, ON did not independently toggle `F4` or `F6`, and the early ablation build `bd4ed9cd` had `ctest_rc = 8` (`5/14` pre-fix test failures, including OFF B-field propagator roundtrip in `KalmanFitterCovarianceInflation_test`), separate from final `MR B1` (`9fdbf53c`, `23/23` CTests PASS).
- **Phase F-v4 OFF check (`B6 vs B0_prereq`)**: Large OFF regressions are eliminated (`P4` `+51/-9`, `p = 3.09e-8`; `P3` fwd fiducial `+38/-55`, `p = 0.097`; `P3` POCA `5,717 -> 5,712`, `+20/-25`, `p = 0.551`). We do not claim formal statistical equivalence because small residual shifts remain from the always-on outlier/seeding fixes.
- **Phase F-v4 ON pure MR B delta (`B7 vs B5`)**: P4 overlay **`+1,129/-761` (`+368`, `p = 2.49e-17`, `<2 mm` `86.92% -> 88.87%`)**, 4-st `merge` eff **`95.99% -> 96.69%` (`+22/-2`, `p = 3.59e-5`)**, 4-st `fwd` eff `94.65% -> 95.39%` (`+26/-5`, `p = 1.92e-4`), P3 POCA `6,067 -> 6,129` (`+157/-95`, `p = 1.13e-4`), `0` refit failures, `-13,517` WARNINGs (`87,966 -> 74,449`), and `-1,374` ERRORs (`7,342 -> 5,968`). On 4-st `fwd >= 1 TeV` `qmis`, paired common is `4/0` (`p = 0.125`, suggestive only).
- **Separate combined comparison (`B7 vs B6`)**: Adds rotation + equatorial `covPhi` + ON-gated B1 defaults (`P4` `+2,078/-738`, `p = 3.13e-146`; 4-st `fwd >= 1 TeV` `qmis` `14/0`, `p = 1.22e-4`); do not conflate `B7 vs B6` with the pure MR B delta `B7 vs B5`.

---

## 5. MR C1: `review/material-map-mapping`

### Title
`Fix ACTS v32 material-map JSON normalization, rotated mapping/writers, configs, and hardened validator`

### Metadata
- **Source branch**: `review/material-map-mapping` (`8c44ff7f`)
- **Target branch**: `BASE_A` (`739978fe`)
- **Diffstat**: `21 files changed, +2,332 / -350` (net `+1,982`, `0` binaries)
- **CTests**: `20/20` PASS (adds `MaterialMapMapping_test`, `MaterialMappingConfigs_test`, `MaterialMapValidator_test`)
- **Merge conflicts with `MR C2` / `MR B3..B1` / `MR D`**: `0` across all pairs (`C1 x C2` -> `7ac6390f412f`)

### Problem Statement & Changes
1. **ACTS `v32.0.2` JSON serialization bug (`MaterialMapJsonNormalization.h`, `FaserActsMaterialJsonWriterTool.{h,cxx}`)**: Fixes transposed `Transform3` rotation blocks serialized by ACTS `v32.0.2` relative to its reader for `Surfaces` and `Volumes`, with atomic output handling.
2. **Rotated material-mapping workflow & thread-safe writer (`FaserActsMaterialMapping`, `FaserActsSurfaceMappingTool`, `FaserActsVolumeMappingTool`, `FaserActsMaterialTrackWriterSvc`, `FaserActsMaterialMapping_jobOptions.py`, `FaserActsWriteTrackingGeometryConfig*.py`, `doc/material_map_regeneration.md`)**: Wires rotation through mapping/export jobs and hardens ROOT writer thread safety.
3. **Hardened `validate_or_rotate_material_map.py` (R4 / P1-2)**: Validates positive-bin silicon approach coverage, transverse centering (`|x|, |y| <= 1.0 mm`), surface counts, duplicate GIDs, positive `Ar`/`Z` for positive thickness, and rejects non-zero material on `sensitive != 0` GIDs by default (with explicit `--allow-sensitive-material` opt-in).

### Validation
- `20/20` CTests PASS. Live CLI probes (`r4_negative_probes.txt`) pass positive validation on CVMFS `material-maps-alma9.json` (`22` surfaces, `86,024` positive bins, `0` positive sensitive) and **`7/7` negative probes** (`combined_negative`, `zeroed_active_plane_only`, `missing_active_plane`, `duplicate_gid`, `nonpositive_Ar_Z`, `sensitive_nonzero_only` rejected by default and accepted only with `--allow-sensitive-material`, and `P1-2` `shifted_silicon_x250` `+250 mm` x-shift on `vol=25|lay=2|apr=1`).

---

## 6. MR C2: `review/material-map-geometry`

### Title
`Eliminate passive scintillator overlaps with 4-approach-surface IFT envelope preserving Station 0 material planes`

### Metadata
- **Source branch**: `review/material-map-geometry` (`29849731`)
- **Target branch**: `BASE_A` (`739978fe`)
- **Diffstat**: `8 files changed, +422 / -78` (net `+344`, `0` binaries)
- **CTests**: `17/17` PASS
- **Merge conflicts with `MR C1` / `MR B3..B1` / `MR D`**: `0` across all pairs (`C1 x C2` -> `7ac6390f412f`)

### Problem Statement & Changes
1. **Passive overlaps & Veto geometry (`FaserActsLayerBuilder.{h,cxx}`, `CuboidVolumeBuilder.{h,cxx}`, `FaserActsTrackingGeometrySvc.{h,cxx}`)**: Eliminates passive layer overlap warnings in CTests and fixes Veto Y half-length / volume-boundary insets.
2. **4-approach-surface Station 0 envelope (`FaserActsLayerBuilder.cxx`)**: Encloses +/-7 mm multi-epoch IFT shifts (`approach==3/4`) while keeping nominal Station 0 `approach==1` material planes at `-1883.11 / -1851.61 / -1820.11 mm`.
3. **Approach-surface ownership (`CuboidVolumeBuilder.h`)**: Stores approach surfaces via `std::vector<std::shared_ptr<const Acts::Surface>>`.

### Validation & Caveat
- `17/17` CTests PASS. `material_v3.csv` (`mrc2_geometry`) confirms `FASERNU-04` `12/12` (`OFLCOND-FASER-04` and `-06`), `FASERNU-05` `12/12`, `FASER-01` `9/9`, `OFF == ON` (`max|dtX0| = 0.0`, `wafer_attached_count = 0`).
- **Caveat (`§4`)**: `FaserActsLayerBuilder.cxx:59-104` subdivides co-located passive sub-volumes evenly along `z` to remove overlaps; this is a geometric approximation and requires dedicated Geantino / integrated-$X_0$ verification before concluding physical material equivalence.

---

## 7. MR D: `review/optional-features`

### Title
`Add opt-in CircleFit kinematic options (UseLocalTangent, SeedBFieldTesla, anisotropic covPhi) and CKF2 IsolateCandidateSmoothing`

### Metadata
- **Source branch**: `review/optional-features` (`172700e9`; `D1` `6b463e1c`, `D2` `172700e9`)
- **Target branch**: `MR B1` (`9fdbf53c`)
- **Diffstat**: `11 files changed, +771 / -10` (net `+761`, `0` binaries)
  - `D1` (`6b463e1c`): `6 files, +213 / -10` (`UseLocalTangent`, `SeedBFieldTesla`, `anisotropicRotatedCovPhi`)
  - `D2` (`172700e9`): `7 files, +558 / -0` (`IsolateCandidateSmoothing` + `Eigen::LDLT` SPD rollback)
- **CTests**: `24/24` PASS (adds `CandidateIsolatedSmoothing_test` and extends `CircleFitTrackSeedFixes_test`)
- **Merge conflicts with `MR C1` / `MR C2`**: `0` (`8962e0fcf9ed` / `b3d3653e70cf`; full-stack `e92eed79` tree `ea5eb3d30545`, `0` conflicts)

### Problem Statement & Changes
All 3 switches are **default OFF**:
1. **`D1` (`6b463e1c`)**: `UseLocalTangent` (analytical circle tangent with `hasSafeDirectionZ()` turnaround fallback), `SeedBFieldTesla` (default `0.55 T`), and `anisotropicRotatedCovPhi` (`sigma_phi = 1e-4 rad`, requiring `useLocalTangent=True` under rotation).
2. **`D2` (`172700e9`)**: `IsolateCandidateSmoothing` running per-candidate RTS smoothing with `Eigen::LDLT` SPD validation and atomic rollback on any RTS error, non-finite value, or non-SPD covariance.

### Validation & Single-Factor Decomposition (Phase F-v4 `phase_f_v4_mrd`, `48/48` Shards = `4` Arms × `12` High-Power Shards)
- **Default-OFF byte-exact closure (`B8_def vs B7`)**: Verified **`0 / 3,250,073` differing elements across all `1,880` exported NPZ arrays** (`12/12` shards, `+0/-0`, `max|dp/p| = 0.0`, `max|dx| = 0.0 mm`, overlay `0/0`).
- **Single-factor decomposition (all vs `B8_def` on the same `12` shards)**:

| Arm | Active Switch(es) | P4 Overlay (`110,875` ev) net / `p` | `<2 mm` c2R | Dark Photon (`2k` ev) `qmis` / McNemar `p` | Dark Photon POCA / `p` |
| --- | --- | --- | :-: | --- | --- |
| **`B8_def`** (= `B7`) | None (all default OFF) | baseline (`102,958`, `92.860%`) | `88.87%` | `3.52%` (`108/3,064`) | `1,531` |
| **`B8_smooth`** | `IsolateCandidateSmoothing` only | `0` (`0/0`, `p = 1.0`; kinematics/POCA exact `0.0`, `1` `rmax` diff `0.01073 mm`) | `88.87%` | `3.52%` (`0/0`, `p = 1.0`) | `1,531` (`p = 1.0`) |
| **`B8_tan`** | `UseLocalTangent` only | **`+93` (`+242/-149`, `p = 2.96e-6`)** | **`89.98%`** | **`3.72%` (`0/6`, `p = 0.0312`)** | `1,538` (`p = 0.0654`) |
| **`B8_tancov`** | `UseLocalTangent` + `anisotropicRotatedCovPhi` | **`+133` (`+327/-194`, `p = 6.11e-9`)** | **`89.86%`** | `3.66%` (`2/7`, `p = 0.180`) | `1,542` (`p = 0.0433`) |

- **Exact scope of `IsolateCandidateSmoothing` (`P2-1`)**: Unlike default-OFF `B8_def vs B7` (`0 / 3,250,073` byte-exact), enabling `IsolateCandidateSmoothing` alters a handful of internal track `rmax` metadata entries:
  - `B8_smooth vs B8_def`: **`1 / 3,250,073`** elements differs (`1` `bwd_trk_rmax` diff `0.01073 mm` on `abl_p3_3st_110051_f00`).
  - `B8 vs B8_tancov`: **`3 / 3,257,456`** elements differ (`2` `bwd_trk_rmax` up to `0.585 mm` on `110051_f00`/`f02` and `1` `fwd_trk_rmax` `0.563 mm` on `110038_f01`; none crossing `95 mm`).
  - Across both comparisons, all start kinematics (`x0/y0/z0/p0`), charge, POCA vertices, and P4 overlay decisions (`0/0`) are exact `0.0`, confirming `UseLocalTangent` (`+93`) + `anisotropicRotatedCovPhi` (`+40`) drive the entire `+133` overlay gain alongside the small dark-photon `qmis` cost (`B8_tan` `0/6`, `p = 0.0312`; `B8_tancov` `2/7`, `p = 0.180`). On full 31-shard `B8 vs B7`, dark-photon `qmis` is `10/16` (`p = 0.327`) and 4-st `>=1 TeV` `qmis` is `0/1` (`p = 1.0`).
- **Recommendation**: Keep all 3 switches **default OFF** pending team discussion of whether the close-pair overlay gain justifies the opt-in complexity or the dark-photon `qmis` trade-off.
