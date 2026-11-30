# Merge Request Title

`feat(ntuple): add cable-mapped two-tier reduced VetoNu charge, multi-period timing presets and diagnostic branches`

---

## Metadata

- **MR ID**: `MR3` (Reduced VetoNu Charge & Multi-Period Timing Presets — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/vetonu-reduced-charge` (`2b5ba45252f3a91c638a721746b4c7a0ee034636`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; completely decoupled from `MR1` ACTS geometry rotation, `MR2` tracking improvements, and `MR4c` real-data blinding)
- **Diffstat**: `3` atomic commits, `6` files changed, `+576 / -71` lines strictly inside `PhysicsAnalysis/NtupleDumper` (including `test_reduced_charge_config.py` unit test)
- **Backward compatibility**: All non-reduced-charge branches (`459–616` branches across 2022–2026 Data and MC24 GENIE) are **`100%` bitwise identical (`0` bit diffs)** against `faser/calypso:master` (`9efc808c`).

---

## 1. Why This Change Is Needed (Addressing Reviewer Feedback)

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

## 2. What Was Changed

### 2.1 Atomic Commit Breakdown (`9efc808c..2b5ba452`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `41a0b416` | `feat(ntuple): add cable-mapped two-tier reduced VetoNu charge, TIMING_SHIFTED handling and diagnostic branches` | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.{h,cxx}` (`+181 / -61`) |
| 2 | `b613f2c7` | `feat(ntuple): add period- and MC-aware reduced VetoNu charge timing presets and unit tests` | `PhysicsAnalysis/NtupleDumper/python/NtupleDumperConfig.py`, `PhysicsAnalysis/NtupleDumper/CMakeLists.txt`, `PhysicsAnalysis/NtupleDumper/test/test_reduced_charge_config.py` (new, 269 lines) (`+347 / -7`) |
| 3 | `2b5ba452` | `feat(ntuple): expose reduced VetoNu charge timing preset and override CLI flags in faser_ntuple_maker` | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` (`+48 / -3`) |

### 2.2 Gaudi Properties, Timing Presets, CLI Options & New Branches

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

### 2.3 Explicitly Out of Scope

- **No ACTS geometry rotation or `OutputFaserFrame`** (`MR1`).
- **No tracking / seeding / Kalman filter changes** (`MR2`, `MR4d`).
- **No real-data blinding changes** (`MR4c`).

---

## 3. Samples & Tests Executed

Environment: Athena `24.0.41`, `x86_64-el9-gcc13-opt`, `libchecker_gccplugins.so` enabled (`0` warnings).

1. **New Python Unit Test**: `ctest -R test_reduced_charge_config` (`269` lines testing preset auto-selection across all runtypes/run numbers, explicit overrides, unknown preset error handling, and non-mutating `NtupleDumperAlgCfg` kwargs).
2. **Gate C1 — 10-Sample Cross-Period & Reference Validation (`33,000` events total vs `master` `9efc808c` & Ben Wilson's reference waveform ntuples)**:
   - Real Data: 2022 `008090` (`3,000` evts), 2023 `011703` (`3,000` evts), 2024 pre-CaloNu `015387` (`3,000` evts), 2024 CaloNu `015849` (`5,000` evts), 2024 post-CaloNu `016929` (`3,000` evts), 2025 `020012` (`5,000` evts), 2026 `022404` (`5,000` evts).
   - MC24 GENIE neutrino interactions: `200082` (2022/23, `2,000` evts), `200093` (2024 FaserNu, `2,000` evts), `200139` (2024 CaloNu, `2,000` evts).
3. **Wave 4 Full-Segment Multi-Period Real Data & All 9 MC24 GENIE Runs (in `mr/integration`)**:
   - Real Data full segments: `2022_007961`, `2023_011523`, `2024_pre_015387`, `2024_CaloNu_015849`, `2024_post_016963`, `2025_020012`, `2026_022404`.
   - All 9 MC24 GENIE runs (`200082..200146`).

---

## 4. Quantitative Test Results

### 4.1 Unit Test & Gate C1 (`33,000` Events Across 10 Samples)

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

### 4.2 Wave 4 Full-Segment Multi-Period Summary (`mr/integration`)

- **Real Data throughgoing-muon peak stability across 2022–2026**: `74.70 pC` (`2022_007961`), `86.56 pC` (`2023_011523`), `85.92 pC` (`2024_pre_015387`), `86.95 pC` (`2024_post_016963`), `86.75 pC` (`2026_022404`), with Preshower Dig1 fallback medians stably at `78.7–87.9 pC`.
- **MC24 GENIE neutrino signal separation (all 9 runs `200082..200146`)**: median reduced VetoNu charge `2.21–5.95 pC`, cleanly separated from throughgoing muons (`< 30 pC` signal window).

*Validation archive (CERN EOS)*: `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr3_reduced_charge/gate_c1_summary.json`
