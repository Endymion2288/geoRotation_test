# FASER Calypso Geometry Rotation 与 Tracking MR 拆分及性能验证总工程蓝图

- **文档编号**：`roadmap/06_mr_refactor_blueprint.md`
- **编制日期**：2026-11-27
- **上游基线**：官方 `faser/calypso/master` = `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`（已只读拉取至 `refs/remotes/official/upstream-master`；相对历史 merge-base `b28f02dad8cec736eb83aaa9f44d7ffbcfe86fb6` 仅新增 1 个 `evilla/fix-static-geant4` MR 的 6 个 `Simulation/` 文件，与待拆分的 41 个文件 **0 冲突**）
- **待重构源分支（只读备份，严禁修改）**：`/eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1` 分支 `fix/latest-seed-momentum-for-sazhang` (`d0143aff8c181ed580536886b2636e392b833dca`)，相对 `b28f02da` 共 **7 commits、41 个变更文件（35M / 6A，+2927/-1226 行，覆盖 6/236 个 packages）** + 2 个净零中间文件（`TruthBasedInitialParameterTool.{h,cxx}`）
- **阶段一审计与勘察依据**：
  - 源码逐 hunk 审计：[01_audit_inventory.md](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_plan/01_audit_inventory.md)（41/41 文件 100% 覆盖）
  - 样本、构建与 HTCondor 勘察：[02_infra_recon.md](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_plan/02_infra_recon.md)
  - 架构解耦与验证设计：[03_ideator_proposals.md](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_plan/03_ideator_proposals.md)

---

## 0. 核心架构约束与“双端比特闭环（Bitwise Sandwich）”目标

本次重构按**真实功能依赖**将 41 个文件拆分为 **7 个高内聚、可独立编译测试的 MR**（归属四大主线：纯几何旋转 `MR1`、独立于旋转的重建算法改进 `MR2`、完全解耦的 Reduced VetoNu Charge `MR3`、按依赖细分的 4 个 Bug Fix / 基础设施 MR `MR4a–MR4d`），并在集成测试分支 `mr/integration` 上实现严格双端比特闭环：

1. **下界向后兼容闭环（Gate C0 / C2）**：
   - `mr/geo-rotation` 在默认 `TrackingGeometry.GeometryRotation = False` 下，相对官方 `9efc808c` 在 `TrackCollection`、`PHYS` ntuple、`track_states` 上达到 **100% 比特一致（`0` ULP 差，0 例外）**。
   - `mr/integration` 在全部未验证物理开关默认关闭（`GeometryRotation=False`、全部 `FaserActs.*` 改进开关默认 `False`、`SeedBFieldTesla=0.55`）时，在有效事件上的 `CKFTrackCollection*` 与官方 `9efc808c` **100% 比特一致**；唯一差异严格限定并记录为 4 类已定位崩溃/内存泄漏/越界/盲化修复（见第 4.4 节与第 6.4 节）。
2. **上界已验证性能闭环（Gate C3）**：
   - `mr/integration` 开启 Stage 09 推荐组合与 Reduced Charge 预设时，在 3-station MC / Overlay / Real Data 上与冻结备份 `stage09_seed_sigma/calypso_run` (`d0143aff`) 达到 **100% 比特一致**（仅显式记录 `KalmanFitterTool::getUnbiasedResidual` 修正后的 `TSOS4Residual` 物理坐标，CKF 主链路不调用该函数）。
3. **关键解耦难题的确定性工程解法**（已逐行核对 Athena 24.0.41 与 Calypso 源码）：
   - **避免与 Athena 内置 `Acts.*` 冲突**：实测 Athena 24.0.41 `AthenaConfiguration/AllConfigFlags.py:263,397` 已注册 `TrackingGeometry.MaterialSource` 与 ATLAS `Acts.*`（`ActsConfig.ActsConfigFlags`）。因此旋转开关直接复用已有分类命名为 **`TrackingGeometry.GeometryRotation`**，FASER 独立追踪开关注册在独立命名空间 **`FaserActs.*`**，零命名冲突。
   - **消除全部 8 处硬编码 `FaserActsGeometryContext{}`**：`IFaserActsTrackingGeometrySvc` 新增 `virtual bool geometryRotation() const = 0;`，`FaserActsTrackingGeometrySvc` 持有唯一 `Gaudi::Property<bool> GeometryRotation{false}`，经由 `FaserActsAlignmentStore` 与全部 8 处构造点统一传播；删除 `FaserActsFrameTransforms.h` 的 `= true` 默认参数、删除 `FASERMagneticFieldWrapper()` 零参构造、删除 `Seed::get_params(origin, cov, backward)` 三参旧重载，在编译期彻底杜绝半旋转非法状态。
   - **拆分混绑的 `legacySwappedCovLoc` 并修正未旋转极点奇异性**：
     - `covLoc0 <-> covLoc1`（`0.0361 / 81.0 mm²`）在旋转与未旋转目标面上均满足 `loc0 = +y_F`（精细弯转轴）、`loc1 = +x_F`（粗轴），属于**完全坐标系无关的 MR2 修复（`FixSeedLocCovariance`）**。
     - `sigma_phi` 的坐标系适配分两层：**MR1** 在 `GeometryRotation=True` 时对官方 `master` 各向同性角锥 $\sigma_{\text{dir}} = 2.9\times 10^{-4}\text{ rad}$ 做纯球坐标到赤道面 Jacobian 映射（$\sigma_{\phi,\text{rot}} = \sigma_\theta = 2.9\times 10^{-4}\text{ rad}$，`covPhi = 8.41e-6`，零新调参，同时根除单独部署 MR1 时的 `-4 pp` 退化与 `16 mm` 深坑）；**MR2** 提供独立的各向异性物理斜率协方差改进 **`UseAnisotropicSeedAngles`**（`SeedSigmaTy = 1.0e-4 rad`, `SeedSigmaTx = 2.9e-4 rad`），在旋转系直接映射为对角 `covPhi = 1.0e-6` / `covTheta = 8.41e-6`（与 Stage 09 比特一致），在未旋转系由 `CircleFitTrackSeedTool::Seed::get_params()` 通过**经数学验证处处严格正定（SPD）的极点正则化 $2\times 2$ Jacobian** 投影到 $(\phi_F, \theta_F)$（见第 4.2 节公式，确保 $t_x = t_y = 0$ 处既不奇异发散也不坍缩为零）。
   - **将 `SeedStripFieldFit` 重构至物理 FASER 坐标系**：直接查询 `MagField::FaserFieldCache` 在 `(0, 0, z_F)` 处的物理磁场 $(B_{x,F}, B_{y,F})$，并直接使用 `cl->detectorElement()->transform()` 的已对齐物理 FASER 变换，彻底摆脱对 `FASERMagneticFieldWrapper` 与 `FaserActsFrameTransforms.h` 的依赖，实现旋转/未旋转双系一致运行。

---

## 1. 全量 File & Hunk 到 MR 映射表（41/41 文件 100% 覆盖）

### 1.1 MR 清单总览

| MR ID | 分支名 | 基线 | 所属主线 | 修改 Packages | Commit 数 | 可否直接面向官方 `master` 独立构建测试 |
| --- | --- | --- | --- | --- | :---: | --- |
| **MR1** | `mr/geo-rotation`（并设发布镜像分支 `feature/acts-geometry-rotation`） | `9efc808c` | 纯 ACTS 几何旋转（可合入 `faser/calypso/`） | `CalypsoConfiguration`, `FaserActsGeometryInterfaces`, `FaserActsGeometry`, `FaserActsKalmanFilter`, `FaserActsVertexing`, `RootWriterTools`, `NtupleDumper`, `Reconstruction` | 7 | **是（0 外部依赖）** |
| **MR3** | `mr/vetonu-reduced-charge` | `9efc808c` | Reduced VetoNu Charge 与多时期 Timing 预设 | `NtupleDumper` | 3 | **是（0 外部依赖）** |
| **MR4a** | `mr/fix-writers-and-cli` | `9efc808c` | Real-Data Writer 崩溃、内存泄漏、栈越界、CLI 与 4-station Merge 修复 | `Reconstruction`, `FaserActsKalmanFilter`, `RootWriterTools`, `NtupleDumper` | 4 | **是（0 外部依赖）** |
| **MR4b** | `mr/fix-thread-safety` | `9efc808c` | 通用线程安全、跨事件脏指针消除与 POCA 越界防护 | `FaserActsKalmanFilter`, `FaserActsVertexing` | 2 | **是（0 外部依赖）** |
| **MR4c** | `mr/fix-cable-mapped-blinding` | `9efc808c` | 基于 Cable Mapping 的 2022–2026 / CaloNu Real-Data 盲化修复 | `NtupleDumper` | 1 | **是（0 外部依赖）** |
| **MR4d** | `mr/infra-tracking-config` | `mr/fix-thread-safety` | 粒子假设 `AbsPdgHypothesis`、强子电荷符号修复与 CKF/KF/Seed 配置基础设施 | `CalypsoConfiguration`, `FaserActsKalmanFilter`, `RootWriterTools` | 3 | **是（仅声明依赖 MR4b，0 旋转依赖）** |
| **MR2** | `mr/tracking-improvements` | `mr/infra-tracking-config` | 独立于几何旋转的追踪重建算法改进（支持旋转与未旋转双系） | `CalypsoConfiguration`, `FaserActsKalmanFilter` | 7 | **是（仅声明依赖 MR4b+MR4d，0 旋转依赖）** |
| **INT** | `mr/integration` | `9efc808c` + 有序合入全部 7 MR + 1 Integration Glue Commit | 全栈集成与全矩阵验证分支 | 全部上述 Packages | 7 merges + 1 glue | 运行全矩阵 `{Unrot, Rot} × {Baseline, Single, All}` |

### 1.2 41 个源变更文件逐 Hunk 100% 映射表

下表按 `01_audit_inventory.md` 编号 1–41 完整覆盖 `b28f02da..d0143aff` 的**每一个变更文件和每一个 hunk**，并标明 2 个净零文件及所有新增支撑文件。

| # | 文件路径 | 状态 | 混合？ | Hunk / 符号切分明细 | 目标 MR（Commit） | 备注 / 调整说明 |
| ---: | --- | :---: | :---: | --- | --- | --- |
| 1 | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py` | M | **MIXED** | H1 (`--materialMap`), H3 (`MaterialSource` 与 `--geometryRotation`)<br>H2 (`{args.config}` → `{args.cond}` 崩溃修复) | **MR1** (C7)<br>**MR4a** (C1) | MR1 中 `GeometryRotation=False` 时保持未旋转 `material-maps-alma9.json` |
| 2 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsFrameTransforms.h` | A | Clean | 全部 18 个 `FaserActs::*` 坐标/平面变换 helper | **MR1** (C1) | **强化**：删除全部 `bool rotated = true` 默认参数，强制调用方显式传参 |
| 3 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsGeometryContext.h` | M | Clean | `geometryRotation` 成员与 `rotationMatrix()` | **MR1** (C1) | **修正**：默认值改为 `bool geometryRotation{false};` |
| 4 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FASERMagneticFieldWrapper.h` | M | Clean | `FASERMagneticFieldWrapper(fgctx)`, `getField`, `getFieldGradient` ($R(\nabla B)R^T$) | **MR1** (C1) | **强化**：`= delete` 零参构造，新增 `explicit FASERMagneticFieldWrapper(bool rotated)`，`m_geometryRotation{false}` |
| 5 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsDetectorElement.h` | M | Clean | `getDefaultTransformMutexed(bool rotated)`, `m_defRotatedTransform` | **MR1** (C2) | 无默认值，强制显式传 `rotated` |
| 6 | `Tracking/Acts/FaserActsGeometry/src/FaserActsDetectorElement.cxx` | M | Clean | H1 include, H2 `transform()`, H3 `storeTransform()`, H4 `getDefaultTransformMutexed()` | **MR1** (C2) | **修正**：H3 改用 `if (gas->geometryRotation())`，不再读默认构造 `FaserActsGeometryContext{}` |
| 7 | `Tracking/Acts/FaserActsGeometry/src/CuboidVolumeBuilder.cxx` | M | Clean | `buildLayer`, `binningRange`, `buildVolume`, `trackingVolume` | **MR1** (C2) | 全部受 `fgctx->geometryRotation` 控制 |
| 8 | `Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx` | M | Clean | `buildVolume`, `buildLayers`, `buildDipoleVolume`, `buildScintVolume` | **MR1** (C2) | 全部受 `fgctx->geometryRotation` 控制 |
| 9 | `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.cxx` | M | Clean | `initialize()` 传入 `getNominalGeometryContext()` 给 `FASERMagneticFieldWrapper` | **MR1** (C3) | 随 `GeometryRotation` 统一切换 |
| 10 | `Tracking/Acts/FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.cxx` | M | Clean | `execute()` 沿 `beamCoord` (`x` vs `z`) 校验、`nullptr` 防护、`ATH_MSG_INFO` | **MR1** (C3) | 保持 `FaserActsGeometryBoundary_test` 在双系均通过 |
| 11 | `Tracking/Acts/FaserActsGeometry/python/ActsGeometryConfig.py` | M | Clean | `ActsTrackingGeometrySvcCfg` 传播 `GeometryRotation` 与材料图解析校验 | **MR1** (C3) | 接入 2-ms 材料图坐标系嗅探器，阻止旋转/材料错配 |
| 12 | `Tracking/Acts/FaserActsGeometry/python/RotatedMaterialMap.py` | A | Clean | `rotatedMaterialMapPath`、`.json.gz` 解压 + 新增 `verifyMaterialMapFrame()` | **MR1** (C3) | 绝不静默回退至未旋转材料图 |
| 13 | `Tracking/Acts/FaserActsGeometry/doc/master_integration.md` | A | Clean | 旋转坐标系、材料图与 StoreGate 约定文档 | **MR1** (C7) | 更新为运行时 `GeometryRotation` 开关说明，标注未改造下游消费者（`NeutrinoSearchAlg` 等） |
| 14 | `Tracking/Acts/FaserActsKalmanFilter/CMakeLists.txt` | M | Clean | 注册 `CandidateIsolatedSmoothing` CTest（并新增 `CircleFitTrackSeedFixes_test` 与 `ParticleHypothesisHelpers_test`） | **MR2** (C1, C7) + **MR4d** (C1) | 各自随对应功能 commit 注册对应单测 |
| 15 | `Tracking/Acts/FaserActsKalmanFilter/doc/candidate_smoothing.md` | A | Clean | `IsolateCandidateSmoothing` 文档 | **MR2** (C1) | 更新默认值为 `False` 及启用方式 |
| 16 | `Tracking/Acts/FaserActsKalmanFilter/test/CandidateIsolatedSmoothing_test.cxx` | A | Clean | 独立 ACTS `VectorMultiTrajectory` 隔离 smoothing 单测 | **MR2** (C1) | 零几何旋转依赖 |
| 17 | `Tracking/Acts/FaserActsKalmanFilter/src/ParticleHypothesisHelpers.h` | A | Clean | `isSupportedHypothesisPdg`, `actsParticleHypothesis`, `trkParticleHypothesis`, `pdgToCharge` | **MR4d** (C1) | 修正强子（$\pi^\pm, K^\pm, p/\bar{p}$）电荷符号错误 |
| 18 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFinderFunction.h` | M | Clean | `makeTrackFinderFunction(..., bool multipleScattering=true, bool energyLoss=true)` | **MR4d** (C2) | 默认 `true, true` 严格兼容 `master` |
| 19 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFinderFunction.cxx` | M | Clean | `ckfOptions.multipleScattering` / `energyLoss` 传递 | **MR4d** (C2) | 默认 `true, true` 严格兼容 `master` |
| 20 | `Tracking/Acts/FaserActsKalmanFilter/src/FaserActsKalmanFilterAlg.cxx` | M | Clean | `initialize()` 传入 `fgctx` 给 `FASERMagneticFieldWrapper` | **MR1** (C4) | 纯旋转磁场封装适配 |
| 21 | `Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.h` | M | Clean | `AbsPdgHypothesis = 13` 属性与 helper | **MR4d** (C1) | 默认 13 严格兼容 `master` |
| 22 | `Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx` | M | **MIXED** | H1/H2/H4 (`AbsPdgHypothesis` 校验与替换硬编码 `muon`)<br>H3 (`std::cout` → `ATH_MSG_DEBUG`)<br>H5 (仅空白格式) | **MR4d** (C1)<br>**MR4a** (C3)<br>*丢弃（无实质改动）* | H5 纯格式差异不引入无意义 diff |
| 23 | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.h` | M | **MIXED** | H2 (删除未使用 `m_detManager` 与前向声明)<br>H1/H3 (`AbsPdgHypothesis=13`)<br>H3/H4 (`CkfMultipleScattering=true`, `CkfEnergyLoss=true`, `MaxSharedClusters=6`)<br>H4 (`IsolateCandidateSmoothing`) | **MR4a** (C3)<br>**MR4d** (C1)<br>**MR4d** (C2)<br>**MR2** (C1) | **修正**：`IsolateCandidateSmoothing` C++ 默认改为 `false`（严格匹配 `master`） |
| 24 | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.cxx` | M | **MIXED** | H1 (`FaserActsFrameTransforms.h`), H3a (`FASERMagneticFieldWrapper(fgctx)`), H4 (`VERBOSE` surface dump), H5 (`makeTargetPlaneSurface`)<br>H6 (`seedNumber(track) = iseed` 修复 `nSeed-1` `UINT_MAX` 下溢)<br>H2/H9 (`AbsPdgHypothesis`)<br>H3b (`CkfMultipleScattering`/`EnergyLoss`), H8 (`m_minNumberMeasurements`, `m_maxSharedClusters`)<br>H7 (`if (m_isolateSmoothing)` 候选隔离重算) | **MR1** (C4)<br>**MR4a** (C3)<br>**MR4d** (C1)<br>**MR4d** (C2)<br>**MR2** (C1) | 各 hunk 物理边界清晰无交叉逻辑 |
| 25 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.h` | M | **MIXED** | H1/H2 (`AbsPdgHypothesis=13`)<br>H3 (`RefitCovarianceScale=10.0`, `OriginOffsetMm=10.0`), H4 (删除死注释) | **MR4d** (C1)<br>**MR4d** (C2) | **规范化**：将 `refitCovarianceScale`/`originOffsetMm` 统一为 `PascalCase` 以匹配 `SeedCovarianceScale` 与 `CircleFitTrackSeedTool.OriginOffsetMm` |
| 26 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx` | M | **MIXED** | H1/H3/H4/H6a/H8a (`FASERMagneticFieldWrapper`, `makeTargetPlaneSurface`, `frontPos.x() vs z()`, `getParametersFromTrack` 旋转坐标 + **补充修复 L4**：3 处 `getUnbiasedResidual` `TSOS4Residual::fit_global_{x,y,z}` 用 `fromActiveFrame` 转回物理 FASER)<br>H7 (diagnostic writer `StatusCode` 检查与死代码清理)<br>H2/H5/H8b (`AbsPdgHypothesis`)<br>H6b (`m_originOffsetMm`, `m_refitCovarianceScale`) | **MR1** (C4)<br>**MR4a** (C3)<br>**MR4d** (C1)<br>**MR4d** (C2) | 补齐审阅发现的 L4 `TSOS4Residual` 全局坐标不一致隐患 |
| 27 | `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py` | M | **HEAVILY MIXED** | 旋转角坐标 Jacobian (`GeometryRotation=True` → `sigma_phi=2.9e-4`; `False` → `3.3e-2`)<br>H5 (`writeMeasurements=False` 可选透传，不再硬编码 `True`)<br>H1a/H4/H6 (`absPdgHypothesis`, `initialVarianceInflation=[100,100,100,100,1000]`, `seedToolKwargs`, `kwargs.setdefault`, `FaserActs.*` 传递)<br>H1b/H2/H3 (`FixSeedLocCovariance`, `UseAnisotropicSeedAngles`, `SeedBFieldTesla` 默认 `0.55` + 实验预设 `0.473662`, `IsolateCandidateSmoothing`/`FixGetYNaN`/`UseLocalTangent`/探索开关) | **MR1** (C4)<br>**MR4a** (C4)<br>**MR4d** (C3)<br>**MR2** (C1–C7) | **关键拆分**：彻底废弃混绑的 `legacySwappedCovLoc`，拆为正交的 `FixSeedLocCovariance` 与 `UseAnisotropicSeedAngles` |
| 28 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.h` | M | **HEAVILY MIXED** | H1c/H2/H3a/H4b (消除 `static s_indexMap`/`s_spacePointMap`，引入 `IndexMap`/`SpacePointMap`/`clusterSetSize`)<br>H3d/H5e (`AbsPdgHypothesis=13`)<br>H5b/H5d (`std_cluster=0.0231`, `OriginOffsetMm=10.0`, `BackwardOriginZMm=2470.0`, `MinSeedClusters=10`, `MaxSharedSeedClusters=6`)<br>H1b/H3f (`FaserActsGeometryContext.h`, `get_params(fgctx, ...)`)<br>H3b/H4c/H5c (`FixGetYNaN=false`, `UseLocalTangent=false`, `SeedBFieldTesla=0.55`, 统计计数器)<br>新增 (`UsePhysicalSlopeCovariance=false`, `SeedSlopeVarTx`, `SeedSlopeVarTy`, `SeedPoleFloor`)<br>H1a/H3e/H4a/H5a/H5f (`FieldProfileGrid`, `SeedPreFilter`, `SeedImprovedDedup`, `SeedStripFieldFit`, `SeedMaxReducedChi2`) | **MR4b** (C1)<br>**MR4d** (C1)<br>**MR4d** (C2)<br>**MR1** (C4)<br>**MR2** (C2,C3,C4)<br>**MR2** (C6)<br>**MR2** (C7) | 删除 3 参旧重载 `get_params(origin, cov, backward)`；`SeedBFieldTesla` 默认还原为 `0.55` |
| 29 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.cxx` | M | **HEAVILY MIXED** | H1a/H5a/H7c/H8b (移除静态 map，局部 `spacePointMap`/`indexMap` + `std::isfinite` 排序安全)<br>H2b/H8c/H10a (`AbsPdgHypothesis`)<br>H5b/H6c/H7a (`m_std_cluster`, `m_minSeedClusters`, `m_maxSharedSeedClusters`, `m_originOffsetMm`, `m_backwardOriginZMm`)<br>H1b/H7b/H10d (`FaserActsFrameTransforms.h`, `get_params(fgctx,...)`, `toActiveFrame`, `makeTargetPlaneSurface`)<br>H6b/H8a/H9/H10c (`FixGetYNaN`, `UseLocalTangent`, `SeedBFieldTesla`)<br>新增 (`UsePhysicalSlopeCovariance` 未旋转极点 SPD 2×2 Jacobian)<br>H1c/H2a/H3/H4/H5c/H6a/H7d/H10b (物理 FASER 坐标系 `FieldProfileGrid`/`evaluateStripFieldFit`, `passPreFilter`, `SeedImprovedDedup`) | **MR4b** (C1)<br>**MR4d** (C1)<br>**MR4d** (C2)<br>**MR1** (C4)<br>**MR2** (C2,C3,C4)<br>**MR2** (C6)<br>**MR2** (C7) | **重构**：`ensureFieldProfile` 直接查 `FaserFieldCache(0,0,z_F)`，`evaluateStripFieldFit` 直接用 `cl->detectorElement()->transform()`，0 旋转依赖 |
| 30 | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.h` | M | Clean | `m_trackingGeometryTool` 成员，清理注释重载 | **MR1** (C5) | 纯旋转上下文接入 |
| 31 | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.cxx` | M | **MIXED** | H1b/H2/H4/H6/H7b/H8a (`toActiveFrame`, `makeTargetPlaneSurface`, `makeExtrapolationPlaneSurface`, `fgctx`)<br>H3/H5/H7a/H8b (`isMC && simData != nullptr` real-data 防崩溃、reco seed 移出 `if (isMC)`、`StatusCode::FAILURE` 替代 `throw`、`ATH_MSG_WARNING`)<br>H1a/H8c (`pdgToCharge(pdg)` + `actsParticleHypothesis(pdg)`) | **MR1** (C5)<br>**MR4a** (C2)<br>**MR4d** (C1) | 彻底解耦 real-data 崩溃修复与旋转变换 |
| 32 | `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.h` | M | Clean | `m_seedNr` 及 11 个 `m_measurement*` 诊断 branch 向量 | **MR4a** (C4) | 可选诊断输出增强，不改动核心跟踪 |
| 33 | `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` | M | **MIXED** | H1b/H3/H4b/H5c/H6a/H8a (`toActiveFrame`, `transverseRadius`, `center.x() vs z()`, `makeExtrapolation/TargetPlaneSurface`)<br>H2a/H4a/H5b/H6b (删除重复 `new TTree` 泄漏、`isMC && simData != nullptr` 守卫、`StatusCode::FAILURE` 替代 `throw`)<br>H1c/H2b/H5a/H7 (`seed_nr` 与 `measurement*` branch 填充与清空)<br>H1a/H8b (`pdgToCharge(pdg)` + `actsParticleHypothesis(pdg)`) | **MR1** (C5)<br>**MR4a** (C2, C3)<br>**MR4a** (C4)<br>**MR4d** (C1) | 崩溃/泄漏修复在 C2/C3，诊断新 branch 隔离在 C4 |
| 34 | `Tracking/Acts/RootWriterTools/RootWriterTools/RootTrajectoryStatesWriterTool.h` | M | Clean | `m_trackingGeometryTool` 成员 | **MR1** (C5) | 纯旋转上下文接入 |
| 35 | `Tracking/Acts/RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx` | M | **MIXED** | H1/H3/H5a/H6 (`toActiveFrame`, `transverseRadius` 用于 `t_r`/`r_hit`/`r`/`pT`)<br>H2 (删除重复 `new TTree` 泄漏), H4 (`rMax_fit[3]` → `[eSize]` 栈越界修复)<br>H5b (`pid == ±15, ±321` 与日志拼写修复) | **MR1** (C5)<br>**MR4a** (C3)<br>**MR4d** (C1) | 无人工开关的真实内存/越界修复 |
| 36 | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.h` | M | **MIXED** | H1 (`TrackPosition` 旋转转换 `(rotated ? -z : x, y)` 与 `bool rotated` 参数)<br>H2 (删除 `clear()` 与线程不安全 `mutable` 成员，返回 `std::optional`) | **MR1** (C6)<br>**MR4b** (C2) | 线程安全与几何旋转完全独立 |
| 37 | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.cxx` | M | **MIXED** | H1/H2b/H3b/H4b (`FaserActsFrameTransforms.h`, `makeTargetPlaneSurface`, `rotated ? x() : z()`)<br>H2a/H3a/H4a (栈局部 `ctx`/`gctx`/vectors、`m_stepSize > 0` 校验、空指针与 `covariance().has_value()` 防护、修复 `i + 1 < size()` 越界与 `cov` 循环 `i < 5`) | **MR1** (C6)<br>**MR4b** (C2) | 修复 3 个独立真实 bug（数据竞争、数组越界、协方差第 6 行错误缩放） |
| 38 | `PhysicsAnalysis/NtupleDumper/python/NtupleDumperConfig.py` | M | Clean | H1 (`REDUCED_CHARGE_TIMING_PRESETS`, `selectDefaultTimingPreset`, `getReducedChargeTimingKwargs`), H2 (`NtupleDumperAlgCfg` `timingPreset` 与非原地修改 `alg_kwargs`) | **MR3** (C2) | 与旋转、追踪 100% 解耦 |
| 39 | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` | M | **MIXED** | H3/H5 (`--materialMap`, `--geometryRotation`, 旋转感知 `MaterialSource`)<br>H2/H6b (`--timingPreset` 等 5 个 Reduced Charge CLI 及自动预设选择)<br>H1/H4/H6a (`--overflowFilt` 弃用修复崩溃、补 `f""` 前缀 + **补充修复 L6**：4-station `--CKFTrackType merge --useIFT` 透传 `TrackCollectionForward`/`Backward`/`MergeTrackCollection` 给 `MergeTrackCfg`) | **MR1** (C7)<br>**MR3** (C3)<br>**MR4a** (C1) | 补齐交付项 #1 要求的 4-station IFT `merge` 配置修复 |
| 40 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.h` | M | **MIXED** | H1 (移除未使用头文件/声明清理)<br>H3 (`OutputFaserFrame=true`)<br>H4 (`BlindingVetoChargeThreshold=40.0`)<br>H2/H5 (`dig2ExtraOffset`, `TimingShiftedOffsetNs`, `Dig2ChannelStart`, 4 个新 reduced-charge branch 成员) | **MR4a** (C1)<br>**MR1** (C6)<br>**MR4c** (C1)<br>**MR3** (C1) | **清理**：在 MR1 中删除已标记 deprecated 的死别名 `RotatedPhysicalAngles` |
| 41 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx` | M | **HEAVILY MIXED** | H1a/H4/H6/H7/H8/H9 (`fromActiveFrame`/`toActiveFrame`/`transverseRadius`、全站+`FASERNU-05` PixelPreshower+PreshowerScint 旋转外推与物理输出、POCA 顶点排序与输出)<br>H3 (基于 `m_wave_map` 的 2022–2026 / CaloNu 盲化通道查询与 `m_blindingVetoChargeCut`)<br>H1b/H2/H5/H10/H11 (两级 Dig1/Dig2 Preshower 回退、`SECONDARY`/`TIMING_SHIFTED` 处理、4 个新 branch 注册/填充/清零、`get_mean_scintillator_time`) | **MR1** (C6)<br>**MR4c** (C1)<br>**MR3** (C1) | 三大独立功能行区完全分离（H3 `1629–1672`、H5 `1700–1828`、H6–H9 `1884–2410`） |

### 1.3 净零文件、刻意剔除/延后项与新增基础设施文件

| 类别 | 文件 / 项 | 处理决策与理由 |
| --- | --- | --- |
| **净零中间文件（排除）** | `Tracking/Acts/TrackFinders/TrackFinders/TruthBasedInitialParameterTool.{h,cxx}` | 在 `d058aced` 误增未使用头文件、`5d700440` 已还原，相对 `b28f02da` 净 diff 为 0，不纳入任何 MR |
| **刻意剔除项** | `NtupleDumperAlg.h:154` `RotatedPhysicalAngles`；`CreateTrkTrackTool.cxx` H5 空白变更；`FaserActsFrameTransforms.h` 默认 `= true`；`FASERMagneticFieldWrapper()` 零参构造；`Seed::get_params` 3 参旧重载 | 死兼容别名 / 无意义格式噪音 / 允许静默进入半旋转态的危险默认参数 |
| **明确记录的 Out-of-Scope 下游消费者** | `PhysicsAnalysis/NeutrinoSearch/src/NeutrinoSearchAlg.cxx`；`Tracking/Acts/RootWriterTools/src/PerformanceWriterTool.cxx`（默认关闭）；`FaserActsPatternRecognition/` 与 `TrackFinders/` 旧 seeder；`TwoTrackOverlayNTuplerAlg` | 原分支未改动，保持 MR1 最小化；在 `FaserActsGeometry/doc/master_integration.md` 明确列明 StoreGate 活跃坐标系约定并提示审阅人；Overlay 验证继续采用 `/eos/home-x/xcheng/FASER/geoRotation_test/analysis/overlay_acts_to_faser.cpp` |
| **新增支撑文件（纳入对应 MR）** | **MR1**：`IFaserActsTrackingGeometrySvc.h`、`FaserActsAlignmentStore.{h,cxx}`、`FaserActsTrackingGeometrySvc.{h,cxx}`、`FaserActsAlignmentCondAlg.cxx`、`FaserNominalAlignmentCondAlg.cxx`、`FaserActsTrackingGeometryTool.cxx`、`FaserActsMaterialTrackWriterSvc.cxx`、`FaserActsGeometryConfigFlags.py`、`Control/CalypsoConfiguration/python/AllConfigFlags.py`、`FaserActsGeometry/CMakeLists.txt`、`FaserActsGeometry/test/FaserActsFrameTransforms_test.cxx`<br>**MR4d**：`FaserActsKalmanFilter/python/FaserActsConfigFlags.py`、`Control/CalypsoConfiguration/python/AllConfigFlags.py`、`FaserActsKalmanFilter/test/ParticleHypothesisHelpers_test.cxx`<br>**MR2**：`FaserActsKalmanFilter/test/CircleFitTrackSeedFixes_test.cxx`<br>**MR3**：`NtupleDumper/CMakeLists.txt`、`NtupleDumper/test/test_reduced_charge_config.py` | 补齐运行时 `GeometryRotation` 零半旋转传播链、统一 `ConfigFlags` 与 `<0.5 s` 回归单测 |

---

## 2. 分支结构、依赖有向无环图（DAG）与 Worktree 布局

### 2.1 分支依赖 DAG

```mermaid
flowchart LR
    UP["official/upstream-master (9efc808c)"]
    BK["BACKUP UNTOUCHED: fix/latest-seed-momentum-for-sazhang (d0143aff)"]

    UP --> MR1["mr/geo-rotation (MR1: 7 commits)"]
    MR1 -.->|"fast-forward mirror for faser/calypso/"| PUB["feature/acts-geometry-rotation"]

    UP --> MR3["mr/vetonu-reduced-charge (MR3: 3 commits)"]
    UP --> MR4a["mr/fix-writers-and-cli (MR4a: 4 commits)"]
    UP --> MR4b["mr/fix-thread-safety (MR4b: 2 commits)"]
    UP --> MR4c["mr/fix-cable-mapped-blinding (MR4c: 1 commit)"]

    MR4b --> MR4d["mr/infra-tracking-config (MR4d: 3 commits)"]
    MR4d --> MR2["mr/tracking-improvements (MR2: 7 commits, ZERO GeoRot dep)"]

    MR4a --> INT["mr/integration (Ordered Merges + 1 Glue Commit)"]
    MR4b --> INT
    MR4c --> INT
    MR4d --> INT
    MR2 --> INT
    MR3 --> INT
    MR1 --> INT
```

### 2.2 备份保护、Git Worktree 与构建目录布局

所有现有目录（尤其是 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1` 分支 `fix/latest-seed-momentum-for-sazhang`、`d0143aff` 以及 `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/calypso_run`）**保持绝对只读不修改**。严禁执行 `git push --force` 或未经授权推送至 `official` / `origin` / `sazhang` / `pawan`。

所有新建 worktree 通过主共享仓库 `/eos/home-x/xcheng/FASER/calypso` 创建在本地高速盘 `/tmp/mr_wt_<id>`，CMake 构建目录置于 `/dev/shm/mr_bld_<id>`（Tier 2，tmpfs RAM 盘，81 GiB 可用）或 `/tmp/mr_bld_<id>`（Tier 1/3 全量构建，1.1 TB 可用），构建安装产物（仅 `run/`）固化至 EOS：

| 分支 / 角色 | Base SHA | 本地 Worktree 路径 | 构建目录（完成后清理） | EOS 固化 `run/` 路径 | 构建层级 |
| --- | --- | --- | --- | --- | --- |
| `base/official-master-9efc808c` | `9efc808c` | `/tmp/mr_wt_base` | `/tmp/mr_bld_base` | `.../mr_refactor_builds/base_9efc808c/run` (3.8 GB) | **Tier 1**：236-pkg 全量洁净构建（一次性，~38 min） |
| `mr/geo-rotation` & `feature/acts-geometry-rotation` | `9efc808c` | `/tmp/mr_wt_mr1` | `/dev/shm/mr_bld_mr1` → 终验 `/tmp/mr_bld_mr1_full` | `.../mr_refactor_builds/mr1_geo_rotation/run` (终验 3.8 GB) | **Tier 2** (逐 commit ABI 闭包 6 pkg, ~45 s) → **Tier 3** (终验 236 pkg 全量) |
| `mr/vetonu-reduced-charge` | `9efc808c` | `/tmp/mr_wt_mr3` | `/dev/shm/mr_bld_mr3` | `.../mr_refactor_builds/mr3_reduced_charge/run` (<30 MB overlay) | **Tier 2** (`NtupleDumper` 1 pkg, ~15 s) |
| `mr/fix-writers-and-cli` | `9efc808c` | `/tmp/mr_wt_mr4a` | `/dev/shm/mr_bld_mr4a` | `.../mr_refactor_builds/mr4a_writers_cli/run` (<60 MB overlay) | **Tier 2** (4 pkgs, ~35 s) |
| `mr/fix-thread-safety` | `9efc808c` | `/tmp/mr_wt_mr4b` | `/dev/shm/mr_bld_mr4b` | `.../mr_refactor_builds/mr4b_thread_safety/run` (<40 MB overlay) | **Tier 2** (2 pkgs, ~25 s) |
| `mr/fix-cable-mapped-blinding` | `9efc808c` | `/tmp/mr_wt_mr4c` | `/dev/shm/mr_bld_mr4c` | `.../mr_refactor_builds/mr4c_blinding/run` (<25 MB overlay) | **Tier 2** (1 pkg, ~15 s) |
| `mr/infra-tracking-config` | `mr/fix-thread-safety` | `/tmp/mr_wt_mr4d` | `/dev/shm/mr_bld_mr4d` | `.../mr_refactor_builds/mr4d_tracking_config/run` (<50 MB overlay) | **Tier 2** (3 pkgs, ~30 s) |
| `mr/tracking-improvements` | `mr/infra-tracking-config` | `/tmp/mr_wt_mr2` | `/dev/shm/mr_bld_mr2` | `.../mr_refactor_builds/mr2_tracking_improvements/run` (<50 MB overlay) | **Tier 2** (2 pkgs, ~30 s) |
| `mr/integration` | `9efc808c` | `/tmp/mr_wt_integration` | `/tmp/mr_bld_integration` | `.../mr_refactor_builds/mr_integration/run` (3.8 GB) | **Tier 3**：236-pkg 全量洁净构建 (~38 min)，HTCondor 全矩阵唯一主镜像 |

> **AFS 配额保护**：所有构建脚本必须显式导出 `export CCACHE_DISABLE=1`，避免 `ccache` 在 `~/.ccache` 写入 AFS（当前 AFS 使用率 51%，仅用于存放 `<1 KB` HTCondor `.sub` 文件）。

### 2.3 `mr/integration` 确定性合入顺序

1. `git checkout -b mr/integration refs/remotes/official/upstream-master`（起点 `9efc808c`）
2. `git merge --no-ff mr/fix-writers-and-cli`（MR4a）
3. `git merge --no-ff mr/fix-thread-safety`（MR4b，0 冲突）
4. `git merge --no-ff mr/fix-cable-mapped-blinding`（MR4c，0 冲突）
5. `git merge --no-ff mr/infra-tracking-config`（MR4d，解耦 `CKF2.cxx` 与 writers 相邻行）
6. `git merge --no-ff mr/tracking-improvements`（MR2，基于 MR4d 无缝合入）
7. `git merge --no-ff mr/vetonu-reduced-charge`（MR3，与 MR4a/MR4c 在 `NtupleDumper` 不同行区干净合并）
8. `git merge --no-ff mr/geo-rotation`（MR1，合入所有旋转适配钩子）
9. 提交 1 个最小集成胶水 commit：`chore(integration): unify rotated/unrotated angular covariance dispatch and effective-config metadata`：
   - 在 `CKF2Config.py` 将 `flags.TrackingGeometry.GeometryRotation` 与 `flags.FaserActs.UseAnisotropicSeedAngles` 统一调度（旋转时走对角 `covPhi=1.0e-6`/`covTheta=8.41e-6` 且 `UsePhysicalSlopeCovariance=False`；未旋转时启用 `UsePhysicalSlopeCovariance=True`）；
   - 在 `CircleFitTrackSeedTool::initialize()` 加入跨 MR 非法状态拦截（见第 4.3 节）；
   - 统一输出包含 `TrackingGeometry.*` + `FaserActs.*` + `NtupleDumper` 的 `FASER_EFFECTIVE_CONFIG_JSON`。

---

## 3. 各分支原子提交计划（One Logical Change per Commit）

每个 commit 必须满足：**单逻辑改动（代码 + 配置 + 文档 + 单测）**，且通过 `scripts/verify_atomic_commit.sh` 自动化流水线（`git diff --check` + `flake8_atlas` + `cmake --build` 零错误且通过 `libchecker_gccplugins.so` + 对应 `ctest` 与组件加载检查）。

### 3.1 MR1：`mr/geo-rotation`（7 个原子 Commits，镜像为 `feature/acts-geometry-rotation`）

| # | Commit Message | 涉及文件 | 构建目标（Tier-2 Overlay） | 必过验证 |
| :-: | --- | --- | --- | --- |
| **C1** | `feat(geometry): add frame transform helpers, runtime GeometryRotation context and rotated B-field wrapper` | `IFaserActsTrackingGeometrySvc.h`, `FaserActsFrameTransforms.h`, `FaserActsGeometryContext.h`, `FASERMagneticFieldWrapper.h`, `FaserActsAlignmentStore.{h,cxx}`, `FaserActsGeometry/CMakeLists.txt`, `test/FaserActsFrameTransforms_test.cxx` | ABI 闭包 6 pkgs（`FaserActsGeometry` 及下游） | `ctest -R FaserActsFrameTransforms_test`（验证 $R^TR=I$, $\det R=1$, 平面局部轴, $R(\nabla B)R^T$ 有限差分） |
| **C2** | `feat(geometry): wire GeometryRotation property through TrackingGeometrySvc, alignment algs and volume/layer builders` | `FaserActsTrackingGeometrySvc.{h,cxx}`, `FaserActsDetectorElement.{h,cxx}`, `CuboidVolumeBuilder.cxx`, `FaserActsLayerBuilder.cxx`, `FaserActsAlignmentCondAlg.cxx`, `FaserNominalAlignmentCondAlg.cxx`, `FaserActsTrackingGeometryTool.cxx`, `FaserActsMaterialTrackWriterSvc.cxx` | ABI 闭包 6 pkgs | 全部 8 处上下文点静态检查 `grep` 为 0 硬编码默认；`ctest -R FaserActsGeometryBoundary_test` |
| **C3** | `feat(geometry): add TrackingGeometry.GeometryRotation flag, rotated material map resolver and frame validator` | `FaserActsGeometryConfigFlags.py`, `Control/CalypsoConfiguration/python/AllConfigFlags.py`, `ActsGeometryConfig.py`, `RotatedMaterialMap.py`, `FaserActsExtrapolationTool.cxx`, `FaserActsGeometryBoundaryTestAlg.cxx` | ABI 闭包 + `CalypsoConfiguration` | Python 单测验证 `verifyMaterialMapFrame()` 拦截错配；`FaserActsGeometryBoundary_test` 在 `GeometryRotation=False` 与 `True` 下双通 |
| **C4** | `feat(kalman): adapt CKF2, KalmanFitterTool, CircleFitTrackSeedTool and seed angular Jacobian to GeometryRotation` | `FaserActsKalmanFilterAlg.cxx`, `CKF2.cxx` (H1/H3a/H4/H5), `KalmanFitterTool.cxx` (H1/H3/H4/H6a/H8a + L4 `TSOS4Residual` 物理坐标), `CircleFitTrackSeedTool.{h,cxx}` (旋转相关 hunks，删 3 参旧 `get_params`), `CKF2Config.py` (`GeometryRotation=True` → `sigma_phi=2.9e-4`) | `FaserActsKalmanFilter` | `100116` 20-evt 双模式 (`False`/`True`) 冒烟；`False` 下与 `9efc808c` 0-ULP 一致 |
| **C5** | `feat(writers): adapt ACTS seed, summary and states ROOT writers to GeometryRotation` | `RootSeedWriteTool.{h,cxx}` (H1b/H2/H4/H6/H7b/H8a), `RootTrajectorySummaryWriterTool.cxx` (H1b/H3/H4b/H5c/H6a/H8a), `RootTrajectoryStatesWriterTool.{h,cxx}` (H1/H3/H5a/H6) | `FaserActsKalmanFilter`, `RootWriterTools` | `110051` 20-evt `noDiagnostics=False` 验证 `r`, `pT`, `t_r` 旋转/未旋转闭合 |
| **C6** | `feat(vertexing,ntuple): adapt POCA vertexing, FASERNU-05 PixelPreshower and NtupleDumper output frame to GeometryRotation` | `PointOfClosestApproachSearchTool.{h,cxx}` (旋转 hunks), `NtupleDumperAlg.{h,cxx}` (`OutputFaserFrame=true`, H4/H6/H7/H8/H9) | `FaserActsVertexing`, `NtupleDumper` | `110051` 20-evt (`TI12MC04` + `TI12MC05` PixelPreshower) xAOD→PHYS 物理坐标系闭环 |
| **C7** | `feat(reco): expose --geometryRotation and --materialMap CLI options and document rotated ACTS frame` | `faser_reco.py` (H1/H3), `faser_ntuple_maker.py` (H3/H5), `FaserActsGeometry/doc/master_integration.md` | `Reconstruction`, `NtupleDumper`, `FaserActsGeometry` | `--help` + `flake8_atlas` + **Gate C0** 全量 200-evt 比特一致验证 |

### 3.2 MR3：`mr/vetonu-reduced-charge`（3 个原子 Commits）

| # | Commit Message | 涉及文件 | 构建目标 | 必过验证 |
| :-: | --- | --- | --- | --- |
| **C1** | `feat(ntuple): add cable-mapped two-tier reduced VetoNu charge, TIMING_SHIFTED handling and diagnostic branches` | `NtupleDumperAlg.h` (H2/H5), `NtupleDumperAlg.cxx` (H1b/H2/H5/H10/H11) | `NtupleDumper` (1 pkg, ~15 s) | 编译 + 2024 CaloNu `015849` & 2025 `020012` 200-evt 冒烟 |
| **C2** | `feat(ntuple): add period- and MC-aware reduced VetoNu charge timing presets and unit tests` | `NtupleDumperConfig.py` (H1/H2), `NtupleDumper/CMakeLists.txt`, `NtupleDumper/test/test_reduced_charge_config.py` | `NtupleDumper` | `ctest -R test_reduced_charge_config` + `flake8_atlas` |
| **C3** | `feat(ntuple): expose reduced VetoNu charge timing preset and override CLI flags in faser_ntuple_maker` | `faser_ntuple_maker.py` (H2/H6b) | `NtupleDumper` | **Gate C1**（2022–2026 Data + MC24 GENIE + Ben Wilson 一致性；非 reduced-charge branch 与 `9efc808c` 100% 比特一致） |

### 3.3 MR4a：`mr/fix-writers-and-cli`（4 个原子 Commits）

| # | Commit Message | 涉及文件 | 构建目标 | 必过验证 |
| :-: | --- | --- | --- | --- |
| **C1** | `fix(reco,ntuple): fix CLI arg typos, deprecated --overflowFilt crash and 4-station IFT MergeTrackCfg wiring` | `faser_reco.py` (H2), `faser_ntuple_maker.py` (H1/H4/H6a + L6 4-st `MergeTrackCfg`), `NtupleDumperAlg.h` (H1 死头文件清理) | `Reconstruction`, `NtupleDumper` | `flake8_atlas` + `faser_reco.py --cond` + `faser_ntuple_maker.py --useIFT --CKFTrackType merge` 冒烟 |
| **C2** | `fix(writers): guard null TrackerSimData on real data and fill reco seed params unconditionally` | `RootSeedWriteTool.cxx` (H3/H5/H7a/H8b), `RootTrajectorySummaryWriterTool.cxx` (H4a/H5b/H6b) | `FaserActsKalmanFilter` | Real Data `015849` 开启 `noDiagnostics=False, seedWriter=True, SummaryWriter=True` 不再 SIGSEGV |
| **C3** | `fix(kalman,writers): fix TTree double-allocation leaks, rMax_fit stack OOB, seedNumber underflow and log hygiene` | `RootTrajectorySummaryWriterTool.cxx` (H2a), `RootTrajectoryStatesWriterTool.cxx` (H2/H4), `CKF2.{h,cxx}` (H2/H6), `KalmanFitterTool.cxx` (H7), `CreateTrkTrackTool.cxx` (H3) | `FaserActsKalmanFilter`, `RootWriterTools` | `100116` 50-evt 验证 `seed_nr != UINT_MAX`、无 `std::cout` 刷屏、`TrackCollection` 0-ULP 一致 |
| **C4** | `feat(writers): add optional seed_nr and per-track measurement diagnostic branches to SummaryWriter` | `RootTrajectorySummaryWriterTool.{h,cxx}` (H1c/H2b/H5a/H7), `CKF2Config.py` (透传 `writeMeasurements=False` 默认) | `FaserActsKalmanFilter` | `writeMeasurements=False/True` 双冒烟，默认与 `master` 保持紧凑 |

### 3.4 MR4b：`mr/fix-thread-safety`（2 个原子 Commits）

| # | Commit Message | 涉及文件 | 构建目标 | 必过验证 |
| :-: | --- | --- | --- | --- |
| **C1** | `fix(kalman): remove static event maps from CircleFitTrackSeedTool for thread and cross-event safety` | `CircleFitTrackSeedTool.{h,cxx}` (H1c/H2/H3a/H4b/H5a/H7c/H8b) | `FaserActsKalmanFilter` | 连续多事件与双 `CKF2` 实例同进程运行，`TrackCollection` 与 `9efc808c` 0-ULP 一致 |
| **C2** | `fix(vertexing): remove mutable state, fix candidate loop OOB and covariance scaling bounds in POCA tool` | `PointOfClosestApproachSearchTool.{h,cxx}` (H2a/H3a/H4a) | `FaserActsVertexing` | `libchecker_gccplugins.so` 零线程安全告警 + `110051` 50-evt 顶点重建回归 |

### 3.5 MR4c：`mr/fix-cable-mapped-blinding`（1 个原子 Commit）

| # | Commit Message | 涉及文件 | 构建目标 | 必过验证 |
| :-: | --- | --- | --- | --- |
| **C1** | `fix(ntuple): use WaveformCableMappingTool channels and configurable threshold for real-data blinding` | `NtupleDumperAlg.h` (H4), `NtupleDumperAlg.cxx` (H3) | `NtupleDumper` | 2022/2023/2024-pre（与 `{4,5,6,7,14}` 映射一致）+ 2024 CaloNu `015849`（正确读取 ch 20–23）+ `--unblind`/`--onlyblind` 验证 |

### 3.6 MR4d：`mr/infra-tracking-config`（3 个原子 Commits，基于 MR4b）

| # | Commit Message | 涉及文件 | 构建目标 | 必过验证 |
| :-: | --- | --- | --- | --- |
| **C1** | `feat(kalman,writers): add configurable AbsPdgHypothesis and fix hadron pdgToCharge sign lookup` | `ParticleHypothesisHelpers.h`, `CKF2.{h,cxx}` (H1/H2/H3a/H9), `CreateTrkTrackTool.{h,cxx}` (H1/H2/H4), `KalmanFitterTool.{h,cxx}` (H1/H2/H5/H8b), `CircleFitTrackSeedTool.{h,cxx}` (`AbsPdgHypothesis`), `RootSeedWriteTool.cxx` (H1a/H8c), `RootTrajectorySummaryWriterTool.cxx` (H1a/H8b), `RootTrajectoryStatesWriterTool.cxx` (H5b), `FaserActsKalmanFilter/CMakeLists.txt`, `test/ParticleHypothesisHelpers_test.cxx` | `FaserActsKalmanFilter`, `RootWriterTools` | `ctest -R ParticleHypothesisHelpers_test`（验证 $e^\pm,\mu^\pm,\tau^\pm,\pi^\pm,K^\pm,p/\bar{p}$ 电荷符号与非法 PDG 拒绝） |
| **C2** | `feat(kalman): expose CKF material-effect switches and configurable KF/Seed thresholds with master defaults` | `TrackFinderFunction.{h,cxx}`, `CKF2.{h,cxx}` (`CkfMultipleScattering`, `CkfEnergyLoss`, `MaxSharedClusters`, `MinNumberMeasurements`), `KalmanFitterTool.{h,cxx}` (`RefitCovarianceScale`, `OriginOffsetMm`), `CircleFitTrackSeedTool.{h,cxx}` (wire `std_cluster=0.0231`, `OriginOffsetMm`, `BackwardOriginZMm`, `MinSeedClusters`, `MaxSharedSeedClusters`) | `FaserActsKalmanFilter` | 默认参数下 100-evt 与 `9efc808c` 0-ULP 一致；`CkfMultipleScattering=False`/`CkfEnergyLoss=False` 冒烟 |
| **C3** | `feat(kalman): add FaserActs ConfigFlags, non-clobbering CKF2Cfg kwargs and effective-config logging` | `FaserActsKalmanFilter/python/FaserActsConfigFlags.py`, `Control/CalypsoConfiguration/python/AllConfigFlags.py`, `CKF2Config.py` (`kwargs.setdefault`, `absPdgHypothesis`, `initialVarianceInflation`, `seedToolKwargs`, `FASER_EFFECTIVE_CONFIG_JSON`) | `FaserActsKalmanFilter`, `CalypsoConfiguration` | `flake8_atlas` + 组件配置验证 + 默认输出与 `9efc808c` 0-ULP 一致 |

### 3.7 MR2：`mr/tracking-improvements`（7 个原子 Commits，基于 MR4d，**0 几何旋转依赖**）

| # | Commit Message | 涉及文件 | 构建目标 | 必过验证 |
| :-: | --- | --- | --- | --- |
| **C1** | `fix(kalman): add candidate-isolated CKF smoothing option (IsolateCandidateSmoothing) with unit test` | `CKF2.{h,cxx}` (H4/H7, default `false`), `CKF2Config.py`, `FaserActsConfigFlags.py`, `CMakeLists.txt`, `test/CandidateIsolatedSmoothing_test.cxx`, `doc/candidate_smoothing.md` | `FaserActsKalmanFilter` | `ctest -R CandidateIsolatedSmoothing`；`False` 时 0-ULP 匹配 `master`，`True` 时消除共享状态平滑覆写 |
| **C2** | `fix(seeding): add FixGetYNaN numerical stability guard and NaN-safe seed comparator` | `CircleFitTrackSeedTool.{h,cxx}` (`FixGetYNaN=false`, radicand clamp + `dzOut` penalty + non-finite score handling), `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` (initial) | `FaserActsKalmanFilter` | `ctest -R CircleFitTrackSeedFixes_test`（验证 1,000 组对抗性 `{NaN, Inf, finite}` 排序严格弱序与负根号防护） |
| **C3** | `feat(seeding): add UseLocalTangent analytical circle tangent seed direction option` | `CircleFitTrackSeedTool.{h,cxx}` (`UseLocalTangent=false`, `localTangentAtZ`), `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` | `FaserActsKalmanFilter` | `ctest -R CircleFitTrackSeedFixes_test`（验证解析圆弧切线消除两站弦角电荷符号偏移） |
| **C4** | `feat(seeding): add configurable SeedBFieldTesla effective dipole field parameter (experimental 0.473662 T preset)` | `CircleFitTrackSeedTool.{h,cxx}` (`SeedBFieldTesla=0.55`), `CKF2Config.py`, `FaserActsConfigFlags.py` (显式标注 `[EXPERIMENTAL CONFIGURATION]`), `test/CircleFitTrackSeedFixes_test.cxx` | `FaserActsKalmanFilter` | `ctest -R CircleFitTrackSeedFixes_test` + 验证默认 `0.55` 0-ULP 匹配 `master`，`0.473662` 打印 `[EXPERIMENTAL]` WARNING 日志 |
| **C5** | `fix(seeding): add frame-independent FixSeedLocCovariance option correcting swapped covLoc0/covLoc1` | `CKF2Config.py` (`FixSeedLocCovariance=False` 默认), `FaserActsConfigFlags.py` | `FaserActsKalmanFilter` | `flake8_atlas` + 未旋转 `100116` 50-evt 验证 `covLoc0=0.0361, covLoc1=81.0` |
| **C6** | `feat(seeding): add frame-agnostic UseAnisotropicSeedAngles with SPD pole-regularized unrotated Jacobian` | `CircleFitTrackSeedTool.{h,cxx}` (`UsePhysicalSlopeCovariance=false`, `SeedSlopeVarTx`, `SeedSlopeVarTy`, `SeedPoleFloor`, SPD 2×2 Jacobian), `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` | `FaserActsKalmanFilter` | `ctest -R CircleFitTrackSeedFixes_test`（验证 $r_\perp=0$ 严格正定且 $\Sigma_{\phi\phi}\to 0.1089$、$r_\perp\gg s_{\text{floor}}$ 收敛至精确解析 Jacobian）；未旋转 `100116` 50-evt 冒烟 |
| **C7** | `feat(seeding): add frame-agnostic exploratory SeedPreFilter, SeedImprovedDedup and FASER-frame SeedStripFieldFit` | `CircleFitTrackSeedTool.{h,cxx}` (物理 FASER `FieldProfileGrid` 直接查 `FaserFieldCache` + `cl->detectorElement()->transform()`), `CKF2Config.py`, `FaserActsConfigFlags.py`, `test/CircleFitTrackSeedFixes_test.cxx` | `FaserActsKalmanFilter` | `ctest -R CircleFitTrackSeedFixes_test`（18-wafer 合成测试精确恢复 5 参数）+ 未旋转 `110051` 50-evt 开启三开关零崩溃验证 |

---

## 4. 统一 Gaudi / Athena 配置属性规范表

### 4.1 完整配置属性、ConfigFlags 与默认值注册表

> **原则**：(1) 复用现有 `TrackingGeometry.*`、`CKF2`、`CircleFitTrackSeedTool`、`NtupleDumperAlg` 属性名；(2) 所有未在官方合入前获得物理验收的开关默认严格等于官方 `master` 行为；(3) 实验调参值（如 `SeedBFieldTesla = 0.473662 T`）显式标注 `[EXPERIMENTAL CONFIGURATION]`；(4) 纯崩溃/内存泄漏/越界/无物理变化的线程安全修复（MR4a C1–C3, MR4b, MR4c）**不设人工开关**。

| ConfigFlag / CLI 入口 | Gaudi 组件与属性名 | C++ 类型 | 官方兼容默认值 | 推荐 / 实验预设值 | 引入 MR (Commit) | 日志与元数据级别 |
| --- | --- | --- | --- | --- | --- | --- |
| `TrackingGeometry.GeometryRotation` / `--geometryRotation` | `FaserActsTrackingGeometrySvc.GeometryRotation` | `bool` | `false` | `true`（旋转预设） | **MR1** (C2/C3/C7) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `TrackingGeometry.MaterialSource` / `--materialMap` | `FaserActsTrackingGeometrySvc.MaterialMapInputFile` | `std::string` | `"COOL"` → 自动按 `GeometryRotation` 解析未旋转 CVMFS 或 `"RotatedInput"` | 显式验证路径 / `FASER_ACTS_MATERIAL_MAP` | **已有** + **MR1** (C3/C7) | `INFO` + 解析后 realpath & size |
| `NtupleDumperAlg` kwarg | `NtupleDumperAlg.OutputFaserFrame` | `bool` | `true` | `true`（输出物理 FASER 坐标系） | **MR1** (C6) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.AbsPdgHypothesis` | `CKF2`/`CreateTrkTrackTool`/`KalmanFitterTool`/`CircleFitTrackSeedTool` `.AbsPdgHypothesis` | `int` | `13` ($\mu$) | `11` ($e$, Dark Photon 控制) | **MR4d** (C1/C3) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.CkfMultipleScattering` | `CKF2.CkfMultipleScattering` | `bool` | `true` | `true`（诊断消融可关） | **MR4d** (C2/C3) | `INFO` |
| `FaserActs.CkfEnergyLoss` | `CKF2.CkfEnergyLoss` | `bool` | `true` | `true`（诊断消融可关） | **MR4d** (C2/C3) | `INFO` |
| `CKF2Cfg` kwarg | `CKF2.MaxSharedClusters` & `MinNumberMeasurements` | `size_t` / `int` | `6` / `12` | `6` / `12` | **MR4d** (C2) | `INFO` |
| `CKF2Cfg` kwarg | `KalmanFitterTool.RefitCovarianceScale` & `OriginOffsetMm` | `double` | `10.0` / `10.0` | `10.0` / `10.0` | **MR4d** (C2) | `INFO` |
| `CKF2Cfg` kwarg | `CircleFitTrackSeedTool.std_cluster`, `OriginOffsetMm`, `BackwardOriginZMm`, `MinSeedClusters`, `MaxSharedSeedClusters` | `double` / `size_t` | `0.0231`, `10.0`, `2470.0`, `10`, `6` | 同左（显式化原硬编码） | **MR4d** (C2) | `INFO` |
| `CKF2Cfg` kwarg | `RootTrajectorySummaryWriterTool.writeMeasurements` | `bool` | `false` | 诊断需测量细节时设 `true` | **MR4a** (C4) | `INFO` |
| `NtupleDumperAlg` kwarg | `NtupleDumperAlg.BlindingVetoChargeThreshold` | `double` | `40.0` pC | `40.0` pC | **MR4c** (C1) | `INFO` |
| `FaserActs.IsolateCandidateSmoothing` | `CKF2.IsolateCandidateSmoothing` | `bool` | `false` | `true`（Stage-09 推荐预设） | **MR2** (C1) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.FixGetYNaN` | `CircleFitTrackSeedTool.FixGetYNaN` | `bool` | `false` | `true`（Stage-09 推荐预设） | **MR2** (C2) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.UseLocalTangent` | `CircleFitTrackSeedTool.UseLocalTangent` | `bool` | `false` | `true`（Stage-09 推荐预设） | **MR2** (C3) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.SeedBFieldTesla` | `CircleFitTrackSeedTool.SeedBFieldTesla` | `double` | `0.55` T | **`0.473662` T `[EXPERIMENTAL CONFIGURATION]`** | **MR2** (C4) | 偏离 `0.55` 时输出 `[EXPERIMENTAL CONFIGURATION]` `WARNING` + 元数据标记 |
| `FaserActs.FixSeedLocCovariance` | `CKF2Cfg` → `CircleFitTrackSeedTool.covLoc0/1` | `bool` | `false` (`81.0` / `0.0361`) | `true` (`0.0361` / `81.0 mm²`) | **MR2** (C5) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.UseAnisotropicSeedAngles` | `CKF2Cfg` → 旋转系对角 `covPhi`/`covTheta`；未旋转系 `CircleFitTrackSeedTool.UsePhysicalSlopeCovariance` | `bool` | `false` | `true`（Stage-09 推荐预设） | **MR2** (C6) + **INT** | `INFO` + 明确记录 `covPhi`/`covTheta`/`UsePhysicalSlopeCovariance` |
| `FaserActs.SeedSigmaTy` / `SeedSigmaTx` | `CircleFitTrackSeedTool.SeedSlopeVarTy` / `SeedSlopeVarTx` / `SeedPoleFloor` | `double` | `1.0e-4` / `2.9e-4` rad (`1.0e-6` / `8.41e-6` / `8.7879e-3`) | 同左（仅在 `UseAnisotropicSeedAngles=True` 生效） | **MR2** (C6) | `INFO` |
| `FaserActs.SeedPreFilter` (+ `PreFilterMaxTx`/`MaxDeltaTx`/`MaxXSagittaMm`) | `CircleFitTrackSeedTool.SeedPreFilter` 等 | `bool` / `double` | `false` (`0.12`, `0.045`, `5.0`) | `[EXPERIMENTAL CONFIGURATION]` 仅探索测试开启 | **MR2** (C7) | `WARNING` 当开启时 |
| `FaserActs.SeedImprovedDedup` (+ `MaxSharedS23Clusters`, `SeedMaxReducedChi2`) | `CircleFitTrackSeedTool.SeedImprovedDedup` 等 | `bool` / `size_t` / `double` | `false` (`4`, `35.0`) | `[EXPERIMENTAL CONFIGURATION]` 仅探索测试开启 | **MR2** (C7) | `WARNING` 当开启时 |
| `FaserActs.SeedStripFieldFit` (+ `FieldGridZMinMm`/`MaxMm`/`StepMm`) | `CircleFitTrackSeedTool.SeedStripFieldFit` 等 | `bool` / `double` | `false` (`-2000`, `2600`, `1.0`) | `[EXPERIMENTAL CONFIGURATION]` 仅探索测试开启 | **MR2** (C7) | `WARNING` 当开启时 |
| `--timingPreset` / `NtupleDumperAlgCfg(timingPreset=...)` | `NtupleDumperAlg.{VetoVetoNuTimeDifference, PreshowerVetoNuTimeDifference, PreshowerDig2ExtraOffset, ReducedChargeIntegrationTime, TimingShiftedOffsetNs, Dig2ChannelStart}` | `double` / `int` | `data_default` (`33.165`, `53.625`, `0.0`, `35.0`, `16.0`, `16`) | `data_caloNu`, `data_2025`, `data_2026`, `mc` 自动选择或 CLI 覆写 | **MR3** (C1–C3) | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |

> **命名预设辅助函数**（位于 `FaserActsConfigFlags.py`）：
> - `applyFaserActsPreset(flags, "official_master")`：全部恢复官方默认。
> - `applyFaserActsPreset(flags, "rotation_only")`：仅 `TrackingGeometry.GeometryRotation = True`（其余全部默认）。
> - `applyFaserActsPreset(flags, "stage09_recommended")`：`GeometryRotation=True`, `IsolateCandidateSmoothing=True`, `FixGetYNaN=True`, `UseLocalTangent=True`, `FixSeedLocCovariance=True`, `UseAnisotropicSeedAngles=True`, `SeedBFieldTesla=0.473662`（显式附带 `[EXPERIMENTAL CONFIGURATION]` 标记）。

### 4.2 未旋转系 `UsePhysicalSlopeCovariance` 严格正定（SPD）极点正则化公式（MR2 C6 规格）

在未旋转物理 FASER 坐标系中，给定种子方向单位向量 $(d_x, d_y, d_z)$（$d_z > 0$，斜率 $t_x = d_x/d_z, t_y = d_y/d_z$，径向斜率 $r_\perp = \sqrt{t_x^2 + t_y^2}$）与目标物理斜率方差 $C_{t_x} = \text{SeedSlopeVarTx} = 8.41\times 10^{-6}$、$C_{t_y} = \text{SeedSlopeVarTy} = 1.0\times 10^{-6}$、极点截断 $s_{\text{floor}} = \text{SeedPoleFloor} = 2.9\times 10^{-4}/3.3\times 10^{-2} \approx 8.7878788\times 10^{-3}$：

$$\hat{c} = \begin{cases} t_x / r_\perp & r_\perp > 10^{-12} \\ 1 & \text{otherwise}\end{cases}, \quad \hat{s} = \begin{cases} t_y / r_\perp & r_\perp > 10^{-12} \\ 0 & \text{otherwise}\end{cases}, \quad r_{\text{eff}} = \sqrt{r_\perp^2 + s_{\text{floor}}^2},$$

$$J_{\text{ang}} = \begin{pmatrix} -\hat{s} / r_{\text{eff}} & +\hat{c} / r_{\text{eff}} \\ \hat{c} / (1 + r_\perp^2) & \hat{s} / (1 + r_\perp^2) \end{pmatrix}, \quad w_{\text{pole}} = \frac{s_{\text{floor}}^4}{(r_\perp^2 + s_{\text{floor}}^2)^2},$$

$$\Sigma_{(\phi_F, \theta_F)} = J_{\text{ang}} \begin{pmatrix} C_{t_x} & 0 \\ 0 & C_{t_y} \end{pmatrix} J_{\text{ang}}^T + \begin{pmatrix} w_{\text{pole}} \frac{\max(C_{t_x} - C_{t_y}, 0)}{s_{\text{floor}}^2} & 0 \\ 0 & 0 \end{pmatrix}.$$

**数学性质**（由 `CircleFitTrackSeedFixes_test.cxx` 强制断言）：
1. $\det J_{\text{ang}} = -1/[r_{\text{eff}}(1 + r_\perp^2)] \ne 0$，故首项处处严格对称正定，叠加半正定极点修正后 **$\Sigma_{(\phi_F, \theta_F)}$ 在整个相空间（含 $t_x = t_y = 0$）严格 SPD**；
2. 当 $r_\perp \to 0$ 时，$\Sigma_{\phi\phi} \to C_{t_x}/s_{\text{floor}}^2 = 100 \times (0.033)^2 = 0.1089\text{ rad}^2$（无缝衔接 `master`，无极点奇异、无退化为零、与任意方位角无关）；
3. 当 $r_\perp \gg s_{\text{floor}}$ 时，$w_{\text{pole}} = \mathcal{O}((s_{\text{floor}}/r_\perp)^4) \to 0$，收敛至精确解析斜率-球坐标变换（含正确的非对角 $\text{Cov}(\phi_F, \theta_F)$ 相关项）。

### 4.3 非法配置快速失败拦截规则（Fail-Fast Illegal-State Guards）

| 规则 ID | 检查位置 | 拦截条件 | 行为 |
| --- | --- | --- | --- |
| **G1（材料图坐标系一致性）** | `RotatedMaterialMap.py::verifyMaterialMapFrame()`（由 `ActsTrackingGeometrySvcCfg` 调用） | 读取材料图 JSON 首条 `Surfaces.entries[0].value.material.binUtility.transform`：未旋转图为 `rotation == null` 且 `|translation[2]| > 100`；旋转行主序图为 `rotation == [0,0,1, 0,1,0, -1,0,0]` 且 `|translation[0]| > 100`。若与 `flags.TrackingGeometry.GeometryRotation` 不一致 | 立即抛出 `ValueError("Illegal half-rotated state: ...")`，在 Athena 启动前终止 |
| **G2（禁止静默回退未旋转材料图）** | `RotatedMaterialMap.py::rotatedMaterialMapPath(..., require_exists=True)` | `GeometryRotation == True` 且无法解析有效旋转材料图文件 | 立即抛出 `FileNotFoundError`（绝不回退 `material-maps-alma9.json`） |
| **G3（未旋转静态极点 `covPhi` 防护）** | `CircleFitTrackSeedTool::initialize()` | `!rotated && !m_usePhysicalSlopeCovariance && m_covPhi < 1.0e-3` | `ATH_MSG_ERROR` 并返回 `StatusCode::FAILURE`（阻止在 $\theta_F\approx 0$ 极点施加亚 mrad 静态 $\phi_F$ 方差） |
| **G4（旋转系禁用未旋转极点 Jacobian）** | `CircleFitTrackSeedTool::initialize()`（集成后） | `rotated && m_usePhysicalSlopeCovariance` | `ATH_MSG_ERROR` 并返回 `StatusCode::FAILURE`（旋转赤道系直接使用对角 `covPhi`/`covTheta`） |
| **G5（粒子假设白名单）** | `CKF2` / `CreateTrkTrackTool` / `KalmanFitterTool` / `CircleFitTrackSeedTool::initialize()` | `!isSupportedHypothesisPdg(AbsPdgHypothesis)`（仅允许 `{11, 13, 15, 211, 321, 2212}`） | 返回 `StatusCode::FAILURE` |
| **G6（编译期半旋转防护）** | `FaserActsFrameTransforms.h`, `FASERMagneticFieldWrapper.h`, `CircleFitTrackSeedTool.h` | 任何调用遗漏显式 `rotated` / `fgctx` | C++17 编译直接报错 |

### 4.4 运行日志与输出元数据 Schema

每次作业在配置阶段（`CKF2Cfg` / `ActsTrackingGeometrySvcCfg` / `NtupleDumperAlgCfg`）输出单行结构化日志：

```text
FASER_EFFECTIVE_CONFIG_JSON={"schema_version":1,"calypso_git_sha":"...","loaded_libs":[...],"geom":"FASERNU-04","cond":"OFLCOND-FASER-05","geometry_rotation":true,"material_map":{"path":"...","frame":"rotated_rowmajor","size_bytes":47261334},"tracking_mode":"3station_forward","masked_layers":[0,1,2,3,4,5],"faser_acts":{...},"reduced_charge":{...},"experimental_overrides":["SeedBFieldTesla=0.473662"]}
```

同时，性能测试框架将上述完全一致的 JSON 写入每个 shard 的 `run_manifest.json`，并在输出 ROOT 文件中持久化为 `TNamed("faser_effective_config_json", json_str)`，保证任意一张图或指标表均可 100% 溯源到精确编译版本、加载 `.so`（来自 `/proc/self/maps`）与有效开关集合。

---

## 5. 独立可复现性能测试框架架构与验证矩阵

框架位于本仓库 `/eos/home-x/xcheng/FASER/geoRotation_test`，严格遵守仓库既有约定（只保留紧凑结果、零持久 xAOD、C++17 多线程归约、所有图表全英文并保存 PNG + 逐图 PDF + 多页汇报 PDF + bin counts JSON）。

### 5.1 框架模块布局（全部位于 `geoRotation_test/`）

| 路径 | 职责 |
| --- | --- |
| `configs/mr_matrix_samples.json` | 冻结全部 4 大类样本路径、精确 entry ranges、几何/条件/对齐标签与 3-station / 4-station `maskedLayers` 定义 |
| `configs/mr_matrix_configs.py` | **配置矩阵自动生成器**：程序化生成全部 16 个测试臂（Unrotated × 8 与 Rotated × 8）+ 探索臂（3 个），输出标准化 JSON spec 并断言除目标开关外所有输入/对齐/条件/cuts 100% 相同 |
| `configs/matrix_tracking_runner.py` | **多实例单遍 Athena 运行器**：在单一事件循环内复用 `Clusterization -> SpacePoint -> SegmentFit -> GhostBusters -> xAODTruthCnv`，按同一 `GeometryRotation` 帧并行挂载多个状态隔离的 `CKF2Cfg` 实例（各自独立 `OutputCollection`、`SeedWriter`、`StatesWriter`、`SummaryWriter`），实现 **~5× HTCondor 加速**；同时支持 `--single-arm` 模式用于 Gate C4 跨进程比特闭合检验 |
| `configs/matrix_overlay_runner.py` | 复用/封装 `configs/overlay_reco_ntuple.py` 与 `overlay_acts_to_faser.cpp`，自动生成 Overlay 矩阵配置 |
| `configs/matrix_realdata_runner.py` | 真实数据 RAW→scratch xAOD→PHYS 与 3-st/4-st 追踪配对运行器（xAOD 在 worker scratch 即时清理） |
| `analysis/mr_matrix_reduce.cpp` | 高性能 C++17 (ROOT RDataFrame / TTreeReader, OpenMP) worker 端归约器：基于稳定 `EventKey` / `TruthParticleKey` / `SeedKey` / `DataTrackKey` 生成紧凑 per-shard Parquet/ROOT/JSON 统计表与 9 层 P/F/S 直方图 |
| `analysis/mr_matrix_analyze.py` | 合并全部 shard（强制核对 `0` 重复事件、`0` 身份失配、100% 覆盖），计算三子集指标（Unconditional 4×4 转移表、Common Intersection、Exact Same-Hit）及 Wilson / McNemar / Event-Cluster Bootstrap 区间 |
| `analysis/mr_matrix_figures.py` | 生成全套英文汇报图表（逐图 PNG + PDF + 多页 `mr_refactor_validation_report.pdf` + `bin_counts.json` + `index.md`），兼容 `roadmap/05_reference_figures.md` 规范 |
| `scripts/submit_mr_matrix.py` & `scripts/mr_matrix_worker.sh` | HTCondor 批量提交器：自动实时查询 `condor_status -schedd` 与 `condor_q -totals`，**强制排除 `bigbird21.cern.ch`**，轻量 `.sub` 写入 `~/condor/geoRotation_test/stage10_mr_refactor/`，冻结代码与二进制到 EOS `frozen_code/`/`frozen_bin/`，支持 `--resubmit-missing` |
| `tests/test_mr_matrix_framework.py` | 回归单测：验证矩阵自动生成完整性、非法组合拦截、EventKey 碰撞防护、三子集统计公式、McNemar/Bootstrap 边界条件 |

### 5.2 自动生成的配置矩阵（16 核心臂 + 3 探索控制臂）

| 臂 ID | 组别 | `GeometryRotation` | 开启的独立机制开关（其余均为官方默认） | 目的 |
| --- | --- | :---: | --- | --- |
| `U0_baseline` | **Baseline** | `False` | 无（全官方默认） | 官方 `master` 基线 |
| `U1_smoothing` | **Individual Only** | `False` | `IsolateCandidateSmoothing=True` | 未旋转单因素：候选隔离平滑 |
| `U2_fixnan` | **Individual Only** | `False` | `FixGetYNaN=True` | 未旋转单因素：Seed 数值稳定 |
| `U3_localtan` | **Individual Only** | `False` | `UseLocalTangent=True` | 未旋转单因素：局部切线方向 |
| `U4_seedb` | **Individual Only** | `False` | `SeedBFieldTesla=0.473662` `[EXP]` | 未旋转单因素：有效磁场标定 |
| `U5_covloc` | **Individual Only** | `False` | `FixSeedLocCovariance=True` | 未旋转单因素：`covLoc0/1` 轴修正 |
| `U6_angcov` | **Individual Only** | `False` | `UseAnisotropicSeedAngles=True` | 未旋转单因素：SPD 极点斜率协方差 |
| `U7_all_mr2` | **All Improvements (Unrot)** | `False` | `U1–U6` 全部开启 | 未旋转全量 MR2 净收益 |
| `R0_rot_only` | **Rotation Only** | `True` | 仅 `GeometryRotation=True`（MR1 纯旋转 + `sigma_phi=2.9e-4` Jacobian） | 纯几何旋转净效应（MR1 验收） |
| `R1_smoothing` | **Rot + Individual** | `True` | `R0 + IsolateCandidateSmoothing=True` | 旋转 + 候选隔离平滑 |
| `R2_fixnan` | **Rot + Individual** | `True` | `R0 + FixGetYNaN=True` | 旋转 + Seed 数值稳定 |
| `R3_localtan` | **Rot + Individual** | `True` | `R0 + UseLocalTangent=True` | 旋转 + 局部切线方向 |
| `R4_seedb` | **Rot + Individual** | `True` | `R0 + SeedBFieldTesla=0.473662` `[EXP]` | 旋转 + 有效磁场标定 |
| `R5_covloc` | **Rot + Individual** | `True` | `R0 + FixSeedLocCovariance=True` | 旋转 + `covLoc0/1` 轴修正 |
| `R6_angcov` | **Rot + Individual** | `True` | `R0 + UseAnisotropicSeedAngles=True` | 旋转 + 各向异性角协方差 |
| `R7_all_stage09` | **All Improvements (Rot)** | `True` | `R0 + R1–R6` 全部开启（Stage-09 推荐组合） | 全栈终验（对齐 `d0143aff`） |
| `E1_prefilter`, `E2_dedup`, `E3_stripfit` | **Exploratory Controls** | `False` & `True` | 在 `U7`/`R7` 上分别单开 `SeedPreFilter`, `SeedImprovedDedup`, `SeedStripFieldFit` | 证明探索算法双系可运行且默认关闭 |

### 5.3 冻结输入样本与 3-Station / 4-Station 覆盖规范

全部路径经 `@infra-scout` 实盘验证存在（见 `02_infra_recon.md` §2）：

| 样本类别 | 冻结数据集 / Run | 站点模式 | 校验规模（快速矩阵 / 扩展验收） | 几何 / 条件 / 对齐 | 重点验证物理量 |
| --- | --- | --- | --- | --- | --- |
| **Muon MC（单径迹 + 电荷 ID + 角度）** | `100116` ($\mu^+$ 2D)、`100117` ($\mu^-$ 2D)、`100044` ($\mu^+$ 5 mrad) | **3-station** (`maskedLayers=[0..5]`) **与 4-station IFT** (`maskedLayers=[]`) 同 RDO 双跑 | `100116`/`100117` 各 50k（全量可扩至 100k）、`100044` 50k（5×10k shards） | `FASERNU-04` / `OFLCOND-FASER-05` (`TRACKER-ALIGN-02`) | 单径迹效率、fake/dup、$\mu^\pm$ charge misID 与正负差、$\tan\theta_y$ 近零结构、3st vs 4st IFT 效率与 $\chi^2/\text{ndf}$、seed 参数残差/pull |
| **Dark Photon MC（双径迹 + Bremsstrahlung + 顶点）** | `110051` ($A'\to e^+e^-, 10\text{ MeV}, \varepsilon=10^{-4}$)、`110033` ($10\text{ MeV}, 10^{-5}$)、`110038` ($100\text{ MeV}, 10^{-5}$) | **3-station** + **4-station IFT** (`110051`) + `TI12MC05` PixelPreshower ntuple 校验 | `110051` 全 20 文件 (20k)、`110033` 10k、`110038` 全 10 文件 (20k，核心臂 `U0/R0/U7/R7`) | `FASERNU-04` / `OFLCOND-FASER-05`（PixelPS 另测 `TI12MC05` / `OFLCOND-FASER-06`） | 2-track pair 效率、POCA 顶点重建、9 层 P/F/S 动量残差（严格保留 `test_pResolution` 原宏定义 + 共同分母）、$f(p_{\text{reco}}/p_{\text{truth}}<0.5)$、refit fallback |
| **Overlay MC & Data（高密度双径迹）** | `10004X`（Overlay MC, 80 shards）+ `008749` / `010698` / `Pos_008749-Neg_010698`（Overlay Data, 243 shards） | **3-station** | 矩阵扫描用 36 Tier-2 shards (`908,731` evts，含 18 对角 + 原 `16 mm` 深坑高敏感片)；终验 `R0`/`R7` 可扩至全 322 共同 shards (`6.34M` evts) | `TI12MC04` / `OFLCOND-FASER-05` (`ALIGN-02` MC / `ALIGN-05` Data) | 7 区域相空间 2-track 效率（含小 $\Delta R_1<5\text{ mm}$ 与 $|\Delta Y_0|\approx 16\text{ mm}$）、`lt0` 与 `ckf_lost` 归因、与 `Jul8` 基准配对 |
| **Representative Real Data（全时期 Tracking + Reduced Charge + Blinding）** | 2022 `007961`、2023 `011523`、2024 pre `015387`、2024 CaloNu `015849`、2024 post `016963`、2025 `020012` (`FASERNU-05`)、2026 `022404` + 9 个 MC24 GENIE runs (`200082..200146`) | **3-station** + **4-station IFT** (`015849`, `020012` RAW→xAOD→PHYS，xAOD 跑完即删) | 每期 1–2 个完整 `.raw` / xAOD segment（约 50k–118k evts/期，处理全段 `-n -1`，避免 ByteStream `--skip` 陷阱） | 各期对应 `OFLCOND-FASER-04/05/06/CALONU` 与对应 `timingPreset` | 真实数据零崩溃、Cluster-Jaccard 同径迹配对（`p`, `q`, `chi2/ndf`, 3st/4st 比较）、Reduced VetoNu Charge 相对 Ben 参考一致率、CaloNu 盲化通道覆盖 |

### 5.4 评估指标体系与 Same-Event / Same-Track 配对规范

1. **防碰撞主键体系**（绝不使用会复用的 `(run, lumi, event)` 作为 MC 唯一键）：
   - **MC / Overlay**：`EventKey = (dataset_id, canonical_file_id, source_entry)`，强制断言各臂间 `(run_number, event_number)` 与物理指纹（MC: `(n_truth, round(lead_truth_pz_MeV, 2))`；Overlay: 12 个 `og_Track_{x,y,z,px,py,pz}{0,1}` 比特一致）**0 失配**。
   - **Real Data**：`EventKey = (run_number, raw_segment_id, eventID)`，整段处理并断言 `eventID` 100% 唯一及 trigger/BCID 位一致。
   - **MC Track 匹配（`TruthParticleKey`）**：基于 `TrackerSimDataCollection`（SDO）strip 级 majority barcode（按 `barcode % 1000000` 归并 G4 continuation），**严禁将重建电荷与重建动量纳入主匹配条件**；主工作点 `purity >= 0.7`（附 `0.5`/`0.9` 敏感性）；最佳匹配按 `(N_matched_hits, N_meas, -chi2/ndf)` 排序，多余匹配计 **Duplicate**，`<0.7` 计 **Fake**。
   - **Real Data Track 配对（`DataTrackKey`）**：臂 A 与臂 B 同一 `EventKey` 内按 SCT Wafer+Strip `Identifier` Jaccard 系数 $J(H_A, H_B) = |H_A \cap H_B| / |H_A \cup H_B| \ge 0.5$ 做 1-to-1 最大权匹配，拆分 **`J == 1.0`（Exact Same-Hit）** 与 **`0.5 <= J < 1.0`（Hit-Reassigned）**。
   - **Seed 残差/Pull 评估（`SeedKey`）**：统一转换至物理 FASER 目标面 `z_F = targetZPosition` 评估 $(y_F, x_F, t_y, t_x, q/p)$ 残差与 pull；$A'\to e^+e^-$ 使用外推至目标面的 truth，穿过 W/Pb 靶的 $\mu^\pm$ 使用 Station 1 局部 `FaserSiHit` chord 角度真值（严格区分 production truth 与局部 truth）。
2. **完整评估指标清单**：
   - Single-track efficiency（固定 fiducial truth 分母）、2-track pair efficiency（$A'$ 与 Overlay）、Fake rate、Duplicate rate、Charge misID rate（含 $\mu^-$ vs $\mu^+$ 差值区间）、Seed parameter residuals & pulls、Momentum resolution（`median`, `IQR_68`, `Q_95/Q_99`, `f(p_reco/p_truth < 0.5)` 及 `<0.8` / wrong-sign / invalid）、$\chi^2/\text{ndf}$ 与 refit failure/fallback 率、Per-station/layer (3×3=9 层) Predicted / Filtered / Smoothed states 残差与分布、CPU wall time 与 RSS。
3. **去混淆三子集报告规则**：
   - **子集 1 — 无条件固定分母 4×4 转移表**：固定 fiducial truth 分母划分为 `{Good+CorrectQ, Good+WrongQ, Reco+FailQual, Unreco}`，给出臂 A → 臂 B 的完整 $4\times 4$ 迁移矩阵及配对 McNemar 误差。
   - **子集 2 — 共同匹配交集 ($A \cap B$)**：仅在两臂均通过选择的同一物理粒子上计算配对差 $\Delta_i = X_{i,B} - X_{i,A}$，消除新挽回难样本造成的分布混淆。
   - **子集 3 — 严格同 Hit 集合交集 ($H_A \equiv H_B$) vs Hit 变更 / Gained / Lost**：将纯数值/坐标/平滑/协方差效应与 CKF 组合选 hit 变化彻底剥离；多径迹/多层统计采用按 `EventKey` 的聚类 bootstrap。

### 5.5 HTCondor 执行方案

- **提交节点与队列选择**：提交前实时运行 `condor_status -schedd -af Name Machine TotalRunningJobs TotalIdleJobs MaxJobsRunning` 与 `condor_q -name <schedd> -totals`，优先选择最空闲的 2 位数 EL9 `bigbirdNN.cern.ch`（当前实测 `bigbird20.cern.ch` 0 running / 0 idle），**硬编码排除 `bigbird21.cern.ch`**（拒收 EOS 路径），选择日志写入阶段 manifest。
- **目录与配额规范**：提交文件（`<1 KB`）存 `~/condor/geoRotation_test/stage10_mr_refactor/`；日志、紧凑统计和图表存 `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/<run_id>/`；中间 RDO/xAOD/states 全部在 `$_CONDOR_SCRATCH_DIR` 生成并归约后即刻删除。
- **资源申请**：`universe = vanilla`、`+WantOS = "el9"`、`request_cpus = 1`、`request_memory = 3500MB`、`request_disk = 8GB`（`110038` 与 Real Data RAW 升至 `12GB`）、`+JobFlavour = "longlunch"`（`110038` 与 Real Data RAW 用 `"workday"`）。依托多实例单遍运行器，单次 MC 矩阵扫描仅需 ~80–120 个 Condor 作业即可覆盖全部 16 臂 × 3st/4st，预计总墙钟时间 **< 45 分钟**。

---

## 6. Phase 2 并行 Worker 执行计划与验收门禁

为确保 Phase 2 启动后零 git 锁冲突、零文件覆盖、最大化利用 `lxplus905`（28 核 / 160 GiB RAM / 1.1 TB `/tmp` / 81 GiB `/dev/shm`），按 4 个严格同步波次（Wave 0–4）调度非重叠 Worker：

### 6.1 波次调度与严格所有权矩阵

| 波次 | Worker 角色名 | 独占分支 / 目录所有权 | 禁止触碰范围 | 并行资源配额 | 完成交付与交接条件 |
| :-: | --- | --- | --- | --- | --- |
| **Wave 0** | `base-builder` | `/tmp/mr_wt_base`, `/tmp/mr_bld_base`, EOS `mr_refactor_builds/base_9efc808c/run`, `geoRotation_test/scripts/verify_atomic_commit.sh` | 任何业务代码与备份 worktree | `-j24` (独占 CPU) | 完成 `9efc808c` Tier-1 236-pkg 构建并安装 EOS；跑通 4 个基准 CTest + 验证 `WorkDir` overlay 模板可用；删除 `/tmp/mr_bld_base` |
| **Wave 0** *(与上并行)* | `perf-framework-dev` | `/eos/home-x/xcheng/FASER/geoRotation_test/{configs/mr_matrix_*,scripts/*mr_matrix*,analysis/mr_matrix_*,tests/test_mr_matrix_*}` | 任何 Calypso 目录 | 纯轻量编辑与 Python 单测 | 交付全部性能测试框架代码 + 编译 C++17 `mr_matrix_reduce` + 通过 `unittest`（零依赖等待构建） |
| **Wave 1** *(Wave 0 base 完成后 4 路并发)* | `worker-mr1-georot` | 分支 `mr/geo-rotation` & `feature/acts-geometry-rotation`；`/tmp/mr_wt_mr1`；`/dev/shm/mr_bld_mr1`；EOS `.../mr1_geo_rotation_overlay` | 其他 MR 分支与 `geoRotation_test/` | `-j6` (RAM `<2 GB`) | 完成 MR1 全部 7 个原子 commit + `FaserActsFrameTransforms_test`；通过 `git rebase --exec` + **Gate C0** |
| **Wave 1** | `worker-mr3-reduced` | 分支 `mr/vetonu-reduced-charge`；`/tmp/mr_wt_mr3`；`/dev/shm/mr_bld_mr3`；EOS `.../mr3_reduced_charge` | 其他 MR 分支 | `-j6` | 完成 MR3 全部 3 个原子 commit + `test_reduced_charge_config.py`；通过 `git rebase --exec` + **Gate C1** |
| **Wave 1** | `worker-mr4a-writers` | 分支 `mr/fix-writers-and-cli`；`/tmp/mr_wt_mr4a`；`/dev/shm/mr_bld_mr4a`；EOS `.../mr4a_writers_cli` | 其他 MR 分支 | `-j6` | 完成 MR4a 全部 4 个原子 commit；通过 `git rebase --exec` + Real Data writer 无崩溃 + 4-st `MergeTrackCfg` 冒烟 |
| **Wave 1** | `worker-mr4bc-safety` | 分支 `mr/fix-thread-safety` (MR4b) & `mr/fix-cable-mapped-blinding` (MR4c)；`/tmp/mr_wt_mr4{b,c}`；`/dev/shm/mr_bld_mr4{b,c}` | 其他 MR 分支 | `-j6` | 完成 MR4b (2 commits) & MR4c (1 commit)；通过 `git rebase --exec` + CaloNu 盲化冒烟（预计最早完工，立即解锁 Wave 2！） |
| **Wave 2** *(MR4b 完工即启动)* | `worker-mr4d-mr2` | 分支 `mr/infra-tracking-config` (MR4d, 基于 MR4b) → `mr/tracking-improvements` (MR2, 基于 MR4d)；`/tmp/mr_wt_mr4d`, `/tmp/mr_wt_mr2`；`/dev/shm/mr_bld_mr{4d,2}` | MR1/MR3/MR4a/MR4c 分支 | `-j12` | 顺序交付 MR4d (3 commits + `ParticleHypothesisHelpers_test`) 与 MR2 (7 commits + `CandidateIsolatedSmoothing` + `CircleFitTrackSeedFixes_test`)；通过 `git rebase --exec` + 未旋转双系单因素冒烟（**0 MR1 依赖**） |
| **Wave 3** *(Wave 1 & 2 全完工)* | `worker-integrator` | 分支 `mr/integration`；`/tmp/mr_wt_integration`；`/tmp/mr_bld_{mr1_full,integration}`；EOS `.../mr1_geo_rotation/run` & `.../mr_integration/run` | 禁止改写各 MR 历史（仅合入 + 1 glue commit） | `-j24`（先编 MR1 全量再编 Integration 全量） | 1) 完成 `mr/integration` 确定性合入 + 1 glue commit；2) 执行 **Tier-3 236-pkg 全量洁净构建**（`mr/geo-rotation` 与 `mr/integration` 各 1 次，清 `/tmp` 构建 dir）；3) 全部通过 **Gates C0, C1, C2, C3, C4** |
| **Wave 4** *(Wave 3 通过所有 C-Gates)* | `worker-condor-val` & `verifier` | `~/condor/geoRotation_test/stage10_mr_refactor/`；EOS `geoRotation_test_results/stage10_mr_refactor/`；`workbook/2026-11-27_stage10_mr_refactor_and_validation.md` | 禁止修改已验收的 Calypso 分支 | HTCondor (`bigbird20`, 排除 `bigbird21`) + 本地 16 线程分析 | 1) 提交并收回全矩阵 HTCondor 作业（0 失败 / 0 重复）；2) 生成全套英文 PNG/PDF + 多页汇报 PDF + `bin_counts.json`；3) `verifier` 独立核对图表数值与 Gate P1 闭环并目视审图；4) 写入中文 workbook 报告并提交 `geoRotation_test` git commit |

> **Git 并发安全硬规则**：由于所有 worktree 共享 `/eos/home-x/xcheng/FASER/calypso/.git/refs`，Wave 1 各 worker 仅在自己独占的分支上 `commit`（不同 ref 文件无锁冲突）；任何 `git worktree add` 操作若并行触发，加 `flock /tmp/calypso_git_worktree.lock` 串行化（耗时 `<0.5 s`）。

### 6.2 自动化验收门禁表（Pass / Fail Hard Criteria）

| 门禁 | 触发时机 | 对比对象 | 硬通过标准 |
| --- | --- | --- | --- |
| **Gate A（原子提交门禁）** | 每个 MR 分支完工时 (`git rebase --exec`) | 每个 commit `HEAD~1..HEAD` | `git diff --check` 0 告警；`flake8_atlas` 0 错误；`cmake --build` + `libchecker_gccplugins.so` 0 错误；所属 `ctest` 100% PASS |
| **Gate C0（MR1 关闭态比特闭环）** | MR1 完工 & Tier-3 全量构建后 | `mr/geo-rotation` (`GeometryRotation=False`) vs `base_9efc808c` | 200 evts × {`100116` 3st/4st, `110051`, `008749` Overlay, `015849` Data}：`max \|Δ\| == 0.0`（**0 例外**） |
| **Gate C1（MR3 独立闭环）** | MR3 完工 | `mr/vetonu-reduced-charge` vs `base_9efc808c` & Ben 参考 | 非 reduced-charge branch 100% 比特一致；2022–2026 Data 相对 Ben `\|ΔQ_red\|<0.01 pC` $\ge 98.1\%$ 且 `<30 pC` 信号区 0 分歧 |
| **Gate C2（Integration 全关态兼容性）** | Wave 3 `mr/integration` | `mr/integration`（全默认 OFF） vs `base_9efc808c` | 有效事件 `CKFTrackCollection*` **100% 比特一致（0 ULP）**；仅记录 4 项已知 bug-fix 预期差异（Real-Data writers 不再崩溃、`seed_nr`/`rMax_fit`/强子电荷修复、POCA 越界防护、CaloNu 盲化通道） |
| **Gate C3（Integration 全开态备份闭环）** | Wave 3 `mr/integration` | `mr/integration` (`stage09_recommended` + Reduced Charge) vs 未改动备份 `stage09_seed_sigma/calypso_run` (`d0143aff`) | 200 evts × {`100116`, `110051`, `008749`+`10004X` Overlay, `015849` Data}：3-st `TrackCollection`、Overlay `nt` 与 `PHYS` ntuple **100% 比特一致** |
| **Gate C4（单遍多实例加速闭环）** | Wave 3 结束前 | `matrix_tracking_runner.py`（多实例单遍） vs 单臂独立进程 | 200 evts × {`100116`, `110051`}：每条臂的 tracks、states、seeds **`max \|Δ\| == 0.0`** |
| **Gate P1（全矩阵物理验收）** | Wave 4 HTCondor 归约后 | 全 16 核心臂 + 3 探索臂 × {3st, 4st} × {Muon MC, Dark Photon MC, Overlay, Real Data} | 1) **MR2 未旋转全绿**：无崩溃且各单因素指标方向符合物理预期；2) **MR1 纯旋转全绿**：无 `16 mm` 深坑、消除近零斜率异常结构、降低 $\mu^\pm$ 错号；3) **Integration 全开**：复现 Stage 04/08/09 全部效率与分辨率提升；4) 所有图表数值与冻结 JSON summary 逐项核对无误 |

---

## 7. 已锁定的工程决策（Coordinator 确认，2026-11-27）

1. **D1（旋转材料图随仓打包 — 已选选项 A）**：在 `MR1` 中将已验证的 2.2 MB `material-maps-alma9-rotated-rowmajor.json.gz` 放入 `Tracking/Acts/FaserActsGeometry/data/` 并加 `atlas_install_data( data/*.json.gz )`，保持显式 `--materialMap` / `FASER_ACTS_MATERIAL_MAP` / `PathResolver` / CVMFS 的解析优先级，使审阅人在 CVMFS DBRelease 更新前零配置即可运行 `--geometryRotation`。
2. **D2（`MR1` 默认旋转开关 — 已锁定 `False`）**：保持 `TrackingGeometry.GeometryRotation` 默认 `False`（确保零破坏性 drop-in 及 Gate C0 `0`-ULP 闭环；合入后如需全局默认启用仅需 1 行切换）。
3. **D3（`MR4c` 独立性 — 已锁定独立 1-commit MR）**：保留 `mr/fix-cable-mapped-blinding` 为独立 1-commit MR，便于盲化与 Reduced Charge 分别签核，并在 `mr/integration` 中合并。
4. **D4（Wave 4 Overlay 规模预算 — 已锁定）**：全 16 臂矩阵运行 **36 Tier-2 shards（908,731 事件）**，4 个关键臂（`U0_baseline`, `R0_rot_only`, `U7_all_mr2`, `R7_all_stage09`）可扩展至全量 322 共同 shards（6.34M 事件）。
