# MR !523 上游重叠、分歧与架构收敛分析（`03_UPSTREAM_OVERLAP_ANALYSIS.md`）

> - **审计日期**：2026-12-29
> - **上游仓库**：`https://gitlab.cern.ch/faser/calypso`（`project_id = 57663`）
> - **证据来源**：GitLab 公开 REST/GraphQL 只读抓取（[`gitlab_mrs.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/gitlab_mrs.md)）、本地 Git 基线（[`git_baseline.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/git_baseline.md)）、Area 1–3 逐行源码审计与 CVMFS ACTS `v32.0.2` 核验单（[`audit_area1_geom_field_material.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/audit_area1_geom_field_material.md)、[`audit_area2_seeding_kf_tracking.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/audit_area2_seeding_kf_tracking.md)、[`audit_area3_extrap_trk_ntuple_cfg.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/audit_area3_extrap_trk_ntuple_cfg.md)、[`verify_material_and_531.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/verify_material_and_531.md)、[`verify_extrap_interface.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/verify_extrap_interface.md)、[`verify_cov_and_validation.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/verify_cov_and_validation.md)、[`phase_d_strategy_ideas.md`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/phase_d_strategy_ideas.md)）。

---

## 1. 权威上游拓扑与 MR 状态总览

### 1.1 关键分支与 MR 精确状态（截至 2026-12-29）

| 对象 / MR | 当前状态 | 作者 / 合入人 | 分支拓扑 (`source -> target`) | 关键 SHA（`base` / `head` / `merge`） | 净改动规模 | 与本审计的核心关系 |
| --- | --- | --- | --- | --- | :-: | --- |
| **`official/master`** | 活跃主干 | — | `faser/calypso:master` | HEAD `43dc6000bddc02c05a5526e468edddfbd5855d93`（2026-12-28） | — | 一切重构 MR 的目标主干（已含 `!530`、`!532`、`!531`） |
| **MR !530** | `merged`（2026-12-18） | `papawan` / `coccaro` | `four-st-tracking-mr -> master` | base `dbc9e794` / head `894900f9` / merge `dbe925de` | 5 files (`+58/-195`) | 重构 `KalmanFitterTool::getUnbiasedResidualImpl`、引入 `removeIFTClusters`（含 `z < -2000` 缺陷）与 4-st `NtupleDumperAlg` 外推方向；**直接导致远端 `!523` 合并冲突** |
| **MR !531** | `merged`（2026-12-28） | `papawan` / `coccaro` | `tracking-features-mr -> master` | base `dbe925de` / head `4a07728d` / merge `43dc6000` | 16 files (`+765/-6`) | 新增 `ReadAlignment`、`AlignmentTrackFinder`（已移出编译）与 `FaserActsWriteTrackingGeometryConfigNew.py`；与 `92edaf0d` **0 文件重叠**，但在 `!529` 下触发 `ActsGeometryConfig.py` `RuntimeError` 崩溃 |
| **MR !533** | **`merged`（2026-12-28，非 `master`！）** | `papawan` / `coccaro` | `papawan/calypso:geometryRotation-beforeXingMerge` -> **`faser/calypso:geometryRotation-beforeXingMerge`** | base `78e1ce3c` / head `d4257d57` / merge `4c8acb1d` | 5 commits, 17 files（相对 `!529` 基线） | **未合入 `master`！** 已合入 `!529` 共享分支并由 Pawan 线性 rebase 到最新 `master` (`43dc6000`)；确立了 `FaserActsGeometryContext::transformation()`、`beamAxis()`、`--rotateACTS` 与双配置 CTest |
| **Draft MR !529** | `opened`（Draft，**CI PASS** `#16878415`） | `papawan`（assignee `sazhang`；reviewers `lmccoy`, `xai`） | `faser/calypso:geometryRotation-beforeXingMerge -> master` | base `43dc6000` / head **`da076044d19beab5d42c056c2e353efb0aeaf0a4`** | 6 commits, 33 files (`+1,012/-393`) | 上游当前几何旋转推进主分支 = Saimeng `4af9b1df` + Pawan `!533` 4 次清理 + Andrea `da076044` 双帧 CTest；**几何核心干净，但外推/材料/协方差/`Trk::Track`/POCA/PixelPS 存在 5 处阻塞级缺失** |
| **Draft MR !534** | `opened`（Draft，CI FAIL） | `coccaro` | `athena-25-calypso-validation -> master` | base `331c6133` / head `abebda0a` | 7 commits, 36 files | Athena 25.0.82 迁移；与 `92edaf0d` 在 `FaserActsAlignmentStore.cxx` 上有 **1 文件重叠**（`!529` 零重叠） |
| **MR !521** | `closed`（2026-12-18 by `papawan`） | `sazhang` | `sazhang/calypso:geometryRotation-beforeXingMerge -> master` | base `9efc808c` / head `5d881eb6` | 1 commit, 21 files (`+919/-323`) | Saimeng 原始纯旋转单提交；被迁移为共享分支上的 `!529`，同时也是 `!523` 的 `C0` 基底 |
| **MR !523（GitLab 已推送）** | `opened`（`has_conflicts = True`） | `xcheng` | `xcheng/calypso:feat/georotation-tracking-mr -> master` | base `841f0218` / head **`ebadaa491aa556e1f6a3575bc3165ccec02f46d1`** | 11 commits, 55 files (`+4,416/-1,633`) | 2026-12-17 推送；因落后 `!530` 而在 `NtupleDumperAlg.cxx` 与 `KalmanFitterTool.cxx` 冲突；默认开启旋转、仍持久化 ACTS 帧 `Trk::Track` |
| **MR !523（本地未推送 HEAD）** | 本地冻结（`backup/original-mr523`） | `xcheng` | `feat/georotation-tracking-mr`（`geoRotation_calypso_latest`） | merge-base `dbe925de` / head **`92edaf0df6653501af30bdbe9a5e997237254914`** | 26 first-parent commits, **104 files (`+19,862/-2,892`)** | 含 Round-1/Round-2 审计修复（已合并 `!530`、实现 Option A、改默认 OFF），与 `dbe925de..43dc6000` **0 文本冲突**；但体量过大（测试占 `9,650` 行 = 48.6%，含 `2.27 MB` `.json.gz`）且遗留 Round 3 缺陷 |

*(历史演进脉络：`!518` [closed 12-11，Carl Gwilliam 与 Pawan 要求把旋转、tracking 改进和 reduced VetoNu 拆分为独立 MR 并推至共享分支] $\to$ `!519`/`!520` [closed 12-02] & `!521` [closed 12-18] $\to$ `!523` 与 `!529`+`!533` 双线并行。)*

### 1.2 上游评审核心诉求原文锚定

- **Andrea Coccaro（`!523` Thread #7，2026-12-28）**：
  > *"Hello @xcheng, some features and overall implementation related to the ACTS geometry rotation are coming in other MRs. In addition this MR is quite hard to follow as it seems too much AI-oriented. Would be nice to discuss in an upcoming FASER offline software meeting"*
- **Pawan Pawan（`!529` Thread #2，2026-12-18 & 2026-12-26）**：
  > *"I wonder if it is cleaner to 'always assume' the ACTS geometry has a different coordinate to the Geomodel geometry. We hold this transformation somewhere global like in `ACTS InterOP` and each time a geomodel quantity enters into acts world we apply the transformation? (And I think Ideally each time some quantity exits the ACTS world we invert it back)."*
  > *"Ideally we want all changes to be limited to `faser_reco` and should leave the NTupleDumper as unchanged as possible. ... Xing's follow up felt a bit bloated. ... Note: The material maps needs to be updated from the ground up anyway. And I am not sure the way it was done in Xing is the best way ... I'll try to make the new interfaces to the extrapolator and the Trk TRack converter tool."*
- **Xing Cheng 回复（`!523` Thread #7，2026-12-29）**：承诺基于最新 `master` 移除重叠改动、聚焦几何旋转核心正确性，并将独立追踪修复拆分至单独 MR。

---

## 2. 全量文件与语义重叠矩阵

### 2.1 宏观文件重叠统计

| 对比组 | 重叠文件数 | 冲突 / 语义关系摘要 |
| --- | :-: | --- |
| `ebadaa49` (55) vs `official/master` 新增 (`841f0218..43dc6000`, 39) | **2** | 全部来自 `!530`：`NtupleDumperAlg.cxx`、`KalmanFitterTool.cxx`（导致 GitLab `!523` `has_conflicts = True`） |
| `92edaf0d` (104) vs `official/master` 新增 (`dbe925de..43dc6000`, 32) | **0** | 无任何 git 文本冲突；`!531` 新增的 `FaserActsWriteTrackingGeometryConfigNew.py` 存在与 `!529` 的配置级回归（见 §3.4） |
| `92edaf0d` (104) vs `!533` (17) | **17 / 17 (100%)** | `!533` 修改的全部 17 个文件均在 `92edaf0d` 与 `ebadaa49` 中被改动 |
| `92edaf0d` (104) vs `!529` (33) | **31 / 33** | 仅 2 个文件在 `!529` 而不在 `92edaf0d`：`TruthBasedInitialParameterTool.{h,cxx}`（`!529` 遗留的 6 行无用 `#include`）；73 个文件仅在 `92edaf0d` |
| `92edaf0d` (104) vs `!530` (5) | **4** | `NtupleDumperAlg.cxx`、`KalmanFitterTool.{h,cxx}`、`TrackFitterFunction.{h,cxx}`（`92edaf0d` 已合并 `dbe925de` 并修复 `!530` 引入的 `z < -2000` IFT 缺陷） |
| `92edaf0d` (104) vs `!531` (16) | **0** | 0 文本冲突（语义联动仅在 `ActsGeometryConfig.py` flag 检查） |
| `92edaf0d` (104) vs `!534` (36) | **1** | `Tracking/Acts/FaserActsGeometry/src/FaserActsAlignmentStore.cxx`（`!529` 未改此文件，因此零冲突） |

### 2.2 逐文件重叠分类总表（覆盖全部 `!529`/`!533` 33 文件 + `!530`/`!531`/`!534` 重叠 + `!529` 关键缺口）

> **统一分类口径**：**Equivalent**（功能/数学等价）｜**Partially Overlapping**（部分重叠，一方不完整或含缺陷）｜**Conflicting**（架构契约或默认行为直接冲突）｜**Superseded by Upstream**（已被 `!529`/`!533` 更简洁地覆盖）｜**Missing from Upstream (`!529` gaps)**（`!529` 完全缺失但旋转正确性或生产安全所必需）。

| # | 文件路径 | `ebadaa49` / `92edaf0d` | `master` (`43dc6000`) / `!530` / `!531` / `!534` | `!529` / `!533` (`da076044`) | 重叠类别 | 精确技术说明 |
| -: | --- | --- | --- | --- | --- | --- |
| 1 | `FaserActsGeometryInterfaces/IFaserActsTrackingGeometrySvc.h` | 加 `geometryRotation()`；`92edaf0d` 升 v2.0 | `43dc6000` 无 | `!533` 加相同纯虚 `geometryRotation()`（v1.0） | **Equivalent** | 签名逐字符一致；直接沿用 `!533` |
| 2 | `FaserActsGeometry/FaserActsGeometryContext.h` | `bool geometryRotation{false}` + 调外部 `FaserActsFrameTransforms` | `43dc6000` 无 | `!533` 加 `transformation()` (`Acts::Transform3`) + `beamAxis()` | **Superseded by Upstream** | `!533` 无分支 `Transform3` 封装更符合上游共识 |
| 3 | `FaserActsGeometry/FaserActsDetectorElement.{h,cxx}` | 双缓存 + 读 `AlignmentStore::geometryRotation()` | `43dc6000` 未旋转 | `!533` 改为显式传参 `storeTransform(gas, geomodelToActs)` 与 `getDefaultTransformMutexed(geomodelToActs)`，已消除 `thread_local` UB | **Superseded by Upstream** | `!533` 已消除 UB 且解耦 `AlignmentStore`（顺带避开 `!534` 冲突） |
| 4 | `FaserActsGeometry/src/FaserActsAlignmentCondAlg.cxx` | 设 `gctx->geometryRotation` + 空指针检查 | `43dc6000` 未设 | `!533` 设 `gctx->geometryRotation` 并传 `geomodelToActs` | **Equivalent** | 沿用 `!533`，可选补 1 行 `trkGeom` 判空 |
| 5 | `FaserActsGeometry/src/FaserNominalAlignmentCondAlg.cxx` | 设 `gctx->geometryRotation` + 修 `m_cs.retrieve()` 早退 | `43dc6000` 未设 | `!533` 加 `gctx->geometryRotation = m_trackingGeometrySvc->geometryRotation()` | **Equivalent** | 沿用 `!533` + 1 行 `return FAILURE` 补丁 |
| 6 | `FaserActsGeometry/src/CuboidVolumeBuilder.{h,cxx}` | 旋转 World + `binX`；`92edaf0d` 加 `layerHalfThickness` 动态 `binningRange` | `43dc6000` 硬编码 Z | `!533` 全面改用 `transformation()` + `beamAxis()` + 旋转 World（`binningRange` 仍固定 `±8 mm`） | **Superseded by Upstream**（旋转核心）；**Missing from Upstream**（动态层厚归 MR C） | 旋转部分采用 `!533`；动态 `layerHalfThickness` 属多纪元对齐独立修复（MR C） |
| 7 | `FaserActsGeometry/src/FaserActsLayerBuilder.{h,cxx}` | 旋转构建 + `92edaf0d` 重合闪烁体切分与 IFT 包络 | `43dc6000` 硬编码 Z，含 3 项既有缺陷 | `!533` 用 `transformation()` + `beamAxis()`，`volumeConfig.position = surfacecfg.position`（经证数学位等价） | **Superseded by Upstream**（旋转核心）；**Missing from Upstream**（闪烁体/IFT 归 MR C） | 旋转构建与 `!533` 等价；重合闪烁体/Veto Y 笔误/IFT `±2 mm` 越界拆入 MR C |
| 8 | `FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.{h,cxx}` & `test/FaserActsGeometryBoundary_test.py` & `CMakeLists.txt` | `92edaf0d` 扩写 579 行含被动层/材料审计 | `43dc6000` 仅未旋转 | `!533` + Andrea `da076044` 改用 `beamAxis()` 并加 `FaserActsGeometryBoundaryRotated_test`（CI PASS） | **Superseded by Upstream**（双帧边界） | MR A 直接沿用 Andrea 双帧 CTest；扩展审计移至 MR C |
| 9 | `FaserActsGeometry/FaserActsAlignmentStore.{h,cxx}` | 新增 `bool m_geometryRotation` 成员 | `!534`（Athena 25）修改 `.cxx` | `!529` 未修改 | **Superseded by Upstream**（且与 `!534` **Conflicting**） | 放弃 `92edaf0d` 改动即可零冲突兼容 `!534` |
| 10 | `FaserActsGeometry/FaserActsGeometry/FASERMagneticFieldWrapper.h` | 用 `rot * B`、`rot * G * rot^T` + null/`allFinite()` 防护 | `43dc6000` 未旋转 | `!533` 存 `Transform3`，但 L69/96 对矢量 `B` 误用仿射 `*`（应 `.linear()`）、L98 `actsBField = actsBField *=` 笔误、无 null/`allFinite()` | **Partially Overlapping** | 基于 `!533` 修 3 处缺陷（~8 行） |
| 11 | `FaserActsGeometry/src/FaserActsTrackingGeometryTool.cxx` | 设 `geometryRotation` + 无效 `ReadCondHandle` 抛异常 | `43dc6000` 未设且解引用无效 handle | `!533` 仅在 `getNominalGeometryContext()` 设 `geometryRotation`，仍解引用无效 `rch` | **Partially Overlapping** | 基于 `!533` 补 2 行异常保护 |
| 12 | `FaserActsGeometry/src/FaserActsTrackingGeometrySvc.{h,cxx}` | `92edaf0d` 592 行接入 `FaserJsonMaterialDecorator` + `.json.gz` | `43dc6000` 标准 `JsonMaterialDecorator` | `!533` 仅设 `GeometryRotation=false` 与 `populateAlignmentStore`，**0 行材料图旋转** | **Partially Overlapping**（且材料旋转 **Missing from Upstream**） | `!529` 加载未旋转图致 `110051` 左尾 `10.5% -> 34.2%`；在 `!533` 上加 ~48 行内存 `TransformingJsonMaterialDecorator` 闭环 |
| 13 | `FaserActsGeometry/python/ActsGeometryConfig.py` | `92edaf0d` 283 行含 `.gz` 解压与帧校验 | `43dc6000` 无旋转；`!531` `ConfigNew.py` 调此函数 | `!533` **缺 `ActsGeometryRotation` 时直接 `raise RuntimeError`** | **Conflicting**（`!533` 引入配置崩溃回归） | 在正式 flags 模块注册 `TrackingGeometry.ActsGeometryRotation = False` 并删 `RuntimeError`，立即修好 `!531` 与 `faser_ntuple_maker.py` |
| 14 | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py` | `ebadaa49` 默认 ON；`92edaf0d` 默认 OFF (`--geometryRotation` + `--trackingPreset` + `{args.cond}`) | `43dc6000` L211 `{args.config}` 崩溃 | `!533` 加 `--rotateACTS`（默认 `False`）并临时 `addFlag`；未修 `{args.config}` | **Conflicting**（CLI/Flag 命名）+ **Partially Overlapping** | 完全对齐 `!533` 的 `--rotateACTS`（删 `--trackingPreset` 移至 MR D），保留 `{args.cond}` 1 行修复 |
| 15 | `FaserActsGeometry/src/FaserActsExtrapolationTool.{h,cxx}` | `92edaf0d` 修 `loopProtection` ($p_{\perp B}$)、`Constant` 场 `* 1_T` + 旋转 + 条件初始化 `fieldCondObj` | `43dc6000` 未旋转、常量场强 3,336×、`loopProtection` 帧依赖 | `!529` 仅改 3 行传 `fgctx` 给 `FASERMagneticFieldWrapper`，**未修 `loopProtection` 与 `Constant` 场，无 GeoModel 外推接口** | **Partially Overlapping** | 基于 `!529` 保留 `loopProtection`/常量场修复，并新增 `propagateToGeoModelPlane/Z` 外观接口 |
| 16 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.{h,cxx}` | `ebadaa49` 读旋转 `Trk::Track`（与 `!530` 冲突）；`92edaf0d`（536 行）切 Option A + `LegacyRotatedTrackInput` + 索引 branch | `!530` 改 Veto1/2/Trig 动态外推方向 | `!529`（424 行）读旋转 `Trk::Track`；**`FASERNU-05` PixelPreshower 留 `// TODO`、POCA 反旋损坏、`VetoNu` 硬编码 `Backward`** | **Conflicting**（`Trk::Track` 帧契约）+ **Partially Overlapping** | 借 Option A + `propagateToGeoModelPlane/Z` 将 `NtupleDumperAlg.cxx` 缩至 **0 行旋转代码（`+42/-68` 净删 26 行）**，自动修好 PixelPS、4-st `VetoNu` 与 POCA |
| 17 | `FaserActsKalmanFilter/python/CKF2Config.py` | `92edaf0d` 旋转 `sigma_phi=1e-4`、`covLoc0/1=(0.0361, 81.0)`、`TrackingPreset` | `43dc6000` `covPhi=0.1089`、`covLoc0/1` 颠倒 | `!529` **保留 `covPhi=0.1089` 与颠倒 `covLoc0/1`**，且硬编码 `writeMeasurements = True` | **Conflicting**（`!529` 有 `-20.9/-27.2 pp` 16 mm 塌陷回归） | MR A 仅 1 行 `sigma_phi = sigma_theta if rotated else 3.3e-2`（`8.41e-6` 零调优）并回退 `writeMeasurements=False`；`covLoc0/1` 2 行笔误拆入 MR B1 |
| 18 | `FaserActsKalmanFilter/src/CKF2.{h,cxx}` | `92edaf0d` 具名 calibrator、native `TrackProxy` refit、`IsolateCandidateSmoothing`（残留 `MinNumberMeasurements` 未生效） | `43dc6000` 含 `!530` 4-st | `!529` 仅传 `fgctx` 给 `FASERMagneticFieldWrapper` | **Partially Overlapping** | MR A 沿用 `!529`；native refit / `MinNumberMeasurements` / `NaN` sort / isolated smoothing 拆入 MR B1/B2/D |
| 19 | `FaserActsKalmanFilter/src/CircleFitTrackSeedTool.{h,cxx}` | `92edaf0d` 旋转平面 + 去静态 map（修 MT `SIGSEGV`）+ 去重死循环/`NaN`/切线/`B_eff` | `43dc6000` 静态 map 在 4 线程 `SIGSEGV` | `!529` 仅做基础旋转平面构造，**未修 MT 静态崩溃、死循环、`NaN` 排序** | **Partially Overlapping** | MR A 用 `PlaneSurface(gctx, *unrot, trafo)` 简化 `!529` 平面构造；MT/死循环/`NaN` 归 MR B2，切线/`B_eff` 归 MR D |
| 20 | `FaserActsKalmanFilter/src/KalmanFitterTool.{h,cxx}` | `92edaf0d` Option A + 单次整矩阵 `cov*=10` + 6×6 输运 + 旋转 `getUnbiasedResidualImpl` + native `fit()` | `!530` 重构 `getUnbiasedResidualImpl` + `removeIFTClusters`（与 `ebadaa49` 冲突） | `!529` `fit()` 按 ACTS 帧读 `position().x()-10`（**违背 Option A**），**`getUnbiasedResidualImpl` 完全未旋转**，保留双重 `10×` 对角膨胀 | **Conflicting**（Option A vs ACTS-frame `Trk::Track`）+ **Partially Overlapping** | MR A 合入 Option A 转换（含 $J_{\text{loc}}^T$ 逆投影）+ 旋转 `getUnbiasedResidualImpl`；单次整矩阵膨胀 + 6×6 输运 + native `fit()` 归 MR B1 |
| 21 | `FaserActsKalmanFilter/src/FaserActsKalmanFilterAlg.cxx` | `92edaf0d` 旋转模式 `ATH_MSG_FATAL` fail-fast + 具名 calibrator | `43dc6000` 无保护 | `!529` 仅传 `fgctx` 给磁场，未完成算法旋转也未 fail-fast | **Partially Overlapping** | MR A 保留 5 行 fail-fast 防止误用旧算法输出错误结果 |
| 22 | `FaserActsKalmanFilter/src/RootSeedWriteTool.{h,cxx}` & `RootTrajectorySummaryWriterTool.{h,cxx}` | `92edaf0d` 旋转坐标 + 实数据空 `simData`/漏 `.clear()`/向量失步/PDG/外推加固 | `43dc6000` 含全部实数据崩溃与污染缺陷 | `!529` 仅做基础旋转坐标转换，**保留全部崩溃/漏清/向量错位** | **Partially Overlapping** | MR A 沿用 `!529` 旋转坐标；全部健壮性/真值修复归 MR B3 |
| 23 | `RootWriterTools/RootTrajectoryStatesWriterTool.{h,cxx}` | `92edaf0d` 旋转坐标 + 修 `rMax_fit[3]` 栈溢出/双 `new TTree`/`q/p` 与 `c*t` 单位 | `43dc6000` 含确定性栈溢出与 $10^3\times$ 单位错配 | `!529` 仅改旋转 `r`/`pT`，**保留 `rMax_fit[3]` 栈溢出与双 `new TTree` 及单位错配** | **Partially Overlapping** | MR A 沿用 `!529` 并顺手修 2 行 `rMax_fit[eSize]` 栈溢出 + 重复 `new TTree`；完整单位重构归 MR B3 |
| 24 | `TrackFinders/TruthBasedInitialParameterTool.{h,cxx}` | `ebadaa49` & `92edaf0d` **0 diff**（已彻底清理） | `43dc6000` 原始 | `!529` 继承 `!521` 的 **6 行无用 `#include` + 1 空行**（0 逻辑） | **Conflicting**（`!529` 死 diff） | 在 MR A 增量提交中回退这 2 个文件的垃圾 include，实现相对 `master` 0 diff |
| 25 | `FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx` | `92edaf0d` Option A 物理 FASER 持久化 + 修 `FitQualityOnSurface` 泄漏（残留 L140 `nMeasurements()-5` 下溢） | `43dc6000` 含内存泄漏与下溢 | **`!529` 未修改**（持久化旋转系 `Trk::Track`，破坏 11+ 下游消费者） | **Missing from Upstream (`!529` gap)** | **MR A 必须补齐**（Option A + 修复 L140 `nMeasurements()-5` 无符号下溢 + 栈对象修泄漏） |
| 26 | `FaserActsVertexing/PointOfClosestApproachSearchTool.{h,cxx}` | `92edaf0d` 旋转适配 + 去 `mutable`/OOB/cov 修复 | `43dc6000` 含 MT/OOB/cov 越界 | **`!529` 未修改**（旋转下与 `!529` `NtupleDumper` 配合完全损坏） | **Missing from Upstream (`!529` gap)** | **MR A 必须补齐**（改调 `propagateToGeoModelZ`，0 行旋转代码 + 去 `mutable`/OOB 修复） |
| 27 | `Control/CalypsoConfiguration/python/AllConfigFlags.py` & `FaserActsGeometryConfigFlags.py` | `92edaf0d` 修 `_moduleExists`（去 `six`）并正式挂载 Flags | `43dc6000` 未挂载且用 `six` | **`!529` 未修改**（导致 `ActsGeometryConfig.py` 崩溃） | **Missing from Upstream (`!529` gap)** | **MR A 必须补齐**（正式注册 `TrackingGeometry.ActsGeometryRotation = False`） |
| 28 | `FaserActsKalmanFilter/python/TI12CKF2Config.py` & `CKF2Alignment.py` & `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` & `NtupleDumperConfig.py` | `92edaf0d` 同步旋转先验、CLI `--geometryRotation`、显式装配 `VertexingTool`、4-st merge kwargs 修复 | `43dc6000` 无旋转开关，含 4-st merge kwargs 缺陷 | **`!529` 均未修改**（`TI12` 缺旋转 `covPhi`；`faser_ntuple_maker.py` 在 `!529` 直接崩溃） | **Missing from Upstream (`!529` gap)** | MR A 同步 `TI12CKF2Config` 1 行 `sigma_phi`、`faser_ntuple_maker.py` `--rotateACTS` 与 `VertexingTool` 装配；4-st merge 修复拆入 MR B3 |
| 29 | `FaserActsKalmanFilter/src/TrackFitterFunction.{h,cxx}` & `ActsInterop/ActsInterop/Measurement.h` | `92edaf0d` 修 `!530` `z < -2000` 100% 漏排 IFT $\to$ `station==0`、修创新 $\chi^2$ `OutlierFinder`、修 `MeasurementCalibratorAdapter` 悬垂引用 UB | `!530` 引入 `z < -2000` 缺陷；`43dc6000` 含死 outlier 与 UB | **`!529` 未修改**（完整继承 3 项高危缺陷） | **Missing from Upstream (`!529` gap)** | `Measurement.h` 1 行 UB 修复进 MR A（保障 ASan/UBSan）；`station==0` 与创新 $\chi^2$ 进高优独立 **MR B1** |
| 30 | `FaserActsGeometry/src/FaserActsWriteTrackingGeometry.cxx` & `ConfigNew.py`（`!531`） | `92edaf0d` 未涉及（合入晚于 `dbe925de`） | `43dc6000` (`!531`) 新增 | `!529` 未适配 -> 因 `ActsGeometryConfig.py` `RuntimeError` **崩溃** | **Missing from Upstream (`!529` gap)** | 修复 #13/#27 后 `!531` 需 **0 行改动** 即可支持 `--rotateACTS`（`MaterialJsonWriterTool` 空 `gctx` 独立归 MR C） |
| 31 | `FaserActsGeometry/src/FaserActsMaterialMapping.{h,cxx}`, `FaserActsMaterialTrackWriterSvc.{h,cxx}`, `FaserActsExtrapolationAlg.cxx`, `FaserActsMaterialJsonWriterTool.cxx` | `92edaf0d` 适配了 Mapping & TrackWriterSvc（留 Round 3 `z_ini=-4000` 与写盘错误缺陷）；后两文件未改 | `43dc6000` 均未旋转 | **`!529` 均未修改**（无法在 `!529` 重生成材料图） | **Missing from Upstream (`!529` gap)** | `FaserActsExtrapolationAlg.cxx`（~12 行）可入 MR A 或 MR D；材料映射与导出链全套修复归 **MR C** |
| 32 | 其余仅在 `92edaf0d` 的独立模块与测试（`CircleFit.cxx`, `LinearFit.h`, `FaserActsTrackTransport.h`, `KalmanFitterHelpers.h`, `TruthPDGHelpers.h`, `TruthExtrapolationHelpers.h`, `NtupleTrackIndexing.h`, `OverlayRDOAlg/SelectRDOAlg`, `RootAlignmentDerivativesWriterTool`, 2.27 MB `.json.gz`, `RotatedMaterialMap.py`, `FaserJsonMaterialDecorator`, 16 个测试文件） | `92edaf0d` 打包在同一分支（+17,000+ 行） | `43dc6000` 无 | `!529` 无 | **Missing from Upstream**（但多为独立于旋转的功能/重构/过度测试） | 严格按 §4 分流：MR B1/B2/B3（独立 bugfix）、MR C（材料体系）、MR D（可选调优）、Drop（冗余封装与膨胀测试） |

---

## 3. Pawan `!533`/`!529` 机制 vs Xing `92edaf0d` 核心模块逐项深评

### 3.1 `FaserActsGeometryContext::transformation()` & `beamAxis()` vs `FaserActsFrameTransforms.h`
- **数学一致性**：两者的旋转矩阵逐元素完全相同，均为 $R_y(+\pi/2)$（$\det = +1$，$(x_F, y_F, z_F) \mapsto (z_F, y_F, -x_F)$）。
- **设计对比**：`!533` 通过 `gctx.transformation()`（未旋转返回 `Identity`，旋转返回 $R_y(+\pi/2)$）与 `gctx.beamAxis()`（`binX`/`binZ`）消除了几何构建中绝大多数 `if (geometryRotation)` 分支；而 `92edaf0d` 的 481 行 `FaserActsFrameTransforms.h` 带有 18 个显式 `bool rotated` 包装函数，与 `!533` 风格冲突。
- **关键保留与化简**：
  - 平面构造可完全无分支化：`PlaneSurface(gctx, *unrotPlane, fgctx.transformation())` 已验证精确至 `1e-14`，连 `!529` 中 Saimeng 手写的 `if (geometryRotation)` 平面构造块也可删去。
  - `92edaf0d` 中真正不可替代的数学内核仅有 **5×5 边界协方差雅可比**（`athenaCurvilinearBasis` + 精确归一化 $SO(2)$ 视差旋转 $J_{\text{ang}}$ + $J_{\text{loc}}$），且可直接泛化为接收 `const Acts::Transform3& geomodelToActs`（零 `bool rotated` 参数、仅 ~85 行 `CurvilinearCovarianceTransforms.h`），无缝对接 Pawan 的通用变换愿景。

### 3.2 `FaserActsLayerBuilder` & `FaserActsAlignmentStore`
- **疑点已证伪**：Phase A 曾怀疑 `!533` `FaserActsLayerBuilder.cxx:84`（`volumeConfig.position = surfacecfg.position`）取消横向归零会引入偏移。Area 1 源码证明 `buildLayers:229` 本身由 `trafo * (0, 0, layerZ)` 构造 `surfacecfg.position`，横向恒为精确 `0.0`，因此与 `92edaf0d` **逐位数学等价**。
- **真实差异**：`92edaf0d` 另修了 2 项 `master`/`!529` 均存在的独立几何缺陷（重合闪烁体 200 条重叠告警、`CONDBR3 + OFLCOND-FASER-06` Run 15000 IFT 对齐 `2.43 mm` 超出 `±2 mm` 层厚），另审计发现 L111 Veto 子体 Y 半长误用 `getXHalfLength()`——三者均与旋转正交，拆入 MR C。
- **`FaserActsAlignmentStore`**：`!533` 保持其无状态并向 `storeTransform(gas, geomodelToActs)` 显式传参，既消除了 Saimeng 的 `static thread_local` UB，又彻底避免了 `92edaf0d` 与 `!534`（Athena 25）在 `FaserActsAlignmentStore.cxx` 上的冲突。**完全采用 `!533`**。

### 3.3 `FASERMagneticFieldWrapper`
- `!533` 改用 `const Acts::Transform3 m_geomodelToActsTransform`，位置逆变换与梯度双侧变换 $R G R^{-1}$ 均数学精确，但实查 `da076044:69,96,98` 存在 3 处真实缺陷：
  1. `m_geomodelToActsTransform * geomodelBFieldVector` 对自由磁场矢量误用仿射乘（应为 `.linear() *`，若将来带平移即算错磁场）；
  2. L98 `actsBField = actsBField *= m_bFieldUnit;` 冗余赋值笔误；
  3. 缺少 `m_faserField == nullptr` 与 `allFinite()` 防护。
- **结论**：保留 `!533` 接口，叠加 ~8 行修复。

### 3.4 `ActsGeometryConfig.py`、`--rotateACTS` 与 `!531` 兼容性
- `!533` 在 `faser_reco.py` 动态 `addFlag("TrackingGeometry.ActsGeometryRotation", ...)` 却在 `ActsGeometryConfig.py:22` 对缺失该 flag 直接 `raise RuntimeError`。实测核验确认这直接破坏 `faser_ntuple_maker.py`、`FaserActsExtrapolationAlg.py` 及 `!531` 刚合入 `master` 的 `FaserActsWriteTrackingGeometryConfigNew.py`。
- **结论**：完全采用 Pawan 的命名（CLI `--rotateACTS`、ConfigFlag `TrackingGeometry.ActsGeometryRotation`，默认 `False`），在 `FaserActsGeometryConfigFlags.py`（~12 行）正式注册并由 `AllConfigFlags.py` 挂载，删除 `ActsGeometryConfig.py` 的 `RuntimeError`；核验证明修复后 **`!531` 需 0 行改动即可完全兼容 `--rotateACTS`**。

### 3.5 材料图：`!529` 缺失 vs `92edaf0d` 1,350 行/2.27 MB 体系 vs ~48 行内存变换
- `!529` 在 `--rotateACTS` 下直接加载未旋转 CVMFS `material-maps-alma9.json`，ACTS 把 $z_F \in [-1885, +2452]\text{ mm}$ 当作横向 `binX`（$\pm 122.88\text{ mm}$），实测使 `110051` 低动量左尾从 **`10.543%` 恶化至 `34.151%`**（Good95 效率 `-4.018 pp`）。
- `92edaf0d` 的仓库内置 `2.27 MB` `.json.gz` + `RotatedMaterialMap.py`（570 行）+ `FaserJsonMaterialDecorator`（560 行）不仅遭 Pawan 反对，且 Round 3 实证其漏检横向 Y 偏移 `-30 mm`（离轴 $X/X_0$ 偏差 `-44.2%/+54.4%`）与重复 `binX` 轴。
- **CVMFS ACTS `v32.0.2` 头文件实证的最优解**：`Acts::MaterialMapJsonConverter::jsonToMaterialMaps` + `Acts::BinUtility(geomodelToActs) += bsm->binUtility()` 仅需 **~48 行 `TransformingJsonMaterialDecorator`**（放于 `FaserActsTrackingGeometrySvc.cxx`），0 新文件、0 二进制文件，精确满足 $T_A^{-1} p_A \equiv T_F^{-1} p_F$（S06 实测闭合至 `4.69e-13 mm`），同时覆盖极坐标 `(binPhi, binR)` 偶极面、偏轴 Trigger 面、未旋转误传旋转图/转置图 $R^T$ 与非空 `Volumes` fail-fast 保护，并对 `FASERNU-05` 命中面 `< 9` 打印明确告警。完整 24-surface 重生成与跨纪元布局安全装饰器独立归入 MR C。

### 3.6 `CreateTrkTrackTool`、`IFaserActsExtrapolationTool`、POCA 与 `NtupleDumperAlg`
- `!529` 未改动 `CreateTrkTrackTool.cxx` 与 `PointOfClosestApproachSearchTool.{h,cxx}`，导致：(1) 持久化旋转系 `Trk::Track` 静默破坏全仓库 **11+ 个 `TrackCollection` 下游消费者**（含 `!531` 新增的 `AlignmentTrackFinderAlg`）；(2) POCA 顶点完全损坏；(3) `NtupleDumperAlg.cxx:2091–2156` 的 `FASERNU-05` `m_usePixelPreshower` 留为 `// TODO`；(4) `NtupleDumperAlg.cxx` 仍被迫承载 424 行旋转耦合 diff。
- `92edaf0d` 已实现 Option A（`CreateTrkTrackTool` 输出物理 FASER `Trk::CurvilinearParameters`），但因 `NtupleDumperAlg` 仍手动构造 ACTS `BoundTrackParameters`/`PlaneSurface` 并混入 `LegacyRotatedTrackInput` 与 `NtupleTrackIndexing`，导致 `NtupleDumperAlg.cxx` diff 仍高达 536 行，且 `CreateTrkTrackTool.cxx:140` 残留 `track.nMeasurements() - 5` 无符号下溢（Round 3 High #2）。
- **收敛方案**：在 `IFaserActsExtrapolationTool.h` 新增零新 CMake 依赖的 `GeoModelExtrapolationState` + `propagateToGeoModelPlane/Z`（不触动现有供 3 个内部 writers 使用的 ACTS 重载），配合 `CreateTrkTrackTool` Option A（+2 行修复下溢与 `master:66` `new FitQualityOnSurface` 泄漏），使 **`NtupleDumperAlg.cxx` 与 POCA 彻底零感知 `geometryRotation`**，`NtupleDumperAlg.cxx` 缩减至 `+42/-68`（净删 26 行）且一次性修好 `FASERNU-05` PixelPreshower、4-st `VetoNu` 与 POCA！

### 3.7 `KalmanFitterTool` 与 `CKF2Config.py` 与 `TruthBasedInitialParameterTool`
- **`KalmanFitterTool.cxx`**：`!529` 存在内部矛盾（`fit()` 读旋转 `position().x()-10`，而 `getUnbiasedResidualImpl` 完全未旋转），且继承了 `master` 双重 `10×` 仅对角膨胀与 `!530` `z < -2000`（100% 漏排 `-1860.15 mm` IFT）缺陷。在 MR A 中用 `PlaneSurface(gctx, *unrot, trafo)` 适配 `fit()` 与 `getUnbiasedResidualImpl` 并加入 4 行逆投影 $J_{\text{loc}}^T = [u_{p,F}, v_{p,F}]^T [U_F, V_F]$（保证不含 `FaserActsTrackTransport.h` 时未旋转 `J^{C->p} J^{p->C} == I_5` 零漂移）；双重对角膨胀、6×6 输运、native `TrackProxy` refit 与 `!530` IFT 修复拆入高优 **MR B1**。
- **`CKF2Config.py`**：`!529` 保留 `covPhi = 0.1089`（比旋转系 `IQR68 = 29.2 μrad` 宽 `1,132×`）致 16 mm 双径迹 `-20.9/-27.2 pp` 塌陷，且硬编码 `writeMeasurements = True`。经 Stage 09 实测与弦角偏置耦合证明：在 MR A 不含 `UseLocalTangent` 时，**零调优赤道各向同性 `sigma_phi = sigma_theta = 2.9e-4`（`covPhi = 8.41e-6`，1 行无魔法常数）** 已捕获 **99%** 双径迹收益（`69.65% -> 94.30%`）且比 `1.0e-4` 对 $20\text{--}30\text{ GeV}$ 低动量弦角更安全（$0.98\sigma_{\text{eff}}$ vs $2.85\sigma_{\text{eff}}$）；`sigma_phi = 1.0e-4` 应与 `UseLocalTangent` + `B_eff` 成对放入 **MR D**；`covLoc0/1` 2 行对调笔误拆入 **MR B1**。
- **`TruthBasedInitialParameterTool.{h,cxx}`**：`!529` 仅残留 Saimeng `!521` 的 6 行无用 `#include`（0 逻辑），直接清理还原至 `master`（0 diff）。

---

## 4. 精确架构收敛清单（采纳 / 增量修复 / 废弃）

### 4.1 原样采纳自 `!529` / `!533`（Exact-Prefix Stacking：保留 Commits 1–6 `4af9b1df..da076044`）
1. 完整保留 Saimeng、Pawan、Andrea 的 6 个线性 commit（基于 `43dc6000`），100% 尊重上游作者署名，既可向 `!529` 提交极小增量，又可在 `!529` 先合入 `master` 后自动零冲突折叠。
2. 完整采用 `FaserActsGeometryContext::transformation()`、`beamAxis()`、`IFaserActsTrackingGeometrySvc::geometryRotation()`、无状态 `FaserActsAlignmentStore`、显式传参 `FaserActsDetectorElement`、CLI `--rotateACTS`、Flag 名 `TrackingGeometry.ActsGeometryRotation`（默认 `False`）与 Andrea 的双配置几何边界 CTest。

### 4.2 在 `!529` 之上精准叠加的修复（MR A 的 `C7..C10`，默认 OFF 保证 0 物理漂移）
1. **配置与几何安全**：正式注册 `TrackingGeometry.ActsGeometryRotation = False` 并移除 `ActsGeometryConfig.py` `RuntimeError`（自动兼容 `!531` 与 `faser_ntuple_maker.py`）；修复 `FASERMagneticFieldWrapper` `.linear() * B`、笔误与 null/`allFinite()`；加入 ~48 行 `TransformingJsonMaterialDecorator` 内存旋转 CVMFS 材料图；补齐 `FaserActsTrackingGeometryTool` 无效 handle 保护与 `faser_reco.py:211` `{args.cond}`。
2. **持久化与外推边界**：新增 ~85 行通用 $SO(3)$ `CurvilinearCovarianceTransforms.h`（无 `bool rotated`）；`CreateTrkTrackTool` 实现 Option A（+修复 `nMeasurements()-5` 无符号下溢与 `FitQualityOnSurface` 堆泄漏）；`IFaserActsExtrapolationTool` 新增 `propagateToGeoModelPlane/Z`（+修复 `loopProtection` 与 `Constant` 场 `* 1_T`/旋转）；`NtupleDumperAlg` 与 `PointOfClosestApproachSearchTool` 切换至该外观接口（0 行旋转逻辑，一次性修好 `FASERNU-05` PixelPreshower、4-st `VetoNu` 与 POCA）；`FaserActsExtrapolationAlg` 12 行旋转适配。
3. **CKF/Refit 与安全兜底**：`CKF2Config.py` / `TI12CKF2Config.py` 1 行赤道 `sigma_phi = sigma_theta`（并回退 `!529` `writeMeasurements=True`）；`KalmanFitterTool` 适配 Option A（含 $J_{\text{loc}}^T$ 逆投影）与 `getUnbiasedResidualImpl` 旋转；`FaserActsKalmanFilterAlg` 5 行旋转 fail-fast；`Measurement.h` 1 行值语义 UB 修复与 `RootTrajectoryStatesWriterTool` 2 行 `rMax_fit[eSize]`/双 `TTree` 热修；回退 `TruthBasedInitialParameterTool` 死 diff；新增 ~450–650 行聚焦回归测试（含旋转重建与 Ntuple/POCA roundtrip）。

### 4.3 从 `92edaf0d` 中明确剥离或丢弃的内容
- **彻底丢弃（Drop）**：481 行 `FaserActsFrameTransforms.h`（由 `transformation()` + 85 行 `CurvilinearCovarianceTransforms.h` 替代）、`2.27 MB` `material-maps-alma9-rotated-rowmajor.json.gz`、`RotatedMaterialMap.py`、`LegacyRotatedTrackInput` / `--legacyRotatedTrackInput`、`TrackingPreset` 抽象层、`ExternalInterfaceConsumer_test.cxx`、以及 ~9,000 行冗长 AI 风格测试与长篇文档。
- **剥离至独立微型 MR（零污染 MR A）**：
  - **MR B1**（Fitter/Outlier/`!530` IFT `station==0`/单次整矩阵 `cov*=10` + `FaserActsTrackTransport.h` + native `TrackProxy` refit + `covLoc0/1` 2 行笔误）；
  - **MR B2**（Seeding MT 去静态崩溃、`CircleFit` 2-pass/20 TeV fallback、去重死循环、正定协方差检查、Round 3 `CKF2` `MinNumberMeasurements`/`NaN` sort 修复、`OverlayRDO` 空指针保护）；
  - **MR B3**（`TruthPDGHelpers` + 诊断 writers 实数据崩溃/单位/对齐导数 Round 3 `save=true` 修复 + `faser_ntuple_maker.py` 4-st merge CLI 修复 + 可选 `NtupleTrackIndexing`）；
  - **MR C**（材料映射/导出链旋转化、Round 3 `z_ini=-4000` 与写盘错误修复、重合闪烁体/IFT 包络修复、修复横向 Y 漏洞后的 `FASERNU-05` 跨纪元装饰器与 CVMFS 24-surface 新图建议）；
  - **MR D**（可选调优：`UseLocalTangent` + `sigma_phi=1.0e-4` + `SeedBFieldTesla=0.473662 T` + `IsolateCandidateSmoothing`）；
  - **外围独立热修 B4/B5**（`SegmentFitAlg` 3 处 `static` MT 竞争；`MergeTracksAlg` `BUG-M2..M5`）。
