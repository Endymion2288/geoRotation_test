# FASER Offline Software Meeting Brief — Reconciling ACTS Geometry Rotation (`!523` / `!529` / `!533`)

**Audience**: Pawan, Saimeng, Andrea (FASER Offline Software)
**Date**: 2026-12-30
**Baseline**: `official/master` `43dc6000` | Draft `!529` (`!533` included) `da076044`

---

## 1. Architecture Alignment

Original MR `!523` (`104` files, `+19,862 / -2,892`, plus a `2.27 MB` binary `.json.gz` material map) mixed core coordinate rotation with unrelated tracking bugfixes, material-mapping tooling, and optional tuning. It has been decomposed into **8 focused, zero-conflict MRs** built directly on Pawan's and Saimeng's upstream design:

- **Verbatim `!529` / `!533` foundation**: All 6 commits (`4af9b1df..da076044`) — `FaserActsGeometryContext::transformation()`, `beamAxis()`, `--rotateACTS`, and `FaserActsGeometryBoundary{_test,Rotated_test}` — are preserved unmodified as the prefix of `MR A`.
- **GeoModel `Trk::Track` persistence untouched (Option II)**: ACTS rotation stays strictly internal to ACTS. `CreateTrkTrackTool` and `KalmanFitterTool` convert via `localPreserving{ActsToGeoModel,GeoModelToActs}Covariance` with an exact `!isRotated` bypass, guaranteeing **exact `0.0` bit-identical OFF-mode backward compatibility** on all `FASERNU-04` samples and **100% read/write compatibility with existing `master` xAODs**.
- **Minimal `NtupleDumper` & ABI-safe facade (Option 4C)**: `IFaserActsExtrapolationTool::propagateToGeoModelPlane/Z` are non-virtual inline helpers on unchanged v1.0 (zero vtable shift); `IFaserActsTrackingGeometrySvc` is bumped to v1.1 at the tail slot. `NtupleDumperAlg.cxx` shrinks by `-79` net lines vs `master` (`-189` vs `!529`) with `0` rotation branches.
- **Zero binary maps in Git (Option 2B-Slim)**: `TransformingJsonMaterialDecorator` rotates CVMFS `material-maps-alma9.json` in memory with a `|z_map - z_srf| <= 5.0 mm` exact-GID guard, unique centered `approach==1` z-fallback, and mandatory `ATH_MSG_FATAL` per-station coverage audit (`material_v2.csv`: `FASERNU-04 12/12`, `FASERNU-05 12/12`, `FASER-01 9/9`, `OFF == ON`; `FASER-TB01` clean `StatusCode::FAILURE`).

---

## 2. Zero-Conflict 8-MR Merge Plan

Verified via `git merge-tree --write-tree` (`11/11` pairwise + `1/1` full-stack 3-way merge -> `b97ed863f6a5`, **0 conflicts**, **0 binary files** across all 14 exported patches):

```text
master (43dc6000)
 ├── MR B0 (5420395e) ──┐
 └── !529 -> MR A (a44e6faa) ──┴──> BASE_A (0f6000ac)
                                     ├── MR B3 (5e9777c8) -> MR B2 (6127061e) -> MR B1 (d7e13cca) -> MR D (74a3e030)
                                     ├── MR C1 (cf4cf105)  [orthogonal]
                                     └── MR C2 (f7b2d67e)  [orthogonal]
```

| MR | Branch | Base -> Tip | Diffstat (`+ / -`, 0 bin) | CTests | Scope |
| --- | --- | :-: | --: | :-: | --- |
| **B0** | `review/prereq-cli-safety` | `43dc6000..5420395e` | `11f, +348 / -75` | `7/7` | Real-data `DoOverflowFilter`, 4-st `merge` CLI (`+81/-25` q-ID, `p=4.48e-8`), `faser_reco` `args.cond`, CKF2 refit counters, null/lifetime guards |
| **A** | `review/geometry-rotation-core` | `da076044..a44e6faa` | `51f, +3,276 / -827` *(prod `42f, +1,797/-787`)* | `12/12` *(`13/13` on `BASE_A`)* | Option II persistence, Option 2B-Slim material, Option 4C ABI, equatorial `covPhi`, POCA `isPositiveDefinite2x2` (diagonal weight preserved) |
| **B3** | `review/tracking-bugfix-writers` | `0f6000ac..5e9777c8` | `21f, +3,441 / -1,792` | `17/17` | Diagnostic writer safety/units/sync, `TruthPDGHelpers` (`TruthUtils` + `Acts::findMass`), alignment 180-deg flip/sentinel fixes (unrotated-only) & rotated `pT`/`eta` in states/summary/seed writers |
| **B2** | `review/tracking-bugfix-seeding` | `5e9777c8..6127061e` | `10f, +1,493 / -445` | `18/18` | `CircleFit`/`CKF2` MT safety, collinear `20 TeV` fallback, $O(N)$ extraction, post-validation station fallback, `MinNumberMeasurements` `<= 12` |
| **B1** | `review/tracking-bugfix-fitter` | `6127061e..d7e13cca` | `14f, +1,893 / -189` | `19/19` | 4-st IFT `station==0` & pre-update innovation $\chi^2$; rotation-gated `FullMatrixSeedInflation`, `RefitTransportMode=2`, `covLoc0/1=(0.0361, 81.0)` |
| **C1** | `review/material-map-mapping` | `0f6000ac..cf4cf105` | `21f, +1,796 / -350` | `16/16` | ACTS `v32.0.2` row-major JSON normalization, rotated mapping/writers, wired configs, validator CLI |
| **C2** | `review/material-map-geometry` | `0f6000ac..f7b2d67e` | `8f, +425 / -78` | `13/13` | `0` passive overlaps, 4-approach-surface IFT envelope preserving St0 `approach==1` (`-1883.11/-1851.61/-1820.11 mm`), `shared_ptr` ownership |
| **D** | `review/optional-features` | `d7e13cca..74a3e030` | `11f, +771 / -10` | `20/20` | Opt-in `UseLocalTangent`, `SeedBFieldTesla`, anisotropic `covPhi`, `IsolateCandidateSmoothing` (`Eigen::LDLT` rollback); all OFF by default |

---

## 3. Verified Phase F-v2 Validation Summary (`440/440` Shards `status='ok'`, `strict_gates PASS`)

- **Zero-drift OFF baseline (`B4` vs `B0_prereq`)**: Exact `0.0` bit-identical across ALL `FASERNU-04` samples (`3-st`/`4-st` fwd & bwd, `4-st merge`, `P3` dark photons & POCA, `P4` `110,875` overlay, `P5` hadronic, Run `015849` `fwd+merge`). Only intentional OFF delta: on 2025–2026 `FASERNU-05` real data (`020012`+`022404`), restoring the 9 missing silicon material surfaces (`3/12 -> 12/12`) increases reconstructed events from `97 -> 113` (`+16` net: `17` gained, `1` lost).
- **Cross-frame roundtrip (`25/25` checks PASS across `B4..B8`)**: `max|dx0|=max|dp0|=0.0`, `max|dExtrap| <= 1.39e-12 mm` (`<= 4.55e-13 mm` on ON arms), `713–768` valid common POCA vertices per `110038_f00` shard, `max|dvtx_x| <= 1.78e-13 mm`, `max|dvtx_y| <= 4.26e-14 mm`, `max|dvtx_z| = 0.0 mm`.

### Part 2 Headline Comparison (`248/248` Shards)

| Comparison / Arm | 3-st Muons fwd (`10k`) $\sigma$ / left`<0.5` / qmis (`>=1T`) | 4-st Muons fwd (`4k`) fid eff / $\sigma$ / qmis (`>=1T`) | Dark Photons fwd (`8k`) $\sigma$ / left`<0.5` / qmis / POCA | P4 Overlay (`110,875`) global / `<2 mm` | Notes & Paired McNemar Tests |
| --- | --- | --- | --- | --- | --- |
| **`B0_prereq`** (`MR B0` OFF) | `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `0.4188` / `39.47%` / `10.66%` / `5,717` | `91.613%` / `85.67%` | Fixes `27->0` reco & `3->0` ntuple CLI crashes; 4-st merge `+81/-25` q-ID (`p=4.48e-8`) |
| **`B1`** (Draft `!529` ON) | `0.1908` / `10.07%` / `4.33%` (`13.02%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) | `0.4426` / `32.96%` / `13.19%` / `86` | `0.000%` / `0.00%` | `307,936` ERRORs, `27` ntuple failures |
| **`B4`** (`BASE_A` OFF) | `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `0.4188` / `39.47%` / `10.66%` / `5,717` | `91.613%` / `85.67%` | Exact `0.0` drift vs `B0_prereq` on all `FASERNU-04` |
| **`B5`** (`BASE_A` ON) | `0.0674` / `1.93%` / `0.99%` (`1.99%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) | `0.1762` / `11.88%` / `3.06%` / `6,067` | `92.528%` / `86.92%` | **`B5 vs B1`**: 3-st q-ID `281/9` (`p=3.66e-71`), P3 `1,245/132` (`p=2.01e-227`), POCA `86->6,067`, P4 `0->102,590` |
| **`B6`** (`MR A+B` OFF) | `0.0934` / `5.21%` / `3.01%` (`7.49%`) | `90.22%` / `0.0659` / `1.29%` (`2.20%`) | `0.4183` / `39.34%` / `10.58%` / `5,712` | `91.651%` / `85.68%` | Zero OFF P4/POCA regression (`+42` P4 vs `B0`, `p=3.09e-8`) |
| **`B7`** (`MR A+B` ON) | `0.0669` / `1.35%` / `0.92%` (`1.69%`) | `95.39%` / `0.0438` / `0.31%` (`0.35%`) | `0.1723` / `11.29%` / `2.92%` / `6,129` | `92.860%` / `88.87%` | **`B7 vs B5`**: P4 `+368` (`p=2.49e-17`), 4-st eff `+0.74 pp`, POCA `+62`, `0` refit fail, `-13,533` WARN, `-1,374` ERR; 4-st `>=1T` qmis `4/0` (`p=0.125`, suggestive). **`B7 vs B6`** is **rotation + equatorial `covPhi` + ON-gated B1 refit/prior** (not pure rotation) |
| **`B8`** (`MR D` ON) | `0.0674` / `1.30%` / `0.93%` (`1.60%`) | `95.64%` / `0.0440` / `0.40%` (`0.58%`) | `0.1739` / `11.51%` / `3.00%` / `6,137` | `92.979%` / `89.86%` | **`B8 vs B7`**: P4 `+133` (`p=6.11e-9`), neutral on 4-st `>=1T` qmis (`0/1`, `p=1.0`), confirming optional status |

### Part 1 Single-Factor B1 Attribution (`192/192` Shards, `16` Arms x `12` Shards)
- **OFF mode**: `F2` (`FullMatrixSeedInflation`) alone caused the v1 OFF regressions (`P4 -2,528`, `p=0.0`; `P3 POCA -250`; `3-st dtx 0.609 -> 0.761 mrad`), and `F3` (`covLoc0/1` swap) worsened OFF 3-st `>=1T qmis` (`6.38% -> 8.99%`).
- **ON mode**: `F2` causes **0** P4/POCA loss (`+3`, `p=0.508`) and delivers the 4-st efficiency/resolution gain (`93.53% -> 94.82%`, `+12/0`), while `F3` delivers the P4 close-pair gain (`+322`, `p=8.83e-14`, `<2 mm` `86.92% -> 88.83%`) and `-316` ERRORs. `F6` (`UsePreUpdateInnovationChi2`) is bit-neutral on nominal tracks (`0/0`, `p=1.0`). This directly motivates gating `F2`, `F3`, and `F4` ON-only in `MR B1`.

---

## 4. Decision Points for Pawan, Saimeng, and Andrea

1. **Merge `MR B0` first as prerequisite**: Confirm landing `MR B0` (`5420395e`, `11` files) directly on `master` first to fix native real-data `faser_ntuple_maker.py` / 4-station `merge` CLI and establish the clean zero-drift baseline for `MR A`.
2. **Sign-off on `MR A` design & target branch**: Confirm Option II (`localPreserving*` + `!isRotated` bypass), Option 2B-Slim (`<= 5 mm` z-guard + `ATH_MSG_FATAL` audit, accepting the `FASERNU-05` `3/12 -> 12/12` `97 -> 113` real-data fix), and Option 4C ABI; choose whether `C7..C10` land on Draft `!529` or directly on `master` after `!529`.
3. **`MR B1` ON-only defaults vs explicit CLI flag**: Confirm auto-enabling `FullMatrixSeedInflation`, `RefitTransportMode=2`, and `covLoc0/1 = (0.0361, 81.0)` when `ActsGeometryRotation=True` (eliminating all OFF regressions while delivering the full `B7` gains), or prefer an explicit separate opt-in flag.
4. **`MR C1` / `MR C2` & CVMFS material-map schedule**: Confirm merging `C1` (v32 JSON normalization + mapping configs) and `C2` (`0`-overlap 4-approach geometry) in parallel on `BASE_A`, and agree on the CVMFS DBRelease timeline for publishing regenerated `FASERNU-04`/`FASERNU-05` maps.
5. **`MR D` disposition**: Confirm whether to merge `MR D` upstream as OFF-by-default opt-in properties (useful for close-pair studies, `+133` P4) or keep it on a private development branch.
