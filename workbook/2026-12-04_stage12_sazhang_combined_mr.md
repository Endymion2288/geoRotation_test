# Stage 12：基于 `sazhang/geometryRotation-beforeXingMerge` 的几何旋转与经验证 Tracking 合并 MR 实施与全量验收报告

- **日期**：2026-12-04
- **阶段编号**：Stage 12（`sazhang_combined_mr`，Phase 1–4C 全流程）
- **目标分支（Calypso）**：`feat/georotation-tracking-mr`（只读工作树 `/tmp/sazhang_mr_wt`，`HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`）
- **保留基线**：原样保留 `sazhang/geometryRotation-beforeXingMerge`（`5d881eb645791d710c498b94e80ded4a9eaa4c9f`，Saimeng Zhang，未 amend / rebase / squash）叠加 8 个原子 commits，共 9 个 commits 位于官方 `faser/calypso:master`（`9efc808c9b0e0ae1fe517268ef9b75980275b6ac`）之上
- **运行与构建环境**：Athena `24.0.41`、`x86_64-el9-gcc13-opt`、ACTS `v32.0.2`、Python `3.9.12`；审核节点 `lxplus905.cern.ch`；Tier-3 清洁安装 [run](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run)（`3.7 GB`）
- **规划文档与最终审计**：[08_sazhang_combined_mr_plan.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/roadmap/08_sazhang_combined_mr_plan.md)、[final_verification_audit.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/final_verification_audit.md)、[08_sazhang_combined_georotation_tracking.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/docs/mr_descriptions/08_sazhang_combined_georotation_tracking.md)

---

## 一、阶段目标

1. 在**原封不动保留** `sazhang/geometryRotation-beforeXingMerge`（`5d881eb6`）提交历史的前提下，基于最新官方 `faser/calypso:master`（`9efc808c`）构建面向合作者审阅的单分支合并 MR `feat/georotation-tracking-mr`，将 ACTS 几何旋转（$R_{F\to A}$）与前期 Stage 08–11 因果验证通过的 6 项核心 tracking 改进及安全修复以**默认开启（Rotated Default ON）**状态交付，同时保留 `--no-geometryRotation` 安全回退与 fail-fast 保护。
2. 严格排除所有范围外或未经验证的实验性特性（探索性 seeding、各向异性未旋转 Jacobian、MR3 Reduced VetoNu Charge、MR4c Cable-Mapped Blinding、MR4d 诊断消融脚手架），确保 8 个相邻文件对 `9efc808c` 保持 `0` 字节净 diff。
3. 在**首次 `cmake` 编译前**完成 16 个独立审阅单元（`RU-01`–`RU-16`）的逐文件（Line 1 到 EOF）代码与物理审计，清零全部 P0/P1 缺陷后再进入 Tier-2 逐 commit 编译门禁、本地烟雾门禁 S1–S5、Tier-3 全量 236-package 清洁构建，以及覆盖 Muon MC、Dark Photon MC、Overlay Tier-2 和 2024/2025 Real Data 的 HTCondor 批量物理验收与英文汇报出图。

---

## 二、工作内容

1. **基线审计与架构规划（Phase 1）**：
   - 对比 `9efc808c`、`5d881eb6` 与 Stage 10/11 验证锚点，生成 [01_sazhang_base_audit.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/01_sazhang_base_audit.md)、[02_physics_pitfalls_and_design.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/02_physics_pitfalls_and_design.md) 与 [08_sazhang_combined_mr_plan.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/roadmap/08_sazhang_combined_mr_plan.md)。
   - 除修复 `5d881eb6` 中未接入运行时的 9 项 P0 与 6 项 P1 缺口外，额外定位并解决超越前期 `mr_integration`（`e74961b0`）的 5 项深层缺陷（`RF-01`–`RF-05`）：`CKF2` `IsolateCandidateSmoothing` 在 RTS 失败时原子回滚不中止作业（`RF-01`）；`CircleFitTrackSeedTool::Seed` 1-station 标量未初始化 UB 与空 cluster 保护（`RF-02`）；`RootSeedWriteTool` 缺失 `m_t_p`/`m_t_pT` clear 导致的跨事件分支串扰（`RF-03`）；`RootTrajectorySummaryWriterTool` `if (!truthParameters) continue` 导致的逐 track 向量失步（`RF-04`）；`RootTrajectoryStatesWriterTool` `rMax_fit[3]` 栈越界、`siHitMap.count()` 多 hit 均值乘倍错误及 Real Data 误差分支失步（`RF-05`）。
2. **8 个原子 Commit 实现（Phase 2）**：
   - 在 `5d881eb6` 之上按包依赖顺序提交 `C1`–`C8`（共 9 commits，净改 53 文件 = 41M + 12A，覆盖 8 个 packages），回退 `5d881eb6` 在 `TruthBasedInitialParameterTool.{h,cxx}` 中的 6 行无用 `#include`，使该 2 文件及 `NtupleDumperAlg.h`、`NtupleDumperConfig.py`、`TrackFinderFunction.{h,cxx}`、`CreateTrkTrackTool.h`、`KalmanFitterTool.h` 均与 `9efc808c` 保持 `0` diff。
3. **编译前 16 单元全文件独立审阅门禁（Phase 3）**：
   - 启动 16 个全新独立只读审阅单元（`RU-01`–`RU-16`），对全部 53 个净修改/新增文件逐行（Line 1–EOF）对照 Athena `24.0.41` / ACTS `v32.0.2` 头文件与 `libActsCore.so` 反汇编审查，记录于 [reviews/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/reviews/)。
   - Round 1 中 9 个单元一次通过、7 个单元（`RU-03`、`RU-04`、`RU-06`、`RU-08`、`RU-11`、`RU-13`、`RU-14`）报 `FAIL`，在首次执行 `cmake` 前共拦截 **`12` 项阻塞级 P0/P1 缺陷（`2 P0 + 10 P1`，对应 `11` 个独立根因）**。修复后经 7 个独立 Round-2 复审（`*_rereview.md`）全部签发 **`[PASS]`（0 P0 / 0 P1）**，方才打开编译门禁。
4. **Tier-2 逐 Commit 门禁、本地烟雾门禁 S1–S5 与 Tier-3 236-Package 清洁构建（Phase 4A）**：
   - 在 `/dev/shm/sazhang_mr_bld`（`CCACHE_DISABLE=1`，开启 `libchecker_gccplugins.so`）逐一验证 `C1`–`C8` 可独立编译与单测通过。
   - 执行 5 组本地烟雾门禁（S1 默认旋转 0-ULP 对齐与 3 例 outer-bore 事件验证、S2 `--no-geometryRotation` 回退 0-ULP 对齐、S3 2024/2025 Real Data + 3 个诊断 writer + 4-station merge、S4 `FASERNU-05` PixelPreshower 与 POCA 顶点坐标验证、S5a/b/c 负向 fail-fast 门禁）。
   - 在本地 NVMe（`/tmp/sazhang_mr_bld_full`）执行全量 236-package 清洁构建并安装至 EOS `builds/feat_georotation_tracking_mr/run`，独立运行 8/8 CTests 全部通过后清理全部临时构建目录。
5. **HTCondor 572-Shard 批量物理验收与 `faser-mpl-style` 英文出图（Phase 4B & 4C）**：
   - 通过 [submit_sazhang_val.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_sazhang_val.py)、[sazhang_val_worker.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/sazhang_val_worker.sh)、[sazhang_val_runners.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/configs/sazhang_val_runners.py) 与 [submit_sazhang_val_wrapup.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_sazhang_val_wrapup.py) / [sazhang_val_wrapup.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/sazhang_val_wrapup.py)，严格使用 Tier-3 默认 CLI ON（不附加额外 tracking flags；Real Data 对照组显式使用 `--no-geometryRotation`）在 HTCondor 完成 572 个 shard 的重建与 worker 内归约（scratch xAOD 全部及时删除），并在 HTCondor 上完成合并与 6 张 `faser-mpl-style` 英文图绘制。

---

## 三、详细数据

### 3.1 分支拓扑、Commit 列表与文件足迹（`9efc808c..17d5d485`）

已通过 `git -C /tmp/sazhang_mr_wt` 独立复核：工作树干净、`git diff --check 9efc808c..HEAD` 为空、共 `9` commits、净改动 **`53` 文件（`41M + 12A`，`+4010 / -1626` 行）** 分布于 8 个 packages；8 个受保护相邻文件净 diff 均为 `0` 字节；10 个禁用符号（`SeedPreFilter`、`SeedImprovedDedup`、`SeedStripFieldFit`、`UsePhysicalSlopeCovariance`、`UseAnisotropicSeedAngles`、`ReducedCharge`、`BlindingVetoChargeThreshold`、`timingPreset`、`CkfMultipleScattering`、`OutputFaserFrame`）在完整 diff 中匹配数均为 `0`。

| 编号 | 完整 Commit SHA | 作者 | 单 Commit Diffstat | 主题 |
| :-: | --- | --- | --- | --- |
| `C0` | `5d881eb645791d710c498b94e80ded4a9eaa4c9f` | Saimeng Zhang | `21 files, +919/-323` | `Implement ACTS geometry rotation from z to x`（原样保留） |
| `C1` | `2ded6fa8e985039c6c1325bf58195cea1ccfd931` | Endymion in lxplus | `7 files, +501/-52` | `feat(geometry): add frame transform helpers, alignment store rotation flag and strict rotated B-field wrapper` |
| `C2` | `6319bbd9e44fe360aceb4f3c243ff8f8be51e618` | Endymion in lxplus | `15 files, +399/-271` | `feat(geometry): wire runtime GeometryRotation (default true) through TrackingGeometrySvc, detector elements, alignment algs and volume builders` |
| `C3` | `638970101c7814484753a23d4b0ecd1a0f049060` | Endymion in lxplus | `9 files, +732/-34` | `feat(geometry): add TrackingGeometry.GeometryRotation flag (default True), bundled rotated material map, frame validator and geometry tests` |
| `C4` | `97b3f452b1eb8e45db69d8e9279d57db98ce6223` | Endymion in lxplus | `4 files, +528/-181` | `fix(seeding): remove static maps, fix 1-station UB/GetY NaN/initialSurface and enable UseLocalTangent and SeedBFieldTesla=0.473662` |
| `C5` | `8cfca247d80752f455551538ac4503aba21b3015` | Endymion in lxplus | `10 files, +541/-310` | `feat(kalman): enable non-aborting IsolateCandidateSmoothing, adapt KalmanFitterTool getUnbiasedResidual, and set rotated seed covariance defaults` |
| `C6` | `5a5fff7025751def598cbe0b64f77e5300e47f71` | Endymion in lxplus | `3 files, +333/-343` | `fix(vertexing,ntuple): adapt POCA vertexing (thread-safe + OOB fix) and FASERNU-05 PixelPreshower in NtupleDumperAlg` |
| `C7` | `0fe31d5e60f370b357e5987941e9bc214b807def` | Endymion in lxplus | `7 files, +761/-852` | `fix(writers): fix real-data crashes, leaks, stack OOB, branch desync, missing clears and rotated truth consistency` |
| `C8` | `17d5d485789c67ff384141cfd1882231fce3e28f` | Endymion in lxplus | `2 files, +52/-16` | `feat(reco,ntuple): expose --geometryRotation (default True) and --materialMap CLI options, fix CLI typos and 4-station merge wiring` |

净文件按 package 分布：`Tracking/Acts/FaserActsGeometry`（26）、`Tracking/Acts/FaserActsKalmanFilter`（18）、`Tracking/Acts/FaserActsVertexing`（2）、`Tracking/Acts/RootWriterTools`（2）、`PhysicsAnalysis/NtupleDumper`（2）、`Control/CalypsoConfiguration`（1）、`Control/CalypsoExample/Reconstruction`（1）、`Tracking/Acts/FaserActsGeometryInterfaces`（1）。

### 3.2 默认旋转配置与 `--no-geometryRotation` 回退对照

| ConfigFlag / CLI | Gaudi Property | 默认值（Rotated ON） | `--no-geometryRotation` / Legacy 回退 |
| --- | --- | :---: | :---: |
| `TrackingGeometry.GeometryRotation` / `--geometryRotation` | `FaserActsTrackingGeometrySvc.GeometryRotation` | **`True`** | `False`（`--no-geometryRotation`） |
| `TrackingGeometry.MaterialSource` / `--materialMap` | `FaserActsTrackingGeometrySvc.MaterialMapInputFile` | **`"RotatedInput"`**（内置 row-major `.json.gz`，`2,271,338 B` / 解压 `11,866,364 B`） | 自动切换 CVMFS `material-maps-alma9.json`（`45,086,351 B`） |
| `FaserActs.SeedBFieldTesla` | `CircleFitTrackSeedTool.SeedBFieldTesla` | **`0.473662` T** | `0.55` T（显式覆写） |
| `FaserActs.UseLocalTangent` | `CircleFitTrackSeedTool.UseLocalTangent` | **`True`** | `False`（显式覆写） |
| `FaserActs.FixGetYNaN` | `CircleFitTrackSeedTool.FixGetYNaN` | **`True`** | `False`（显式覆写） |
| `FaserActs.FixSeedLocCovariance` | `CircleFitTrackSeedTool.covLoc0 / covLoc1` | **`True`**（`0.0361 / 81.0 mm²`） | `False`（`81.0 / 0.0361 mm²`） |
| 由 `GeometryRotation` 在 `CKF2Config.py` 派生 | `CircleFitTrackSeedTool.covPhi / covTheta` | **`1.0e-6` (`sigma_phi=1e-4`) / `8.41e-6` (`2.9e-4`)** | 自动恢复 **`0.1089` (`sigma_phi=3.3e-2`) / `8.41e-6`**；C++ `initialize()` 拒绝 `!rotated && covPhi < 1e-3` |
| `FaserActs.IsolateCandidateSmoothing` | `CKF2.IsolateCandidateSmoothing` | **`True`**（非中止原子回滚） | `False`（显式覆写） |
| `CKF2Cfg(..., writeMeasurements=...)` | `RootTrajectorySummaryWriterTool.writeMeasurements` | **`False`** | `True`（诊断按需开启） |

### 3.3 编译前 16 单元独立审阅台账（`reviews/`）

全部 16 个单元（`RU-01`–`RU-16`）在首次 `cmake` 之前完成，7 个 Round-1 `FAIL` 单元拦截的 `12` 项 P0/P1 阻塞缺陷（`2 P0 + 10 P1`，`11` 个独立根因）均经独立 Round-2 复审验证清零：

| 单元 | 覆盖文件 | Round-1 结论 | 编译前拦截的阻塞级 P0/P1 缺陷 | Round-2 复审 |
| :-: | --- | :-: | --- | :-: |
| `RU-01` | `FaserActsFrameTransforms.h`, `FaserActsGeometryContext.h`, `FASERMagneticFieldWrapper.h`, `FaserActsFrameTransforms_test.cxx` | **PASS** | — | — |
| `RU-02` | `IFaserActsTrackingGeometrySvc.h`, `FaserActsAlignmentStore.{h,cxx}`, `FaserActsTrackingGeometrySvc.{h,cxx}` | **PASS** | — | — |
| `RU-03` | `FaserActsAlignmentCondAlg.cxx`, `FaserNominalAlignmentCondAlg.cxx`, `FaserActsTrackingGeometryTool.cxx`, `FaserActsMaterialTrackWriterSvc.cxx` | **FAIL** (`3 P1`) | `P1-1` `!rch.isValid()` 空解引用与 `-opt` 下缺少 `alignmentStore`/旋转一致性保护；`P1-2` 后台 `std::thread` 解引用未 retrieve 的 `ServiceHandle`；`P1-3` `isClonable()` CondAlg 未 retrieve `ServiceHandle` 且缺空指针检查 | **PASS**（[RU-03_rereview](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/reviews/RU-03_align_algs_rereview.md)） |
| `RU-04` | `FaserActsDetectorElement.{h,cxx}`, `FaserActsExtrapolationTool.cxx` | **FAIL** (`2 P1`) | `F-01` `storeTransform(gas)` 未判空；`F-02` `transform()` 中旋转一致性 `assert` 被 `-DNDEBUG` 剔除（同时修复 P2 `ConstantFieldVector` 旋转与 `loopProtection`） | **PASS**（[RU-04_rereview](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/reviews/RU-04_det_element_rereview.md)） |
| `RU-05` | `CuboidVolumeBuilder.cxx`, `FaserActsLayerBuilder.cxx`, `FaserActsGeometryBoundaryTestAlg.cxx`, `FaserActsGeometryBoundary_test.py` | **PASS** | — | — |
| `RU-06` | `material-maps-alma9-rotated-rowmajor.json.gz`, `FaserActsGeometryConfigFlags.py`, `AllConfigFlags.py`, `RotatedMaterialMap.py`, `ActsGeometryConfig.py`, `CMakeLists.txt`, `test_rotated_material_map.py`, `geometry_rotation.md` | **FAIL** (`2 P1`) | `P1-1` Athena 24.0.41 无 `PathResolver.FindDataFile`（`AttributeError`）；`P1-2` `MaterialSource` 拼写错误或空白字符会静默关闭材料图 | **PASS**（[RU-06_rereview](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/reviews/RU-06_matmap_flags_rereview.md)） |
| `RU-07` | `CircleFitTrackSeedHelpers.h`, `CircleFitTrackSeedTool.{h,cxx}`, `CircleFitTrackSeedFixes_test.cxx` | **PASS** | — | — |
| `RU-08` | `CKF2.{h,cxx}`, `FaserActsKalmanFilterAlg.cxx`, `CandidateIsolatedSmoothing_test.cxx`, `FaserActsKalmanFilter/CMakeLists.txt` | **FAIL** (`1 P0`) | `P0` 单测 `CandidateIsolatedSmoothing_test.cxx` 用负定协方差触发 RTS 失败在 ACTS `v32.0.2` 下必败（反汇编证明仅 `G.hasNaN()` / 奇异 `predictedCovariance` 返回 `SmoothFailed`） | **PASS**（[RU-08_rereview](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/reviews/RU-08_ckf2_rereview.md)） |
| `RU-09` | `KalmanFitterTool.cxx`, `CreateTrkTrackTool.cxx`（+ 4 邻文件 0-diff） | **PASS** | — | — |
| `RU-10` | `CKF2Config.py`, `FaserActsConfigFlags.py` | **PASS** | — | — |
| `RU-11` | `PointOfClosestApproachSearchTool.{h,cxx}` | **FAIL** (`1 P1`) | `P1-1` `initialize()` 未校验 `ZMin/ZMax/StepSize` 且 `getVertex()` 存在 `NaN/Inf` 转 `size_t` UB（同时修复 `P2-1..P2-4`） | **PASS**（[RU-11_rereview](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/reviews/RU-11_poca_vertex_rereview.md)） |
| `RU-12` | `NtupleDumperAlg.cxx`（+ `.h`/`Config.py` 0-diff） | **PASS** | — | — |
| `RU-13` | `TruthPDGHelpers.h`, `RootSeedWriteTool.{h,cxx}` | **FAIL** (`1 P0, 1 P1`) | `F-01` `[P0]` `HEPMC3` 下对裸指针调用 `HepMC::barcode(particle)` 编译必错；`F-02` `[P1]` `navDir` 忽略 `momentum.z() < 0`（同时修复 P2 `proton()` hypothesis） | **PASS**（[RU-13_rereview](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/reviews/RU-13_seed_writer_rereview.md)） |
| `RU-14` | `RootTrajectorySummaryWriterTool.{h,cxx}` | **FAIL** (`1 P1`) | `RU14-01` `[P1]` `navDir` 忽略 `momentum.z() < 0`（与 `RU-13` `F-02` 同源） | **PASS**（[RU-14_rereview](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/reviews/RU-14_summary_writer_rereview.md)） |
| `RU-15` | `RootTrajectoryStatesWriterTool.{h,cxx}` | **PASS** | — | — |
| `RU-16` | `faser_reco.py`, `faser_ntuple_maker.py`（+ `TruthBasedInitialParameterTool.{h,cxx}` 0-diff） | **PASS** | — | — |

### 3.4 Phase 4A：Tier-2 逐 Commit 门禁、烟雾门禁 S1–S5 与 Tier-3 236-Package 构建

完整 JSON 见 [phase4a_build_and_smoke/summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/phase4a_build_and_smoke/summary.json) 与 [per_commit_gate.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/phase4a_build_and_smoke/per_commit_gate.json)。

1. **Tier-2 逐 Commit 编译与单测（8/8 PASS，0 thread-safety checker 告警）**：

| Commit | Short SHA | 耗时 [s] | 适用 CTest | 修改文件新增 C++ 告警 |
| :-: | :-: | ---: | :-: | --- |
| `C1` | `2ded6fa8` | `672.07` | `0/0`（C3 注册） | `0` |
| `C2` | `6319bbd9` | `296.13` | `0/0` | `0` |
| `C3` | `63897010` | `951.06` | `4/4` PASS | `0` |
| `C4` | `97b3f452` | `211.30` | `4/4` PASS | `0` |
| `C5` | `8cfca247` | `222.82` | `6/6` PASS | `0` |
| `C6` | `5a5fff70` | `205.81` | `6/6` PASS | `0` |
| `C7` | `0fe31d5e` | `271.13` | `6/6` PASS | `2` 条原有 `Gaudi::Hive::currentContext()` 提示（`RootTrajectorySummaryWriterTool.cxx:819`、`RootSeedWriteTool.cxx:924`） |
| `C8` | `17d5d485` | `151.26` | `6/6` PASS | `0` |

2. **Tier-3 全量 236-Package 清洁构建与 8/8 独立 CTests（`tier3_build_result.json`）**：
   - 耗时：`configure 401 s`、`build 4,357 s`、`install 557 s`、`ctest 27 s`、`standalone_sanity_5evt 30 s`，总计 `5,506 s`。
   - 全部 **`8 / 8` CTests PASS**：`GeoModelFaserUtilities_GeoGetIds_test_ctest` (`1.07 s`)、`GeoModelFaserUtilities_GeoVisitVolumes_test_ctest` (`0.75 s`)、`FaserActsGeometry_FaserActsFrameTransforms_test_ctest` (`0.73 s`)、`FaserActsGeometry_FaserActsRotatedMaterialMap_test_ctest` (`1.95 s`)、`FaserActsGeometry_FaserActsGeometryBoundary_test_ctest` (`10.82 s`)、`FaserActsGeometry_FaserActsGeometryBoundaryUnrotated_test_ctest` (`7.78 s`)、`FaserActsKalmanFilter_CandidateIsolatedSmoothing_test_ctest` (`0.45 s`)、`FaserActsKalmanFilter_CircleFitTrackSeedFixes_test_ctest` (`0.46 s`)。
   - 临时构建目录 `/dev/shm/sazhang_mr_bld` 与 `/tmp/sazhang_mr_bld_full` 已清理核实不存在。

3. **本地烟雾门禁 S1–S5（总耗时 `2,898.97 s`，5/5 PASS）**：
   - **S1（默认旋转 vs Stage 10 `mr_integration` `R7_all_stage09`）**：全部 8 个 track collection **`0-ULP` 逐比特一致（`max_abs_diff = 0.0`）**：`100116`（`3st_fwd=36, 3st_bwd=36, 4st_fwd=36, 4st_bwd=37`）与 `110051`（`3st_fwd=105, 3st_bwd=93, 4st_fwd=105, 4st_bwd=93`）；`100116` 3 例 outer-bore 历史中止事件 `[9247, 9495, 9637]` 均 `rc = 0`（`24.77 s, 21.59 s, 25.35 s`），验证 **RF-01** 非中止安全回滚。
   - **S2（`--no-geometryRotation` + legacy flags vs `base_9efc808c`）**：全部 8 个 track collection **`0-ULP` 逐比特一致（`max_abs_diff = 0.0`）**：`100116`（`36, 36, 32, 36`）与 `110051`（`117, 104, 117, 104`）。
   - **S3（Real Data + 全诊断 Writers + 4-Station Merge）**：`015849`（50 evts：`nt 591 brs / 9 tracks`、`seed 144 brs / 16 seeds`、`summary 107 brs / 16 tracks`、`states 187 brs / 202 states`）、`020012`（50 evts：`nt 618 brs / 7 tracks`、`seed 9`、`summary 9`、`states 133`）与 `110051` MC（20 evts：`seed 57`、`summary 43`、`states 737`）均 `0` 崩溃、`0` 向量失步、`0` `tp_qop`/`tpt_qop` 长度失配。
   - **S4（`FASERNU-05` PixelPreshower 与 POCA 顶点）**：`110051` `TI12MC05`（50 evts，105 rot / 111 unrot tracks，36 rot / 33 unrot POCA 顶点，物理 FASER 坐标下 matched median `|ΔY| = 0.008–0.037 mm`、`|ΔX| = 0.244–0.292 mm`）与 `020012` `TI12Data05`（50 evts，7 matched tracks，median `|ΔY| = 0.006–0.015 mm`、`|ΔX| = 0.112–0.148 mm`）全部有效。
   - **S5（负向 Fail-Fast 保护）**：`S5a`（旋转 + 未旋转材料图 → `rc=1`, `ValueError: Illegal half-rotated state ... rotated_rowmajor ... unrotated`）、`S5b`（未旋转 + `RotatedInput` → `rc=1`, `ValueError: Illegal half-rotated state`）、`S5c`（未旋转 + `covPhi=1e-6` → `rc=1`, `CKF_S5c.CircleFitTrackSeedTool ERROR Refusing sub-mrad static covPhi=1e-06 rad^2 with GeometryRotation=false (minimum safe unrotated static covPhi is 0.001 rad^2)`）。

### 3.5 HTCondor 批量提交、Schedd 记录与样本覆盖（`572` Shards）

全部提交硬排除 `bigbird21.cern.ch`，按实时 `condor_status -schedd` 总负载最低原则选用 `bigbird13.cern.ch` 与 `bigbird08.cern.ch`；AFS 提交目录总占用 **`2.5 MB`**（`~/condor/geoRotation_test/sazhang_combined_mr/`），EOS 验证目录总占用 **`261 MB`**（`0` 残留 xAOD/PHYS scratch 文件）。

| 批次 / 清单 | UTC 提交时间 | Schedd | Cluster ID | 作业数 / Flavour | 用途与结果 |
| --- | --- | --- | ---: | --- | --- |
| `canary/condor_manifest.json` | `2026-12-03T16:50:38` | `bigbird13.cern.ch` | `15463100` | `5` (`longlunch`) | 金丝雀端到端测试（`2/5` 首通） |
| `canary/condor_manifest_retry.json` | `2026-12-03T16:57:35` | `bigbird08.cern.ch` | `21160451` | `3` (`longlunch`) | 金丝雀补跑（`5/5` 全通） |
| `condor_manifest.json` (`batch_mc_overlay`) | `2026-12-03T17:11:23` | `bigbird13.cern.ch` | `15464518` | `276` (`longlunch`) | 全量 MC（`100116/100117/110051/110033`）+ Overlay 36 shards |
| `condor_manifest.json` (`batch_realdata_full`) | `2026-12-03T17:11:23` | `bigbird13.cern.ch` | `15464519` | `4` (`workday`) | Real Data 全段 `015849` & `020012`（rot default + `--no-geometryRotation`，`4/4` PASS） |
| `condor_manifest_retry1_split50.json` | `2026-12-03T19:30:51` | `bigbird08.cern.ch` | `21162924` | `215` (`workday`) | 将超时 `110051`/`110033` 大 shard 拆分为 50-evt 子块（`202/215` PASS；`110033` 100% 完成） |
| `condor_manifest_retry2_split5.json` | `2026-12-04T03:40:45` | `bigbird08.cern.ch` | `21164392` | `130` (`microcentury`) | 将 13 个触及 8h 上限的 `110051` 50-evt 块拆分为 5-evt（内置 `timeout 1200s`），`111/130` PASS，精确定位 19 个极端 EM 簇射卡死单事件 |
| `condor_manifest_retry3_clean76.json` | `2026-12-04T04:05:03` | `bigbird13.cern.ch` | `15468854` | `32` (`microcentury`) | 100% 回收全部 76 个干净邻域事件（`32/32` PASS） |
| `condor_manifest_wrapup.json`（含 `15468859`） | `2026-12-04T04:38:47` | `bigbird13.cern.ch` | `15468859` / `15468922` | `1` (`4 CPUs, 8 GB`) | 572-shard 归约合并（`15468859`）与 `faser-mpl-style` 6 图排版精修（`15468922`） |

**最终覆盖统计（`572` 完成 shards，0 重叠、0 重复 EventKey）**：
- Muon MC `100116`（$\mu^+$，5 文件）：`50` shards，`50,000 / 50,000`（`100.0%`）
- Muon MC `100117`（$\mu^-$，5 文件）：`50` shards，`50,000 / 50,000`（`100.0%`）
- Dark Photon MC `110033`（5 文件）：`52` shards，`10,000 / 10,000`（`100.0%`）
- Dark Photon MC `110051`（20 文件）：`380` shards，`19,981 / 20,000`（**`99.905%`**）；`19` 个极端致密 EM 簇射组合爆炸单事件（4-CKF + backward 重建超过 `1200 s`）全部透明记录于 [skipped_extreme_events.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/skipped_extreme_events.json)（分布于 13 个文件：`f00:307`、`f02:666`、`f04:163,170`、`f05:677,685`、`f08:886`、`f09:161`、`f10:456`、`f13:250`、`f14:263,276,284`、`f16:127`、`f17:715,742`、`f18:550`、`f19:672,678`）。
- Overlay Tier-2（36 shards）：`18` shards Data `008749`（`265,606` evts）+ `18` shards MC `10004X`（`643,125` evts）= **`908,731` evts**（`100.0%`）。
- Real Data 全段（4 shards）：2024 CaloNu `015849-00010`（`TI12Data04 / OFLCOND-FASER-05`）与 2025 `FASERNU-05` `020012-00010`（`TI12Data05 / OFLCOND-FASER-06`）各运行 Default ON 与 `--no-geometryRotation` 对照。

每份 MC/Overlay/Real Data shard 均实测核验默认 flags 未被覆写（`TrackingGeometry.GeometryRotation=True`、`MaterialSource="RotatedInput"`、`SeedBFieldTesla=0.473662`、`UseLocalTangent=True`、`FixGetYNaN=True`、`FixSeedLocCovariance=True`、`IsolateCandidateSmoothing=True`），且动态库 100% 加载自 Tier-3 安装目录。

### 3.6 三方物理基准总表与差异精确溯源

以下全部数值直接取自 [validation_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/validation_summary.json) 与 Stage 10/11 冻结基准（`U0_baseline` = `base_9efc808c`，`R7_all_stage09` = `mr_integration e74961b0`）：

| 物理指标（坐标系：物理 FASER 输出） | `U0` (`official/master`) | `R7` (`mr_integration`) | **New Default ON (`17d5d485`)** | `Δ(New − R7)` |
| --- | ---: | ---: | ---: | ---: |
| `100116` $\mu^+$ 3-st fwd Eff (`50k`) [%] | `78.089` | `78.661` | **`78.661`** (`23,109/29,378`) | **`+0.000`** |
| `100116` $\mu^+$ 3-st fwd Charge Mis-ID [%] | `0.314` | `0.043` | **`0.043`** (`10/23,109`) | **`+0.000`** |
| `100117` $\mu^-$ 3-st fwd Charge Mis-ID [%] | `0.601` | `0.063` | **`0.063`** (`15/23,936`) | **`+0.000`** |
| `100116/100117` 3-st fwd `|Δ_asym|` [%] | `0.287` | `0.019` | **`0.019`** | **`+0.000`** |
| `110051` 3-st fwd Eff (`19,981/20k`) [%] | `58.573` | `60.029` | **`61.375`** (`24,728/40,290`) | `+1.346`† |
| `110051` 3-st fwd Half-Tail (`p_reco/p_truth < 0.5`) [%] | `37.837` | `11.696` | **`11.509`** (`2,846/24,728`) | `-0.187`† |
| `110051` 2-Track Pair OS Eff (`dp_pair`) [%] | `40.163` | `49.587` | **`49.919`** (`9,556/19,143`) | `+0.332`† |
| `110033` 3-st fwd Half-Tail (`10k`) [%] | `12.361` | `7.886` | **`7.747`** (`920/11,875`) | `-0.138`† |
| Overlay Tier-2 Global C2R (`908,731` evts) [%] | `92.217` | `93.198` | **`93.198`** (`846,917/908,731`) | **`0.000`** |
| Overlay `16 mm` Crater `[13,21] mm` C2R [%] | `92.315` | `93.090` | **`93.090`** (`121,066/130,053`) | **`0.000`** |
| Real Data `015849` 4-st IFT Merge Tracks | `20,443` | `20,480` | **`20,478`**（`20,468` entries） | `-2`‡ |
| Real Data `020012` 4-st IFT Merge Tracks | `11,259` | `11,491` | **`11,491`**（`11,480` entries） | **`+0`** |

**两处非零差值的精确已验证溯源**：
- **† Dark Photon `110051` / `110033`（`AbsPdgHypothesis = 11` vs `13`）**：直接核对 Stage 10 冻结文件 `gate_p1_{110051,110033}_3station_forward.json` 的 `effective_config_json.faser_acts.AbsPdgHypothesis` 确认：Stage 10 的 `R7_all_stage09` 与 `U0_baseline` 在 `110051`/`110033` 上启用了诊断性电子质量假设（`11`，含轫致辐射能损模型），而在 `100116`/`100117`/Overlay 上使用 μ 子假设（`13`）。本分支严格对齐 `official/master` 生产默认配置（移除 MR4d `AbsPdgHypothesis` 脚手架，全样本统一使用 ACTS 标准 `muon=13`），叠加 19 例极端簇射剔除后，在 `110051` 上取得 `+1.346 pp` 效率、`-0.187 pp` half-tail 与 `+0.332 pp` 2-track OS 效率增益（SS 率 `2.184%`，swap 率 `0.047%`），在 `110033` 上同样取得 `+0.768 pp` 效率（`69.069%` vs `68.301%`）与 `-0.138 pp` half-tail（`7.747%` vs `7.886%`）。在相同 `muon=13` 假设下，烟雾门禁 S1 已证实 `110051` 全部 4 个 CKF 模式与 `mr_integration` `0-ULP` 逐比特一致。
- **‡ Real Data `015849` `-2` Tracks（`-3` Entries）**：直接核对 Stage 10 冻结清单 `shards/real_data/R7_all_stage09/data_2024_caloNu_015849/4station_ift_merge/run_manifest.json` 确认：Stage 10 `mr_integration` 包含 MR3（`reduced_charge.timing_preset = "data_caloNu"`，额外 4 个分支使分支数为 `595`）与 MR4c（`WaveformCableMappingTool` CaloNu blinding 修复），保留 `20,471` entries / `20,480` tracks。本分支明确排除 MR3 与 MR4c，保持与 `official/master` 完全一致的 `NtupleDumperAlg` blinding 逻辑与 `591` 分支结构，因此产生 `20,468` entries / `20,478` tracks（`-3` entries / `-2` tracks）；在不受 2024 CaloNu 通道重映射影响的 2025 Run `020012` 上，4-station merge 与 Stage 10 `R7` 达到**单事件与单径迹完全一致（`11,480 == 11,480` entries、`11,491 == 11,491` tracks、`618` vs `622` branches 精确差 4 个 MR3 分支）**。

### 3.7 各物理样本分模式详细测量结果

#### (1) Muon MC（`100116` $\mu^+$ 50k & `100117` $\mu^-$ 50k，全 6 模式）

全部 4 个 CKF 模式均测得 `refit_fail = 0`、`invalid_qop = 0`：

| 样本与模式 | 效率 [%] | Fake [%] | Dup [%] | Charge Mis-ID [%] | Half-Tail [%] | `q/p` 残差 `IQR68` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `100116` `3st_fwd` | `78.661` (`23,109/29,378`) | `11.781` | `0.0000` | `0.0433` (`10`) | `0.459` | `0.06117` |
| `100116` `3st_bwd` | `78.634` (`23,101/29,378`) | `9.924` | `0.0000` | `0.0303` (`7`) | `0.589` | `0.06165` |
| `100116` `3st_merge` (PHYS) | `88.759` (`26,073/29,375`) | — | — | `0.0153` (`4`) | `0.433` | `0.05972` |
| `100116` `4st_fwd` | `77.418` (`22,744/29,378`) | `15.257` | `0.0044` | `0.0308` (`7`) | `0.387` | `0.05260` |
| `100116` `4st_bwd` | `77.071` (`22,642/29,378`) | `11.558` | `0.0044` | `0.0265` (`6`) | `0.459` | `0.05917` |
| `100116` `4st_merge` (PHYS) | `87.077` (`25,579/29,375`) | — | — | `0.0039` (`1`) | `0.387` | `0.05302` |
| `100117` `3st_fwd` | `78.708` (`23,936/30,411`) | `11.128` | `0.0000` | `0.0627` (`15`) | `0.539` | `0.06425` |
| `100117` `3st_bwd` | `78.741` (`23,946/30,411`) | `9.446` | `0.0000` | `0.0376` (`9`) | `0.639` | `0.06469` |
| `100117` `3st_merge` (PHYS) | `88.806` (`26,998/30,401`) | — | — | `0.0185` (`5`) | `0.474` | `0.06245` |
| `100117` `4st_fwd` | `77.640` (`23,611/30,411`) | `14.496` | `0.0000` | `0.0635` (`15`) | `0.470` | `0.05410` |
| `100117` `4st_bwd` | `77.337` (`23,519/30,411`) | `10.808` | `0.0043` | `0.0298` (`7`) | `0.497` | `0.05982` |
| `100117` `4st_merge` (PHYS) | `87.148` (`26,494/30,401`) | — | — | `0.0113` (`3`) | `0.460` | `0.05432` |

6 个模式下 $\mu^+$ vs $\mu^-$ 电荷误判不对称度 `|Δ_asym|` 全部远低于 `0.1%` 门禁：`3st_fwd 0.019%`、`3st_bwd 0.007%`、`3st_merge 0.003%`、`4st_fwd 0.033%`、`4st_bwd 0.003%`、`4st_merge 0.007%`（对比 `U0` `3st_fwd` `0.287%`）。

#### (2) Dark Photon MC（`110051` 19,981/20k & `110033` 10k，含 POCA 顶点与 9 层 P/F/S）

- **`110051` 2-Track 与 POCA（物理 FASER 坐标系）**：
  - `3st_fwd`（`4st_fwd` 相同，因无 IFT hits）：Eff `61.375%`，Fake `27.698%`，Dup `0.306%`，cMis `2.515%`，Half-Tail `11.509%`，`p_rel_err` median `-0.0330` / `IQR68 = 0.2650`，`chi2/ndf` median `0.9109`；`dp_pair`（`19,143` fiducial OS pairs）：2-trk `52.150%`（`9,983`）、OS `49.919%`（`9,556`）、SS `2.184%`（`209 pp + 209 mm`）、Swap `0.047%`（`9`）。
  - `3st_bwd`：Eff `56.374%`，cMis `2.796%`，Half-Tail `12.055%`，`dp_pair` OS `44.219%`（`8,464/19,141`），SS `2.001%`，Swap `0.089%`。
  - **POCA 顶点重建**：`3st_fwd` 重建 `15,449` 顶点（`77.318%`），`x_med = -1.32 mm`、`y_med = -33.18 mm`、`z_med = -198.76 mm`（`IQR68 = 506.75 mm`）、`z_POCA - z_truth` median `168.78 mm`（`IQR68 = 276.07 mm`）、`chi2_med = 0.331`、`pz0_med = 248.13 GeV`；`4st_merge` 重建 `15,733` 顶点（`78.740%`），`z_med = -167.33 mm`、`pz0_med = 209.76 GeV`。
  - **严格 `test_pResolution` 9 层 P/F/S（`19,981/20,000` evts，`chi2/NDF < 20, r_max^smt < 90 mm, NDF > 9`，100 bins in `[-1.2, 1.2]`）**：S1L0–S3L2 raw entries 依次为 `70,221 / 69,560 / 69,203 / 69,437 / 68,901 / 68,785 / 68,650 / 68,235 / 67,753`（finite smoothed entries `68,155` 至 `67,363`，所有 9 层均呈尖锐零中心主峰且完全消除 `U0` 在 `-0.9` 至 `-0.3` 的宽低动量塌陷平台）。
- **`110033` 2-Track 与 POCA（10,000/10,000 evts）**：
  - `3st_fwd`：Eff `69.069%`（`11,875/17,193`），Fake `12.483%`，Dup `0.067%`，cMis `0.531%`（`63/11,875`），Half-Tail `7.747%`（`920/11,875`），`p_rel_err` median `-0.0258` / `IQR68 = 0.1486`；`mr_reduce` `c2r_os = 64.435%`（`4,600/7,139`）；`dp_pair`（`7,097` OS pairs）2-trk `60.829%`、OS `60.251%`（`4,276`）、SS `0.550%`（`19 pp + 20 mm`）、Swap `0.028%`（`2`）。
  - **POCA 顶点重建**：`3st_fwd` 重建 `5,544` 顶点（`55.440%`），`z_med = -586.90 mm`、`z_POCA - z_truth` median `26.16 mm`（`IQR68 = 174.63 mm`）、`chi2_med = 0.446`、`pz0_med = 55.56 GeV`。

#### (3) Overlay Tier-2 7 区域效率（36 Shards，`908,731` Events）

| 区域 | 分母事件数 | `U0` (`official/master`) C2R [%] | `R7` (`mr_integration`) C2R [%] | **New Default ON C2R [%]** | `008749` Data / `10004X` MC [%] |
| --- | ---: | ---: | ---: | ---: | --- |
| Global | `908,731` | `92.217` | `93.198` | **`93.198`** (`846,917`) | `93.759` / `92.966` |
| `16 mm` Crater `[13,21] mm` | `130,053` | `92.315` | `93.090` | **`93.090`** (`121,066`) | `93.742` / `92.823` |
| `|Δy0| < 8 mm` | `155,257` | `90.453` | `92.407` | **`92.406`** (`143,467`) | `93.159` / `92.099` |
| `|Δy0| >= 25 mm` | `475,010` | `92.750` | `93.499` | **`93.499`** (`444,130`) | `94.022` / `93.281` |
| Close Pair `Δr1 < 5 mm` | `6,879` | `88.298` | `90.638` | **`90.638`** (`6,235`) | `93.121` / `89.785` |
| Mid `Δr1 [5, 20) mm` | `90,676` | `92.659` | `93.856` | **`93.856`** (`85,105`) | `94.421` / `93.661` |
| Wide `Δr1 >= 20 mm` | `811,176` | `92.199` | `93.146` | **`93.146`** (`755,577`) | `93.700` / `92.912` |

#### (4) Real Data 全段（2024 `015849` & 2025 `020012` `FASERNU-05` PixelPreshower）

| 数据集与模式 | 配置 | Entries（0 重复） | 分支数 | Total Long Tracks | 中位 $p$ [GeV] | 中位 $\chi^2/\text{NDF}$ |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `015849` `4st_merge` | **Rot Default ON** | `20,468` | `591` | **`20,478`**（`10,480+ / 9,998-`） | **`406.42`** | **`1.0969`** |
| `015849` `4st_merge` | `--no-geometryRotation` | `20,448` | `591` | `20,507`（`10,331+ / 10,176-`） | `364.68` | `1.1761` |
| `015849` `3st_fwd` | **Rot Default ON** | `19,588` | `591` | **`19,480`** | **`338.04`** | **`1.0110`** |
| `015849` `3st_fwd` | `--no-geometryRotation` | `19,474` | `591` | `19,375` | `239.54` | `1.1486` |
| `020012` `4st_merge` | **Rot Default ON** | `11,480` | `618` | **`11,491`**（`4,814+ / 6,677-`） | **`150.97`** | **`1.2117`** |
| `020012` `4st_merge` | `--no-geometryRotation` | `11,660` | `618` | `11,659`（`4,946+ / 6,713-`） | `158.39` | `1.3679` |
| `020012` `3st_fwd` | **Rot Default ON** | `11,238` | `618` | **`11,164`** | **`143.83`** | **`1.0981`** |
| `020012` `3st_fwd` | `--no-geometryRotation` | `11,158` | `618` | `11,082` | `134.77` | `1.2042` |

- **`020012`（`FASERNU-05` PixelPreshower）逐事件匹配验证（`10,836` 共同单径迹事件）**：
  - 全部 12 个 PixelPreshower / PreshowerScint 外推分支（`Track_{X,Y}_atPixelLayer0..3`、`Track_{X,Y}_atPreshower{Front,Rear}`）`11,491/11,491` 有效有限值，物理 FASER 坐标覆盖完全一致（例如 `PixelLayer0 X` 均值 `-3.581 mm` / std `64.100 mm` vs unrot `-3.217 mm` / `65.568 mm`；`Y` 均值 `1.988 mm` / std `68.895 mm` vs unrot `1.054 mm` / `69.084 mm`）。
  - 逐事件匹配中位绝对差：精细弯曲方向 `|Y_rot - Y_unrot|` 仅 **`1.39–5.00 µm`**（`L0 2.96 µm`、`L1 3.48 µm`、`L2 4.07 µm`、`L3 4.61 µm`、`PS-F 1.39 µm`、`PS-R 5.00 µm`）；粗坐标方向 `|X_rot - X_unrot|` 仅 **`0.127–0.152 mm`**（`L0 0.138 mm`、`L1 0.142 mm`、`L2 0.146 mm`、`L3 0.150 mm`、`PS-F 0.127 mm`、`PS-R 0.152 mm`）。

### 3.8 验收图集（全部 6 张英文 `faser-mpl-style` 图）

完整产物索引：[all_figures.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/all_figures.pdf)、[figure_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/figure_index.json)、[bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/bin_counts.json)、[validation_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/validation_summary.json)。6 张图均已逐张目视核对与 `validation_summary.json` 逐数一致。

![Muon MC 100116/100117 Resolution, Efficiency and Charge Asymmetry](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/figures/fig01_muon_resolution_charge.png)

![Dark Photon 110051 Full 20k Exact test_pResolution 9-Layer P/F/S](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/figures/fig02_darkphoton_110051_9layer_pfs.png)

![Dark Photon 110051/110033 2-Track Pair Performance and POCA Vertexing](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/figures/fig03_darkphoton_110051_110033_poca.png)

![Overlay Tier-2 36-Shard 2-Track Efficiency vs Separation](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/figures/fig04_overlay_2track_separation.png)

![Real Data 015849 and 020012 Full-Segment Spectra and PixelPreshower Benchmark](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/figures/fig05_realdata_015849_020012_pixelpreshower.png)

![3-Way Branch Parity Scorecard](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/figures/fig06_branch_parity_summary.png)

---

## 四、阶段性结论

### 事实（经代码、构建与统计直接验证）

1. **分支干净且历史无损**：`feat/georotation-tracking-mr`（`HEAD = 17d5d485`）在原封不动保留 `sazhang/geometryRotation-beforeXingMerge`（`5d881eb6`）之上叠加 8 个原子 commits，净改 53 文件（41M + 12A），8 个相邻文件 `0` diff，10 个禁用符号 `0` 出现。
2. **编译前全文件审计有效拦截真实缺陷**：16 单元独立审阅在首次编译前拦截 12 项 P0/P1 缺陷（含 `HEPMC3` 必现编译错、ACTS `v32.0.2` 单测必败、`PathResolver.FindDataFile` 运行时崩、`ServiceHandle` 线程竞争与 `navDir` 反向粒子错误），全部复审清零；随后 Tier-2 8/8 逐 commit 构建、Tier-3 236-package 清洁构建与 8/8 CTests、本地烟雾门禁 S1–S5 全部一次通过。
3. **默认开启即达全量物理验收标准，回退逐比特无损**：在零额外 tracking flags 下，Muon 100k（`cMis` 降 `7.3×–9.6×`、`|Δ_asym| = 0.019%`）、Overlay 908,731 evts（Global `93.198%`、`16 mm` 区域 `93.090%`、近对 `Δr1 < 5 mm` `+2.34 pp`）及 Real Data `020012`（`11,491` tracks、`11,480` entries）与 Stage 10 `R7_all_stage09` 达到 **`0.000 pp` / `+0` tracks** 精确对齐；Dark Photon `110051` / `110033` 在生产默认 `muon=13` 假设下优于 Stage 10 电子假设，POCA 顶点与 `FASERNU-05` PixelPreshower（10,836 匹配径迹 `|ΔY| = 1.39–5.00 µm`）全部工作于物理 FASER 坐标系；`--no-geometryRotation` 叠加 legacy flags 与 `official/master` 保持 `0-ULP` 逐比特一致，且非法半旋转配置均在初始化前 fail-fast 终止。

### 假设与待确认项

1. **CVMFS DBRelease 材料图部署**：当前通过包内随附的 `data/material-maps-alma9-rotated-rowmajor.json.gz`（`2.2 MB`）实现开箱即用；待后续正式将 `material-maps-alma9-rotated-rowmajor.json` 部署至 `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/` 后，`RotatedMaterialMap.py` 将按优先级自动优先选用 CVMFS 版本而无需再改代码。
2. **极端致密 EM 簇射事件耗时（`110051` 19/20,000 = `0.095%`）**：该 19 例在 4-CKF（含 backward）重建中触发组合爆炸超过 `1200 s`，与未旋转分支在致密 EM 样本中出现的组合耗时现象同属 CKF 组合搜索复杂度问题，并非几何旋转引入的崩溃；本 MR 范围内未引入未验证的 `SeedPreFilter` / `SeedImprovedDedup` 剪枝，留待后续独立跟踪性能 MR 专题优化。
3. **范围外遗留消费者**：`faserMDC_reco.py`、`NeutrinoSearchAlg.cxx`、`TwoTrackOverlayNTuplerAlg`、`CKF2Alignment.py` 及离线材料图生成工具等未在本 MR 中改造，已在 `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md` 明确列明。

---

## 五、下一步计划

1. **用户明确授权后执行 Git Push（本阶段严禁自动 push）**：
   - 推送至个人 fork（`origin`：`ssh://git@gitlab.cern.ch:7999/xcheng/calypso.git`，或 HTTPS `https://gitlab.cern.ch:8443/xcheng/calypso.git`）或合作组指定的共享分支（严禁 force-push，严禁未经授权推送至 `official` 或 `sazhang`）：
     ```bash
     git -C /tmp/sazhang_mr_wt push -u origin feat/georotation-tracking-mr
     ```
2. **在 GitLab 提交合作者 MR**：
   - 直接复制 [08_sazhang_combined_georotation_tracking.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/docs/mr_descriptions/08_sazhang_combined_georotation_tracking.md) 作为 MR 正文，目标分支指向 `faser/calypso:master`（或与 Saimeng Zhang 共同指定的协作分支），附上 [all_figures.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/all_figures.pdf) 作为物理验收材料。
3. **独立提交无关 MR**：MR3（Reduced VetoNu Charge）与 MR4c（Cable-Mapped Blinding）继续沿用 [docs/mr_descriptions/](file:///eos/home-x/xcheng/FASER/geoRotation_test/docs/mr_descriptions/) 中的独立分支单独推进，避免与本几何旋转与 tracking MR 耦合。
