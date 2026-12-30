# Calypso ACTS Geometry Rotation 全链追踪缺陷台账（04_TRACKING_BUG_CATALOGUE）

- **交付日期**：2026-12-30（Remediation v2 最终核验版；含 `MR B2` `B2-1` `<= 12` 嵌合鬼径迹修复 `6127061e` 与全栈同步）
- **覆盖范围**：完整覆盖 `official/master` (`43dc6000`)、Draft `!529` (`da076044`)、历史 `!523` (`ebadaa49` / `92edaf0d`)，以及经 `independent_review.md` 与四轮深度自审（`forensics_b4_off_drift.md`、`selfaudit_mra_mrc.md`、`selfaudit_mrb_mrd.md`、`selfaudit_val_docs.md`）后定稿的 **8 个零冲突重构 MR 分支** 与验证套件缺陷。
- **核心分类铁律**：每条记录严格区分 **Confirmed Bug（已确证缺陷）**、**Convention/Doc Defect（命名/约定缺陷）**、**Latent Issue（潜在隐患）**、**Numerical Limitation（固有数值限制）** 与 **Tuning / Architectural Choice（调优/架构选择）**，给出最终修复分支精确源码位置（文件/符号/行号）、数学/物理机制、影响坐标系（`OFF` / `ON` / `Both`）、实测证据、最小修复、已验证 CTest 名称及目标 MR。

---

## 0. 最终重构分支基线与全量索引表

### 0.1 最终零冲突 MR 拓扑与 CTest 验收总览

所有 8 个分支在 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest` 经 `git merge-tree --write-tree` 验证 **11/11 两两合并 + 1/1 全栈三方合并均为 `0` 冲突**，`0` 二进制文件（已彻底移除 `2.27 MB` `.json.gz`），详见 `baseline/final_diffstat_comparison.md` 与 `baseline/merge_conflicts_v2.txt`：

| 目标 MR | 分支名 | 最终 SHA | 基线范围 | 改动规模（文件 / `+` / `-`） | 实测 CTest |
| :-: | --- | :-: | :-: | --- | :-: |
| **MR B0** | `review/prereq-cli-safety` | `5420395e` | `43dc6000..5420395e` | `11` / `+348` / `-75` | **7/7 PASS** |
| **MR A** | `review/geometry-rotation-core` | `a44e6faa` | `da076044..a44e6faa`（vs `!529`）<br>`43dc6000..a44e6faa`（vs `master`） | `51` / `+3,276` / `-827`（生产代码 `42` / `+1,797` / `-787`）<br>`62` / `+3,870` / `-802` | **12/12 PASS** |
| **BASE_A** | `integration/base-a` (`B0 + A`) | `0f6000ac` | `43dc6000..0f6000ac` | `67` / `+4,216` / `-876` | **13/13 PASS** |
| **MR B3** | `review/tracking-bugfix-writers` | `5e9777c8` | `0f6000ac..5e9777c8` | `21` / `+3,441` / `-1,792` | **17/17 PASS** |
| **MR B2** | `review/tracking-bugfix-seeding` | `6127061e` | `5e9777c8..6127061e` | `10` / `+1,493` / `-445` | **18/18 PASS** |
| **MR B1** | `review/tracking-bugfix-fitter` | `d7e13cca` | `6127061e..d7e13cca` | `14` / `+1,893` / `-189` | **19/19 PASS** |
| **MR C1** | `review/material-map-mapping` | `cf4cf105` | `0f6000ac..cf4cf105` | `21` / `+1,796` / `-350` | **16/16 PASS** |
| **MR C2** | `review/material-map-geometry` | `f7b2d67e` | `0f6000ac..f7b2d67e` | `8` / `+425` / `-78` | **13/13 PASS** |
| **MR D** | `review/optional-features` (`1f814219`, `74a3e030`) | `74a3e030` | `d7e13cca..74a3e030` | `11` / `+771` / `-10` | **20/20 PASS** |

### 0.2 全量缺陷与非缺陷分类总索引

| 类别 | ID 范围 | 数量 | 状态 |
| --- | --- | :-: | --- |
| **Confirmed Bug（已确证程序/数学缺陷）** | `BUG-01`–`BUG-27` | **27 项**（含 `BUG-19b` 约定缺陷） | **27/27 已在 `MR B0 / A / B3 / B2 / B1 / C1 / C2 / D` 闭环** |
| **Untouched Upstream Bug（未触及上游独立缺陷）** | `BUG-UP1`–`BUG-UP3` | **3 项** | 明确隔离，归入 Follow-up `MR B4 / B5` |
| **Latent Issue（潜在/边界隐患）** | `LAT-01`–`LAT-03` | **3 项** | 已加静态断言/文档记录或闭环 |
| **Numerical Limitation（固有数值限制，非 Bug）** | `NUM-01`–`NUM-03` | **3 项** | 理论/物理边界，指导 `MR A` 与 `MR D` 架构拆分 |
| **Tuning / Architectural Choice（调优/架构选择，非 Bug）** | `TUNE-01`–`TUNE-05` | **5 项** | 默认 OFF 或与基础缺陷严格解耦 |
| **Validation-Suite & Test Bugs（附录 A）** | `VAL-01`–`VAL-08` | **8 项** | **8/8 已修复**，`tests/test_mr523_audit_validation.py` **16/16 PASS** |

### 0.3 已确证缺陷速查表（按域与目标 MR 排列）

| ID | 域 | 类别 / 严重度 | 简述 | 影响帧 | 目标 MR | 最终 SHA | 验证 CTest |
| :-: | :-: | :-: | --- | :-: | :-: | :-: | --- |
| `BUG-01` | §1 | Confirmed / Critical | `!529` `ActsGeometryConfig.py` 缺 flag 抛 `RuntimeError` + `AllConfigFlags.py` `six`/`_moduleExists` | Both | **MR A** | `a44e6faa` | `FaserActsGeometryBoundary_test` / `ProdRecoPilotTracksRotated` |
| `BUG-02` | §1 | Confirmed / Med-High | `!529` `FASERMagneticFieldWrapper` 自由矢量 `B` 误用仿射 `*`、双赋值笔误、缺 null/`allFinite` | Both | **MR A** | `a44e6faa` | `FaserActsFrameTransforms_test` |
| `BUG-03` | §1 | Confirmed / Medium | `FaserActsTrackingGeometryTool::getGeometryContext` 无效 `ReadCondHandle` 继续解引用 UB | Both | **MR A** | `a44e6faa` | `FaserActsGeometryBoundary_test` |
| `BUG-04` | §1 | Confirmed / High | `FaserActsExtrapolationTool` `loopProtection` 帧依赖 + `Constant` 场缺 `* 1_T`（差 `3,336×`）与旋转 | Both | **MR A** | `a44e6faa` | `FaserActsFrameTransforms_test` / `NtupleFrameRoundtrip_test` |
| `BUG-05` | §1 | Confirmed / Medium | `FaserActsExtrapolationAlg` 旋转系沿 `+z_A`（物理 `-x_F`）侧向发射 + 退化 `PerigeeSurface` + 硬编码原点 | ON / Both | **MR A** | `a44e6faa` | `FaserActsGeometryBoundaryRotated_test` |
| `BUG-06` | §1 | Confirmed / Critical | `!529` `CKF2Config.py` 旋转系保留极区 `covPhi=0.1089`（`-20.9/-27.2 pp` 16mm 深坑；另继承 `!529` 惰性 `writeMeasurements=True`） | ON | **MR A** | `a44e6faa` | `ProdRecoPilotTracksRotated` |
| `BUG-07` | §1 | Confirmed / **Blocker** | **Option II 根因与修复**：`master`/旧 MR A OFF 后向/P3/POCA 漂移 & `10,000×` 跨版本 xAOD POCA 崩塌 + `!529` 旋转持久化 + `<5` hit `ndof` 下溢 + 堆泄漏 | Both | **MR A** | `a44e6faa` | `FaserActsFrameTransforms_test` / `NtupleFrameRoundtripPOCA_test` |
| `BUG-08` | §1 | Confirmed / Critical | `PointOfClosestApproachSearchTool` 旋转损坏 + MT 竞态 + `i<nSteps-1` 越界 + `cov(i,4)` 错缩 + `[[1,2],[2,1]]` SPD 缺陷（明确对角加权约定） | Both | **MR A** | `a44e6faa` | `FaserActsFrameTransforms_test` / `NtupleFrameRoundtripPOCA_test` |
| `BUG-09` | §1 | Confirmed / Critical | `!529` `NtupleDumperAlg` `FASERNU-05` PixelPreshower `// TODO` + 硬编码外推方向 | Both | **MR A** | `a44e6faa` | `NtupleFrameRoundtrip_test` / `NtupleFrameRoundtripPOCA_test` |
| `BUG-10` | §1 | Confirmed / Blocker | `IFaserActsExtrapolationTool` vtable ABI 破坏（改非虚 inline 保持 `v1.0`）+ `IFaserActsTrackingGeometrySvc` 升 `v1.1` + 未适配编译包 `FATAL` 护栏 + 死文件/文档一致性 | Both | **MR A** | `a44e6faa` | `FaserActsFrameTransforms_test` / 全部 12/12 CTest |
| `BUG-11` | §2 | Confirmed / **Blocker** | `!529` 未旋转材料图（左尾 `34.15%`）+ **`FASERNU-05` 9/12 缺硅材料** + **`FASER-01` `-1200 mm` 错站碰撞** + **`FASER-TB01` SIGSEGV**（Option 2B-Slim 修复） | Both | **MR A + B0** | `a44e6faa` / `5420395e` | `FaserActsGeometryMultiEpochMaterial_test` |
| `BUG-12` | §2 | Confirmed / **Blocker** | `MR C1` ACTS `v32.0.2` `toJson` 列主序与 `"rotation":null` 缺陷 + `MaterialJsonWriterTool` 未接线/`processnonmaterial`/不存在的 `ActsMaterialStepConverterToolCfg` + `MaterialTrackWriterSvc` 离线程 `TTree::Fill` UB + `z_ini=-4000` | Both | **MR C1** | `cf4cf105` | `MaterialMapMapping_test` / `MaterialMappingConfigs_test` / `MaterialMapValidator_test` |
| `BUG-13` | §2 | Confirmed / **Blocker** | `MR C2` 被动闪烁体重叠（`200→0`）+ Veto `getXHalfLength` 笔误 + Run 15000 IFT `2.43 mm` 越界 + **St0 `+5 mm` 材料面偏移**（4-approach 面修复）+ `CuboidVolumeBuilder` 裸指针 double-free | Both | **MR C2** | `f7b2d67e` | `FaserActsFrameTransforms_test` / `FaserActsGeometryBoundary_test` / `MultiEpochMaterial_test` |
| `BUG-14` | §3 | Confirmed / **Blocker** | `faser_reco.py` `args.config` 崩 + `faser_ntuple_maker.py:408` `DoOverflowFilter` 实数据 3/3 崩 + L372–383 4-st `merge` 双重失效 + CKF2 互斥 refit 闭合计数 + `Overlay/SelectRDOAlg` 空指针 | Both | **MR B0** | `5420395e` | `FaserNtupleMakerCLI_test` |
| `BUG-15` | §3 | Confirmed / High | `MeasurementCalibratorAdapter` 悬垂引用 UB + `KalmanFitterTool` `H-1` 判空前解引用与 `sourceLink` use-after-move | Both | **MR B0** | `5420395e` | `ProdRecoPilotTracks` / `KalmanFitterCovarianceInflation_test` |
| `BUG-16` | §3 | Confirmed / **Blocker** | `RootSeedWriteTool` 实数据空 `simData` 崩、无效 `SiHit`、`clusters[i]` 越界、漏清 `m_t_p/pT`、`production_vertex()` 空指针、旋转系 `pT/eta`、`NaNint==0` | Both | **MR B3** | `5e9777c8` | `RootSummaryAndSeedWriter_test` |
| `BUG-17` | §3 | Confirmed / **Blocker** | `RootTrajectorySummaryWriterTool` 外推失败 `continue` 错行、`--noIFT` 4-st MC `identifierMap->at()` 抛异常、空 `cluster`、`m_t_charge` `NaN→int` UB、未护卫 `effectiveProjector/Calibrated` | Both | **MR B3** | `5e9777c8` | `RootSummaryAndSeedWriter_test` |
| `BUG-18` | §3 | Confirmed / **Blocker** | `RootTrajectoryStatesWriterTool` `rMax_fit[3]` 栈溢出、双重 `new TTree` 泄漏、`q/p` (`1000×`) & `t` (`299.79×`) 单位错、`siHitMap.count()`、空 `cluster`、旋转 `m_eta` | Both | **MR B3** | `5e9777c8` | `RootTrajectoryStatesWriter_test` |
| `BUG-19` | §3 | Confirmed / Major + Conv | `RootAlignmentDerivativesWriterTool` 每 state 重置 `save=true`、`NaN` 与 `-99999.` 穿透、非对称 `|deri_x_x-1|<=2` 丢弃 180° 翻转模块；`BUG-19b` `par_qop` 实算 $\partial/\partial(p/q)$ | Both | **MR B3** | `5e9777c8` | `RootAlignmentDerivatives_test` |
| `BUG-20` | §3 | Confirmed / Major | `TruthPDGHelpers.h` CVMFS ACTS `v32.0.2` `findParticleData` 恒空 + 暗光子 `PDG=32` 错映带电 `muon()` + 核碎片/重子 `q=0` | Both | **MR B3** | `5e9777c8` | `TruthPDGHelpers_test` |
| `BUG-21` | §4 | Confirmed / **Blocker** | `CKF2` `unsigned nSeed` 恒 `0` 致 `trackGroup=UINT_MAX`（`B0` 修）+ 忽略 `MinNumberMeasurements` 配置（须保持 `<= 12` 以阻断三站 `6+6=12` 嵌合鬼径迹）+ `NaN chi2` 排序未守卫 + 死 `m_fitter` | Both | **MR B0 + B2** | `5420395e` / `6127061e` | `CircleFitTrackSeedFixes_test` |
| `BUG-22` | §4 | Confirmed / Critical | `CircleFitTrackSeedTool` / `CircleFit` 静态 map 致 MT `SIGSEGV` + 去重死循环 + 750 条共线 `NaN` 排序 UB + `Segment` $O(N^2)$ 嵌套循环 + `isValid` 前过早降站 + 负 `cov`/非正 `std_cluster` | Both | **MR B2** | `6127061e` | `CircleFitTrackSeedFixes_test` |
| `BUG-23` | §5 | Confirmed / Critical | `KalmanFitterTool` 双重 `10×` 仅对角膨胀 + 未输运 `-10 mm` 参考面 + `B1-1` `CurvilinearUVT` `loc0` 反转 + `B1-2` 钳位 `origin` 未移 `inputVector`（按旋转门控，含 Phase F-v2 Part 1 归因） | Both（ON 默认开） | **MR B1** | `d7e13cca` | `KalmanFitterCovarianceInflation_test` |
| `BUG-24` | §5 | Confirmed / High | `CKF2Config.py` / `TI12CKF2Config.py` `covLoc0/1` 旋转门控修正（`9.0/0.19 mm` vs `0.19/9.0 mm`；ON 默认修、OFF 保留基线）；`CKF2Alignment.py` 与旧未旋转专用 `FaserActsKalmanFilterConfig.py` 仅加注释保留 `master` OFF-mode `covLoc0/1` | Both（ON 默认修） | **MR B1** | `d7e13cca` | `KalmanFitterCovarianceInflation_test` |
| `BUG-25` | §5 | Confirmed / Critical | `!530` `TrackFitterFunction.h` `removeIFTClusters` `z<-2000` 100% 失效 + 预更新 `state.chi2()==0` 死代码 + `B1-6` `getUnbiasedResidualImpl` 离群点污染 | Both | **MR B1** | `d7e13cca` | `KalmanFitterCovarianceInflation_test` |
| `BUG-26` | §6 | Confirmed / Major *(Opt)* | `CandidateSmoothingHelpers.h` RTS 重平滑回滚缺 SPD 正定性检验（`Eigen::LDLT` 修复；功能本身属可选诊断调优，默认 OFF） | Both | **MR D** | `74a3e030` | `CandidateIsolatedSmoothing_test` |
| `BUG-27` | §6 | Confirmed / Minor *(Opt)* | `CircleFitTrackSeedHelpers.h` `circleLocalTangentAtZ` 极端转折斜率误杀有效 seed + `anisotropicRotatedCovPhi=True` OFF 静默忽略 | ON / Both | **MR D** | `1f814219` | `CircleFitTrackSeedFixes_test` |

---

## §1 坐标变换、参考面、持久化与接口契约缺陷（`MR A` `a44e6faa`）

### `BUG-01` `[Confirmed Bug | Critical]`：`!529` `ActsGeometryConfig.py` 缺 Flag 抛 `RuntimeError` + `AllConfigFlags.py` 缺陷

- **源码定位**：基线 `!529` (`da076044`) `Tracking/Acts/FaserActsGeometry/python/ActsGeometryConfig.py:19–23`、`master` (`43dc6000`) `Control/CalypsoConfiguration/python/AllConfigFlags.py:8–21`；最终修复在 **MR A** (`a44e6faa`) `Tracking/Acts/FaserActsGeometry/python/FaserActsGeometryConfigFlags.py`、`ActsGeometryConfig.py`、`Control/CalypsoConfiguration/python/AllConfigFlags.py`。
- **数学/物理与程序机制**：`!529` 仅在 `faser_reco.py` 临时 `addFlag("TrackingGeometry.ActsGeometryRotation", ...)`，却在 `ActsGeometryConfig.py:22` 对缺失该 flag 强制 `raise RuntimeError`；同时 `master` `AllConfigFlags.py` 使用已弃用 `six` 且 `_moduleExists("a.b")` 在父包缺失时抛 `ModuleNotFoundError`。导致所有绕过 `faser_reco.py` 的作业（`faser_ntuple_maker.py`、材料映射、几何导出）全部无法实例化 `ActsTrackingGeometrySvc`。
- **影响坐标系**：**Both**（未旋转默认作业同样 100% 崩溃）。
- **实证证据**：源码直读与 Phase F `B1` (`!529`) 实测 `faser_ntuple_maker.py` 100% 触发 `RuntimeError`；上游 `!533` Thread #7 曾因此中断 CI。
- **最小修复**：在 `FaserActsGeometryConfigFlags.py` 正式注册 `TrackingGeometry.ActsGeometryRotation = False`，修复 `AllConfigFlags.py` 自动挂载并删除 `ActsGeometryConfig.py` 的 `RuntimeError`。
- **验证 CTest**：`FaserActsGeometry_FaserActsGeometryBoundary_test_ctest`、`Reconstruction_ProdRecoPilotTracksRotated_ctest`、`NtupleDumper_NtupleFrameRoundtrip_test_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-02` `[Confirmed Bug | Med-High]`：`!529` `FASERMagneticFieldWrapper` 对自由矢量 `B` 误用仿射 `*` 及空/非有限防护缺失

- **源码定位**：基线 `!529` (`da076044`) `FASERMagneticFieldWrapper.h:69,96,98`；最终修复在 **MR A** (`a44e6faa`) `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FASERMagneticFieldWrapper.h`。
- **数学/物理机制**：磁场 $\mathbf{B}$ 是自由矢量，在刚体变换 $T = (R, \tau)$ 下按 $\mathbf{B}_A = R\mathbf{B}_F = T.\mathrm{linear}()\,\mathbf{B}_F$ 变换（而非仿射 $R\mathbf{B}_F + \tau$）；原代码对 `B` 误用 `m_geomodelToActsTransform * geomodelBFieldVector`、存在双赋值笔误 `actsBField = actsBField *= m_bFieldUnit`，且 `getField`/`getFieldGradient` 未校验 `m_faserField == nullptr` 与 `position.allFinite()` / `bfield.allFinite()`。
- **影响坐标系**：**Both**（空指针/`NaN` 影响双帧；仿射平移影响带平移的旋转）。
- **实证证据**：源码代数核查；**MR A** (`a44e6faa`) `FaserActsFrameTransforms_test.cxx:144–198` 使用合成**各向异性线性 `FaserFieldMap`**（三轴不等 $(B_x, B_y, B_z)$ 与非对称非零 $3\times 3$ 梯度张量 $G_F$）实测闭合 $R\mathbf{B}_F$、$R G_F R^\top$ 及 `NaN` 拒绝。
- **最小修复**：改用 `.linear() * geomodelBFieldVector`，删除重复赋值，补齐 null 与 `allFinite()` 校验。
- **验证 CTest**：`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`（PASS）。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-03` `[Confirmed Bug | Medium]`：`FaserActsTrackingGeometryTool::getGeometryContext` 无效 `ReadCondHandle` 继续解引用 UB

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `FaserActsTrackingGeometryTool.cxx:49–53`；最终修复在 **MR A** (`a44e6faa`) `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometryTool.cxx`。
- **数学/物理与程序机制**：`if (!rch.isValid()) { ATH_MSG_ERROR(...); } return **rch;` 在报错后未返回/抛异常，直接解引用无效条件句柄导致 `SIGSEGV`。
- **影响坐标系**：**Both**。
- **实证证据**：源码逐行核实。
- **最小修复**：在 `if (!rch.isValid())` 分支抛出 `std::runtime_error`。
- **验证 CTest**：`FaserActsGeometry_FaserActsGeometryBoundary_test_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-04` `[Confirmed Bug | High]`：`FaserActsExtrapolationTool` `loopProtection` 帧依赖 + `Constant` 磁场缺 `* 1_T` 单位与旋转

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `FaserActsExtrapolationTool.cxx:99–108,143,215,265,333`；最终修复在 **MR A** (`a44e6faa`) `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.cxx:131,192,236,294,313`（`shouldEnableLoopProtection`）。
- **数学/物理机制**：(a) `master` 用 `Acts::VectorHelpers::perp(p) < m_ptLoopers * 1_MeV` 判回旋保护，未旋转系判 $\sqrt{p_{x,F}^2 + p_{y,F}^2}$（前向高能径迹常触发），旋转系判 $\sqrt{p_{z,F}^2 + p_{y,F}^2} \approx p_{\text{total}}$（永不触发），而物理回旋半径 $R = p_{\perp B}/(|q|B)$ 取决于垂直于局部磁场的动量 $\|\mathbf{p} \times \hat{\mathbf{b}}\|$；(b) `FieldMode == "Constant"` 漏乘 `Acts::UnitConstants::T`（`0.55 T` 被放大 `3,336×` 成 `1,834 T`）、未左乘旋转矩阵且无条件初始化条件库 handle。
- **影响坐标系**：**Both**（破坏旋转/未旋转对称性，且 `Constant` 场双帧全错）。
- **实证证据**：`forensics_b4_off_drift.md` 证实对 `p >= 10 GeV` 径迹回旋路径 $2\pi p/B \ge 360\text{ m} \gg 2.5\text{ m}$，对 P1/P2/P3 主物理无影响，同时 OFF 模式下须保持与 `master` 一致（`!isRotated` 保真或显式记录）。
- **最小修复**：`shouldEnableLoopProtection` 采用帧不变 `momActive.cross(bHatActive).norm()`（并在 `!isRotated` 时对齐 `master`）；常量场乘 `Acts::UnitConstants::T` 并左乘 `gctx.transformation().linear()`，按 `!m_useConstantField` 条件初始化 `m_fieldCondObjInputKey`。
- **验证 CTest**：`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`、`NtupleDumper_NtupleFrameRoundtrip_test_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-05` `[Confirmed Bug | Medium]`：`FaserActsExtrapolationAlg` 旋转系侧向发射、退化 `PerigeeSurface` 与硬编码原点

- **源码定位**：基线 `master` (`43dc6000`) / `!529` / `92edaf0d` `FaserActsExtrapolationAlg.cxx:101–138`（在旧版 `!523` 仍残留，自审 `E-4` 进一步发现退化 `PerigeeSurface` 与原点丢失）；最终修复在 **MR A** (`a44e6faa`) `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationAlg.cxx`。
- **数学/物理机制**：(a) 原代码在旋转系仍沿活动 $+z_A$（物理 $-x_F$）构造测试粒子，直接侧向穿出磁铁壁；(b) 将横向 `(x0, y0)` 传入束流轴 `PerigeeSurface`，在 $\theta_F \to 0$ 处奇异退化；(c) 输出 `RecordedMaterialTrack` 硬编码原点 `(0,0,0)` 丢弃 `(x0, y0)`。
- **影响坐标系**：**ON**（侧向发射）/ **Both**（退化 `PerigeeSurface` 与原点丢弃）。
- **实证证据**：`selfaudit_mra_mrc.md` `E-4` 源码直读确证。
- **最小修复**：使用 `gctx.transformation()` 变换初动量与真实起始点，并以平面起始面替代退化 `PerigeeSurface`。
- **验证 CTest**：`FaserActsGeometry_FaserActsGeometryBoundaryRotated_test_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-06` `[Confirmed Bug | Critical]`：`!529` `CKF2Config.py` 旋转系保留极区 `covPhi = 0.1089`（16 mm 双径迹深坑）

- **源码定位**：基线 `!529` (`da076044`) `CKF2Config.py:48,57`、`TI12CKF2Config.py:44,53`；最终修复在 **MR A** (`a44e6faa`) `Tracking/Acts/FaserActsKalmanFilter/python/{CKF2Config.py, TI12CKF2Config.py}`（`CKF2Alignment.py` 同步添加 `if flags.TrackingGeometry.ActsGeometryRotation: raise ValueError(...)` 拦截）。
- **数学/物理机制**：未旋转系 $\theta_F \sim 8.8\text{ mrad}$ 时 $\delta\phi_F = \delta\alpha_\perp / \sin\theta_F$ 放大约 `114×`，因此需 `sigma_phi = 3.3e-2 rad`（膨胀 `100×` 后 `covPhi = 0.1089 rad²`, $\sigma_{\phi,\text{eff}} = 330\text{ mrad}$）。旋转至赤道（$\theta_A \approx \pi/2, \sin\theta_A \approx 1$）后该放大因子消失，保留 `0.1089 rad²` 使弯曲面角先验比实测 `IQR68 = 29.2 µrad` 宽 **`1,132×`**（方差放大 $1.28\times 10^6$ 倍），外推到 St.1 Plane 0 时竖直搜索窗张开至 `±13–16 mm`，Kalman 增益将 `16 mm` 邻近径迹 hit 踢偏 $|\Delta\phi| \ge \pi/2$ 导致径迹翻折中止。注：`!529` 在 `CKF2Config.py` 设定的 `writeMeasurements = True` 仍被继承，但在默认 `noDiagnostics = True` 下为惰性，对标准重建零运行时影响。
- **影响坐标系**：**ON**（`covPhi = 0.1089` 仅影响旋转模式）。
- **实证证据**：Stage 08/09（6.35M overlay）证实 `!529` 在 $|\Delta Y_0| \approx 15.25/15.75\text{ mm}$ 制造 **`-20.86 ± 0.30 pp` (Data) / `-27.22 ± 0.33 pp` (MC)** 深坑；改为零调优各向同性 `sigma_phi = sigma_theta = 2.9e-4`（膨胀 `100×` 后 `covPhi = 8.41e-6 rad²`）即消除 99% 深坑（`69.652% → 94.304%`, `+24.65 pp`）。
- **最小修复**：1 行无魔法常数：`sigma_phi = sigma_theta if flags.TrackingGeometry.ActsGeometryRotation else 3.3e-2`（同步 `CKF2Config.py` 与 `TI12CKF2Config.py`），并在 `CKF2Alignment.py` 加 `ValueError` 旋转拦截。
- **验证 CTest**：`Reconstruction_ProdRecoPilotTracksRotated_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-07` `[Confirmed Bug | Blocker]`：OFF 模式后向/P3/POCA 漂移与 `10,000×` 跨版本 xAOD POCA 崩塌（Option II 根因与修复）+ `!529` 旋转持久化 / `ndof` 下溢 / 堆泄漏

- **源码定位**：
  - 基线缺陷：`master` (`43dc6000`) & `!529` (`da076044`) `CreateTrkTrackTool.cxx:66,99,113–130`、`KalmanFitterTool.cxx:213–243,419–474`、`PointOfClosestApproachSearchTool.cxx:183–209`；整改前初版 MR A 无条件在 `R = I` 执行 `actsBoundToGeoModelCurvilinearCovariance` / `geoModelCurvilinearToActsBoundCovariance`。
  - 最终修复：**MR A** (`a44e6faa`) `Tracking/Acts/ActsInterop/ActsInterop/CurvilinearCovarianceTransforms.h:95–210`（`localPreservingActsToGeoModelCovariance`、`localPreservingGeoModelToActsCovariance` 及 `R == I` 精确恒等短路）、`Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx:111,128–198`、`Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx:515`。
- **精确数学/物理根因（`forensics_b4_off_drift.md` 实证闭环）**：
  1. **为何 `!529` 破坏下游**：`!529` 直接把旋转系 $(z_F, y_F, -x_F)$ 持久化入 `Trk::Track`，破坏 11+ 下游消费者（`NeutrinoSearchAlg` 等），且 `KalmanFitterTool::fit` 读 `position().x() - 10` 并在 `getUnbiasedResidualImpl` 漏旋转。
  2. **为何旧 MR A 在 OFF 模式 (`R = I`) 引发三类漂移及 `10,000×` 跨版本 xAOD POCA 崩塌**：
     - **核心几何不变性**：在 ACTS 几何旋转下，任意传感器/目标平面满足 $T_S^{\text{active}} = R \cdot T_S^{\text{GeoModel}}$，因此表面局域坐标 $(\text{loc}_0, \text{loc}_1)$ 本身在 `OFF` 与 `ON` 间**严格旋转不变**，只有球坐标角 $(\phi, \theta)$ 需要 $2\times 2$ 视差旋转 $J_{\text{ang}}$。
     - 旧 MR A 在 `R = I` 时仍无条件经由 Athena `CurvilinearUVT`（`u_F = -y_F, v_F = +x_F`）旋转左上 $2\times 2$ 局域块并重新计算 `phi/theta`，同时触发三类灾难性漂移：
       - **(a) 后向径迹（`4,562/4,590` 3-st、`3,205/3,214` 4-st、`5 lost / 4 gained`、`19 + 5` 电荷翻转）**：`CreateTrkTrackTool` 将后向 `fittedParams` 放在 `back()`，`front()` 是带 $\alpha = \pm 20\text{ mrad}$ 立体角、各向异性达 `600×`（$\sigma_0 \approx 0.015\text{ mm}$ vs $\sigma_1 \approx 0.39\text{ mm}$）的硅晶圆态。旧 MR A 施加 $R(\pm 20\text{ mrad})$ 使 Hit 1 `err_LOC0_prt` 立即跳变 `-10.1%`（`100047` e39: `0.186876 → 0.167957 mm`，最终 `q=-1, p0=85.432 GeV → q=+1, p0=98.399 GeV`）。
       - **(b) P3 暗光子前向离群（`29/11,941` 径迹，最大 `|dp/p|=11.919%`, `|dx|=0.407 mm`, `|dy|=0.136 mm`）**：现场回放证明 `110051_f02` e573 与 `110051_f01` e56 均有 `hasFittedParams == True`（证伪了缺 `fittedParams` 的旧猜测）；但 `CurvilinearCovarianceTransforms` 在 `R=I` 仍执行两次 $5\times 5$ 乘法与 `eTheta.dot(ePhi)/sinTheta`（在 $\theta = 5.14\times 10^{-5}\text{ rad}$ 产生 $J_{\text{ang}}(0,1) = 5.79\times 10^{-13}$），在未旋转极点奇异性（`err_PHI_prt = 56,262 rad`, $\kappa(C) > 10^{17}$）下把 $10^{-15}$ 舍入扰动放大 $10^{12}\text{–}10^{14}$ 倍，触发第 3 次 RTS smoother 非正定回退（`p0: 94.162 → 82.939 GeV`）。
       - **(c) POCA 全量漂移（`5,676/5,676 = 100%` 共同顶点，`645` 个 `z` 跳 `25–850 mm`，`41 lost / 19 gained`）与 `10,000×` 历史 `master` xAOD 跨读崩塌**：`master` xAOD 存原始晶圆协方差（`loc0 ≈ +y_F`），旧 MR A 改存 Athena `CurvilinearUVT`（`loc0 ≈ -y_F`），翻转 `loc0` 符号。2×2 实测（`110038_f00` e1，径迹相同至 $10^{-12}$）：`B0→B0` 得 `z=-75 mm, chi2=55.866`，`旧MRA→旧MRA` 得 `z=-25 mm, chi2=41.919`，而**跨版本 `B0→旧MRA` 得 `z=+200 mm, chi2=0.005564`、`旧MRA→B0` 得 `z=+200 mm, chi2=0.004121`（`10,000×` $\chi^2$ 崩塌！）**。
  3. **附带安全/内存缺陷（同文件一并闭环）**：`CreateTrkTrackTool.cxx:111` 原 `track.nMeasurements() - 5` 在 `<5` hit 径迹发生无符号下溢（`numberDoF = -2147483648` 绕过 `chi2/ndof < 25`）；L66 每态 `new Trk::FitQualityOnSurface` 永久堆泄漏。
- **影响坐标系**：**Both**（OFF 零漂移 + ON 精确旋转等价 + 新旧 xAOD 100% 互通）。
- **最小修复（Option II）**：
  1. 在 `CurvilinearCovarianceTransforms.h` 引入 `localPreservingActsToGeoModelCovariance` / `localPreservingGeoModelToActsCovariance`：保持表面局域 $2\times 2$ 块恒等（利用 $T_S^{\text{active}} = R \cdot T_S^{\text{GeoModel}}$ 严格不变性），仅对 $(\phi,\theta)$ 施加精确 $2\times 2$ 视差旋转 $J_{\text{ang}}$（并在 `R.isApprox(I)` 时直接返回精确 $I_2$）。
  2. 在 `CreateTrkTrackTool.cxx:128–138` 与 `KalmanFitterTool.cxx` 对 `!isRotated` 执行精确零舍入直通（bit-exact passthrough），既保证 OFF 模式相对 `master` **0.0 逐位一致**，又保证历史 `master` xAOD 与旋转版 xAOD 跨帧读回 **100% 兼容**。
  3. `CreateTrkTrackTool.cxx:111` 改为 `std::max(0, static_cast<int>(track.nMeasurements()) - 5)`，并将 `FitQualityOnSurface` 改为栈对象。
- **验证 CTest**：`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`（`localPreserving` `R=I` 逐位精确 + SPD + 极点往返）、`NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest`、`NtupleDumper_NtupleFrameRoundtrip_test_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-08` `[Confirmed Bug | Critical]`：`PointOfClosestApproachSearchTool` 旋转损坏、MT 竞态、堆越界与 SPD 检验缺陷

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `PointOfClosestApproachSearchTool.cxx:33–48,99–113,184–207`；最终修复在 **MR A** (`a44e6faa`) `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.cxx:163,309`、`.h:38` 及 `ActsInterop/CurvilinearCovarianceTransforms.h`（`FaserActs::isPositiveDefinite2x2`）。
- **数学/物理机制**：
  1. `!529` 未适配旋转系目标面与方向，开启 `--rotateACTS` 后双径迹顶点完全损坏。
  2. `master` 存在 4 个 `mutable` 成员引发 AthenaMT 竞态；L48 循环 `i < nSteps - 1` 在外推失败时发生**堆越界读**；L198–203 `cov(i,4) /= 1_MeV` 错缩第 5 维时间行/列；`int z` 截断步长。
  3. **SPD 检验漏洞（`independent_review.md` §2.3 & `selfaudit_mra_mrc.md` `E-3`）**：旧版 MR A 仅检查 `covXX > 0 && covYY > 0`，漏检非正定矩阵 `[[1, 2], [2, 1]]`（特征值 `-1, +3`）；同时 `WeightedPoint` 历史 POCA 公式本身仅保留对角权重 `diag(1/covXX, 1/covYY)`，忽略非对角相关项 `covXY`。
- **影响坐标系**：**Both**（旋转损坏影响 `ON`；MT/OOB/SPD 影响 `Both`）。
- **实证证据**：`FaserActsFrameTransforms_test.cxx:371–375` 验证 `isPositiveDefinite2x2` 接受 `[[1,0.5],[0.5,1]]`、拒绝 `[[1,2],[2,1]]`、`[[1,1],[1,1]]`、负对角及 `NaN`；`NtupleFrameRoundtripPOCA_test` 在真实 2-track 事例上验证 OFF/ON 有效 POCA 顶点坐标、$\chi^2$ 与双径迹顶点动量闭合。
- **最小修复**：改用局部变量消除 `mutable` 竞态；循环边界改为 `i + 1 < allVertexCandidates.size()`；统一走 `propagateToGeoModelZ` 与 Option II 局域协方差约定；引入 `FaserActs::isPositiveDefinite2x2(covXX, covYY, covXY)`（检查有限、`covXX > 0`、`covYY > 0`、`covXX*covYY - covXY^2 > 0`）；并在头文件 `.h:38` 与 MR 描述中**诚实声明**历史 POCA 拟合公式沿用对角加权近似（不宣称使用全 $2\times 2$ 相关权重）。
- **验证 CTest**：`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`、`NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-09` `[Confirmed Bug | Critical]`：`!529` `NtupleDumperAlg` `FASERNU-05` PixelPreshower `// TODO` 与硬编码导航方向

- **源码定位**：基线 `!529` (`da076044`) `NtupleDumperAlg.cxx:2091–2156`；最终修复在 **MR A** (`a44e6faa`) `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx`。
- **数学/物理机制**：`!529` 将 2025/2026 `FASERNU-05` 的 `m_usePixelPreshower` 留作 `// TODO`，直接把 GeoModel 平面送入旋转外推器（差 $90^\circ$）；同时 `master`/`!529` 对 `VetoNu`、Preshower、`PixelLayer`、Calo 硬编码 `Backward`/`Forward`，违背符号不变量 $\operatorname{sgn}[((\mathbf{r}_p - \mathbf{r}_0)\cdot \mathbf{n})(\mathbf{p}\cdot \mathbf{n})]$，导致 4-station IFT 起点跨越目标面时外推失败。
- **影响坐标系**：**Both**（PixelPS 影响 `ON`；硬编码方向影响 `Both`）。
- **实证证据**：Stage 12 Run `020012`（10,836 匹配径迹）12 个 Pixel/Preshower 分支跨帧中位差 `|ΔY| = 1.39–5.00 µm`；4-st 外推成功率 `0% → 99.9986%`；`NtupleFrameRoundtrip_test` 与 `NtupleFrameRoundtripPOCA_test` 带真实材料图双向闭合。
- **最小修复**：将全部 10 处平面外推与 2 处顶点动量外推替换为 `m_extrapolationTool->propagateToGeoModelPlane/Z(...)`（零旋转分支）。
- **验证 CTest**：`NtupleDumper_NtupleFrameRoundtrip_test_ctest`、`NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

### `BUG-10` `[Confirmed Bug | Blocker]`：接口 vtable ABI 破坏、未适配编译包无旋转护栏与辅助卫生缺陷

- **源码定位**：整改前初版 MR A `IFaserActsExtrapolationTool.h:50,82–109`、`IFaserActsTrackingGeometrySvc.h:25,47–50`、`FaserActsPatternRecognition/src/*.cxx`、`TrackFinders/src/*.cxx`、`CKF2Alignment.py:44`、`FaserActsAlignmentCondAlg.cxx:132`；最终修复在 **MR A** (`a44e6faa`)：
  - `Tracking/Acts/FaserActsGeometryInterfaces/FaserActsGeometryInterfaces/IFaserActsExtrapolationTool.h:55,96,208`
  - `Tracking/Acts/FaserActsGeometryInterfaces/FaserActsGeometryInterfaces/IFaserActsTrackingGeometrySvc.h:25,50`
  - `Tracking/Acts/FaserActsPatternRecognition/src/{Acts,Cluster,My,ThreeStation}TrackSeedTool.cxx`、`MultiTrackFinderTool.cxx`
  - `Tracking/Acts/TrackFinders/src/{SegmentFitCluster,SegmentFit,TruthSeeded,Truth}TrackFinderTool.cxx`、`TruthBasedInitialParameterTool.{h,cxx}`
  - `Tracking/Acts/FaserActsGeometry/src/FaserActsAlignmentCondAlg.cxx`、`FaserActsKalmanFilter/python/CKF2Alignment.py`、`FaserActsGeometry/doc/geometry_rotation.md`
- **程序/ABI 机制**：
  1. 旧 MR A 在 `IFaserActsExtrapolationTool` 既有虚表槽 `[4]` 之前插入纯虚 `propagateToGeoModelPlane` 却保持 `DeclareInterfaceID(..., 1, 0)`，静默移位 `trackingGeometryTool()` 与 `getMagneticFieldContext()` 的虚表槽；`IFaserActsTrackingGeometrySvc` 新增纯虚 `geometryRotation()` 也未升版本号。
  2. `package_filters.txt` 编译的 `FaserActsPatternRecognition` 与 `TrackFinders` 工具全部硬编码未旋转 `PlaneSurface({0,0,1})` / `PerigeeSurface`，缺乏 `geometryRotation` 守卫，开启 `--rotateACTS` 会静默产出错误径迹。
  3. `CKF2Alignment.py` 与 `geometry_rotation.md` 声称支持旋转对齐，而 `RootAlignmentDerivativesWriterTool` 在旋转模式返回 `FATAL`；`FaserActsAlignmentCondAlg` `wch.record(std::move(gctx))` 混用 `gctx.release()` 在失败时泄漏；`!529` 在 `TruthBasedInitialParameterTool` 残留 6 行死 include。
- **影响坐标系**：**Both**（ABI 兼容与泄漏影响 `Both`；未适配工具护栏影响 `ON`）。
- **实证证据**：`independent_review.md` §3.2、`selfaudit_mra_mrc.md` `A-1`/`A-2`/`E-5`/`H-3` 完整调用方盘点确证。
- **最小修复**：
  1. `IFaserActsExtrapolationTool::propagateToGeoModelPlane` 与 `propagateToGeoModelZ` 改为**非虚 `inline` 门面方法**（仅调用公有虚函数 `trackingGeometryTool()` 与 `propagate(...)`），`DeclareInterfaceID(IFaserActsExtrapolationTool, 1, 0)` **零 vtable 变更、100% 二进制兼容**。
  2. `IFaserActsTrackingGeometrySvc` 升级 `DeclareInterfaceID(IFaserActsTrackingGeometrySvc, 1, 1)`，在末尾槽追加带默认实现 `virtual bool geometryRotation() const { return false; }`。
  3. 为 9 个未适配的已编译追踪工具补充 `initialize()` `ATH_MSG_FATAL` 旋转守卫；同步更新 `geometry_rotation.md` 与 `CKF2Alignment.py`；清理 `TruthBasedInitialParameterTool` 死 diff 及 `FaserActsAlignmentCondAlg` 智能指针所有权。
- **验证 CTest**：`mra_v2` 全套 **12/12 CTest PASS**。
- **目标 MR**：**MR A** (`a44e6faa`)。

---

## §2 材料图与被动几何缺陷（`MR A` `a44e6faa`、`MR C1` `cf4cf105`、`MR C2` `f7b2d67e`）

### `BUG-11` `[Confirmed Bug | Blocker]`：`!529` 旋转加载未旋转材料图 + `FASERNU-05` 9/12 缺材料 + `FASER-01` `-1200 mm` 错站碰撞 + `FASER-TB01` SIGSEGV

- **源码定位**：
  - 基线缺陷：`master` (`43dc6000`) & `!529` (`da076044`) `FaserActsTrackingGeometrySvc.cxx:88–96`、`FaserActsLayerBuilder.cxx:129,259`；整改前初版 MR A `TransformingJsonMaterialDecorator.h:79–85` & `FaserActsTrackingGeometrySvc.cxx:143–149`。
  - 最终修复：**MR A** (`a44e6faa`) `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/TransformingJsonMaterialDecorator.h:37,99–110`、`Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometrySvc.cxx:98–205`；**MR B0** (`5420395e`) `Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx:54–59,195`。
- **数学/物理机制**：
  1. **`!529` 未变换 `BinUtility`**：旋转系直接用未旋转 `material-maps-alma9.json` 查表，把束流坐标 $z_F \in [-2452, +2452]\text{ mm}$ 误作 `binX`（`±122.88 mm`），径迹全被钳位到边沿框架死材料；内存左乘 $T_A = T_{F\to A} T_F$ 严格满足 $T_A^{-1} p_A \equiv T_F^{-1} p_F$，零二进制文件无损闭合。
  2. **`FASERNU-05` 9/12 硅面丢失（`master` 与旧 MR A 均有）**：PixelPreshower 插入使硅站 Volume ID 从 `{2,25,27,29}` 移至 `{2,26,28,30}`。严格按 GID 查找仅命中 Station 0（`3/12`），Stations 1–3 全为真空，而 8 个被动 `sen=1` 碰撞把旧计数推至 `3+8=11 >= 9`，静默吞掉告警。
  3. **`FASER-01` 静默 `-1200 mm` 错站材料碰撞（`selfaudit_mra_mrc.md` `M-1`）**：3 站几何无 Station 0，硅站移至 `{23,25,27}`。按 GID 查找使 Station 1 (`vol=23`) 真空 (`0/3`)，**Station 2 (`vol=25`) 错套 Station 1 材料（`-1200 mm` 错位）**，**Station 3 (`vol=27`) 错套 Station 2 材料**，且 `6+9=15 >= 9` 零告警。
  4. **`FASER-TB01` (`numStations=1`) 空指针 `SIGSEGV`（`M-3`）**：`FaserActsLayerBuilder` 循环 `iStation = 4 - nStations = 3` 查询不存在的 Station 3 硅片，空指针 `siDetElement == nullptr` 在 `SiDetectorElement::bounds()` 处触发 `0x20` 段错误。
  5. **非 `.json` 路径静默跳过（`M-6`）**：旧 MR A 对不含 `.json` 的路径留 `matDeco = nullptr` 静默变真空。
- **影响坐标系**：**Both**（`FASERNU-05` / `FASER-01` / `FASER-TB01` 影响双帧；`!529` 未旋转图影响 `ON`）。
- **实证证据**：
  - Stage 03/04：`!529` 未旋转图致 `110051` 左尾 `10.543% → 34.151%`；原生查表左乘闭合 `4.69e-13 mm`（相对动量差 `6.66e-16`）。
  - 实时加载 `mra_v2` `libFaserActsGeometry.so` 验证（`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv`，`mra_v2` `66` 行实测，全表合计 `132` 行：每构建 `FASERNU-04` 24 + `FASERNU-05` 24 + `FASER-01` 18）：
    - **`FASERNU-04`**：OFF `12/12`、ON `12/12`（测试点 `(17.23, -12.34)` `Station_1 lay=2 apr=1` 查表 `raw_X0 = lookup_X0 = 0.0261599 X0`，`Station_0 lay=6 apr=1` `17.9823 X0`，`bin=(34,54)` 双帧逐值一致）。
    - **`FASERNU-05`**：OFF **`12/12`**、ON **`12/12`**（`vol={2,26,28,30}` 全部准确挂接，旧版仅 `3/12`）。
    - **`FASER-01`**：OFF **`9/9`**、ON **`9/9`**（`vol={23,25,27}` 准确匹配各自站点，消除 `-1200 mm` 错站碰撞）。
    - **`FASER-TB01`**：干净返回 `StatusCode::FAILURE`（0 `SIGSEGV`）。
- **最小修复（Option 2B-Slim）**：
  1. `TransformingJsonMaterialDecorator.h:37,99–110` 对直接 GID 命中强制施加 **`|z_map - z_srf| <= 5.0 mm` (`kMaxApproach1ZMatchMm`) 守卫**（彻底阻断 `FASER-01` `-1200 mm` 错站碰撞），并对 GID 漂移硅面提供**唯一居中 `approach==1` 未旋转 `z` 回退**（打清晰 `ATH_MSG_WARNING`）。
  2. `FaserActsTrackingGeometrySvc.cxx:103,149–205` 拒绝非 `.json` / `.json.gz` 误配，并在几何构建后执行**强制逐站 `numStations * 3` 硅面材料审计**，任一硅面缺失即 `ATH_MSG_FATAL`。
  3. `FaserActsLayerBuilder.cxx:54–59,195`（**MR B0**）无条件校验 `numStations ∈ {3, 4}` 及 `siDetElement != nullptr`。
- **验证 CTest**：`FaserActsGeometry_FaserActsGeometryMultiEpochMaterial_test_ctest`（覆盖 `FASERNU-04`、`FASERNU-05`、`FASER-01`、`FASER-TB01`）、`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`。
- **目标 MR**：**MR A** (`a44e6faa`) + **MR B0** (`5420395e`，`FASER-TB01` guard)。

---

### `BUG-12` `[Confirmed Bug | Blocker]`：`MR C1` 材料映射流水线损坏（ACTS `v32.0.2` 列主序 JSON、`TrackingGeometryTool` 未接线、离线程 `TTree::Fill` UB）

- **源码定位**：基线 `master` / `!529` / 旧版 MR C `FaserActsMaterialJsonWriterTool.{h,cxx}`、`ActsGeometryConfig.py:138–148`、`FaserActsMaterialMapping_jobOptions.py:19,37–42`、`FaserActsWriteTrackingGeometryConfig{,New}.py`、`FaserActsMaterialMapping.cxx:39–40,136–203`、`FaserActsMaterialTrackWriterSvc.cxx:57–68,145,213–405`；最终修复在 **MR C1** (`cf4cf105`)：
  - `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/MaterialMapJsonNormalization.h:14–75`
  - `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialJsonWriterTool.cxx:35–77`
  - `Tracking/Acts/FaserActsGeometry/python/{ActsGeometryConfig.py, FaserActsMaterialMapping_jobOptions.py, FaserActsWriteTrackingGeometryConfig.py, FaserActsWriteTrackingGeometryConfigNew.py}`
  - `Tracking/Acts/FaserActsGeometry/scripts/validate_or_rotate_material_map.py`
  - `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialMapping.cxx:100,151–220`
  - `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.cxx:22–48,120,276–282`
- **数学/物理与程序机制**：
  1. **ACTS `v32.0.2` JSON 矩阵转置 & `"rotation": null` 缺陷**：`Acts::Transform3JsonConverter::toJson` 默认 `Options::transpose = true`（列主序写出），而 `fromJson` 按行主序读入，导致非对称旋转矩阵 $R \ne R^\top$（如 $R_y(+\pi/2)$）往返变成 $R^\top$；同时单位阵写出 `"rotation": null` 易被朴素脚本遗漏。离线脚本旧版也忽略 `entry["value"]["transform"]` 与 `Volumes` 段（`M-8` / `BUG-31`）。
  2. **配置与运行时断链（`M-4`）**：旧版 `FaserActsMaterialJsonWriterTool` 缺 `m_cfg.context`（`processSensitives=true` 抛 `std::bad_any_cast`），加 `TrackingGeometryTool` 后未在 `ActsMaterialJsonWriterToolCfg` 与两份 `WriteTrackingGeometryConfig` 接线；`FaserActsMaterialMapping_jobOptions.py:19` 导入不存在的 `ActsMaterialStepConverterToolCfg`；三份配置全写错属性大小写 `processnonmaterial`（应为 `processNonMaterial`）。
  3. **`FaserActsMaterialMapping.cxx` 缺陷（`M-11` / `BUG-32`）**：`!529` 缺旋转 context 与 G4 steps 旋转；旧版 `92edaf0d` L136 硬编码 `z_ini = -4000.0`（反向 geantino 错置，且 `±4000.0` 恰好落在 World 边界导致浮点越界），并在事件热循环打印 `ATH_MSG_INFO`。
  4. **`FaserActsMaterialTrackWriterSvc.cxx` 并发与帧缺陷（`M-9` / `BUG-33`）**：后台 `std::thread` 未启 ROOT 线程安全即调用 `TTree::Fill()` / `TFile::Write()`（UB）；忽略 `Fill()`/`Write()` 返回值；在旋转系输出旋转帧 `v_eta ≈ 0`；未检 `surface->intersect(...).closest()` 有效性；分配从不挂 branch 的 6 个死向量 `m_step_*`。
- **影响坐标系**：**Both**（旋转 JSON 转置影响 `ON`；配置崩溃、`TTree` UB、反向 `z_ini`、空 context 影响 `Both`）。
- **实证证据**：`selfaudit_mra_mrc.md` `M-4`/`M-8`/`M-9`/`M-11` 实测复现；**MR C1** (`cf4cf105`) 3 个新增 CTest 覆盖 JSON 行主序往返、`value.transform` + `binUtility.transform` + `Volumes` 校验、配置实例化与映射验证。
- **最小修复**：
  1. 新增 `MaterialMapJsonNormalization.h` 在导出端将 `Surfaces` 与 `Volumes` 的 `transform` 与 `binUtility.transform` 统一归一化为行主序；同步加固 `validate_or_rotate_material_map.py`（处理 `rotation: null`、`value.transform`、`Volumes`、横向偏移与轴唯一性）。
  2. 为 `ActsMaterialJsonWriterToolCfg(configFlags, ...)` 及三份配置正确绑定 `TrackingGeometryTool` 与 `processNonMaterial`，删除不存在的 `ActsMaterialStepConverterToolCfg` 导入。
  3. `FaserActsMaterialMapping.cxx:154–220` 按 `v_imp_faser.z() >= 0 ? -3990.0 : +3990.0` 投影至 World 内安全区并用 `trafo` 变换；降级热循环日志为 `DEBUG`。
  4. `FaserActsMaterialTrackWriterSvc.cxx` 改为 `std::mutex` 串行写盘、检查 `sfIntersection && sfIntersection.position().allFinite()`、逆变换回 GeoModel 帧、检查写盘错误码并移除死 `m_step_*` 向量。
- **验证 CTest**：`FaserActsGeometry_MaterialMapMapping_test_ctest`、`FaserActsGeometry_MaterialMappingConfigs_test_ctest`、`FaserActsGeometry_MaterialMapValidator_test_ctest`（`mrc1_mapping` 16/16 PASS）。
- **目标 MR**：**MR C1** (`cf4cf105`)。

---

### `BUG-13` `[Confirmed Bug | Blocker]`：`MR C2` 被动闪烁体重叠、Veto Y 半长笔误、Station 0 `+5.0 mm` 物理材料面偏移与 `CuboidVolumeBuilder` 双重释放

- **源码定位**：基线 `master` / `!529` / 旧版 MR C `FaserActsLayerBuilder.cxx:108–134,225,304–342`、`CuboidVolumeBuilder.cxx:74,220`；最终修复在 **MR C2** (`f7b2d67e`) `Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx:183–221,332–425`、`Tracking/Acts/FaserActsGeometry/FaserActsGeometry/CuboidVolumeBuilder.h:80`、`src/CuboidVolumeBuilder.cxx`。
- **数学/物理与程序机制**：
  1. **被动闪烁体重合与 Veto 尺寸笔误**：重合闪烁体子体未切分引发 200 条 `Acts::LayerA Layers are overlapping at:` 错误；L198 原代码将 `childshape->getXHalfLength()` 误传给 Y 维。
  2. **Run 15000 IFT `±2 mm` 包络越界**：`CONDBR3 + OFLCOND-FASER-06` Run 15000 下 Station 0 硅片对准偏移 `2.43 mm > 2.0 mm`，越出原始 `±2 mm` 层包络。
  3. **Station 0 `+5.0 mm` 物理材料面位移缺陷（`selfaudit_mra_mrc.md` `M-5`）**：旧版 MR C 直接把 `IFTLayerEnvelopeMarginMm` 从 `2 mm` 拉到 `7 mm`，因 `Station_0` 位于 $z < 0$，`if (|envZInner| > |envZOuter|) std::swap(...)` 使承载高达 **`196.8 X0`**（抽样点 `(17.23, -12.34)` 为 **`17.9823 X0`**，代表乳胶/靶区材料）的 `approach==1` 物理材料面整体下游漂移 **`+5.0 mm`**（`-1883.11 → -1878.11 mm`, `-1851.61 → -1846.61 mm`, `-1820.11 → -1815.11 mm`），改变 OFF 与 ON 双帧的 4-station 散射杠杆臂！
  4. **`CuboidVolumeBuilder` 裸指针 double-free（`M-10`）**：`LayerConfig` 按值浅拷贝裸指针 `Acts::GenericApproachDescriptor*` 并在 `buildLayer()` 交给 `unique_ptr`，重复构建必触发 double-free，中途异常即内存泄漏。
- **影响坐标系**：**Both**。
- **实证证据**：`material_v2.csv`（`mrc2_geometry` `66` 行实测：`FASERNU-04` 24 + `FASERNU-05` 24 + `FASER-01` 18，与 `mra_v2` `66` 行合计 `132` 行）证实 `FASERNU-04`、`FASERNU-05`、`FASER-01` OFF/ON 下 `Station_0` 三个 `approach==1` 材料面**精确保持在 `-1883.11 / -1851.61 / -1820.11 mm`**（与 `mra_v2` 逐位一致，`local_2 = +2 mm`、`raw_X0 = lookup_X0 = 17.9823 X0`），同时 **`0` 层重叠** 且通过 Run 15000 对准边界检验。
- **最小修复**：
  1. `FaserActsLayerBuilder.cxx:360–425` 将对齐 `ProtoLayer` 包络（`±7 mm`）与材料面解耦：构造 **4-approach-surface `GenericApproachDescriptor`**，`approach==1` 固定在标称 `±2 mm` 处（`-1883.11 / -1851.61 / -1820.11 mm`），额外追加无材料被动 `approach==4` 表面位于 `envZInner` 包容 `±7 mm` 对齐位移。
  2. 切分重合被动闪烁体、修正 `childshape->getYHalfLength()`。
  3. `CuboidVolumeBuilder.h:80` 将裸指针替换为 `std::vector<std::shared_ptr<const Acts::Surface>> approachSurfaces`。
- **验证 CTest**：`FaserActsGeometry_FaserActsFrameTransforms_test_ctest`、`FaserActsGeometry_FaserActsGeometryBoundary_test_ctest`、`FaserActsGeometry_FaserActsGeometryBoundaryRotated_test_ctest`、`FaserActsGeometry_FaserActsGeometryMultiEpochMaterial_test_ctest`（`mrc2_geometry` 13/13 PASS）。
- **目标 MR**：**MR C2** (`f7b2d67e`)。

---

## §3 CLI、内存安全与诊断写出器崩溃缺陷（`MR B0` `5420395e` & `MR B3` `5e9777c8`）

### `BUG-14` `[Confirmed Bug | Blocker]`：原生 CLI 崩溃（`faser_reco.py` / `faser_ntuple_maker.py` 实数据 & 4-st `merge`）、CKF2 互斥 Refit 计数与 `Overlay/SelectRDOAlg` 空指针

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `faser_reco.py:211`、`faser_ntuple_maker.py:369–383,408`、`CKF2.cxx`、`OverlayRDOAlg.cxx:75–82,143–148`、`SelectRDOAlg.cxx:134–143,174–183`；最终修复在 **MR B0** (`5420395e`)：
  - `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py:209–211`
  - `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py:367–385,403–405`
  - `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.{h,cxx}:368`
  - `Tracker/TrackerRecAlgs/OverlayRDO/src/{OverlayRDOAlg.cxx, SelectRDOAlg.cxx}`
- **程序机制**：
  1. `faser_reco.py:211` 打印 `{args.config}` 引发 `AttributeError`（实际参数为 `args.cond`），阻断全部 `--cond` 原生调用。
  2. `faser_ntuple_maker.py:408` 向实数据 `NtupleDumperAlg` 传递已在上游删除的属性 `DoOverflowFilter`，导致 Phase F 3/3 实数据原生 CLI 全崩（`C-2`）。
  3. `faser_ntuple_maker.py:372–383` 4-station `--useIFT --CKFTrackType merge` **双重损坏**（`C-1`，纠正了 `independent_review.md` §2.2）：`merge_kwargs` 键名写成不存在的 `CKFTrackCollectionWithoutIFT` 等（应为 `TrackCollectionForward`/`TrackCollectionBackward`/`MergeTrackCollection`），且 L379 调用 `MergeTrackCfg(configFlags)` 根本未传入 `**merge_kwargs`！
  4. `CKF2` 原日志缺少互斥 refit 统计，导致外部分析器漏报 refit 失败；`OverlayRDOAlg`/`SelectRDOAlg` 对 `dynamic_cast<const Trk::CurvilinearParameters*>` 及 `upstreamParameters`/`fitQuality()`/`trackStateOnSurfaces()` 未判空解引用。
- **影响坐标系**：**Both**（零物理漂移安全前置修复）。
- **实证证据**：`selfaudit_mra_mrc.md` `C-1`/`C-2` 与 `selfaudit_mrb_mrd.md` `B2-4`；`NtupleDumper_FaserNtupleMakerCLI_test_ctest` 端到端覆盖实数据 CLI、4-st `merge` 接线与 `--overflowFilt` 弃用告警；Phase F-v2 Part 1 192/192 分片全部通过 CKF2 互斥 refit 闭合检验（`0` closure failures）。
- **最小修复**：改 `{args.cond}`；移除 `DoOverflowFilter` 并在传 `--overflowFilt` 时打弃用告警；修正 `merge_kwargs` 键名并传 `MergeTrackCfg(configFlags, **merge_kwargs)`；在 `CKF2.cxx:368` 输出互斥计数 `not_attempted + succeeded + failed == selected` 及 `fallback_ckf + no_output == failed`；`Overlay/SelectRDOAlg` 改用多态 `clone()` 并补齐空指针守卫。
- **验证 CTest**：`NtupleDumper_FaserNtupleMakerCLI_test_ctest`（`mrb0_prereq` 7/7 PASS）。
- **目标 MR**：**MR B0** (`5420395e`)。

---

### `BUG-15` `[Confirmed Bug | High]`：`MeasurementCalibratorAdapter` 悬垂引用 UB + `KalmanFitterTool` 判空前解引用与 `sourceLink` Use-After-Move (`H-1`)

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `ActsInterop/Measurement.h:92`、`KalmanFitterTool.cxx:314–390`；最终修复在 **MR B0** (`5420395e`) `Tracking/Acts/ActsInterop/ActsInterop/Measurement.h:92`、`Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx:331–415`。
- **程序机制**：
  1. `MeasurementCalibratorAdapter` 以 `const MeasurementCalibrator&` 绑定调用方传入的临时对象 `MeasurementCalibrator()`，分号处即析构构成悬垂引用 UB（ASan `-fsanitize-address-use-after-scope` 100% 触发）。
  2. `KalmanFitterTool.cxx` 3 个 `getMeasurementsFromTrack` 重载均在 `if (clusterOnTrack)` **之前**执行 `clusterOnTrack->prepRawData()`（遇非 SCT 测量即 SIGSEGV），且 `ThisMeasurement(Acts::SourceLink{std::move(sourceLink)}, ...)` 之后又执行 `sourceLinks.push_back(sourceLink)`（use-after-move）。
- **影响坐标系**：**Both**（零物理漂移纯内存安全修复）。
- **实证证据**：ASan 实测与 `selfaudit_mra_mrc.md` `H-1`；`KalmanFitterCovarianceInflation_test::testMeasurementCalibratorMultiSeedLifetime`。
- **最小修复**：`MeasurementCalibrator m_calibrator;` 改按值持有；将 `prepRawData()` 移入 `if (clusterOnTrack)` 并检查 `cluster != nullptr`；消除 move 后复用。
- **验证 CTest**：`Reconstruction_ProdRecoPilotTracks_ctest`（`mrb0_prereq` 7/7 PASS）、`FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest`。
- **目标 MR**：**MR B0** (`5420395e`)。

---

### `BUG-16` `[Confirmed Bug | Blocker]`：`RootSeedWriteTool` 实数据崩溃、越界读、`m_t_p/pT` 跨事件污染、`production_vertex()` 空指针与旋转帧错位

- **源码定位**：基线 `master` (`43dc6000`) & `!529` & 旧 MR A `RootSeedWriteTool.{h,cxx}`；最终修复在 **MR B3** (`5e9777c8`) `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.cxx:47,366,387–413,518–521,611,689–703`、`RootSeedWriteTool.h`、`WriterDiagnosticHelpers.h`、`TruthExtrapolationHelpers.h`。
- **程序/物理机制**：
  1. 实数据 (`isMC=false`) 仍解引用空 `*simData` 崩溃，且无条件初始化 MC `ReadHandleKey` 破坏 AthenaMT 依赖；MC 无效 `SiHit` 句柄亦未判空。
  2. `clusters[i]` 遍历 `seed.clusterSet` 无 `i < clusters.size()` 边界检查（独立于 B2 时稀疏 `s_indexMap` 引发堆越界 SIGSEGV，即 `B3-2`）且未判 `cluster`/`detectorElement()` 为空。
  3. 遗漏 `m_t_p.clear()` / `m_t_pT.clear()`（`W-1`），从第 2 事例起无限累积并致并行向量错位。
  4. 无条件解引用 `particle->production_vertex()->position()`（`W-2`），遇无产生顶点 HepMC 粒子即 SIGSEGV。
  5. `std::numeric_limits<int>::quiet_NaN()` 恒求值为 `0`（`B3-4`），与合法下标/计数冲突；未初始化裸指针 `TFile*`/`TTree*`（`W-6`）；旋转模式下以 $z_A$ 算 `pT`/`eta` 得 `pT ≈ p_total, eta ≈ 0`（`AB-1`/`W-4`）；硬编码 `Forward` 真值外推在 `targetZ < vertex.z()` 时失败。
- **影响坐标系**：**Both**（旋转系额外叠加 `pT`/`eta` 轴错误）。
- **实证证据**：`selfaudit_mra_mrc.md` `W-1..W-6`、`selfaudit_mrb_mrd.md` `B3-2`/`B3-4`/`B3-8`/`AB-1`；`RootSummaryAndSeedWriter_test` 全覆盖。
- **最小修复**：按 `useMCKeys` 条件初始化 MC handles 并判空 `simData`/`siHit`；加 `i < clusters.size()` 与 `detectorElement() != nullptr` 守卫；补 `m_t_p/pT.clear()`；判空 `production_vertex()`；改用显式整型哨兵 `-1` 与 `nullptr` 成员初始化；经 `trafo.linear().transpose()` 转回 GeoModel 帧算 `pT`/`eta`，委托 `TruthExtrapolationHelpers.h` 按带符号方向外推。
- **验证 CTest**：`FaserActsKalmanFilter_RootSummaryAndSeedWriter_test_ctest`（PASS）。
- **目标 MR**：**MR B3** (`5e9777c8`)。

---

### `BUG-17` `[Confirmed Bug | Blocker]`：`RootTrajectorySummaryWriterTool` 分支错行、`--noIFT` `identifierMap->at()` 崩溃、空 `cluster`、`m_t_charge` `NaN→int` UB 与未护卫 `effective*`

- **源码定位**：基线 `master` (`43dc6000`) & `!529` & 旧 B3 `RootTrajectorySummaryWriterTool.{h,cxx}`；最终修复在 **MR B3** (`5e9777c8`) `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx:138,264,327,372,435–480,552–569,609,772`、`WriterDiagnosticHelpers.h`。
- **程序/物理机制**：
  1. `if (!truthParameters) continue;` 在真值外推失败时跳过后续 `push_back`，破坏 TTree 并行向量逐径迹等长不变量（`independent_review.md` §3.3）。
  2. `--noIFT` 4-station MC 时 `SCT_Hits` 含 Station 0 hits 而 ACTS `identifierMap` 仅含 Stations 1–3，`identifierMap->at(id)` 第 1 事例即抛 `std::out_of_range` 中止作业（`B3-1`）。
  3. `m_writeMeasurements` 循环未判 `cluster == nullptr` 即传给 `identifyContributingParticles` 与 `localPosition()`（`B3-C2`）；未检 `production_vertex()` 空指针；`counts > 1` 直接 `throw` 中断整作业。
  4. `m_t_charge` 为 `std::vector<int>` 却推入 `float NaN`（UB，x86-64 写入 `-2147483648` `INT_MIN`，`B3-3`）；`NaNint` 实为 `0`（`B3-4`）；未检 `hasProjector() && hasCalibrated()` 即调用 `effectiveProjector/Calibrated`（`B3-5`）；旋转模式下 `pT`/`eta` 绕 $z_A$ 且混存 GeoModel 与 ACTS 全局坐标（`AB-1`/`W-4`）。
- **影响坐标系**：**Both**。
- **实证证据**：`independent_review.md` §3.3、`selfaudit_mrb_mrd.md` `B3-C2`/`B3-1`/`B3-3`/`B3-4`/`B3-5`/`AB-1`；`RootSummaryAndSeedWriter_test` 验证。
- **最小修复**：删除 `continue` 改写 `NaN`/哨兵对齐向量；用 `lookupGeometryIdentifier(identifierMap.get(), id)` (`find` 替代 `at`)；补全 `cluster`/`element`/`production_vertex()`/`hasProjector()` 守卫；`t_charge` 用整型哨兵 `0`/`-999` 配合有限检查；`counts > 1` 改为 `ATH_MSG_WARNING`；统一 GeoModel 帧计算 `pT`/`eta`/全局坐标。
- **验证 CTest**：`FaserActsKalmanFilter_RootSummaryAndSeedWriter_test_ctest`（PASS）。
- **目标 MR**：**MR B3** (`5e9777c8`)。

---

### `BUG-18` `[Confirmed Bug | Blocker]`：`RootTrajectoryStatesWriterTool` `rMax_fit[3]` 栈溢出、双重 `new TTree` 泄漏、单位错配、空 `cluster` 与 `siHitMap.count()`

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `RootTrajectoryStatesWriterTool.cxx:51,57,378,418,438,477,640`；最终修复在 **MR B3** (`5e9777c8`) `Tracking/Acts/RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx:42,52,94,503,641–880`、`RootWriterTools/TrajectoryStateHelpers.h`。
- **数学/物理与程序机制**：
  1. `std::array<double, 3> rMax_fit` 在 `ipar = 3` (`eUnbiased`) 发生确定性栈缓冲区溢出 UB；L51/L57 连续两次 `new TTree` 泄漏首个对象。
  2. `res_eQOP`/`pull_eQOP` 用 `GeV^-1` 减 `MeV^-1`（差 `1000×`）；`res_eT`/`pull_eT` 用 `c*t [mm]` 减 `t [ns]`（差 `299.79 mm/ns`）；`eUnbiased` 对 $(H C_{\text{smt}} H^\top - V)$ 求逆无奇异性检查。
  3. `siHitMap.count(...)` 在 `std::map<..., std::vector<...>>` 上恒为 `0`/`1` 而非 `vec.size()`，使多 hit 晶圆真值均值翻倍（`W-5`）。
  4. 无条件调用 `getUncalibratedSourceLink()`、`cluster->identify()`、`element->transformHit()` 及 `effectiveProjector/Calibrated`（`B3-C1`/`B3-5`）；实数据分支向量错位；旋转模式 `m_eta` 仍绕 $z_A$ 计算（`AB-1`）。
- **影响坐标系**：**Both**。
- **实证证据**：Stage 17/18 V5 修复后 `res_eQOP` 中位归零（`-2.8e-5` 至 `-1.1e-4 GeV^-1`）、`0` 无穷 pull；`RootTrajectoryStatesWriter_test` 验证全部单位、周期 $\phi$、无偏态 `LDLT`、空 `cluster`/缺 projector 守卫及旋转帧 `pT`/`eta`。
- **最小修复**：`rMax_fit` 扩为 `std::array<double, eSize>`；删重复 `new TTree`；抽取 `TrajectoryStateHelpers.h` 统一单位、周期差与 `LDLT` 正定保护；守卫 `hasUncalibratedSourceLink()`、`cluster`/`element`、`hasProjector() && hasCalibrated()`；用 `vec.size()` 替代 `.count()`；转回 GeoModel 帧计算 `pT` 与 `m_eta`。
- **验证 CTest**：`RootWriterTools_RootTrajectoryStatesWriter_test_ctest`（PASS）。
- **目标 MR**：**MR B3** (`5e9777c8`)。

---

### `BUG-19` `[Confirmed Bug | Major]` & `BUG-19b` `[Convention Defect | Medium]`：`RootAlignmentDerivativesWriterTool` 越界穿透、180° 翻转模块被丢弃与 `par_qop` 命名约定

- **源码定位**：基线 `master` (`43dc6000`) & `!529` & `92edaf0d` `RootAlignmentDerivativesWriterTool.cxx:130,148,230–247,294–315,573–616`；最终修复在 **MR B3** (`5e9777c8`) `Tracking/Acts/FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.cxx:267–289,355–367`、`src/WriterDiagnosticHelpers.h:51–76`。
- **数学/物理机制**：
  1. **`BUG-19`（已确证缺陷）**：(a) 循环内每有效 state 重置 `save = true` 覆盖前面 state 的越界标记；(b) `NaN` 穿透 `fabs(v) > limit`；(c) 12 个对齐导数未检查传播失败哨兵 `-9999.`/`-99999.`；(d) 非对称阈值 `|deri_x_x - 1.0| <= 2.0` 对本地 `loc0` 朝 $-Y_F$ 的 **180° 翻转硅模块**（`deri_x_x ≈ -1.005`）判 `|-1.005 - 1.0| = 2.005 > 2.0`，直接丢弃整条对齐径迹（`B3-7`）；(e) 未守卫 `sqrt` 非负且 `trackid++` 在截断前递增阻断次径迹评估。
  2. **`BUG-19b`（命名/约定缺陷，保留数值兼容）**：分支名 `*_par_qop` 实际扰动 $u = p/q$（`±1 GeV`）产出 $\partial(\text{loc}_0)/\partial(p/q) = -(q/p)^2 \partial(\text{loc}_0)/\partial(q/p)$（单位 `mm/GeV`）。为免破坏已有 Millepede 消费端，保留数值定义并在源码/文档明确写清。
- **影响坐标系**：**Both**（旋转模式目前由 `MR A` `FATAL` 护栏显式拒绝，避免误用）。
- **实证证据**：`selfaudit_mrb_mrd.md` `B3-7`；`RootAlignmentDerivatives_test` 验证 `areAlignmentParamDerivativesValid`（含 `-1.005` 翻转模块接受、`NaN` 拒绝）与 `areAlignmentDofDerivativesValid`（`-9999.`/`-99999.` 哨兵拒绝）。
- **最小修复**：改用 `bool hasValidState = false; bool allStatesValid = true;` 不再循环重置；在 `WriterDiagnosticHelpers.h` 实现对称 `std::abs(deri_x_x) <= 3.0` 与全有限/哨兵检验；守卫 `sqrt` 并后移 `trackid++`；文档化 `par_qop` 的 $p/q$ 导数约定。
- **验证 CTest**：`FaserActsKalmanFilter_RootAlignmentDerivatives_test_ctest`（PASS）。
- **目标 MR**：**MR B3** (`5e9777c8`)。

---

### `BUG-20` `[Confirmed Bug | Major]`：`TruthPDGHelpers.h` ACTS `v32.0.2` `findParticleData` 恒空 + 暗光子 `PDG=32` 错映带电 `muon()` 与核碎片 `q=0`

- **源码定位**：整改前初版 B3 `TruthPDGHelpers.h:29–142`（及 `master` 硬编码 `pdg > 0 ? -1 : 1`）；最终修复在 **MR B3** (`5e9777c8`) `Tracking/Acts/TrackingTruthUtils/TrackingTruthUtils/TruthPDGHelpers.h:28–65`。
- **数学/物理与程序机制**：
  1. CVMFS ACTS `v32.0.2` 中 `Acts::findParticleData(...)` **无条件返回 `std::nullopt`**（实际查表函数为 `Acts::findMass(...)`）。
  2. 旧版硬编码 switch 表把所有 Geant4 核碎片（`d, t, 3He, alpha, 12C, 184W`）、粲/底重子（`Lambda_c+, Sigma_c++, Xi_b-`）与带电共振态（`rho+, Delta++`）全部判为中性 `q = 0`；同时 `actsParticleHypothesis` 的 `default:` 分支把所有未列举中性粒子——包括 FASER 信号**暗光子 `PDG = 32`**、$J/\psi$ (`443`)、$\Lambda_b^0$ (`5122`)——全部错映为带电 `Acts::ParticleHypothesis::muon()`（`|q| = 1`），与 `pdgToCharge(32) == 0.0` 自相矛盾！
- **影响坐标系**：**Both**。
- **实证证据**：`selfaudit_mrb_mrd.md` `B3-6` 编译对照 CVMFS `TruthUtils/AtlasPID.h` & `Acts/Definitions/ParticleData.hpp` 实测确证；`TruthPDGHelpers_test` 实测覆盖 `e/mu/pi/K/p/tau`、暗光子 `32`、中性介子/重子、核碎片（`alpha` `q=+2`、`12C` `q=+6`）及 `PDG=0/INT_MIN`。
- **最小修复**：`pdgToCharge` 委托 Athena `MC::charge3(pdgId) / 3.0`（含 `0`/`INT_MIN` 守卫）；`actsParticleHypothesis` 使用 `Acts::findMass(absPdg)`，中性返回 `photon()`/`pion0()`/`geantino()`，`|q| == 1` 用精确 ACTS 质量，`|q| > 1` 构造 `Acts::ParticleHypothesis(pdg, mass, Acts::AnyCharge(std::abs(q)))`。
- **验证 CTest**：`TrackingTruthUtils_TruthPDGHelpers_test_ctest`（PASS）。
- **目标 MR**：**MR B3** (`5e9777c8`)。

---

## §4 种子生成与 CKF2 寻迹缺陷（`MR B0` `5420395e` & `MR B2` `6127061e`）

### `BUG-21` `[Confirmed Bug | Blocker]`：`CKF2` `unsigned nSeed` 恒 `0` 致 `trackGroup = UINT_MAX` + `MinNumberMeasurements` 未接线（保留 `<= 12` 嵌合鬼径迹剪枝）+ `NaN` 排序与死 `m_fitter`

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `CKF2.h:71`、`CKF2.cxx:84–86,207,229,243,262`、`CombinatorialKalmanFilterAlg.cxx:160`；最终修复在 **MR B0** (`5420395e`) `CKF2.cxx:244`（`seedNumber(track) = static_cast<unsigned int>(iseed);`）与 **MR B2** (`6127061e`) `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.cxx:50,295–310`、`CircleFitTrackSeedHelpers.h`（`selectNonOverlappingTracks`）。
- **程序/物理机制**：
  1. `unsigned int nSeed = 0;` 从未递增，`seedNumber(track) = nSeed - 1;` 无符号下溢把每条径迹的 `trackGroup` / `seed_nr` 写成 **`4294967295` (`UINT_MAX`)**（`independent_review.md` §3.4）。
  2. **`MinNumberMeasurements` 未接线及 `<= 12` 嵌合鬼径迹（chimeric ghost）物理机制（`B2-1`）**：`master` 中 `m_minNumberMeasurements`（默认 `12`）从未接入次级径迹剪枝，而是硬编码为 `p.nMeasurements <= 12`。前期修订版曾误将 `<= 12` 视为 off-by-one 缺陷并改为严格 `< minSecondaryMeasurements`（放行 12-hit 次级径迹），但 **Phase F-v2 Part 2 验证（`B6` 与 `B7` 在 `P4` 双径迹 overlay 与 `P3` 暗光子样本上）立即暴露出 `master` 的 `<= 12`（同时存在于 `CKF2.cxx:262` 与 `CombinatorialKalmanFilterAlg.cxx:160`）并非 off-by-one 缺陷**：在每站含 6 片硅传感器的三站追踪器（3-station tracker）中，一条从 Track A 窃取 1 站（6 hits）并从 Track B 窃取 1 站（6 hits）的 2-station **嵌合鬼径迹**恰好拥有 **`6 + 6 = 12` hits**，且与每条真实径迹共享 `<= 6` hits，因此重叠判定 `(clusterSet & selected).count() > 6` 无法将其拦截。放行 12-hit 次级径迹导致 `B6` 中 `lt >= 3` 嵌合鬼径迹暴增 **`5.9×`**（`10004X_b00`：`260 → 1,534`，使 `small |dY0| < 2 mm` 效率从 `85.67% → 73.04%`，并令 `P3` 假径迹率上升 **`+2.45 pp`**），同时也使 `B7` ON 模式相对 Part 1 `ON_FullB1` 在 `small |dY0| < 2 mm` 上下降 **`-1.3` 至 `-3.5 pp`**。
  3. `allTracks.sort` 缺 `std::isfinite` 守卫（`NaN chi2` 违反严格弱序 UB）；构造从未使用的死成员 `m_fitter`。
- **影响坐标系**：**Both**。
- **实证证据**：
  - `independent_review.md` §3.4、`selfaudit_mrb_mrd.md` `B2-C1`；
  - **Phase F-v2 Part 2 实机 Athena 因果验证**：在 `mra_plus_mrb_v2` OFF 模式下对 `10004X_b00` 前 1,500 事例设置 `MinNumberMeasurements=13`（等效 `<= 12`），实测 `lt == 2` 从 `1,349 → 1,384`（精确匹配 `B4 = 1,384`）、`lt >= 3` 从 `50 → 6`（精确匹配 `B4 = 6`），100% 因果闭环证实 `<= 12` 为嵌合鬼径迹抑制关键阈值；
  - 最终 `MR B2` (`6127061e`) 经 `CircleFitTrackSeedFixes_test::testSecondaryTrackPruningB21` 验证：12-hit `6+6` 嵌合鬼径迹被剪除、13-hit 三站次级径迹被保留、首条 `allTracks.front()` 无条件保留以维持 2-station / Pilot Data 主径迹兼容、以及自定义 `minSecondaryMeasurements` 阈值行为正确。
- **最小修复**：`seedNumber(track) = static_cast<unsigned int>(iseed)`（MR B0）；`CKF2.cxx:295–310` 接线 `MinNumberMeasurements`（替代硬编码 `12`，默认 `12`，`<= 0` 钳位至 `0UL`）并在 `selectNonOverlappingTracks` 中使用 **`<= minSecondaryMeasurements`** 保留 `master` 精确的 2-station `6+6=12` 嵌合鬼径迹剔除语义，同时无条件保留 `allTracks.front()` 维持 2-station / Pilot Data 兼容；排序加 `std::isfinite` 守卫并删除死 `m_fitter`。
- **验证 CTest**：`FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest`（含 `testSecondaryTrackPruningB21`，PASS）。
- **目标 MR**：**MR B0** (`5420395e`，`iseed`) + **MR B2** (`6127061e`，配置接线/剪枝/排序/死代码)。

---

### `BUG-22` `[Confirmed Bug | Critical]`：`CircleFitTrackSeedTool` MT 竞态、去重死循环、共线 `NaN` 排序、$O(N^2)$ 嵌套循环、过早降站回退与负先验未拦截

- **源码定位**：基线 `master` (`43dc6000`) & `!529` & 旧 B2 `CircleFitTrackSeedTool.{h,cxx}`、`CircleFit.cxx`、`LinearFit.h`；最终修复在 **MR B2** (`6127061e`) `Tracking/Acts/FaserActsKalmanFilter/src/{CircleFitTrackSeedTool.h, CircleFitTrackSeedTool.cxx:207–290, CircleFitTrackSeedHelpers.h, CircleFit.cxx, LinearFit.h}`。
- **数学/物理与程序机制**：
  1. **静态全局 map 致 AthenaMT `SIGSEGV`**：`s_indexMap`/`s_spacePointMap` 为 `static`，多线程并发写入直接破坏堆内存。
  2. **去重死循环与稀疏索引**：`selectNonOverlappingSeeds` 未无条件 `pop_front()` 可挂死；屏蔽 cluster 致稀疏索引与 `used_clusters` 错位。
  3. **共线高动量 `NaN` 排序 UB**：单遍 Taubin 圆拟合在 $R \to \infty$ 出现 $0/0$ 奇异抵消，`getY()` 负根号产 `NaN`，破坏 `std::list::sort` 严格弱序。
  4. **`Segment` $O(N^2)$ 嵌套循环与空指针（`B2-2`）**：原 `for (i = 1; i < trackParameters()->size(); ++i)` 误嵌套在 `trackStateOnSurfaces()` 循环内，将 `clPositions`/`clMomentum` 重复推入 $N_{\text{TSOS}}\times$（18–24×）且未判 `trackParameters()->at(i) != nullptr`。
  5. **过早降站回退（`B2-C2`）**：原代码在剔除 `isValid == false` 无效种子前即检查 `if (seeds.size() < 2)`，若 $\ge 2$ 条高站组合无效则永不回退低站，整事例输出 `0` seeds。
  6. **屏蔽测量污染（`B2-3`）与非法先验未拦截（`BUG-09`）**：原代码在 `maskedLayers`/空 cluster 跳过之前即 `Measurements.push_back`，拉偏 `t_truthHitRatio`；未检验 `m_cov* > 0` 与 `m_std_cluster > 0`。
- **影响坐标系**：**Both**。
- **实证证据**：Stage 18 实测 4-thread AthenaMT `master` 直接 **`SIGSEGV`**，修复后 `0 crash`；Stage 04-latest 实测 `110051` 存在 **750 条 `NaN`-chi2 seeds**；`CircleFitTrackSeedFixes_test` 全项通过（覆盖 MT 无静态、密集索引、去重终止、2-pass Taubin + 20 TeV 直线回退、$O(N)$ `extractSegmentClusterParameters`、全高站无效时的降站回退及非法协方差拒绝）。
- **最小修复**：移除 `static` 改局部变量与密集索引；`selectNonOverlappingSeeds` 无条件 `pop_front()`；`CircleFit` 改 2-pass 中心化 + 20 TeV 直线回退；将 `extractSegmentClusterParameters` 移出 TSOS 循环并判空；在 `go()` 仅压入 `cand.isValid` 种子后再做降站判断；后移 `Measurements.push_back` 至 `maskedLayers` 之后；在 `initialize()` 校验 6 个 `m_cov*` 与 `m_std_cluster` 均满足 `std::isfinite(v) && v > 0.0`。
- **验证 CTest**：`FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest`（`mrb_seeding_v2` 18/18 PASS）。
- **目标 MR**：**MR B2** (`6127061e`)。

---

## §5 卡尔曼拟合器、Refit、协方差缺陷与 Phase F-v2 Part 1 单因素归因（`MR B1` `d7e13cca`）

### `BUG-23` `[Confirmed Bug | Critical]`：`KalmanFitterTool` 双重仅对角膨胀、未输运 `-10 mm` 平面、`B1-1` `loc0` 反转与 `B1-2` 钳位 `inputVector` 失配

- **源码定位**：基线 `master` (`43dc6000`) & `!529` & 整改前初版 B1 `KalmanFitterTool.{h,cxx}`；最终修复在 **MR B1** (`d7e13cca`) `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.h:143–146`、`KalmanFitterTool.cxx:88,160,944–1040`、`KalmanFitterHelpers.h`、`python/CKF2Config.py:47–48`。
- **数学/物理机制**：
  1. **双重 `10×` 仅对角膨胀（`F2`）**：`master` 在 `getParametersFromTrack` 仅将对角元 `cov(i,i) *= 10`，随后 `fit()` 再整矩阵 `cov *= 10`（净结果：对角 `100×`、非对角 `10×`，把相关系数压扁 $10\times$，撕裂误差椭圆主轴）。
  2. **未输运 `-10 mm` 参考面与缺 IFT 钳位（`F4a`/`F4b`）**：`master` 把参考面前移 `-10 mm` 却直接拷贝旧平面 `(y, x)` 与协方差，且对 4-station IFT ($z_F \approx -1860\text{ mm}$) 无受限几何边界钳位。
  3. **`B1-1` 独立 `master` 下 `CurvilinearUVT` `loc0` 反转**：旧 B1 在未合入 MR A Option II 时把 `master` 原始晶圆协方差（`loc0 = +y_F`）塞进 Athena `CurvilinearUVT`（`u_F = -y_F`）再输运至目标面（`u_D = +y_F`），把第 0 行/列乘 `-1` 翻转全部 `loc0` 非对角相关项！将 MR B1 堆叠于 `BASE_A` 并改用 `localPreservingGeoModelToActsCovariance`（`KalmanFitterTool.cxx:998–1014`）彻底消除该缺陷。
  4. **`B1-2` 钳位 `origin` 未移 `inputVector`**：旧 B1 在 `clampAndMakeTargetPlane` 钳位了 `origin` 后仍把调用方传入的 `inputVector` 直接赋给钳位平面；最终版（`KalmanFitterTool.cxx:1030–1040`）当钳位改变了 `origin` 时同步输运 `inputVector`。
- **影响坐标系**：**Both**（但下方 Phase F-v2 Part 1 单因素归因证实在 `OFF` 极点奇异系启用 `F2` 会显著伤害多径迹 P4/P3 与 `dtx`，因此 **MR B1 默认门控 `FullMatrixSeedInflation = rotate_acts`、`RefitTransportMode = 2 if rotate_acts else 0`**）。
- **验证 CTest**：`FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest`（PASS）。
- **目标 MR**：**MR B1** (`d7e13cca`)。

---

### `BUG-24` `[Confirmed Bug | High]`：`CKF2Config.py` / `TI12CKF2Config.py` `covLoc0` 与 `covLoc1` 写反 (`F3`) 及未旋转专用配置范围标注

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `CKF2Config.py:55–56`、`TI12CKF2Config.py:51–52`、`CKF2Alignment.py`、`FaserActsKalmanFilterConfig.py:98–99`；最终实现在 **MR B1** (`d7e13cca`)：`CKF2Config.py:49–77` 与 `TI12CKF2Config.py` 实施 `rotate_acts` 门控 `covLoc0/1` 修正，而仅支持未旋转模式的 `CKF2Alignment.py`（1 行注释）与旧 `FaserActsKalmanFilterConfig.py`（2 行注释，`B1-5`，因 `FaserActsKalmanFilterAlg` 拒绝 `ActsGeometryRotation=True`）明确文档化未旋转限定范围并保留 `master` OFF-mode `covLoc0/1`。
- **精确数值与物理定义（消除膨胀前后混用）**：
  - `makeTargetPlaneSurface` 在 OFF 与 ON 双帧均定义目标面 `loc0 = +y_F`（精细弯曲轴，硅条分辨率 $\sigma_{\text{loc0}} = 1.9\times 10^{-2}\text{ mm} = 19\,\mu\text{m}$）、`loc1 = +x_F`（粗糙立体角轴，$\sigma_{\text{loc1}} = 0.9\text{ mm}$），`initial_variance_inflation = [100, 100, 100, 100, 1000]`（标准差放大 `10×`）：
    - **`master` / OFF 基线（写反）**：膨胀前 `(0.9, 0.019) mm`，膨胀后有效标准差 **`(9.0, 0.19) mm`**（方差 `covLoc0 = 81.0 mm²`, `covLoc1 = 0.0361 mm²`）；`covPhi`：OFF = `100 × (3.3e-2)² = 0.1089 rad²`，ON = `100 × (2.9e-4)² = 8.41e-6 rad²`。
    - **物理修正（`F3` / ON 默认）**：膨胀前 `(0.019, 0.9) mm`，膨胀后有效标准差 **`(0.19, 9.0) mm`**（方差 `covLoc0 = 0.0361 mm²`, `covLoc1 = 81.0 mm²`）。
- **影响坐标系**：**Both**（ON 模式下显著收益且 0 refit 失败；OFF 模式下会诱发 `7` 例 `refit_failed` 且 P3 POCA 微降 `-0.750 pp`，故 `CKF2Config.py:66–75` 默认在 `rotate_acts == True` 时启用修正，OFF 保留 `master` 基线）。
- **实证证据**：Stage 04-latest `110051` 种子跨径迹串扰 `23.52% → 6.30%`；Phase F-v2 Part 1 ON 模式下 `ON_onlyF3` 使 P4 overlay `+0.290 pp`（`small_dY0` `+1.902 pp`）、P3 POCA `+0.650 pp`、`total_errors` `-316`。
- **验证 CTest**：`FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest`（PASS）。
- **目标 MR**：**MR B1** (`d7e13cca`)。

---

### `BUG-25` `[Confirmed Bug | Critical]`：`!530` `removeIFTClusters` `z < -2000` 100% 失效 (`F5`) + 预更新 `state.chi2() == 0` 死代码 (`F6`) + `B1-6` 无偏残差污染

- **源码定位**：基线 `master` (`43dc6000`) & `!529` `TrackFitterFunction.cxx:11,25`；最终修复在 **MR B1** (`d7e13cca`) `Tracking/Acts/FaserActsKalmanFilter/src/TrackFitterFunction.h:76–167`、`KalmanFitterTool.cxx:268–310`。
- **数学/物理机制**：
  1. **`F5`（`UseStationIdForIFT`）**：`!530` 将 `removeIFTClusters` 条件改为 `z < -2000`，而 `FASERNU-04`/`05` 真实 IFT 位于 $z_F \in [-1915, -1805]\text{ mm}$（中心 `-1860.15 mm`），`z < -2000` 对 **100% 真实 IFT clusters 恒假**。
  2. **`F6`（`UsePreUpdateInnovationChi2`）**：ACTS `v32.0.2` 在 `GainMatrixUpdater` **之前**调用 `OutlierFinder`，此时 `state.chi2()` 恒为 `0.0`，离群点剔除完全死代码。正确检验量为预更新创新马氏距离平方 $\chi^2_{\text{innov}} = r^\top (V + H P_{\text{pred}} H^\top)^{-1} r > 10000 \cdot \text{dim}$（带单轴 `eBoundPhi` 周期包裹守卫 `B1-7` 与 `LDLT` 奇异性检查）。
  3. **`B1-6`（`getUnbiasedResidualImpl` 离群点污染）**：旧 B1 激活 `F6` 后，`getUnbiasedResidualImpl` 返回所有带 `OutlierFlag` 的 state，把其他站点因 $\chi^2 > 10000$ 剔除的 hit 混入目标层的无偏残差。最终版（`KalmanFitterTool.cxx:278–310`）在无偏残差评估中将 `StateChiSquaredPerNumberDoFCut` 设为 `+inf` 并二次核对 `isExplicitlyExcludedCluster(cluster)`。
- **影响坐标系**：**Both**（`F5` 与 `F6` 在 OFF 与 ON 默认全开）。
- **实证证据**：`KalmanFitterCovarianceInflation_test` 实测 `F5` 将真实 IFT 剔除率从 `0%` 提至 `100%`、`F6` 在真实 ACTS `KalmanFitter` 正确剔除 `120σ` 离群点、`B1-6` 不混入非目标站点；Phase F-v2 Part 1 实测 `OFF_onlyF6` 相对 `OFF_Base` 在 P4/P3/3-st/4-st 上 **`0.000 pp` 零退化**（证伪了早期对 `F6` 导致 P3/P4 损失的猜测）。
- **验证 CTest**：`FaserActsKalmanFilter_KalmanFitterCovarianceInflation_test_ctest`（PASS）。
- **目标 MR**：**MR B1** (`d7e13cca`)。

---

### §5.1 Phase F-v2 Part 1（`192/192` 分片）`MR B1` 精确单因素归因（`F2`–`F6`，OFF vs ON）

数据来源：冻结档案 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/phase_f_summary.json`（16 臂 × 12 分片 = 192 分片，100% 完成，`0` refit closure 失败；样本含 3-st/4-st $\mu^\pm$ 前/后向各 1,000 事例、P3 暗光子 2,000 事例、P4 双径迹 overlay `110,875` 事例）：

| 臂名（相对基线变更） | 3-st 前向效 / $\sigma(\Delta p/p)$ / $\sigma(\Delta t_x)$ | 4-st 前向效 / 后向效 / $\ge 1\text{ TeV}$ 错号 | P3 效 / 有效 POCA（$\Delta$） | P4 Overlay `c2R`（$\Delta$） / `small_dY0` | Refit 失败 / `ERROR` / `WARNING` |
| --- | --- | --- | --- | --- | --- |
| **`OFF_Base`**（基线 `BASE_A` OFF） | `93.810%` / `0.0959` / **`0.609 mrad`** | `89.353%` / `93.813%` / `6/213 (2.82%)` | `75.683%` / **`71.200%`** (`1,424`) | **`91.613%`** (`101,576`) / `85.665%` | `0` / `1,471` / `25,055` |
| **`OFF_onlyF2`**（仅开全矩阵 `cov*=10`） | `93.673%` / `0.0722` / **`0.761 mrad`** | `89.784%` / `94.245%` / `4/213 (1.88%)` | `75.529%` / **`58.700%` (`-12.500 pp`, `-250`)** | **`89.333%` (`-2.280 pp`)** / `81.935%` | `0` / `1,468` / `25,055` |
| **`OFF_onlyF3`**（仅修 `covLoc0/1`） | `93.810%` / `0.0938` / `0.638 mrad` | `89.784%` / `93.237%` / `5/210 (2.38%)` | `75.836%` / `70.450%` (`-0.750 pp`) | `91.717%` (`+0.104 pp`) / `86.759%` | **`7`** / `1,332` / `24,973` |
| **`OFF_onlyF4a`**（仅开 `TransportMode=1`） | `93.810%` / `0.0971` / `0.620 mrad` | `89.353%` / `93.237%` / `6/213 (2.82%)` | `75.708%` / `71.300%` (`+0.100 pp`) | `91.603%` (`-0.010 pp`) / `85.620%` | `0` / `1,474` / `25,056` |
| **`OFF_onlyF4b`**（仅开 `TransportMode=2`） | `93.810%` / `0.0971` / `0.620 mrad` | `89.353%` / `93.237%` / `6/213 (2.82%)` | `75.708%` / `71.300%` (`+0.100 pp`) | `91.603%` (`-0.010 pp`) / `85.620%` | `0` / `1,471` / **`24,067`** |
| **`OFF_onlyF6`**（仅开预更新创新 $\chi^2$） | `93.810%` / `0.0959` / `0.609 mrad` | `89.353%` / `93.813%` / `6/213 (2.82%)` | `75.683%` / `71.200%` (`+0.000 pp`) | `91.613%` (`+0.000 pp`) / `85.665%` | `0` / `1,468` / `25,053` |
| **`OFF_noF2`**（`FullB1` 去掉 `F2`） | `93.810%` / `0.0933` / **`0.643 mrad`** | `89.209%` / `92.374%` / `4/210 (1.90%)` | `75.810%` / `69.900%` (`-1.300 pp`) | **`91.703%` (`+0.090 pp`)** / `86.744%` | `7` / `1,330` / `23,992` |
| **`OFF_FullB1`**（OFF 全开 `F2+F3+F4b+F5+F6`） | `93.673%` / `0.0768` / **`0.790 mrad`** | `90.360%` / `94.532%` / `2/210 (0.95%)` | `75.223%` / **`59.750%` (`-11.450 pp`)** | **`89.321%` (`-2.292 pp`)** / `82.235%` | `7` / `1,330` / `23,991` |
| **`ON_Base`**（基线 `BASE_A` ON） | `94.498%` / `0.0691` / **`0.600 mrad`** | `93.525%` / `93.094%` / `2/212 (0.94%)` | `77.826%` / **`75.800%`** (`1,516`) | **`92.528%`** (`102,590`) / `86.923%` | `0` / `1,642` / `25,148` |
| **`ON_onlyF2`**（ON 仅开 `F2`） | `94.498%` / `0.0698` / `0.617 mrad` | **`94.820%` (`+1.295 pp`)** / **`94.388%` (`+1.295 pp`)** / `1/212` | `77.826%` / `75.900%` (`+0.100 pp`) | `92.530%` (`+0.003 pp`) / `86.908%` | `0` / `1,642` / `25,148` |
| **`ON_onlyF3`**（ON 仅开 `F3`） | `94.360%` / `0.0683` / `0.612 mrad` | `93.381%` / `92.086%` / `2/211 (0.95%)` | `77.826%` / **`76.450%` (`+0.650 pp`)** | **`92.818%` (`+0.290 pp`)** / **`88.826%`** | `0` / **`1,326`** / `24,965` |
| **`ON_noF3`**（ON `F2+F4b+F5+F6`） | `94.498%` / `0.0690` / `0.615 mrad` | `94.820%` / `95.252%` / `1/212 (0.47%)` | `77.826%` / `75.900%` (`+0.100 pp`) | `92.530%` (`+0.003 pp`) / `86.908%` | `0` / `1,642` / `24,180` |
| **`ON_FullB1`**（**MR B1 ON 默认**） | `94.360%` / `0.0684` / `0.618 mrad` | **`94.676%` (`+1.151 pp`)** / **`94.388%` (`+1.295 pp`)** / **`0/211 (0.00%)`** | `77.851%` / **`76.500%` (`+0.700 pp`, `+14`)** | **`92.821%` (`+0.293 pp`, `+325`)** / **`88.826%` (`+1.902 pp`)** | **`0`** / **`1,326` (`-316`)** / **`24,010` (`-1,138`)** |

**核心物理结论（为什么 `F2` 在 OFF 退化而在 ON 全面受益）**：
1. **OFF 模式退化 100% 由 `F2` 驱动**：单因素 `OFF_onlyF2` 精确复现了旧 `A1` 的全部损失（P4 overlay **`-2.280 pp`**、P3 POCA **`-12.500 pp`**、`sigma(Delta t_x)` 由 **`0.609 → 0.761 mrad`**），而留一法 `OFF_noF2` 立刻恢复全部三项指标（P4 `+0.090 pp`、P3 POCA `-1.300 pp`、`dtx = 0.643 mrad`）。`F6` 贡献 `0.000 pp`、`F4a/b` 贡献 `-0.010 / +0.100 pp`、`F3` 在 P4 为正 `+0.104 pp`。
2. **数学根因**：在未旋转 OFF 极区（$\theta_F \to 0$，`covPhi = 0.1089 rad²`），CKF 输出协方差的 $(\phi_F, \theta_F)$ 块严重病态耦合（$\kappa(C) \gg 10^{10}$）。`master` 的 `100×` 对角膨胀虽然扭曲相关系数，却无意中把病态初始先验“松绑”了 `10×`，让 refit 能够从极区畸变中挣脱。改为单次整矩阵 `10×` (`F2`) 后，refit 过度信任带极区相关畸变的 CKF 初值，反而拉宽非弯曲面角分辨率 `sigma(Delta t_x)`（`0.609 → 0.761 mrad`），并把近距双径迹（P4）与硬辐射 $e^+e^-$（P3）的 refit 推入局部次优解，使 POCA 顶点失效率激增 `12.50 pp`。
3. **ON 模式零退化且全面增益**：在赤道旋转系（$\theta_A \approx \pi/2$，`covPhi = 8.41e-6 rad²`），CKF 协方差良态无极点奇异，**`ON_FullB1` (`F2+F3+F4b+F5+F6`) 同时获得 `F2` 的 4-station 效率（`+1.151 / +1.295 pp`）与动量/电荷识别增益（`qmis_ge1TeV: 2/212 → 0/211`）、`F3` 的 P4 overlay（`+0.293 pp`, `small_dY0 +1.902 pp`）与 P3 POCA（`+0.700 pp`）增益，以及 `F4b` 的日志减噪（`0` refit 失败、`-316` ERROR、`-1,138` WARNING）**。因此 `MR B1` (`d7e13cca`) 按 `ActsGeometryRotation` 门控 `F2/F3/F4b`、双帧常开 `F5/F6`，是唯一由数据闭环锁定的最优策略。

---

## §6 可选平滑与种子调优诊断（`MR D` `74a3e030` — 默认 OFF，非强制缺陷修复）

> **分类声明**：`MR D`（`1f814219` + `74a3e030`）所引入的 `UseLocalTangent`、`SeedBFieldTesla`、`anisotropicRotatedCovPhi` 与 `IsolateCandidateSmoothing` 均属 **可选重建调优/诊断特性（全部默认 `False` / 保持基线）**，不属于阻断合并的程序缺陷。本节仅记录在审查该可选分支自身实现时发现并闭环的两项代码缺陷（`BUG-26`、`BUG-27`），调优属性单列于 §8。

### `BUG-26` `[Confirmed Bug in Optional Feature | Major]`：`CandidateSmoothingHelpers` RTS 重平滑回滚缺 SPD 正定性检验 (`D2-1`)

- **源码定位**：整改前初版 D2 `CandidateSmoothingHelpers.h:52–73`；最终修复在 **MR D** (`74a3e030`) `Tracking/Acts/FaserActsKalmanFilter/src/CandidateSmoothingHelpers.h:29–53`。
- **数学/物理机制**：RTS 反向平滑方程 $C_k^s = C_k^f + G_k(C_{k+1}^s - C_{k+1}^p)G_k^\top$ 含矩阵减法，数值精度损失可产生**有限但负对角或非正定（non-SPD）协方差**，旧版仅查 `smoothedCovariance().allFinite()` 会把损坏协方差提交回轨迹态，导致下游 `RootTrajectoryStatesWriterTool` 产出 `NaN` pull 或 `KalmanFitterTool::fit(TrackProxy)` 奇异。
- **影响坐标系**：**Both**（仅在用户显式启用 `IsolateCandidateSmoothing = True` 时生效）。
- **实证证据**：`selfaudit_mrb_mrd.md` `D2-1`；`CandidateIsolatedSmoothing_test` 实测覆盖 `Eigen::LDLT` 拒绝负对角/非正定平滑协方差并原子回滚。
- **最小修复**：新增 `isPositiveDefiniteCovariance`（对称化 + 正对角检查 + `Eigen::LDLT<Acts::BoundMatrix>` 严格正定验证），校验失败时原子回滚全部共享态。
- **验证 CTest**：`FaserActsKalmanFilter_CandidateIsolatedSmoothing_test_ctest`（`mrd_v2` 20/20 PASS）。
- **目标 MR**：**MR D** (`74a3e030`，可选功能，默认 OFF)。

---

### `BUG-27` `[Confirmed Bug in Optional Feature | Minor]`：`circleLocalTangentAtZ` 极端转折斜率误杀有效种子 (`D1-1`) + `anisotropicRotatedCovPhi` OFF 静默忽略 (`D1-2`)

- **源码定位**：整改前初版 D1 `CircleFitTrackSeedHelpers.h:106–112,279–295`、`CKF2Config.py:55–62`；最终修复在 **MR D** (`1f814219`) `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedHelpers.h`、`python/CKF2Config.py:52–68`。
- **数学/物理机制**：(a) 圆弧接近转折点 `|dyCenter| ≈ 1e-9` 时 `dydz = -dz / dyCenter` 超 $10^6$，原代码导致 `hasSafeDirectionZ` 把整条有效种子判为 `isValid = false` 而非回退割线方向；(b) 关闭旋转时传入 `anisotropicRotatedCovPhi=True` 被静默忽略。
- **影响坐标系**：**Both** / **ON**（仅在用户显式开启可选参数时触发）。
- **实证证据**：`selfaudit_mrb_mrd.md` `D1-1`/`D1-2`；`CircleFitTrackSeedFixes_test` 覆盖 `UseLocalTangent` 极端斜率回退与 `SeedBFieldTesla` 校验。
- **最小修复**：在 `circleLocalTangentAtZ` 内部校验 `hasSafeDirectionZ(cand)`，越界时安全回退 `fallbackDir`；在 `CKF2Config.py:68` 对 OFF 下传入 `anisotropicRotatedCovPhi=True` 打印明确警告。
- **验证 CTest**：`FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest`（`mrd_v2` 20/20 PASS）。
- **目标 MR**：**MR D** (`1f814219`，可选功能，默认 OFF)。

---

## §7 未触及上游独立缺陷与潜在隐患（Scope Isolation & Latent Issues）

### 7.1 未触及上游包缺陷（独立 Follow-up，不混入当前 8 个 MR）

| ID | 类别 / 严重度 | 源码位置 (`master 43dc6000`) | 机制与实测证据 | 规划归属 |
| :-: | :-: | --- | --- | :-: |
| `BUG-UP1` | Confirmed / **Critical** | `Tracker/TrackerRecAlgs/TrackerSegmentFit/src/SegmentFitAlg.h:187,188,286` | `AthReentrantAlgorithm` 内声明 3 个可写 `static`（`zCenter`/`nClusters`/`nEdgeStrips`）。Stage 18 200 事例 4 线程 AthenaMT 实测 **`46/200` 事例漂移（`max 8,412 mm`）**；固定 `Segments` 后下游 ACTS 链 `200/200` 逐位一致。 | Follow-up **MR B4** |
| `BUG-UP2` | Confirmed / High | `Tracking/TrkAlgorithms/src/MergeTracksAlg.cxx:100–315` | 共享 hit 漏模块 ID (`M2`)；4-st 短径迹 (`IFT+S1+S2`) 错杀 3-st 长径迹 (`S1+S2+S3`) (`M3`，Stage 16B 10k 金丝雀修复可挽救 `+86` unrot / `+56` rot 长径迹且 `0` 损失)；`SeenByBoth` 内层 `continue` 缺陷 (`M4`)；缺 `ndof <= 0` 守卫 (`M5`)。 | Follow-up **MR B5** |
| `BUG-UP3` | Confirmed / Low-Med | `AlignmentTrackFinderAlg.cxx:105,163`（未编入默认 `package_filters.txt`） | `AthReentrantAlgorithm::execute() const` 内非原子 `nTotal++`/`nPassed++` 竞态。 | Follow-up |

### 7.2 潜在隐患（`LAT-01`–`LAT-03`）

| ID | 域 | 源码位置 | 说明与处置状态 |
| :-: | :-: | --- | --- |
| `LAT-01` | §1 | `FaserActsDetectorElement.cxx:140–160` | `getDefaultTransformMutexed` 单缓存不检验后续调用的 `geomodelToActs` 变化；常规单服务作业为 0 影响，单进程跨帧测试需避免跨服务共享同一 `FaserActsDetectorElement`。 |
| `LAT-02` | §1 | `CuboidVolumeBuilder.cxx`、`FaserActsLayerBuilder.cxx` | `vec[beamAxis]` 隐式依赖 ACTS `binX==0, binZ==2` 与 $90^\circ$ 轴对齐旋转；已在 `FaserActsGeometryContext` 注明作用域（未来非轴对齐交叉角需一般矢量投影）。 |
| `LAT-03` | §1 | `CurvilinearCovarianceTransforms.h` & `FaserActsExtrapolationTool.cxx:434` | (a) 若将旋转系极小 $\theta_F \to 0$ 径迹的完整 `CurvilinearUVT` 协方差序列化，受 `1e-12 rad` 正则化影响 `cov(phi_F, phi_F)` 可达 `1e18`（**Option II 保持局域块恒等已绕开该放大**）；(b) 倾斜面磁场曲率二阶项在小角度可忽略，已在头文件文档化；(c) `propagateToGeoModelPlane` 默认 `muon()` 假设 (`|q|=1`)，仅作用于电荷为 $\pm 1$ 的主流 FASER 径迹。 |

---

## §8 固有数值限制与调优/架构选择（非程序缺陷）

### 8.1 固有数值限制（`NUM-01`–`NUM-03`）

| ID | 类别 | 物理/数学机制与实证依据 | 架构指导意义 |
| :-: | :-: | --- | --- |
| `NUM-01` | Numerical Limitation | **未旋转系 $\theta_F \to 0$ 球面极点奇异性**：束流沿 $+z_F$ 时前向径迹 $\theta_F \sim 0.3\text{–}3\text{ mrad}$，$\delta\phi_F = \delta\alpha_\perp / \sin\theta_F$ 放大 $10^3\times$ 且 $(\phi_F, \theta_F)$ 极强耦合。如 `BUG-07`（P3 e573 `err_PHI = 56,262 rad`）与 §5.1（`OFF_onlyF2`）所示，极区病态矩阵会放大任意 $10^{-15}$ 扰动或协方差紧缩。 | **MR A** 启用 `--rotateACTS` 的根本物理动机。 |
| `NUM-02` | Numerical Limitation | **S1→S2 弦角偏置与紧 `covPhi` 物理耦合定律**：无 `UseLocalTangent` 时原生圆拟合弦角存在确定性偏角 $\Delta\phi_{\text{chord}} = 85.59\text{ MeV}/p$（`20–30 GeV` 达 `2.85–4.28 mrad`）。单独将 `sigma_phi` 压至 `1.0e-4`（`1.0 mrad`）会令低动量种子偏离 $2.85\text{–}4.28\sigma$，损失 `1.01–2.08%` 电荷识别效率；采用零调优 `2.9e-4`（`2.9 mrad`）则天然安全（`<20 GeV` $1\sigma$ 覆盖 `98.2%` vs `93.6%`）。 | **MR A** 锁定零调优 `sigma_phi = sigma_theta = 2.9e-4`；**MR D** 强制将 `anisotropicRotatedCovPhi` 与 `UseLocalTangent=True` 成对绑定。 |
| `NUM-03` | Numerical Limitation | **静态对角先验跨全动量/重尾边界**：旋转系实测 $\Delta\phi_A$ 宽满足 $\sqrt{(22.2\,\mu\text{rad})^2 + (6.61\text{ MeV}/p)^2}$、2-st 宽达 `493–1,051 µrad` 且呈 Student-$t$ 重尾（$\nu = 1.03\text{–}2.27$），单一常量先验总在高低动量与 2-st/3-st 间折中。 | 未来独立研究（$p$-dependent prior / GSF），不进当前 MR 链。 |

### 8.2 重建调优与架构选择（`TUNE-01`–`TUNE-05`）

| ID | 类别 | 内容与定量边界 | 归属 |
| :-: | :-: | --- | :-: |
| `TUNE-01` | Tuning Choice | 旋转系零调优各向同性 `sigma_phi = sigma_theta = 2.9e-4` (`covPhi = 8.41e-6 rad²`) 已取得 99% 旋转收益（`94.304%`）；进一步压紧至各向异性 `1.0e-4` (`1.0e-6 rad²`) 额外增益仅 `+0.02–0.18 pp` 且必须配 `UseLocalTangent`。 | **MR A (`2.9e-4`)** vs **MR D (`1.0e-4`, 默认 OFF)** |
| `TUNE-02` | Tuning Choice | `UseLocalTangent`（解析圆切线降弦角偏置 `18–40×`）+ `SeedBFieldTesla = 0.473662 T`（消 `+16.1%` seed 动量正偏，固定 hits 后最终 KF 动量仅差 `-0.0335%`）。 | **MR D**（默认 OFF） |
| `TUNE-03` | Tuning Choice | `IsolateCandidateSmoothing`（CKF2 私有态 RTS 重平滑）：修复诊断 `states` 树共享 slot 覆写，**零改变最终 refit 径迹参数**。 | **MR D**（默认 OFF） |
| `TUNE-04` | Tuning Choice | `initialVarianceInflation[4] = 1000`：保持 `master`/`!529` 默认，拒绝历史分支 `100,000`（会致 S1L2/S2L0 `36%` 左尾发散）。 | **MR A**（0 diff） |
| `TUNE-05` | Arch Choice | 默认 `--rotateACTS` OFF、零二进制文件、剔除 `TrackingPreset` / `LegacyRotatedTrackInput`、在验证与报告中把“坐标旋转 + 先验变化”与“单因素 fitter 修复”严格解耦（不再称 `B7 vs B6` 为纯坐标旋转）。 | **MR A / 全栈规范** |

---

## 附录 A：验证套件与单测中捕获并修复的脚本/测试缺陷（`VAL-01`–`VAL-08`）

在 `independent_review.md` §2 与 `selfaudit_val_docs.md` 中，对 `geoRotation_test` 验证脚本与 Calypso 单测共定位并修复了以下 8 类关键缺陷；所有验证套件反例均已固化于 `tests/test_mr523_audit_validation.py`（实测 **`16/16 PASS`**，耗时 `61.5 s`）：

| ID | 原缺陷位置 | 原缺陷表现与定量影响 | 修复措施与回归测试覆盖 |
| :-: | --- | --- | --- |
| `VAL-01` | `analysis/mr523_audit/aggregate_and_plot.py:213–238`、`extract_shard.py:194–213` | **Fiducial 效率非交集与 `min(100)` 截断、次级径迹误作 fake、`rmax_bins` 截断**：分子含非 fiducial 匹配并截成 `100%`（`B0` 4-st 实为 `2,563/2,842 = 90.18%`，P3 实为 `11,883/15,644 = 75.96%`）；`233` 条 P3 与 `16/28` 条 P5 高纯次级径迹被计入 fake；`rmax >= 95 mm` 静默丢弃 `23.7%` 3-st / `24.3%` 4-st $\mu$。 | 改用匹配键与 fiducial 键精确交集，删除 `100%` 截断；四分类拆分 primary/nonfid/high-purity secondary/fake；新增 `>=95 mm` 分箱（`test_archived_b0_fiducial_eff_rmax_bins_and_qmis_hi`）。 |
| `VAL-02` | `aggregate_and_plot.py:242,248,312` | **`qmis_hi` 变量遮蔽**：`>= 1 TeV` 错号率点估计覆盖全局 `qmis` Wilson 置信上限（旧档案 36/36 条目全部受损，如 `B0` 3-st `2.99%` 上界错报 `7.41%` 而非 `3.39%`）。 | 重命名独立变量并同时输出全局与 `>= 1 TeV` 双向 Wilson 区间 + 精确双侧 McNemar $p$ 值（`test_archived_b0_fiducial_eff_rmax_bins_and_qmis_hi`）。 |
| `VAL-03` | `scripts/mr523_audit/extract_shard.py:113,137–147` | **`Track_nMeasurements` 全局展平跨事件错位 & 过滤树伪造 `source_entry`**：`NtupleDumperAlg` 在 3-st 筛选前推入 `Track_nMeasurements`，旧脚本 `ak.flatten(a[:,:])[:n_trk]` 将前面事例的短径迹移位至后续事例（`B0 100116_s0` 101/877 条 `nmeas < nlayers`）；过滤实数据树按输出行号伪造 `source_entry`。 | 逐事例核对分支长度，不匹配时填 `-1` 并计入 `branch_length_mismatches` 永不跨事例移位；过滤树标记 `is_filtered=True` 且 `evt_source_entry = -1`（`test_mismatched_nmeasurements_branch_caught_and_not_shifted`）。 |
| `VAL-04` | `scripts/mr523_audit/phase_f_config.py:376–409`、`worker_phase_f.sh:24,219` | **日志解析漏报 + 缺失日志静默计零 + 成功后删除全部日志**：旧正则匹配 `"KalmanFitterTool"`/`"LayerArrayCreator"` 在真实 `mra_final/LastTest.log` 漏掉全部 **35 条** refit 告警与 **47 条** `Acts::LayerA` 重叠报错；缺失日志返回 `0`；worker 销毁所有日志。 | 修正精确日志正则 + 接入 `MR B0` `CKF2` 互斥 refit 计数与闭合检验；缺失日志返 `log_missing=True` / `None` 且 `--strict-gates` 强制失败；worker 持久化全部 `reco` 与 `ntup_*` 的 `log_summary.json`（`test_log_parser_real_lasttest_and_missing_log`、`test_mrb0_ckf2_refit_format_broken_closure_and_poca_edge_cases`）。 |
| `VAL-05` | `extract_shard.py:446–469`、`PhysicsAnalysis/NtupleDumper/test/test_ntuple_frame_roundtrip.py` | **0-顶点 POCA 空转、`999999` 哨兵与 `NaN` 掩码盲区**：旧往返单测在 `0` 个双轨事例 / `0` 个有效 POCA 顶点上通过，`np.nanmax` 忽略 `NaN` vs 有限差异，全 `999999` 哨兵报 `0.0` 差；`TI12Data05` 下硬编码 `Preshower{1,2}` 触发 `AttributeError`。 | `extract_shard.py` 强制校验有限掩码相等、`n_compared_extrap > 0`、`n_valid_poca >= 1`（含 `chi2 == 0.0` 边界与顶点动量非全 `NaN`）；`MR A` 新增 `NtupleFrameRoundtripPOCA_test` 在真实 2-track 事例上覆盖 `reco_off` 与 `reco_on` 双向往返并动态适配 `UsePixelPreshower`（`test_roundtrip_fails_on_zero_poca_zero_extrap_and_nan_mask`）。 |
| `VAL-06` | `PhysicsAnalysis/NtupleDumper/test/test_ntuple_frame_roundtrip.py:60–72` | **真空往返单测**：默认 `MaterialSource="COOL"` 导致 `m_useMaterialMap = False`，双帧往返完全在真空中运行，未检验材料装饰器。 | `MR A` (`a44e6faa`) 显式传入 `--material-map /cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json` 并开启 `UseMaterialMap = True`（`NtupleFrameRoundtrip_test` & `NtupleFrameRoundtripPOCA_test` PASS）。 |
| `VAL-07` | `Tracking/Acts/FaserActsGeometry/test/FaserActsFrameTransforms_test.cxx:92–99` | **各向同性零梯度磁场单测**：旧测使用 $(d, d, d)$ 与零梯度，无法检测轴置换错误，且 `getFieldGradient()` 的 $R G R^\top$ 100% 未测。 | `MR A` (`a44e6faa`) 构造合成各向异性线性 `FaserFieldMap`（不等三轴 + 非对称非零 $3\times 3$ 梯度），实测验证 $R\mathbf{B}_F$ 与 $R G_F R^\top$（`FaserActsFrameTransforms_test` PASS）。 |
| `VAL-08` | `aggregate_and_plot.py`、`build_*.sh`、`prepare_phase_f.py`、`run_phase_f_reco.py`、`common_env.sh` | **多处 fail-open 与硬编码缺陷**：`aggregate_and_plot.py` 失败门禁仍返回 `0`、仓库根目录执行缺导入路径、`fig06` 硬编码虚假 `"B4 vs B0 = 0/0/0"`；`build_one_baseline.sh` 末尾无条件 `exit 0`；`prepare_phase_f.py` 指向 EOS 旧脚本；`NaN` 违反 RFC 8259 JSON。 | 全面改为 fail-closed：`--strict-gates` 遇空目录/缺分片/缺日志/闭合失败/漂移即返非零；`build_*.sh` 透传失败码；`fig06` 全动态生成；`atomic_write_json` 严格遵循 RFC 8259（`NaN → null`）；`run_phase_f_reco.py` 缺属性即抛 `RuntimeError`（`test_mr523_audit_validation.py` 16/16 PASS）。 |
