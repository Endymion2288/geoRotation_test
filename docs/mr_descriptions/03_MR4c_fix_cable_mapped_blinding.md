# Merge Request Title

`fix(ntuple): use WaveformCableMappingTool channels and configurable threshold for real-data blinding`

---

## Metadata

- **MR ID**: `MR4c` (Standalone 1-commit real-data blinding bugfix MR — **0 dependencies**)
- **Source branch**: `xcheng/calypso:mr/fix-cable-mapped-blinding` (`317df2f6a2872758c0cfc81c6770b2fcba6831a5`)
- **Target branch**: `faser/calypso:master` (rebased onto `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`)
- **Dependencies**: None (`0` external dependencies; completely decoupled from `MR3` reduced VetoNu charge and `MR1` geometry rotation so blinding sign-off can proceed independently)
- **Diffstat**: `1` atomic commit, `2` files changed, `+35 / -4` lines in `PhysicsAnalysis/NtupleDumper`
- **Backward compatibility**: On non-blinded / default-kept events, **`0-ULP` bitwise identical** across `591/591` branches (`015849`) and `530/530` branches (`015387`) vs `faser/calypso:master` (`9efc808c`)

---

## 1. Why This Change Is Needed

On `faser/calypso:master`, `NtupleDumperAlg`'s real-data blinding cut hardcoded legacy Veto channel indices (`{4, 5, 6, 7, 14}`) and a hardcoded `40.0 pC` threshold:

1. **Broken blinding during the 2024 CaloNu period (`runs 15845–16927`)**: During CaloNu running, Veto Station 1 and Station 2 were remapped to Digitizer 2 channels (`veto1 = {20, 21}`, `veto2 = {22, 23}`), while `vetonu` remained `{4, 5}`. The hardcoded legacy indices read non-veto channels, falsely blinding **+85 events per 1,000** when blinding was active.
2. **Missed channel on pre-CaloNu 2024 data**: Even on 2024 pre-CaloNu data (`015387`), Veto Station 1 occupies `{14, 15}`, so the hardcoded list omitted channel `15`. Because blinding triggers when *no* checked veto channel exceeds the `40.0 pC` threshold, events firing only channel `15` were falsely blinded (**+4 false blinds per 1,000 events**: `397` vs `393` true blinded events).
3. **Hardcoded charge threshold**: Hardcoding `40.0 pC` prevented adjusting the blinding veto threshold cleanly via Gaudi job options for systematics or period updates.

By querying `WaveformCableMappingTool` (`m_wave_map`) directly for the active `vetonu`, `veto1`, and `veto2` channels, blinding works identically and accurately across 2022, 2023, 2024 pre-CaloNu, 2024 CaloNu, 2024 post-CaloNu, 2025, and 2026 geometries without per-period hardcoding.

---

## 2. What Was Changed

### 2.1 Atomic Commit Breakdown (`9efc808c..317df2f6`)

| # | Commit SHA | Subject | Files Modified |
| :-: | --- | --- | --- |
| 1 | `317df2f6` | `fix(ntuple): use WaveformCableMappingTool channels and configurable threshold for real-data blinding` | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.{h,cxx}` (`+35 / -4`) |

### 2.2 Gaudi Property & Defaults

| Component.Property | Type | Default | Description |
| --- | --- | --- | --- |
| `NtupleDumperAlg.BlindingVetoChargeThreshold` | `double` | `40.0` [pC] | Veto scintillator raw-charge threshold used for real-data blinding (matches legacy `40.0 pC` default) |

### 2.3 Explicitly Out of Scope

- **No reduced VetoNu charge algorithm or timing preset changes** (isolated in `MR3`: `mr/vetonu-reduced-charge`).
- **No ACTS geometry rotation or `OutputFaserFrame` changes** (isolated in `MR1`: `mr/geo-rotation`).
- **No CLI script edits** (`faser_ntuple_maker.py` blinding CLI `--unblind` / `--onlyblind` works unchanged).

---

## 3. Samples & Tests Executed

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

## 4. Quantitative Test Results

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
