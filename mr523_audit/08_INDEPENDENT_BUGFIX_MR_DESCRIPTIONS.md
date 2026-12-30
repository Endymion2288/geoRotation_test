# Independent Bugfix, Material, and Optional-Feature Merge Request Descriptions

This document contains standalone GitLab Merge Request descriptions for the seven non-core branches split out of the MR `!523` audit. Together with **`MR A`** (`review/geometry-rotation-core`, `a44e6faa`, described in `07_GEOMETRY_ROTATION_MR_DESCRIPTION.md`), these eight branches form a verified **0-conflict DAG** (`11/11` pairwise + `1/1` full-stack `git merge-tree --write-tree` checks PASS, `0` conflicts, `0` binary files):

- **Layer 1 (base `master` `43dc6000`)**: `MR B0` (`5420395e`) and `MR A` (`a44e6faa`) merge cleanly with 0 conflicts into **`BASE_A`** (`0f6000ac`).
- **Layer 2a — Linear tracking bugfix & optional stack (base `BASE_A` `0f6000ac`)**: `MR B3` (`5e9777c8`) -> `MR B2` (`6127061e`) -> `MR B1` (`d7e13cca`) -> `MR D` (`74a3e030`).
- **Layer 2b — Orthogonal material-map MRs (base `BASE_A` `0f6000ac`)**: `MR C1` (`cf4cf105`) and `MR C2` (`f7b2d67e`), each verified 0-conflict against each other and against every branch in Layer 2a.

---

## 1. MR B0: `review/prereq-cli-safety`

### Title
`Fix real-data ntuple CLI, 4-station merge wiring, faser_reco args.cond, CKF2 refit counters, and null/lifetime guards`

### Metadata
- **Source branch**: `review/prereq-cli-safety` (`5420395eda416a479b501732b580c88f1b5e9292`)
- **Target branch**: `master` (`43dc6000bddc02c05a5526e468edddfbd5855d93`)
- **Diffstat**: `11 files changed, +348 / -75` (net `+273`, `0` binary files)
- **CTests**: `7/7` PASS (`NtupleDumper_FaserNtupleMakerCLI_test_ctest`, `FaserActsGeometry_FaserActsGeometryBoundary_test_ctest`, and 5 `Reconstruction` tests)
- **Merge conflicts with `!529` / `MR A`**: `0` (`5420395e x da076044` -> `79e831fce3be`; `5420395e x a44e6faa` -> `dd277dd6e8f9`)

### Problem Statement & Changes
1. **Real-data `faser_ntuple_maker.py` crash (`DoOverflowFilter`)**: Line 408 passed removed `DoOverflowFilter` to `NtupleDumperAlg`, raising an immediate `AttributeError` on real-data runs (`3/3` real-data failures on `master`). Replaced with a deprecation warning while preserving CLI argument acceptance; also fixed the missing `f` prefix at line 225.
2. **Broken 4-station `merge` CLI wiring (`faser_ntuple_maker.py:372-383`)**: `--useIFT --CKFTrackType merge` passed wrong kwargs to `MergeTrackCfg` and pointed `NtupleDumperAlg` at `CKFTrackCollectionMergeWithoutIFT` instead of `CKFTrackCollectionMerge`. Fixed `TrackCollectionForward` / `TrackCollectionBackward` / `MergeTrackCollection` kwargs and `merged_collection = "CKFTrackCollectionMerge"`, plus regression coverage in `test_faser_ntuple_maker_cli.py`.
3. **`faser_reco.py` `args.config` crash**: Fixed `{args.config}` -> `{args.cond}` (`27/27` raw CLI failures on `master` when printing configuration).
4. **CKF2 mutually exclusive refit counters & seed/sort safety (`CKF2.{h,cxx}`)**: Added mutually exclusive refit counters (`not_attempted`, `succeeded`, `failed`, `fallback_ckf`, `no_output`) with closure logging in `finalize()`; fixed `seedNumber(track)` using `iseed` instead of unincremented `nSeed - 1` (`UINT_MAX`); guarded `allTracks.sort` against non-finite `chi2`.
5. **Lifetime & null-pointer guards**: Stored `MeasurementCalibrator` by value in `ActsInterop/Measurement.h` (fixing temporary-reference UB); added null guards before dereference in `KalmanFitterTool.cxx`, `OverlayRDOAlg.cxx`, `SelectRDOAlg.cxx`, and `FaserActsLayerBuilder.cxx` (`siDetMng == nullptr` and `nStations != 3 && nStations != 4`).

### Validation (`B0_prereq` vs `B0` in Phase F-v2 Part 2)
- **Zero-drift gate**: Exact `0.0` bit-identical (`0` gained, `0` lost, `max|dp/p| = 0.0`, `max|dx| = 0.0 mm`) on `mc_3st_muons` (`8,018` fwd / `8,132` bwd), `mc_4st_muons` (`3,109` fwd / `3,219` bwd), `mc_3st_dark_photon` (`11,941` fwd / `11,148` bwd), `mc_3st_hadronic_p5` (`2` fwd / `6` bwd), P4 overlay (`110,875`), `real_data_fasernu04_fwd` (`69`), and `real_data_fasernu05` (`97`).
- **4-station `merge` CLI fix impact (`mc_4st_muons_merge`, `3,257` common)**: Restoring the true 4-station merged container improves momentum resolution `sigma` `0.0921 -> 0.0661`, reduces `left<0.5` `4.72% -> 1.87%`, and improves charge-ID **`+81` vs `25` degraded (exact McNemar `p = 4.48e-8`)**; for `p >= 1 TeV`, charge mis-ID drops `6.42% -> 1.15%` (`+54` vs `7`, `p = 4.32e-10`). On Run `015849` real data, merged tracks change from `82` to `77`.
- **CLI & refit closure**: `raw_reco_fail`: `27 -> 0`; `raw_ntup_fail`: `3 -> 0`; CKF2 refit counters close with `0` closure failures (`not_attempted=4,656`, `succeeded=279,600`, `failed=1`, `fallback_ckf=1`, `no_output=0`).

---

## 2. MR B3: `review/tracking-bugfix-writers`

### Title
`Harden ACTS diagnostic writers, unify TruthPDGHelpers via TruthUtils/ACTS, and fix alignment derivative bounds`

### Metadata
- **Source branch**: `review/tracking-bugfix-writers` (`5e9777c8d5a67e46bb847dbd6bfe12d9c047a5f7`)
- **Target branch**: `BASE_A` (`0f6000ac9d7decde29997e96379c8ebba39de212`)
- **Diffstat**: `21 files changed, +3,441 / -1,792` (net `+1,649`, `0` binary files)
- **CTests**: `17/17` PASS (adds `RootTrajectoryStatesWriter_test`, `RootSummaryAndSeedWriter_test`, `RootAlignmentDerivatives_test`, `TruthPDGHelpers_test`)
- **Merge conflicts with `MR C1` / `MR C2`**: `0` (`a55b85486351` / `beabb929209c`)

### Problem Statement & Changes
1. **`RootTrajectoryStatesWriterTool` memory safety, units, and branch sync (`RootWriterTools`)**: Fixed `rMax_fit[3]` stack OOB write (indexed up to `eSize == 4`), duplicate `new TTree` leak, duplicate `"chi2"` branch, null cluster pointer guards before `cluster->identify()`, integer sentinels (`-9`/`-1` instead of `quiet_NaN()` -> `0`), multi-hit `SiHit` averaging (`hitIt->second.size()`), `q/p` (`MeV^-1 -> GeV^-1`) and `time` (`ns -> c*t [mm]`) residual/pull unit conversions (preserving legacy `t_eQOP` and `t_eT` branch units), real-data (`!isMC`) branch-length alignment, and `Eigen::LDLT` SPD validation on the `eUnbiased` Kalman downdate.
2. **`RootTrajectorySummaryWriterTool` and `RootSeedWriteTool` crash & vector-sync fixes**: Wired `isMC` in `CKF2Config.py` / `TI12CKF2Config.py`; fixed uninitialized tree/file pointers, missing `m_extrapolationTool.retrieve()`, null `*simData` / invalid `siHitCollection` dereferences on real data, `!truthParameters` vector desynchronization, missing `m_t_p.clear()` / `m_t_pT.clear()`, and `counts > 1` cluster exceptions; extracted shared `WriterDiagnosticHelpers.h` and `TruthExtrapolationHelpers.h`.
3. **`TruthPDGHelpers.h` (`TrackingTruthUtils`)**: Replaced ad-hoc charge sign guesses (`pdg > 0 ? -1 : 1`) with `MC::charge3(pdgId) / 3.0` from Athena `TruthUtils/HepMCHelpers.h` and `Acts::findMass` — fixing CVMFS `Acts::findParticleData == std::nullopt` gaps and handling neutral FASER dark photons (`PDG=32`), mesons/baryons, and 10-digit nuclear codes (`+/-10LZZZAAAI`) cleanly.
4. **`RootAlignmentDerivativesWriterTool` 180-deg flip & sentinel guards**: Replaced the asymmetric `|deri_x_x - 1.0| <= 2.0` cut (which dropped 180-degree-flipped modules at `deri_x_x ~ -1.0`) with symmetric `|deri_x_x| <= 3.0`; fixed `save = true` overwrite inside the state loop (`hasValidState && allStatesValid`), null cluster/detectorElement guards, division-by-zero in `case 4`, and propagation sentinel (`-9999.` / `-99999.`) checks; retained `MR A`'s rotated-mode `ATH_MSG_FATAL` guard (rotated-frame GeoModel `pT`/`eta` support is in the other 3 diagnostic writers).

### Validation
- `17/17` CTests PASS (`RootTrajectoryStatesWriter_test`, `RootSummaryAndSeedWriter_test`, `RootAlignmentDerivatives_test`, `TruthPDGHelpers_test`), including real-data (`!isMC`), non-SPD `eUnbiased`, 180-deg flipped module (`deri_x_x = -1.0, -1.005`), dark photon `PDG=32`, and heavy-nucleus tests.
- Diagnostic-writer branch-length synchronization and safety are validated by the `17/17` CTests (`RootSummaryAndSeedWriter_test`, `RootTrajectoryStatesWriter_test`). With `noDiagnostics = True`, default reconstruction tracks are unchanged and Phase F-v2 `B6`/`B7`/`B8` confirms `0` writer/runtime crashes (note that Phase F-v2's `Track_nMeasurements` branch-length mismatches originate from untouched upstream `NtupleDumperAlg.cxx:1752-1762` while diagnostic writers are off in standard Phase F-v2).

---

## 3. MR B2: `review/tracking-bugfix-seeding`

### Title
`Fix CircleFitTrackSeedTool MT safety, numerical guards, O(N) extraction, station fallback, and CKF2 secondary pruning`

### Metadata
- **Source branch**: `review/tracking-bugfix-seeding` (`6127061e7732337803a6911e8d7bc60ef9bda242`)
- **Target branch**: `MR B3` (`5e9777c8d5a67e46bb847dbd6bfe12d9c047a5f7`)
- **Diffstat**: `10 files changed, +1,493 / -445` (net `+1,048`, `0` binary files)
- **CTests**: `18/18` PASS (adds `CircleFitTrackSeedFixes_test`)
- **Merge conflicts with `MR C1` / `MR C2`**: `0` (`4f0be56639f0` / `68583f7183c2`)

### Problem Statement & Changes
1. **AthenaMT data races (`CircleFitTrackSeedTool.{h,cxx}`, `CKF2.{h,cxx}`)**: Removed mutable `static` maps `s_indexMap` / `s_spacePointMap` in `CircleFitTrackSeedTool` (root cause of 4-thread AthenaMT `SIGSEGV`) and mutable `static size_t TrackInfo::nClusters` in `CKF2`, replacing them with event-local state and bounds-checked bitsets.
2. **`CircleFit` / `LinearFit` numerical hardening & `CircleFitTrackSeedHelpers.h`**: Added two-pass centered `Cov_xy` variance calculation and finite/collinear guards returning `r == 0` for a clean `20 TeV` straight-track fallback (eliminating `NaN` `chi2` seeds and strict-weak-ordering UB); made `getY()` negative-discriminant clamping unconditional; validated strictly positive finite seed covariances and `m_std_cluster` (`0.0231`) in `initialize()`.
3. **Dense indexing, $O(N)$ segment extraction, and post-validation station fallback**: Kept `used_clusters` / `sourceLinks` / `measurements` strictly 1-to-1 synchronized after null-cluster and masked-layer checks; hoisted segment `trackParameters` extraction out of the inner TSOS loop to $O(N)$; fixed greedy overlap-deduplication termination (`selectNonOverlappingSeeds`); filtered invalid seeds (`isValid`) **before** checking `validSeeds.size() < 2` so invalid high-station combinations fall back to lower-station seeding.
4. **Wiring `CKF2` `MinNumberMeasurements` with `<=` (causal proof of `6+6=12` chimeric-ghost rejection)**:
   - On `master`, `m_minNumberMeasurements` (default `12`) was declared but unused while `CKF2.cxx:262` and `CombinatorialKalmanFilterAlg.cxx:160` pruned secondary candidates with `nMeasurements <= 12 || overlap > 6`.
   - Changing `<=` to strict `<` in an earlier draft caused a `5.9x` jump in `lt >= 3` ghost tracks (`260 -> 1,534` on P4 overlay), degraded `<2 mm` close-pair efficiency from `85.67%` to `73.04%`, and raised P3 fake rate by `+2.45 pp`, because 2-station `6+6=12` chimeric ghosts stealing one 6-hit station each from two real tracks share `<= 6` hits with either track and evade the `overlap > 6` cut. A live Athena causal check (`MinNumberMeasurements=13` on 1,500 `10004X_b00` events) restored `lt==2` (`1,349 -> 1,384`) and `lt>=3` (`50 -> 6`) exactly to `B4`.
   - `CKF2.cxx` therefore wires `MinNumberMeasurements` into `selectNonOverlappingTracks` using **`<=`** (default `12`, clamping `<= 0` to `0UL`), preserving `master`'s `6+6=12` chimeric-ghost rejection while unconditionally keeping `allTracks.front()` for 2-station / Pilot Data primary compatibility.

### Validation
- `18/18` CTests PASS (`CircleFitTrackSeedFixes_test` covers collinear/20 TeV fallback, greedy termination, dense indexing, post-validation station fallback, $O(N)$ extraction, `6+6=12` chimeric-ghost pruning vs 13-hit secondary & Pilot Data primary preservation, and 4-thread concurrent execution).
- Verified in Phase F-v2 Part 2 `B6` (OFF) and `B7` (ON) with `0` crashes and full restoration of P4 `<2 mm` close-pair efficiency (`B6` `85.68%` vs `B0` `85.67%`).

---

## 4. MR B1: `review/tracking-bugfix-fitter`

### Title
`Fix 4-station IFT and pre-update innovation outlier cuts, and gate rotated refit transport and seed prior on ActsGeometryRotation`

### Metadata
- **Source branch**: `review/tracking-bugfix-fitter` (`d7e13ccae6e0cef3eb55f1f1e95a97f146fbe3af`)
- **Target branch**: `MR B2` (`6127061e7732337803a6911e8d7bc60ef9bda242`)
- **Diffstat**: `14 files changed, +1,893 / -189` (net `+1,704`, `0` binary files)
- **CTests**: `19/19` PASS (adds `KalmanFitterCovarianceInflation_test`)
- **Merge conflicts with `MR C1` / `MR C2`**: `0` (`f17f0dce995e` / `ffb5cbe898af`)

### Problem Statement & Changes
1. **4-station IFT exclusion & pre-update innovation $\chi^2$ (`TrackFitterFunction.{h,cxx}`, active in both OFF and ON)**:
   - `UseStationIdForIFT` (default `true`): replaces `!530`'s dead `z < -2000 mm` check (real IFT layers sit near `z_F = -1860.15 mm`) with `FaserSCT_ID::station(id) == 0` (`z_F < -100 mm` fallback).
   - `UsePreUpdateInnovationChi2` (default `true`): evaluates pre-update innovation $\chi^2 = r^\top (V + H P H^\top)^{-1} r$ (since `state.chi2()` is `0.0` before `GainMatrixUpdater`) with periodic `eBoundPhi` wrap guard and unbiased-residual non-pollution guard.
2. **Rotation-gated refit transport, full-matrix seed inflation, and precision/stereo seed prior (`KalmanFitterTool.{h,cxx}`, `KalmanFitterHelpers.h`, `CKF2.{h,cxx}`, `CKF2Config.py`, `TI12CKF2Config.py`)**:
   - Reuses `KalmanFitterTool::m_transportPropagator` (no separate 256-line straight-line transport header), clamps target-plane origin shifts without crossing hit 0, uses Option II local-preserving covariance, and adds a native `TrackProxy` refit path (`RefitTransportMode=2`) alongside `FullMatrixSeedInflation` (fixing double diagonal `10x` scaling) and precision/stereo `covLoc0/1 = (0.0361, 81.0) mm^2`.
   - **Evidence-frozen gating**: `FullMatrixSeedInflation=True`, `RefitTransportMode=2`, and `covLoc0/1 = (0.0361, 81.0)` are enabled **only when `TrackingGeometry.ActsGeometryRotation = True`**, while OFF mode retains `master` defaults (`FullMatrixSeedInflation=False`, `RefitTransportMode=0`, `covLoc0/1 = (81.0, 0.0361)`).
3. **Header & hygiene fixes**: Fixed Athena Eigen plugin include order in `TrackFinderFunction.h` and documented unrotated-only scope retaining `master` OFF-mode `covLoc0/1` in `CKF2Alignment.py` (1-line comment) and legacy `FaserActsKalmanFilterConfig.py` (2-line comment).

### Benefits and Trade-Offs (Phase F-v2 Part 1 `192/192` Single-Factor Ablation & Part 2 `B6`/`B7`)

Phase F-v2 Part 1 (`16` arms x `12` high-power shards = `192/192` shards `status='ok'`) isolated each factor (`F2 = FullMatrixSeedInflation`, `F3 = SwapSeedCovLoc01`, `F4a/b = RefitTransportMode=1/2`, `F6 = PreUpdateInnovationChi2`) in both OFF and ON modes:

| Single-Factor Pair (Part 1, `12` shards) | P4 Overlay (`110,875` ev) net / `p` | `<2 mm` c2R | P3 POCA (`2k` ev) | 3-st $\sigma$ / `dtx` / `qm>=1T` | 4-st eff / $\sigma$ |
| --- | --- | :-: | :-: | --- | --- |
| `OFF_onlyF2` vs `OFF_Base` | **`-2,528`** (`59/2,587`, `p = 0.0`) | `85.67% -> 81.94%` | `1,424 -> 1,174` (`-250`) | `0.0959 -> 0.0722` / `0.609 -> 0.761 mrad` / `6.38% -> 2.66%` | `89.35% -> 89.78%` / `0.0641 -> 0.0511` |
| `OFF_onlyF3` vs `OFF_Base` | `+115` (`1,593/1,478`, `p = 0.040`) | `85.67% -> 86.76%` | `1,424 -> 1,409` (`-15`) | `0.0959 -> 0.0938` / `0.609 -> 0.638 mrad` / **`6.38% -> 8.99%`** | `89.35% -> 89.78%` / `0.0641 -> 0.0649` |
| `OFF_onlyF4b` vs `OFF_Base` | `-11` (`29/40`, `p = 0.228`) | `85.67% -> 85.62%` | `1,424 -> 1,426` | `0.0959 -> 0.0971` / `0.609 -> 0.620 mrad` / `6.38% -> 6.38%` | `89.35% -> 89.35%` / `0.0641 -> 0.0644` |
| `OFF_onlyF6` vs `OFF_Base` | `0` (`0/0`, `p = 1.0`) | `85.67% -> 85.67%` | `1,424 -> 1,424` | identical | identical |
| **`ON_onlyF2` vs `ON_Base`** | `+3` (`6/3`, `p = 0.508`) | `86.92% -> 86.91%` | `1,516 -> 1,518` (`+2`) | `0.0691 -> 0.0698` / `0.600 -> 0.617 mrad` / `0.53% -> 0.53%` | **`93.53% -> 94.82%` (`+12/0`)** / `0.0482 -> 0.0458` |
| **`ON_onlyF3` vs `ON_Base`** | **`+322`** (`1,092/770`, `p = 8.83e-14`) | **`86.92% -> 88.83%`** | `1,516 -> 1,529` (`+13`) | `0.0691 -> 0.0683` / `0.600 -> 0.612 mrad` / `0.53% -> 0.53%` | `93.53% -> 93.38%` / `0.0482 -> 0.0478` |
| **`ON_FullB1` vs `ON_Base`** | **`+325`** (`1,094/769`, `p = 5.26e-14`) | **`86.92% -> 88.83%`** | `1,516 -> 1,530` (`+14`) | `0.0691 -> 0.0684` / `0.600 -> 0.618 mrad` / `0.53% -> 0.53%` | **`93.53% -> 94.68%` (`+11/1`)** / `0.0482 -> 0.0457` |

- **Why ON-only gating is required**: In OFF mode, `F2` improves single-muon momentum resolution but causes a severe trade-off on multi-track and low-p vertexing (`-2,528` P4 overlay, `-250` P3 POCA, `+0.15 mrad` 3-st `dtx`), and `F3` degrades 3-st `>= 1 TeV` `qmis` (`6.38% -> 8.99%`). In ON mode, `F2` has **0** P4/POCA regression while driving the 4-station efficiency/resolution gain, and `F3` drives the `+322` P4 close-pair gain and `-316` ERROR reduction.
- **Full Phase F-v2 Part 2 result**:
  - **OFF mode (`B6` vs `B0`)**: `100%` of the earlier OFF-mode P4/POCA/angular regressions are eliminated (`B6` P4 `91.651%`, `+42` net `p = 3.09e-8`; P3 POCA `5,712` vs `5,717`; 3-st `dtx/dty = 0.736/0.982 mrad` vs `0.739/0.986 mrad`).
  - **ON mode (`B7` vs `B5`)**: P4 overlay **`+368` (`1,129/761`, `p = 2.49e-17`)**, `<2 mm` `86.92% -> 88.87%`, 4-st fiducial efficiency **`+0.74 pp`** (`94.65% -> 95.39%`), P3 POCA **`+62`** (`6,067 -> 6,129`), `0` refit failures (`refit_failed = 0`, `refit_fallback_ckf = 0`), **`-13,533` WARNINGs** (`87,988 -> 74,455`), and **`-1,374` ERRORs** (`7,342 -> 5,968`). On 4-st `>= 1 TeV` charge mis-ID, raw rate moves `7/863 (0.81%) -> 3/864 (0.35%)` with paired common `4` improved vs `0` degraded (exact McNemar `p = 0.125`) — reported as a suggestive trend, not a statistically established factor.

---

## 5. MR C1: `review/material-map-mapping`

### Title
`Fix ACTS v32 material-map JSON normalization, rotated mapping/writers, and material-mapping configs`

### Metadata
- **Source branch**: `review/material-map-mapping` (`cf4cf105c1de4fa01d136859df8249663af8d561`)
- **Target branch**: `BASE_A` (`0f6000ac9d7decde29997e96379c8ebba39de212`)
- **Diffstat**: `21 files changed, +1,796 / -350` (net `+1,446`, `0` binary files)
- **CTests**: `16/16` PASS (adds `MaterialMapMapping_test`, `MaterialMappingConfigs_test`, `MaterialMapValidator_test`)
- **Merge conflicts with `MR C2` / `MR B3..B1` / `MR D`**: `0` across all pairs (`e55fe6a82130`, `a55b85486351`, `4f0be56639f0`, `f17f0dce995e`, `2cd0f498e622`)

### Problem Statement & Changes
1. **ACTS `v32.0.2` JSON serialization bug (`MaterialMapJsonNormalization.h`, `FaserActsMaterialJsonWriterTool.{h,cxx}`)**: ACTS `v32.0.2` serializes `Transform3` rotation blocks transposed relative to its own reader for `Surfaces` and `Volumes`. Added explicit row-major JSON normalization during map writing and atomic file-output handling.
2. **Wired material-mapping workflow & rotated geometry support (`FaserActsMaterialMapping.{h,cxx}`, `FaserActsSurfaceMappingTool.{h,cxx}`, `FaserActsVolumeMappingTool.{h,cxx}`, `FaserActsMaterialMapping_jobOptions.py`, `FaserActsWriteTrackingGeometryConfig*.py`, `ActsGeometryConfig.py`)**: Wired geometry rotation through material mapping and tracking-geometry export configs, added `validate_or_rotate_material_map.py` CLI and `doc/material_map_regeneration.md`.
3. **Thread-safe material track writer (`FaserActsMaterialTrackWriterSvc.{h,cxx}`)**: Hardened ROOT I/O and thread safety for multi-threaded material-track recording.

### Validation
- `16/16` CTests PASS, including `MaterialMapMapping_test` (JSON row-major normalization roundtrip), `MaterialMappingConfigs_test`, and `MaterialMapValidator_test`. No binary maps are added to Git; regenerated epoch-specific maps are intended for publication to CVMFS DBRelease.

---

## 6. MR C2: `review/material-map-geometry`

### Title
`Eliminate passive scintillator overlaps with 4-approach-surface IFT envelope preserving Station 0 material planes`

### Metadata
- **Source branch**: `review/material-map-geometry` (`f7b2d67e0936f1ed934047764471ba8fee0d4a7a`)
- **Target branch**: `BASE_A` (`0f6000ac9d7decde29997e96379c8ebba39de212`)
- **Diffstat**: `8 files changed, +425 / -78` (net `+347`, `0` binary files)
- **CTests**: `13/13` PASS
- **Merge conflicts with `MR C1` / `MR B3..B1` / `MR D`**: `0` across all pairs (`e55fe6a82130`, `beabb929209c`, `68583f7183c2`, `ffb5cbe898af`, `0e3a548af2ec`)

### Problem Statement & Changes
1. **Passive scintillator overlaps & Veto geometry (`FaserActsLayerBuilder.{h,cxx}`, `CuboidVolumeBuilder.{h,cxx}`, `FaserActsTrackingGeometrySvc.{h,cxx}`)**: Eliminated passive layer overlap warnings in `mrc2_geometry` CTests (`0` overlaps vs `92` in `mra_v2/LastTest.log` and `155` across Phase F baseline shards; Phase F ran `base_a`/`mra_plus_mrb_v2`/`mrd_v2`, not `mrc2_geometry`) and fixed Veto Y half-length and volume-boundary inset handling.
2. **4-approach-surface `GenericApproachDescriptor` for Station 0 (`FaserActsLayerBuilder.cxx`)**: Encloses +/-7 mm multi-epoch IFT alignment shifts (`envZInner` as passive `approach==4` and `envZOuter` as `approach==3`) while keeping the material-bearing Station 0 `approach==1` planes at exact nominal GeoModel z positions **`-1883.11 / -1851.61 / -1820.11 mm`**.
3. **Approach-surface ownership**: Switched `CuboidVolumeBuilder.h` approach-surface storage to explicit `std::vector<std::shared_ptr<const Acts::Surface>> approachSurfaces` ownership, eliminating lifetime fragility.

### Validation
- `13/13` CTests PASS (`FaserActsGeometryBoundary_test`, `FaserActsGeometryBoundaryRotated_test`, `FaserActsFrameTransforms_test`, `FaserActsGeometryMultiEpochMaterial_test`, `NtupleFrameRoundtrip{_test,POCA_test}`, `FaserNtupleMakerCLI_test`, and 6 `Reconstruction` tests).
- Verified directly in `material_v2.csv` (`mrc2_geometry`): `FASERNU-04` `12/12`, `FASERNU-05` `12/12`, `FASER-01` `9/9`, exact Station 0 `approach==1` z positions `-1883.11 / -1851.61 / -1820.11 mm`, `OFF == ON` bit-identical `raw_X0 == lookup_X0` (`0.00608566`, `0.00608566`, `17.9823` on St0; `0.0261599` on St1 layer 2 at bin `(34, 54)`).

---

## 7. MR D: `review/optional-features`

### Title
`Add opt-in CircleFit kinematic options (UseLocalTangent, SeedBFieldTesla, anisotropic covPhi) and CKF2 IsolateCandidateSmoothing`

### Metadata
- **Source branch**: `review/optional-features` (`74a3e0300c9f463c00809af5cfb705f16e9e7780`; `D1` `1f814219`, `D2` `74a3e030`)
- **Target branch**: `MR B1` (`d7e13ccae6e0cef3eb55f1f1e95a97f146fbe3af`)
- **Diffstat**: `11 files changed, +771 / -10` (net `+761`, `0` binary files)
  - `D1` (`1f814219`): `6 files, +213 / -10` (`UseLocalTangent`, `SeedBFieldTesla`, `anisotropicRotatedCovPhi`)
  - `D2` (`74a3e030`): `7 files, +558 / -0` (`IsolateCandidateSmoothing` + `Eigen::LDLT` SPD rollback)
- **CTests**: `20/20` PASS (adds `CandidateIsolatedSmoothing_test` and extends `CircleFitTrackSeedFixes_test`)
- **Merge conflicts with `MR C1` / `MR C2`**: `0` (`2cd0f498e622` / `0e3a548af2ec`; full-stack `(B0+A+B3+B2+B1+D) x (C1+C2)` -> `b97ed863f6a5`, `0` conflicts)

### Problem Statement & Changes
All features in this MR are strictly **OFF by default** (`0.0` drift vs `MR B1` when not explicitly enabled):
1. **`D1` (`1f814219`) — Optional seeding kinematics (`CircleFitTrackSeedTool.{h,cxx}`, `CircleFitTrackSeedHelpers.h`, `CKF2Config.py`, `TI12CKF2Config.py`)**:
   - `UseLocalTangent` (default `false`): analytical circle tangent at the anchor station with `hasSafeDirectionZ()` guard falling back to chord direction near extreme turnaround slopes.
   - `SeedBFieldTesla` (default `0.55 T`): validated positive-finite dipole field property.
   - `anisotropicRotatedCovPhi` (default `false`): tighter rotated `sigma_phi = 1e-4 rad`, requiring `useLocalTangent=True` when `ActsGeometryRotation=True` and logging an explicit warning if requested with `ActsGeometryRotation=False`.
2. **`D2` (`74a3e030`) — Optional `IsolateCandidateSmoothing` (`CandidateSmoothingHelpers.h`, `CKF2.{h,cxx}`, `CKF2Config.py`, `TI12CKF2Config.py`)**:
   - `IsolateCandidateSmoothing` (default `false`): runs candidate-isolated RTS smoothing with `isPositiveDefiniteCovariance()` (`Eigen::LDLT`: `ldlt.info() == Success`, `ldlt.isPositive()`, `vectorD().minCoeff() > 0`) and atomic rollback restoring all pre-smoothing states bit-for-bit on any RTS error, non-finite value, or non-SPD covariance.

### Validation (`B8` MR D ON vs `B7` MR A+B ON in Phase F-v2 Part 2)
- `20/20` CTests PASS, including `CandidateIsolatedSmoothing_test` (negative-diagonal and positive-diagonal negative-eigenvalue SPD rollback) and `CircleFitTrackSeedFixes_test` (local tangent, turnaround fallback, custom `SeedBFieldTesla`).
- **`B8 vs B7` (with MR D options enabled in ON mode)**:
  - P4 2-track overlay: **`+133` net (`327` improved / `194` degraded, `p = 6.11e-9`)**, global `92.860% -> 92.979%`, `<2 mm` `88.87% -> 89.86%` (`+0.99 pp`).
  - Muon fiducial efficiency: 3-st fwd `94.19% -> 94.32%`, 4-st fwd `95.39% -> 95.64%`; P3 POCA `6,129 -> 6,137`.
  - Neutral on 4-st `>= 1 TeV` charge mis-ID (paired common `0` improved / `1` degraded, `p = 1.0`; overall `3/864` vs `5/865`) and dark-photon charge mis-ID (`10/16`, `p = 0.327`), confirming that MR D is appropriate as an opt-in branch rather than a mandatory default change.
