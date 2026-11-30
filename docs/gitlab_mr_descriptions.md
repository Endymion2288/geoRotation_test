# FASER Calypso Refactored Merge Requests — Index & Copy-Paste GitLab Descriptions

All refactored branches have been safely pushed (non-force) from `/eos/home-x/xcheng/FASER/calypso` to the personal fork **`https://gitlab.cern.ch/xcheng/calypso.git`**, rebased onto official `faser/calypso:master` (`9efc808c9b0e0ae1fe517268ef9b75980275b6ac`, Athena `24.0.41`, `x86_64-el9-gcc13-opt`).

- **Backup branch untouched**: `fix/latest-seed-momentum-for-sazhang` (`d0143aff8c181ed580536886b2636e392b833dca`) was never modified.
- **No upstream pushes performed**: Only `xcheng/calypso.git` was pushed (`official`, `sazhang`, and `pawan` remotes were untouched).
- **Standalone ready-to-paste files**: Each MR below is also saved as an individual self-contained Markdown file in `docs/mr_descriptions/`.

---

## 1. MR Dependency & Recommended Merge Order

| Order | MR ID | Branch on `xcheng/calypso` | Exact 40-char SHA | Target | Dependencies | Commits / Diffstat | Ready-to-Paste File |
| :-: | :-: | --- | --- | --- | --- | --- | --- |
| **1** | **MR4a** | `mr/fix-writers-and-cli` | `8c49a1d0d692f8155f499934412696d5bac67194` | `faser/calypso:master` | None (`0`) | 4 commits (`12` files, `+274/-275`) | [01_MR4a_fix_writers_and_cli.md](mr_descriptions/01_MR4a_fix_writers_and_cli.md) |
| **2** | **MR4b** | `mr/fix-thread-safety` | `fdbcf03c38fd7ac463dcb173d9a3d34c4e1770dc` | `faser/calypso:master` | None (`0`) | 2 commits (`4` files, `+155/-114`) | [02_MR4b_fix_thread_safety.md](mr_descriptions/02_MR4b_fix_thread_safety.md) |
| **3** | **MR4c** | `mr/fix-cable-mapped-blinding` | `317df2f6a2872758c0cfc81c6770b2fcba6831a5` | `faser/calypso:master` | None (`0`) | 1 commit (`2` files, `+35/-4`) | [03_MR4c_fix_cable_mapped_blinding.md](mr_descriptions/03_MR4c_fix_cable_mapped_blinding.md) |
| **4** | **MR4d** | `mr/infra-tracking-config` | `faf1017141aa369d7e72ba02f8b073055bf77248` | `faser/calypso:master` | **MR4b** (`0` GeoRot dep) | 3 commits (`19` files, `+546/-144`) | [04_MR4d_infra_tracking_config.md](mr_descriptions/04_MR4d_infra_tracking_config.md) |
| **5** | **MR1** | `mr/geo-rotation` *(mirror: `feature/acts-geometry-rotation`)* | `c6efcb2e27290871671ad18972e760de1395c0b0` | `faser/calypso:master` | None (`0`) | 7 commits (`45` files, `+1786/-486`, +2.2 MB `.json.gz`) | [05_MR1_acts_geometry_rotation.md](mr_descriptions/05_MR1_acts_geometry_rotation.md) |
| **6** | **MR2** | `mr/tracking-improvements` | `529446e95719607cf67d5dd19934efab5bf05b17` | `faser/calypso:master` | **MR4b + MR4d** (`0` GeoRot dep) | 7 commits (`11` files, `+1617/-65`) | [06_MR2_standalone_tracking_improvements.md](mr_descriptions/06_MR2_standalone_tracking_improvements.md) |
| **7** | **MR3** | `mr/vetonu-reduced-charge` | `2b5ba45252f3a91c638a721746b4c7a0ee034636` | `faser/calypso:master` | None (`0`) | 3 commits (`6` files, `+576/-71`) | [07_MR3_vetonu_reduced_charge.md](mr_descriptions/07_MR3_vetonu_reduced_charge.md) |

### Auxiliary Reference Branches Also Pushed to `xcheng/calypso` (NOT Separate MRs to `master`)

| Branch | Exact 40-char SHA | Role |
| --- | --- | --- |
| `feature/acts-geometry-rotation` | `c6efcb2e27290871671ad18972e760de1395c0b0` | Exact fast-forward mirror of `mr/geo-rotation` (`MR1`), ready to push/share directly into `faser/calypso/` when requested. |
| `mr/integration` | `e74961b0caf0b00c5582d6391015e7047419ce14` | **Validation / integration reference branch ONLY** (7 ordered `--no-ff` merges + 3-file glue commit `e74961b0` unifying rotated/unrotated angular covariance dispatch, Guard G4, and `FASER_EFFECTIVE_CONFIG_JSON`). **Do not submit `mr/integration` as a standalone MR to `faser/calypso:master`**; once both `MR1` and `MR2` are merged upstream, cherry-pick/open a tiny follow-up MR for the 3-file integration glue (`+45/-6`). |

```mermaid
flowchart LR
    M["faser/calypso:master (9efc808c)"]
    M --> MR4a["1. MR4a: mr/fix-writers-and-cli (8c49a1d0)"]
    M --> MR4b["2. MR4b: mr/fix-thread-safety (fdbcf03c)"]
    M --> MR4c["3. MR4c: mr/fix-cable-mapped-blinding (317df2f6)"]
    M --> MR1["5. MR1: mr/geo-rotation (c6efcb2e)"]
    M --> MR3["7. MR3: mr/vetonu-reduced-charge (2b5ba452)"]
    MR4b --> MR4d["4. MR4d: mr/infra-tracking-config (faf10171)"]
    MR4d --> MR2["6. MR2: mr/tracking-improvements (529446e9)"]
```

---

## 2. How to Open Each Fork-to-Upstream Merge Request on CERN GitLab

1. Open the corresponding link below (it pre-selects the source branch on `xcheng/calypso`).
2. In the GitLab "New Merge Request" header, click **Change branches** and ensure:
   - **Source branch**: `xcheng/calypso` → `<branch>`
   - **Target branch**: `faser/calypso` → `master` *(for stacked `MR4d` and `MR2`, you can either wait until `MR4b`/`MR4d` merge into `faser/calypso:master`, or open immediately as Draft noting the dependency so reviewers see only the incremental diff once rebased)*.
3. Copy the **Merge Request Title** and **full Markdown body** from the corresponding section below (or from `docs/mr_descriptions/0X_*.md`).

| MR ID | Direct CERN GitLab New-MR Link (from `xcheng/calypso`) |
| :-: | --- |
| **MR4a** | `https://gitlab.cern.ch/xcheng/calypso/-/merge_requests/new?merge_request%5Bsource_branch%5D=mr%2Ffix-writers-and-cli` |
| **MR4b** | `https://gitlab.cern.ch/xcheng/calypso/-/merge_requests/new?merge_request%5Bsource_branch%5D=mr%2Ffix-thread-safety` |
| **MR4c** | `https://gitlab.cern.ch/xcheng/calypso/-/merge_requests/new?merge_request%5Bsource_branch%5D=mr%2Ffix-cable-mapped-blinding` |
| **MR4d** | `https://gitlab.cern.ch/xcheng/calypso/-/merge_requests/new?merge_request%5Bsource_branch%5D=mr%2Finfra-tracking-config` |
| **MR1** (`mr/geo-rotation`) | `https://gitlab.cern.ch/xcheng/calypso/-/merge_requests/new?merge_request%5Bsource_branch%5D=mr%2Fgeo-rotation` |
| **MR1** (`feature/...` mirror) | `https://gitlab.cern.ch/xcheng/calypso/-/merge_requests/new?merge_request%5Bsource_branch%5D=feature%2Facts-geometry-rotation` |
| **MR2** | `https://gitlab.cern.ch/xcheng/calypso/-/merge_requests/new?merge_request%5Bsource_branch%5D=mr%2Ftracking-improvements` |
| **MR3** | `https://gitlab.cern.ch/xcheng/calypso/-/merge_requests/new?merge_request%5Bsource_branch%5D=mr%2Fvetonu-reduced-charge` |

---


# 1. MR4a (`mr/fix-writers-and-cli`)

## Merge Request Title

`fix(writers,cli): fix real-data writer crashes, TTree leaks, stack OOB, seedNumber underflow and 4-station IFT CLI wiring`

---

### Metadata

- **MR ID**: `MR4a` (Standalone bugfix & diagnostic writer MR — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/fix-writers-and-cli` (`8c49a1d0d692f8155f499934412696d5bac67194`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; mergeable immediately and independently)
- **Diffstat**: `4` atomic commits, `12` files changed, `+274 / -275` lines across `Reconstruction`, `FaserActsKalmanFilter`, `RootWriterTools`, and `NtupleDumper`
- **Backward compatibility**: `0-ULP` bitwise identical `CKFTrackCollectionWithoutIFT` and track states (outside the fixed uninitialized `rMax_ubs` stack read) against `faser/calypso:master` (`9efc808c`)

---

### 1. Why This Change Is Needed

While running ACTS diagnostic writers and CLI reconstruction/ntuple scripts across MC24 and 2024–2025 real data (including 3-station and 4-station IFT configurations), we uncovered several independent crash, memory-leak, out-of-bounds, and CLI-wiring defects on `master` that are completely orthogonal to ACTS geometry rotation or tracking-algorithm tuning:

1. **CLI crashes & broken 4-station IFT merge wiring**:
   - `faser_reco.py` formatted `{args.config}` (non-existent attribute) instead of `{args.cond}` when `--cond` was supplied, causing an `AttributeError` crash.
   - `faser_ntuple_maker.py` crashed when passing deprecated `--overflowFilt`, was missing an `f""` string prefix in logging, and failed to wire `TrackCollectionForward="CKFTrackCollection"`, `TrackCollectionBackward="CKFTrackCollectionBackward"`, and `MergeTrackCollection="CKFTrackCollectionMerge"` into `MergeTrackCfg` when running 4-station IFT `--CKFTrackType merge --useIFT`.
2. **Real-data SIGSEGV in ACTS diagnostic writers**:
   - `RootSeedWriteTool` and `RootTrajectorySummaryWriterTool` dereferenced `TrackerSimDataCollection` (`simData`) without guarding `isMC && simData != nullptr`, causing immediate `SIGSEGV` when diagnostic writers (`noDiagnostics=False`, `seedWriter=True`, `SummaryWriter=True`) were enabled on real data.
   - In `RootSeedWriteTool`, filling reconstructed seed parameters was erroneously nested inside `if (isMC)`, leaving real-data seed trees unpopulated.
   - Both writers threw uncaught exceptions instead of returning `StatusCode::FAILURE`.
3. **Memory leaks, stack buffer out-of-bounds read, unsigned underflow, and log spam**:
   - Both `RootTrajectorySummaryWriterTool` and `RootTrajectoryStatesWriterTool` allocated `new TTree(...)` twice (leaking the first allocation).
   - `RootTrajectoryStatesWriterTool` declared `rMax_fit[3]` while indexing up to `eSize` (4 elements), reading/writing past the stack array boundary for unbiased states (`rMax_ubs`).
   - `CKF2.cxx` assigned `seedNumber(track) = nSeed - 1` when `nSeed` could be `0`, causing `UINT_MAX` (`4294967295`) underflow instead of using the loop index `iseed`.
   - `CreateTrkTrackTool.cxx` printed raw `std::cout` lines on every track (705 spam lines per 50 events) instead of `ATH_MSG_DEBUG`.
   - `KalmanFitterTool.cxx` ignored diagnostic writer `StatusCode` returns and retained dead commented-out code.
4. **Opt-in per-track hit/seed provenance for downstream matching**:
   - Adding optional `seed_nr` and 11 per-track measurement branches (`writeMeasurements=False` by default) enables exact cluster/hit-level track pairing and seed-to-track lineage diagnostics without changing default output size or behavior.

---

### 2. What Was Changed

#### 2.1 Atomic Commit Breakdown (`9efc808c..8c49a1d0`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `79b05535` | `fix(reco,ntuple): fix CLI arg typos, deprecated --overflowFilt crash and 4-station IFT MergeTrackCfg wiring` | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py`, `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py`, `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.h` (`+16 / -18`) |
| 2 | `be2f4de0` | `fix(writers): guard null TrackerSimData on real data and fill reco seed params unconditionally` | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.cxx`, `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` (`+119 / -209`) |
| 3 | `d021fe28` | `fix(kalman,writers): fix TTree double-allocation leaks, rMax_fit stack OOB, seedNumber underflow and log hygiene` | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.{h,cxx}`, `CreateTrkTrackTool.cxx`, `KalmanFitterTool.cxx`, `RootTrajectorySummaryWriterTool.cxx`; `Tracking/Acts/RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx` (`+15 / -44`) |
| 4 | `8c49a1d0` | `feat(writers): add optional seed_nr and per-track measurement diagnostic branches to SummaryWriter` | `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py`, `src/RootTrajectorySummaryWriterTool.{h,cxx}` (`+124 / -4`) |

#### 2.2 Properties, Defaults & Guards

- **No artificial feature switches** for genuine crash/leak/OOB/CLI bugfixes (Commits 1–3).
- **`RootTrajectorySummaryWriterTool.writeMeasurements`** (exposed via `CKF2Cfg(..., writeMeasurements=False)`): `bool`, default **`False`** (strictly preserves compact `master` summary output unless explicitly enabled). When `True`, writes the 11 per-track measurement diagnostic branches; `seed_nr` is written with valid `0 <= seed_nr < nSeeds` (no `UINT_MAX`).
- Removed unused dead member `m_detManager` in `CKF2.h` and unused headers in `NtupleDumperAlg.h`.

#### 2.3 Explicitly Out of Scope

- **No ACTS geometry rotation** (isolated in `MR1`: `mr/geo-rotation`).
- **No tracking algorithm changes or new ConfigFlags** (isolated in `MR4d` and `MR2`).
- **No thread-safety refactors or blinding/reduced-charge changes** (isolated in `MR4b`, `MR4c`, `MR3`).
- The pre-existing upstream `RootTrajectorySummaryWriterTool.cxx:552-554` `!truthParameters` early `continue` vector-length mismatch on MC events without truth parameters is intentionally left untouched in this MR to preserve strict `master` parity and can be addressed in a dedicated follow-up patch if desired.

---

### 3. Samples & Tests Executed

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, clean build with `libchecker_gccplugins.so` thread-safety checker enabled.

1. **Per-commit atomic verification (`git rebase --exec`)**: All 4 commits built and checked individually (`git diff --check`, `flake8_atlas`, `cmake --build`, `libchecker_gccplugins.so`).
2. **Real Data diagnostic writer crash regression**:
   - Sample: 2024 CaloNu Real Data run `015849` (`TI12DataCaloNu`, `OFLCOND-FASER-05`, 50 events) with `noDiagnostics=False`, `seedWriter=True`, `SummaryWriter=True`, `writeMeasurements=True`.
3. **MC bitwise parity & diagnostic regression**:
   - Sample: MC24 single-muon `DSID 100116` ($\mu^+$, `FASERNU-04`, `OFLCOND-FASER-05`, 50 events) vs clean `faser/calypso:master` (`9efc808c`).
4. **CLI & 4-station IFT merge regression**:
   - `faser_reco.py --cond` override check.
   - `faser_ntuple_maker.py --useIFT --CKFTrackType merge` on 4-station MC24 `100116` (20 events) + negative test on 3-station-only xAOD confirming `CKFTrackCollection` presence check.
   - `faser_ntuple_maker.py --overflowFilt` deprecation handling on real data (20 events).
5. **Full-segment 4-station Merge verification in `mr/integration` (Wave 4)**:
   - Full segments of 2024 Real Data `015849` (`118,520` events) and 2025 `FASERNU-05` Real Data `020012` (`65,171` events), `RAW -> xAOD -> PHYS` with `--CKFTrackType merge --useIFT`.

---

### 4. Quantitative Test Results

| Check | Sample / Scope | Result |
| --- | --- | --- |
| Atomic build & `libchecker` | All 4 commits (`79b05535..8c49a1d0`) | **4/4 PASS**, `0` compiler / `libchecker` warnings in modified files |
| Real-data writers (no SIGSEGV) | `015849` (50 evts, all writers ON) | `rc = 0`, `0` SIGSEGV; `16/16` reco seeds finite (`0` NaN); `16` tracks with `seed_nr` valid (`0` `UINT_MAX`); all `11` measurement branches present (`178` measurements); `16` state entries |
| MC `TrackCollection` bitwise parity | `100116` (50 evts, `44` tracks, `694` states) | **`0-ULP` (`0` byte diffs)** on `CKFTrackCollectionWithoutIFT` vs `9efc808c` |
| MC `track_states` parity + OOB fix | `100116` (44 entries, 187 branches excl. `rMax_ubs`) | **`0-ULP` (`0` diffs)** across all 187 branches; `44/44` valid `rMax_ubs` entries (OOB fixed) |
| `seed_nr` underflow & `std::cout` spam | `100116` (50 evts, 44 tracks) | `seed_nr == UINT_MAX`: **`0`** (`0` OOB vs `nSeeds`); `std::cout` spam lines: **`705 -> 0`** |
| Optional `writeMeasurements` toggle | `100116` (50 evts) | Default `False`: `0/11` measurement branches (`151,363 B`); `True`: `11/11` branches, `992` input / `684` track measurements, `0` length mismatches (`195,612 B`) |
| CLI & 4-st `MergeTrackCfg` wiring | `faser_reco.py`, `faser_ntuple_maker.py` (20 evts each) | `--cond` `rc=0`; `--overflowFilt` `rc=0` with deprecation warning (`20` entries); 4-st merge `rc=0` (`17` long tracks, `MergeTrackAlg` wired to `CKFTrackCollection{,Backward,Merge}`, `UseIFT=True`); negative 3-st-only test properly rejected |
| Full-segment Real Data 4-st Merge (Wave 4) | `015849` & `020012` full RAW segments | Clean completion (`0` crashes, `0` duplicate `eventID`): `015849` `20,443` (`U0`) / `20,480` (`R7`) merged tracks; `020012` `11,259` (`U0`) / `11,491` (`R7`) merged tracks |

*Validation archive (CERN EOS)*: `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr4a_writers_cli/smoke_summary.json`

---


# 2. MR4b (`mr/fix-thread-safety`)

## Merge Request Title

`fix(kalman,vertexing): remove static/mutable per-event state, fix sort UB, POCA candidate OOB and covariance scaling bounds`

---

### Metadata

- **MR ID**: `MR4b` (Standalone thread-safety & memory-safety bugfix MR — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/fix-thread-safety` (`fdbcf03c38fd7ac463dcb173d9a3d34c4e1770dc`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; prerequisite for `MR4d` and `MR2`)
- **Diffstat**: `2` atomic commits, `4` files changed, `+155 / -114` lines across `FaserActsKalmanFilter` and `FaserActsVertexing`
- **Backward compatibility**: `0-ULP` identical across all clean events (`100116`: `427/427` branches; `110051`: `49/50` events `0-ULP` across `522` branches, with the single differing dense-shower event explained by fixing `std::list::sort` NaN undefined behavior)

---

### 1. Why This Change Is Needed

Static and `mutable` per-event caches in `CircleFitTrackSeedTool` and `PointOfClosestApproachSearchTool` prevented thread-safe execution and broke multi-instance tracking (running multiple `CKF2` instances in the same Athena process), while also harboring subtle undefined-behavior and out-of-bounds bugs:

1. **Cross-event / multi-instance contamination and sort UB in `CircleFitTrackSeedTool`**:
   - Global `static` maps (`s_indexMap`, `s_spacePointMap`) stored raw per-event pointers across invocations, causing data races in multi-threaded Athena and silent pointer corruption whenever two `CKF2` instances ran in the same job.
   - `allSeeds.sort(...)` compared raw seed `chi2` values without checking `std::isfinite(...)`, violating strict weak ordering whenever a degenerate circle fit produced `NaN`, causing undefined ordering behavior in dense electromagnetic showers.
2. **Thread-unsafe `mutable` members and 3 independent logic/bounds bugs in `PointOfClosestApproachSearchTool`**:
   - `mutable` per-event members (`clear()` pattern) violated Athena `const`-tool thread safety.
   - The candidate-pair search loop accessed `i + 1` without checking `i + 1 < size()` (out-of-bounds access).
   - The covariance scaling loop iterated over all 6 bound dimensions instead of `i < 5` (improperly scaling time/6th row) and lacked `m_stepSize > 0`, null-pointer, and `covariance().has_value()` guards.

---

### 2. What Was Changed

#### 2.1 Atomic Commit Breakdown (`9efc808c..fdbcf03c`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `a31e021a` | `fix(kalman): remove static event maps from CircleFitTrackSeedTool for thread and cross-event safety` | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.{h,cxx}` (`+56 / -42`) |
| 2 | `fdbcf03c` | `fix(vertexing): remove mutable state, fix candidate loop OOB and covariance scaling bounds in POCA tool` | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.{h,cxx}` (`+99 / -72`) |

#### 2.2 Technical Details

- **`CircleFitTrackSeedTool`**:
  - Replaced `static s_indexMap` / `static s_spacePointMap` with event-local `IndexMap` / `SpacePointMap` and explicit `clusterSetSize` passing.
  - Enforced `std::isfinite` strict weak ordering in `allSeeds.sort(...)` so `NaN`-`chi2` seeds deterministically sort after finite seeds.
- **`PointOfClosestApproachSearchTool`**:
  - Removed `clear()` and all thread-unsafe `mutable` member variables; migrated to stack-local `ctx`/`gctx`/vectors and `std::optional` return semantics.
  - Added `m_stepSize > 0`, null-pointer, and `covariance().has_value()` checks; fixed candidate loop bound (`i + 1 < size()`) and covariance scaling loop (`i < 5`).
- **No new configuration flags or switches**: pure thread-safety and memory-safety fixes with `0` `libchecker_gccplugins.so` warnings.

#### 2.3 Explicitly Out of Scope

- **No geometry rotation changes** (POCA rotated frame adaptation is cleanly separated into `MR1`).
- **No seed algorithm/parameter changes** (`FixGetYNaN`, `UseLocalTangent`, `SeedBFieldTesla`, etc. are cleanly separated into `MR4d` and `MR2`).

---

### 3. Samples & Tests Executed

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, compiled with `libchecker_gccplugins.so`.

1. **Per-commit atomic verification (`git rebase --exec`)**: Both commits built and validated with `0` `libchecker` thread-safety warnings.
2. **Single-instance bitwise parity vs `master` (`9efc808c`)**:
   - MC24 `DSID 100116` ($\mu^+$, `FASERNU-04`, `OFLCOND-FASER-05`, 50 events): full comparison of `track_summary_ckf` (`95` branches), `track_states_ckf` (`188` branches), and `seed_summary` (`144` branches).
3. **Dual-`CKF2` same-process thread/isolation test**:
   - Two independent `CKF2` instances running sequentially/concurrently on `DSID 100116` (50 events) in a single Athena process, verifying exact bitwise agreement with single-instance output.
4. **POCA vertexing & dense-shower regression**:
   - MC24 Dark Photon `DSID 110051` ($A' \to e^+e^-$, 10 MeV, $\varepsilon=10^{-4}$, 50 events, `PHYS` ntuple `522` branches).
5. **Multi-instance Gate C4 & Overlay 908,731-event validation (in `mr/integration`)**:
   - Gate C4: 8 simultaneous `CKF2` arms in one Athena process vs standalone single-arm processes on `100116` and `110051` (200 events each).
   - Overlay Tier-2: 36 shards (`908,731` events: `008749` Data + `10004X` MC) comparing `U0_baseline` vs official `Jul8` baseline.

---

### 4. Quantitative Test Results

| Check | Sample / Scope | Result |
| --- | --- | --- |
| Static thread-safety checker (`libchecker`) | All modified files in `FaserActsKalmanFilter` & `FaserActsVertexing` | **`0` warnings** |
| Single-instance bitwise parity vs `9efc808c` | `100116` (50 evts: `95` summary + `188` states + `144` seed branches) | **`0` mismatches (`427/427` branches `0-ULP`)** |
| Dual-`CKF2` same-process isolation | `100116` (50 evts, 2 `CKF2` instances in 1 job) | **`0` mismatches (`427/427` branches `0-ULP`)** |
| Dark Photon POCA & dense-shower regression | `110051` (50 evts, `522` PHYS branches, `34` valid POCA vertices) | **`49/50` events (`33/34` vertices) `0-ULP`**; single differing event (`eventID=10`, dense EM shower) fixed `std::list::sort` NaN UB, recovering a `918 GeV` track (`longTracks 5 -> 4`, POCA `vertex_chi2: 1.2625 -> 0.0060`) |
| Multi-instance single-pass closure (Gate C4) | `{100116, 110051}` $\times$ 8 arms $\times$ `{summary, states, seeds}` (200 evts) | **`48/48` TTrees `100% 0-ULP` (`max \|Delta\| = 0.0`)** |
| Overlay Tier-2 closure vs `Jul8` (`U0_baseline`) | `908,731` events (`008749` + `10004X`) | `008749` Data (`265,606` evts): **exact `0` diffs** (`242,571/265,606`); `10004X` MC (`643,125` evts): `+4` events (`595,433` vs `595,429`, `+0.0004 pp` global) from the deterministic NaN-sort UB fix |

*Validation archive (CERN EOS)*: `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr4b_thread_safety/smoke_summary.json`

---


# 3. MR4c (`mr/fix-cable-mapped-blinding`)

## Merge Request Title

`fix(ntuple): use WaveformCableMappingTool channels and configurable threshold for real-data blinding`

---

### Metadata

- **MR ID**: `MR4c` (Standalone 1-commit real-data blinding bugfix MR — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/fix-cable-mapped-blinding` (`317df2f6a2872758c0cfc81c6770b2fcba6831a5`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; completely decoupled from `MR3` reduced VetoNu charge and `MR1` geometry rotation so blinding sign-off can proceed independently)
- **Diffstat**: `1` atomic commit, `2` files changed, `+35 / -4` lines in `PhysicsAnalysis/NtupleDumper`
- **Backward compatibility**: On non-blinded / default-kept events, **`0-ULP` bitwise identical** across `591/591` branches (`015849`) and `530/530` branches (`015387`) vs `faser/calypso:master` (`9efc808c`)

---

### 1. Why This Change Is Needed

On `faser/calypso:master`, `NtupleDumperAlg`'s real-data blinding cut hardcoded legacy Veto channel indices (`{4, 5, 6, 7, 14}`) and a hardcoded `40.0 pC` threshold:

1. **Broken blinding during the 2024 CaloNu period (`runs 15845–16927`)**: During CaloNu running, Veto Station 1 and Station 2 were remapped to Digitizer 2 channels (`veto1 = {20, 21}`, `veto2 = {22, 23}`), while `vetonu` remained `{4, 5}`. The hardcoded legacy indices read non-veto channels, falsely blinding **+85 events per 1,000** when blinding was active.
2. **Missed channel on pre-CaloNu 2024 data**: Even on 2024 pre-CaloNu data (`015387`), Veto Station 1 occupies `{14, 15}`, so the hardcoded list omitted channel `15`. Because blinding triggers when *no* checked veto channel exceeds the `40.0 pC` threshold, events firing only channel `15` were falsely blinded (**+4 false blinds per 1,000 events**: `397` vs `393` true blinded events).
3. **Hardcoded charge threshold**: Hardcoding `40.0 pC` prevented adjusting the blinding veto threshold cleanly via Gaudi job options for systematics or period updates.

By querying `WaveformCableMappingTool` (`m_wave_map`) directly for the active `vetonu`, `veto1`, and `veto2` channels, blinding works identically and accurately across 2022, 2023, 2024 pre-CaloNu, 2024 CaloNu, 2024 post-CaloNu, 2025, and 2026 geometries without per-period hardcoding.

---

### 2. What Was Changed

#### 2.1 Atomic Commit Breakdown (`9efc808c..317df2f6`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `317df2f6` | `fix(ntuple): use WaveformCableMappingTool channels and configurable threshold for real-data blinding` | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.{h,cxx}` (`+35 / -4`) |

#### 2.2 Gaudi Property & Defaults

| Component.Property | Type | Default | Description |
| --- | --- | --- | --- |
| `NtupleDumperAlg.BlindingVetoChargeThreshold` | `double` | `40.0` [pC] | Veto scintillator raw-charge threshold used for real-data blinding (matches legacy `40.0 pC` default) |

#### 2.3 Explicitly Out of Scope

- **No reduced VetoNu charge algorithm or timing preset changes** (isolated in `MR3`: `mr/vetonu-reduced-charge`).
- **No ACTS geometry rotation or `OutputFaserFrame` changes** (isolated in `MR1`: `mr/geo-rotation`).
- **No CLI script edits** (`faser_ntuple_maker.py` blinding CLI `--unblind` / `--onlyblind` works unchanged).

---

### 3. Samples & Tests Executed

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, `libchecker_gccplugins.so` enabled (`0` warnings).

1. **Default behavior & bitwise parity** (5,000 events per run):
   - 2024 CaloNu Real Data run `015849` (`TI12DataCaloNu`, `OFLCOND-FASER-05`, `5,000` events): `--unblind`, default blinding, and `--onlyblind`.
   - 2024 Pre-CaloNu Real Data run `015387` (`TI12Data04`, `OFLCOND-FASER-05`, `5,000` events): `--unblind`, default blinding, and `--onlyblind`.
2. **Active blinding ground-truth validation** (1,000 events per run with `CaloCut = -1` to exercise the veto blinding decision on every event):
   - Verified `MR4c` blind/keep partition against independent ground truth computed directly from the 6 mapped `Veto{10,11,20,21,Nu0,Nu1}_raw_charge` ntuple branches at both default `40.0 pC` and custom `200.0 pC` (`BlindingVetoChargeThreshold=200.0`).
   - Verified exact partition conservation (`blind_kept + onlyblind == N_events`).
3. **Full-segment Real Data checks in `mr/integration` (Wave 4)**:
   - Unblinded controls on full segments of `015849` (`19,338` kept events) and `015387` (`18,440` kept events), zero crashes.

---

### 4. Quantitative Test Results

| Check | Sample | `master` (`9efc808c`) | `MR4c` (`317df2f6`) | Ground Truth (6 mapped veto chs) | Status |
| --- | --- | :-: | :-: | :-: | :-: |
| Mapped veto channels | `015849` (CaloNu) | Hardcoded `{4,5,6,7,14}` | `vetonu={4,5}`, `veto1={20,21}`, `veto2={22,23}` | Matches `WaveformCableMappingTool` | **PASS** |
| Mapped veto channels | `015387` (Pre-CaloNu) | Hardcoded `{4,5,6,7,14}` (missing ch 15) | `vetonu={4,5}`, `veto2={6,7}`, `veto1={14,15}` | Matches `WaveformCableMappingTool` | **PASS** |
| Default 5,000-evt bitwise parity | `015849` (`591` brs) / `015387` (`530` brs) | Ref | **`0` diffs (`591/591`, `530/530`)** | Exact `0-ULP` | **PASS** |
| Active blinding (`40.0 pC`, 1,000 evts) | `015849` (CaloNu) | `485` blinded (**+85 false blinds**) | **`400` blinded / `600` kept** | **`400` blinded** | **100% exact (`0` diffs)** |
| Active blinding (`200.0 pC`, 1,000 evts) | `015849` (CaloNu) | Not configurable | **`757` blinded / `243` kept** | **`757` blinded** | **100% exact (`0` diffs)** |
| Active blinding (`40.0 pC`, 1,000 evts) | `015387` (Pre-CaloNu) | `397` blinded (**+4 false blinds from omitted ch 15**) | **`393` blinded / `607` kept** | **`393` blinded** | **100% exact (`0` diffs)** |
| Partition conservation (`kept + onlyblind`) | `015849` & `015387` | — | `600+400=1000`, `607+393=1000` | Exact | **PASS** |

*Validation archive (CERN EOS)*: `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr4c_blinding/smoke_summary.json`

---


# 4. MR4d (`mr/infra-tracking-config`)

## Merge Request Title

`feat(kalman): add AbsPdgHypothesis, hadron pdgToCharge fix, CKF material switches and FaserActs ConfigFlags infrastructure`

---

### Metadata

- **MR ID**: `MR4d` (Tracking configuration infrastructure & hadron charge-sign bugfix MR — **depends only on `MR4b`, 0 rotation dependencies**)
- **Source branch**: `xcheng/calypso:mr/infra-tracking-config` (`faf1017141aa369d7e72ba02f8b073055bf77248`)
- **Target branch**: `faser/calypso:master` (stacked cleanly on `MR4b` `mr/fix-thread-safety` `fdbcf03c`)
- **Dependencies**: `MR4b` (`mr/fix-thread-safety`); **zero dependency on `MR1` (`mr/geo-rotation`)**
- **Diffstat**: `3` atomic commits, `19` files changed, `+546 / -144` lines across `CalypsoConfiguration`, `FaserActsKalmanFilter`, and `RootWriterTools`
- **Backward compatibility**: All new `FaserActs.*` flags and Gaudi properties default strictly to `faser/calypso:master` values (`AbsPdgHypothesis=13`, `CkfMultipleScattering=True`, `CkfEnergyLoss=True`, `MaxSharedClusters=6`, etc.). Only known intentional difference vs `9efc808c` is fixing the hardcoded `pion()` mass hypothesis in `RootTrajectorySummaryWriterTool` truth extrapolation to use the actual particle hypothesis (`muon()` for `|PDG|=13`, affecting only `t_time`, `res_eT_fit`, `pull_eT_fit`).

---

### 1. Why This Change Is Needed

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

### 2. What Was Changed

#### 2.1 Atomic Commit Breakdown (`mr/fix-thread-safety..mr/infra-tracking-config`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `8723eecd` | `feat(kalman,writers): add configurable AbsPdgHypothesis and fix hadron pdgToCharge sign lookup` | `ParticleHypothesisHelpers.h` (new), `test/ParticleHypothesisHelpers_test.cxx` (new), `CMakeLists.txt`, `CKF2.{h,cxx}`, `CreateTrkTrackTool.{h,cxx}`, `KalmanFitterTool.{h,cxx}`, `CircleFitTrackSeedTool.{h,cxx}`, `RootSeedWriteTool.cxx`, `RootTrajectorySummaryWriterTool.cxx`, `RootTrajectoryStatesWriterTool.cxx` (`+296 / -34`) |
| 2 | `3209a948` | `feat(kalman): expose CKF material-effect switches and configurable KF/Seed thresholds with master defaults` | `TrackFinderFunction.{h,cxx}`, `CKF2.{h,cxx}`, `KalmanFitterTool.{h,cxx}`, `CircleFitTrackSeedTool.{h,cxx}` (`+46 / -24`) |
| 3 | `faf10171` | `feat(kalman): add FaserActs ConfigFlags, non-clobbering CKF2Cfg kwargs and effective-config logging` | `Control/CalypsoConfiguration/python/AllConfigFlags.py`, `Tracking/Acts/FaserActsKalmanFilter/python/FaserActsConfigFlags.py` (new), `python/CKF2Config.py` (`+204 / -86`) |

#### 2.2 ConfigFlags, Gaudi Properties, Defaults & Fail-Fast Guards

| ConfigFlag / Kwarg | Gaudi Component.Property | Type | Default (`master` parity) | Guard / Notes |
| --- | --- | --- | --- | --- |
| `FaserActs.AbsPdgHypothesis` | `CKF2`, `CreateTrkTrackTool`, `KalmanFitterTool`, `CircleFitTrackSeedTool` `.AbsPdgHypothesis` | `int` | `13` ($\mu$) | **Guard G5**: `initialize()` fails (`StatusCode::FAILURE`) if `AbsPdgHypothesis` is outside `{11, 13, 15, 211, 321, 2212}` |
| `FaserActs.CkfMultipleScattering` | `CKF2.CkfMultipleScattering` | `bool` | `true` | Propagated to `TrackFinderFunction` |
| `FaserActs.CkfEnergyLoss` | `CKF2.CkfEnergyLoss` | `bool` | `true` | Propagated to `TrackFinderFunction` |
| `CKF2Cfg` kwargs | `CKF2.MaxSharedClusters`, `MinNumberMeasurements` | `size_t` / `int` | `6` / `12` | Non-clobbering via `kwargs.setdefault(...)` |
| `CKF2Cfg` kwargs | `KalmanFitterTool.RefitCovarianceScale`, `OriginOffsetMm` | `double` | `10.0` / `10.0` | Normalized to `PascalCase` matching `SeedCovarianceScale` |
| `CKF2Cfg` kwargs | `CircleFitTrackSeedTool.std_cluster`, `OriginOffsetMm`, `BackwardOriginZMm`, `MinSeedClusters`, `MaxSharedSeedClusters` | `double` / `size_t` | `0.0231`, `10.0`, `2470.0`, `10`, `6` | Explicitly wired from previously hardcoded constants |
| `CKF2Cfg` kwargs | `absPdgHypothesis`, `initialVarianceInflation`, `seedToolKwargs` | Python | `13`, `[100,100,100,100,1000]`, `{}` | Emits single-line structured `FASER_EFFECTIVE_CONFIG_JSON` (`schema_version=1`) |

#### 2.3 Explicitly Out of Scope

- **No ACTS geometry rotation** (`MR1`: `mr/geo-rotation`).
- **No tracking algorithm modifications** (`IsolateCandidateSmoothing`, `FixGetYNaN`, `UseLocalTangent`, `SeedBFieldTesla`, `FixSeedLocCovariance`, `UseAnisotropicSeedAngles`, exploratory seeding — all isolated in `MR2`: `mr/tracking-improvements`).

---

### 3. Samples & Tests Executed

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, `libchecker_gccplugins.so` enabled.

1. **New C++ unit test**: `ctest -R ParticleHypothesisHelpers_test` validating `isSupportedHypothesisPdg`, `actsParticleHypothesis`, `trkParticleHypothesis`, and `pdgToCharge` for $e^\pm, \mu^\pm, \tau^\pm, \pi^\pm, K^\pm, p/\bar{p}$ plus rejection of unsupported PDG codes.
2. **Negative Fail-Fast Guard G5 test**: Passing `AbsPdgHypothesis = 999` in Athena confirms immediate `StatusCode::FAILURE` (`rc = 1`).
3. **Default parity vs `faser/calypso:master` (`9efc808c`)**:
   - MC24 `DSID 100116` ($\mu^+$, 50 events) and `DSID 110051` ($A' \to e^+e^-$, 50 events) comparing `track_summary_ckf` (`95` branches), `track_states_ckf` (`187` branches), and `seed_summary` (`144` branches).
4. **ACTS Material-Effect 2×2 Ablation (Stage 11 Task 4, `G_T4_mat`)**:
   - Exercised `FaserActs.CkfEnergyLoss` and `FaserActs.CkfMultipleScattering` on `10,000` MC24 `100116_f00` $\mu^+$ events (`9,997/10,000` reconstructed; 3 deterministic outer-aperture `r = 125.6 mm` `KalmanFitterError:3` events when MS is turned off).

---

### 4. Quantitative Test Results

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

---


# 5. MR1 (`mr/geo-rotation` / `feature/acts-geometry-rotation`)

## Merge Request Title

`feat(geometry,tracking,ntuple): add runtime-configurable ACTS geometry rotation (TrackingGeometry.GeometryRotation)`

---

### Metadata

- **MR ID**: `MR1` (Pure ACTS Geometry Rotation — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/geo-rotation` (exact mirror: `xcheng/calypso:feature/acts-geometry-rotation`, `c6efcb2e27290871671ad18972e760de1395c0b0`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; standalone Tier-3 236-package clean build verified)
- **Diffstat**: `7` atomic commits, `45` files changed, `+1786 / -486` lines (plus `2.2 MB` compressed rotated material map) across `CalypsoConfiguration`, `FaserActsGeometryInterfaces`, `FaserActsGeometry`, `FaserActsKalmanFilter`, `FaserActsVertexing`, `RootWriterTools`, `NtupleDumper`, and `Reconstruction`
- **Default behavior & backward compatibility**: **`TrackingGeometry.GeometryRotation = False` by default** — strictly **`0-ULP` bitwise identical** to `faser/calypso:master` (`9efc808c`) across `100%` of branches (`522/522` MC PHYS, `591/591` Real Data PHYS, `427/427` diagnostic branches, **0 exceptions**). Enabling globally after review is a single-line default flip.

---

### 1. Why This Change Is Needed

In the nominal FASER coordinate frame, the beam axis lies along $+z_F$, placing forward tracks directly on the polar coordinate singularity ($\theta_F \approx 0$) of ACTS bound/free spherical parameterizations $(\phi, \theta)$:

1. **Eliminating the polar singularity without ad-hoc hacks**: Rotating the internal ACTS tracking frame by $R_y(+\pi/2)$ (mapping physical $+z_F \to +x_{\text{ACTS}}$, $+x_F \to -z_{\text{ACTS}}$, $+y_F \to +y_{\text{ACTS}}$) places forward tracks on the equator ($\theta_{\text{ACTS}} \approx \pi/2$, $\phi_{\text{ACTS}} \approx 0$) where the spherical chart is smooth and non-singular.
2. **Directly addressing prior FASER reviewer feedback on monolithic rotation branches**:
   - **Purely runtime-configurable & zero-disruption default**: Previously, geometry rotation was hardcoded at compile/context level and bundled together with tracking-algorithm changes, blinding fixes, and reduced VetoNu charge. Here, `TrackingGeometry.GeometryRotation` is a single runtime flag defaulting to **`False`** (reusing Athena's existing `TrackingGeometry.*` flag namespace to avoid any collision with ATLAS `Acts.*`).
   - **Zero half-rotated illegal states (compile-time + runtime guards)**: Eliminated all 8 hardcoded default-constructed `FaserActsGeometryContext{}` call sites by adding `IFaserActsTrackingGeometrySvc::geometryRotation()`, propagating it through `FaserActsAlignmentStore` and every consumer, removing dangerous `bool rotated = true` defaults from `FaserActsFrameTransforms.h`, deleting zero-arg `FASERMagneticFieldWrapper()`, and deleting the legacy 3-arg `Seed::get_params()`.
   - **Pure spherical-to-equatorial angular Jacobian (zero new tuning)**: When `GeometryRotation = True`, `CKF2Config.py` maps `master`'s isotropic angular cone $\sigma_{\text{dir}} = 2.9 \times 10^{-4}\text{ rad}$ onto the equatorial frame ($\sigma_{\phi,\text{rot}} = \sigma_\theta = 2.9 \times 10^{-4}\text{ rad}$, `covPhi = 8.41e-6`). This uses **zero newly tuned parameters** while completely eliminating the `-4 pp` efficiency regression and `16 mm` Overlay efficiency crater observed when applying legacy unrotated `covPhi` in the rotated frame.
   - **Material map availability vs CVMFS DBRelease**: The verified `2.2 MB` compressed rotated row-major material map (`Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz`, installed via `atlas_install_data`) is bundled so reviewers and CI can test `--geometryRotation` immediately before a CVMFS DBRelease update. Resolution still prioritizes explicit `--materialMap`, `FASER_ACTS_MATERIAL_MAP`, `PathResolver`, and CVMFS, and a 2-ms frame sniffer (`verifyMaterialMapFrame()`) guarantees **zero silent fallback** to the unrotated map.
   - **Clean physical FASER-frame output**: `NtupleDumperAlg` (`OutputFaserFrame = true` by default), POCA vertexing, `FASERNU-05`/`TI12MC05` PixelPreshower + PreshowerScint extrapolation, and `KalmanFitterTool::getUnbiasedResidual` (`TSOS4Residual::fit_global_{x,y,z}`) all transform back to the physical FASER frame cleanly.

---

### 2. What Was Changed

#### 2.1 Atomic Commit Breakdown (`9efc808c..c6efcb2e`)

| # | Commit SHA | Subject | Key Files & Scope |
| :-: | --- | --- | --- |
| 1 | `db940c06` | `feat(geometry): add frame transform helpers, runtime GeometryRotation context and rotated B-field wrapper` | `FaserActsFrameTransforms.h` (new, 18 explicit-arg helpers), `FaserActsGeometryContext.h` (`geometryRotation{false}`), `FASERMagneticFieldWrapper.h` (`= delete` zero-arg ctor, $R(\nabla B)R^T$), `FaserActsAlignmentStore.{h,cxx}`, `test/FaserActsFrameTransforms_test.cxx` (new), `CMakeLists.txt` (`+421 / -20`) |
| 2 | `1a287b97` | `feat(geometry): wire GeometryRotation property through TrackingGeometrySvc, alignment algs and volume/layer builders` | `IFaserActsTrackingGeometrySvc.h`, `FaserActsTrackingGeometrySvc.{h,cxx}`, `FaserActsDetectorElement.{h,cxx}`, `CuboidVolumeBuilder.cxx`, `FaserActsLayerBuilder.cxx`, `FaserActsAlignmentCondAlg.cxx`, `FaserNominalAlignmentCondAlg.cxx`, `FaserActsTrackingGeometryTool.cxx`, `FaserActsMaterialTrackWriterSvc.cxx` (`+256 / -144`) |
| 3 | `d281c586` | `feat(geometry): add TrackingGeometry.GeometryRotation flag, rotated material map resolver and frame validator` | `AllConfigFlags.py`, `FaserActsGeometryConfigFlags.py` (new), `ActsGeometryConfig.py`, `RotatedMaterialMap.py` (new), `data/material-maps-alma9-rotated-rowmajor.json.gz` (2,271,338 B), `FaserActsExtrapolationTool.cxx`, `FaserActsGeometryBoundaryTestAlg.cxx`, `test/FaserActsGeometryBoundary_test.py`, `test/test_rotated_material_map.py` (new), `CMakeLists.txt` (`+488 / -28`) |
| 4 | `ca171985` | `feat(kalman): adapt CKF2, KalmanFitterTool, CircleFitTrackSeedTool and seed angular Jacobian to GeometryRotation` | `FaserActsKalmanFilterAlg.cxx`, `CKF2.cxx`, `KalmanFitterTool.cxx` (including `getUnbiasedResidual` `TSOS4Residual` physical-frame conversion), `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py` (`sigma_phi = 2.9e-4` when rotated), `FASERMagneticFieldWrapper.h` (`+92 / -49`) |
| 5 | `d29e5061` | `feat(writers): adapt ACTS seed, summary and states ROOT writers to GeometryRotation` | `RootSeedWriteTool.{h,cxx}`, `RootTrajectorySummaryWriterTool.cxx`, `RootTrajectoryStatesWriterTool.{h,cxx}`, `CircleFitTrackSeedTool.{h,cxx}` (remove legacy 3-arg `get_params`) (`+113 / -64`) |
| 6 | `3a75690a` | `feat(vertexing,ntuple): adapt POCA vertexing, FASERNU-05 PixelPreshower and NtupleDumper output frame to GeometryRotation` | `PointOfClosestApproachSearchTool.{h,cxx}`, `NtupleDumperAlg.{h,cxx}` (`OutputFaserFrame = true`, all station + `FASERNU-05` PixelPreshower + PreshowerScint extrapolations, POCA vertex output) (`+290 / -182`) |
| 7 | `c6efcb2e` | `feat(reco): expose --geometryRotation and --materialMap CLI options and document rotated ACTS frame` | `faser_reco.py`, `faser_ntuple_maker.py`, `Tracking/Acts/FaserActsGeometry/doc/master_integration.md` (new) (`+130 / -3`) |

#### 2.2 ConfigFlags, CLI Options, Properties & Fail-Fast Guards

| Entry Point | Gaudi Property | Type | Default | Behavior |
| --- | --- | --- | --- | --- |
| `TrackingGeometry.GeometryRotation` / `--geometryRotation` | `FaserActsTrackingGeometrySvc.GeometryRotation` | `bool` | **`false`** | Switches entire ACTS geometry, B-field, seeding, CKF, refit, writers, POCA vertexing, and ntuple extrapolation consistently |
| `TrackingGeometry.MaterialSource` / `--materialMap` | `FaserActsTrackingGeometrySvc.MaterialMapInputFile` | `string` | `"COOL"` (auto-resolves per `GeometryRotation`) | Priority: `--materialMap` > `FASER_ACTS_MATERIAL_MAP` > `PathResolver` / CVMFS > bundled `.json.gz` |
| `NtupleDumperAlg` kwarg | `NtupleDumperAlg.OutputFaserFrame` | `bool` | **`true`** | Always writes physical FASER-frame coordinates/momenta in `PHYS` ntuples (deprecated dead alias `RotatedPhysicalAngles` removed) |

**Fail-Fast Guards**:
- **Guard G1 (Material map frame sniffer)**: `RotatedMaterialMap.py::verifyMaterialMapFrame()` inspects the first surface transform (`rotation == [0,0,1, 0,1,0, -1,0,0]` & `|translation[0]| > 100` for rotated vs `rotation == null` & `|translation[2]| > 100` for unrotated); raises `ValueError` before Athena starts on any mismatch.
- **Guard G2 (No silent unrotated fallback)**: `GeometryRotation=True` with a missing material map immediately raises `FileNotFoundError`.
- **Guard G6 (Compile-time anti-half-rotation)**: Deleted `= true` defaults in `FaserActsFrameTransforms.h`, deleted zero-arg `FASERMagneticFieldWrapper()`, and deleted 3-arg `Seed::get_params()`.

#### 2.3 Explicitly Out of Scope (Cleanly Decoupled)

- **No tracking-algorithm changes** (`IsolateCandidateSmoothing`, `FixGetYNaN`, `UseLocalTangent`, `SeedBFieldTesla`, `FixSeedLocCovariance`, `UseAnisotropicSeedAngles` — all isolated in `MR2`).
- **No reduced VetoNu charge or blinding changes** (isolated in `MR3` and `MR4c`).
- **No unrelated writer/CLI/thread-safety fixes** (isolated in `MR4a`, `MR4b`, `MR4d`).
- **Downstream consumers not modified in MR1** (explicitly documented in `Tracking/Acts/FaserActsGeometry/doc/master_integration.md`): `NeutrinoSearchAlg`, `PerformanceWriterTool` (disabled by default), legacy `FaserActsPatternRecognition/` & `TrackFinders/` seeders, and `TwoTrackOverlayNTuplerAlg`. StoreGate `TrackCollection` stores tracks in the active ACTS frame; `NtupleDumperAlg` (`PHYS` output) transforms back to the physical FASER frame.

---

### 3. Samples & Tests Executed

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

### 4. Quantitative Test Results

#### 4.1 Standalone Unit Tests, Guards & Gate C0 (`GeometryRotation = False`)

| Verification Gate | Sample / Scope | Result |
| --- | --- | --- |
| Tier-3 236-pkg standalone CTests | `mr/geo-rotation` (`c6efcb2e`) | **6/6 CTests PASS** (`FaserActsFrameTransforms_test`, `FaserActsRotatedMaterialMap_test`, `FaserActsGeometryBoundary_test`, `FaserActsGeometryBoundaryRotated_test`, `GeoModelFaserUtilities_GeoGetIds_test`, `GeoModelFaserUtilities_GeoVisitVolumes_test`) |
| Guards G1 & G2 | Mismatched / missing material map | **PASS** (immediate `ValueError` / `FileNotFoundError`, zero silent fallback) |
| Gate C0 — MC `100116` PHYS | 200 evts (overlay) & 50 evts (standalone), `522` brs | **`100% 0-ULP` (`max \|Delta\| = 0.0`, 0 exceptions)** |
| Gate C0 — MC `110051` PHYS | 200 evts (overlay) & 50 evts (standalone), `522` brs | **`100% 0-ULP` (`max \|Delta\| = 0.0`, 0 exceptions)** |
| Gate C0 — Real Data `015849` PHYS | 200 evts (overlay) & 50 evts (standalone), `591` brs | **`100% 0-ULP` (`max \|Delta\| = 0.0`, 0 exceptions)** |
| Gate C0 — Diagnostic Writers (`100116`) | 50 evts: states (`188` brs), summary (`95` brs), seeds (`144` brs) | **`100% 0-ULP` (`427/427` brs, `max \|Delta\| = 0.0`)** |
| `TI12MC05` PixelPreshower (`110051`) | 200 evts (`422` tracks) & 1,000 evts (`2,117` `R0` tracks) | **`100%` valid extrapolation** across all 4 pixel layers & 2 preshower scintillators (`R0_rot_only` `Track_X_atPixelLayer0..3` mean **`-2.58 mm`**, std **`43.09–43.14 mm`**, `p_med = 623.1 GeV`, `chi2/ndf = 1.18`, matching `U0` `-2.82 mm`, `43.53–43.57 mm`; `R7_all_stage09` `2,124` tracks: mean `-2.63 mm`, std `43.75–43.81 mm`) |

#### 4.2 Physics Impact of Pure MR1 Rotation (`U0_baseline` $\to$ `R0_rot_only`, Zero New Tuning)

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

#### 4.3 Deconfounded Causal & Symmetry Proofs (Stage 11)

- **Exact Same-Track Pairing (`110051`, `U0 -> R0`)**: Out of `21,905` common matched particles, **`89.2%` (`19,532` tracks)** use the exact same SCT hit set ($J = 1.0$), yet show **`Delta f(p<0.5) = -25.48 pp [-26.08, -24.89]`**, **`Delta MisID = -6.65 pp [-7.03, -6.25]`**, **`Delta(chi2/ndf) = -0.140 [-0.145, -0.135]`**, and net **`+571`** gained tracks (`2,275` gained vs `1,704` lost, exact McNemar $p = 1.6 \times 10^{-19}$). On matched anisotropic covariance (`U7 -> R7`), pure rotation delivers `-27.19 pp` half-momentum tail (`p = 6.05e-35`), with **`62.3%–64.9%` same-track improvement vs `18.7%–20.0%` degradation**, robust across `purity in {0.50, 0.70, 0.90}`.
- **Charge Symmetry After Rotation (Stage 11 Task 8D)**: After 5D entropy balancing on `(log10 p, x_F, y_F, theta_X, theta_Y)` (`max |SMD| = 0.00000 < 0.05`) between `100116` ($\mu^+$, 50k) and `100117` ($\mu^-$, 50k), the residual charge asymmetry is **`Delta_asym = -0.0415% [-0.1086%, +0.0261%]`** for `R0_rot_only` (and `-0.0248% [-0.1022%, +0.0432%]` for `R7`), fully consistent with exact zero; the naive unweighted `-0.189%` offset was a pure beam-spectrum/angle confounding artifact. The raw $\mu^- - \mu^+$ charge-misID asymmetry drops from `+0.29 pp` (`U0`) to `+0.01 pp` (`R0`).
- **Muon Residual Bias Fully Explained (Stage 11 Task 4)**: The remaining `-4%..-25%` negative momentum residual on MC24 muons relative to generator $p_{\text{prod}}(z_F = -3990\text{ mm})$ is **100% physical upstream energy loss** across `1,965.20 g/cm^2` (`258.36 X_0`, including `198.54 g/cm^2` `TrenchAndWall` concrete, `1,621.05 g/cm^2` FASERnu tungsten/emulsion, and `122.84 g/cm^2` lead shielding), whereas the spectrometer S1–S3 contains only `3.05 g/cm^2` (`0.126 X_0`). Evaluated against local Geant4 truth $p_{\text{G4}}(\text{S1})$ on `6,000` single-$\mu^\pm$ events (`15–1000 GeV`), rotated ACTS reconstruction closes to **`0.00%` within 95% CI at all 6 energies** (`+0.06%, +0.17%, -0.00%, -0.15%, -0.15%, -0.03%`), with 9-layer depth drift `< 0.08%`.

*Validation archives (CERN EOS)*:
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr1_geo_rotation/gate_c0_standalone_summary.json`
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/mr_refactor_validation_report.pdf`
- `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/`

---


# 6. MR2 (`mr/tracking-improvements`)

## Merge Request Title

`feat(kalman,seeding): add standalone frame-agnostic CKF smoothing, seed numerical/tangent/covariance improvements and exploratory seeders`

---

### Metadata

- **MR ID**: `MR2` (Standalone Tracking & Seeding Algorithm Improvements — **depends only on `MR4b` + `MR4d`, ZERO dependency on `MR1` geometry rotation**)
- **Source branch**: `xcheng/calypso:mr/tracking-improvements` (`529446e95719607cf67d5dd19934efab5bf05b17`)
- **Target branch**: `faser/calypso:master` (stacked cleanly on `MR4d` `mr/infra-tracking-config` `faf10171`)
- **Dependencies**: `MR4b` (`mr/fix-thread-safety`) + `MR4d` (`mr/infra-tracking-config`); **zero dependency on `MR1` (`mr/geo-rotation`)** — builds, passes all CTests, and runs cleanly in both unrotated and rotated frames
- **Diffstat**: `7` atomic commits, `11` files changed, `+1617 / -65` lines across `FaserActsKalmanFilter` (including `CandidateIsolatedSmoothing` and `CircleFitTrackSeedFixes_test` C++ unit tests)
- **Default behavior & backward compatibility**: **Every single new algorithm switch defaults to `False`, and `FaserActs.SeedBFieldTesla` defaults to `0.55` T** — achieving **`426/426` branches `0-ULP` bitwise identical** against `MR4d` on `100116` and `110051`. Non-default experimental parameters emit explicit `[EXPERIMENTAL CONFIGURATION]` warnings.

---

### 1. Why This Change Is Needed (Addressing Reviewer Questions)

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

### 2. What Was Changed

#### 2.1 Atomic Commit Breakdown (`mr/infra-tracking-config..mr/tracking-improvements`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `0361cff5` | `fix(kalman): add candidate-isolated CKF smoothing option (IsolateCandidateSmoothing) with unit test` | `CKF2.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `CMakeLists.txt`, `test/CandidateIsolatedSmoothing_test.cxx` (new), `doc/candidate_smoothing.md` (new) (`+259 / -0`) |
| 2 | `ac9c30a7` | `fix(seeding): add FixGetYNaN numerical stability guard and NaN-safe seed comparator` | `CircleFitTrackSeedHelpers.h` (new), `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `CMakeLists.txt`, `test/CircleFitTrackSeedFixes_test.cxx` (new) (`+239 / -17`) |
| 3 | `f8cdbb86` | `feat(seeding): add UseLocalTangent analytical circle tangent seed direction option` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` (`+114 / -10`) |
| 4 | `e2c5269a` | `feat(seeding): add configurable SeedBFieldTesla effective dipole field parameter (experimental 0.473662 T preset)` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py` (`applyFaserActsPreset`), `test/CircleFitTrackSeedFixes_test.cxx` (`+131 / -13`) |
| 5 | `66996139` | `fix(seeding): add frame-independent FixSeedLocCovariance option correcting swapped covLoc0/covLoc1` | `CKF2Config.py`, `FaserActsConfigFlags.py` (`+24 / -6`) |
| 6 | `cb8b287b` | `feat(seeding): add frame-agnostic UseAnisotropicSeedAngles with SPD pole-regularized unrotated Jacobian` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` (`+204 / -6`) |
| 7 | `529446e9` | `feat(seeding): add frame-agnostic exploratory SeedPreFilter, SeedImprovedDedup and FASER-frame SeedStripFieldFit` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` (`+675 / -42`) |

#### 2.2 ConfigFlags, Gaudi Properties, Defaults & Fail-Fast Guards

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

#### 2.3 Explicitly Out of Scope

- **No ACTS geometry rotation** (`MR1`). Note: when `MR1` and `MR2` are combined (as verified on `mr/integration` `e74961b0`), a 3-file integration glue commit unifies rotated vs unrotated angular covariance dispatch and enforces Guard G4.
- **No `NtupleDumper` / blinding / reduced VetoNu charge changes** (`MR3`, `MR4c`).

---

### 3. Samples & Tests Executed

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

### 4. Quantitative Test Results

#### 4.1 Standalone Unit Tests, Guards & Bitwise Closure

- **CTests**: **3/3 PASS** (`ParticleHypothesisHelpers_test`, `CandidateIsolatedSmoothing`, `CircleFitTrackSeedFixes_test`); **Guard G3 PASS** (`rc=1`); **10/10 CTests + G1–G5 PASS** on `mr/integration`.
- **Default OFF parity vs `MR4d`**: **`426/426` branches `0-ULP`** (`max |Delta| = 0.0`) on both `100116` and `110051`.
- **Gate C3 (Full `stage09_recommended` vs Stage 09 backup `d0143aff`)**: **`100% 0-ULP`** on `100116` (`476` brs), `008749` (`48` brs), `10004X` (`48` brs), `015849` (`595` brs), and diagnostic trees (`187+107+144` brs); `110051` `474/476` `0-ULP` (2 vertex momentum magnitude branches differ by `1-ULP`, `~1e-13` rel, from retaining `master`'s `sqrt(px^2+py^2+pz^2)`).
- **Zero-crash dual-frame verification**: All `U0..U7`, `R0..R7`, and `E1..E3` (both unrotated and rotated) execute with `0` crashes.

#### 4.2 Stage 11 Task 1 & Task 2 — `SeedBFieldTesla = 0.473662 T` `[EXPERIMENTAL CONFIGURATION]` Proof & Cal/Val Stability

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

#### 4.3 Stage 11 Task 3 — `UseLocalTangent` Analytical Closure & Tight-Covariance Charge-ID Gains

- **Analytical closure**: Exact field integral $\Lambda_1(0,0) = 85.5928\text{ MeV}\cdot\text{rad}$ matches MC `R0 -> R3` to **`0.15%`** (`100116 -85.47`, `100117 +85.34 MeV·rad`); `UseLocalTangent = True` suppresses directional bias by **`18–40x`** (`100116 -1.1687 -> +0.0631 mrad`; `110051 e-: +0.1232 -> +0.0031 mrad`, `e+: -0.1199 -> -0.0033 mrad`), with **`|Delta origin_z_F| == 0.0 mm`** across all 20 pairs (`121,752` multi-station events).
- **Single-factor Charge-ID recovery under tight covariance (`R7_no_localtan -> R7_all_stage09`)**:
  - `100116` ($\mu^+$, `N=29,378`): unconditional Charge-ID **`77.62% -> 78.63% (+1.01 pp, McNemar p = 3.37e-82)`** (and unrotated `U7_no_localtan -> U7`: `+0.99 pp, p = 4.87e-56`, `cMis 0.250% -> 0.160%`).
  - `100117` ($\mu^-$, `N=30,411`): **`77.54% -> 78.66% (+1.12 pp, p = 1.07e-96)`**.
  - `110033` (low-$p$ $A'$, `N=17,193` / `7,105` pairs): **`65.87% -> 67.95% (+2.08 pp, p = 2.11e-61)`**; opposite-sign (OS) pair efficiency **`57.06% -> 59.94% (+2.89 pp, p = 2.46e-35)`**.
  - Combined lepton Good95 (`e± + μ±`): net **`+0.72 pp`** unconditional correct-charge efficiency (`True+ 68.31%`, `True- 68.35%`; conditional `98.95% / 98.83%`).

#### 4.4 Stage 11 Tasks 7 & 8 — `IsolateCandidateSmoothing`, Station-2 Causal Closure & Incremental Gains Over `MR1`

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

---


# 7. MR3 (`mr/vetonu-reduced-charge`)

## Merge Request Title

`feat(ntuple): add cable-mapped two-tier reduced VetoNu charge, multi-period timing presets and diagnostic branches`

---

### Metadata

- **MR ID**: `MR3` (Reduced VetoNu Charge & Multi-Period Timing Presets — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/vetonu-reduced-charge` (`2b5ba45252f3a91c638a721746b4c7a0ee034636`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; completely decoupled from `MR1` ACTS geometry rotation, `MR2` tracking improvements, and `MR4c` real-data blinding)
- **Diffstat**: `3` atomic commits, `6` files changed, `+576 / -71` lines strictly inside `PhysicsAnalysis/NtupleDumper` (including `test_reduced_charge_config.py` unit test)
- **Backward compatibility**: All non-reduced-charge branches (`459–616` branches across 2022–2026 Data and MC24 GENIE) are **`100%` bitwise identical (`0` bit diffs)** against `faser/calypso:master` (`9efc808c`).

---

### 1. Why This Change Is Needed (Addressing Reviewer Feedback)

> **Reviewer Scope Note**: During earlier reviews of the combined geometry-rotation branch, reviewers specifically noted that the **reduced VetoNu charge calculation design warrants its own dedicated discussion** separate from ACTS tracking/geometry rotation. We therefore extracted all reduced-charge C++, Python timing presets, unit tests, and CLI flags into this standalone, zero-dependency MR (`MR3`) — completely decoupled from `MR1` (`mr/geo-rotation`), `MR2` (`mr/tracking-improvements`), and even `MR4c` (`mr/fix-cable-mapped-blinding`) — so the reduced-charge algorithm and period presets can be reviewed, discussed, tuned, or scheduled on their own timeline without blocking any tracking MR.

Technical motivation for the reduced VetoNu charge updates:

1. **2025/2026 upgraded 4-PMT Preshower fallback failure on `master`**:
   - In 2025 (`TI12Data05`, run `020012`) and 2026 (`022404`), the upgraded 4-PMT Preshower spans Digitizer 1 (`ch 12, 13`, offset `13.27 ns`) and Digitizer 2 (`ch 24, 25`, extra offset `+3.97 ns` in 2025 and `+3.64 ns` in 2026).
   - On `master`, hardcoded legacy timing offsets (`53.625 ns`) and single-tier Preshower lookup caused the VetoNu integration window to miss the throughgoing muon pulse during Preshower fallback events, collapsing the measured median muon charge to **`18.07 pC`** (2025) and **`0.26 pC`** (2026) — falsely placing muons inside the neutrino signal region (`< 30 pC`).
2. **2024 CaloNu & MC24 timing differences**:
   - During the 2024 CaloNu period (`runs 15845–16927`), Veto Station 2 moved to Digitizer 2 (`ch 22, 23`), shifting the Veto–VetoNu localtime offset from `33.165 ns` to `35.783 ns`.
   - MC24 (`WaveformDigitisationTool`) has distinct Veto (`27.21 ns`) and Preshower (`51.41 ns`) timing differences.
3. **`SECONDARY` / `TIMING_SHIFTED` waveform flags & missing diagnostic provenance**:
   - Explicitly handling `SECONDARY` / `TIMING_SHIFTED` (`TimingShiftedOffsetNs = 16.0 ns`) and exporting 4 diagnostic branches (`VetoNu0_reduced_charge_valid`, `VetoNu1_reduced_charge_valid`, `VetoNu_expected_localtime`, `VetoNu_reduced_charge_fallback`) allows downstream neutrino analyses to audit fallback tiers and integration-window validity event by event.
4. **Python-managed timing presets instead of C++ hardcoding**:
   - Moving period- and MC-specific offsets into `NtupleDumperConfig.py` (`REDUCED_CHARGE_TIMING_PRESETS`) with CLI override flags in `faser_ntuple_maker.py` lets analyzers update or override timing constants without recompiling C++.

---

### 2. What Was Changed

#### 2.1 Atomic Commit Breakdown (`9efc808c..2b5ba452`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `41a0b416` | `feat(ntuple): add cable-mapped two-tier reduced VetoNu charge, TIMING_SHIFTED handling and diagnostic branches` | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.{h,cxx}` (`+181 / -61`) |
| 2 | `b613f2c7` | `feat(ntuple): add period- and MC-aware reduced VetoNu charge timing presets and unit tests` | `PhysicsAnalysis/NtupleDumper/python/NtupleDumperConfig.py`, `PhysicsAnalysis/NtupleDumper/CMakeLists.txt`, `PhysicsAnalysis/NtupleDumper/test/test_reduced_charge_config.py` (new, 269 lines) (`+347 / -7`) |
| 3 | `2b5ba452` | `feat(ntuple): expose reduced VetoNu charge timing preset and override CLI flags in faser_ntuple_maker` | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` (`+48 / -3`) |

#### 2.2 Gaudi Properties, Timing Presets, CLI Options & New Branches

**New Ntuple Branches (4 diagnostic branches, no existing branches removed)**:
- `VetoNu0_reduced_charge_valid`, `VetoNu1_reduced_charge_valid`
- `VetoNu_expected_localtime`
- `VetoNu_reduced_charge_fallback` (tier code: `0` = none/inactive, `1` = Veto primary, `2` = Preshower Dig1, `3` = Preshower Dig2)

**Named Timing Presets (`REDUCED_CHARGE_TIMING_PRESETS` in `NtupleDumperConfig.py`)**:

| Preset Name | Auto-Selection Rule (`selectDefaultTimingPreset`) | `VetoVetoNuTimeDifference` [ns] | `PreshowerVetoNuTimeDifference` [ns] | `PreshowerDig2ExtraOffset` [ns] |
| --- | --- | ---: | ---: | ---: |
| `data_default` | 2022, 2023, 2024 pre/post-CaloNu | `33.165` | `53.625` | `0.0` |
| `data_caloNu` | `runtype == "TI12DataCaloNu"` (`runs 15845–16927`) | `35.783` | `53.512` | `0.0` |
| `data_2025` | `runtype == "TI12Data05"` (`run < 22000` or default) | `33.165` | `13.27` | `3.97` |
| `data_2026` | `runtype == "TI12Data05"` (`run >= 22000`) | `33.165` | `13.27` | `3.64` |
| `mc` | `is_mc == True` (MC24) | `27.21` | `51.41` | `0.0` |

Additional Gaudi properties & defaults: `ReducedChargeIntegrationTime = 35.0` ns, `TimingShiftedOffsetNs = 16.0` ns, `Dig2ChannelStart = 16`.
CLI flags added to `faser_ntuple_maker.py`: `--timingPreset`, `--vetoVetoNuTimeDiff`, `--preshowerVetoNuTimeDiff`, `--preshowerDig2ExtraOffset`, `--reducedChargeWindow`.
Also emits structured `FASER_EFFECTIVE_CONFIG_JSON` logging of the resolved timing parameters.

#### 2.3 Explicitly Out of Scope

- **No ACTS geometry rotation or `OutputFaserFrame`** (`MR1`).
- **No tracking / seeding / Kalman filter changes** (`MR2`, `MR4d`).
- **No real-data blinding changes** (`MR4c`).

---

### 3. Samples & Tests Executed

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, `libchecker_gccplugins.so` enabled (`0` warnings).

1. **New Python Unit Test**: `ctest -R test_reduced_charge_config` (`269` lines testing preset auto-selection across all runtypes/run numbers, explicit overrides, unknown preset error handling, and non-mutating `NtupleDumperAlgCfg` kwargs).
2. **Gate C1 — 10-Sample Cross-Period & Reference Validation (`33,000` events total vs `master` `9efc808c` & Ben Wilson's reference waveform ntuples)**:
   - Real Data: 2022 `008090` (`3,000` evts), 2023 `011703` (`3,000` evts), 2024 pre-CaloNu `015387` (`3,000` evts), 2024 CaloNu `015849` (`5,000` evts), 2024 post-CaloNu `016929` (`3,000` evts), 2025 `020012` (`5,000` evts), 2026 `022404` (`5,000` evts).
   - MC24 GENIE neutrino interactions: `200082` (2022/23, `2,000` evts), `200093` (2024 FaserNu, `2,000` evts), `200139` (2024 CaloNu, `2,000` evts).
3. **Wave 4 Full-Segment Multi-Period Real Data & All 9 MC24 GENIE Runs (in `mr/integration`)**:
   - Real Data full segments: `2022_007961`, `2023_011523`, `2024_pre_015387`, `2024_CaloNu_015849`, `2024_post_016963`, `2025_020012`, `2026_022404`.
   - All 9 MC24 GENIE runs (`200082..200146`).

---

### 4. Quantitative Test Results

#### 4.1 Unit Test & Gate C1 (`33,000` Events Across 10 Samples)

- **Unit test**: `test_reduced_charge_config` **1/1 CTest PASS**; `faser_ntuple_maker.py --help` CLI check **PASS**.
- **Non-reduced-charge bitwise invariance**: Across all 10 samples (`459–616` non-reduced-charge branches per sample), **`0` bit diffs** (`100%` unchanged).

| Sample (`N` evts) | Auto Preset | Non-RC Brs Checked (`0` diff) | Agreement vs Ben Ref (`\|ΔQ\|<0.01 pC`) | Signal `<30 pC` Disagreements | Throughgoing $\mu$ Median `Q0` (`master -> MR3`: Preshower-Fallback / All $\mu$) |
| --- | --- | :-: | :-: | :-: | --- |
| `2022_008090` (`3,000`) | `data_default` | `459 / 459` | **`100.00%`** (`max 6.1e-5`) | **`0`** | All $\mu$ (`n=51`): `97.50 -> 97.50 pC` (`ps-fb: n=0`) |
| `2023_011703` (`3,000`) | `data_default` | `459 / 459` | **`100.00%`** (`max 1.2e-4`) | **`0`** | `ps-fb` (`n=5`): `141.67 -> 141.67 pC` (All $\mu$: `88.83 -> 88.83 pC`) |
| `2024_pre_015387` (`3,000`) | `data_default` | `528 / 528` | **`100.00%`** (`max 3.1e-4`) | **`0`** | `ps-fb` (`n=82`): `106.51 -> 106.51 pC` (All $\mu$: `92.19 -> 92.19 pC`) |
| `2024_CaloNu_015849` (`5,000`) | `data_caloNu` | `589 / 589` | **`100.00%`** (`max 1.1e-3`) | **`0`** | `ps-fb` (`n=142`): `87.97 -> 88.29 pC` (All $\mu$: `92.36 -> 90.38 pC`) |
| `2024_post_016929` (`3,000`) | `data_default` | `528 / 528` | **`100.00%`** (`max 4.9e-4`) | **`0`** | `ps-fb` (`n=71`): `84.93 -> 84.93 pC` (All $\mu$: `90.52 -> 90.52 pC`) |
| **`2025_020012` (`5,000`)** | `data_2025` | `616 / 616` | — | — | **`ps-fb` (`n=41`: `6` Dig1 + `35` Dig2): `18.07 -> 93.07 pC` (recovered!)** |
| **`2026_022404` (`5,000`)** | `data_2026` | `616 / 616` | — | — | **`ps-fb` (`n=78` Dig1): `0.26 -> 91.65 pC` (recovered!)** |
| `MC24_Genie2223_200082` (`2,000`) | `mc` | `520 / 520` | — | — | `ps-fb` (`n=4`): `43.12 -> 43.12 pC` (All $\mu$: `86.84 -> 86.84 pC`) |
| `MC24_Genie24FN_200093` (`2,000`) | `mc` | `520 / 520` | — | — | `ps-fb` (`n=6`): `165.06 -> 165.06 pC` (All $\mu$: `139.22 -> 139.22 pC`) |
| `MC24_Genie24CN_200139` (`2,000`) | `mc` | `531 / 531` | — | — | `ps-fb` (`n=12`): `133.28 -> 133.28 pC` (All $\mu$: `358.65 -> 358.65 pC`) |

#### 4.2 Wave 4 Full-Segment Multi-Period Summary (`mr/integration`)

- **Real Data throughgoing-muon peak stability across 2022–2026**: `74.70 pC` (`2022_007961`), `86.56 pC` (`2023_011523`), `85.92 pC` (`2024_pre_015387`), `86.95 pC` (`2024_post_016963`), `86.75 pC` (`2026_022404`), with Preshower Dig1 fallback medians stably at `78.7–87.9 pC`.
- **MC24 GENIE neutrino signal separation (all 9 runs `200082..200146`)**: median reduced VetoNu charge `2.21–5.95 pC`, cleanly separated from throughgoing muons (`< 30 pC` signal window).

*Validation archive (CERN EOS)*: `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr3_reduced_charge/gate_c1_summary.json`

---
