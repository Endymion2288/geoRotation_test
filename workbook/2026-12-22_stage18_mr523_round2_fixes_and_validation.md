# Stage 18：MR !523 第二轮独立审阅缺陷全量关闭、清洁构建与全矩阵 HTCondor 物理验证报告

- **日期**：2026-12-22
- **Calypso 锁定候选版本**：`feat/georotation-tracking-mr`（仓库 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`，干净工作树，`FINAL_SHA = 92edaf0df6653501af30bdbe9a5e997237254914` (`92edaf0d`)，自合并基线 `35a75b11` 起 14 个干净原子提交；整分支相对 `master` `0` behind / `26` ahead；submodule `faser-common = 1770d15df9311f6535c09909edf9ad64a5779e32`；整理前备份标签 `backup/mr523-round2-pre-tidy`）
- **官方对比基线**：`faser/calypso:master` `dbe925de592f7e74c15f3b323683fa2147974689`（合并提交 `35a75b11df91444a31061f4e74902241fbeb400b`）
- **第二轮审阅基线**：[2026-12-22_MR523_geometry_rotation_review_86a9f43c.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/2026-12-22_MR523_geometry_rotation_review_86a9f43c.md)（审阅对象 `86a9f43ca5d3dcedf23e300771542e3736cc8525`，结论 **Request changes**）
- **架构蓝图**：[mr523_round2_blueprint.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/mr523_round2_blueprint.md)
- **软件环境**：`Athena,24.0.41`，ACTS `v32.0.2`，平台 `x86_64-el9-gcc13-opt`，`-DCMAKE_BUILD_TYPE=Release`，`-DATLAS_PACKAGE_FILTER_FILE=CI/package_filters_CI.txt`
- **结果归档根目录**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/`
- **更新版 MR !523 描述稿**：[MR523_updated_description_92edaf0d.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/MR523_updated_description_92edaf0d.md)

---

## 一、阶段目标

本阶段针对 2026-12-22 第二轮独立审阅报告（`86a9f43c`）指出的全部高优先级问题（§1.1–§1.6）、其余正确性与集成问题（§2.1–§2.5e）以及版本管理、CI、性能与物理披露要求（§3–§4），在单一锁定 `FINAL_SHA = 92edaf0d` 上完成修复、单测、清洁构建与全量 HTCondor 验证：

1. **高优先级缺陷闭环（§1.1–§1.6）**：
   - **§1.1**：消除不同探测器构型（`FASERNU-05`、`FASER-01`、`FASERNU-CALONU`、`FASER-TB01`）下硅材料表面静默丢失，引入基于真实几何拓扑的映射与构建后强制审计（含非零 payload 与 `15.0 mm` 束流坐标容差），拒绝不受支持构型或残缺材料图。
   - **§1.2**：通过单因素消融（`A0..A5`）与完整 4×2 物理矩阵（`unrot/rot × legacy/tuned` 覆盖 3 站与 4 站）查明默认 CLI（`cand_unrot_legacy`）在 $p_{\text{gen}} \ge 1\;\text{TeV}$ 前向选择中的真实变化来源，追踪全部 30 个分歧事例，并透明披露历史门控结果与接受度/电荷误判权衡。
   - **§1.3**：解决 `CONDBR3` + `OFLCOND-FASER-06`（`TRACKER-ALIGN-06`）2023–2025 真实数据对准包络越界（`2.43 mm`），按站号配置受限的 IFT / Spectrometer 包络裕量并同步 `ProtoLayer`、`PlaneLayer::thickness` 与 `binningRange`，在 Run 10000 / 15000 / 20000 与 `OFLCOND-FASER-CALONU` 下实测通过。
   - **§1.4**：修复 `RootAlignmentDerivativesWriterTool` 在旋转坐标系下混用 ACTS/物理坐标与动量截断的问题，验证两套坐标系下通过径迹、物理残差与 12 项对准导数一致。
   - **§1.5**：以精确 $SO(2)$ 视差旋转（parallactic rotation）取代近极区 `1e-6 rad` 固定 $\phi=0$ 锥体分支，解耦精确极点容差（`1e-15 rad`）与有界方差保护（`1e-12 rad`），通过中心有限差分、多方位角扰动采样与 `float32` POOL 读回验证。
   - **§1.6**：消除 `CKF2`（及 `KalmanFitterTool`、`FaserActsKalmanFilterAlg`）中 `MeasurementCalibratorAdapter` 持有临时 `MeasurementCalibrator` 悬垂引用的未定义行为，并在 ASan + UBSan + `-fsanitize-address-use-after-scope` 下验证。
2. **其余正确性、集成与复现缺陷闭环（§2.1–§2.5e）**：
   - **§2.1**：在 `FaserActsOutlierFinder` 中计算 ACTS 更新前的真实新息（innovation）$\chi^2$ 并经真实 `makeTrackFitterFunction` 验证 120$\sigma$ 离群击中剔除。
   - **§2.2**：修复 `RootTrajectoryStatesWriterTool` 时间残差与 pull 混用 `ns` 与 ACTS 原生 `c*t [mm]`（`1 ns = 299.792458 mm`）的标度错误，保留 `t_eT [ns]` 既有契约并修正 `SummaryWriter` 注释。
   - **§2.3**：实现材料图字节级一致重生成（compact JSON + `mtime=0` gzip）、替换前原子校验及 `--no-pinned-check` 路径修复。
   - **§2.4**：恢复 Athena 全局 `TrackingGeometry.MaterialSource = "COOL"` 默认值（零隐式 JSON 文件依赖），对齐 `CKF2` / `CircleFitTrackSeedTool` C++ 与 Python `"legacy"` 默认值，修正 `FaserActsGeometryContext.h` 过时注释。
   - **§2.5a–e**：为未旋转的 `FaserActsKalmanFilterCfg/Alg` 添加旋转态 fail-fast 保护；修复 `FaserActsSurfaceMappingTool`、`FaserActsVolumeMappingTool` 临时上下文指针悬垂与 `FaserActsMaterialMapping` 物理步长坐标变换及内存泄漏；量化记录历史 pre-Option-A 立体角片协方差限制；显式暴露 `NtupleDumperAlg` 筛选后径迹索引分支 `Track_rawTrackIndex`、`Track_selectedHitSet`、`Track_selectedNMeasurements`；为 `FaserActsMaterialTrackWriterSvc` 补齐 `MaxQueueSize` 条件变量背压与慢消费单测。
3. **单一修订清洁验证与完整文档交付（§3–§4）**：
   - 整理提交历史为 14 个干净原子提交并锁定 `FINAL_SHA = 92edaf0d`，完成单修订全量构建、67/67 `ctest -j3`、67/67 `ctest -j1`、ASan/UBSan、同节点匹配计时、单因素消融、4×2 物理矩阵、200 事例 AthenaMT 确定性（含上游根因隔离）、V3 索引/COOL/POCA 与 V5 200 事例时间/动量闭合验证。

---

## 二、工作内容

### 2.1 锁定分支提交历史（`35a75b11..92edaf0d`）

在 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest` 中，将第一轮 4 个编译/夹具修补提交折叠回各自所属的 8 个核心提交，并追加第二轮 6 个严格无重叠的修复提交（Wave R2-1 共享核心头文件 1 个提交 + Wave R2-2 5 个并行功能提交；其中 `test_alignment_derivatives_frame.py` 的 1D 沿条方向残差界限修补已折叠进 `f52ba75f`）。全分支相对官方 `master dbe925de` 的净 diff 统计为 **`104 files changed, +19,862 / -2,892`**（`git rev-list --left-right --count dbe925de...92edaf0d` = `0 26`，工作树干净，`git diff --check` 通过）。

| 序号 | 轮次 | Commit SHA | 变更规模 | 摘要 |
| ---: | --- | --- | --- | --- |
| 1 | R1 | `942af8f7` | `5 files, +1451/-65` | `feat(geometry): add Option A boundary Jacobians, track transport, interface v2.0, and deprecated field ctor` |
| 2 | R1 | `cef0395e` | `3 files, +603/-2` | `feat(truth): add shared TruthPDGHelpers with exact K/tau masses and checked diagnostic pulls` |
| 3 | R1 | `37d7ab70` | `21 files, +3009/-631` | `fix(geometry): eliminate passive layer overlaps, harden services/extrapolation, and validate full material map JSON` |
| 4 | R1 | `544296f2` | `6 files, +1468/-383` | `fix(seeding): guarantee seed selection termination, dense indexing, and collinear/TeV straight-track fallback` |
| 5 | R1 | `4a54b25c` | `15 files, +1878/-411` | `fix(kalman): persist physical FASER Trk::Track, native refit transport, 4-station outlier finder, and thread-safe CKF2` |
| 6 | R1 | `80626c61` | `10 files, +1045/-361` | `fix(writers): fix states writer q/p residual units, periodic summary dphi, and shared truth extrapolation` |
| 7 | R1 | `f272a2d1` | `12 files, +1486/-274` | `fix(ntuple,vertexing,overlay): physical Trk::Track contract, POCA covariance transport, and signed-distance extrapolation` |
| 8 | R1 | `9502897b` | `8 files, +934/-168` | `refactor(config): decouple frame flag from presets, centralize seed priors, unify material defaults, and fix AllConfigFlags` |
| 9 | **R2** | `3db5c791` | `4 files, +843/-93` | `fix(geometry,interop): exact SO(2) near-pole Jacobian and value-owned MeasurementCalibrator` |
| 10 | **R2** | `67805687` | `12 files, +1210/-148` | `feat(geometry): add layout-safe FaserJsonMaterialDecorator, post-build audit, and multi-epoch IFT alignment envelope` |
| 11 | **R2** | `cd6909a7` | `12 files, +692/-95` | `fix(geometry): byte-identical material regen, mapping context/frame fixes, and writer backpressure` |
| 12 | **R2** | `f52ba75f` | `13 files, +1449/-158` | `fix(kalman): rotated alignment derivatives, pre-update innovation outlier chi2, calibrator lifetime, and legacy guards` |
| 13 | **R2** | `49c755d0` | `7 files, +218/-41` | `fix(writers): convert truth hit time ns to ACTS native c*t mm in states writer residuals and pulls` |
| 14 | **R2** | `92edaf0d` | `12 files, +788/-82` | `fix(config,ntuple,docs): restore COOL default, expose selected track indexing, and document layout/unit contracts` |

### 2.2 第二轮审阅逐项关闭矩阵（§1.1–§1.6、§2.1–§2.5e、§3–§4）

| 审阅项 | 问题摘要 | 关闭 Commit | 核心改动文件 | 已验证证据 |
| --- | --- | --- | --- | --- |
| **§1.1** | `FASERNU-05` / `FASER-01` 构型硅材料表面静默丢失 | `67805687`, `cd6909a7`, `92edaf0d` | `FaserJsonMaterialDecorator.{h,cxx}`, `FaserActsTrackingGeometrySvc.{h,cxx}`, `FaserActsGeometryBoundaryTestAlg.{h,cxx}`, `FaserActsGeometryBoundary_test.py`, `FaserActsServices_test.py`, `FaserActsGeometry/CMakeLists.txt`, `doc/geometry_rotation.md` | 构建前从 `buildCuboidVolumeConfig` 提取目标 `"Station_*"` 硅 approach 表面；支持直配与规范 4 站重映射（跳过 10 个零厚度被动条、按 `FASER-01` 偏移对齐 `BinUtility` 平移），拒绝 `FASER-TB01` 与残缺图；构建后强制校验站数、非零 `thicknessInX0()` 与 `|Δ_beam| <= 15.0 mm`；CTest 覆盖 `FASER-01`、`FASERNU-03/04/05/CALONU` 双坐标系中央 `(15,15) mm` 及离轴 `(±80,±90) mm` 双向射线闭合与缺站负对照全部 PASS（67/67） |
| **§1.2** | 公开默认 CLI（`cand_unrot_legacy`）改变高动量前向选择 | 验证与文档归因（代码默认保持 `GeometryRotation=False`, `TrackingPreset="legacy"`） | `scripts/mr523_round2/run_stage3_ablation_athena.py`, `worker_stage3_ablation.sh`, `worker_stage4_v1.sh`, `worker_stage4_v2.sh`, `extract_v1.py`, `extract_v2.py`, `analysis/mr523_round2/aggregate_and_plot.py`, `MR523_updated_description_92edaf0d.md` | Stage 3 `A0..A5` 单因素消融与 30 事例逐事例追踪（`discordant_30_events.csv`）：`22/24` 丢失事例在 `cand_unrot_legacy` 下 `chi2/ndof > 25`；`A2a`（refit `SeedCovarianceScale=100`）虽找回 `18/24` 原始事例但令错电荷暴增至 `115`（正确电荷由 `1623` 跌至 `1540`）；纯坐标旋转 `A4_cand_rot_legacy` 100% 找回 `24/24`（`1673` 原始 / `1670` 正确电荷 / `3` 错电荷）；Stage 4 补全 4×2 3 站与 4 站全矩阵并公开历史门控 |
| **§1.3** | `CONDBR3` + `OFLCOND-FASER-06`（`TRACKER-ALIGN-06`）数据对准超出层包络 `2.43 mm` | `67805687`, `cd6909a7`, `92edaf0d` | `FaserActsLayerBuilder.{h,cxx}`, `CuboidVolumeBuilder.{h,cxx}`, `FaserActsTrackingGeometrySvc.{h,cxx}`, `FaserActsGeometryBoundary_test.py`, `FaserActsServices_test.py`, `doc/geometry_rotation.md` | 按站号引入受限属性 `IFTLayerEnvelopeMarginMm = 7.0`（`Station_0`）、`SpectrometerLayerEnvelopeMarginMm = 2.0`（`Station_1..3`），校验在 `[0.0, 9.0] mm`（严格低于 `9.2075 mm` 层间碰撞极限）并同步 `ProtoLayer`、`PlaneLayer::thickness` 与 `binningRange`；CTest 覆盖 `FASERNU-04` Run 10000 (2023) / 15000 (2024 最坏 `+6.286 mm` 偏移) / 20000 (2025)、`FASERNU-05` Run 15000 及 `FASERNU-CALONU` Run 15000 双坐标系 0 ERROR 通过 |
| **§1.4** | `RootAlignmentDerivativesWriterTool` 混用 ACTS/物理坐标 | `f52ba75f` | `RootAlignmentDerivativesWriterTool.{h,cxx}`, `test/test_alignment_derivatives_frame.py`, `FaserActsKalmanFilter/CMakeLists.txt` | 补齐 `m_extrapolationTool.retrieve()`、物理坐标 `pz ∈ [100, 5000] GeV` 截断、全局拟合坐标与残差转换、`toActiveTransform` 平面构建及无极点截断的物理 $(\theta_F, \phi_F)$ 有限差分；新增 CTest `RootAlignmentDerivativesFrame_test`（`32.44 s` `-j3` / `29.88 s` `-j1` PASS），验证两套坐标系 67/67 匹配态的 12 项对准导数与膛内参数闭合 |
| **§1.5** | 近极区 `1e-6 rad` Jacobian 分支错误旋转协方差主轴 | `3db5c791` | `FaserActsFrameTransforms.h`, `test/FaserActsFrameTransforms_test.cxx` | 以归一化 $SO(2)$ 视差旋转 $(u,v)$ 取代硬切换分支，拆分为 `kAngularJacobianExactPoleTolerance = 1e-15` 与 `kAngularJacobianMinSinTheta = 1e-12`；单测复现审阅者反例 `dF=(0, 5e-7, √(1-2.5e-13))`（匹配中心差分 `[[0,-2e6],[1,0]]`）、多方位角扰动协方差抽样、`float32` POOL 读回与立体角片协方差检验，经 CTest（`2.29 s`）及 ASan/UBSan 通过 |
| **§1.6** | `CKF2` `MeasurementCalibratorAdapter` 悬垂引用临时对象 | `3db5c791`, `f52ba75f` | `ActsInterop/Measurement.h`, `CKF2.cxx`, `KalmanFitterTool.cxx`, `FaserActsKalmanFilterAlg.cxx`, `KalmanFitterCovarianceInflation_test.cxx` | 将 `MeasurementCalibratorAdapter::m_calibrator` 改为值成员并同时在全部调用点使用具名 `const MeasurementCalibrator`；在 `-fsanitize=address,undefined -fsanitize-address-use-after-scope` 独立可执行单测中 50 种子多循环零告警通过 |
| **§2.1** | `FaserActsOutlierFinder` 在 ACTS 计算 $\chi^2$ 前读取零值 | `f52ba75f` | `TrackFitterFunction.h`, `KalmanFitterCovarianceInflation_test.cxx`, `FaserActsKalmanFilter/CMakeLists.txt` | 通过 `Acts::visit_measurement` 直接从 `predicted`/`calibrated`/`projector` 计算新息 $r = m - H x_{\text{pred}}$（含 `eBoundPhi` `radian_sym` 包裹）与 $S = V + H P H^T$（1D 标量快速路径，多维经受检 `Eigen::LDLT`）；在 `KalmanFitterCovarianceInflation_test` 中链接真实 `TrackFitterFunction.cxx` 执行真实 4 平面 fitter 120$\sigma$ 离群击中端到端单测并断言 `nOutliers == 1, nMeasurements == 3`（PASS） |
| **§2.2** | `RootTrajectoryStatesWriterTool` 时间残差混用 `ns` 与 `c*t [mm]` | `49c755d0` | `RootTrajectoryStatesWriterTool.cxx`, `RootTrajectoryStatesWriter_test.cxx`, `RootTrajectorySummaryWriterTool.{h,cxx}`, `RootSeedWriteTool.{h,cxx}`, `TruthExtrapolationHelpers.h` | 保留 `t_eT [ns]` 契约，计算 `res_eT` / `pull_eT` 前乘以 `Acts::UnitConstants::ns`（`299.792458 mm/ns`），修正 `SummaryWriter` 与 `TruthExtrapolationHelpers` `c*t [mm]` 注释；单测验证 4 类态精准零残差与 `+2.0 ns` 偏移 pull `+2.0`；Stage 5C V5 200 事例实测 `res_eT` 闭合最大误差 `2.415e-4 mm`（旧错误公式偏差 `987.8–1516.5 mm`） |
| **§2.3** | 材料图重生成字节不一致、替换前未校验与 `--no-pinned-check` 路径失效 | `cd6909a7` | `RotatedMaterialMap.py`, `validate_or_rotate_material_map.py`, `test_rotated_material_map.py` | 改为 compact JSON（`separators=(",",":")`）+ `mtime=0` gzip，校验临时文件与 `--expected-sha256`/规范摘要后再执行 `os.replace()`（失败时清理临时文件且不覆写旧目标），贯通 `verify_pinned`；CTest `FaserActsRotatedMaterialMap_test`（`18.29 s` PASS）验证字节级重现 `f0c32df3...` / `3c75c55b...` 及失败不破坏旧文件 |
| **§2.4** | 全局默认材料由 `"COOL"` 变为 JSON；C++ 与 Python 默认不一致；注释过时 | `3db5c791`, `f52ba75f`, `92edaf0d` | `AllConfigFlags.py`, `FaserActsGeometryConfigFlags.py`, `faser_ntuple_maker.py`, `CKF2.h`, `CircleFitTrackSeedTool.h`, `CKF2Alignment.py`, `FaserActsGeometryContext.h`, `test_config_flags_and_priors.py` | 移除 `AllConfigFlags.py` 中全局 `modifyFaserActsGeometryConfigFlags`，恢复所有隐式调用方（含 `NtupleDumper`、`GhostBusters` 等）的 `"COOL"` 默认（零 JSON 访问），仅 `faser_reco.py` 在 `useCKF=True` 时升级；对齐 C++ 默认至 Python `"legacy"`（`IsolateCandidateSmoothing=false`, `SeedBFieldTesla=0.55`, `UseLocalTangent=false`, `FixGetYNaN=false`）；修正 `FaserActsGeometryContext.h` 注释；Stage 5B V3 实测双读取器 `material_source="COOL"` |
| **§2.5a** | 备用 `FaserActsKalmanFilterCfg/Alg` 在旋转态混用未旋转 `MultiTrackFinderTool` | `f52ba75f` | `FaserActsKalmanFilterConfig.py`, `FaserActsKalmanFilterAlg.cxx`, `CKF2Alignment.py` | 在 Python 配置与 C++ `initialize()` 双层 fail-fast 拦截 `GeometryRotation=True` 并提示改用 `CKF2Cfg`；`CKF2Alignment.py` 改用集中式 `configureSeedToolPriors` |
| **§2.5b** | 材料映射工具保存悬垂临时上下文且步长未转至活动坐标系 | `cd6909a7` | `FaserActsSurfaceMappingTool.{h,cxx}`, `FaserActsVolumeMappingTool.{h,cxx}`, `FaserActsMaterialMapping.{h,cxx}` | 持有成员 `FaserActsGeometryContext m_faserGeoContext`；在 `FaserActsMaterialMapping::execute` 中消除 `new Trk::MaterialStepCollection` 泄漏并将物理 Geant4 顶点与步长经 `FaserActs::toActiveFrame(..., rotated)` 转换至活动坐标系 |
| **§2.5c** | 历史 pre-Option-A 立体角片协方差限制 | `3db5c791`, `92edaf0d` | `FaserActsFrameTransforms_test.cxx`, `PointOfClosestApproachSearchTool.h`, `doc/geometry_rotation.md` | 新增 `±20 mrad` 立体角片（`0.0231 mm` vs `0.9 mm`）单测，定量验证 Option A `1e-12` 闭合及历史未投影路径漏掉的 `(18 µm)^2` 交叉项，写入头文件与技术文档 |
| **§2.5d** | `NtupleDumperAlg` `Track_hitSet`/`Track_nMeasurements` 与 `longTracks` 筛选索引错位 | `92edaf0d` | `NtupleTrackIndexing.h`, `NtupleDumperAlg.{h,cxx}`, `NtupleTrackIndexing_test.cxx`, `test_ntuple_frame_roundtrip.py`, `NtupleDumper/CMakeLists.txt` | 保留原始 `Track_hitSet` / `Track_nMeasurements` 兼容历史脚本，新增与 `longTracks` 严格等长的 `Track_rawTrackIndex`、`Track_selectedHitSet`、`Track_selectedNMeasurements`；通过 `NtupleTrackIndexing_test`（`[2-st, 3-st, bad-params, 3-st]`）、ASan/UBSan 及 Stage 5B V3 全量 `8,002` 条径迹（含 `511` 个 `raw > long` 事例）零违例验证 |
| **§2.5e** | `FaserActsMaterialTrackWriterSvc` `MaxQueueSize` 仅日志无背压 | `cd6909a7` | `FaserActsMaterialTrackWriterSvc.{h,cxx}`, `FaserActsServices_test.py` | 增加 `m_queueSpaceCv` 条件变量背压与析构/`finalize()` 双唤醒；在 `FaserActsServices_test.py` 以 `MaxQueueSize=1`、`TestWriteDelayMs=20`、`N=6` 实测背压阻塞与 `6/6` 完整刷盘退出（PASS） |
| **§3–§4** | 历史整洁、单 SHA 全量 CTest (`-j3`/`-j1`)、同节点计时、200 事例 MT 确定性、完整披露与文档 | `942af8f7..92edaf0d` | `doc/geometry_rotation.md`, Stage 1–5 验证脚本与本报告 / 更新版 MR 描述 | 14 个干净提交锁于单一 `FINAL_SHA = 92edaf0d`；清洁构建 67/67 `ctest -j3` + 67/67 `ctest -j1` + ASan/UBSan 全通过；同节点 5 轮匹配计时、单因素消融、4×2 全矩阵、200 事例 MT（含 `Tracker::SegmentFitAlg` 根因隔离与后续独立 MR 建议）、V3 与 V5 全部归档 |

---

## 三、详细数据

### 3.1 Stage 1：单一 `FINAL_SHA = 92edaf0d` 清洁 Release 构建、67/67 CTest（`-j3` / `-j1`）与 ASan/UBSan

数据来源：[manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/manifest.json)、[build_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/build/build_summary.json)、[asan_ubsan.log](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/build/asan_ubsan.log)。

- **HTCondor 提交与 Schedd 选择**：于 `2026-12-22T15:02:36Z` 查询 EL9 `bigbird` schedds（排除仅支持 EOS 提交的 `bigbird21/24/103.cern.ch`），选定 AFS 兼容队列中空闲任务最少的 **`bigbird13.cern.ch`**（`3,714 idle / 2,929 running / 10,055 max`；次低 `bigbird17.cern.ch` `6,271 idle`）。作业提交为 Cluster **`15586067.0`**（submit 文件 `/afs/cern.ch/user/x/xcheng/condor/geoRotation_test/mr523_round2_build/round2_build.sub`），运行于 **`b9p13p3501.cern.ch`**（`Intel(R) Xeon(R) Silver 4216 CPU @ 2.10GHz`，`10` 核；起止 `15:04:47Z–16:40:11Z`）。
- *(说明：前一次预跑 `round2_validation_78125cc3` / Cluster `15585839.0` 录得 66/67 CTest 通过及 ASan/UBSan 全通过，唯一失败项为 #64 `RootAlignmentDerivativesFrame_test` 对 1D 硅条沿条未测量方向 `align_global_residual_x` 使用了过严阈值；在 `f52ba75f` 修正该测试断言后重锁 `92edaf0d` 并重新执行清洁构建与全套测试。)*

| 验证项 | 退出码 | 墙钟 [s] | User / Sys [s] | Max RSS [KB] | 结果明细 |
| --- | ---: | ---: | ---: | ---: | --- |
| CMake Configure (`Release`, `CI/package_filters_CI.txt`) | `0` | `80.96` | `22.75 / 28.30` | `234,212` | 通过 |
| CMake Build (`--parallel 10`) | `0` | `1,783.79` | `11,535.24 / 3,205.87` | `2,776,404` | 全包零错误编译链接 |
| Install & EOS 安装校验 (`VERIFY_ALL_OK=true`) | `0` | `514.25` | `8.54 / 17.31` | `11,536` | 全部 6 个核心 `.so` `dlopen` 与 `FaserJsonMaterialDecorator` 符号及 7 个 Python 模块均解析至 EOS 安装前缀 |
| 并行全量 CTest（`ctest -j3 --output-on-failure`） | **`0`** | `846.66` | `1,987.31 / 280.45` | `1,831,108` | **67 / 67 PASS**；`layer_array_creator_errors = 0`，`overlapping_layer_lines = 0` |
| 串行全量 CTest（`ctest -j1 --output-on-failure`） | **`0`** | `2,412.13` | `1,909.16 / 273.27` | `1,900,384` | **67 / 67 PASS**；`layer_array_creator_errors = 0`，`overlapping_layer_lines = 0`（此前 CI 超时三项：`ProdDigi 120.61 s`、`ProdDigiCaloNu 126.32 s`、`ProdRecoTI12 68.81 s`） |
| 独立 ASan + UBSan（`-fsanitize=address,undefined -fsanitize-address-use-after-scope`） | **`0`** | `42.83` | `39.69 / 2.19` | `1,480,668` | **3 / 3 PASS**（`MeasurementCalibratorAdapter` 50 种子生命周期、`FaserActsFrameTransforms` 15 方向 $SO(2)$ 近极区 Jacobian 与协方差闭合、`NtupleTrackIndexing` 契约与越界防护），`sanitizer_clean = true` |

新增/强化 CTest 在 `-j3` / `-j1` 下的耗时：`FaserActsGeometryBoundary_FASER01_{Rotated,Unrotated}`（`9.59/10.73 s` `-j3`）、`FASERNU04` Run 15000 `OFLCOND-FASER-06`（`9.37/10.37 s`）、`FASERNU05` Run 15000（`9.90/10.76 s`）、`FASERNU_CALONU` Run 15000（`10.53/10.40 s`）、`FaserActsServices_test`（含缺站负对照、2023–2025 多历元对准与 `MaxQueueSize=1` 背压，`127.33 s` `-j3` / `119.41 s` `-j1`）、`FaserActsRotatedMaterialMap_test`（`18.29 s`）、`KalmanFitterCovarianceInflation_test`（含真实 4 平面 fitter 120$\sigma$ 离群击中剔除，`0.56 s`）、`RootAlignmentDerivativesFrame_test`（`32.44 s` `-j3` / `29.88 s` `-j1`）、`RootTrajectoryStatesWriter_test`（`0.54 s`）、`NtupleTrackIndexing_test`（`0.39 s`）。

### 3.2 Stages 2–5 HTCondor 批量提交清单与 Schedd 选择

数据来源：[submission_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/submission_manifest.json)。

- **主批量（60 作业，7 个 Cluster）**：于 `2026-12-22T16:00:46Z` 在 `lxplus901.cern.ch` 查询全部 EL9 `bigbird` schedds（硬排除 `bigbird21/24/103.cern.ch`），选定空闲任务最少且总负载最低的 **`bigbird13.cern.ch`**（`1,933 idle, 1,285 running / 10,055 max`，总负载 `3,218`；次低 `bigbird17.cern.ch` `6,054 idle`）。全部 **60 / 60 作业**以 `return value 0` 正常结束，EOS 残留 `.pool.root*`/`*xAOD*` 为 `0`。
  - `stage2_timing`：Cluster **`15586378`**（`1` 作业，`workday`，`1 CPU / 6000 MB / 15 GB`）
  - `stage3_ablation`：Cluster **`15586379`**（`18` 作业，`workday`，`1 CPU / 5000 MB / 20 GB`）
  - `stage4_v1_3st`：Cluster **`15586380`**（`20` 作业，`workday`，`1 CPU / 5000 MB / 20 GB`）
  - `stage4_v2_4st`：Cluster **`15586381`**（`8` 作业，`workday`，`1 CPU / 5000 MB / 20 GB`）
  - `stage5_mt`：Cluster **`15586382`**（`2` 作业，`workday`，`4 CPU / 8000 MB / 15 GB`）
  - `stage5_v3`：Cluster **`15586383`**（`3` 作业，`workday`，`1 CPU / 5000 MB / 20 GB`）
  - `stage5_v5`：Cluster **`15586384`**（`8` 作业，`longlunch`，`1 CPU / 5000 MB / 10 GB`）
- **Stage 5A-bis 补充隔离作业（`stage5_mt_isolated`，1 作业）**：首次于 `2026-12-22T18:21:38Z` 在 `bigbird22.cern.ch` 提交 Cluster `18421562.0`，定位并补全了 Stage B AthenaHive 中 `SGInputLoader.ExtraInputs` 对 `ConditionStore+SCT_DetectorElementCollection` 的显式依赖后，于 `2026-12-22T19:06:12Z` 重新查询 schedds 选定空闲任务最少的 **`bigbird13.cern.ch`**（`2,587 idle, 3,028 running / 10,055 max`），重提交为 Cluster **`15586905.0`**（`longlunch`，`4 CPU / 8000 MB / 15 GB`，submit 文件 `/afs/cern.ch/user/x/xcheng/condor/geoRotation_test/mr523_round2/mr523_r2_stage5_mt_isolated.sub`），在节点 **`b9p28p0007.cern.ch`** 上以 `ExitCode=0` 正常结束（`0` 残留 `.pool.root*`），写入冻结汇总 [mt_isolated_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/stage5_mt_isolated/mt_isolated_summary.json)。
- 聚合与绘图脚本：[aggregate_and_plot.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/mr523_round2/aggregate_and_plot.py)，冻结汇总：[mr523_round2_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/mr523_round2_summary.json)、[mr523_round2_tables.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/mr523_round2_tables.md)、[bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/bin_counts.json)。

### 3.3 Stage 2：同节点匹配计时（5 臂 × 1 冷 + 5 暖拉丁方交替轮次）

数据来源：[mr523_round2_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/mr523_round2_summary.json)（`stage2_timing`）。全部 5 个配置臂运行于同一节点 **`b9g42p1030.cern.ch`**（`Intel(R) Xeon(R) CPU E5-2630 v4 @ 2.20GHz`，EL9），输入为 MC24 `100047`（$\mu^-$，100 事例，`FASERNU-04` + `OFLCOND-FASER-06`），1 轮预热 + 5 轮拉丁方交替计时以消除缓存与系统漂移。

| 配置臂 | 暖轮总墙钟中位数 ± std [s] | 启动中位数 [s] | 事例循环中位数 [s] | CPU 中位数 [ms/evt] | 相对 Master CPU | Max RSS 中位数 [MB] | 全 100 事例 p50 / p95 / p99 / max [ms] | 稳态 99 事例（去 Event 0）p50 / p95 / p99 / max [ms] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `master` (`dbe925de`) | `31.66 ± 1.43` | `16.663` | `14.149` | `277.4` | `1.000×` | `1,019.90` | `108.7 / 237.0 / 283.8 / 2,374.6` | `108.1 / 197.6 / 252.9 / 262.7` |
| `cand_unrot_legacy`（默认 CLI） | `33.29 ± 2.22` | `18.853` | `15.596` | `301.9` | `1.088×` | `1,007.78` | `105.3 / 238.1 / 295.9 / 2,471.7` | `105.2 / 199.2 / 253.8 / 273.9` |
| `cand_rot_legacy` (`--geometryRotation`) | `32.10 ± 1.17` | `17.031` | `15.567` | `292.1` | `1.053×` | `1,020.51` | `106.2 / 245.1 / 295.2 / 2,656.4` | `105.7 / 205.6 / 257.9 / 271.4` |
| `cand_unrot_tuned` (`--trackingPreset tuned`) | `33.90 ± 2.11` | `18.277` | `15.404` | `307.5` | `1.109×` | `1,008.77` | `99.4 / 232.7 / 295.0 / 2,481.1` | `99.3 / 199.7 / 264.0 / 272.9` |
| **`cand_rot_tuned`** | **`31.65 ± 1.08`** | `18.398` | **`12.884`** | **`275.8`** | **`0.994×`** | **`1,016.69`** | **`71.1 / 146.5 / 179.6`** / `2,698.8` | **`71.0 / 136.0 / 151.9 / 154.1`** |

- 所有 4 个候选臂均为 `0` 重叠告警、`0` FATAL、`1` 条去重 `FASER_EFFECTIVE_CONFIG_JSON` 日志、`0` refit fallback。
- **`cand_rot_tuned`** 相对 `master` 的事例循环墙钟缩短 **`-8.9%`**（`12.884 s` vs `14.149 s`）、单事例 CPU 缩短 **`-0.6%`**（`275.8` vs `277.4 ms/evt`）、稳态逐事例 p50/p95/p99 尾部分别缩短 **`-34.3% / -31.2% / -39.9%`**，峰值 RSS 降低 `3.2 MB`。`cand_unrot_legacy` 相对 `master` 的 `+24.5 ms/evt`（`+8.8%`）主要来自启动阶段全量材料 JSON 校验及构建后 12 表面审计（启动 `+2.19 s`），以及原生 6×6 hybrid transport refit。

![Stage 2 Same-Worker Matched Timing](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig01_stage2_matched_timing.png)

*图 1：同节点匹配计时对比（[fig01_stage2_matched_timing.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig01_stage2_matched_timing.pdf)）。*

### 3.4 Stage 3：单因素消融（`A0..A5`）与 30 个分歧事例归因（关闭 §1.2）

数据来源：[ablation_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/stage3_ablation/ablation_summary.json)、[discordant_30_events.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/stage3_ablation/discordant_30_events.csv)。样本为 MC24 `100047` + `100048` 5,000 个严格键对齐事例（`FASERNU-04` + `OFLCOND-FASER-06`，`OFLP200`），其中 $p_{\text{gen}} \ge 1\;\text{TeV}$ 共 `2,288` 事例；另附全动量 500 事例（含 213 个 $\ge 1\;\text{TeV}$ 事例）作为对照。

| 消融臂 | 相对 A1 唯一变量 | 原始通过 (`3st_fwd`, $\ge 1\;\text{TeV}$) | 正确电荷通过 | 错电荷 (`k`, %) | 相对 A0 净增减 (`+gain/-loss`, 二项 $p$) | 丢失中 `chi2/ndof > 25` | Round-1 24 丢失找回 (`/24`) | Round-1 6 新增保留 (`/6`) | `q/p` IQR68 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| `A0_master` | 官方 `master dbe925de` 默认 CLI | `1,659` | `1,567` | `92` (`5.55%`) | `0` (`+0/-0`, `1.0`) | `0` | `24/24` | `0/6` | `0.4359` |
| `A1_cand_unrot_legacy` | `92edaf0d` 零覆写精确默认 CLI | `1,642` | **`1,623`** (`+56`) | `19` (`1.16%`) | `-17` (`+7/-24`, `3.33e-3`) | **`22`** | `0/24` | `6/6` | `0.2399` |
| `A2a_refit_cov100` | 仅 `KalmanFitterTool1.SeedCovarianceScale = 100` | `1,655` | **`1,540`** (`-27`) | **`115` (`6.95%`)** | `-4` (`+3/-7`, `0.344`) | `5` | **`18/24`** | `2/6` | `0.4291` |
| `A2b_isolate_smoothing` | 仅 `CKF2.IsolateCandidateSmoothing = True` | `1,642` | `1,623` | `19` (`1.16%`) | `-17` (`+7/-24`, `3.33e-3`) | `22` | `0/24` | `6/6` | `0.2399` |
| `A2c_fix_seed_loc_cov` | 仅 `FixSeedLocCovariance = True` | `1,641` | `1,620` | `21` (`1.28%`) | `-18` (`+11/-29`, `6.43e-3`) | `19` | `8/24` | `5/6` | `0.2426` |
| `A2d_seed_kinematics` | 仅 `CircleFit` 运动学调优 (`0.473662 T`, tangent, FixNaN) | `1,636` | `1,627` | `9` (`0.55%`) | `-23` (`+7/-30`, `1.91e-4`) | `20` | `6/24` | `3/6` | `0.2372` |
| `A3_cand_unrot_tuned` | 全部 `tuned` 预设（仍未旋转） | `1,649` | `1,637` (`+70`) | `12` (`0.73%`) | `-10` (`+11/-21`, `0.110`) | `15` | `14/24` | `3/6` | `0.2379` |
| **`A4_cand_rot_legacy`** | 仅开 `--geometryRotation`（零先验调优） | **`1,673`** | **`1,670`** (`+103`) | **`3` (`0.18%`)** | **`+14`** (`+15/-1`, `5.19e-4`) | **`0`** | **`24/24`** | `2/6` | **`0.2134`** |
| **`A5_cand_rot_tuned`** | `--geometryRotation --trackingPreset tuned` | **`1,672`** | **`1,669`** (`+102`) | **`3` (`0.18%`)** | **`+13`** (`+15/-2`, `2.35e-3`) | **`0`** | **`24/24`** | `2/6` | **`0.2125`** |

**逐事例物理归因（事实）**：
1. 相对第一轮 `86a9f43c`（`1,641`, `+6/-24`），`92edaf0d` 精确默认 CLI（`A1`）净通过 `1,642`（`+7/-24`，净差 `-17` 原始事例，但在正确电荷通过数上净增 **`+56`** 事例：`1,567 -> 1,623`）。
2. 在全部 `24` 个 `A1` 相对 `A0_master` 丢失的事例（`L01..L24`）中，`22` 个在 `A1` 因 `chi2/ndof > 25` 被 PRL2412 质量截断拒绝（其余 2 例：`L20` `100048:768` 为 `r_atMaxRadius` 边界、`L21` `100048:1474` 为 `long_tracks_ne_1`）；在全 500 事例对照集上 `A1` 与 `A0` 通过数完全持平（`333` vs `333`，错电荷由 `7` 降至 `2`）。
3. **因果定位**：`A2b`（隔离平滑）与 `A1` 逐事例完全一致（`0/24` 找回），排除平滑因素；`A2a` 仅将 refit 协方差膨胀倍率由 `10` 调大至 `100` 即找回 `18/24`（`chi2>25` 丢失由 `22` 降至 `5`），但错电荷立即由 `19` 恶化至 **`115`**、IQR68 退回 `0.4291`、正确电荷通过数暴跌至 `1,540`（劣于 `master` 的 `1,567`）。这直接证明：**`master` 此前在未旋转极点奇异性下仅靠过宽的对角协方差掩盖了未收敛拟合的 $\chi^2/\text{ndof}$，代价是 `5.55%` 的高动量电荷误判；而 `92edaf0d` 的 6×6 hybrid transport refit 在默认未旋转模式下暴露了这些劣质拟合（同时净增 `+56` 正确电荷事例）**。
4. **纯坐标旋转根治**：在 `A1` 上仅打开 `--geometryRotation`（`A4_cand_rot_legacy`，零先验调优）即 **100%（24/24）找回全部丢失事例**（`L01..L24` 全部恢复为 `chi2/ndof = 0.86–3.83` 的健康拟合，`0` 例 `chi2>25` 丢失），原始通过增至 `1,673`（`+14` vs `master`），正确电荷增至 `1,670`（`+103` vs `master`），错电荷降至 `3`（`0.18%`）。

![Stage 3 Single-Factor Ablation Ladder](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig02_stage3_ablation_ladder.png)

*图 2：Stage 3 `A0..A5` 单因素消融梯队与 24 个丢失事例找回统计（[fig02_stage3_ablation_ladder.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig02_stage3_ablation_ladder.pdf)）。*

### 3.5 Stage 4：完整 5 臂（`master` + `2×2` 候选帧×预设）3 站 V1 与 4 站 V2 物理矩阵

#### (1) V1：3 站高动量矩阵（MC24 `100047` + `100048`，5,000 对齐事例，`max |Δp_gen| = 0.0 MeV`，`2,288` 事例 $\ge 1\;\text{TeV}$，PRL2412，物理 FASER 坐标系）

| 集合 | 配置臂 | 原始通过 `n_prl` | 正确电荷通过 | 错电荷 `k` (%) | 相对 Master (`+g/-l`, 净值, $p$) | 符号化 `q/p` IQR68（相对 Master 倍数） | Gauss $\sigma$ | 寻迹效率 | 假径迹率 | 重叠告警 (`reco/ntup`) | Refit (`att/ok/skip/fb`) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `3st_fwd` | `master` | `1,659` | `1,567` | `92` (`5.546%`) | — | `0.4359` (`1.000×`) | `0.3059` | `88.92%` | `0.29%` | `100 / 200` | legacy (`sel=4926`) |
| `3st_fwd` | `cand_unrot_legacy`（默认 CLI） | `1,642` | `1,623` (`+56`) | `19` (`1.157%`) | `+7/-24` (`-17`, `3.33e-3`) | `0.2399` (`1.817×`) | `0.2062` | `89.10%` | `0.29%` | **`0 / 0`** | `4660 / 4660 / 266 / 0` |
| `3st_fwd` | **`cand_rot_legacy`** | **`1,673`** | **`1,670`** (`+103`) | **`3`** (`0.179%`) | **`+15/-1` (`+14`, `5.19e-4`)** | **`0.2134` (`2.043×`)** | `0.1969` | `89.50%` | `0.22%` | **`0 / 0`** | `4660 / 4660 / 266 / 0` |
| `3st_fwd` | `cand_unrot_tuned` | `1,649` | `1,637` (`+70`) | `12` (`0.728%`) | `+11/-21` (`-10`, `0.110`) | `0.2379` (`1.832×`) | `0.2036` | `89.44%` | `0.22%` | **`0 / 0`** | `4671 / 4671 / 251 / 0` |
| `3st_fwd` | **`cand_rot_tuned`** | **`1,672`** | **`1,669`** (`+102`) | **`3`** (`0.179%`) | **`+15/-2` (`+13`, `2.35e-3`)** | **`0.2125` (`2.051×`)** | **`0.1960`** | **`89.80%`** | `0.27%` | **`0 / 0`** | `4686 / 4686 / 237 / 0` |
| `3st_bwd` | `master` | `1,710` | `1,621` | `89` (`5.205%`) | — | `0.4230` (`1.000×`) | `0.3062` | `91.80%` | `0.35%` | `100 / 200` | legacy (`sel=4898`) |
| `3st_bwd` | `cand_unrot_legacy`（默认 CLI） | `1,704` | `1,684` (`+63`) | `20` (`1.174%`) | `+6/-12` (`-6`, `0.238`) | `0.2497` (`1.694×`) | `0.2218` | `92.10%` | `0.35%` | **`0 / 0`** | `4696 / 4696 / 208 / 0` |
| `3st_bwd` | **`cand_rot_legacy`** | **`1,719`** | **`1,717`** (`+96`) | **`2`** (`0.116%`) | `+14/-5` (`+9`, `0.0636`) | **`0.2154` (`1.964×`)** | `0.1987` | **`92.20%`** | `0.30%` | **`0 / 0`** | `4691 / 4691 / 212 / 0` |
| `3st_bwd` | `cand_unrot_tuned` | `1,699` | `1,685` (`+64`) | `14` (`0.824%`) | `+10/-21` (`-11`, `0.0708`) | `0.2510` (`1.685×`) | `0.2189` | `91.88%` | `0.43%` | **`0 / 0`** | `4700 / 4700 / 204 / 0` |
| `3st_bwd` | **`cand_rot_tuned`** | **`1,715`** | **`1,713`** (`+92`) | **`2`** (`0.117%`) | `+14/-9` (`+5`, `0.405`) | **`0.2149` (`1.968×`)** | **`0.1980`** | `92.08%` | `0.35%` | **`0 / 0`** | `4705 / 4705 / 184 / 0` |

- **正交纯旋转净增益**（固定预设）：`cand_rot_legacy` vs `cand_unrot_legacy` 在 `3st_fwd` 净增 `+31` 事例（`+36/-5`, $p=7.84\times 10^{-7}$）、错电荷比降至 `0.158×`（McNemar $p=3.05\times 10^{-5}$）、IQR68 再收窄 `1.124×`；`cand_rot_tuned` vs `cand_unrot_tuned` 净增 `+23` 事例（`+26/-3`, $p=1.52\times 10^{-5}$）、错电荷比降至 `0.25×`（McNemar $p=0.0117$）、IQR68 再收窄 `1.119×`。全部候选 V1 臂总计 `37,469` 次 refit 中 **`0` 次 fallback**。
- **历史门控透明披露（不隐瞒任何历史未通过项）**：
  - 合并前 C9 历史门控（`mr523_ab_summary.json`）：`14/15` 通过，`all_passed=false`（`fixed_unrot` `3st_fwd` `-17` 超出 `-16` 容差）。
  - 第一轮 V1 历史门控（`validation_20261221/condor/report/mr523_validation_summary.json`）：`13/15` 通过，`all_passed=false`（`cand_unrot_tuned` 相对干净 `master dbe925de` 的 IQR68 改善倍数 `1.686×` / `1.832×` 低于沿用自 C8 劣化分母的 `2.0×` 阈值；在 `92edaf0d` 上对应值为 `1.685×` / `1.832×`，而旋转臂 `cand_rot_legacy` / `cand_rot_tuned` 在 `3st_fwd` 均超过 `2.0×` 达 `2.043×` / `2.051×`）。

![Stage 4 V1 q/p Residuals >= 1 TeV](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig03_stage4_v1_qop_residuals_1TeV.png)

*图 3：Stage 4 V1 3 站 $p_{\text{gen}} \ge 1\;\text{TeV}$ 符号化 `q/p` 残差 5 臂对比（[fig03_stage4_v1_qop_residuals_1TeV.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig03_stage4_v1_qop_residuals_1TeV.pdf)）。*

![Stage 4 V1 Charge Mis-ID and Chi2/ndof](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig04_stage4_v1_charge_misid_and_chi2.png)

*图 4：Stage 4 V1 电荷误判率分动量区间与 `3st_fwd` $\chi^2/\text{ndof}$ 分布（[fig04_stage4_v1_charge_misid_and_chi2.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig04_stage4_v1_charge_misid_and_chi2.pdf)）。*

#### (2) V2：4 站 IFT 物理矩阵（MC24 `100047` + `100048`，2,000 对齐事例，`FASERNU-04` + `OFLCOND-FASER-06`）

| 配置臂 | 重叠告警 | `4st_fwd` $\ge 1\;\text{TeV}$ (`n_prl`, 正确q, 错q, IQR68) | `4st_bwd` $\ge 1\;\text{TeV}$ (`n_prl`, 正确q, 错q, IQR68) | `4st_fwd` `nHit0 > 0` | `3st_fwd` `nHit0 > 0` | IFT 上游外推 sentinel | 无偏残差探针 (`4/4`) | 全部 4×CKF Refit (`att/ok/skip/fb`) |
| --- | ---: | --- | --- | --- | ---: | ---: | --- | --- |
| `master` | `200` | `575` (`572`, `3` `0.52%`, `0.0882`) | `679` (`675`, `4` `0.59%`, `0.0967`) | `1610/1811` (`88.90%`) | `0/1778` | `0` | `PASS` | legacy |
| `cand_unrot_legacy` | **`0`** | `576` (`575`, `1` `0.17%`, `0.0754`) | `681` (`681`, `0` `0.00%`, `0.0748`) | `1613/1815` (`88.87%`) | `0/1784` | `0` | `PASS` | `7583 / 7583 / 304 / 0` |
| **`cand_rot_legacy`** | **`0`** | **`584` (`584`, `0` `0.00%`, `0.0690`)** | **`693` (`693`, `0` `0.00%`, `0.0688`)** | `1646/1848` (`89.07%`) | `0/1789` | `0` | `PASS` | `7571 / 7571 / 318 / 0` |
| `cand_unrot_tuned` | **`0`** | `576` (`576`, `0` `0.00%`, `0.0750`) | `683` (`678`, `5` `0.73%`, `0.0746`) | `1638/1839` (`89.07%`) | `0/1789` | `0` | `PASS` | `7574 / 7574 / 308 / 0` |
| **`cand_rot_tuned`** | **`0`** | **`584` (`584`, `0` `0.00%`, `0.0693`)** | **`693` (`693`, `0` `0.00%`, `0.0686`)** | **`1648/1850`** (`89.08%`) | `0/1796` | `0` | `PASS` | `7587 / 7587 / 291 / 0` |

![Stage 4 V2 4-Station IFT Physics](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig05_stage4_v2_4st_physics.png)

*图 5：Stage 4 V2 4 站 IFT 物理性能 5 臂对比（[fig05_stage4_v2_4st_physics.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig05_stage4_v2_4st_physics.pdf)）。*

### 3.6 Stage 5：200 事例 AthenaMT 确定性（5A & 5A-bis）、V3 索引/COOL/POCA（5B）与 V5 时间/动量闭合（5C）

#### (1) Stage 5A 与 5A-bis：200 事例 AthenaMT 确定性及上游 `Tracker::SegmentFitAlg` 根因隔离

- **全流水线 Stage 5A（Cluster `15586382`，200 连续事例 MC24 `100047`，`NumThreads=0` vs `NumThreads=4, NumConcurrentEvents=4`，`same_event_keys=True`，`0` 重复键）**：
  - `cand_unrot_legacy`（节点 `b9p13p2670.cern.ch`）：全流水线 `38/200` 事例出现差异（`CKFTrackCollection` `38/200` 事例差、`12,895` bit 差、`201` vs `189` 径迹；`CKFTrackCollectionBackward` `38/200`；`WithoutIFT` `24/200` / `23/200`）。
  - `cand_rot_tuned`（节点 `b9g42p2014.cern.ch`）：全流水线 `37/200` 事例出现差异（`CKFTrackCollection` `37/200` 事例差、`14,325` bit 差、`200` vs `196` 径迹、`max_pos_diff = 1,843.67 mm`；`CKFTrackCollectionBackward` `37/200`；`WithoutIFT` `21/200` / `21/200`）。
- **只读源码审计与根因定性（事实）**：
  - 根因 100% 位于 **MR !523 未触及的上游 `master` 算法 `Tracker::SegmentFitAlg`**（`Tracker/TrackerRecAlgs/TrackerSegmentFit/src/SegmentFitAlg.{h,cxx}`）。该算法继承 `AthReentrantAlgorithm`（`isClonable() == true`，运行期 `Cardinality=0`，4 槽并发执行 `reconstructStation(...) const`），却在每事例每站改写全局静态成员：
    1. `static double fitInfo::zCenter`（`SegmentFitAlg.h:286`, `SegmentFitAlg.cxx:27,89`）：跨槽覆盖 Station 0 (`-1872 mm`) 至 Station 3 (`+2415 mm`)，产生精确站间距位置跳变（`4287.55 mm` = St3 − St0）；
    2. `static size_t clusterInfo::nClusters`（`SegmentFitAlg.h:188`, `SegmentFitAlg.cxx:26,91`）：在构筑 `boost::dynamic_bitset<>` 掩码期间跨槽篡改位宽；
    3. `static int clusterInfo::nEdgeStrips`（`SegmentFitAlg.h:187`, `SegmentFitAlg.cxx:25,60`）。
  - 实测验证 Gaudi Hive 对 `AthReentrantAlgorithm` 忽略 Python `Cardinality = 1` 配置，因此必须由 C++ 改动修复。另检出 `GhostBusters`（`GhostBusters.{h,cxx}`，`AthReentrantAlgorithm`）存在未同步写入 `mutable` 成员的潜在数据竞争（`MakeHist=False` 时不影响 `Segments` 输出，但在 TSan 下为 UB）。
  - **HTCondor 冻结隔离实证（Stage 5A-bis，`bigbird13.cern.ch` Cluster `15586905.0`，节点 `b9p28p0007.cern.ch`，200 连续事例 MC24 `100047`，全部 `7/7` 门控 `True`；来源：[mt_isolated_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/stage5_mt_isolated/mt_isolated_summary.json)）**：
    - **Stage A（上游隔离 `t0` vs `t4`）**：`Clusters`（`10,632` 个）`0/200` 差异、`SpacePoints`（`8,665` 个）`0/200` 差异；`Tracker::SegmentFitAlg` 在 `t0` vs `t4` 产生 **`46/200`** 事例差异（`903` vs `934` 段，`max_pos_diff = 8,412.0832 mm`），完整复现上游静态竞争（本地复现中 `t4_run1` vs `t4_run2` 亦出现 `58/200` 自不重复与 `4,287.55 mm` 精确 St3−St0 跳变）。
    - **Stage B（post-`SegmentFitAlg` 隔离：读取干净 `t0` `SegmentFit` 输入 `GhostBusters` + 全部 4 个并发 `CKF2` 实例，`NumThreads=0` vs `NumThreads=4, NumConcurrentEvents=4`）**：

| 版本与配置臂 | `t0` / `t4` 退出码与墙钟 [s] | `n_fatal` (`t0`/`t4`) | `CKFTrackCollection` (`trks`, `hits`, `states`, 差异) | `CKFTrackCollectionBackward` (`trks`, `hits`, `states`, 差异) | `WithoutIFT` (`fwd` / `bwd` `trks`, 差异) | 全部 4 集合 `n_bit_diffs` / `max_*_diff` | 结论 |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| `92edaf0d` `cand_unrot_legacy` | `0` (`12.26 s`) / `0` (`12.52 s`) | `0 / 0` | `201/201`, `4318`, `4443`, **`0/200`** | `195/195`, `4311`, `4454`, **`0/200`** | `195/195`, `194/194`, **`0/200` / `0/200`** | **`0`** / **`0.0`**（总 `785` 径迹、`15,168` 击中、`15,569` 态） | **PASS** |
| `92edaf0d` `cand_rot_tuned` | `0` (`11.19 s`) / `0` (`11.31 s`) | `0 / 0` | `200/200`, `4354`, `4462`, **`0/200`** | `196/196`, `4366`, `4491`, **`0/200`** | `195/195`, `194/194`, **`0/200` / `0/200`** | **`0`** / **`0.0`**（总 `785` 径迹、`15,281` 击中、`15,633` 态） | **PASS** |
| `master dbe925de` | `0` (`15.90 s`) / **`1` 崩溃 (`10.50 s`)** | `0` / **崩溃** | `t0` `201` / `t4` **`SIGSEGV`** | `t0` `195` / `t4` **`SIGSEGV`** | `t0` `194`/`193` / `t4` **`SIGSEGV`** | `CKF_woIFT`/`CKF_Back` `std::exception` + `AlgStall` + `signal 11 (Segmentation fault)` | **`master` 崩溃** |

    - *(注：在全流水线 `t4` 下 `master dbe925de` 亦直接 `SIGSEGV` (`rc=139`)；上述 post-`SegmentFitAlg` 崩溃源于 `master` 仍含 `CircleFitTrackSeedTool` 静态 `s_indexMap`/`s_spacePointMap` 与 `CKF2::TrackInfo::static size_t nClusters`，均已由 MR !523 `544296f2` / `4a54b25c` 修复。)*
- **范围决策**：保持 `FINAL_SHA = 92edaf0d` 严格锁定、不在 MR !523 内夹带无关包 `TrackerSegmentFit` 的改动；将 `SegmentFitAlg.{h,cxx}`（移除 3 处 `static`）+ `GhostBusters.{h,cxx}`（`m_histMutex` 保护与 `m_station{-1}` 初始化）作为独立上游 Follow-up MR 提交。

#### (2) Stage 5B（V3）：跨坐标系 POOL 读回、全局 `"COOL"` 默认、`NtupleTrackIndexing` 与 POCA 闭合

数据来源：[mr523_round2_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/mr523_round2_summary.json)（`stage5_v3`，Cluster `15586383`，全部 `4/4` 门控 `True`）。覆盖 3 个数据集（`100047` 250 事例、`100048` 250 事例、`110051` 100 事例）× 3 个生产者（`master`、`cand_unrot_legacy`、`cand_rot_tuned`）× 2 个读取器（`--no-geometryRotation` / `--geometryRotation`）× 4 模式（`3st/4st × fwd/bwd`）以及单作业混合输入列表（`750 / 750 / 300` 事例）：

| 数据集 | 校验径迹数（单文件） | `raw > longTracks` 事例数 | 索引违例 / 跨帧失配 | 读取器材料源 (`unrot / rot`) | POOL 5×5 协方差数 & 跨帧最大差 | 单文件 / 混合输入精确分支最大差 | 7 平面外推最大 `|ΔX|, |ΔY|` [mm] | POCA 顶点数（单文件） & 最大 `|Δv_z|` / `|Δv_{x,y}|` / `|Δχ²|` |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | --- |
| `100047` ($\mu^-$) | `2,768` | `186` | `0 / 0` | `COOL / COOL` | `2,956` / `0.0` | `0.0 / 0.0` | `<= 8.444e-9` | `3` / `0.0 mm` |
| `100048` ($\mu^+$) | `2,661` | `285` | `0 / 0` | `COOL / COOL` | `2,946` / `0.0` | `0.0 / 0.0` | `<= 8.444e-9` | `3` / `0.0 mm` |
| `110051` ($A'\to e^+e^-$) | `2,573` | `40` | `0 / 0` | `COOL / COOL` | `2,614` / `0.0` | `0.0 / 0.0` | `<= 8.444e-9` | `802`（`cand_rot_tuned` `3st_fwd` `76`）/ `0.0 mm` / `1.350e-13 mm` / `1.279e-12` |
| **合计** | **`8,002`** | **`511`** | **`0 / 0`** | **`COOL / COOL`** | **`8,516` / `0.0`** | **`0.0 / 0.0`** | **`8.444e-9`** | **`808` 单文件 + `808` 混合 / `max |Δv_z| = 0.0 mm`** |

#### (3) Stage 5C（V5）：200 事例 States & Summary Writer `q/p`、周期 $\phi$ 与 §2.2 时间单位闭合

数据来源：[mr523_round2_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/mr523_round2_summary.json)（`stage5_v5`，Cluster `15586384`，全部 `7/7` 门控 `True`）。覆盖 4 种物理样本（`100047` $\mu^-$、`100048` $\mu^+$、`100130` $K_S\to\pi^+\pi^-$、`200006` GENIE 强子，各 50 事例，共 200 事例）× 2 个候选臂（`cand_unrot_legacy`、`cand_rot_tuned`）× `3st_fwd/bwd` × 4 类轨迹态（`ePredicted`、`eFiltered`、`eSmoothed`、`eUnbiased`）：

| 候选臂 | 有效时间态总数（`pos / neg`） | `res_eQOP` 单位算术最大误差 [$\text{GeV}^{-1}$] | `t_eQOP` 保留 $\text{MeV}^{-1}$ | `max |res_ePHI|` [rad]（越界数） | `States` `res_eT == eT - t_eT·299.792458` 最大误差 [mm] | `States` `pull_eT` 闭合最大误差 | 相对旧未缩放公式中位误差 [mm] | `Summary` `res_eT_fit == eT_fit - t_time` 最大误差 [mm] | `±inf` Pull 数 |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- | ---: | ---: |
| `cand_unrot_legacy` | `15,340` (`7,344 / 7,996`) | `2.682e-7` | `True` | `3.1412` (`0`) | **`2.391e-4`** | `3.584e-4` | `987.8–1,516.5` | **`1.181e-4`**（`261` 拟合 / `245` 有效时间径迹） | **`0`** |
| `cand_rot_tuned` | `15,444` (`7,408 / 8,036`) | `8.487e-8` | `True` | `3.1084` (`0`) | **`2.415e-4`** | `3.677e-4` | `987.8–1,265.7` | **`1.031e-4`**（`262` 拟合 / `245` 有效时间径迹） | **`0`** |

![Stage 5C V5 Writers q/p and Time Closure](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig06_stage5_v5_writers_and_time.png)

*图 6：Stage 5C V5 200 事例 `q/p` 残差与 §2.2 时间单位闭合验证（[fig06_stage5_v5_writers_and_time.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig06_stage5_v5_writers_and_time.pdf)）。*

### 3.7 完整产物与图表索引

- **多页汇报图集 PDF**：[mr523_round2_figures.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/mr523_round2_figures.pdf)
- **逐图 PDF / PNG（全部 6 张均经目视质检无文字重叠、无裁切、全英文标注且与冻结汇总一致）**：
  - 图 1：[fig01_stage2_matched_timing.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig01_stage2_matched_timing.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig01_stage2_matched_timing.png)
  - 图 2：[fig02_stage3_ablation_ladder.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig02_stage3_ablation_ladder.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig02_stage3_ablation_ladder.png)
  - 图 3：[fig03_stage4_v1_qop_residuals_1TeV.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig03_stage4_v1_qop_residuals_1TeV.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig03_stage4_v1_qop_residuals_1TeV.png)
  - 图 4：[fig04_stage4_v1_charge_misid_and_chi2.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig04_stage4_v1_charge_misid_and_chi2.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig04_stage4_v1_charge_misid_and_chi2.png)
  - 图 5：[fig05_stage4_v2_4st_physics.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig05_stage4_v2_4st_physics.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig05_stage4_v2_4st_physics.png)
  - 图 6：[fig06_stage5_v5_writers_and_time.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig06_stage5_v5_writers_and_time.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/figures/fig06_stage5_v5_writers_and_time.png)
- **冻结数据与统计表**：[mr523_round2_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/mr523_round2_summary.json)、[bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/bin_counts.json)、[mr523_round2_tables.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/report/mr523_round2_tables.md)、[ablation_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/stage3_ablation/ablation_summary.json)、[discordant_30_events.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/stage3_ablation/discordant_30_events.csv)、[mt_isolated_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/stage5_mt_isolated/mt_isolated_summary.json)。

---

## 四、阶段性结论

### 事实（全部有构建日志、CTest、ASan/UBSan 或 HTCondor 冻结 JSON 支撑）

1. **第二轮独立审阅全部条目已闭环于单一锁定提交 `92edaf0d`**：14 个干净原子提交（`35a75b11..92edaf0d`）一次性通过清洁 Release 构建、**67/67 `ctest -j3`**、**67/67 `ctest -j1`**（`0` 重叠告警、`0` `LayerArrayCreator ERROR`）及独立 **ASan + UBSan + `use-after-scope`** 3/3 套件。
2. **构型材料覆盖与多历元对准闭环（§1.1, §1.3）**：`FaserJsonMaterialDecorator` 与构建后 `15.0 mm` 强制审计覆盖 `FASER-01/02`、`FASERNU-03/04/05/CALONU` 两套坐标系（`FASER-TB01` 与缺站材料图在 Event 0 前 fail-fast）；`±7.0 mm` IFT / `±2.0 mm` Spectrometer 同步包络使 `OFLCOND-FASER-06` 在 2023（Run 10000）、2024 最坏偏移（Run 15000）与 2025（Run 20000）以及 `OFLCOND-FASER-CALONU` 下全部 0 ERROR 通过。
3. **默认 CLI 物理变化因果明确且全面定量（§1.2）**：零覆写默认 CLI（`cand_unrot_legacy`）在 3 站前向 $\ge 1\;\text{TeV}$ 上相对 `master` 的原始计数由 `1,659` 变为 `1,642`（`-17`，`+7/-24`），但正确电荷通过数净增 **`+56`**（`1,567 -> 1,623`）、错电荷由 `92 (5.55%)` 降至 `19 (1.16%)`、IQR68 改善 `1.817×`；单因素消融证明 `22/24` 丢失事例源于新 6×6 hybrid transport refit 不再以过宽对角协方差掩盖未旋转极点奇异性导致的高 `chi2/ndof > 25` 劣质拟合，而仅开启 `--geometryRotation`（`cand_rot_legacy`）即可 100% 找回 `24/24` 至 `1,673`（`1,670` 正确电荷、`3` 错电荷、`2.043×` IQR68）。
4. **同节点性能、V3 索引/COOL/POCA 与 V5 时间闭合全部达标**：同节点 5 轮匹配计时显示 `cand_rot_tuned` 事例循环与 CPU 均优于 `master`（`-8.9%` 事例循环墙钟、`-31.2%` 至 `-39.9%` 稳态逐事例尾部）；V3 实测全局 `"COOL"` 默认零 JSON 依赖、`8,002` 条径迹（含 `511` 个 `raw > long` 事例）零索引违例与 `808` 个 POCA 顶点 `max |Δv_z| = 0.0 mm`；V5 实测 200 事例 `res_eT` 闭合误差 `<= 2.415e-4 mm`（消除旧版 `~10^3 mm` 标度错误）。
5. **200 事例 AthenaMT 非确定性根因已定位至上游 `master` 未触及包**：全流水线 `38/200` / `37/200` 差异源自 `Tracker::SegmentFitAlg` 的全局 `static` 成员（`fitInfo::zCenter`、`clusterInfo::nClusters`、`clusterInfo::nEdgeStrips`）。HTCondor 冻结隔离实证（`bigbird13.cern.ch` Cluster `15586905.0`，节点 `b9p28p0007.cern.ch`，全部 `7/7` 门控 `True`）证明：上游 `Clusters`（`10,632`）与 `SpacePoints`（`8,665`）均为 `0/200` 差异、`SegmentFitAlg` 为 `46/200` 差异（`max_pos_diff = 8,412.08 mm`）；隔离 `SegmentFitAlg` 后，MR !523 覆盖的 `GhostBusters` + 4×`CKF2` 在 4 线程下在 `cand_unrot_legacy`（`785` 径迹、`15,168` 击中、`15,569` 态）和 `cand_rot_tuned`（`785` 径迹、`15,281` 击中、`15,633` 态）均达到 **`0/200` 事例差异、`0` bit 差异**，而 `master dbe925de` 在同配置下直接 `SIGSEGV`（`signal 11`）崩溃。

### 待确认/范围外事项（清晰区分，不作为 MR !523 隐性假设）

- **独立上游 Follow-up MR（`TrackerSegmentFit`）**：修复 `SegmentFitAlg.{h,cxx}` 3 处 `static` 变量并发竞争与 `GhostBusters.{h,cxx}` `mutable` 成员竞争需改动 MR !523 范围外包，计划作为独立上游 MR 提交，不混入当前已锁定的 `92edaf0d`。
- **官方 GitLab CI 与合作组评审**：`92edaf0d` 尚未推送至官方远端 `feat/georotation-tracking-mr`；需在完成独立最终审计后推送远端、运行 `.gitlab-ci.yml` 流水线并由合作组确认生产默认选择与 `IFaserActsTrackingGeometrySvc` v2.0 下游重编。

---

## 五、下一步计划

1. **独立最终审计与仓库提交**：执行独立审计核验 `92edaf0d`、本报告与 [MR523_updated_description_92edaf0d.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/MR523_updated_description_92edaf0d.md) 全部数据一致后，在本仓库提交 Stage 18 报告与验证脚本（遵循 Conventional Commits）。
2. **推送 MR !523 与运行官方 CI**：将锁定的 `92edaf0d` 推送至 `feat/georotation-tracking-mr`，粘贴更新版 MR 描述，保留官方 GitLab CI 67/67 完整日志链接。
3. **独立上游 Follow-up MR**：基于官方 `master` 提交仅限 `Tracker/TrackerRecAlgs/TrackerSegmentFit/src/{SegmentFitAlg,GhostBusters}.{h,cxx}` 的线程安全修复 MR，使全流水线 AthenaMT 达到 `0/200` 比特确定性。
