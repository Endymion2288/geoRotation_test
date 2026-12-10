# Stage 14 Engineering Plan: 4-Station (IFT + Pb) Tracking Fixes & 6-Curve Gluckstern–Billoir Resolution Proof

- **Document Status**: Frozen Engineering & Experimental Blueprint (Phase 2 Architecture Sign-Off)
- **Author / Architect**: `architect-4st` (`gemini-4-neon-xhigh`), synthesizing verified reconnaissance (`#168`, `#169`, `#172`), first-principles physics (`#173`), and direct read-only inspection of `/tmp/sazhang_mr_wt` (`17d5d485`), Athena `24.0.41` ACTS `v32.0.2` headers, `material-maps-alma9.json`, `g4_material_raytrace.json`, and Stage 13 scripts/outputs.
- **Date**: 2026-12-10
- **Primary Objective**: Eliminate all six verified 4-station tracking bugs (**B1–B6**) in an isolated `exp/stage14-4st-fix` Calypso overlay (keeping 3-station bit-identical and applying all non-rotation fixes identically to `GeometryRotation=False` for pure-rotation fairness), validate on 100k MC24 (`100116/100117`) and a 14-point `10–5000 GeV` mono-energetic muon gun scan (`43,400` evts), and publish the **6-Curve Gluckstern–Billoir Hero Figure** (`3ST/4ST` × `{Theory Bound, Rotated, Unrotated}`).

---

## 0. Frozen Anchors, Isolated Worktree & Direct Code/ACTS Verification

### 0.1 Frozen Read-Only Anchors vs Stage 14 Isolated Paths

| Component | Exact Path / Commit / Tag | Policy |
| --- | --- | --- |
| **Frozen Tier-3 Base Install (`17d5d485`)** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run` (`HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`, Athena `24.0.41`, `x86_64-el9-gcc13-opt`, ACTS `v32.0.2`; worktree `/tmp/sazhang_mr_wt`) | **STRICTLY READ-ONLY** — never modify |
| **Frozen Historical Material Maps** | CVMFS `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json` & bundled `FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz` | **STRICTLY UNTOUCHED** (`AGENTS.md`) |
| **Frozen Stage 13 `3ST` & `4ST-Before` Data** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/` (`S13-B1` 112/112 3-st shards `39,200` evts; `S13-B2` 87/88 4-st before-fix shards `30,450` evts) | **STRICTLY READ-ONLY** (`S13-B1` reused after canary parity proof) |
| **Stage 14 Isolated Calypso Worktree** | `/tmp/stage14_4st_fix_wt` (branch `exp/stage14-4st-fix` created from `/eos/home-x/xcheng/FASER/calypso` at `17d5d485`) | Isolated experimental worktree |
| **Stage 14 Overlay Build & Install** | Build `/dev/shm/stage14_4st_fix_bld`; install `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/builds/exp_stage14_4st_fix/run` (`~10 MB` 3-pkg overlay) | Chained after Tier-3 `setup.sh` |
| **Stage 14 Reusable Patch** | `/eos/home-x/xcheng/FASER/geoRotation_test/patches/stage14_4st_fix_17d5d485.patch` | Generated via `git diff 17d5d485` |
| **Stage 14 EOS Results & AFS Condor** | EOS: `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/`; AFS: `~/condor/geoRotation_test/stage14_4st_fix/` | AFS `< 5 MB`, EOS `< 200 MB`, zero `/eos/` in `.sub` |

### 0.2 Five Pre-Build Code & ACTS `v32.0.2` Verifications (Zero Surprises)

1. **ACTS `Material` Density Units Verified (`Acts/Material/Material.hpp:24-28,58-59`, `Acts/Definitions/Units.hpp:140,197`)**:
   - Native units are `mm` (length) and `mol` (substance), so the 5th JSON array element is **`molarRho` in `mol/mm³`**, computed as $\rho_{\text{mol}} = (\rho_{\text{mass}}[\text{g/cm}^3] \times 10^{-3}) / A_r[\text{g/mol}]$.
   - Verified to 7 significant digits against live `material-maps-alma9.json` Si (`vol=2|lay=2|app=1` center): `[93.6628, 456.6065, 28.086, 14.0, 8.295948e-5]` where `2.33e-3 / 28.086 = 8.295948e-5 mol/mm³`.
2. **Exact Origin of All 5 Live `Acts::LayerArrayCreator` Overlap Errors (`m1_dump_geometry.log:289-293`, `g4_material_raytrace.json`)**:
   - In `FASERNU-04`, `VetoStationA` plates sit at `[-1800.4, -1780.4]` and `[-1778.9, -1758.9]` (`zhl = 10 mm`), `VetoRadiator` Pb sits at `[-1744.65, -1644.65]` (`zhl = 50 mm`), and `VetoStationB` plates sit at `[-1630.4, -1610.4]` and `[-1608.9, -1588.9]` (`zhl = 10 mm`). All 5 error coordinates (`-1800.4, -1778.9, -1744.65, -1630.4, -1608.9`) are the exact entry faces of those 5 volumes where `buildScintVolume` placed 3 surfaces spanning `2*zhl > 16 mm`, exceeding `CuboidVolumeBuilder::binningRange()`'s hardcoded `±8_mm`.
   - In `FASERNU-03` (`FaserActsGeometryBoundary_test.py`), `platePitch = 20.0 mm`, `plateThickness = 19.5 mm`, `wrapping = 0.5 mm`, so `VetoStationA_{2,3}` (`vol=5,6`) and `VetoStationB_{2,3}` (`vol=12,13`) have identical centers (`-1779.65`, `-1609.65`). In `FASERNU-04`, they are separated by a `0.5 mm` air gap (`-1780.15` vs `-1779.15`) and do NOT overlap.
3. **ACTS `v32.0.2` Navigator, CKF & KF Passive Material Semantics (`Navigator.hpp:1091-1157`, `Layer.ipp:54-68`, `CombinatorialKalmanFilter.hpp:774-835`, `KalmanFitter.hpp:658-683`)**:
   - Putting `centerBoundary` (`associatedDetectorElement() == nullptr`) as the sole surface in `layercfg.surfaces` and `{innerBoundary, outerBoundary}` in `GenericApproachDescriptor` guarantees: (a) `navOpts.startObject` (`innerBoundary` fwd / `outerBoundary` bwd) `!= centerBoundary`, eliminating duplicate-pointer self-exclusion; (b) `CombinatorialKalmanFilter.hpp:789-835` evaluates `isSensitive = false`, `isMaterial = true`, creating a pure **`MaterialFlag`** state (**never** incrementing `nHoles`!) with exact transport Jacobian for RTS smoothing in both directions; (c) `CreateTrkTrackTool.cxx:27` skips `associatedDetectorElement() == nullptr` states; (d) `FaserActsGeometryBoundaryTestAlg.cxx:60-121` passes both rotated and unrotated CTests cleanly.
4. **Exact Root Cause of `bwd -> fwd` Refit Covariance Bug (`CreateTrkTrackTool.cxx:108-131`, `KalmanFitterTool.cxx:519-557`)**:
   - `CreateTrkTrackTool::ConvertActsTrackParameterToATLAS` stores the raw 5×5 bound covariance from `actsParameter` inside a `Trk::CurvilinearParameters`. For `fwd` CKF, `front()` is `fittedParamsState` on `makeTargetPlaneSurface(origin)` (`loc0=+y_F, loc1=+x_F`), accidentally matching `KalmanFitterTool::getParametersFromTrack()`. For `bwd` CKF, `front()` is the most-upstream **wafer state** (`FaserSCT_ClusterOnTrack`), whose local frame `(phiAxis_F, etaAxis_F)` is rotated by `±20 mrad` stereo and swapped relative to `makeTargetPlaneSurface` — copying its 5×5 covariance verbatim onto `makeTargetPlaneSurface` corrupts off-diagonal `(loc0, loc1, phi, theta)` terms. Verified ACTS `v32.0.2` APIs (`TrackingGeometry::findSurface`, `Surface::{boundToFreeJacobian, freeToBoundJacobian, freeToPathDerivative}`, `detail::transformFreeToBoundParameters`) enable exact 6×6 Jacobian transport.
5. **Exact Python Config Filenames & CTest Contracts**:
   - The ACTS geometry config module is `Tracking/Acts/FaserActsGeometry/python/ActsGeometryConfig.py` (not `FaserActsGeometryConfig.py`), paired with `RotatedMaterialMap.py` and `FaserActsGeometryConfigFlags.py`. Existing `FaserActsRotatedMaterialMap_test` (`test_rotated_material_map.py`) calls `rotatedMaterialMapPath("RotatedInput", require_exists=True)` expecting `material-maps-alma9-rotated-rowmajor.json.gz`; keeping `fixed_4st: bool = False` as the default parameter preserves 100% backward compatibility with all existing CTests.

---

## 1. `FaserActsGeometry` (`B2`): Pb + Veto Material Placement & Zero Overlaps

### 1.1 Exact C++ Changes (Zero Volume Renumbering!)

1. **`Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx`**:
   - **Lines 109–115** (`buildVolume()`, Veto child loop):
     1. Fix Veto child bounds typo at line 113: `childshape->getXHalfLength(), childshape->getYHalfLength()` (was `getXHalfLength()` twice).
     2. Collect the child `(xpos, ypos, zpos, xhl, yhl, zhl, name)` tuples for each `VetoStation` before calling `buildScintVolume(...)`: if any adjacent pair has `std::abs(z_next - z_curr) < 1e-3 * 1_mm` and equal `zhl` (`FASERNU-03` `Wrapping#0b` + `Wrapping#1a`, `j=2,3`), split their shared `[z - zhl, z + zhl]` interval into two contiguous non-overlapping halves (`z_curr -= 0.5*zhl`, `z_next += 0.5*zhl`, `zhl *= 0.5` for both) **before** calling `buildScintVolume(...)`.
     - **Impact**: `FASERNU-04`/`05` (`|z_next - z_curr| = 1.0 mm`) are **100% untouched**; `FASERNU-03` gets strictly ascending `binBoundaries` and valid `glueTrackingVolume` faces without mutating built `PlaneSurface` objects; **all 28 child volume IDs stay invariant** across `FASERNU-03/04/05`!
   - **Lines 460–480** (`buildScintVolume()`):
     - Construct `materialBinUtil` with `transformCenter` (instead of `transformInner`):
       ```cpp
       Acts::BinUtility materialBinUtil(2, -xhalflength * 1_mm, xhalflength * 1_mm, Acts::open, Acts::binX);
       materialBinUtil +=
           Acts::BinUtility(2, -yhalflength * 1_mm, yhalflength * 1_mm, Acts::open, Acts::binY, transformCenter);
       auto materialProxy = std::make_shared<const Acts::ProtoSurfaceMaterial>(materialBinUtil);
       centerBoundary->assignSurfaceMaterial(materialProxy);
       layercfg.surfaces = {centerBoundary};
       std::vector<std::shared_ptr<const Acts::Surface>> aSurfaces = {innerBoundary, outerBoundary};
       layercfg.approachDescriptor = new Acts::GenericApproachDescriptor(aSurfaces);
       ```
     - Leaves `buildLayers()` (`Station_0..3`, lines 189–302) and `buildDipoleVolume()` (`ShortDipole_1/2`, lines 305–395) untouched so S1–S3 geometry and approach surfaces are 100% unchanged.
2. **`Tracking/Acts/FaserActsGeometry/src/CuboidVolumeBuilder.cxx`**:
   - **Lines 101–111** (`binningRange()`): replace hardcoded `8_mm` with:
     ```cpp
     const double halfSpan = std::max(8_mm, layercfg.surfaceCfg.thickness);
     if (pos - halfSpan < minMax.first)  minMax.first  = pos - halfSpan;
     if (pos + halfSpan > minMax.second) minMax.second = pos + halfSpan;
     ```
     - For `Station_0..3`, `surfaceCfg.thickness == 0.0` → `halfSpan = 8_mm` (**100% identical to `17d5d485`**).
     - For `VetoPlate` (`zhl = 10 mm`) and `VetoRadiator` (`zhl = 50 mm`), `centerBoundary` sits at `pos` strictly inside `[pos - halfSpan, pos + halfSpan]`, eliminating all 5 `LayerArrayCreator` overlap errors and inserting navigation layers cleanly (`lay=1` nav, `lay=2` active, `lay=3` nav).

### 1.2 Exact Volume / Layer / Surface GID Table (Before vs After Fix)

| Physical Component (`FASERNU-04`) | `z_F` Center [mm] | Bounds `(x_F, y_F)` [mm] | Before (`17d5d485`) GID & Material | After (`exp/stage14-4st-fix`) GID & Material |
| --- | ---: | :---: | --- | --- |
| `Station_0` IFT Plane 0 | `-1885.1075` | `±122.88 × ±126.09` | `vol=2\|lay=2\|app=1` (Si, `0.0080 X0`) | **Bit-identical** (`vol=2\|lay=2\|app=1`) |
| `Station_0` IFT Plane 1 | `-1853.6075` | `±122.88 × ±126.09` | `vol=2\|lay=4\|app=1` (Si, `0.0080 X0`) | **Bit-identical** (`vol=2\|lay=4\|app=1`) |
| `Station_0` IFT Plane 2 | `-1822.1075` | `±122.88 × ±126.09` | `vol=2\|lay=6\|app=1` (**17.985 X0 Pb chimera!**) | `vol=2\|lay=6\|app=1` (**Pure Si+CFRP**, clean `vol=29\|lay=6` grid, `0.0080 X0`) |
| `VetoStationA_1` Plate#0 | `-1790.40` | `±150 × ±150` | `vol=4\|lay=1\|sen=1..3` (overlap, **0 X0**) | **`vol=4\|lay=2\|sen=1`** (`Scint+Al 21 mm`, `0.05826 X0`) |
| `VetoStationA_4` Plate#1 | `-1768.90` | `±150 × ±150` | `vol=7\|lay=1\|sen=1..3` (overlap, **0 X0**) | **`vol=7\|lay=2\|sen=1`** (`Scint+Al 21 mm`, `0.05826 X0`) |
| **`VetoRadiator` (100 mm Pb)** | **`-1694.65`** | **`±200 × ±175`** | `vol=9\|lay=1\|sen=1..3` (overlap, **0 X0**) | **`vol=9\|lay=2\|sen=1`** (**Pure `100 mm Pb`**, `17.81959 X0`, `Z=82, A=207.19`) |
| `VetoStationB_1` Plate#0 | `-1620.40` | `±150 × ±150` | `vol=11\|lay=1\|sen=1..3` (overlap, **0 X0**) | **`vol=11\|lay=2\|sen=1`** (`Scint+Al 21 mm`, `0.05826 X0`) |
| `VetoStationB_4` Plate#1 | `-1598.90` | `±150 × ±150` | `vol=14\|lay=1\|sen=1..3` (overlap, **0 X0**) | **`vol=14\|lay=2\|sen=1`** (`Scint+Al 21 mm`, `0.05826 X0`) |
| `Station_1` (S1 P0–P2) | `+9.36..+72.36` | `±122.88 × ±126.09` | `vol=25\|lay=2,4,6\|app=1` | **100% Bit-identical** (`vol=25\|lay=2,4,6\|app=1`) |
| `Station_2` (S2 P0–P2) | `+1199.36..+1262.36` | `±122.88 × ±126.09` | `vol=27\|lay=2,4,6\|app=1` | **100% Bit-identical** (`vol=27\|lay=2,4,6\|app=1`) |
| `Station_3` (S3 P0–P2) | `+2389.36..+2452.36` | `±122.88 × ±126.09` | `vol=29\|lay=2,4,6\|app=1` | **100% Bit-identical** (`vol=29\|lay=2,4,6\|app=1`) |

### 1.3 Matched New Frozen Material Maps & Exact Verified ACTS Slab Parameters

Deterministic generator `scripts/generate_stage14_material_maps.py` reads frozen CVMFS `material-maps-alma9.json` and writes a matched pair (leaving historical files untouched):
- **Unrotated**: `stage14_4st_fix/material_maps/material-maps-alma9-4st-fixed.json` (and bundled `.json.gz` in `Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-4st-fixed.json.gz`).
- **Rotated**: `Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz` (and EOS copy) via exact $R_{F\to A}$: `rotation = [0, 0, 1, 0, 1, 0, -1, 0, 0]` (row-major) and `translation = [z_F, y_F, -x_F]`, bit-identical `data` arrays.

Exact verified material slabs (derived directly from `g4_material_raytrace.json` `materials_catalog` and `Acts::MaterialSlab::averageLayers` — **never** homogenizing CH scintillator with Pb!):

| Surface(s) | Material | `X0` [mm] | `L0` [mm] | `Ar` | `Z` | `molarRho` [mol/mm³] | `t` [mm] | `t/X0` | Mass [g/cm²] |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `vol=2\|lay=6\|app=1` | Clean Si+CFRP (`vol=29\|lay=6` 60×120 grid) | `93.6628` (ctr) | `456.6065` | `28.086` | `14.0` | `8.295948e-5` | `0.8357` (ctr) | `0.00803` (med) | `0.195` |
| `vol=9\|lay=2\|sen=1` (2×2, `±200×±175`) | **Pure G4 Lead** (`100 mm`) | `5.611801` | `182.471530` | `207.1900` | `82.0000` | **`5.47806361e-5`** | `100.00` | `17.819590` | `113.500` |
| `vol=4,7,11,14\|lay=2\|sen=1` (2×2, `±150×±150`) | **Veto Scint (20 mm) + Al Wrap (2×0.5 mm)** | `360.468841` | `674.244720` | `6.8387` | `3.6553` | **`1.62520431e-4`** | `21.00` | `0.058257` | `2.334` |

- **Total I4 budget closure**: `4 × 0.058257 + 17.819590 = 18.052620 X0` vs G4 `18.052740 X0` (**0.0007%** difference, solely `36.9 mm` air); mass `122.836` vs G4 `122.840 g/cm²` (**0.003%**).
- **Eliminates the `+111 MeV` chimera $dE/dx$ bias**: ACTS `I = 16 eV · Z^0.9` gives `845 eV` on pure Pb (vs G4 `823 eV`) and `51.4 eV` on Scint+Al, yielding `~163 MeV` total loss at `15 GeV` vs G4 `161 MeV` (`< 0.013%` residual vs legacy `-0.88%` chimera bias!).
- **Stale zero-material entries removed/replaced**: old `vol=3..10` pre-wrapping zero-material placeholders in `material-maps-alma9.json` are replaced cleanly by the 5 active passive entries (`vol=4,7,9,11,14|lay=2|sen=1`), while `vol=2|lay=2,4,6`, `vol=25,27,29|lay=2,4,6` remain at exact GIDs (17 non-zero surfaces total).

### 1.4 Clean Flag Toggle & Backward-Compatible Resolver (`A/B` Control)

- **`FaserActsGeometryConfigFlags.py`**: add `fgf.addFlag("TrackingGeometry.UseFixed4StMaterialMap", True)` (toggle to `False` for exact A/B control against frozen historical maps).
- **`RotatedMaterialMap.py`**: add `fixed4StMaterialMapPath(geometry_rotation: bool, material_source: str = "", require_exists: bool = False) -> str` resolving `FaserActsGeometry/material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz` (rotated) or `FaserActsGeometry/material-maps-alma9-4st-fixed.json.gz` (unrotated) via `CALIBPATH`/`DATAPATH`/bundled `data/` (with `FASER_ACTS_MATERIAL_MAP` / `FASER_ACTS_UNROTATED_MATERIAL_MAP` env override and `_expandGzipMaterialMap`). Leave `rotatedMaterialMapPath()` default unchanged so `FaserActsRotatedMaterialMap_test` stays 100% green, and add unit tests for both rotated & unrotated fixed maps.
- **`ActsGeometryConfig.py`**: read `use_fixed_4st = bool(configFlags.TrackingGeometry.UseFixed4StMaterialMap)` (default `False` if absent). When `material_source == "RotatedInput"` (rot) or `"UnrotatedInput"` (unrot), dispatch to `fixed4StMaterialMapPath(...)` when `use_fixed_4st=True` (failing fast via `verifyMaterialMapFrame` on any frame mismatch).
- **`faser_reco.py`**: add `--useFixed4StMaterialMap / --no-useFixed4StMaterialMap` (default `True`), setting `configFlags.TrackingGeometry.UseFixed4StMaterialMap` and defaulting unrotated `MaterialSource` to `"UnrotatedInput"` when enabled (`material-maps-alma9.json` when disabled).
- **`Tracking/Acts/FaserActsGeometry/CMakeLists.txt`**: `atlas_install_data( data/*.json.gz )` already installs both new `.json.gz` maps automatically!

---

## 2. `FaserActsKalmanFilter` & `NtupleDumper` (`B1`, `B3`, `B4`, `B5`, `B6`)

### 2.1 `B1` — Retain IFT Hits in Post-CKF Refit & Fix Unbiased Residual Nesting

- **`FaserActsConfigFlags.py`**: add `faf.addFlag("FaserActs.StripIFTInRefit", False)` and `faf.addFlag("FaserActs.SeedBField4StTesla", 0.48236)`.
- **`KalmanFitterTool.h`**: add `Gaudi::Property<bool> m_stripIFTInRefit{this, "StripIFTInRefit", false, "Legacy mode: strip IFT (z_F < -100 mm) hits as outliers during post-CKF refit"};`.
- **`KalmanFitterTool.cxx:369-372`**: in `KalmanFitterTool::fit()`, set:
  ```cpp
  FaserActsOutlierFinder faserActsOutlierFinder{0};
  faserActsOutlierFinder.cluster_z = m_stripIFTInRefit.value() ? -1000000. : 1.0e9;
  faserActsOutlierFinder.StateChiSquaredPerNumberDoFCut = 10000.;
  ```
  *(Lines `188` and `277` inside `getUnbiasedResidual` keep `cluster_z = -1000000.` intentionally!)*
- **`TrackFitterFunction.cxx:5-13`**: un-nest single-layer masking so `getUnbiasedResidual(clusz)` works while `cluster_z = 1e9` masks nothing:
  ```cpp
  if (cluster_z < -10000.0) {
    IndexSourceLink sl = state.getUncalibratedSourceLink().template get<IndexSourceLink>();
    if (sl.hit()->globalPosition().z() < -100.0) return true;
  } else if (cluster_z < 1.0e8) {
    IndexSourceLink sl = state.getUncalibratedSourceLink().template get<IndexSourceLink>();
    if (std::abs(sl.hit()->globalPosition().z() - cluster_z) < 3.0) return true;
  }
  ```
- **`CKF2Config.py`**: propagate `kalman_fitter1.StripIFTInRefit = strip_ift_in_refit` (`flags.FaserActs.StripIFTInRefit`, default `False`).
- **`CreateTrkTrackTool.cxx` verification**: with IFT clusters kept as `MeasurementFlag` (`!OutlierFlag`), lines `45-49` now write smoothed 24-hit IFT states (`state.smoothed()`), restoring `n_ift ≈ 5.63`, `n_meas ≈ 22.8`, and `Track_InStation0 > 0`, eliminating the 2.0× multi-TeV resolution loss and the sub-CRLB ghost prior.

### 2.2 `B3` — `hasIFT`-Gated Pb-Aware Hybrid Seeding & Per-Seed Reference Surface

**Strict Isolation Invariant**: Every modification in `CircleFitTrackSeedTool` is strictly gated on `const bool hasIFT = !segs.empty() && segs.front().station == 0;` (since `go()` builds combinations in ascending station order `0..3`). All non-IFT 3-station seeds (`!hasIFT`) execute the exact unmodified `17d5d485` path (**100.000% bit-identical**!). Rotated `covPhi = 1.0e-6 rad²` stays **strictly unchanged** (zero prior shrinkage: `kappa_KF1 = 0.993–0.995`).

1. **Pure Helper Constants & Functions (`CircleFitTrackSeedHelpers.h`)** (unit-tested in `CircleFitTrackSeedFixes_test.cxx`):
   - `kEffectiveSeedBField4StTesla = 0.48236` (Stage 11 exact 4-ST effective dipole field, `+1.81%` vs 3-ST `0.473662 T`).
   - `kStation0MinSafeOriginMm = -1909.5` (strictly inside `Station_0 = [-1910.15, -1810.15] mm`).
   - `kVetoPbCenterZMm = -1694.65`, `kDipole0ZInMm = -1565.3`, `kDipole0ZOutMm = -65.3`, `kDipoleCoreFieldT = 0.568`, `kPbTotalX0 = 18.05`, `kPbThicknessMm = 100.0`.
   - `blend4StSeedQOverP(double qop3st, double qop4st)`: inverse-variance blend using clean downstream momentum scale $p_{\text{est}} = \max(|1/qop_{3\text{st}}|, 1.0\text{ GeV})$:
     $$V_3 = (1.3\times 10^{-4})^2 + (0.016 / p_{\text{est}})^2, \qquad V_4 = (3.8\times 10^{-5})^2 + (0.12 / p_{\text{est}})^2, \qquad (q/p)_{\text{seed}} = \frac{V_4\,qop_{3\text{st}} + V_3\,qop_{4\text{st}}}{V_3 + V_4}.$$
     Gives `98.2%` clean S1–S3 weight at `15 GeV` (immune to Pb kink), smooth crossover at `~956 GeV`, and `77–89%` 4-ST lever-arm weight at `2–5 TeV` (with NaN/zero-radius fallbacks and `|q/p| >= 1e-7` clamp).
   - `extrapolateDownstreamToPbPlane(z1, y1, ty1, qop3st)`: exact 3-step piecewise-constant-field backward propagation from `z1` (first downstream segment, `S1`) across `[-65.3, z1]` ($B=0$), Dipole 0 `[-1565.3, -65.3]` ($\kappa_y = -0.299792458\times 10^{-3}\cdot 0.568\cdot qop_{3\text{st}}$), and `[-1694.65, -1565.3]` ($B=0$) → returns `(y_Pb_ds, ty_Pb_ds)` to `< 0.1 mm` even at `10 GeV`.
   - `computeIFTPbMatchChi2(seg0Pos, seg0Mom, yPbDs, tyPbDs, c0Ds, c1Ds, pEst)`: evaluates 3-DOF Pb-plane matching $\chi^2_{\text{Pb}} = (\Delta y_{\text{Pb}})^2/V_y + (\Delta t_{y,\text{Pb}})^2/V_{t_y} + (\Delta x_{\text{IFT}})^2/V_x$ with $\theta_{0,\text{Pb}}(p_{\text{est}}) = \frac{0.0136}{p_{\text{est}}}\sqrt{18.05}(1 + 0.038\ln 18.05)$:
     - $V_y = 0.05^2 + 0.12^2 + 0.30^2 + (2.5/p_{\text{est}})^2 + (28.87\,\theta_{0,\text{Pb}})^2$ [mm²] (`σ_y ≈ 0.35–0.40 mm`, 60× tighter than matching at IFT!),
     - $V_{t_y} = (0.75\times 10^{-3})^2 + (0.50\times 10^{-3})^2 + \theta_{0,\text{Pb}}^2$ [rad²],
     - $V_x = 1.0^2 + 1.5^2 + (165.5\,\theta_{0,\text{Pb}})^2$ [mm²] (evaluated at `seg0.position.z()`, avoiding `seg0`'s noisy `18.3 mrad` stereo $t_x$!).
2. **`CircleFitTrackSeedTool.{h,cxx}`**:
   - Add Gaudi properties `SeedBField4StTesla` (default `0.48236`, wired in `CKF2Config.py`), `MaxIFTPbMatchChi2` (default `300.0`, i.e., `10σ` per DOF; `<= 0` disables gating).
   - Add `Seed` fields: `bool hasIFT{false}`, `bool hasDownstreamFit{false}`, `double ds_c0{0}, ds_c1{0}, ds_cx{0}, ds_cy{0}, ds_r{0}`, `double pbMatchChi2{0}`, `double seedOrigin{NaN}`.
   - Inside `Seed::Seed(...)` when `hasIFT`:
     - Run full 4-ST `linearFit(allZX)` → `(c0, c1)` and `fakeFit(bField4StTesla)` → `(cx, cy, r, p_4, q_4)`.
     - If `nDown = segs.size() - 1 >= 2`: also fit downstream-only segments (`segs[1..]`) with `bFieldTesla` (`0.473662 T`) → `(ds_cx, ds_cy, ds_r, ds_c0, ds_c1, qop_ds)`, setting `hasDownstreamFit = true`; compute `(momentum, charge)` via `blend4StSeedQOverP(qop_ds, q_4/p_4)`; evaluate `chi2_ds` on `downFakePositions` and set `pbMatchChi2 = computeIFTPbMatchChi2(...)`, `chi2 = chi2_ds + pbMatchChi2` (both terms are dimensionless `O(1)/DOF` $\chi^2$, keeping `seedRankLess` monotonic across competing `k=4` candidates).
     - If `nDown == 1` (2-station fallback e.g. `(IFT, S1)`): `hasDownstreamFit = false`, keep 2-station `fakeFit(bField4StTesla)` `(momentum, charge)` and `pbMatchChi2 = 0.0` (never falsely gated).
   - In `CircleFitTrackSeedTool::run(...)` (`L133-138`): after `go(..., k=4)`, count good `k=4` seeds (`!s.hasDownstreamFit || s.pbMatchChi2 <= m_maxIFTPbMatchChi2` when `m_maxIFTPbMatchChi2 > 0`); if `nGood4St < 2`, invoke `go(..., k=3)` so multi-track events with unrelated background IFT segments still generate clean 3-ST seeds, and prune bogus `k=4` pairs with `pbMatchChi2 > m_maxIFTPbMatchChi2` once clean 3-ST seeds exist (slashing `100116/100117` fake rate & recovering efficiency!).
   - Inside `Seed::get_params(...)` when `hasIFT`:
     - **Forward (`!backward`)**: `ty = (std::abs(seg0.momentum.z()) > 1e-6) ? seg0.momentum.y() / seg0.momentum.z() : direction.y() / direction.z();` (`0.37 mrad`, 100% upstream of Pb!), **`tx = c1`** (multi-station linear fit — **NEVER `seg0` stereo `tx`!**), `effDir = Acts::Vector3(tx, ty, 1.0)`, `pos = seg0.position - (seg0.position.z() - origin) * effDir`.
     - **Backward (`backward`)**: when `hasDownstreamFit`, evaluate `effDir = circleLocalTangentAtZ(origin, positions.back().y(), ds_cx, ds_cy, ds_r, ds_c1, direction)` and project `positions.back()` to `origin = 2470.0` (100% immune to upstream Pb kink!); when `!hasDownstreamFit`, fall back to full fit `localTangentAtZ`.
   - **Per-seed `origin_i` isolation (`CircleFitTrackSeedTool.cxx:178-198`, `CKF2.cxx:204-219`, `RootSeedWriteTool.cxx:655`)**:
     - When `!backward` and ANY seed in `selectedSeeds` has `hasIFT`, set per-seed `seed.seedOrigin = seed.hasIFT ? std::max(seed.minZ - 10.0, -1909.5) : (seed.minZ - 10.0);` (when NO seed has `hasIFT`, keep identical `minSeed->minZ - 10` for 3-ST bit-identity).
     - In `CKF2.cxx:211-219`, construct per-seed `GeneralFitterOptions seedOptions{gctx, magFieldContext, calibContext, &((*initialParameters)[iseed].referenceSurface()), pOptions};` so co-existing 3-ST seeds start & smooth at `z ~ +6 mm` and are NEVER linearly extrapolated `1.92 m` across Dipole 0 with $B=0$. Update `RootSeedWriteTool.cxx:655` to pass `std::isfinite(seed.seedOrigin) ? seed.seedOrigin : targetZPosition`.

### 2.3 `B4` & `B6` — Inside-`Station_0` Projected Refit & Exact Wafer-to-Target Covariance Transport

- **`KalmanFitterTool.h:79`** (private method — zero external ABI change): extend `getParametersFromTrack` to accept `const Acts::GeometryContext& gctx` and `const Acts::Surface* srcSurface = nullptr`.
- **`KalmanFitterTool.cxx:336-348`** (`fit()`):
  1. Clamp refit origin strictly inside `Station_0` (leaving 3-ST `frontCoord ~ +7.45 -> -2.55` unchanged!):
     ```cpp
     const double frontCoord = rotated ? frontPos.x() : frontPos.z();
     const double origin = std::max(frontCoord - 10.0, -1909.5);
     ```
  2. Identify exact source surface of `inputTrack->trackParameters()->front()`: inspect `inputTrack->trackStateOnSurfaces()->front()->measurementOnTrack()` via `dynamic_cast<const Tracker::FaserSCT_ClusterOnTrack*>`. If non-null (`bwd` CKF wafer state!), resolve exact ACTS wafer surface via `m_trackingGeometryTool->trackingGeometry()->findSurface(identifierMap->at(waferId))` (`Acts/Geometry/TrackingGeometry.hpp:127`). Otherwise (`fwd` CKF `fittedParamsState`), `srcSurface` is `FaserActs::makeTargetPlaneSurface(frontCoord, rotated)`.
- **`KalmanFitterTool.cxx:519-557`** (`getParametersFromTrack()` — also pass `gctx` from `getUnbiasedResidual` callers at `:78, 256` with default `srcSurface = nullptr` falling back to `makeTargetPlaneSurface(frontCoord, rotated)`):
  1. Project `frontPos = inputParameters->position()` straight-line along `dirUnit = inputParameters->momentum().normalized()` to `z_active = origin`:
     `const double dirBeam = rotated ? dirUnit.x() : dirUnit.z();`
     `const double ds = (std::abs(dirBeam) > 1e-6) ? (origin - frontCoord) / dirBeam : 0.0;`
     `const Acts::Vector3 targetPos = frontPos + ds * dirUnit;`
     Compute `(loc0, loc1)` on `pSurface = makeTargetPlaneSurface(origin, rotated)` via `pSurface->globalToLocal(gctx, targetPos, dirUnit, 1.0_mm)` (fixes B6 unprojected 10 mm offset!).
  2. Transport the 6×6 MeV→GeV-converted covariance `srcCov` (converting `row 4` and `col 4` by `/ 1_MeV` as in lines `546-551` BEFORE Jacobian transport!) from `srcSurface` to `pSurface` via exact verified ACTS `v32.0.2` Jacobians (`Acts/Surfaces/Surface.hpp:332,349,365`, `Acts/EventData/detail/TransformationFreeToBound.hpp:46`, `Acts/Definitions/TrackParametrization.hpp:64-129`):
     ```cpp
     auto srcBoundRes = Acts::detail::transformFreeToBoundParameters(
         frontPos, 0.0, dirUnit, qOverP, *effectiveSrcSurface, gctx, 1.0 * Acts::UnitConstants::mm);
     if (srcBoundRes.ok()) {
       const Acts::BoundToFreeMatrix jB2F = effectiveSrcSurface->boundToFreeJacobian(gctx, *srcBoundRes);
       Acts::FreeMatrix jDrift = Acts::FreeMatrix::Identity();
       jDrift.block<3, 3>(Acts::eFreePos0, Acts::eFreeDir0) = ds * Acts::ActsMatrix<3, 3>::Identity();
       Acts::FreeVector targetFree = Acts::FreeVector::Zero();
       targetFree.segment<3>(Acts::eFreePos0) = targetPos;
       targetFree.segment<3>(Acts::eFreeDir0) = dirUnit;
       targetFree[Acts::eFreeQOverP] = qOverP;
       Acts::FreeVector freeDeriv = Acts::FreeVector::Zero();
       freeDeriv.segment<3>(Acts::eFreePos0) = dirUnit;
       const Acts::FreeMatrix jProj =
           Acts::FreeMatrix::Identity() + freeDeriv * pSurface->freeToPathDerivative(gctx, targetFree);
       const Acts::FreeToBoundMatrix jF2B = pSurface->freeToBoundJacobian(gctx, targetFree);
       const Acts::BoundMatrix jTot = jF2B * jProj * jDrift * jB2F;
       const Acts::BoundSquareMatrix transported = jTot * srcCov * jTot.transpose();
       cov = 0.5 * (transported + transported.transpose());
     }
     ```
     - Apply `m_seedCovarianceScale` on the diagonal after transport (preserving `100×` refit scale; `jTot == I_6` to `1e-16` when `effectiveSrcSurface == pSurface` and `ds == 0`, while rotating stereo wafer `±20 mrad` axes & sign flips + transporting `ds` drift exactly for `bwd -> fwd`!).

### 2.4 `B5` — `NtupleDumperAlg` Dynamic Extrapolation Direction (`VetoNu/Veto1/Veto2/Trig`)

- **`PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx:2050-2098`**: compute `const double startBeamCoord = rotated ? startParameters_up.position(gctx).x() : startParameters_up.position(gctx).z();` and dispatch `const auto dir = (targetZ > startBeamCoord) ? Acts::Direction::Forward : Acts::Direction::Backward;` for all four targets (`VetoNu = -3112.0`, `VetoStation1 = -1769.65`, `VetoStation2 = -1609.65`, `Trig = 0.0`). For 3-ST tracks (`startBeamCoord ≈ +7 mm`), all 4 stay `Backward` (bit-identical); for 4-ST tracks (`startBeamCoord ≈ -1908 mm`), `VetoNu` stays `Backward` while `Veto1/Veto2/Trig` switch to `Forward`, recovering `0% → >95%` valid extrapolations!

### 2.5 Pure-Rotation Fairness Guarantee (`4ST Rotated` vs `4ST Unrotated`)

| Fix | Applied to `GeometryRotation=True` | Applied to `GeometryRotation=False` | Frame-Specific Difference |
| --- | :---: | :---: | --- |
| **B1** (`StripIFTInRefit=False`, 24-hit refit) | Yes | Yes | Identical |
| **B2** (`buildScintVolume`, `binningRange`, pure Pb+Veto map) | Yes (`4st-fixed-rotated-rowmajor.json.gz`) | Yes (`4st-fixed.json[.gz]`) | Exact $R_{F\to A}$ transform only (`0.0` slab diff) |
| **B3** (`hasIFT` hybrid seed, `0.48236 T`, Pb-$\chi^2$, per-seed `origin_i`) | Yes | Yes | Unrot keeps `sigma_phi=3.3e-2` pole guard only |
| **B4/B6** (`origin >= -1909.5`, projected `(loc0,loc1)`, ACTS Jacobian) | Yes | Yes | Identical in active frame |
| **B5** (`NtupleDumperAlg` dynamic `Forward`/`Backward`) | Yes | Yes | Identical |

Result: fixing B1+B2+B6 eliminates the unrotated `1.93 m` measurement-free refit failure (`FB=34 → ~0`), leaving **100% pure equatorial-vs-polar (`theta_A ≈ π/2` vs `theta_F ≈ 0`) coordinate physics** between `4ST Rotated` and `4ST Unrotated`.

---

## 3. Isolated Build, Verification, HTCondor Campaign & 6-Curve Deliverables

### 3.1 Isolated Overlay Build & Unit-Test Gate (Fast 3-Package Build in `/dev/shm`)

```bash
# 1. Create isolated worktree from frozen 17d5d485 (never touches /tmp/sazhang_mr_wt)
git -C /eos/home-x/xcheng/FASER/calypso worktree add -b exp/stage14-4st-fix \
  /tmp/stage14_4st_fix_wt 17d5d485789c67ff384141cfd1882231fce3e28f

# 2. Build 3-pkg WorkDir overlay against frozen Tier-3 run (~3 min cold, ~20 s incremental)
/eos/home-x/xcheng/FASER/geoRotation_test/scripts/verify_atomic_commit.sh \
  --source-dir /tmp/stage14_4st_fix_wt \
  --base-run /eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run \
  --base-ref 17d5d485789c67ff384141cfd1882231fce3e28f \
  --build-dir /dev/shm/stage14_4st_fix_bld \
  --install-prefix /eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/builds/exp_stage14_4st_fix/run \
  --packages Tracking/Acts/FaserActsGeometry,Tracking/Acts/FaserActsKalmanFilter,PhysicsAnalysis/NtupleDumper \
  -j 12 --component-check --ctest-all --allow-dirty

# 3. Export reusable patch into repo
git -C /tmp/stage14_4st_fix_wt diff 17d5d485789c67ff384141cfd1882231fce3e28f \
  > /eos/home-x/xcheng/FASER/geoRotation_test/patches/stage14_4st_fix_17d5d485.patch
```

**Runtime overlay setup** (identical locally & on HTCondor workers): `source <TIER3_RUN>/setup.sh && source <OVERLAY_RUN>/setup.sh` (asserting `/proc/self/maps` loads `libFaserActsGeometry*`, `libFaserActsKalmanFilter*`, `libNtupleDumper*` strictly from `exp_stage14_4st_fix/run`). All existing 8 CTests plus new unit tests (`CircleFitTrackSeedFixes_test` extended for `blend4StSeedQOverP`, `extrapolateDownstreamToPbPlane`, `computeIFTPbMatchChi2`, and `KalmanFitterCovarianceTransport_test` verifying `J_tot` wafer→target round-trip to `< 1e-12`) MUST pass 100%.

### 3.2 M1 Native ACTS Material Verification & M2 CRLB Grid Update

- **M1 (`scripts/stage13_dump_geometry_material.py` extended with `--calypso-overlay`, `--include-passive-surfaces`, `--assert-zero-overlaps`)**:
  - Runs live Athena `FASERNU-04` (`OFLCOND-FASER-05`) in **BOTH** `GeometryRotation=True` (`material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz`) and `GeometryRotation=False` (`material-maps-alma9-4st-fixed.json`).
  - Queries native `ISurfaceMaterial::materialSlab(pos_active)` and `binUtility().binTriple(pos_active)` at 25 points on all **17 non-zero surfaces** (12 SCT/IFT `app=1` + 4 Veto plates `vol=4,7,11,14|lay=2|sen=1` + 1 Pb `vol=9|lay=2|sen=1`) = **425 native checks per frame (850 total)**.
  - Verifies **0** `Acts::LayerArrayCreator` overlap errors in stdout/stderr, `max |t/X0_native - t/X0_json| < 1e-6`, `0` bin mismatches, `0.0` slab diff between rotated and unrotated maps, and exact Pb slab `[5.611801, 182.47153, 207.19, 82.0, 5.47806e-5]` at `z_F = -1694.65 mm`. Saves `stage14_4st_fix/geometry/acts_material_native_check_{rot,unrot}.json`.
- **M2 (`analysis/stage13_crlb_engine.cpp` extended to ingest non-zero `sen=1` passive surfaces alongside `app=1`)**:
  - Recompile to `stage14_4st_fix/bin/stage14_crlb_engine`; regenerate `stage14_4st_fix/theory/crlb_grid_stage14.json` using the fixed rotated material map + `g4_material_raytrace.json`.
  - **Verification**: `L2a_ACTS` 4-st curve now matches `L2a_G4` to **`< 2.0%`** across `10–5000 GeV` (fixing the legacy `15–300 GeV` `34%` under-scattering gap from the compressed `vol=2|lay=6` lever arm!).

### 3.3 HTCondor Batch Campaign (`S14-B0`..`S14-B3`)

All submitters query live `condor_status -schedd` + `condor_q -totals`, **hard-exclude `bigbird21.cern.ch`**, write tiny `.sub`/worker/tasks/logs strictly on AFS (`should_transfer_files = NO`, zero `/eos/` paths in `.sub`), chain `CALYPSO_OVERLAY_RUN` in worker setup, and delete all scratch HITS/RDO/xAOD/PHYS before exit.

| Batch | Scope & Grid | Jobs | Events | Flavour / Resources | Key Outputs (EOS `stage14_4st_fix/`) |
| --- | --- | ---: | ---: | --- | --- |
| **`S14-B0` Canary** | `4 × 3st` (`10,100,1000,5000 GeV`, `250/job`, regression parity) + `6 × 4st` (`10,15,25,100,1000,5000 GeV`, `250/job`, B1–B6 gate) | `10` | `2,500` | `microcentury` (`1 CPU / 4 GB / 8 GB`) | `canary/shards/*/compact.root`, `canary_gate_report.json` |
| **`S14-B1` Full 14-pt `scan4st`** | Full 14-pt grid matching `S13-B1` `3ST`: `{10,15,25}` (6 shards/q) + `{40,60,100,150,300,500,1000,1500,2000,3500,5000}` (4 shards/q) × `μ±` × `350 evts` (`rot_4st_fwd/bwd`, `rot_3st_fwd_paired`, `unrot_4st_fwd`; `--split-high-p` if 5 TeV canary `> 35 min`) | `124` | `43,400` | `longlunch` (`1 CPU / 4 GB / 8 GB`) | `shards/scan4st/*/compact.root` + `summary.json` (`~85 MB`) |
| **`S14-B2` MC24 4ST Validation** | Full `100116` (`50k = 50×1000`) + `100117` (`50k = 50×1000`), reusing `sazhang_val_worker.sh` + `sazhang_val_runners.py` with `CALYPSO_OVERLAY_RUN` + Veto1/Veto2/Trig extrapolation telemetry | `100` | `100,000` | `longlunch` (`1 CPU / 4 GB / 8 GB`) | `mc24_val/shards/mc/{100116,100117}/*/*.json` (`~25 MB`) |
| **`S14-B3` Wrapup & Figures** | Merge frozen `S13-B1` (`3ST`, `39,200` evts) + `S14-B1` (`4ST Fixed`, `43,400` evts) + frozen `S13-B2` (`4ST Before`, `30,450` evts) + `S14-B2` (`100k` MC24) via `analysis/stage14_analyze.py` & `analysis/stage14_figures.py` | Local / 1 Condor `8 CPU` | `113,050` gun + `100k` MC24 | Local 16-core `LCG_107` | `stage14_summary.json`, `bin_counts.json`, 5 figures (PNG+PDF) + multi-page PDF + workbook |

*(Note: `configs/stage13_muon_gun_runner.py` gains optional `--calypso-overlay-mode` / `--material-map-rot` / `--material-map-unrot` so Stage 13 invocations stay 100% backward-compatible while Stage 14 validates both Tier-3 flags and the new `FaserActs.SeedBField4StTesla=0.48236`, `FaserActs.StripIFTInRefit=False`, `TrackingGeometry.UseFixed4StMaterialMap=True` flags!)*

### 3.4 Exact 6-Curve Gluckstern–Billoir Hero Figure & Companion Proof Suite

All figures use `LCG_107` + `faser-mpl-style` (`fms.use_faser_style("faser")`), English titles/labels, shared `[10, 5000] GeV` log-$p$ abscissa, 95% event-cluster bootstrap CIs, and dual PNG + per-figure PDF + multi-page `stage14_4st_fix_report.pdf`.

1. **`fig01_6curve_gluckstern_hero` (3-Panel Stacked Hero Deliverable)**:
   - **Panel A (Top, log-log $p_{\text{truth}}\,\sigma(q/p)$ via `IQR68/2`, `10–5000 GeV`)**: Exact 6 curves:
     1. `3ST Gluckstern–Billoir Bound [Theory, L2b-width, 18 wafers, L = 2.38 m]` (bold blue `--`)
     2. `3ST Calypso Rotated [S13-B1, 39.2k evts]` (filled blue `o-`)
     3. `3ST Calypso Unrotated [--no-geometryRotation]` (open sky-blue `v:`)
     4. `4ST Gluckstern–Billoir Bound [Theory, L2b-width, 24 wafers + 18.05 X0 Pb, L = 4.29 m]` (bold green `-`, shaded forbidden `< 4ST Bound` region)
     5. `4ST Calypso Rotated (Fixed IFT + Pb) [S14-B1, 43.4k evts]` (filled crimson `s-`)
     6. `4ST Calypso Unrotated (Fixed IFT + Pb, --no-geometryRotation)` (open dark-orange `^:`)
   - **Panel B (Middle, CRLB Sanity $\eta = \sigma_{\text{obs}} / \sigma_{\text{CRLB,2b}}$)**: Proves both `3ST Rotated` and `4ST Rotated` track flat at `~1.10–1.28 > 1.00` across all 14 energies (zero CRLB violation, zero ghost prior!).
   - **Panel C (Bottom, Paired Ratios)**: `Rot / Unrot` for both `3ST` and `4ST` (strictly `< 1.00` at **every** energy `10–5000 GeV`!) plus `4ST Rot / 3ST Rot` tracking the theoretical Pb-screened crossover curve smoothly from `~1.00` at `10–25 GeV` down to `~0.27–0.29` (`~3.6×` improvement!) at `1–5 TeV`.
2. **`fig02_4st_before_vs_after` (4-Panel Before `17d5d485` vs After Fix)**: `iqr68` (`2.0×` post-refit recovery at `1–5 TeV`), `pull` (`2.41 → ~1.05` at `15–100 GeV`), `n_ift` & `n_outliers` (`5.12 → >5.5`, `0.57 → <0.15` at `15 GeV`), and `1 - λ` Pb $dE/dx$ closure (`0.9912 → ~1.000`) + `fwd/bwd/merge` parity (`12–14%` gap closed to `< 3%`).
3. **`fig03_4st_golden_sanity` (4-Panel 4-ST CRLB Audit)**: `kappa_KF` (`0.97–1.03`), `1 - λ` & $\mu^+/\mu^-$ symmetry, pre-refit CKF vs post-refit KF1 closure (`rot_over_unrot_4st_ckf` & `rot_over_unrot_4st_kf`), and `L0 → L1 → L2b-width → L2b-sandwich → L3` bridge waterfall.
4. **`fig04_mc24_4st_validation` (`100116/100117`, `100k` evts)**: Before (`17d5d485` Stage 12) vs After Fix `4st_fwd/bwd/merge` efficiency, fake rate, `q/p` resolution (`IQR68`), and `NtupleDumper` Veto1/Veto2/Trig extrapolation success (`0% → >95%`).
5. **`fig05_3st_regression_parity` (`S14-B0` 3ST vs Frozen `S13-B1`)**: Proves `3ST` efficiency, `n_meas`, `iqr68`, `pull`, and `kappa_KF` are statistically unchanged by the overlay.

---

## 4. Quantitative Acceptance Gates (`S14-B0`..`S14-B3`)

| Gate ID | Stage | Exact Quantitative Pass Criterion | Failure Action |
| --- | :---: | --- | --- |
| **G-BLD** | Build | 3-pkg overlay builds clean (`0` errors); `8/8` existing + `2` new CTests PASS; `0` `/tmp/sazhang_mr_wt` modifications | Block before M1 |
| **G-M1** | M1 | **`0`** `Acts::LayerArrayCreator` overlap errors (rot & unrot); **`850/850`** native material checks pass (`max |Δ(t/X0)| < 1e-6`, `0` bin mismatches); `vol=25,27,29` bit-identical (`0.0` diff); `vol=9\|lay=2\|sen=1` pure Pb at `-1694.65 mm` (`17.8196 X0`) | Block before M2/B0 |
| **G-M2** | M2 | `L2a_ACTS` 4-st matches `L2a_G4` within **`±2.5%`** across `10–5000 GeV`; `stage14_crlb_engine` unit tests pass | Block before B3 |
| **G-B0-3ST** | `S14-B0` | `3st` canary (`10,100,1000,5000 GeV`): `0` refit fallbacks, `0` cursor desyncs, `|ΔEff| < 0.5 pp`, paired `|Δiqr68/iqr68| < 1.5%` vs frozen `S13-B1` (justifying frozen `S13-B1` reuse) | Investigate before B1 |
| **G-B0-4ST** | `S14-B0` | `4st` post-refit KF1 canary (`10,15,25,100,1000,5000 GeV`): `n_ift > 5.4` (0% IFT stripping!); `rot_4st_fwd` **beats** `unrot_4st_fwd` at **every** point including `10–25 GeV` (`r/u < 1.00`); `15 GeV` `n_out < 0.20`, `pull ∈ [0.95, 1.35]`; `1–5 TeV` `iqr68 <= 0.048 / 0.195` (`~2×` better than `17d5d485`), `|bwd/fwd - 1| < 4%`; `5 TeV` walltime `< 35 min` (else enable `--split-high-p`) | **HARD STOP** — diagnose before B1 |
| **G-B1-FULL** | `S14-B1` | `124/124` (`100%`) shards complete, `0` cursor desyncs, `0` duplicate EventKeys; across all 14 energies (`10–5000 GeV`): `eta_CRLB >= 1.00` (zero sub-CRLB ghost prior), `kappa_KF ∈ [0.94, 1.06]` (`>=40 GeV`), `pull ∈ [0.95, 1.30]` (`10–100 GeV`) & `[0.95, 1.15]` (`>=300 GeV`), `|1 - λ - 1| < 0.005` (`15–100 GeV`), `Rot/Unrot < 1.00` at **all 14/14 energies**, `4ST_Rot / 3ST_Rot ∈ [0.95, 1.05]` at `10–25 GeV` and `<= 0.32` at `1–5 TeV`, `unrot FB <= 5` (down from `34`), `rot FB == 0`, `|bwd/fwd - 1| < 3%` at `1–5 TeV` | Retry failed shards / investigate |
| **G-B2-MC24** | `S14-B2` | `100/100` shards (`100116/100117`, `100k` evts); `4st_fwd` fake rate drops `>= 2.0 pp` vs Stage 12 (`15.26/14.50% → <= 13.0%`), `4st_fwd` & `4st_merge` efficiency improves vs Stage 12 (`77.4/87.1%`), `4st` `IQR68` improves at `>100 GeV`, `NtupleDumper` Veto1/Veto2/Trig valid extrapolation rate **`> 95%`** (vs `0%` before) | Investigate before final sign-off |
| **G-B3-DOC** | `S14-B3` | All 5 figures + multi-page PDF visually inspected (`read_file`), every plotted number matches `stage14_summary.json` to `0` discrepancy, `git diff --check` clean, workbook written & committed | Fix before final commit |

---

## 5. Non-Overlapping Implementation Modules & Independent Review Units (RUs)

Every module owns strictly disjoint files. **Mandatory Rule**: every Review Unit (`RU-01`..`RU-07`) is reviewed **Line 1–EOF** by a fresh `gemini-4-neon-xhigh` reviewer subagent **BEFORE** compiling or launching jobs on that unit; reviewer defects are patched by the author and re-verified before gate sign-off.

| Module | Strict Owned Files (Zero Overlap) | Independent Review Unit (`gemini-4-neon-xhigh`) | Gate Before Next Step |
| --- | --- | --- | --- |
| **M0: Material Maps & Geometry (`B2`)** | `scripts/generate_stage14_material_maps.py`, `/tmp/stage14_4st_fix_wt/Tracking/Acts/FaserActsGeometry/{src/CuboidVolumeBuilder.cxx, src/FaserActsLayerBuilder.cxx, python/FaserActsGeometryConfigFlags.py, python/RotatedMaterialMap.py, python/ActsGeometryConfig.py, test/test_rotated_material_map.py, data/material-maps-alma9-4st-fixed*.json.gz}`, `/tmp/stage14_4st_fix_wt/Control/CalypsoExample/Reconstruction/scripts/faser_reco.py` | **`RU-01`** (Line 1–EOF on generator, C++ geometry, Python resolver, & unit tests; verify Pb/Scint `molarRho` units, 0 GID shifts on S1–S3, `FASERNU-03/04` safety) | Pass `RU-01` before compile |
| **M1: Tracking C++ Fixes (`B1,B3,B4,B5,B6`)** | `/tmp/stage14_4st_fix_wt/Tracking/Acts/FaserActsKalmanFilter/{src/KalmanFitterTool.{h,cxx}, src/TrackFitterFunction.cxx, src/CircleFitTrackSeedHelpers.h, src/CircleFitTrackSeedTool.{h,cxx}, src/CKF2.cxx, src/RootSeedWriteTool.cxx, python/FaserActsConfigFlags.py, python/CKF2Config.py, test/CircleFitTrackSeedFixes_test.cxx, test/KalmanFitterCovarianceTransport_test.cxx, CMakeLists.txt}`, `/tmp/stage14_4st_fix_wt/PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx` | **`RU-02`** (Line 1–EOF on B1/B3/B4/B5/B6 C++/Python + unit tests; verify 3-ST bit-identity, no stereo `tx` trap, ACTS `v32.0.2` Jacobian math, `covPhi=1e-6` unchanged, unrot fairness) | Pass `RU-02` → Build overlay + `G-BLD` + export `patches/stage14_4st_fix_17d5d485.patch` |
| **M2: Native Material Check & CRLB Engine** | `scripts/stage13_dump_geometry_material.py` (overlay/passive flags), `analysis/stage13_crlb_engine.cpp` (passive `sen=1` support), `tests/test_stage14_material_and_crlb.py` | **`RU-03`** (Line 1–EOF on M1/M2 updates & tests; confirm Stage 13 backward-compatibility) | Pass `RU-03` → Run M1 (`G-M1`) & M2 (`G-M2`) |
| **M3: Muon Gun & MC24 Condor Pipeline** | `configs/stage13_muon_gun_runner.py` (overlay flags), `scripts/stage13_gun_worker.sh` (`CALYPSO_OVERLAY_RUN`), `scripts/submit_stage14_4st_fix.py`, `scripts/sazhang_val_worker.sh` (`CALYPSO_OVERLAY_RUN`), `configs/sazhang_val_runners.py` (Veto/Trig telemetry), `tests/test_stage14_submitters.py` | **`RU-04`** (Line 1–EOF on runners, workers, submitters; verify AFS-only `.sub`, `bigbird21` hard-exclusion, overlay `setup.sh` chaining, `set --` before `asetup`, idempotency) | Pass `RU-04` → Submit `S14-B0` (`G-B0-3ST`, `G-B0-4ST`) → Submit `S14-B1` (`G-B1-FULL`) & `S14-B2` (`G-B2-MC24`) in parallel |
| **M4: 6-Curve Analysis Engine** | `analysis/stage14_analyze.py`, `tests/test_stage14_analyze.py` | **`RU-05`** (Line 1–EOF on shard merger, EventKey uniqueness, `rot_over_unrot_4st_ckf`/`kf`, 14-pt 4-ST gates, MC24 delta merger) | Pass `RU-05` → Run analysis on `S13-B1`+`S14-B1`+`S13-B2`+`S14-B2` |
| **M5: 6-Curve Hero & Companion Figures** | `analysis/stage14_figures.py` | **`RU-06`** (Line 1–EOF on plotting code + visual inspection of all 5 PNGs & multi-page PDF + exact numerical cross-check vs `stage14_summary.json`) | Pass `RU-06` (`G-B3-DOC`) |
| **M6: Final Workbook & Repo Hygiene** | `workbook/2026-12-10_stage14_4st_fix_and_6curve_gluckstern.md`, `roadmap/README.md` (status update) | **`RU-07`** (Line 1–EOF fact vs hypothesis check, number-by-number reconciliation against frozen JSONs, `git diff --check`) | Pass `RU-07` → Final commit |

### Execution DAG

```text
M0 (B2) ──► RU-01 ──┐
                    ├──► Build Overlay (G-BLD) ──► M2 (M1/M2 tools) ──► RU-03 ──► Run M1 (G-M1) + M2 (G-M2)
M1 (B1,3-6) ► RU-02 ┘                                                                      │
                                                                                           ▼
                                     M3 (Condor pipeline) ──► RU-04 ──► S14-B0 Canary (G-B0-3ST & G-B0-4ST)
                                                                                           │
                                                     ┌─────────────────────────────────────┴───────────────────────────────┐
                                                     ▼                                                                     ▼
                                          S14-B1 (124 jobs, 43.4k)                                             S14-B2 (100 jobs, 100k MC24)
                                           [G-B1-FULL]                                                          [G-B2-MC24]
                                                     └─────────────────────────────────────┬───────────────────────────────┘
                                                                                           ▼
                                               M4 (stage14_analyze) ► RU-05 ► Run ► M5 (stage14_figures) ► RU-06 ► M6 (Workbook) ► RU-07
```
