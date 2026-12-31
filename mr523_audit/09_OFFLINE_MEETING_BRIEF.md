# FASER Offline Software Meeting Brief — ACTS Geometry Rotation (`!523` / `!529` / `!533`)

**Audience**: Pawan, Saimeng, Andrea (FASER Offline Software) | **Date**: 2026-12-31
**Upstream status**: `!533` merged into `master` (`43dc6000`) / Draft `!529` (`da076044`). Live validation of Draft `!529` caught unrotated material maps, `0/110,875` 2-track overlay recovery, `100` dark-photon POCA vertices (vs `5,717` on `master`), `308,221` ERROR logs, and `27` ntuple failures.

---

## 1. Clean 8-MR Stack & Verification Summary

Original MR `!523` (`104` files, `+19,862 / -2,892`, plus a `2.27 MB` binary `.json.gz`) has been split into **8 zero-conflict MRs** on top of verbatim `!529` (`4af9b1df..da076044`) with **0 binary files**:

- **Independent Layer-1 readiness & CI**: Both **`MR B0`** (`432aae34`, `9/9` CTests) and **`MR A`** (`3407af97`, `16/16` CTests) are **independently review-ready and merge cleanly in either order with 0 conflicts** (`BASE_A` `739978fe`, tree `895e37f124c5`, `17/17` CTests). `13/13` `git merge-tree --write-tree` checks (`12` pairwise + `1` full-stack) have **0 conflicts**; `validation/fullstack-v3` (`e92eed79`, tree `ea5eb3d30545`) passes **`27/27` CTests**, and all 13 active builds pass **`289/289` CTests** with no `/eos` dependency (`NtupleFrameRoundtripPOCA_test` synthesizes a 2-track MC RDO from in-repo `100012` HITS via `--hits-pair 0,12`; optional `-DFASER_ENABLE_EOS_TESTS=OFF`).
- **Large-scale validation (`Phase F-v4`)**: **`310/310`** HTCondor shards (`248` core + `48` MR D + `7` refreshed `B1_ift` + `7` `B0_prereq_aligned_mat`) are `100%` git-SHA verified with `strict_gates.passed = true` (`0` violations).
- **Persistence & covariance**: `Trk::Track` stays in GeoModel coordinates (Option II, `!isRotated` bypass); `NtupleDumperAlg.cxx` drops `-60` net lines vs `master` (`-170` vs `!529`, `0` rotation branches) via non-virtual inline helpers on unchanged `IFaserActsExtrapolationTool` v1.0. Because standard `PHYS` ntuples carry `0` covariance branches (`cov_status="not_in_ntuple"`), the `25/25` Phase F-v4 roundtrips validate kinematics/extrapolation (`<= 1.39e-12 mm`)/POCA (`<= 1.78e-13 mm`), while `TrkTrackCovarianceStoreGate_test` Part B verifies 5×5 & 2×2 scaled covariance parity (`9.02e-16` `reco_off`, `1.78e-15` `reco_on`) across `3` POOL tracks extrapolated to GeoModel `z = -500 mm`.

| Order | MR | Branch (`HEAD`) | Diffstat (`0` bin) | CTests | Scope & Key Caveat |
| :-: | --- | --- | --: | :-: | --- |
| **1a/b** | **B0** | `review/prereq-cli-safety` (`432aae34`) | `25f, +1,624 / -223` | `9/9` | Real-data/4-st `merge` CLI (`+81/-25` q-ID `p=4.48e-8`; `-0.563 pp` eff cost disclosed below), `args.cond`, R1 low-hit `nDoF`/purity/branch-sync (`5,169 -> 0` mismatches), R3 Layer-1 writer guards, 4-bucket CKF2 closure |
| **1a/b** | **A** | `review/geometry-rotation-core` (`3407af97`) | `69f, +7,189 / -978` vs `!529` *(prod `49f, +2,373/-937`)* | `16/16` *(`17/17` on `BASE_A`)* | **Self-contained** (includes full R1 `NtupleDumperAlg` fix + test, 0-conflict merge with `MR B0` in either order); Option II persistence, R4/P1-2 unified silicon material validation (`+250 mm` shifted map rejected fail-closed; `FASERNU-04/05 12/12`, `FASER-01 9/9`), Option 4C ABI, R5 OFF `perp(mom)` / ON `|p x bHat|`, equatorial `covPhi` |
| **3** | **B3** | `review/tracking-bugfix-writers` (`77782ba2`) | `21f, +3,433 / -1,807` | `21/21` | Full writer safety/units/sync, `TruthPDGHelpers`, alignment 180-deg flip fixes (unrotated-only), rotated `pT`/`eta` in 3 writers |
| **4** | **B2** | `review/tracking-bugfix-seeding` (`d2f268ae`) | `10f, +1,493 / -445` | `22/22` | `CircleFit`/`CKF2` MT safety, collinear `20 TeV` fallback, $O(N)$ extraction, post-validation fallback, `MinNumberMeasurements <= 12` |
| **5** | **B1** | `review/tracking-bugfix-fitter` (`9fdbf53c`) | `14f, +2,252 / -189` | `23/23` | 4-st IFT/innovation outlier fixes, direct-`Trk` wafer-surface refit fix, rotation-gated `FullMatrixSeedInflation` / `RefitTransportMode=2` / `covLoc0/1` |
| **6** | **C1** | `review/material-map-mapping` (`8c44ff7f`) | `21f, +2,332 / -350` | `20/20` | ACTS `v32.0.2` row-major JSON normalization, rotated mapping/writers, hardened validator (`7/7` negative probes PASS incl. `+250 mm` shift) |
| **7** | **C2** | `review/material-map-geometry` (`29849731`) | `8f, +422 / -78` | `17/17` | `0` passive overlaps, 4-approach St0 envelope (`-1883.11/-1851.61/-1820.11 mm`); z-subdivision needs Geantino check |
| **8** | **D** | `review/optional-features` (`172700e9`) | `11f, +771 / -10` | `24/24` | All 3 switches default OFF (`B8_def == B7` `0 / 3,250,073` byte-exact); opt-in close-pair tuning + isolated smoothing |

---

## 2. Key Physics Results (Phase F-v4, `310/310` Shards)

- **OFF-mode closure & 4,500-event aligned-material proof**:
  - **3-st MC & overlay (`B4 vs B0_prereq`)**: Exact `0.0` start kinematics, matched keys, POCA validity, and overlay (`110,875` events), with machine-epsilon extrapolation (`<= 9.95e-14 mm`) and POCA `x/y/chi2` (`dchi2 <= 1.82e-12`). `FASERNU-05` real data (`020012`+`022404`) intentionally restores `3/12 -> 12/12` silicon coverage (`98 -> 113` fwd tracks).
  - **4-st `FASERNU-04` (`B4 vs B0_prereq`)**: Rejecting 4 mislocated all-zero passive entries (`(4,1,1),(7,1,1),(8,2,1),(10,2,1)`) yields tails across `4,000` MC events (`fwd` `3,108` `+0/-1` med `9.51e-8` max `65.59%` `>1%/10%=6/4` qflip `0/0`; `bwd` `3,219` `0/0` med `8.57e-8` max `86.97%` `10/5` qflip `1/1`; `merge` `3,309` `0/0` med `9.45e-8` max `86.97%` `9/5` qflip `0/1`; `st0==0` `fwd 259/259` equal [`224` fid], `bwd 3/160` changed, `merge 1/66` changed).
  - **Aligned-material proof (`B4 vs B0_prereq_aligned_mat`, `4,500` events = `4,000` MC + `500` Run `015849`)**: Removing only those 4 all-zero entries from `B0_prereq`'s map gives **exact `0.0` start kinematics, `0` gained/lost, `0` charge flips, `0` extrap mask diffs (`<= 1.14e-13 mm`), and `0` POCA gained/lost/drifted** across all `3,108` fwd / `3,219` bwd / `3,309` merge MC tracks and Run `015849` `69/69` fwd + `77/77` merge.
- **Core rotation (`MR A` ON `B5`)**:
  - **`B5 vs B4` (ON vs OFF, same IFT merge)**: 3-st muons `sigG 0.0932 -> 0.0674`, `qmis 2.99% -> 0.99%` (`168/15`, `p=6.56e-34`); 4-st `fwd` eff `+4.47 pp` (`90.18% -> 94.65%`), `qmis 1.32% -> 0.37%` (`29/3`, `p=2.56e-6`); 4-st `merge` eff `95.88% -> 95.99%` (`p=0.755`), `sigG 0.0662 -> 0.0434`, `qmis 1.06% -> 0.30%` (`24/3`, `p=4.92e-5`); dark photons `sigG 0.4188 -> 0.1762`, `qmis 10.66% -> 3.06%`, POCA `5,717 -> 6,067`; overlay `91.613% -> 92.528%` (`+1,014`).
  - **`B5 vs B1_ift` (corrected rotated readout `inject_b1_rot`: `0.0` with `B1` on `3,149` fwd + `3,040` bwd, `0.0%` all-sentinel extraps)**: `fwd` eff `92.36% -> 94.65%` (`+77/-12`, `p=9.04e-13`), `qmis 0.92% -> 0.37%` (`21/2`, `p=6.60e-5`); `bwd` eff `90.18% -> 94.65%` (`+134/-7`, `p=1.43e-31`), `qmis 0.72% -> 0.50%` (`14/3`, `p=0.0127`); `merge` eff `94.12% -> 95.99%` (`+62/-9`, `p=7.34e-11`), `sigG 0.0624 -> 0.0434`, `qmis 0.77% -> 0.30%` (`19/2`, `p=2.21e-4`).
- **Tracking bugfix stack (`MR B` ON `B7 vs B5`, OFF `B6 vs B0_prereq`)**:
  - `B7 vs B5`: overlay `+1,129/-761` (`+368`, `p=2.49e-17`, `<2 mm` `86.92% -> 88.87%`), 4-st `merge` eff `95.99% -> 96.69%` (`p=3.59e-5`), P3 POCA `6,067 -> 6,129`, `0` refit failures, `-13,517` WARN, `-1,374` ERR; 4-st `fwd >=1 TeV` `qmis` `4/0` (`p=0.125`, suggestive).
  - `B6 vs B0_prereq`: large OFF regressions removed (`P4 +51/-9`, `P3 fwd +38/-55 p=0.097`, `P3 POCA +20/-25 p=0.551`).
- **`MR D` single-factor decomposition (`12` shards)**: `B8_def == B7` (`0 / 3,250,073` elements byte-exact across `1,880` arrays); `IsolateCandidateSmoothing` changes only `1` `bwd_trk_rmax` (`0.01073 mm` in `B8_smooth vs B8_def`) and `2 bwd + 1 fwd` `rmax <= 0.585 mm` (`B8 vs B8_tancov`, none crossing `95 mm`) with exact `0.0` start kinematics/charge/POCA/overlay; `B8_tan` drives overlay `+242/-149` (`p=2.96e-6`, `<2 mm` `88.87% -> 89.98%`) with DP `qmis 3.52% -> 3.72%` (`0/6`, `p=0.0312`); `B8_tancov` gives overlay `+327/-194` (`p=6.11e-9`) and DP `qmis 3.66%` (`2/7`, `p=0.180`).

---

## 3. Recommended Review Order & 4 Decisions Needed

Start review with **`MR B0` and `MR A` in parallel** (both self-contained, `0`-conflict merge in either order), then `MR B3 -> B2 -> B1`, `MR C1` / `C2`, and `MR D`. Four concrete decisions for the meeting:

1. **`MR A` target branch & `UseOriginSurfaceBasis` default**: Land `MR A` (`C7..C10`) onto Draft `!529` vs directly onto `master`, and confirm keeping `UseOriginSurfaceBasis = False` by default (preserving `0.0` `master` POCA parity on legacy `Trk::Track` inputs).
2. **`MR C2` Geantino check & CVMFS map schedule**: Confirm running a dedicated Geantino / integrated-$X_0$ check on `FaserActsLayerBuilder.cxx:59-104`'s z-subdivision before merging `MR C2`, and set the CVMFS DBRelease schedule for regenerated `MR C1` maps.
3. **`MR D` opt-in policy**: Keep all 3 switches default OFF upstream (given `B8_tan` overlay `+242/-149` vs DP `qmis` `0/6` `p=0.0312`), or keep `MR D` on a separate development branch.
4. **`MergeTracksAlg` follow-up**: Confirm opening a small follow-up fix for `MergeTracksAlg` ranking `{st0, st1, st2}` tracks above valid `{st1, st2, st3}` tracks (causing `7/35` lost fiducial keys and `15/220` `bwd_only` drops in 4-station `merge`, while `28/35` are soft `53.5 GeV` muons across the `1.9 m` IFT–St1 gap).
