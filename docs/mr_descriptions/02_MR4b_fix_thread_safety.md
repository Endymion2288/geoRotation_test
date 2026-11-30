# Merge Request Title

`fix(kalman,vertexing): remove static/mutable per-event state, fix sort UB, POCA candidate OOB and covariance scaling bounds`

---

## Metadata

- **MR ID**: `MR4b` (Standalone thread-safety & memory-safety bugfix MR — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/fix-thread-safety` (`fdbcf03c38fd7ac463dcb173d9a3d34c4e1770dc`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; prerequisite for `MR4d` and `MR2`)
- **Diffstat**: `2` atomic commits, `4` files changed, `+155 / -114` lines across `FaserActsKalmanFilter` and `FaserActsVertexing`
- **Backward compatibility**: `0-ULP` identical across all clean events (`100116`: `427/427` branches; `110051`: `49/50` events `0-ULP` across `522` branches, with the single differing dense-shower event explained by fixing `std::list::sort` NaN undefined behavior)

---

## 1. Why This Change Is Needed

Static and `mutable` per-event caches in `CircleFitTrackSeedTool` and `PointOfClosestApproachSearchTool` prevented thread-safe execution and broke multi-instance tracking (running multiple `CKF2` instances in the same Athena process), while also harboring subtle undefined-behavior and out-of-bounds bugs:

1. **Cross-event / multi-instance contamination and sort UB in `CircleFitTrackSeedTool`**:
   - Global `static` maps (`s_indexMap`, `s_spacePointMap`) stored raw per-event pointers across invocations, causing data races in multi-threaded Athena and silent pointer corruption whenever two `CKF2` instances ran in the same job.
   - `allSeeds.sort(...)` compared raw seed `chi2` values without checking `std::isfinite(...)`, violating strict weak ordering whenever a degenerate circle fit produced `NaN`, causing undefined ordering behavior in dense electromagnetic showers.
2. **Thread-unsafe `mutable` members and 3 independent logic/bounds bugs in `PointOfClosestApproachSearchTool`**:
   - `mutable` per-event members (`clear()` pattern) violated Athena `const`-tool thread safety.
   - The candidate-pair search loop accessed `i + 1` without checking `i + 1 < size()` (out-of-bounds access).
   - The covariance scaling loop iterated over all 6 bound dimensions instead of `i < 5` (improperly scaling time/6th row) and lacked `m_stepSize > 0`, null-pointer, and `covariance().has_value()` guards.

---

## 2. What Was Changed

### 2.1 Atomic Commit Breakdown (`9efc808c..fdbcf03c`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `a31e021a` | `fix(kalman): remove static event maps from CircleFitTrackSeedTool for thread and cross-event safety` | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.{h,cxx}` (`+56 / -42`) |
| 2 | `fdbcf03c` | `fix(vertexing): remove mutable state, fix candidate loop OOB and covariance scaling bounds in POCA tool` | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.{h,cxx}` (`+99 / -72`) |

### 2.2 Technical Details

- **`CircleFitTrackSeedTool`**:
  - Replaced `static s_indexMap` / `static s_spacePointMap` with event-local `IndexMap` / `SpacePointMap` and explicit `clusterSetSize` passing.
  - Enforced `std::isfinite` strict weak ordering in `allSeeds.sort(...)` so `NaN`-`chi2` seeds deterministically sort after finite seeds.
- **`PointOfClosestApproachSearchTool`**:
  - Removed `clear()` and all thread-unsafe `mutable` member variables; migrated to stack-local `ctx`/`gctx`/vectors and `std::optional` return semantics.
  - Added `m_stepSize > 0`, null-pointer, and `covariance().has_value()` checks; fixed candidate loop bound (`i + 1 < size()`) and covariance scaling loop (`i < 5`).
- **No new configuration flags or switches**: pure thread-safety and memory-safety fixes with `0` `libchecker_gccplugins.so` warnings.

### 2.3 Explicitly Out of Scope

- **No geometry rotation changes** (POCA rotated frame adaptation is cleanly separated into `MR1`).
- **No seed algorithm/parameter changes** (`FixGetYNaN`, `UseLocalTangent`, `SeedBFieldTesla`, etc. are cleanly separated into `MR4d` and `MR2`).

---

## 3. Samples & Tests Executed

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

## 4. Quantitative Test Results

| Check | Sample / Scope | Result |
| --- | --- | --- |
| Static thread-safety checker (`libchecker`) | All modified files in `FaserActsKalmanFilter` & `FaserActsVertexing` | **`0` warnings** |
| Single-instance bitwise parity vs `9efc808c` | `100116` (50 evts: `95` summary + `188` states + `144` seed branches) | **`0` mismatches (`427/427` branches `0-ULP`)** |
| Dual-`CKF2` same-process isolation | `100116` (50 evts, 2 `CKF2` instances in 1 job) | **`0` mismatches (`427/427` branches `0-ULP`)** |
| Dark Photon POCA & dense-shower regression | `110051` (50 evts, `522` PHYS branches, `34` valid POCA vertices) | **`49/50` events (`33/34` vertices) `0-ULP`**; single differing event (`eventID=10`, dense EM shower) fixed `std::list::sort` NaN UB, recovering a `918 GeV` track (`longTracks 5 -> 4`, POCA `vertex_chi2: 1.2625 -> 0.0060`) |
| Multi-instance single-pass closure (Gate C4) | `{100116, 110051}` $\times$ 8 arms $\times$ `{summary, states, seeds}` (200 evts) | **`48/48` TTrees `100% 0-ULP` (`max \|Delta\| = 0.0`)** |
| Overlay Tier-2 closure vs `Jul8` (`U0_baseline`) | `908,731` events (`008749` + `10004X`) | `008749` Data (`265,606` evts): **exact `0` diffs** (`242,571/265,606`); `10004X` MC (`643,125` evts): `+4` events (`595,433` vs `595,429`, `+0.0004 pp` global) from the deterministic NaN-sort UB fix |

*Validation archive (CERN EOS)*: `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr4b_thread_safety/smoke_summary.json`
