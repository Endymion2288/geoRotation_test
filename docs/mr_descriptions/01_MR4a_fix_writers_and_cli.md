# Merge Request Title

`fix(writers,cli): fix real-data writer crashes, TTree leaks, stack OOB, seedNumber underflow and 4-station IFT CLI wiring`

---

## Metadata

- **MR ID**: `MR4a` (Standalone bugfix & diagnostic writer MR — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/fix-writers-and-cli` (`8c49a1d0d692f8155f499934412696d5bac67194`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; mergeable immediately and independently)
- **Diffstat**: `4` atomic commits, `12` files changed, `+274 / -275` lines across `Reconstruction`, `FaserActsKalmanFilter`, `RootWriterTools`, and `NtupleDumper`
- **Backward compatibility**: `0-ULP` bitwise identical `CKFTrackCollectionWithoutIFT` and track states (outside the fixed uninitialized `rMax_ubs` stack read) against `faser/calypso:master` (`9efc808c`)

---

## 1. Why This Change Is Needed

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

## 2. What Was Changed

### 2.1 Atomic Commit Breakdown (`9efc808c..8c49a1d0`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `79b05535` | `fix(reco,ntuple): fix CLI arg typos, deprecated --overflowFilt crash and 4-station IFT MergeTrackCfg wiring` | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py`, `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py`, `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.h` (`+16 / -18`) |
| 2 | `be2f4de0` | `fix(writers): guard null TrackerSimData on real data and fill reco seed params unconditionally` | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.cxx`, `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` (`+119 / -209`) |
| 3 | `d021fe28` | `fix(kalman,writers): fix TTree double-allocation leaks, rMax_fit stack OOB, seedNumber underflow and log hygiene` | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.{h,cxx}`, `CreateTrkTrackTool.cxx`, `KalmanFitterTool.cxx`, `RootTrajectorySummaryWriterTool.cxx`; `Tracking/Acts/RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx` (`+15 / -44`) |
| 4 | `8c49a1d0` | `feat(writers): add optional seed_nr and per-track measurement diagnostic branches to SummaryWriter` | `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py`, `src/RootTrajectorySummaryWriterTool.{h,cxx}` (`+124 / -4`) |

### 2.2 Properties, Defaults & Guards

- **No artificial feature switches** for genuine crash/leak/OOB/CLI bugfixes (Commits 1–3).
- **`RootTrajectorySummaryWriterTool.writeMeasurements`** (exposed via `CKF2Cfg(..., writeMeasurements=False)`): `bool`, default **`False`** (strictly preserves compact `master` summary output unless explicitly enabled). When `True`, writes the 11 per-track measurement diagnostic branches; `seed_nr` is written with valid `0 <= seed_nr < nSeeds` (no `UINT_MAX`).
- Removed unused dead member `m_detManager` in `CKF2.h` and unused headers in `NtupleDumperAlg.h`.

### 2.3 Explicitly Out of Scope

- **No ACTS geometry rotation** (isolated in `MR1`: `mr/geo-rotation`).
- **No tracking algorithm changes or new ConfigFlags** (isolated in `MR4d` and `MR2`).
- **No thread-safety refactors or blinding/reduced-charge changes** (isolated in `MR4b`, `MR4c`, `MR3`).
- The pre-existing upstream `RootTrajectorySummaryWriterTool.cxx:552-554` `!truthParameters` early `continue` vector-length mismatch on MC events without truth parameters is intentionally left untouched in this MR to preserve strict `master` parity and can be addressed in a dedicated follow-up patch if desired.

---

## 3. Samples & Tests Executed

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

## 4. Quantitative Test Results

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
