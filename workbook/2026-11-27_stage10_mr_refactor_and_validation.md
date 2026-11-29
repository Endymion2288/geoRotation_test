# Stage 10：FASER Calypso Geometry Rotation 与 Tracking MR 拆分重构及全矩阵性能验证报告

- **日期**：2026-11-27（Wave 4 全量 HTCondor 验证与 `faser-mpl-style` 出图定稿：2026-11-29）
- **上游官方基线**：`official/upstream-master` = `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`（`faser/calypso/master`，Athena `24.0.41`，`x86_64-el9-gcc13-opt`）
- **历史对照源分支（只读备份，已核验零改动）**：`/eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1` 分支 `fix/latest-seed-momentum-for-sazhang`，`HEAD = d0143aff8c181ed580536886b2636e392b833dca`（`git status --short` 为空）
- **主验证分支与独立安装**：`mr/integration` @ `e74961b0caf0`（[tier3_full_build.log](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/tier3_full_build.log)），standalone EOS 安装 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/run`；纯旋转官方发布镜像分支 `feature/acts-geometry-rotation` == `mr/geo-rotation` @ `c6efcb2e2729`，standalone EOS 安装 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr1_geo_rotation/run`
- **结果总目录**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/`
- **架构设计蓝图**：[06_mr_refactor_blueprint.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/roadmap/06_mr_refactor_blueprint.md)

---

## 1. 阶段目标

1. **按真实功能边界拆分重构 41 个源变更文件**：将备份分支 `d0143aff` 中混杂在 7 个 commits、41 个变更文件（35M / 6A，+2927 / -1226 行，6 个 packages）里的功能，拆分为 **7 个高内聚、可独立编译测试、零半旋转非法状态的 MR 分支**（`MR1`, `MR2`, `MR3`, `MR4a–MR4d`）及官方可提交镜像 `feature/acts-geometry-rotation`，并在 `mr/integration` 上完成确定性有序合入。
2. **实现“双端比特闭环（Bitwise Sandwich）”**：
   - **下界兼容闭环（Gate C0 / C1 / C2）**：`mr/geo-rotation` 与 `mr/integration` 在所有新功能默认关闭（`GeometryRotation=False`、全部 `FaserActs.*` 默认 `False`、`SeedBFieldTesla=0.55 T`）时，相对官方 `master` (`9efc808c`) 实现 `0-ULP` 比特一致（`mr/integration` 仅允许并逐项记录已定位 bug-fix 预期差异）。
   - **上界性能闭环（Gate C3）**：`mr/integration` 开启 Stage 09 推荐组合与 Reduced Charge 预设时，与未改动备份 `d0143aff` 实现 `0-ULP` 比特闭环。
   - **多实例加速闭环（Gate C4）**：单遍多实例 `matrix_tracking_runner.py` 相对单臂独立进程实现 `0-ULP` 比特一致。
3. **完成全矩阵 HTCondor 性能验收（Gate P1）与 `faser-mpl-style` 英文汇报图集**：在冻结 `mr_integration/run` 上覆盖 **Muon MC（150k × 3st/4st × 16 臂）、Dark Photon MC（110051 20k × 3st/4st × 22 臂、110033 10k × 16 臂、110038 19,999/20k 密集 EM × 4 臂 + TI12MC05 PixelPreshower）、Overlay Tier-2 36 shards（908,731 事件 × 16 臂 + Jul8 基准）、2022–2026 Real Data & MC24 GENIE（RAW→xAOD→PHYS、Cluster-Jaccard 同径迹配对、Reduced VetoNu Charge 与 CaloNu 盲化）**，交付全套英文图表、多页 PDF 与可复现 bin counts。

---

## 2. 工作内容

### 2.1 完整 MR 拆分方案（Deliverable 1）

在共享 Calypso 仓库 `/eos/home-x/xcheng/FASER/calypso` 中，以官方 `9efc808c` 为基线创建 7 个功能 MR 分支、1 个发布镜像分支和 1 个集成验证分支：

| MR ID | 分支名 | 基线 | 所属主线 | 涉及 Packages | 原子 Commit 数 | 构建层级与 EOS 固化路径 | 独立验收状态 |
| --- | --- | --- | --- | --- | :---: | --- | --- |
| **MR1** | `mr/geo-rotation`（镜像 `feature/acts-geometry-rotation`） | `9efc808c` | 纯 ACTS 几何旋转（随仓打包 2.2 MB 旋转材料图） | `CalypsoConfiguration`, `FaserActsGeometryInterfaces`, `FaserActsGeometry`, `FaserActsKalmanFilter`, `FaserActsVertexing`, `RootWriterTools`, `NtupleDumper`, `Reconstruction` | 7 | Tier-3 236-pkg 独立全量：`mr1_geo_rotation/run` | 6/6 CTests PASS；Gate C0 `0-ULP` |
| **MR3** | `mr/vetonu-reduced-charge` | `9efc808c` | Reduced VetoNu Charge 与多时期/MC Timing 预设 | `NtupleDumper` | 3 | Tier-2 overlay：`mr3_reduced_charge/run` (27 MB) | 1/1 CTest PASS；Gate C1 10/10 PASS |
| **MR4a** | `mr/fix-writers-and-cli` | `9efc808c` | Real-Data Writer 崩溃、`TTree` 泄漏、`rMax_fit` 越界、CLI 与 4-st `MergeTrackCfg` 修复 | `Reconstruction`, `FaserActsKalmanFilter`, `RootWriterTools`, `NtupleDumper` | 4 | Tier-2 overlay：`mr4a_writers_cli/run` (180 MB) | 0 SIGSEGV；`100116` 0-ULP；CLI 3/3 PASS |
| **MR4b** | `mr/fix-thread-safety` | `9efc808c` | 消除 `CircleFitTrackSeedTool` 静态 map 与 `POCA` 可变状态/越界 | `FaserActsKalmanFilter`, `FaserActsVertexing` | 2 | Tier-2 overlay：`mr4b_thread_safety/run` (175 MB) | `libchecker` 0 告警；双 CKF2 0-ULP |
| **MR4c** | `mr/fix-cable-mapped-blinding` | `9efc808c` | 基于 `WaveformCableMappingTool` 的 2022–2026 / CaloNu 真实数据盲化 | `NtupleDumper` | 1 | Tier-2 overlay：`mr4c_blinding/run` (27 MB) | 默认 0-ULP；盲化 100% 匹配真值 |
| **MR4d** | `mr/infra-tracking-config` | `mr/fix-thread-safety` | `AbsPdgHypothesis`、强子 `pdgToCharge` 修正与 `FaserActs.*` 配置基础设施 | `CalypsoConfiguration`, `FaserActsKalmanFilter`, `RootWriterTools` | 3 | Tier-2 overlay：`mr4d_tracking_config/run` | 1/1 CTest PASS；Guard G5 PASS |
| **MR2** | `mr/tracking-improvements` | `mr/infra-tracking-config` | 独立于几何旋转的追踪重建算法改进（支持旋转/未旋转双系，含未旋转极点 SPD Jacobian 与物理系 `SeedStripFieldFit`） | `CalypsoConfiguration`, `FaserActsKalmanFilter` | 7 | Tier-2 overlay：`mr2_tracking_improvements/run` | 3/3 CTests PASS；426/426 brs 0-ULP vs MR4d；Guard G3 PASS |
| **INT** | `mr/integration` | `9efc808c` + 7 ordered merges + 1 glue | 全栈集成与全矩阵验证主分支 | 全部上述 Packages | 7 merges + 1 glue | Tier-3 236-pkg 独立全量：`mr_integration/run` | 10/10 CTests；Guards G1–G5；Gates C2/C3/C4 全通过 |

### 2.2 分支依赖有向无环图与精确 Commit SHAs（Deliverable 2）

```mermaid
flowchart LR
    UP["official/upstream-master<br/>9efc808c"]
    BK["BACKUP UNTOUCHED (Read-Only)<br/>fix/latest-seed-momentum-for-sazhang<br/>d0143aff"]

    UP --> MR1["MR1: mr/geo-rotation<br/>db940c06..c6efcb2e (7 commits)"]
    MR1 -.->|"exact fast-forward mirror"| PUB["feature/acts-geometry-rotation<br/>c6efcb2e"]

    UP --> MR3["MR3: mr/vetonu-reduced-charge<br/>41a0b416..2b5ba452 (3 commits)"]
    UP --> MR4a["MR4a: mr/fix-writers-and-cli<br/>79b05535..8c49a1d0 (4 commits)"]
    UP --> MR4b["MR4b: mr/fix-thread-safety<br/>a31e021a..fdbcf03c (2 commits)"]
    UP --> MR4c["MR4c: mr/fix-cable-mapped-blinding<br/>317df2f6 (1 commit)"]

    MR4b --> MR4d["MR4d: mr/infra-tracking-config<br/>8723eecd..faf10171 (3 commits)"]
    MR4d --> MR2["MR2: mr/tracking-improvements<br/>0361cff5..529446e9 (7 commits, 0 GeoRot dep)"]

    MR4a -->|"1. ac087408"| INT["mr/integration<br/>7 ordered --no-ff merges + glue e74961b0"]
    MR4b -->|"2. e1588084"| INT
    MR4c -->|"3. afe6c705"| INT
    MR4d -->|"4. a8d5f3fb"| INT
    MR2  -->|"5. 310bab20"| INT
    MR3  -->|"6. ce453c86"| INT
    MR1  -->|"7. 72331d7b"| INT
```

备份完整性实测命令与结果：
- `git -C /eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1 rev-parse HEAD` → `d0143aff8c181ed580536886b2636e392b833dca`（零修改，`git status --short` 为空）。
- `git -C /eos/home-x/xcheng/FASER/calypso rev-parse mr/geo-rotation feature/acts-geometry-rotation` → 二者均为 `c6efcb2e27290871671ad18972e760de1395c0b0`。

### 2.3 全量 27+7+1 Commit 映射与 41 文件 100% 溯源表（Deliverable 3）

#### 2.3.1 全部 27 个原子 Commits + 7 个 `--no-ff` Merge Commits + 1 个 Integration Glue Commit

| 分支 | 序号 | 精确 Commit SHA | Conventional Commit Subject |
| --- | :-: | --- | --- |
| **MR1** `mr/geo-rotation` (`feature/acts-geometry-rotation`) | C1 | `db940c06` | `feat(geometry): add frame transform helpers, runtime GeometryRotation context and rotated B-field wrapper` |
| | C2 | `1a287b97` | `feat(geometry): wire GeometryRotation property through TrackingGeometrySvc, alignment algs and volume/layer builders` |
| | C3 | `d281c586` | `feat(geometry): add TrackingGeometry.GeometryRotation flag, rotated material map resolver and frame validator` |
| | C4 | `ca171985` | `feat(kalman): adapt CKF2, KalmanFitterTool, CircleFitTrackSeedTool and seed angular Jacobian to GeometryRotation` |
| | C5 | `d29e5061` | `feat(writers): adapt ACTS seed, summary and states ROOT writers to GeometryRotation` |
| | C6 | `3a75690a` | `feat(vertexing,ntuple): adapt POCA vertexing, FASERNU-05 PixelPreshower and NtupleDumper output frame to GeometryRotation` |
| | C7 | `c6efcb2e` | `feat(reco): expose --geometryRotation and --materialMap CLI options and document rotated ACTS frame` |
| **MR3** `mr/vetonu-reduced-charge` | C1 | `41a0b416` | `feat(ntuple): add cable-mapped two-tier reduced VetoNu charge, TIMING_SHIFTED handling and diagnostic branches` |
| | C2 | `b613f2c7` | `feat(ntuple): add period- and MC-aware reduced VetoNu charge timing presets and unit tests` |
| | C3 | `2b5ba452` | `feat(ntuple): expose reduced VetoNu charge timing preset and override CLI flags in faser_ntuple_maker` |
| **MR4a** `mr/fix-writers-and-cli` | C1 | `79b05535` | `fix(reco,ntuple): fix CLI arg typos, deprecated --overflowFilt crash and 4-station IFT MergeTrackCfg wiring` |
| | C2 | `be2f4de0` | `fix(writers): guard null TrackerSimData on real data and fill reco seed params unconditionally` |
| | C3 | `d021fe28` | `fix(kalman,writers): fix TTree double-allocation leaks, rMax_fit stack OOB, seedNumber underflow and log hygiene` |
| | C4 | `8c49a1d0` | `feat(writers): add optional seed_nr and per-track measurement diagnostic branches to SummaryWriter` |
| **MR4b** `mr/fix-thread-safety` | C1 | `a31e021a` | `fix(kalman): remove static event maps from CircleFitTrackSeedTool for thread and cross-event safety` |
| | C2 | `fdbcf03c` | `fix(vertexing): remove mutable state, fix candidate loop OOB and covariance scaling bounds in POCA tool` |
| **MR4c** `mr/fix-cable-mapped-blinding` | C1 | `317df2f6` | `fix(ntuple): use WaveformCableMappingTool channels and configurable threshold for real-data blinding` |
| **MR4d** `mr/infra-tracking-config` | C1 | `8723eecd` | `feat(kalman,writers): add configurable AbsPdgHypothesis and fix hadron pdgToCharge sign lookup` |
| | C2 | `3209a948` | `feat(kalman): expose CKF material-effect switches and configurable KF/Seed thresholds with master defaults` |
| | C3 | `faf10171` | `feat(kalman): add FaserActs ConfigFlags, non-clobbering CKF2Cfg kwargs and effective-config logging` |
| **MR2** `mr/tracking-improvements` | C1 | `0361cff5` | `fix(kalman): add candidate-isolated CKF smoothing option (IsolateCandidateSmoothing) with unit test` |
| | C2 | `ac9c30a7` | `fix(seeding): add FixGetYNaN numerical stability guard and NaN-safe seed comparator` |
| | C3 | `f8cdbb86` | `feat(seeding): add UseLocalTangent analytical circle tangent seed direction option` |
| | C4 | `e2c5269a` | `feat(seeding): add configurable SeedBFieldTesla effective dipole field parameter (experimental 0.473662 T preset)` |
| | C5 | `66996139` | `fix(seeding): add frame-independent FixSeedLocCovariance option correcting swapped covLoc0/covLoc1` |
| | C6 | `cb8b287b` | `feat(seeding): add frame-agnostic UseAnisotropicSeedAngles with SPD pole-regularized unrotated Jacobian` |
| | C7 | `529446e9` | `feat(seeding): add frame-agnostic exploratory SeedPreFilter, SeedImprovedDedup and FASER-frame SeedStripFieldFit` |
| **INT** `mr/integration` | M1–M7 | `ac087408`, `e1588084`, `afe6c705`, `a8d5f3fb`, `310bab20`, `ce453c86`, `72331d7b` | 依序 `--no-ff` 合入：`MR4a` → `MR4b` → `MR4c` → `MR4d` → `MR2` → `MR3` → `MR1` |
| | Glue | `e74961b0` | `chore(integration): unify rotated/unrotated angular covariance dispatch and effective-config metadata` |

#### 2.3.2 原始 41 个变更文件到重构 MR 的 100% 溯源表

| # | 原始文件路径 (`b28f02da..d0143aff`) | 类型 | 目标 MR (Commit SHA) | 关键重构改进 |
| -: | --- | :-: | --- | --- |
| 1 | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py` | MIXED | MR1 (`c6efcb2e`), MR4a (`79b05535`) | 拆分 `--geometryRotation`/`--materialMap` 与 `{args.cond}` 修复 |
| 2 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsFrameTransforms.h` | Clean | MR1 (`db940c06`) | 删除全部 `= true` 默认参，编译期防半旋转（Guard G6） |
| 3 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsGeometryContext.h` | Clean | MR1 (`db940c06`) | 默认值改为 `bool geometryRotation{false}` |
| 4 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FASERMagneticFieldWrapper.h` | Clean | MR1 (`db940c06`) | `= delete` 零参构造，强制传 `fgctx`/`bool rotated` |
| 5 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsDetectorElement.h` | Clean | MR1 (`1a287b97`) | `getDefaultTransformMutexed(bool rotated)` 显式化 |
| 6 | `Tracking/Acts/FaserActsGeometry/src/FaserActsDetectorElement.cxx` | Clean | MR1 (`1a287b97`) | `storeTransform()` 改为读 `gas->geometryRotation()` |
| 7 | `Tracking/Acts/FaserActsGeometry/src/CuboidVolumeBuilder.cxx` | Clean | MR1 (`1a287b97`) | 全部 volume/layer 构造由 `fgctx->geometryRotation` 控制 |
| 8 | `Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx` | Clean | MR1 (`1a287b97`) | 全部 dipole/scint/layer 构造由 `fgctx->geometryRotation` 控制 |
| 9 | `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.cxx` | Clean | MR1 (`d281c586`) | `FASERMagneticFieldWrapper(getNominalGeometryContext())` |
| 10 | `Tracking/Acts/FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.cxx` | Clean | MR1 (`d281c586`) | 沿 `beamCoord` (`x` vs `z`) 双系边界检查 |
| 11 | `Tracking/Acts/FaserActsGeometry/python/ActsGeometryConfig.py` | Clean | MR1 (`d281c586`) | 传播 `GeometryRotation` 并接入材料图嗅探器（G1/G2） |
| 12 | `Tracking/Acts/FaserActsGeometry/python/RotatedMaterialMap.py` | Clean | MR1 (`d281c586`) | 随仓 `.json.gz` 解压 + `verifyMaterialMapFrame()`（绝不回退） |
| 13 | `Tracking/Acts/FaserActsGeometry/doc/master_integration.md` | Clean | MR1 (`c6efcb2e`) | 更新为运行时开关与未改造下游消费者清单 |
| 14 | `Tracking/Acts/FaserActsKalmanFilter/CMakeLists.txt` | Clean | MR4d (`8723eecd`), MR2 (`0361cff5`, `529446e9`) | 注册 3 个独立单元测试 |
| 15 | `Tracking/Acts/FaserActsKalmanFilter/doc/candidate_smoothing.md` | Clean | MR2 (`0361cff5`) | 更新默认 `False` 说明 |
| 16 | `Tracking/Acts/FaserActsKalmanFilter/test/CandidateIsolatedSmoothing_test.cxx` | Clean | MR2 (`0361cff5`) | 零旋转依赖隔离平滑单测 |
| 17 | `Tracking/Acts/FaserActsKalmanFilter/src/ParticleHypothesisHelpers.h` | Clean | MR4d (`8723eecd`) | 修复强子电荷符号并加白名单 Guard G5 |
| 18 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFinderFunction.h` | Clean | MR4d (`3209a948`) | 暴露 `multipleScattering`/`energyLoss`（默认 `true`） |
| 19 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFinderFunction.cxx` | Clean | MR4d (`3209a948`) | 同上 |
| 20 | `Tracking/Acts/FaserActsKalmanFilter/src/FaserActsKalmanFilterAlg.cxx` | Clean | MR1 (`ca171985`) | `FASERMagneticFieldWrapper(fgctx)` |
| 21 | `Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.h` | Clean | MR4d (`8723eecd`) | `AbsPdgHypothesis=13` 属性 |
| 22 | `Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx` | MIXED | MR4a (`d021fe28`), MR4d (`8723eecd`) | 去 `std::cout` 刷屏 + `AbsPdgHypothesis`（丢弃空白噪音 H5） |
| 23 | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.h` | MIXED | MR4a (`d021fe28`), MR4d (`8723eecd`, `3209a948`), MR2 (`0361cff5`) | `IsolateCandidateSmoothing` C++ 默认改为 `false` |
| 24 | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.cxx` | MIXED | MR1 (`ca171985`), MR4a (`d021fe28`), MR4d (`8723eecd`, `3209a948`), MR2 (`0361cff5`) | 按 hunk 完整解耦旋转、`seedNumber` 下溢、假设、材料与隔离平滑 |
| 25 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.h` | MIXED | MR4d (`8723eecd`, `3209a948`) | `PascalCase` 规范化 `RefitCovarianceScale`/`OriginOffsetMm` |
| 26 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx` | MIXED | MR1 (`ca171985`), MR4a (`d021fe28`), MR4d (`8723eecd`, `3209a948`) | 补齐 L4 `getUnbiasedResidual` `TSOS4Residual` 物理坐标转回 |
| 27 | `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py` | MIXED | MR1 (`ca171985`), MR4a (`8c49a1d0`), MR4d (`faf10171`), MR2 (`0361cff5..529446e9`), INT (`e74961b0`) | 废弃混绑 `legacySwappedCovLoc`，拆分 `FixSeedLocCovariance` + `UseAnisotropicSeedAngles` 四模式调度 |
| 28 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.h` | MIXED | MR4b (`a31e021a`), MR4d (`8723eecd`, `3209a948`), MR1 (`ca171985`), MR2 (`ac9c30a7..529446e9`) | 删除静态 map、删除 3 参旧 `get_params`、新增 SPD 极点 Jacobian 属性 |
| 29 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.cxx` | MIXED | 同上 + INT (`e74961b0`) | `SeedStripFieldFit` 重构至物理 FASER 系（0 旋转依赖）；Guards G3/G4 |
| 30 | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.h` | Clean | MR1 (`d29e5061`) | 接入 `m_trackingGeometryTool` |
| 31 | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.cxx` | MIXED | MR1 (`d29e5061`), MR4a (`be2f4de0`), MR4d (`8723eecd`) | 拆分旋转、Real-Data 空指针防崩溃与强子电荷查询 |
| 32 | `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.h` | Clean | MR4a (`8c49a1d0`) | 可选 `seed_nr` 与 11 个 `measurement*` 诊断 branch |
| 33 | `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` | MIXED | MR1 (`d29e5061`), MR4a (`be2f4de0`, `d021fe28`, `8c49a1d0`), MR4d (`8723eecd`) | 修复 `new TTree` 泄漏、Real-Data 防崩溃与旋转变换 |
| 34 | `Tracking/Acts/RootWriterTools/RootWriterTools/RootTrajectoryStatesWriterTool.h` | Clean | MR1 (`d29e5061`) | 接入 `m_trackingGeometryTool` |
| 35 | `Tracking/Acts/RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx` | MIXED | MR1 (`d29e5061`), MR4a (`d021fe28`), MR4d (`8723eecd`) | 修复 `new TTree` 泄漏、`rMax_fit[eSize]` 栈越界与旋转 `r/pT` |
| 36 | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.h` | MIXED | MR1 (`3a75690a`), MR4b (`fdbcf03c`) | 移除线程不安全 `mutable` 成员 + 旋转 `TrackPosition` |
| 37 | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.cxx` | MIXED | MR1 (`3a75690a`), MR4b (`fdbcf03c`) | 修复数组越界 `i+1<size`、cov 循环 `i<5` 与旋转表面 |
| 38 | `PhysicsAnalysis/NtupleDumper/python/NtupleDumperConfig.py` | Clean | MR3 (`b613f2c7`) | 多时期/MC `REDUCED_CHARGE_TIMING_PRESETS` |
| 39 | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` | MIXED | MR1 (`c6efcb2e`), MR3 (`2b5ba452`), MR4a (`79b05535`) | 补齐 L6 4-st `--CKFTrackType merge --useIFT` `MergeTrackCfg` 透传 |
| 40 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.h` | MIXED | MR4a (`79b05535`), MR1 (`3a75690a`), MR4c (`317df2f6`), MR3 (`41a0b416`) | 删除弃用死别名 `RotatedPhysicalAngles` |
| 41 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx` | MIXED | MR1 (`3a75690a`), MR4c (`317df2f6`), MR3 (`41a0b416`) | 三大独立功能行区（盲化、Reduced Charge、物理系输出与 PixelPS）完全隔离 |

- **排除的 2 个净零中间文件**：`Tracking/Acts/TrackFinders/TrackFinders/TruthBasedInitialParameterTool.{h,cxx}`（相对 `b28f02da` 净 diff 为 0）。
- **新增支撑/数据/单测文件**：`MR1` 随仓打包 2.2 MB `Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz`，并补齐 8 处 `FaserActsGeometryContext` 传播链（`IFaserActsTrackingGeometrySvc.h`, `FaserActsAlignmentStore.{h,cxx}`, `FaserActsTrackingGeometrySvc.{h,cxx}`, `FaserActsAlignmentCondAlg.cxx`, `FaserNominalAlignmentCondAlg.cxx`, `FaserActsTrackingGeometryTool.cxx`, `FaserActsMaterialTrackWriterSvc.cxx`, `FaserActsGeometryConfigFlags.py`, `FaserActsFrameTransforms_test.cxx`）；`MR4d` 新增 `FaserActsConfigFlags.py` 与 `ParticleHypothesisHelpers_test.cxx`；`MR2` 新增 `CircleFitTrackSeedFixes_test.cxx`；`MR3` 新增 `test_reduced_charge_config.py`。

### 2.4 完整配置属性表、Fail-Fast Guards 与元数据 Schema（Deliverable 4）

#### 2.4.1 统一 ConfigFlags / Gaudi 属性注册表（默认全部严格匹配官方 `master`）

| ConfigFlag / CLI 入口 | Gaudi 组件与属性 | 类型 | 官方 `master` 默认值 | 推荐 / 实验预设值 | 引入 MR | 日志与校验级别 |
| --- | --- | --- | --- | --- | :-: | --- |
| `TrackingGeometry.GeometryRotation` / `--geometryRotation` | `FaserActsTrackingGeometrySvc.GeometryRotation` | `bool` | `false` | `true`（旋转预设） | MR1 | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `TrackingGeometry.MaterialSource` / `--materialMap` | `FaserActsTrackingGeometrySvc.MaterialMapInputFile` | `string` | `"COOL"`（按 `GeometryRotation` 自动解析） | 随仓打包 / 显式验证路径 | MR1 | `INFO` + G1/G2 嗅探校验 |
| `NtupleDumperAlg` kwarg | `NtupleDumperAlg.OutputFaserFrame` | `bool` | `true` | `true` | MR1 | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.AbsPdgHypothesis` | `CKF2`/`CreateTrkTrackTool`/`KalmanFitterTool`/`CircleFitTrackSeedTool` `.AbsPdgHypothesis` | `int` | `13` ($\mu$) | `11` ($e$，Dark Photon) | MR4d | `INFO` + G5 白名单拦截 |
| `FaserActs.CkfMultipleScattering`, `CkfEnergyLoss` | `CKF2.CkfMultipleScattering`, `CkfEnergyLoss` | `bool` | `true`, `true` | 同左（消融可关） | MR4d | `INFO` |
| `CKF2Cfg` kwargs | `CKF2.MaxSharedClusters`, `MinNumberMeasurements`; `KalmanFitterTool.RefitCovarianceScale`, `OriginOffsetMm`; `CircleFitTrackSeedTool.std_cluster`, `OriginOffsetMm`, `BackwardOriginZMm`, `MinSeedClusters`, `MaxSharedSeedClusters` | `size_t`/`double` | `6`, `12`; `10.0`, `10.0`; `0.0231`, `10.0`, `2470.0`, `10`, `6` | 同左（显式化原硬编码） | MR4d | `INFO` |
| `CKF2Cfg` kwarg | `RootTrajectorySummaryWriterTool.writeMeasurements` | `bool` | `false` | 诊断需 hit 身份时设 `true` | MR4a | `INFO` |
| `NtupleDumperAlg` kwarg | `NtupleDumperAlg.BlindingVetoChargeThreshold` | `double` | `40.0` pC | `40.0` pC | MR4c | `INFO` |
| `FaserActs.IsolateCandidateSmoothing` | `CKF2.IsolateCandidateSmoothing` | `bool` | `false` | `true` (`stage09_recommended`) | MR2 | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.FixGetYNaN` | `CircleFitTrackSeedTool.FixGetYNaN` | `bool` | `false` | `true` (`stage09_recommended`) | MR2 | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.UseLocalTangent` | `CircleFitTrackSeedTool.UseLocalTangent` | `bool` | `false` | `true` (`stage09_recommended`) | MR2 | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.SeedBFieldTesla` | `CircleFitTrackSeedTool.SeedBFieldTesla` | `double` | `0.55` T | **`0.473662` T `[EXPERIMENTAL CONFIGURATION]`** | MR2 | 偏离 `0.55` 时输出 `[EXPERIMENTAL CONFIGURATION]` `WARNING` |
| `FaserActs.FixSeedLocCovariance` | `CKF2Cfg` → `CircleFitTrackSeedTool.covLoc0/1` | `bool` | `false` (`81.0`/`0.0361`) | `true` (`0.0361`/`81.0 mm²`) | MR2 | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |
| `FaserActs.UseAnisotropicSeedAngles` | 旋转系：`covPhi=1e-6`/`covTheta=8.41e-6`；未旋转系：`UsePhysicalSlopeCovariance=true`（SPD 极点正则化 $2\times 2$ Jacobian） | `bool` | `false` | `true` (`stage09_recommended`) | MR2+INT | `INFO` + G3/G4 四模式校验 |
| `FaserActs.SeedSigmaTy`, `SeedSigmaTx` | `CircleFitTrackSeedTool.SeedSlopeVarTy`, `SeedSlopeVarTx`, `SeedPoleFloor` | `double` | `1.0e-4`, `2.9e-4` rad (`1e-6`, `8.41e-6`, `8.7879e-3`) | 同左 | MR2 | `INFO` |
| `FaserActs.SeedPreFilter`, `SeedImprovedDedup`, `SeedStripFieldFit` | `CircleFitTrackSeedTool.{SeedPreFilter, SeedImprovedDedup, SeedStripFieldFit}` 及辅助阈值 | `bool` | `false`, `false`, `false` | **`[EXPERIMENTAL CONFIGURATION]`**（默认关闭，仅探索控制臂开启） | MR2 | 开启时输出 `[EXPERIMENTAL CONFIGURATION]` `WARNING` |
| `--timingPreset` / `NtupleDumperAlgCfg` | `VetoVetoNuTimeDifference`, `PreshowerVetoNuTimeDifference`, `PreshowerDig2ExtraOffset`, `ReducedChargeIntegrationTime`, `TimingShiftedOffsetNs`, `Dig2ChannelStart` | `double`/`int` | `data_default` (`33.165`, `53.625`, `0.0`, `35.0`, `16.0`, `16`) | `data_caloNu`, `data_2025`, `data_2026`, `mc` 自动选择 | MR3 | `INFO` + `FASER_EFFECTIVE_CONFIG_JSON` |

#### 2.4.2 Fail-Fast 非法状态拦截守卫（G1–G6）与 `FASER_EFFECTIVE_CONFIG_JSON` Schema

- **G1（材料图坐标系嗅探）**：`RotatedMaterialMap.py::verifyMaterialMapFrame()` 检查材料图首条 surface 的 `binUtility.transform`（旋转行主序为 `[0,0,1, 0,1,0, -1,0,0]` 且 `|translation[0]| > 100`；未旋转为 `rotation == null` 且 `|translation[2]| > 100`），与 `GeometryRotation` 错配即抛 `ValueError`（已在 MR1 与 Integration 负向实测 PASS）。
- **G2（禁止静默回退未旋转材料图）**：`GeometryRotation=True` 且材料图路径不存在时立即抛 `FileNotFoundError`（实测 PASS）。
- **G3（未旋转静态极点 `covPhi` 防护）**：`!rotated && !UsePhysicalSlopeCovariance && covPhi < 1e-3` 返回 `StatusCode::FAILURE`（实测 `rc=1` PASS）。
- **G4（旋转系禁止未旋转极点 Jacobian）**：`rotated && UsePhysicalSlopeCovariance` 返回 `StatusCode::FAILURE`（实测 `rc=1` PASS）。
- **G5（粒子假设白名单）**：`!isSupportedHypothesisPdg(AbsPdgHypothesis)`（仅允许 `{11, 13, 15, 211, 321, 2212}`）返回 `StatusCode::FAILURE`（实测 `AbsPdgHypothesis=999` `rc=1` PASS）。
- **G6（编译期半旋转防护）**：删除 `FaserActsFrameTransforms.h` 默认 `= true`、`FASERMagneticFieldWrapper()` 零参构造与 `Seed::get_params` 3 参旧重载。
- **结构化配置元数据 `FASER_EFFECTIVE_CONFIG_JSON`**（单行输出至日志并写入每 shard `run_manifest.json`）：包含 `schema_version=1`, `component`, `calypso_git_sha`, `geometry_rotation`, `material_map`, `faser_acts`（全量开关、有效 `covLoc`/`covPhi`/`covTheta`、`UsePhysicalSlopeCovariance`）, `reduced_charge`, `experimental_overrides`。

---

## 3. 详细数据

### 3.1 Tier-3 独立构建、CTest 与双端比特闭环门禁（Gates C0–C4）（Deliverable 6 前半）

所有独立验证均基于 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/` 下洁净构建（`CCACHE_DISABLE=1`，`libchecker_gccplugins.so` 0 告警）：

| 门禁 / 构建目标 | 分支 & Commit | 样本与范围 | 实测结果 | 证据产物 |
| --- | --- | --- | --- | --- |
| **Tier-3 Standalone `mr/geo-rotation`** | `c6efcb2e` (`236` pkgs) | 独立 `run/setup.sh`（无 overlay） | **6/6 CTests PASS**（含 `FaserActsFrameTransforms_test`, `FaserActsRotatedMaterialMap_test`, `FaserActsGeometryBoundary{_test,Rotated_test}`） | `mr1_geo_rotation/` |
| **Gate C0（MR1 关闭态兼容）** | `mr/geo-rotation` vs `base_9efc808c` | `100116` PHYS (200/50 evts)、`110051` PHYS (200/50 evts)、`015849` Real Data PHYS (200/50 evts)、`100116` diag (50 evts) | **`100% 0-ULP`（`max \|Δ\| = 0.0`）**：`100116` `522/522` brs、`110051` `522/522` brs、`015849` `591/591` brs、diag `427/427` brs；**0 例外** | [gate_c0_standalone_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr1_geo_rotation/gate_c0_standalone_summary.json) |
| **Gate C1（MR3 独立闭环）** | `mr/vetonu-reduced-charge` (`2b5ba452`) vs `9efc808c` & Ben 参考 | 10 样本共 `33,000` 事件（2022–2026 Data + MC24 GENIE） | 非 RC 分支 `459–616/459–616` **0 bit diffs**；相对 Ben 参考 **100.00% 一致**（`\|ΔQ_red\|<0.01 pC`，`<30 pC` 信号区 **0 分歧**）；2025/2026 Preshower 回退恢复 (`18.1→93.1 pC`, `0.26→91.6 pC`)；`1/1` CTest PASS | [gate_c1_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr3_reduced_charge/gate_c1_summary.json) |
| **MR4a / MR4b / MR4c / MR4d / MR2 独立冒烟** | `8c49a1d0`, `fdbcf03c`, `317df2f6`, `faf10171`, `529446e9` | `100116`, `110051`, `015849`, `015387` | MR4a：Real Data writers `0` SIGSEGV，`std::cout` `705→0`，4-st `MergeTrackCfg` PASS；MR4b：双 CKF2 0-ULP + `110051 eventID=10` 排序 UB 修复（`vertex_chi2 1.2625→0.0060`）；MR4c：盲化 100% 精确（`015849` `400/400` 消除 +85 误盲化，`015387` `393/393` 找回 4 漏盲）；MR4d/MR2：`426/426` brs 0-ULP vs MR4d，`3/3` CTests PASS | `mr4{a,b,c}_*/smoke_summary.json`, `mr2_*/smoke_and_parity_summary.json` |
| **Tier-3 Standalone `mr/integration`** | `e74961b0` (`236` pkgs, `2380 s`) | 独立 `run/setup.sh`（无 overlay） | **10/10 CTests PASS**；**Guards G1–G5 5/5 PASS**；CLI `--help` PASS | [gate_c2_c3_c4_standalone_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/gate_c2_c3_c4_standalone_summary.json) |
| **Gate C2（Integration 全关态）** | `mr/integration` (default OFF) vs `base_9efc808c` | `100116`, `110051`, `008749`, `015849` (200 evts overlay + 50 evts standalone) | 全部非预期差异分支 **`0-ULP`**；仅记录 3 项已定位修复差异：(1) MR4d `t_time`/`res_eT_fit`/`pull_eT_fit`（`pion()→muon()` 外推修正）；(2) MR4b `110051 eventID=10` `std::isfinite` 排序 UB 修复（其余 49/50 事件 0-ULP）；(3) MR3 改进 Reduced Charge 浮点 | [gate_c2_c3_c4_overlay_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/gate_c2_c3_c4_overlay_summary.json) |
| **Gate C3（Integration 全开态 vs 备份 `d0143aff`）** | `mr/integration` (`stage09_recommended`) vs `d0143aff` | `100116` (476 brs), `008749` (48 brs), `10004X` (48 brs), `015849` (595 brs), diag (`187+107+144`), `110051` (476 brs) | `100116`/`008749`/`10004X`/`015849`/diag **100% 0-ULP**；`110051` `474/476` 0-ULP，仅 `vertex_p0/p1` 存在 1-ULP IEEE-754 舍入（`~1e-13` 相对差，因 MR1 保留 `master` 的 `sqrt(px^2+py^2+pz^2)` 而非 `mom.norm()*1e3`） | 同上 |
| **Gate C4（多实例单遍闭合）** | `matrix_tracking_runner.py` vs `--single-arm` | `{100116, 110051}` × 8 臂 × `{summary(96), states(187), seeds(144)}` (200 evts) | **48/48 棵 TTree 100% `0-ULP`（`max \|Δ\| = 0.0`）** | 同上 |

### 3.2 Wave 4 性能测试矩阵与 HTCondor 执行清单（Deliverable 5）

- **计算环境与 Schedd 选择**：提交前实时运行 `condor_status -schedd` 与 `condor_q -name bigbird20.cern.ch -totals`（日志存档于 `wave4_mr_integration_e74961b0/schedd_{load,queue}_*.txt`），**硬编码排除 `bigbird21.cern.ch`**，所有批量与多核归约绘图作业均在兼容 EL9 + EosSubmit 且负载最低的 **`bigbird20.cern.ch`** 上执行；AFS `~/condor/geoRotation_test/stage10_mr_refactor/` 仅占 **`140 KB`**，所有临时 xAOD/states 在 worker scratch 归约后即刻删除，已完成归约的 Overlay 中间 `overlay_*_nt.root` 已核验 `overlay_tier2_36_16arm_summary.json` 完整后清理（`shards/overlay/` 由 **`16.7 GB` 压缩至 `5.5 MB`**；`analysis/` `44 MB`、`figures/` `12 MB`）。
- **HTCondor 完整批次与 Cluster ID 清单**（总计 2,236 个有效归约 shard，0 重复 `EventKey`，0 物理指纹失配）：

| 批次阶段 | Cluster IDs (`bigbird20.cern.ch`) | 覆盖内容与规格 | 最终状态 |
| --- | --- | --- | --- |
| Fail-Fast Canary v1 / v2 | `1587833`, `1587834` | 6 路代码路径（Muon、110051+E1–E3、Overlay、RAW→PHYS、PixelPS、Jaccard） | v2 **6/6 PASS** |
| Wave 4 主提交 (`condor_manifest.json`) | `1587835`–`1587844` (10 批次，1,100 jobs) | Muon MC 150k×2 modes×16 臂；110051 20k×2 modes×22 臂；110033 10k×16 臂；110038 20k×4 臂；Cross-Frame Paired + PixelPS；Overlay 36×16=576 jobs；Real Data RAW (20 jobs) + Ntuple/GENIE/Jaccard (50 jobs) | `batch02c` 160/160、`batch06` 576/576、`batch07` 20/20、`batch08` 50/50 一次性全通；超时密集事件按事件段与臂组细分重提 |
| 分片重提 Retry 1–5 (`condor_manifest_retry{1..5}*.json`) | `1587847`–`1587851`, `1587855`, `1587858`–`1587861`, `1587863`, `1587869` | 按 50–250 evts 与 2–3 臂组（`SAVE_ARM_IDS_CSV`）完成 `100044`/`110051`/`110033`/cross-pair 100% 覆盖及 `110038` `19,998/20,000` | 除 `110038_f03` `[864, 866)` 2-evt 作业 `1587869.7` 卡死 >7h 外全部 100% PASS |
| 1-Event 二分定位 & 对称排除 (`retry6`/`retry7`) | `1587977` (2×1-evt), `1587978` (2 替换分片) | 定位 `110038_f03` `source_entry=864` (`43.0 s` PASS) vs **`source_entry=865`**（未旋转 CKF2 密集 EM 簇射组合爆炸卡死 >335 s，强杀并记录）；将旋转臂 `[850,900)` 替换为 `[850,865)` (`44.0 s`) + `[866,900)` (`90.0 s`) | **`110038` 全部 4 臂严格对称覆盖相同 `19,999 / 20,000` 事件（`99.995%`）**，记录于 [skipped_extreme_events.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/skipped_extreme_events.json) |
| 8 核归约分析与 `faser-mpl-style` 绘图 | `1587980` (`710 s`, 8 CPUs, 16 GB), `1587982` (`--figures-only` 视觉精修) | `LCG_107` + `faser-mpl-style` 全量合并、`n_boot=1000` 聚类 bootstrap、11 张主图 + 单数据集图集 + 多页 PDF + `bin_counts.json` | **`ExitCode=0`，`0 B` stderr** |

> **极端事件 `110038_f03` `source_entry=865` 说明**：旋转臂（`R0_rot_only + R7_all_stage09`）在原 `[850,900)` 分片中**无卡顿完成了包含 `entry=865` 的全部 50 事件**，而未旋转臂（`U0_baseline + U7_all_mr2`）在 `entry=865` 单事件上因未旋转极点组合爆炸挂死 >7 小时。为确保 4 臂公平同分母比较，按指令对全部 4 臂严格对称排除 `("110038", "110038_f03", source_entry=865)`（原旋转分片备份保留于 `excluded_rotated_shards_backup/110038_f03_s3_s2`）。

### 3.3 Gate P1 全矩阵物理验证详细数据（Deliverable 6 后半）

#### 3.3.1 Muon MC（`100116` $\mu^+$, `100117` $\mu^-$, `100044` $\mu^+$ 5 mrad，各 50,000 事件 × 3-st & 4-st IFT）

| 数据集 / 模式 | 臂 ID | Single-Track Eff | Fake | Dup | Charge MisID | Left Tail $f(p<0.5)$ | $\text{med}(\frac{p-p_t}{p_t})$ | $\text{IQR}_{68}$ | $\text{med}(\chi^2/\text{ndf})$ |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`100116` $\mu^+$ 3-st** | `U0_baseline` | 78.09% | 11.57% | 0.00% | **0.31%** | 1.15% | -0.0761 | 0.0667 | 0.857 |
| (50,000 evts) | `R0_rot_only` | 78.47% | 11.58% | 0.00% | **0.04%** | **0.41%** | -0.0641 | **0.0505** | 0.807 |
| | `U7_all_mr2` | 78.54% | 11.76% | 0.00% | 0.16% | 1.24% | -0.0734 | 0.0642 | 0.707 |
| | `R7_all_stage09` | **78.66%** | 11.78% | 0.00% | **0.04%** | 0.46% | -0.0660 | 0.0520 | **0.699** |
| **`100116` $\mu^+$ 4-st IFT** | `U0_baseline` | 77.19% | 15.05% | 0.10% | 0.37% | 1.92% | -0.0736 | 0.0664 | 1.043 |
| (50,000 evts) | `R0_rot_only` | 77.37% | 14.69% | 0.01% | **0.02%** | **0.38%** | -0.0589 | 0.0456 | 0.925 |
| | `U7_all_mr2` | 77.37% | 15.31% | 0.01% | 0.26% | 1.21% | -0.0682 | 0.0498 | 0.913 |
| | `R7_all_stage09` | **77.42%** | 15.25% | 0.00% | **0.03%** | 0.39% | **-0.0582** | **0.0453** | **0.883** |
| **`100117` $\mu^-$ 3-st** | `U0_baseline` | 78.20% | 11.03% | 0.00% | **0.60%** | 1.75% | -0.0738 | 0.0728 | 0.848 |
| (50,000 evts) | `R0_rot_only` | 78.53% | 10.94% | 0.00% | **0.05%** | **0.49%** | **-0.0604** | **0.0528** | 0.793 |
| | `U7_all_mr2` | 78.58% | 11.20% | 0.00% | 0.31% | 2.00% | -0.0721 | 0.0717 | 0.705 |
| | `R7_all_stage09` | **78.71%** | 11.13% | 0.00% | **0.06%** | 0.54% | -0.0622 | 0.0542 | **0.693** |
| **`100117` $\mu^-$ 4-st IFT** | `U0_baseline` | 77.38% | 14.27% | 0.11% | 0.71% | 2.69% | -0.0715 | 0.0723 | 1.036 |
| (50,000 evts) | `R0_rot_only` | 77.57% | 13.99% | 0.00% | **0.05%** | **0.46%** | -0.0550 | 0.0468 | 0.910 |
| | `U7_all_mr2` | 77.54% | 14.53% | 0.01% | 0.59% | 1.86% | -0.0661 | 0.0551 | 0.912 |
| | `R7_all_stage09` | **77.64%** | 14.49% | 0.00% | 0.06% | 0.47% | **-0.0544** | **0.0464** | **0.866** |
| **`100044` $\mu^+$ 5 mrad 3-st** | `U0_baseline` | 78.24% | 5.91% | 0.00% | **4.32%** | **9.23%** | -0.0654 | 0.1602 | 0.783 |
| (50,000 evts) | `R0_rot_only` | 78.64% | 5.84% | 0.00% | **0.43%** | **1.19%** | **-0.0432** | **0.0688** | 0.720 |
| | `U7_all_mr2` | 78.42% | 5.92% | 0.00% | 3.82% | 9.31% | -0.0640 | 0.1676 | 0.711 |
| | `R7_all_stage09` | **78.78%** | 5.88% | 0.00% | **0.44%** | 1.24% | -0.0441 | 0.0696 | **0.685** |
| **`100044` $\mu^+$ 5 mrad 4-st IFT** | `U0_baseline` | 78.57% | 6.55% | 0.12% | **4.11%** | **8.56%** | -0.0601 | 0.1397 | 0.948 |
| (50,000 evts) | `R0_rot_only` | 78.94% | 6.48% | 0.02% | **0.20%** | **0.86%** | -0.0356 | 0.0444 | 0.817 |
| | `U7_all_mr2` | 78.74% | 6.58% | 0.02% | 3.65% | 8.33% | -0.0558 | 0.1065 | 0.874 |
| | `R7_all_stage09` | **78.98%** | 6.56% | 0.00% | **0.20%** | 0.88% | **-0.0353** | **0.0440** | **0.788** |

- **$\mu^- - \mu^+$ 电荷错号不对称性根除**：3-st 下从 `U0` 的 `0.60% - 0.31% = +0.29 pp` 降至 `R0` 的 `0.05% - 0.04% = +0.01 pp`（`R7` 为 `+0.02 pp`），高能段（`>300 GeV`）错号率降低约 **10 倍**；未旋转 `U7` 也通过 `U3_localtan` + `U5_covloc` + `U6_angcov` 将 3-st `100116`/`100117` 错号率减半（`0.31%→0.16%`, `0.60%→0.31%`）。
- **4-st IFT 动量分辨率进一步提升**：`100044` 在 `R7` 4-st 下 `IQR_68` 从 3-st 的 `0.0696` 缩窄至 **`0.0440`**（-37%），Charge MisID 进一步降至 **`0.20%`**，且 `U0` 下 `0.10–0.12%` 的 4-st duplicate rate 在 `R7` 下降至 **`0.00%`**。

#### 3.3.2 Dark Photon MC（`110051` 全 22 臂、`110033` 10k、`110038` 19,999/20k 密集 EM）

| 数据集 / 臂 ID | 臂说明 | Single Eff | 2-Track Pair Eff (C2R OS) | Fake | Dup | Charge MisID | Left Tail $f(p<0.5)$ | $\text{med}(\frac{p-p_t}{p_t})$ | $\text{IQR}_{68}$ | $\text{med}(\chi^2/\text{ndf})$ |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`110051` (20k, 3-st)** `U0_baseline` | 官方 `master` | 58.57% | **56.27%** | 28.19% | 0.32% | **9.53%** | **37.84%** | **-0.3532** | 0.3998 | 1.071 |
| `U1_smoothing` | +隔离平滑 | 58.57% | 56.27% | 28.19% | 0.32% | 9.53% | 37.84% | -0.3532 | 0.3998 | 1.071 |
| `U2_fixnan` | +`FixGetYNaN` | 58.56% | 56.27% | 28.20% | 0.32% | 9.53% | 37.84% | -0.3532 | 0.3998 | 1.071 |
| `U3_localtan` | +`UseLocalTangent` | 57.97% | 56.30% | 28.81% | 0.39% | 9.56% | 38.72% | — | — | — |
| `U4_seedb` `[EXP]` | +`B=0.473662 T` | 58.37% | 56.46% | 28.54% | 0.33% | 9.37% | 37.75% | — | — | — |
| `U5_covloc` | +`FixSeedLocCov` | 58.72% | 56.28% | 29.59% | 0.31% | 9.70% | 40.41% | — | — | — |
| `U6_angcov` | +SPD 极点 Jacobian | 58.60% | 55.77% | 27.77% | 0.34% | 9.83% | 37.08% | — | — | — |
| `U7_all_mr2` `[EXP]` | 未旋转全量 MR2 | 58.20% | 56.33% | 30.31% | 0.33% | 9.79% | 38.87% | -0.3640 | 0.4057 | 1.035 |
| **`R0_rot_only`** | **纯 MR1 几何旋转** | 59.99% | **61.66% (+5.39 pp)** | **25.17%** | 0.34% | **2.52%** | **11.59% (-69% rel)** | **-0.0319** | **0.2690** | 0.918 |
| `R1_smoothing` | R0 + 隔离平滑 | 59.99% | 61.66% | 25.17% | 0.34% | 2.52% | 11.59% | — | — | — |
| `R2_fixnan` | R0 + `FixGetYNaN` | 59.99% | 61.66% | 25.16% | 0.34% | 2.51% | 11.59% | — | — | — |
| `R3_localtan` | R0 + `UseLocalTangent` | 59.98% | 61.67% | 25.25% | 0.32% | 2.55% | 11.65% | — | — | — |
| `R4_seedb` `[EXP]` | R0 + `B=0.473662 T` | 59.89% | 61.71% | 25.55% | 0.33% | 2.59% | 11.78% | — | — | — |
| `R5_covloc` | R0 + `FixSeedLocCov` | **60.05%** | 61.99% | 25.59% | 0.30% | **2.47%** | 11.43% | — | — | — |
| `R6_angcov` | R0 + 各向异性角协方差 | 60.01% | 61.61% | 25.16% | 0.31% | 2.51% | **11.39%** | — | — | — |
| **`R7_all_stage09` `[EXP]`** | **Stage 09 全栈组合** | 60.03% | **62.13% (+5.86 pp)** | 26.15% | 0.32% | 2.54% | 11.70% | -0.0335 | 0.2698 | **0.891** |
| `E1_prefilter` / `_unrot` `[EXP]` | 探索：预筛选 (R / U) | 57.66% / 55.61% | 58.36% / 52.43% | 25.93% / 29.94% | 0.30% / 0.33% | 2.92% / 9.94% | 12.22% / 38.88% | — | — | — |
| `E2_dedup` / `_unrot` `[EXP]` | 探索：强去重 (R / U) | 59.62% / 57.76% | 60.10% / 54.90% | **22.70%** / 27.40% | 0.23% / 0.24% | 2.39% / 9.74% | 11.35% / 38.81% | — | — | — |
| `E3_stripfit` / `_unrot` `[EXP]` | 探索：Strip 磁场拟合 (R / U) | 59.28% / 57.48% | 61.78% / 55.53% | 26.31% / 30.17% | 0.33% / 0.28% | 2.54% / 9.62% | 11.63% / 38.43% | — | — | — |
| **`110033` (10k, 3-st)** `U0` → `R0` → `R7` | 10 MeV, $\varepsilon=10^{-5}$ | 66.39% → 68.01% → **68.30%** | 62.08% → 63.68% → **64.10%** | 12.79% → **10.12%** → 11.12% | 0.08% → 0.03% → 0.08% | 1.24% → **0.34%** → 0.51% | 12.36% → **7.56%** → 7.89% | -0.0421 → **-0.0230** → -0.0258 | 0.2190 → **0.1464** → 0.1499 | 1.009 → 0.924 → **0.817** |
| **`110038` (19,999/20k, 3-st)** `U0` → `R0` → `U7` → `R7` | 100 MeV 密集 EM（对称排除 #865） | 58.17% → **59.18%** → 57.53% → 59.04% | 54.61% → **60.32%** → 54.61% → **60.84% (+6.23 pp)** | 28.36% → **26.10%** → 30.57% → 26.98% | 0.28% → 0.19% → 0.34% → 0.24% | 11.01% → 3.11% → 10.74% → **2.98%** | 39.91% → **12.35%** → 40.19% → 12.46% | -0.3836 → **-0.0378** → -0.3944 → -0.0388 | 0.4084 → **0.2914** → 0.4103 → 0.2930 | 1.068 → 0.918 → 1.026 → **0.889** |

- **`110051` 4-st IFT 核验**：因 $A'\to e^+e^-$ 衰变位于 IFT 下游，4-st IFT 与 3-st 指标完全一致（`U0` `56.27%` → `R0` `61.66%` → `R7` `62.13%`），证明 4-st IFT 对下游衰变零副作用。
- **全部 6 个探索控制臂双系零崩溃**：证实 `SeedPreFilter`（pair eff -3.8 pp）、`SeedImprovedDedup`（fake -3.45 pp 但 pair eff -2.0 pp）、`SeedStripFieldFit`（物理系重构成功但 CPU 开销 ~50×）在旋转与未旋转双系均可稳定运行，并定量支撑其保持默认 OFF。
- **`110051 TI12MC05` PixelPreshower 校验（1,000 事件 × 4 臂）**：`U0` (`2,138` tracks)、`U7` (`2,184`)、`R0` (`2,117`)、`R7` (`2,124`) 在 `Track_X_atPixelLayer{0..3}` 四个像素层均实现 **100% 有效外推**（`R7` 均值 `-2.63 mm`、标准差 `43.75–43.81 mm`，与 `U0` `-2.82 mm`、`43.53–43.57 mm` 物理系严格闭合，且 `R7` 中位动量从 `U0` 的 `332.1 GeV` 恢复至 `598.3 GeV`、`chi2/ndf` 从 `1.57` 降至 `1.18`）。

#### 3.3.3 `mc_gate_p1_passed` 两项自动检查触发原因的如实剖析

`wave4_master_summary.json` 中 10 个 MC 数据集的 `mr1_pure_rotation_green`（**10/10 PASS**）与 `integration_stage09_green`（**10/10 PASS**）全部绿灯；自动化脚本标记 `passed: false` 仅由以下两项具体事实触发（保留原阈值不篡改）：

1. **`mr2_unrotated_clean: false`（10/10 数据集）**：由 `mr_matrix_analyze.py` 硬断言 `n_length_mismatch_events == 0` 触发。逐行核查官方上游 `master` (`9efc808c`) 源码 `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx:552-554` 发现：当轨迹缺失 truth 参数时，官方代码在向 `m_nMeasurements`/`m_rMax_hit`（L354–477）push 之后、向 `m_eQOP_fit`/`m_hasFittedParams`（L660–684）push 之前执行了 `if (!truthParameters) continue;`，导致同一事件内各向量长度错位（50k 缪子 `1–33` 事件，20k 暗光子 `903–1,074` 事件 ≈ `4.5–5.4%`）。该上游固有 writer 缺陷在 `U0_baseline`（与官方 `9efc808c` 比特一致）与所有其他臂中以相同量级出现，并非重构引入。
2. **`mr2_unrotated_no_regression: false`（`110051` 3st/4st 与 `110033`）**：属于**真实物理现象**——在未旋转坐标系中，极点处静态 `covPhi = 0.1089 rad²` 主导动量左尾（`37.84%`）；仅修正 `covLoc0/1` 轴顺序（`U5`）反而使未旋转左尾抬升至 `40.41%`，最终 `U7` 左尾为 `38.87%`（`+1.04 pp`，超出启发式 `+1.00 pp` 阈值 `0.04 pp`），而 2-track pair eff 维持 `+0.06 pp`、缪子错号率减半（`0.31%→0.16%`, `0.60%→0.31%`）。该结果直接证明：**MR2 各项改进在未旋转系虽可无崩溃运行，但必须与 MR1 几何旋转配合才能释放完整物理收益，因此 MR2 默认开关保持 OFF 是完全必要的工程设计。**

#### 3.3.4 去混淆三子集（Exact Same-Event / Same-Track，0 指纹失配，`n_boot=1000` 聚类 Bootstrap）

| 数据集（3-st） | 对比臂（Ref → Test） | 子集 1：McNemar Gained / Lost（净增） | 子集 2 交集数 $N_{A\cap B}$ | 子集 2 $\Delta f(p<0.5)$ [95% CI] | 子集 2 $\Delta\text{MisID}$ [95% CI] | 子集 3 严格同 Hit $J=1$（占比） | 子集 3 同 Hit $\Delta(\chi^2/\text{ndf})$ [95% CI] |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: |
| **`110051` (20k)** | `U0 → R0` (纯 MR1) | **2,275 / 1,704 (+571)** ($p=1.6\times 10^{-19}$) | 21,905 | **-25.48 pp** [-26.08, -24.89] | **-6.65 pp** [-7.03, -6.25] | 19,532 (89.2%) | **-0.140** [-0.145, -0.135] |
| | `U0 → R7` (Stage 09) | **2,499 / 1,912 (+587)** | 21,697 | **-25.39 pp** [-25.97, -24.77] | **-6.72 pp** [-7.13, -6.33] | 18,653 (86.0%) | **-0.185** [-0.191, -0.180] |
| | `U7 → R7` (纯旋转增量) | **2,181 / 1,442 (+739)** | 22,015 | **-26.83 pp** [-27.41, -26.21] | **-6.84 pp** [-7.23, -6.48] | 19,331 (87.8%) | **-0.127** [-0.132, -0.121] |
| **`100044` (50k)** | `U0 → R0` (纯 MR1) | **207 / 36 (+171)** | 32,986 | **-8.03 pp** [-8.33, -7.74] | **-3.88 pp** [-4.09, -3.65] | 31,571 (95.7%) | **-0.130** [-0.135, -0.126] |
| | `U0 → R7` (Stage 09) | **248 / 18 (+230)** | 33,004 | **-8.00 pp** [-8.29, -7.71] | **-3.88 pp** [-4.11, -3.68] | 31,098 (94.2%) | **-0.175** [-0.180, -0.170] |
| **`100116` (50k)** | `U0 → R7` (Stage 09) | **179 / 11 (+168)** | 22,930 | **-0.69 pp** [-0.81, -0.59] | **-0.27 pp** [-0.34, -0.20] | 21,515 (93.8%) | **-0.216** [-0.222, -0.210] |
| **`100117` (50k)** | `U0 → R7` (Stage 09) | **173 / 18 (+155)** | 23,763 | **-1.21 pp** [-1.35, -1.07] | **-0.54 pp** [-0.64, -0.44] | 22,330 (94.0%) | **-0.213** [-0.219, -0.207] |
| **`110033` (10k)** | `U0 → R7` (Stage 09) | **596 / 266 (+330)** | 11,149 | **-4.53 pp** [-4.96, -4.08] | **-0.65 pp** [-0.85, -0.49] | 10,144 (91.0%) | **-0.248** [-0.257, -0.238] |

> **关键去混淆证据**：在 `110051` 上，`U0 → R0` 的共同交集（21,905 条粒子）中 **89.2%（19,532 条）选中了完全相同的 SCT hit 集合（$J=1.0$）**，其 `Good+Q` 迁移矩阵显示 **1,769 条在 `U0` 下电荷反号的粒子在 `R0` 下恢复正确电荷**（反向仅 312 条），证明左尾坍缩 `-25.5 pp` 与错号率暴降 `-6.7 pp` 绝非选择偏差，而是由旋转坐标系彻底消除极点数值奇异性的内禀几何效应所主导。

#### 3.3.5 Overlay Tier-2 36 Shards（`908,731` 有效双径迹事件，`0` 指纹失配，16 核心臂 + `Jul8` 基准）

| 臂 ID | Global C2R (`908,731`) | `008749` Data (18 shards) | `10004X` MC (18 shards) | 16 mm Crater `[13,21]` (`130,053`) | $|\Delta Y_0|<8\text{ mm}$ (`155,257`) | $\Delta R_1<5\text{ mm}$ (`6,879`) | $\Delta R_1\in[5,20]$ (`90,676`) | `lt1` / `lt0` |
| --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| `Jul8_official_baseline` | 92.217% | 91.327% | 92.584% | 92.315% | 90.453% | 88.298% | 92.561% | 6.13% / 1.18% |
| **`U0_baseline`** | **92.217% (+0.0004 pp, +4/908,731)** | **91.327% (精确 0 差)** | **92.584% (+4/643,125)** | **92.315%** | 90.453% | 88.298% | 92.561% | 6.13% / 1.18% |
| `U5_covloc` | 92.183% | 91.750% (+0.423 pp) | 92.362% | 92.298% | — | 88.647% | — | 6.09% / 1.18% |
| `U7_all_mr2` `[EXP]` | 92.346% (+0.129 pp) | 92.020% (+0.693 pp) | 92.481% | 92.370% | 91.097% | 88.574% | 92.528% | 5.97% / 1.15% |
| **`R0_rot_only`** (纯 MR1) | **92.983% (+0.766 pp)** | **93.123% (+1.796 pp)** | **92.925% (+0.341 pp)** | **93.031% (+0.716 pp)** | **91.563%** | **90.813% (+2.515 pp)** | **93.843%** | 5.50% / 1.17% |
| `R5_covloc` | 93.168% (+0.951 pp) | 93.696% (+2.369 pp) | 92.951% | **93.231%** | — | 90.813% | — | 5.33% / 1.16% |
| `R6_angcov` | 93.027% (+0.810 pp) | 93.194% (+1.867 pp) | 92.958% | 93.037% | — | **91.074% (+2.776 pp)** | — | 5.46% / 1.17% |
| **`R7_all_stage09` `[EXP]`** | **93.198% (+0.981 pp)** | **93.759% (+2.432 pp)** | **92.966% (+0.382 pp)** | **93.090% (+0.775 pp)** | **92.407% (+1.954 pp)** | **90.638% (+2.340 pp)** | **93.856%** | **5.33% / 1.14%** |

- **`U0_baseline` 与 `Jul8_official_baseline` 高度闭合**（`+0.0004 pp`，`+4/908,731` 事件：`008749` `242,571/265,606` 精确 `0` 差，`10004X` `595,433` vs `595,429 / 643,125`，源于 MR4b `std::isfinite` 排序 UB 修复）；纯 MR1（`R0_rot_only`）在全部 7 个相空间区域均为正收益，彻底根除历史 `16 mm` 深坑并使 $\Delta R_1<5\text{ mm}$ 紧邻双径迹效率大涨 `+2.52 pp`；叠加 MR2（`R7_all_stage09`）后 `008749` 真实数据 Overlay 效率进一步攀升至 **`93.759%`（+2.432 pp）**。

#### 3.3.6 Representative Real Data & MC24 GENIE 验证（全段 `-n -1`，`0` 重复 `eventID`）

- **全段 RAW→scratch xAOD→PHYS 追踪（`015849` 2024 CaloNu & `020012` 2025 `FASERNU-05`，xAOD 跑完即删）**：
  - `015849`（`0` 重复 `eventID`）：3-st 长径迹数 `U0=19,229` (`p_med=265.0 GeV`, `chi2=1.13`) → `R0=19,326` (`341.8 GeV`, `1.01`) → `R7=19,486` (`338.4 GeV`, `1.01`)；4-st IFT `U0=18,511` (`1.30`) → `R7=19,240` (**+729**, `1.10`)；4-st Merge（验证 MR4a L6 修复）`U0=20,443` (`1.17`) → `R7=20,480` (`1.10`)。
  - `020012`（`FASERNU-05`，`0` 重复 `eventID`）：3-st `U0=10,640` (`1.18`) → `R7=11,166` (**+526**, `1.10`)；4-st IFT `U0=7,768` (`1.31`) → `R7=8,243` (**+475**, `1.16`)；4-st Merge `U0=11,259` (`1.32`) → `R7=11,491` (**+232**, `1.21`)。
- **Real Data Cluster-Jaccard 同径迹配对（全段 `015849` `118,520` evts & `020012` `65,171` evts）**：
  - `015849` 3-st `U0 → R7`：Exact Same-Hit `10,199`、Reassigned `775`、**Gained `418` vs Lost `128`（净增 `+290`）**；4-st `U0 → R7`：Exact `9,206`、Reassigned `1,789`、**Gained `499` vs Lost `288`（净增 `+211`）**。
  - `020012` 3-st `U0 → R7`：Exact `5,906`、Reassigned `522`、**Gained `391` vs Lost `120`（净增 `+271`）**；4-st `U0 → R7`：Exact `4,933`、Reassigned `1,524`、**Gained `537` vs Lost `290`（净增 `+247`）**。
- **多时期 Reduced VetoNu Charge 与 CaloNu 盲化（2022–2026 Real Data + 全部 9 个 MC24 GENIE runs `200082..200146`）**：
  - 真实数据通过缪子峰稳定在 `74.7–87.0 pC`（`2022_007961`: `74.70 pC`; `2023_011523`: `86.56 pC`; `2024_pre_015387`: `85.92 pC`; `2024_post_016963`: `86.95 pC`; `2026_022404`: `86.75 pC`，Preshower Dig1 回退中位数 `78.7–87.9 pC`）；全部 9 个 MC24 GENIE 中微子相互作用样本中位电荷 `2.21–5.95 pC`（清晰区分无穿通缪子的中微子信号区 `<30 pC`）；`015849` 与 `015387` unblind 对照完整跑通（`19,338` / `18,440` 事件零崩溃）。

---

### 3.4 汇报英文主图集（`faser-mpl-style`，`LCG_107`）（Deliverable 7）

所有图表均基于 `/eos/home-x/xcheng/FASER/faser-mpl-style` 在 CVMFS `LCG_107` 下通过 HTCondor 生成并逐张目视检查，同时导出 300-DPI PNG、逐图矢量 PDF、多页汇报汇编与完整 bin counts：

- **多页汇报汇编 PDF**：[mr_refactor_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/mr_refactor_validation_report.pdf)
- **完整图索引**：[index.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/index.md)
- **全图 Bin Counts / Sumw / UF / OF / Invalid 元数据**：[bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/bin_counts.json)
- **总汇总 JSON**：[wave4_master_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/analysis/wave4_master_summary.json)

#### 图 1：16 臂正交验证矩阵总览（`110051` Pair Eff / Left Tail 与 `100116`/`100117` Charge MisID）
![Fig 01: 16-Arm Orthogonal Matrix Overview](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig01_16arm_matrix_overview.png)

#### 图 2：Dark Photon `110051` 动量分辨 $p_{\mathrm{reco}}/p_{\mathrm{truth}}$（线性 + 对数左尾对比）
![Fig 02: 110051 Momentum Resolution](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig02_110051_momentum_ratio.png)

#### 图 3：严格 `test_pResolution` 9 层 P/F/S 残差对比（`U0_baseline` vs `R7_all_stage09`）与 4 臂 Smoothed 叠图
![Fig 03a: 9-Layer P/F/S U0_baseline](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig03a_110051_9layer_pfs_U0.png)
![Fig 03b: 9-Layer P/F/S R7_all_stage09](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig03b_110051_9layer_pfs_R7.png)
![Fig 04: 9-Layer Smoothed Overlay](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig04_110051_9layer_smoothed_overlay.png)

#### 图 5 & 图 6：缪子电荷错号率（`100116`/`100117`）+ `100044` 物理/Legacy $\tan\theta_y$ 与目标面 Seed 残差
![Fig 05: Charge MisID and 100044 Slope](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig05_charge_and_100044_slope.png)
![Fig 06: Seed Parameter Residuals](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig06_seed_residuals.png)

#### 图 7 & 图 8：去混淆三子集归因（`110051`）与 4-st IFT / 探索臂（E1–E3）/ 多暗光子样本对照
![Fig 07: Deconfounded 3-Subset 110051](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig07_deconfounded_3subset_110051.png)
![Fig 08: 4-st IFT, Exploratory Controls and Dark Photon Multi-Sample](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig08_4st_exploratory_and_darkphoton.png)

#### 图 9 & 图 10：Overlay Tier-2 36-Shard 16 臂与 16 mm 深坑根除 & Real Data Cluster-Jaccard / RAW 追踪 / 多时期 Reduced Charge
![Fig 09: Overlay Tier-2 16-Arm and 16 mm Crater](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig09_overlay_tier2_16arm_and_crater.png)
![Fig 10: Real Data Cluster-Jaccard, RAW Tracking and Multi-Period Reduced Charge](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/figures/fig10_realdata_jaccard_and_reduced_charge.png)

---

## 4. 阶段性结论

### 4.1 事实（由构建、比特校验与全矩阵统计直接证实）

1. **7-MR 架构拆分与双端比特闭环全面达成**：全部 41 个源变更文件按真实功能边界拆入 7 个原子化 MR（27 atomic commits + 7 ordered merges + 1 glue commit），备份分支 `d0143aff` 零改动；`mr/geo-rotation`（`feature/acts-geometry-rotation` @ `c6efcb2e`）与 `mr/integration`（`e74961b0`）的 Tier-3 236-pkg 独立全量构建均无需 overlay 通过全部 CTests（6/6 与 10/10）、全部 Guards G1–G6 以及 Gates C0–C4（`0-ULP` 闭环，仅记录已定位的 3 项 bug-fix 与 1 项 `1e-13` 相对舍入）。
2. **MR1 纯几何旋转独立解决核心物理缺陷**：仅开启 `GeometryRotation=True`（`R0_rot_only`，零新调参）即在全部 10 个 MC 数据集与 908,731 Overlay 事件中取得显著正收益——Dark Photon `110051`/`110038` 左尾下降 `-69%` 相对值、2-track pair 效率提升 `+5.39 pp` / `+5.71 pp`、缪子高能电荷错号率降低 ~10× 并消除 $\mu^- - \mu^+$ 不对称、Overlay 根除 `16 mm` 深坑且全局效率提升 `+0.766 pp`（Data `+1.796 pp`，$\Delta R_1<5\text{ mm}$ `+2.515 pp`）。
3. **MR2 在双系无崩溃且与 MR1 协同带来额外增益**：`U1–U7` 与 `E1–E3` 在未旋转系全部零崩溃通过，并证实未旋转系下 `U5_covloc` 单独开启与极点奇异性耦合导致 `110051` 左尾略升（`+1.04 pp`），而与 MR1 叠加后（`R7_all_stage09`）Overlay Data 效率再增 `+0.636 pp` 达 `93.759%`、`110051`/`110038` pair 效率达 `62.13%` / `60.84%`、真实数据 `015849`/`020012` 3-st & 4-st 净增 `+211` 至 `+290` 条高质量径迹。
4. **MR3、MR4a–MR4d 独立与集成功能全部闭环**：Reduced VetoNu Charge 在 2022–2026 Real Data 与 9 个 MC24 GENIE runs 中表现稳定（100% 匹配 Ben 参考且恢复 2025/2026 Preshower 回退）；Real Data writers 零崩溃；4-st IFT `MergeTrackCfg` 与 `TI12MC05` PixelPreshower 100% 外推有效。
5. **未测量项显式标注**：Overlay 全量 322 shards（6.34M 事件）在本次按 D4 决策优先完成 36 Tier-2 高敏感 shards（908,731 事件）全 16 臂扫描，322 shards 扩展未在本次运行；上游 `RootTrajectorySummaryWriterTool.cxx:552-554` 的 `!truthParameters` 向量长度错位修复未纳入本阶段以保持与官方 `master` 0-ULP 闭环。

### 4.2 假设与待查物理问题（交由 Stage 11 深入研究）

1. **`SeedBFieldTesla = 0.473662 T` 的物理根源**：目前显式标注为 `[EXPERIMENTAL CONFIGURATION]`；该有效值相对 0.55 T 标称磁场的偏差是否源于真实三维边缘场积分、靶内多次散射或圆弧拟合几何近似，需通过精确场积分与独立参数稳定性扫描定量确认。
2. **旋转系下仍残余的 ~11.6% `110051` 左尾与 Station 2 首次过滤机制**：即使启用 `R7_all_stage09`，`110051` 仍有 `11.70%` 的 $p_{\mathrm{reco}}/p_{\mathrm{truth}}<0.5$ 左尾，且 9 层图中 Station 2 Layer 0 的 Filtered 分布仍可见次级低动量峰；其究竟由真实韧致辐射能量损失、Station 2 首次更新协方差权衡还是 CKF 组合选 hit 失配主导，需由逐层 oracle/truth-hit 诊断定量拆分。
3. **未旋转系 `110038_f03` `source_entry=865` 组合爆炸机制**：旋转系正常完成而未旋转系挂死 >7h，推测源于未旋转系大极点协方差窗口在密集 EM 簇射中触发 CKF 组合分支指数增长，后续可作为独立单事件性能回归用例。

---

## 5. 下一步计划

1. **审阅与仓库提交**：交由 `@architect` 审核本报告、Gate P1 数据与重渲染后的 `faser-mpl-style` 图集；签核后在 `geoRotation_test` 仓库仅暂存 Stage 10 新增/修改文件并执行单次 Conventional Commit（不触碰无关文件及 Stage 11 文件、不执行 `git push`）。
2. **MR 上游提交流水线**：按 DAG 顺序向 `faser/calypso` 提交独立的 `feature/acts-geometry-rotation`（MR1）、`mr/vetonu-reduced-charge`（MR3）、`mr/fix-writers-and-cli`（MR4a）、`mr/fix-thread-safety`（MR4b）、`mr/fix-cable-mapped-blinding`（MR4c），随后提交 `MR4d` 与 `MR2`（并可单列独立 patch 修复上游 `RootTrajectorySummaryWriterTool.cxx:552-554` 向量长度错位）。
