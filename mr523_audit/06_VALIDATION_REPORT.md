# Phase F-v2 全量物理、单因素消融与回归门禁验证报告

- **文档编号**：`06_VALIDATION_REPORT.md`
- **日期**：2026-12-30（Remediation v2 终版）
- **权威数据源**：
  - [numbers_digest.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/numbers_digest.txt)
  - Part 1 冻结摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/phase_f_summary.json)（`192/192` 分片，`strict_gates.passed = True`）
  - Part 2 冻结摘要：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/phase_f_summary.json)（`248/248` 分片，`strict_gates.passed = True`, `0` 违规）
  - 逐面材料查表：[material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)（`132` 行真实 Calypso surface 查表记录）
  - 零冲突合并矩阵：[merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)（`11/11` 两两 + `1/1` 全栈，`0` 冲突）

> **核心结论速览**
> 1. **逐构建 CTest 与验证脚本回归 100% 通过**：全部 11 套生产/基线构建通过纯净 `env -i` 校验与逐构建 CTest（`b0` `41/41`、`b1` `42/42`、`mrb0_prereq` `7/7`、`mra_v2` `12/12`、`base_a` `13/13`、`mrb_writers_v2` `17/17`、`mrb_seeding_v2` `18/18`、`mra_plus_mrb_v2` `19/19`、`mrd_v2` `20/20`、`mrc1_mapping` `16/16`、`mrc2_geometry` `13/13`）；仓库验证单测 `tests/test_mr523_audit_validation.py` **`16/16 PASS`**。
> 2. **Option II 单事件重放与多纪元材料查表闭环**：`100047:e39` (bwd) 与 `110051_f02:e573` (fwd) OFF 重放误差 **`0.000e+00`**；`110038_f00:e1` 跨读 `B0 -> MRA(OFF)` / `MRA(OFF) -> B0` 误差 **`0.000e+00`**，`B0 -> MRA(ON)` `|dvx| = 1.78e-15 mm, |dchi2| = 7.11e-15`，`MRA(ON) -> OFF/ON` `|dvx| = 1.24e-14 mm`。`mra_v2` 与 `mrc2_geometry` 在 `FASERNU-04`（`12/12`）、`FASERNU-05`（`12/12`）、`FASER-01`（`9/9`）实现 `raw_X0 == lookup_X0`、`OFF == ON`，且 `FASER-TB01` 明确返回 `StatusCode::FAILURE`。
> 3. **Phase F-v2 Part 1（`192/192` 分片）确立 MR B1 ON-only 证据门控**：单因素消融证明 `F2`（整矩阵膨胀）在 OFF 极点奇异模式下使 `P4` overlay 降 `-2.280 pp`（`p = 0.0`）、`P3` POCA 降 `-12.50 pp`（`1,424 → 1,174`）、$\sigma(\Delta t_x)$ 从 `0.609` 恶化至 `0.761 mrad`，而在 ON 模式下 `ON_FullB1` 无任何退化且提升 4-st 效率、overlay（`+325`, `p = 5.26×10⁻¹⁴`）与 POCA。
> 4. **Phase F-v2 Part 2（`248/248` 分片）全量闭合 strict gates**：`B0_prereq_vs_B0` 与 `B4_vs_B0_prereq` 精确解耦两个预期改动（`MR B0 C-1` 4-st `merge` 修复与 `MR A` `FASERNU-05` 材料修复），其余全部 MC/overlay/实数据组严格 `0.0` 零漂移；`25/25` 跨坐标系往返全过（`max|ΔExtrap| = 1.39×10⁻¹² mm`）；`B5`/`B7`/`B8` 达成 `0` `CKF2` refit 失败、`0` refit 回退、`0` closure 失败与 `0/0/0` 原生 CLI 崩溃；在线捕获并修复了早期 `MR B2` 草案（`c8f75da8`）将 `master` `<= 12` 误改为 `< 12` 所致的 2-station `6+6=12` 嵌合鬼径迹回归（`6127061e` 恢复 `<= minSecondaryMeasurements`）。

---

## 1. 逐构建 CTest、单事件重放与多纪元材料查表验证

### 1.1 逐构建编译与唯一 CTest 清单（不跨构建重复累加）

全部构建运行于 `lxplus901.cern.ch`（AlmaLinux 9, Athena `24.0.41`, `x86_64-el9-gcc13-opt`, GCC `13.1.0`, ACTS `v32.0.2`）。下表按构建分别列出各构建内的 CTest 总数（注：各 overlay 构建包含公共基础测试与本分支新增单测，**不把重叠测试跨构建直接相加**）：

| 构建名 | 分支 / Commit SHA | 构建类型 | `env -i` 校验 | 逐构建 CTest 结果 | 本构建关键覆盖测试（真实 CTest 名） |
| --- | --- | --- | :-: | :-: | --- |
| `b0_master_43dc6000` | `official/master` `43dc6000` | Full Release | `PASS` | **`41/41 PASS`** (`443.57s`) | 全量 GeoModel/G4/Digi/Reco + `FaserActsGeometryBoundary_test` |
| `b1_mr529_da076044` | `!529` `da076044` | Full Release | `PASS` | **`42/42 PASS`** (`459.42s`) | 同上 + `FaserActsGeometryBoundaryRotated_test` |
| `mrb0_prereq` | `review/prereq-cli-safety` `5420395e` | 15-pkg Overlay | `verify_rc=0` | **`7/7 PASS`** (`147.46s`) | `NtupleDumper_FaserNtupleMakerCLI_test_ctest` + 5 项 `Reconstruction` + `Boundary` |
| `mra_v2` | `review/geometry-rotation-core` `a44e6faa` | 15-pkg Overlay | `verify_rc=0` | **`12/12 PASS`** (`328.67s`) | `FaserActsFrameTransforms_test`、`FaserActsGeometryMultiEpochMaterial_test`、`NtupleFrameRoundtrip_test`、`NtupleFrameRoundtripPOCA_test`、`ProdRecoPilotTracksRotated` |
| `base_a` | `integration/base-a` `0f6000ac` | 15-pkg Overlay | `verify_rc=0` | **`13/13 PASS`** (`331.80s`) | `mra_v2` 12 项 + `FaserNtupleMakerCLI_test` |
| `mrb_writers_v2` | `review/tracking-bugfix-writers` `5e9777c8` | 15-pkg Overlay | `verify_rc=0` | **`17/17 PASS`** (`367.88s`) | `base_a` 13 项 + `RootSummaryAndSeedWriter_test`、`RootAlignmentDerivatives_test`、`RootTrajectoryStatesWriter_test`、`TruthPDGHelpers_test` |
| `mrb_seeding_v2` | `review/tracking-bugfix-seeding` `6127061e` | 15-pkg Overlay | `verify_rc=0` | **`18/18 PASS`** (`395.78s`) | `mrb_writers_v2` 17 项 + `CircleFitTrackSeedFixes_test` |
| `mra_plus_mrb_v2` | `validation/mra-plus-mrb` `d7e13cca` | 15-pkg Overlay | `verify_rc=0` | **`19/19 PASS`** (`366.76s`) | `mrb_seeding_v2` 18 项 + `KalmanFitterCovarianceInflation_test` |
| `mrd_v2` | `review/optional-features` `74a3e030` | 15-pkg Overlay | `verify_rc=0` | **`20/20 PASS`** (`395.84s`) | `mra_plus_mrb_v2` 19 项 + `CandidateIsolatedSmoothing_test` |
| `mrc1_mapping` | `review/material-map-mapping` `cf4cf105` | 15-pkg Overlay | `verify_rc=0` | **`16/16 PASS`** (`333.11s`) | `base_a` 13 项 + `MaterialMapMapping_test`、`MaterialMappingConfigs_test`、`MaterialMapValidator_test` |
| `mrc2_geometry` | `review/material-map-geometry` `f7b2d67e` | 15-pkg Overlay | `verify_rc=0` | **`13/13 PASS`** (`327.33s`) | `base_a` 13 项（含 `FaserActsGeometryMultiEpochMaterial_test`） |

此外，本仓库分析/聚合/门禁脚本回归测试套件 `tests/test_mr523_audit_validation.py` 在仓库根目录执行 `python3 -m unittest discover -s tests -p "test_mr523_audit_validation.py" -v` 结果为 **`16/16 PASS`**（`62.4s`），显式使用独立审核反例（旧档案 `B4 vs B0` 漂移、零有效顶点往返、短分支移位、缺失日志、损坏 refit closure、非 fiducial 截断与 `qmis_hi` 变量遮蔽）验证所有门禁均能正确 fail-closed。

### 1.2 Live Option II 单事件重放与跨版本 xAOD 读取验证

针对 [independent_review.md §1.1 & §5](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md) 与自查发现的旧版 `master` xAOD 跨读 POCA 崩塌问题，在真实 `b0_master_43dc6000` 与 `mra_v2`（`a44e6faa`）构建上完成逐事件重放与交叉读取验证：

| 重放场景 | 输入样本与定位 | 对比路径 | 实测最大数值差 | 结论 |
| --- | --- | --- | --- | :-: |
| 3-st 后向单 $\mu$ 复现 | `100047`, `entry = 39` (`bwd`) | `B0` vs `MRA(OFF)` | **`0.000e+00`**（电荷、动量、位置逐位一致） | **PASS** |
| 3-st 前向暗光子复现 | `110051_f02`, `entry = 573` (`fwd`) | `B0` vs `MRA(OFF)` | **`0.000e+00`**（轨迹与顶点状态逐位一致） | **PASS** |
| 跨构建 OFF 互读 | `110038_f00`, `entry = 1`（双轨有效 POCA） | `B0 -> MRA(OFF)` & `MRA(OFF) -> B0` | **`0.000e+00`** | **PASS** |
| 旧 `master` xAOD 经旋转 Dumper 读取 | `110038_f00`, `entry = 1` | `B0 -> MRA(ON)` | `|dvx| = 1.78e-15 mm`, `|dchi2| = 7.11e-15` | **PASS** |
| 旋转 xAOD 双向读回 | `110038_f00`, `entry = 1` | `MRA(ON) -> OFF` vs `MRA(ON) -> ON` | `|dvx| = 1.24e-14 mm` | **PASS** |

### 1.3 Live 多纪元材料查表验证（`material_v2.csv`，原生 ACTS JSON Decoder）

在真实 Athena `24.0.41` 环境下直接加载 `mra_v2`（`a44e6faa`）与 `mrc2_geometry`（`f7b2d67e`）的 `libFaserActsGeometry.so`，遍历全部 active layer 上 `approach == 1` 的真实 ACTS surface 并调用原生 decoder 读取已解码 `3x4` 变换矩阵、局部坐标、bin 索引、raw slab 与 `materialSlab(global)`（完整 `132` 行原始记录见 [material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)）：

| 构建 | 几何标签 | 覆盖硅层（OFF / ON） | Station 0 `approach == 1` $z_F$ [mm] | 抽点局部坐标 `(l0, l1)` [mm] & `bin_01` | `raw_X0` == `lookup_X0` (St0_L2 / St0_L6 / St1_L2) | `OFF == ON` |
| --- | --- | :-: | --- | --- | --- | :-: |
| `mra_v2` (`a44e6faa`) | `FASERNU-04` | **`12/12` / `12/12`** | `-1883.11 / -1851.61 / -1820.11` | `(17.23, -12.34)` / `"34,54"` | `0.00608566` / `17.9823` / `0.0261599` | **精确相等** |
| `mra_v2` (`a44e6faa`) | `FASERNU-05` | **`12/12` / `12/12`** | `-1883.11 / -1851.61 / -1820.11` | `(17.23, -12.34)` / `"34,54"` | `0.00608566` / `17.9823` / `0.0261599` | **精确相等** |
| `mra_v2` (`a44e6faa`) | `FASER-01` | **`9/9` / `9/9`** | *(无 Station 0)* | `(17.23, -12.34)` / `"34,54"` | `— / — / 0.0261599`（St1–3 `vol=23/25/27`） | **精确相等** |
| `mrc2_geometry` (`f7b2d67e`) | `FASERNU-04` | **`12/12` / `12/12`** | **`-1883.11 / -1851.61 / -1820.11`** | `(17.23, -12.34)` / `"34,54"` | `0.00608566` / `17.9823` / `0.0261599` | **精确相等** |
| `mrc2_geometry` (`f7b2d67e`) | `FASERNU-05` | **`12/12` / `12/12`** | **`-1883.11 / -1851.61 / -1820.11`** | `(17.23, -12.34)` / `"34,54"` | `0.00608566` / `17.9823` / `0.0261599` | **精确相等** |
| `mrc2_geometry` (`f7b2d67e`) | `FASER-01` | **`9/9` / `9/9`** | *(无 Station 0)* | `(17.23, -12.34)` / `"34,54"` | `— / — / 0.0261599`（St1–3 `vol=23/25/27`） | **精确相等** |
| `mra_v2` / `mrc2_geometry` | `FASER-TB01` | 不支持几何 | — | — | 明确返回 **`StatusCode::FAILURE`**（无崩溃、无静默缺材料） | — |

- 在 `mrc2_geometry` 中，4-approach-surface `GenericApproachDescriptor` 精确保持了 Station 0 `approach == 1` 平面位于 `-1883.11 / -1851.61 / -1820.11 mm`，与 `mra_v2` 逐值一致。
- ON 模式实测解码矩阵均为 `[0 0 1 z_s] [0 1 0 0] [-1 0 0 0]`，与 OFF 模式 `[1 0 0 0] [0 1 0 0] [0 0 1 z_s]` 在任意物理点映射到完全相同的局部坐标 `(17.23, -12.34) mm` 与 bin `"34,54"`。

---

## 2. Phase F-v2 Part 1：16 臂单因素 MR B1 消融实验（`192/192` 分片）

为回应 [independent_review.md §1.3](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md) 对 MR B1 各项独立因子的因果归因要求，基于统一开关构建 `b1_ablation`（`bd4ed9cd`，叠加于 `BASE_A`）在 `bigbird15.cern.ch`（Cluster `17177198`）执行了 **16 臂 × 12 分片 = `192/192` 作业**（`strict_gates.passed = True`, `0` 违规），覆盖 3-st 单 $\mu$（`1,000` ev：`100047`+`100116`）、4-st 单 $\mu$（`1,000` ev：`100048`+`100117`）、`P3` 暗光子（`2,000` ev：`110038_f00/f01` + `110051_f00/f02`）与全量 `P4` 2-track overlay（`110,875` ev）。

单因素开关定义：`F2` = 整矩阵协方差膨胀（替代双倍对角膨胀）；`F3` = 修正 Python `covLoc0/1` 对调；`F4a/F4b` = refit 初始状态传输模式（`1`/`2`）；`F5` = 4-st `removeIFTClusters` 改为 `station == 0`；`F6` = 预更新创新 $\chi^2$ outlier 判定。

### 2.1 16 臂全量单因素消融指标表

| 消融臂 | `ERROR` / `WARN` | 3-st $\sigma$ / $\sigma(\Delta t_x)$ [mrad] / `qmis(≥1T)` | 4-st 忠实效率 / $\sigma$ | `P3` 忠实效率 / `left<0.5` / 有效 POCA | `P4` Global `c2R` / `<2 mm` |
| --- | --- | --- | --- | --- | --- |
| **`OFF_Base`** | `1,471` / `25,055` | `0.0959` / `0.609` / `6.38%` | `89.35%` / `0.0641` | `75.68%` / `40.0%` / `1,424` | `91.613%` / `85.67%` |
| **`OFF_onlyF2`** | `1,468` / `25,055` | `0.0722` / **`0.761`** / `2.66%` | `89.78%` / `0.0511` | `75.53%` / `29.9%` / **`1,174`** | **`89.333%` / `81.94%`** |
| **`OFF_onlyF3`** | `1,332` / `24,973` | `0.0938` / `0.638` / `8.99%` | `89.78%` / `0.0649` | `75.84%` / `43.2%` / `1,409` | `91.717%` / `86.76%` |
| **`OFF_onlyF4a`** | `1,474` / `25,056` | `0.0971` / `0.620` / `6.38%` | `89.35%` / `0.0644` | `75.71%` / `40.0%` / `1,426` | `91.603%` / `85.62%` |
| **`OFF_onlyF4b`** | `1,471` / `24,067` | `0.0971` / `0.620` / `6.38%` | `89.35%` / `0.0644` | `75.71%` / `40.0%` / `1,426` | `91.603%` / `85.62%` |
| **`OFF_onlyF6`** | `1,468` / `25,053` | `0.0959` / `0.609` / `6.38%` | `89.35%` / `0.0641` | `75.68%` / `40.0%` / `1,424` | `91.613%` / `85.67%` |
| **`OFF_noF2`** | `1,330` / `23,992` | `0.0933` / `0.643` / `9.52%` | `89.21%` / `0.0661` | `75.81%` / `43.2%` / `1,398` | `91.703%` / `86.74%` |
| **`OFF_noF3`** | `1,468` / `24,066` | `0.0739` / `0.758` / `2.66%` | `90.22%` / `0.0512` | `75.48%` / `30.6%` / `1,176` | `89.358%` / `81.98%` |
| **`OFF_noF4`** | `1,330` / `24,975` | `0.0760` / `0.774` / `3.17%` | `90.22%` / `0.0526` | `75.27%` / `31.4%` / `1,198` | `89.321%` / `82.31%` |
| **`OFF_noF6`** | `1,330` / `23,990` | `0.0768` / `0.790` / `3.17%` | `90.36%` / `0.0503` | `75.25%` / `31.3%` / `1,195` | `89.310%` / `82.17%` |
| **`OFF_FullB1`** | `1,330` / `23,991` | `0.0768` / `0.790` / `3.17%` | `90.36%` / `0.0503` | `75.22%` / `31.3%` / `1,195` | `89.321%` / `82.23%` |
| **`ON_Base`** | `1,642` / `25,148` | `0.0691` / `0.600` / `0.53%` | `93.53%` / `0.0482` | `77.83%` / `12.7%` / `1,516` | `92.528%` / `86.92%` |
| **`ON_onlyF2`** | `1,642` / `25,148` | `0.0698` / `0.617` / `0.53%` | **`94.82%`** / `0.0458` | `77.83%` / `12.6%` / `1,518` | `92.530%` / `86.91%` |
| **`ON_onlyF3`** | `1,326` / `24,965` | `0.0683` / `0.612` / `0.53%` | `93.38%` / `0.0478` | `77.83%` / `12.4%` / `1,529` | **`92.818%` / `88.83%`** |
| **`ON_noF3`** | `1,642` / `24,180` | `0.0690` / `0.615` / `0.53%` | `94.82%` / `0.0464` | `77.83%` / `12.6%` / `1,518` | `92.530%` / `86.91%` |
| **`ON_FullB1`** | **`1,326` / `24,010`** | **`0.0684`** / `0.618` / `0.53%` | **`94.68%` / `0.0457`** | **`77.85%` / `12.1%` / `1,530`** | **`92.821%` / `88.83%`** |

### 2.2 Part 1 精确 McNemar 检验与决策证据

| 配对对照 | `P4` Overlay (`imp / deg / net`) | `P4` 双侧 McNemar `p` | 4-st `g/l` | `P3` `g/l` | 因果结论 |
| --- | --- | ---: | :-: | :-: | --- |
| `OFF_onlyF2 vs OFF_Base` | `59 / 2,587 / -2,528` (`-2.280 pp`) | **`0.0`** | `7 / 5` | `11 / 17` | **事实**：单独 `F2` 即导致 OFF overlay `-2.280 pp`、OFF POCA `-12.50 pp`（`1,424 → 1,174`）与 $\sigma(\Delta t_x)$ `0.609 → 0.761 mrad` |
| `OFF_noF2 vs OFF_FullB1` | `2,803 / 162 / +2,641` | **`0.0`** | `1 / 14` | `31 / 8` | **事实**：在 `FullB1` 中仅移除 `F2` 即完全消除 OFF overlay 损失并反超基线 |
| `OFF_onlyF3 vs OFF_Base` | `1,593 / 1,478 / +115` | `3.97×10⁻²` | `16 / 13` | `262 / 255` | `F3` 略提 OFF overlay，但单独开启会推高 OFF `qmis(≥1T)` (`6.38% → 8.99%`) 与 `left<0.5` (`40.0% → 43.2%`) |
| `OFF_onlyF4a/b vs OFF_Base` | `29 / 40 / -11` | `0.228` | `2 / 4` | `2 / 1` | `F4b` 在几乎零物理扰动下降低约 `988` 条 `WARNING` |
| `OFF_onlyF6 vs OFF_Base` | `0 / 0 / 0` | `1.0` | `0 / 0` | `0 / 0` | `F6` 对 OFF 零回归 |
| `ON_onlyF2 vs ON_Base` | `6 / 3 / +3` | `0.508` | **`12 / 0`** | `2 / 2` | **事实**：旋转 ON 态下 `F2` **零 overlay/POCA 惩罚**，且 4-st 净增 `12/0`（效率 `93.53% → 94.82%`） |
| `ON_onlyF3 vs ON_Base` | `1,092 / 770 / +322` | **`8.83×10⁻¹⁴`** | `1 / 1` | `79 / 81` | **事实**：旋转 ON 态下 `F3` 驱动 overlay 主增益（`<2 mm` `86.92% → 88.83%`）并降低 `ERROR` `1,642 → 1,326` |
| `ON_FullB1 vs ON_Base` | `1,094 / 769 / +325` | **`5.26×10⁻¹⁴`** | **`11 / 1`** | `80 / 81` | **决策**：`MR B1`（`d7e13cca`）将 `F2`/`F3`/`F4b` 门控在旋转 ON 态默认启用，OFF 态仅保留安全修复与 `F5`/`F6` |

- **Part 1 完整产物与图集**：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/phase_f_validation_report.pdf)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/bin_counts)（`arm_headline_summary.csv`, `muon_3st_momentum_bins.csv`, `muon_4st_momentum_bins.csv`, `pairwise_comparisons.csv`），单图 PNG/PDF 见 [png/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png) 与 [pdf/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf)（`fig01`–`fig06`）。

![Part 1 Single-Factor B1 Ablation: 2-Track Overlay Efficiency](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig04_overlay_crater_comparison.png)

---

## 3. Phase F-v2 Part 2：最终 8 臂全量物理与门禁验证（`248/248` 分片）

### 3.1 8 臂配置、精确样本覆盖与作业/日志/Refit 闭合统计

Part 2 在 `bigbird28.cern.ch`（Wave 1：`9972724`/`9972725`）、`bigbird17.cern.ch`（`w1_retry`：`10035857`）与 `bigbird15.cern.ch`（最终 `w2_b2fix`：`17177655`/`17177656`）上完成全部 **8 臂 × 31 冻结分片 = `248/248` `status='ok'`**（`strict_gates.passed = True`, `0` 违规，`0` 缺失日志，`0` 重复事件键）。

**精确冻结样本规模（修正旧文档偏差，详见 [independent_review.md §2.1](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md)）**：
- **`P1` + `P2` MC24 单 $\mu$（`14` 分片/臂）**：
  - 3-station（`fwd` + `bwd`，`8` 分片，共 **`10,000` 事例/臂**）：`100047` / `100048`（`5mrad_flukaE`，`4 × 1,250`）+ `100116` / `100117`（**`2D_fluka` 高能 $\mu$**，`4 × 1,250`）。
  - 4-station（`fwd` + `bwd` + `merge`，`6` 分片，共 **`4,000` 事例/臂**）：`100047` / `100048`（`4 × 500`）+ `100116` / `100117`（`2 × 1,000`）。
- **`P3` Dark Photon $A' \to e^+e^-$（`fwd` + `bwd`，`8` 分片/臂，共 `8,000` 事例/臂）**：`110051`（`4` 文件 × `1,000`）+ `110038`（**`2` 文件 × `2` skip 区间 `(0, 1000)` = `4` 分片 = `4,000` 事例**）。
- **`P4` 2-Track Diagonal Overlay（`4` 分片/臂，共 `110,875` 事例/臂）**：实数据 `008749`（`b00`/`b22`）+ MC `10004X`（`b00`/`b22`）。
- **`P5` 强子 MC 与实数据（`5` 分片/臂）**：强子 MC `100130` ($K_S$, `200` ev) + `200006` (GENIE, `200` ev) = **`400` 事例**（`fwd` + `bwd`）；实数据 `015849`（`TI12Data04` 4-st `fwd`+`merge`）、`020012` 与 `022404`（`TI12Data05` `FASERNU-05` PixelPS），每分片精确请求 **`500 / 500 / 500` 事例**。

| 验证臂 | 构建 / Git SHA | 旋转状态 | `ERROR` / `WARN` / `FATAL` / `ovlp` | 原始 CLI 崩溃 (`reco`/`ntup`/`b1`) | `CKF2` 互斥 Refit 计数 (`not_att / succ / fail / fb / no_out`) | Closure 失败 | 中位耗时 [s] / 峰值 RSS [MB] |
| --- | --- | :-: | --- | :-: | --- | :-: | ---: |
| **`B0`** | `b0_master_43dc6000` (`43dc6000`) | OFF | `6,530` / `86,384` / `0` / `155` | `27 / 3 / 0` | n/a *(master 无计数器)* | `0` | `138.3` / `1,864` |
| **`B0_prereq`** | `mrb0_prereq` (`5420395e`) | OFF | `6,533` / `86,388` / `0` / `155` | **`0 / 0 / 0`** | `4,656 / 279,600 / 1 / 1 / 0` | **`0`** | `131.1` / `1,816` |
| **`B1`** | `b1_mr529_da076044` (`da076044`) | ON | **`307,936`** / `88,278` / `0` / `155` | `27 / 3 / 27` | n/a *(!529 无计数器)* | `0` | `135.2` / `1,797` |
| **`B4`** | `base_a` (`0f6000ac`) | OFF | `6,560` / `87,706` / `0` / `155` | **`0 / 0 / 0`** | `4,634 / 279,621 / 1 / 1 / 0` | **`0`** | `158.2` / `1,812` |
| **`B5`** | `base_a` (`0f6000ac`) | ON | `7,342` / `87,988` / `0` / `155` | **`0 / 0 / 0`** | `4,502 / 278,494 /` **`0 / 0 / 0`** | **`0`** | `160.9` / `1,796` |
| **`B6`** | `mra_plus_mrb_v2` (`d7e13cca`) | OFF | `6,564` / `79,320` / `0` / `155` | **`0 / 0 / 0`** | `4,533 / 279,745 / 1 / 1 / 0` | **`0`** | `169.3` / `1,776` |
| **`B7`** | `mra_plus_mrb_v2` (`d7e13cca`) | ON | `5,968` / `74,455` / `0` / `155` | **`0 / 0 / 0`** | `4,402 / 279,153 /` **`0 / 0 / 0`** | **`0`** | `140.7` / `1,824` |
| **`B8`** | `mrd_v2` (`74a3e030`) | ON + MR D | **`5,924` / `74,188`** / `0` / `155` | **`0 / 0 / 0`** | `4,156 / 279,693 /` **`0 / 0 / 0`** | **`0`** | `155.5` / `1,770` |

### 3.2 零漂移门禁精确解耦（`B0_prereq_vs_B0`、`B4_vs_B0_prereq`、`B4_vs_B0`）

`aggregate_and_plot.py --strict-gates` 强制逐组检查（任一非白名单漂移、缺失分片或 NaN 直接返回非零退出码）：

| 对照对 | 严格 `0.0` 零漂移通过组（`zd=True`, `max\|Δp/p\|=0.0`, `max\|Δx\|=0.0`, `0/0` 增删） | 仅有的已记录预期物理修复增量（`documented_intentional_deltas`） |
| --- | --- | --- |
| **`B0_prereq_vs_B0`** | 全部 9 组非 merge MC/overlay（`3-st fwd/bwd`, `4-st fwd/bwd`, `P3 fwd/bwd`, `P5 had fwd/bwd`, `P4 overlay 110,875`）+ `015849 fwd` (`69`) + `FASERNU-05` (`97`) | **仅 `MR B0 C-1`**（修复 `faser_ntuple_maker.py:372-383` 4-st `merge` 容器参数）：`4-st merge` IFT 匹配 `0.00% → 98.01%`，核心 $\sigma$ `0.0921 → 0.0661`，电荷误判改善 **`81 vs 25`（`p = 4.48×10⁻⁸`）**，`≥1 TeV` **`54 vs 7`（`p = 4.32×10⁻¹⁰`）**；`015849 merge` `82 → 77` |
| **`B4_vs_B0_prereq`** | **100% `FASERNU-04`**（全部 9 组 MC 含 `fwd`/`bwd`/`4-st merge`、`P4` overlay `110,875`、`015849 fwd (69) + merge (77)`、全部有效 POCA） | **仅 `MR A` Option 2B-Slim**（恢复 `FASERNU-05` 硅层材料 `3/12 → 12/12`）：`020012`+`022404` 实数据重建事例 `97 → 113`（`96` 共同、`+17` 增、`-1` 失，净增 `+16` 事例；径迹 `98 → 113`，净增 `+15` 径迹） |
| **`B4_vs_B0`** | 全部 8 组非 merge MC、`P4` overlay、`015849 fwd` | 上述两项独立预期修复之精确并集（无任何额外漂移） |

### 3.3 8 臂完整物理指标总表（前向、后向、4-st Merge、P3、P4、P5 强子与实数据）

#### (A) 3-Station & 4-Station MC24 单 $\mu$（`fwd`、`bwd` 与 `4-st merge`）

| Arm | 3-st `fwd` (`10k`): fid / $\sigma$ / `IQR68` / `left<0.5` / `qmis(≥1T)` | 3-st `bwd` (`10k`): fid / $\sigma$ / `qmis(≥1T)` | 4-st `fwd` (`4k`): fid / $\sigma$ / `qmis(≥1T)` / IFT | 4-st `bwd` (`4k`): fid / $\sigma$ / `qmis(≥1T)` | 4-st `merge` (`4k`): fid / $\sigma$ / `qmis(≥1T)` / IFT |
| :-: | --- | --- | --- | --- | --- |
| **`B0`** | `93.29%` / `0.0932±0.0012` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `95.59%` / `0.0910` / `3.46%` (`8.08%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `94.48%` / `0.0687` / `1.86%` (`2.09%`) | `96.45%` / `0.0921` / `2.76%` (`6.42%`) / `0.00%` |
| **`B0_prereq`** | `93.29%` / `0.0932±0.0012` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `95.59%` / `0.0910` / `3.46%` (`8.08%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `94.48%` / `0.0687` / `1.86%` (`2.09%`) | `95.88%` / `0.0661` / `1.03%` (`1.15%`) / `98.01%` |
| **`B1`** | `93.73%` / `0.1908±0.0025` / `0.2677` / `10.07%` / `4.33%` (`13.02%`) | `95.24%` / `0.1983` / `3.99%` (`11.59%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) / `91.81%` | `90.18%` / `0.0633` / `0.72%` (`1.05%`) | `96.31%` / `0.2032` / `4.96%` (`14.02%`) / `0.00%` |
| **`B4`** | `93.29%` / `0.0932±0.0012` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `95.59%` / `0.0910` / `3.46%` (`8.08%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) / `91.67%` | `94.48%` / `0.0687` / `1.86%` (`2.09%`) | `95.88%` / `0.0661` / `1.03%` (`1.15%`) / `98.01%` |
| **`B5`** | `94.14%` / `0.0674±0.0009` / `0.1108` / `1.93%` / `0.99%` (`1.99%`) | `95.96%` / `0.0665` / `1.12%` (`2.23%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) / `91.93%` | `94.65%` / `0.0423` / `0.50%` (`0.92%`) | `95.99%` / `0.0433` / `0.30%` (`0.46%`) / `98.30%` |
| **`B6`** | `93.36%` / `0.0934±0.0012` / `0.1757` / `5.21%` / `3.01%` (`7.49%`) | `95.67%` / `0.0914` / `3.47%` (`8.13%`) | `90.22%` / `0.0659` / `1.29%` (`2.20%`) / `91.64%` | `94.51%` / `0.0686` / `1.95%` (`2.19%`) | `95.92%` / `0.0659` / `1.09%` (`1.26%`) / `97.98%` |
| **`B7`** | `94.19%` / `0.0669±0.0008` / `0.1099` / `1.35%` / `0.92%` (`1.69%`) | `95.67%` / `0.0664` / `0.99%` (`1.89%`) | `95.39%` / `0.0438` / `0.31%` (`0.35%`) / `92.00%` | `95.32%` / `0.0435` / `0.34%` (`0.69%`) | `96.69%` / `0.0437` / `0.18%` (`0.34%`) / `98.53%` |
| **`B8`** | `94.32%` / `0.0674±0.0009` / `0.1105` / `1.30%` / `0.93%` (`1.60%`) | `96.10%` / `0.0664` / `0.88%` (`1.79%`) | `95.64%` / `0.0440` / `0.40%` (`0.58%`) / `92.00%` | `95.64%` / `0.0431` / `0.28%` (`0.46%`) | `96.80%` / `0.0436` / `0.21%` (`0.34%`) / `98.50%` |

#### (B) 分动量区间核心分辨率 $\sigma(\Delta p/p)$（3-st & 4-st `fwd`）

| Arm | 3-st `[10,50)` | 3-st `[50,100)` | 3-st `[100,300)` | 3-st `[300,1000)` | 3-st `≥1000` (`qmis`) | 4-st `[10,50)` | 4-st `[50,100)` | 4-st `[100,300)` | 4-st `[300,1000)` | 4-st `≥1000` (`qmis`) |
| :-: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`B0`/`B0_prereq`/`B4`** | `0.0541` | `0.0288` | `0.0458` | `0.1281` | `0.3277` (`7.41%`) | `0.0587` | `0.0407` | `0.0414` | `0.0420` | `0.0821` (`2.33%`) |
| **`B1`** | `0.1059` | `0.1603` | `0.2128` | `0.2729` | `0.4443` (`13.02%`) | `0.0391` | `0.0380` | `0.0369` | `0.0586` | `0.1226` (`2.22%`) |
| **`B5`** | `0.0539` | `0.0245` | `0.0312` | `0.0679` | `0.1823` (`1.99%`) | `0.0367` | `0.0229` | `0.0273` | `0.0340` | `0.0656` (`0.81%`) |
| **`B6`** | `0.0541` | `0.0288` | `0.0458` | `0.1281` | `0.3287` (`7.49%`) | `0.0587` | `0.0407` | `0.0413` | `0.0420` | `0.0817` (`2.20%`) |
| **`B7`** | `0.0505` | `0.0235` | `0.0305` | `0.0678` | `0.1858` (`1.69%`) | `0.0410` | `0.0233` | `0.0274` | `0.0335` | `0.0642` (`0.35%`) |
| **`B8`** | `0.0499` | `0.0233` | `0.0305` | `0.0682` | `0.1852` (`1.60%`) | `0.0416` | `0.0233` | `0.0276` | `0.0330` | `0.0644` (`0.58%`) |

#### (C) `P3` Dark Photons（`8,000` ev, `fwd` + `bwd`）与 `P4` 2-Track Overlay（`110,875` ev）

| Arm | `P3 fwd`: fid / $\sigma$ / `IQR68` / `left<0.5` / `qmis(≥1T)` / POCA | `P3 bwd`: fid / $\sigma$ / `left<0.5` / `qmis(≥1T)` / POCA | `P4` Global `c2R` | `P4` 16 mm Crater | `P4` `<2 mm` | `P4` `ΔR₁ < 5 mm` | `P4` Plateau |
| :-: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| **`B0`/`B0_prereq`/`B4`** | `75.96%` / `0.4188` / `0.4689` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `71.00%` / `0.4295` / `36.82%` / `13.32%` (`20.73%`) / `5,261` | `91.613%` (`101,576`) | `92.68%` | `85.67%` | `89.44%` | `90.80%` |
| **`B1`** | `75.86%` / `0.4426` / `0.4998` / `32.96%` / `13.19%` (`19.80%`) / **`86`** | `67.81%` / `0.4392` / `28.40%` / `12.25%` (`18.44%`) / **`100`** | **`0.000%`** (`0`) | **`0.00%`** | **`0.00%`** | **`0.00%`** | **`0.00%`** |
| **`B5`** | `77.64%` / `0.1762` / `0.3101` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `72.00%` / `0.1671` / `12.04%` / `2.95%` (`4.35%`) / `5,479` | `92.528%` (`102,590`) | `93.55%` | `86.92%` | `91.31%` | `91.62%` |
| **`B6`** | `75.85%` / `0.4183` / `0.4690` / `39.34%` / `10.58%` (`17.56%`) / `5,712` | `70.95%` / `0.4298` / `36.76%` / `13.33%` (`20.78%`) / `5,259` | `91.651%` (`101,618`) | `92.74%` | `85.68%` | `89.44%` | `90.86%` |
| **`B7`** | `77.63%` / **`0.1723`** / **`0.3023`** / **`11.29%`** / **`2.92%`** (`4.57%`) / `6,129` | `72.25%` / **`0.1641`** / **`11.21%`** / **`2.84%`** (`4.34%`) / `5,464` | `92.860%` (`102,958`) | **`93.75%`** | `88.87%` | `91.51%` | `92.13%` |
| **`B8`** | `77.67%` / `0.1739` / `0.3042` / `11.51%` / `3.00%` (`4.68%`) / **`6,137`** | `72.58%` / `0.1646` / `11.45%` / `2.88%` (`4.46%`) / **`5,531`** | **`92.979%`** (`103,091`) | `93.68%` | **`89.86%`** | **`91.58%`** | **`92.26%`** |

#### (D) `P5` 强子 MC（`400` ev, `fwd`+`bwd`）、`P5` 实数据（`500/500/500` ev）、角分辨与径向 $r_{\max}$

| Arm | 3-st $\sigma(\Delta t_x)/\sigma(\Delta t_y)$ [mrad] | 4-st $\sigma(\Delta t_x)/\sigma(\Delta t_y)$ [mrad] | 3-st $\sigma$ vs $r_{\max}$ `[0,40)/[40,70)/[70,95)/≥95` mm | `P5` 强子 `fwd` (`400` ev): trk / fid / fake / POCA | `P5` 强子 `bwd` (`400` ev): trk / fid / fake / POCA | `P5` 实数据 `015849` (`fwd`/`merge`) / `020012` / `022404` |
| :-: | --- | --- | --- | --- | --- | --- |
| **`B0`** | `0.739 / 0.986` | `0.570 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`82`) / `50` / `48` |
| **`B0_prereq`** | `0.739 / 0.986` | `0.570 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`77`) / `50` / `48` |
| **`B1`** | `0.714 / 0.924` | `0.539 / 0.559` | `0.1847 / 0.1649 / 0.1900 / 0.2241` | `27` / `1/8` / `29.63%` / `0` | `55` / `4/8` / `29.09%` / `1` | `71` (`81`) / `52` / `47` |
| **`B4`** | `0.739 / 0.986` | `0.570 / 0.526` | `0.0624 / 0.0672 / 0.0815 / 0.2003` | `28` / `1/8` / `35.71%` / `5` | `59` / `4/8` / `32.20%` / `10` | `69` (`77`) / **`56` / `57`** |
| **`B5`** | `0.696 / 0.959` | `0.554 / 0.538` | `0.0459 / 0.0578 / 0.0579 / 0.1690` | `27` / `1/8` / `33.33%` / `4` | `55` / `4/8` / `29.09%` / `10` | `74` (`78`) / `57` / `56` |
| **`B6`** | `0.736 / 0.982` | `0.570 / 0.550` | `0.0624 / 0.0672 / 0.0812 / 0.2009` | `28` / `1/8` / `35.71%` / `5` | `65` / `4/8` / `33.85%` / `10` | `69` (`77`) / `56` / `57` |
| **`B7`** | `0.700 / 0.959` | `0.554 / 0.550` | `0.0453 / 0.0585 / 0.0572 / 0.1627` | `26` / `1/8` / `30.77%` / `5` | `53` / `3/8` / `32.08%` / `10` | `74` (`77`) / `58` / `56` |
| **`B8`** | `0.698 / 0.966` | `0.556 / 0.548` | `0.0456 / 0.0586 / 0.0573 / 0.1670` | `26` / `1/8` / `30.77%` / `5` | `56` / `3/8` / `32.14%` / `10` | `75` (`78`) / `58` / `56` |

### 3.4 `25/25` 跨坐标系双向往返验证（`B4`, `B5`, `B6`, `B7`, `B8` × 5 分片）

覆盖 `p3_3st_110038_f00_s0/s1`（有效双轨 POCA 顶点）与 3 组实数据（`015849` 4-st、`020012`/`022404` `FASERNU-05` PixelPS），全部 **`25/25 PASS`**：

| 验证臂 | 往返方向 | `110038_f00_s0` `max\|ΔExtrap\|` / 共同有效 POCA | `110038_f00_s1` `max\|ΔExtrap\|` / 共同有效 POCA | `015849` / `020012` / `022404` `max\|ΔExtrap\|` [mm] |
| :-: | --- | --- | --- | --- |
| **`B4`** | `reco_off__ntup_off_vs_on` | `4.12×10⁻¹³ mm` / `719` | `1.39×10⁻¹² mm` / `713` | `2.91×10⁻¹³` / `3.41×10⁻¹³` / `3.55×10⁻¹³` |
| **`B5`** | `reco_on__ntup_on_vs_off` | `3.84×10⁻¹³ mm` / `752` | `4.26×10⁻¹³ mm` / `750` | `3.13×10⁻¹³` / `3.55×10⁻¹³` / `3.84×10⁻¹³` |
| **`B6`** | `reco_off__ntup_off_vs_on` | `4.12×10⁻¹³ mm` / `716` | `1.39×10⁻¹² mm` / `715` | `2.91×10⁻¹³` / `3.41×10⁻¹³` / `3.55×10⁻¹³` |
| **`B7`** | `reco_on__ntup_on_vs_off` | `3.98×10⁻¹³ mm` / `762` | `4.26×10⁻¹³ mm` / `768` | `3.55×10⁻¹³` / `3.98×10⁻¹³` / `3.59×10⁻¹³` |
| **`B8`** | `reco_on__ntup_on_vs_off` | `4.26×10⁻¹³ mm` / `766` | `4.41×10⁻¹³ mm` / `761` | `3.41×10⁻¹³` / `4.55×10⁻¹³` / `3.46×10⁻¹³` |

---

## 4. 关键对照、精确统计标注与 Phase F-v2 实时捕获修复

### 4.1 精确物理归因与先验参数定义（修正旧文案混淆）

- **`B7 vs B6` 标注为“坐标旋转 + ON 模式先验/默认修复”**（而非“纯坐标旋转”）：除 $R_y(+\pi/2)$ 旋转外，`ActsGeometryRotation = True` 同时将 `CKF2Config.py` 膨胀后（`scale = 100`）方位角方差 `covPhi` 从未旋转极点先验 **`0.1089 rad²`**（膨胀前 $\sigma_\phi = 3.3 \times 10^{-2}\text{ rad}$）切换至赤道各向同性先验 **`8.41×10⁻⁶ rad²`**（膨胀前 $\sigma_\phi = 2.9 \times 10^{-4}\text{ rad}$），并在 `MR B1`（`d7e13cca`）下激活 ON-only 门控修复（膨胀后局部位置有效标准差 `sigma_loc0 / sigma_loc1` 对应 `9.0 / 0.19 mm` vs `0.19 / 9.0 mm`）。
- **`B8 vs B7` 标注为真实 `MR D`（`74a3e030`）增量**：两者共享完全相同的 `MR A+B` 基底，仅开启 `MR D` 的 3 项可选开关（`UseLocalTangent`、`anisotropicRotatedCovPhi`、`IsolateCandidateSmoothing`），不再用旧 `!523` `B3` 替代 `MR D`。

### 4.2 核心配对精确双侧 McNemar 检验表

| 配对对照 | 3-st `fwd` `qmis` (`imp/deg`, `p`) | 4-st `fwd` `qmis(≥1T)` (`imp/deg`, `p`) | `P3 fwd` `qmis` (`imp/deg`, `p`) | `P4` Overlay (`imp/deg/net`, `p`) | 统计结论 |
| --- | --- | --- | --- | --- | --- |
| **`B5 vs B1`** (`MR A` ON vs `!529` ON) | `281 / 9` (`3.66×10⁻⁷¹`) | `14 / 2` (`4.18×10⁻³`) | `1,245 / 132` (`2.01×10⁻²²⁷`) | `102,590 / 0 / +102,590` (`0.0`) | 全线极高显著改善 |
| **`B7 vs B6`** (旋转 + ON 先验/修复) | `177 / 16` (`1.64×10⁻³⁵`) | **`14 / 0` (`1.22×10⁻⁴`)** | `940 / 166` (`1.22×10⁻¹³¹`) | `2,078 / 738 / +1,340` (`3.13×10⁻¹⁴⁶`) | 全线极高显著改善 |
| **`B7 vs B5`** (旋转态 `MR B` 净增益) | `21 / 12` (`0.163`) | **`4 / 0` (`0.125`, 非 `<0.05`)** | `70 / 51` (`0.101`) | **`1,129 / 761 / +368` (`2.49×10⁻¹⁷`)** | `P4` 极高显著；4-st `≥1T` `qmis` 仅具提示性趋势（不宣称显著） |
| **`B8 vs B7`** (真实 `MR D` 增量) | `6 / 4` (`0.754`) | `0 / 1` (`1.0`) | `10 / 16` (`0.327`) | **`327 / 194 / +133` (`6.11×10⁻⁹`)** | `P4` 小幅提升 `+0.119 pp`，单 $\mu$/`P3` 持平，支持暂缓合入 |
| **`B6 vs B0`** (`MR A+B` OFF vs `master`) | `0 / 1` (`1.0`) | `1 / 0` (`1.0`) | `32 / 23` (`0.281`) | `51 / 9 / +42` (`3.09×10⁻⁸`) | OFF 态完全消除旧 B1 退化，且 `P4` 小幅净增 `+42` |

### 4.3 Phase F-v2 实时捕获与根治：早期 `MR B2` 草案误改 `< 12` 引发的 2-Station `6+6=12` 嵌合鬼径迹回归（恢复 `<= 12`）

在首轮 Wave 2 验证中，`P4` overlay 监控立即暴露出 `B6`（`89.130%`, `<2 mm`: `73.04%`）与 `B7`（`92.579%`, `<2 mm`: `85.93%`）在近距离双轨区出现异常掉效。逐事件溯源定位为：`master`（`43dc6000:CKF2.cxx:262`）原本使用 `<= 12` 剔除恰好由 2 站各 6 个 cluster 拼成的 `6+6=12` 嵌合鬼径迹（chimeric ghost），而早期 `MR B2` 草案（`c8f75da8`）在接线 `m_minNumberMeasurements` 时误将 `<= 12` 改为了严格 `< 12`，从而放行了 `6+6=12` 嵌合鬼径迹与真实双轨竞争 `c2R` 唯一双轨判据。`6127061e` 恢复 `<= minSecondaryMeasurements`（默认 `12`）并重跑 `w2_b2fix`（`17177655`/`17177656`）后：
- **`B6` P4 Overlay**：Global `89.130% → 91.651%`（`+2.521 pp`），`<2 mm` **`73.04% → 85.68%`**（`+12.64 pp`）；
- **`B7` P4 Overlay**：Global `92.579% → 92.860%`（`+0.281 pp`），`<2 mm` **`85.93% → 88.87%`**（`+2.94 pp`）。

---

## 5. Phase F-v2 英文验证图集与冻结产物索引

### 5.1 Part 2 全部 6 张英文对照图（`248/248` 分片）

![Part 2 Fig 01: 3-Station MC24 Muons Momentum Resolution and Charge Mis-ID](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig01_muon_3st_momentum_and_qmis.png)

![Part 2 Fig 02: 4-Station MC24 Muons Momentum Resolution and Charge Mis-ID](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig02_muon_4st_momentum_and_qmis.png)

![Part 2 Fig 03: 3-Station Dark Photons Resolution, Left Tail, Charge Mis-ID and POCA](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

![Part 2 Fig 04: 2-Track Diagonal Overlay Efficiency and 16 mm Crater](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig04_overlay_crater_comparison.png)

![Part 2 Fig 05: Angular Resolution and Radial Performance](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig05_angular_and_radial_performance.png)

![Part 2 Fig 06: Event-by-Event Deltas and Real-Data Validation](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig06_event_by_event_and_realdata.png)

### 5.2 Part 1 & Part 2 完整冻结产物路径

- **Part 1（`192/192` 单因素消融）**：
  - 摘要与索引：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/phase_f_summary.json)、[artifact_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/artifact_index.json)、[schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/schedd_manifest.md)
  - 多页汇报 PDF：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/phase_f_validation_report.pdf)
  - 单图 PNG / PDF：[fig01](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig01_muon_3st_momentum_and_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf))、[fig02](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig02_muon_4st_momentum_and_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf))、[fig03](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf))、[fig04](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig04_overlay_crater_comparison.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig04_overlay_crater_comparison.pdf))、[fig05](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig05_angular_and_radial_performance.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig05_angular_and_radial_performance.pdf))、[fig06](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig06_event_by_event_and_realdata.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig06_event_by_event_and_realdata.pdf))
  - CSV 分箱数据：[arm_headline_summary.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/bin_counts/arm_headline_summary.csv)、[muon_3st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/bin_counts/muon_3st_momentum_bins.csv)、[muon_4st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/bin_counts/muon_4st_momentum_bins.csv)、[pairwise_comparisons.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/bin_counts/pairwise_comparisons.csv)
- **Part 2（`248/248` 最终 8 臂全量验证）**：
  - 摘要与索引：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/phase_f_summary.json)、[artifact_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/artifact_index.json)、[numbers_digest.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/numbers_digest.txt)、[schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/schedd_manifest.md)
  - 多页汇报 PDF：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/phase_f_validation_report.pdf)
  - 单图 PNG / PDF：[fig01](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig01_muon_3st_momentum_and_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf))、[fig02](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig02_muon_4st_momentum_and_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf))、[fig03](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig03_dark_photon_resolution_tails_qmis.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf))、[fig04](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig04_overlay_crater_comparison.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig04_overlay_crater_comparison.pdf))、[fig05](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig05_angular_and_radial_performance.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig05_angular_and_radial_performance.pdf))、[fig06](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig06_event_by_event_and_realdata.png) ([pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig06_event_by_event_and_realdata.pdf))
  - CSV 分箱数据：[arm_headline_summary.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/bin_counts/arm_headline_summary.csv)、[muon_3st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/bin_counts/muon_3st_momentum_bins.csv)、[muon_4st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/bin_counts/muon_4st_momentum_bins.csv)、[pairwise_comparisons.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/bin_counts/pairwise_comparisons.csv)

### 5.3 范围边界与尚未测量项

1. **CVMFS 原生旋转材料图重新生成（未测量）**：`MR C1`（`cf4cf105`）与 `MR C2`（`f7b2d67e`）已完成映射工具链修复与 `material_v2.csv` 查表验证，实际大统计 Geantino 生成与 `DBRelease` 发布留待 `MR A`/`MR C1+C2` 合并后协同 Pawan 执行。
2. **高统计强子样本（未测量）**：当前 `P5` 强子分片（`100130` `200` ev + `200006` `200` ev = `400` ev，仅 `8` 个忠实真值粒子）用于端到端重建/崩溃/POCA 回归验证，不用于强子动量分辨率精度声明。
3. **Overlay 源径迹复用相关性**：`P4` 提供的精确 McNemar `p` 值基于逐行配对事件独立近似；若底层单 $\mu$ 源事例在多个组合中复用，真实有效样本数低于行数，正式发表级区间应按源事例聚类估计。
