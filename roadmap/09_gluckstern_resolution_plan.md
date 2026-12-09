# Stage 13 Execution Blueprint: Gluckstern & Exact Billoir/GBL Cramér–Rao Resolution Sanity Check on `feat/georotation-tracking-mr` (`17d5d485`)

- **Document Status**: Frozen Engineering & Experimental Blueprint (Phase 2 Sign-Off)
- **Author / Lead Physics & Software Architect**: `@architect` (Gemini 4 Neon XHigh), synthesizing Phase 1 reconnaissance (`#5`, `@scout-calypso`), literature & theoretical synthesis (`#6`, `@lit-search`), and divergent physics strategy (`#7`, `@brainstorm`), directly cross-verified against live `feat/georotation-tracking-mr` (`17d5d485`) C++/Python source, `geomDB_sqlite`, `g4_material_raytrace.json`, `material-maps-alma9-rotated-rowmajor.json.gz`, `FaserFieldTable_v2.root`, and frozen Stage 11/12 EOS artifacts.
- **Date**: 2026-12-09
- **Primary Scientific Question**: Does the planned MR Calypso build (`feat/georotation-tracking-mr`, `HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`, Default Rotated Tracking ON) obey the fundamental frequentist Cramér–Rao Lower Bound (CRLB) for track curvature resolution across `10 GeV – 5 TeV` (3-station and 4-station+IFT), and what is the exact quantitative decomposition linking textbook Gluckstern formulas, exact 3D-stereo FASER CRLB, KF-reported uncertainties, and observed reconstruction performance?

---

## 0. Frozen Anchor Build, Guardrails & Phase 2 Code-Verified Critical Findings

### 0.1 Frozen Read-Only Anchor Build & Data Inputs (Zero Calypso C++ Patches!)

| Component | Exact Path / Commit / Tag | Policy |
| --- | --- | --- |
| **Primary Calypso Anchor (Tier-3 EOS Install)** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run` (`HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`, branch `feat/georotation-tracking-mr`, worktree `/tmp/sazhang_mr_wt`, `Athena 24.0.41`, `x86_64-el9-gcc13-opt`) | **STRICTLY READ-ONLY — ZERO C++ PATCHES OR REBUILDS** |
| **Athena Setup Pattern** | `set -- && source /cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase/user/atlasLocalSetup.sh --quiet && source "${AtlasSetup}/scripts/asetup.sh" --input=/eos/home-x/xcheng/FASER/calypso/asetup.faser Athena,24.0.41 && source <TIER3_RUN>/setup.sh` | Verified (`scripts/sazhang_val_worker.sh:101-120`) |
| **Bundled Rotated ACTS Material Map** | `<TIER3_RUN>/data/FaserActsGeometry/material-maps-alma9-rotated-rowmajor.json.gz` (`2,271,338 B`, 22 surfaces, row-major `R = [0,0,1, 0,1,0, -1,0,0]`) | Frozen; activated via `TrackingGeometry.MaterialSource = "RotatedInput"` |
| **Unrotated ACTS Material Map** | `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json` | Frozen; used for `--no-geometryRotation` control |
| **3D Halbach Magnetic Field Map** | `/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/MagneticFieldMaps/FaserFieldTable_v2.root` (`TTree "BFieldMap"`, `FASERNU-04` / `OFLCOND-FASER-05`, `Dipole_Scale = 1.0`) | Frozen |
| **Live Geant4 Material Ray-Trace (25 rays)** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/g4_material_raytrace.json` (`FASERNU-04`, `OFLCOND-FASER-05`, 3,277 axial steps + 25 aperture rays) | Frozen Read-Only |
| **Prong A Frozen Stage 11 `S11-B4` Gun** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/s11_b4_shards/*/events_compact.json.gz` (24 shards, 6,000 mono-E $\mu^\pm$ at `15, 30, 60, 150, 400, 1000 GeV`, exact `p_G4(S1)`, `0-ULP` identical to `17d5d485`) | Frozen Read-Only |
| **Prong A Frozen Stage 11 `S11-B1/B2` Tuples** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples/shards/{100116,100117,100044,110033,110038,110051}/` (`150k` muons + `40k` $A'\to e^+e^-$, `U0_baseline` & `R7_all_stage09`, `3st_fwd`) | Frozen Read-Only |
| **Prong A Frozen Stage 12 Summary** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/validation_summary.json` (`100116`/`100117`/`110051`/`110033`, `3st`/`4st` × `fwd`/`bwd`/`merge`) | Frozen Read-Only |
| **Official Plotting Stack** | `LCG_107` (`/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`) + `PYTHONPATH="/eos/home-x/xcheng/FASER/faser-mpl-style/src:/eos/home-x/xcheng/FASER/geoRotation_test:$PYTHONPATH"` (`fms.use_faser_style("faser")`) | Verified present |
| **Stage 13 EOS Output Root** | `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/` | Budget: **`< 230 MB`** total |
| **Stage 13 AFS HTCondor Submit Root** | `~/condor/geoRotation_test/stage13_gluckstern/` | Lightweight `.sub`, worker `.sh`, small stdio logs only (`< 5 MB`) |

### 0.2 Four Critical Phase 2 Code-Verification Discoveries (Preventing Silent Bugs!)

Every single finding below was verified directly against live `17d5d485` source code and Stage 11 data during Phase 2 architecture design and MUST be strictly enforced by implementers and reviewers:

1. **Exact Clean Particle-Gun Air Gaps (Correcting Phase 1 Estimates `z_F = -50 mm` and `-1950 mm`!)**:
   - Direct inspection of `g4_material_raytrace.json` (`axis_z_profile`), `geomDB_sqlite`, and `TriggerStation.cxx:90-119` revealed:
     - **Trigger station** (`z_center = -29.2 mm`, 2 staggered plates of `10 mm Scintillator + 2×0.5 mm Al`, `platePitchZ = 14.9 mm`): Plate 0 spans `z_F ∈ [-42.150, -31.150] mm`, Plate 1 spans `z_F ∈ [-27.250, -16.250] mm` (`0.045 X_0` total). **Station 1** front CFRP wrapping (`SCT::Wrapping`) starts at **`z_F = 0.000 mm`** (`[0.000, 0.400] mm`), first silicon wafer starts at `+9.357 mm`.
       - **MANDATORY 3-Station Gun Coordinate**: **`z_F = -10.0 mm`** (cleanly inside the `16.25 mm` pure air gap `[-16.25, 0.00] mm`!). Shooting at `-50.0 mm` would falsely punch through `Trigger` (`0.045 X_0`) before S1. At `z_F = -10.0 mm`, only `10.0 mm` of air (`3.3×10⁻⁵ X₀`, `< 2 keV`) + `0.4 mm` CFRP wrapping (`0.00168 X₀`, `~11 keV`) precedes S1L0, so $p_{\text{prod}} \equiv p_{\text{G4}}(\text{S1})$ to `< 0.02 MeV` (`< 2 ppm` at 10 GeV).
     - **FASERnu Emulsion Back Steel (`Emulsion::BoxBack`, `20.0 mm SSteel`, `1.1305 X_0`)** spans **`z_F ∈ [-1945.680, -1925.680] mm`** (with the last tungsten plate ending at `-1945.680 mm`). **IFT Station 0** front CFRP wrapping starts at **`z_F = -1907.550 mm`** (`[-1907.550, -1907.150] mm`), first IFT silicon wafer starts at `-1898.193 mm`.
       - **MANDATORY 4-Station Gun Coordinate**: **`z_F = -1915.0 mm`** (cleanly inside the `18.13 mm` pure air gap `[-1925.68, -1907.55] mm`!). Shooting at `-1950.0 mm` would place the gun INSIDE tungsten upstream of `2.06 X_0` of W + 20 mm SSteel. At `z_F = -1915.0 mm`, $p_{\text{prod}} \equiv p_{\text{G4}}(\text{IFT})$ to `< 0.02 MeV`, while preserving **100% of the real Veto (`100 mm Pb` + `4×20 mm Scint` = `18.046 X_0`) + `1.5 m` Upstream Dipole + Trigger (`0.045 X_0`)** between IFT and S1!
2. **Pre-Refit CKF (`*_ckf_summary.root`) vs Post-Refit `KalmanFitterTool1` (`*_ckf1_summary.root`) & Exact Gaudi Property Names on `17d5d485`**:
   - Verified in `CKF2Config.py:132-177`, `CKF2.cxx:319-344`, `KalmanFitterTool.h:84`, and `KalmanFitterTool.cxx:346-392, 552-554`:
     - `ckf.RootTrajectorySummaryWriterTool` writes **`selectedTracks` BEFORE `KalmanFitterTool1::fit` refit** (1 TTree entry per event; vectors over `selectedTracks`). This is what Stage 11 `S11-B1/B2/B4` recorded!
     - `ckf.KalmanFitterTool1` refits every selected track (`outputTracks` -> StoreGate `TrackCollection` -> xAOD -> PHYS `nt`, i.e. what Stage 12 `merge` recorded!), and has its OWN `RootTrajectorySummaryWriterTool` (`*_ckf1_summary.root`), which `CKF2Config.py:144,162` hardcodes to `noDiagnostics = True`.
     - **Zero-patch Python hook on unmodified `17d5d485`**: After `ckf_acc = CKF2Cfg(...)`, enable BOTH writers by setting `ckf.KalmanFitterTool1.noDiagnostics = False`, `ckf.KalmanFitterTool1.SummaryWriter = True`, `ckf.KalmanFitterTool1.RootTrajectorySummaryWriterTool.noDiagnostics = False`, `ckf.KalmanFitterTool1.RootTrajectorySummaryWriterTool.FilePath = ...`. Note row cadence: `KalmanFitterTool::fit` is called **once per selected track**, so `ckf1_summary.root` has `sum(n_selected_tracks)` entries (1 entry per refit call, 1-to-1 aligned in exact sequential order with `ckf_summary.root`'s `selectedTracks`, with `track_nr == [0]` on refit success and `[]` on refit failure/fallback!).
     - **Verified exact prior-ablation property names on `17d5d485`**:
       - CKF seed prior (`CircleFitTrackSeedTool.h:152-156`, `CKF2Config.py:85-107`): `initialVarianceInflation` kwarg AND/OR `seedToolKwargs={"covLoc0": ..., "covLoc1": ..., "covPhi": ..., "covTheta": ..., "covQOverP": ...}`.
       - Refit prior scale (`KalmanFitterTool.h:84`): **`SeedCovarianceScale`** (NOT `RefitCovarianceScale`!). Because `KalmanFitterTool.cxx:553` scales the diagonal by `m_seedCovarianceScale` (`default = 10`) AND line `347` scales the entire matrix by an additional hardcoded `×10`, total scaling is `diagonal × (10 * SeedCovarianceScale)`, `off-diagonal × 10`. Setting `SeedCovarianceScale = 1000.0` yields `diagonal × 10,000` (effectively zero prior weight `< 0.01%`).
3. **Sign-Flip Bug in `RootTrajectoryStatesWriterTool.cxx:383` (`t_eLOC0`) — Mandatory Sign-Free 3D Projection Remedy**:
   - Verified LIVE on `00_shared_tuples/shards/100116/100116_f00`: `RootTrajectoryStatesWriterTool.cxx:383` sets `truthLocal = (localPos.y(), localPos.z())` from `FaserSiHit` simulation-local coordinates WITHOUT multiplying by `SiDetectorElement::hitPhiDirection()` (`±1`), flipping the sign of `t_eLOC0` on **52.4% of wafers** (`iqr68(lx_hit - t_eLOC0) = 25.5 mm`!).
   - **Mandatory Sign-Bug-Free Remedy (Zero Calypso Patch)**:
     - Enable `writeMeasurements=True` on `ckf.RootTrajectorySummaryWriterTool`. Both `siHitGloX/Y/Z` (`RootTrajectorySummaryWriterTool.cxx:268-273`, computed via `element->transformHit() * localMid`) and `inputMeasurementGloX/Y/Z` (`line 317-324`, `cluster->globalPosition()`) are **exact 3D global coordinates with ZERO sign flip**.
     - Dump a one-time 192-wafer geometry table (`wafer_geometry_FASERNU04.json`) from unmodified Tier-3 `17d5d485` containing exact `phiAxis_F` (`SiDetectorElement::phiAxis()`, the exact unit vector of reconstruction local `locX`) and `hitPhiDirection` for every `(volume, layer, sensitive)`.
     - Compute exact 1D strip residual on **100% of wafers** via:
       $$du_{\text{hit,MC}} = (\mathbf{r}_{\text{cluster},F} - \mathbf{r}_{\text{SiHit},F}) \cdot \hat{\mathbf{e}}_{\phi,F} \quad [\text{mm}],$$
       and assert `< 0.1 µm` agreement with `locX_cluster - hitPhiDir * siHitLocY` (where `siHitLocY = localMid[1] = xPhi` in `RootTrajectorySummaryWriterTool.cxx:265`) across all 192 wafers!
4. **ACTS Material Map Cell Schema & Native Decoder Verification**:
   - Verified directly in `material-maps-alma9-rotated-rowmajor.json.gz`: each of the 12 active SCT/IFT material approach surfaces (`vol ∈ {2, 25, 27, 29}`, `lay ∈ {2, 4, 6}`, `app = 1`) has `shape = (120 rows binY, 60 cols binX)` spanning `binX ∈ [-122.88, +122.88] mm`, `binY ∈ [-126.09, +126.09] mm`, row-major rotation `R = [0,0,1, 0,1,0, -1,0,0]`, and cell dictionary `{"material": [X0_mm, L0_mm, Ar, Z, rho], "thickness": t_mm}` so $x/X_0 = \text{thickness} / \text{material}[0]$.
   - Exact `z_F` positions of the 12 approach surfaces (`trf_t[0]` in rotated ACTS frame):
     - IFT (`vol=2`): `lay=2: -1885.1075`, `lay=4: -1853.6075`, **`lay=6: -1822.1075 mm` (`t/X0 = 17.984` Pb Veto wall!)**
     - S1 (`vol=25`): **`lay=2: +9.3575 mm` (`t/X0 = 0.0262–0.0415`, absorbs Trigger!)**, `lay=4: +40.8575`, `lay=6: +72.3575 mm`
     - S2 (`vol=27`): `lay=2: +1199.3575`, `lay=4: +1230.8575`, `lay=6: +1262.3575 mm` (`r<=50 mm` med `0.00609`, mean `0.00671`; `r<=90 mm` mean `0.0209`)
     - S3 (`vol=29`): `lay=2: +2389.3575`, `lay=4: +2420.8575`, `lay=6: +2452.3575 mm`
   - Per `AGENTS.md`, Module M1 MUST read the real decoded `ISurfaceMaterial::materialSlab()` directly from the live `17d5d485` `FaserActsTrackingGeometrySvc` and verify `< 1e-6` agreement against the standalone C++/Python decoder at grid points across all 12 layers!

### 0.3 Hard Scientific & Reporting Guardrails (`AGENTS.md`)

1. **Real Calypso Reconstruction Only**: Every measured efficiency, resolution, bias, pull, and ablation point comes strictly from unmodified Tier-3 `17d5d485` (or frozen Prong A `e74961b0`, verified `0-ULP` identical on muons). All Level-0/1/2 analytical/Billoir/GBL curves carry explicit **`[THEORETICAL BOUND]`** / **`[ANALYTICAL REFERENCE]`** labels in JSON metadata, figure legends, and workbook text.
2. **Coordinate Frames, Surfaces & Units**: Every table, JSON schema, and figure declares:
   - Frame: Physical FASER $F: (x_F, y_F, z_F)$ (`z_F` beam, `y_F` vertical bending, `x_F` horizontal magnetic field $B_x < 0$) vs Rotated ACTS $A: (x_A, y_A, z_A) = (z_F, y_F, -x_F)$; inverse $F = (-z_A, y_A, x_A)$.
   - Reference surface: track target plane (`z_ref = z_min_seed - 10 mm`, i.e. `~0 mm` for 3-st, `~-1908 mm` for 4-st), individual SCT wafer, or station center.
   - Units: `GeV` ($p$), `GeV⁻¹` ($\kappa \equiv q/p$), `mm` (positions/residuals, `µm` in display plots), `mrad` (angles), `T` ($B$).
   - Primary observable: **linear curvature residual** $r_{q/p} \equiv \frac{(q/p)_{\text{reco}} - (q/p)_{\text{truth,ref}}}{|(q/p)_{\text{truth,ref}}|}$ and dimensionless resolution $\delta_{q/p}(p) \equiv p_{\text{truth,ref}}\,\sigma(q/p)$ — NEVER bin by $p_{\text{reco}}$ (avoids Eddington/Malmquist bias), and NEVER compare nonlinear $\sigma(p)/p$ RMS at multi-TeV against linear curvature bounds.
3. **Collision-Proof Identity & Matching**: Event identity = `(dataset_id, shard_id, source_entry)` (never deduplicate by `event_nr`). Truth matching uses `SCT_SDO_Map` majority barcode (`canonical_bc = bc % 1000000`) with purity `>= 0.70` (sensitivity checks at `0.50, 0.90`); charge and momentum NEVER enter primary matching. Disable `t_p`/`t_pT` on any `seeds.root` if read.
4. **Simultaneous Estimator Reporting**: In every momentum bin and stratum, ALWAYS report **all three width estimators** with 10,000-replicate event-cluster bootstrap 95% CIs:
   - $\text{IQR}_{68}/2 = (Q_{84.1345} - Q_{15.8655})/2$
   - Iterative $3\sigma$-clipped Gaussian core $\sigma_{\text{core}}$ (converged to `< 1e-4`, reporting retained fraction $f_{\text{keep}}$)
   - Full sample $\text{RMS}$ (plus $Q_{95}(|r|)$ and tail fractions $f(|r|>0.20), f(|r|>0.50)$)

---

## 1. Exact Mathematical Specification of the 5-Level Theoretical & Experimental Hierarchy

### 1.1 Fundamental Physical Constants & Kinematics

- Exact CODATA magnetic bending constant:
  $$c_B = 10^{-9}\,c = 0.299792458\;\text{GeV}/(c\cdot\text{T}\cdot\text{m}).$$
- Muon mass $m_\mu = 0.1056583755\;\text{GeV}/c^2$, relativistic velocity $\beta(p) = p / \sqrt{p^2 + m_\mu^2}$.
- Nominal binary-pitch strip RMS: $\sigma_{\text{pitch}} = 80\,\mu\text{m}/\sqrt{12} = 23.09401077\,\mu\text{m}$ (`KalmanFitterTool.cxx:508`: `0.08*0.08/12`; `CKF2Config.py:98`: `0.0231 mm`).
- Nominal stereo angle: $\alpha = \pm 20.0\;\text{mrad}$ (`40 mrad` full stereo; $\cos\alpha = 0.9998000$).
- Exact `FASERNU-04` station centers (FASER frame $F$):
  $$z_{\text{IFT}} = -1860.15\text{ mm}, \quad z_{\text{S1}} = +47.40\text{ mm}, \quad z_{\text{S2}} = +1237.40\text{ mm}, \quad z_{\text{S3}} = +2427.40\text{ mm},$$
  giving 3-station lever arm $L_{3\text{st}} = 2.38000\text{ m}$ ($L_1 = L_2 = 1.19000\text{ m}$) and 4-station lever arm $L_{4\text{st}} = 4.28755\text{ m}$.
- Paraxial Lorentz bending equation in FASER dipole $\mathbf{B} = (B_x(z), 0, 0)$ with $\kappa \equiv q/p\text{ [GeV}^{-1}]$ ($t_x = dx/dz$, $t_y = dy/dz$):
  $$\frac{d^2 y}{dz^2} = -\kappa\,c_B\,B_x(z)\,(1+t_y^2)\sqrt{1+t_x^2+t_y^2} \approx -\kappa\,c_B\,B_x(z) \quad (\text{sign: } B_x < 0 \Rightarrow \mu^+ \text{ bends } +y).$$

### 1.2 Level 0 — Naive Textbook Uniform-Spacing Gluckstern & Ambiguity Band `[THEORETICAL BOUND]`

For $M$ equally spaced measurement planes ($N \equiv M-1$ intervals, resolving Gluckstern 1963 vs PDG notation) over lever arm $L$, uniform field $B$, continuous total thickness $X_{\text{tot}}/X_0$, and hit error $\sigma_y = 23.094\,\mu\text{m}$:
$$\delta_{\text{L0}}(p) = \sqrt{\left(\frac{\sigma_y\,p}{c_B\,B\,L^2}\sqrt{A_M^{\text{exact}}}\right)^2 + \left(\frac{p\,\theta_0(X_{\text{tot}}/X_0)}{c_B\,B\,L}\sqrt{C_M^{\text{OLS}}}\right)^2},$$
where:
$$A_M^{\text{exact}} = \frac{720\,(M-1)^3}{(M-2)\,M\,(M+1)\,(M+2)}, \qquad \theta_0(u) = \frac{0.0136\;\text{GeV}}{\beta p}\sqrt{u}\left[1 + 0.038\,\ln\!\left(\frac{u}{\beta^2}\right)\right].$$
Exact verified coefficients: $A_3 = 96$, $A_9 = 53.1948$, $A_{18} = 32.3224$ ($\sqrt{A_{18}} = 5.6853$), $A_{24} = 25.5252$; $C_3^{\text{OLS}} = 4/3$, $C_9^{\text{OLS}} = 6320/4851 = 1.3028$, $C_{18}^{\text{OLS}} = 391/288 = 1.3576$ ($\sqrt{C_{18}^{\text{OLS}}} = 1.1652$), $C_\infty^{\text{OLS}} = 10/7 = 1.4286$, $C_\infty^{\text{KF}} = 1.0000$ (Drasal & Riegler 2018).

**Explicit Level-0 Ambiguity Band Parameters** (plotted as a shaded band + canonical anchor):
- **Upper Edge (`L0-hi`, conservative naive)**: $M = 3$ stations ($A_3=96, C_3=4/3$), $B = 0.55\text{ T}$, $L = 2.00\text{ m}$ (magnet-only), $X_{\text{tot}}/X_0 = 0.1912$ (25-ray G4 aperture mean).
- **Canonical Textbook Anchor (`L0-std`)**: $M = 18$ uniform planes ($A_{18}=32.3224, C_{18}^{\text{OLS}}=1.3576$), $B = 0.55\text{ T}$, $L = 2.00\text{ m}$ ($BL^2 = 2.20\text{ T}\cdot\text{m}^2$), $X_{\text{tot}}/X_0 = 0.114$ ($r \le 60\text{ mm}$ ACTS mean) $\implies \sigma_{\text{L0,meas}}(q/p) = 1.991 \times 10^{-4}\text{ GeV}^{-1}$ (`19.9%` at `1 TeV`).
- **Lower Edge (`L0-lo`, optimistic naive)**: $M = 18$ uniform planes, $B = 0.568\text{ T}$ (core Halbach), $L = 2.38\text{ m}$ ($BL^2 = 3.218\text{ T}\cdot\text{m}^2$), $X_{\text{tot}}/X_0 = 0.0714$ (G4 clean non-overlap ray).

### 1.3 Level 1 — Analytic 3-Station Clustered Gluckstern + Station-2-Localized MS `[THEORETICAL BOUND]`

Concentrating $M/3 = 6$ stereo wafers ($\alpha = \pm 20\text{ mrad}$) equally at $z_1, z_2, z_3$ ($L = 2.380\text{ m}$) gives $A_{\text{3st}}(M) = 288/M = 16.000$ ($\sqrt{A_{\text{3st}}} = 4.0000$, exactly $\sqrt{16/32.3224} = 0.70357\times$ better than 18-plane uniform spacing!), with Green's-tent effective dipole field:
$$B_{\text{eff}} = \frac{4}{L^2}\int_{z_1}^{z_3}\min(z-z_1,\,z_3-z)\,|B_x(0,0,z)|\,dz = 0.473958\text{ T}\;\;(\text{on-axis, }B_{\text{eff}}L^2 = 2.6847\text{ T}\cdot\text{m}^2),$$
$$\delta_{\text{L1,meas}}(p) = \frac{4\,\sigma_{\text{hit}}\,p}{c_B\,B_{\text{eff}}\,L^2\,\cos\alpha} = 1.1483 \times 10^{-4}\,p\;[\text{GeV}] \times \left(\frac{\sigma_{\text{hit}}}{23.094\,\mu\text{m}}\right),$$
and Station-2 localized MS (S1 and S3 scattering gives zero sagitta deflection; dipole air contributes in quadrature via Green's kernel):
$$\delta_{\text{L1,MS}}(p) = \frac{2\,p\,\theta_0(x_{\text{S2}}/X_0)}{c_B\,B_{\text{eff}}\,L} \;\oplus\; \delta_{\text{air}}(p),$$
evaluated at clean non-overlap $x_{\text{S2}}/X_0 = 0.0241$ ($\delta_{\text{L1,MS}} \approx 1.10\%$), on-axis overlap $0.0420$ ($1.46\%$), and aperture-mean $0.0625$ ($1.84\%$).

### 1.4 Level 2a — Exact 5-Parameter 3D-Stereo Billoir / GBL Fisher CRLB at Hardcoded $\sigma_{\text{KF}} = 23.094\,\mu\text{m}$ `[THEORETICAL BOUND]`

State vector at reference plane $z_{\text{ref}}$ (`z_S1 - 10 mm` for 3-station, `z_IFT - 10 mm` for 4-station) in physical FASER frame $F$:
$$\boldsymbol{\theta} = (x_0,\, t_x,\, y_0,\, t_y,\, \kappa)^T \in \mathbb{R}^5, \qquad \kappa \equiv q/p\;[\text{GeV}^{-1}].$$

1. **Exact 3D Lorentz Transport & Design Matrix $\mathbf{H} \in \mathbb{R}^{M \times 5}$**:
   - Propagate reference trajectory $(x(z), y(z), \hat{\mathbf{u}}(z))$ from $z_{\text{ref}}$ through all active wafers $i=1,\dots,M$ (from `wafer_geometry_FASERNU04.json`) using 4th-order Runge–Kutta (`h = 0.5 mm`, exact trilinear interpolation of `FaserFieldTable_v2.root`, CODATA $c_B = 0.299792458$).
   - Compute central-difference variational derivatives $\mathbf{D}_i = \frac{\partial (x(z_i),\, y(z_i))}{\partial \boldsymbol{\theta}} \in \mathbb{R}^{2 \times 5}$ along the true 3D curved trajectory (step sizes: $\delta x_0 = \delta y_0 = 10^{-3}\text{ mm}$, $\delta t_x = \delta t_y = 10^{-6}$, $\delta\kappa = \max(10^{-7}, 10^{-3}|\kappa|)$ — verified `< 10 ppm` against paraxial double integral $G(z_i) = \int_{z_{\text{ref}}}^{z_i}(z_i-t)B_x(t)\,dt$ at $p \ge 100\text{ GeV}$ while automatically including 3D $(B_y, B_z)$ Halbach fringe and $(1+t_y^2)\sqrt{1+t_x^2+t_y^2}$ non-paraxial terms at low $p$ and outer bore!).
   - Project onto each wafer's exact reconstruction strip-measurement axis $\hat{\mathbf{e}}_{\phi,i} = (\hat{e}_{\phi,i,x}, \hat{e}_{\phi,i,y})$ (`phiAxis_F`, encoding exact $\alpha_i = \pm 20\text{ mrad}$ and any alignment tilt):
     $$\mathbf{H}_i = \hat{e}_{\phi,i,x}\,\mathbf{D}_{i,x} + \hat{e}_{\phi,i,y}\,\mathbf{D}_{i,y} \in \mathbb{R}^{1 \times 5}.$$
2. **Exact Correlated 3D-Stereo Multiple Scattering (Dual Solver: Dense Billoir & Sparse GBL)**:
   - Place thin scatterers $k=1,\dots,K$ at the exact `z_k` of all intersected material planes, with exact angular propagation Jacobian $\mathbf{J}_{i \leftarrow k}^{\text{ang}} \in \mathbb{R}^{1 \times 2}$ from a 2D scattering kink $(\psi_{x,k}, \psi_{y,k})$ at $z_k$ to 1D strip residual $u_i$ at wafer $i$ ($z_i > z_k$):
     $$\mathbf{J}_{i \leftarrow k}^{\text{ang}} = \hat{e}_{\phi,i,x}\frac{\partial x(z_i)}{\partial t_x(z_k)} + \hat{e}_{\phi,i,y}\frac{\partial y(z_i)}{\partial t_y(z_k)}\;\;(\text{full }2\times 2\text{ variational block } \hat{\mathbf{e}}_{\phi,i}^T \frac{\partial (x_i,y_i)}{\partial (t_{x,k}, t_{y,k})}).$$
   - Exact scattering variance $\theta_{0,k}^2$ evaluated in **two explicitly labeled material models**:
     - **`L2a-ACTS` (Exact KF Process-Noise Benchmark)**: Uses the exact 12 ACTS material approach surfaces (`vol ∈ {2,25,27,29}, lay ∈ {2,4,6}, app=1`) from `material-maps-alma9-rotated-rowmajor.json.gz` (INCLUDING `vol=2, lay=6` `17.984 X_0` Pb Veto wall for 4-station!) evaluated with ACTS 32's exact per-surface Highland formula $\theta_0(\text{slab}_k) = \frac{0.0136}{\beta p}\sqrt{t_k/X_{0,k}}\max(1 + 0.038\ln(t_k/(X_{0,k}\beta^2)),\,0)$ (`Acts::computeMultipleScatteringTheta0`, `Interactions.hpp`). Benchmarks KF-reported $\sigma_{\text{KF}}(q/p)$ to `< 1%`!
     - **`L2a-G4` (True Physical Geant4 Material Reference)**: Uses the live Geant4 material stack (`g4_material_raytrace.json`) placed at the exact physical z-slices (silicon wafers, CFRP wrappings, dipole air slices, and for 4-station the exact `100 mm Pb` + `4×20 mm Scint` Veto + `Trigger`), evaluating the Highland log factor at the **global station/spectrometer thickness** $L_{\log} = 1 + 0.038\ln(X_{\text{eff}}/(X_0\beta^2))$ per Lynch & Dahl (1991) / PDG Ch. 34.3 to eliminate thin-slice log non-additivity bias!
   - **Solver 1 (Dense Billoir Covariance)**:
     $$(\mathbf{\Sigma}_{\text{MS}})_{ij} = \sum_{k:\,z_k < \min(z_i, z_j)} \mathbf{J}_{i\leftarrow k}^{\text{ang}}\,(\theta_{0,k}^2\,\mathbf{I}_2)\,(\mathbf{J}_{j\leftarrow k}^{\text{ang}})^T, \qquad \mathbf{V} = \operatorname{diag}(\sigma_1^2,\dots,\sigma_M^2) + \mathbf{\Sigma}_{\text{MS}},$$
     $$\mathbf{C}_{\text{CRLB}} = (\mathbf{H}^T \mathbf{V}^{-1} \mathbf{H})^{-1}, \qquad \sigma_{\text{CRLB}}(q/p) = \sqrt{[\mathbf{C}_{\text{CRLB}}]_{4,4}}.$$
   - **Solver 2 (Sparse General Broken Lines / Breakpoint Information Matrix, Kleinwort 2012)**:
     Form the augmented $(5+2K)$-dimensional parameter vector $\boldsymbol{\xi} = (\boldsymbol{\theta}^T,\, \boldsymbol{\psi}_1^T,\dots,\boldsymbol{\psi}_K^T)^T$ with block-diagonal kink prior $\mathbf{P}_\psi = \operatorname{diag}(\theta_{0,1}^{-2}\mathbf{I}_2,\dots,\theta_{0,K}^{-2}\mathbf{I}_2)$ and measurement Jacobian $\mathbf{A} = [\mathbf{H},\, \mathbf{J}^{\text{ang}}]$. Invert the sparse SPD information matrix:
     $$\mathbf{C}_{\xi} = \left(\mathbf{A}^T \mathbf{R}^{-1} \mathbf{A} + \begin{pmatrix}\mathbf{0}_{5\times 5} & \mathbf{0} \\ \mathbf{0} & \mathbf{P}_\psi\end{pmatrix}\right)^{-1}, \qquad \mathbf{C}_{\text{CRLB}}^{\text{GBL}} = [\mathbf{C}_\xi]_{0:5,\,0:5}.$$
     *Mandatory Unit Test*: Assert $\max |\mathbf{C}_{\text{CRLB}}^{\text{Billoir}} - \mathbf{C}_{\text{CRLB}}^{\text{GBL}}| / \|\mathbf{C}_{\text{CRLB}}\| < 10^{-10}$ across `10 GeV – 5 TeV` in both 3-station and 4-station (`18 X_0` Pb wall) configurations!

### 1.5 Level 2b — True-Digitization Physical CRLB & Huber–White Misspecified-KF Sandwich Variance `[THEORETICAL BOUND]`

Identical 5-parameter 3D-stereo Billoir/GBL Fisher engine as Level 2a, replacing hardcoded `23.094 µm` with empirically measured MC single-hit cluster residuals $du_{\text{hit,MC}}$:
1. **`L2b-global`**: Uniform $\sigma_{u,i} = \sigma_{\text{hit,MC}}$ (evaluated separately for both $\text{IQR}_{68,\text{hit}}/2$, $3\sigma$-core $\sigma_{\text{hit,core}}$, and full $\text{RMS}_{\text{hit}}$) — **the absolute physical frequentist lower bound for any unbiased equal-hit-model estimator!**
2. **`L2b-width` (Heteroscedastic Optimal CRLB)**: Uses each hit's actual cluster width $w_i \in \{1, 2, \ge 3\}$ strips with empirically measured $\mathbf{R}_{\text{true}} = \operatorname{diag}(\sigma_{\text{hit,MC}}^2(w_1),\dots,\sigma_{\text{hit,MC}}^2(w_M))$.
3. **`L2b-sandwich` (Exact Frequentist Variance of Calypso's Misspecified Equal-Weight KF)**: Because `KalmanFitterTool.cxx:508` uses $\mathbf{R}_{\text{KF}} = (23.094\,\mu\text{m})^2 \mathbf{I}_M$ instead of $\mathbf{R}_{\text{true}}$, the exact covariance of the real KF estimator (under zero prior) is the Huber–White sandwich formula:
   $$\mathbf{C}_{\text{sandwich}} = \mathbf{W}\,\mathbf{V}_{\text{true}}\,\mathbf{W}^T, \qquad \mathbf{W} = (\mathbf{H}^T \mathbf{V}_{\text{KF}}^{-1} \mathbf{H})^{-1}\,\mathbf{H}^T \mathbf{V}_{\text{KF}}^{-1}, \qquad \mathbf{V}_{\text{true}} = \mathbf{R}_{\text{true}} + \mathbf{\Sigma}_{\text{MS}}.$$
   By Gauss–Markov optimality, $\sigma_{\text{CRLB,2b-width}} \le \sigma_{\text{sandwich}} \le \sigma_{\text{CRLB,2a}}$ (when $\sigma_{\text{hit,MC}} < 23.094\,\mu\text{m}$); the ratio $\sigma_{\text{sandwich}} / \sigma_{\text{CRLB,2b-width}}$ directly quantifies how much multi-TeV resolution FASER leaves on the table by ignoring cluster-width errors!

### 1.6 Level 3 — Real Calypso `17d5d485` & The 4-Metric Golden Sanity System

At EVERY energy point $p_k$ (and in every stratum), evaluate simultaneously:

1. **Unbiasedness, Exact $\mu^+/\mu^-$ Prior-Shrinkage Slope $1-\lambda(p_k)$, & Charge-Symmetric Offset $\delta\kappa_0(p_k)$**:
   Using the paired $\mu^+$ ($\kappa_{\text{true}} = +1/p_k$) and $\mu^-$ ($\kappa_{\text{true}} = -1/p_k$) samples at identical $p_k$:
   $$1 - \lambda(p_k) \equiv \frac{\langle \hat{\kappa} \rangle_{\mu^+} - \langle \hat{\kappa} \rangle_{\mu^-}}{2 / p_k}, \qquad \delta\kappa_0(p_k) \equiv \frac{\langle \hat{\kappa} \rangle_{\mu^+} + \langle \hat{\kappa} \rangle_{\mu^-}}{2},$$
   evaluated with both $3\sigma$-clipped mean and median. Closes the biased-CRLB loophole $\operatorname{Var}(\hat{\kappa}) \ge (1-\lambda)^2 [\mathbf{I}^{-1}]_{44}$ independently at EVERY energy point!
2. **Physical Efficiency Ratio**:
   $$\eta_{\text{CRLB}}(p_k) \equiv \frac{\sigma_{\text{emp}}(q/p)}{\sigma_{\text{CRLB,2b}}(q/p)} \ge 1.00 \quad (\text{and per-track normalized } z_{\text{CRLB},n} = \frac{\hat{\kappa}_n - \kappa_{\text{true},n}}{\sigma_{\text{CRLB,2b}}^{(n)}} \text{ with } \text{Width}(z_{\text{CRLB}}) \ge 1.00).$$
3. **KF Covariance Honesty Ratio**:
   $$\kappa_{\text{KF}}(p_k) \equiv \frac{\langle \sigma_{\text{KF}}(q/p) \rangle}{\sigma_{\text{CRLB,2a-ACTS}}(q/p)},$$
   predicted to be `0.991–1.000` under default `SeedCovarianceScale = 10`, shifting by `+0.5% to +0.9%` onto `1.000 ± 0.010` under `SeedCovarianceScale = 1000`!
4. **Pull Width**:
   $$\sigma_{\text{pull}}(p_k) \equiv \operatorname{Width}\!\left(\frac{\hat{\kappa} - \kappa_{\text{true}}}{\sigma_{\text{KF}}(\kappa)}\right),$$
   predicted to be `~1.00` in the MS-dominated plateau (`10–100 GeV`, or slightly shifted by exact G4-vs-ACTS S2 material ratio) and `~σ_hit,MC / 23.094 µm ≈ 0.72–0.88` in the multi-TeV measurement-dominated regime (`1–5 TeV`)!

---

## 2. Two-Pronged Experimental Campaign & HTCondor Compute Architecture

### 2.1 Prong A — Zero-Cost Reuse of Frozen Stage 11 & Stage 12 Artifacts

| Frozen Dataset | Path | Events | Modes / Arms | Role in Stage 13 |
| --- | --- | ---: | --- | --- |
| **`S11-B4` Full-G4 Local-Truth Muons** | `stage11_physics_tasks/task04_muon_eloss/s11_b4_shards/` | `6,000` (`15, 30, 60, 150, 400, 1000 GeV`) | `R7_all_stage09` (pre-refit CKF, `3st_fwd`) + exact `p_G4(S1)` | Independent cross-check of Prong B `3st_fwd` pre-refit CKF (`15–1000 GeV`) + direct `p_G4(S1)` vs `p_prod` (`z=-3990 mm`, `258.4 X_0`) straggling proof |
| **`S11-B1` Full-MC24 Muons** | `stage11_physics_tasks/00_shared_tuples/shards/{100116,100117,100044}/` | `150,000` (`50k` each) | `R7_all_stage09` vs `U0_baseline` (`3st_fwd`) | High-statistics `p`-binned Rotated vs Unrotated comparison + `p_prod` vs `p_disc_st1` truth-bias check + `err_qop_fit` / `pull_qop_fit` |
| **`S11-B2` Dark Photons ($A'\to e^+e^-$)** | `stage11_physics_tasks/00_shared_tuples/shards/{110033,110051}/` | `30,000` (`10k` + `20k`) | `R7_all_stage09` vs `U0_baseline` (`3st_fwd`) | Species contrast ($\mu^\pm$ at CRLB vs $e^\pm$ intra-tracker bremsstrahlung tail above muon CRLB) |
| **Stage 12 MR Validation Summary** | `sazhang_combined_mr/validation/validation_summary.json` | `130,000` MC | `3st`/`4st` × `fwd`/`bwd`/`merge` (post-refit PHYS) | Cross-check anchor for `3st_merge` vs `4st_merge` and `100116/100117` `qop_res_by_p` |

### 2.2 Prong B — HTCondor Clean Spectrometer-Entrance Mono-Energetic Muon Scan (`10 GeV – 5 TeV`)

All new simulations, digitizations, reconstructions, and reductions run on **HTCondor** using unmodified Tier-3 `17d5d485` (`FASERNU-04`, `OFLCOND-FASER-05`, `FTFP_BERT`, full detector geometry `FULL_DETECTORS` — zero geometry omissions!).

- **Beam & Kinematics**:
  - Uniform area disk: `radius_mm = 85.0` (`radius = -85.0` in `FaserParticleGun` -> uniform over $r_F \le 85\text{ mm}$, cleanly inside `rMax < 95 mm` Good95 cut, simultaneously populating clean non-overlap inner bore `r <= 50 mm` AND outer module overlaps `50 < r <= 85 mm`).
  - Paraxial beam divergence: `ang_distr = "EMThetaXY"`, `theta_x = [-0.002, +0.002] rad`, `theta_y = [-0.002, +0.002] rad` (realistic FASER `±2 mrad` spread so strip phase and incidence angle are smoothly sampled across wafers without excessive bore loss).
  - Deterministic seeding: `seed = 1300001 + task_index * 1009`, `run_number = 1300000 + task_index` (`random.seed(seed)` AND `gun["randomSeed"] = seed`).
- **Two Gun Starting Planes (Verified Zero-Material Air Gaps, §0.2.1)**:
  - **Scan 3ST (`z_F = -10.0 mm`)**: 14 energies **`[10, 15, 25, 40, 60, 100, 150, 300, 500, 1000, 1500, 2000, 3500, 5000] GeV`** × `2 charges (pdg = -13, +13)` × `4 shards` × `350 evts/shard` = **`112 jobs` (`39,200` evts, `2,800` evts/energy -> `2,000–2,650` Good95 tracks/energy, `< 1.8%` `IQR68` statistical uncertainty at EVERY energy!)**.
  - **Scan 4ST (`z_F = -1915.0 mm`, preserving real `18.046 X_0` Veto Pb wall + `1.5 m` Upstream Dipole + `Trigger`)**: 10 energies **`[15, 25, 40, 60, 100, 300, 1000, 2000, 3500, 5000] GeV`** × `2 charges` × (`6 shards` at `15, 25 GeV` for low-$p$ bending acceptance; `4 shards` at `40–5000 GeV`) × `350 evts/shard` = **`88 jobs` (`30,800` evts)**.
- **Multi-Arm Single-RDO Reconstruction Inside Every Worker (100% Event-by-Event Paired!)**:
  Each worker simulates `HITS` ONCE, digitizes `RDO` ONCE (deletes `HITS`), runs Pass R (Rotated Default ON) and Pass U (`--no-geometryRotation`) on the **exact same scratch `RDO`**, runs C++17 `stage13_gun_reduce`, deletes ALL scratch files, and publishes ONE compact Zstd-9 ROOT file (`< 1.2 MB`) + `summary.json` (`< 25 KB`) to EOS:
  - **Pass R on Scan 3ST** (`GeometryRotation=True`, `MaterialSource="RotatedInput"`):
    1. `rot_3st_fwd`: default `17d5d485` 3-station forward (`maskedLayers=[0..5]`), `writeMeasurements=True` on `ckf_summary`, plus `ckf1_summary` post-refit!
    2. `rot_3st_bwd`: default `17d5d485` 3-station backward (`maskedLayers=[0..5]`, `BackwardPropagation=True`), `ckf_summary` + `ckf1_summary`! (Paired with `rot_3st_fwd` to produce exact `rot_3st_merge` via `MergeTracksAlg` ordering!)
    3. **Prior-Inflation Ablation Arms (mounted in the EXACT same Pass R on `{10, 100, 1000, 3500} GeV`, 32 jobs, zero extra G4/Digi/Clusterization!)**:
       - `rot_3st_fwd_prior100`: `initialVarianceInflation=[100, 100, 10000, 10000, 100000]` (`covPhi: 1e-6 -> 1e-4`, `covTheta: 8.41e-6 -> 8.41e-4`, `covQOverP: 1e-5 -> 1e-3`) + `KalmanFitterTool1.SeedCovarianceScale = 1000.0` (refit diag `×10,000`).
       - `rot_3st_fwd_prior10k`: `initialVarianceInflation=[100, 100, 1000000, 1000000, 10000000]` (`×10⁴`) + `KalmanFitterTool1.SeedCovarianceScale = 10000.0` (refit diag `×100,000`).
  - **Pass U on Scan 3ST** (`GeometryRotation=False`, `MaterialSource="/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"`):
    - `unrot_3st_fwd`: `--no-geometryRotation` baseline (`ckf_summary` + `ckf1_summary`).
  - **Pass R on Scan 4ST** (`GeometryRotation=True`, `MaterialSource="RotatedInput"`):
    1. `rot_4st_fwd`: default `17d5d485` 4-station forward (`maskedLayers=[]`), `writeMeasurements=True`, `ckf_summary` + `ckf1_summary`.
    2. `rot_4st_bwd`: default `17d5d485` 4-station backward (`maskedLayers=[]`, `BackwardPropagation=True`), `ckf_summary` + `ckf1_summary` (yields exact `rot_4st_merge`).
    3. `rot_3st_fwd_paired`: 3-station forward (`maskedLayers=[0..5]`) on the EXACT same 4-station muons (direct event-by-event paired 4st-vs-3st ratio!).
  - **Pass U on Scan 4ST** (`GeometryRotation=False`):
    - `unrot_4st_fwd`: `--no-geometryRotation` 4-station forward (`ckf_summary` + `ckf1_summary`).

### 2.3 HTCondor Batch Table, Schedd Policy & Resource Budget

- **Schedd Selection Policy (STRICT)**: Query live `condor_status -schedd -af Name Machine TotalRunningJobs TotalIdleJobs MaxJobsRunning` and `condor_q -name <schedd> -totals` immediately before each submission using `rank_bigbird_schedds` from `scripts/submit_mr_matrix.py`. **HARD EXCLUDE `bigbird21.cern.ch`** unconditionally. Record query timestamp, ranked candidates, queue snapshot, submit file path, and cluster ID into `condor_manifest_<batch>.json`.
- **AFS vs EOS Placement**: `.sub`, copied `worker.sh`, `tasks.json` (copy), and stdio logs (`*.out`, `*.err`, `*.log`) strictly on AFS `~/condor/geoRotation_test/stage13_gluckstern/<batch>/` (`should_transfer_files = NO`, `initialdir = <AFS_BATCH_DIR>` — proven immune to `bigbird22` EOS-path rejections!). All physics outputs & manifests strictly on EOS `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/`.

| Batch ID | Purpose | Jobs | Events | `request_cpus` / RAM / Disk | `+JobFlavour` | Est. Job Wall | Parallel ETA | EOS Budget |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- |
| **`S13-B0`** | **Mandatory Canary Gate** (`3st` @ `10, 100, 1000, 5000 GeV` + `4st` @ `15, 100, 1000, 5000 GeV`, `250 evts/job`) | **8** | `2,000` | `1` / `4000 MB` / `8 GB` | `microcentury` | `4–12 min` | `~12 min` | `~8 MB` |
| **`S13-B1`** | **3-Station Clean Scan** (`z_F=-10.0 mm`, 14 energies × $\mu^\pm$ × 4 shards × 350 evts; incl. `prior100`/`prior10k` on 4 anchor energies) | **112** | `39,200` | `1` / `4000 MB` / `8 GB` | `longlunch` | `6–22 min` | `~25–35 min` | `~112 MB` |
| **`S13-B2`** | **4-Station Clean Scan** (`z_F=-1915.0 mm`, 10 energies × $\mu^\pm$, `18.05 X_0` Pb wall; incl. paired `3st_fwd` & `unrot_4st_fwd`) | **88** | `30,800` | `1` / `4000 MB` / `8 GB` | `longlunch` | `10–30 min` | `~30–45 min` | `~88 MB` |
| **`S13-B3`** | **Multi-Core Wrapup** (C++17 OpenMP per-track Billoir/GBL CRLB + Prong A merger + 10k bootstrap + 6 `faser-mpl-style` figures under `LCG_107`) | **1** | All `266k` | `8` / `12000 MB` / `10 GB` | `microcentury` | `5–10 min` | `~10 min` | `~15 MB` |
| **TOTAL** | **Complete Stage 13 Campaign** (`B1` & `B2` run in parallel after `B0` passes!) | **209** | **`72,000` new + `196k` Prong A** | — | — | — | **`~45–60 min`** | **`< 230 MB`** |

*(Canary Gate Rule: `S13-B1` and `S13-B2` MUST NOT be submitted until `S13-B0` passes 100% of canary checks: 8/8 `status=="ok"`, `|med(du_hit_mc)| < 2 µm` on EVERY side/station proving zero sign-flip bug, `0` refit-cursor desyncs, `|p_reco - p_prod|/p_prod` median `< 0.5%` at `100 GeV` confirming zero Trigger/FASERnu absorber before gun, peak RSS `< 3500 MB`, and `5 TeV` job walltime verified comfortably `< 45 min`! If `5 TeV` job walltime exceeds `45 min`, automatically double shard count at `3500/5000 GeV` to `175 evts/shard` before launching `B1`/`B2`!)*

---

## 3. Clean Module Split, Exact Interfaces, Schemas & File Ownership

Designed for **zero-collision parallel implementation** by `gemini-4-neon-high` workers. Each module owns strictly disjoint files.

### Module M1 — Geometry & Native ACTS Material Table Extractor
- **Owned Files**:
  - `scripts/stage13_dump_geometry_material.py`
  - `tests/test_stage13_geometry_material.py`
- **Execution**: 1-event Athena job on unmodified Tier-3 `17d5d485` (`FASERNU-04`, `OFLCOND-FASER-05`, `GeometryRotation=True`, `MaterialSource="RotatedInput"`), run once before compiling/running M2/M4 (takes `< 15 s`), writing outputs to `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/geometry/`.
- **Exact Method**:
  1. Uses Athena `FaserGeometryCfg` + `ActsTrackingGeometryToolCfg(flags)` (with `GeometryRotation=True`, `MaterialSource="RotatedInput"`) plus a lightweight `PyAthena`/cppyy C++ helper (`ROOT.gInterpreter.Declare` linking against live loaded `libFaserSCT_ReadoutGeometryLib.so` & `libFaserActsGeometryLib.so` — zero edits to `17d5d485`!) invoked in `initialize()`/`execute()` to iterate:
     - All **192 SCT wafers** (`station ∈ 0..3, layer ∈ 0..2, row ∈ 0..3, module ∈ {-1,+1}, side ∈ {0,1}`): extracts `wafer_id`, `geoId = (volume_id, layer_id, sensitive_id)` from `FaserActsTrackingGeometrySvc::getIdentifierMap()`, `center_F[3]`, `phiAxis_F[3]` (exact unit vector of reconstruction local `locX`), `etaAxis_F[3]`, `normal_F[3]`, `stereo_angle_rad = atan2(phiAxis_F.x, phiAxis_F.y)`, `width_mm`, `length_mm`, `thickness_mm`, `hitPhiDirection`, `hitEtaDirection`, `hitDepthDirection`, and active bounding box `[x_min_F, x_max_F, y_min_F, y_max_F]`.
     - All **12 ACTS material approach surfaces** (`vol ∈ {2,25,27,29}, lay ∈ {2,4,6}, app=1`): visits `trackingGeometry->visitSurfaces(...)`, reads the **real native decoded `surface->surfaceMaterial()->materialSlab(pos_active)`** AND `surface->transform(gctx)` on a 25-point `(x_F, y_F)` test grid (`r <= 100 mm`), and compares against Python JSON decoding of `material-maps-alma9-rotated-rowmajor.json.gz`.
- **Output Schemas**:
  - `wafer_geometry_FASERNU04.json`: `{"schema_version": 1, "geometry": "FASERNU-04", "conditions": "OFLCOND-FASER-05", "calypso_git_sha": "17d5d485...", "frame": "physical_faser_F_mm", "n_wafers": 192, "wafers": [{"station", "layer", "row", "module", "side", "volume_id", "layer_id", "sensitive_id", "center_F_mm", "phiAxis_F", "etaAxis_F", "normal_F", "stereo_angle_rad", "width_mm", "length_mm", "thickness_mm", "hitPhiDirection", "hitEtaDirection", "hitDepthDirection", "x_bounds_F_mm", "y_bounds_F_mm"}], "material_layers": [{"volume_id", "layer_id", "approach_id", "z_F_mm", "transform_rotation", "transform_translation"}]}`.
  - `acts_material_native_check.json`: per-surface `(vol, lay)` table of `25` `(x_F, y_F)` points comparing native ACTS `t/X0` vs Python/C++ JSON decoded `t/X0`, asserting `max_abs_diff < 1e-6` and `100%` bin-index parity!
- **Unit Test (`tests/test_stage13_geometry_material.py`)**: Verifies 192 unique `(vol, lay, sens)` keys, `|stereo_angle_rad|` within `20.0 ± 0.1 mrad` with opposite signs on `side 0` vs `side 1`, `|phiAxis_F| == 1`, orthogonality `phiAxis · normal == 0`, exact station centers (`-1860.15, +47.40, +1237.40, +2427.40 mm`), and native material closure `< 1e-6`.

### Module M2 — Exact 5-Level Theoretical & Billoir/GBL CRLB Engine
- **Owned Files**:
  - `analysis/stage13_crlb_engine.cpp`
  - `analysis/stage13_theory.py`
  - `tests/test_stage13_crlb_engine.py`
- **Build**: Compiled with `g++ -O3 -std=c++17 -Wall -Wextra -fopenmp analysis/stage13_crlb_engine.cpp $(root-config --cflags --libs) -lm -o <EOS_BIN>/stage13_crlb_engine` (uses Athena 24.0.41 ROOT + Eigen3 already in Athena/LCG include path, or self-contained Cholesky/LDLT SPD solver so zero external header fragility!).
- **CLI Interface**:
  - `stage13_crlb_engine --mode grid --field-map <FaserFieldTable_v2.root> --wafer-geom <wafer_geometry_FASERNU04.json> --acts-material <material-maps-alma9-rotated-rowmajor.json.gz> --g4-raytrace <g4_material_raytrace.json> --sigma-hit-mc-um <val> --sigma-w1-um <val> --sigma-w2-um <val> --sigma-w3p-um <val> --output <crlb_grid.json> --threads 8`
  - `stage13_crlb_engine --mode per-track --tracks-root <merged_or_shard.root> --field-map ... --wafer-geom ... --acts-material ... --sigma-hit-mc-um <val> --sigma-by-width <w1,w2,w3p> --output-root <tracks_with_crlb.root> --threads 8`
- **Required Computations**:
  - Exact Level 0 (`L0-hi`, `L0-std`, `L0-lo`), Level 1 (`L1-clean`, `L1-overlap`, `L1-aperture`), Level 2a (`L2a-ACTS` and `L2a-G4`, 3-station and 4-station+Pb, plus hypothetical `4st-no-Pb` reference), Level 2b (`L2b-global`, `L2b-width`, `L2b-sandwich`) on a dense 40-point logarithmic momentum grid (`10 GeV -> 5 TeV`) across canonical rays (`on-axis non-overlap`, `on-axis overlap`, `r<=50 mm` inner-bore average, `r<=85 mm` full-bore average).
  - Exact **per-track** evaluation (`--mode per-track`) reading each track's actual `(s1_x_F, s1_y_F, tx_F, ty_F, p_truth, q_true)` and exact hit wafer list + cluster widths, outputting `crlb_2a_acts_qop`, `crlb_2a_g4_qop`, `crlb_2b_global_qop`, `crlb_2b_width_qop`, `crlb_2b_sandwich_qop` (all in `GeV⁻¹`).
  - Built-in self-check (`--self-test`): (a) uniform-$B$, zero-MS, equally-spaced $M=18$ planes closes against exact $A_{18} = 32.3224$ to `< 1e-8`; (b) equal 3-station clustered planes closes against $A_{\text{3st}} = 16.000$ to `< 1e-8`; (c) pure-MS continuous limit approaches $C_\infty^{\text{KF}} = 1.0000$; (d) dense Billoir vs sparse GBL matches to `< 1e-10` on both 3-station and 4-station (`18 X_0` Pb wall); (e) sandwich variance strictly satisfies $\sigma_{\text{CRLB,2b-width}} \le \sigma_{\text{sandwich}}$.
- **`analysis/stage13_theory.py`**: Pure-Python reference implementation of Level 0 / Level 1 + waterfall factor calculator + cross-check harness against `stage13_crlb_engine`.

### Module M3 — Clean Muon Gun Athena Runner (Sim + Digi + Multi-Arm Reco)
- **Owned Files**:
  - `configs/stage13_muon_gun_runner.py`
  - `tests/test_stage13_muon_gun_config.py`
- **Subcommands**:
  1. `simulate`: Runs `FaserParticleGunCfg` + `G4FaserAlgCfg` on unmodified Tier-3 `17d5d485` (`FASERNU-04`, `OFLCOND-FASER-05`, `FTFP_BERT`, `FULL_DETECTORS`, `SingleParticle`, `radius = -85.0 mm`, `EMThetaXY ±0.002 rad`, `gun_z_mm = -10.0` [3-st] or `-1915.0` [4-st]), writes `HITS.pool.root` + `sim_meta.json`.
  2. `digitize`: Runs `FaserSCT_DigitizationCfg` (`EnableTruth = True`, `NumberOfCollisions = 0.0`), writes `RDO.pool.root` (preserving `McEventCollection#*`, `FaserSiHitCollection#SCT_Hits`, `TrackerSimDataCollection#*`, `FaserSCT_RDO_Container#*`, `xAOD::FaserEventInfo#*`) + `digi_meta.json`.
  3. `reconstruct`: Accepts `--frame rotated|unrotated`, `--scan-mode 3st|4st`, `--include-prior-ablation` (`bool`), `--input <RDO>`, `--output-dir <dir>`, `--events <N>`.
     - Sets `TrackingGeometry.GeometryRotation = (frame == "rotated")` and `TrackingGeometry.MaterialSource = "RotatedInput"` (rotated) or `"/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"` (unrotated).
     - Runs shared `FaserSCT_ClusterizationCfg` -> `TrackerSpacePointFinderCfg` -> `SegmentFitAlgCfg` -> `GhostBustersCfg` ONCE per pass.
     - Mounts each isolated `CKF2Cfg` arm with uniquely cloned private sub-tools (`TrackSeed`, `CreateTrkTrackTool`, `KalmanFitterTool1`, `KalmanFitterTool1.CreateTrkTrackTool`, `RootTrajectorySummaryWriterTool`, `KalmanFitterTool1.RootTrajectorySummaryWriterTool`), enabling **BOTH** pre-refit `*_ckf_summary.root` (with `writeMeasurements=True` on the primary rotated forward arm!) AND post-refit `*_ckf1_summary.root`!
     - On `--include-prior-ablation` (`rot_3st_fwd_prior100`, `rot_3st_fwd_prior10k`), sets `initialVarianceInflation` AND `ckf.KalmanFitterTool1.SeedCovarianceScale` (`1000.0`, `10000.0`) explicitly, and logs the effective applied `covLoc0/1/Phi/Theta/QOverP` and `SeedCovarianceScale` in `FASER_EFFECTIVE_CONFIG_JSON` + `reco_meta.json`!
     - Also runs a lightweight `PyAthena.Alg` (`TruthGunExtractAlg`) writing `truth_gun.json` (`source_entry, event_nr, pdg, charge, x0_F, y0_F, z0_F, px0_GeV, py0_GeV, pz0_GeV, p0_GeV, tx0_F, ty0_F`) directly from `TruthEvent` (primary particle, `< 10 ms/500 evts`).
- **Unit Test (`tests/test_stage13_muon_gun_config.py`)**: Pure-Python checks verifying gun-z guardrails (rejecting `z_F ∈ [-65, -16.25]` Trigger zone and `z_F ∈ [-3163, -1925.68]` FASERnu zone!), exact `SeedCovarianceScale` & `initialVarianceInflation` values for all arms, frame homogeneity guard, and deterministic seed collision freedom across all 200 tasks.

### Module M4 — Compiled C++17 Worker Tuple & Micro-Hit Reducer
- **Owned Files**:
  - `analysis/stage13_gun_reduce.cpp`
  - `analysis/build_stage13_bins.sh`
  - `tests/test_stage13_gun_reduce.py`
- **Build (`build_stage13_bins.sh`)**: Compiles BOTH `stage13_gun_reduce` (M4) and `stage13_crlb_engine` (M2) inside Athena 24.0.41 with `g++ -O3 -std=c++17 -Wall -Wextra -fopenmp ... $(root-config --cflags --libs) -lm`, placing frozen binaries in `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/bin/`.
- **CLI Interface**:
  `stage13_gun_reduce --reco-dir <dir> --truth-json <truth_gun.json> --wafer-geom <wafer_geometry_FASERNU04.json> --shard-id <id> --scan-mode 3st|4st --beam-p-gev <p> --pdg <pdg> --arms <csv_arm_list> --primary-hit-arm <rot_3st_fwd|rot_4st_fwd> --output-root <compact.root> --output-json <summary.json>`
- **Exact Compact ROOT Schema (`compact.root`, Zstd level 9, `< 1.2 MB/shard`)**:
  1. **`tracks_s13` TTree** (1 row per `(source_entry, arm_id, stage)` where `stage ∈ {0: pre_refit_ckf, 1: post_refit_ckf1, 2: merge_ckf1}`):
     - Event & Truth (physical FASER frame $F$, `GeV`, `mm`): `shard_hash/l`, `source_entry/I`, `event_nr/i`, `scan_mode/B` (`3` or `4`), `beam_p_GeV/F`, `pdg/I`, `q_true/B`, `p_truth_GeV/D`, `qop_truth_GeVinv/D`, `x0_F_mm/F`, `y0_F_mm/F`, `z0_F_mm/F`, `tx0_F/F`, `ty0_F/F`, `s1_x_F_mm/F`, `s1_y_F_mm/F`, `s1_z_F_mm/F`, `n_sihits_primary/s`, `n_sihits_s1/b`, `n_sihits_s2/b`, `n_sihits_s3/b`, `n_sihits_ift/b`.
     - Arm & Reconstruction: `arm_id/S`, `stage/B` (`0=ckf`, `1=ckf1`, `2=merge`), `frame_rot/B`, `has_track/b`, `refit_ok/b`, `is_good95/b`, `n_meas/s`, `n_outliers/s`, `n_holes/s`, `ndf/s`, `chi2_ndof/F`, `rmax_hit_mm/F`, `n_maj_hits/s`, `purity/F`, `q_reco/B`, `qop_fit/D`, `err_qop_fit/D`, `res_qop_norm/D` (`(qop_fit - qop_truth)/|qop_truth|`), `pull_qop_true/D` (`(qop_fit - qop_truth)/err_qop_fit`), `p_reco_GeV/D`, `loc0_fit_mm/F`, `loc1_fit_mm/F`, `tx_F_fit/F`, `ty_F_fit/F`, `ref_z_F_mm/F`, `n_clus_w1/b`, `n_clus_w2/b`, `n_clus_w3p/b`, `f_2strip/F`, `wafer_vol_vec` (`vector<uint8_t>`), `wafer_lay_vec` (`vector<uint8_t>`), `wafer_sens_vec` (`vector<uint16_t>`), `wafer_rdo_vec` (`vector<uint8_t>`). *(Storing the exact hit `(vol, lay, sens, rdo_size)` vectors per track enables exact per-track Level-2a/2b/sandwich CRLB with `< 40 B/track` after Zstd-9!)*
  2. **`hits_micro` TTree** (1 row per primary-matched cluster on `primary_hit_arm`, **100% sign-bug-free!**):
     - `source_entry/I`, `beam_p_GeV/F`, `q_true/B`, `station/B`, `layer/B`, `row/B`, `module/B`, `side/B`, `volume_id/b`, `layer_id/b`, `sensitive_id/s`, `rdo_size/b`, `num_particles/b`, `on_track/b`, `du_hit_mc_mm/F` (`(r_clus_F - r_sihit_F) · phiAxis_F`), `du_hit_check_mm/F` (`locX_clus - hitPhiDir * siHitLocY`, cross-checked `< 0.1 µm`!), `sihit_x_F_mm/F`, `sihit_y_F_mm/F`, `sihit_z_F_mm/F`, `tx_hit_F/F`, `ty_hit_F/F`, `meas_chi2/F`.
  3. **`summary.json`**: Shard provenance, exact event/track counts, refit success/fallback counts, `du_hit_mc` median & `IQR68` per side (`0` vs `1`) and per `rdo_size` (`1, 2, >=3`), quick `res_qop_norm` median & `IQR68` per arm/stage, and `max(|du_hit_mc - du_hit_check|)` assertion!
- **Exact `ckf` ↔ `ckf1` Cursor Alignment & `merge` Logic**:
  - For each event `i` in `ckf_summary.root`, let `n_sel = track_nr.size()`. Read the next `n_sel` entries sequentially from `ckf1_summary.root`, asserting `ckf1.event_nr == ckf.event_nr` on every single entry! If `ckf1.hasFittedParams` has size 1 and is true, record `refit_ok = 1` with `ckf1` fitted parameters; if empty (refit failed -> `CKF2.cxx:328` fallback), record `refit_ok = 0` and copy the pre-refit `ckf` track into `stage=1` (matching real `CKFTrackCollection` StoreGate behavior verbatim!).
  - For `stage = 2` (`merge`), select between `fwd` (`stage=1`) and `bwd` (`stage=1`) using exact `MergeTracksAlg.cxx:97-107` ordering: larger `n_meas`, tie-broken by smaller `chi2_ndof`!

### Module M5 — HTCondor Worker, Submitter & Multi-Core Wrapup Launcher
- **Owned Files**:
  - `scripts/stage13_gun_worker.sh`
  - `scripts/submit_stage13_gluckstern.py`
  - `scripts/submit_stage13_wrapup.py`
- **Key Features**:
  - `stage13_gun_worker.sh`: Idempotent completion check (`summary.json` `status=="ok"` + non-empty `compact.root`), clears positional args (`set --`) before sourcing Athena `24.0.41` + Tier-3 `17d5d485/setup.sh`, runs `simulate -> digitize -> rm HITS -> reconstruct (rotated) -> reconstruct (unrotated) -> rm RDO -> stage13_gun_reduce -> atomic cp/mv to EOS`, records `peak_rss_kb` and per-step walltimes, cleans `WORK_ROOT` via `trap cleanup EXIT`.
  - `submit_stage13_gluckstern.py`: Supports `--phase canary|full`, `--batch b1_3st|b2_4st|all`, `--dry-run`, `--submit`, `--resubmit-missing`, `--exclude-schedd`. Queries live schedds (hard-excluding `bigbird21.cern.ch`), freezes scripts + binaries + `wafer_geometry_FASERNU04.json` into EOS `frozen/`, writes `.sub` + logs strictly on AFS `~/condor/geoRotation_test/stage13_gluckstern/`, saves `condor_manifest_<phase>.json`.
  - `submit_stage13_wrapup.py`: Submits 8-CPU, 12 GB RAM `microcentury` job running `stage13_crlb_engine --mode grid`, `stage13_crlb_engine --mode per-track`, `stage13_prong_a_extract.py`, `stage13_analyze.py`, and `stage13_figures.py` under `LCG_107` + `faser-mpl-style`.

### Module M6 — Prong A Extractor, Statistical Analysis Engine & 6-Figure `faser-mpl-style` Suite
- **Owned Files**:
  - `analysis/stage13_prong_a_extract.py`
  - `analysis/stage13_analyze.py`
  - `analysis/stage13_figures.py`
  - `tests/test_stage13_analysis.py`
- **Analysis Deliverables (`stage13_summary.json`, `bin_counts.json`, `figures/`)**:
  - Complete 4-metric Golden Sanity tables across all 14 (3-st) and 10 (4-st) Prong B energy points, plus `S11-B4` (6 points), `S11-B1` (150k muons in 10 log-$p$ bins), `S11-B2` (30k $A'\to e^+e^-$), and Stage 12 cross-checks.
  - All 3 width estimators (`IQR68/2`, `3σ-clipped core`, `RMS`) + 10,000-replicate bootstrap 95% CIs (vectorized NumPy/OpenMP across 8 cores, `< 30 s`).
  - Exact $\mu^+/\mu^-$ shrinkage slope $1-\lambda(p)$ and offset $\delta\kappa_0(p)$ at every energy point.
  - Exact microscopic hit-resolution audit: $\sigma_{\text{hit,MC}}$ by cluster width (`1`, `2`, `>=3`, inclusive), by wafer (`18`/`24`), by $|\tan\theta_y|$, stereo front-vs-back Pearson & Spearman correlation $\rho(du_{s0}, du_{s1})$, and track $\sigma(q/p)$ vs 2-strip cluster fraction $f_{2\text{-strip}}$ at `2–5 TeV`.
  - Prior-inflation ablation table (`default` vs `prior100` vs `prior10k`) comparing BOTH `pre-refit CKF` and `post-refit KalmanFitterTool1` on $\sigma_{\text{emp}}$, $\sigma_{\text{KF}}$, $\sigma_{\text{pull}}$, and $1-\lambda$.
  - Selection & overlap stratification table (`all fitted` vs `Good95` vs `r<=50 mm & n_meas==18` vs `n_meas>=20`), including per-track CRLB-normalized width $\text{Width}([\hat{\kappa}-\kappa_{\text{true}}]/\sigma_{\text{CRLB,2b}}^{(n)})$.
  - Exact multiplicative waterfall decompositions at `60 GeV` (MS-dominated) and `2000 GeV` (measurement-dominated).

---

## 4. Independent Pre-Compile / Pre-Submission Code-Review Units (`RU-01` – `RU-07`)

Before ANY C++ compilation, Athena execution, or HTCondor job submission, a fresh **`gemini-4-neon-xhigh`** reviewer MUST audit every review unit **Line 1 to EOF** against first-principles physics, official `17d5d485` Calypso source, and `AGENTS.md` guardrails, issuing an explicit `[APPROVED]` or `[CHANGES REQUIRED]` verdict:

| Review Unit | Files Audited (Line 1 to EOF) | Reference Truth Checked Against | Mandatory Blocking Gates |
| --- | --- | --- | --- |
| **RU-01** | `scripts/stage13_dump_geometry_material.py`<br>`tests/test_stage13_geometry_material.py` | `FaserActsTrackingGeometrySvc.cxx`, `FaserActsLayerBuilder.cxx`, `SiDetectorElement.cxx`, `RotatedMaterialMap.py` | Native ACTS `ISurfaceMaterial::materialSlab()` called on live `17d5d485` geometry; exact `phiAxis_F` & `hitPhiDirection` dumped for all 192 wafers; `< 1e-6` native-vs-JSON closure. |
| **RU-02** | `analysis/stage13_crlb_engine.cpp`<br>`analysis/stage13_theory.py`<br>`tests/test_stage13_crlb_engine.py` | `rk4_field_reference.cpp`, `FaserFieldTable_v2.root`, `Acts/Material/Interactions.hpp`, Gluckstern (1963), Billoir (1984), Kleinwort (2012), Drasal–Riegler (2018) | Exact CODATA $c_B = 0.299792458$; exact $M$-vs-$N$ convention ($A_{18}=32.3224, A_{\text{3st}}=16.0$); dense Billoir == sparse GBL `< 1e-10`; both `L2a-ACTS` and `L2a-G4` (Lynch–Dahl global log) implemented; `vol=2, lay=6` `17.984 X_0` Pb wall included in 4-st; Huber–White sandwich variance verified $\ge$ `L2b-width`. |
| **RU-03** | `configs/stage13_muon_gun_runner.py`<br>`tests/test_stage13_muon_gun_config.py` | `CKF2Config.py`, `CKF2.cxx`, `KalmanFitterTool.h/.cxx`, `CircleFitTrackSeedTool.h`, `g4_material_raytrace.json` | Exact air-gap gun planes `z_F = -10.0 mm` (3-st) & `-1915.0 mm` (4-st) enforced; unmodified Tier-3 `17d5d485` only; `KalmanFitterTool1.SeedCovarianceScale` (NOT `RefitCovarianceScale`); BOTH `ckf_summary` (`writeMeasurements=True`) and `ckf1_summary` enabled with uniquely cloned tools; no half-rotated frame/material state possible. |
| **RU-04** | `analysis/stage13_gun_reduce.cpp`<br>`analysis/build_stage13_bins.sh`<br>`tests/test_stage13_gun_reduce.py` | `RootTrajectorySummaryWriterTool.cxx`, `CKF2.cxx`, `MergeTracksAlg.cxx`, `stage11_tuple_reduce.cpp` | Sign-bug-free 3D projection `du_hit_mc_mm = (r_clus_F - r_sihit_F) · phiAxis_F` + `< 0.1 µm` cross-check against `hitPhiDir * siHitLocY`; exact sequential `ckf <-> ckf1` cursor alignment + refit-fallback preservation; exact `MergeTracksAlg` ordering; active-to-FASER frame inverse `(-z_A, y_A, x_A)` verified for both rotated and unrotated arms. |
| **RU-05** | `scripts/stage13_gun_worker.sh`<br>`scripts/submit_stage13_gluckstern.py`<br>`scripts/submit_stage13_wrapup.py` | `scripts/sazhang_val_worker.sh`, `scripts/submit_sazhang_val.py`, `scripts/submit_mr_matrix.py` | `bigbird21.cern.ch` hard-excluded; live `condor_status`/`condor_q` logged to manifest; AFS-only `.sub`/logs/initialdir; `set --` before `setup.sh`; immediate scratch `HITS`/`RDO` deletion + `trap cleanup EXIT`; atomic EOS writes; idempotent `--resubmit-missing`. |
| **RU-06** | `analysis/stage13_prong_a_extract.py`<br>`analysis/stage13_analyze.py`<br>`tests/test_stage13_analysis.py` | `stage11_muon_gun_sim.py`, `stage11_tuple_reduce.cpp`, `validation_summary.json` | Zero Eddington bias (strictly binned in $p_{\text{truth,S1}}$); all 3 width estimators (`IQR68/2`, `3σ-core`, `RMS`) + 10k bootstrap CIs; exact $\mu^+/\mu^-$ $1-\lambda(p)$ & $\delta\kappa_0(p)$; exact `S11-B4` & `S11-B1/B2` schema matching; zero `t_p` seed bug usage. |
| **RU-07** | `analysis/stage13_figures.py` | `analysis/sazhang_val_wrapup.py`, `roadmap/05_reference_figures.md`, `faser-mpl-style` | All 6 English figures use `faser-mpl-style`; PNG (300 dpi) + per-figure vector PDF + multi-page `stage13_all_figures.pdf` + `bin_counts.json`; every plot declares frame, surface, units, sample, selection, entries, and `[THEORETICAL BOUND]` tags; numerical reconciliation against `stage13_summary.json` passes to `< 1e-6`. |

---

## 5. Visualization Suite (`faser-mpl-style`) & Workbook Deliverable

### 5.1 Six Publication-Grade English Figures (`<EOS_OUT>/figures/`)

All figures rendered under `LCG_107` with `faser_mpl_style.use_faser_style("faser")`, exported as:
- Per-figure raster `.png` (`300 dpi`)
- Per-figure vector `.pdf`
- Consolidated multi-page presentation deck `stage13_all_figures.pdf`
- Machine-readable `bin_counts.json` (preserving `counts`, `sumw`, `sumw2`, `underflow`, `overflow`, `invalid`, `raw_entries`, `finite_entries`, and plotted curve tables)

| Fig ID | Filename Stem | Physical Story & Exact Panels |
| --- | --- | --- |
| **Fig 1** | `fig01_resolution_vs_gluckstern_crlb` | **Flagship Log-Log $\sigma(q/p)/|q/p|$ vs $p_{\text{truth,S1}}$ (`10 GeV – 5 TeV`)**: Top panel overlays Level-0 naive ambiguity band (`L0-lo..L0-hi` + `L0-std` anchor), Level-1 3-station clustered Gluckstern (+ MS/meas asymptotes), Level-2a (`23.094 µm`) & Level-2b ($\sigma_{\text{hit,MC}}$) exact Billoir/GBL CRLB with shaded **"Forbidden Unbiased Super-Resolution Zone"** below Level-2b, FASER PRL 131 benchmarks (`2.1%, 4.7%, 16.4%`), Calypso `17d5d485` KF-reported $\sigma_{\text{KF}}$ and empirical `IQR68/2`, `3σ-core`, `RMS` (Prong B `3st_fwd` Rotated ON & Unrotated `--no-geometryRotation` + Prong A `S11-B4` exact local $p_{\text{G4}}(S1)$ overlay). Bottom ratio panel: $\eta_{\text{CRLB}} = \sigma_{\text{emp}}/\sigma_{\text{CRLB,2b}} \ge 1.00$ and $\kappa_{\text{KF}} = \langle\sigma_{\text{KF}}\rangle/\sigma_{\text{CRLB,2a}}$. |
| **Fig 2** | `fig02_two_regime_waterfall` | **Two-Regime Multiplicative Waterfall Decomposition (`60 GeV` MS-dominated & `2000 GeV` Measurement-dominated)**: Exact step-by-step bridge `L0 Naive -> Effective B_eff L^2 -> 3-Station Clustering (×0.704) -> Exact 3D Field & S2-MS (L2a ACTS vs G4) -> 2-Strip Charge Sharing (L2b) -> Misspecified-KF Sandwich -> Overlaps (N_meas>18) -> Observed Calypso 17d5d485 (IQR68 / core / RMS)`. |
| **Fig 3** | `fig03_golden_sanity_and_prior_ablation` | **4-Panel Golden Sanity Proof**: **(a)** Pull width $\sigma_{\text{pull}}(p)$ (`pre-refit CKF` vs `post-refit KF`, overlaid with $\sigma_{\text{hit,MC}}/23.094$ high-$p$ asymptote); **(b)** Curvature bias & exact $\mu^+/\mu^-$ shrinkage slope $1-\lambda(p)$ contrasting clean `p_G4(S1)` vs upstream-contaminated `100116/100117` `p_prod`; **(c)** Prior-inflation ablation (`Default` vs `prior100` vs `prior10k`) at `{10, 100, 1000, 3500} GeV` for pre-refit CKF and post-refit KF; **(d)** Selection & overlap stratification (`all fitted`, `Good95`, `r<=50 mm & n_meas==18`, `n_meas>=20`) normalized by per-track Level-2b CRLB. |
| **Fig 4** | `fig04_microscopic_sct_hit_resolution` | **4-Panel Microscopic 18-Wafer SCT Cluster Truth Closure (Sign-Free)**: **(a)** Single-hit residual $du_{\text{hit,MC}}$ by cluster width (`1`, `2`, `>=3` strips, inclusive) vs hardcoded `23.094 µm`; **(b)** Per-wafer $\sigma_{\text{hit,MC}}$ across all 18/24 wafers and vs $|\tan\theta_y|$; **(c)** Front-vs-back stereo wafer residual correlation (`side 0` vs `side 1`, Pearson $\rho$) proving independent noise; **(d)** Multi-TeV (`2–5 TeV`) track $\sigma(q/p)$ vs per-track 2-strip cluster fraction $f_{2\text{-strip}}$ overlaid with exact Level-2b & sandwich predictions. |
| **Fig 5** | `fig05_four_station_ift_pb_screening` | **3-Station vs 4-Station (`IFT + S1–S3`) Pb-Screened Resolution (`15 GeV – 5 TeV`)**: Top panel compares 3-st CRLB/Calypso, naive no-Pb 4-st curve, **exact `18.05 X_0` Pb-screened Billoir/GBL 4-st CRLB**, and real Calypso `17d5d485` 4-st (`fwd/bwd/merge/unrot`) + Stage 12 `100116/100117` cross-check. Bottom ratio panel: $\sigma_{4\text{st}}(p)/\sigma_{3\text{st}}(p)$ exposing the `~0.5–1 TeV` Pb-screening crossover. |
| **Fig 6** | `fig06_panorama_charge_rotation_species` | **4-Panel Physics Panorama**: **(a)** $\mu^+$ vs $\mu^-$ resolution symmetry & charge misID rate up to `5 TeV`; **(b)** Rotated Default ON vs Unrotated `--no-geometryRotation` paired ratio (Prong B + Prong A `S11-B1`); **(c)** Mode comparison (`3st`/`4st` × `fwd`/`bwd`/`merge`) cross-checked with Stage 12; **(d)** $\mu^\pm$ at CRLB vs $A'\to e^+e^-$ (`110033`/`110051`) bremsstrahlung excess above muon CRLB. |

### 5.2 Final Chinese Workbook Report & Acceptance Criteria

- **Workbook Path**: `/eos/home-x/xcheng/FASER/geoRotation_test/workbook/2026-12-09_stage13_gluckstern_resolution.md` (written in clear natural Chinese per `AGENTS.md`, keeping English technical terms; embeds all 6 primary PNGs and links full PDF/JSON/summary artifacts).
- **Stage 13 Sign-Off Acceptance Gates (ALL Must Pass)**:
  1. **Zero Calypso Patch Integrity**: `git -C /tmp/sazhang_mr_wt status` clean, `HEAD == 17d5d485789c67ff384141cfd1882231fce3e28f`, loaded `.so` logs confirm 100% unmodified Tier-3 `17d5d485` libraries.
  2. **Native Material & Geometry Closure**: All 192 wafers extracted; native ACTS `ISurfaceMaterial` lookup matches standalone CRLB decoder to `< 1e-6` across all 12 layers; `du_hit_mc` sign-check `< 0.1 µm` on `100%` of hits.
  3. **CRLB Mathematical Closure**: Dense Billoir vs sparse GBL `< 1e-10`; uniform-$M$ & 3-station analytical limits `< 1e-8`; `L2b-width <= L2b-sandwich <= L2a` everywhere.
  4. **Statistical & Physical Sanity Verdict**: Every Prong B energy point achieves `< 2.5%` relative uncertainty (`< 2.0%` on 3-st `IQR68/2`); 100% of energy points satisfy:
     - Zero bias & zero prior shrinkage: $|1 - \lambda(p) - 1| < 0.015$ (post-refit `KF`), $|\text{med}(r_{q/p})| < 0.01$;
     - No violation of physical CRLB: $\eta_{\text{CRLB}}(p) = \sigma_{\text{emp}} / \sigma_{\text{CRLB,2b}} \ge 1.00$ (within statistical uncertainty) across both pooled and clean non-overlap (`r<=50 mm, n_meas==18`) strata;
     - KF covariance honesty: $\kappa_{\text{KF}}(p) = \langle\sigma_{\text{KF}}\rangle / \sigma_{\text{CRLB,2a-ACTS}} \in [0.97, 1.03]$, converging onto `1.00 ± 0.015` under `SeedCovarianceScale = 1000`;
     - Prior-inflation invariance: inflating `covPhi`/`covQOverP` $\times 100$ and `SeedCovarianceScale` $10 \to 1000$ changes post-refit $\sigma_{\text{emp}}(q/p)$ by `< 0.5%` (consistent with zero).
  5. **Cross-Prong Consistency**: Prong B `3st_fwd` (pre-refit CKF) agrees with Prong A `S11-B4` (`15–1000 GeV` vs exact `p_G4(S1)`) within statistical uncertainties, and `4st/3st` Pb-screened scaling quantitatively explains Stage 12's `6.12% -> 5.26%` improvement on `100116`.
  6. **Visual & Artifact Audit**: All 6 figures reconciled numerically against `stage13_summary.json`, visually inspected for legibility/clipping, EOS footprint `< 230 MB`, `python3 -m unittest discover -s tests -v` passing, and clean Conventional Commit landed.
