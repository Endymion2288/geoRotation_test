# Phase F-v3 全量物理、R1–R10 专项验证与回归门禁报告

- **文档编号**：`06_VALIDATION_REPORT.md`
- **日期**：2026-12-30（Remediation v3 / Stage 21 终版）
- **权威冻结数据源**：
  - 跨套件权威摘要：[phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json)（`303/303` 分片，13 个验证臂，100% 40 位 SHA 校验）
  - 核心 8 臂摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/phase_f_summary.json)（`248/248` 分片，`strict_gates.passed = True`, `0` 违规）
  - `MR D` 4 臂单因素拆解摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/phase_f_summary.json)（`48/48` 分片，`strict_gates.passed = True`, `0` 违规）
  - `B1_ift` 同 IFT 规则控制臂摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/phase_f_summary.json)（`7/7` 分片，`strict_gates.passed = True`, `0` 违规）
  - 原生 ACTS 材料查表：[validation/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)（`18` 组几何运行 / `204` 审计硅面汇总）& [reviews/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v3.csv)（`16` 组合 / `180` 行逐面查表）& [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)
  - 定向单事例回放：[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)；4-st 归因取证：[stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)
  - 零冲突合并矩阵：[merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)（`12/12` 两两 + `1/1` 全栈，`0` 冲突）
  - 历史 Part 1 单因素消融对照：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/phase_f_summary.json)（`192/192` 分片）

> **核心验收结论速览**
> 1. **13/13 构建与全栈 CTest 100% PASS**：全部 13 套构建（含 `validation/fullstack-v3` `c1dbcfc9` `27/27 PASS` 覆盖全部 7 个改动包、`b0`/`b1` 追溯验证 manifest）通过纯净 `env -i` 校验与逐构建 CTest；仓库 fail-closed 验证单测 **`26/26 PASS`**。
> 2. **`R1`–`R6` 专项源码与原生测试全部闭环**：`R1` 消除全部 `10,743` 例历史分支错位（`B0` `5,169` + `B1` `5,574` → 11 个修复臂 `417,362` 条径迹 `0` 错位、`0` `nDoF<0`、`0` 非有限 purity）；`R2` 诚实标注 ntuple `cov_status="not_in_ntuple"`（`n_real_cov_branches=0`），拆分 `10` MC POCA + `15` 实数据往返，并由 `TrkTrackCovarianceStoreGate_test` / `PocaAndCovarianceBasis_test` / `testDirectTrkRefitTiltedWaferSurfaceBasis` 闭环真实 5×5 协方差；`R3` `WriterLayer1Safety_test PASS`；`R4` `180` 行原生查表 `0.000e+00` 偏差、`0/192` wafer 挂载与 `6/6` + `4/4` 负例拦截；`R5` OFF 逐位保留 `master` `perp(mom)`；`R6` 无 `/eos` POCA CTest PASS。
> 3. **Phase F-v3 `303/303` 分片（`100%` 40 位 SHA 校验）全部通过 strict gates**：`B4 vs B0_prereq` 在全部 3-st MC/overlay 与 4-st `st0==0` 上起始运动学（`x0/y0/z0/p0/charge`）、匹配键、POCA 有效性与 2-track overlay（`110,875`）严格 `0.0`（`+0/-0`, `max|Δp/p|=0.0`, `poca_drifted=0`），外推面位置（`<= 9.95×10⁻¹⁴ mm`）与 POCA `x/y/chi2`（`dx/dy <= 4.26×10⁻¹⁴ mm`, `dchi2 <= 1.82×10⁻¹²`）在机器精度浮点舍入内一致；在 `FASERNU-04` 4-st `st0>0` 明确界定 `R4` 被动面守卫的微小浮点步进差（`median |Δp/p| = 8.57×10⁻⁸–2.74×10⁻⁷`）；`R9` 同 IFT 规则对照 `B5 vs B1_ift` 与 `B5 vs B4` 完整拆解；`v3_mrd` 实测完成 `MR D` 4 臂单因素拆解（`B8_def == B7` `0.0`, `B8_smooth == B8_def` `0.0`, `B8_tancov == B8` `0.0`，含 `extrap=0.0` 与 `poca_dchi2=0.0`）。

---

## 1. 13/13 构建与逐构建 CTest、以及 `R1`–`R8` 专项验证

### 1.1 全部 13 套构建与逐构建唯一 CTest 清单（`100% PASS`，不跨构建重复累加）

运行环境：`lxplus901.cern.ch`（AlmaLinux 9, Athena `24.0.41`, `x86_64-el9-gcc13-opt`, GCC `13.1.0`, ACTS `v32.0.2`）。下表按构建分别列出各构建内实测 CTest 通过数与总耗时，另单独列出历史 Phase F-v2 Part 1 消融构建 `b1_ablation` 以严格区分证据级别（`R8`）：

| 构建名 | 分支 / 最终 SHA | 构建类型 | `build_manifest.json` 校验 | CTest (real, `ctest.log`) | 新增/关键覆盖测试（真实 CTest 名） |
| --- | --- | --- | :-: | :-: | --- |
| `b0_master_43dc6000` | `official/master` `43dc6000` | Full Release | `retroactive_verified` `ok`, `verify_rc=0` | **`41/41 PASS`** (`443.57s`) | 全量 GeoModel/G4/Digi/Reco + `FaserActsGeometryBoundary_test` |
| `b1_mr529_da076044` | `!529` `da076044` | Full Release | `retroactive_verified` `ok`, `verify_rc=0` | **`42/42 PASS`** (`459.42s`) | 同上 + `FaserActsGeometryBoundaryRotated_test` |
| `mrb0_prereq` | `review/prereq-cli-safety` `432aae34` | Overlay | `status=ok`, `verify_rc=0` | **`9/9 PASS`** (`307.45s`) | `FaserNtupleMakerCLI_test`、`NtupleDumper_LowHitPurityAndBranchSync_test`（`R1`）、`WriterLayer1Safety_test`（`R3`） |
| `mra_v2` | `review/geometry-rotation-core` `e6134c62` | Overlay | `status=ok`, `verify_rc=0` | **`15/15 PASS`** (`536.36s`) | `FaserActsFrameTransforms_test`、`FaserActsGeometryMultiEpochMaterial_test`（`R4`）、`PocaAndCovarianceBasis_test`（`R2`）、`TrkTrackCovarianceStoreGate_test`（`R2`）、`WriterLayer1Safety_test`（`R3`）、无 `/eos` `NtupleFrameRoundtripPOCA_test`（`R6`） |
| `base_a` | `integration/base-a` `3075acae` | Overlay | `status=ok`, `verify_rc=0` | **`17/17 PASS`** (`568.01s`) | `mra_v2` 15 项 + `FaserNtupleMakerCLI_test` + `LowHitPurityAndBranchSync_test` |
| `b1_ift` | `validation/b1-ift-control` `5d9e2b4d` | Overlay | `status=ok`, `verify_rc=0` | **`10/10 PASS`** (`317.26s`) | 内部 `R9` 控制分支：`!529` + `MR B0` + 2 处防崩溃守卫（不改变 `da076044` 重建物理） |
| `mrb_writers_v2` | `review/tracking-bugfix-writers` `d38b6be4` | Overlay | `status=ok`, `verify_rc=0` | **`21/21 PASS`** (`521.43s`) | `base_a` 17 项 + `RootSummaryAndSeedWriter_test`、`RootAlignmentDerivatives_test`、`RootTrajectoryStatesWriter_test`、`TruthPDGHelpers_test` |
| `mrb_seeding_v2` | `review/tracking-bugfix-seeding` `9665b214` | Overlay | `status=ok`, `verify_rc=0` | **`22/22 PASS`** (`548.56s`) | `mrb_writers_v2` 21 项 + `CircleFitTrackSeedFixes_test` |
| `mra_plus_mrb_v2` | `validation/mra-plus-mrb` `1dfa6d01` | Overlay | `status=ok`, `verify_rc=0` | **`23/23 PASS`** (`578.51s`) | `mrb_seeding_v2` 22 项 + `KalmanFitterCovarianceInflation_test`（含 `testDirectTrkRefitTiltedWaferSurfaceBasis`） |
| `mrd_v2` | `review/optional-features` `5afc6279` | Overlay | `status=ok`, `verify_rc=0` | **`24/24 PASS`** (`544.71s`) | `mra_plus_mrb_v2` 23 项 + `CandidateIsolatedSmoothing_test` |
| `mrc1_mapping` | `review/material-map-mapping` `54bf3562` | Overlay | `status=ok`, `verify_rc=0` | **`20/20 PASS`** (`558.42s`) | `base_a` 17 项 + `MaterialMapMapping_test`、`MaterialMappingConfigs_test`、`MaterialMapValidator_test`（含 `R4` 负例） |
| `mrc2_geometry` | `review/material-map-geometry` `3d562309` | Overlay | `status=ok`, `verify_rc=0` | **`17/17 PASS`** (`514.20s`) | `base_a` 17 项（验证被动体去重叠并保持 Station 0 `approach == 1` 材料面） |
| **`fullstack_v3`** | **`validation/fullstack-v3` `c1dbcfc9`** | **全栈 Overlay** | **`status=ok`, `verify_rc=0`** | **`27/27 PASS`** (`530.66s`) | **全 8-MR 合并树 `8257c665bd11` 覆盖全部 7 个改动包，全部 27 项 CTest 100% PASS** |
| *`b1_ablation`（历史 Part 1）* | *`validation/b1-ablation` `bd4ed9cd`* | *历史开关构建* | *`status=failed`, `verify_rc=0`, `ctest_rc=8`* | *`9/14`（5 项失败）* | *仅用于历史 Phase F-v2 Part 1 16 臂消融；5 项失败源自旧测试基线（2 pilot reco + roundtrip + multi-epoch material + 旧 OFF B-field 传播测试），与终版 `MR B1`（`1dfa6d01`, `23/23 PASS`）严格分离* |

- **仓库验证门禁回归单测（`R7`）**：`python3 -B -m unittest discover -s tests -p "test_mr523_audit_validation.py" -v` **`26/26 PASS`**，显式覆盖空日志、删除往返项、删除 pairwise 表、重复计数的错误 refit 日志、缺失 `build_manifest.json` SHA、`PreshowerRear` 非协方差分支过滤与 5 元组实数据事件键。

### 1.2 `R1` & `R5` 定向单事例实测回放与全量 303 分片台账

来源：[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json) 与 [phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json)：

- **全量 `R1` 分支对齐与低命中台账（`303/303` 分片）**：
  - 修复前基线：`B0`（`master`）存在 **`5,169`** 个错位事件（`fwd 2,591` / `bwd 2,053` / `merge 525`；多余条目 `5,439`）与 **`7`** 条 `nDoF < 0`（无符号下溢 `-2147483648`）；`B1`（`!529`）存在 **`5,574`** 个错位事件（`fwd 2,564` / `bwd 2,432` / `merge 578`；多余条目 `5,859`）。
  - 修复后全部 **11 个 R1 修复臂**（`B0_prereq`, `B1_ift`, `B4`, `B5`, `B6`, `B7`, `B8`, `B8_def`, `B8_tan`, `B8_tancov`, `B8_smooth`），累计 **`417,362` 条扫描径迹**（其中核心 6 臂 `B0_prereq`/`B4`–`B8` 为 `358,965` 条、`B1_ift` `9,603` 条、`MR D` 4 臂 `48,794` 条）：**`0` 个错位事件、`0` 条 `nDoF < 0`、`0` 条非有限 purity、`0` 条 `nmeas < 0` 哨兵值**。
- **定向单事例回放（`R1` + `R5` 联合证明）**：
  - **`110038_f00:780`（3-st `bwd` 候选 #2，`4` 次测量）**：`B0` 复现下溢 `nDoF = -2147483648.0`、`t_truthHitRatio = -1.397×10⁻⁹`；`mrb0_prereq` 与 `base_a` OFF 均精确输出 `nDoF = 0.0`、`t_truthHitRatio = 3/4 = 0.75`，`Track_*`（59 个向量分支）与 `t_*`（43 个向量分支）`0` 错位。
  - **`100047:1712`（3-st `fwd` + `bwd` 候选 #0，`3` 次测量）**：`B0` 在 `fwd` 产生 `2` 个错位分支（`longTracks=0`, `nMeas=[8]`, `nDoF=[]`）并在 `bwd` 产生 `nDoF = -2147483648.0`、`t_truthHitRatio = -4.657×10⁻¹⁰`；`mrb0_prereq`、`base_a` OFF 与 `base_a` ON 均输出 `fwd` `0` 错位、`bwd` `nDoF = 0.0`、`t_truthHitRatio = 1/3 = 0.333333`。
  - **`R5` OFF `loopProtection` 逐位一致**：在 `110038_f00:780`（`fwd`/`bwd`）与 `100047:1712`（`fwd`/`bwd`）上，`base_a` OFF（`!geometryRotation` 保留 `master` `Acts::VectorHelpers::perp(mom)`）与 `b0_master`、`mrb0_prereq` 核心重建量逐位一致，最大外推浮点差 `< 10⁻¹³ mm`；ON 模式使用物理 `|p × bHat|`。

### 1.3 `R2` 协方差覆盖、`25/25` 往返分类与 `R6` 无 `/eos` POCA CTest

1. **Ntuple 协方差诚实标注（`R2`）**：在全部 **303/303** Phase F-v3 分片中，已移除按 `err` 子串误匹配 `PreshowerRear` 的漏洞，全部记录 **`cov_status = "not_in_ntuple"`**、**`n_real_cov_branches = 0`**，绝不声称 ntuple 往返检验了真实协方差。
2. **真实 5×5 协方差由专用原生/StoreGate CTest 闭环（`R2`）**：
   - `FaserActsVertexing_TrkTrackCovarianceStoreGate_test`（`mra_v2`/`base_a`/`fullstack_v3` PASS）：Part A 验证 StoreGate 读写前后完整 5×5 协方差矩阵、单位与同面投影闭合 **`≤ 1×10⁻¹² / 1×10⁻¹¹`**；Part B 验证真实重建 `Trk::Track` 往返闭合 **`reco_off = 9.021×10⁻¹⁶`**、**`reco_on = 1.776×10⁻¹⁵`**。
   - `FaserActsVertexing_PocaAndCovarianceBasis_test`（PASS）：验证不同参考面（wafer / target plane / Athena `CurvilinearUVT`）显式基底变换与 POCA 权重一致性。
   - `MR B1` `KalmanFitterCovarianceInflation_test` 内 `testDirectTrkRefitTiltedWaferSurfaceBasis`（`mra_plus_mrb_v2`/`mrd_v2`/`fullstack_v3` PASS）：验证直接 `Trk::Track*` refit 路径在倾斜 `±20 mrad` silicon wafer 基底下的 5×5 协方差与参数传输。
3. **`R6` 无 `/eos` 必跑 POCA CTest**：`NtupleFrameRoundtripPOCA_test` 改为使用仓内 `Control/CalypsoExample/rawdata/FaserMC-MC24_PG_muon_fasernu_100GeV-100012-00000-HITS.root` 经 `OverlayRDOAlg`（`--hits-pair 0,12`）合成双轨 RDO，实测闭合 **`reco_off = 5.457×10⁻¹²`**、**`reco_on = 7.617×10⁻¹²`**，在 `k8s-cvmfs` 无 EOS 环境下可直接运行；原 `/eos` `110038` 集成测试门控于 `-DFASER_ENABLE_EOS_TESTS=OFF`。
4. **Phase F-v3 `25/25` 往返检查显式分离（`10` MC POCA + `15` 实数据外推）**：

| 类别 | 检查数 | 对比总径迹 / 外推数 | 掩码错位 | `max\|ΔExtrap\|` [mm] | `max\|Δθ\|` [rad] | `max\|Δvtx_x\|` / `max\|Δvtx_y\|` / `max\|Δvtx_z\|` [mm] | `max\|Δvtx_chi2\|` | `cov_status` (`n_real_cov`) |
| --- | :-: | --: | :-: | --: | --: | --: | --: | :-: |
| **MC POCA 往返**（`B4`–`B8` × `110038_f00_s0/s1`） | **`10/10 PASS`** | `20,988` / `293,832` | `0` | **`1.39×10⁻¹²`** | `9.00×10⁻¹⁶` | `1.78×10⁻¹³` / `4.26×10⁻¹⁴` / `0.0` | **`9.09×10⁻¹²`** | `not_in_ntuple` (`0`) |
| **实数据外推往返**（`B4`–`B8` × `015849`/`020012`/`022404`） | **`15/15 PASS`** | 3 实数据分片 × 5 臂 | `0` | **`4.55×10⁻¹³`** | `2.26×10⁻¹⁶` | *(无公共有效 POCA，仅测外推)* | — | `not_in_ntuple` (`0`) |

### 1.4 `R4` 原生 ACTS 材料查表（`material_v3.csv`）与双层负例拦截（`r4_negative_probes.txt`）

来源：[validation/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)（`18` 组几何运行 / `204` 审计硅面汇总）、[reviews/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v3.csv)（`16` 组合 / `180` 行逐面原生查表）与 [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)：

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

- **负例拦截验证**：
  - `MRC1` `validate_or_rotate_material_map.py`：**`6/6` 负例全部 `rc=1` 拒绝**（组合坏图、单清零 St1 `app=1`、缺失 St1 面 `--expected-surfaces`、重复 GID、非正 `Ar/Z`、非零 `sensitive!=0` `vol=26|lay=2|sen=1`），并保留 `--allow-sensitive-material` 显式 opt-in（`rc=0`）与 CVMFS 原图正例（`86,024` 正厚度 bins, `rc=0`）。
  - Live `mra_v2` `FaserActsTrackingGeometrySvc`：**`4/4` fail-closed 拦截 `rc=1`**（组合坏图、清零 St1 `app=1`、缺失 St1 面、重复 GID），纯 wafer 碰撞负例拦截 `rejected_wafer_collisions=2` 且 `wafer_attached_count=0`、`12/12` 审计通过。
  - **`FASER-TB01` 显式说明**：TestBeam 几何 `FASER-TB01`（`SCT-TB01`）在 `faser_reco.py:154` 设 `useCKF=False` 且缺少完整追踪站（上游 `master` 构建 `TrackingGeometry` 时在进入材料审计前即出现已有空 `FaserActsDetectorElement` 崩溃），确认不适用 CKF 材料加载。

---

## 2. Phase F-v3 全量验证（`303/303` 分片：`v3_core` 248 + `v3_mrd` 48 + `v3_b1ift` 7）

### 2.1 三套验证套件调度、SHA 校验与日志/Refit 闭合总表

全部 303 个作业均经 `bigbird21.cern.ch` 提交（详见 [phase_f_v3_schedd_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_schedd_manifest.json)），全部 **`303/303` `status='ok'`**、**`303/303` 40 位构建 SHA 精确匹配**、`0` 缺失日志、`0` 重复事件键、`0` refit closure 失败、`strict_gates.passed = True`、`0` 违规。

| 验证臂 | 套件 | 构建 SHA | 旋转 | 分片 | `ERROR` / `WARN` / `FATAL` / `ovlp` | CLI 崩溃 (`reco`/`ntup`/`b1`) | `R1` 错位 | `CKF2` 互斥 Refit (`not_att/succ/fail/fb/no_out`) | 中位耗时 [s] / RSS [MB] |
| --- | :-: | :-: | :-: | :-: | --- | :-: | --: | --- | ---: |
| **`B0`** | `v3_core` | `43dc6000` | OFF | 31 | `6,530` / `86,384` / `0` / `155` | `27/3/0` | `5,169` | n/a *(master 无计数器)* | `143.7` / `1,758` |
| **`B0_prereq`** | `v3_core` | `432aae34` | OFF | 31 | `6,533` / `85,981` / `0` / `155` | **`0/0/0`** | **`0`** | `4,656 / 279,600 / 1 / 1 / 0` | `148.9` / `2,056` |
| **`B1`** | `v3_core` | `da076044` | ON | 31 | `308,100` / `88,269` / `0` / `155` | `27/3/27` | `5,574` | n/a *(!529 无计数器)* | `132.9` / `1,767` |
| **`B1_ift`** | `v3_b1ift` | `5d9e2b4d` | ON | 7 | `48,118` / `25,974` / `0` / `35` | **`0/0/0`** | **`0`** | `1,752 / 14,070 / 1 / 1 / 0` | `79.8` / `1,656` |
| **`B4`** | `v3_core` | `3075acae` | OFF | 31 | `6,560` / `87,659` / `0` / `155` | **`0/0/0`** | **`0`** | `4,634 / 279,621 / 1 / 1 / 0` | `142.8` / `1,919` |
| **`B5`** | `v3_core` | `3075acae` | ON | 31 | `7,342` / `87,967` / `0` / `155` | **`0/0/0`** | **`0`** | `4,502 / 278,495 /` **`0/0/0`** | `155.6` / `1,768` |
| **`B6`** | `v3_core` | `1dfa6d01` | OFF | 31 | `6,564` / `79,269` / `0` / `155` | **`0/0/0`** | **`0`** | `4,533 / 279,745 / 1 / 1 / 0` | `172.4` / `1,830` |
| **`B7`** | `v3_core` | `1dfa6d01` | ON | 31 | `5,968` / `74,449` / `0` / `155` | **`0/0/0`** | **`0`** | `4,402 / 279,153 /` **`0/0/0`** | `135.1` / `1,829` |
| **`B8`** | `v3_core` | `5afc6279` | ON+D | 31 | **`5,924` / `74,152`** / `0` / `155` | **`0/0/0`** | **`0`** | `4,156 / 279,693 /` **`0/0/0`** | `135.2` / `1,911` |
| **`B8_def`** | `v3_mrd` | `5afc6279` | ON (全关) | 12 | `1,325` / `21,646` / `0` / `60` | **`0/0/0`** | **`0`** | `883 / 228,120 /` **`0/0/0`** | `378.8` / `1,616` |
| **`B8_tan`** | `v3_mrd` | `5afc6279` | ON+tan | 12 | `1,292` / `21,590` / `0` / `60` | **`0/0/0`** | **`0`** | `851 / 228,235 /` **`0/0/0`** | `356.9` / `1,618` |
| **`B8_tancov`** | `v3_mrd` | `5afc6279` | ON+tan+cov | 12 | `1,337` / `21,567` / `0` / `60` | **`0/0/0`** | **`0`** | `817 / 228,328 /` **`0/0/0`** | `598.4` / `1,638` |
| **`B8_smooth`** | `v3_mrd` | `5afc6279` | ON+smooth | 12 | `1,325` / `21,646` / `0` / `60` | **`0/0/0`** | **`0`** | `883 / 228,120 /` **`0/0/0`** | `329.8` / `1,638` |

### 2.2 缩窄后的 OFF 闭合门禁精确分类（`R10`）

| 闭合类别 | 对照对与样本范围 | 实测结果 | 性质 |
| --- | --- | --- | --- |
| **严格 `0.0` 逐位一致** | `B0_prereq vs B0`（全部非 merge 非 R1 组：3-st `8,018`/`8,132`、4-st `fwd/bwd` `3,109`/`3,219`、`P3` `11,941`/`11,148`、`P4` `110,875`、`P5`、`015849 fwd` `69`、`FASERNU-05` `97`） | `max\|Δp/p\| = 0.0`, `max\|Δx\| = 0.0`, `extrap = 0.0`, `poca_dchi2 = 0.0`, `0/0` 增删, `p = 1.0` | **严格零漂移** |
| **起始运动学/overlay 严格 `0.0` + 外推/POCA 机器精度一致（`R10.1`）** | `B4 vs B0_prereq` 全部 3-st MC（`8,018`/`8,132`/`11,941`/`11,148`）、`P4` overlay（`110,875`）、`P5` 强子与 4-st `st0==0` 前向径迹（`161/161`） | 起始运动学（`x0/y0/z0/p0/charge`）、匹配键、POCA 有效性与 overlay 严格 `0.0`（`+0/-0`, `max\|Δp/p\| = 0.0`, `poca_drifted = 0`）；外推面位置 `<= 9.95×10⁻¹⁴ mm`、POCA `dx/dy <= 4.26×10⁻¹⁴ mm`, `dchi2 <= 1.82×10⁻¹²` | **严格零漂移（外推/POCA 机器精度）** |
| **严格 `0.0` 逐位一致** | `B8_def vs B7`（`12/12` 分片全组）& `B8_smooth vs B8_def`（`12/12` 分片全组）& `B8 vs B8_tancov`（`12/12` 分片全组） | `max\|Δp/p\| = 0.0`, `extrap = 0.0`, `poca_dchi2 = 0.0`, `0/0` 增删, `P4` `0/0/0`, `p = 1.0` | **严格零漂移** |
| **有界 `R4` 被动面守卫增量** | `B4 vs B0_prereq` `FASERNU-04` 4-st `st0>0` 轨迹（穿越 `z ∈ [-1800.4, -1630.9] mm`） | `MR A C7` 拒绝 `4` 个错位全零被动面（`vol=4 dz=-21`, `vol=7 dz=-169`, `vol=8 dz=-193`, `vol=10 dz=-1604 mm`），移除 4 次无效 Navigator 步停：`median \|Δp/p\|` = `9.51×10⁻⁸`（`fwd`）/ `8.57×10⁻⁸`（`bwd`）/ `9.45×10⁻⁸`（`merge`）/ `2.74×10⁻⁷`（`015849 fwd`）/ `1.17×10⁻⁷`（`015849 merge`）；`4-st merge` 效率 `95.88% → 95.88%`、`σ 0.0661 → 0.0662`；`bwd`/`merge`/`015849` **`0` 丢失**、`fwd` `1` 非 fiducial 丢失 | **有界预期增量（bounded gate PASS）** |
| **预期物理修复增量** | `B0_prereq vs B0`（`MR B0 C-1` 4-st `merge`）；`B4 vs B0_prereq`（`MR A` `FASERNU-05` `3/12 → 12/12`） | `4-st merge` IFT `0.00% → 98.01%`、电荷 `81/25`（`p = 4.48×10⁻⁸`）、效率 `-0.563 pp`（见 §3.1）；`FASERNU-05` 实数据事例 `97 → 113`（`+17/-1`, 径迹 `98 → 113`） | **已记录预期修复** |

### 2.3 Phase F-v3 核心 8 臂（+ `B1_ift`）完整物理指标总表

#### (A) 3-Station & 4-Station MC24 单 $\mu$（`fwd`、`bwd` 与 `4-st merge`）

| Arm | 3-st `fwd` (`10k`): fid / $\sigma$ / `IQR68` / `left<0.5` / `qmis(≥1T)` | 3-st `bwd` (`10k`): fid / $\sigma$ / `qmis(≥1T)` | 4-st `fwd` (`4k`): fid / $\sigma$ / `qmis(≥1T)` / IFT | 4-st `bwd` (`4k`): fid / $\sigma$ / `qmis(≥1T)` | 4-st `merge` (`4k`): fid / $\sigma$ / `qmis(≥1T)` / IFT |
| :-: | --- | --- | --- | --- | --- |
| **`B0`** | `93.29%` / `0.0932±0.0012` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `95.59%` / `0.0910` / `3.46%` (`8.08%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `94.48%` / `0.0687` / `1.86%` (`2.09%`) | `96.45%` / `0.0921` / `2.76%` (`6.42%`) / `0.00%` |
| **`B0_prereq`** | `93.29%` / `0.0932±0.0012` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `95.59%` / `0.0910` / `3.46%` (`8.08%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `94.48%` / `0.0687` / `1.86%` (`2.09%`) | `95.88%` / `0.0661` / `1.03%` (`1.15%`) / `98.01%` |
| **`B1`** | `93.73%` / `0.1908±0.0025` / `0.2677` / `10.07%` / `4.33%` (`13.02%`) | `95.24%` / `0.1983` / `3.99%` (`11.59%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `90.18%` / `0.0633` / `0.72%` (`1.05%`) | `96.31%` / `0.2032` / `4.96%` (`14.02%`) / `0.00%` |
| **`B1_ift`** | *(未跑 3-st)* | *(未跑 3-st)* | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `90.18%` / `0.0633` / `0.72%` (`1.05%`) | `94.12%` / `0.0624` / `0.77%` (`1.15%`) / `98.15%` |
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
| **`B1`** | `75.86%` / `0.4426` / `0.4998` / `32.96%` / `13.19%` (`19.80%`) / **`90`** | `67.81%` / `0.4392` / `28.40%` / `12.25%` (`18.44%`) / **`99`** | **`0.000%`** (`0`) | **`0.00%`** | **`0.00%`** | **`0.00%`** | **`0.00%`** |
| **`B5`** | `77.64%` / `0.1762` / `0.3101` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `72.00%` / `0.1671` / `12.04%` / `2.95%` (`4.35%`) / `5,479` | `92.528%` (`102,590`) | `93.55%` | `86.92%` | `91.31%` | `91.62%` |
| **`B6`** | `75.85%` / `0.4183` / `0.4690` / `39.34%` / `10.58%` (`17.56%`) / `5,712` | `70.95%` / `0.4298` / `36.76%` / `13.33%` (`20.78%`) / `5,259` | `91.651%` (`101,618`) | `92.74%` | `85.68%` | `89.44%` | `90.86%` |
| **`B7`** | `77.63%` / **`0.1723`** / **`0.3023`** / **`11.29%`** / **`2.92%`** (`4.57%`) / `6,129` | `72.25%` / **`0.1641`** / **`11.21%`** / **`2.84%`** (`4.34%`) / `5,464` | `92.860%` (`102,958`) | **`93.75%`** | `88.87%` | `91.51%` | `92.13%` |
| **`B8`** | `77.67%` / `0.1739` / `0.3042` / `11.51%` / `3.00%` (`4.68%`) / **`6,137`** | `72.58%` / `0.1646` / `11.45%` / `2.88%` (`4.46%`) / **`5,531`** | **`92.979%`** (`103,091`) | `93.68%` | **`89.86%`** | **`91.58%`** | **`92.26%`** |

#### (D) `P5` 强子 MC（`400` ev）、实数据（`500/500/500` ev）、角分辨与径向 $r_{\max}$

| Arm | 3-st $\sigma(\Delta t_x)/\sigma(\Delta t_y)$ [mrad] | 4-st $\sigma(\Delta t_x)/\sigma(\Delta t_y)$ [mrad] | 3-st $\sigma$ vs $r_{\max}$ `[0,40)/[40,70)/[70,95)/≥95` mm | `P5` 强子 `fwd` (`400` ev): trk / fid / fake / POCA | `P5` 强子 `bwd` (`400` ev): trk / fid / fake / POCA | `P5` 实数据 `015849` (`fwd`/`merge`) / `020012` / `022404` |
| :-: | --- | --- | --- | --- | --- | --- |
| **`B0`** | `0.739 / 0.986` | `0.570 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`82`) / `50` / `48` |
| **`B0_prereq`** | `0.739 / 0.986` | `0.570 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`77`) / `50` / `48` |
| **`B1`** | `0.714 / 0.923` | `0.539 / 0.559` | `0.1847 / 0.1649 / 0.1900 / 0.2241` | `27` / `1/8` / `29.63%` / `0` | `55` / `4/8` / `29.09%` / `0` | `71` (`81`) / `52` / `47` |
| **`B1_ift`** | *(未跑 3-st)* | `—` *(同 `B1` `!529` 重建)* | *(未跑 3-st)* | *(未跑)* | *(未跑)* | `71` (`76`) / — / — |
| **`B4`** | `0.739 / 0.986` | `0.571 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`77`) / **`56` / `57`** |
| **`B5`** | `0.696 / 0.959` | `0.554 / 0.538` | `0.0459 / 0.0578 / 0.0579 / 0.1690` | `27` / `1/8` / `33.33%` / `4` | `55` / `4/8` / `29.09%` / `10` | `74` (`78`) / `57` / `56` |
| **`B6`** | `0.736 / 0.982` | `0.569 / 0.524` | `0.0624 / 0.0672 / 0.0812 / 0.2009` | `28` / `1/8` / `35.71%` / `5` | `65` / `4/8` / `33.85%` / `10` | `69` (`77`) / `56` / `57` |
| **`B7`** | `0.700 / 0.959` | `0.554 / 0.550` | `0.0453 / 0.0585 / 0.0572 / 0.1627` | `26` / `1/8` / `30.77%` / `5` | `53` / `3/8` / `32.08%` / `10` | `74` (`77`) / `58` / `56` |
| **`B8`** | `0.698 / 0.966` | `0.556 / 0.548` | `0.0456 / 0.0586 / 0.0573 / 0.1670` | `26` / `1/8` / `30.77%` / `5` | `56` / `3/8` / `32.14%` / `10` | `75` (`78`) / `58` / `56` |

---

## 3. `R9` 4-Station 归因与同规则对照、以及 `R10` 核心对照与 `MR D` 单因素拆解

### 3.1 `R9` 4-Station（`fwd` / `bwd` / `merge`）同规则对照与效率代价归因

| 配对对照 | 方向 | Fiducial `g/l` (`p`) | 共同电荷键 | 电荷 `imp/deg` (`p`) | `≥1 TeV` 电荷 `imp/deg` (`p`) | 物理归因 |
| --- | :-: | --- | --: | --- | --- | --- |
| **`B5 vs B1_ift`** *(同 IFT 规则)* | `fwd` | `77 / 12` (`9.04×10⁻¹³`) | `3,110` | `21 / 2` (`6.60×10⁻⁵`) | `14 / 2` (`4.18×10⁻³`) | **同规则净增**：`MR A` 修复 `!529` 材料/磁场/先验后，3 个方向全线改善 |
| **`B5 vs B1_ift`** *(同 IFT 规则)* | `bwd` | `134 / 7` (`1.43×10⁻³¹`) | `3,020` | `14 / 3` (`1.27×10⁻²`) | `5 / 3` (`0.727`) | 彻底消除 `!529` 后向 4-st 掉效（`90.18% → 94.65%`） |
| **`B5 vs B1_ift`** *(同 IFT 规则)* | `merge` | **`62 / 9` (`7.34×10⁻¹¹`)** | `3,200` | **`19 / 2` (`2.21×10⁻⁴`)** | `8 / 2` (`0.109`) | 剥离集合切换后，`merge` 效率 `94.12% → 95.99%`、$\sigma$ `0.0624 → 0.0434`、`qmis` `0.77% → 0.30%` |
| **`B7 vs B1_ift`** *(同 IFT 规则)* | `merge` | **`81 / 8` (`2.52×10⁻¹⁶`)** | `3,202` | **`21 / 2` (`6.60×10⁻⁵`)** | `9 / 2` (`0.0654`) | `MR A+B` 进一步拉升 `merge` 至 `96.69%`、`qmis = 0.18%` |
| **`B5 vs B4`** *(同 IFT，ON vs OFF)* | `fwd` | `150 / 23` (`4.92×10⁻²⁴`) | `3,059` | `29 / 3` (`2.56×10⁻⁶`) | `12 / 1` (`3.42×10⁻³`) | 旋转 + 赤道先验对 `fwd` 效率与电荷均极显著提升 |
| **`B5 vs B4`** *(同 IFT，ON vs OFF)* | `merge` | **`22 / 19` (`0.755`)** | `3,263` | **`24 / 3` (`4.92×10⁻⁵`)** | `6 / 0` (`3.13×10⁻²`, 精确 `0.03125`) | **不宣称 `merge` 效率提升**（`95.88% → 95.99%`, `p=0.755`）；确立电荷显著改善（`1.06% → 0.30%`） |
| **`B0_prereq vs B0`** *(IFT 集合切换)* | `merge` | **`19 / 35` (`4.02×10⁻²`, `-0.563 pp`)** | `3,257` | **`81 / 25` (`4.48×10⁻⁸`)** | **`54 / 7` (`4.32×10⁻¹⁰`)** | 接入 1.9 m IFT 带来高能电荷大幅改善（`81` 键中位 `1.54 TeV`）；`35` 丢失键 = `7/35` `MergeTracksAlg` `{st0,st1,st2}` 排序遮蔽 + `28/35` 软 $\mu$（中位 `53.5 GeV`）1.9 m 间隙寻迹损失（[stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)） |
| **`B1_ift vs B1`** *(控制臂自身校验)* | `fwd`/`bwd` | `0 / 0` (`1.0`) | `3,149`/`3,040` | `0 / 0` (`1.0`) | `0 / 0` (`1.0`) | 证明 `5d9e2b4d` 2 处守卫与 `da076044` 重建物理逐位一致（`merge` IFT `0.00% → 98.15%`, `20/82`, `qmis 160/19`） |

![Phase F-v3 R9 4-Station & B5 Controls](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_r9_4st_and_b5_controls.png)

### 3.2 `R10` 核心对照精准显著性台账（严格分离 `B7 vs B5`、`B7 vs B6` 与 `B6 vs B0_prereq`）

| 配对对照 | 3-st `fwd` `qmis` (`imp/deg`, `p`) | 4-st `fwd` `qmis(≥1T)` (`imp/deg`, `p`) | `P3 fwd` fid / `qmis` / POCA (`p`) | `P4` Overlay (`imp/deg/net`, `p`) | 严谨统计表述 |
| --- | --- | --- | --- | --- | --- |
| **`B5 vs B1`** | `281 / 9` (`3.66×10⁻⁷¹`) | `14 / 2` (`4.18×10⁻³`) | `1,245/132` (`2.01×10⁻²²⁷`) | `+102,590` (`0.0`) | 全线极显著修复 `!529` 崩溃与退化 |
| **`B7 vs B6`** *(旋转+ON 先验/门控)* | `177 / 16` (`1.64×10⁻³⁵`) | **`14 / 0` (`1.22×10⁻⁴`)** | `940/166` (`1.22×10⁻¹³¹`), POCA `600/183` | `2,078 / 738 / +1,340` (`3.13×10⁻¹⁴⁶`) | 旋转 + ON 先验/门控联合效应全线极显著（**勿与 `B7 vs B5` 混用**） |
| **`B7 vs B5`** *(旋转态 `MR B` 净增)* | `21 / 12` (`0.163`) | **`4 / 0` (`0.125`, 非显著)** | fid `287/288` (`1.0`), `qmis 70/51` (`0.101`), POCA `157/95` (`1.13×10⁻⁴`) | **`1,129 / 761 / +368` (`2.49×10⁻¹⁷`)** | `P4`、4-st `fwd`/`merge` 效率与 `P3` POCA 显著；**4-st `≥1T` 电荷 `p=0.125` 仅属提示趋势** |
| **`B6 vs B0_prereq`** *(OFF 态 `MR A+B`)* | `0 / 1` (`1.0`), fid `5/0` (`0.0625`) | `1 / 0` (`1.0`) | fid `38/55` (`0.0966`), `qmis 32/23` (`0.281`), POCA `20/25` (`0.551`) | `51 / 9 / +42` (`3.09×10⁻⁸`) | 诚实报告：旧 `F2` 大退化已消除且 `P4` `+42`、`3-st bwd` fid `6/0` (`p=0.031`)，但未预设等效界，不宣称全面严格等价 |
| **`B8 vs B7`** *(真实 `MR D` 3 开关全开)* | `6 / 4` (`0.754`) | `0 / 1` (`1.0`) | fid `149/143` (`0.770`), `qmis 10/16` (`0.327`), POCA `59/51` (`0.505`) | **`327 / 194 / +133` (`6.11×10⁻⁹`)** | 见下方 `v3_mrd` 单因素拆解；支持暂缓默认启用 |

### 3.3 `v3_mrd` 真实单因素 `MR D` 拆解（`48/48` 分片，12 冻结分片/臂）

在相同 `mrd_v2`（`5afc6279`）构建上，逐一开启 `MR D` 开关并与 `B7` / `B8` 对齐验证（覆盖 3-st 单 $\mu$ `1,000` ev、4-st 单 $\mu$ `1,000` ev、`P3` `2,000` ev 与全量 `P4` `110,875` ev）：

| 验证臂 / 对照 | 开启开关 | 3-st `fwd` fid / $\sigma$ | 4-st `merge` fid / $\sigma$ | `P3 fwd` fid / `qmis` / POCA | `P4` Global `c2R` / `<2 mm` | 配对结果（vs `B8_def` 或基准） |
| --- | --- | --- | --- | --- | --- | --- |
| **`B8_def`** | 全部默认关闭 | `94.50%` / `0.0685` | `96.26%` / `0.0453` | `77.90%` / `3.52%` / `1,531` | `92.860%` (`102,958`) / `88.87%` | **vs `B7`：`12/12` 分片全组严格 `0.0` 零漂移** |
| **`B8_smooth`** | 仅 `IsolateCandidateSmoothing` | `94.50%` / `0.0685` | `96.26%` / `0.0453` | `77.90%` / `3.52%` / `1,531` | `92.860%` (`102,958`) / `88.87%` | **vs `B8_def`：`12/12` 分片全组严格 `0.0` 零漂移** |
| **`B8_tan`** | 仅 `UseLocalTangent` | `94.77%` / `0.0687` | `96.55%` / `0.0460` | `77.88%` / `3.72%` / `1,538` | `92.943%` (`103,051`) / `89.98%` | `P4` **`+93`** (`242/149`, `p=2.96×10⁻⁶`); `P3` `qmis` `0/6` (`p=0.0312`) |
| **`B8_tancov`** | `UseLocalTangent` + 各向异性 `covPhi` | `94.77%` / `0.0685` | `96.69%` / `0.0461` | `77.70%` / `3.66%` / `1,542` | `92.979%` (`103,091`) / `89.86%` | vs `B8_tan` 再增 **`+40`** (`136/96`, `p=0.0103`)；vs `B8_def` **`+133`** (`327/194`, `p=6.11×10⁻⁹`)；**与 `B8` 全 12 分片严格 `0.0` 一致** |

![Phase F-v3 MR D Single-Factor Decomposition](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_mrd_decomposition.png)

### 3.4 历史 Part 1 16 臂消融适用范围与 `MR C2` 几何近似说明（`R10`）

1. **Part 1（`192/192` 分片，构建 `bd4ed9cd`）范围界定**：Part 1 明确证实 `F2`（整矩阵膨胀）在 OFF 极点模式下导致 `P4` overlay 降 `-2.280 pp`（`101,576 → 99,048`, `p = 0.0`）与 `P3` POCA 降 `1,424 → 1,174`，而在 ON 模式下 `ON_FullB1`（`102,590 → 102,915`, `POCA 1,516 → 1,530`）零退化，为 `MR B1` 按旋转状态门控 `F2`/`F3`/`F4b` 提供了直接证据。需诚实注明：`phase_f_config.py` 在全部 16 臂中均固定开启 `F5 = True`，且 ON 分支未逐一独立切换 `F4` 和 `F6` 的所有单因素对照，因此 Part 1 不声称给出 `F4`/`F5`/`F6` 在 OFF/ON 双模式下的全因子独立效应。
2. **`MR C2` z-subdivision 物理前提**：`FaserActsLayerBuilder.cxx:59–104` 将相同 `z` 与半长的子体沿 `z` 均分以消除被动体几何重叠，属于几何近似；尽管 `material_v3.csv` 已验证 12/12（`04`/`05`）与 9/9（`01`）硅层 `approach == 1` 查表一致，但在发布新版原生旋转材料图前仍须执行真实路径材料积分或 Geantino 检验，不可仅凭 overlap 计数归零即断言全路径物理等价。

---

## 4. Phase F-v3 英文验证图集与完整冻结产物索引

### 4.1 Phase F-v3 核心 6 张英文对照图（`v3_core` `248/248` 分片）

![Phase F-v3 Fig 01: 3-Station MC24 Muons Momentum Resolution and Charge Mis-ID](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig01_muon_3st_momentum_and_qmis.png)

![Phase F-v3 Fig 02: 4-Station MC24 Muons Momentum Resolution and Charge Mis-ID](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig02_muon_4st_momentum_and_qmis.png)

![Phase F-v3 Fig 03: 3-Station Dark Photons Resolution, Left Tail, Charge Mis-ID and POCA](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

![Phase F-v3 Fig 04: 2-Track Diagonal Overlay Efficiency and 16 mm Crater](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig04_overlay_crater_comparison.png)

![Phase F-v3 Fig 05: Angular Resolution and Radial Performance](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig05_angular_and_radial_performance.png)

![Phase F-v3 Fig 06: Event-by-Event Deltas and Real-Data Validation](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig06_event_by_event_and_realdata.png)

### 4.2 Phase F-v3 全部冻结产物路径索引

- **跨套件权威摘要与多页汇总 PDF**：
  - [phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json)
  - [phase_f_v3_schedd_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_schedd_manifest.json)
  - [phase_f_v3_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/phase_f_v3_report.pdf)
  - 伴随专题图：[fig_v3_mrd_decomposition.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_mrd_decomposition.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_mrd_decomposition.pdf))、[fig_v3_r9_4st_and_b5_controls.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_r9_4st_and_b5_controls.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_r9_4st_and_b5_controls.pdf))
- **`phase_f_v3_core`（`248/248`）**：
  - [phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/phase_f_summary.json)、[artifact_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/artifact_index.json)
  - 单图 PNG / PDF：[fig01](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig01_muon_3st_momentum_and_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf))、[fig02](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig02_muon_4st_momentum_and_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf))、[fig03](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf))、[fig04](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig04_overlay_crater_comparison.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig04_overlay_crater_comparison.pdf))、[fig05](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig05_angular_and_radial_performance.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig05_angular_and_radial_performance.pdf))、[fig06](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig06_event_by_event_and_realdata.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig06_event_by_event_and_realdata.pdf))
  - CSV 分箱数据：[arm_headline_summary.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/bin_counts/arm_headline_summary.csv)、[muon_3st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/bin_counts/muon_3st_momentum_bins.csv)、[muon_4st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/bin_counts/muon_4st_momentum_bins.csv)、[pairwise_comparisons.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/bin_counts/pairwise_comparisons.csv)
- **`phase_f_v3_mrd`（`48/48`）& `phase_f_v3_b1ift`（`7/7`）**：
  - `v3_mrd`：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/phase_f_summary.json)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/bin_counts)、[figures/png/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/png)
  - `v3_b1ift`：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/phase_f_summary.json)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/bin_counts)、[figures/png/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/figures/png)

### 4.3 尚未测量项与范围边界

1. **CVMFS 原生旋转材料图重新生成与 `MR C2` Geantino 材料积分检验（未测量）**：留待 `MR A`/`MR C1+C2` 合并后协同 Pawan 执行大统计 Geantino 验证与 `DBRelease` 发布。
2. **高统计强子样本（未测量）**：`P5` 强子分片（`400` ev, `8` 个 fiducial 真值粒子）仅做端到端回归，不作强子动量分辨率精度声明。
3. **Overlay 源事例复用相关性**：`P4` 精确 McNemar `p` 值按行独立近似，底层单 $\mu$ 复用使有效独立样本数低于行数。
