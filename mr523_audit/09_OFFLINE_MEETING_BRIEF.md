# FASER Offline Software Meeting Brief — ACTS Geometry Rotation (`!523` / `!529` / `!533`)

**Audience**: Pawan, Saimeng, Andrea (FASER Offline Software) | **Date**: 2026-12-30
**Upstream status**: `!533` merged into `master` (`43dc6000`) / Draft `!529` (`da076044`). Live validation of Draft `!529` caught unrotated material maps, `0/110,875` 2-track overlay recovery, `90` dark-photon POCA vertices (vs `5,717` on `master`), `308,100` ERROR logs, and `27` ntuple failures.

---

## 1. Clean 8-MR Stack & Verification Summary

Original MR `!523` (`104` files, `+19,862 / -2,892`, plus a `2.27 MB` binary `.json.gz`) has been split into **8 zero-conflict MRs** on top of verbatim `!529` (`4af9b1df..da076044`) with **0 binary files**:

- **Merge & CI status**: `13/13` `git merge-tree --write-tree` checks (`12` pairwise + `1` full-stack) have **0 conflicts**; `validation/fullstack-v3` (`c1dbcfc9`, tree `8257c665bd11`) passes **`27/27` CTests** with no `/eos` dependency (`NtupleFrameRoundtripPOCA_test` synthesizes a 2-track MC RDO from in-repo `100012` HITS via `--hits-pair 0,12`; optional `-DFASER_ENABLE_EOS_TESTS=OFF`).
- **Large-scale validation**: `303/303` Phase F-v3 HTCondor shards (`248` core + `48` MR D + `7` `B1_ift` control) are `100%` git-SHA verified with `strict_gates.passed = true` (`0` violations).
- **Persistence & covariance**: `Trk::Track` stays in GeoModel coordinates (Option II, `!isRotated` bypass); `NtupleDumperAlg.cxx` drops `-79` net lines vs `master` (`-189` vs `!529`, `0` rotation branches) via non-virtual inline helpers on unchanged `IFaserActsExtrapolationTool` v1.0. Because standard `PHYS` ntuples carry `0` covariance branches (`cov_status="not_in_ntuple"`), the `25/25` Phase F-v3 roundtrips validate kinematics/extrapolation (`<= 1.39e-12 mm`)/POCA (`<= 1.78e-13 mm`), while 5×5 covariance and tilted-wafer / `UseOriginSurfaceBasis` fidelity are verified live at StoreGate/POOL level (`TrkTrackCovarianceStoreGate_test`: `9.02e-16` `reco_off`, `1.78e-15` `reco_on`).

| Order | MR | Branch (`HEAD`) | Diffstat (`0` bin) | CTests | Scope & Key Caveat |
| :-: | --- | --- | --: | :-: | --- |
| **1** | **B0** | `review/prereq-cli-safety` (`432aae34`) | `25f, +1,624 / -223` | `9/9` | Real-data/4-st `merge` CLI (`+81/-25` q-ID `p=4.48e-8`; `-0.563 pp` eff cost disclosed below), `args.cond`, R1 low-hit `nDoF`/purity/branch-sync (`5,169 -> 0` mismatches), R3 Layer-1 writer guards, 4-bucket CKF2 closure |
| **2** | **A** | `review/geometry-rotation-core` (`e6134c62`) | `65f, +6,240 / -962` vs `!529` *(prod `49f, +2,326/-921`)* | `15/15` *(`17/17` on `BASE_A`)* | Option II persistence, R4 hardened Option 2B-Slim material (`FASERNU-04/05 12/12`, `FASER-01 9/9`, `0` wafer collisions), Option 4C ABI, R5 OFF `perp(mom)` / ON `|p x bHat|`, equatorial `covPhi` |
| **3** | **B3** | `review/tracking-bugfix-writers` (`d38b6be4`) | `21f, +3,433 / -1,807` | `21/21` | Full writer safety/units/sync, `TruthPDGHelpers`, alignment 180-deg flip fixes (unrotated-only), rotated `pT`/`eta` in 3 writers |
| **4** | **B2** | `review/tracking-bugfix-seeding` (`9665b214`) | `10f, +1,493 / -445` | `22/22` | `CircleFit`/`CKF2` MT safety, collinear `20 TeV` fallback, $O(N)$ extraction, post-validation fallback, `MinNumberMeasurements <= 12` |
| **5** | **B1** | `review/tracking-bugfix-fitter` (`1dfa6d01`) | `14f, +2,252 / -189` | `23/23` | 4-st IFT/innovation outlier fixes, direct-`Trk` wafer-surface refit fix, rotation-gated `FullMatrixSeedInflation` / `RefitTransportMode=2` / `covLoc0/1` |
| **6** | **C1** | `review/material-map-mapping` (`54bf3562`) | `21f, +2,332 / -350` | `20/20` | ACTS `v32.0.2` row-major JSON normalization, rotated mapping/writers, hardened validator (`6/6` negative probes PASS) |
| **7** | **C2** | `review/material-map-geometry` (`3d562309`) | `8f, +422 / -78` | `17/17` | `0` passive overlaps, 4-approach St0 envelope (`-1883.11/-1851.61/-1820.11 mm`); z-subdivision needs Geantino check |
| **8** | **D** | `review/optional-features` (`5afc6279`) | `11f, +771 / -10` | `24/24` | All 3 switches default OFF (`B8_def == B7` `0.0` on `12/12` shards); opt-in close-pair tuning + isolated smoothing |

---

## 2. Key Physics Results (Phase F-v3)

- **Narrowed OFF closure (`B4` vs `B0_prereq`)**: On all 3-station MC (`8,018` mu3 fwd, `8,132` bwd, `11,941` DP fwd, `11,148` bwd) and 2-track overlay (`110,875`), start kinematics (`x0/y0/z0/p0/charge`), matched keys, POCA validity, and 2-track overlay are exact `0.0` (`+0/-0`, `max|dp/p| = 0.0`, `poca_drifted = 0`), while extrapolated plane positions (`<= 9.95e-14 mm`) and POCA `x/y/chi2` (`dx/dy <= 4.26e-14 mm`, `dchi2 <= 1.82e-12`) agree at machine-epsilon precision (whereas `B0_prereq vs B0` non-merge, `B8_def vs B7`, `B8_smooth vs B8_def`, and `B8 vs B8_tancov` have `extrap = 0.0` and `poca_dchi2 = 0.0`). Two intentional OFF deltas: (1) `FASERNU-05` real data (`020012`+`022404`) restores `3/12 -> 12/12` silicon coverage (`98 -> 113` fwd tracks, `97 -> 113` events); (2) `FASERNU-04` 4-st `st0 > 0` tracks reject 4 mislocated all-zero passive map entries (`vol=4,7,8,10`, `dz = -21..-1604 mm`), shifting RK4 step boundaries by `median |dp/p| = 8.57e-8..2.74e-7` (`4-st merge` `sigG 0.0661 -> 0.0662`, `qmis 1.03% -> 1.06%`, `3,309` common `+0/-0`; `st0==0` fwd `161/161` stays `0.0`).
- **Core rotation (`MR A` ON `B5`)**:
  - **`B5 vs B4` (ON vs OFF, same IFT merge)**: 3-st muons `sigG 0.0932 -> 0.0674`, `qmis 2.99% -> 0.99%` (`168/15`, `p=6.56e-34`); 4-st `fwd` eff `+4.47 pp` (`90.18% -> 94.65%`), `qmis 1.32% -> 0.37%` (`29/3`, `p=2.56e-6`); 4-st `merge` eff `95.88% -> 95.99%` (`p=0.755`, no eff gain), `sigG 0.0662 -> 0.0434`, `qmis 1.06% -> 0.30%` (`24/3`, `p=4.92e-5`); dark photons `sigG 0.4188 -> 0.1762`, `qmis 10.66% -> 3.06%`, POCA `5,717 -> 6,067`; overlay `91.613% -> 92.528%` (`+1,014`).
  - **`B5 vs B1_ift` (`!529+B0`, same IFT merge)**: 4-st `merge` eff `94.12% -> 95.99%` (`+62/-9`, `p=7.34e-11`), `sigG 0.0624 -> 0.0434`, `qmis 0.77% -> 0.30%` (`19/2`, `p=2.21e-4`). (Raw `B5 vs B1` `161/6` additionally reflects `MR B0`'s IFT container fix.)
- **Tracking bugfix stack (`MR B` ON `B7 vs B5`, OFF `B6 vs B0_prereq`)**:
  - `B7 vs B5`: overlay `+1,129/-761` (`+368`, `p=2.49e-17`, `<2 mm` `86.92% -> 88.87%`), 4-st `merge` eff `95.99% -> 96.69%` (`p=3.59e-5`), P3 POCA `6,067 -> 6,129`, `0` refit failures, `-13,518` WARN, `-1,374` ERR; 4-st `fwd >=1 TeV` `qmis` `4/0` (`p=0.125`, suggestive).
  - `B6 vs B0_prereq`: large OFF regressions removed (`P4 +51/-9`, `P3 fwd +38/-55 p=0.097`, `P3 POCA +20/-25 p=0.551`).
- **`MR D` single-factor decomposition (`12` shards)**: `B8_def == B7` (`0.0`); `B8_smooth == B8_def` (`0.0`); `B8_tan` drives overlay `+242/-149` (`p=2.96e-6`, `<2 mm` `88.87% -> 89.98%`) with DP `qmis 3.52% -> 3.72%` (`0/6`, `p=0.0312`); `B8_tancov == B8` gives overlay `+327/-194` (`p=6.11e-9`) and DP `qmis 3.66%` (`2/7`, `p=0.180`).

---

## 3. Recommended Review Order & 4 Decisions Needed

Start review with **`MR B0` -> `MR A`** (both ready now, `0` conflicts), then `MR B3 -> B2 -> B1`, `MR C1` / `C2`, and `MR D`. Four concrete decisions for the meeting:

1. **`UseOriginSurfaceBasis` default & `MR A` target branch**: Keep `UseOriginSurfaceBasis = False` by default (preserving `0.0` `master` POCA parity on legacy `Trk::Track` inputs) or switch to `True` for origin-surface basis projection; and confirm landing `MR A` (`C7..C10`) onto Draft `!529` vs directly onto `master`.
2. **`MR C2` Geantino check & CVMFS map schedule**: Agree on running a dedicated Geantino / integrated-$X_0$ check for `FaserActsLayerBuilder.cxx:59-104`'s z-subdivision before merging `MR C2`, and set the CVMFS DBRelease timeline for regenerated `MR C1` maps.
3. **`MR D` opt-in policy**: Keep all 3 switches default OFF upstream (given `B8_tan` overlay `+242/-149` vs DP `qmis` `0/6` `p=0.0312`), or keep `MR D` on a separate development branch.
4. **`MergeTracksAlg` follow-up**: Confirm opening a small follow-up fix for `MergeTracksAlg` ranking `{st0, st1, st2}` tracks above valid `{st1, st2, st3}` tracks (causing `7/35` lost fiducial keys and `15/220` `bwd_only` drops in 4-station `merge`, while `28/35` are soft `53.5 GeV` muons across the `1.9 m` IFT–St1 gap).
