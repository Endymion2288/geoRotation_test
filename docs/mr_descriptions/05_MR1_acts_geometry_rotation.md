# Merge Request Title

`feat(geometry,tracking,ntuple): add runtime-configurable ACTS geometry rotation (TrackingGeometry.GeometryRotation)`

---

## Metadata

- **MR ID**: `MR1` (Pure ACTS Geometry Rotation — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/geo-rotation` (exact mirror: `xcheng/calypso:feature/acts-geometry-rotation`, `c6efcb2e27290871671ad18972e760de1395c0b0`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; standalone Tier-3 236-package clean build verified)
- **Diffstat**: `7` atomic commits, `45` files changed, `+1786 / -486` lines (plus `2.2 MB` compressed rotated material map) across `CalypsoConfiguration`, `FaserActsGeometryInterfaces`, `FaserActsGeometry`, `FaserActsKalmanFilter`, `FaserActsVertexing`, `RootWriterTools`, `NtupleDumper`, and `Reconstruction`
- **Default behavior & backward compatibility**: **`TrackingGeometry.GeometryRotation = False` by default** — strictly **`0-ULP` bitwise identical** to `faser/calypso:master` (`9efc808c`) across `100%` of branches (`522/522` MC PHYS, `591/591` Real Data PHYS, `427/427` diagnostic branches, **0 exceptions**). Enabling globally after review is a single-line default flip.

---

## 1. Why This Change Is Needed

In the nominal FASER coordinate frame, the beam axis lies along $+z_F$, placing forward tracks directly on the polar coordinate singularity ($\theta_F \approx 0$) of ACTS bound/free spherical parameterizations $(\phi, \theta)$:

1. **Eliminating the polar singularity without ad-hoc hacks**: Rotating the internal ACTS tracking frame by $R_y(+\pi/2)$ (mapping physical $+z_F \to +x_{\text{ACTS}}$, $+x_F \to -z_{\text{ACTS}}$, $+y_F \to +y_{\text{ACTS}}$) places forward tracks on the equator ($\theta_{\text{ACTS}} \approx \pi/2$, $\phi_{\text{ACTS}} \approx 0$) where the spherical chart is smooth and non-singular.
2. **Directly addressing prior FASER reviewer feedback on monolithic rotation branches**:
   - **Purely runtime-configurable & zero-disruption default**: Previously, geometry rotation was hardcoded at compile/context level and bundled together with tracking-algorithm changes, blinding fixes, and reduced VetoNu charge. Here, `TrackingGeometry.GeometryRotation` is a single runtime flag defaulting to **`False`** (reusing Athena's existing `TrackingGeometry.*` flag namespace to avoid any collision with ATLAS `Acts.*`).
   - **Zero half-rotated illegal states (compile-time + runtime guards)**: Eliminated all 8 hardcoded default-constructed `FaserActsGeometryContext{}` call sites by adding `IFaserActsTrackingGeometrySvc::geometryRotation()`, propagating it through `FaserActsAlignmentStore` and every consumer, removing dangerous `bool rotated = true` defaults from `FaserActsFrameTransforms.h`, deleting zero-arg `FASERMagneticFieldWrapper()`, and deleting the legacy 3-arg `Seed::get_params()`.
   - **Pure spherical-to-equatorial angular Jacobian (zero new tuning)**: When `GeometryRotation = True`, `CKF2Config.py` maps `master`'s isotropic angular cone $\sigma_{\text{dir}} = 2.9 \times 10^{-4}\text{ rad}$ onto the equatorial frame ($\sigma_{\phi,\text{rot}} = \sigma_\theta = 2.9 \times 10^{-4}\text{ rad}$, `covPhi = 8.41e-6`). This uses **zero newly tuned parameters** while completely eliminating the `-4 pp` efficiency regression and `16 mm` Overlay efficiency crater observed when applying legacy unrotated `covPhi` in the rotated frame.
   - **Material map availability vs CVMFS DBRelease**: The verified `2.2 MB` compressed rotated row-major material map (`Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz`, installed via `atlas_install_data`) is bundled so reviewers and CI can test `--geometryRotation` immediately before a CVMFS DBRelease update. Resolution still prioritizes explicit `--materialMap`, `FASER_ACTS_MATERIAL_MAP`, `PathResolver`, and CVMFS, and a 2-ms frame sniffer (`verifyMaterialMapFrame()`) guarantees **zero silent fallback** to the unrotated map.
   - **Clean physical FASER-frame output**: `NtupleDumperAlg` (`OutputFaserFrame = true` by default), POCA vertexing, `FASERNU-05`/`TI12MC05` PixelPreshower + PreshowerScint extrapolation, and `KalmanFitterTool::getUnbiasedResidual` (`TSOS4Residual::fit_global_{x,y,z}`) all transform back to the physical FASER frame cleanly.

---

## 2. What Was Changed

### 2.1 Atomic Commit Breakdown (`9efc808c..c6efcb2e`)

| # | Commit SHA | Subject | Key Files & Scope |
| :-: | --- | --- | --- |
| 1 | `db940c06` | `feat(geometry): add frame transform helpers, runtime GeometryRotation context and rotated B-field wrapper` | `FaserActsFrameTransforms.h` (new, 18 explicit-arg helpers), `FaserActsGeometryContext.h` (`geometryRotation{false}`), `FASERMagneticFieldWrapper.h` (`= delete` zero-arg ctor, $R(\nabla B)R^T$), `FaserActsAlignmentStore.{h,cxx}`, `test/FaserActsFrameTransforms_test.cxx` (new), `CMakeLists.txt` (`+421 / -20`) |
| 2 | `1a287b97` | `feat(geometry): wire GeometryRotation property through TrackingGeometrySvc, alignment algs and volume/layer builders` | `IFaserActsTrackingGeometrySvc.h`, `FaserActsTrackingGeometrySvc.{h,cxx}`, `FaserActsDetectorElement.{h,cxx}`, `CuboidVolumeBuilder.cxx`, `FaserActsLayerBuilder.cxx`, `FaserActsAlignmentCondAlg.cxx`, `FaserNominalAlignmentCondAlg.cxx`, `FaserActsTrackingGeometryTool.cxx`, `FaserActsMaterialTrackWriterSvc.cxx` (`+256 / -144`) |
| 3 | `d281c586` | `feat(geometry): add TrackingGeometry.GeometryRotation flag, rotated material map resolver and frame validator` | `AllConfigFlags.py`, `FaserActsGeometryConfigFlags.py` (new), `ActsGeometryConfig.py`, `RotatedMaterialMap.py` (new), `data/material-maps-alma9-rotated-rowmajor.json.gz` (2,271,338 B), `FaserActsExtrapolationTool.cxx`, `FaserActsGeometryBoundaryTestAlg.cxx`, `test/FaserActsGeometryBoundary_test.py`, `test/test_rotated_material_map.py` (new), `CMakeLists.txt` (`+488 / -28`) |
| 4 | `ca171985` | `feat(kalman): adapt CKF2, KalmanFitterTool, CircleFitTrackSeedTool and seed angular Jacobian to GeometryRotation` | `FaserActsKalmanFilterAlg.cxx`, `CKF2.cxx`, `KalmanFitterTool.cxx` (including `getUnbiasedResidual` `TSOS4Residual` physical-frame conversion), `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py` (`sigma_phi = 2.9e-4` when rotated), `FASERMagneticFieldWrapper.h` (`+92 / -49`) |
| 5 | `d29e5061` | `feat(writers): adapt ACTS seed, summary and states ROOT writers to GeometryRotation` | `RootSeedWriteTool.{h,cxx}`, `RootTrajectorySummaryWriterTool.cxx`, `RootTrajectoryStatesWriterTool.{h,cxx}`, `CircleFitTrackSeedTool.{h,cxx}` (remove legacy 3-arg `get_params`) (`+113 / -64`) |
| 6 | `3a75690a` | `feat(vertexing,ntuple): adapt POCA vertexing, FASERNU-05 PixelPreshower and NtupleDumper output frame to GeometryRotation` | `PointOfClosestApproachSearchTool.{h,cxx}`, `NtupleDumperAlg.{h,cxx}` (`OutputFaserFrame = true`, all station + `FASERNU-05` PixelPreshower + PreshowerScint extrapolations, POCA vertex output) (`+290 / -182`) |
| 7 | `c6efcb2e` | `feat(reco): expose --geometryRotation and --materialMap CLI options and document rotated ACTS frame` | `faser_reco.py`, `faser_ntuple_maker.py`, `Tracking/Acts/FaserActsGeometry/doc/master_integration.md` (new) (`+130 / -3`) |

### 2.2 ConfigFlags, CLI Options, Properties & Fail-Fast Guards

| Entry Point | Gaudi Property | Type | Default | Behavior |
| --- | --- | --- | --- | --- |
| `TrackingGeometry.GeometryRotation` / `--geometryRotation` | `FaserActsTrackingGeometrySvc.GeometryRotation` | `bool` | **`false`** | Switches entire ACTS geometry, B-field, seeding, CKF, refit, writers, POCA vertexing, and ntuple extrapolation consistently |
| `TrackingGeometry.MaterialSource` / `--materialMap` | `FaserActsTrackingGeometrySvc.MaterialMapInputFile` | `string` | `"COOL"` (auto-resolves per `GeometryRotation`) | Priority: `--materialMap` > `FASER_ACTS_MATERIAL_MAP` > `PathResolver` / CVMFS > bundled `.json.gz` |
| `NtupleDumperAlg` kwarg | `NtupleDumperAlg.OutputFaserFrame` | `bool` | **`true`** | Always writes physical FASER-frame coordinates/momenta in `PHYS` ntuples (deprecated dead alias `RotatedPhysicalAngles` removed) |

**Fail-Fast Guards**:
- **Guard G1 (Material map frame sniffer)**: `RotatedMaterialMap.py::verifyMaterialMapFrame()` inspects the first surface transform (`rotation == [0,0,1, 0,1,0, -1,0,0]` & `|translation[0]| > 100` for rotated vs `rotation == null` & `|translation[2]| > 100` for unrotated); raises `ValueError` before Athena starts on any mismatch.
- **Guard G2 (No silent unrotated fallback)**: `GeometryRotation=True` with a missing material map immediately raises `FileNotFoundError`.
- **Guard G6 (Compile-time anti-half-rotation)**: Deleted `= true` defaults in `FaserActsFrameTransforms.h`, deleted zero-arg `FASERMagneticFieldWrapper()`, and deleted 3-arg `Seed::get_params()`.

### 2.3 Explicitly Out of Scope (Cleanly Decoupled)

- **No tracking-algorithm changes** (`IsolateCandidateSmoothing`, `FixGetYNaN`, `UseLocalTangent`, `SeedBFieldTesla`, `FixSeedLocCovariance`, `UseAnisotropicSeedAngles` — all isolated in `MR2`).
- **No reduced VetoNu charge or blinding changes** (isolated in `MR3` and `MR4c`).
- **No unrelated writer/CLI/thread-safety fixes** (isolated in `MR4a`, `MR4b`, `MR4d`).
- **Downstream consumers not modified in MR1** (explicitly documented in `Tracking/Acts/FaserActsGeometry/doc/master_integration.md`): `NeutrinoSearchAlg`, `PerformanceWriterTool` (disabled by default), legacy `FaserActsPatternRecognition/` & `TrackFinders/` seeders, and `TwoTrackOverlayNTuplerAlg`. StoreGate `TrackCollection` stores tracks in the active ACTS frame; `NtupleDumperAlg` (`PHYS` output) transforms back to the physical FASER frame.

---

## 3. Samples & Tests Executed

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, `libchecker_gccplugins.so` enabled (`0` warnings).

1. **Tier-3 Standalone 236-package clean build of `mr/geo-rotation` (`c6efcb2e`)**:
   - All **6/6 CTests** executed standalone (zero overlay): `FaserActsFrameTransforms_test`, `FaserActsRotatedMaterialMap_test`, `FaserActsGeometryBoundary_test`, `FaserActsGeometryBoundaryRotated_test`, `GeoModelFaserUtilities_GeoGetIds_test`, and `GeoModelFaserUtilities_GeoVisitVolumes_test`.
   - Negative guard checks for G1 (mismatched material map) and G2 (missing rotated map).
2. **Gate C0 — Strict `0-ULP` Backward-Compatibility Parity (`GeometryRotation = False` vs `faser/calypso:master` `9efc808c`)**:
   - MC24 `DSID 100116` ($\mu^+$, `FASERNU-04`, `OFLCOND-FASER-05`, 200 evts overlay / 50 evts standalone PHYS + 50 evts diagnostic writers).
   - MC24 `DSID 110051` ($A' \to e^+e^-$, 10 MeV, $\varepsilon=10^{-4}$, 200 evts overlay / 50 evts standalone PHYS).
   - 2024 CaloNu Real Data `run 015849` (`TI12DataCaloNu`, `OFLCOND-FASER-05`, 200 evts overlay / 50 evts standalone PHYS).
   - `TI12MC05` (`OFLCOND-FASER-06`) PixelPreshower + PreshowerScint rotated extrapolation validation on `110051` (200 evts in MR1 Gate C0 `mr1_geo_rotation_overlay/gate_c0_summary.json` + 1,000 evts in Wave 4).
3. **Full-Scale Physics Validation (`U0_baseline` vs `R0_rot_only` in Wave 4 & Stage 11, HTCondor)**:
   - **Muon MC (3-station & 4-station IFT)**: `100116` ($\mu^+$, 50,000 evts), `100117` ($\mu^-$, 50,000 evts), `100044` ($\mu^+$ 5 mrad, 50,000 evts) — `FASERNU-04` / `OFLCOND-FASER-05` (`TRACKER-ALIGN-02`).
   - **Dark Photon MC**: `110051` (full 20 files, 20,000 evts, 3-st & 4-st IFT), `110033` (10 MeV $\varepsilon=10^{-5}$, 10,000 evts), `110038` (100 MeV dense EM, 19,999/20,000 evts — symmetrically excluding `110038_f03:865`, where unrotated CKF2 hung >7h in combinatorial explosion while rotated finished normally).
   - **Overlay Tier-2**: 36 high-sensitivity shards (**`908,731` two-track events**: 18 shards `008749` Data + 18 shards `10004X` MC, `TI12MC04`, `ALIGN-05`/`ALIGN-02`).
   - **Real Data full segments (`RAW -> scratch xAOD -> PHYS`)**: 2024 CaloNu `015849` (`118,520` evts) and 2025 `FASERNU-05` `020012` (`65,171` evts), 3-st & 4-st IFT.
   - **Stage 11 Deep Physics Investigations**:
     - Task 4: Muon upstream energy-loss proof (`FASERNU-04` live `G4Navigator` raytrace + `6,000` single-$\mu^\pm$ `S11-B4` local-truth `p_G4(S1)` validation).
     - Task 7: 12-arm factorial ablation & exact 5-class (`C1..C5`) same-track paired comparison (`288/288` blocks, `10,000` event-cluster bootstrap, `purity in {0.50, 0.70, 0.90}`).
     - Task 8D: 5D entropy-balanced (`max |SMD| = 0.00000`) $\mu^+$ (`100116`, 50k) vs $\mu^-$ (`100117`, 50k) charge-symmetry audit.

---

## 4. Quantitative Test Results

### 4.1 Standalone Unit Tests, Guards & Gate C0 (`GeometryRotation = False`)

| Verification Gate | Sample / Scope | Result |
| --- | --- | --- |
| Tier-3 236-pkg standalone CTests | `mr/geo-rotation` (`c6efcb2e`) | **6/6 CTests PASS** (`FaserActsFrameTransforms_test`, `FaserActsRotatedMaterialMap_test`, `FaserActsGeometryBoundary_test`, `FaserActsGeometryBoundaryRotated_test`, `GeoModelFaserUtilities_GeoGetIds_test`, `GeoModelFaserUtilities_GeoVisitVolumes_test`) |
| Guards G1 & G2 | Mismatched / missing material map | **PASS** (immediate `ValueError` / `FileNotFoundError`, zero silent fallback) |
| Gate C0 — MC `100116` PHYS | 200 evts (overlay) & 50 evts (standalone), `522` brs | **`100% 0-ULP` (`max \|Delta\| = 0.0`, 0 exceptions)** |
| Gate C0 — MC `110051` PHYS | 200 evts (overlay) & 50 evts (standalone), `522` brs | **`100% 0-ULP` (`max \|Delta\| = 0.0`, 0 exceptions)** |
| Gate C0 — Real Data `015849` PHYS | 200 evts (overlay) & 50 evts (standalone), `591` brs | **`100% 0-ULP` (`max \|Delta\| = 0.0`, 0 exceptions)** |
| Gate C0 — Diagnostic Writers (`100116`) | 50 evts: states (`188` brs), summary (`95` brs), seeds (`144` brs) | **`100% 0-ULP` (`427/427` brs, `max \|Delta\| = 0.0`)** |
| `TI12MC05` PixelPreshower (`110051`) | 200 evts (`422` tracks) & 1,000 evts (`2,117` `R0` tracks) | **`100%` valid extrapolation** across all 4 pixel layers & 2 preshower scintillators (`R0_rot_only` `Track_X_atPixelLayer0..3` mean **`-2.58 mm`**, std **`43.09–43.14 mm`**, `p_med = 623.1 GeV`, `chi2/ndf = 1.18`, matching `U0` `-2.82 mm`, `43.53–43.57 mm`; `R7_all_stage09` `2,124` tracks: mean `-2.63 mm`, std `43.75–43.81 mm`) |

### 4.2 Physics Impact of Pure MR1 Rotation (`U0_baseline` $\to$ `R0_rot_only`, Zero New Tuning)

| Dataset / Mode (Events) | Metric | `U0_baseline` (`master`) | `R0_rot_only` (Pure MR1) | Change (`U0 -> R0`) |
| --- | --- | :-: | :-: | :-: |
| **`100116` $\mu^+$ 3-st** (`50,000`) | Eff / Charge MisID / $f(p<0.5)$ / `IQR68` | `78.09%` / `0.31%` / `1.15%` / `0.0667` | **`78.47%` / `0.04%` / `0.41%` / `0.0505`** | `+0.38 pp` / **`7.8x lower`** / `-64%` / `-24%` |
| **`100116` $\mu^+$ 4-st IFT** (`50,000`) | Eff / Dup / Charge MisID / `IQR68` | `77.19%` / `0.10%` / `0.37%` / `0.0664` | **`77.37%` / `0.01%` / `0.02%` / `0.0456`** | `+0.18 pp` / `10x lower` / **`18x lower`** / `-31%` |
| **`100117` $\mu^-$ 3-st** (`50,000`) | Eff / Charge MisID / $f(p<0.5)$ / `IQR68` | `78.20%` / `0.60%` / `1.75%` / `0.0728` | **`78.53%` / `0.05%` / `0.49%` / `0.0528`** | `+0.33 pp` / **`12x lower`** / `-72%` / `-27%` |
| **`100117` $\mu^-$ 4-st IFT** (`50,000`) | Eff / Dup / Charge MisID / `IQR68` | `77.38%` / `0.11%` / `0.71%` / `0.0723` | **`77.57%` / `0.00%` / `0.05%` / `0.0468`** | `+0.19 pp` / `-> 0` / **`14x lower`** / `-35%` |
| **`100044` $\mu^+$ 5 mrad 3-st** (`50,000`) | Eff / Charge MisID / $f(p<0.5)$ / `IQR68` | `78.24%` / `4.32%` / `9.23%` / `0.1602` | **`78.64%` / `0.43%` / `1.19%` / `0.0688`** | `+0.40 pp` / **`10x lower`** / **`-87%`** / **`-57%`** |
| **`100044` $\mu^+$ 5 mrad 4-st** (`50,000`) | Eff / Charge MisID / $f(p<0.5)$ / `IQR68` | `78.57%` / `4.11%` / `8.56%` / `0.1397` | **`78.94%` / `0.20%` / `0.86%` / `0.0444`** | `+0.37 pp` / **`20x lower`** / **`-90%`** / **`-68%`** |
| **`110051` $A'\to e^+e^-$ 3-st** (`20,000`) | 2-Trk Pair Eff / Fake / MisID / $f(p<0.5)$ / `IQR68` | `56.27%` / `28.19%` / `9.53%` / `37.84%` / `0.3998` | **`61.66%` / `25.17%` / `2.52%` / `11.59%` / `0.2690`** | **`+5.39 pp`** / `-3.02 pp` / **`3.8x lower`** / **`-69% rel`** / `-33%` |
| **`110033` $A'\to e^+e^-$ 3-st** (`10,000`) | 2-Trk Pair Eff / Fake / MisID / $f(p<0.5)$ / `IQR68` | `62.08%` / `12.79%` / `1.24%` / `12.36%` / `0.2190` | **`63.68%` / `10.12%` / `0.34%` / `7.56%` / `0.1464`** | **`+1.60 pp`** / `-2.67 pp` / **`3.6x lower`** / `-39% rel` / `-33%` |
| **`110038` $A'$ dense EM 3-st** (`19,999`) | 2-Trk Pair Eff / Fake / MisID / $f(p<0.5)$ / `IQR68` | `54.61%` / `28.36%` / `11.01%` / `39.91%` / `0.4084` | **`60.32%` / `26.10%` / `3.11%` / `12.35%` / `0.2914`** | **`+5.71 pp`** / `-2.26 pp` / **`3.5x lower`** / **`-69% rel`** / `-29%` |
| **Overlay Tier-2 Global** (`908,731`) | Global C2R / `008749` Data / `10004X` MC | `92.217%` / `91.327%` / `92.584%` | **`92.983%` / `93.123%` / `92.925%`** | **`+0.766 pp` / `+1.796 pp` / `+0.341 pp`** |
| **Overlay Sensitive Regions** (`908,731`) | 16 mm Crater `[13,21]` / $\Delta R_1 < 5\text{ mm}$ | `92.315%` / `88.298%` | **`93.031%` / `90.813%`** | **`+0.716 pp` / `+2.515 pp`** (crater eliminated) |
| **Real Data `015849` 3-st** (`118,520`) | Long tracks / median $p$ / median $\chi^2/\text{ndf}$ | `19,229` / `265.0 GeV` / `1.13` | **`19,326` / `341.8 GeV` / `1.01`** | `+97` tracks, `+29%` median $p$, `-0.12` $\chi^2/\text{ndf}$ |

### 4.3 Deconfounded Causal & Symmetry Proofs (Stage 11)

- **Exact Same-Track Pairing (`110051`, `U0 -> R0`)**: Out of `21,905` common matched particles, **`89.2%` (`19,532` tracks)** use the exact same SCT hit set ($J = 1.0$), yet show **`Delta f(p<0.5) = -25.48 pp [-26.08, -24.89]`**, **`Delta MisID = -6.65 pp [-7.03, -6.25]`**, **`Delta(chi2/ndf) = -0.140 [-0.145, -0.135]`**, and net **`+571`** gained tracks (`2,275` gained vs `1,704` lost, exact McNemar $p = 1.6 \times 10^{-19}$). On matched anisotropic covariance (`U7 -> R7`), pure rotation delivers `-27.19 pp` half-momentum tail (`p = 6.05e-35`), with **`62.3%–64.9%` same-track improvement vs `18.7%–20.0%` degradation**, robust across `purity in {0.50, 0.70, 0.90}`.
- **Charge Symmetry After Rotation (Stage 11 Task 8D)**: After 5D entropy balancing on `(log10 p, x_F, y_F, theta_X, theta_Y)` (`max |SMD| = 0.00000 < 0.05`) between `100116` ($\mu^+$, 50k) and `100117` ($\mu^-$, 50k), the residual charge asymmetry is **`Delta_asym = -0.0415% [-0.1086%, +0.0261%]`** for `R0_rot_only` (and `-0.0248% [-0.1022%, +0.0432%]` for `R7`), fully consistent with exact zero; the naive unweighted `-0.189%` offset was a pure beam-spectrum/angle confounding artifact. The raw $\mu^- - \mu^+$ charge-misID asymmetry drops from `+0.29 pp` (`U0`) to `+0.01 pp` (`R0`).
- **Muon Residual Bias Fully Explained (Stage 11 Task 4)**: The remaining `-4%..-25%` negative momentum residual on MC24 muons relative to generator $p_{\text{prod}}(z_F = -3990\text{ mm})$ is **100% physical upstream energy loss** across `1,965.20 g/cm^2` (`258.36 X_0`, including `198.54 g/cm^2` `TrenchAndWall` concrete, `1,621.05 g/cm^2` FASERnu tungsten/emulsion, and `122.84 g/cm^2` lead shielding), whereas the spectrometer S1–S3 contains only `3.05 g/cm^2` (`0.126 X_0`). Evaluated against local Geant4 truth $p_{\text{G4}}(\text{S1})$ on `6,000` single-$\mu^\pm$ events (`15–1000 GeV`), rotated ACTS reconstruction closes to **`0.00%` within 95% CI at all 6 energies** (`+0.06%, +0.17%, -0.00%, -0.15%, -0.15%, -0.03%`), with 9-layer depth drift `< 0.08%`.

*Validation archives (CERN EOS)*:
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr1_geo_rotation/gate_c0_standalone_summary.json`
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/mr_refactor_validation_report.pdf`
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/`
