# Merge Request Title

`feat(kalman,seeding): add standalone frame-agnostic CKF smoothing, seed numerical/tangent/covariance improvements and exploratory seeders`

---

## Metadata

- **MR ID**: `MR2` (Standalone Tracking & Seeding Algorithm Improvements — **depends only on `MR4b` + `MR4d`, ZERO dependency on `MR1` geometry rotation**)
- **Source branch**: `xcheng/calypso:mr/tracking-improvements` (`529446e95719607cf67d5dd19934efab5bf05b17`)
- **Target branch**: `faser/calypso:master` (stacked cleanly on `MR4d` `mr/infra-tracking-config` `faf10171`)
- **Dependencies**: `MR4b` (`mr/fix-thread-safety`) + `MR4d` (`mr/infra-tracking-config`); **zero dependency on `MR1` (`mr/geo-rotation`)** — builds, passes all CTests, and runs cleanly in both unrotated and rotated frames
- **Diffstat**: `7` atomic commits, `11` files changed, `+1617 / -65` lines across `FaserActsKalmanFilter` (including `CandidateIsolatedSmoothing` and `CircleFitTrackSeedFixes_test` C++ unit tests)
- **Default behavior & backward compatibility**: **Every single new algorithm switch defaults to `False`, and `FaserActs.SeedBFieldTesla` defaults to `0.55` T** — achieving **`426/426` branches `0-ULP` bitwise identical** against `MR4d` on `100116` and `110051`. Non-default experimental parameters emit explicit `[EXPERIMENTAL CONFIGURATION]` warnings.

---

## 1. Why This Change Is Needed (Addressing Reviewer Questions)

All non-rotation tracking and seeding fixes have been completely separated from `MR1` (`mr/geo-rotation`) into 7 independent, opt-in atomic commits, with dedicated Stage 11 physics investigations directly answering collaborator questions raised during FASER tracking reviews (Oscar, Michaela, Tomo):

1. **Candidate-isolated RTS smoothing (`IsolateCandidateSmoothing`, Commit 1)**:
   - On `master`, ACTS CKF runs `GainMatrixSmoother` sequentially over candidates sharing a single `VectorMultiTrajectory`, overwriting smoothed states on shared Station-1/Station-2 nodes from competing branches. This created an artificial `-5.0 pp` dip in 9-layer smoothed residual plots at Station 2 and doubled sign-flip contamination (`26.73% -> 12.31%`) in per-layer `track_states`.
   - `IsolateCandidateSmoothing` copies each selected candidate into an isolated trajectory before smoothing, completely fixing per-layer `states` while leaving final post-refit tracks **`100.0%` track-by-track unchanged**.
2. **Numerical stability in circle seeding (`FixGetYNaN`, Commit 2)**:
   - Guarding negative circle radicands, applying `dzOut` penalties, and handling non-finite scores prevents `NaN` propagation and strict-weak-ordering UB in dense EM showers.
3. **Analytical circle tangent seed direction (`UseLocalTangent`, Commit 3 — Stage 11 Task 3)**:
   - On `master`, `CircleFitTrackSeedTool` estimates initial track direction from the Station-1$\to$Station-2 straight chord, introducing a charge-dependent deflection bias $\Delta t_y = -q\,\Lambda_1 / p$ with exact field-map integral $\Lambda_1(0,0) = 85.5928\text{ MeV}\cdot\text{rad}$.
   - Under tight production angular covariance (`sigma_phi = 100 urad`), this chord bias causes significant low-momentum track/charge-ID loss; evaluating the analytical circle tangent reduces the bias by **`18–40x`** while keeping the reference plane `origin_z_F` **`0.0 mm` invariant**.
4. **Effective dipole B-field parameter (`SeedBFieldTesla`, Commit 4 — Stage 11 Tasks 1 & 2, answering Michaela / Oscar / Tomo)**:
   - **`[EXPERIMENTAL CONFIGURATION]`**: Official default remains **`0.55 T`**. Exposing `SeedBFieldTesla` (with experimental preset `0.473662 T` explicitly logged with `[EXPERIMENTAL CONFIGURATION]` `WARNING`) eliminates the `+15.7%` systematic overestimation of 3-station seed momentum.
   - **Answers Michaela / Oscar ("Is `0.473662 T` circular or overfitted?")**: Stage 11 Task 1 proves from zero free parameters that `0.473662 T` is an exact geometric constant of the 3-station FASERNU-04 Halbach magnet + field-free inter-station gap geometry (`0.473654 T`, closing within **`+8 uT / 0.0017%`**), that `R_taubin` and seed charge are **`0-ULP` invariant** across `224,910` seeds, and that fixed-hit post-CKF momentum shifts by only **`-0.0335%`** (`< 0.1%`). The previously observed post-CKF shift was a conditional selection artifact (`|r_seed| < 0.10` on shared hits).
   - **Answers Tomo ("Does `B_eff` vary with kinematics/species, and do we need a 2D model or new Particle Gun?")**: Stage 11 Task 2 shows that after removing upstream muon energy loss via local truth `p_G4(S1)`, $B_{\text{eff}}$ is flat in **`0.47388–0.47512 T`** across `15–1000 GeV`, all 6 MC24 samples ($e^\pm/\mu^\pm$) agree within `0.473662 T ± 0.5%`, $\mu^+/\mu^-$ is symmetric to `0.017%`, and on a strictly disjoint validation set (`101k` events, `63,815` tracks) scalar `0.473662 T` matches or outperforms 2D Laplace harmonic models — no new Particle Gun is required for 3-station inner-aperture tracking.
5. **Decoupling swapped local covariance (`FixSeedLocCovariance`, Commit 5) from anisotropic angular covariance (`UseAnisotropicSeedAngles`, Commit 6)**:
   - Replaced the legacy coupled `legacySwappedCovLoc` toggle with two strictly orthogonal flags:
     - `FixSeedLocCovariance`: corrects the swapped `covLoc0/covLoc1` (`81.0 / 0.0361 mm^2` $\to$ `0.0361 / 81.0 mm^2` matching physical `loc0 = +y_F` bending axis, `loc1 = +x_F` coarse axis) — completely frame-independent.
     - `UseAnisotropicSeedAngles`: applies anisotropic physical slope variances ($\sigma_{t_y} = 1.0 \times 10^{-4}\text{ rad}$, $\sigma_{t_x} = 2.9 \times 10^{-4}\text{ rad}$) in **both** frames: in the rotated frame (`MR1` + `MR2` integration), diagonal `covPhi = 1.0e-6`, `covTheta = 8.41e-6`; in the unrotated frame, projected via a mathematically proven **everywhere strictly positive-definite (SPD) pole-regularized $2\times 2$ Jacobian** (`UsePhysicalSlopeCovariance = True`) that smoothly limits to `master`'s `0.1089 rad^2` at $r_\perp \to 0$ and converges to the exact analytical Jacobian at $r_\perp \gg s_{\text{floor}}$.
6. **Frame-agnostic exploratory seeding controls (`SeedPreFilter`, `SeedImprovedDedup`, `SeedStripFieldFit`, Commit 7)**:
   - **`[EXPERIMENTAL CONFIGURATION]`**: All default **`False`**. `SeedStripFieldFit` was refactored to query `MagField::FaserFieldCache` at `(0, 0, z_F)` and `cl->detectorElement()->transform()` directly in the physical FASER frame — eliminating any dependency on `FASERMagneticFieldWrapper` or `MR1` — so it runs identically in both unrotated and rotated frames (and provides a parameter-free path for future 4-station IFT `+1.81%` / outer-aperture studies).

---

## 2. What Was Changed

### 2.1 Atomic Commit Breakdown (`mr/infra-tracking-config..mr/tracking-improvements`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `0361cff5` | `fix(kalman): add candidate-isolated CKF smoothing option (IsolateCandidateSmoothing) with unit test` | `CKF2.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `CMakeLists.txt`, `test/CandidateIsolatedSmoothing_test.cxx` (new), `doc/candidate_smoothing.md` (new) (`+259 / -0`) |
| 2 | `ac9c30a7` | `fix(seeding): add FixGetYNaN numerical stability guard and NaN-safe seed comparator` | `CircleFitTrackSeedHelpers.h` (new), `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `CMakeLists.txt`, `test/CircleFitTrackSeedFixes_test.cxx` (new) (`+239 / -17`) |
| 3 | `f8cdbb86` | `feat(seeding): add UseLocalTangent analytical circle tangent seed direction option` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` (`+114 / -10`) |
| 4 | `e2c5269a` | `feat(seeding): add configurable SeedBFieldTesla effective dipole field parameter (experimental 0.473662 T preset)` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py` (`applyFaserActsPreset`), `test/CircleFitTrackSeedFixes_test.cxx` (`+131 / -13`) |
| 5 | `66996139` | `fix(seeding): add frame-independent FixSeedLocCovariance option correcting swapped covLoc0/covLoc1` | `CKF2Config.py`, `FaserActsConfigFlags.py` (`+24 / -6`) |
| 6 | `cb8b287b` | `feat(seeding): add frame-agnostic UseAnisotropicSeedAngles with SPD pole-regularized unrotated Jacobian` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` (`+204 / -6`) |
| 7 | `529446e9` | `feat(seeding): add frame-agnostic exploratory SeedPreFilter, SeedImprovedDedup and FASER-frame SeedStripFieldFit` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` (`+675 / -42`) |

### 2.2 ConfigFlags, Gaudi Properties, Defaults & Fail-Fast Guards

| ConfigFlag (`FaserActs.*`) | Gaudi Property | Type | Default (`master` parity) | Experimental / Recommended Value | Logging / Guard |
| --- | --- | --- | --- | --- | --- |
| `IsolateCandidateSmoothing` | `CKF2.IsolateCandidateSmoothing` | `bool` | **`false`** | `true` (`stage09_recommended`) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FixGetYNaN` | `CircleFitTrackSeedTool.FixGetYNaN` | `bool` | **`false`** | `true` (`stage09_recommended`) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `UseLocalTangent` | `CircleFitTrackSeedTool.UseLocalTangent` | `bool` | **`false`** | `true` (`stage09_recommended`) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `SeedBFieldTesla` | `CircleFitTrackSeedTool.SeedBFieldTesla` | `double` | **`0.55`** T | **`0.473662` T `[EXPERIMENTAL CONFIGURATION]`** | Emits `[EXPERIMENTAL CONFIGURATION]` `WARNING` whenever `!= 0.55` |
| `FixSeedLocCovariance` | `CKF2Cfg` $\to$ `CircleFitTrackSeedTool.covLoc0/1` | `bool` | **`false`** (`81.0`/`0.0361`) | `true` (`0.0361`/`81.0 mm^2`) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `UseAnisotropicSeedAngles` (+ `SeedSigmaTy`, `SeedSigmaTx`) | `CircleFitTrackSeedTool.{UsePhysicalSlopeCovariance, SeedSlopeVarTy, SeedSlopeVarTx, SeedPoleFloor}` | `bool`/`double` | **`false`** (`1.0e-4`, `2.9e-4` rad; `1e-6`, `8.41e-6`, `8.7879e-3`) | `true` (`stage09_recommended`) | **Guard G3**: fails (`rc=1`) if `!rotated && !UsePhysicalSlopeCovariance && covPhi < 1e-3`; **Guard G4** (in integration): fails (`rc=1`) if `rotated && UsePhysicalSlopeCovariance` |
| `SeedPreFilter` (+ `PreFilterMaxTx`, `PreFilterMaxDeltaTx`, `PreFilterMaxXSagittaMm`) | `CircleFitTrackSeedTool.SeedPreFilter` et al. | `bool`/`double` | **`false`** (`0.12`, `0.045`, `5.0`) | **`[EXPERIMENTAL CONFIGURATION]`** (keep OFF) | Emits `[EXPERIMENTAL CONFIGURATION]` `WARNING` when `True` |
| `SeedImprovedDedup` (+ `MaxSharedS23Clusters`, `SeedMaxReducedChi2`) | `CircleFitTrackSeedTool.SeedImprovedDedup` et al. | `bool`/`size_t`/`double` | **`false`** (`4`, `35.0`) | **`[EXPERIMENTAL CONFIGURATION]`** (keep OFF) | Emits `[EXPERIMENTAL CONFIGURATION]` `WARNING` when `True` |
| `SeedStripFieldFit` (+ `FieldGridZMinMm`, `FieldGridZMaxMm`, `FieldGridStepMm`) | `CircleFitTrackSeedTool.SeedStripFieldFit` et al. | `bool`/`double` | **`false`** (`-2000`, `2600`, `1.0`) | **`[EXPERIMENTAL CONFIGURATION]`** (keep OFF; ~50x CPU) | Emits `[EXPERIMENTAL CONFIGURATION]` `WARNING` when `True` |

Named helper presets in `FaserActsConfigFlags.py`: `applyFaserActsPreset(flags, "official_master" | "rotation_only" | "stage09_recommended")` (the latter logs an explicit `[EXPERIMENTAL CONFIGURATION]` `WARNING`).

### 2.3 Explicitly Out of Scope

- **No ACTS geometry rotation** (`MR1`). Note: when `MR1` and `MR2` are combined (as verified on `mr/integration` `e74961b0`), a 3-file integration glue commit unifies rotated vs unrotated angular covariance dispatch and enforces Guard G4.
- **No `NtupleDumper` / blinding / reduced VetoNu charge changes** (`MR3`, `MR4c`).

---

## 3. Samples & Tests Executed

1. **Standalone C++ Unit Tests (`3/3` CTests in `FaserActsKalmanFilter`)**:
   - `ParticleHypothesisHelpers_test` (inherited from `MR4d`).
   - `CandidateIsolatedSmoothing`: synthetic ACTS `VectorMultiTrajectory` proving isolated smoothing prevents cross-branch state overwrite.
   - `CircleFitTrackSeedFixes_test`: 1,000 adversarial `{NaN, Inf, finite}` strict-weak-ordering cases, negative-radicand guard, analytical circle tangent closure, `SeedBFieldTesla` scaling, SPD pole-regularized $2\times 2$ Jacobian assertions ($r_\perp = 0$ strictly SPD with $\Sigma_{\phi\phi} \to 0.1089$, $r_\perp \gg s_{\text{floor}}$ exact Jacobian), and 18-wafer synthetic 5-parameter recovery for `SeedStripFieldFit`.
2. **Standalone Unrotated Parity & Smoke (`MR2` without `MR1`)**:
   - Default OFF parity vs `MR4d`: `100116` & `110051` (50 evts each, `426` branches).
   - Unrotated single-factor smoke (`U0..U7` + `E1..E3` exploratory arms) on `100116` & `110051` (50 evts each) + Guard G3 negative test.
3. **Full-Matrix Wave 4 HTCondor Validation (`mr/integration`, `16` core arms + `6` exploratory controls)**:
   - Muon MC (`100116`, `100117`, `100044`: 50,000 evts each $\times$ 3-st & 4-st IFT), Dark Photon MC (`110051` 20k 3-st/4-st, `110033` 10k, `110038` 19,999/20k), Overlay Tier-2 (`908,731` evts across 36 shards), Real Data full segments (`015849` `118,520` evts, `020012` `65,171` evts).
   - Gate C3 bitwise closure (`stage09_recommended` vs frozen Stage 09 backup `d0143aff`) across `100116`, `110051`, `008749`, `10004X`, `015849`, and diagnostic trees.
4. **Stage 11 Targeted Physics Investigations (Tasks 1, 2, 3, 7, 8)**:
   - **Task 1**: Zero-free-parameter 6-step `FaserFieldTable_v2.root` derivation, 6-level controlled ladder (L4 ACTS `EigenStepper` vs RK4 on `10,000` rays; L5 18-wafer digitization on `2,000` rays), and full-sample `R0 vs R4` non-circularity proof across 5 MC24 datasets (`168,707` paired events / `224,910` paired seeds / `121,997` fixed-hit tracks).
   - **Task 2**: Strictly disjoint Calibration (`17` files / `79k` evts) vs Validation (`20` files / `101k` evts / `60,634` seeds / `63,815` tracks, `10,000` event-cluster bootstrap) across 6 MC samples including `S11-B4` (`6,000` single-$\mu^\pm$ with local `p_G4(S1)` truth).
   - **Task 3**: Exact field integral closure + 20-pair `origin_z_F` zero-drift audit + dual-covariance (`R0->R3` loose vs `R7_no_localtan->R7` tight) single-factor `UseLocalTangent` isolation across `100116`, `100117`, `110033`, `110051`, `110038`.
   - **Task 7**: 12-arm factorial ablation & exact 5-class (`C1..C5`) same-track paired bootstrap (`10,000` resamples, `purity in {0.50, 0.70, 0.90}`).
   - **Task 8**: 18-wafer unmerged evolution + `497` matched anomalous/control pairs + `[DIAGNOSTIC-ONLY]` Per-Seed Oracle causal decomposition on `110051` (`19,994/20,000` evts) and `110033` (`10,000` evts).

---

## 4. Quantitative Test Results

### 4.1 Standalone Unit Tests, Guards & Bitwise Closure

- **CTests**: **3/3 PASS** (`ParticleHypothesisHelpers_test`, `CandidateIsolatedSmoothing`, `CircleFitTrackSeedFixes_test`); **Guard G3 PASS** (`rc=1`); **10/10 CTests + G1–G5 PASS** on `mr/integration`.
- **Default OFF parity vs `MR4d`**: **`426/426` branches `0-ULP`** (`max |Delta| = 0.0`) on both `100116` and `110051`.
- **Gate C3 (Full `stage09_recommended` vs Stage 09 backup `d0143aff`)**: **`100% 0-ULP`** on `100116` (`476` brs), `008749` (`48` brs), `10004X` (`48` brs), `015849` (`595` brs), and diagnostic trees (`187+107+144` brs); `110051` `474/476` `0-ULP` (2 vertex momentum magnitude branches differ by `1-ULP`, `~1e-13` rel, from retaining `master`'s `sqrt(px^2+py^2+pz^2)`).
- **Zero-crash dual-frame verification**: All `U0..U7`, `R0..R7`, and `E1..E3` (both unrotated and rotated) execute with `0` crashes.

### 4.2 Stage 11 Task 1 & Task 2 — `SeedBFieldTesla = 0.473662 T` `[EXPERIMENTAL CONFIGURATION]` Proof & Cal/Val Stability

| Zero-Free-Parameter Derivation Step (`FASERNU-04`, `FaserFieldTable_v2.root`) | Cumulative $B_{\text{eff}}$ [T] | $\Delta B$ |
| --- | ---: | ---: |
| 0. Nominal uniform TDR field ($c = 0.3$) | `0.550000` | — |
| 1. Halbach magnet center peak field | `0.568000` | `+18.000 mT` |
| 2. Exact boxcar Green's-tent gap duty cycle (`83.327449%`) | `0.473300` | `-94.700 mT` |
| 3. Real Halbach fringe fields (3-pt tent integral, $c=0.3$) | `0.473958` | `+658 uT` |
| 4. 9-pt intra-station `±30 mm` Taubin circle weighting | `0.473965` | `+8 uT` |
| 5. Exact CODATA `0.299792458 / 0.3` constant | `0.473637` | `-328 uT` |
| 6. Inner-aperture `r <= 60 mm` 2D Halbach average | **`0.473654`** | `+17 uT` |
| Historical `110051_f00` median reference | **`0.473662`** | **`+8 uT (0.0017%)`** |

- **L4 ACTS `EigenStepper` vs RK4 (`9,689` in-aperture rays)**: median difference **`+11.0 ppm`** (`IQR68 = 5.4 ppm`, well below `<50 ppm` gate).
- **Non-circularity proof (`R0 0.55 T` vs `R4 0.473662 T`, `168,707` events / `224,910` seeds)**: `max |Delta R_taubin| = 0.0 mm`, `max |Delta chi2| = 0.0`, `max |Delta origin_z_F| = 0.0 mm`, `0` charge diffs, `0` seed-count diffs; on `121,997` fixed-hit (C1) Good95 tracks, median post-CKF `(p_R4 - p_R0)/p_R0 = -0.0335%` (`IQR68 = 0.1724%`). Imposing `|r_seed| < 0.10` on shared hits artificially pulls biased `R0` post-CKF residual to `-10.87%` (`N=4,119`) vs `-0.37%` (`N=8,585`) for `R4`, while unconditional `R0` (`-2.39%`) and `R4` (`-2.53%`) agree.
- **Disjoint Validation Model Comparison (`60,634` seeds / `63,815` tracks, 10k bootstrap)**:
  - `M0 (0.55 T)`: seed median **`+15.69%`**, `IQR68 = 5.12%`, `f(|r|>0.20) = 17.72%`.
  - **`M1 (0.473662 T)`**: seed median **`-0.37% [-0.41, -0.33]`**, `IQR68 = 4.41%`, `f(|r|>0.20) = 5.94%`.
  - `M3 (2D Laplace harmonic)`: seed `Delta IQR68(M3-M1) = +0.022%` (`z = +4.13`, slightly wider than `M1`), `Delta f20 = +0.002%` (`z = +0.10`).
  - Post-CKF paired tracks (`R4 0.473662 T` vs `R0 0.55 T`, `N = 63,815`): `Delta IQR68 = +0.028%` (`z = +1.61`), `Delta f20 = +0.025%` (`z = +1.00`) — both well within `|z| < 3`.
- **Topology scope disclosure**: `0.473662 T` applies to **3-station (`S1+S2+S3`) inner aperture (`r <= 75 mm`)**. For 4-station IFT, the upstream 1.5 m magnet raises $B_{\text{eff}}$ to **`0.48236 T` (`+1.81%`)**; future 4-station or outer-aperture (`r > 80 mm`) work should use field-map integration (`SeedStripFieldFit`).

### 4.3 Stage 11 Task 3 — `UseLocalTangent` Analytical Closure & Tight-Covariance Charge-ID Gains

- **Analytical closure**: Exact field integral $\Lambda_1(0,0) = 85.5928\text{ MeV}\cdot\text{rad}$ matches MC `R0 -> R3` to **`0.15%`** (`100116 -85.47`, `100117 +85.34 MeV·rad`); `UseLocalTangent = True` suppresses directional bias by **`18–40x`** (`100116 -1.1687 -> +0.0631 mrad`; `110051 e-: +0.1232 -> +0.0031 mrad`, `e+: -0.1199 -> -0.0033 mrad`), with **`|Delta origin_z_F| == 0.0 mm`** across all 20 pairs (`121,752` multi-station events).
- **Single-factor Charge-ID recovery under tight covariance (`R7_no_localtan -> R7_all_stage09`)**:
  - `100116` ($\mu^+$, `N=29,378`): unconditional Charge-ID **`77.62% -> 78.63% (+1.01 pp, McNemar p = 3.37e-82)`** (and unrotated `U7_no_localtan -> U7`: `+0.99 pp, p = 4.87e-56`, `cMis 0.250% -> 0.160%`).
  - `100117` ($\mu^-$, `N=30,411`): **`77.54% -> 78.66% (+1.12 pp, p = 1.07e-96)`**.
  - `110033` (low-$p$ $A'$, `N=17,193` / `7,105` pairs): **`65.87% -> 67.95% (+2.08 pp, p = 2.11e-61)`**; opposite-sign (OS) pair efficiency **`57.06% -> 59.94% (+2.89 pp, p = 2.46e-35)`**.
  - Combined lepton Good95 (`e± + μ±`): net **`+0.72 pp`** unconditional correct-charge efficiency (`True+ 68.31%`, `True- 68.35%`; conditional `98.95% / 98.83%`).

### 4.4 Stage 11 Tasks 7 & 8 — `IsolateCandidateSmoothing`, Station-2 Causal Closure & Incremental Gains Over `MR1`

- **`IsolateCandidateSmoothing` (`R0 -> R1`)**: `C2 = C3 = C4 = 0` on `110051` (`24,154` tracks, `100.0%` identical post-refit tracks); eliminates the Station-2 `-5.0 pp` artificial smoothing dip, halves sign flips in smoothed states (`26.73% -> 12.31%`), and shrinks `IQR68(epsilon)` by `42%`.
- **Station-2 causal closure (`110051`, `[DIAGNOSTIC-ONLY]` Per-Seed Oracle)**:
  - `S2L0_s1` Filtered peak (`41.95%`, **`99.6%` closed**): `34.99 pp (83.4%)` inherent 1-arm (`S1+S2`) finite-lever Gaussian $q/p$ folding (`initialVarianceInflation[q/p]=1000` discards the 3-station prior; `sigma(epsilon)=1.851` predicts `35.16%` vs `34.99%` observed, naturally dropping to `8.5%` at S3) + `6.96 pp (16.6%)` mis-hits/mixed seeds.
  - `S1L0_s0` Smoothed tail (`23.34%`, **`99.8%` closed**): `-0.80 pp` `IsolateCandidateSmoothing` + `-4.35 pp` S2 mis-hits + `-9.68 pp` S1/S3 mis-hits + `-0.08 pp` mixed seeds + `8.38 pp` physical one-sided Bethe-Heitler bremsstrahlung floor (`98.8%` of wrong-sign tracks eliminated; residual **`0.05 pp`**).
- **Incremental physics gains when combined with `MR1` (`R0_rot_only -> R7_all_stage09`) & standalone unrotated behavior (`U0 -> U7`)**:
  - **Combined with `MR1` (`R0 -> R7`)**: Overlay `008749` Data C2R **`93.123% -> 93.759% (+0.636 pp; +2.432 pp vs U0)`**; Overlay global `92.983% -> 93.198%` (`+0.981 pp vs U0`); `110051` pair eff **`61.66% -> 62.13% (+0.47 pp; +5.86 pp vs U0)`**; `110038` pair eff **`60.32% -> 60.84% (+0.52 pp; +6.23 pp vs U0)`**; `110033` pair eff **`63.68% -> 64.10%`**; median $\chi^2/\text{ndf}$ drops across every dataset (`100116` `0.807 -> 0.699`, `100044` 4-st `0.817 -> 0.788`, `110051` `0.918 -> 0.891`, `110033` `0.924 -> 0.817`); Real Data Cluster-Jaccard (`U0 -> R7`) net track gains: `015849` **`+290`** (3-st) / **`+211`** (4-st), `020012` **`+271`** (3-st) / **`+247`** (4-st).
  - **Standalone unrotated (`U0 -> U7`, honest disclosure)**: Halves 3-st muon charge misID (`100116`: `0.31% -> 0.16%`; `100117`: `0.60% -> 0.31%`) and improves Overlay `008749` Data (`+0.693 pp`), while on unrotated `110051` correcting `covLoc0/1` (`U5`) interacts with the unrotated polar singularity (`covPhi = 0.1089 rad^2`), slightly lifting the unrotated left tail (`37.84% -> 38.87%`, `+1.04 pp`). This confirms that keeping all `MR2` switches **`False` by default** and pairing `MR2` with `MR1` for production is the right design.
  - **Exploratory controls (`E1..E3`, why they stay `False` by default)**: All three run cleanly with zero crashes in both rotated and unrotated frames. On `110051` relative to `R7_all_stage09` (`62.13%` pair eff, `26.15%` fake rate): `SeedPreFilter` lowers pair eff by `-3.77 pp` (`58.36%`; unrotated `52.43%`); `SeedImprovedDedup` cuts fake rate by `-3.45 pp` (`22.70%`) at a `-2.03 pp` pair-eff cost (`60.10%`; unrotated `54.90%`); `SeedStripFieldFit` (whose physical-frame seeder executes without rotation dependency in both frames) achieves `61.78%` pair eff in rotated (`-0.35 pp` vs `R7`) and `55.53%` in unrotated (`-0.80 pp` vs `U7` `56.33%`) at ~50x CPU overhead.

*Validation archives (CERN EOS)*:
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr2_tracking_improvements/smoke_and_parity_summary.json`
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/mr_refactor_validation_report.pdf`
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/` (Tasks 1, 2, 3, 7, 8 PDF reports & `summary.json`)
