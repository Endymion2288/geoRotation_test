# Stage 11 Master Physics Investigation Blueprint (Tasks 1, 2, 3, 4, 7, 8)

- **Document Status**: Frozen Execution Blueprint (Phase 1 Sign-Off)
- **Author / Chief Architect**: `@phys-planner` (Neon XHigh), synthesizing & cross-checking `@phys-scout` ([02_code_data_recon.md](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_plan/02_code_data_recon.md), `#106`) and `@phys-ideator` ([01_physics_ideation.md](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_plan/01_physics_ideation.md), `#107`) directly against `mr/integration` C++/Python source, `geomDB_sqlite`, `Trench.gdml`, `FaserFieldTable_v2.root`, and live Wave 4 HTCondor wall-time telemetry.
- **Date**: 2026-11-28
- **Scope**: Six deep physics & reconstruction validation investigations answering FASER collaborator questions (Oscar, Michaela, Tomo), running **strictly in parallel with** and **completely isolated from** the ongoing Wave 4 MR-refactor campaign (`bigbird20.cern.ch`, `@condor-val`, `@condor-watcher`, `@architect`).

---

## 0. Software Baselines, Hard Guardrails & Phase 1 Cross-Verified Findings

### 0.1 Frozen Read-Only Software & Data Baselines

| Component | Exact Path / Commit | Mutability Policy |
| --- | --- | --- |
| Standalone `mr/integration` (primary baseline) | `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/run` (source `/tmp/mr_wt_integration`, commit `e74961b0caf0`) | **STRICTLY READ-ONLY** (never edit or rebuild) |
| Standalone `mr/geo-rotation` | `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr1_geo_rotation/run` (commit `c6efcb2e`) | **STRICTLY READ-ONLY** |
| Clean official `master` | `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c/run` (commit `9efc808c`) | **STRICTLY READ-ONLY** |
| Ongoing Wave 4 results | `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/` | **STRICTLY READ-ONLY** (zero interference with Wave 4!) |
| Unrotated material map | `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json` | Frozen |
| Rotated row-major material map | `/eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_master_sync_v1/material/material-maps-alma9-rotated-rowmajor.json` | Frozen (byte-identical to `mr/integration` package `.json.gz`) |
| 3D magnetic field map | `/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/MagneticFieldMaps/FaserFieldTable_v2.root` | Frozen (`FASERNU-04` / `OFLCOND-FASER-05`, `Dipole_Scale = 1.0`) |
| Stage 11 EOS results root | `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/` | Target EOS output budget **`< 450 MB`** total |
| Stage 11 HTCondor submit root | `~/condor/geoRotation_test/stage11_physics_tasks/` | Lightweight `.sub` only; logs & outputs strictly on EOS |

### 0.2 Hard Scientific & Repository Guardrails (`AGENTS.md` + Phase 1 Audits)

1. **Real Calypso Reconstruction Only**: Every production/ablation tracking result, efficiency, resolution, charge-ID metric, and acceptance plot MUST come from real Calypso components (`mr_integration/run` or documented isolated diagnostic overlays built off `e74961b0caf0`). Analytical curves, independent RK4 trajectory references, 1D energy-loss transport convolutions, and per-seed Oracle hit-association runs MUST carry explicit **`[DIAGNOSTIC-ONLY]`** or **`[ANALYTICAL REFERENCE]`** tags in metadata, figure titles/legends, and workbook text — never mixed with or presented as production reconstruction.
2. **Coordinate Frames, Reference Planes & Units**: Every figure, table, and JSON MUST explicitly declare:
   - Frame: Physical FASER `F: (x_F, y_F, z_F)` vs Rotated ACTS `A: (x_A, y_A, z_A) = (z_F, y_F, -x_F)`;
   - Reference surface: seed `targetSurface` (`z_F = minSeed->minZ - 10 mm`), individual SCT wafer (`18` sensors `S1L0_s0 .. S3L2_s1`), or station center (`z_F = 47.4, 1237.4, 2427.4 mm`);
   - Units: `GeV` (`p`), `GeV^-1` (`q/p`; note `RootTrajectoryStatesWriterTool` writes `t_eQOP` in `1/MeV`!), `mm`, `mrad`, `T`;
   - Truth definition: `p_prod` (HepMC production vertex) vs `p_disc` (last discrete `TruthEvent` continuation vertex) vs `p_G4_local` (true instantaneous Geant4 momentum at the plane).
3. **Mandatory `RootSeedWriteTool.cxx` Bug Guard**: Verified at `RootSeedWriteTool.cxx:907-922` that `m_t_p.clear()` and `m_t_pT.clear()` are missing at end-of-event. **NEVER read `t_p` or `t_pT` from `seeds.root`**; disable those branches via `SetBranchStatus` and compute seed truth momentum exclusively via `1.0 / fabs(t_QoverP)` (in GeV) or direct `TruthEvent` lookup.
4. **Collision-Proof Event & Truth Identity**: Never deduplicate MC events by `event_nr` (reused within single RDO files). Use `EventKey = (dataset_id, canonical_file_id, source_entry)` and `TruthParticleKey = (EventKey, canonical_barcode)` where `canonical_barcode = (bc == 0 ? 0 : bc % 1000000)`. Primary truth matching uses `SCT_SDO_Map` majority cluster purity `>= 0.70` (systematic checks at `0.50` and `0.90`); **reconstructed charge and momentum NEVER enter primary matching**.
5. **No False "Pure Rotation" Covariance Claims**: `U0_baseline` (`covPhi = 0.1089 rad^2`, static pole floor) and `R0_rot_only` (`covPhi = 8.41e-6 rad^2`, MR1 isotropic spherical-to-equatorial Jacobian) do NOT share identical finite prior covariance across all angles; always disclose exact seed covariances and pair `U0 vs R0` (native MR1 transition) alongside `U6 vs R6` / `U7 vs R7` (matched anisotropic physical-slope covariance: `sigma_ty = 1.0e-4, sigma_tx = 2.9e-4 rad`, `sigma_loc0 = 0.019, sigma_loc1 = 0.9 mm`).
6. **Complete Visual & Statistical Deliverables**: All figures in **English** (titles, axes, legends, annotations), saved per task as: (i) per-figure `.png` (300 dpi), (ii) per-figure vector `.pdf`, (iii) multi-page task report `.pdf`, (iv) machine-readable `bin_counts.json` / `summary.json` (preserving `counts`, `sumw`, `sumw2`, `underflow`, `overflow`, `invalid`, `raw_entries`, `finite_entries`, exact selection & sample coverage). All figures must pass numerical reconciliation against frozen summaries AND visual inspection before Stage 11 sign-off. Final consolidated report written in **Chinese** at `workbook/2026-11-28_stage11_physics_investigations.md`.

### 0.3 Key Phase 1 Cross-Checked Discoveries Already Anchoring Stage 11

1. **Zero-Free-Parameter 6-Digit Accounting of `0.473662 T` (Corrected & Verified Arithmetic)**:
   - Exact `FASERNU-04` station centers: `z1 = 47.4 mm`, `z2 = 1237.4 mm`, `z3 = 2427.4 mm` (`L = 1190.0 mm`). Central & Downstream `Dipole-03` spans: `[137.4, 1137.4] mm` and `[1337.4, 2337.4] mm` (`L_m = 1000.0 mm` each).
   - Exact Green's tent-kernel boxcar fraction: $\frac{1}{L^2}\int_{\text{mag}} \min(z-z_1, z_3-z)\,dz = \frac{590{,}000 + 590{,}000}{1{,}416{,}100} = \mathbf{0.8332745}$.
   - Multiplying by the actual `FaserFieldTable_v2.root` Halbach core field (`0.5680 T`) gives **`0.473300 T`** (`c=0.3`); adding real Halbach fringe fields in the gaps/stations shifts this by **`+658 µT`** to **`0.473958 T`** (3-pt); 9-point `±30 mm` Taubin segment weighting adds **`+7 µT`** to **`0.473965 T`**; replacing hardcoded `0.3` in `seedMomentumFromRadius` by CODATA $c = 0.299792458$ multiplies by `0.99930819` (**`-328 µT`** -> **`0.473637 T`**); averaging over the inner Halbach bore (`110051` profile) adds **`+25 µT`** -> **`0.473662 T`** exact to `1 µT`!
2. **Hidden `TrenchAndWall` Concrete Slab Upstream of `VetoNu` (Task 4)**:
   - 100% of muon primaries in `100044`, `100116`, `100117` originate at `z_F = -3990.0 mm` (live 50-event RDO audit), with discrete G4 vertices already at `z_F = -3974.8, -3832.9 mm`.
   - Verified directly in `TrenchDetectorFactory.cxx:98` and `Trench.gdml:200-255`: logical volume `TrenchAndWall` places solid `Concrete` ($\rho = 2.40\text{ g/cm}^3$) upstream of the `trenchOutline` cavity edge (`z_F ≈ -3162.8 mm`), adding `~827 mm` (`~198.5 g/cm^2`, `~7.4 X_0`) to the `1,766 g/cm^2` (`252.2 X_0`) VetoNu + FASERnu W/Emulsion/SSteel + IFT + Veto 100 mm Pb + Trigger stack (`~1,965 g/cm^2`, `~259.6 X_0` total upstream of S1). Task 4 Step 2 starts with a 1-event live `G4Navigator` ray-trace from `z_F = -3990.0` to `+2650.0 mm` to measure exact geometry thicknesses without assumptions.
3. **Verdict on New MC Generation**:
   - **Task 4 Step 4b (Local-Truth Muon G4)**: **YES — targeted small batch REQUIRED** (`6,000` events across 6 monoenergetic points × $\mu^\pm$, `24` Condor shards, `~25 min`), because zero `TrackRecordCollection` exists in EOS RDO/HITS and `FaserSiHit` stores no local $|\mathbf{p}|$ (`16%` of `100116` muons have `nP = 1` with zero G4 continuation vertices).
   - **Task 2 (Large Particle Gun MC)**: **NO large new MC needed** — existing MC24 (`100116, 100117, 100044, 110051, 110033`, covering `10 GeV – 3.5 TeV`, $e^\pm/\mu^\pm$, $r \le 100\text{ mm}$) combined with Task 1's 10,000-ray L4/L5 scan and Task 4b's uniform-aperture $r \le 100\text{ mm}$ 6,000-event muon gun covers 100% of `(x, y, p, angle, q)` phase space.

---

## 1. Shared Data Reuse & Empirical Timeout-Proof HTCondor Compute Strategy

### 1.1 Exact Reuse of Wave 4 vs What Stage 11 Must Generate

- **100% Reused Read-Only from Wave 4 (`0` Re-Runs)**:
  - All `overlay` (36 Tier-2 + 322 full shards), `real_data`, `mc24_genie`, and `pixel_preshower_110051` ROOT/JSON outputs.
  - All 16-arm global counts, `states_9layer` (`test_pResolution`) histograms, `U2/R2`, `U5/R5`, `U6/R6` individual-arm deltas, and within/cross-frame paired JSONs in `wave4_mr_integration_e74961b0/shards/` — used directly as **exact cross-check anchors** for Stage 11's shared compact-tuple pass!
- **Why One Shared Compact-Tuple Pass Is Needed**: Wave 4 deletes raw `summary/states/seeds.root` on worker scratch and stores only aggregated per-shard JSONs (no per-track 2D correlations, no per-track local `B_eff`, no fine per-momentum-bin residual histograms, no seed-level charge confusion, no 18-wafer-unmerged `s0/s1` states, and no fixed-covariance `U_134_fixedcov`/`R_134_fixedcov` or leave-one-out `U7_no_localtan`/`R7_no_localtan`/`R7_no_smooth` arms).
- **Zero-Redundancy Architecture**: One shared worker-side C++17 OpenMP reducer (`analysis/stage11_tuple_reduce.cpp`) runs inside `mr_integration/run` jobs, deletes all raw Athena ROOTs on scratch immediately, and writes one compact Zstd-compressed flat ROOT file (`< 1.5 MB/shard`, `< 450 MB` total on EOS) containing four schemas:
  1. `truth_particles`: `(file_id, source_entry, event_nr, barcode, pdg, charge, is_fiducial, p_prod, px/py/pz_prod, vtx_x/y/z_F, p_disc_st1, z_disc_st1, p_disc_s2, z_disc_s2, p_disc_min, st1_x/y/z_F, st1_tx/ty_F, st2_x/y_F, st3_x/y_F, r_max_truth, dR_s1_pair, dy_s1_pair)`
  2. `seeds_compact`: `(file_id, source_entry, arm_id, seed_idx, n_stations, n_clusters, r_taubin_mm, cx_mm, cy_mm, chi2, q_seed, p_seed, loc0_mm, loc1_mm, phi_act, theta_act, tx_F, ty_F, origin_z_F, maj_bc, n_maj_hits, purity, is_pure_3st, t_qop_extrap, t_charge_extrap, t_loc0, t_loc1, t_tx_F, t_ty_F, max_shared_prev_clusters)` *(strictly skipping buggy `t_p`/`t_pT` branches!)*
  3. `tracks_compact`: `(file_id, source_entry, arm_id, track_nr, seed_nr, has_fit, is_good95, n_meas, n_outliers, n_holes, ndf, chi2_ndof, rmax_hit, q_reco, qop_fit, err_qop_fit, pull_qop_fit, p_reco, loc0_fit, loc1_fit, tx_F_fit, ty_F_fit, ref_z_F, maj_bc, n_maj_hits, purity, hit_hash64, n_wrong_hits_all, n_wrong_hits_s1, n_wrong_hits_s2, n_wrong_hits_s3, t_p_extrap, t_charge_extrap)`
  4. `wafer18_states` *(written for all `110051`/`110033` tracks passing `NDF>9 && chi2/NDF<25` + `100116`/`100117`/`100044` `f00` 10k slices; 9-layer exact `test_pResolution` TH1 JSON saved on ALL shards!)*: `(file_id, source_entry, arm_id, track_nr, seed_nr, maj_bc, purity, is_good95, pass_macro_cut, n_states, [18-wafer ordered arrays: station, layer, side, wafer_seq_idx, is_wrong_hit, hit_bc, hit_npart, du_hit_truth_mm, res_x_hit, pull_x_hit, t_qop_GeVinv, qop_prt, qop_flt, qop_smt, loc0_prt/flt/smt, phi_prt/flt/smt, theta_prt/flt/smt, err_qop_prt/flt/smt])`.

### 1.2 Empirically Grounded Sharding, Schedd Selection & Acceleration Plan

Live measurements from `wave4_mr_integration_e74961b0/shards/*/summary.json` (2026-11-28 12:12 CET) exposed exact runtime & memory envelopes:
- `100116`/`100117` (10k evts × 8 arms): median `16–18 min`, max `35 min`, peak RSS `3.8 GB` -> request `4500 MB`.
- `100044` (streamed `7.6 GB` file, 10k evts × 8 arms): median `1.0 h`, max `7.7 h`, peak RSS `1.2 GB` -> **shard to `2,500 evts × ≤ 4 arms` (`tomorrow`)**.
- `110051` (1k evts × 8 arms + states): median `2.0 h`, max `8.0 h` (hit `workday` limit in Wave 4!) -> **shard to `500 evts × 3–4 arms` (`tomorrow`)** (`~35–75 min/job`).
- `110033`: median `52 min`, max `6.8 h` -> **shard to `500 evts × 3–4 arms` (`tomorrow`)** (`~15–35 min/job`).
- `110038` (heavy 100 MeV vertexing): max `7.9 h` even at 250 evts -> **shard to `250 evts × 4 arms` (`tomorrow`, `5000 MB`, `12 GB`)** (`~45–90 min/job`).

**Schedd & Acceleration Policy**:
- **Primary Stage 11 Schedd**: **`bigbird22.cern.ch`** (live check 12:12 CET: `1,371/10,055` running, `118` idle, **zero overlap** with Wave 4's `bigbird20.cern.ch`).
- **Hard-Excluded Schedd**: **`bigbird21.cern.ch`** (known EOS mount failure). **Backup**: `bigbird16.cern.ch`.
- **Mandatory Smoke Gate (`S11-B0`)**: Before submitting any bulk batch, run `1` canary job on `bigbird22.cern.ch` (`100` evts `110051` + EOS write check + Wave 4 cross-check).
- **Local Compute (`lxplus905.cern.ch`, 28 CPU cores)**: Note that `cupy`/`torch`/`numba` are NOT installed in default Python 3 (`numpy 1.23.5`, `scipy 1.9.3`, `matplotlib 3.4.3`, `uproot 5.6.9` ARE installed). Therefore **DO NOT depend on Python GPU packages** — compile ALL heavy post-processing (`rk4_field_reference.cpp`, `muon_eloss_transport.cpp`, `stage11_tuple_reduce.cpp`, `stage11_wafer18_reduce.cpp`, `stage11_paired_bootstrap.cpp`) with **`g++ -O3 -std=c++17 -fopenmp`** using 28 threads on `lxplus905` (10,000-replicate event-cluster paired bootstrap completes in `< 1 s`, 100% deterministic and dependency-free!).

### 1.3 Complete Stage 11 Arm Registry & Minimal HTCondor Batch Table

**15 Core/Control Arms in Shared Compact-Tuple Pass** (same-frame grouped into 4 compact arm-groups):
- `G1_U_core` (`GeometryRotation=False`): `U0_baseline`, `U1_smoothing`, `U3_localtan`, `U4_seedb`
- `G2_U_comb` (`GeometryRotation=False`): `U_134_fixedcov` (`U0` + `Smooth + B=0.473662 + LocTan`, **fixed `U0` covariance**), `U7_no_localtan` (`U7` with `UseLocalTangent=False`), `U7_all_mr2`
- `G3_R_core` (`GeometryRotation=True`): `R0_rot_only`, `R1_smoothing`, `R3_localtan`, `R4_seedb`
- `G4_R_comb` (`GeometryRotation=True`): `R_134_fixedcov` (`R0` + `Smooth + B=0.473662 + LocTan`, **fixed `R0` covariance**), `R7_no_localtan` (`R7` with `UseLocalTangent=False`), `R7_no_smooth` (`R7` with `IsolateCandidateSmoothing=False`), `R7_all_stage09`
- *(Plus `G_T4_mat` on `100116 f00 [0,10000)` only: `R7_all_stage09`, `R7_eloss_off`, `R7_ms_off`, `R7_eloss_ms_off` for Task 4 Step 4a!)*

| Batch ID | Software Build | Datasets & Exact Slices (Cal / Val Split) | Sharding & Arm-Groups | Jobs | Flavour / RAM / Disk | Expected Job Wall | Feeds Tasks |
| --- | --- | --- | --- | ---: | --- | --- | --- |
| **`S11-B0`** | `mr_integration/run` | `110051 f00 [0,100)` smoke gate | 1 job (`G3_R_core`) | **1** | `espresso` / `4500 MB` / `8 GB` | `~3 min` | Infra EOS & Wave 4 gate |
| **`S11-B1`** | `mr_integration/run` | `100116` `f00..f04 [0,10k)` (`50k`; `f00..01` Cal / `f02..04` Val)<br>`100117` `f00..f04 [0,10k)` (`50k`; `f00..01` Cal / `f02..04` Val)<br>`100044` `f00 [0,25k)` Cal + `f01 [0,25k)` Val (`50k`)<br>+ `100116 f00 [0,10k)` `G_T4_mat` | `100116/117`: `5k/chunk × 2 frames` = `40`<br>`100044`: `2.5k/chunk × 4 groups` = `80`<br>`G_T4_mat`: `5k/chunk × 1` = `2` | **122** | `116/117/mat`: `workday`<br>`100044`: `tomorrow`<br>`4500 MB` / `8 GB` | `10–45 min` | **Tasks 1, 2, 3, 4, 7, 8D** |
| **`S11-B2`** | `mr_integration/run` | `110051` `f00..f19 [0,1k)` (`20k`; `f00..09` Cal / `f10..19` Val)<br>`110033` `f00..f04 [0,2k)` (`10k`; `f00..01` Cal / `f02..04` Val)<br>`110038` `f00..f04 [0,2k)` (`10k`, 2 groups: `U0/U3/U7nl/U7`, `R0/R3/R7nl/R7`) | `110051`: `500/chunk × 4 groups` = `160`<br>`110033`: `500/chunk × 4 groups` = `80`<br>`110038`: `250/chunk × 2 groups` = `80` | **320** | `tomorrow`<br>`4500 MB` (`110038`: `5000 MB`)<br>`10 GB` (`110038`: `12 GB`) | `20–90 min` | **Tasks 1, 2, 3, 7, 8A, 8B** |
| **`S11-B3`** | `diag_task8_oracle/run` (isolated overlay) | `110051` `f00..f19` (`20k`) + `110033` `f00..f04` (`10k`)<br>`DiagnosticOracleHitMode ∈ {0, 1, 2, 3}` | `110051`: `500/chunk × 3 arms (R0,R1,R7)` = `120`<br>`110033`: `1k/chunk × 2 arms (R0,R7)` = `20` | **140** | `tomorrow`<br>`4500 MB` / `10 GB` | `25–60 min` | **Task 8C** (Oracle Hit Assoc.) |
| **`S11-B4`** | `diag_task4_g4/run` (isolated overlay) | Full `FASERNU-04` G4+Digi+Reco local-truth muon gun (`z=-3990 mm`, uniform $r \le 100\text{ mm}$)<br>6 energies `{15,30,60,150,400,1000} GeV` × `mu+/mu-` × `500` evts = `6,000` evts | `250 evts/shard` × `24` shards (reconstructed with `R0`, `R7`, `R7_eloss_off`) | **24** | `workday`<br>`4000 MB` / `10 GB` | `15–25 min` | **Task 4 Step 4b**, **Task 2** outer-bore |
| **Local** | `lxplus905` (28 cores) | Task 1 `L1–L5` + RK4 ref (`10k` rays); Task 4 `G4Navigator` ray-trace + GMS 1D transport; C++17 OpenMP bootstrap | Local 28-thread C++17 / PyAthena | **0** | Interactive (`< 5 min`) | `< 5 min` | **Tasks 1, 2, 3, 4, 7, 8** |
| **TOTAL** | — | **`196,000` unique MC events** across 6 DSIDs + 6k local-truth gun | 4 parallel batches on `bigbird22.cern.ch` | **607** | Max batch ETA **`~2.0–2.5 h`** | Zero timeout risk | **All 6 Tasks** |

---

## 2. Task-by-Task Concrete Implementation Specifications

### Task 1 — Effective B-Field Calibration Validity & Root Cause (`0.55 T` vs `0.473662 T`)

**Collaborator Questions Answered**:
- **Oscar (Circularity)**: Did `0.55 T` enter circle fitting, seed selection, track selection, or truth matching?
- **Michaela (Tunable Parameter)**: Is `0.473662 T` a genuine sagitta-equivalent effective field or an arbitrary tunable parameter compensating an algorithmic/geometric bias? Does it generalize beyond 3-station forward (`4-station IFT`, `2-station`)?

**Exact Scripts & C++ Tools**:
1. `analysis/rk4_field_reference.cpp` (compiled `-O3 -std=c++17 -fopenmp` against ROOT): Standalone 4th-order Runge-Kutta Lorentz integrator (`h = 0.5 mm`) directly reading `FaserFieldTable_v2.root` (`BFieldMap`, trilinear interpolation, exact CODATA $c = 0.299792458$) + exact Green's tent-kernel integrator + exact copy of `CircleFit::circleFit` (Chernov-Taubin) for cross-checking `L1–L4` independently of ACTS.
2. `patches/Stage11FieldLadderHelper.cxx` (compiled against read-only `mr_integration/run`, zero edits to `mr/integration`): Athena C++ helper invoking REAL `FaserActsExtrapolationTool`, `SCT_DetectorManager`, `CircleFit::circleFit`, and `CircleFitTrackSeedTool` on identical phase-space grids (`10,000` rays covering $p \in [10, 3000]\text{ GeV}$, $q = \pm 1$, $r \le 100\text{ mm}$, $|\theta_{X,Y}| \le 30\text{ mrad}$) across:
   - **L1**: Ideal uniform $B_x = -0.55\text{ T}$ analytical helix at exact station planes `(47.4, 1237.4, 2427.4) mm` + 3-pt `CircleFit`.
   - **L2**: Uniform $B_x = -0.55\text{ T}$ + real `SCT_DetectorManager` station centers + 9-pt `±30 mm` tangent `fakePositions` (`CircleFitTrackSeedTool.cxx:564-566`).
   - **L3**: Piecewise top-hat dipoles (`[137.4, 1137.4]` and `[1337.4, 2337.4] mm`, field-free gaps) at both `0.550 T` and `0.5680 T` + 9-pt `CircleFit`.
   - **L4**: Real 3D `FaserFieldTable_v2.root` via **(a)** real `FaserActsExtrapolationTool` (`InteractionEloss=False, MS=False`), **(b)** independent `rk4_field_reference.cpp`, and **(c)** Green's tent-kernel integral — PLUS **4-station (`IFT + S1 + S2 + S3`, `z0 = -1860.15 mm`)** and **2-station (`S1+S2`, `S2+S3`)** effective field integrals!
   - **L5**: L4 rays intersected with the 18 real `SCT_DetectorManager` stereo wafers ($\pm 20\text{ mrad}$), quantized to $80\,\mu\text{m}$ strip pitch, fed through real `SegmentFitAlg` + `CircleFitTrackSeedTool`.
   - **L6**: Full MC24 reconstruction (`S11-B1` & `S11-B2`: `110051, 110033, 100116, 100117, 100044`), comparing pure 3-station seeds vs `SeedStripFieldFit` (`E3` reference from Wave 4) and demonstrating explicitly both **(a)** non-circularity (`R0 vs R4` seeds have 100% bit-identical `r_taubin`, `chi2`, `selectedSeeds`, `charge`, and `< 0.1%` fixed-hit smoothed shift) and **(b)** how the historical `|p_seed/p_truth - 1| < 0.1` `good-seed` gate induced the `-11.7%` conditional shift under `0.55 T`.
3. `scripts/run_task1_bfield_ladder.py` & `analysis/task1_bfield_rootcause.py`: Orchestrates L1–L6, verifies circularity table against `00_shared_tuples`, writes `summary.json`, `bin_counts.json`, and all English figures.

**Exact Figures List (`task01_bfield/`)**:
1. `fig01_field_profile_and_tent_kernel`: On-axis & off-axis $B_x(z_F)$ from `FaserFieldTable_v2.root`, `Dipole-03` & station `z` geometry overlay, and Green's tent kernel $W(z)$ showing exact visual origin of the `83.33%` filling factor.
2. `fig02_bfield_waterfall_6digits`: Parameter-free waterfall accounting from `0.550000 T` -> `0.568000 T` (Halbach core) -> `0.473300 T` (boxcar gaps) -> `0.473958 T` (fringe) -> `0.473965 T` (9-pt Taubin) -> `0.473637 T` (CODATA $c/0.3$) -> `0.473662 T` (inner-bore average).
3. `fig03_six_level_ladder_closure`: Side-by-side median $B_{\text{local}}$ and $(p_{\text{seed}} - p_{\text{truth}})/p_{\text{truth}}$ across `L1 -> L2 -> L3 -> L4 (ACTS vs RK4 vs Green) -> L5 -> L6`, plus 3-station vs 4-station (`IFT`) vs 2-station $B_{\text{eff}}$.
4. `fig04_non_circularity_proof`: Event-by-event `R0 (0.55 T)` vs `R4 (0.473662 T)` proving exact `0.0` delta in `R_taubin`, `chi2`, `charge`, and fixed-hit CKF smoothed $p$ (`|Δp/p| < 0.1%`), contrasted with the `good-seed` selection-conditioning bias panel.

**Exact Pass/Fail Verification Criteria**:
- **Circularity Pass**: Across `100%` of paired `R0` vs `R4` events in `S11-B1/B2`, seed count, `r_taubin_mm`, `chi2`, `q_seed`, and `origin_z_F` match to `< 1e-12` (0-ULP); on exact same-hit tracks (`C1`), median `(p_R4 - p_R0)/p_R0` is `< 0.1%`.
- **Physics Closure Pass**: On-axis L4 ACTS `EigenStepper`, standalone RK4 (`h=0.5 mm`), and Green's tent integral agree within **`< 50 ppm` (`< 25 µT`)** across `10 GeV – 3 TeV`; total accounting reproduces `0.473662 T` within `< 0.02%` with **zero fitted parameters**.

---

### Task 2 — Effective B-Field Stability & Kinematic Dependence

**Collaborator Questions Answered (Tomo)**:
- Is `B_eff = 0.473662 T` stable across momentum (`p`, `p_bend`, `p_T`), angles (`thetaX`, `thetaY`), transverse coordinates (`x_F`, `y_F`), charge (`+`/`-`), particle species (`e-, e+, mu-, mu+`), material effects, and MC samples?
- Does a recalibrated or kinematic-dependent `B_eff` outperform scalar `0.473662 T` on strictly held-out validation data? Is additional Particle Gun MC required?

**Exact Scripts, Statistical Formulas & Split Protocol**:
1. `analysis/task2_bfield_stability.py` (reads `00_shared_tuples/` + `task01_bfield/` L4/L5 + `task04_muon_eloss/` `S11-B4` local-truth gun; calls `stage11_paired_bootstrap` C++17 OpenMP binary):
   - Zero-circularity estimator: $B_{\text{local}} = p_{\text{ref}} / (0.3 \times 10^{-3}\, R_{\text{Taubin}}\text{ [mm]})$, evaluated separately for **(a)** $p_{\text{ref}} = p_{\text{prod}}$, **(b)** $p_{\text{ref}} = p_{\text{bend,local}}$ (deconfounded: unradiated $e^\pm$ with $p_{\text{disc,min}}/p_{\text{prod}} \ge 0.99$; muons corrected by Task 4 MPV/median AND directly verified on Task 4b exact $p_{\text{G4,S1}}$), and **(c)** beam-$p_T = \sqrt{p_{x,F}^2 + p_{y,F}^2}$.
   - **Fine Logarithmic Momentum Bins**: `[10, 20, 35, 50, 75, 100, 150, 250, 400, 700, 1200, 3000] GeV`.
   - **Mandatory Non-Gaussian Metrics** (in every bin, for `0.55 T` vs `0.473662 T`, at both Seed & Post-CKF Track level, with 10,000-replicate event-cluster bootstrap 95% CIs): `median`, `IQR_68 = (Q84 - Q16)/2`, `Q95(|r|)`, `f(|r| > 0.20)`, `f(r < -0.50)`.
   - **Strict Disjoint File-Level Calibration vs Validation Split**:
     - `Calibration (Cal)`: `110051 f00..f09` (`10k`), `110033 f00..f01` (`4k`), `100116 f00..f01` (`20k`), `100117 f00..f01` (`20k`), `100044 f00 [0,25k)` (`25k`) -> total `79k` events (`f00 [0,100)` subset reproduces historical `0.473662 T`).
     - `Independent Validation (Val)`: `110051 f10..f19` (`10k`), `110033 f02..f04` (`6k`), `100116 f02..f04` (`30k`), `100117 f02..f04` (`30k`), `100044 f01 [0,25k)` (`25k`) -> total `101k` strictly untouched events (zero shared files/entries!).
   - **4 Models Compared on Held-Out `Val`**: `M0` (`0.55 T`), `M1` (`0.473662 T`), `M2` (fresh global median $\hat{B}_{\text{cal}}$ fit on `Cal`), `M3` (2D Laplace harmonic spatial fit $B_{\text{har}}(x_F, y_F) = B_0 + \alpha_2(x_F^2 - y_F^2) + \alpha_4(x_F^4 - 6x_F^2 y_F^2 + y_F^4)$ fit on `Cal`, benchmarked against zero-parameter `FaserFieldTable_v2` map).

**Exact Figures List (`task02_stability/`)**:
1. `fig01_beff_vs_momentum_deconfounded`: $B_{\text{local}}$ vs $p_{\text{truth}}$, $p_{\text{bend}}$, and beam-$p_T$ across `e-, e+, mu-, mu+` showing raw $p_{\text{prod}}$ (artificial $+3\text{ GeV}/p$ muon rise + $e^\pm$ brem tail) vs local $p_{\text{st1}}$ (flat across `10 GeV – 1+ TeV`).
2. `fig02_beff_vs_angles_and_charge`: $B_{\text{local}}$ vs $\theta_X$, $\theta_Y$, charge sign (`+` vs `-`), and MC sample (`110051, 110033, 100116, 100117, 100044`, plus Task 4b gun), overlaid with analytical $1 - \frac{1}{2}t_x^2 + t_y^2$.
3. `fig03_beff_2d_spatial_and_kinematic_maps`: 2D $(x_F, y_F)$ map of measured MC $B_{\text{local}}$ vs exact `FaserFieldTable_v2.root` Halbach Laplace saddle (`25 ppm` flat for $r \le 60\text{ mm}$; `-5.36%` at `(|x|=95, 0)`, `+0.87%` at `(0, |y|=95) mm`) + 2D $(p, |\theta|)$ stability map.
4. `fig04_per_pbin_residuals_055_vs_04737`: Multi-panel per-momentum-bin seed & post-CKF residual distributions (`0.55 T` vs `0.473662 T`) with annotated `median`, `IQR68`, `Q95`, and tail fractions.
5. `fig05_cal_vs_val_model_comparison`: Strict held-out Validation comparison of `M0`, `M1`, `M2`, `M3` on both seed-level and post-CKF track-level metrics, plus explicit phase-space coverage audit heatmap.

**Exact Pass/Fail Verification Criteria**:
- **Split Integrity**: Assert 0 shared `(dataset_id, canonical_file_id)` keys between `Cal` and `Val`.
- **Stability Criterion**: For $r \le 75\text{ mm}$ and local $p_{\text{st1}} \in [15, 1000]\text{ GeV}$, clean unradiated `B_local` variation across species, charge, and momentum bins stays within `< 0.5%` (consistent with `0.473662 T` + analytical Halbach map).
- **Model Selection Gate**: Adopt `M3` over scalar `M1/M2` ONLY if held-out **post-CKF** `IQR68` or `f(|r|>0.2)` improves by $> 3\sigma_{\text{bootstrap}}$; otherwise document formally that scalar `0.4737 T` (or physics-based `SeedStripFieldFit` for $r > 80\text{ mm}$ / 4-station) is preferred without kinematic tuning.

---

### Task 3 — Seed Direction Reconstruction (Chord vs Local Tangent) & Charge Identification

**Collaborator Questions Answered (Tomo)**:
- What is the exact analytical bias of S1->S2 chord vs local circle tangent, and do old/new implementations evaluate on the identical physical reference plane?
- How does Calypso determine charge sign end-to-end, and what is the **single-factor isolated** effect of `UseLocalTangent` OFF vs ON on seed-level & track-level Charge ID, conditional & unconditional Charge Confusion Matrices, and Dark Photon 2-track / OS / SS / charge-swap rates?

**Exact Scripts & Formulas**:
1. `analysis/task3_tangent_charge.py` (reads `00_shared_tuples/` + `FaserFieldTable_v2.root` integral from Task 1 + `stage11_paired_bootstrap`):
   - **Analytical Verification**: Compare measured clean-seed $\Delta t_y = t_{y,\text{seed}} - t_{y,\text{truth}}$ and $\Delta y_{\text{orig}}$ vs exact formula:
     $$\Delta t_y^{\text{chord}}(z_1) = -\frac{q\,\Lambda_1(x,y)}{p_{\text{bend}}}\,, \quad \Lambda_1(0,0) = 85.593\text{ MeV}\cdot\text{rad}\,, \quad \Delta y_{\text{orig}} = -\Delta z_0\,\Delta t_y\,,$$
     and directly measure the tiny `zEval = origin` fringe over-rotation $\delta t_y^{\text{fringe}} \approx +q\,(3.8\text{ MeV}\cdot\text{rad})/p$ (`~22x` smaller than chord bias!).
   - **Reference-Plane Audit**: Verify `|origin_z_F(OFF) - origin_z_F(ON)| == 0.0 mm` for `100%` of matched events in both `U` and `R` frames.
   - **Dual Single-Factor Isolation** (holding B-field, covariance, smoothing, NaN-guard 100% fixed!):
     - **Add-One-In**: `R0_rot_only` vs `R3_localtan` AND `U0_baseline` vs `U3_localtan`
     - **Leave-One-Out at Production Tight `sigma_phi = 100 µrad`**: **`R7_no_localtan` vs `R7_all_stage09`** AND **`U7_no_localtan` vs `U7_all_mr2`**
   - **Mandatory Charge Confusion & Efficiency Tables** (for ALL 4 species `e-, e+, mu-, mu+` across `110051, 110033, 110038, 100116, 100117`):
     - **Seed-Level** & **Track-Level** `2×2 Conditional` (truth-matched Good95) Confusion Matrix: `Charge ID eff = N(q_reco==q_true)/N_matched`, `misID = N(q_reco!=q_true)/N_matched`.
     - **Seed-Level** & **Track-Level** `2×3 Unconditional` (full fiducial denominator $N_{\text{fid}}$): `Reco +`, `Reco -`, `Unreconstructed/Lost`, so efficiency loss can NEVER hide as improved conditional charge purity!
     - Explicit count of 1-station fallback seeds (`charge=+1, p=9999999 GeV`) and post-CKF `KalmanFitterTool1` refit fallbacks.
   - **Dark Photon Pair Topology (`110051`, `110033`, `110038`)** binned vs $p_{\text{min}} = \min(p_{e^+}, p_{e^-})$ and Station-1 pair separation $\Delta R_{\text{S1}}, |\Delta y_{\text{S1}}|$:
     - 2-track fiducial reco eff (`N_good >= 2`), Opposite-Sign (`OS`: `q1*q2 < 0`), Same-Sign (`SS++` and `SS--`), and **True Double-Flip `e+e-` Charge-Swap Rate** (`OS` events where *both* $e^+$ and $e^-$ flipped sign simultaneously!).

**Exact Figures List (`task03_tangent/`)**:
1. `fig01_chord_vs_tangent_analytical_closure`: Measured $\Delta t_y$ (`\Delta\phi_A`) and $\Delta y_{\text{orig}}$ vs $1/p_{\text{bend}}$ split by $e^-, e^+, \mu^-, \mu^+$ for `UseLocalTangent=OFF` vs `ON`, overlaid with exact $\mp 85.593\text{ MeV}\cdot\text{rad}/p$ and `zEval=origin` fringe curve.
2. `fig02_seed_track_charge_confusion_matrices`: Side-by-side `2×3 Unconditional` and `2×2 Conditional` Charge Confusion Matrices (Seed & Track) for `R0 vs R3` and `R7_no_localtan vs R7_all_stage09` across `e±` and `mu±`.
3. `fig03_charge_id_and_qop_vs_momentum`: Conditional & unconditional Charge ID eff, misID rate, and signed `q/p` residual vs `p_truth` (`10 GeV – 3 TeV`) for `U0/U3`, `R0/R3`, `U7nl/U7`, `R7nl/R7`.
4. `fig04_dark_photon_pair_os_ss_swap`: `110051` + `110033` + `110038` 2-track, `OS`, `SS++`/`SS--`, and true double-flip charge-swap rates vs $p_{\text{min}}$ and Station-1 separation $\Delta R_{\text{S1}}$.

**Exact Pass/Fail Verification Criteria**:
- Reference plane `origin_z_F` difference is `0.0 mm` across `100%` of paired events (`0` exceptions).
- `UseLocalTangent=ON` reduces clean-seed `|med(Δt_y)|` by `> 10×` across all 4 species and eliminates charge-antisymmetric $\Delta t_y$ slope against $1/p_{\text{bend}}$ to within the `< 5 MeV·rad/p` fringe residual.
- Both `R0 -> R3` and `R7_no_localtan -> R7` report paired McNemar $p$-values and 10k event-cluster bootstrap CIs on unconditional Charge ID eff, misID, and Dark Photon OS/SS/swap rates.

---

### Task 4 — Muon Energy Loss & MC Truth Reference Bias

**Collaborator Questions Answered (Tomo — strictly analytical first before targeted MC!)**:
- Where exactly is MC truth momentum defined in Calypso RDOs/writers?
- Does first-principles PDG/NIST muon energy loss (Bethe-Bloch ionization Mean/Median/Landau-Vavilov MPV + Bremsstrahlung/pair/photonuclear radiative losses) through real `FASERNU-04` materials quantitatively explain the observed negative momentum bias on `100116`, `100117`, `100044`?
- What is the exact split between Geant4 physical energy loss vs ACTS `CkfEnergyLoss` / `CkfMultipleScattering`?

**Exact 4-Step Implementation**:
1. **Step 1 — Truth Data Model Audit** (`analysis/task4_muon_eloss.py` §1): Codifies `@phys-scout`'s live RDO/HITS/writer audit table (`z_F = -3990.0 mm`, zero `TrackRecordCollection`, `InteractionEloss=False` in `FaserActsExtrapolationTool`, `t_eQOP` in `1/MeV` from HepMC production vertex).
2. **Step 2 — Exact `G4Navigator` Material Ray-Trace + PDG/GMS 1D Slab-Transport**:
   - `scripts/probe_full_g4_material.py`: 1-event live initialized `FASERNU-04` Calypso `G4Navigator` ray-trace from **`z_F = -3990.0 mm` to `+2650.0 mm`** across a 25-point `(x_F, y_F)` grid covering $r \le 100\text{ mm}$ (linked against `mr_integration/run` — NEVER old `geoRotation_calypso`!), recording exact non-overlapping interval-by-interval thicknesses & $X_0$ for `I0 (TrenchAndWall Concrete)`, `I1 (VetoNu + FASERnu front steel)`, `I2 (FASERnu W + Emulsion + Polystyrene + back steel)`, `I3 (IFT)`, `I4 (Veto scint + 100 mm Pb)`, `I5 (Trigger + air)`, `I6 (S1)`, `I7 (S2)`, `I8 (S3)` — zero double-counting!
   - `analysis/muon_eloss_transport.cpp` (C++17 `-O3 -fopenmp`, 28 threads): Exact PDG/NIST Bethe-Bloch with Sternheimer density effect $\delta(\beta\gamma)$, Landau-Vavilov-Bichsel MPV & straggling distribution, plus Groom–Mokhov–Striganov (*ADNDT* **78**, 2001) differential cross sections for muon Bremsstrahlung, direct $e^+e^-$ pair production, and photonuclear interactions, propagated slab-by-slab across `I0..I8` (`200,000` Monte Carlo transport rays per energy on `E ∈ [10, 3000] GeV`, runtime `< 3 s`!), outputting exact **Pure-Ionization Landau MPV**, **Full-Transport MPV**, **Median $\Delta E_{\text{med}}$**, **Total Mean $\langle \Delta E \rangle$**, **IQR68**, and **Q95** per interval and cumulatively!
3. **Step 3 — Quantitative Comparison Against Observed Bias on `100116`, `100117`, `100044`** (`S11-B1`):
   - Overlay analytical $-\Delta E_{\text{MPV}}/p$, $-\Delta E_{\text{med}}/p$, and $-\langle\Delta E\rangle/p$ directly onto measured per-momentum-bin median & mean $(p_{\text{reco}} - p_{\text{prod}})/p_{\text{prod}}$ across `10 GeV – 3 TeV`.
   - Test the **9-layer Depth-Invariance Signature**: measure `med[(p_smt - p_prod)/p_prod]` at `S1L0 .. S3L2` (`18` wafers) verifying `< 0.05%` drift inside S1–S3 (`< 4 MeV/p`), proving `> 99.8%` of the GeV-scale bias occurs upstream of Station 1!
4. **Step 4 — Two-Tier Independent MC Validation**:
   - **Step 4a (Zero New G4, using `S11-B1`)**: (i) Re-reference `100116/100117/100044` to last upstream `TruthEvent` discrete continuation vertex `p_disc_st1` (collapsing radiative tail to continuous sub-threshold ionization peak); (ii) compare `R7_all_stage09` vs `R7_eloss_off`, `R7_ms_off`, `R7_eloss_ms_off` (`100116`, 10k evts) proving ACTS 3-station `CkfEnergyLoss` shifts $p_{\text{reco}}$ by only `~3–5 MeV` (`< 0.01%` at `100 GeV`), cleanly separating G4 upstream energy loss from ACTS Kalman energy-loss correction.
   - **Step 4b (Targeted 6,000-Event Local-Truth Muon G4+Digi+Reco, `S11-B4`)**: Isolated worktree `/tmp/mr_wt_diag_task4_g4` (branch `diag/stage11-task4-g4` off `e74961b0caf0`) applying `patches/0051_stage11_sct_and_plane_local_truth.patch` (building ONLY `FaserSCT_G4_SD` + lightweight plane-crossing logger in `builds/diag_task4_g4/run`). Launches `500` $\mu^+$ + `500` $\mu^-$ at each of 6 fixed energies `{15, 30, 60, 150, 400, 1000} GeV` from `z_F = -3990.0 mm` across full `FASERNU-04` geometry (`uniform r <= 100 mm`), logging exact G4 instantaneous $|\mathbf{p}_{\text{G4}}|$ at `z_F = -3163, -3112, -1970, -1860 (IFT), -1600 (post-Veto Pb), +47.4 (S1), +1237.4 (S2), +2427.4 (S3) mm`, then digitizing and reconstructing with `R0`, `R7`, and `R7_eloss_off`.

**Exact Figures List (`task04_muon_eloss/`)**:
1. `fig01_fasernu04_material_budget_raytrace`: Cumulative `g/cm^2` and `X_0` vs `z_F ∈ [-3990, +2650] mm` from live `G4Navigator` ray-trace, highlighting `I0 Concrete` (`~199 g/cm^2`), `I2 FASERnu W` (`1531 g/cm^2`), `I4 Veto Pb` (`113.5 g/cm^2`), and negligible S1–S3 silicon (`< 2 g/cm^2`).
2. `fig02_analytical_eloss_mean_median_mpv`: Analytical PDG/GMS $\Delta E(E)$ [GeV] and $\Delta E(E)/E$ [%] across `10 GeV – 3 TeV`: Ionization MPV, Full-Transport Median, Total Mean (decomposed into Ionization + Pair + Bremsstrahlung + Photonuclear), and stacked interval breakdown (`Concrete` vs `FASERnu W` vs `Veto Pb` vs `S1–S3`).
3. `fig03_observed_bias_vs_analytical_and_depth`: Observed `100116/100117/100044` per-$p$-bin median & mean residual vs Step 2 analytical curves (Panel A) + 9-layer S1–S3 depth-invariance test (Panel B).
4. `fig04_step4_local_truth_g4_and_acts_ablation`: `S11-B4` exact Geant4 $\Delta E$ distributions at 6 monoenergetic energies vs Step 2 analytical transport (Panel A); reconstructed residuals vs `p_prod` vs `p_disc` vs exact `p_G4_S1` proving `0.00% ± 0.15%` closure (Panel B); and `CkfEnergyLoss`/`CkfMultipleScattering` 2×2 ablation (`~3–5 MeV` vs GeV upstream loss, Panel C).

**Exact Pass/Fail Verification Criteria**:
- Step 2 analytical `Delta E_med(E)` agrees with `S11-B4` exact Geant4 `E_0 - p_G4_S1` median within **`< 5%` relative (`< 0.15 GeV` at 15–150 GeV)** across all 6 energies, confirming zero missing/double-counted material slabs.
- On `S11-B4`, median `(p_reco - p_G4_S1)/p_G4_S1` closes to **`0.00% ± 0.15%`** (consistent with 0 within $2\sigma_{\text{stat}}$) across `15–400 GeV`, while `(p_reco - p_prod)/p_prod` reproduces `100116/100117/100044`.
- `CkfEnergyLoss` ON vs OFF shifts 3-station muon `p_reco` by `< 0.02 GeV` (`< 0.02%` at `100 GeV`), proving ACTS material modeling is NOT the source of the multi-GeV bias.

---

### Task 7 — Comprehensive Ablation Study & Same-Track Comparison

**Collaborator Questions Answered (Tomo)**:
- What is the exact marginal & combined contribution of each change across the 10-arm factorial matrix with consistent frame & fixed covariance (and how does it map onto Wave 4's 16 arms)?
- On the **exact same truth tracks**, how do Baseline and New compare (2D correlations, event-by-event $\Delta p$, Improved/Degraded/Unchanged fractions, Lost/Gained kinematics, 9-layer P/F/S, and paired statistical significance)?

**Exact 10-Arm Factorial Matrix & Mapping to Wave 4's 16 Arms**:

| Task 7 ID | Arm Label | Stage 11 Arm ID | `Rot` | `Smooth` | `SeedB [T]` | `LocTan` | Exact Seed Covariance (Disclosed) | Wave 4 Equivalent |
| --- | --- | --- | :---: | :---: | :---: | :---: | --- | --- |
| **F0** | `Official Master` | `U0_baseline` | `F` | `F` | `0.55` | `F` | Unrot legacy (`covLoc0=81, covLoc1=0.0361, covPhi=0.1089, covTheta=8.41e-6, covQoP=1e-5`) | `U0_baseline` |
| **F1** | `Rotation Only` | `R0_rot_only` | `T` | `F` | `0.55` | `F` | Rot MR1 isotropic Jac. (`covLoc0=81, covLoc1=0.0361, covPhi=8.41e-6, covTheta=8.41e-6, covQoP=1e-5`) | `R0_rot_only` |
| **F2** | `Smoothing Only` | `U1_smoothing` | `F` | `T` | `0.55` | `F` | **Fixed `F0` cov** | `U1_smoothing` |
| **F3** | `B-Field Only` | `U4_seedb` | `F` | `F` | `0.473662` | `F` | **Fixed `F0` cov** | `U4_seedb` |
| **F4** | `LocalTangent Only` | `U3_localtan` | `F` | `F` | `0.55` | `T` | **Fixed `F0` cov** | `U3_localtan` |
| **F5** | `Rot + Smoothing` | `R1_smoothing` | `T` | `T` | `0.55` | `F` | **Fixed `F1` cov** | `R1_smoothing` |
| **F6** | `Rot + B-Field` | `R4_seedb` | `T` | `F` | `0.473662` | `F` | **Fixed `F1` cov** | `R4_seedb` |
| **F7** | `Rot + LocalTangent` | `R3_localtan` | `T` | `F` | `0.55` | `T` | **Fixed `F1` cov** | `R3_localtan` |
| **F8a / F8b** | `Standalone All` (No Rot) | `U_134_fixedcov` / `U7_all_mr2` | `F` | `T` | `0.473662` | `T` | `F8a`: **Fixed `F0` cov**; `F8b`: + `GetYNaN + FixCovLoc + AnisoAng(SPD)` | `—` / `U7_all_mr2` |
| **F9a / F9b** | `Full All` (With Rot) | `R_134_fixedcov` / `R7_all_stage09` | `T` | `T` | `0.473662` | `T` | `F9a`: **Fixed `F1` cov**; `F9b`: + `GetYNaN + FixCovLoc + AnisoAng(1e-6)` | `—` / `R7_all_stage09` |

*(Wave 4's `U2/R2`, `U5/R5`, `U6/R6` are directly cross-tabulated alongside `F8a->F8b` and `F9a->F9b` so EVERY individual switch across all 16+2 arms is accounted for!)*

**Exact Scripts & Paired Statistical Engine**:
1. `analysis/stage11_paired_bootstrap.cpp` (C++17 `-O3 -fopenmp`, 28 threads): Reads `tracks_compact` across any `(Arm A, Arm B)` pair, verifies `0` event-fingerprint mismatches, builds deterministic best-candidate matching `(n_maj_hits DESC, purity DESC, chi2/ndf ASC, track_nr ASC)` (with purity sensitivity runs at `0.50, 0.70, 0.90`), classifies every fiducial truth particle into the **5-way taxonomy**:
   - **C1**: Both Reco — Exact Same Hit Set (`hit_hash64_A == hit_hash64_B`)
   - **C2**: Both Reco — Different Candidate / Hit Set (`hit_hash64_A != hit_hash64_B`)
   - **C3**: Baseline-Only (`Lost`)
   - **C4**: New-Only (`Gained`)
   - **C5**: Neither Reco
   Computes exact **paired McNemar $\chi^2$ & exact binomial two-sided $p$-values** on `(C3, C4)`, charge-misID transitions, and half-tail transitions; computes **10,000-replicate event-cluster paired bootstrap** 95% CIs on all efficiency, median, `IQR68`, tail, and $\Delta|r|$ deltas; computes deadband-aware `Improved / Degraded / Unchanged` fractions at both $\epsilon_{\text{num}} = 10^{-4}$ and $\epsilon_{\text{phys}} = 0.005$!
2. `analysis/task7_factorial_ablation.py`: Generates full factorial summary tables (for `110051, 110033, 110038, 100116, 100117, 100044`), Wave 4 consistency diff table, and all English figures.

**Exact Figures List (`task07_ablation/`)**:
1. `fig01_10arm_factorial_dashboard`: Multi-metric forest/lollipop summary across `F0..F9b` (Efficiency, 2-track OS eff, `f(p_reco/p_truth < 0.5)`, `IQR68`, Charge misID, Fake/Duplicate rates) with paired bootstrap 95% CIs across Muons & Dark Photons.
2. `fig02_2d_correlation_p_and_res`: 2D log-density correlation heatmaps `(p_base vs p_new)` and `(res_base vs res_new)` for `U0 vs R0`, `R0 vs R_134_fixedcov`, `U0 vs R7_all_stage09`, and `R0 vs R7_all_stage09` (split by `C1` exact same-hit vs `C1+C2` all common!).
3. `fig03_same_track_delta_p_and_outcomes`: Event-by-event $\Delta p = p_{\text{new}} - p_{\text{base}}$ and $\Delta|r|$ distributions + stacked `Improved / Degraded / Unchanged` ($\epsilon_{\text{num}}, \epsilon_{\text{phys}}$) bars & `5-way C1..C5` breakdown across all pairs.
4. `fig04_lost_vs_gained_kinematics`: Kinematic profiles of `Lost (C3)` vs `Gained (C4)` vs `Common (C1+C2)` in `(p_truth, r_max, theta_X, theta_Y, dR_S1)` with exact McNemar $p$-values annotated.
5. `fig05_nine_layer_pfs_factorial`: Exact `test_pResolution` (`33ca2281`: `chi2Sum/NDF<20 && rMax_smt<90 && NDF>9`, 100 bins `[-1.2, 1.2]`, `P`=green / `F`=red / `S`=blue) 9-layer comparison across key factorial arms (`U0, R0, R1, R_134_fixedcov, R7_all_stage09`) on `110051` (full 20k) and `100116` (50k).

**Exact Pass/Fail Verification Criteria**:
- **Exact Accounting**: `N(C1) + N(C2) + N(C3) + N(C4) + N(C5) == N_fid` with `0` uncategorized particles and `0` event-fingerprint mismatches across all pairs.
- **Wave 4 Closure**: Overlapping global metrics on `U0, U1, U3, U4, U7, R0, R1, R3, R4, R7` match Wave 4 `*_metrics.json` to `0` count discrepancy (exact match on identical files/slices!).
- **Purity Robustness**: All headline `F0 -> F9b` directional conclusions remain invariant across `purity_min ∈ {0.50, 0.70, 0.90}`.

---

### Task 8 — Station 2 Momentum Bias, Wrong Hit Association & Charge-Dependent Effects

**Collaborator Questions Answered (Tomo)**:
- Where exactly does the Station 2 momentum anomaly start across the 9 layers (and 18 individual wafers), and what happens to `p`, `q/p`, `loc0/1`, and angles?
- What distinguishes anomalous S2 tracks from normal control tracks at the event and hit/layer truth level (`S1L2 -> S2L0/L1`)?
- How much of the Station 2 anomaly is caused by wrong hit association vs shared-state smoothing overwrite vs intra-layer merging/$1/|q/p|$ folding vs physical bremsstrahlung?
- Is there any residual charge-dependent ($\mu^+$ vs $\mu^-$) momentum or angle bias once input spectra are matched?

**Exact 4-Part Implementation**:
- **Isolated Diagnostic Overlay Worktree (Part C ONLY)**:
  - Fork `/tmp/mr_wt_diag_task8_oracle` on local-only branch `diag/stage11-task8-oracle` from `mr/integration` (`e74961b0caf0`). **Zero edits to `/tmp/mr_wt_integration`!**
  - Apply `patches/0052_stage11_per_seed_oracle_hits.patch` to `Tracking/Acts/FaserActsKalmanFilter` ONLY and build into `builds/diag_task8_oracle/run` (chaining atop `mr_integration/run`).
  - Implements Gaudi property `DiagnosticOracleHitMode` on `CKF2` (default `0` = OFF; prints `[DIAGNOSTIC-ONLY ORACLE HIT ASSOCIATION]` warning whenever `> 0`) **inside the per-seed loop (`CKF2.cxx:226`)** so 2-track `110051`/`110033` events work cleanly:
    * `Mode 0`: Nominal unmodified CKF (mandatory **Gate D0**: 20-event `110051` smoke test 100% bit-identical to unmodified `mr_integration/run`!).
    * `Mode 1`: Per-seed All-Station Truth-Hit Oracle — for seed `iseed`, find its SDO majority primary particle `b_seed`, filter `slAccessor` for that seed to ONLY clusters containing SDO deposit from `b_seed` across S1, S2, S3 (keeping real cluster coords, real $\sigma = 0.0231\text{ mm}$, real `MeasurementSelector`, real CKF propagation/smoothing/refit!).
    * `Mode 2`: Per-seed Station-2-Only Truth-Hit Oracle — expose ALL clusters in S1 and S3, filter by `b_seed` ONLY in Station 2 (`volume == 27`).
    * `Mode 3`: Pure-Seed + All-Station Truth-Hit Oracle — skip cross-lepton mixed seeds (`seed purity < 0.85`) before CKF + apply `Mode 1`.
- **Scripts & C++ Reducers**:
  1. `analysis/stage11_wafer18_reduce.cpp` (C++17 `-O3 -fopenmp`): Extracts 18-wafer unmerged profiles (`S1L0_s0 .. S3L2_s1`), `S1L2 -> S2L0/L1` wrong-hit fractions, innovation pulls, and matched anomalous-vs-control track records from `S11-B2` & `S11-B3`.
  2. `configs/stage11_oracle_runner.py`, `scripts/stage11_oracle_worker.sh`, `scripts/submit_stage11_oracle.py`: Runs `S11-B3` (140 jobs on `bigbird22`).
  3. `analysis/task8_station2_study.py`: Runs all 4 parts:
     - **Part A**: Replicates 9-layer P/F/S AND decomposes all **18 individual wafers (`s0` vs `s1` unmerged)** for $p$ residual, signed $\delta(q/p) = (q/p_{\text{reco}} - q/p_{\text{truth}})/|q/p_{\text{truth}}|$ (exposing $1/|q/p|$ folding!), `loc0`, `loc1`, `tx_F`, `ty_F` across `R0, R1, R7_no_smooth, R7_all_stage09` on `110051` & `110033`.
     - **Part B**: Event- & 18-wafer truth audit of anomalous S2 tracks ($r_p(\text{S2L0,flt}) < -0.5$ with clean seed $|r_{p,\text{seed}}| < 0.15$) paired 1-to-1 with kinematic-matched control tracks ($|r_p(\text{S2L0,flt})| < 0.10$ at matched $p_{\text{prod}}, \Delta R_{\text{S1}}, z_{\text{vtx}}$), tabulating exact wrong-hit rates at `S1L2 -> S2L0_s0/s1 -> S2L1`, $\Delta u$ offsets, pulls, and step curvature jumps $\Delta(q/p)$ — plus printing a compact 20-event forensic case table with exact `(file_id, source_entry, barcode)` locators!
     - **Part C**: Quantifies exact causal shares from **(i)** wrong-hit rates stratified by station/layer, **(ii)** `IsolateCandidateSmoothing` OFF vs ON (`R0 vs R1` and `R7_no_smooth vs R7`), and **(iii)** `[DIAGNOSTIC-ONLY]` Oracle Hit Association (`Modes 0 -> 1 -> 2 -> 3` across `R0, R1, R7` on `110051` 20k + `110033` 10k).
     - **Part D**: Spectrum-deconfounded $\mu^+$ (`100116`, 50k) vs $\mu^-$ (`100117`, 50k) charge-dependence analysis across `U0, R0, R1, R3, R4, R7` using both narrow matched $(p_{\text{truth}}, r, \theta_Y)$ bins AND 5D common-support kinematic reweighting (`|SMD| < 0.05` balance check!) to extract:
       $$\Delta_{\text{sym}}(p) = \frac{\delta_p(\mu^+) + \delta_p(\mu^-)}{2}\,, \qquad \Delta_{\text{asym}}(p) = \frac{\delta_p(\mu^+) - \delta_p(\mu^-)}{2}$$
       at Seed, 18-wafer P/F/S, and Final Refit Track stages (distinguishing charge-symmetric energy-loss/field-scale bias from charge-antisymmetric alignment/sagitta offset!).

**Exact Figures List (`task08_station2/`)**:
1. `fig01_18wafer_unmerged_p_and_qop_folding`: 18-wafer (`s0` vs `s1` unmerged) evolution of $r_p$ vs signed $\delta(q/p)$ (P/F/S), `loc0/1`, and `ty_F` on `110051`, demonstrating exact onset at `S2L0_s0 flt -> S2L0_s1 prt` and $1/|q/p|$ folding.
2. `fig02_anomalous_vs_control_forensics`: Matched anomalous vs control track distributions across `S1L2 -> S2L0 -> S2L1`: wrong-hit fraction, hit $\Delta u$, innovation pull, $\Delta(q/p)$ jump, and companion-track separation $\Delta R_{\text{S1}}$.
3. `fig03_oracle_and_smoothing_causal_decomposition`: `[DIAGNOSTIC-ONLY]` 9-layer & 18-wafer comparison of `Modes 0, 1, 2, 3` + `IsolateCandidateSmoothing` OFF/ON (`R0, R1, R7_no_smooth, R7`) with stacked causal bar chart separating: (i) intra-layer merging/folding, (ii) S2 wrong hits, (iii) cross-lepton mixed seeds, (iv) shared-state smoothing overwrite, and (v) pre-S2 bremsstrahlung.
4. `fig04_muplus_vs_muminus_charge_symmetry`: Spectrum-matched & 5D-reweighted $\mu^+$ (`100116`) vs $\mu^-$ (`100117`) $\Delta_{\text{sym}}(p)$ and $\Delta_{\text{asym}}(p)$ at Seed, 9-layer P/F/S, and Refit Track across `U0, R0, R1, R3, R4, R7` with 95% bootstrap CIs and covariate balance (`SMD`) panel.

**Exact Pass/Fail Verification Criteria**:
- **Gate D0**: `diag_task8_oracle` with `DiagnosticOracleHitMode=0` passes `100%` bitwise parity against `mr_integration/run` on 20 `110051` events (`0` mismatches on tracks, states, seeds).
- **Part C Causal Closure**: Quantitative sum/interaction of `Mode 0 -> Mode 2 (S2-only) -> Mode 1 (All-St) -> Mode 3 (Pure-Seed + All-St)` + `IsolateCandidateSmoothing` + local `p_pre_S2` reference accounts for `> 95%` of the non-Gaussian S2 tail excess.
- **Part D Balance Gate**: 5D kinematic reweighting between `100116` and `100117` achieves `|SMD| < 0.05` on all 5 covariates `(p_truth, x_F, y_F, theta_X, theta_Y)` before evaluating $\Delta_{\text{asym}}$ (establishing exact 95% CI or exclusion bound on any charge-dependent residual bias).

---

## 3. Non-Overlapping Parallel Phase 2 Worker Roster & Ownership Matrix

All 7 members operate with **100% disjoint file, worktree, build, EOS output, and HTCondor batch ownership**. Zero edits to `/tmp/mr_wt_integration`, zero interference with Wave 4 (`bigbird20.cern.ch`, `@condor-val`, `@condor-watcher`, `@architect`).

| Worker Name | Model | Exclusive Repo & Worktree Ownership | Exclusive EOS / Condor Ownership | Immediate Turn-1 Parallel Actions & Handoff |
| --- | --- | --- | --- | --- |
| **`phys-tuple-infra`** | Neon High | `configs/stage11_arm_configs.py`, `configs/stage11_samples.json`, `analysis/stage11_tuple_reduce.cpp`, `analysis/build_stage11_reducers.sh`, `scripts/stage11_tuple_worker.sh`, `scripts/submit_stage11_tuples.py`, `tests/test_stage11_tuple_infra.py` | `~/condor/.../batch_b0_smoke/`, `batch_b1_muon/`, `batch_b2_dp/`; `results/.../00_shared_tuples/` | Build C++17 reducer -> run `S11-B0` smoke on `bigbird22` + Wave 4 parity check -> submit `S11-B1` (`122`) + `S11-B2` (`320`) -> hand cluster IDs to `@phys-watcher`; post `@phys-bfield-12 @phys-tan-ablation-37 @phys-muon-eloss-4 @phys-s2-oracle-8` once `00_shared_tuples/` is complete! |
| **`phys-bfield-12`** | Neon High | `analysis/rk4_field_reference.cpp`, `patches/Stage11FieldLadderHelper.cxx`, `scripts/run_task1_bfield_ladder.py`, `analysis/task1_bfield_rootcause.py`, `analysis/task2_bfield_stability.py`, `tests/test_stage11_task12_bfield.py` | `results/.../task01_bfield/`, `results/.../task02_stability/` | Immediately build & run `rk4_field_reference.cpp` + Task 1 `L1–L5` + 4-st/2-st `B_eff` locally on `lxplus905`; on `00_shared_tuples/` (+ `S11-B4`) arrival, finalize Task 1 L6 & Task 2 Cal/Val + all English figures -> hand off to `@phys-planner` for review! |
| **`phys-muon-eloss-4`** | Neon High | `/tmp/mr_wt_diag_task4_g4` (`diag/stage11-task4-g4` off `e74961b0`), `patches/0051_stage11_sct_and_plane_local_truth.patch`, `scripts/probe_full_g4_material.py`, `analysis/muon_eloss_transport.cpp`, `configs/stage11_muon_gun_sim.py`, `scripts/stage11_muon_gun_worker.sh`, `scripts/submit_stage11_muon_gun.py`, `analysis/task4_muon_eloss.py`, `tests/test_stage11_task4_eloss.py` | `results/.../builds/diag_task4_g4/`, `~/condor/.../batch_b4_g4_muon/`, `results/.../task04_muon_eloss/` | Immediately run 1-event live `G4Navigator` `-3990..+2650 mm` ray-trace + `muon_eloss_transport.cpp` (Step 2) + build `diag_task4_g4` + submit `S11-B4` (`24` jobs on `bigbird22`) -> hand cluster ID to `@phys-watcher`; finalize Steps 1–4 + English figures -> hand off to `@phys-planner`! |
| **`phys-s2-oracle-8`** | Neon High | `/tmp/mr_wt_diag_task8_oracle` (`diag/stage11-task8-oracle` off `e74961b0`), `patches/0052_stage11_per_seed_oracle_hits.patch`, `configs/stage11_oracle_runner.py`, `scripts/stage11_oracle_worker.sh`, `scripts/submit_stage11_oracle.py`, `analysis/stage11_wafer18_reduce.cpp`, `analysis/task8_station2_study.py`, `tests/test_stage11_task8_s2.py` | `results/.../builds/diag_task8_oracle/`, `~/condor/.../batch_b3_oracle/`, `results/.../task08_station2/` | Immediately build `diag_task8_oracle` -> pass mandatory 20-evt Gate D0 -> submit `S11-B3` (`140` jobs on `bigbird22`) -> hand cluster ID to `@phys-watcher`; finalize Parts A–D + English figures once `S11-B1/B2/B3` complete -> hand off to `@phys-planner`! |
| **`phys-tan-ablation-37`** | Neon High | `analysis/stage11_paired_bootstrap.cpp`, `analysis/task3_tangent_charge.py`, `analysis/task7_factorial_ablation.py`, `tests/test_stage11_task37.py` | `results/.../task03_tangent/`, `results/.../task07_ablation/` | Immediately build & unit-test `stage11_paired_bootstrap.cpp` (28-thread OpenMP), pre-compute Task 3 analytical field integral curves & Wave 4 cross-check tables; on `00_shared_tuples/` arrival, run full Tasks 3 & 7 analysis + English figures -> hand off to `@phys-planner`! |
| **`phys-watcher`** | Hydrogen High | Read-only monitoring only (no code edits) | Read-only `condor_q -name bigbird22.cern.ch` on Stage 11 clusters ONLY | Poll `bigbird22.cern.ch` (120s interval), check `.err`/EOS outputs, notify owning worker immediately on `[condor-issue]` or `[condor-complete]`. NEVER touch `bigbird20.cern.ch` or Wave 4! |
| **`phys-planner`** | Neon XHigh | `roadmap/07_physics_investigations_plan.md`, `workbook/2026-11-28_stage11_physics_investigations.md`, `roadmap/README.md` | Final review sign-off & consolidated workbook | Review all Phase 2 code, unit tests, statistical closures, and visual inspection of every PNG/PDF; reject & bounce back any flaw to owning worker; write final Chinese workbook report & deliver to `@coordinator`! |

### Phase 2 Execution & Dependency Flow

```mermaid
flowchart LR
    B0["S11-B0 Smoke (1 job, bigbird22)"] --> B1["S11-B1 Muon Tuples (122 jobs)"]
    B0 --> B2["S11-B2 Dark Photon Tuples (320 jobs)"]
    D0["Gate D0 Oracle Parity (20 evts)"] --> B3["S11-B3 Task 8C Oracle (140 jobs)"]
    G4["diag_task4_g4 Build + G4Navigator"] --> B4["S11-B4 Task 4b Local-Truth Muon (24 jobs)"]
    L15["Task 1 L1-L5 + RK4 Ref (local)"] --> T12["Tasks 1 & 2 Final + Figures"]
    B1 --> T12
    B2 --> T12
    B4 --> T12
    B1 --> T37["Tasks 3 & 7 Final + Figures"]
    B2 --> T37
    B1 --> T4["Task 4 Steps 1-4 + Figures"]
    B4 --> T4
    B1 --> T8["Task 8 Parts A-D + Figures"]
    B2 --> T8
    B3 --> T8
    T12 --> REV["phys-planner Review & Chinese Workbook"]
    T37 --> REV
    T4 --> REV
    T8 --> REV
```

### Phase 2 Final Sign-Off Checklist (Enforced by `@phys-planner`)

1. All 4 Stage 11 Condor batches (`S11-B1..B4`, `607` jobs) reach `100%` `status == "ok"` with `0` fingerprint mismatches and `0` interference with Wave 4.
2. Every diagnostic overlay (`diag_task4_g4`, `diag_task8_oracle`) passes its 20-event `0`-diff bitwise-identity gate when diagnostic switches are OFF, and leaves `/tmp/mr_wt_integration` completely untouched (`git status --porcelain` empty).
3. All Stage 11 unit tests (`python3 -m unittest discover -s tests -p "test_stage11*.py" -v`) pass `100%`, and `git diff --check` is clean.
4. All 6 tasks deliver complete English figure suites (PNG + vector PDF + multi-page report PDF + `bin_counts.json` / `summary.json`) verified both numerically against frozen JSON summaries and visually via image inspection.
5. Final Chinese synthesis report `workbook/2026-11-28_stage11_physics_investigations.md` answers every Oscar, Michaela, and Tomo question with explicit separation of verified facts vs assumptions, embedded primary English figures, and exact reproducible commands/paths.
