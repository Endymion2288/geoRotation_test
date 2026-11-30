# Merge Request Title

`feat(kalman): add AbsPdgHypothesis, hadron pdgToCharge fix, CKF material switches and FaserActs ConfigFlags infrastructure`

---

## Metadata

- **MR ID**: `MR4d` (Tracking configuration infrastructure & hadron charge-sign bugfix MR — **depends only on `MR4b`, 0 rotation dependencies**)
- **Source branch**: `xcheng/calypso:mr/infra-tracking-config` (`faf1017141aa369d7e72ba02f8b073055bf77248`)
- **Target branch**: `faser/calypso:master` (stacked cleanly on `MR4b` `mr/fix-thread-safety` `fdbcf03c`)
- **Dependencies**: `MR4b` (`mr/fix-thread-safety`); **zero dependency on `MR1` (`mr/geo-rotation`)**
- **Diffstat**: `3` atomic commits, `19` files changed, `+546 / -144` lines across `CalypsoConfiguration`, `FaserActsKalmanFilter`, and `RootWriterTools`
- **Backward compatibility**: All new `FaserActs.*` flags and Gaudi properties default strictly to `faser/calypso:master` values (`AbsPdgHypothesis=13`, `CkfMultipleScattering=True`, `CkfEnergyLoss=True`, `MaxSharedClusters=6`, etc.). Only known intentional difference vs `9efc808c` is fixing the hardcoded `pion()` mass hypothesis in `RootTrajectorySummaryWriterTool` truth extrapolation to use the actual particle hypothesis (`muon()` for `|PDG|=13`, affecting only `t_time`, `res_eT_fit`, `pull_eT_fit`).

---

## 1. Why This Change Is Needed

Controlled tracking studies (electron vs muon hypotheses for Dark Photon $A' \to e^+e^-$ vs muons, multiple-scattering / energy-loss ablations, and multi-configuration comparison sweeps) required clean configuration plumbing that was previously hardcoded or broken on `master`:

1. **Hardcoded muon hypothesis & inverted hadron charge-sign lookup in writers**:
   - `CKF2`, `CreateTrkTrackTool`, `KalmanFitterTool`, and `CircleFitTrackSeedTool` hardcoded muon mass hypotheses (`Acts::ParticleHypothesis::muon()` / `Trk::muon`), preventing consistent electron (`|PDG|=11`) or hadron (`|PDG| in {211, 321, 2212}`) tracking studies.
   - `RootSeedWriteTool` and `RootTrajectorySummaryWriterTool` derived truth charge via `pid > 0 ? -1 : +1` (lepton convention only), which **inverted the charge sign** for positively charged hadrons ($\pi^+, K^+, p$), while `RootTrajectoryStatesWriterTool` omitted `pid == ±15, ±321`.
   - `RootTrajectorySummaryWriterTool` hardcoded `pion()` during truth extrapolation instead of using the particle's true hypothesis.
2. **Hardcoded CKF/KF/Seed parameters**:
   - `TrackFinderFunction` hardcoded `multipleScattering = true` and `energyLoss = true`, making ACTS material-effect ablations (such as Stage 11 Task 4's muon energy-loss proof) impossible without recompiling C++.
   - `CKF2`, `KalmanFitterTool`, and `CircleFitTrackSeedTool` hardcoded thresholds (`MaxSharedClusters`, `RefitCovarianceScale`, `OriginOffsetMm`, `std_cluster`, `BackwardOriginZMm`, `MinSeedClusters`, `MaxSharedSeedClusters`).
3. **ConfigFlags namespace collision & clobbering kwargs in `CKF2Config.py`**:
   - Athena `24.0.41` (`AthenaConfiguration/AllConfigFlags.py:397`) already reserves the ATLAS `Acts.*` ConfigFlags namespace (`ActsConfig.ActsConfigFlags`). Registering FASER tracking flags in an independent **`FaserActs.*`** category eliminates any collision.
   - `CKF2Cfg` previously overwrote caller-supplied keyword arguments unconditionally and lacked structured effective-configuration logging for reproducibility.

---

## 2. What Was Changed

### 2.1 Atomic Commit Breakdown (`mr/fix-thread-safety..mr/infra-tracking-config`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `8723eecd` | `feat(kalman,writers): add configurable AbsPdgHypothesis and fix hadron pdgToCharge sign lookup` | `ParticleHypothesisHelpers.h` (new), `test/ParticleHypothesisHelpers_test.cxx` (new), `CMakeLists.txt`, `CKF2.{h,cxx}`, `CreateTrkTrackTool.{h,cxx}`, `KalmanFitterTool.{h,cxx}`, `CircleFitTrackSeedTool.{h,cxx}`, `RootSeedWriteTool.cxx`, `RootTrajectorySummaryWriterTool.cxx`, `RootTrajectoryStatesWriterTool.cxx` (`+296 / -34`) |
| 2 | `3209a948` | `feat(kalman): expose CKF material-effect switches and configurable KF/Seed thresholds with master defaults` | `TrackFinderFunction.{h,cxx}`, `CKF2.{h,cxx}`, `KalmanFitterTool.{h,cxx}`, `CircleFitTrackSeedTool.{h,cxx}` (`+46 / -24`) |
| 3 | `faf10171` | `feat(kalman): add FaserActs ConfigFlags, non-clobbering CKF2Cfg kwargs and effective-config logging` | `Control/CalypsoConfiguration/python/AllConfigFlags.py`, `Tracking/Acts/FaserActsKalmanFilter/python/FaserActsConfigFlags.py` (new), `python/CKF2Config.py` (`+204 / -86`) |

### 2.2 ConfigFlags, Gaudi Properties, Defaults & Fail-Fast Guards

| ConfigFlag / Kwarg | Gaudi Component.Property | Type | Default (`master` parity) | Guard / Notes |
| --- | --- | --- | --- | --- |
| `FaserActs.AbsPdgHypothesis` | `CKF2`, `CreateTrkTrackTool`, `KalmanFitterTool`, `CircleFitTrackSeedTool` `.AbsPdgHypothesis` | `int` | `13` ($\mu$) | **Guard G5**: `initialize()` fails (`StatusCode::FAILURE`) if `AbsPdgHypothesis` is outside `{11, 13, 15, 211, 321, 2212}` |
| `FaserActs.CkfMultipleScattering` | `CKF2.CkfMultipleScattering` | `bool` | `true` | Propagated to `TrackFinderFunction` |
| `FaserActs.CkfEnergyLoss` | `CKF2.CkfEnergyLoss` | `bool` | `true` | Propagated to `TrackFinderFunction` |
| `CKF2Cfg` kwargs | `CKF2.MaxSharedClusters`, `MinNumberMeasurements` | `size_t` / `int` | `6` / `12` | Non-clobbering via `kwargs.setdefault(...)` |
| `CKF2Cfg` kwargs | `KalmanFitterTool.RefitCovarianceScale`, `OriginOffsetMm` | `double` | `10.0` / `10.0` | Normalized to `PascalCase` matching `SeedCovarianceScale` |
| `CKF2Cfg` kwargs | `CircleFitTrackSeedTool.std_cluster`, `OriginOffsetMm`, `BackwardOriginZMm`, `MinSeedClusters`, `MaxSharedSeedClusters` | `double` / `size_t` | `0.0231`, `10.0`, `2470.0`, `10`, `6` | Explicitly wired from previously hardcoded constants |
| `CKF2Cfg` kwargs | `absPdgHypothesis`, `initialVarianceInflation`, `seedToolKwargs` | Python | `13`, `[100,100,100,100,1000]`, `{}` | Emits single-line structured `FASER_EFFECTIVE_CONFIG_JSON` (`schema_version=1`) |

### 2.3 Explicitly Out of Scope

- **No ACTS geometry rotation** (`MR1`: `mr/geo-rotation`).
- **No tracking algorithm modifications** (`IsolateCandidateSmoothing`, `FixGetYNaN`, `UseLocalTangent`, `SeedBFieldTesla`, `FixSeedLocCovariance`, `UseAnisotropicSeedAngles`, exploratory seeding — all isolated in `MR2`: `mr/tracking-improvements`).

---

## 3. Samples & Tests Executed

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, `libchecker_gccplugins.so` enabled.

1. **New C++ unit test**: `ctest -R ParticleHypothesisHelpers_test` validating `isSupportedHypothesisPdg`, `actsParticleHypothesis`, `trkParticleHypothesis`, and `pdgToCharge` for $e^\pm, \mu^\pm, \tau^\pm, \pi^\pm, K^\pm, p/\bar{p}$ plus rejection of unsupported PDG codes.
2. **Negative Fail-Fast Guard G5 test**: Passing `AbsPdgHypothesis = 999` in Athena confirms immediate `StatusCode::FAILURE` (`rc = 1`).
3. **Default parity vs `faser/calypso:master` (`9efc808c`)**:
   - MC24 `DSID 100116` ($\mu^+$, 50 events) and `DSID 110051` ($A' \to e^+e^-$, 50 events) comparing `track_summary_ckf` (`95` branches), `track_states_ckf` (`187` branches), and `seed_summary` (`144` branches).
4. **ACTS Material-Effect 2×2 Ablation (Stage 11 Task 4, `G_T4_mat`)**:
   - Exercised `FaserActs.CkfEnergyLoss` and `FaserActs.CkfMultipleScattering` on `10,000` MC24 `100116_f00` $\mu^+$ events (`9,997/10,000` reconstructed; 3 deterministic outer-aperture `r = 125.6 mm` `KalmanFitterError:3` events when MS is turned off).

---

## 4. Quantitative Test Results

| Check | Sample / Scope | Result |
| --- | --- | --- |
| Unit test `ParticleHypothesisHelpers_test` | All 6 supported species ($\pm$) + invalid PDG rejection | **1/1 CTest PASS** |
| Fail-Fast Guard G5 (`AbsPdgHypothesis=999`) | Standalone Athena initialization test | **PASS** (`rc = 1`, explicit error token logged) |
| Default bitwise parity vs `9efc808c` | `100116` & `110051` (50 evts each) | `100116`: `track_states_ckf` **`187/187` `0-ULP`**, `seed_summary` **`144/144` `0-ULP`**, `track_summary_ckf` **`92/95` `0-ULP`** (only `t_time`, `res_eT_fit`, `pull_eT_fit` differ by `<= 0.076` due to fixing `pion() -> muon()` truth extrapolation); `110051` additionally reflects the single `eventID=10` dense-shower NaN-sort UB fix inherited from `MR4b` (49/50 clean events match `100116` pattern) |
| Default bitwise parity vs `MR2` | `100116` & `110051` (50 evts each) | **`426/426` branches `0-ULP`** (`max \|Delta\| = 0.0`) confirming clean stacking with `MR2` |
| `CkfEnergyLoss` / `CkfMultipleScattering` ablation (Stage 11 Task 4) | `100116_f00` (`10,000` $\mu^+$ events) | Turning OFF `CkfEnergyLoss` shifts median momentum by only **`-5.59 MeV`** (`-0.008%`); `CkfMultipleScattering` OFF shifts `+0.36 MeV`; both OFF `-4.17 MeV` — proving observed MC24 `-4%..-25%` muon bias originates from upstream `1,965.2 g/cm^2` (`258.36 X_0`) material energy loss, not ACTS tracking |

*Validation archives (CERN EOS)*:
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr4d_tracking_config/parity_mr4d_vs_base_*.json`
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr2_tracking_improvements/smoke_and_parity_summary.json`
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/summary.json`
