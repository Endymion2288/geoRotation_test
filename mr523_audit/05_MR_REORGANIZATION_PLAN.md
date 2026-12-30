# MR !523 重构拆分与合入规划（`05_MR_REORGANIZATION_PLAN.md`）

- **日期**：2026-12-30（Remediation v2 最终冻结版；含 `MR B2` `B2-1` `<= 12` 嵌合鬼径迹修复 `6127061e` 与全栈同步）
- **上游基线**：
  - `official/master`：`43dc6000bddc02c05a5526e468edddfbd5855d93`（已合入 `!530` 四站追踪、`!531` `tracking-features-mr`、`!532` 乳胶几何）
  - 上游共享 Draft `!529`（已合入 `!533` 并线性 rebase 至 `43dc6000`）：`da076044d19beab5d42c056c2e353efb0aeaf0a4`（6 commits，`33f, +1,012/-393`，0 bin）
- **重构对照基线**：
  - 远端已推送 `!523`：`841f0218..ebadaa491aa556e1f6a3575bc3165ccec02f46d1`（11 commits，`55f, +4,416/-1,633`，含 `1` 个 `2.27 MB` `.json.gz`）
  - 本地全量 `!523`（`backup/original-mr523`）：`dbe925de..92edaf0df6653501af30bdbe9a5e997237254914`（26 commits，`104f, +19,862/-2,892`，含 `1` 个 `2.27 MB` `.json.gz`）
- **关联文档与冻结实证**：
  - [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md)（104 原文件 + 30 新增文件全口径核销台账）
  - [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md)（与 `!529`/`!530`/`!531`/`!533`/`!534` 重叠及 Option II / 2B-Slim / 4C / B0 架构收敛分析）
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)（全部 8-MR 精确 `git diff --numstat` 与 14 项补丁校验）
  - [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)（11/11 两两 + 1/1 全栈零冲突 `git merge-tree` 原始记录）
  - [master_remediation_blueprint.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/master_remediation_blueprint.md)（Remediation v2 架构蓝图）
  - [material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)（`mra_v2` & `mrc2_geometry` 132 面次逐面查表核验）

---

## 1. 重构背景与五项硬工程原则

原本地 `!523`（`92edaf0d`）在单一分支捆绑了 ACTS 坐标旋转、独立追踪/Fitter/Seeding/Writer 修复、材料映射/被动几何、可选物理调优、研究诊断框架与 `2.27 MB` 二进制材料图（`104f, +19,862/-2,892`）。Stage 19 独立审核（[independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md)）进一步指出前期草案的 5 项核心缺陷：OFF 模式漂移、旧 xAOD 兼容性、`FASERNU-05`/`FASER-01` 材料缺口、接口 ABI 版本未升级，以及 `MR A` 与 `MR B` 并行合并的 10+1 文件冲突。

Remediation v2 严格按以下 5 项约束重构为 **8-MR 零冲突 DAG**（全部提交均经本地构建、CTest 与 `git merge-tree` 核验）：
1. **精确前缀叠层（Exact-Prefix Stacking）**：`MR A` 在 `official/master` (`43dc6000`) 上原样保留 Draft `!529` 的 6 个线性提交（`4af9b1df..da076044`），完整保留 Saimeng / Pawan / Andrea 原署名，仅追加 4 个聚焦提交（`C7..C10`）。
2. **默认 OFF 逐位零漂移 + 100% 旧 xAOD 兼容**：`MR B0` 零重建物理漂移；`MR A` 采用 **Option II**（`localPreserving` 协方差 + `!isRotated` 精确旁路），保证 `MR A OFF == official/master (43dc6000)` 零漂移、100% 兼容既有官方 `master` xAOD 且 `OFF ↔ ON` 跨帧 POCA 闭环；`MR B1` 按 Phase F-v2 Part 1 单因素消融冻结默认策略（旋转门控 `FullMatrixSeedInflation` / `RefitTransportMode=2` / `covLoc0/1`），避免 OFF 模式 overlay/POCA 回归；`MR D` 全部特性默认 `False`。
3. **材料覆盖显式闭环且 0 二进制**：彻底删除 `2.27 MB` `.json.gz`（全部 8 个分支与 14 项补丁均为 **0 二进制**）；`MR A` 采用 **Option 2B-Slim** 内存旋转 + `|z_map - z_srf| <= 5 mm` 校验 + 强制逐站 `approach==1` `ATH_MSG_FATAL` 审计（`FASERNU-04 12/12`、`FASERNU-05 12/12`、`FASER-01 9/9`）；`MR C2` 在消除被动层重叠同时精确保持 Station 0 `approach==1` 原位（`-1883.11/-1851.61/-1820.11 mm`）。
4. **接口 ABI 零破坏**：`IFaserActsExtrapolationTool` 采用 **Option 4C**（v1.0 非虚 inline 外观，原 6 虚槽字节不变）；`IFaserActsTrackingGeometrySvc` 采用 **Option 4B**（尾槽 `[5]` 并升至 v1.1）。
5. **100% 零冲突合入拓扑**：Layer 1 `MR B0` 与 `!529`/`MR A` 0 冲突合并为 `BASE_A` (`0f6000ac`)；Layer 2 上 `MR B3 → B2 → B1 → D` 线性堆叠，正交 `MR C1`、`MR C2` 分别基于 `BASE_A`，**11/11 两两合并 + 1/1 全栈合并全部 0 冲突**。

---

## 2. 最终 8-MR 零冲突拓扑与依赖 DAG

```mermaid
flowchart LR
    M["official/master (43dc6000)"]
    B0["MR B0: review/prereq-cli-safety (5420395e)"]
    P529["Draft !529 verbatim prefix (4af9b1df..da076044)"]
    MRA["MR A: review/geometry-rotation-core (C7..C10 -> a44e6faa)"]
    BASEA["BASE_A: integration/base-a (0f6000ac, 0 conflicts)"]
    B3["MR B3: review/tracking-bugfix-writers (5e9777c8)"]
    B2["MR B2: review/tracking-bugfix-seeding (6127061e)"]
    B1["MR B1 / validation/mra-plus-mrb: review/tracking-bugfix-fitter (d7e13cca)"]
    MRD["MR D: review/optional-features (D1 1f814219 -> D2 74a3e030)"]
    C1["MR C1: review/material-map-mapping (cf4cf105)"]
    C2["MR C2: review/material-map-geometry (f7b2d67e)"]
    F1["Follow-up F1: SegmentFitAlg MT statics"]
    F2["Follow-up F2: MergeTracksAlg BUG-M2..M5"]

    M --> B0 --> BASEA
    M --> P529 --> MRA --> BASEA
    BASEA --> B3 --> B2 --> B1 --> MRD
    BASEA --> C1
    BASEA --> C2
    M -.-> F1
    M -.-> F2
```

---

## 3. 各 MR 精确规范、Diffstat 与 CTest 验证总表

> 下表所有提交 SHA、文件数、增删行与二进制数均与 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md) 逐字一致，全部为 **0 二进制文件**。

| 层级 / MR | 分支名 | 精确 Git 范围 | Commits | Files | Insertions (`+`) | Deletions (`-`) | Net | vs 本地 `!523` (`+19,862`) | vs 远端 `!523` (`+4,416`) | CTests & 核心内容 |
| --- | --- | --- | :-: | :-: | --: | --: | --: | --: | --: | --- |
| 原远端 `!523` | `feat/georotation-tracking-mr` | `841f0218..ebadaa49` | 11 | 55 | `+4,416` | `-1,633` | `+2,783` | `-77.8%` | `100.0%` | 含 `1` 二进制 (`2.27 MB`) |
| 原本地 `!523` | `backup/original-mr523` | `dbe925de..92edaf0d` | 26 | 104 | `+19,862` | `-2,892` | `+16,970` | `100.0%` | `+349.8%` | 含 `1` 二进制 (`2.27 MB`) |
| 上游 Draft `!529` | `geometryRotation-beforeXingMerge` | `43dc6000..da076044` | 6 | 33 | `+1,012` | `-393` | `+619` | `-94.9%` | `-77.1%` | 0 bin；`MR A` 原样前缀 `0001..0006` |
| **L1: MR B0** | `review/prereq-cli-safety` | `43dc6000..5420395e` | 1 | 11 | `+348` | `-75` | `+273` | **`-98.2%`** | **`-92.1%`** | 零漂移前置：实数据 CLI `DoOverflowFilter`、4-st `merge`、`faser_reco.py` `{args.cond}`、`Measurement.h`、`OverlayRDO`/`SelectRDO`、`FASER-TB01` 守卫、`KalmanFitterTool` 判空、`CKF2` `iseed` + 互斥 refit 计数器（`+151L` 测试） |
| **L1: MR A** | `review/geometry-rotation-core` | `43dc6000..a44e6faa` | 10 | 62 | `+3,870` | `-802` | `+3,068` | **`-80.5%`** | **`-12.4%`** | **12/12 CTests PASS**；`C7` `6cea44b9`、`C8` `96f0ec50`、`C9` `7fae79ff`、`C10` `a44e6faa`（Option II + Option 2B-Slim + Option 4C/4B ABI + 9 工具守卫 + 2×2 SPD POCA） |
| ↳ MR A vs `!529` | — | `da076044..a44e6faa` | 4 | 51 | `+3,276` | `-827` | `+2,449` | **`-83.5%`** | **`-25.8%`** | 其中测试占 `+1,302L` |
| ↳ MR A 仅生产 (`C7..C9`) | — | `da076044..7fae79ff` | 3 | 42 | `+1,797` | `-787` | `+1,010` | **`-91.0%`** | **`-59.3%`** | 审阅聚焦增量 |
| **L1 Merge: BASE_A** | `integration/base-a` | `43dc6000..0f6000ac` | 12 | 67 | `+4,216` | `-876` | `+3,340` | **`-78.8%`** | **`-4.5%`** | **13/13 CTests PASS**；`5420395e + a44e6faa` 零冲突二父合并 |
| **L2: MR B3** | `review/tracking-bugfix-writers` | `0f6000ac..5e9777c8` | 1 | 21 | `+3,441` | `-1,792` | `+1,649` | `-82.7%` | `-22.1%` | **17/17 CTests PASS**；4 个诊断 writers 崩溃/OOB/单位/旋转运动学修复、`TruthPDGHelpers`（`MC::charge3` + `Acts::findMass`）、180° 对齐导数修复（`+984L` 测试） |
| **L2: MR B2** | `review/tracking-bugfix-seeding` | `5e9777c8..6127061e` | 1 | 10 | `+1,493` | `-445` | `+1,048` | `-92.5%` | `-66.2%` | **18/18 CTests PASS**；MT 去静态、`isValid` 后降站回退、$O(N^2)$ `Segment` 修复、`CircleFit`/`LinearFit` 20 TeV 回退、`CKF2` 接线 `MinNumberMeasurements`（默认 `12`）并保持 `<= 12` 以阻断三站 `6+6=12` 嵌合鬼径迹（`+591L` 测试） |
| **L2: MR B1** | `review/tracking-bugfix-fitter` (`validation/mra-plus-mrb`) | `6127061e..d7e13cca` | 1 | 14 | `+1,893` | `-189` | `+1,704` | `-90.5%` | `-57.1%` | **19/19 CTests PASS**；弃 256L `FaserActsTrackTransport.h` 复用 `m_transportPropagator`；`UseStationIdForIFT=true` & `UsePreUpdateInnovationChi2=true` 常开，`FullMatrixSeedInflation=True`/`RefitTransportMode=2`/`covLoc0/1=(0.0361, 81.0)` 仅 `ActsGeometryRotation=True` 自动启用（`+692L` 测试） |
| ↳ MR B 栈 (`B3→B2→B1`) | vs `BASE_A` | `0f6000ac..d7e13cca` | 3 | 39 | `+6,827` | `-2,426` | `+4,401` | **`-65.6%`** | `+54.6%` | 严格可加：`3,441+1,493+1,893=6,827`，`1,792+445+189=2,426` |
| ↳ 累积 `BASE_A + MR B` | `validation/mra-plus-mrb` vs `master` | `43dc6000..d7e13cca` | 15 | 90 | `+10,735` | `-2,994` | `+7,741` | `-46.0%` | `+143.1%` | 完整 Phase F-v2 集成验证基线 |
| **L2: MR C1** | `review/material-map-mapping` | `0f6000ac..cf4cf105` | 1 | 21 | `+1,796` | `-350` | `+1,446` | **`-91.0%`** | **`-59.3%`** | **16/16 CTests PASS**；映射配置修复、`MaterialMapJsonNormalization.h`（列主序 + `null` Identity 覆盖 `Surfaces`/`Volumes`）、线程安全 writer、`validate_or_rotate_material_map.py`（`+676L` 测试） |
| **L2: MR C2** | `review/material-map-geometry` | `0f6000ac..f7b2d67e` | 1 | 8 | `+425` | `-78` | `+347` | **`-97.9%`** | **`-90.4%`** | **13/13 CTests PASS**；被动层 0 重叠、Veto Y、4-approach-surface 容纳 `±7 mm` 且 St0 `approach==1` 精确原位 `-1883.11/-1851.61/-1820.11 mm`、`shared_ptr` 防 double-free（`+167L` 测试） |
| **L2: MR D** | `review/optional-features` | `d7e13cca..74a3e030` | 2 | 11 | `+771` | `-10` | `+761` | **`-96.1%`** | **`-82.5%`** | **20/20 CTests PASS**；全默认 OFF：`D1` (`1f814219`, `6f, +213/-10`) + `D2` (`74a3e030`, `7f, +558/-0`，`Eigen::LDLT` SPD 回滚；`+530L` 测试） |
| ↳ 累积 `BASE_A + MR B + MR D` | vs `master` | `43dc6000..74a3e030` | 17 | 92 | `+11,495` | `-2,993` | `+8,502` | `-42.1%` | `+160.3%` | 含全套可选特性 |

---

## 4. 零冲突合并矩阵（`git merge-tree --write-tree` 实测）

直接核验自 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`，与 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt) 逐项一致：**11/11 两两合并 + 1/1 全栈 3-way 合并全部返回 `rc=0, conflicts=0`**。

| 合并组合 | Commit A | Commit B | Merge Base | Exit Code | Conflicts | Merged Tree SHA |
| --- | :-: | :-: | :-: | :-: | :-: | :-: |
| `B0 x !529` | `5420395e` | `da076044` | `43dc6000` | `0` | **0** | `79e831fce3be` |
| `B0 x A` | `5420395e` | `a44e6faa` | `43dc6000` | `0` | **0** | `dd277dd6e8f9` |
| `C1 x C2` | `cf4cf105` | `f7b2d67e` | `0f6000ac` | `0` | **0** | `e55fe6a82130` |
| `B3 x C1` | `5e9777c8` | `cf4cf105` | `0f6000ac` | `0` | **0** | `a55b85486351` |
| `B3 x C2` | `5e9777c8` | `f7b2d67e` | `0f6000ac` | `0` | **0** | `beabb929209c` |
| `B2 x C1` | `6127061e` | `cf4cf105` | `0f6000ac` | `0` | **0** | `4f0be56639f0` |
| `B2 x C2` | `6127061e` | `f7b2d67e` | `0f6000ac` | `0` | **0** | `68583f7183c2` |
| `B1 x C1` | `d7e13cca` | `cf4cf105` | `0f6000ac` | `0` | **0** | `f17f0dce995e` |
| `B1 x C2` | `d7e13cca` | `f7b2d67e` | `0f6000ac` | `0` | **0** | `ffb5cbe898af` |
| `D x C1` | `74a3e030` | `cf4cf105` | `0f6000ac` | `0` | **0** | `2cd0f498e622` |
| `D x C2` | `74a3e030` | `f7b2d67e` | `0f6000ac` | `0` | **0** | `0e3a548af2ec` |
| `FULL_STACK: (B0+A+B3+B2+B1+D) x (C1+C2)` | `74a3e030` | `e55fe6a82130` | `0f6000ac` | `0` | **0** | `b97ed863f6a5` |

---

## 5. 推荐合入顺序与执行路径

1. **阶段 1（Layer 1，完全并行，0 冲突）**：
   - **MR B0** (`review/prereq-cli-safety`, `5420395e`) 直接面向 `official/master` (`43dc6000`) 审阅并合入（`11f, +348/-75`，0 物理漂移，立即修复 3/3 实数据原生 CLI、4-st `merge` CLI、`FASER-TB01` `SIGSEGV`、`Measurement.h` UB 与 `CKF2` `UINT_MAX` 计数）。
   - **MR A** (`review/geometry-rotation-core`, `a44e6faa`) 同步推送：
     - **推荐路径**：将 `C7..C10`（`MR_A_vs_MR529_da076044/`，4 个 commit，`42f, +1,797/-787` 生产代码）直接叠加至共享 Draft `!529`（`da076044`）；
     - **备选路径**：以 `43dc6000..a44e6faa`（10 个 commits，保留 Saimeng/Pawan/Andrea 原提交历史）直接面向 `master` 开启 MR。
   - 两者合入主干后即构成无冲突基准 **`BASE_A`**（`0f6000ac`，13/13 CTests PASS）。
2. **阶段 2（Layer 2 — `BASE_A` 合入后两条完全正交轨道并行推进）**：
   - **追踪缺陷修复线（线性零冲突栈）**：依次合入 **`MR B3`** (`5e9777c8`) → **`MR B2`** (`6127061e`) → **`MR B1`** (`d7e13cca`) →（可选）**`MR D`** (`74a3e030`)。
   - **材料与被动几何线（两项彼此正交，与 `B3..D` 全零冲突）**：并行合入 **`MR C1`** (`cf4cf105`，材料映射/导出管线与行主序规范化) 与 **`MR C2`** (`f7b2d67e`，被动层 0 重叠 + St0 原位保真 + `shared_ptr`)；随后通过 `MR C1 + C2` 在 HTCondor 上为 `FASERNU-04`/`05` 重建原生 24-surface 材料图并发布至 CVMFS DBRelease（不入 Git）。
3. **阶段 3（独立后续热修，不混入本批 8-MR）**：
   - **MR F1**（`SegmentFitAlg.{h,cxx}` 3 个可写 `static` 成员 AthenaMT 数据竞争）与 **MR F2**（`MergeTracksAlg.cxx` `BUG-M2..M5` 四站合轨缺陷）直接基于主干各自单开小型热修 MR。
4. **GitLab 推送前必做项**：
   - 对新增本地提交（保留 `!529` 前缀 `4af9b1df..da076044` 原 Saimeng / Pawan / Andrea 署名不动）统一用官方 CERN 实名与 `@cern.ch` 邮箱重写 Git Author 后再推送至 CERN GitLab。

---

## 6. 原 `!523` 全部 26 个历史提交到最终 8-MR 的完整映射

### 6.1 远端已推送 `!523`（`841f0218..ebadaa49`，11 commits）

| 原 Commit | 原摘要 | 最终去向（MR & Commit SHA） | 说明 |
| :-: | --- | --- | --- |
| `5d881eb6` | Implement ACTS geometry rotation from z to x | **MR A** `4af9b1df` *(verbatim `!529` C1)* | 原样保留 Saimeng 署名 |
| `2ded6fa8` | frame transform helpers, alignment store flag, rotated B-field | **MR A** `af75819f` (`!529` C2) + `6cea44b9` (C7) + `96f0ec50` (C8) | 采纳 `!529` `transformation()`；删 `FaserActsFrameTransforms.h` 与 `AlignmentStore` 改动；引入 Option II `CurvilinearCovarianceTransforms.h` |
| `6319bbd9` | wire runtime `GeometryRotation` through TrackingGeometrySvc/builders | **MR A** `39b9a80e..f4fb53f4` (`!529` C3–C4) + `6cea44b9` (C7) + **MR B0** `5420395e` | 沿用 `!533` 清理构建器；C7 接入 Option 2B-Slim 强制逐站审计；B0 加 `TB01` 守卫 |
| `63897010` | `GeometryRotation` flag, bundled `.json.gz`, frame validator & tests | **MR A** `6cea44b9` (C7) + `a44e6faa` (C10)；**剔除 `.json.gz` 与 `RotatedMaterialMap.py`** | 正式注册 `TrackingGeometry.ActsGeometryRotation=False` + 内存实时旋转 |
| `97b3f452` | seeding MT/NaN fixes + `UseLocalTangent` & `B_eff=0.473662` | **MR B2** `6127061e` *(bugfix)* + **MR D** `1f814219` *(D1 调优)* | 正确性修复与可选调优彻底解耦 |
| `8cfca247` | `IsolateCandidateSmoothing`, rotated `getUnbiasedResidual`, seed cov defaults | **MR A** `96f0ec50`/`7fae79ff` (C8/C9) + **MR B1** `d7e13cca` + **MR D** `74a3e030` (D2) | 赤道 `covPhi=8.41e-6` 与旋转无偏残差归 A；旋转门控 `covLoc0/1` 归 B1；`LDLT` SPD 隔离平滑归 D2 |
| `5a5fff70` | POCA thread-safety/OOB + `FASERNU-05` PixelPreshower in NtupleDumper | **MR A** `96f0ec50` (C8) | 借 Option 4C 非虚 inline `propagateToGeoModelPlane/Z` 彻底清除 `NtupleDumperAlg` 旋转分支并加 2×2 SPD 校验 |
| `0fe31d5e` | writers real-data crashes, leaks, stack OOB, clears, rotated truth | **MR B3** `5e9777c8` | 全套 4 个诊断 writers 安全/单位/帧修复独立归 B3 |
| `17d5d485` | `--geometryRotation` CLI, typos, 4-station merge wiring | **MR B0** `5420395e` + **MR A** `760078ef` (`!529` C5) + `6cea44b9`/`96f0ec50` (C7/C8) | 统一 `--rotateACTS`；`{args.cond}`、`DoOverflowFilter`、4-st `merge` 前置进 B0 |
| `d6d93630` | inflate full seed covariance in `KalmanFitterTool` & drop duplicate `*10` | **MR B1** `d7e13cca` | 经 Phase F-v2 Part 1 消融冻结为旋转门控默认策略 |
| `ebadaa49` | Merge `calypso:master` into branch | *(rebase 消除)* | Layer 1 直接基于 `43dc6000` |

### 6.2 推送后本地演进提交（`35a75b11..92edaf0d`，15 commits）

| 原 Commit | 原摘要 | 最终去向（MR & Commit SHA） | 说明 |
| :-: | --- | --- | --- |
| `35a75b11` | merge official master `dbe925de` | *(rebase 消除)* | 直接以 `43dc6000` 为基底 |
| `942af8f7` | Option A boundary Jacobians, track transport, interface v2.0 | **MR A** `6cea44b9`/`96f0ec50` (C7/C8) + **MR B1** `d7e13cca` | 升级为 Option II + Option 4C/4B ABI；删 `FaserActsTrackTransport.h` 与 `ExternalInterfaceConsumer_test` |
| `cef0395e` | `TruthPDGHelpers` exact K/tau masses & checked pulls | **MR B3** `5e9777c8` | 重写为委托 `TruthUtils/AtlasPID.h` `MC::charge3` + `Acts::findMass`（修 `PDG=32` 与核碎片） |
| `37d7ab70` | passive layer overlaps, service/extrap hardening, JSON validator | **MR A** `6cea44b9`/`96f0ec50` + **MR C1** `cf4cf105` + **MR C2** `f7b2d67e` | 按核心旋转 vs 材料映射工具链 vs 被动几何三向解耦 |
| `544296f2` | seed selection termination, dense indexing, 20 TeV collinear fallback | **MR B2** `6127061e` | 补齐 `B2-C2` 有效后回退、`B2-2` $O(N^2)$ 修复、`B2-3` 与 MT 并发测试 |
| `4a54b25c` | physical FASER `Trk::Track`, native refit, 4-st outlier, MT CKF2 | **MR B0** `5420395e` + **MR A** `96f0ec50` + **MR B2** `6127061e` + **MR B1** `d7e13cca` | B0 承载 `iseed` 与互斥计数器；A 承载 Option II；B2 承载 `MinNumberMeasurements` `<= 12` 嵌合鬼径迹剪枝；B1 承载旋转门控 native refit 与 IFT `station==0` |
| `80626c61` | states writer `q/p` units, periodic summary `dphi`, shared truth extrap | **MR B3** `5e9777c8` | 补齐 `Eigen::LDLT` SPD `eUnbiased`、空 `cluster`/projector 与旋转 `pT/eta` 修复 |
| `f272a2d1` | physical `Trk::Track`, POCA cov transport, signed-distance extrap | **MR B0** `5420395e` (`OverlayRDO`) + **MR A** `96f0ec50` (C8) | 统一收敛至 Option II 与非虚 inline 外推外观 |
| `9502897b` | decouple flag/presets, centralize priors, `AllConfigFlags` | **MR A** `6cea44b9` (C7)；**剔除 `TrackingPreset`** | 彻底移除 `FaserActsConfigFlags.py` 抽象层 |
| `3db5c791` | exact $SO(2)$ near-pole Jacobian & value-owned `MeasurementCalibrator` | **MR B0** `5420395e` (`Measurement.h`) + **MR A** `96f0ec50` (C8) | 升级为任意 $SO(3)$ 视差雅可比与 Option II `R=I` 旁路 |
| `67805687` | layout-safe `FaserJsonMaterialDecorator`, post-build audit, IFT envelope | **MR A** `6cea44b9` (Option 2B-Slim) + **MR C2** `f7b2d67e`（保 St0 原位）；**剔除 `FaserJsonMaterialDecorator`** | 208 行零硬编码 GID 表替代 560 行旧装饰器；C2 解决 `M-5` `+5 mm` 偏移 |
| `cd6909a7` | material regen, mapping context/frame fixes, writer backpressure | **MR C1** `cf4cf105` | 补齐 `M-4` 配置装配、`MaterialMapJsonNormalization.h`、`M-9` 线程安全、`M-11` 内界投影 |
| `f52ba75f` | alignment derivatives, pre-update innovation outlier $\chi^2$, legacy guards | **MR A** `96f0ec50`/`7fae79ff` + **MR B3** `5e9777c8` + **MR B1** `d7e13cca` | 补齐 `B3-7` 180° 模块翻转与 `B1-6`/`B1-7` 隔离与投影行守卫 |
| `49c755d0` | truth hit time `ns` to ACTS `c*t [mm]` in states writer | **MR B3** `5e9777c8` | 保留 `t_eT` 分支兼容，修正残差/pull |
| `92edaf0d` | COOL default, selected track indexing, layout/unit docs | **MR A** `a44e6faa` (C10 `geometry_rotation.md` 74L)；**归档 `NtupleTrackIndexing`** | 精简文档并明确标示对齐导数不支持旋转模式 |

---

## 7. 已导出并经干净 `/tmp` Archive `git apply` 核验的 14 项补丁清单

路径：`/eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches/`（旧草案补丁已全部清空，仅保留下列 14 项最终产物：`10` 个 `.patch` 文件 + `4` 个 `git format-patch` 目录，**0 二进制文件**，全部在对应精确基底的干净 `/tmp` `git archive` 上通过 `git apply --check --whitespace=error`）：

| # | 补丁产物（`mr523_audit/patches/`） | Base -> Tip | 格式 | 大小 | 干净 `/tmp` 核验结果 |
| -: | --- | :-: | --- | --: | :-: |
| 1 | `MR_B0_prereq_cli_safety.patch` | `43dc6000` -> `5420395e` | `git format-patch` (1 commit) | `36,881 B` (`37 KB`) | **PASS** (0 ws warn, 0 bin) |
| 2 | `MR_A_vs_MR529_da076044/` (`0001`–`0004`) | `da076044` -> `a44e6faa` | `git format-patch` series (4 commits) | `259 KB` | **PASS** (4/4, 0 ws warn, 0 bin) |
| 3 | `MR_A_vs_MR529_da076044.patch` | `da076044` -> `a44e6faa` | Combined unified diff | `254,482 B` (`249 KB`) | **PASS** (0 ws warn, 0 bin) |
| 4 | `MR_A_vs_master_43dc6000/` (`0001`–`0010`) | `43dc6000` -> `a44e6faa` | `git format-patch` series (10 commits) | `417 KB` | **PASS** (10/10, 0 new ws warn\*, 0 bin) |
| 5 | `MR_A_vs_master_43dc6000.patch` | `43dc6000` -> `a44e6faa` | Combined unified diff | `324,933 B` (`318 KB`) | **PASS** (0 new ws warn\*, 0 bin) |
| 6 | `MR_B3_writers.patch` | `0f6000ac` -> `5e9777c8` | `git format-patch` (1 commit) | `277,724 B` (`272 KB`) | **PASS** (0 ws warn, 0 bin) |
| 7 | `MR_B2_seeding.patch` | `5e9777c8` -> `6127061e` | `git format-patch` (1 commit) | `97,178 B` (`95 KB`) | **PASS** (0 ws warn, 0 bin) |
| 8 | `MR_B1_fitter.patch` | `6127061e` -> `d7e13cca` | `git format-patch` (1 commit) | `133,079 B` (`130 KB`) | **PASS** (0 ws warn, 0 bin) |
| 9 | `MR_B_stack_on_BASE_A/` (`0001`–`0003`) | `0f6000ac` -> `d7e13cca` | `git format-patch` series (`B3->B2->B1`) | `501 KB` | **PASS** (3/3, 0 ws warn, 0 bin) |
| 10 | `MR_B_stack_on_BASE_A.patch` | `0f6000ac` -> `d7e13cca` | Combined unified diff | `496,498 B` (`485 KB`) | **PASS** (0 ws warn, 0 bin) |
| 11 | `MR_C1_material_mapping.patch` | `0f6000ac` -> `cf4cf105` | `git format-patch` (1 commit) | `117,441 B` (`115 KB`) | **PASS** (0 ws warn, 0 bin) |
| 12 | `MR_C2_material_geometry.patch` | `0f6000ac` -> `f7b2d67e` | `git format-patch` (1 commit) | `41,796 B` (`41 KB`) | **PASS** (0 ws warn, 0 bin) |
| 13 | `MR_D_optional_features/` (`0001`–`0002`) | `d7e13cca` -> `74a3e030` | `git format-patch` series (`1f814219`, `74a3e030`) | `56 KB` | **PASS** (2/2, 0 ws warn, 0 bin) |
| 14 | `MR_D_optional_features.patch` | `d7e13cca` -> `74a3e030` | Combined unified diff | `48,393 B` (`48 KB`) | **PASS** (0 ws warn, 0 bin) |

*\*注：`MR_A_vs_master_43dc6000` 中的尾部空白告警（串行 4 处、合并 2 处）全部源于原样保留的上游 Draft `!529` 提交 `0001`–`0006`（`43dc6000..da076044`）；所有新增提交（`B0`、`C7..C10`、`B3`、`B2`、`B1`、`C1`、`C2`、`D1`、`D2`）均以 `0` 空白告警与 `0` 二进制通过校验。*
