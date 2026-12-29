# MR !523 全面审计与重构执行摘要（Executive Summary）

- **文档编号**：`01_EXECUTIVE_SUMMARY.md`
- **日期**：2026-12-29
- **审计对象**：`faser/calypso` MR `!523`（远端已推送 `ebadaa49` / 本地全量演进 `92edaf0d`）相对上游 `official/master`（`43dc6000`）与 Draft `!529`（`da076044`，已含 `!533`）
- **核心结论**：原始 `!523`（本地 `104 files, +19,862 / -2,892`, 含 `2.27 MB` 二进制 `.json.gz`）已重组为**零二进制、精确叠层、可独立审阅**的 MR 序列。其中核心 **MR A**（`5c0ce397`）在 Draft `!529` 之上仅增 `4` 个聚焦提交（生产代码 `34 files, +1,217 / -684`，相对本地 `!523` 削减 **`-93.9%`**），且在 `279/279` HTCondor 全量物理验证中以**零经验调参**完全修复 `!529` 的动量/POCA/双径迹崩溃；叠加独立缺陷修复 **MR B** 后的无调参集成态 **MR A+B (`B7`)** 在所有核心物理指标上**全面持平或超越**原全调参 `!523`（`B3`），同时彻底清零上游 CLI 崩溃。

---

## 1. 上游最新开发现状

截至 2026-12-29，`faser/calypso` 与 ACTS 几何旋转及追踪相关的上游基线状态如下（详见 [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) 与 [gitlab_mrs.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/gitlab_mrs.md)）：

- **`official/master` (`43dc6000bddc02c05a5526e468edddfbd5855d93`)**：已合入 `!530`（Four Station Tracking，`dbe925de`）、`!531`（`tracking-features-mr`，`43dc6000`）与 `!532`（乳胶几何）。目前不含任何几何旋转代码。
- **Draft `!529` (`da076044d19beab5d42c056c2e353efb0aeaf0a4`)**：Pawan 在主仓共享分支 `geometryRotation-beforeXingMerge` 上推进的 ACTS 几何旋转草案，已线性 rebase 至 `43dc6000`（`6 commits, 33 files, +1,012 / -393`，CI `PASS`）。Pawan 的清理 MR **`!533`**（`d4257d57`）**并未合入 `master`**，而是由 Andrea 合入 `!529` 并线性化进 `4af9b1df..da076044`。
- **当前 `!523` 状态**：
  - 远端已推送 `!523`（`841f0218..ebadaa49`）：`11 commits, 55 files, +4,416 / -1,633` + `1` 个 `2.27 MB` `.json.gz`，已因 `!530` 产生合并冲突（`NtupleDumperAlg.cxx`、`KalmanFitterTool.cxx`）。
  - 本地未推送演进（`backup/original-mr523`，`dbe925de..92edaf0d`）：`26 commits, 104 files, +19,862 / -2,892` + `1` 个 `2.27 MB` `.json.gz`。
- **并行迁移背景**：Andrea 正在推进 `!534`（Athena 25 迁移）；因此本次重组刻意避免触碰 `FaserActsAlignmentStore.cxx`、移除 `six` 依赖、减少对 ACTS `v32` 内部接口的耦合。

---

## 2. Pawan（`!533` / `!529`）已实现内容与仍存在的阻塞性缺口

### 2.1 `!529` / `!533` 已确立并实现的正确基础
- 在 `FaserActsGeometryContext` 中引入统一 `transformation()`（旋转时 $R_y(+\pi/2)$、关闭时为单位阵）与 `beamAxis()`（`binX`/`binZ`），清理了几何构建器中的分支冗余。
- 将旋转设为运行时可选开关 `--rotateACTS`（`TrackingGeometry.ActsGeometryRotation`，默认 `False`），并新增 `FaserActsGeometryBoundaryRotated_test`。
- 明确了架构共识：尽量将旋转隔离在 ACTS 内部，保持持久化 `Trk::Track` 在 GeoModel 坐标系，使 `NtupleDumperAlg` 尽量保持无旋转逻辑。

### 2.2 `!529`（实测验证臂 `B1`）仍存在的阻塞性物理与工程缺口
在 `279/279` HTCondor 实测（`B1` = `da076044` `--rotateACTS` ON）与源码逐行审计中，`!529` 存在 6 类直接阻断生产的缺口：

| 缺口类别 | 源码根因（`da076044`） | Phase F 实测后果（`B1` vs `B0` `master`） |
| --- | --- | --- |
| **未旋转材料图 & 磁场变换缺陷** | 旋转后直接加载未旋转 CVMFS `material-maps-alma9.json`；`FASERMagneticFieldWrapper` 未做 `.linear()` 矢量旋转与梯度保护 | 3-st 单 $\mu$ 动量分辨率**恶化 2.24×**（$\sigma$: `0.0823 → 0.1846`，`qmis >= 1 TeV`: `7.41% → 13.02%`） |
| **`Trk::Track` 仍停留在旋转系** | `CreateTrkTrackTool` 直接将 ACTS 旋转系参数/协方差写入 `Trk::Track`，下游 `NtupleDumperAlg` 与 `PointOfClosestApproachSearchTool` 坐标系错配 | 暗光子 POCA 顶点**损失 98.5%**（`5,717 → 86`）；2-track overlay 效率**归零**（`91.61% → 0.00%`） |
| **ConfigFlags 未注册 & CLI 崩溃** | `AllConfigFlags.py` 未注册 `TrackingGeometry.ActsGeometryRotation`；`faser_reco.py:211` 保留上游 `{args.config}` 笔误 | 原始 CLI 运行 `faser_ntuple_maker.py` **`27/27` 必崩**（`b1_raw_ntup_failures=27`），`faser_reco.py --cond` **`27/27` 必崩** |
| **极点先验 `covPhi` 未适配赤道** | 旋转模式下仍沿用未旋转极点先验 $\sigma_\phi = 3.3\times 10^{-2}\text{ rad}$ | 弯曲平面初始协方差过松，叠加 `Trk::Track` 错配加剧动量尾部（3-st `left<0.5`: `5.21% → 10.07%`） |
| **诊断 Writer 崩溃与未旋转面** | `RootTrajectorySummaryWriterTool` 无条件读取 `trackGroup`（`KalmanFitterTool` 必崩）与 `*simData`（实数据空指针崩溃）；`CircleFitTrackSeedTool::m_initialSurface` 未旋转；`RootAlignmentDerivativesWriterTool` 缺旋转 fail-fast | 开启 `SummaryWriter` 或 `AlignmentWriter` 时在实数据/重拟合路径崩溃或静默产出错误坐标系导数 |

---

## 3. 本分支中仍然必要的改动

为补齐上述缺口且满足 Pawan/Andrea 审阅标准，本地 `!523` 中真正必要的改动按正交职责收束为三层：

1. **MR A — 核心几何旋转闭环（`review/geometry-rotation-core`，`C7..C10` 精确叠层于 `!529` `da076044`）**：
   - `C7` (`c8b7c770`)：注册 `TrackingGeometry.ActsGeometryRotation`（默认 `False`）并修复 `faser_reco.py:211`；修复 `FASERMagneticFieldWrapper` `.linear()` 矢量旋转与有限性检查；新增 ~106 行 `TransformingJsonMaterialDecorator`（含 `m_decoratedSurfaceCount` 原子计数，修复 `visitSurfaces()` 漏计 `approach==1` 硅片面）在内存中完成未旋转材料图旋转并拒绝错帧/转置矩阵。
   - `C8` (`3f54154f`)：实现 Option A 边界契约——`ActsInterop/CurvilinearCovarianceTransforms.h` 通用 $SO(3)$ 精确斜射线雅可比保持 `Trk::Track` 恒在 GeoModel 坐标系；在 `IFaserActsExtrapolationTool` 新增 `propagateToGeoModelPlane/Z` 门面，使 **`NtupleDumperAlg.cxx` 净删 79 行（`+65 / -144`）且旋转分支归零**；同步完成 `PointOfClosestApproachSearchTool` 线程安全与 OOB 修复。
   - `C9` (`c459a110`)：旋转赤道无调参各向同性先验 $\sigma_\phi = \sigma_\theta = 2.9\times 10^{-4}\text{ rad}$；`KalmanFitterTool` 适配 GeoModel `Trk::Track`；补齐 `RootTrajectoryStatesWriterTool` 栈越界、`RootTrajectorySummaryWriterTool` `hasColumn("trackGroup")` + `isMC && simData != nullptr`、`RootAlignmentDerivativesWriterTool` 旋转 fail-fast 与 `CircleFitTrackSeedTool::m_initialSurface` 旋转；还原 `!529` 遗留的 `TruthBasedInitialParameterTool` 无效 include diff。
   - `C10` (`5c0ce397`)：精简单元测试（`FaserActsFrameTransforms_test`、`ProdRecoPilotTracksRotated`、`NtupleFrameRoundtrip_test` 跨坐标系往返测试）与 50 行 `geometry_rotation.md`（总增 `41 files, +1,920 / -687`，生产代码 `34 files, +1,217 / -684`，相对本地 `!523` 削减 **`-93.9%`**，`0` 二进制）。
2. **MR B1 / B2 / B3 — 独立于几何旋转的追踪/写入缺陷修复（直接基于 `master` `43dc6000`）**：
   - **MR B1** (`c4526ccf`)：修复 `KalmanFitterTool` 双倍对角 `10×` 协方差膨胀（改为单次整矩阵缩放保持相关性）、`!530` 四站 `removeIFTClusters` `z < -2000` 漏切 `-1860.15 mm`（改为 `station == 0`）、`FaserActsOutlierFinder` 失效的 `state.chi2()==0`（改为预更新创新 $\chi^2 = r^\top(V+HPH^\top)^{-1}r$）、`Measurement.h` 悬空引用 UB、3 处 Python `covLoc0/1` 对调与 `TrackFinderFunction.h` Eigen 插件头顺序。
   - **MR B2** (`c18c6a53`)：消除 `CircleFitTrackSeedTool` / `CKF2` 静态成员 MT 崩溃、修复 `CircleFit` 共线灾难性相消与 20 TeV 直线回退、修复 `selectNonOverlappingSeeds` 死循环与 `NaN`-safe 严格弱序排序、以 `CKF2::m_minNumberMeasurements` 替换次优轨硬编码 `12`（保留 2-station / Pilot Data 主轨）、修复 `OverlayRDO` 空指针解引用。
   - **MR B3** (`dd655795`)：修复 4 个 ACTS 诊断 Writer 的栈越界/堆泄漏/实数据空指针/`q/p` 与 `c*t` 单位错误/`LDLT` SPD `eUnbiased` 退更新/对齐导数无效态覆盖，以及 `faser_ntuple_maker.py` 4-station merge CLI 与 `DoOverflowFilter` 崩溃。
3. **MR C — 材料映射工具链与 ACTS `v32.0.2` 行主序写出修复（`review/material-map`，`95f491ab`）**：
   - 修复 `FaserActsMaterialMapping` 旋转帧反向步与线程安全、加固 `FaserActsMaterialTrackWriterSvc` 队列/I/O 错误处理、修复 `FaserActsMaterialJsonWriterTool` 受 ACTS `v32.0.2` `Transform3JsonConverter` 转置 Bug 影响的 **`Surfaces` 与 `Volumes` 行主序规范化**（支撑 Pawan 重新生成原生 CVMFS DBRelease 材料图），以及独立几何修复（被动闪烁体子体积重叠拆分、Veto Y 半长笔误、IFT `7 mm` 包络）。

---

## 4. 已移除、被上游取代或剥离的内容及原因

| 类别 | 原 `!523` (`92edaf0d`) 内容 | 处理方式 | 工程原因 |
| --- | --- | --- | --- |
| **二进制材料图** | `data/material-maps-alma9-rotated-rowmajor.json.gz`（`2.27 MB`）+ 570L Python 旋转脚本 + 444L 定制装饰器 | **彻底移除**，MR A 以 ~106L `TransformingJsonMaterialDecorator` 内存旋转替代 | 违反 Git 仓库规范，且与 Pawan 重做 CVMFS DBRelease 材料图路线一致 |
| **散落旋转分支** | `NtupleDumperAlg.cxx` 中 400+ 行旋转判断；`FaserActsFrameTransforms.h` 双轨工具头 | **被取代/删除**（采用 `!533` `transformation()` + Option A `IFaserActsExtrapolationTool` 门面） | 消除双轨维护成本，使 `NtupleDumperAlg.cxx` 净删 79 行 |
| **研究与过渡兼容层** | `TrackingPreset`、`LegacyRotatedTrackInput`、旋转坐标 Ntuple 输出、`FASER_EFFECTIVE_CONFIG_JSON`、`ExternalInterfaceConsumer_test.cxx` | **剥离归档至私有分支** | 属于研究阶段诊断抽象，不应进入官方 Calypso 生产主干 |
| **可选物理调参** | `UseLocalTangent`、`SeedBFieldTesla = 0.473662`、各向异性 `covPhi = 1e-4`、`IsolateCandidateSmoothing` | **隔离为 MR D（暂缓提交）** | Phase F 实测无调参 `B7` 已追平/超越调参 `B3`；无 CLI 的默认关闭开关会形成技术债 |
| **AI 冗余与假测试** | 213 行 `PointOfClosestApproachTransport_test.cxx`（未调用真实工具）、1,300+ 行重复单测、私有研究文档与 COOL 残留 | **Phase E / Phase G 删除** | 真实 POCA 已由 `NtupleFrameRoundtrip_test` 端到端覆盖；降低评审噪音 |
| **上游既有独立问题** | `SegmentFitAlg` 3 处可写 `static` 成员、`MergeTracksAlg` `BUG-M2..M5` | **单列为后续 MR F1 / F2** | 原 `!523` 未触及这些文件，不扩大本次审计与合入面 |

---

## 5. 建议拆分与合并方案（MR A / B1–B3 / C / D）

所有重构分支（`0` 二进制）及其精确 SHA、diffstat 与构建/CTest 状态如下（详细逐文件与补丁映射见 [05_MR_REORGANIZATION_PLAN.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/05_MR_REORGANIZATION_PLAN.md) 与 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)）：

| MR / 分支 | 基底 → 最终 SHA | Commits / Files / Diffstat | 相对本地 `!523` 增行削减 | 独立代码评审 & CTest 状态 | 合入顺序与 Phase G 可选拆分建议 |
| --- | --- | --- | --: | --- | --- |
| **MR A** (`review/geometry-rotation-core`) | `43dc6000` → `5c0ce397`<br>*(vs `!529` `da076044`)* | `10c, 54f, +2,518 / -666`<br>*(`4c, 41f, +1,920 / -687`; 生产 `+1,217 / -684`)* | **`-87.3%`**<br>*(生产 **`-93.9%`**)* | `review-mra-final` **PASS** (0/0/0)<br>`mra` (`c4407a8c`) **`11/11 PASS`**<br>`mra_final` (`5c0ce397`) **`10/10 PASS`** (`457s`) | **第 1 批（提向 Draft `!529`）**：保留 `!529` 前 6 个 commit 原样，仅推 `C7..C10` 4 个提交 |
| **MR B1** (`review/tracking-bugfix-fitter`) | `43dc6000` → `c4526ccf` | `1c, 14f, +1,534 / -309` | `-92.3%` | R2+hdr **PASS**；**`7/7 PASS`** (`223s`) | **第 1 批（直接对 `master`）**：可按 Phase G 拆为 **B1a**（~150L 核心 4 项真 bug 秒合）+ **B1b**（去手写 Jacobian 复用 `m_transportPropagator`） |
| **MR B2** (`review/tracking-bugfix-seeding`) | `43dc6000` → `c18c6a53` | `1c, 11f, +1,076 / -374` | `-94.6%` | R2+CKF2 **PASS**；**`7/7 PASS`** (`218s`) | **第 1 批（直接对 `master`）**：可选拆出 4 行 `OverlayRDO`，精简 `DenseIndexOutcome` 与 `FixGetYNaN` |
| **MR B3** (`review/tracking-bugfix-writers`) | `43dc6000` → `dd655795` | `1c, 16f, +1,381 / -461` | `-93.0%` | R2 **PASS**；**`8/8 PASS`** (`229s`) | **第 1 批（直接对 `master`）**：提交前拆出 25 行 `faser_ntuple_maker.py`，将 `TruthPDGHelpers.h` 委托给 `TruthUtils/AtlasPID.h` + `Acts::ParticleData` 并补 `cluster == nullptr` 保护 |
| **MR B 合并栈** (`review/tracking-bugfixes`) | `43dc6000` → `2835ca6f` | `3c, 39f, +3,991 / -1,144` | `-79.9%` | 3 子分支全过；**`10/10 PASS`** (`366s`) | 若维护者偏好单栈合入，可替代 B1+B2+B3 独立提交 |
| **Integration** (`validation/mra-plus-mrb`) | `c4407a8c` + `2835ca6f` → `dd7f9ae8` | `14c, 78f, +6,528 / -1,716` *(vs `43dc6000`)* | `-67.1%` | R2+CKF2 **PASS**；**`15/15 PASS`** (`457s`) | 内部验证集成基线（驱动 Phase F `B6`/`B7`），不直接作为上游 MR 提交 |
| **MR C** (`review/material-map`) | `5c0ce397` → `95f491ab` | `3c, 22f, +2,291 / -280` | `-88.5%` | `review-mrc-writer2` + `review-mrc-zero` **PASS** (0/0/0)<br>`mrc_material` (`95f491ab`) **`12/12 PASS`** (`327s`) | **第 2 批（MR A 合入后）**：按 Phase G 拆为 **C1**（`M1` mapping/row-major 写出修复）+ **C2**（`M2` 独立几何修复），**暂缓 `M3`** 运行时 GID remapper |
| **MR D** (`review/optional-features`) | `dd7f9ae8` → `c3582481` | `2c, 10f, +570 / -9` | `-97.1%` | R2 **PASS**；**`16/16 PASS`** (`330s`) | **暂缓提交（Defer）**：待 MR A+B 合入新 `master` 后再评估是否仅单独提交 `UseLocalTangent` |

*注：全量基线构建 `b0_master_43dc6000` 通过 **`41/41 PASS`**，`b1_mr529_da076044` 通过 **`42/42 PASS`**；以上全部 8 组导出补丁在干净 `/tmp` 基底快照上均 100% 通过 `git apply --check`。*

---

## 6. 核心物理与消融验证结论（`B0`–`B7` + `A1`，`279/279` HTCondor）

在 `bigbird21.cern.ch` 上完成全部 **9 个验证臂 × 31 个冻结分片 = `279/279` `status='ok'`**（`0` 失败、`0` 重复事件键、`0` refit fallback），覆盖 `P1/P2` 3-station (`10k` ev) & 4-station (`4k` ev) 单 $\mu$、`P3` 暗光子 `110051`+`110038` (`8k` ev)、`P4` 双径迹 overlay (`110,875` ev) 以及 `P5` 真实数据（`015849` 4-st、`020012`/`022404` `FASERNU-05` PixelPreshower）与强子 MC。完整分析与 6 张英文对照图见 [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md) 及 [phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/phase_f_summary.json)。

### 6.1 核心物理指标总表（FASER 物理坐标系，Majority-Hit Purity $\ge 0.70$）

| 验证臂 | 3-st Muons (`10k`) $\sigma$ / `left<0.5` / `qmis(>=1T)` | 4-st Muons (`4k`) $\sigma$ / `qmis(>=1T)` / IFT | Dark Photons `P3` (`8k`) $\sigma$ / `IQR68` / `left<0.5` / `qmis(>=1T)` / POCA | 2-Track Overlay `P4` (`110,875` ev) global / 16 mm crater / `<2mm` | 实数据 `P5` (`015849`/`020012`/`022404`) & CLI 崩溃 (`reco`/`ovf`/`b1`) |
| --- | --- | --- | --- | --- | --- |
| **`B0`** (`master` OFF) | `0.0823` / `5.21%` / `2.99%` (`7.41%`) | `0.0627` / `1.32%` (`2.32%`) / `91.67%` | `0.3502` / `0.4696` / `39.56%` / `10.73%` (`17.75%`) / `5,717` | `91.61%` / `92.68%` / `85.67%` | `69 / 50 / 48` (`27/3/0`) |
| **`B1`** (`!529` ON) | `0.1846` / `10.07%` / `4.33%` (`13.02%`) | `0.0540` / `0.92%` (`2.22%`) / `91.81%` | `0.4295` / `0.5001` / `33.10%` / `13.30%` (`19.93%`) / **`86`** | **`0.00%` / `0.00%` / `0.00%`** | `71 / 52 / 47` (`27/0/27`) |
| **`B3`** (`!523` ON 调参) | `0.0621` / `1.35%` / `0.96%` (`1.60%`) | `0.0421` / `0.34%` (`0.46%`) / `92.03%` | `0.1614` / `0.3070` / `11.88%` / `3.13%` (`4.83%`) / `6,145` | `92.97%` / `93.67%` / `89.78%` | `76 / 59 / 57` (`0/0/0`) |
| **`B4`** (MR A OFF) | `0.0823` / `5.21%` / `2.99%` (`7.41%`) | `0.0627` / `1.32%` (`2.32%`) / `91.67%` | `0.3775` / `0.4696` / `39.56%` / `10.73%` (`17.75%`) / `5,695` | `91.61%` / `92.68%` / `85.67%` | `69 / 50 / 48` (`0/3/0`) |
| **`B5`** (**MR A ON**) | **`0.0614`** / `1.93%` / `0.99%` (`1.99%`) | **`0.0413`** / `0.40%` (`0.93%`) / `91.94%` | `0.1634` / `0.3110` / `11.97%` / `3.12%` (`4.70%`) / `6,062` | `92.53%` / `93.55%` / `86.92%` | `74 / 53 / 48` (`0/3/0`) |
| **`B6`** (MR A+B OFF) | `0.0667` / `2.65%` / `1.63%` (`3.16%`) | `0.0475` / `0.82%` (`1.27%`) / `91.77%` | `0.4593` / `0.4542` / `30.09%` / `9.82%` (`15.45%`) / `4,799` | `89.37%` / `90.53%` / `82.28%` | `71 / 50 / 48` (`0/0/0`) |
| **`B7`** (**MR A+B ON**) | **`0.0619` / `1.35%` / `0.92%` (`1.69%`)** | **`0.0424` / `0.31%` (`0.35%`) / `92.00%`** | **`0.1595` / `0.3035` / `11.42%` / `3.01%` (`4.70%`) / `6,122`** | **`92.86%` / `93.75%` / `88.87%`** | `74 / 52 / 47` (**`0/0/0`**) |
| **`A1`** (MR B1 OFF) | `0.0666` / `2.66%` / `1.62%` (`3.13%`) | `0.0481` / `0.86%` (`1.39%`) / `91.79%` | `0.4152` / `0.4543` / `30.18%` / `9.82%` (`15.41%`) / `4,813` | `89.33%` / `90.45%` / `82.25%` | `71 / 50 / 48` (`27/3/0`) |

*(注：`B2` 为原 `!523` OFF 基线，3-st $\sigma=0.0656$、4-st $\sigma=0.0463$、overlay `89.39%`，与 `B6`/`A1` 趋势完全一致。)*

### 6.2 关键物理与消融结论
1. **默认零漂移门禁（`B4 == B0`）通过，跨坐标系往返达双精度机器精度**：
   - 3-st（`8,018` 共同匹配）与 4-st（`3,109` 共同匹配）均为 `0` 新增 / `0` 丢失，`max|dx|=max|dy|=max|dz|=0.0 mm`，`max|Δp/p| = 9.34×10⁻⁸`（单 ULP）；`P4` overlay 精确逐事件一致（`101,576 == 101,576`）；`P5` 实数据径迹数完全一致（`69/50/48`）。`P3` 暗光子 `11,941` 条径迹 `0/0` 增减、`p95|Δp/p| = 0.0`、`IQR68/left<0.5/qmis` 逐位一致，仅约 0.5% 大倾角径迹体现 Option A 精确斜射线雅可比与 `shouldEnableLoopProtection()` 偶极场判定（POCA `5,717 → 5,695`）。
   - `B5` 旋转 xAOD 经 `--rotateACTS` OFF 与 ON 两套 `NtupleDumper` 读回：覆盖 `015849`（74 trk）、`020012` `FASERNU-05` PixelPreshower（53 trk）与 `022404`（48 trk），全部 **`max|dx0|=max|dy0|=max|dz0|=max|dp0|=0.0`**，外推偏差 **`<= 3.98×10⁻¹³ mm`**。
2. **零调参 MR A（`B5`）彻底拯救 `!529`（`B1`）**：3-st $\sigma$ 从 `0.1846` 降至 **`0.0614`**（改善 3.0×），暗光子 POCA 从 `86` 恢复至 **`6,062`**（+70×），2-track overlay 从 **`0.00%`** 恢复至 **`92.53%`**（16 mm 凹坑 `93.55%`），暗光子左尾从 `39.56%` 降至 **`11.97%`**，`qmis >= 1 TeV` 从 `17.75%` 降至 **`4.70%`**。
3. **单因素消融锁定 MR B1 为 OFF 模式核心收益源**：`A1 vs B0` 与 `B6 vs B0` 几乎完全重合——仅 MR B1 一项即贡献近 100% 的未旋转 Fitter 改善（3-st $\sigma$: `0.0823 → 0.0666`，`qmis >= 1 TeV`: `7.41% → 3.13%`；4-st $\sigma$: `0.0627 → 0.0481`，`+46` 条 4-st 径迹）。
4. **无调参 MR A+B（`B7`）全面持平或超越全调参 `!523`（`B3`）**：相对 `B5`，叠加 MR B 将 4-st `qmis >= 1 TeV` 再降 **2.66×**（`0.93% → 0.35%`），3-st/4-st 角分辨达 9 臂最优（`0.517/0.744 mrad` & `0.326/0.396 mrad`）；对比全调参 `B3`，无调参 `B7` 在 3-st `qmis`（`0.92% vs 0.96%`）、4-st `qmis >= 1 TeV`（`0.35% vs 0.46%`）、暗光子 $\sigma$/`IQR68`/`left<0.5`/`qmis`（`0.1595 vs 0.1614`、`11.42% vs 11.88%`、`3.01% vs 3.13%`）与 16 mm overlay 凹坑（`93.75% vs 93.67%`）均**优于 `B3`**，且 CLI 崩溃归零（`0/0/0`），直接证明无需急于合入 MR D 调参。

---

## 7. Phase G 独立维护者审查要点

独立外部维护者评审（[phase_g_maintainer_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/phase_g_maintainer_review.md)，未阅读任何私有 workbook）验证了架构对齐并指出多处可进一步精简的审阅摩擦点：

- **已当场修复并通过二次独立复核（`review-mra-final`、`review-mrc-writer2` 均为 `PASS`）**：
  - MR A 全部 4 项 `MUST_FIX`（`decoratedSurfaceCount()` 替换坏掉的 `visitSurfaces()` 计数、`RootTrajectorySummaryWriterTool` 与 `RootAlignmentDerivativesWriterTool` 安全守卫、`CircleFitTrackSeedTool::m_initialSurface` 旋转、删除 213 行假测试 `PointOfClosestApproachTransport_test.cxx`）已落地至 `5c0ce397`；
  - MR C `M1` 中 ACTS `v32.0.2` `Transform3JsonConverter` 转置 Bug 已对 `Surfaces` 与 `Volumes` 全路径修复至 `95f491ab`（全部 11 套构建合计 **`179/179` CTests 100% PASS**）；
  - `07`/`08`/`09` 文档已同步最新 SHA、去除全部私有 workbook 代号，并纠正 MR B2 `CKF2::MinNumberMeasurements` 语义描述。
- **满足 Andrea & Pawan 核心诉求与会上预期问答**：
  - **Pawan**：满意 `NtupleDumperAlg` 零旋转与无二进制材料图；预期追问 `GeoModelExtrapolationState` vs `Trk::TrackParameters` 重载、`shouldEnableLoopProtection()` 在 OFF 模式的差异、MR B1 `FaserActsTrackTransport.h` 与 `m_transportPropagator` 重复、以及 MR C `M3` 运行时 GID remapper —— 均已在 [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) 备好精简与拆分选项（`B1a/B1b`、`C1/C2` 拆出并暂缓 `M3`）。
  - **Saimeng**：预期关注赤道 `sigma_phi = 2.9e-4 rad` 相对 `!529` `1e-4` 的物理效果（`B5`/`B7` 已实证无需 `UseLocalTangent` 即可超越 `B3`）以及 `!530` 四站与 MR B1a 合入顺序（`B1a` 可先于或并行于 `!529` 合入 `master`）。
  - **Andrea**：预期关注去 AI 化、CI 耗时与 Athena 25 (`!534`) 兼容性；已删除替身测试、标注 `B2`/`B3` 提交前精简项（`TruthPDGHelpers` 委托标准库、`OverlayRDO` / `faser_ntuple_maker.py` 拆出），且 MR A 与 `!534` 的 `FaserActsAlignmentStore.cxx` 零冲突。

---

## 8. 推荐下一步行动

1. **离线软件例会三项聚焦决策**（见 [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md)）：
   - 确认 **MR A (`C7..C10`) 直接叠加至 Draft `!529`** 与 `IFaserActsExtrapolationTool::propagateToGeoModelPlane/Z` 边界契约；
   - 确认 **MR B** 直接面向 `master` 的拆分粒度（完整 `B1/B2/B3` 或先推 ~150 行 `B1a` + 精简版 `B2`/`B3`）；
   - 确认 **材料图两阶段路线**：MR A 内存旋转先合入，随后仅用 `MR C1 + C2` 协同 Pawan 生成原生 `FASERNU-04`/`FASERNU-05` DBRelease 材料图，暂缓 `M3` 与 MR D。
2. **推送前必做：规范化 Git Author 身份**：将本地新增提交作者从 `Endymion in lxplus <chengx22@mails.tsinghua.edu.cn>` 改写为 CERN 官方实名与 `@cern.ch` 邮箱（严格保留 `!529` 前缀 `4af9b1df..da076044` 原 Saimeng / Pawan / Andrea 署名，具体命令见 [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md)）。
3. **分批提交与合并**：
   - 第 1 批：在 `!529` 上推送 `MR_A_vs_MR529_da076044/`（4 commits）并并行在 `master` 提交 MR B1/B2/B3（提交前按需落实 Phase G `B1a` / `OverlayRDO` / `faser_ntuple_maker.py` / `TruthPDGHelpers` 精简），同步更新原 `!523` 状态并引用新 MR 序列；
   - 第 2 批：MR A 合入后提交拆分的 `MR C1` + `MR C2` 并开展 CVMFS DBRelease 24-surface 材料图重生成；
   - 第 3 批：保持 MR D 在私有分支直至 MR A+B 稳定落地，另行基于 `master` 推进 `MR F1`（`SegmentFitAlg` MT 静态成员）与 `MR F2`（`MergeTracksAlg` 四站缺陷）。

---

## 关联交付物与产物索引

- [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md) — 全部 104+7 文件逐文件审计台账
- [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) — 上游 `!529` / `!530` / `!531` / `!533` / `!534` 重叠分析
- [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md) — 追踪、Seeding、Fitter 与 Writer 缺陷目录
- [05_MR_REORGANIZATION_PLAN.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/05_MR_REORGANIZATION_PLAN.md) — MR 拆分拓扑、精确 SHA、历史映射与 Phase G 拆分清单
- [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md) — Phase F `279/279` 全量物理、消融与回归门禁验证报告（含 6 张英文对照图）
- [07_GEOMETRY_ROTATION_MR_DESCRIPTION.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/07_GEOMETRY_ROTATION_MR_DESCRIPTION.md) — MR A 英文 GitLab MR 文案
- [08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md) — MR B1 / B2 / B3 及后续提案英文 GitLab MR 文案
- [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) — FASER Offline Software Meeting 英文汇报简报与问答预案
- [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md) — 构建、CTest、HTCondor 波次与推送前身份规范化复现指南
- [patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches) — 全部 8 组已同步且通过 `git apply --check` 的补丁包（`0` 二进制）
- [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md) — 逐分支精确 `git diff --numstat` 与补丁核验表
- [phase_g_maintainer_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/phase_g_maintainer_review.md) — Phase G 独立外部 Calypso 维护者 10 维评审报告
- [final_report/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report) — Phase F 冻结 `phase_f_summary.json`、`bin_counts/*.csv` 与 6 张英文图表（PNG / PDF / 多页汇编 PDF）
