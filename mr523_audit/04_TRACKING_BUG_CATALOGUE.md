# Calypso ACTS Geometry Rotation 全链追踪缺陷台账（`04_TRACKING_BUG_CATALOGUE.md`）

- **交付日期**：2026-12-31（Remediation v3 / Round-3 Finalized `#488`；完整纳入 Round 2 `R1`–`R10` + `§4` 与 Round 3 `P1-1`–`P1-4` + `§2` + `P2-1`/`P2-2`/`P3` 全部深化缺陷、源码定位、实测回放、`13/13` 构建 **`289/289`** CTest、`validation/fullstack-v3` `e92eed79` `27/27` CTest 与 Phase F-v4 **`310/310`** 分片证据）
- **覆盖范围**：完整覆盖 `official/master` (`43dc6000`)、Draft `!529` (`da076044`)、历史 `!523` (`ebadaa49` / `92edaf0d`)，以及经第一、二、三轮独立审核（[stage21 independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md)、[stage20 independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage20_mr523_review/20261230_7118741/independent_review.md)）与取证分析（[stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)）后定稿的 **8 个零冲突重构 MR 分支**、全栈树 `validation/fullstack-v3` (`e92eed79`) 与验证套件缺陷。
- **核心分类铁律**：每条记录严格区分 **Confirmed Bug（已确证缺陷）**、**Convention/Doc Defect（命名/约定缺陷）**、**Latent Issue（潜在隐患）**、**Numerical Limitation（固有数值限制）** 与 **Tuning / Architectural Choice（调优/架构选择）**，给出最终修复分支精确源码位置（文件/符号/行号）、数学/物理机制、影响坐标系（`OFF` / `ON` / `Both`）、实测证据、最小修复、已验证 CTest 名称及目标 MR。

---

## 0. 最终重构分支基线与全量索引表

### 0.1 最终零冲突 MR 拓扑与 13/13 构建 CTest（`289/289`）验收总览

所有分支在 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest` 经 `git merge-tree --write-tree` 验证 **`12/12` 两两合并 + `1/1` 全栈三方合并 = `13/13` 均为 `0` 冲突**，`0` 二进制文件（详见 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md) 与 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)）：

| 目标 MR | 分支名 | 最终 SHA | 基线范围 | 改动规模（文件 / `+` / `-`） | 实测 CTest |
| :-: | --- | :-: | :-: | --- | :-: |
| `master` | `official/master` | `43dc6000` | — | — | **`41/41` PASS** |
| `!529` | `geometryRotation-beforeXingMerge` | `da076044` | `43dc6000..da076044` | `33` / `+1,012` / `-393` | **`42/42` PASS** |
| **MR B0** | `review/prereq-cli-safety`（独立） | `432aae34` | `43dc6000..432aae34` | `25` / `+1,624` / `-223` | **`9/9` PASS** |
| **MR A** | `review/geometry-rotation-core`（**完全独立于 B0**；`C7=1991336e, C8=f2d32cb3, C9=79fa5866, C10=3407af97`） | `3407af97` | `da076044..3407af97`（vs `!529`）<br>`43dc6000..3407af97`（vs `master`） | `69` / `+7,189` / `-978`（生产 `C7..C9` `49` / `+2,373` / `-937`）<br>`73` / `+7,780` / `-950` | **`16/16` PASS** |
| **BASE_A** | `integration/base-a` (`B0 + A`, tree `895e37f124c5`) | `739978fe` | `43dc6000..739978fe` | `78` / `+8,176` / `-1,024` | **`17/17` PASS** |
| **`b1_ift`** | `validation/b1-ift-control`（`R9`/`P1-3` 对照；纯合并父提交 `ef44023d` 用于零冲突矩阵） | `5d9e2b4d` | `ef44023d..5d9e2b4d` | 2-file control guard | **`10/10` PASS** |
| **MR B3** | `review/tracking-bugfix-writers` | `77782ba2` | `739978fe..77782ba2` | `21` / `+3,433` / `-1,807` | **`21/21` PASS** |
| **MR B2** | `review/tracking-bugfix-seeding` | `d2f268ae` | `77782ba2..d2f268ae` | `10` / `+1,493` / `-445` | **`22/22` PASS** |
| **MR B1** | `review/tracking-bugfix-fitter` (`validation/mra-plus-mrb`) | `9fdbf53c` | `d2f268ae..9fdbf53c` | `14` / `+2,252` / `-189` | **`23/23` PASS** |
| **MR C1** | `review/material-map-mapping` | `8c44ff7f` | `739978fe..8c44ff7f` | `21` / `+2,332` / `-350` | **`20/20` PASS** |
| **MR C2** | `review/material-map-geometry` | `29849731` *(全 40 位 `2984973136411211af630ec684d7501079f345b9`)* | `739978fe..29849731` | `8` / `+422` / `-78` | **`17/17` PASS** |
| **MR D** | `review/optional-features` (`D1=6b463e1c, D2=172700e9`) | `172700e9` | `9fdbf53c..172700e9` | `11` / `+771` / `-10` | **`24/24` PASS** |
| **FULL_STACK** | **`validation/fullstack-v3`** *(tree `ea5eb3d30545`)* | **`e92eed79`** | `43dc6000..e92eed79` | `124` / `+18,378` / `-3,402` | **`27/27` PASS** *(合计 **`289/289`**)* |

### 0.2 全量缺陷与非缺陷分类总索引

| 类别 | ID 范围 | 数量 | 状态 |
| --- | --- | :-: | --- |
| **Confirmed Bug（已确证程序/数学缺陷）** | `BUG-01`–`BUG-28` | **28 项**（`BUG-28` 覆盖 `R1`/`P1-1` 独立 `MR A` 闭环，`BUG-11` 覆盖 `R4`/`P1-2` 统一精确 GID 横向中心检验与 `P1-4`/`§2` 实证） | **28/28 已在 `MR B0 / A / B3 / B2 / B1 / C1 / C2 / D` 闭环** |
| **Untouched Upstream Bug（未触及上游独立缺陷）** | `BUG-UP1`–`BUG-UP3` | **3 项**（`BUG-UP2` 深化 `R9` `7/35` 排序阴影现场回放证据） | 明确隔离，归入 Follow-up `MR B4 / B5` |
| **Latent Issue（潜在/边界隐患）** | `LAT-01`–`LAT-04` | **4 项**（含 `LAT-04`：`MR C2` 沿 `z` 均分几何近似待 Geantino 核验） | 已加断言/明确记录验收条件 |
| **Numerical Limitation（固有数值限制，非 Bug）** | `NUM-01`–`NUM-03` | **3 项** | 理论/物理边界，指导 `MR A` 与 `MR D` 架构拆分 |
| **Tuning / Architectural Choice（调优/架构选择，非 Bug）** | `TUNE-01`–`TUNE-05` | **5 项** | 默认 OFF 或与基础缺陷严格解耦 |
| **Validation-Suite & Test Bugs（附录 A）** | `VAL-01`–`VAL-10` | **10 项**（纳入 Round 3 `P1-3` `B1_ift` 旋转读出、`P1-4` 4-st OFF 对齐材料图门禁与跨套件退出码、`P2-1`/`P2-2` 精确测试边界） | **10/10 已修复**，Phase F-v4 **`310/310`** 分片 `100.0%` R8 溯源、`0` 违例 |

### 0.3 已确证缺陷速查表（按域与目标 MR 排列）

| ID | 域 | 类别 / 严重度 | 简述 | 影响帧 | 目标 MR | 最终 SHA | 验证 CTest |
| :-: | :-: | :-: | --- | :-: | :-: | :-: | --- |
| `BUG-01` | §1 | Confirmed / Critical | `!529` `ActsGeometryConfig.py:23` 缺 flag 抛 `RuntimeError`（在 `b1_ift` 实测复现）+ `AllConfigFlags.py` `six` | Both | **MR A** | `3407af97` | `FaserActsGeometryBoundary_test` / `ProdRecoPilotTracksRotated` |
| `BUG-02` | §1 | Confirmed / Med-High | `!529` `FASERMagneticFieldWrapper` 自由矢量 `B` 误用仿射 `*`、双赋值笔误、缺 null/`allFinite` | Both | **MR A** | `3407af97` | `FaserActsFrameTransforms_test` |
| `BUG-03` | §1 | Confirmed / Medium | `FaserActsTrackingGeometryTool::getGeometryContext` 无效 `ReadCondHandle` 继续解引用 UB | Both | **MR A** | `3407af97` | `FaserActsGeometryBoundary_test` |
| `BUG-04` | §1 | Confirmed / High | **`R5` 深化**：`FaserActsExtrapolationTool` `loopProtection` OFF 须保持 `perp(mom)` 快速路径 vs ON 物理 `\|p x bHat\|` + `Constant` 场缺 `* 1_T` 与旋转 | Both | **MR A** | `3407af97` | `FaserActsFrameTransforms_test` / `NtupleFrameRoundtrip_test` |
| `BUG-05` | §1 | Confirmed / Medium | `FaserActsExtrapolationAlg` 旋转系侧向发射 + 退化 `PerigeeSurface` + 硬编码原点 | ON / Both | **MR A** | `3407af97` | `FaserActsGeometryBoundaryRotated_test` |
| `BUG-06` | §1 | Confirmed / Critical | `!529` `CKF2Config.py` 旋转系保留极区 `covPhi=0.1089`（`-20.9/-27.2 pp` 16mm 深坑） | ON | **MR A** | `3407af97` | `ProdRecoPilotTracksRotated` |
| `BUG-07` | §1 | Confirmed / **Blocker** | **Option II + `R2` 基底深化**：晶圆态 `±20 mrad` 围绕 `(+y_F, -x_F, +z_F)` vs CKF 目标面 `(+y_F, +x_F, -z_F)` vs POCA `Rz(+pi/2)` `(+y_F, -x_F)` vs Athena `CurvilinearUVT(+z_F)` `(-y_F, +x_F)` + 显式 `persistedSurfaceLocalToAthenaCurvilinearCovariance` 与可选 `covarianceSurfaceTransform` + `10,000×` 跨版本 POCA 崩塌 | Both | **MR A** | `3407af97` | `FaserActsFrameTransforms_test` / `PocaAndCovarianceBasis_test` / `TrkTrackCovarianceStoreGate_test` |
| `BUG-08` | §1 | Confirmed / Critical | `PointOfClosestApproachSearchTool` 旋转损坏 + MT 竞态 + 堆越界 + `2×2` SPD + **`R2`** `UseOriginSurfaceBasis`（默认 `false`） | Both | **MR A** | `3407af97` | `PocaAndCovarianceBasis_test` / `NtupleFrameRoundtripPOCA_test` |
| `BUG-09` | §1 | Confirmed / Critical | `!529` `NtupleDumperAlg` `FASERNU-05` PixelPreshower `// TODO` + 硬编码外推方向 | Both | **MR A** | `3407af97` | `NtupleFrameRoundtrip_test` / `NtupleFrameRoundtripPOCA_test` |
| `BUG-10` | §1 | Confirmed / Blocker | `IFaserActsExtrapolationTool` vtable ABI（非虚 inline 维持 `v1.0`，含可选 `covarianceSurfaceTransform`）+ `IFaserActsTrackingGeometrySvc` `v1.1` + 9 工具 `FATAL` 护栏 | Both | **MR A** | `3407af97` | `FaserActsFrameTransforms_test` / `mra_v2` 16/16 CTest |
| `BUG-11` | §2 | Confirmed / **Blocker** | **`R4` 深化**：`!529` 未旋转图 + `FASERNU-05` `3/12` 缺材料 + `FASER-01` `-1200 mm` 错站 + **`FASERNU-05` `vol=26/28\|lay=2\|sen=1` 被动撞晶圆** + **`FASERNU-04` 4 个错位被动图 `vol=4,7,8,10`** + **零厚度主动硅面静默放行** + `FASER-TB01` SIGSEGV | Both | **MR A + B0** | `3407af97` / `432aae34` | `FaserActsGeometryMultiEpochMaterial_test` / `FaserActsFrameTransforms_test` |
| `BUG-12` | §2 | Confirmed / **Blocker** | `MR C1` ACTS `v32.0.2` 列主序 JSON + 配置断链 + 离线程 `TTree::Fill` UB + **`R4`** 校验器缺零厚度硅面/重复 GID/非正 `Ar,Z`/非零 `sensitive!=0` 拦截 | Both | **MR C1** | `8c44ff7f` | `MaterialMapMapping_test` / `MaterialMappingConfigs_test` / `MaterialMapValidator_test` |
| `BUG-13` | §2 | Confirmed / **Blocker** | `MR C2` 被动闪烁体重叠（`200→0`，L59–104 沿 `z` 均分几何近似见 `LAT-04`）+ Veto Y 笔误 + Run 15000 IFT 越界 + St0 `+5 mm` 材料面偏移 + 裸指针 double-free | Both | **MR C2** | `29849731` | `FaserActsFrameTransforms_test` / `MultiEpochMaterial_test` |
| `BUG-14` | §3 | Confirmed / **Blocker** | `faser_reco.py` `args.config` + `faser_ntuple_maker.py` `DoOverflowFilter`/4-st `merge`/**`§4` L160,225 `f`-prefix 与空目录保护** + `CKF2` `iseed`/4 项互斥 refit 计数 + `Overlay/SelectRDOAlg` 空指针 | Both | **MR B0** | `432aae34` | `FaserNtupleMakerCLI_test` |
| `BUG-15` | §3 | Confirmed / High | `MeasurementCalibratorAdapter` 悬垂引用 UB + `KalmanFitterTool` `H-1` 判空前解引用与 use-after-move | Both | **MR B0** | `432aae34` | `ProdRecoPilotTracks` / `KalmanFitterCovarianceInflation_test` |
| `BUG-28` | §3 | Confirmed / **Blocker** | **`R1` 新增**：`CreateTrkTrackTool` `<5`-hit `nDoF` 无符号下溢 + `NtupleDumperAlg` `<5`-hit `nDoF+5` 分母、`chi2/0` 与筛选前 `m_hitSet`/`m_nMeasurements` 错位（`B0` `5,169` / `B1` `5,574` 事例 → `0`） | Both | **MR B0 + A** | `432aae34` / `3407af97` | `NtupleDumper_LowHitPurityAndBranchSync_test` |
| `BUG-16` | §3 | Confirmed / **Blocker** | **`R3` Layer-1 前移** + 完整修复：`RootSeedWriteTool` 空 `simData`/`SiHit` 崩溃（B0/A 前移守卫）、越界、漏清 `m_t_p/pT`、`production_vertex()` 空指针、旋转帧 `pT/eta` | Both | **MR B0/A + B3** | `432aae34` / `77782ba2` | `WriterLayer1Safety_test` / `RootSummaryAndSeedWriter_test` |
| `BUG-17` | §3 | Confirmed / **Blocker** | **`R3` Layer-1 前移** + 完整修复：`RootTrajectorySummaryWriterTool:402` 实数据 `*simData` 崩溃 & L544 外推失败提前 `continue` 错行（B0/A 前移守卫）、`--noIFT` `at()`、空 `cluster`、`m_t_charge` UB | Both | **MR B0/A + B3** | `432aae34` / `77782ba2` | `WriterLayer1Safety_test` / `RootSummaryAndSeedWriter_test` |
| `BUG-18` | §3 | Confirmed / **Blocker** | **`R3` Layer-1 前移** + 完整修复：`RootTrajectoryStatesWriterTool` 空指针守卫（B0/A 前移）、`rMax_fit[3]` 栈溢出、双重 `new TTree`、`q/p` & `t` 单位错、`siHitMap.count()`、旋转 `m_eta` | Both | **MR B0/A + B3** | `432aae34` / `77782ba2` | `WriterLayer1Safety_test` / `RootTrajectoryStatesWriter_test` |
| `BUG-19` | §3 | Confirmed / Major + Conv | `RootAlignmentDerivativesWriterTool` 每 state 重置 `save=true`、`NaN`/哨兵穿透、非对称 `\|deri_x_x-1\|<=2` 丢弃 180° 翻转模块；`BUG-19b` `par_qop` 实算 $\partial/\partial(p/q)$ | Both | **MR B3** | `77782ba2` | `RootAlignmentDerivatives_test` |
| `BUG-20` | §3 | Confirmed / Major | `TruthPDGHelpers.h` ACTS `v32.0.2` `findParticleData` 恒空 + 暗光子 `PDG=32` 错映 `muon()` + 核碎片 `q=0` | Both | **MR B3** | `77782ba2` | `TruthPDGHelpers_test` |
| `BUG-21` | §4 | Confirmed / **Blocker** | `CKF2` `unsigned nSeed` 恒 `0`（`MR B0` 已修 `iseed`）+ `MinNumberMeasurements` 接线并保留 `<= 12` 嵌合鬼径迹剪枝 + `NaN` 排序 + 死 `m_fitter` | Both | **MR B0 + B2** | `432aae34` / `d2f268ae` | `CircleFitTrackSeedFixes_test` |
| `BUG-22` | §4 | Confirmed / Critical | `CircleFitTrackSeedTool` / `CircleFit` 静态 map MT `SIGSEGV` + 去重死循环 + 750 条共线 `NaN` + `Segment` $O(N^2)$ + 过早降站 + 非法先验 | Both | **MR B2** | `d2f268ae` | `CircleFitTrackSeedFixes_test` |
| `BUG-23` | §5 | Confirmed / Critical | `KalmanFitterTool` 双重仅对角膨胀 + 未输运 `-10 mm` + `B1-1`/`B1-2` + **`R2` 直接 `Trk` refit 倾斜硅晶圆面修复 `buildDirectTrkRefitSourceParameters`** | Both（ON 默认开） | **MR B1** | `9fdbf53c` | `KalmanFitterCovarianceInflation_test` |
| `BUG-24` | §5 | Confirmed / High | `CKF2Config.py` / `TI12CKF2Config.py` `covLoc0/1` 旋转门控修正（ON 默认修、OFF 保留基线） | Both（ON 默认修） | **MR B1** | `9fdbf53c` | `KalmanFitterCovarianceInflation_test` |
| `BUG-25` | §5 | Confirmed / Critical | `!530` `TrackFitterFunction.h` `removeIFTClusters` `z<-2000` 100% 失效 + 预更新 `state.chi2()==0` 死代码 + `B1-6` 离群点污染 | Both | **MR B1** | `9fdbf53c` | `KalmanFitterCovarianceInflation_test` |
| `BUG-26` | §6 | Confirmed / Major *(Opt)* | `CandidateSmoothingHelpers.h` RTS 重平滑回滚缺 SPD 正定性检验（`Eigen::LDLT` 修复；默认 OFF） | Both | **MR D** | `172700e9` | `CandidateIsolatedSmoothing_test` |
| `BUG-27` | §6 | Confirmed / Minor *(Opt)* | `CircleFitTrackSeedHelpers.h` `circleLocalTangentAtZ` 极端转折斜率误杀有效 seed + `anisotropicRotatedCovPhi` OFF 警告 | ON / Both | **MR D** | `6b463e1c` | `CircleFitTrackSeedFixes_test` |

---

## §1 坐标变换、参考面、持久化与接口契约缺陷（`MR A` `3407af97`）

### `BUG-01` `[Confirmed Bug | Critical]`：`!529` `ActsGeometryConfig.py:23` 缺 Flag 抛 `RuntimeError` + `AllConfigFlags.py` 缺陷

- **源码定位**：基线 `!529` (`da076044`) `Tracking/Acts/FaserActsGeometry/python/ActsGeometryConfig.py:19–23`、`master` (`43dc6000`) `Control/CalypsoConfiguration/python/AllConfigFlags.py:8–21`；最终修复在 **MR A** (`1991336e` C7) `FaserActsGeometryConfigFlags.py`、`ActsGeometryConfig.py`、`AllConfigFlags.py`。
- **程序机制**：`!529` 仅在 `faser_reco.py` 临时 `addFlag("TrackingGeometry.ActsGeometryRotation", ...)`，却在 `ActsGeometryConfig.py:23` 对缺失该 flag 抛出 `RuntimeError`；同时 `AllConfigFlags.py` 依赖已弃用 `six`。所有绕过 `faser_reco.py` 的作业（`faser_ntuple_maker.py`、材料工具、`!531` 配置）均立即崩溃。
- **影响坐标系**：**Both**。
- **实证证据**：Phase F `B1` (`!529`) 与 Round 2 `b1_ift`（`ef44023d`）实测 `ActsGeometryConfig.py:23` 直接复现该 `RuntimeError` 崩溃（须在验证控制分支 `5d9e2b4d` 上加守卫方能运行）。
- **最小修复**：正式注册 `TrackingGeometry.ActsGeometryRotation = False`，改用 `importlib.util.find_spec` 自动挂载并删 `ActsGeometryConfig.py:23` `RuntimeError`。
- **验证 CTest**：`FaserActsGeometry_FaserActsGeometryBoundary_test_ctest`、`Reconstruction_ProdRecoPilotTracksRotated_ctest`、`NtupleDumper_NtupleFrameRoundtrip_test_ctest`。
- **目标 MR**：**MR A** (`3407af97`)。

---

### `BUG-02` `[Confirmed Bug | Med-High]`：`!529` `FASERMagneticFieldWrapper` 自由矢量 `B` 误用仿射 `*` 及空/非有限防护缺失

- **源码定位**：基线 `!529` (`da076044`) `FASERMagneticFieldWrapper.h:69,96,98`；最终修复在 **MR A** (`1991336e` C7) `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FASERMagneticFieldWrapper.h`。
- **数学/物理机制**：磁场 $\mathbf{B}$ 是自由矢量，刚体变换下按 $\mathbf{B}_A = T.\mathrm{linear}()\,\mathbf{B}_F$ 变换、梯度按 $R G R^\top$ 变换；原代码误用仿射 `*`、存在 `actsBField = actsBField *=` 双赋值笔误，且缺 `m_faserField == nullptr` 与 `allFinite()` 防护。
- **影响坐标系**：**Both**。
- **实证证据**：`FaserActsFrameTransforms_test.cxx` 使用各向异性线性合成 `FaserFieldMap` 与非对称非零 $3\times 3$ 梯度张量实测闭合。
- **最小修复**：改 `.linear() * geomodelBFieldVector`，删笔误，补 null 与 `allFinite()` 校验。
- **验证 CTest**：`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`（PASS）。
- **目标 MR**：**MR A** (`3407af97`)。

---

### `BUG-03` `[Confirmed Bug | Medium]`：`FaserActsTrackingGeometryTool::getGeometryContext` 无效 `ReadCondHandle` 继续解引用 UB

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `FaserActsTrackingGeometryTool.cxx:49–53`；最终修复在 **MR A** (`1991336e` C7)。
- **程序机制**：`if (!rch.isValid()) { ATH_MSG_ERROR(...); } return **rch;` 报错后仍直接解引用无效条件句柄导致 `SIGSEGV`。
- **影响坐标系**：**Both**。
- **最小修复**：在 `!rch.isValid()` 分支抛出 `std::runtime_error`。
- **验证 CTest**：`FaserActsGeometry_FaserActsGeometryBoundary_test_ctest`。
- **目标 MR**：**MR A** (`3407af97`)。

---

### `BUG-04` `[Confirmed Bug | High]`（**`R5` 深化**）：`FaserActsExtrapolationTool` `loopProtection` OFF `perp(mom)` vs ON `|p x bHat|` 与 `Constant` 场缺 `* 1_T`

- **源码定位**：基线 `master` (`43dc6000`) `FaserActsExtrapolationTool.cxx:99–108,142–144,215,265,333`；最终修复在 **MR A** (`f2d32cb3` C8) `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.cxx:131,192,236,294,313`（`shouldEnableLoopProtection` → `evaluateLoopProtection`）。
- **数学/物理与 `R5` 实测机制**：
  1. **`R5` OFF vs ON 判定差异**：`master` 4 处均调用 `Acts::VectorHelpers::perp(mom) < m_ptLoopers * 1_MeV`（Athena 24.0.41 实算 $\sqrt{p_x^2 + p_y^2}$，默认阈值 `300 MeV`）。前版 `MR A` 在 OFF 模式下也切至按 `+x_F` 计算的 $\|\mathbf{p} \times \hat{\mathbf{b}}\| = \sqrt{p_y^2 + p_z^2}$，实测 `110038_e780` 两条后向径迹初始动量使旧指标为 **`271.21` / `275.25 MeV` (`< 300`, `true`)**，新指标为 **`795,484.56` / `378,814.87 MeV` (`false`)**，违背 OFF 严格复刻 `master` 的契约。
  2. **ON 模式与常量场缺陷**：旋转系下 `perp(momActive)` 变成 $\sqrt{p_z^2 + p_y^2} \approx p_{\text{total}}$ 破坏物理回旋半径判据 $R = \|\mathbf{p} \times \hat{\mathbf{b}}\| / (|q|B)$；同时 `FieldMode == "Constant"` 漏乘 `Acts::UnitConstants::T`（放大 `3,336×`）且未左乘旋转矩阵。
- **影响坐标系**：**Both**。
- **实证证据**：[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json) 单事例回放 `110038_e780` 与 `100047_e1712`（fwd + bwd）：`base_a_off` 与 `b0_master_off` / `mrb0_prereq_off` 核心重建分支 **0 差异**（最大外推 ULP 差 `<= 8.88e-15`）；`FaserActsFrameTransforms_test` 实测覆盖 OFF `perp(mom)` 快速路径与 ON `|p x bHat|` 阈值边界。
- **最小修复**：`evaluateLoopProtection` 在 `!gctx.geometryRotation`（OFF）时精确走 `Acts::VectorHelpers::perp(momActive) < ptLoopers * 1_MeV` 快速路径，在 `gctx.geometryRotation`（ON）时采用物理 `momActive.cross(bHatActive).norm() < ptLoopers * 1_MeV`；常量场乘 `1_T` 并左乘旋转矩阵。
- **验证 CTest**：`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`、`NtupleDumper_NtupleFrameRoundtrip_test_ctest`。
- **目标 MR**：**MR A** (`3407af97`)。

---

### `BUG-05` `[Confirmed Bug | Medium]`：`FaserActsExtrapolationAlg` 旋转系侧向发射、退化 `PerigeeSurface` 与硬编码原点

- **源码定位**：基线 `master`/`!529` `FaserActsExtrapolationAlg.cxx:101–138`；最终修复在 **MR A** (`f2d32cb3` C8)。
- **机制**：旋转系沿 $+z_A$（物理 $-x_F$）侧向发射；`PerigeeSurface` 在 $\theta_F \to 0$ 奇异退化；硬编码输出原点 `(0,0,0)`。
- **最小修复**：用 `gctx.transformation()` 变换初动量与真实起点，以 `makeGeoModelPlaneSurface` 替代退化 `PerigeeSurface`。
- **验证 CTest**：`FaserActsGeometry_FaserActsGeometryBoundaryRotated_test_ctest`。
- **目标 MR**：**MR A** (`3407af97`)。

---

### `BUG-06` `[Confirmed Bug | Critical]`：`!529` `CKF2Config.py` 旋转系保留极区 `covPhi = 0.1089`（16 mm 双径迹深坑）

- **源码定位**：基线 `!529` (`da076044`) `CKF2Config.py:48,57`、`TI12CKF2Config.py:44,53`；最终修复在 **MR A** (`79fa5866` C9)。
- **数学/物理机制**：赤道旋转系（$\sin\theta_A \approx 1$）保留极区 `covPhi = 0.1089 rad²` 使弯曲面先验比实测 `IQR68 = 29.2 µrad` 宽 `1,132×`，在 `16 mm` 处引发 `-20.86 pp` (Data) / `-27.22 pp` (MC) 效率深坑。改为零调优各向同性 `sigma_phi = sigma_theta = 2.9e-4`（`covPhi = 8.41e-6 rad²`）消除 99% 深坑。
- **验证 CTest**：`Reconstruction_ProdRecoPilotTracksRotated_ctest`。
- **目标 MR**：**MR A** (`3407af97`)。

---

### `BUG-07` `[Confirmed Bug | Blocker]`（**Option II + `R2` 基底深度闭环**）：四种协方差参考面基底不统一、OFF 漂移与 `10,000×` 跨版本 xAOD POCA 崩塌

- **源码定位**：
  - 基线缺陷：`master` (`43dc6000`) & `!529` `CreateTrkTrackTool.cxx:66,99,113–130`、`KalmanFitterTool.cxx:213–243,419–474`、`PointOfClosestApproachSearchTool.cxx:183–209`；Athena 参考实现 `CurvilinearUVT.icc:7–20`。
  - 最终修复：**MR A** (`f2d32cb3` C8 + `3407af97` C10)：`ActsInterop/CurvilinearCovarianceTransforms.h:143,178,248`（`localPreservingActsToGeoModelCovariance`、`localPreservingGeoModelToActsCovariance`、`persistedSurfaceLocalToAthenaCurvilinearCovariance`）、`IFaserActsExtrapolationTool.h:44,52,143`（可选 `covarianceSurfaceTransform`）、`CreateTrkTrackTool.cxx`、`PointOfClosestApproachSearchTool.{h,cxx}`；**MR B1** (`9fdbf53c`) `KalmanFitterTool.cxx:1020`（`buildDirectTrkRefitSourceParameters`）。
- **精确数学与 `R2` 四方基底实证（[stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md) §1）**：
  1. **四处参考面基底对账（对前向径迹 $\mathbf{t} \approx +\hat{\mathbf{z}}_F$，$|t_z| \ge 0.99$）**：

| 源码位置 | 实际产生或假设的 `(loc0, loc1, normal)` 基底 | 与 Athena `CurvilinearUVT(+z_F)` 的差异 |
| --- | --- | --- |
| Athena `CurvilinearUVT.icc:7–20` | **`(-y_F, +x_F, +z_F)`**（$\mathbf{u} = \hat{\mathbf{x}}\times\mathbf{t}$） | 参考基准 |
| `CreateTrkTrackTool.cxx:30–85`（refit 后 95–99% 硅晶圆测量态） | **`±20 mrad` 围绕 `(+y_F, -x_F, +z_F)`**（`wafer_u ≈ (±0.0200, +0.9998, 0)`），包装在 `Trk::CurvilinearParameters` 中 | `loc0` 反号、`loc1` 反号、`±20 mrad` 立体倾角 |
| `CreateTrkTrackTool.cxx:94–109`（前向 CKF `fittedParams` 目标面态） | **`(+y_F, +x_F, -z_F)`**（`Acts::PlaneSurface(c, -z)`） | `loc0` 反号、法向反号 |
| `PointOfClosestApproachSearchTool.cxx:57–116`（默认旧路径） | **`(+y_F, -x_F, +z_F)`**（`Rz(+pi/2)`） | 匹配未倾斜硅片；忽略 `±20 mrad` 立体角；与 `fittedParams` `loc1` 反号 |
| `KalmanFitterTool.cxx:47–55,994–1025`（旧版 `MR B1` 直接 `Trk::Track*` refit） | 曾硬编码 **`(+y_F, +x_F, -z_F)`**（`makeTargetPlaneSurface`） | 对硅晶圆态翻转 `loc1` 符号并忽略 `±20 mrad` 立体倾角 |
| `IFaserActsExtrapolationTool::propagateToGeoModelPlane` | 无 `covarianceSurfaceTransform` 时按 **`(-y_F, +x_F, +z_F)`**（`CurvilinearUVT`）；设置 `covarianceSurfaceTransform` 时按源表面 `S` Option II 解释 | 显式区分两种输入契约，消除误用 |

  2. **真实 StoreGate 回读实证（`100047:39` OFF/ON 72 个状态，`independent_review.md` `R2`）**：ON 首态在 $z_F = 13.47\text{ mm}$ 处 `wafer_u = (-0.019999, 0.999800, 0)` 而 `Trk` 关联面 `u = (0, -0.999999, -0.001724)`；对存储位置块施加局部轴投影 $U = E_{\text{Trk}}^\top E_{\text{wafer}}$ 后，OFF `C00`: `2.833692e-4 → 1.885998e-4 mm²`，ON `C00`: `2.579906e-4 → 1.837234e-4 mm²`，证实局部基底不可静默互换。
  3. **Option II 为什么必须保留（防 OFF 漂移 & `10,000×` 跨版本 POCA 崩塌）**：在全局旋转 $T_S^{\text{active}} = R \cdot T_S^{\text{GeoModel}}$ 下，表面局域 $(\text{loc}_0, \text{loc}_1)$ 严格不变，Option II 保持左上 $2\times 2 = I_2$、仅对 $(\phi,\theta)$ 施加 $J_{\text{ang}}$ 并在 `!isRotated` 时逐位直通，避免了旧 Option I 引发的后向漂移（`4,562/4,590`）、P3 极区舍入放大（`11.9%`）与历史 `master` xAOD `10,000×` POCA 崩塌。
- **最小修复（Option II + `R2` 显式契约闭环）**：
  1. `CurvilinearCovarianceTransforms.h:248` 新增显式 **`persistedSurfaceLocalToAthenaCurvilinearCovariance`**；
  2. `IFaserActsExtrapolationTool.h:52,143` 新增可选 **`covarianceSurfaceTransform`**（非虚 inline，维持 v1.0 ABI）；
  3. `PointOfClosestApproachSearchTool.{h,cxx}` 新增 **`UseOriginSurfaceBasis`**（默认 `false` 保持历史兼容，开启时使用晶圆原面基底）；
  4. `MR B1` `KalmanFitterTool.cxx:1020` 新增 **`buildDirectTrkRefitSourceParameters`** 修复直接 `Trk::Track*` refit 倾斜晶圆面基底；
  5. 新增 `TrkTrackCovarianceTestAlg`、`PocaAndCovarianceBasis_test.cxx` 与 `test_trk_covariance_storegate_roundtrip.py` 提供真实非空 `5×5` 协方差 StoreGate 跨帧读回比对（**`P2-2` 精确范围**：对同一 xAOD 的 OFF/ON 读出在通过 SPD 检查且成功外推至 GeoModel `z = -500 mm` 的有效行间比对 `5×5` 与 `2×2`，归档各 3 条，`max |a-b|/max(1,|a|,|b|) <= 9.021e-16` / `1.776e-15`，不宣称其为写前 vs 写后绝对位置/动量误差测试）。
- **验证 CTest**：`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`、`FaserActsVertexing_PocaAndCovarianceBasis_test_ctest`、`FaserActsVertexing_TrkTrackCovarianceStoreGate_test_ctest`（全部 PASS）。
- **目标 MR**：**MR A** (`3407af97`) + **MR B1** (`9fdbf53c`，直接 `Trk` refit)。

---

### `BUG-08` `[Confirmed Bug | Critical]`：`PointOfClosestApproachSearchTool` 旋转损坏、MT 竞态、堆越界、SPD 检验与 `R2` 原面基底

- **源码定位**：基线 `master`/`!529` `PointOfClosestApproachSearchTool.cxx:33–48,99–113,184–207`；最终修复在 **MR A** (`f2d32cb3` C8) `PointOfClosestApproachSearchTool.h:67–68`、`PointOfClosestApproachSearchTool.cxx:80,163,309` 及 `CurvilinearCovarianceTransforms.h`（`isPositiveDefinite2x2`）。
- **机制与修复**：移除 4 个 `mutable` 成员消除 MT 竞态；修循环越界 `i + 1 < size()`；修 `cov(i,4)` 错缩；引入完整 `isPositiveDefinite2x2`（`covXX > 0 && covYY > 0 && det > 0`，拒绝 `[[1,2],[2,1]]`）并诚实文档化保留历史对角加权近似；新增 **`R2`** `UseOriginSurfaceBasis` 属性（默认 `false` 保持 `master` 兼容性，开启时按晶圆原面变换）。
- **验证 CTest**：`FaserActsVertexing_PocaAndCovarianceBasis_test_ctest`、`NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest`（`R6` 无 `/eos` `--hits-pair 0,12` 真双轨 POCA 闭环）。
- **目标 MR**：**MR A** (`3407af97`)。

---

### `BUG-09` `[Confirmed Bug | Critical]`：`!529` `NtupleDumperAlg` `FASERNU-05` PixelPreshower `// TODO` 与硬编码导航方向

- **源码定位**：基线 `!529` (`da076044`) `NtupleDumperAlg.cxx:2091–2156`；最终修复在 **MR A** (`f2d32cb3` C8) `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx`。
- **机制与修复**：全部 10 处平面外推与 2 处顶点动量外推替换为 `m_extrapolationTool->propagateToGeoModelPlane/Z(...)`（0 旋转分支），一次性修复 `FASERNU-05` PixelPreshower `// TODO` 与 4-st `VetoNu` 导航方向。
- **验证 CTest**：`NtupleDumper_NtupleFrameRoundtrip_test_ctest`、`NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest`。
- **目标 MR**：**MR A** (`3407af97`)。

---

### `BUG-10` `[Confirmed Bug | Blocker]`：接口 vtable ABI 破坏、未适配编译包无旋转护栏与辅助卫生缺陷

- **源码定位**：最终修复在 **MR A** (`1991336e` C7 + `f2d32cb3` C8)：`IFaserActsExtrapolationTool.h:70`（Option 4C 非虚 inline 外观，维持 `v1.0` ABI 含可选 `covarianceSurfaceTransform`）、`IFaserActsTrackingGeometrySvc.h:25,50`（Option 4B 尾槽 `[5]` 升级 `v1.1`）、9 个 `FaserActsPatternRecognition` / `TrackFinders` 工具 `initialize()` `ATH_MSG_FATAL` 守卫、`FaserActsAlignmentCondAlg` 智能指针所有权修复、`TruthBasedInitialParameterTool` 死 diff 归零。
- **验证 CTest**：`mra_v2` 全套 **`16/16` CTest PASS**。
- **目标 MR**：**MR A** (`3407af97`)。

---

## §2 材料图与被动几何缺陷（`MR A` `3407af97`、`MR C1` `8c44ff7f`、`MR C2` `29849731`）

### `BUG-11` `[Confirmed Bug | Blocker]`（**`R4` + `P1-2` 深化 + `P1-4`/`§2` 实证**）：`!529` 未旋转材料图 + `P1-2` 精确 GID 跳过横向中心检验 + `FASERNU-05` 被动撞主动晶圆 + `FASERNU-04` 4 个错位被动图 + 零厚度主动硅面漏检 + `FASER-01` 错站 + `FASER-TB01` SIGSEGV

- **源码定位**：
  - 基线缺陷：`master`/`!529` `FaserActsTrackingGeometrySvc.cxx:88–96`、`FaserActsLayerBuilder.cxx:129,259`；前版 `MR A` `TransformingJsonMaterialDecorator.h:147–156,186–192` & `FaserActsTrackingGeometrySvc.cxx:148–198`。
  - 最终修复：**MR A** (`1991336e` C7 + `3407af97` C10) `TransformingJsonMaterialDecorator.h:28,127,146–299`（统一 `isValidCenteredSiliconMeta`）、`FaserActsTrackingGeometrySvc.cxx:107,154–234`、`FaserActsFrameTransforms_test.cxx:681–770`（`Case N1..N5`）、`FaserActsGeometryBoundary_test.py:199–256`（`R4 neg3`）；**MR B0** (`432aae34`) `FaserActsLayerBuilder.cxx:54–59,195`。
- **数学/物理与 `R4` + `P1-2` 深化机制**：
  1. `!529` 旋转系加载未旋转图致 `110051` 左尾 `10.543% → 34.151%`；`FASERNU-05` 旧 GID 仅命中 `3/12`；`FASER-01` 发生 `-1200 mm` 错站碰撞；`FASER-TB01` (`nStations=1`) 空指针 `SIGSEGV`。
  2. **`P1-2` 精确 GID 路径跳过材料图横向中心检验（Round 3 发现并闭环）**：前版 `TransformingJsonMaterialDecorator.h` 在判断地图横向中心前写入 `m_approach1ZByGid`，且精确 GID 分支仅检查实体表面中心和 `z`，未要求材料图中心满足 `|x|,|y| <= 1 mm`，缺失元数据时也直接放行。将 CVMFS 原图 `vol=25|lay=2|apr=1` 的 `binUtility.transform.translation[0]` 平移 `+250 mm` 后，前版仍以 `12/12` 初始化成功，但在同一点 `(17.23, -12.34, 7.3575) mm` 将 `local x` 从 `17.23` 错移至 `-232.77 mm`、`bin` 从 `(34,54)` 错至 `(0,54)`、查表 `t/X0` 从 **`0.0261599`** 飙升至 **`6.11963`**。
  3. **`R4` 跨几何被动撞主动硅晶圆**：`FASERNU-05` 中 `vol=26|lay=2|sen=1`（真实硅晶圆位于 $z_F = 18.33\text{ mm}$）与 `vol=28|lay=2|sen=1`（$z_F = 1208.33\text{ mm}$）撞上 `FASERNU-04` 偶极子被动条目；`R4` 硬拦截全部 `sensitive != 0` 主动晶圆挂接。
  4. **`R4` 错位被动地图（`FASERNU-04` `vol=4,7,8,10`）**：`material-maps-alma9.json` 在 `FASERNU-04` 上存在 4 个全零被动条目严重偏离几何面位置（`vol=4` `dz = -21 mm`, `vol=7` `dz = -169 mm`, `vol=8` `dz = -193 mm`, `vol=10` `dz = -1604 mm`），在旧版挂接后为 4-station 径迹制造 4 次伪 Navigator 步长截断。
  5. **`R4` 零厚度主动硅面静默放行**：前版仅检 `surfaceMaterial() != nullptr`，清零 Station 1 `approach==1` 仍初始化成功；现由 `auditSurfaceMaterial` 强制 `positiveBins > 0` 并 `ATH_MSG_FATAL`。
- **影响坐标系**：**Both**。
- **冻结实证证据**：
  - **`P1-2` 实时 fail-closed 实证（[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json) & [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt) §3）**：对 `+250.0 mm` x-偏移 `vol=25|lay=2|apr=1` 坏图，live `mra_v2` (`3407af97`, `FASERNU-04 ON OFLCOND-FASER-06`) 返回 **`rc=1`**（`ERROR Active silicon approach==1 surface in Station_1 (vol=25|lay=2|apr=1) is undecorated after material loading.` + `FATAL Active silicon material coverage audit failed: valid positive 11/12 approach==1 planes`），`mrc1_mapping` (`8c44ff7f`) 返回 **`rc=1`**（`exceeds transverse centering tolerance (1.0 mm): GeoModel (x, y) = (250.000, 0.000) mm`）。
  - [material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)（`18/18` PASS）与 [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt) §1–§2（全部负例与晶圆阻断探针 `100%` PASS）。
  - **`P1-4` 全量 4,500 事例对齐材料图 `0.0` 证明（`phase_f_v4_aligned_mat`，[phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)）**：仅从 CVMFS JSON 移除上述 4 个全零被动条目运行 `B0_prereq_aligned_mat`（7 分片 = `4,000` 4-st MC + `500` Run 015849 实数据），**`B4 vs B0_prereq_aligned_mat`** 全 4 组（`fwd 3,108`、`bwd 3,219`、`merge 3,309`、实数据 `69` fwd / `77` merge）严格满足 **`n_gained=0, n_lost=0, n_charge_flips=0, common_max_abs_rel_dp=0.0, max_abs_dx0/dy0/dz0=0.0, n_extrap_mask_diffs=0, poca_drifted=0`**（MC `max_abs_extrap_mm <= 1.14e-13 mm`），100% 证实 `B4 vs B0_prereq` 4-st OFF 变化全源于剔除该 4 个错位全零被动条目。
  - **`§2` 默认材料对比 `B4 vs B0_prereq` 4-station 尾部与 `st0==0` 精确表（`4,000` 事例，purity `>= 0.70`，三方向共享输入不可相加）**：

| 方向 | 共同匹配 | 新增 / 丢失 | 中位 `\|Δp/p\|` | 最大 `\|Δp/p\|` | `> 1%` / `> 10%` | 电荷正确性改善 / 恶化 | `st0 == 0` 中 `p0` 改变数（fiducial） |
| :-: | --: | :-: | --: | --: | :-: | :-: | :-: |
| `fwd` | `3,108` | `0 / 1` | `9.51×10⁻⁸` | `65.59%` | **`6 / 4`** | **`0 / 0`** | **`0 / 259`**（`224` fiducial，`max=0.0`） |
| `bwd` | `3,219` | `0 / 0` | `8.57×10⁻⁸` | `86.97%` | **`10 / 5`** | **`1 / 1`** | **`3 / 160`**（`122` fiducial，`max=2.88×10⁻⁴`） |
| `merge` | `3,309` | `0 / 0` | `9.45×10⁻⁸` | `86.97%` | **`9 / 5`** | **`0 / 1`** | **`1 / 66`**（`49` fiducial，`max=2.95×10⁻⁵`） |

- **最小修复（`R4` + `P1-2` 统一精确 GID Option 2B-Slim）**：
  1. `TransformingJsonMaterialDecorator.h`：(a) 统一精确 GID 与 fallback 硅面校验 **`isValidCenteredSiliconMeta`**（`|x|,|y| <= 1.0 mm`, `|dz| <= 5.0 mm`, `!hasPolarBinning`, `PlaneSurface`, 缺失 binned 元数据时仅显式接受 `HomogeneousSurfaceMaterial`、拒绝 `ProtoSurfaceMaterial`）；(b) **硬拦截**一切 `sensitive != 0` 主动晶圆挂接；(c) 对被动面强制 `isDiscSurface == meta.hasPolarBinning` 与 3D `<= 10.0 mm` 容差；(d) 解析 JSON 遇重复 GID 抛异常。
  2. `FaserActsTrackingGeometrySvc.cxx:154–234`：`auditSurfaceMaterial` 强制校验每个主动硅面 `approach==1` 全部 slab 有限非负且 `positiveBins > 0`，任一失败即 **`ATH_MSG_FATAL`**。
  3. `FaserActsLayerBuilder.cxx`（**MR B0**）：`FASER-TB01` `nStations` 与 `siDetElement != nullptr` 防护。
- **验证 CTest**：`FaserActsGeometry_FaserActsGeometryMultiEpochMaterial_test_ctest`（含 `R4 neg3`）、`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`（含 `Case N1..N5`）。
- **目标 MR**：**MR A** (`3407af97`) + **MR B0** (`432aae34`)。

---

### `BUG-12` `[Confirmed Bug | Blocker]`（**`R4` 校验器加固**）：`MR C1` 材料映射流水线损坏与校验器漏检

- **源码定位**：最终修复在 **MR C1** (`8c44ff7f`)：`MaterialMapJsonNormalization.h`、`FaserActsMaterialJsonWriterTool.{h,cxx}`、`ActsGeometryConfig.py`、`FaserActsMaterialMapping_jobOptions.py`、`FaserActsWriteTrackingGeometryConfig{,New}.py`、`FaserActsMaterialMapping.cxx`、`FaserActsMaterialTrackWriterSvc.cxx`、`scripts/validate_or_rotate_material_map.py:33,114–137,224–295`。
- **机制与 `R4` 加固**：除修复 ACTS `v32.0.2` 列主序 JSON 与 `"rotation": null`、配置 `M-4` 断链、World 内界 `±3990.0 mm` 投影与互斥线程安全写盘外，Round 2/3 对 `validate_or_rotate_material_map.py` 补齐 7 类硬拦截（[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt) 实测 **7/7 负例（含 `P1-2` `+250 mm` x-偏移）返回 `rc=1` + 1/1 opt-in 返回 `rc=0` + CVMFS 正例 `rc=0` `86,024` positive bins**）：
  1. 零正厚度主动硅面（`positive_bins == 0`）；
  2. 缺失主动硅面（`--expected-surfaces`）；
  3. 重复 JSON 键 / 重复 surface GID；
  4. 正厚度 slab 携带非正 `Ar` / `Z`（或非法 5 元材料矢量）；
  5. 非零 `sensitive != 0` 跨几何撞晶圆风险（默认拒绝，仅专用研究传 `--allow-sensitive-material` 放行）。
- **验证 CTest**：`FaserActsGeometry_MaterialMapMapping_test_ctest`、`FaserActsGeometry_MaterialMappingConfigs_test_ctest`、`FaserActsGeometry_MaterialMapValidator_test_ctest`（`mrc1_mapping` **`20/20` PASS**）。
- **目标 MR**：**MR C1** (`8c44ff7f`)。

---

### `BUG-13` `[Confirmed Bug | Blocker]`：`MR C2` 被动闪烁体重叠、Veto Y 半长笔误、Station 0 `+5.0 mm` 物理材料面偏移与 `CuboidVolumeBuilder` 双重释放

- **源码定位**：最终修复在 **MR C2** (`29849731`) `FaserActsLayerBuilder.cxx:59–104,183–221,332–425`、`CuboidVolumeBuilder.{h,cxx}`。
- **机制与实测**：切分重合被动闪烁体消 200 处重叠、修正 `getYHalfLength()`、以 4-approach-surface `GenericApproachDescriptor` 容纳 Run 15000 `±7 mm` 包络同时把 St0 `approach==1` 精确锚定在 `-1883.11 / -1851.61 / -1820.11 mm`（[material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv) 8/8 `mrc2_geometry` PASS）、改为 `std::vector<std::shared_ptr<const Acts::Surface>> approachSurfaces` 消除 double-free。
- **几何近似边界（`§4`，见 `LAT-04`）**：`FaserActsLayerBuilder.cxx:59–104` 的 `splitCoincidentScintChildren` 将重合子体沿 `z` 均分属于几何近似，须在合入宣称物理等价前补充专用 Geantino / 集成 $X_0$ 验证。
- **验证 CTest**：`mrc2_geometry` **`17/17` PASS**。
- **目标 MR**：**MR C2** (`29849731`)。

---

## §3 CLI、低命中纯度/分支同步、Layer-1 Writer 安全与诊断写出器缺陷（`MR B0` `432aae34`、`MR A` `3407af97` & `MR B3` `77782ba2`）

### `BUG-14` `[Confirmed Bug | Blocker]`（**含 `§4` 精确归属**）：原生 CLI 崩溃、`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护、CKF2 `iseed`/互斥 Refit 计数与 `Overlay/SelectRDOAlg` 空指针

- **源码定位**：最终修复在 **MR B0** (`432aae34`)：`faser_reco.py:209–211`、`faser_ntuple_maker.py:160–162,228–230,371–381,408`、`CKF2.{h,cxx}`、`OverlayRDOAlg.cxx`、`SelectRDOAlg.cxx`。
- **机制与 `§4` 修复**：
  1. `faser_reco.py:211` `{args.config}` → `{args.cond}`；
  2. `faser_ntuple_maker.py:408` 移去已删 `DoOverflowFilter` 并打弃用告警；L371–381 修正 4-st `merge` 键名并透传 `**merge_kwargs`；**`§4`** L160/L225（修复后 L161/L229）补全 `f"Found no files for {args.path}!"` 与空目录保护（消除打印字面 `{args.path}`）；
  3. **`§4` 精确归属**：`CKF2.cxx` 已在 `MR B0` 设 `seedNumber(track) = static_cast<unsigned int>(iseed)`、`NaN`-safe 排序及 4 项互斥 refit 计数器（`not_attempted + succeeded + fallback_ckf + no_output == selected`, `failed = fallback_ckf + no_output`）；
  4. `OverlayRDOAlg`/`SelectRDOAlg` 改多态 `clone()` 并补空指针守卫。
- **验证 CTest**：`NtupleDumper_FaserNtupleMakerCLI_test_ctest`（`mrb0_prereq` **`9/9` PASS**）。
- **目标 MR**：**MR B0** (`432aae34`)。

---

### `BUG-15` `[Confirmed Bug | High]`：`MeasurementCalibratorAdapter` 悬垂引用 UB + `KalmanFitterTool` 判空前解引用与 `sourceLink` Use-After-Move (`H-1`)

- **源码定位**：最终修复在 **MR B0** (`432aae34`) `ActsInterop/Measurement.h:92`、`KalmanFitterTool.cxx:331–415`。
- **机制与修复**：`MeasurementCalibrator` 改按值持有；3 处 `getMeasurementsFromTrack` 将 `prepRawData()` 移入 `if (clusterOnTrack)` 并消除 move 后复用。
- **验证 CTest**：`Reconstruction_ProdRecoPilotTracks_ctest`、`FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest`。
- **目标 MR**：**MR B0** (`432aae34`)。

---

### `BUG-28` `[Confirmed Bug | Blocker]`（**Round 2 `R1` + Round 3 `P1-1` 独立 `MR A` 彻底闭环**）：`CreateTrkTrackTool` `<5`-hit `nDoF` 下溢 + `NtupleDumperAlg` `nDoF + 5` 纯度分母、`chi2 / 0` 与筛选前 `m_hitSet`/`m_nMeasurements` 错位

- **源码定位**：
  - 基线缺陷：`master` (`43dc6000`) `CreateTrkTrackTool.cxx:99`、`NtupleDumperAlg.cxx:1756–1764,1814–1819,1871–1872`；Round-2 独立 `MR A` (`e6134c62`) `NtupleDumperAlg.cxx:1752–1760,1810–1815,1867–1868`（曾漏带 R1 修复）。
  - 最终修复：**MR B0** (`432aae34`) **与完全独立的 MR A** (`f2d32cb3` C8 + `3407af97` C10)：两分支均原生携带**逐字节一致**的 `CreateTrkTrackTool.cxx:99–102`、`NtupleDumperAlg.cxx:1745–1895`、`NtupleDumperLowHitTestProducerAlg.{h,cxx}`、`NtupleDumperTestComponents_entries.cxx` 与 `test_low_hit_purity_and_branch_sync.py`，且 `MR A` 在 `PhysicsAnalysis/NtupleDumper/CMakeLists.txt` 中加入 **`if(NOT TARGET NtupleDumperTestComponents)`** 守卫实现与 `MR B0` **0 冲突合并**（`B0 x A -> BASE_A 739978fe`）。
- **数学与程序机制（[stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md) §2 & [stage21 independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md) `P1-1`）**：
  1. **无符号下溢**：`master` `CreateTrkTrackTool.cxx:99` 对 `size_t` 执行 `track.nMeasurements() - 5`，当 `< 5` hits（`3` 或 `4` hits）时下溢成 `INT_MIN`（`-2147483648`），绕过 `chi2/ndof < 25` 过滤并使 `t_truthHitRatio` 变为 `~ -1e-9`。
  2. **`nDoF + 5` 反推分母失效 & `chi2 / 0`**：Round-2 独立 `MR A` (`e6134c62`) 仅在 `CreateTrkTrackTool` 将 `nDoF` 钳位至 `0`，未把 `NtupleDumperAlg.cxx` R1 修复带入独立 `MR A`，导致独立 `MR A` 仍用 `m_DoF.back() + 5` 作分母（将 `3/4 = 0.75` 错算为 `3/5 = 0.60`，跨过 `0.70` 匹配阈值；`1/3` 错算为 `0.20`）并在筛选前写入 `m_hitSet`/`m_nMeasurements`。
  3. **筛选前 `push_back` 分支错位**：`NtupleDumperAlg.cxx:1756–1764` 在 `stationMap` 三站筛选与 `upstream/downstreamParameters == nullptr` 筛选**之前**即向 `m_hitSet` 和 `m_nMeasurements` 追加元素，导致整棵 TTree 两个向量长度长于其余 `Track_*` 分支。
- **影响坐标系**：**Both**。
- **冻结实测与独立 `MR A` 回放证据**：
  - **Phase F-v4 全量 `310/310` 分片扫描（[phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)）**：未修复基线 **`B0`** 存在 **`5,169` 个分支错位事例**（`fwd 2,591 / bwd 2,053 / merge 525`，多余 `5,439` 条，且含 `7` 条 `nDoF < 0`）、**`B1`**（`!529`）存在 **`5,574` 个分支错位事例**（合计 `10,743`）；在全部 **12 个修复臂**（`B0_prereq`, `B1_ift`, `B4`, `B5`, `B6`, `B7`, `B8`, `B8_def`, `B8_tan`, `B8_tancov`, `B8_smooth`, `B0_prereq_aligned_mat`，共 `427,196` 条轨迹）中，分支错位事例与 `nDoF < 0` 全部降至 **`0`**！
  - **Round-3 独立 `MR A` (`3407af97`, `mra_v2`) 实时回放（[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)）与定向回放（[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)）**：
    - `110038_f00` `entry=780` (`eventID=281`, bwd cand `2`, `4` hits, `bc=2`)：`B0` 输出 `nDoF = -2147483648`, `t_truthHitRatio = -1.397e-9`（旧独立 `MR A` 错算 `0.60`）→ **独立 `MR A` (`3407af97`) OFF** 与 `MR B0`/`BASE_A` 均精确输出 **`nDoF = 0.0`, `t_truthHitRatio = 0.75` (`3/4`)**；
    - `100047` `entry=1712` (`eventID=1712`, bwd cand `0`, `3` hits, `bc=10001`)：`B0` 输出 `nDoF = -2147483648`（旧独立 `MR A` 错算 `0.20` 且 `fwd` `nMeasurements=[8]` 错位）→ **独立 `MR A` (`3407af97`) OFF & ON** 均精确输出 **`nDoF = 0.0`, `t_truthHitRatio = 0.333333...` (`1/3`)** 且 `fwd` 分支长度 **`0 == 0`**，全部 `59` 个 `Track_*` 与 `43` 个 `t_*` 向量分支错位均为 **`0`**。
- **最小修复**：
  1. `CreateTrkTrackTool.cxx:99–102`：`(track.nMeasurements() > 5u) ? static_cast<int>(track.nMeasurements() - 5u) : 0`；
  2. `NtupleDumperAlg.cxx:1745–1895`：按 `TrackTruthMatchingTool` 定义计数有效 `Tracker::FaserSCT_ClusterOnTrack` 为 `nSctMeasurements`；仅在通过 `stationMap`、空参数及 `nSctMeasurements > 0` 全部筛选后同步 `push_back` `m_hitSet`/`m_nMeasurements`；保护 `m_DoF.back() > 0` 防除零，并以 `nSctMeasurements` 替代 `m_DoF.back() + 5` 作为 `m_minHits` 与 `m_t_truthHitRatio` 分母；
  3. 同步纳入独立 `MR A`（配合 `if(NOT TARGET NtupleDumperTestComponents)`），彻底解除 `MR A` 对 `MR B0` 的合并顺序依赖。
- **验证 CTest**：`NtupleDumper_NtupleDumper_LowHitPurityAndBranchSync_test_ctest`（在 `mrb0_prereq` `9/9`、**独立 `mra_v2` `16/16`** 与 `base_a` `17/17` 上均独立 PASS）。
- **目标 MR**：**MR B0** (`432aae34`) **与独立 MR A** (`3407af97`，互不依赖，可按任意顺序合入)。

---

### `BUG-16` / `BUG-17` / `BUG-18` `[Confirmed Bug | Blocker]`（**`R3` Layer-1 最小安全守卫前移至 `MR B0` + `MR A`**，完整修复归 `MR B3` `77782ba2`）

- **Round 2 `R3` Layer-1 缺口与闭环**：前版把全部诊断写出器保护推迟到 `MR B3`，导致单独合入 Layer 1（`MR B0` / `MR A`）并开启诊断时仍可进入 3 处致命崩溃/错行路径：
  1. **`BUG-16` (`RootSeedWriteTool.cxx`)**：仅在 `isMC` 赋值 `simData` 却在有 cluster 时无条件解引用 `*simData` 崩溃，且 MC 缺失 `SiHit` 仅告警后继续遍历无效句柄；
  2. **`BUG-17` (`RootTrajectorySummaryWriterTool.cxx:402,544`)**：L402 实数据空 `*simData` 解引用段错误（**在 `b1_ift` 控制分支实测 `!529` 现场触发 SIGSEGV**），且 L544 `if (!truthParameters) continue;` 在真值外推失败时跳过剩余分支填充破坏并行向量等长；
  3. **`BUG-18` (`RootTrajectoryStatesWriterTool.cxx`)**：实数据空 `simData`、无效 `SiHit` 及空 `cluster` 指针解引用崩溃。
- **Layer-1 最小安全守卫（前移至 `MR B0` `432aae34` + `MR A` `f2d32cb3` 同步）**：对上述 3 个写出器前移 `isMC && simData != nullptr`、`siHitCollection.isValid()`、空 `cluster` 判空与 `SummaryWriter` 外推失败填哨兵不提前 `continue`，保证 Layer 1 独立运行时安全可控且分支等长，由新增 CTest **`Reconstruction_WriterLayer1Safety_test_ctest`**（`test_writer_layer1_safety.py`，覆盖实数据有 cluster、MC 缺 `SiHit`、真值外推失败）在 `MR B0`、`MR A` 与 `BASE_A` 上全部验证 PASS。
- **Layer-2 完整语义修复（`MR B3` `77782ba2`，`21/21` CTest PASS）**：
  - **`BUG-16` (`RootSeedWriteTool`)**：按 `useMCKeys` 条件初始化 MC handles、修 `clusters[i]` 越界（`B3-2`）、补 `m_t_p/pT.clear()`（`W-1`）、判空 `production_vertex()`（`W-2`）、改整型哨兵 `-1`（`B3-4`）、GeoModel 帧 `pT`/`eta` 与 `TruthExtrapolationHelpers.h`；
  - **`BUG-17` (`RootTrajectorySummaryWriterTool`)**：修 `--noIFT` `identifierMap->at()` 异常（`B3-1`）、`m_t_charge` `NaN→int` UB（`B3-3`）、`hasProjector() && hasCalibrated()`（`B3-5`）、GeoModel 帧统一坐标与 `pT`/`eta`；
  - **`BUG-18` (`RootTrajectoryStatesWriterTool`)**：修 `rMax_fit[3]` 栈溢出、删重复 `new TTree`、修 `q/p` (`1000×`) 与 `c*t` (`299.79×`) 单位、修 `siHitMap.count()`（`W-5`）、`TrajectoryStateHelpers.h` `Eigen::LDLT` SPD `eUnbiased` 及 GeoModel 帧 `pT`/`m_eta`。
- **验证 CTest**：`Reconstruction_WriterLayer1Safety_test_ctest`（Layer 1）、`FaserActsKalmanFilter_RootSummaryAndSeedWriter_test_ctest`、`RootWriterTools_RootTrajectoryStatesWriter_test_ctest`（Layer 2）。

---

### `BUG-19` `[Confirmed Bug | Major]` & `BUG-19b` `[Convention Defect | Medium]`：`RootAlignmentDerivativesWriterTool` 越界穿透、180° 翻转模块被丢弃与 `par_qop` 命名约定

- **源码定位**：最终修复在 **MR B3** (`77782ba2`) `RootAlignmentDerivativesWriterTool.cxx`、`WriterDiagnosticHelpers.h`（旋转护栏在 **MR A** `79fa5866`）。
- **机制与修复**：消除循环内 `save = true` 重置、拦截 `NaN` 与 `-9999.`/`-99999.` 哨兵、对称 `|deri_x_x| <= 3.0` 接纳 180° 翻转硅模块（`B3-7`）、保护 `sqrt` 并后移 `trackid++`；保留并文档化 `BUG-19b` `*_par_qop` 实算 $\partial/\partial(p/q)$（`mm/GeV`）。
- **验证 CTest**：`FaserActsKalmanFilter_RootAlignmentDerivatives_test_ctest`（PASS）。
- **目标 MR**：**MR B3** (`77782ba2`)。

---

### `BUG-20` `[Confirmed Bug | Major]`：`TruthPDGHelpers.h` ACTS `v32.0.2` `findParticleData` 恒空 + 暗光子 `PDG=32` 错映带电 `muon()` 与核碎片 `q=0`

- **源码定位**：最终修复在 **MR B3** (`77782ba2`) `Tracking/Acts/TrackingTruthUtils/TrackingTruthUtils/TruthPDGHelpers.h`。
- **机制与修复**：委托 Athena `MC::charge3(pdgId) / 3.0` 与 `Acts::findMass(absPdg)` + `Acts::AnyCharge`，精准处理暗光子 `PDG=32`、$J/\psi$、核碎片（$\alpha$, $^{12}\text{C}$, $^{184}\text{W}$）、重子及 `0`/`INT_MIN`。
- **验证 CTest**：`TrackingTruthUtils_TruthPDGHelpers_test_ctest`（PASS）。
- **目标 MR**：**MR B3** (`77782ba2`)。

---

## §4 种子生成与 CKF2 寻迹缺陷（`MR B0` `432aae34` & `MR B2` `d2f268ae`）

### `BUG-21` `[Confirmed Bug | Blocker]`：`CKF2` `unsigned nSeed` 恒 `0` + `MinNumberMeasurements` 接线（保留 `<= 12` 嵌合鬼径迹剪枝）+ `NaN` 排序与死 `m_fitter`

- **源码定位**：**MR B0** (`432aae34`) `CKF2.cxx`（`seedNumber(track) = static_cast<unsigned int>(iseed)`, `NaN`-safe 排序）；**MR B2** (`d2f268ae`) `CKF2.cxx`、`CircleFitTrackSeedHelpers.h`（接线 `MinNumberMeasurements` 默认 `12` 并保持 `<= minSecondaryMeasurements` 剔除 3-station `6+6=12` 嵌合鬼径迹，同时无条件保留 `allTracks.front()` 兼容 2-station / Pilot Data；删死 `m_fitter`）。
- **验证 CTest**：`FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest`（含 `testSecondaryTrackPruningB21`，`mrb_seeding_v2` **`22/22` PASS**）。
- **目标 MR**：**MR B0** (`432aae34`) + **MR B2** (`d2f268ae`)。

---

### `BUG-22` `[Confirmed Bug | Critical]`：`CircleFitTrackSeedTool` MT 竞态、去重死循环、共线 `NaN` 排序、$O(N^2)$ 嵌套循环、过早降站回退与负先验未拦截

- **源码定位**：最终修复在 **MR B2** (`d2f268ae`) `CircleFitTrackSeedTool.{h,cxx}`、`CircleFitTrackSeedHelpers.h`、`CircleFit.cxx`、`LinearFit.h`。
- **机制与修复**：移除静态 `s_indexMap`/`s_spacePointMap` 消除 4 线程 AthenaMT `SIGSEGV`；`selectNonOverlappingSeeds` 无条件 `pop_front()`；2-pass 中心化 Taubin + 20 TeV 直线回退消 `110051` 750 条 `NaN`；`Segment` $O(N^2)$ 外移并判空（`B2-2`）；`go()` 仅压入 `isValid` 种子后再降站回退（`B2-C2`）；后移 `Measurements.push_back` 至 `maskedLayers` 后（`B2-3`）；校验 `m_cov* > 0` 与 `m_std_cluster > 0`。
- **验证 CTest**：`FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest`（PASS）。
- **目标 MR**：**MR B2** (`d2f268ae`)。

---

## §5 卡尔曼拟合器、Refit、协方差缺陷与单因素归因（`MR B1` `9fdbf53c`）

### `BUG-23` `[Confirmed Bug | Critical]`（**含 `R2` 倾斜晶圆直接 `Trk` Refit 修复**）：`KalmanFitterTool` 双重仅对角膨胀、未输运 `-10 mm` 平面、`B1-1`/`B1-2` 与直接 `Trk::Track*` 倾斜晶圆基底修复

- **源码定位**：最终修复在 **MR B1** (`9fdbf53c`) `KalmanFitterTool.{h,cxx}`（L1020 `buildDirectTrkRefitSourceParameters`）、`KalmanFitterHelpers.h`、`CKF2Config.py`。
- **机制与 Round 2 `R2` 修复**：
  1. 双重 `10×` 仅对角膨胀（`F2`）、未输运 `-10 mm` 与缺 IFT 钳位（`F4a`/`F4b`）、`B1-1` `loc0` 反转、`B1-2` 钳位 `inputVector` 失配全部修复；按 Phase F-v2 Part 1 单因素归因门控 `FullMatrixSeedInflation = rotate_acts`、`RefitTransportMode = 2 if rotate_acts else 0`。
  2. **`R2` 直接 `Trk::Track*` Refit 倾斜硅晶圆面修复（`KalmanFitterTool.cxx:1020`）**：旧版 `getParametersFromTrackTransport` 将读入的 `Trk::Track` 首态一律挂在 `makeTargetPlane`（`(+y_F, +x_F, -z_F)`）上，当首态为硅晶圆测量态（后向 CKF 或已 refit xAOD，`±20 mrad` 围绕 `(+y_F, -x_F, +z_F)`）时翻转 `loc1` 符号并忽略 `±20 mrad` 立体角。`MR B1` (`9fdbf53c`) 引入 `FaserActsKalman::buildDirectTrkRefitSourceParameters`，自动检测并构造匹配的倾斜硅晶圆源表面再执行真空磁场输运。
- **验证 CTest**：`FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest`（`mra_plus_mrb_v2` **`23/23` PASS**）。
- **目标 MR**：**MR B1** (`9fdbf53c`)。

---

### `BUG-24` `[Confirmed Bug | High]`：`CKF2Config.py` / `TI12CKF2Config.py` `covLoc0` 与 `covLoc1` 写反 (`F3`)

- **源码定位**：最终实现在 **MR B1** (`9fdbf53c`)：`CKF2Config.py`、`TI12CKF2Config.py` 实施 `rotate_acts` 门控 `covLoc0/1` 修正（ON: `(0.0361, 81.0) mm²`, OFF 保留 `master` `(81.0, 0.0361) mm²`）；未旋转专用 `CKF2Alignment.py` 与 `FaserActsKalmanFilterConfig.py` 保留 `master` OFF-mode 先验并注释限定范围。
- **验证 CTest**：`FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest`（PASS）。
- **目标 MR**：**MR B1** (`9fdbf53c`)。

---

### `BUG-25` `[Confirmed Bug | Critical]`：`!530` `removeIFTClusters` `z < -2000` 100% 失效 (`F5`) + 预更新 `state.chi2() == 0` 死代码 (`F6`) + `B1-6` 无偏残差污染

- **源码定位**：最终修复在 **MR B1** (`9fdbf53c`) `TrackFitterFunction.h`、`KalmanFitterTool.cxx`（`UseStationIdForIFT=true`、`UsePreUpdateInnovationChi2=true` 双帧常开，`B1-6` 无偏残差放开 cut 并核对 `isExplicitlyExcludedCluster`）。
- **验证 CTest**：`FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest`（PASS）。
- **目标 MR**：**MR B1** (`9fdbf53c`)。

---

### §5.1 Phase F-v2 Part 1（`192/192` 分片）`MR B1` 单因素归因摘要（`F2`–`F6`，OFF vs ON）

数据来源：冻结档案 `phase_f_v2_part1/report/phase_f_summary.json`（注：16 臂中 `F5` 常开，OFF 单因素覆盖 `F2/F3/F4a/F4b/F6` 与 `noF2`，ON 覆盖 `onlyF2/onlyF3/noF3/FullB1`；该数据支持按旋转状态门控 `F2/F3/F4b`，但不替代未单列的所有 ON 独立交互项）：

| 臂名（相对基线变更） | 3-st 前向效 / $\sigma(\Delta p/p)$ / $\sigma(\Delta t_x)$ | 4-st 前向效 / 后向效 / $\ge 1\text{ TeV}$ 错号 | P3 效 / 有效 POCA（$\Delta$） | P4 Overlay `c2R`（$\Delta$） / `small_dY0` | Refit 失败 / `ERROR` / `WARNING` |
| --- | --- | --- | --- | --- | --- |
| **`OFF_Base`**（基线 `BASE_A` OFF） | `93.810%` / `0.0959` / **`0.609 mrad`** | `89.353%` / `93.813%` / `6/213 (2.82%)` | `75.683%` / **`71.200%`** (`1,424`) | **`91.613%`** (`101,576`) / `85.665%` | `0` / `1,471` / `25,055` |
| **`OFF_onlyF2`**（仅开全矩阵 `cov*=10`） | `93.673%` / `0.0722` / **`0.761 mrad`** | `89.784%` / `94.245%` / `4/213 (1.88%)` | `75.529%` / **`58.700%` (`-12.500 pp`)** | **`89.333%` (`-2.280 pp`)** / `81.935%` | `0` / `1,468` / `25,055` |
| **`OFF_onlyF3`**（仅修 `covLoc0/1`） | `93.810%` / `0.0938` / `0.638 mrad` | `89.784%` / `93.237%` / `5/210 (2.38%)` | `75.836%` / `70.450%` (`-0.750 pp`) | `91.717%` (`+0.104 pp`) / `86.759%` | **`7`** / `1,332` / `24,973` |
| **`OFF_onlyF4b`**（仅开 `TransportMode=2`） | `93.810%` / `0.0971` / `0.620 mrad` | `89.353%` / `93.237%` / `6/213 (2.82%)` | `75.708%` / `71.300%` (`+0.100 pp`) | `91.603%` (`-0.010 pp`) / `85.620%` | `0` / `1,471` / **`24,067`** |
| **`OFF_onlyF6`**（仅开预更新创新 $\chi^2$） | `93.810%` / `0.0959` / `0.609 mrad` | `89.353%` / `93.813%` / `6/213 (2.82%)` | `75.683%` / `71.200%` (`+0.000 pp`) | `91.613%` (`+0.000 pp`) / `85.665%` | `0` / `1,468` / `25,053` |
| **`OFF_noF2`**（`FullB1` 去掉 `F2`） | `93.810%` / `0.0933` / `0.643 mrad` | `89.209%` / `92.374%` / `4/210 (1.90%)` | `75.810%` / `69.900%` (`-1.300 pp`) | `91.703%` (`+0.090 pp`) / `86.744%` | `7` / `1,330` / `23,992` |
| **`ON_Base`**（基线 `BASE_A` ON） | `94.498%` / `0.0691` / **`0.600 mrad`** | `93.525%` / `93.094%` / `2/212 (0.94%)` | `77.826%` / **`75.800%`** (`1,516`) | **`92.528%`** (`102,590`) / `86.923%` | `0` / `1,642` / `25,148` |
| **`ON_onlyF2`**（ON 仅开 `F2`） | `94.498%` / `0.0698` / `0.617 mrad` | **`94.820%` (`+1.295 pp`)** / **`94.388%` (`+1.295 pp`)** / `1/212` | `77.826%` / `75.900%` (`+0.100 pp`) | `92.530%` (`+0.003 pp`) / `86.908%` | `0` / `1,642` / `25,148` |
| **`ON_onlyF3`**（ON 仅开 `F3`） | `94.360%` / `0.0683` / `0.612 mrad` | `93.381%` / `92.086%` / `2/211 (0.95%)` | `77.826%` / **`76.450%` (`+0.650 pp`)** | **`92.818%` (`+0.290 pp`)** / **`88.826%`** | `0` / **`1,326`** / `24,965` |
| **`ON_FullB1`**（**MR B1 ON 默认**） | `94.360%` / `0.0684` / `0.618 mrad` | **`94.676%` (`+1.151 pp`)** / **`94.388%` (`+1.295 pp`)** / **`0/211`** | `77.851%` / **`76.500%` (`+0.700 pp`)** | **`92.821%` (`+0.293 pp`)** / **`88.826%` (`+1.902 pp`)** | **`0`** / **`1,326`** / **`24,010`** |

*(注：前期临时消融构建 `bd4ed9cd` 曾存在 5 项 CTest 失败，与终版 `MR B1` `9fdbf53c` 分开记录；终版 `MR B1` 已实现 **`23/23` CTest PASS**。)*

---

## §6 可选平滑与种子调优诊断（`MR D` `172700e9` — 默认 OFF，Phase F-v4 四臂单因素与 `P2-1` 精确范围）

- **`BUG-26` `[Confirmed Bug in Optional Feature | Major]`**：`CandidateSmoothingHelpers.h` RTS 重平滑增加 `Eigen::LDLT` SPD 正定性检验与失败原子回滚（`D2` `172700e9`, `CandidateIsolatedSmoothing_test` PASS）。
- **`BUG-27` `[Confirmed Bug in Optional Feature | Minor]`**：`CircleFitTrackSeedHelpers.h` `circleLocalTangentAtZ` 极端斜率安全回退 `fallbackDir` + `CKF2Config.py` OFF 下传 `anisotropicRotatedCovPhi=True` 打印明确警告（`D1` `6b463e1c`）。
- **Phase F-v4 `MR D` 四臂单因素分解与 `P2-1` 精确范围实证（`48` 分片，`110,875` overlay + 3-st/4-st $\mu$ + P3 暗光子）**：
  - **`B8_def vs B7`**（默认全关 vs `MR B1` ON）：全部 `12/12` 分片、`1,880` 个 NPZ 数组、**`0 / 3,250,073` 个元素差异**（`all_exact_zero = true`），含 `110,875` overlay 严格 `0.0`，证明默认关闭逐字节安全。
  - **`B8_smooth vs B8_def` 与 `B8 vs B8_tancov`（`P2-1` 精确区分）**：全部起始运动学（`x0/y0/z0/p0/charge`）、POCA 与 `110,875` P4 overlay 严格 **`0.0`**；但重算逐层平滑态会改变极少数 `rmax` 元数据——**`B8_smooth vs B8_def`** 有 **`1` 条 `bwd_trk_rmax` 差 `0.01073 mm`**（`abl_p3_3st_110051_f00`，`1 / 3,250,073` 元素），**`B8 vs B8_tancov`** 有 **`3` 条 `rmax` 差**（`2` 条 `bwd_trk_rmax <= 0.585 mm` + `1` 条 `fwd_trk_rmax = 0.563 mm`，`3 / 3,257,456` 元素），4 条差异均未跨越 `95 mm` fiducial 阈值。
  - **`B8_tan vs B8_def`**（仅开 `UseLocalTangent` + `SeedBFieldTesla`）：overlay 净增 **`+93`**（`242` 增 / `149` 失, $p = 2.96\times 10^{-6}$），3-st/4-st 效率小幅正偏（`+2/0`, `+1/0`, merge `+2/0`）。
  - **`B8_tancov vs B8_def`**（再叠 `anisotropicRotatedCovPhi`）：overlay 净增 **`+133`**（`327` 增 / `194` 失, $p = 6.11\times 10^{-9}$）。

---

## §7 未触及上游独立缺陷与潜在隐患（Scope Isolation & Latent Issues）

### 7.1 未触及上游包缺陷（独立 Follow-up，不混入当前 8 个 MR）

| ID | 类别 / 严重度 | 源码位置 (`master 43dc6000`) | 机制与实测证据 | 规划归属 |
| :-: | :-: | --- | --- | :-: |
| `BUG-UP1` | Confirmed / **Critical** | `Tracker/TrackerRecAlgs/TrackerSegmentFit/src/SegmentFitAlg.h:187,188,286` | `AthReentrantAlgorithm` 内 3 个可写 `static` 成员致 AthenaMT 4 线程 **`46/200` 事例漂移（`max 8,412 mm`）**；固定 `Segments` 后下游 ACTS 链 `200/200` 逐位一致。 | Follow-up **MR B4 (F1)** |
| `BUG-UP2` | Confirmed / High (**`R9` 深化**) | `Tracking/TrkAlgorithms/src/MergeTracksAlg.cxx:94–315` | 除既有 `M2`（共享 hit 漏模块 ID）、`M4`（`SeenByBoth` `continue`）、`M5`（缺 `ndof<=0`）外，**Round 2 `R9` 取证（[stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md) §4）精确定位了 `B0_prereq vs B0` 4-st `merge` 全部 35 个丢失 fiducial 键（`+19/-35`, `-0.563 pp`, $p=0.0402$；同时 `3,257` 共同键电荷 `81/25`, `+1.719 pp`, $p=4.48\times 10^{-8}$）的双机制**：<br>1. **`7/35`（`15/220` `bwd_only` 事例 vs `0/103` `fwd_only`）为 `MergeTracksAlg` 排序阴影缺陷**：`mergeMethodGreatestMeasurements` 按 `(nMeasurements DESC, chi2/nDoF ASC)` 排序并删除共享 `>6` hits 径迹，**未检查是否命中全部 3 站（St1+St2+St3）**。在 4-st 模式下，缺 St3 的前向 `{st0,st1,st2}`（最多 18 hits）排在合法后向 `{st1,st2,st3}` 之前，先删除后向径迹再被 `NtupleDumperAlg` 因 `st3==0` 丢弃！单事例现场回放 `p1_4st_100048_s0 se=16` 确证：`fwd4 = {6,6,6,0}` 杀死 `bwd4 = {0,6,6,6}` 致 `mrg4 longTracks = 0`。<br>2. **`28/35` 为 4-st IFT 跨 1.9 m 间隙物理损失**：主要为较软 $\mu$（`24/35` 在 `p2_4st_100116/100117`，35 键总中位 `truth_p = 53.54 GeV`, min `10.49 GeV`），现场回放 `p1_4st_100047_s0 se=345` 显示 `fwd4={6,3,0,0}`、`bwd4={6,0,4,6}` 均漏站；同时 `19` 个新增键 `19/19` 含 IFT hit 且更硬（中位 `210.60 GeV`）。此上游行为透明单列，不予隐瞒。 | Follow-up **MR B5 (F2)** |
| `BUG-UP3` | Confirmed / Low-Med | `AlignmentTrackFinderAlg.cxx:105,163`（未编入默认 `package_filters.txt`） | `AthReentrantAlgorithm::execute() const` 内非原子 `nTotal++`/`nPassed++` 竞态。 | Follow-up |

### 7.2 潜在隐患与验收边界（`LAT-01`–`LAT-04`）

| ID | 域 | 源码位置 | 说明与处置状态 |
| :-: | :-: | --- | --- |
| `LAT-01` | §1 | `FaserActsDetectorElement.cxx:140–160` | `getDefaultTransformMutexed` 单缓存不检验后续调用的 `geomodelToActs` 变化；单进程跨帧测试须避免跨服务共享同一 `FaserActsDetectorElement`。 |
| `LAT-02` | §1 | `CuboidVolumeBuilder.cxx`、`FaserActsLayerBuilder.cxx` | `vec[beamAxis]` 隐式依赖 ACTS `binX==0, binZ==2` 与 $90^\circ$ 轴对齐旋转；未来非轴对齐交叉角需一般矢量投影。 |
| `LAT-03` | §1 | `CurvilinearCovarianceTransforms.h` & `FaserActsExtrapolationTool.cxx` | 倾斜面磁场曲率二阶项在小角度可忽略（已文档化）；`propagateToGeoModelPlane` 默认 `muon()` 假设 (`|q|=1`)。 |
| `LAT-04` | §2 | `FaserActsLayerBuilder.cxx:59–104`（**`MR C2` `§4`**） | `splitCoincidentScintChildren` 将同 `z` 与半长的重合被动闪烁体沿 `z` 均分以消除 200 处层重叠，属于**几何近似**。在宣称与原生几何物理等价前，须完成专用 Geantino 路径积分 / 集成 $X_0$ 对比验证。 |

---

## §8 固有数值限制与调优/架构选择（非程序缺陷）

### 8.1 固有数值限制（`NUM-01`–`NUM-03`）

| ID | 类别 | 物理/数学机制与实证依据 | 架构指导意义 |
| :-: | :-: | --- | --- |
| `NUM-01` | Numerical Limitation | **未旋转系 $\theta_F \to 0$ 球面极点奇异性**：前向径迹 $\theta_F \sim 0.3\text{–}3\text{ mrad}$，$\delta\phi_F = \delta\alpha_\perp / \sin\theta_F$ 放大 $10^3\times$ 且 $(\phi_F, \theta_F)$ 强耦合（`OFF_onlyF2` 退化根因）。 | **MR A** 启用 `--rotateACTS` 的根本物理动机。 |
| `NUM-02` | Numerical Limitation | **S1→S2 弦角偏置与紧 `covPhi` 物理耦合定律**：无 `UseLocalTangent` 时弦角偏置 $\Delta\phi_{\text{chord}} = 85.59\text{ MeV}/p$，单压 `sigma_phi = 1.0e-4` 伤低动量电荷识别；零调优 `2.9e-4` 天然安全。 | **MR A** 锁定 `2.9e-4`；**MR D** 强制将 `anisotropicRotatedCovPhi` 与 `UseLocalTangent=True` 配对。 |
| `NUM-03` | Numerical Limitation | **静态对角先验跨全动量/重尾边界**：实测 $\Delta\phi_A$ 呈 Student-$t$ 重尾（$\nu = 1.03\text{–}2.27$），单一常量先验总在高低动量与 2-st/3-st 间折中。 | 未来独立研究（$p$-dependent prior / GSF），不进当前 MR 链。 |

### 8.2 重建调优与架构选择（`TUNE-01`–`TUNE-05`）

| ID | 类别 | 内容与定量边界 | 归属 |
| :-: | :-: | --- | --- |
| `TUNE-01` | Tuning Choice | 旋转系零调优各向同性 `sigma_phi = sigma_theta = 2.9e-4` (`covPhi = 8.41e-6 rad²`) 已取 99% 旋转收益；各向异性 `1.0e-4` 额外增益须配 `UseLocalTangent`（Phase F-v4 `B8_tancov vs B8_tan`: overlay `+40`）。 | **MR A (`2.9e-4`)** vs **MR D (`1.0e-4`, 默认 OFF)** |
| `TUNE-02` | Tuning Choice | `UseLocalTangent` + `SeedBFieldTesla = 0.473662 T`（`B8_tan vs B8_def`: overlay `+93`, $p=2.96\times 10^{-6}$）。 | **MR D**（默认 OFF） |
| `TUNE-03` | Tuning Choice | `IsolateCandidateSmoothing`（`P2-1`：起始运动学、`p0`、电荷、POCA 与 `110,875` overlay 严格 `0.0`；`B8_smooth vs B8_def` 有 `1` 条 `bwd_trk_rmax` 差 `0.01073 mm`，`B8 vs B8_tancov` 有 `3` 条 `rmax <= 0.585 mm` 元数据差，均未跨 `95 mm`）。 | **MR D**（默认 OFF） |
| `TUNE-04` | Tuning Choice | `initialVarianceInflation[4] = 1000`：保持 `master`/`!529` 默认。 | **MR A**（0 diff） |
| `TUNE-05` | Arch Choice | 默认 `--rotateACTS` OFF、0 二进制、剔除 `TrackingPreset`/`LegacyRotatedTrackInput`，严格区分“旋转 + 先验变化”与“单因素 fitter 修复”。 | **MR A / 全栈规范** |

---

## 附录 A：验证套件与单测中捕获并修复的脚本/测试缺陷（`VAL-01`–`VAL-10`）

| ID | 原缺陷位置 | 原缺陷表现与定量影响 | 修复措施与 Phase F-v4 验证闭环 |
| :-: | --- | --- | --- |
| `VAL-01` | `aggregate_and_plot.py`、`extract_shard.py` | Fiducial 效率非交集与 `min(100)` 截断、高纯次级径迹误作 fake、`rmax >= 95 mm` 截断。 | 改用匹配键与 fiducial 键精确交集、四分类拆分与 `>=95 mm` 分箱。 |
| `VAL-02` | `aggregate_and_plot.py` | `qmis_hi` 变量遮蔽全局 Wilson 置信上限。 | 独立变量命名 + 双向 Wilson 区间 + 精确双侧 McNemar $p$ 值。 |
| `VAL-03` | `extract_shard.py` | `Track_nMeasurements` 展平跨事件错位 & 过滤实数据树伪造 `source_entry`。 | 逐事例核对分支长度，不匹配时记 `branch_length_mismatches`（并在 `MR B0`/`MR A` 经 **`R1`** 源头清零）；过滤树标记 `is_filtered=True`。 |
| `VAL-04` | `phase_f_config.py`、`worker_phase_f.sh` | 日志正则漏报 refit 告警与层重叠、缺失日志计零、worker 销毁日志，以及 **`R7`** `CKF2` 4 项计数双算 `failed` 允许 `total=85, selected=95` 通过。 | 修正精确正则、持久化 `log_summary.json`，按版本严格校验 4 项互斥和 `not_attempted + succeeded + fallback_ckf + no_output == selected` 与 `failed = fallback_ckf + no_output`。 |
| `VAL-05` | `extract_shard.py`、`test_ntuple_frame_roundtrip.py` | 0-顶点 POCA 空转、`999999` 哨兵与 `NaN` 掩码盲区、`TI12Data05` 崩溃。 | 强制有限掩码相等、`n_compared_extrap > 0`、`n_valid_poca >= 1`（分开计数 MC POCA 10 组与实数据仅外推 15 组）。 |
| `VAL-06` | `test_ntuple_frame_roundtrip.py` | 默认 `MaterialSource="COOL"` 致往返单测在真空运行。 | 显式传 CVMFS `material-maps-alma9.json` 并开启 `UseMaterialMap = True`。 |
| `VAL-07` | `FaserActsFrameTransforms_test.cxx` | 各向同性零梯度磁场单测无法检轴置换与梯度。 | 合成各向异性线性 `FaserFieldMap` + 非对称非零 $3\times 3$ 梯度。 |
| `VAL-08` | `aggregate_and_plot.py`、`build_*.sh`、`prepare_phase_f.py`、`run_phase_f_reco.py` | 多处 fail-open 与硬编码缺陷、`NaN` 违反 RFC 8259 JSON。 | 全面改为 fail-closed、`atomic_write_json`（`NaN → null`）、透传失败码。 |
| `VAL-09` | `extract_shard.py:137–144`、`PhysicsAnalysis/NtupleDumper/CMakeLists.txt:44–50`（**Round 2 `R2` + `R6`**） | **`R2`**：子串 `cov/sigma/err` 误匹配 `Track_*_atPreshowerRear`（`"preshowerrear"` 含 `"err"`），造成 25 组往返实测真实协方差元素覆盖为 `0` 却报 `2,268`；**`R6`**：`NtupleFrameRoundtripPOCA_test` 硬编码 `/eos` RDO，破坏 `k8s-cvmfs` CI。 | **`R2`**：改显式白名单，Phase F-v4 310 分片统一诚实标注 `cov_status = "not_in_ntuple"`，由原生 StoreGate CTest `TrkTrackCovarianceStoreGate_test` & `PocaAndCovarianceBasis_test` 提供真实非空 `5×5` 协方差跨帧读回比对（`P2-2`：比较同一 xAOD OFF/ON 读出有效外推行，相对差 `<= 9.021e-16 / 1.776e-15`）；**`R6`**：默认 `NtupleFrameRoundtripPOCA_test` 改用仓内 HITS `--synthesize-poca-from-hits --hits-pair 0,12 --require-poca`，EOS 扩展测试由 `option(FASER_ENABLE_EOS_TESTS OFF)` 门控。 |
| `VAL-10` | `aggregate_and_plot.py`、`prepare_phase_f.py`、`worker_phase_f.sh`、`summarize_phase_f_v3.py`（**Round 2 `R7`/`R8` + Round 3 `P1-3`/`P1-4`**） | **`R7`/`R8`**：删除整组 roundtrip 或整张 pairwise 表仍返回 `0` 违例；`B0`/`B1` 缺 `build_manifest.json`；**`P1-3`**：Round-2 `B1_ift` 原生读出成功绕过 `--inject-b1-rot` 导致按未旋转坐标读出旋转 xAOD；**`P1-4`**：4-st OFF 例外门禁未把电荷变号、`+250 mm` 位移、外推清空、POCA 丢失及 20× 动量尖峰纳入违例判定，且跨套件脚本对布尔假未统一非零退出。 | **`R7`/`R8`**：显式校验必需集合与 5 元实数据事件键、补齐 13 套构建 manifest；**`P1-3`**：`phase_f_v4_b1ift` 显式使用 `ntup_readout_mode = "inject_b1_rot"` 并加束流轴与 `frac_all_extrap_sentinel = 0.0` 门禁，实证 `B1_ift == B1` 精确 `0.0`（`3,149` fwd + `3,040` bwd）；**`P1-4`**：增设 4,500 事例对齐材料控制 `phase_f_v4_aligned_mat`（`B4 vs B0_prereq_aligned_mat` 全 `0.0`）、收紧严格门禁并统一跨套件严格退出码；Phase F-v4 **`310/310` 分片（`100.0%`）通过精确 Git SHA 溯源，`0` 违例**。 |
