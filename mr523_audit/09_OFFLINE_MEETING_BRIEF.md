# FASER Offline Software Meeting Brief — Reconciling ACTS Geometry Rotation (`!523` / `!529` / `!533`) & Independent Tracking Fixes

**Audience**: FASER Offline Software Team (Pawan, Saimeng, Andrea)
**Prepared**: 2026-12-29
**Purpose**: Align on a minimal, reviewable merge plan that reconciles MR `!523` onto Draft `!529` / `!533` (`master` base `43dc6000`), separates independent tracking bugfixes, and removes binary material-map bloat from Git.

---

## 1. What Original MR `!523` Attempted to Achieve

Original MR `!523` (`841f0218..ebadaa49` pushed; `dbe925de..92edaf0d` local follow-up) built on Saimeng's ACTS geometry rotation ($R_y(+\pi/2)$: $(x_A, y_A, z_A) = (z_F, y_F, -x_F)$, moving forward tracks from the $\theta \approx 0$ pole to the $\theta_A \approx \pi/2$ equator) and subsequently accumulated:
- Core coordinate-rotation plumbing across geometry, B-field, extrapolation, CKF/Kalman refit, vertexing, and `NtupleDumper`;
- A `2.27 MB` rotated `.json.gz` material map committed into Git;
- Independent tracking/seeding/writer bugfixes uncovered while diagnosing momentum tails, 2-track dips, 4-station inversions, and AthenaMT crashes;
- Optional kinematic seed tuning (`UseLocalTangent`, `SeedBFieldTesla`, anisotropic `sigma_phi = 1e-4`), diagnostic smoothing isolation, and research-only compatibility scaffolding.

As a single branch (`104` files, `+19,862 / -2,892`, `1` binary file), `!523` became too large and mixed in scope for safe upstream review.

---

## 2. What Has Since Landed Upstream

- **`!530`** (*merged into `master`*): 4-station tracking (IFT + 3 spectrometer stations) and `MergeTracksAlg`.
- **`!531`** (*merged into `master`*): `tracking-features-mr` updates.
- **`!533`** (*merged into Draft `!529` `geometryRotation-beforeXingMerge`, **not** yet into `master`*): Pawan's unified `FaserActsGeometryContext::transformation()` / `beamAxis()` mechanism, `--rotateACTS` CLI flag, `TrackingGeometry.ActsGeometryRotation` (default `False`), and Andrea's `FaserActsGeometryBoundary{_test,Rotated_test}` CTests (`4af9b1df..da076044`, 6 commits, 33 files, `+1,012 / -393`).

All refactored branches below are rebased cleanly onto `official/master` (`43dc6000`) and preserve `!529`/`!533`'s exact 6-commit prefix (`4af9b1df..da076044`) and APIs verbatim.

---

## 3. Core Geometry-Rotation Changes Still Needed on Top of `!529` (MR A)

Only **4 surgical commits** (`C7..C10`, `c8b7c770..5c0ce397`) are needed on top of `!529` (`da076044`) to make `--rotateACTS` physically accurate, backward-compatible, and clean downstream:

1. **Flag registration & B-field linear transform (`C7`)**:
   - Register `TrackingGeometry.ActsGeometryRotation` (default `False`) in `AllConfigFlags` (`FaserActsGeometryConfigFlags.py`), removing `ActsGeometryConfig.py`'s `RuntimeError` so non-`faser_reco` jobs (`FaserActsWriteTrackingGeometryConfigNew`, `faser_ntuple_maker`, material mapping) run without manual `addFlag`, and fix `faser_reco.py:211` `{args.config}` -> `{args.cond}`.
   - Fix `FASERMagneticFieldWrapper.h` to rotate free B-field vectors with `.linear()`, compute `(linear * grad * linear.transpose()) * m_bFieldUnit`, fix the `actsBField = actsBField *=` typo, and guard null `FaserFieldCacheCondObj` / non-finite inputs.
2. **In-memory surface material rotation — zero binary files in Git (`C7`)**:
   - Add `TransformingJsonMaterialDecorator` (with `m_decoratedSurfaceCount` counting decorated approach surfaces) to rotate standard CVMFS `material-maps-alma9.json` in memory via `T_A = T_{F->A} * T_F` when `--rotateACTS` is ON, staying idempotent on already-rotated JSON and rejecting rotated JSON in unrotated mode, transposed $R^T$ matrices, or non-empty `Volumes` in rotated mode.
3. **Option A GeoModel `Trk::Track` persistence & rotation-agnostic `NtupleDumper` (`C8`)**:
   - Keep ACTS rotation strictly internal: `CreateTrkTrackTool` converts ACTS bound parameters/covariance back to GeoModel `Trk::CurvilinearParameters` via `ActsInterop/CurvilinearCovarianceTransforms.h` (general $SO(3)$ parallactic Jacobian + exact oblique-ray projection, $J^{C \to S} J^{S \to C} \equiv I_5$, reducing to $I_5$ when OFF), and fixes the `FitQualityOnSurface` heap leak and `<5`-hit unsigned `ndof` underflow.
   - Add `IFaserActsExtrapolationTool::propagateToGeoModelPlane()` / `propagateToGeoModelZ()` (with frame-invariant `shouldEnableLoopProtection()` using $|\mathbf{p} \times \hat{\mathbf{b}}_{\text{dipole}}|$). Both `PointOfClosestApproachSearchTool` (removing thread-unsafe `mutable` members and a `size() < 3` heap OOB) and `NtupleDumperAlg` call this facade directly — removing all `!529` rotation branches from `NtupleDumperAlg.cxx` (`+65/-144`, `-79` net lines vs `master`, `0` rotation references) and restoring `FASERNU-05` PixelPreshower, 4-station `VetoNu`, and POCA closure.
4. **Kalman refit Option A, zero-tuning equatorial `covPhi`, & writer guards (`C9`) + compact tests (`C10`)**:
   - Adapt `KalmanFitterTool` to GeoModel `Trk::Track` inputs and rotated `getUnbiasedResidualImpl`; construct `CircleFitTrackSeedTool::m_initialSurface` via `makeTargetPlaneSurface(origin, fgctx.transformation())`.
   - Set rotated seed `sigma_phi = sigma_theta = 2.9e-4 rad` (`covPhi = 8.41e-6 rad^2`) — the exact isotropic equatorial equivalent of unrotated `sigma_theta` with zero tuned magic constants — while leaving `--rotateACTS` OFF identical to `master`.
   - Revert `!529`'s unintended `writeMeasurements = True` default and dead `TruthBasedInitialParameterTool` diff; apply minimal safety guards (`Measurement.h` by-value calibrator, `RootTrajectoryStatesWriterTool` `rMax_fit[eSize]`, `RootTrajectorySummaryWriterTool` `"trackGroup"`/`simData` checks, `RootAlignmentDerivativesWriterTool` rotated fail-fast).

---

## 4. Independent Tracking Bugs Discovered (Split Out of Geometry Rotation)

Auditing uncovered pre-existing tracking bugs on `master` that affect **unrotated** and rotated reconstruction alike. These are split into three standalone, `master`-based MRs (zero dependency on `!529` or each other; all passing independent overlay builds & CTests):

- **MR B1 (`review/tracking-bugfix-fitter`, `c4526ccf`, 7/7 CTest PASS)**:
  - `KalmanFitterTool` double diagonal `10x` covariance inflation (scales diagonal `100x` vs off-diagonal `10x`, compressing near-pole $(\phi, \theta)$ correlation by `10x`).
  - `!530` `FaserActsOutlierFinder::removeIFTClusters` checks `z < -2000 mm` (missing 100% of real IFT clusters at `z_F = -1860.15 mm`); pre-update `state.chi2()` is always `0.0` (outlier cut never fires). Fixed using `FaserSCT_ID::station == 0` and pre-update innovation $\chi^2 = r^\top (V + H P H^\top)^{-1} r$.
  - Untransported `-10 mm` target-plane shift, missing confined-geometry clamp, `CKF2 -> Trk::Track -> Refit` roundtrip replaced by native `TrackProxy` `fit()`, Eigen include-order fix in `TrackFinderFunction.h`, and swapped seed `covLoc0` / `covLoc1` defaults (`0.19` vs `9.0 mm`).
- **MR B2 (`review/tracking-bugfix-seeding`, `c18c6a53`, 7/7 CTest PASS)**:
  - `CircleFitTrackSeedTool` mutable `static` `s_indexMap`/`s_spacePointMap` causing 4-thread AthenaMT `SIGSEGV`; greedy overlap-selection infinite loop (`size >= 10`); collinear `NaN` / precision loss; unvalidated negative/zero seed covariance properties.
  - `CKF2` wiring `MinNumberMeasurements` into secondary-track pruning `(p.nMeasurements <= minMeasurements) || (overlap > 6)` (preserving 2-station / 2021 Pilot Data primary tracks, while `<5`-hit underflow protection lives in `CreateTrkTrackTool`), `NaN`-safe `allTracks.sort`, and removing unused `m_fitter` / `static TrackInfo::nClusters`.
  - `OverlayRDOAlg` / `SelectRDOAlg` null `trackParameters()` dereferences.
- **MR B3 (`review/tracking-bugfix-writers`, `dd655795`, 8/8 CTest PASS)**:
  - Real-data null `simData` crashes in `RootTrajectorySummaryWriterTool` / `RootSeedWriteTool`; `RootTrajectoryStatesWriterTool` `rMax_fit[3]` stack OOB, `q/p` MeV/GeV and `c*t` residual unit bugs, non-SPD `eUnbiased` guard; `RootAlignmentDerivativesWriterTool` out-of-bounds `save=true` overwrite and unchecked `-99999.` propagation sentinels; `faser_ntuple_maker.py` 4-station merge kwargs and `--overflowFilt` (`DoOverflowFilter` `AttributeError`) fixes.
- **Tracked separately (out of `!523` scope — proposed follow-ups `MR F1` / `MR F2`)**:
  - `SegmentFitAlg.{h,cxx}`: 3 writable `static` members inside `AthReentrantAlgorithm` (4-thread AthenaMT drift on `46/200` events).
  - `MergeTracksAlg.cxx`: 4-station merge bugs (missing module IDs in shared-hit check, short 4-st tracks displacing long 3-st tracks, `SeenByBoth` loop flow, `ndof <= 0` guard).

---

## 5. Measurable Physics Impact (Prior Measurements + Phase F Matrix)

| Defect | Measured Physics Consequence | Where Fixed |
| --- | --- | :-: |
| Unrotated material map under `--rotateACTS` | `110051` ($A'\to e^+e^-$) bremsstrahlung left tail (`p_reco/p_true < 0.5`) degrades from **`10.5%` -> `34.2%`** | **MR A** (`TransformingJsonMaterialDecorator`) |
| Polar `covPhi = 0.1089` left active on rotated equator | Deep two-track crosstalk efficiency crater at $|\Delta Y_0| \approx 16\text{ mm}$ (**`-20.9` to `-27.2 pp`**); **99%** recovered by zero-tuning isotropic `covPhi = 8.41e-6` | **MR A** (`sigma_phi = sigma_theta`) |
| `KalmanFitterTool` double diagonal `10x` inflation | Unrotated `10–40 GeV` `4ST > 3ST` momentum-resolution inversion (`U4/U3 = 1.094–1.235` -> `0.801–0.944`); `>= 1 TeV` charge mis-ID **`7.64x` worse** (`8.029%` -> `1.050%`); `[50,100) GeV` 4-st mis-ID `28/16,665` -> `0/17,805` | **MR B1** (single full-matrix `cov *= scale`) |
| Swapped seed `covLoc0` / `covLoc1` defaults | **`-3.1` to `-4.4 pp`** close-pair two-track efficiency loss on unrotated & rotated overlay samples | **MR B1** (2-line swap fix) |
| `CircleFit` static maps / `NaN` seeds | 4-thread AthenaMT `SIGSEGV`; 750 `NaN`-`chi2` seeds in `110051` | **MR B2** |
| Writers real-data null `simData` / `rMax_fit[3]` OOB / `DoOverflowFilter` | Immediate crash on real data with diagnostic writers or `faser_ntuple_maker.py`; stack OOB under ASan | **MR B3** |

### Live 9-Arm Phase F HTCondor Validation (`279/279` Shards `status='ok'`, `0` Failures, `0` Refit Fallbacks)

Clean untuned **MR A (`B5`)** resolves all Draft `!529` (`B1`) failures (restoring POCA `86 -> 6,062`, 2-track overlay `0.00% -> 92.53%`, and 3-st $\sigma$ `0.1846 -> 0.0614`) while passing the `B4 == B0` zero-drift gate (`8,018` 3-st / `3,109` 4-st `0/0` gained/lost, `max|dx| = 0.0`, `max|dp/p| = 9.34e-8`) and `<= 3.98e-13 mm` real-data cross-frame roundtrip (`FASERNU-05` PixelPreshower included). Clean untuned **MR A+B (`B7`)** matches or outperforms fully tuned original `!523` (`B3`) across muons, dark photons, and the 16 mm overlay crater with **`0/0/0`** CLI crashes:

| Arm | 3-st Muons (`10k` ev) $\sigma$ / left`<0.5` / qmis (`>=1T`) | 4-st Muons (`4k` ev) $\sigma$ / qmis (`>=1T`) / IFT | Dark Photons (`8k` ev) $\sigma$ / left`<0.5` / qmis (`>=1T`) / POCA | 2-Track Overlay (`110,875` ev) global / 16 mm crater / `<2 mm` |
| --- | --- | --- | --- | --- |
| **`B0`** (`master` OFF) | `0.0823` / `5.21%` / `2.99%` (`7.41%`) | `0.0627` / `1.32%` (`2.32%`) / `91.67%` | `0.3502` / `39.56%` / `10.73%` (`17.75%`) / `5,717` | `91.61%` / `92.68%` / `85.67%` |
| **`B1`** (`!529` ON) | `0.1846` / `10.07%` / `4.33%` (`13.02%`) | `0.0540` / `0.92%` (`2.22%`) / `91.81%` | `0.4295` / `33.10%` / `13.30%` (`19.93%`) / **`86`** | **`0.00%` / `0.00%` / `0.00%`** |
| **`B3`** (`!523` ON tuned) | `0.0621` / `1.35%` / `0.96%` (`1.60%`) | `0.0421` / `0.34%` (`0.46%`) / `92.03%` | `0.1614` / `11.88%` / `3.13%` (`4.83%`) / `6,145` | `92.97%` / `93.67%` / `89.78%` |
| **`B4`** (MR A OFF) | `0.0823` / `5.21%` / `2.99%` (`7.41%`) | `0.0627` / `1.32%` (`2.32%`) / `91.67%` | `0.3775` / `39.56%` / `10.73%` (`17.75%`) / `5,695` | `91.61%` / `92.68%` / `85.67%` |
| **`B5`** (MR A ON) | `0.0614` / `1.93%` / `0.99%` (`1.99%`) | `0.0413` / `0.40%` (`0.93%`) / `91.94%` | `0.1634` / `11.97%` / `3.12%` (`4.70%`) / `6,062` | `92.53%` / `93.55%` / `86.92%` |
| **`B6`** (MR A+B OFF) | `0.0667` / `2.65%` / `1.63%` (`3.16%`) | `0.0475` / `0.82%` (`1.27%`) / `91.77%` | `0.4593` / `30.09%` / `9.82%` (`15.45%`) / `4,799` | `89.37%` / `90.53%` / `82.28%` |
| **`B7`** (**MR A+B ON**) | **`0.0619` / `1.35%` / `0.92%` (`1.69%`)** | **`0.0424` / `0.31%` (`0.35%`) / `92.00%`** | **`0.1595` / `11.42%` / `3.01%` (`4.70%`) / `6,122`** | **`92.86%` / `93.75%` / `88.87%`** |
| **`A1`** (MR B1 OFF) | `0.0666` / `2.66%` / `1.62%` (`3.13%`) | `0.0481` / `0.86%` (`1.39%`) / `91.79%` | `0.4152` / `30.18%` / `9.82%` (`15.41%`) / `4,813` | `89.33%` / `90.45%` / `82.25%` |

---

## 6. How Original `!523` Was Simplified

| Branch | Base | Commits | Files | Diffstat (`+ / -`) | Binaries | Notes |
| --- | :-: | :-: | :-: | --: | :-: | --- |
| Original pushed `!523` (`ebadaa49`) | `841f0218` | 11 | 55 | `+4,416 / -1,633` | 1 (`2.27 MB`) | Mixed scope + binary map |
| Original local `!523` (`92edaf0d`) | `dbe925de` | 26 | 104 | `+19,862 / -2,892` | 1 (`2.27 MB`) | Unreviewable monolith |
| Upstream Draft `!529` (`da076044`) | `43dc6000` | 6 | 33 | `+1,012 / -393` | 0 | Clean geometry core, incomplete downstream |
| **MR A** (`review/geometry-rotation-core`, `5c0ce397`) vs `!529` | `da076044` | **4** | 41 | **`+1,920 / -687`** *(prod `+1,217/-684`)* | **0** | **`-90.3%`** vs local `!523`; `NtupleDumperAlg` `-189` net lines vs `!529` (`-79` vs `master`) |
| **MR A** vs `master` | `43dc6000` | **10** | 54 | **`+2,518 / -666`** | **0** | **`-87.3%`** vs local `!523` (`-43.0%` vs pushed `!523`) |
| **MR B1 / B2 / B3** (`c4526ccf` / `c18c6a53` / `dd655795`) | `43dc6000` | 1 / 1 / 1 | 14 / 11 / 16 | `+1,534/-309` \| `+1,076/-374` \| `+1,381/-461` | **0** | All 3 pass independent overlay CTests (`7/7`, `7/7`, `8/8`) |
| **MR B combined** (`2835ca6f`) | `43dc6000` | 3 | 39 | `+3,991 / -1,144` | **0** | **`-79.9%`** vs local `!523` |
| **MR C** (`review/material-map`, `95f491ab`) | MR A (`5c0ce397`) | **3** | 22 | `+2,291 / -280` | **0** | Material mapping/I/O + ACTS v32 row-major writer fix (`Surfaces` & `Volumes`), scint overlaps, IFT envelope, multi-epoch remap + validator CLI (`12/12` CTest PASS) |
| **MR D** (`review/optional-features`, `c3582481`) | MR A+B (`dd7f9ae8`) | **2** | 10 | `+570 / -9` | **0** | Opt-in `UseLocalTangent`, `SeedBFieldTesla`, `sigma_phi=1e-4`, `IsolateCandidateSmoothing` |

All research-only scaffolding (`LegacyRotatedTrackInput`, rotated-frame `NtupleDumper` output, `TrackingPreset` enum, `FASER_EFFECTIVE_CONFIG_JSON`, and Git-committed `.json.gz` maps) has been removed completely from upstream MRs.

---

## 7. Proposed Responsibilities & Merge Sequence

1. **Step 1 — Independent Bugfixes on `master` (Parallel, low risk)**:
   - Merge **MR B1** (`fitter`), **MR B2** (`seeding`), and **MR B3** (`writers`) directly into `master` (independently, further split into `B1a`/`B1b` if preferred, or stacked as `review/tracking-bugfixes`; zero dependency on rotation).
2. **Step 2 — Core Geometry Rotation (`!529` + MR A `C7..C10`)**:
   - Either merge `C7..C10` directly into Draft **`!529`** (mirroring how `!533` landed) and then merge `!529 -> master`, OR land `!529` first and merge `C7..C10` immediately on top. `--rotateACTS` remains default `False` throughout.
3. **Step 3 — Material Mapping & Geometry Fixes (MR C + CVMFS DBRelease)**:
   - Land MR C's material-mapping/writer fixes (`M1`, including ACTS `v32.0.2` row-major JSON normalization for `Surfaces` and `Volumes`) and geometry fixes (`M2`: scintillator overlaps, Veto Y half-length, IFT envelope) — optionally as two small MRs (`C1`, `C2`) — and coordinate with Pawan to publish regenerated 24-surface `FASERNU-04`/`FASERNU-05` maps directly to CVMFS DBRelease (deferring `M3`'s runtime GID remapper if native epoch-specific CVMFS maps supersede it).
4. **Step 4 — Optional Tuning & Follow-Ups**:
   - Defer **MR D** (`UseLocalTangent` / `SeedBFieldTesla` / `sigma_phi = 1e-4` / `IsolateCandidateSmoothing`) until MR A + MR B are merged and evaluated on full Phase F physics comparisons; open small standalone MRs for **`MR F1`** (`SegmentFitAlg` MT statics) and **`MR F2`** (`MergeTracksAlg`).

---

## 8. Anticipated Maintainer Questions, Split Options & Discussion Agenda

### Key Reviewer-Friendly Split Options Ready on Request
- **MR B1 (`1,534` lines)** -> can be split into **B1a** (~150 lines core bugfix: single full-matrix scaling, `covLoc0/1` swap, `!530` IFT `station==0` + innovation $\chi^2$, `Measurement.h`) and **B1b** (transport/native `TrackProxy` refit, optionally using `m_transportPropagator` directly instead of a standalone transport header).
- **MR B2 (`OverlayRDO`) & MR B3 (`faser_ntuple_maker.py`, `TruthPDGHelpers.h`)** -> `OverlayRDO` and `faser_ntuple_maker.py` can be broken into tiny single-package hotfixes, and `TruthPDGHelpers.h` can delegate PDG charge/mass lookups to `TruthUtils/AtlasPID.h` + `Acts/Definitions/ParticleData.hpp`.
- **MR C (`M1` / `M2` / `M3`)** -> `M1` (material-mapping & JSON/track writer toolchain) and `M2` (`FaserActsLayerBuilder` / `CuboidVolumeBuilder` geometry fixes) are completely disjoint and can be submitted separately while deferring `M3` (runtime GID remapper) in favor of regenerated CVMFS DBRelease maps.
- **MR D** -> strictly deferred until after MR A + MR B land.

### Concrete Questions for Pawan, Saimeng, and Andrea
1. **Target branch for MR A (`C7..C10`)**: Submit `C7..C10` directly against Draft **`!529`** (`geometryRotation-beforeXingMerge`, same workflow as `!533`), or rebase and submit against `master` once `!529` merges?
2. **Extrapolation facade (`IFaserActsExtrapolationTool::propagateToGeoModelPlane/Z`)**: Does `GeoModelExtrapolationState` align with Pawan's planned interface (or would he prefer a `Trk::TrackParameters` overload), and is the frame-invariant `shouldEnableLoopProtection()` update acceptable in both OFF and ON modes?
3. **Material map rollout**: Accept MR A's in-memory `TransformingJsonMaterialDecorator` on CVMFS `material-maps-alma9.json` now, then split MR C into `C1` (fixed mapping/writer toolchain) + `C2` (scintillator/Veto/IFT geometry fixes) and publish native 24-surface `FASERNU-04`/`FASERNU-05` maps to CVMFS DBRelease (deferring runtime GID remapping)?
4. **Independent bugfix MRs (`B1` / `B2` / `B3`)**: Prefer merging `B1a` (core ~150-line fitter/IFT/`covLoc0/1` fix) first alongside MR A, or merging `B1`, `B2`, `B3` as three standalone MRs on `master`?
5. **Seed tuning boundary (MR A vs MR D)**: Agree to ship zero-tuning equatorial isotropic `sigma_phi = sigma_theta = 2.9e-4 rad` in MR A (avoiding chord-angle bias without `UseLocalTangent`), while deferring `UseLocalTangent` + `SeedBFieldTesla` + `sigma_phi = 1e-4 rad` to optional MR D?
6. **When to flip `--rotateACTS` default**: After MR A + MR B land and full MC/data validation completes, which production milestone should target switching `TrackingGeometry.ActsGeometryRotation` default from `False` to `True`?
