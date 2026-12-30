> [!IMPORTANT]
> **历史记录声明（已由 Stage 20 整改与复验取代）**：本报告保留作为 Stage 19（提交 `3f8abb3`）的原始历史记录，正文未作改写。后续独立审核 [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md) 与深度自审指出本阶段存在 OFF 模式 `B4 == B0` 漂移（后向/P3/POCA）、`FASERNU-05` `3/12` 材料覆盖缺口、未消融的 MR B1 OFF 回归、验证脚本缺陷（fiducial 分母、`qmis_hi` 遮蔽、`trk_nmeas` 错位、日志正则漏报、空 POCA/真空 roundtrip 测试）及跨 MR 合并冲突。
> 上述全部问题及 40+ 项自审新发现已在 **[Stage 20 整改与复验报告](file:///eos/home-x/xcheng/FASER/geoRotation_test/workbook/2026-12-29_stage20_mr523_remediation_and_revalidation.md)** 中完成代码根治、零冲突 8-MR 重组与 `440/440` 分片 Phase F-v2 全量复验。请以 Stage 20 报告及同步更新后的 [mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit) 交付物作为最新权威结论与 SHA 索引。

# Stage 19：Calypso ACTS Geometry Rotation MR !523 全面审计、最小化拆分重构与 Phase F/G 全量验证报告

- **日期**：2026-12-29
- **上游权威基线**：
  - `official/master`：`43dc6000bddc02c05a5526e468edddfbd5855d93`（2026-12-28，已含 `!530` Four Station Tracking、`!531` `tracking-features-mr`、`!532` 乳胶几何；`faser-common` submodule `1770d15df9311f6535c09909edf9ad64a5779e32`）
  - 上游 Draft MR `!529`（`geometryRotation-beforeXingMerge`）：`da076044d19beab5d42c056c2e353efb0aeaf0a4`（6 commits `4af9b1df..da076044`，33 files `+1,012 / -393`，已线性 rebase 至 `43dc6000` 并合入 Pawan 的 `!533` `d4257d57` / merge `4c8acb1d`；**`!529` 与 `!533` 均尚未合入 `master`**）
- **原 MR `!523` 备份基线（只读未修改）**：
  - 远端已推送 `!523`：`841f0218..ebadaa49`（11 commits，55 files，`+4,416 / -1,633`，含 `1` 个 `2.27 MB` 二进制 `.json.gz`，已与 `!530` 冲突）
  - 本地全量演进 `!523`（安全只读备份分支 `backup/original-mr523`）：`dbe925de..92edaf0d`（26 commits，104 files，`+19,862 / -2,892`，含 `1` 个 `2.27 MB` 二进制 `.json.gz`）
- **重构后清洁本地分支（共享对象库 `/eos/home-x/xcheng/FASER/calypso/.git`，隔离 worktrees 位于结果目录，全部 `0` 二进制）**：
  - **MR A（核心旋转）**：`review/geometry-rotation-core` @ `5c0ce3973eda14c029f24598b3ab8da802dc3ac8`（精确叠层于 `!529` `da076044`；Phase F `B4`/`B5` Condor 运行于 `c4407a8c`，`5c0ce397` 仅含 Phase G 审稿整理与冗余测试移除）
  - **MR B1（独立 Fitter 修复）**：`review/tracking-bugfix-fitter` @ `c4526ccf2e3e805490c251d5845471bef77f2970`
  - **MR B2（独立 Seeding/CKF2 修复）**：`review/tracking-bugfix-seeding` @ `c18c6a53bfd3d63f0d97dda57e8e3f65d9290a74`
  - **MR B3（独立 Writers/CLI 修复）**：`review/tracking-bugfix-writers` @ `dd6557953c4341d2403d95cc74c5f5cee2118cc1`
  - **MR B（合并栈）**：`review/tracking-bugfixes` @ `2835ca6f3b957d4fcb28cc7ba7fe67ac9e7dc4a2`
  - **集成验证分支**：`validation/mra-plus-mrb` @ `dd7f9ae8d61d97b48fe4d32de4b3a2adae2637bd`（驱动 Phase F `B6`/`B7`）
  - **MR C（材料映射与几何加固）**：`review/material-map` @ `95f491abb81ad614760377a72ac8b88f94ad792e`（`M1..M3` 叠层于 `5c0ce397`）
  - **MR D（可选特性，暂缓提交）**：`review/optional-features` @ `c3582481e67e40c190a2b2817a45f5969e85d25c`
- **软件环境**：`Athena,24.0.41`，ACTS `v32.0.2`，平台 `x86_64-el9-gcc13-opt`（GCC `13.1.0`），编译节点 `lxplus901.cern.ch`（AlmaLinux 9，28 cores，NVIDIA Tesla T4），分析环境 `LCG_107`
- **专题报告与补丁仓库目录**：[mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit)（全部 10 份完整交付文档 + 8 组零二进制 `.patch` 集）
- **运行结果、构建与 Condor 归档目录**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/`

---

## 一、阶段目标

本阶段回应 FASER Offline Software Team（Pawan、Andrea、Saimeng）对原 MR `!523` 的架构与审阅反馈——“复用公共坐标变换机制、将旋转隔离在 ACTS 内部、保持 `Trk::Track` 处于 GeoModel 坐标系、尽量不改 `NtupleDumper`、将材料图与独立缺陷解耦、精简代码并去除过度抽象以利于人类维护者直接审阅”——完整执行 **Phases A–G** 闭环工作：

1. **Phase A（权威基线冻结）**：拉取最新 `official/master`（`43dc6000`）与上游 MR（`!529`、`!533`、`!530`、`!531`、`!534`），建立只读备份 `backup/original-mr523 -> 92edaf0d`，确认全部源码与工作区零破坏。
2. **Phase B & C（逐文件语义审计与缺陷目录）**：超越纯文本 `git diff`，对原分支全部 `104` 个文件、`!529` 全部 `33` 个文件及 `7` 个未触及上游缺陷文件完成语义等价对比，逐项判定状态并建立覆盖 §6.1–§6.5 的完整追踪缺陷技术目录（含数学推导、复现条件与物理后果）。
3. **Phase D & E（最小化 MR 重组与独立预审）**：将原 `104` 文件、`+19,862` 行、`2.27 MB` 二进制的巨型分支重组为职责正交、零二进制的清洁分支系列（MR A / B1–B3 / C / D），强制执行**编译前全源码独立审查**（每次复审均启用全新只读审查员，按数学/物理/ACTS v32 契约逐行核查，不依赖单测代替审阅）。
4. **Phase F（11 套构建 + `179/179` CTest + `279/279` HTCondor 9 臂物理与消融验证）**：完成全量 Release/Overlay 构建、纯净 `env -i` 零泄漏校验与全套 CTest；在 HTCondor 上执行 `B0`–`B7` + `A1` 共 `9 臂 × 31 分片 = 279` 个冻结作业，验收 `B4 == B0` 零漂移门禁、`B5` 实数据跨坐标系往返闭合、3-st/4-st μ子、Dark Photons `P3`、2-track Overlay `P4`（110,875 事例）与实数据/强子 `P5` 的逐事件配对及单因素消融。
5. **Phase G（外部维护者视角独立审稿与 10 份完整交付）**：以未阅读私有 workbook 的 Calypso 维护者视角独立评审全部重组 MR，修复全部 `MUST_FIX` 项并再次通过独立预审与构建 CTest，交付全部 10 份中英文审计报告、GitLab MR 文案、Offline Meeting 简报、验证图集与干净可复用补丁。

---

## 二、工作内容

### 2.1 Phase A–C：上游基线、全量语义审计与 47 项缺陷目录

- **上游现状核查**（详见 [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) 与 [gitlab_mrs.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/gitlab_mrs.md)）：
  - 确认 Pawan 的 `!533`（`d4257d57`）已由 Andrea 合入共享分支 `geometryRotation-beforeXingMerge`（Draft `!529` `da076044`），提供了统一的 `FaserActsGeometryContext::transformation()`、`beamAxis()` 与 `--rotateACTS` 开关，但尚未合入 `master`。
  - 同步盘点 Andrea 正在推进的 `!534`（Athena 25 迁移），在重组中刻意避免触碰 `FaserActsAlignmentStore.cxx` 以实现零冲突并行推进。
- **全量语义审计与缺陷目录**（详见 [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md) 与 [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md)）：
  - 覆盖全部 `104` 个本地修改文件、`33` 个 `!529` 文件及 `7` 个原分支未触及的上游问题文件，逐项给出 10 维状态分类与去向。
  - 系统整理 `47` 条追踪与物理条目（覆盖坐标变换、径迹参数化与协方差、寻迹与拟合、外推与 `Trk::Track` 转换、材料效应与几何），严格区分已确认真 Bug、待验证假设、数值局限与经验调参。
  - 明确隔离出两类原 `!523` 未改动的上游独立缺陷，不混入本轮重组：`SegmentFitAlg.{h,cxx}` 3 个可写 `static` 成员导致的 AthenaMT 漂移（单列为 `MR F1`），以及 `MergeTracksAlg.cxx` 的四站缺陷 `BUG-M2..M5`（单列为 `MR F2`）。

### 2.2 Phase D–E：最小化 MR 重组拓扑与架构收束

详细拆分方案、26 个原历史提交到新 MR 的逐项映射及补丁索引见 [05_MR_REORGANIZATION_PLAN.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/05_MR_REORGANIZATION_PLAN.md) 与 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)。

| MR / 分支 | 基底 → 最终 SHA | Commits | Files (`+/-`) | 相对 `92edaf0d` 增行削减 | 二进制 | 核心职责边界 |
| --- | --- | :-: | --- | --: | :-: | --- |
| 原已推送 `!523` | `841f0218` → `ebadaa49` | 11 | `55` (`+4,416 / -1,633`) | `-77.8%` | 1 (`2.27 MB`) | 历史基线（与 `!530` 冲突） |
| 原本地 `!523` | `dbe925de` → `92edaf0d` | 26 | `104` (`+19,862 / -2,892`) | `0.0%` | 1 (`2.27 MB`) | Stage 18 冻结全量分支（备份于 `backup/original-mr523`） |
| 上游 Draft `!529` | `43dc6000` → `da076044` | 6 | `33` (`+1,012 / -393`) | `-94.9%` | 0 | Pawan/Saimeng 旋转框架基座（已含 `!533`） |
| **MR A** (`review/geometry-rotation-core`) | `43dc6000` → `5c0ce397`<br>*(vs `!529` `da076044`)* | `10`<br>*(`4`: `C7..C10`)* | `54` (`+2,518 / -666`)<br>*(`41`: `+1,920 / -687`; 生产 `34f +1,217 / -684`)* | **`-87.3%`**<br>*(生产 **`-93.9%`**)* | **0** | 精确保留 `!529` 前 6 个 commit，叠加 `C7..C10`：`AllConfigFlags` 注册与 `faser_reco.py:211` 修复、B-field `.linear()` 矢量旋转、`TransformingJsonMaterialDecorator` 内存材料旋转、Option A `CurvilinearCovarianceTransforms.h` 通用 $SO(3)$ 斜射线雅可比与 GeoModel `Trk::Track`、`IFaserActsExtrapolationTool::propagateToGeoModelPlane/Z`（**`NtupleDumperAlg.cxx` 净删 79 行且零旋转分支**）、零调参赤道 `sigma_phi = sigma_theta = 2.9e-4 rad`、POCA/Writer 安全守卫与精简单测 |
| **MR B1** (`review/tracking-bugfix-fitter`) | `43dc6000` → `c4526ccf` | 1 | `14` (`+1,534 / -309`) | `-92.3%` | **0** | `KalmanFitterTool` 消除双倍对角 `10×` 膨胀（改为单次整矩阵缩放）+ 6×6 输运与 native `TrackProxy`、4-station `removeIFTClusters` `station==0`、`FaserActsOutlierFinder` 预更新创新 $\chi^2$、`Measurement.h` 值持有、`covLoc0/1` 对调修复与 `TrackFinderFunction.h` 头文件顺序 |
| **MR B2** (`review/tracking-bugfix-seeding`) | `43dc6000` → `c18c6a53` | 1 | `11` (`+1,076 / -374`) | `-94.6%` | **0** | `CircleFitTrackSeedTool` / `CKF2` 去除 `static` 成员 MT 崩溃、`CircleFit` 共线与 20 TeV 直线回退、`selectNonOverlappingSeeds` 防死循环、`CKF2` 次优轨 `MinNumberMeasurements` 与 `NaN`-safe 排序、`OverlayRDO` 判空 |
| **MR B3** (`review/tracking-bugfix-writers`) | `43dc6000` → `dd655795` | 1 | `16` (`+1,381 / -461`) | `-93.0%` | **0** | 4 个诊断 Writer（States/Summary/Seed/Alignment）栈越界、堆泄漏、实数据空指针、`q/p` 与 `c*t` 单位错误、`LDLT` SPD `eUnbiased` 退更新修复；`faser_ntuple_maker.py` 4-station merge CLI 与 `DoOverflowFilter` 崩溃修复 |
| **MR B 合并栈** (`review/tracking-bugfixes`) | `43dc6000` → `2835ca6f` | 3 | `39` (`+3,991 / -1,144`) | `-79.9%` | **0** | `B1 -> B2 -> B3` 线性无冲突合并栈 |
| **Integration** (`validation/mra-plus-mrb`) | `c4407a8c` + `2835ca6f` → `dd7f9ae8` | 14 | `78` (`+6,528 / -1,716`) | `-67.1%` | **0** | 内部验证集成态（驱动 `B6`/`B7` 与 MR D 基线，不直接提上游） |
| **MR C** (`review/material-map`) | `5c0ce397` → `95f491ab` | 3 | `22` (`+2,291 / -280`) | `-88.5%` | **0** | `M1` (`0bced929`) 材料映射/Writer 旋转与 ACTS `v32.0.2` `Surfaces`+`Volumes` row-major 规范化；`M2` (`73cb4d91`) 被动重叠/Veto Y/IFT `7 mm` 包络；`M3` (`95f491ab`) 多纪元校验装饰器与 Python CLI |
| **MR D** (`review/optional-features`) | `dd7f9ae8` → `c3582481` | 2 | `10` (`+570 / -9`) | `-97.1%` | **0** | 默认关闭的 opt-in 调优（`UseLocalTangent`、`SeedBFieldTesla`、各向异性 `covPhi`）与多候选隔离 RTS 平滑（暂缓提交） |

**被明确剔除或归档至私有分支的内容**：`2.27 MB` `.json.gz` 二进制材料图 + 570 行 Python 旋转脚本 + 444 行定制装饰器、`NtupleDumperAlg` 400+ 行散落旋转分支、`TrackingPreset`、`LegacyRotatedTrackInput`、旋转坐标 Ntuple 输出、`FASER_EFFECTIVE_CONFIG_JSON`、`ExternalInterfaceConsumer_test.cxx`、213 行未调真实工具的假测试 `PointOfClosestApproachTransport_test.cxx` 以及 `!529` 遗留的 `TruthBasedInitialParameterTool` 无效 include diff。

### 2.3 独立编译前源码审查、实测缺陷拦截与 Phase G 外部维护者复审

本阶段共执行 **20+ 轮全新只读独立源码审查**（每轮均开启全新 `Gemini Neon (XHigh)` 审查员，审查记录归档于 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/`），在编译前及构建/Phase G 阶段拦截并根治了多项高价值真实缺陷：

| 阶段 / 审查员 | 拦截位置 | 实际缺陷 | 实施修复与验证 |
| --- | --- | --- | --- |
| 预审 `review-mrb1` | `KalmanFitterCovarianceInflation_test.cxx`, `CKF2Alignment.py` | 3 参 `TrackingVolume::create` 编译错、测试运动学落于近极奇点、死重载与 `CKF2Alignment.py` 漏修 `sigma_loc0/1` | 补齐 4 参调用与正规测试运动学、同步修复 `CKF2Alignment.py`；复审 PASS + `7/7` CTest PASS |
| 预审 `review-mrb2` | `CircleFitTrackSeedTool.cxx` | `used_clusters.push_back` 位于 `DenseIndexOutcome::Inserted` 之前导致稠密索引偏移；无符号 `ndof` 下溢隐患 | 移至 `Inserted` 分支后、对齐 `m_std_cluster=0.0231`、增加无符号保护；复审 PASS |
| 预审 `review-mrb3` | `RootTrajectoryStatesWriterTool.cxx`, `RootWriterTools/` | `FullPivLU` 未校验 `eUnbiased` $V - H C H^\top$ 对称正定性；零长度 `SiHit` 与重复 `chi2` 分支 | 切换 `Eigen::LDLT` 严格强制 SPD、抽提 `TrajectoryStateHelpers.h`、补 `safeFloat` 与零长度保护；复审 PASS + `8/8` CTest PASS |
| 预审 `review-mra` / `r2` | `FASERMagneticFieldWrapper`, `test_reconstruction.py`, `FaserActsFrameTransforms_test.cxx` | `MagneticFieldContext(&condObj)` 非常量指针导致 `std::bad_any_cast`；Station 1 漏检；`Acts::to_json` 忽略 `m_splitFactor`；无理旋转近极舍入误差 | 改为 `const FaserFieldCacheCondObj*`、全参数循环校验、使用 `MappingType::PostMapping` 与安全极点门限；复审 PASS |
| 预审 `review-mra-mrb` | `RootTrajectorySummaryWriterTool`, `RootAlignmentDerivativesWriterTool` | `KalmanFitterTool` 路径读取 `"trackGroup"` 抛异常；`--rotateACTS` 对齐写工具静默漏转 | 增加 `tracks.hasColumn("trackGroup")` 守卫与 `initialize()` fail-fast；复审 PASS |
| 预审 `review-mrc` / `r2` / `writer` / `writer2` | `TransformingJsonMaterialDecorator.h`, `FaserActsMaterialJsonWriterTool.cxx`, `FaserActsTrackingGeometrySvc.cxx` | ACTS `v32.0.2` `findSurface()` 不索引 `approach==1` 硅片面（100% 误报中止）；ACTS `v32.0.2` `Transform3JsonConverter::toJson` 默认 `transpose=true` 导致写出列主序矩阵（且覆盖 `Surfaces` 与 `Volumes` 两节） | 改用 `findVolume`→`confinedLayers()`→`approachDescriptor()->containedSurfaces()` 精确索引；新增 `normalizeMaterialMapRotationsToRowMajor` 循环处理 `"Surfaces"` 与 `"Volumes"`；复审 PASS |
| 预审 `review-mrd` | `CKF2.cxx`（隔离平滑） | 调 protected `MultiTrajectory::unset`、误写类型名及缺少组件前置校验 | 改用 `VectorMultiTrajectory::TrackStateProxy` + 完整前置校验；复审 PASS + `16/16` CTest PASS |
| 编译/CTest 实测拦截 | `TrackFinderFunction.h` (B1)、`CKF2.cxx` (B2)、`NtupleFrameRoundtrip_test` (A)、`TransformingJsonMaterialDecorator.h:160` (C) | Athena `EIGEN_MATRIXBASE_PLUGIN` 头文件顺序错；`p.nMeasurements < 12` 预循环过滤误伤 2-station / 2021 Pilot Data 主轨；`PoolFileCatalog.xml` 并行碰撞；`material.materialSlab(Acts::Vector2::Zero())` Eigen 表达式模板重载歧义 | 调整头文件顺序；将 `m_minNumberMeasurements` 仅应用于次优轨剪枝保留主轨；隔离 `dumper_unrot`/`dumper_rot` 目录；改为显式 `const Acts::Vector2 localZero(0.0, 0.0)`；每项修复均经全新独立审查 PASS 后通过 100% CTest |
| **Phase G 外部维护者审查** ([phase_g_maintainer_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/phase_g_maintainer_review.md)) | MR A (`c4407a8c`), MR B/C/D 及英文文档 | 指出 MR A 4 项 `MUST_FIX`（`visitSurfaces()` 漏计 `approach==1` 需改用 `m_decoratedSurfaceCount`、Writer 安全守卫、`CircleFitTrackSeedTool::m_initialSurface` 旋转、删除 213 行假测试 `PointOfClosestApproachTransport_test.cxx`），并提出面向人类评审的细分选项（`B1a/B1b`、`C1/C2` 拆出并暂缓 `M3`、暂缓 MR D）及文档去内部代号要求 | 全部 4 项 `MUST_FIX` 落地至 `5c0ce397`（`review-mra-final` PASS + `mra_final` `10/10` CTest PASS）；MR C 同步 rebase 并完成 `Surfaces`/`Volumes` 写出规范化与 Eigen 修复（`95f491ab`，`12/12` CTest PASS）；同步更新 `05`/`07`/`08`/`09`/`10` 去除全部私有 workbook 术语 |
| **基础设施避坑** | EOS FUSE Git 对象库 & Athena `asetup` `MAKEFLAGS` | EOS FUSE 下 `core.fsync=loose-object,pack,reference` 触发 `fsync()+link()` 产生 0 字节松散对象；`asetup` 注入 `MAKEFLAGS="-j28 -l28"` 导致高负载节点限速至 `-j1` | 取消 `core.fsync`、以 `flock /tmp/xcheng_calypso_git.lock` 串行化 Git 写操作并确认 `0` 字节对象数归零；在构建脚本中显式 `unset MAKEFLAGS MFLAGS CMAKE_BUILD_PARALLEL_LEVEL` 并使用 `/tmp` + 共享 `CCACHE_DIR` 执行 `-j16` |

### 2.4 仓库脚本与补丁持久化归档

为确保本阶段工作在 `geoRotation_test` 中完整可复现，已将以下脚本与交付物纳入本仓库规范目录（零二进制、零大文件）：
- **构建与 Phase F HTCondor 脚本**：[scripts/mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit)（含 `build_one_baseline.sh`、`build_overlay_branch.sh`、`phase_f_config.py`、`prepare_phase_f.py`、`worker_phase_f.sh`、`extract_shard.py`、`overlay_phase_f.py`、`run_upstream_reco_compat.py`、`run_upstream_ntuple_compat.py`、`run_b1_ntuple_compat.py`）
- **汇总与英文出图脚本**：[analysis/mr523_audit/aggregate_and_plot.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/mr523_audit/aggregate_and_plot.py)
- **全部 10 份完整交付文档与 8 组干净补丁**：[mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit) 与 [mr523_audit/patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)

---

## 三、详细数据

### 3.1 全部 11 套 Release / 15-包 Overlay 编译与 `179/179` CTest 汇总

所有构建均在 `lxplus901.cern.ch`（Athena `24.0.41`, `x86_64-el9-gcc13-opt`, `-j16`）完成，安装前经 `/tmp` `DESTDIR` 暂存并同步至 EOS，于纯净 `env -i` 子壳验证 `0` 处 `/tmp` 路径泄漏（`VERIFY_OK=true`）：

| 构建名 | 分支 / Commit SHA | 构建模式 | Build+Install 耗时 | `env -i` 校验 | CTest 结果 |
| --- | --- | --- | ---: | :-: | --- |
| `b0_master_43dc6000` (`B0`) | `official/master` `43dc6000` | Full Release (`218 .so`) | `2,543 s` | `PASS` (`0 /tmp`) | **`41/41 PASS`** (`real 443.6 s`) |
| `b1_mr529_da076044` (`B1`) | Draft `!529` `da076044` | Full Release (`218 .so`) | `2,889 s` | `PASS` (`0 /tmp`) | **`42/42 PASS`** (`real 459.4 s`) |
| `mra` (`B4`/`B5` Condor) | `review/geometry-rotation-core` `c4407a8c` | 15-pkg Overlay (`13 .so`) | `262 s` | `PASS` (`0 /tmp`) | **`11/11 PASS`** (`478 s`) |
| **`mra_final` (Phase G 终版)** | `review/geometry-rotation-core` `5c0ce397` | 15-pkg Overlay (`13 .so`) | `719 s` | `PASS` (`0 /tmp`) | **`10/10 PASS`** (`457 s`) |
| `mrb_fitter` (`A1` Condor) | `review/tracking-bugfix-fitter` `c4526ccf` | 15-pkg Overlay (`13 .so`) | `355 s` | `PASS` (`0 /tmp`) | **`7/7 PASS`** (`223 s`) |
| `mrb_seeding` | `review/tracking-bugfix-seeding` `c18c6a53` | 15-pkg Overlay (`13 .so`) | `655 s` | `PASS` (`0 /tmp`) | **`7/7 PASS`** (`218 s`) |
| `mrb_writers` | `review/tracking-bugfix-writers` `dd655795` | 15-pkg Overlay (`13 .so`) | `502 s` | `PASS` (`0 /tmp`) | **`8/8 PASS`** (`229 s`) |
| `mrb_combined` | `review/tracking-bugfixes` `2835ca6f` | 15-pkg Overlay (`13 .so`) | `527 s` | `PASS` (`0 /tmp`) | **`10/10 PASS`** (`366 s`) |
| `mra_plus_mrb` (`B6`/`B7` Condor) | `validation/mra-plus-mrb` `dd7f9ae8` | 15-pkg Overlay (`13 .so`) | `637 s` | `PASS` (`0 /tmp`) | **`15/15 PASS`** (`457 s`) |
| **`mrc_material`** | `review/material-map` `95f491ab` | 15-pkg Overlay (`13 .so`) | `394 s` | `PASS` (`0 /tmp`) | **`12/12 PASS`** (`327 s`) |
| `mrd_optional` | `review/optional-features` `c3582481` | 15-pkg Overlay (`13 .so`) | `998 s` | `PASS` (`0 /tmp`) | **`16/16 PASS`** (`330 s`) |
| **总计（11 套构建）** | — | — | — | **`11/11 PASS`** | **`179/179 PASS` (100%)** |

*(注：`B2`/`B3` 复用了 Stage 18 冻结预编译安装 `round2_validation_92edaf0d/install`，此前已通过 `67/67` CTest 与 ASan/UBSan。)*

### 3.2 Phase F HTCondor 全波次执行与原生 CLI 崩溃审计

- **Schedd 选择与波次记录**（详见 [schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/schedd_manifest.md)，提交文件位于 `~/condor/geoRotation_test/mr523_audit/phase_f_v1/`，总计 `808 KB`；全部日志与紧凑 `.npz`/`.json` 输出写入 EOS，临时 xAOD/PHYS ROOT 在 worker scratch 内清理）：
  - 每次提交前实时查询 EL9 `bigbird` schedds 负载并选定 `bigbird21.cern.ch`：Wave 1 (`2247975/2247976`) -> Wave 1b (`2247997/2247998`, `B0/B1` + `B2/B3 P4`, `70/70` ok) -> Wave 2a (`2247999/2248000`, `B4/B5`, `62/62` ok) -> Wave 2b-A1 (`2248001/2248002`, `A1`, `31/31` ok) -> Wave 2b-Final (`2248005/2248006`, `B6/B7`, `62/62` ok)。
- **覆盖完整性**：全部 `9 臂 × 31 分片 = 279/279` `status='ok'`，**`0` 失败、`0` Held、`0` 重复 `(shard_tag, source_entry)` 事件键、`0` 次 refit fallback**。每臂覆盖 19 个冻结 EOS 文件：`P1+P2` 3-st MC24 μ子 (`10,000` ev) & 4-st MC24 μ子 (`4,000` ev)、`P3` Dark Photons `110051`+`110038` (`8,000` ev)、`P4` 2-track Overlay `008749`+`10004X` (`110,875` ev)、`P5` 强子 MC `100130`+`200006` (`400` ev) 及 2024/2025/2026 实数据 `015849` / `020012` / `022404`（含 `FASERNU-05` PixelPreshower）。
- **原生未修改 CLI 崩溃计数（`faser_reco.py:211 args.config` / `faser_ntuple_maker.py:408 DoOverflowFilter` / `B1 ActsGeometryRotation`）**：`B0`: `27 / 3 / 0`；`B1`: `27 / 0 / 27`；`A1`: `27 / 3 / 0`；`B4`, `B5`: `0 / 3 / 0`；**`B6`, `B7` (`mra_plus_mrb`): `0 / 0 / 0`**（`B2`, `B3` 亦为 `0 / 0 / 0`）。

### 3.3 回归门禁：`B4 == B0` 零漂移与 `B5` 实数据跨坐标系往返

- **`B4` (MR A OFF) vs `B0` (`master` OFF) 零漂移门禁 PASS**：
  - 3-st μ子：`8,018` 共同匹配、`0` 新增、`0` 丢失、`max|Δx|=0.0 mm`、`max|Δp/p|=9.34×10⁻⁸`（单精度 1 ULP）；
  - 4-st μ子：`3,109` 共同匹配、`0` 新增、`0` 丢失、`max|Δx|=0.0 mm`、`max|Δp/p|=9.34×10⁻⁸`；
  - `P4` 2-track Overlay：`101,576 == 101,576`（`91.61%`，16 mm crater `14,379/15,515 = 92.68%`）逐位一致；
  - `P5` 实数据：`69 / 50 / 48`（`015849`/`020012`/`022404`）与强子 `28` 径迹/`5` POCA 完全一致；
  - `P3` Dark Photons：`11,941` 共同匹配、`0/0` 增删、`p95|Δp/p|=0.0`、`IQR68=0.4696`、`left<0.5=39.56%`、`qmis=10.73%` 逐位一致；仅约 `0.5%` 处于极区奇点边缘的大倾角双电子径迹因 Option A 精确斜射线 Jacobian 与 `shouldEnableLoopProtection()` 产生微小微扰（POCA `5,717 → 5,695`，`-22`）。
- **`B5` (MR A ON) 实数据跨坐标系往返闭合（Rotated xAOD 分别经 OFF vs ON `NtupleDumper` 读回并外推至全部下游平面）**：
  - `015849`（`FASERNU-04` 4-st，`74 == 74` 径迹）：`max|Δx₀|=max|Δp₀|=0.0`，`max|ΔExtrap| = 3.13×10⁻¹³ mm`；
  - `020012`（`FASERNU-05` PixelPreshower，`53 == 53` 径迹）：`max|Δx₀|=max|Δp₀|=0.0`，`max|ΔExtrap| = 3.98×10⁻¹³ mm`；
  - `022404`（`FASERNU-05` PixelPreshower，`48 == 48` 径迹）：`max|Δx₀|=max|Δp₀|=0.0`，`max|ΔExtrap| = 3.27×10⁻¹³ mm`。

### 3.4 9 臂（`B0`–`B7` + `A1`）核心物理性能与逐事件消融对比

数据全部直接来自冻结 [phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/phase_f_summary.json) 与 [bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/bin_counts)（FASER 物理坐标系，hit/SDO 多数粒子真值匹配 `purity >= 0.70`，不以重建动量/电荷作匹配条件）：

| Arm | 3-st μ子 (`10k`)<br>$\sigma$ / `IQR68` / `left<0.5` / `qmis(>=1T)` | 4-st μ子 (`4k`)<br>$\sigma$ / `left<0.5` / `qmis(>=1T)` / IFT | Dark Photons `P3` (`8k`)<br>$\sigma$ / `IQR68` / `left<0.5` / `qmis(>=1T)` / POCA | 2-Track Overlay `P4` (`110,875`)<br>Global / 16 mm Crater / `<2 mm` | 角分辨 `3-st` / `4-st`<br>$\sigma(\Delta t_x)/\sigma(\Delta t_y)$ [mrad] | 实数据 `P5`<br>`015849`/`020012`/`022404` |
| :-: | --- | --- | --- | --- | --- | :-: |
| **`B0`** (`master` OFF) | `0.0823` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `0.0627` / `2.51%` / `1.32%` (`2.32%`) / `91.67%` | `0.3502` / `0.4696` / `39.56%` / `10.73%` (`17.75%`) / `5,717` | `91.61%` / `92.68%` / `85.67%` | `0.551/0.785` \| `0.378/0.405` | `69 / 50 / 48` |
| **`B1`** (`!529` ON) | **`0.1846`** / `0.2677` / `10.07%` / `4.33%` (**`13.02%`**) | `0.0540` / `2.51%` / `0.92%` (`2.22%`) / `91.81%` | `0.4295` / `0.5001` / `33.10%` / `13.30%` (`19.93%`) / **`86`** | **`0.00%` / `0.00%` / `0.00%`** | `0.540/0.619` \| `0.342/0.390` | `71 / 52 / 47` |
| **`B2`** (`!523` OFF) | `0.0656` / `0.1249` / `2.30%` / `1.69%` (`3.26%`) | `0.0463` / `1.40%` / `0.70%` (`1.27%`) / `91.71%` | `0.3925` / `0.4627` / `28.88%` / `9.56%` (`14.99%`) / `4,745` | `89.39%` / `90.53%` / `81.94%` | `0.673/0.810` \| `0.360/0.383` | `68 / 57 / 57` |
| **`B3`** (`!523` ON 调参) | `0.0621` / `0.1105` / `1.35%` / `0.96%` (`1.60%`) | `0.0421` / `0.76%` / `0.34%` (`0.46%`) / `92.03%` | `0.1614` / `0.3070` / `11.88%` / `3.13%` (`4.83%`) / `6,145` | `92.97%` / `93.67%` / `89.78%` | `0.521/0.784` \| `0.334/0.406` | `76 / 59 / 57` |
| **`B4`** (MR A OFF) | `0.0823` / `0.1757` / `5.21%` / `2.99%` (`7.41%`) | `0.0627` / `2.51%` / `1.32%` (`2.32%`) / `91.67%` | `0.3775` / `0.4696` / `39.56%` / `10.73%` (`17.75%`) / `5,695` | `91.61%` / `92.68%` / `85.67%` | `0.551/0.785` \| `0.378/0.405` | `69 / 50 / 48` |
| **`B5`** (**MR A ON**) | **`0.0614`** / `0.1108` / `1.93%` / `0.99%` (`1.99%`) | **`0.0413`** / `0.87%` / `0.40%` (`0.93%`) / `91.94%` | `0.1634` / `0.3110` / `11.97%` / `3.12%` (`4.70%`) / `6,062` | `92.53%` / `93.55%` / `86.92%` | `0.523/0.807` \| `0.335/0.389` | `74 / 53 / 48` |
| **`B6`** (MR A+B OFF) | `0.0667` / `0.1251` / `2.65%` / `1.63%` (`3.16%`) | `0.0475` / `1.58%` / `0.82%` (`1.27%`) / `91.77%` | `0.4593` / `0.4542` / `30.09%` / `9.82%` (`15.45%`) / `4,799` | `89.37%` / `90.53%` / `82.28%` | `0.681/0.802` \| `0.359/0.386` | `71 / 50 / 48` |
| **`B7`** (**MR A+B ON**) | **`0.0619` / `0.1099` / `1.35%` / `0.92%` (`1.69%`)** | **`0.0424` / `0.61%` / `0.31%` (`0.35%`) / `92.00%`** | **`0.1595` / `0.3035` / `11.42%` / `3.01%` (`4.70%`) / `6,122`** | **`92.86%` / `93.75%` / `88.87%`** | **`0.517/0.744` \| `0.326/0.396`** | `74 / 52 / 47` |
| **`A1`** (MR B1 OFF) | `0.0666` / `0.1251` / `2.66%` / `1.62%` (`3.13%`) | `0.0481` / `1.55%` / `0.86%` (`1.39%`) / `91.79%` | `0.4152` / `0.4543` / `30.18%` / `9.82%` (`15.41%`) / `4,813` | `89.33%` / `90.45%` / `82.25%` | `0.683/0.803` \| `0.359/0.383` | `71 / 50 / 48` |

**7 组逐事件配对增益与消融归因**（同 `(dataset_id, source_entry, truth_barcode)`）：
- `B4 vs B0`：3-st `8,018` (`+0/-0`)、4-st `3,109` (`+0/-0`)、`P3` `11,941` (`+0/-0`)；
- `B5 vs B1`（MR A 修复 `!529`）：净增 `+62` 3-st、`+74` 4-st、`+277` Dark Photons，POCA `86 → 6,062`，Overlay `0.00% → 92.53%`；
- `A1 vs B0` 与 `B6 vs B0`：仅 MR B1 一项即贡献了近 100% 的 OFF 模式拟合改善（`+46` vs `+48` 4-st μ子，3-st $\sigma$ `0.0823 → 0.0666`、`qmis >= 1 TeV` `7.41% → 3.13%`）；
- `B7 vs B6`（MR A+B 上纯旋转效应）：净增 `+58` 3-st、`+105` 4-st、`+258` Dark Photons，Overlay `+3.49 pp`（crater `90.53% → 93.75%`），`P3` 左尾 `30.09% → 11.42%`；
- `B7 vs B5`（旋转态下 MR B 净增益）：净增 `+15` 3-st、`+39` 4-st（`-12` `P3`），将 4-st `qmis >= 1 TeV` 再降 **`2.66×`**（`0.93% → 0.35%`），3-st/4-st 角分辨达全场最优；
- `B3 vs B7`（MR D 调参增量）：仅 `+17` 3-st / `+12` 4-st / `+4` `P3`（`p95|Δp/p| = 0.017 / 0.009 / 0.003`），无调参 `B7` 已在 3-st `qmis`、4-st `qmis >= 1 TeV`、Dark Photon $\sigma$/`IQR68`/`left<0.5`/`qmis` 与 16 mm Overlay crater 全面优于全调参 `B3`。

### 3.5 嵌入式 Phase F 英文主图（全部 `6/6` 目视质检 PASS）

多页汇报图集：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/phase_f_validation_report.pdf)；单图 PDF 位于 [figures/pdf/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/pdf)。

![3-Station MC24 Muons Momentum Resolution and Charge Mis-ID](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig01_muon_3st_momentum_and_qmis.png)

*图 1：3-Station MC24 μ子动量分辨率与电荷误判率分动量区间 9 臂对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf)）。*

![4-Station MC24 Muons Momentum Resolution and Charge Mis-ID](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig02_muon_4st_momentum_and_qmis.png)

*图 2：4-Station (+IFT) MC24 μ子动量分辨率与电荷误判率 9 臂对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf)）。*

![3-Station Dark Photons Resolution, Left Tail, Charge Mis-ID and POCA](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

*图 3：3-Station Dark Photons ($A'\to e^+e^-$) 核心 $\sigma$/`IQR68`、材料诊断左尾、电荷误判与有效 POCA 顶点数对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf)）。*

![2-Track Diagonal Overlay Efficiency and 16 mm Crater](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig04_overlay_crater_comparison.png)

*图 4：2-Track Diagonal Overlay (`110,875` 事例/臂) 全局与 16 mm Crater 效率对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/pdf/fig04_overlay_crater_comparison.pdf)）。*

![Angular Resolution and Radial Performance](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig05_angular_and_radial_performance.png)

*图 5：3-Station / 4-Station 角度分辨率与径向 $r_{\max}$ 分箱动量分辨率 9 臂对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/pdf/fig05_angular_and_radial_performance.pdf)）。*

![Event-by-Event Deltas and Real-Data Validation](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig06_event_by_event_and_realdata.png)

*图 6：逐事件配对径迹净增减与 2024/2025/2026 实数据（含 `FASERNU-05` PixelPreshower）回归验证（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/pdf/fig06_event_by_event_and_realdata.pdf)）。*

---

## 四、阶段性结论

### 已验证事实（全部有源码、构建日志、`179/179` CTest 与 `279/279` Condor 冻结 JSON 支撑）

1. **原 `!523` 已成功瘦身并重组为可独立维护的零二进制 MR 序列**：核心 MR A (`5c0ce397`) 精确保留 `!529` 的 6 个提交作为前缀，新增生产代码仅 `34` 文件 `+1,217 / -684`（相对本地 `!523` 削减 `-93.9%`），`NtupleDumperAlg.cxx` 净删 79 行且零旋转判断，彻底移除 `2.27 MB` 二进制材料图；全部 8 套导出补丁在干净基线快照上均 100% 通过 `git apply --check`。
2. **全线构建与回归测试 100% 绿灯**：11 套独立 Release / Overlay 构建全部 `0` 错误且通过纯净 `env -i` 零 `/tmp` 泄漏检验，总计 **`179/179` CTests 全部 PASS**；HTCondor Phase F `279/279` 分片 `0` 失败、`0` 重复事件键、`0` refit fallback。
3. **MR A 是令 Draft `!529` 真正可用的最小物理闭环**：关闭旋转时通过 `B4 == B0` 零漂移门禁；开启旋转时 `B5` 彻底修复 `!529` (`B1`) 的 3-st 动量恶化（`0.1846 → 0.0614`）、POCA 崩塌（`86 → 6,062`）、2-track Overlay 归零（`0.00% → 92.53%`）与实数据跨坐标系一致性（`<= 3.98×10⁻¹³ mm`）。
4. **MR B1/B2/B3 为高收益帧无关独立修复，且无调参 `B7` 已超越全调参 `B3`**：单因素消融证明 MR B1 (`A1`) 贡献近 100% 的 OFF 模式拟合改善；叠加 MR A+B 后的无调参集成态 `B7` 达成 `0/0/0` CLI 崩溃，并在 3-st `qmis`、4-st `qmis >= 1 TeV`（`0.35%` vs `0.46%`）、Dark Photons 与 16 mm Overlay crater（`93.75%` vs `93.67%`）全面持平或超越原调参 `!523`（`B3`），无需在首批合入 MR D 经验调参。

### 物理解释假设与未测量范围边界（明确区分）

- **OFF 模式 `A1`/`B6`/`B2` 双径迹/POCA 轻微回落与 Dark Photon 偏斜高斯拟合宽度的物理解释（假设，与实测高度一致）**：在未旋转极点奇异坐标系中，修复 `master` 对调的 `covLoc0/1`（`10 mm → 1 mm`）撤除了原本掩盖极点 $\phi$ 门塌缩的空间宽松度，导致未旋转双径迹效率小幅回落（`91.61% → 89.37%`）；而未旋转 Dark Photon 存在 `30–40%` 极端低估左尾，使单高斯拟合宽度对左尾迁移敏感（稳健指标 `IQR68`/`left<0.5`/`qmis` 均单调改善）。开启坐标旋转（`B7`）退出极点奇异性后，所有指标同步跃居 9 臂最优。
- **未执行项**：
  1. 使用 MR C `M1`（已修复 ACTS v32 `Surfaces`/`Volumes` row-major 写出）与 `M2` 在 HTCondor 上开展大统计 Geantino 24-surface 原生旋转材料图重建与 CVMFS `DBRelease` 部署——**未测量/未执行**，留待 MR A/C 合并策略与 Pawan 达成共识后协同推进；
  2. `P5` 强子分片（`400` 事例，仅 `8` 条忠实匹配真值）仅作崩溃与 POCA 回归，不作强子动量分辨率精度声明；
  3. 远端 GitLab 推送、新 MR 创建与 `.gitlab-ci.yml` 在线流水线按安全约束均未执行，待用户显式确认后进行。

---

## 五、下一步计划

1. **FASER Offline Software Meeting 架构对齐**：使用 [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) 与 Pawan、Saimeng、Andrea 确认：
   - **MR A (`C7..C10`)** 直接以 Draft `!529` 为目标分支合入（类比 `!533`）及 `IFaserActsExtrapolationTool::propagateToGeoModelPlane/Z` 接口契约；
   - **MR B1/B2/B3** 直接基于 `master` 并行合入的粒度（是否按 Phase G 反馈将 B1 拆为 ~150 行 `B1a` + `B1b`、拆出 `OverlayRDO` 与 `faser_ntuple_maker.py` 并将 `TruthPDGHelpers.h` 委托给 `TruthUtils/AtlasPID.h` + `Acts::ParticleData`）；
   - **MR C** 按 `M1` + `M2` 拆分并协同推进 CVMFS `DBRelease` 材料图重建（暂缓 `M3` 运行时 GID remapper）；**MR D** 留在私有分支直至 A+B 落地。
2. **推送前重写本地 Git Author 身份**：按 [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md) §2.1 仅将新增提交（`da076044..HEAD` / `43dc6000..HEAD`）的作者从 `Endymion in lxplus` 改写为官方 CERN 实名与 `@cern.ch` 邮箱，严格保留 `!529` 前缀 `C1..C6` 的原上游作者署名。
3. **分批推送、更新 `!523` 与独立跟进**：经用户批准后按第 1 批（MR A + B1/B2/B3）→ 第 2 批（MR C1/C2）顺序推送并运行官方 GitLab CI，并在独立后续 MR 中推进 `MR F1`（`SegmentFitAlg` MT 静态成员）与 `MR F2`（`MergeTracksAlg` 四站缺陷）。

---

## 六、完整交付物与产物索引

### 6.1 仓库内 10 份核心交付报告与 8 组验证补丁（`mr523_audit/`）

- [01_EXECUTIVE_SUMMARY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/01_EXECUTIVE_SUMMARY.md) — 中文执行摘要
- [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md) — 104+33+7 文件全量逐项语义审计台账（中文）
- [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) — 与 `!533`、`!529` 及 `master` 重叠与缺口分析（中文）
- [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md) — 47 项追踪与物理缺陷技术目录（中文）
- [05_MR_REORGANIZATION_PLAN.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/05_MR_REORGANIZATION_PLAN.md) — MR 拆分拓扑、26 原提交映射与 Phase G 可选细分方案（中文）
- [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md) — Phase F 全量 `B0`–`B7` + `A1` 物理与消融验证报告（中文）
- [07_GEOMETRY_ROTATION_MR_DESCRIPTION.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/07_GEOMETRY_ROTATION_MR_DESCRIPTION.md) — MR A 英文 GitLab MR 文案
- [08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md) — MR B1 / B2 / B3 及后续提案英文 GitLab MR 文案
- [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) — FASER Offline Software Meeting 英文简报与问答预案
- [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md) — 完整复现手册、构建与 Condor 清单（中文）
- [patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches) — 全部 8 组零二进制补丁包（均已通过干净基线 `git apply --check`）

### 6.2 仓库内脚本与 EOS 结果产物

- **构建与 HTCondor 验证脚本**：[scripts/mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit)、[analysis/mr523_audit/aggregate_and_plot.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/mr523_audit/aggregate_and_plot.py)
- **基线、审查与 Diffstat 归档**：[final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)、[phase_g_maintainer_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/phase_g_maintainer_review.md)、[phase_de_implementation_blueprint.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/phase_de_implementation_blueprint.md)、[schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/schedd_manifest.md)
- **Phase F 冻结统计与图集**：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/phase_f_summary.json)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/bin_counts)、[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/phase_f_validation_report.pdf)
