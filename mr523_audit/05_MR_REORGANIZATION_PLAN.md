# MR !523 重构拆分与合入规划（MR Reorganization Plan）

- **文档编号**：`05_MR_REORGANIZATION_PLAN.md`
- **日期**：2026-12-29
- **上游基线**：`official/master` `43dc6000bddc02c05a5526e468edddfbd5855d93`（含 `!530` 四站追踪、`!531` `tracking-features-mr`、`!532` 乳胶几何）
- **上游共享分支**：Draft `!529`（已合入 `!533` 并线性 rebase 至 `43dc6000`）`da076044d19beab5d42c056c2e353efb0aeaf0a4`（6 commits，33 files，`+1,012 / -393`）
- **重构对照基线**：
  - 远端已推送 `!523`：`841f0218..ebadaa49`（11 commits，55 files，`+4,416 / -1,633`，含 `1` 个 `2.27 MB` 二进制 `.json.gz`）
  - 本地全量 `!523`（`backup/original-mr523`）：`dbe925de..92edaf0d`（26 commits，104 files，`+19,862 / -2,892`，含 `1` 个 `2.27 MB` 二进制 `.json.gz`）
- **关联审计文档**：
  - [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md)（全部 104+7 文件的逐文件去向台账）
  - [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md)（与 `!529` / `!530` / `!531` / `!533` 的重叠分析）
  - [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md)（全部追踪缺陷与验证证据目录）
  - [07_GEOMETRY_ROTATION_MR_DESCRIPTION.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/07_GEOMETRY_ROTATION_MR_DESCRIPTION.md)（MR A 英文 GitLab MR 文案）
  - [08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md)（MR B1/B2/B3 及后续提案英文 GitLab MR 文案）
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)（逐分支精确 `git diff --numstat` 统计与补丁验证表）
  - [phase_g_maintainer_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/phase_g_maintainer_review.md)（Phase G 上游维护者视角严格评审与提交前可选拆分清单）

---

## 1. 重构背景与核心原则

原本地 `!523`（`92edaf0d`）在单一 MR 中捆绑了 6 类性质迥异的改动（ACTS 坐标旋转、独立追踪/Fitter/Seeding/Writer 缺陷修复、材料图映射与多层几何修复、可选物理调优、研究诊断框架、以及 `2.27 MB` 二进制材料图），导致 diff 膨胀至 `104 files, +19,862 / -2,892`，且与上游已展开的 Draft `!529`（已合入 Pawan/Andrea 的 `!533`）存在大量命名与实现冲突（`--geometryRotation` vs `--rotateACTS`、默认 ON vs 默认 OFF、旋转 `Trk::Track` vs GeoModel 持久化契约）。

本次重组遵循 5 项硬工程约束，面向 FASER Offline Software Team 人类审阅标准重构：
1. **精确前缀叠层（Exact-Prefix Stacking）**：MR A 在 `official/master` (`43dc6000`) 上原样保留 `!529` 的 6 个线性提交（`4af9b1df..da076044`），完整保留 Saimeng / Pawan / Andrea 署名，仅追加 **4 个外科手术式提交（`C7..C10`）**，支持直接针对 `master` 或直接基于 `!529` 两种合入路径。
2. **默认行为零漂移**：`--rotateACTS` / `TrackingGeometry.ActsGeometryRotation` 默认 `False`；关闭时 MR A 与 `master` (`43dc6000`) 保持物理零漂移；MR D 全部调优/诊断功能默认 `False`。
3. **缺陷修复完全解耦**：与几何旋转无关的 Fitter/Outlier/IFT、Seeding/MT/CKF2、Writers/CLI 缺陷全部拆分为直接基于 `43dc6000` 的独立可合并 MR（`MR B1`、`MR B2`、`MR B3`），零依赖 MR A 或 `!529`，维护者可任意单独合入。
4. **100% 消除二进制与过度抽象**：彻底移除 `2.27 MB` `.json.gz`（MR A 以 ~50 行 `TransformingJsonMaterialDecorator` 在内存实时旋转未旋转材料图），剥离 `TrackingPreset`、`LegacyRotatedTrackInput`、旋转坐标 Ntuple、`FASER_EFFECTIVE_CONFIG_JSON` 等研究/兼容层。
5. **不越界混入既有上游独立问题**：审计新定位但原 `!523` 未改动的 `SegmentFitAlg` MT 静态成员与 `MergeTracksAlg` 四站缺陷不混入本批 MR，单独列为后续热修提案 `MR F1` / `MR F2`。

---

## 2. 新 MR 拓扑与依赖 DAG

```mermaid
flowchart LR
    M["official/master (43dc6000)"]
    P529["Draft !529 verbatim prefix (4af9b1df..da076044)"]
    MRA["MR A: review/geometry-rotation-core (C7..C10 -> 5c0ce397)"]
    B1["MR B1: review/tracking-bugfix-fitter (c4526ccf)"]
    B2["MR B2: review/tracking-bugfix-seeding (c18c6a53)"]
    B3["MR B3: review/tracking-bugfix-writers (dd655795)"]
    MRB["MR B stack: review/tracking-bugfixes (2835ca6f)"]
    INT["Integration: validation/mra-plus-mrb (dd7f9ae8)"]
    MRC["MR C: review/material-map (M1..M3 -> 95f491ab)"]
    MRD["MR D: review/optional-features (D1..D2 -> c3582481)"]
    F1["Follow-up MR F1: SegmentFitAlg MT statics"]
    F2["Follow-up MR F2: MergeTracksAlg BUG-M2..M5"]

    M --> P529 --> MRA
    M --> B1
    M --> B2
    M --> B3
    M --> MRB
    MRA --> INT
    MRB --> INT
    MRA --> MRC
    INT --> MRD
    M -.-> F1
    M -.-> F2
```

---

## 3. 各 MR 精确规范、Diffstat 与评审预算

> 所有提交 SHA、文件数与行号增量均经 `git rev-list` / `git diff --numstat` 直接核验，`0` 二进制文件。

| MR | 分支名 | 基底 | 精确提交 SHA（按时间序） | 文件数 & Diffstat | 独立源码评审状态 | 预计人类审阅范围与时间 |
| --- | --- | :-: | --- | :-: | :-: | --- |
| **MR A** | `review/geometry-rotation-core` | `43dc6000` *(或 `da076044`)* | Prefix: `4af9b1df..da076044` (6 commits)<br>`C7`: `c8b7c770`<br>`C8`: `3f54154f`<br>`C9`: `c459a110`<br>`C10`: `5c0ce397` | vs `43dc6000`: **54 files**, `+2,518 / -666`<br>vs `!529`: **41 files**, `+1,920 / -687` *(生产 `C7..C9`: 34 files, `+1,217 / -684`)* | **PASS** (Phase G final, 0/0/0) | **30–45 min**（若基于 `!529` 仅审 4 commits：`AllConfigFlags` + 内存材料旋转 + `CurvilinearCovarianceTransforms.h` + 外推外观 + 精简测试） |
| **MR B1** | `review/tracking-bugfix-fitter` | `43dc6000` | `c4526ccf` (1 commit) | **14 files**, `+1,534 / -309` *(测试占 433L)* | **PASS** (R2+hdr, 0/0/0；见 §8 可选拆 B1a/B1b) | **20–25 min**（`FaserActsOutlierFinder` IFT/创新 $\chi^2$、`KalmanFitterTool` 整矩阵缩放+6×6 输运+native `TrackProxy`、`Measurement.h`、`sigma_loc0/1` 交换修复） |
| **MR B2** | `review/tracking-bugfix-seeding` | `43dc6000` | `c18c6a53` (1 commit) | **11 files**, `+1,076 / -374` *(测试占 265L)* | **PASS** (R2, 0/0/0；见 §8 `CKF2` 范围与拆分说明) | **15–20 min**（`CircleFit` 共线/2-pass、`CircleFitTrackSeedTool` 去静态 map/死循环/20 TeV 回退、`CKF2` 次优轨 `MinNumberMeasurements`/`NaN` 排序、`OverlayRDO` 判空） |
| **MR B3** | `review/tracking-bugfix-writers` | `43dc6000` | `dd655795` (1 commit) | **16 files**, `+1,381 / -461` *(测试占 419L)* | **PASS** (R2, 0/0/0；见 §8 提交前清理项) | **20–25 min**（`TruthPDGHelpers`、States/Summary/Seed/Alignment writers 崩溃/单位/SPD 降权修复、`faser_ntuple_maker.py` 4-st merge CLI） |
| **MR B (合并栈)** | `review/tracking-bugfixes` | `43dc6000` | `c4526ccf` (B1) → `1fadf5a8` (B2) → `2835ca6f` (B3) | **39 files**, `+3,991 / -1,144` | **PASS**（3 个子分支全过，仅 1 处 CMake 相邻行合并） | 可替代 B1+B2+B3 作为单栈合入（或逐个合入三个独立 MR） |
| **Integration** | `validation/mra-plus-mrb` | `c4407a8c` + `2835ca6f` | `dd7f9ae8` (单次 2-parent merge) | vs `c4407a8c`: **38 files**, `+4,033 / -1,274`<br>vs `43dc6000`: **78 files**, `+6,528 / -1,716` | **PASS** (R2, 0/0/0) | Phase F `B6`/`B7` 集成验证分支 & MR D 基底（基于前一版 MR A `c4407a8c`，不直接作为上游 MR 提交） |
| **MR C** | `review/material-map` | `5c0ce397` (MR A) | `M1`: `0bced929`<br>`M2`: `73cb4d91`<br>`M3`: `95f491ab` | **22 files**, `+2,291 / -280` *(M1: 10f `+369/-151`; M2: 4f `+179/-47`; M3: 8f `+1,743/-82`; 0 二进制)* | **PASS (0/0/0) & `12/12` CTest PASS** *(含 M1 row-major 修复与 M3 Eigen `Vector2(0.0, 0.0)` 修复；见 §8 拆分建议)* | **25–30 min**（材料映射/I/O 旋转与 ACTS v32 row-major 修复、被动重叠/Veto Y/IFT 包络修复、多纪元校验装饰器 + Python CLI + CVMFS 重建方案） |
| **MR D** | `review/optional-features` | `dd7f9ae8` (MR A+B) | `D1`: `46293209`<br>`D2`: `c3582481` | **10 files**, `+570 / -9` *(测试占 270L)* | **PASS** (R2, 0/0/0；见 §8 延后策略) | **15 min**（全部默认 OFF 的 opt-in 功能：局部切线/等效偶极场/各向异性旋转 `covPhi`、多候选隔离 RTS smoothing；建议延后至 MR A+B 合入后评估） |

**整体瘦身对比**：
- 相对本地 `!523`（`+19,862` 行，104 文件，`2.27 MB` 二进制），核心 **MR A** 削减 **`-87.3%`** 插入行数（vs 远端已推送 `!523` `+4,416` 行削减 **`-43.0%`**；若基于 `!529` 仅 `+1,217 / -684` 生产代码，削减 **`-93.9%`**），且 **100% 消除二进制文件**。
- 全部独立缺陷修复 **MR B1 / B2 / B3** 单体均在 `11–16` 文件、15–25 分钟审阅量级内（若按 §8 拆出 `B1a` 与 `OverlayRDO`/`faser_ntuple_maker.py`，核心热修可进一步缩至 ~150 行）。

---

## 4. 推荐合入顺序与执行路径

1. **阶段 1（可完全并行，零阻塞）**：
   - **MR B1 (`c4526ccf`)、MR B2 (`c18c6a53`)、MR B3 (`dd655795`)** 均直接基于 `official/master` (`43dc6000`) 且互相正交（仅 B1/B2 在 `FaserActsKalmanFilter/CMakeLists.txt` 末尾各加一个 `atlas_add_test` 块）。**可立即单独推送并并行审阅/合入**，无需等待几何旋转 MR。
   - **MR A (`5c0ce397`)** 同步推送：
     - **推荐路径**：将 `C7..C10`（`MR_A_vs_MR529_da076044/`，4 个 patch）直接推送/叠加至共享 Draft `!529`（`da076044`），审阅者仅需审查 4 个聚焦提交；
     - **备选路径**：若 `!529` 改为由本分支取代，直接以 `43dc6000..5c0ce397`（10 个 commits，保留 Saimeng/Pawan/Andrea 原提交历史）面向 `master` 开启 MR。
2. **阶段 2（MR A 合入后）**：
   - **MR C (`review/material-map`, `95f491ab`)** 建议按 §8 拆为 `M1`（材料映射/I/O 与 ACTS v32 row-major 修复）和 `M2`（`FaserActsLayerBuilder` / `CuboidVolumeBuilder` 几何修复）分别提交，并在 HTCondor 上为 `FASERNU-04` 与 `FASERNU-05` 生成 24-surface 干净材料图发布至 CVMFS DBRelease（不入 Git）；`M3` 运行时跨 epoch GID remapper 暂缓，视 Pawan 的 DBRelease 重建计划决定取舍。
3. **阶段 3（MR A + MR B 均合入后）**：
   - **MR D (`review/optional-features`, `c3582481`)** 延后至 MR A + MR B 均合入 `master` 后基于新 `master` 重新评估（见 §8），不基于临时合并分支 `dd7f9ae8` 直接提交。
4. **阶段 4（独立后续热修，与 `!523` 解耦）**：
   - **MR F1**（`SegmentFitAlg.{h,cxx}` 3 个可写 `static` 成员引发 AthenaMT 漂移）与 **MR F2**（`MergeTracksAlg.cxx` `BUG-M2..M5` 四站合并缺陷）各自直接基于 `master` 单独开小 MR。

---

## 5. 包含项 vs 明确剔除项清单

| 类别 | 决策 | 具体内容与工程理由 |
| --- | :-: | --- |
| **保留 — 核心旋转（MR A）** | **纳入** | `!529` 几何核心 + `AllConfigFlags` 注册 + `FASERMagneticFieldWrapper` `.linear()` 矢量旋转与梯度修复 + `TransformingJsonMaterialDecorator` 内存材料旋转 + `CurvilinearCovarianceTransforms.h` 通用 $SO(3)$ 精确雅可比 + Option A GeoModel `Trk::Track` + `IFaserActsExtrapolationTool::propagateToGeoModelPlane/Z`（净删 `NtupleDumperAlg` 400+ 行旋转分支）+ 旋转赤道 `sigma_phi = sigma_theta` + POCA 线程安全与 OOB 修复 + 精简 CTest/文档 |
| **保留 — 独立 Bugfix（MR B1/B2/B3）** | **纳入** | B1: `Measurement.h` 值持有、Fitter 单次整矩阵 `cov *= scale` + 6×6 输运 + native `TrackProxy`、4-st IFT `station==0` + 预更新创新 $\chi^2$、`sigma_loc0/1` 对调修复；B2: `CircleFit` 共线/2-pass、去 `static` map、无条件 `pop_front` 防死循环、`CKF2` 次优轨 `MinNumberMeasurements` 剪枝（保留 `allTracks.front()` 无条件）/`NaN` 排序、`OverlayRDO` 判空；B3: `TruthPDGHelpers`、4 个诊断 Writer 的 OOB/泄漏/单位/SPD 降权/实数据防崩溃/对齐导数守卫、`faser_ntuple_maker.py` 4-st merge CLI |
| **保留 — 材料与几何加固（MR C）** | **纳入** | 旋转帧 `FaserActsMaterialMapping`（修 `z_ini` 反向步）与 Writer 加固（含 ACTS `v32.0.2` `Surfaces`/`Volumes` row-major 规范化）、被动闪烁体重叠拆分 / Veto Y / Run-15000 IFT 包络、多纪元校验装饰器（含 `ProtoSurfaceMaterial` 与横向 Y 校验）与 Python 校验 CLI（提交前建议按 §8 拆分 `M1`/`M2` 并暂缓 `M3`） |
| **保留 — 可选特性（MR D）** | **纳入** | 默认 OFF 的 `UseLocalTangent`、`SeedBFieldTesla`、成对保护的 `anisotropicRotatedCovPhi`、`IsolateCandidateSmoothing`（含前置组件校验与原子回滚） |
| **剔除 — 二进制材料图** | **删除** | `Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz`（`2.27 MB`）：违反 Git 仓库规范，由 MR A 内存旋转 + MR C CVMFS 重建替代 |
| **剔除 — 过渡/研究层** | **归档至私有研究分支** | `LegacyRotatedTrackInput`、旋转坐标 Ntuple 输出分支、`TrackingPreset` 配置抽象、`FASER_EFFECTIVE_CONFIG_JSON`、`ExternalInterfaceConsumer_test.cxx`、以及 `92edaf0d` 中超过 1,300 行的冗余单测膨胀代码 |
| **剔除 — 上游死 Diff** | **还原** | `!529` 遗留的 `TruthBasedInitialParameterTool.{h,cxx}` 6 行无效 `#include`/空行（MR A 相对 `43dc6000` 为 0 diff） |
| **单列 — 既有上游独立缺陷** | **移交 MR F1 / F2** | `SegmentFitAlg.{h,cxx}` 3 个可写 `static` 成员（MR F1）；`MergeTracksAlg.cxx` `BUG-M2..M5`（MR F2）。原 `!523` 未触及这些文件，不扩大本轮审阅面 |

---

## 6. 原 `!523` 全部 26 个历史提交到新 MR 的完整映射

### 6.1 远端已推送 `!523`（`841f0218..ebadaa49`，11 commits）

| 原 Commit | 原摘要 | 新去向（MR & Commit） | 说明 |
| :-: | --- | --- | --- |
| `5d881eb6` | Implement ACTS geometry rotation from z to x | **MR A** `4af9b1df` *(verbatim `!529` C1)* | 原样保留 Saimeng 署名 |
| `2ded6fa8` | frame transform helpers, alignment store flag, rotated B-field | **MR A** `af75819f` (`!529` C2) + `c8b7c770` (C7) + `3f54154f` (C8) | 用 `!529` `FaserActsGeometryContext::transformation()` + `CurvilinearCovarianceTransforms.h` 取代 `FaserActsFrameTransforms.h` |
| `6319bbd9` | wire runtime `GeometryRotation` through TrackingGeometrySvc/builders | **MR A** `39b9a80e..f4fb53f4` (`!529` C3–C4) + `c8b7c770` (C7) | 采用 `!533` 清理后的几何构建器，废弃默认 `True`；`C7` 改用 `decoratedSurfaceCount()` 校验材料挂载 |
| `63897010` | `GeometryRotation` flag, bundled `.json.gz`, frame validator & tests | **MR A** `c8b7c770` (C7) + `5c0ce397` (C10)；**剔除 `.json.gz`** | 改用 `TrackingGeometry.ActsGeometryRotation`（默认 `False`）与内存材料旋转 |
| `97b3f452` | seeding MT/NaN fixes + `UseLocalTangent` & `B_eff=0.473662` | **MR B2** `c18c6a53` *(Bugfix)* + **MR D** `46293209` *(D1 调优)* | 彻底解耦正确性修复与物理调优 |
| `8cfca247` | `IsolateCandidateSmoothing`, rotated `getUnbiasedResidual`, seed cov defaults | **MR A** `c459a110` (C9) + **MR B1** `c4526ccf` + **MR D** `c3582481` (D2) | `sigma_phi=sigma_theta` 与 `CircleFit` `m_initialSurface`/Writers 旋转对齐归 MR A，`covLoc0/1` 归 B1，隔离 smoothing 归 D2 |
| `5a5fff70` | POCA thread-safety/OOB + `FASERNU-05` PixelPreshower in NtupleDumper | **MR A** `3f54154f` (C8) | 通过 `IFaserActsExtrapolationTool::propagateToGeoModelPlane/Z` 彻底消除 `NtupleDumperAlg` 旋转分支 |
| `0fe31d5e` | writers real-data crashes, leaks, stack OOB, clears, rotated truth | **MR A** `c459a110` (C9 OOB 热修 + Summary/Alignment 旋转面) + **MR B3** `dd655795` | 完整拆分为独立可审的 Writer 修复 MR |
| `17d5d485` | `--geometryRotation` CLI, typos, 4-station merge wiring | **MR A** `760078ef` (`!529` C5) + `c8b7c770` (C7) + **MR B3** `dd655795` | 统一采用 `--rotateACTS`；4-st merge & `--overflowFilt` 归 B3 |
| `d6d93630` | inflate full seed covariance in `KalmanFitterTool` & drop duplicate `*10` | **MR B1** `c4526ccf` | 单次整矩阵 `cov *= scale` 独立于旋转 |
| `ebadaa49` | Merge `calypso:master` into branch | *(rebase 消除)* | 所有新分支直接基于最新 `43dc6000` |

### 6.2 推送后本地演进提交（`35a75b11..92edaf0d`，15 commits）

| 原 Commit | 原摘要 | 新去向（MR & Commit） | 说明 |
| :-: | --- | --- | --- |
| `35a75b11` | merge official master `dbe925de` | *(rebase 消除)* | 直接以 `43dc6000` 为基底 |
| `942af8f7` | Option A boundary Jacobians, track transport, interface v2.0 | **MR A** `3f54154f` (C8) + **MR B1** `c4526ccf` *(精简 `FaserActsTrackTransport.h`)* | 剔除 `ExternalInterfaceConsumer_test` 与 `bool rotated` 参数 |
| `cef0395e` | `TruthPDGHelpers` exact K/tau masses & checked pulls | **MR B3** `dd655795` | 精简 25 个冗余中性 `case`（200L；提交前可进一步委托给 `TruthUtils/AtlasPID.h` + `Acts/Definitions/ParticleData.hpp`，见 §8） |
| `37d7ab70` | passive layer overlaps, service/extrap hardening, JSON validator | **MR A** `c8b7c770`/`3f54154f` + **MR C** `M2` (`73cb4d91`) & `M3` (`95f491ab`) | 按旋转核心 vs 材料/被动几何拆分 |
| `544296f2` | seed selection termination, dense indexing, 20 TeV collinear fallback | **MR B2** `c18c6a53` | 补齐 `used_clusters` 同步与 `initialize()` 正定校验 |
| `4a54b25c` | physical FASER `Trk::Track`, native refit, 4-st outlier, MT CKF2 | **MR A** `3f54154f` (C8) + **MR B1** `c4526ccf` + **MR B2** `c18c6a53` | 补齐 `CKF2::m_minNumberMeasurements` 次优轨剪枝与 `NaN` 排序 |
| `80626c61` | states writer `q/p` units, periodic summary `dphi`, shared truth extrap | **MR B3** `dd655795` | 补齐 `LDLT` SPD `eUnbiased` 与共享 `TrajectoryStateHelpers.h` |
| `f272a2d1` | physical `Trk::Track`, POCA cov transport, signed-distance extrap | **MR A** `3f54154f` (C8) + **MR B2** `c18c6a53` (`OverlayRDO`) | 经 GeoModel 外推外观统一收敛 |
| `9502897b` | decouple flag/presets, centralize priors, `AllConfigFlags` | **MR A** `c8b7c770` (C7 `AllConfigFlags`)；**剔除 `TrackingPreset`** | 去除研究期 preset 抽象层 |
| `3db5c791` | exact $SO(2)$ near-pole Jacobian & value-owned `MeasurementCalibrator` | **MR A** `3f54154f` (C8) + **MR B1** `c4526ccf` (`Measurement.h`) | 升级为任意 $SO(3)$ 通用视差雅可比与精确斜射线逆投影 |
| `67805687` | layout-safe `FaserJsonMaterialDecorator`, post-build audit, IFT envelope | **MR C** `M2` (`73cb4d91`) & `M3` (`95f491ab`) | 补齐横向 Y 容差、混合帧拒绝、`ProtoSurfaceMaterial`、`findVolume` 核验 |
| `cd6909a7` | material regen, mapping context/frame fixes, writer backpressure | **MR C** `M1` (`0bced929`) | 补齐 `z_ini` 反向步、ROOT I/O 返回值校验及 ACTS v32 `Surfaces`/`Volumes` row-major 规范化 |
| `f52ba75f` | alignment derivatives, pre-update innovation outlier $\chi^2$, legacy guards | **MR A** `c459a110` (C9 `FaserActsKalmanFilterAlg` + `RootAlignmentDerivativesWriterTool`) + **MR B1** `c4526ccf` + **MR B3** `dd655795` | 补齐 `RootAlignmentDerivativesWriterTool` Round 3 守卫与旋转适配 |
| `49c755d0` | truth hit time `ns` to ACTS `c*t [mm]` in states writer | **MR B3** `dd655795` | 保留 `t_eT` 旧单位分支兼容，修正残差/pull |
| `92edaf0d` | COOL default, selected track indexing, layout/unit docs | **MR A** `5c0ce397` (C10 `geometry_rotation.md`)；**剔除研究文档/COOL 残留** | 精简为 ~50 行开发者说明；并移除与 `FaserActsFrameTransforms_test` 重叠的 `PointOfClosestApproachTransport_test.cxx` |

---

## 7. 已导出并经 `git apply --check` 验证的补丁包清单

路径：`/eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches/`（全部 8 组补丁与当前最终分支 tip 100% 同步，`0` 二进制文件，均已在干净 `/tmp` 基底快照上通过 `git apply --check`）：

- `MR_A_vs_master_43dc6000/`（10 patches `0001`–`0010`, `335 KB`）+ `MR_A_vs_master_43dc6000.patch`（`238 KB`）— **SYNCED & PASS** (`43dc6000` → `5c0ce397`)
- `MR_A_vs_MR529_da076044/`（4 patches `0001`–`0004`, `176 KB`）+ `MR_A_vs_MR529_da076044.patch`（`167 KB`）— **SYNCED & PASS** (`da076044` → `5c0ce397`, 0 whitespace warnings)
- `MR_B1_fitter.patch`（`108 KB`）— **SYNCED & PASS** (`43dc6000` → `c4526ccf`, 0 whitespace warnings)
- `MR_B2_seeding.patch`（`75 KB`）— **SYNCED & PASS** (`43dc6000` → `c18c6a53`, 0 whitespace warnings)
- `MR_B3_writers.patch`（`114 KB`）— **SYNCED & PASS** (`43dc6000` → `dd655795`, 0 whitespace warnings)
- `MR_B_combined/`（3 patches `0001`–`0003`, `300 KB`）+ `MR_B_combined.patch`（`290 KB`）— **SYNCED & PASS** (`43dc6000` → `2835ca6f`, 0 whitespace warnings)
- `MR_C_material_map/`（3 patches `0001`–`0003`, `147 KB`）+ `MR_C_material_map.patch`（`139 KB`）— **SYNCED & PASS** (`5c0ce397` → `95f491ab`, 0 whitespace warnings)
- `MR_D_optional_features/`（2 patches `0001`–`0002`, `42 KB`）+ `MR_D_optional_features.patch`（`36 KB`）— **SYNCED & PASS** (`dd7f9ae8` → `c3582481`, 0 whitespace warnings)

---

## 8. Phase G Maintainer 评审反馈与提交前可选拆分/清理清单

结合 Phase G 上游维护者视角评审（[phase_g_maintainer_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/phase_g_maintainer_review.md)），以下汇总面向人类审阅者的进一步瘦身选项、边界纠偏与推送前必做项（不改变已验证 MR A `5c0ce397` 的核心方案）：

1. **可选的审阅友好型进一步拆分**：
   - **MR B1 → `B1a` + `B1b`**：优先合入 **`B1a`**（约 ~150 行核心缺陷修复：双倍对角膨胀修复、`covLoc0/1` 对调修复、`FaserActsOutlierFinder` 4-station IFT `station==0` 与预更新创新 $\chi^2$、`Measurement.h` 值持有消除悬挂引用）；将 refit 输运与 native `TrackProxy` 单独作为 **`B1b`**，并删除 `FaserActsTrackTransport.h` 中 ~160 行手写直行 6×6 Jacobian，直接复用 `KalmanFitterTool` 已有成员 `m_transportPropagator`。
   - **MR B2 瘦身与拆分**：可将 `TrackerRecAlgs/OverlayRDO`（`OverlayRDOAlg.cxx`、`SelectRDOAlg.cxx` 判空修复，仅 4 行）拆成独立极小 MR；同时在 `CircleFitTrackSeedTool` 中移除 `FixGetYNaN` 属性开关（无条件修 NaN）并精简 `DenseIndexOutcome` / `registerDenseMeasurementIndex` 包装模板。
   - **MR C 拆分与 `M3` 延后**：将 **`M1`**（`0bced929`，材料映射/I/O 旋转与 ACTS `v32.0.2` `Transform3JsonConverter` `Surfaces` & `Volumes` row-major 规范化修复）与 **`M2`**（`73cb4d91`，`FaserActsLayerBuilder` / `CuboidVolumeBuilder` 被动重叠、Veto Y、IFT 包络修复）拆为两个独立 MR 分别送审；暂缓 **`M3`**（`95f491ab`，运行时跨 epoch GID remapper 与 Python 校验器），先与 Pawan 确认是否直接通过 `M1 + M2` 重新生成原生 `FASERNU-04` / `FASERNU-05` DBRelease 材料图。
   - **MR D 延后**：暂缓提交 `review/optional-features`（`c3582481`），待 MR A 与 MR B 合入 `master` 后基于新 `master` 重新评估（删除生产头文件未引用的 `kEffectiveSeedBFieldTesla`，避免在主干长期保留默认 OFF 的无 CLI 死开关）。
2. **MR B3（`dd655795`）提交前清理要点**：
   - 将跨包且与 diagnostic writers 无关的 `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py`（25 行，4-station merge CLI 与 `--overflowFilt` 修复）拆出为独立小 MR；
   - `TrackingTruthUtils/TruthPDGHelpers.h`（及对应 146 行单测）存在与 Athena `TruthUtils/AtlasPID.h`（`MC::charge(pdgId)`）及 ACTS `Acts/Definitions/ParticleData.hpp`（`Acts::findParticleData` / `findCharge` / `findMass`）的功能重叠，提交前建议委托给上述标准工具以大幅删减手写 PDG `switch` 表；
   - 在 `RootTrajectoryStatesWriterTool.cxx:479` 读取 `cluster = sl.hit()` 后补齐 `if (cluster == nullptr) continue;` 空指针保护（与 `RootAlignmentDerivativesWriterTool` 保持一致）。
3. **MR B2（`c18c6a53`）`CKF2::MinNumberMeasurements` 准确范围说明**：
   - `CKF2.cxx` 中 `m_minNumberMeasurements` 仅用于替换**次优径迹剪枝条件**（`p.nMeasurements <= minMeasurements`）中的硬编码 `12`，主径迹 `allTracks.front()` 仍按上游原策略无条件保留（避免影响 2-station / pilot tracks）；而 `< 5`-hit 径迹的底层下溢保护位于 `CreateTrkTrackTool` 中，MR 描述与提交说明须与此实现严格一致。
4. **GitLab 推送前必做：重写 Git Author 身份**：
   - 当前本地重构提交的 author 记录为 `Endymion in lxplus <chengx22@mails.tsinghua.edu.cn>`；在向 CERN GitLab 推送任何新分支前，须对新增提交（保留 `!529` 前缀 `4af9b1df..da076044` 原 Saimeng / Pawan / Andrea 署名不动）统一用官方 CERN 实名与 `@cern.ch` 邮箱执行 `git rebase` / `git filter-repo` 署名规范化。
