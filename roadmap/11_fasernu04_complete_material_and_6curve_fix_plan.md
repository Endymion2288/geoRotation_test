# Stage 15 Engineering Blueprint: Complete `FASERNU-04` ACTS Material Map, Zero-Aliasing 2D `G4Navigator` CRLB & 6-Curve Gluckstern–Billoir Closure

- **Status**: Frozen Engineering & Experimental Blueprint (Phase 2 Architecture Sign-Off)
- **Author**: `architect-s15` (`gemini-4-neon-xhigh`), synthesizing read-only reconnaissance (`#325`, `#326`), physics/ACTS synthesis (`#328`), and direct disk inspection of `/tmp/stage14_4st_fix_wt`, `FaserActsGeometry`, `FaserSCT_GeoModel`, `libAtlasGeant4Lib.so`, `FaserSiHit.h`, `stage13_crlb_engine.cpp`, `stage13_gun_reduce.cpp`, `stage13_dump_geometry_material.py`, `stage13_muon_gun_runner.py`, and `analytical_eloss_transport.json`.
- **Date**: 2026-12-10
- **Primary Objective**:
  1. Complete the `FASERNU-04` ACTS surface material map (**24 non-zero surfaces**: 12 chimera-free `G4Navigator` `60×120` SCT/IFT layers with `2×0.4 mm` CFRP + intra-station air, 5 Veto/Pb, 2 staggered Trigger plates with `4 mm` overlap, 2 Dipole0 windows, and 3 Dipole bore Air discs) in an isolated Calypso overlay (`exp/stage15-fasernu04-material`), closing `L2a_ACTS/L2a_G4` from `0.71–0.77` → `0.93–0.94` (`10–25 GeV`) and real Calypso `pull_qop` from `1.21/1.29` → `~1.03–1.05`.
  2. Eliminate **Anomaly 1** (`3ST Rotated < 3ST Bound` at `15–40 GeV`) via fine `121×121` (`2.0 mm`) 2D `G4Navigator` raytracing (0% Voronoi `x=0` aliasing) + exact Newton–Raphson Gaussian-scale-mixture **`mixIQR68`** (matching empirical `IQR68/2` 1-to-1) + `I4` Pb energy-loss straggling process noise in `5×5` Billoir/GBL.
  3. Resolve **Anomaly 2** (`4ST 10 GeV` jump `1.88% → 1.32%`) by anchoring the primary 6-curve hero figure on lever-arm-equivalent **`Full-Station Good95`** (`3ST`: `S1&S2&S3`, `4ST`: `IFT&S1&S2&S3`) while publishing the full `Inclusive Good95` & `10 GeV` Lorentz-bore truncation / Pb-straggling breakdown openly.

---

## 0. Frozen Anchors, Isolated Worktree & Direct Pre-Build Verifications

### 0.1 Frozen Read-Only Anchors vs Stage 15 Isolated Paths

| Component | Exact Path / Commit / Policy | Status |
| --- | --- | --- |
| **Frozen Tier-3 Base (`17d5d485`)** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run` (`HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`, worktree `/tmp/sazhang_mr_wt`, Athena `24.0.41`, `x86_64-el9-gcc13-opt`, ACTS `v32.0.2`) | **100% READ-ONLY** |
| **Frozen Historical & Stage 14 Maps** | CVMFS `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json`, bundled `material-maps-alma9-rotated-rowmajor.json.gz`, Stage 14 `material-maps-alma9-4st-fixed*.json.gz` | **100% UNTOUCHED** |
| **Frozen Stage 14 Overlay & Worktree** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/builds/exp_stage14_4st_fix/run`; `/tmp/stage14_4st_fix_wt` (`HEAD = 17d5d485`, dirty diff **byte-identical** to `patches/stage14_4st_fix_17d5d485.patch`, verified via `diff -u` exit `0`) | **100% READ-ONLY** |
| **Stage 15 Isolated Calypso Worktree** | `/tmp/stage15_mat_fix_wt` (`exp/stage15-fasernu04-material`, branched cleanly from `17d5d485` + `git apply patches/stage14_4st_fix_17d5d485.patch` + copied Stage 14 `data/material-maps-alma9-4st-fixed*.json.gz` for 3-way A/B control) | Reproducible isolated wt |
| **Stage 15 Build, Proxy & Overlay** | Clean RAM symlink proxy `/dev/shm/stage15_base_run_proxy` → build `/dev/shm/stage15_mat_fix_bld` → install `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/builds/exp_stage15_fasernu04_material/run` | Chained after Tier-3 `setup.sh` |
| **Stage 15 Reusable Patch** | `/eos/home-x/xcheng/FASER/geoRotation_test/patches/stage15_fasernu04_material_17d5d485.patch` (`git diff 17d5d485`) | Cumulative over `17d5d485` |
| **Stage 15 EOS Results & AFS Condor** | EOS: `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/`; AFS: `~/condor/geoRotation_test/stage15_fasernu04_material/` | AFS `< 5 MB`, zero `/eos/` in `.sub` |

### 0.2 Direct Pre-Build Technical Verifications (Zero Surprises)

1. **`SCT_DetectorFactory` Station Uniformity (`SCT_DetectorFactory.cxx:146-167`, `SCT_Station.cxx:71-143`)**:
   - One `SCT_Wrapping` (`0.4 mm` CFRP front/back at `z_local = ±[47.00, 47.40] mm`) and one `SCT_Station` (`Plane#0 = m_upstreamPlane`, `Plane#1 = m_centralPlane`, `Plane#2 = m_downstreamPlane`, `m_layerPitch = 31.5 mm`, envelope depth `94.80 + m_safety = 94.81 mm`) are instantiated identically for all 4 stations (`Interface`, `StationA`, `StationB`, `StationC`). Still, `M0a` raytraces all 4 stations explicitly (`< 15 s` CPU) and asserts IFT vs S1–S3 parity (`max |Δ(t/X0)| < 1e-6`, automatically capturing any alignment shift if present).
2. **Dynamic Geant4 Singleton Sharing (`libAtlasGeant4Lib.so`)**:
   - Verified via `nm -DC`: `/cvmfs/atlas.cern.ch/repo/sw/software/24.0/Athena/24.0.41/InstallArea/x86_64-el9-gcc13-opt/lib/libAtlasGeant4Lib.so` exports `G4TransportationManager::GetTransportationManager()`, `G4Navigator::LocateGlobalPointAndSetup(...)`, and `G4Navigator::ComputeStep(...)`, while `AthenaExternals` ships headers under `.../include/Geant4` and static `libG4*.a`. Compiling `M0a`'s inline helper against `-lAtlasGeant4Lib` (never `libG4*.a`) shares Athena's live Geant4 world with **zero** Calypso simulation C++ patch!
3. **`ACTS v32.0.2` `"Volumes"` No-Op & `buildDipoleVolume` ProtoLayer Proof (`#325`, `#328`)**:
   - `CombinatorialKalmanFilter.hpp:1142` and `KalmanFitter.hpp:860` only query `surface->surfaceMaterial() != nullptr` (zero `volumeMaterial()` calls). Hence Dipole Air and Windows MUST sit on navigated `ISurfaceMaterial` `DiscSurface`s (`vol=16,17,18,26,28|lay=2|sen=1`).
   - Verified live in `libActsCore.so`: `Acts::ProtoLayer(gctx, {centerDisc})` yields `pl.range == 0.0`, `pl.medium == zpos` in both rotated (`binX`) and unrotated (`binZ`) frames, so existing Stage 14 `CuboidVolumeBuilder::buildLayer` (`L87-106`) assigns `thickness = 0.36, 1498.0, 2.7, 998.0 mm` with **zero functional edits to `CuboidVolumeBuilder.cxx`** and `layerThickness > 1.5 * distToCenter` satisfied on all 12 passive volumes.
4. **Trigger Staggered `y_F` Centers (`FaserActsLayerBuilder.cxx:471,504-506`)**:
   - `vol=20` (`TriggerStationA_4`, Plate#1) has `transformCenter = (0, +93.0, -36.65) mm`, `xhl=200, yhl=100` (`y_F ∈ [-7, +193]`); `vol=23` (`TriggerStationA_1`, Plate#0) has `transformCenter = (0, -103.0, -21.75) mm`, `xhl=200, yhl=100` (`y_F ∈ [-203, -3]`). Their JSON `binUtility.transform.translation` MUST carry `y_F = +93.0 / -103.0 mm` (`rotated: [-36.65, +93.0, 0]` / `[-21.75, -103.0, 0]`).
5. **`FaserSiHit` & `p_g4_s1_GeV` Honesty (`FaserSiHit.h:128-137`, `stage13_gun_reduce.cpp:1692-1740`, `AGENTS.md`)**:
   - Direct inspection of `FaserSiHit.h` confirms `FaserSiHit` stores only `(stX..enZ, energyLoss, meanTime, HepMcParticleLink, ID)` — **no** local Geant4 step momentum. `SiHit->particleLink()->momentum()` (`siHitParticleP`) is the HepMC production momentum `p0_GeV` and MUST NOT be written into `p_g4_s1_GeV` (`AGENTS.md`). Therefore `stage13_gun_reduce.cpp` stays **unchanged** (`p_g4_s1_GeV = NaN` on 4-ST gun, avoiding any production G4 stepping patch), while `rot_3st_fwd_paired` + `analytical_eloss_transport.json` provide the exact $\Delta p(\text{IFT}\to\text{S1})$ cross-check, and `compact.root` ALREADY stores `wafer_vol_vec` (`2, 25, 27, 29`) enabling exact `Full-Station Good95` selection with zero schema change.

---

## 1. Module `M0a`: Live Geant4 `FASERNU-04` 2D `G4Navigator` Raytracer

**Deliverable**: `scripts/probe_stage15_g4_2d_material.py` (modeled directly on `stage13_dump_geometry_material.py`'s `PyAthena.Alg` + inline `g++ -O3 -shared -fPIC` + `ctypes.CDLL` pattern; runs 1 event against frozen Tier-3 `feat_georotation_tracking_mr/run` in `< 95 s` total wall-clock, `< 15 s` raytracing CPU).

### 1.1 Athena Configuration, Inline C++ Helper & Exact Material Averaging
- Flags identical to `scripts/probe_full_g4_material.py`: `FASERNU-04`, `OFLCOND-FASER-05`, `OFLP200`, `FULL_DETECTORS` (`Emulsion, Veto, Trigger, Preshower, VetoNu, FaserSCT, Ecal, Dipole, Trench`), `flags.Concurrency.NumThreads = 0`, `flags.Sim.ReleaseGeoModel = False`, `flags.Sim.PhysicsList = "FTFP_BERT"`, 1 muon gun event (`G4FaserAlg.cxx` retains `WorldVolume` until process exit).
- Schedule `G4FaserAlgBasicCfg(flags)` followed by `Stage15G4MaterialProbeAlg(PyAthena.Alg)` in `AthAlgSeq`. Inside `execute()`, call `libstage15_g4_2d_probe.so` (compiled dynamically with `-I${AthenaExternals}/include/Geant4 -L${Athena}/lib -lAtlasGeant4Lib`, zero static `libG4*.a`), which grabs `G4TransportationManager::GetTransportationManager()->GetNavigatorForTracking()->GetWorldVolume()` and steps a fresh local `G4Navigator` along `+z_F` with exact `eps = 1e-6 mm` boundary tie-break (matching `patches/0051_stage11_sct_and_plane_local_truth.patch`).
- **Exact `G4Material → ACTS` Conversion & `3×3` Sub-Ray Cell Averaging**:
  - For each encountered `G4Material* mat`: `X0 = mat->GetRadlen()/mm`, `L0 = mat->GetNuclearInterLength()/mm`, `rho = mat->GetDensity()/(g/cm³)`, `n_tot = Σ(w_e / A_e)`, `Ar = 1 / n_tot`, `Z = Σ((w_e / A_e) Z_e) / n_tot`, `molarRho = (rho × 1e-3) / Ar` [`mol/mm³`].
  - Over the `N_sub = 9` sub-rays (`α, β ∈ {-1/3, 0, +1/3}` midpoint quadrature across each cell `(x_c ± Δx/2, y_c ± Δy/2)`), accumulate moments `M_t = (1/9) Σ dz`, `M_x0 = (1/9) Σ (dz/X0)`, `M_l0 = (1/9) Σ (dz/L0)`, `M_n = (1/9) Σ (dz·molarRho)`, `M_m = (1/9) Σ (dz·molarRho·Ar)`, `M_z = (1/9) Σ (dz·molarRho·Z)`.
  - Emit `[X0_avg = M_t / M_x0, L0_avg = M_t / M_l0, Ar_avg = M_m / M_n, Z_avg = M_z / M_n, molarRho_avg = M_n / M_t, thickness = M_t]` (or `[0, 0, 0, 0, 0, 0]` if `M_t <= 0` or `M_x0 <= 0`). This preserves exact cell-averaged `t/X0`, `t/L0`, `mass/area`, `Z`, and `Ar` identically to `Acts::MaterialSlab::averageLayers`!

### 1.2 Frozen Schemas of the Two `M0a` Output Artifacts (EOS `stage15_fasernu04_material/geometry/`)

1. **`g4_fasernu04_sct_60x120.json.gz`** (Exact SCT/IFT `60×120` ACTS Input Grid):
   - Exact `material-maps-alma9.json` grid: `n_x = 60`, `x_F ∈ [-122.87999725341797, +122.87999725341797] mm` (`Δx = 4.096 mm`); `n_y = 120`, `y_F ∈ [-126.08999633789062, +126.08999633789062] mm` (`Δy = 2.1015 mm`).
   - Stations: `vol ∈ {"2": -1860.15, "25": 47.40, "27": 1237.40, "29": 2427.40}`. Contiguous local plane windows: `lay=2: [-50.0, -15.75]`, `lay=4: [-15.75, +15.75]`, `lay=6: [+15.75, +50.0] mm`.
   - **Strict `SCT::Station` Mask (0% NdFeB Yoke Spillover)**: For every G4 step, walk the `G4TouchableHistory` ancestry (`depth = 0..GetHistoryDepth()`); accept step **iff** any ancestor logical-volume name starts with `"SCT::"`. Non-`SCT::` world air (`|z_local| ∈ [47.405, 50.0]`) and any external dipole/yoke volume are strictly skipped so inter-station air belongs 100% to `vol=17, 26, 28` with **zero double-counting** and **0% yoke chimera**!
   - Frozen top-level JSON keys: `schema_version (1)`, `geometry ("FASERNU-04")`, `conditions ("OFLCOND-FASER-05")`, `frame ("physical_faser_F_mm")`, `subrays_per_cell (9)`, `binning {x_min_mm, x_max_mm, n_x, y_min_mm, y_max_mm, n_y}`, `plane_windows_z_local_mm {"2": [-50.0, -15.75], "4": [-15.75, 15.75], "6": [15.75, 50.0]}`, `materials_catalog`, `stations {"2"|"25"|"27"|"29": {"z_center_mm": float, "layers": {"2"|"4"|"6": [[ [X0,L0,Ar,Z,mRho,t], ... ] x 120 rows x 60 cols]}}}`, `station_parity_max_abs_diff_tx0`.
2. **`g4_fasernu04_2d_raytrace.json.gz`** (Fine `121×121` 2D Interval Map for `stage13_crlb_engine.cpp`):
   - Regular grid `x_F, y_F ∈ [-120.0, +120.0] mm` with `2.0 mm` pitch (`nx = ny = 121`, `14,641` rays — cleanly resolving the `2.2 mm` `x=0` Si overlap, `4.0 mm` `y∈[-7,-3]` Trigger overlap, and `x≈±50.5 mm` hybrid edge with **0% Voronoi aliasing**).
   - Contiguous blocks spanning `z_F ∈ [-1915.0, +2480.0] mm` (matching `G4MaterialModel::classifyBlock` 1-to-1, zero gaps/overlaps):
     `B0_IFT [-1915.0, -1805.0]` (split into `B0_IFT_core` non-Air + `B0_IFT_air`), `B1_VetoPb [-1805.0, -1580.0]`, `B2_Dip0Trig [-1580.0, 0.0]`, `B3_S1 [0.0, 95.0]` (`core` + `air`), `B4_Dip1Air [95.0, 1190.0]`, `B5_S2 [1190.0, 1285.0]` (`core` + `air`), `B6_Dip2Air [1285.0, 2380.0]`, `B7_S3 [2380.0, 2480.0]` (`core` + `air`).
   - Frozen top-level JSON keys: `schema_version (2)`, `geometry`, `conditions`, `frame`, `grid_2d {x_min_mm: -120.0, x_max_mm: 120.0, nx: 121, y_min_mm: -120.0, y_max_mm: 120.0, ny: 121, pitch_mm: 2.0}`, `blocks_definition [...]`, `blocks_tx0 {<block_key>: [14641 floats in iy*nx+ix order]}`, `axis_z_profile` (at clean `(25.0, 0.0)`), `axis_z_profile_x0` (at `(0.0, 0.0)`), `materials_catalog` (`< 1.5 MB` gzipped!).

---

## 2. Module `M0b`: Complete `FASERNU-04` ACTS C++, Material Map & `G-M1` Verification

### 2.1 Exact Calypso C++ Changes (`exp/stage15-fasernu04-material` over Stage 14)

1. **`Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx` (`buildDipoleVolume`, L347–437)**:
   - Unify hollow-bore magnet yokes (`vol=17, 26, 28`, `rmin = 100 mm`) and solid dipole windows (`vol=16, 18`, `rmin = 0, rmax = 101 mm`) with `buildScintVolume`'s `centerBoundary` + `{inner, outer}` approach pattern (**zero volume renumbering; all 28 child volume IDs invariant**):
     ```cpp
     const double rEffMax = (rmin >= 99.0 * 1_mm) ? rmin : rmax;
     Transform3 transformOuter(Translation3(0., 0., (zpos + zhalflength - 0.001) * 1_mm));
     // Apply faserToActsTransform() to surfacecfg.position, transformCenter/Inner/Outer when rotated.
     auto centerBoundary = Acts::Surface::makeShared<Acts::DiscSurface>(transformCenter, 0.0, rEffMax);
     auto innerBoundary  = Acts::Surface::makeShared<Acts::DiscSurface>(transformInner,  0.0, rEffMax);
     auto outerBoundary  = Acts::Surface::makeShared<Acts::DiscSurface>(transformOuter,  0.0, rEffMax);
     Acts::BinUtility materialBinUtil(2, -rEffMax, rEffMax, Acts::open, Acts::binX);
     materialBinUtil += Acts::BinUtility(2, -rEffMax, rEffMax, Acts::open, Acts::binY, transformCenter);
     centerBoundary->assignSurfaceMaterial(std::make_shared<const Acts::ProtoSurfaceMaterial>(materialBinUtil));
     layercfg.surfaces = {centerBoundary};
     std::vector<std::shared_ptr<const Acts::Surface>> aSurfaces = {innerBoundary, outerBoundary};
     layercfg.approachDescriptor = new Acts::GenericApproachDescriptor(aSurfaces);
     ```
   - `CuboidVolumeBuilder.cxx`: **zero functional edits required** (`buildLayer` L87–106 already assigns `halfThick = zhl - min(1_mm, 0.1*zhl)` to any centered zero-range single-surface passive layer, giving `layerThickness = 0.36, 1498.0, 2.7, 998.0 mm`; update comment at L92–97 only).
2. **`Tracking/Acts/FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.cxx` (L61–232)**:
   - Expand `requiredPassiveMaterialVols` from `{4, 7, 9, 11, 14}` to all **12 passive material volumes**: `{4, 7, 9, 11, 14, 16, 17, 18, 20, 23, 26, 28}`.
   - Retain forward/backward `compatibleSurfaces` path-length assertions on all 12 volumes, AND add an out-of-bore radial clip assertion on dipole bore discs (`vol ∈ {17, 26, 28}`): fire along `dirFwd` from `innerApproachSurface->center(gctx) + Acts::Vector3(0., 105.0 * Acts::UnitConstants::mm, 0.)` (valid in BOTH frames since `y_A ≡ y_F`!) and assert `0` hits on `centerSurface` (`DiscBounds(0, 100)` clips outside bore!).
   - Passes **100%** on `FASERNU-03` in BOTH `FaserActsGeometryBoundary_test` (rotated) and `FaserActsGeometryBoundaryUnrotated_test` (unrotated) because `FASERNU-03` shares identical child volume IDs `vol=2..29` (`#328` §1e).
3. **Backward-Compatible 3-Profile Config & CLI (`FaserActsGeometryConfigFlags.py`, `RotatedMaterialMap.py`, `ActsGeometryConfig.py`, `faser_reco.py`, `test_rotated_material_map.py`)**:
   - `FaserActsGeometryConfigFlags.py`: keep `GeometryRotation=True` & `UseFixed4StMaterialMap=True`; add `fgf.addFlag("TrackingGeometry.UseCompleteFASERNU04MaterialMap", True)`.
   - `RotatedMaterialMap.py`: add `_COMPLETE_FASERNU04_{ROTATED,UNROTATED}_CANDIDATES` (`material-maps-fasernu04-complete-rotated-rowmajor.json[.gz]` / `material-maps-fasernu04-complete.json[.gz]`) and `completeFASERNU04MaterialMapPath(geometry_rotation, material_source="", require_exists=False)` using identical `CALIBPATH`/`DATAPATH`/`PathResolver.FindCalibFile`/package-`data/` priority and env overrides (`FASER_ACTS_MATERIAL_MAP` / `FASER_ACTS_UNROTATED_MATERIAL_MAP`). Leave `rotatedMaterialMapPath()` and `fixed4StMaterialMapPath()` untouched.
   - `ActsGeometryConfig.py`: read `use_complete = configFlags.TrackingGeometry.UseCompleteFASERNU04MaterialMap` (default `False` when flag absent so existing Stage 14 `_DummyFlags` unit tests stay green!). Exact 3-profile dispatch for `RotatedInput` / `UnrotatedInput`:

     | `UseCompleteFASERNU04` | `UseFixed4St` | `GeometryRotation=True` (`RotatedInput`) | `GeometryRotation=False` (`UnrotatedInput`) |
     | :---: | :---: | --- | --- |
     | `True` | any | `material-maps-fasernu04-complete-rotated-rowmajor.json.gz` | `material-maps-fasernu04-complete.json.gz` |
     | `False` | `True` | `material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz` | `material-maps-alma9-4st-fixed.json.gz` |
     | `False` | `False` | `material-maps-alma9-rotated-rowmajor.json.gz` | CVMFS `material-maps-alma9.json` |

     Emit `"use_complete_fasernu04_material_map"` and `"material_map_profile"` in `FASER_EFFECTIVE_CONFIG_JSON`.
   - `faser_reco.py`: add `--useCompleteFASERNU04MaterialMap / --no-useCompleteFASERNU04MaterialMap` (default `True`), setting `MaterialSource = "UnrotatedInput"` in unrotated mode when either complete or fixed-4st flag is enabled.
   - `test_rotated_material_map.py`: preserve all existing tests; add Stage 15 tests asserting all **24 non-zero surfaces**, exact Trigger staggered translations, exact Dipole windows/Air slabs, `0` chimeras (`max t/X0 < 0.25` on all 12 SCT surfaces), and 3-profile dispatch.

### 2.2 Exact Complete 24-Surface Inventory (`scripts/generate_stage15_material_maps.py`)

Consumes `M0a`'s `g4_fasernu04_sct_60x120.json.gz` (plus frozen `material-maps-alma9.json` strictly for exact SCT `binUtility` transforms/header) and writes matched pairs to `stage15_fasernu04_material/material_maps/material-maps-fasernu04-complete{,-rotated-rowmajor}.json[.gz]` and worktree `Tracking/Acts/FaserActsGeometry/data/*.json.gz` (`atlas_install_data(data/*.json.gz)` installs automatically; `Volumes.entries = []`):

| # | GID (`vol\|lay\|app\|sen`) | Component (`FASERNU-04`) | Unrot `t_F` [mm] | Bounds / Bins | Slab `[X0, L0, Ar, Z, mRho]` + `t` [mm] | `t/X0` |
| --- | --- | --- | :---: | :---: | --- | ---: |
| 1–3 | `2\|{2,4,6}\|1\|0` | `Station_0` IFT P0–P2 | `[0, 0, -1885.11/-1853.61/-1822.11]` | `±122.88×±126.09`, `60×120` | Live `G4Navigator` `3×3` avg (`Si+Base+Hyb+Frame+CFRP+Air`, `0` yoke) | `0.0219` sum (`@25,0`) |
| 4, 5 | `{4,7}\|2\|0\|1` | `VetoStationA_{1,4}` | `[0, 0, -1790.40/-1768.90]` | `±150×±150`, `2×2` | `[360.4688, 674.2447, 6.8387, 3.6553, 1.625204e-4]`, `21.0` | `0.058257` ea |
| 6 | `9\|2\|0\|1` | `VetoRadiator` (Pb) | `[0, 0, -1694.65]` | `±200×±175`, `2×2` | `[5.611801, 182.4715, 207.19, 82.0, 5.478064e-5]`, `100.0` | `17.819590` |
| 7, 8 | `{11,14}\|2\|0\|1` | `VetoStationB_{1,4}` | `[0, 0, -1620.40/-1598.90]` | `±150×±150`, `2×2` | `[360.4688, 674.2447, 6.8387, 3.6553, 1.625204e-4]`, `21.0` | `0.058257` ea |
| 9 | `16\|2\|0\|1` | `Dipole0` UpCFRP (`Disc`) | `[0, 0, -1565.50]` | `r≤101` (`±101`, `2×2`) | `[238.5327, 440.2602, 9.8489, 5.0233, 1.807307e-4]`, `0.40` | `0.001677` |
| 10 | `17\|2\|0\|1` | `LongDipole` Air (`Disc`) | `[0, 0, -815.30]` | `r≤100` (`±100`, `2×2`) | `[301519.53, 704079.87, 14.4038, 7.1958, 8.428361e-8]`, `1561.2` | `0.005178` |
| 11 | `18\|2\|0\|1` | `Dipole0` DnPoly (`Disc`) | `[0, 0, -63.80]` | `r≤101` (`±101`, `2×2`) | `[424.3499, 706.1600, 6.5096, 3.5000, 1.585355e-4]`, `3.00` | `0.007070` |
| 12 | `20\|2\|0\|1` | `TriggerStationA_4` P#1 | **`[0, +93.0, -36.65]`** | `±200×±100`, `2×2` | `[316.5366, 652.4709, 7.4125, 3.9215, 1.596817e-4]`, `11.0` | `0.034751` |
| 13 | `23\|2\|0\|1` | `TriggerStationA_1` P#0 | **`[0, -103.0, -21.75]`** | `±200×±100`, `2×2` | `[316.5366, 652.4709, 7.4125, 3.9215, 1.596817e-4]`, `11.0` | `0.034751` |
| 14–16 | `25\|{2,4,6}\|1\|0` | `Station_1` S1 P0–P2 | `[0, 0, 9.36/40.86/72.36]` | `±122.88×±126.09`, `60×120` | Live `G4Navigator` `3×3` avg (**Trig leak & yoke stripped!**) | `0.0219` sum (`@25,0`) |
| 17 | `26\|2\|0\|1` | `ShortDipole_1` Air (`Disc`) | `[0, 0, +637.40]` | `r≤100` (`±100`, `2×2`) | `G4_AIR`, `t = 1095.19 mm` (`[94.81..1190.00]`) | `0.003632` |
| 18–20 | `27\|{2,4,6}\|1\|0` | `Station_2` S2 P0–P2 | `[0, 0, 1199.36/1230.86/1262.36]` | `±122.88×±126.09`, `60×120` | Live `G4Navigator` `3×3` avg (**`51 X0` yoke stripped!**) | `0.0219` sum (`@25,0`) |
| 21 | `28\|2\|0\|1` | `ShortDipole_2` Air (`Disc`) | `[0, 0, +1837.40]` | `r≤100` (`±100`, `2×2`) | `G4_AIR`, `t = 1095.19 mm` (`[1284.81..2380.00]`) | `0.003632` |
| 22–24 | `29\|{2,4,6}\|1\|0` | `Station_3` S3 P0–P2 | `[0, 0, 2389.36/2420.86/2452.36]` | `±122.88×±126.09`, `60×120` | Live `G4Navigator` `3×3` avg (**`5.4 X0` `l=2` ring stripped!**) | `0.0219` sum (`@25,0`) |

- **Exact budget closure vs Geant4 `FASERNU-04`**: `I4 = 18.052620` vs `18.05274 X0` (`0.0007%`); `I5` (incl. S1 front CFRP) `= 0.050353` vs `0.05038 X0` (`0.05%`), `4 mm` Trigger overlap `y∈[-7,-3]` `= 0.085104` vs `0.08513 X0` (`0.03%`); `S1..S3` clean `(25,0)` `= 0.07305` vs `0.07309 X0` (`0.05%`); rotated map via exact row-major $R_{F\to A}$ (`max local diff < 1e-11 mm` over 4,096 pts/surface).

### 2.3 Extended `G-M1` Native ACTS Verification (`scripts/stage13_dump_geometry_material.py`)
- Add `--complete-fasernu04` mode expanding `EXPECTED_PASSIVE_SURFACES` from 5 → all **12 passive surfaces** (`vol ∈ {4,7,9,11,14, 16,17,18, 20,23, 26,28}, lay=2, sen=1`), total **24 non-zero surfaces × 25 test pts = 600 native checks per frame (1,200 total across rotated & unrotated!)**.
- Add native `surface->isOnSurface(gctx, pos_active, dir_active, Acts::BoundaryCheck(true))` bounds probes inside the inline C++ dumper verifying:
  - Trigger `vol=20`: inside at `(0, +93)` & `(0, -5)` (overlap), **outside** at `(0, -50)`.
  - Trigger `vol=23`: inside at `(0, -103)` & `(0, -5)` (overlap), **outside** at `(0, +50)`.
  - Dipole bore `vol=17, 26, 28`: inside at `(0, 0)` & `(95, 0)`, **outside** at `(105, 0)`.
  - Dipole windows `vol=16, 18`: inside at `(0, 0)` & `(95, 0)`, **outside** at `(105, 0)`.
- Assert `0` `Acts::LayerArrayCreator` overlap errors, `max |t/X0_native - t/X0_json| < 1e-6`, `0` bin mismatches, `0.0` rotated-vs-unrotated slab difference, exact Pb `17.819590 X0`, and `0` yoke chimeras (`max t/X0 < 0.25` across all 12 SCT surfaces).

### 2.4 Isolated Worktree Setup & Build Procedure (`G-BLD`)
```bash
# 1. Clean isolated worktree from frozen 17d5d485 + Stage 14 cumulative patch + Stage 14 data maps
git -C /eos/home-x/xcheng/FASER/calypso worktree add -b exp/stage15-fasernu04-material \
  /tmp/stage15_mat_fix_wt 17d5d485789c67ff384141cfd1882231fce3e28f
git -C /tmp/stage15_mat_fix_wt apply /eos/home-x/xcheng/FASER/geoRotation_test/patches/stage14_4st_fix_17d5d485.patch
cp /eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/material_maps/material-maps-alma9-4st-fixed*.json.gz \
   /tmp/stage15_mat_fix_wt/Tracking/Acts/FaserActsGeometry/data/

# 2. Clean RAM symlink proxy of frozen Tier-3 run/ (keeps frozen EOS dir 100% untouched & fast CMake stat)
rm -rf /dev/shm/stage15_base_run_proxy && mkdir -p /dev/shm/stage15_base_run_proxy
ln -s /eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run/* \
      /dev/shm/stage15_base_run_proxy/

# 3. Build 4-pkg overlay (~3 min cold) & verify all 12 CTests against REAL frozen Tier-3 base (LD_LIBRARY_PATH_HAS_PROXY=0!)
/eos/home-x/xcheng/FASER/geoRotation_test/scripts/verify_atomic_commit.sh \
  --source-dir /tmp/stage15_mat_fix_wt --base-run /dev/shm/stage15_base_run_proxy \
  --base-ref 17d5d485789c67ff384141cfd1882231fce3e28f --build-dir /dev/shm/stage15_mat_fix_bld \
  --install-prefix /eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/builds/exp_stage15_fasernu04_material/run \
  --packages Tracking/Acts/FaserActsGeometry,Tracking/Acts/FaserActsKalmanFilter,PhysicsAnalysis/NtupleDumper,Control/CalypsoExample/Reconstruction \
  -j 12 --component-check --ctest-all --allow-dirty
# Re-run `ctest --output-on-failure` sourcing real frozen EOS Tier-3 setup.sh + Stage 15 overlay setup.sh!
git -C /tmp/stage15_mat_fix_wt diff 17d5d485789c67ff384141cfd1882231fce3e28f \
  > /eos/home-x/xcheng/FASER/geoRotation_test/patches/stage15_fasernu04_material_17d5d485.patch
```

---

## 3. Module `M1`: CRLB Engine Upgrades (`analysis/stage13_crlb_engine.cpp`)

Compile to `stage15_fasernu04_material/bin/stage15_crlb_engine` (all Stage 13/14 `--self-test` & CLI flags remain 100% backward compatible). Four surgical upgrades:

1. **Strict Passive Surface Bounds Enforcement (`ActsSurfaceLayer`, L1172–1340)**:
   - Add `bool isDisc{false}` (`true` for passive `vol ∈ {16, 17, 18, 26, 28}` with `rMax = maxX`).
   - Inside `lookupTOverX0(xF, yF, zF)`: after computing `(locX, locY) = R^T (r_global - t)`, for `isPassive`:
     - If `isDisc`: return `0.0` whenever `std::hypot(locX, locY) > maxX` (`r > 100/101 mm`).
     - Else (`PlaneSurface`, e.g. Trigger `vol=20, 23` & Veto/Pb `vol=4,7,9,11,14`): return `0.0` whenever `locX < minX || locX > maxX || locY < minY || locY > maxY`.
   - Eliminates clamping `y = -50 mm` onto `vol=20` (`y ∈ [-7, +193]`), reproducing the exact `4 mm` Trigger overlap (`y ∈ [-7, -3]`) with zero double-counting!
2. **Fine 2D `G4MaterialModel` Evaluated at Local RK4 `(x(z), y(z))` (`L1368–1557`)**:
   - Auto-detect `schema_version >= 2` (`grid_2d` in `g4_fasernu04_2d_raytrace.json[.gz]`, supporting `.json.gz` transparently via `zlib` or pre-decompressed `.json`) while retaining the legacy 25-ray `g4_material_raytrace.json` loader so all Stage 13/14 tests stay green.
   - For each block slice `sl` along the trajectory, evaluate the 2D grid cell `ix = clamp(floor((x_sl - xMin)/pitch), 0, nx-1)`, `iy = clamp(floor((y_sl - yMin)/pitch), 0, ny-1)` in **O(1)** at the **local nominal RK4 position `(x(z_sl), y(z_sl))`** (computed via `propagateRK4MultiZ` identically to `buildActsScatterers`!), fixing BOTH the `5.7–6.5 pp` 25-ray Voronoi `x=0` aliasing bug AND the `10 GeV` straight-gun `(x0, y0)` bend mismatch!
   - For `4st_full_bore_r85` at `10 GeV`, add a bore-acceptance guard (`4st_in_bore_r85` or `require_in_bore` filter for rays staying inside `r(z) <= 100 mm` at `Dipole0..S3`) alongside full-disk grids so bent-out-of-bore rays never hit outer edge bins unphysically.
3. **Exact Newton–Raphson `mixIQR68` Aggregator (Grid & Per-Track)**:
   - Implement `double computeGaussianMixtureIQR68(const std::vector<double>& sigmas)`:
     - Solves $G(q) = \frac{1}{N}\sum_{i=1}^N \operatorname{erf}(q / (\sqrt{2}\,\sigma_i)) - \operatorname{erf}(1/\sqrt{2}) = 0$ (`target = 0.6826894921370859`) via bracketed Newton–Raphson (`[min(σ), max(σ)]`, `q_0 = median(σ_i)`, $G'(q) = \frac{1}{N}\sum \sqrt{2/\pi}\sigma_i^{-1} e^{-q^2/(2\sigma_i^2)} > 0$), converging to `|G(q)| < 1e-13` in 4–6 iterations (`< 0.005 ms`).
   - In `runGridMode` (default `--n-vogel-rays 400`, `--aperture-stat mix_iqr68` for Stage 15, `--aperture-stat rms` for legacy): store per-ray `delta` vectors in `AggPoint` and emit `*_mix_iqr68`, `*_median`, `*_mean`, and `*_rms` for ALL 8 estimators (`L2a_ACTS`, `L2a_G4`, `L2b_global_{ACTS,G4}`, `L2b_width_{ACTS,G4}`, `L2b_sandwich_{ACTS,G4}`) across all ray sets, plus both `aperture` (`mixIQR68`) and `aperture_rms` (`RMS`) blocks.
   - In `runPerTrackMode`: emit summary JSON sidecar (or compute directly in `stage15_analyze.py` using identical Newton–Raphson) reporting exact `per_track_mix_iqr68` alongside `median`, `mean`, and `rms`.
4. **Upstream `I4` Pb Energy-Loss Straggling Process Noise in `5×5` Billoir & Sparse GBL**:
   - In 4-station fits (`zMinMeas < z_Pb = -1694.65 mm < zMaxMeas` and `includePb`, disabled via `--no-eloss-straggling`), inject scalar curvature process noise $\delta\kappa_{\text{eloss}} \sim \mathcal{N}(0, \sigma_{\kappa,\text{eloss}}^2)$ at $z_{\text{Pb}} = -1694.65\text{ mm}$:
     - **`L2a_ACTS`** (exact ACTS `v32.0.2` KF covariance benchmark): `σ_E/p = 0.00117 × (10.0 / pGeV)` → `σ_κ_ACTS = 0.0117 / (pGeV * pGeV)` [`GeV⁻¹`], verified live in `libActsCore.so` (`#328` §3b).
     - **`L2a_G4` / `L2b_*_G4`** (true G4 physical bound): log-log interpolated `analytical_eloss_transport.json` `by_interval["I4"]["full_iqr68_GeV"]` (`σ_strag/p` at `10, 15, 25, 40, 60, 100, 150, 300, 500, 1000, 2000, 3000–5000 GeV` = `0.3094%, 0.2362%, 0.1693%, 0.1307%, 0.1087%, 0.0930%, 0.0856%, 0.0794%, 0.0775%, 0.0774%, 0.0784%, 0.0784%`), giving `σ_κ_G4 = (σ_strag / p) / p` [`GeV⁻¹`].
   - Compute exact downstream curvature response vector $j_\kappa \in \mathbb{R}^M$: `j_κ[i] = 0` for `z_i <= z_Pb`; for `z_i > z_Pb`, propagate `±δκ` from nominal RK4 state at `z_Pb` via `propagateRK4MultiZ` and project onto `(phiAxisX, phiAxisY)` (exact even with Dipole0 fringe fields at IFT, and identically `0` on 3-ST!).
   - **Dense Billoir**: rank-1 update $V_{\text{total}} = R + J Q_{\text{MS}} J^T + \sigma_{\kappa,\text{eloss}}^2 \, j_\kappa j_\kappa^T$.
   - **Sparse GBL**: augment information matrix $I_{\text{GBL}}$ to $(5 + 2K + 1) \times (5 + 2K + 1)$ appending column $j_\kappa$ with diagonal prior precision $1/\sigma_{\kappa,\text{eloss}}^2$ (`H^T R^-1 j_κ`, `J^T R^-1 j_κ`, `j_κ^T R^-1 j_κ + σ_κ^-2`).
   - **Self-Test Closure**: assert `maxRelDiffMat5(covBilloir, covGBL) < 1e-10` WITH `I4` straggling enabled, Trigger `4 mm` overlap & bounds clipping, Dipole `r=100` clip, `mixIQR68` vs 2M MC `< 1e-4`, and `L2a_ACTS / L2a_G4 ∈ [0.92, 1.00]` across `10–5000 GeV`!

---

## 4. Modules `M2`–`M3`: HTCondor Production Campaign (`S15-B0`..`S15-B4`)

- **Minimal Runner/Worker Wiring**:
  - `configs/stage13_muon_gun_runner.py`: add optional `--use-complete-fasernu04-material-map` (default `False` so Stage 13/14 remain 100% unchanged). When enabled, set `flags.TrackingGeometry.UseCompleteFASERNU04MaterialMap = True`, assert `"material-maps-fasernu04-complete"` is resolved in `FASER_EFFECTIVE_CONFIG_JSON`, and verify `/proc/self/maps` loads `libFaserActsGeometry*` and `libFaserActsKalmanFilter*` strictly from `exp_stage15_fasernu04_material/run`.
  - `scripts/stage13_gun_worker.sh`: add optional task key `use_complete_fasernu04_material_map` forwarding `--use-complete-fasernu04-material-map` to the runner.
- **Schedd Hygiene (`scripts/submit_stage15_fasernu04_material.py` & `scripts/submit_stage15_wrapup.py`)**:
  - Query live `condor_status -schedd` + `condor_q -totals`, **hard-exclude BOTH `bigbird21.cern.ch` AND `bigbird20.cern.ch`**, write tiny `.sub`/worker/tasks/logs strictly on AFS `~/condor/geoRotation_test/stage15_fasernu04_material/<batch>/` (`should_transfer_files = NO`, **0** `/eos/` paths in `.sub`), delete scratch HITS/RDO/xAOD/PHYS before exit.
  - Seed namespace `STAGE15_SEED_BASE = 1500001`, `STRIDE = 1009` (`(1500001 - 1300001) % 1009 = 218 != 0`, `(1500001 - 1400001) % 1009 = 109 != 0` — mathematically zero seed collision with Stage 13 or Stage 14!), disjoint `global_idx` ranges (`B0: 0..9`, `B1: 100..211`, `B2: 300..439`).
  - Spread `S15-B1`, `S15-B2`, and `S15-B3` across **3 distinct idle 2-digit EL9 bigbird schedds** in parallel!

| Batch | Scope & Grid | Jobs | Events | Flavour / Resources | Schedd & EOS Output (`stage15_fasernu04_material/`) |
| --- | --- | ---: | ---: | --- | --- |
| **`S15-B0` Canary** | `4 × 3st` (`10, 25, 100, 1000 GeV`, `250/job`) + `6 × 4st` (`10, 15, 25, 100, 1000, 5000 GeV`, `250/job`) | `10` | `2,500` | `microcentury` (`1 CPU / 4 GB / 8 GB`) | Best EL9 schedd; `canary/shards/*/compact.root`, `canary_gate_report.json` |
| **`S15-B1` `scan3st`** | Full 14-pt `3ST` (`10–5000 GeV` × `μ±` × `4` shards × `350 evts`; arms `rot_3st_fwd/bwd`, `unrot_3st_fwd` + prior100/10k at `10,100,1000,3500`) | `112` | `39,200` | `longlunch` (`1 CPU / 4 GB / 8 GB`) | Schedd #1; `shards/scan3st/*/compact.root` + `summary.json` (`~75 MB`) |
| **`S15-B2` `scan4st`** | Full 14-pt `4ST` (`--split-high-p`): `{10,15,25}` (`6×350/q`) + `{40..2000}` (`4×350/q`) + `{3500,5000}` (`8×175/q`) (`rot_4st_fwd/bwd`, `rot_3st_fwd_paired`, `unrot_4st_fwd`) | `140` | `43,400` | `longlunch` (`1 CPU / 4 GB / 8 GB`) | Schedd #2; `shards/scan4st/*/compact.root` + `summary.json` (`~85 MB`) |
| **`S15-B3` MC24 `100k`** | Frozen `100116` (`50×1000`) + `100117` (`50×1000`) via `sazhang_val_worker.sh` + `CALYPSO_OVERLAY_RUN` | `100` | `100,000` | `longlunch` (`1 CPU / 4 GB / 8 GB`) | Schedd #3; `mc24_val/shards/mc/{100116,100117}/*/*.json` (`~25 MB`) |
| **`S15-B4` Wrapup** | 1 8-core SSD-staged `LCG_107` job (`n_boot = 10000`, `workers = 8`): `analysis/stage15_analyze.py` + `analysis/stage15_figures.py` | `1` | `82,600` gun + `100k` MC24 | `longlunch` (`8 CPU / 16 GB / 8 GB`) | Best EL9 schedd; `analysis/stage15_summary.json`, `figures/*`, `wrapup_status.json` |

---

## 5. Modules `M4`–`M5`: Analysis Contract & Publication Figure Suite

### 5.1 Statistical Definitions & Frozen `stage15_summary.json` Contract (`analysis/stage15_analyze.py`)
- **Primary Lever-Arm-Equivalent Selection (`Full-Station Good95`)**:
  - `3ST Full-Station Good95`: `is_good95 == 1` AND `wafer_vol_vec` contains `{25, 27, 29}` (`S1 & S2 & S3`, `L = 2.38 m`).
  - `4ST Full-Station Good95`: `is_good95 == 1` AND `wafer_vol_vec` contains `{2, 25, 27, 29}` (`IFT & S1 & S2 & S3`, `L = 4.29 m`).
- **Complete Transparency Retention**: Archive **BOTH** `full_station_good95` (primary for `fig01` & Panel B $\eta$) AND `inclusive_good95` (matching Stage 13/14 tables & MC24 `3+4-ST` fallback) at all 14 energies, plus explicit `10–60 GeV` topology breakdown (`full_4st`, `no_s3`, `no_s1_s2`, `no_ift`), `rot_4st_bwd` comparison, charge-separated biases `b(μ+), b(μ-)`, and outer-bore `r_max ∈ [80, 95] mm` rim resolution (directly demonstrating NdFeB yoke chimera removal!).
- **1-to-1 Panel B CRLB Sanity Ratio**: $\eta(p) \equiv \text{obs\_iqr68}(p) / \text{mixIQR}_{68}(\text{L2b-width, fine-2D G4 + I4 straggling})$ reported on both aperture grid and matched per-track selected ensembles (`per_track_mix_iqr68`), guaranteeing mathematically exact $\eta > 1.00$ everywhere.
- **Frozen `stage15_summary.json` Top-Level Schema** (so `RU-06` and `RU-07` build cleanly in parallel):
  - `metadata` (schema_version, overlay SHA, material map paths, event counts, shard coverage, `0` duplicate `EventKey` proof).
  - `theory` (`crlb_grid_stage15`: 40-pt `p_grid_GeV`, `3st`/`4st_pb`/`4st_no_pb` `aperture_mix_iqr68` & `aperture_rms`, `L2a_ACTS_over_L2a_G4`, `stage14_vs_stage15_reconciliation`).
  - `scan3st_s15_b1` & `scan4st_s15_b2` (14 energies × arms × `{full_station_good95, inclusive_good95}`: `eff`, `iqr68`, `iqr68_ci95`, `pull_iqr68`, `kappa_kf`, `bias_mup`, `bias_mum`, `per_track_mix_iqr68`, `eta_grid_mix`, `eta_per_track_mix`, `paired_ratios {rot_over_unrot, st4_over_st3}`).
  - `topology_breakdown_10_60` (`10, 15, 25, 40, 60 GeV`: `full_4st / no_s3 / no_s1_s2 / no_ift` fractions, `iqr68`, `<n_meas>`, `rot_4st_bwd`, `I4` straggling & Bethe-vs-median shift).
  - `material_closure_s14_vs_s15` (Stage 14 vs Stage 15 `pull_qop`, `L2a_ACTS/L2a_G4`, `rmax ∈ [80, 95] mm` rim `iqr68`, `3ST` & `4ST` deltas).
  - `mc24_s15_b3` (`100116/100117` `100k` evts: `17d5d485` vs Stage 14 vs Stage 15 eff, fake, `iqr68`, `pull_qop`, Veto1/Veto2/Trig extrap).
  - `gates` (`G-B0`, `G-B1-3ST`, `G-B2-4ST`, `G-B3-MC24` machine-readable pass/fail records).

### 5.2 Publication Figure Suite (`analysis/stage15_figures.py`, `faser-mpl-style`, English, Artist Readback `≤ 1e-12`)

1. **`fig01_6curve_gluckstern_hero` (3-Panel Stacked Hero Deliverable)**:
   - **Panel A (Log-log $p_{\text{truth}}\,\sigma(q/p)$ via `IQR68/2`, `10–5000 GeV`, `Full-Station Good95`)**: Exact 6 curves — `3ST/4ST` × `{Gluckstern–Billoir mixIQR68 Bound [L2b-width, fine-2D G4 + I4 straggling], Calypso Rotated [S15], Calypso Unrotated [S15]}` with shaded forbidden `< 4ST Bound` zone. Guarantees **ALL 4 reco curves sit strictly above their respective bounds at 14/14 energies** AND **`4ST Rot < 3ST Rot` at ALL 14/14 energies including `10 GeV`!**
   - **Panel B (CRLB Sanity $\eta = \text{obs\_iqr68} / \text{mixIQR}_{68}$)**: Flat `~1.08–1.28 > 1.00` across all 14/14 energies for both `3ST Rot` and `4ST Rot` (zero CRLB dip at `15–40 GeV`!).
   - **Panel C (Paired Ratios)**: `Rot / Unrot` for `3ST` and `4ST` (`< 1.00` at all 14 energies) plus `4ST Rot / 3ST Rot` (`< 1.00` at ALL 14 energies, reaching `~0.28` / `3.6×` gain at `1–5 TeV`!).
2. **`fig02_material_completion_closure` (4-Panel Stage 14 → Stage 15 Proof)**: `L2a_ACTS / L2a_G4` (`0.71–0.77 → 0.93–0.94`), Calypso `pull_qop` (`1.21/1.29 → ~1.03–1.05` across `10–5000 GeV`), outer-bore `r_max ∈ [80, 95] mm` rim resolution recovery (chimera removal), and `1D/2D` `t/X0` profile (`G4` vs `ACTS S15`).
3. **`fig03_low_energy_topology_and_eloss` (4-Panel Anomaly 2 & Pb-Straggling Diagnostic)**: `Full-Station` vs `Inclusive Good95` `IQR68/2` (`10–60 GeV`, showing `10 GeV` `1.88% → 1.32%`), station-topology fractions (`Full-4ST / No-S3 / No-S1S2 / No-IFT`) & acceptance vs `p`, `rot_4st_fwd` vs `rot_4st_bwd` closure at `10–60 GeV`, and charge-split `b(μ+) / b(μ-)` vs ACTS Bethe-vs-G4-median `+33.5 MeV` (`±0.34%` at `10 GeV`) + `I4` straggling curve.
4. **`fig04_golden_sanity_and_waterfall` (4-Panel CRLB Audit)**: `kappa_KF` (`0.97–1.03`), `1 - λ` closure (`|1-λ| < 0.004`), pre-CKF vs post-KF1 `Rot/Unrot` parity, and `L0 → L1 → L2a_G4 → L2b_width(mixIQR) → L2b_sandwich → L3` bridge waterfall at `15, 60, 2000 GeV`.
5. **`fig05_mc24_100k_validation` (4-Panel `100116/100117`, `100k` evts)**: `17d5d485` vs Stage 14 vs Stage 15 `3ST/4ST` efficiency, fake rate, `q/p` `IQR68` & `pull_qop`, and `NtupleDumper` Veto1/Veto2/Trig extrapolation (`> 95%`).
6. **`fig06_theory_estimator_reconciliation` (2-Panel Anomaly 1 Closure)**: Explicit side-by-side decomposition of Stage 14 `RMS + 25-ray Voronoi` vs Stage 15 `mixIQR68 + 121×121 2D G4` at `10–100 GeV`, visually proving the `-21%` statistic mismatch + `-6 pp` Voronoi aliasing fixes.

Exports: per-figure `300 dpi` PNG + vector PDF, unified 6-page `stage15_fasernu04_material_report.pdf`, `figures_index.json`, and reconciled `bin_counts.json` (plus final Chinese workbook `workbook/2026-12-10_stage15_fasernu04_material_and_6curve_closure.md`).

---

## 6. Acceptance Gates & Strictly Disjoint Review Units (`RU-01`..`RU-07`)

### 6.1 Quantitative Acceptance Gates (Fail-Fast)

| Gate | Trigger / Scope | Pass Criteria (ALL Mandatory) |
| --- | --- | --- |
| **`G-M0`** | `M0a` live `G4Navigator` + `M0b` map generator | `64,800` rays/st × 4 stations + `121×121` 2D grid complete; IFT vs S1–S3 `max |Δ(t/X0)| < 1e-6`; 24 non-zero surfaces, `0` stale entries, `max t/X0 < 0.25` on all 12 SCT surfaces (`0` NdFeB yoke chimeras); `I4/I5/S1..S3` match G4 `< 0.1%`; `R_{F->A}` `max_local_diff < 1e-11 mm`. |
| **`G-BLD`** | `exp/stage15-fasernu04-material` build | Clean build (`0` errors) + `12/12` CTests PASS against real frozen Tier-3 base (`LD_LIBRARY_PATH_HAS_PROXY=0`), incl. `FaserActsGeometryBoundary{,Unrotated}_test` checking all 12 passive volumes + out-of-bore `r=105 mm` clip; `patches/stage15_fasernu04_material_17d5d485.patch` exported cleanly. |
| **`G-M1`** | `stage13_dump_geometry_material.py --complete-fasernu04` | **1,200/1,200** native ACTS checks (`24 × 25 × 2` frames): `0` `LayerArrayCreator` overlaps, `max |t/X0_native - t/X0_json| < 1e-6`, `0` bin mismatches, `0.0` rot-vs-unrot slab diff, exact Trigger `y` bounds + `4 mm` overlap, exact Dipole `r ≤ 100/101` clip (`isOnSurface` PASS/FAIL verified), exact Pb `17.819590 X0`. |
| **`G-M2`** | `stage15_crlb_engine --self-test` + grid | `maxRelDiffMat5(Billoir, GBL) < 1e-10` WITH `I4` straggling; `mixIQR68` vs 2M MC `< 1e-4`; Trigger bounds & Dipole clip self-tests PASS; `L2a_ACTS / L2a_G4 ∈ [0.92, 1.00]` across `10–5000 GeV` on both 3ST & 4ST. |
| **`G-B0`** | `S15-B0` Canary (`10` jobs, `2,500` evts) | `10/10` shards `ok`, `0` desyncs, `0` FB, `0` overlaps; `pull_qop` (`10–25 GeV`) drops `1.21/1.29 → [0.98, 1.10]`; `kappa_KF ∈ [0.97, 1.03]`; `Full-4ST Good95` `10 GeV` `iqr68 < 3ST` `10 GeV`; `5 TeV` walltime `< 35 min`. |
| **`G-B1-3ST`** | `S15-B1` (`112` jobs, `39,200` evts) | `112/112` shards complete, `0` dup `EventKey`, `0` desyncs; `pull_qop ∈ [0.95, 1.08]` (`10–60 GeV`); `obs_iqr68 / mixIQR68 > 1.05` at **14/14** energies; `Rot/Unrot < 1.00` at **14/14** energies. |
| **`G-B2-4ST`** | `S15-B2` (`140` jobs, `43,400` evts) | `140/140` shards complete, `0` dup `EventKey`, `0` desyncs; `pull_qop ∈ [0.95, 1.10]` (`15–60 GeV`); `Full-4ST` `obs_iqr68 / mixIQR68 > 1.05` at **14/14** energies; **`4ST Rot < 3ST Rot` at ALL 14/14 energies (incl. `10 GeV`)!** |
| **`G-B3-MC24`** | `S15-B3` (`100` jobs, `100,000` evts) | `100/100` shards complete; `4ST` `pull_qop` closer to `1.00` than Stage 14; efficiency/fake/extrapolation (`> 95%`) non-degraded vs Stage 14. |
| **`G-B4-DOC`** | `S15-B4` Wrapup + Workbook | `stage15_summary.json` reconciled to all 6 figures (`max_rel_diff <= 1e-12`); visual inspection PASS of all 6 PNGs; Chinese workbook complete + `git diff --check` clean + Conventional Commit. |

### 6.2 Strictly Disjoint Implementation Modules & Independent `gemini-4-neon-xhigh` Review Schedule

**Mandatory Rule**: Every code unit (`RU-01`..`RU-07`) is implemented on strictly disjoint files and audited **Line 1–EOF** by an independent `gemini-4-neon-xhigh` reviewer **BEFORE** compiling or launching production runs!

| Review Unit | Strictly Owned Files (Disjoint) | Unit Tests & Pre-Run Verification | Dependency |
| --- | --- | --- | --- |
| **`RU-01` (`M0a` G4 2D Probe)** | `scripts/probe_stage15_g4_2d_material.py`, `tests/test_stage15_g4_probe.py` | Unit tests on `SCT::` mask & `3×3` slab averager; live 1-evt `FASERNU-04` run → `G-M0` (part 1) | None (starts immediately) |
| **`RU-02` (`M0b` Map Gen)** | `scripts/generate_stage15_material_maps.py`, `tests/test_stage15_material_maps.py` | Unit tests on all 24 GIDs, Trigger `y` shift, Dipole discs, `0` chimeras, `R_{F->A}` → `G-M0` (part 2) | `RU-01` schema (code parallel; run after `M0a`) |
| **`RU-03` (`M0b` Calypso + `G-M1`)** | `/tmp/stage15_mat_fix_wt/Tracking/Acts/FaserActsGeometry/{src/FaserActsLayerBuilder.cxx,src/FaserActsGeometryBoundaryTestAlg.cxx,python/{FaserActsGeometryConfigFlags.py,RotatedMaterialMap.py,ActsGeometryConfig.py},test/test_rotated_material_map.py}`, `.../faser_reco.py`, `scripts/stage13_dump_geometry_material.py` | `G-BLD` (`12/12` CTests on real Tier-3 base) + `G-M1` (`1,200/1,200` native checks + `isOnSurface` bounds) | `RU-02` maps for install & `G-M1` |
| **`RU-04` (`M1` CRLB Engine)** | `analysis/stage13_crlb_engine.cpp`, `tests/test_stage15_crlb_engine.py` | `G-M2` (`--self-test` Billoir==GBL `< 1e-10` w/ straggling, `mixIQR68`, bounds, 2D G4 grid) | `RU-01` & `RU-02` outputs for grid run |
| **`RU-05` (`M2-M3` Submitters)** | `configs/stage13_muon_gun_runner.py`, `scripts/stage13_gun_worker.sh`, `scripts/submit_stage15_fasernu04_material.py`, `scripts/submit_stage15_wrapup.py`, `tests/test_stage15_submitters.py` | Dry-run manifest & `.sub` audit (0 `/eos/` in `.sub`, hard-exclude `bigbird20/21`, seed disjointness) | Parallel w/ `RU-03/04`; submit after `G-M1` & `G-M2` |
| **`RU-06` (`M4` Analyzer)** | `analysis/stage15_analyze.py`, `tests/test_stage15_analyze.py` | Synthetic ROOT unit tests (`Full-Station` vs `Inclusive Good95`, `mixIQR68` `eta`, Stage 14→15 deltas) | Parallel w/ `S15-B1/B2/B3` |
| **`RU-07` (`M5` Figures)** | `analysis/stage15_figures.py`, `tests/test_stage15_figures.py` | Synthetic summary render + `<= 1e-12` artist readback test + visual PNG audit after `S15-B4` | After `RU-06` schema freeze |
