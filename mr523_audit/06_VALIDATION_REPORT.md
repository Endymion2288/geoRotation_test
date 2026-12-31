# Phase F-v4 全量物理、Round 3（`P1-1`–`P1-4` / `§2` / `P2` / `P3`）与回归门禁报告

- **文档编号**：`06_VALIDATION_REPORT.md`
- **日期**：2026-12-31（Remediation v3 / Round 3 终版）
- **权威冻结数据源**：
  - 跨套件权威摘要：[phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)（**`310/310` 分片**，14 个验证臂，100% 40 位 SHA 校验，`cross_suite_strict_gates.passed = True`）
  - 核心 8 臂摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/phase_f_summary.json)（`248/248` 分片，`strict_gates.passed = True`, `0` 违规）
  - `MR D` 4 臂单因素拆解摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_mrd/report/phase_f_summary.json)（`48/48` 分片，`strict_gates.passed = True`, `0` 违规）
  - `B1_ift` 修复旋转读出控制臂摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_b1ift/report/phase_f_summary.json)（`7/7` 分片，`all_frame_sanity_pass = True`, `0` 违规）
  - 对齐材料图控制臂摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_aligned_mat/report/phase_f_summary.json)（`7/7` 分片，`B4 vs B0_prereq_aligned_mat` 全量严格 `0.0` 闭合）
  - Round 3 独立 `MR A` `P1-1`/`P1-2` 实测证明：[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)
  - 原生 ACTS 材料查表与负例探针：[validation/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)（`18` 组几何运行 / `204` 审计硅面汇总）、[reviews/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v3.csv)（`16` 组合 / `180` 行逐面查表）、[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)（含 `P1-2` `+250 mm` 平移负例）
  - 定向单事例回放：[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)；4-st 归因取证：[stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)
  - 零冲突合并矩阵：[merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)（`12/12` 两两 + `1/1` 全栈，`0` 冲突）
  - 历史 Part 1 单因素消融对照：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/phase_f_summary.json)（`192/192` 分片）

> **核心验收结论速览**
> 1. **13/13 构建与逐构建 CTest 100% PASS（`289/289`）**：全部 13 套构建（含独立 `MR A` `3407af97` **`16/16 PASS`** 与 `validation/fullstack-v3` `e92eed79` **`27/27 PASS`** 覆盖全部 7 个改动包）通过纯净 `env -i` 校验与逐构建 CTest；仓库 fail-closed 验证单测 **`34/34 PASS`**（覆盖全部 7 项 `P1-4` 故障注入），`summarize_phase_f_v3.py --strict` 已实现 fail-closed 非零退出。
> 2. **`P1-1`–`P1-4`、`§2`、`P2-1`、`P2-2`、`P3` 全部闭环**：
>    - `P1-1`：独立 `MR A`（`3407af97`）内嵌与 `MR B0` 逐字节一致的 `R1` `NtupleDumperAlg.cxx` 修复及 `LowHitPurityAndBranchSync_test`（零冲突守卫），live 独立回放 0 错位；12 个 R1 修复臂 `427,196` 条径迹 `0` 错位、`0` `nDoF<0`、`0` 非有限 purity。
>    - `P1-2`：`TransformingJsonMaterialDecorator.h` 统一精确 GID 与 fallback 至 `isValidCenteredSiliconMeta`（`|x|,|y|<=1 mm`, `|dz|<=5 mm`, `!hasPolarBinning`, `PlaneSurface`, 仅无分箱允许 `HomogeneousSurfaceMaterial`）；`R4 neg3` + `Case N1..N5` + live `mra_v2` `rc=1`（`11/12` `FATAL`）+ `mrc1_mapping` `rc=1` `INVALID` 全部 PASS。
>    - `P1-3`：`phase_f_v4_b1ift`（`7/7`）强制以 `run_upstream_ntuple_compat.py --inject-b1-rot` 生成分析 PHYS（`ntup_readout_mode="inject_b1_rot"`, `ntup_readout_acts_rotation=True`），`all_frame_sanity_pass=True`，`B1_ift vs B1` 在 `3,149` `fwd` + `3,040` `bwd` 径迹上严格 `0.0` 一致，`ERROR` 由 `48,118` 降至 `930`。
>    - `P1-4` & `§2`：`B4 vs B0_prereq_aligned_mat`（`7/7`, `material-maps-alma9-no4passive.json` SHA-256 `31342054...`）在全部 `3,108`/`3,219`/`3,309` MC 与 Run `015849` `69/69` `fwd` + `77/77` `merge` 上**严格 `0.0` 闭合**（`max|dExtrap| <= 1.14×10⁻¹³ mm`）；完整披露 `§2` 四站 `B4 vs B0_prereq` 方向尾部表与 `st0==0` 精确计数。
>    - `P2-1` / `P2-2` / `P3`：`B8_def vs B7` `0 / 3,250,073` 逐字节一致，`B8_smooth vs B8_def` 仅 `1 / 3,250,073`（`bwd_trk_rmax 0.01073 mm`），`B8 vs B8_tancov` 仅 `3 / 3,257,456`（`rmax <= 0.585 mm`）；精确限定 `TrkTrackCovarianceStoreGate_test` Part B 实测口径（`3` 条存活 POOL 径迹 5×5 & 2×2 协方差缩放差）；全部 40 位 SHA（含 `MR C2` `2984973136411211af630ec684d7501079f345b9`）精确校验。

---

## 1. 13/13 构建与逐构建 CTest（`289/289` PASS），以及 `P1-1`/`P1-2`/`R1`–`R8` 专项验证

### 1.1 全部 13 套构建与逐构建唯一 CTest 清单（`100% PASS`，按构建单列）

运行环境：`lxplus901.cern.ch`（AlmaLinux 9, Athena `24.0.41`, `x86_64-el9-gcc13-opt`, GCC `13.1.0`, ACTS `v32.0.2`）。下表按构建分别列出实测 CTest 通过数与 `ctest.log` 总耗时（13 套合计 `289/289 PASS`，不同构建间含共享回归测试，故单列各构建计数不混为去重用例数），另单列历史 Part 1 消融构建 `b1_ablation`（`R8`）：

| 构建名 | 分支 / 最终 SHA | 构建类型 | 校验状态 | CTest (real, `ctest.log`) | 新增/关键覆盖测试（真实 CTest 名） |
| --- | --- | --- | :-: | :-: | --- |
| `b0_master_43dc6000` | `official/master` `43dc6000` | Full Release | `ok`, `verify_rc=0` | **`41/41 PASS`** (`443.57s`) | 全量 GeoModel/G4/Digi/Reco + `FaserActsGeometryBoundary_test` |
| `b1_mr529_da076044` | `!529` `da076044` | Full Release | `ok`, `verify_rc=0` | **`42/42 PASS`** (`459.42s`) | 同上 + `FaserActsGeometryBoundaryRotated_test` |
| `mrb0_prereq` | `review/prereq-cli-safety` `432aae34` | Overlay | `ok`, `verify_rc=0` | **`9/9 PASS`** (`307.45s`) | `FaserNtupleMakerCLI_test`、`NtupleDumper_LowHitPurityAndBranchSync_test`（`R1`）、`WriterLayer1Safety_test`（`R3`） |
| `mra_v2` | `review/geometry-rotation-core` **`3407af97`** | Overlay | `ok`, `verify_rc=0` | **`16/16 PASS`** (`654.33s`) | `FaserActsFrameTransforms_test`（含 `P1-2` `Case N1..N5`）、`FaserActsGeometryBoundary_test`、`FaserActsGeometryMultiEpochMaterial_test`（含 `R4 neg3` `+250 mm`）、`NtupleDumper_LowHitPurityAndBranchSync_test`（`P1-1`）、`PocaAndCovarianceBasis_test`、`TrkTrackCovarianceStoreGate_test`、`WriterLayer1Safety_test`、无 `/eos` `NtupleFrameRoundtripPOCA_test` |
| `base_a` | `integration/base-a` **`739978fe`** | Overlay | `ok`, `verify_rc=0` | **`17/17 PASS`** (`682.09s`) | `mra_v2` 16 项 + `FaserNtupleMakerCLI_test`（tree `895e37f124c5`, `0` 冲突合并） |
| `b1_ift` | `validation/b1-ift-control` `5d9e2b4d` | Overlay | `ok`, `verify_rc=0` | **`10/10 PASS`** (`317.26s`) | 内部 `R9` 控制分支：纯合并父提交 `ef44023d`（`!529` + `MR B0`）+ 1 个验证守卫提交 `5d9e2b4d`（不改变 `da076044` 重建物理） |
| `mrb_writers_v2` | `review/tracking-bugfix-writers` **`77782ba2`** | Overlay | `ok`, `verify_rc=0` | **`21/21 PASS`** (`684.37s`) | `base_a` 17 项 + `RootSummaryAndSeedWriter_test`、`RootAlignmentDerivatives_test`、`RootTrajectoryStatesWriter_test`、`TruthPDGHelpers_test` |
| `mrb_seeding_v2` | `review/tracking-bugfix-seeding` **`d2f268ae`** | Overlay | `ok`, `verify_rc=0` | **`22/22 PASS`** (`687.27s`) | `mrb_writers_v2` 21 项 + `CircleFitTrackSeedFixes_test` |
| `mra_plus_mrb_v2` | `validation/mra-plus-mrb` **`9fdbf53c`** | Overlay | `ok`, `verify_rc=0` | **`23/23 PASS`** (`572.63s`) | `mrb_seeding_v2` 22 项 + `KalmanFitterCovarianceInflation_test`（含 `testDirectTrkRefitTiltedWaferSurfaceBasis`） |
| `mrd_v2` | `review/optional-features` **`172700e9`** | Overlay | `ok`, `verify_rc=0` | **`24/24 PASS`** (`568.31s`) | `mra_plus_mrb_v2` 23 项 + `CandidateIsolatedSmoothing_test` |
| `mrc1_mapping` | `review/material-map-mapping` **`8c44ff7f`** | Overlay | `ok`, `verify_rc=0` | **`20/20 PASS`** (`597.37s`) | `base_a` 17 项 + `MaterialMapMapping_test`、`MaterialMappingConfigs_test`、`MaterialMapValidator_test`（含 `R4`/`P1-2` 负例） |
| `mrc2_geometry` | `review/material-map-geometry` **`29849731`** | Overlay | `ok`, `verify_rc=0` | **`17/17 PASS`** (`578.23s`) | `base_a` 17 项（验证被动体去重叠并保持 Station 0 `approach == 1` 材料面） |
| **`fullstack_v3`** | **`validation/fullstack-v3` `e92eed79`** | **全栈 Overlay** | **`ok`, `verify_rc=0`** | **`27/27 PASS`** (`517.53s`) | **全 8-MR 合并树 `ea5eb3d30545` 覆盖全部 7 个改动包，全部 27 项 CTest 100% PASS** |
| *`b1_ablation`（历史 Part 1）* | *`validation/b1-ablation` `bd4ed9cd`* | *历史开关构建* | *`status=failed`, `verify_rc=0`, `ctest_rc=8`* | *`9/14` (`250.33s`, 5 项失败)* | *仅用于历史 Phase F-v2 Part 1 16 臂消融，与终版 `MR B1`（`9fdbf53c`, `23/23 PASS`）严格分离* |

- **仓库验证门禁回归单测（`R7` + `P1-4`）**：`python3 -B -m unittest discover -s tests -p "test_mr523_audit_validation.py" -v` **`34/34 PASS`**（在原 26 项基础上新增全部 **7 项 `P1-4` 故障注入** + 1 项跨套件 `--strict` fail-closed 退出回归，覆盖：全电荷翻转、起点 `x` 平移 `+250 mm`、外推掩码全清空、POCA 有效位全清空、20% 径迹 `p0×20`、汇总层删除 charge/POCA 字段、300/301 抵消性得失，全部被加固后的 `_evaluate_bounded_r4_gate` 与 `summarize_phase_f_v3.py --strict` 拒绝并返回非零退出码）。

### 1.2 `P1-1` 独立 `MR A` 实测回放、`R1` 全量 310 分片台账与 `R5` OFF 一致性

来源：[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)、[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json) 与 [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)：

- **独立 `MR A`（`mra_v2` `3407af97`，不合入 `MR B0`）live 回放证明（`P1-1`）**：
  - `MR A` 直接包含逐字节一致的 `NtupleDumperAlg.cxx` 低命中 purity/分支同步修复与 `NtupleDumper_LowHitPurityAndBranchSync_test`（`CMakeLists.txt` 以 `if(NOT TARGET NtupleDumperTestComponents)` 保证与 `MR B0` `432aae34` 合并 **`0` 冲突** → `BASE_A` 树 `895e37f124c5`）。
  - 使用独立 `mra_v2` 安装的原生 `faser_reco.py` + `faser_ntuple_maker.py`（`TI12MC04` / `OFLCOND-FASER-05`），对两例反例分别运行 OFF 与 ON：
    - **`110038_f00:780`（3-st `bwd` 候选 #2，`4` 次测量）**：`mra_v2` OFF 精确输出 `Track_nMeasurements = 4`、`Track_nDoF = 0.0`、`t_truthHitRatio = 3/4 = 0.75`，`59` 个 `Track_*` 与 `43` 个 `t_*` 向量分支 **`0` 错位**（ON 亦 `0` 错位、`min_Track_nDoF = 6.0`）。
    - **`100047:1712`（3-st `fwd` & `bwd` 候选 #0，`3` 次测量）**：`mra_v2` OFF 与 ON 均输出 `fwd` **`longTracks = 0`, `Track_nMeasurements = []`, `Track_hitSet = []`**（`0` 错位），`bwd` **`Track_nMeasurements = 3`, `Track_nDoF = 0.0`, `t_truthHitRatio = 1/3 = 0.333333`**（`0` 错位）。
- **Phase F-v4 全量 `R1` 分支对齐与低命中台账（`310/310` 分片）**：
  - 修复前基线：`B0`（`master`）存在 **`5,169`** 个错位事件（多余条目 `5,439`）与 **`7`** 条 `nDoF < 0`；`B1`（`!529`）存在 **`5,574`** 个错位事件（多余条目 `5,859`），合计 `10,743` 个错位事件。
  - 修复后全部 **12 个 R1 修复臂**（`B0_prereq`, `B1_ift`, `B4`, `B5`, `B6`, `B7`, `B8`, `B8_def`, `B8_tan`, `B8_tancov`, `B8_smooth`, `B0_prereq_aligned_mat`），累计 **`427,196` 条扫描径迹**（核心 6 臂 `358,965` + `B1_ift` `9,603` + `MR D` 4 臂 `48,794` + `B0_prereq_aligned_mat` `9,834`）：**`0` 个错位事件、`0` 条 `nDoF < 0`、`0` 条非有限 purity、`0` 条 `nmeas < 0` 哨兵值**。
- **`R5` OFF `loopProtection` 逐位一致**：OFF `!geometryRotation` 保留 `master` `Acts::VectorHelpers::perp(mom)`，ON 使用物理 `|p × bHat|`（在 `110038_f00:780`、`100047:1712` 与 Phase F-v4 对齐控制中均验证一致）。

### 1.3 `R2` / `P2-2` 协方差覆盖、`25/25` 往返分类与 `R6` 无 `/eos` POCA CTest

1. **Ntuple 协方差诚实标注（`R2`）**：全部 **310/310** Phase F-v4 分片均记录 **`cov_status = "not_in_ntuple"`**、**`n_real_cov_branches = 0`**，绝不宣称 ntuple 往返检验了真实协方差。
2. **真实 5×5 协方差由专用原生/StoreGate CTest 闭环（`R2` + `P2-2` 精确口径）**：
   - `FaserActsVertexing_TrkTrackCovarianceStoreGate_test`（`mra_v2`/`base_a`/`fullstack_v3` PASS）：
     - **Part A**：验证 StoreGate 读写前后完整 5×5 协方差矩阵、单位与同面投影闭合 **`≤ 1×10⁻¹² / 1×10⁻¹¹`**。
     - **Part B（`P2-2` 精确表述）**：在同一 xAOD 的两种读法之间，对通过 SPD 与外推至 GeoModel `z = -500 mm` 有效协方差检查并存活的 **`3` 条 POOL 径迹**（`reco_off` 与 `reco_on` 各 3 条），比较 5×5 起始协方差与 2×2 外推协方差的最大相对缩放差 `|a-b|/max(1,|a|,|b|)`，实测 **`reco_off = 9.021×10⁻¹⁶`**、**`reco_on = 1.776×10⁻¹⁵`**（不宣称位置/动量最大绝对差，也不对被跳过的轨迹宣称写前/写后逐状态保真）。
   - `FaserActsVertexing_PocaAndCovarianceBasis_test`（PASS）：验证不同参考面（wafer / target plane / Athena `CurvilinearUVT`）显式基底变换与 POCA 权重一致性。
   - `MR B1` `KalmanFitterCovarianceInflation_test` 内 `testDirectTrkRefitTiltedWaferSurfaceBasis`（PASS）：验证直接 `Trk::Track*` refit 路径在倾斜 `±20 mrad` silicon wafer 基底下的 5×5 协方差与参数传输。
3. **`R6` 无 `/eos` 必跑 POCA CTest**：`NtupleFrameRoundtripPOCA_test` 使用仓内 `100012-HITS.root` 经 `OverlayRDOAlg`（`--hits-pair 0,12`）无 `/eos` 运行，闭合 `reco_off = 5.457×10⁻¹²`、`reco_on = 7.617×10⁻¹²`；`/eos` `110038` 集成测试门控于 `-DFASER_ENABLE_EOS_TESTS=OFF`。
4. **Phase F-v4 `25/25` 往返检查显式分离（`10` MC POCA + `15` 实数据外推）**：

| 类别 | 检查数 | 对比总径迹 / 外推数 | 掩码错位 | `max\|ΔExtrap\|` [mm] | `max\|Δθ\|` [rad] | `max\|Δvtx_x\|` / `max\|Δvtx_y\|` / `max\|Δvtx_z\|` [mm] | `max\|Δvtx_chi2\|` | `cov_status` (`n_real_cov`) |
| --- | :-: | --: | :-: | --: | --: | --: | --: | :-: |
| **MC POCA 往返**（`B4`–`B8` × `110038_f00_s0/s1`） | **`10/10 PASS`** | `20,988` / `293,832` | `0` | **`1.39×10⁻¹²`** | `9.00×10⁻¹⁶` | `1.78×10⁻¹³` / `4.26×10⁻¹⁴` / `0.0` | **`9.09×10⁻¹²`** | `not_in_ntuple` (`0`) |
| **实数据外推往返**（`B4`–`B8` × `015849`/`020012`/`022404`） | **`15/15 PASS`** | `928` / `17,518` | `0` | **`4.55×10⁻¹³`** | `2.26×10⁻¹⁶` | *(无公共有效 POCA，仅测外推)* | — | `not_in_ntuple` (`0`) |

### 1.4 `R4` & `P1-2` 原生 ACTS 材料查表与双层负例拦截

来源：[validation/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)（`18` 组几何运行 / `204` 审计硅面汇总）、[reviews/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v3.csv)（`16` 组合 / `180` 行逐面原生查表）、[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt) 与 [r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)：

| 构建 | 几何标签 / 条件标签 | 旋转 | 审计硅面 | Wafer 挂载 / 拦截碰撞 | 被动错位拦截 | `max\|raw-lookup\|` | `OFF vs ON` | 状态 |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| `mra_v2` | `FASERNU-03` / `OFLCOND-FASER-04` | OFF & ON | **`12/12`** | **`0/192`** / `0` | `4` | `0.000e+00` | `0.000e+00` | **PASS** |
| `mra_v2` | `FASERNU-04` / `OFLCOND-FASER-04` | OFF & ON | **`12/12`** | **`0/192`** / `0` | `4` | `0.000e+00` | `0.000e+00` | **PASS** |
| `mra_v2` | `FASERNU-05` / `OFLCOND-FASER-04` | OFF & ON | **`12/12`** | **`0/192`** / **`2`** | `4` (`z_fb=9`) | `0.000e+00` | `0.000e+00` | **PASS** |
| `mra_v2` | `FASER-01` / `OFLCOND-FASER-01` | OFF & ON | **`9/9`** | **`0/144`** / `0` | `5` (`z_fb=9`) | `0.000e+00` | `0.000e+00` | **PASS** |
| `mra_v2` | `FASERNU-CALONU` / `OFLCOND-FASER-CALONU` | OFF & ON | **`12/12`** | **`0/192`** / `0` | `4` | `0.000e+00` | `0.000e+00` | **PASS** |
| `mrc2_geometry` | `FASERNU-04` (`04` & `06`) | OFF & ON | **`12/12`** | **`0/192`** / `0` | `3` | `0.000e+00` | `0.000e+00` | **PASS** |
| `mrc2_geometry` | `FASERNU-05` / `OFLCOND-FASER-04` | OFF & ON | **`12/12`** | **`0/192`** / **`2`** | `3` (`z_fb=9`) | `0.000e+00` | `0.000e+00` | **PASS** |
| `mrc2_geometry` | `FASER-01` / `OFLCOND-FASER-01` | OFF & ON | **`9/9`** | **`0/144`** / `0` | `4` (`z_fb=9`) | `0.000e+00` | `0.000e+00` | **PASS** |

- **`P1-2` 统一精确 GID 与 fallback 硅面横向中心/元数据硬校验**：
  - `TransformingJsonMaterialDecorator.h` 引入 `isValidCenteredSiliconMeta` 并统一用于精确 GID 与 fallback 路径：要求有限平面中心 `|x|, |y| <= 1 mm`、`|dz| <= 5 mm`、`!hasPolarBinning`、`PlaneSurface`，且仅无分箱时显式允许 `HomogeneousSurfaceMaterial`。
  - 原生 CTest 覆盖：`FaserActsGeometryBoundary_test.py` `R4 neg3`（`vol=25|lay=2|apr=1` `translation[0] += 250.0 mm`）+ `FaserActsFrameTransforms_test.cxx` `Case N1..N5` 全部 PASS。
  - **双层负例拦截总计**：
    - `MRC1` `validate_or_rotate_material_map.py`（`8c44ff7f`）：**`7/7` 负例全部 `rc=1` `INVALID`**（组合坏图、单清零 St1 `app=1`、缺失 St1 面 `--expected-surfaces`、重复 GID、非正 `Ar/Z`、非零 `sensitive!=0` `vol=26|lay=2|sen=1`，以及 `P1-2` **`+250.0 mm` x 平移硅面** `exceeds transverse centering tolerance (1.0 mm): GeoModel (x, y) = (250.000, 0.000) mm`），保留 `--allow-sensitive-material` 显式 opt-in（`rc=0`）与 CVMFS 原图正例（`86,024` 正厚度 bins, `rc=0`）。
    - Live `mra_v2` `FaserActsTrackingGeometrySvc`（`3407af97`）：**`5/5` fail-closed 拦截 `rc=1`**（组合坏图、清零 St1 `app=1`、缺失 St1 面、重复 GID，以及 `P1-2` **`+250.0 mm` x 平移硅面** `FASERNU-04 ON OFLCOND-FASER-06`：`vol=25|lay=2|apr=1 is undecorated` → `FATAL valid positive 11/12 approach==1 planes`）；纯 wafer 碰撞负例拦截 `rejected_wafer_collisions=2` 且 `wafer_attached_count=0`、`12/12` 审计通过。
    - **`FASER-TB01` 显式说明**：`FASER-TB01`（`SCT-TB01`）在 `faser_reco.py:154` 设 `useCKF=False` 且缺完整追踪站，不适用 CKF 材料加载。

---

## 2. Phase F-v4 全量验证（`310/310` 分片：4 套件）

### 2.1 四套验证套件调度、SHA 校验与日志/Refit 闭合总表

全部 310 个作业均经 `bigbird21.cern.ch` 分两波提交（详见 [phase_f_v4_schedd_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_schedd_manifest.json)，Clusters `2248311`–`2248318`），全部 **`310/310` `status='ok'`**、**`310/310` 40 位构建 SHA 精确匹配**、`0` 缺失日志、`0` 重复事件键、`0` refit closure 失败、`strict_gates.passed = True`、`cross_suite_strict_gates.passed = True`、`0` 违规。

| 验证臂 | 套件 | 构建 SHA | 旋转 | 分片 | `ERROR` / `WARN` / `FATAL` / `ovlp` | CLI 崩溃 (`reco`/`ntup`/`b1`) | `R1` 错位 | `CKF2` 互斥 Refit (`not_att/succ/fail/fb/no_out`) | 中位耗时 [s] / Max RSS [MB] |
| --- | :-: | :-: | :-: | :-: | --- | :-: | --: | --- | ---: |
| **`B0`** | `v4_core` | `43dc6000` | OFF | 31 | `6,530` / `86,383` / `0` / `155` | `27/3/0` | `5,169` | n/a *(master 无计数器)* | `126.5` / `1,766` |
| **`B0_prereq`** | `v4_core` | `432aae34` | OFF | 31 | `6,533` / `85,982` / `0` / `155` | **`0/0/0`** | **`0`** | `4,656 / 279,600 / 1 / 1 / 0` | `152.0` / `1,759` |
| **`B1`** | `v4_core` | `da076044` | ON | 31 | `308,221` / `88,269` / `0` / `155` | `27/3/27` | `5,574` | n/a *(!529 无计数器)* | `132.6` / `1,838` |
| **`B1_ift`** | `v4_b1ift` | `5d9e2b4d` | ON | 7 | **`930`** / `25,975` / `0` / `35` | **`0/0/0`** | **`0`** | `1,752 / 14,070 / 1 / 1 / 0` | `104.2` / `1,669` |
| **`B0_prereq_aligned_mat`** | `v4_aligned_mat` | `432aae34` | OFF | 7 | `270` / `25,819` / `0` / `35` | **`0/0/0`** | **`0`** | `1,682 / 14,156 / 0 / 0 / 0` | `90.3` / `1,647` |
| **`B4`** | `v4_core` | `739978fe` | OFF | 31 | `6,560` / `87,658` / `0` / `155` | **`0/0/0`** | **`0`** | `4,634 / 279,621 / 1 / 1 / 0` | `139.8` / `1,781` |
| **`B5`** | `v4_core` | `739978fe` | ON | 31 | `7,342` / `87,966` / `0` / `155` | **`0/0/0`** | **`0`** | `4,502 / 278,495 /` **`0/0/0`** | `153.5` / `1,782` |
| **`B6`** | `v4_core` | `9fdbf53c` | OFF | 31 | `6,564` / `79,269` / `0` / `155` | **`0/0/0`** | **`0`** | `4,533 / 279,745 / 1 / 1 / 0` | `137.9` / `1,777` |
| **`B7`** | `v4_core` | `9fdbf53c` | ON | 31 | `5,968` / `74,449` / `0` / `155` | **`0/0/0`** | **`0`** | `4,402 / 279,153 /` **`0/0/0`** | `144.8` / `1,782` |
| **`B8`** | `v4_core` | `172700e9` | ON+D | 31 | **`5,924` / `74,152`** / `0` / `155` | **`0/0/0`** | **`0`** | `4,156 / 279,693 /` **`0/0/0`** | `144.6` / `1,752` |
| **`B8_def`** | `v4_mrd` | `172700e9` | ON (全关) | 12 | `1,325` / `21,646` / `0` / `60` | **`0/0/0`** | **`0`** | `883 / 228,120 /` **`0/0/0`** | `395.8` / `1,628` |
| **`B8_tan`** | `v4_mrd` | `172700e9` | ON+tan | 12 | `1,292` / `21,590` / `0` / `60` | **`0/0/0`** | **`0`** | `851 / 228,235 /` **`0/0/0`** | `372.9` / `1,634` |
| **`B8_tancov`** | `v4_mrd` | `172700e9` | ON+tan+cov | 12 | `1,337` / `21,567` / `0` / `60` | **`0/0/0`** | **`0`** | `817 / 228,328 /` **`0/0/0`** | `368.3` / `1,621` |
| **`B8_smooth`** | `v4_mrd` | `172700e9` | ON+smooth | 12 | `1,325` / `21,646` / `0` / `60` | **`0/0/0`** | **`0`** | `883 / 228,120 /` **`0/0/0`** | `456.0` / `1,638` |

*(注：`B1_ift` 修正旋转系读出后，所有因未旋转读出导致的 10,000-step 外推失败被彻底消除，7 分片累计 `ERROR` 由 Phase F-v3 的 `48,118` 骤降至 **`930`**。)*

### 2.2 `P1-4` & `§2` 对齐材料对照（`B4 vs B0_prereq_aligned_mat`）与完整四站 OFF 尾部表

#### (A) 对齐材料图单因素控制 `B4 vs B0_prereq_aligned_mat`（`phase_f_v4_aligned_mat`, `7/7` 分片）

对照材料图：[material-maps-alma9-no4passive.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material-maps-alma9-no4passive.json)（`45,070,116 B`，SHA-256 `3134205433eaa415488b4e93d51c8ede317a7fe72b01df92288732a514967e92`），从标准 CVMFS `material-maps-alma9.json` 仅移除 4 个跨 z 错位且 42/42 bin `thickness == 0` 的被动面条目 `(vol,lay,sen) = (4,1,1), (7,1,1), (8,2,1), (10,2,1)`。在 `mrb0_prereq`（`432aae34`）上重跑全部 7 个 4-st 分片并与 `B4`（`BASE_A` `739978fe` OFF，默认 CVMFS 材料图）逐事例比对：

| 对照子组 | 共同匹配 / 径迹数 | 增删 (`+`/`-`) | 起始运动学 `max\|dx0\|,\|dy0\|,\|dz0\|,\|Δp/p\|` | 电荷翻转 | 外推对比数 / 掩码差 / `max\|dExtrap\|` [mm] | POCA 得失 / 漂移 | `zero_drift_pass` |
| --- | --: | :-: | :-: | :-: | --- | :-: | :-: |
| `mc_4st_muons` (`fwd`) | **`3,108`** | **`0 / 0`** | **`0.0` / `0.0` / `0.0` / `0.0`** | **`0`** | `43,512` / **`0`** / `3.20×10⁻¹⁴` | **`0 / 0 / 0`** | **PASS (`True`)** |
| `mc_4st_muons_bwd` (`bwd`) | **`3,219`** | **`0 / 0`** | **`0.0` / `0.0` / `0.0` / `0.0`** | **`0`** | `45,066` / **`0`** / `1.14×10⁻¹³` | **`0 / 0 / 0`** | **PASS (`True`)** |
| `mc_4st_muons_merge` (`merge`) | **`3,309`** | **`0 / 0`** | **`0.0` / `0.0` / `0.0` / `0.0`** | **`0`** | `46,326` / **`0`** / `4.26×10⁻¹⁴` | **`0 / 0 / 0`** | **PASS (`True`)** |
| `real_data_fasernu04` (`015849 fwd`) | **`69 / 69`** | **`0 / 0`** | **`0.0` / `0.0` / `0.0` / `0.0`** | **`0`** | `966` / **`0`** / — | `0 / 0 / 0` | **PASS (`True`)** |
| `real_data_fasernu04` (`015849 merge`) | **`77 / 77`** | **`0 / 0`** | **`0.0` / `0.0` / `0.0` / `0.0`** | **`0`** | `1,078` / **`0`** / — | `0 / 0 / 0` | **PASS (`True`)** |

**结论**：对齐该 4 个零厚度被动条目后，`B4` 与 `B0_prereq_aligned_mat` 在全部 4-st MC 与 Run `015849` 实数据上实现**100% 起始运动学严格 `0.0`、`0` 增删、`0` 变号、`0` 掩码差、`0` POCA 漂移**（`max|dExtrap| <= 1.14×10⁻¹³ mm`），单因素证实在标准 CVMFS 材料图下观测到的全部 4-st `B4 vs B0_prereq` 尾部变化完全由 `MR A C7` 拒绝这 4 个错位零厚度被动面所致。

#### (B) 标准 CVMFS 材料图下 `§2` 四站 `B4 vs B0_prereq` 完整方向尾部表与 `st0==0` 精确计数

样本为全部 6 个完整 4-st MC 分片（`100047`/`100048`/`100116`/`100117` 共 `4,000` 源事例；三方向共享输入不可相加），匹配按输入文件、source entry 与 truth barcode，purity $\ge 0.70$，相对差定义 `|p_B4 / p_B0prereq - 1|`：

| 方向 | 共同匹配 | 新增/丢失 | 中位 `\|Δp/p\|` | `p95 \|Δp/p\|` | 最大 `\|Δp/p\|` | `> 1%` / `> 10%` | 电荷翻转（改善/恶化） | 全 6 分片 `st0==0` 共同匹配 [fiducial] / `p0` 改变数 |
| :-: | --: | :-: | --: | --: | --: | :-: | :-: | --- |
| **`fwd`** | `3,108` | **`+0 / -1`** | `9.51×10⁻⁸` | `2.46×10⁻⁵` | **`65.59%`** | **`6 / 4`** | `0` (**`0 / 0`**) | **`259`** [`224` fiducial] / **`0` 改变**（`259/259` 严格相等） |
| **`bwd`** | `3,219` | **`0 / 0`** | `8.57×10⁻⁸` | `1.52×10⁻⁵` | **`86.97%`** | **`10 / 5`** | `2` (**`1 / 1`**) | **`160`** [`122` fiducial] / **`3` 改变**（`max\|Δp/p\| = 2.88×10⁻⁴`） |
| **`merge`** | `3,309` | **`0 / 0`** | `9.45×10⁻⁸` | `1.76×10⁻⁵` | **`86.97%`** | **`9 / 5`** | `1` (**`0 / 1`**) | **`66`** [`49` fiducial] / **`1` 改变**（`max\|Δp/p\| = 2.95×10⁻⁵`） |

- **重要物理边界说明**：
  1. 全部 25 条 `>1%` 方向记录归并为 16 个独立输入粒子键（代表事例：`100047:488` 非 fiducial `bwd`/`merge` `465.651 → 60.665 GeV` 且电荷 `-1 → +1`；`100047:144` `bwd` 反向改善；`100116:711` fiducial `fwd` `5,010.138 → 1,724.061 GeV` 更靠近 truth `382.182 GeV`；`100117:188` 丢失 1 条非 fiducial 前向匹配）；上述全部变化在对齐材料图对照 `B0_prereq_aligned_mat` 中归零。
  2. **`st0 == 0` 的精确语义**：`Track_InStation0 == 0` 仅表示该径迹在 Station 0 无选中命中，**并不排除**后向（`bwd`）或合并（`merge`）传播路径穿越 `z ∈ [-1800.4, -1630.9] mm` 区域（例如 `100117:690` `bwd` `16.69144 → 16.68663 GeV`），因此仅前向 `st0 == 0` 为 `259/259` 严格相等，后向为 `3/160` 改变、合并为 `1/66` 改变。
  3. **OFF 闭合门禁分级总结**：除上述 `B4 vs B0_prereq` 标准 CVMFS 材料图 4-st 差异与预期修复（`B0_prereq vs B0` 4-st `merge` CLI、`B4 vs B0_prereq` `FASERNU-05` `3/12→12/12`）外，`B0_prereq vs B0` 非 merge 组与 `B8_def vs B7` 均严格 `0.0`，`B4 vs B0_prereq` 全部 3-st MC、`P4` overlay（`110,875`）与 `P5` 强子起始运动学/匹配键/POCA 有效性严格 `0.0`、外推/POCA 达机器精度（`<= 9.95×10⁻¹⁴ mm` / `dchi2 <= 1.82×10⁻¹²`）。

### 2.3 Phase F-v4 核心 8 臂（+ `B1_ift`）完整物理指标总表

#### (A) 3-Station & 4-Station MC24 单 $\mu$（`fwd`、`bwd` 与 `4-st merge`）

| Arm | 3-st `fwd` (`10k`): fid / $\sigma$ / `IQR68` / `left<0.5` / `qmis(≥1T)` | 3-st `bwd` (`10k`): fid / $\sigma$ / `qmis(≥1T)` | 4-st `fwd` (`4k`): fid / $\sigma$ / `qmis(≥1T)` / IFT | 4-st `bwd` (`4k`): fid / $\sigma$ / `qmis(≥1T)` | 4-st `merge` (`4k`): fid / $\sigma$ / `qmis(≥1T)` / IFT |
| :-: | --- | --- | --- | --- | --- |
| **`B0`** | `93.29%` / `0.0932±0.0012` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `95.59%` / `0.0910` / `3.46%` (`8.08%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `94.48%` / `0.0687` / `1.86%` (`2.09%`) | `96.45%` / `0.0921` / `2.76%` (`6.42%`) / `0.00%` |
| **`B0_prereq`** | `93.29%` / `0.0932±0.0012` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `95.59%` / `0.0910` / `3.46%` (`8.08%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `94.48%` / `0.0687` / `1.86%` (`2.09%`) | `95.88%` / `0.0661` / `1.03%` (`1.15%`) / `98.01%` |
| **`B1`** | `93.73%` / `0.1908±0.0025` / `0.2677` / `10.07%` / `4.33%` (`13.02%`) | `95.24%` / `0.1983` / `3.99%` (`11.59%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `90.18%` / `0.0633` / `0.72%` (`1.05%`) | `96.31%` / `0.2032` / `4.96%` (`14.02%`) / `0.00%` |
| **`B1_ift`** *(旋转读出已修)* | *(未跑 3-st)* | *(未跑 3-st)* | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `90.18%` / `0.0633` / `0.72%` (`1.05%`) | `94.12%` / `0.0624` / `0.77%` (`1.15%`) / `98.15%` |
| **`B4`** | `93.29%` / `0.0932±0.0012` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `95.59%` / `0.0910` / `3.46%` (`8.08%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `94.48%` / `0.0687` / `1.86%` (`1.97%`) | `95.88%` / `0.0662` / `1.06%` (`1.15%`) / `98.01%` |
| **`B5`** | `94.15%` / `0.0674±0.0009` / `0.1109` / `1.94%` / `0.99%` (`1.99%`) | `95.96%` / `0.0665` / `1.12%` (`2.23%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) / `91.93%` | `94.65%` / `0.0422` / `0.50%` (`0.92%`) | `95.99%` / `0.0434` / `0.30%` (`0.46%`) / `98.30%` |
| **`B6`** | `93.36%` / `0.0934±0.0012` / `0.1757` / `5.21%` / `3.01%` (`7.49%`) | `95.67%` / `0.0914` / `3.47%` (`8.13%`) | `90.22%` / `0.0659` / `1.29%` (`2.20%`) / `91.64%` | `94.51%` / `0.0686` / `1.95%` (`2.08%`) | `95.92%` / `0.0660` / `1.12%` (`1.26%`) / `97.98%` |
| **`B7`** | `94.19%` / `0.0669±0.0008` / `0.1099` / `1.35%` / `0.92%` (`1.69%`) | `95.67%` / `0.0664` / `0.99%` (`1.89%`) | `95.39%` / `0.0438` / `0.31%` (`0.35%`) / `92.00%` | `95.32%` / `0.0435` / `0.34%` (`0.69%`) | `96.69%` / `0.0437` / `0.18%` (`0.34%`) / `98.53%` |
| **`B8`** | `94.32%` / `0.0674±0.0009` / `0.1105` / `1.30%` / `0.93%` (`1.60%`) | `96.10%` / `0.0664` / `0.88%` (`1.79%`) | `95.64%` / `0.0440` / `0.40%` (`0.58%`) / `92.00%` | `95.64%` / `0.0431` / `0.28%` (`0.46%`) | `96.80%` / `0.0436` / `0.21%` (`0.34%`) / `98.50%` |

#### (B) 分动量区间核心分辨率 $\sigma(\Delta p/p)$（3-st & 4-st `fwd`）

| Arm | 3-st `[10,50)` | 3-st `[50,100)` | 3-st `[100,300)` | 3-st `[300,1000)` | 3-st `≥1000` (`qmis`) | 4-st `[10,50)` | 4-st `[50,100)` | 4-st `[100,300)` | 4-st `[300,1000)` | 4-st `≥1000` (`qmis`) |
| :-: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`B0`/`B0_prereq`** | `0.0541` | `0.0288` | `0.0458` | `0.1281` | `0.3277` (`7.41%`) | `0.0587` | `0.0407` | `0.0414` | `0.0420` | `0.0821` (`2.33%`) |
| **`B1` / `B1_ift`** | `0.1059` | `0.1603` | `0.2128` | `0.2729` | `0.4443` (`13.02%`) | `0.0391` | `0.0380` | `0.0369` | `0.0586` | `0.1226` (`2.22%`) |
| **`B4`** | `0.0541` | `0.0288` | `0.0458` | `0.1281` | `0.3277` (`7.41%`) | `0.0587` | `0.0411` | `0.0417` | `0.0420` | `0.0821` (`2.33%`) |
| **`B5`** | `0.0539` | `0.0245` | `0.0312` | `0.0679` | `0.1823` (`1.99%`) | `0.0367` | `0.0229` | `0.0273` | `0.0340` | `0.0657` (`0.81%`) |
| **`B6`** | `0.0541` | `0.0288` | `0.0458` | `0.1281` | `0.3287` (`7.49%`) | `0.0587` | `0.0411` | `0.0414` | `0.0419` | `0.0817` (`2.20%`) |
| **`B7`** | `0.0505` | `0.0235` | `0.0305` | `0.0678` | `0.1858` (`1.69%`) | `0.0410` | `0.0233` | `0.0274` | `0.0335` | `0.0642` (`0.35%`) |
| **`B8`** | `0.0499` | `0.0233` | `0.0305` | `0.0682` | `0.1852` (`1.60%`) | `0.0412` | `0.0235` | `0.0276` | `0.0330` | `0.0644` (`0.58%`) |

#### (C) `P3` Dark Photons（`8,000` ev, `fwd`+`bwd`）与 `P4` 2-Track Overlay（`110,875` ev）

| Arm | `P3 fwd`: fid / $\sigma$ / `IQR68` / `left<0.5` / `qmis(≥1T)` / POCA | `P3 bwd`: fid / $\sigma$ / `left<0.5` / `qmis(≥1T)` / POCA | `P4` Global `c2R` | `P4` 16 mm Crater | `P4` `<2 mm` | `P4` `ΔR₁ < 5 mm` | `P4` Plateau |
| :-: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| **`B0`/`B0_prereq`/`B4`** | `75.96%` / `0.4188` / `0.4689` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `71.00%` / `0.4295` / `36.82%` / `13.32%` (`20.73%`) / `5,261` | `91.613%` (`101,576`) | `92.68%` | `85.67%` | `89.44%` | `90.80%` |
| **`B1`** | `75.86%` / `0.4426` / `0.4998` / `32.96%` / `13.19%` (`19.80%`) / **`100`** | `67.81%` / `0.4392` / `28.40%` / `12.25%` (`18.44%`) / **`162`** | **`0.000%`** (`0`) | **`0.00%`** | **`0.00%`** | **`0.00%`** | **`0.00%`** |
| **`B5`** | `77.64%` / `0.1762` / `0.3101` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `72.00%` / `0.1671` / `12.04%` / `2.95%` (`4.35%`) / `5,479` | `92.528%` (`102,590`) | `93.55%` | `86.92%` | `91.31%` | `91.62%` |
| **`B6`** | `75.85%` / `0.4183` / `0.4690` / `39.34%` / `10.58%` (`17.56%`) / `5,712` | `70.95%` / `0.4298` / `36.76%` / `13.33%` (`20.78%`) / `5,259` | `91.651%` (`101,618`) | `92.74%` | `85.68%` | `89.44%` | `90.86%` |
| **`B7`** | `77.63%` / **`0.1723`** / **`0.3023`** / **`11.29%`** / **`2.92%`** (`4.57%`) / `6,129` | `72.25%` / **`0.1641`** / **`11.21%`** / **`2.84%`** (`4.34%`) / `5,464` | `92.860%` (`102,958`) | **`93.75%`** | `88.87%` | `91.51%` | `92.13%` |
| **`B8`** | `77.67%` / `0.1739` / `0.3042` / `11.51%` / `3.00%` (`4.68%`) / **`6,137`** | `72.58%` / `0.1646` / `11.45%` / `2.88%` (`4.46%`) / **`5,531`** | **`92.979%`** (`103,091`) | `93.68%` | **`89.86%`** | **`91.58%`** | **`92.26%`** |

#### (D) `P5` 强子 MC（`400` ev）、实数据（`500/500/500` ev）、角分辨与径向 $r_{\max}$

| Arm | 3-st $\sigma(\Delta t_x)/\sigma(\Delta t_y)$ [mrad] | 4-st `fwd` $\sigma(\Delta t_x)/\sigma(\Delta t_y)$ [mrad] | 3-st $\sigma$ vs $r_{\max}$ `[0,40)/[40,70)/[70,95)/≥95` mm | `P5` 强子 `fwd` (`400` ev): trk / fid / fake / POCA | `P5` 强子 `bwd` (`400` ev): trk / fid / fake / POCA | `P5` 实数据 `015849` (`fwd`/`merge`) / `020012` / `022404` |
| :-: | --- | --- | --- | --- | --- | --- |
| **`B0`** | `0.739 / 0.986` | `0.570 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`82`) / `50` / `48` |
| **`B0_prereq`** | `0.739 / 0.986` | `0.570 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`77`) / `50` / `48` |
| **`B1`** | `0.714 / 0.923` | `0.539 / 0.559` | `0.1847 / 0.1649 / 0.1900 / 0.2241` | `27` / `1/8` / `29.63%` / `0` | `55` / `4/8` / `29.09%` / `0` | `71` (`81`) / `52` / `47` |
| **`B1_ift`** | *(未跑 3-st)* | `0.539 / 0.559` *(bwd `0.470/0.493`, merge `0.527/0.524`)* | *(未跑 3-st)* | *(未跑)* | *(未跑)* | `71` (`76`) / — / — |
| **`B4`** | `0.739 / 0.986` | `0.571 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`77`) / **`56` / `57`** |
| **`B5`** | `0.696 / 0.959` | `0.554 / 0.538` | `0.0459 / 0.0578 / 0.0579 / 0.1690` | `27` / `1/8` / `33.33%` / `4` | `55` / `4/8` / `29.09%` / `10` | `74` (`78`) / `57` / `56` |
| **`B6`** | `0.736 / 0.982` | `0.569 / 0.524` | `0.0624 / 0.0672 / 0.0812 / 0.2009` | `28` / `1/8` / `35.71%` / `5` | `65` / `4/8` / `33.85%` / `10` | `69` (`77`) / `56` / `57` |
| **`B7`** | `0.700 / 0.959` | `0.554 / 0.550` | `0.0453 / 0.0585 / 0.0572 / 0.1627` | `26` / `1/8` / `30.77%` / `5` | `53` / `3/8` / `32.08%` / `10` | `74` (`77`) / `58` / `56` |
| **`B8`** | `0.698 / 0.966` | `0.556 / 0.548` | `0.0456 / 0.0586 / 0.0573 / 0.1670` | `26` / `1/8` / `30.77%` / `5` | `56` / `3/8` / `32.14%` / `10` | `75` (`78`) / `58` / `56` |

---

## 3. `P1-3` / `R9` 修复旋转读出后的 `B1_ift` 与四站对照、`P2-1` / `R10` 核心对照与 `MR D` 单因素拆解

### 3.1 `P1-3` `B1_ift` 坐标系自检与 `R9` 4-Station 同规则对照（含 Extrap / POCA）

- **`P1-3` 修复机制与坐标系自检（`phase_f_v4_b1ift`, `7/7` 分片）**：
  - `worker_phase_f.sh` 对 `b1_compat_ntup = True` 先独立记录原生 CLI 探测状态，再无条件调用 `run_upstream_ntuple_compat.py --inject-b1-rot` 输出分析 PHYS，写入 `ntup_readout_mode = "inject_b1_rot"`、`ntup_readout_acts_rotation = True`。
  - 全部 `7/7` 分片通过坐标系自检（`all_frame_sanity_pass = True`, `frame_failures = []`）：MC 6 分片 `median|z0| = 1890.10–1894.08 mm`、`frac(rmax < 95 mm) = 0.7045–0.8224`、`frac_all_extrap_sentinel = 0.0`；Run `015849` `median|z0| = 1889.95 / 1890.56 mm`、`frac(rmax < 95 mm) = 0.5070 / 0.4737`、`frac_all_extrap_sentinel = 0.0`。
  - **`B1_ift vs B1` 共同方向严格闭合**：`fwd` `3,149` 条与 `bwd` `3,040` 条共同匹配径迹 **`+0/-0`**，**`max|dx0| = max|dy0| = max|dz0| = max|Δp/p| = 0.0`**（`all_b1_common_agree_1e12 = True`）。

| 配对对照 | 方向 | Fiducial `g/l` (`p`) | 共同键 / 电荷 `imp/deg` (`p`) | `≥1 TeV` 电荷 `imp/deg` (`p`) | 外推对比 / 掩码差 / `max\|dExtrap\|` [mm] | POCA 有效 (`test/ref/com`) / `g/l` |
| --- | :-: | --- | --- | --- | --- | --- |
| **`B5 vs B1_ift`** *(同 IFT)* | `fwd` | `77 / 12` (`9.04×10⁻¹³`) | `3,110` / `21 / 2` (`6.60×10⁻⁵`) | `14 / 2` (`4.18×10⁻³`) | `43,540` / **`0`** / `105.83` | `2 / 2 / 1` / `1/1` |
| **`B5 vs B1_ift`** *(同 IFT)* | `bwd` | `134 / 7` (`1.43×10⁻³¹`) | `3,020` / `14 / 3` (`1.27×10⁻²`) | `5 / 3` (`0.727`) | `42,280` / **`0`** / `39.28` | `2 / 0 / 0` / `2/0` |
| **`B5 vs B1_ift`** *(同 IFT)* | `merge` | **`62 / 9` (`7.34×10⁻¹¹`)** | `3,200` / **`19 / 2` (`2.21×10⁻⁴`)** | `8 / 2` (`0.109`) | `44,800` / **`0`** / `105.83` | `3 / 1 / 1` / `2/0` |
| **`B7 vs B1_ift`** *(同 IFT)* | `merge` | **`81 / 8` (`2.52×10⁻¹⁶`)** | `3,202` / **`21 / 2` (`6.60×10⁻⁵`)** | `9 / 2` (`0.0654`) | `44,828` / **`0`** / `105.88` | `2 / 1 / 0` / `2/1` |
| **`B5 vs B4`** *(ON vs OFF)* | `fwd` | `150 / 23` (`4.92×10⁻²⁴`) | `3,059` / `29 / 3` (`2.56×10⁻⁶`) | `12 / 1` (`3.42×10⁻³`) | 旋转 + 赤道先验对 `fwd` 全线极显著提升 | — |
| **`B5 vs B4`** *(ON vs OFF)* | `merge` | **`22 / 19` (`0.755`)** | `3,263` / **`24 / 3` (`4.92×10⁻⁵`)** | `6 / 0` (`3.13×10⁻²`) | **不宣称 `merge` 效率提升**；确立电荷改善 | — |
| **`B0_prereq vs B0`** *(IFT 切换)* | `merge` | **`19 / 35` (`4.02×10⁻²`, `-0.563 pp`)** | `3,257` / **`81 / 25` (`4.48×10⁻⁸`)** | **`54 / 7` (`4.32×10⁻¹⁰`)** | 35 丢失键 = `7` `MergeTracksAlg` 遮蔽 + `28` 1.9 m 间隙软 $\mu$（[stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)） | — |

![Phase F-v4 R9 4-Station & B5 Controls](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_r9_4st_and_b5_controls.png)

### 3.2 `R10` 核心对照精准显著性台账（严格分离 `B7 vs B5`、`B7 vs B6` 与 `B6 vs B0_prereq`）

| 配对对照 | 3-st `fwd` `qmis` (`imp/deg`, `p`) | 4-st `fwd` `qmis(≥1T)` (`imp/deg`, `p`) | `P3 fwd` fid / `qmis` / POCA (`p`) | `P4` Overlay (`imp/deg/net`, `p`) | 严谨统计表述 |
| --- | --- | --- | --- | --- | --- |
| **`B5 vs B1`** | `281 / 9` (`3.66×10⁻⁷¹`) | `14 / 2` (`4.18×10⁻³`) | `1,245/132` (`2.01×10⁻²²⁷`) | `+102,590` (`0.0`) | 全线极显著修复 `!529` 崩溃与退化 |
| **`B7 vs B6`** *(旋转+ON 先验/门控)* | `177 / 16` (`1.64×10⁻³⁵`) | **`14 / 0` (`1.22×10⁻⁴`)** | `940/166` (`1.22×10⁻¹³¹`), POCA `600/183` | `2,078 / 738 / +1,340` (`3.13×10⁻¹⁴⁶`) | 旋转 + ON 先验/门控联合效应全线极显著（**勿与 `B7 vs B5` 混用**） |
| **`B7 vs B5`** *(旋转态 `MR B` 净增)* | `21 / 12` (`0.163`) | **`4 / 0` (`0.125`, 非显著)** | fid `287/288` (`1.0`), `qmis 70/51` (`0.101`), POCA `157/95` (`1.13×10⁻⁴`) | **`1,129 / 761 / +368` (`2.49×10⁻¹⁷`)** | `P4`、4-st `fwd`/`merge` 效率与 `P3` POCA 显著；**4-st `≥1T` 电荷 `p=0.125` 仅属提示趋势** |
| **`B6 vs B0_prereq`** *(OFF 态 `MR A+B`)* | `0 / 1` (`1.0`), fid `5/0` (`0.0625`) | `1 / 0` (`1.0`) | fid `38/55` (`0.0966`), `qmis 32/23` (`0.281`), POCA `20/25` (`0.551`) | `51 / 9 / +42` (`3.09×10⁻⁸`) | 旧 `F2` 大退化已消除且 `P4` `+42`、`3-st bwd` fid `6/0` (`p=0.031`)，但未预设等效界，不宣称全面严格等价 |
| **`B8 vs B7`** *(真实 `MR D` 3 开关全开)* | `6 / 4` (`0.754`) | `0 / 1` (`1.0`) | fid `149/143` (`0.770`), `qmis 10/16` (`0.327`), POCA `59/51` (`0.505`) | **`327 / 194 / +133` (`6.11×10⁻⁹`)** | 见下方 `v4_mrd` 单因素拆解；支持暂缓默认启用 |

### 3.3 `P2-1` `v4_mrd` 真实单因素 `MR D` 拆解与全量 NPZ 逐元素核对（`48/48` 分片）

在相同 `mrd_v2`（`172700e9`）构建上，逐一开启 `MR D` 开关并与 `B7` / `B8` 对齐验证（覆盖 3-st 单 $\mu$ `1,000` ev、4-st 单 $\mu$ `1,000` ev、`P3` `2,000` ev 与全量 `P4` `110,875` ev），并对 12 个对齐分片的全部 `1,880` 个 NPZ 数组逐元素核对：

| 验证臂 / 对照 | 开启开关 | 3-st `fwd` fid / $\sigma$ | 4-st `merge` fid / $\sigma$ | `P3 fwd` fid / `qmis` / POCA | `P4` Global `c2R` / `<2 mm` | 全量 NPZ 逐元素对比 & 精确结论（`P2-1`） |
| --- | --- | --- | --- | --- | --- | --- |
| **`B8_def`** | 全部默认关闭 | `94.50%` / `0.0685` | `96.26%` / `0.0453` | `77.90%` / `3.52%` / `1,531` | `92.860%` (`102,958`) / `88.87%` | **vs `B7`：`0 / 3,250,073` 元素差异**（`1,880` 数组 **`100%` 逐字节一致**） |
| **`B8_smooth`** | 仅 `IsolateCandidateSmoothing` | `94.50%` / `0.0685` | `96.26%` / `0.0453` | `77.90%` / `3.52%` / `1,531` | `92.860%` (`102,958`) / `88.87%` | **vs `B8_def`：仅 `1 / 3,250,073` 元素差异**（`bwd_trk_rmax` `0.01073 mm`, `110051_f00`）；起始运动学/`p0`/电荷/外推/POCA/`P4` overlay 严格 `0.0` |
| **`B8_tan`** | 仅 `UseLocalTangent` | `94.77%` / `0.0687` | `96.55%` / `0.0460` | `77.88%` / `3.72%` / `1,538` | `92.943%` (`103,051`) / `89.98%` | `P4` **`+93`** (`242/149`, `p=2.96×10⁻⁶`); `P3` `qmis` `0/6` (`p=0.0312`) |
| **`B8_tancov`** | `UseLocalTangent` + 各向异性 `covPhi` | `94.77%` / `0.0685` | `96.69%` / `0.0461` | `77.70%` / `3.66%` / `1,542` | `92.979%` (`103,091`) / `89.86%` | vs `B8_tan` 再增 **`+40`** (`136/96`, `p=0.0103`)；vs `B8_def` **`+133`** (`p=6.11×10⁻⁹`)；**`B8 vs B8_tancov` 仅 `3 / 3,257,456` 元素差异**（`2 bwd` `max=0.585 mm` + `1 fwd` `max=0.563 mm` `rmax`，均未跨越 `95 mm`，起始运动学/`p0`/电荷/POCA/`P4` 严格 `0.0`） |

*(注：`IsolateCandidateSmoothing` 重算逐层 smoothed states 后仅引起极少量 `rmax` 元数据变化，与 `AGENTS.md` 记录的既有行为完全一致。)*

![Phase F-v4 MR D Single-Factor Decomposition](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_mrd_decomposition.png)

### 3.4 历史 Part 1 16 臂消融适用范围与 `MR C2` 几何近似说明（`R10`）

1. **Part 1（`192/192` 分片，构建 `bd4ed9cd`）范围界定**：Part 1 明确证实 `F2`（整矩阵膨胀）在 OFF 极点模式下导致 `P4` overlay 降 `-2.280 pp`（`101,576 → 99,048`, `p = 0.0`）与 `P3` POCA 降 `1,424 → 1,174`，而在 ON 模式下 `ON_FullB1`（`102,590 → 102,915`, `POCA 1,516 → 1,530`）零退化，支持 `MR B1` 按旋转状态门控 `F2`/`F3`/`F4b`。须注明全部 16 臂固定开启 `F5 = True`，且 ON 分支未逐一全因子切换 `F4`/`F6`。
2. **`MR C2` z-subdivision 物理前提**：`FaserActsLayerBuilder.cxx:59–104` 沿 `z` 均分子体以消除被动体几何重叠，属于几何近似；在发布新版原生旋转材料图前仍须执行真实路径材料积分或 Geantino 检验。

---

## 4. Phase F-v4 英文验证图集与完整冻结产物索引

### 4.1 Phase F-v4 核心 6 张英文对照图（`v4_core` `248/248` 分片）

![Phase F-v4 Fig 01: 3-Station MC24 Muons Momentum Resolution and Charge Mis-ID](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig01_muon_3st_momentum_and_qmis.png)

![Phase F-v4 Fig 02: 4-Station MC24 Muons Momentum Resolution and Charge Mis-ID](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig02_muon_4st_momentum_and_qmis.png)

![Phase F-v4 Fig 03: 3-Station Dark Photons Resolution, Left Tail, Charge Mis-ID and POCA](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

![Phase F-v4 Fig 04: 2-Track Diagonal Overlay Efficiency and 16 mm Crater](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig04_overlay_crater_comparison.png)

![Phase F-v4 Fig 05: Angular Resolution and Radial Performance](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig05_angular_and_radial_performance.png)

![Phase F-v4 Fig 06: Event-by-Event Deltas and Real-Data Validation](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig06_event_by_event_and_realdata.png)

### 4.2 Phase F-v4 全部冻结产物路径索引

- **跨套件权威摘要与多页汇总 PDF**：
  - [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)
  - [phase_f_v4_schedd_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_schedd_manifest.json)
  - [phase_f_v4_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/phase_f_v4_report.pdf)
  - 伴随专题图：[fig_v3_mrd_decomposition.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_mrd_decomposition.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_mrd_decomposition.pdf))、[fig_v3_r9_4st_and_b5_controls.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_r9_4st_and_b5_controls.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_r9_4st_and_b5_controls.pdf))
- **`phase_f_v4_core`（`248/248`）**：
  - [phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/phase_f_summary.json)、[artifact_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/artifact_index.json)
  - 单图 PNG / PDF：[fig01](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig01_muon_3st_momentum_and_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf))、[fig02](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig02_muon_4st_momentum_and_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf))、[fig03](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf))、[fig04](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig04_overlay_crater_comparison.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig04_overlay_crater_comparison.pdf))、[fig05](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig05_angular_and_radial_performance.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig05_angular_and_radial_performance.pdf))、[fig06](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig06_event_by_event_and_realdata.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig06_event_by_event_and_realdata.pdf))
  - CSV 分箱数据：[arm_headline_summary.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/bin_counts/arm_headline_summary.csv)、[muon_3st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/bin_counts/muon_3st_momentum_bins.csv)、[muon_4st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/bin_counts/muon_4st_momentum_bins.csv)、[pairwise_comparisons.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/bin_counts/pairwise_comparisons.csv)
- **`phase_f_v4_mrd`（`48/48`）、`phase_f_v4_b1ift`（`7/7`）& `phase_f_v4_aligned_mat`（`7/7`）**：
  - `v4_mrd`：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_mrd/report/phase_f_summary.json)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_mrd/report/bin_counts)、[figures/png/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_mrd/report/figures/png)
  - `v4_b1ift`：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_b1ift/report/phase_f_summary.json)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_b1ift/report/bin_counts)、[figures/png/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_b1ift/report/figures/png)
  - `v4_aligned_mat`：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_aligned_mat/report/phase_f_summary.json)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_aligned_mat/report/bin_counts)、[figures/png/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_aligned_mat/report/figures/png)

### 4.3 尚未测量项与范围边界

1. **CVMFS 原生旋转材料图重新生成与 `MR C2` Geantino 材料积分检验（未测量）**：留待 `MR A`/`MR C1+C2` 合并后协同 Pawan 执行大统计 Geantino 验证与 `DBRelease` 发布。
2. **高统计强子样本（未测量）**：`P5` 强子分片（`400` ev, `8` 个 fiducial 真值粒子）仅做端到端回归，不作强子动量分辨率精度声明。
3. **Overlay 源事例复用相关性**：`P4` 精确 McNemar `p` 值按行独立近似，底层单 $\mu$ 复用使有效独立样本数低于行数。
