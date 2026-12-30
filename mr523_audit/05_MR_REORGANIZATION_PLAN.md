# MR !523 重构拆分与合入规划（`05_MR_REORGANIZATION_PLAN.md`）

- **日期**：2026-12-30（Remediation v3 / Stage 21 最终冻结版；完成 Round 2 全部 `R1`–`R10` + `§4` 整改、13/13 零冲突合并矩阵、`validation/fullstack-v3` `27/27` CTest 与 Phase F-v3 `303/303` 分片验证）
- **上游基线**：
  - `official/master`：`43dc6000bddc02c05a5526e468edddfbd5855d93`（已合入 `!530` 四站追踪、`!531` `tracking-features-mr`、`!532` 乳胶几何）
  - 上游共享 Draft `!529`（已合入 `!533` 并线性 rebase 至 `43dc6000`）：`da076044d19beab5d42c056c2e353efb0aeaf0a4`（6 commits，`33f, +1,012/-393`，0 bin）
- **重构对照基线**：
  - 远端已推送 `!523`：`841f0218..ebadaa491aa556e1f6a3575bc3165ccec02f46d1`（11 commits，`55f, +4,416/-1,633`，含 `1` 个 `2.27 MB` `.json.gz`）
  - 本地全量 `!523`（`backup/original-mr523`）：`dbe925de..92edaf0df6653501af30bdbe9a5e997237254914`（26 commits，`104f, +19,862/-2,892`，含 `1` 个 `2.27 MB` `.json.gz`）
- **关联文档与冻结实证**：
  - [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md)（104 原文件 + 40 新增/首改文件 = 124 全栈文件全口径核销台账）
  - [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md)（与 `!529`/`!530`/`!531`/`!533`/`!534` 重叠、`b1_ift` 暴露的 3 项 `!529` 缺陷与 `B5 vs B1_ift` `R9` 同容器实证）
  - [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md)（全链缺陷台账，含 Round 2 `R1`/`R2`/`R3`/`R4`/`R5`/`R9` 精确源码与实测证据）
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)（Stage 21 最终分支精确 `git diff --numstat`、`0` 二进制与 14 项补丁校验）
  - [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)（`13/13` 零冲突 `git merge-tree` 原始记录）
  - [phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json)（13 臂 `303/303` 分片、`100.0%` R8 溯源与全套严格门禁）
  - [material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)、[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)、[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)

---

## 1. 重构背景与五项硬工程原则

原本地 `!523`（`92edaf0d`）在单一分支捆绑了 ACTS 坐标旋转、独立追踪/Fitter/Seeding/Writer 修复、材料映射/被动几何、可选物理调优、研究诊断框架与 `2.27 MB` 二进制材料图（`104f, +19,862/-2,892`）。经 Stage 19 与 Stage 20 第二轮独立审核（[independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage20_mr523_review/20261230_7118741/independent_review.md) `R1`–`R10` & `§4`），Remediation v3 在零冲突 **8-MR DAG** 上完成全部加固并经 `validation/fullstack-v3`（`c1dbcfc9`, `27/27` CTest）与 Phase F-v3（`303/303` 分片）闭环：

1. **精确前缀叠层（Exact-Prefix Stacking）**：`MR A`（`e6134c62`）在 `official/master` (`43dc6000`) 上原样保留 Draft `!529` 的 6 个线性提交（`4af9b1df..da076044`），完整保留 Saimeng / Pawan / Andrea 原署名，仅追加 4 个聚焦提交（`C7..C10`）。
2. **默认 OFF 精确闭合口径与 100% 旧 xAOD 兼容（`R5`/`R10`）**：
   - **严格 `0.0` 与机器精度 OFF 闭合（`R10.1`）**：`MR B0` 非 merge 全部样本，以及 `MR D` 默认全关/隔离平滑对照 `B8_def vs B7`、`B8_smooth vs B8_def`、`B8 vs B8_tancov`（`12/12` 分片全组）均为全字段严格 `0.0`（含 `extrap=0.0`、`poca_dchi2=0.0`）；`MR A`（`B4 vs B0_prereq`）在全部 **3-station MC**（`mc_3st_muons`/`bwd`/`mc_3st_dark_photon`/`bwd`）、**overlay**（`110,875` 事例）与 `st0 == 0` 径迹（含 `R5` OFF 模式 `perp(mom)` 快速路径）上起始运动学（`x0/y0/z0/p0/charge`）、匹配键、POCA 有效性与 2-track overlay 严格 `0.0`（`+0/-0`, `max|Δp/p|=0.0`, `poca_drifted=0`），而外推面位置（`<= 9.95e-14 mm`）与 POCA `x/y/chi2`（`dx/dy <= 4.26e-14 mm`, `dchi2 <= 1.82e-12`）在机器精度浮点舍入内一致。
   - **有意且记录在案的 `R4` 材料守卫差异**：(1) **`FASERNU-05`** 硅材料覆盖从 `3/12` 修复至 `12/12`（实数据 `96` 共同、`+17` 增、`-1` 失）；(2) **`FASERNU-04` 4-station `st0 > 0`** 径迹因 `R4` 拒绝 `vol=4,7,8,10` 4 个错位全零被动面（`dz = -21, -169, -193, -1604 mm`）移除了 4 次伪 Navigator 步长截断，引入极微小 RK4 步长差（中位 `|Δp/p| ≈ 9×10⁻⁸`：`9.51e-8` fwd / `8.57e-8` bwd / `9.45e-8` merge / `2.74e-7` 实数据 fwd）。
   - `MR A` 保持 Option II + `R2` 显式基底转换（`persistedSurfaceLocalToAthenaCurvilinearCovariance`、可选 `covarianceSurfaceTransform`、POCA `UseOriginSurfaceBasis` 默认 `false`）兼容全部既有 `master` xAOD；`MR B1` 旋转门控 `F2/F3/F4b` 并新增直接 `Trk` refit `buildDirectTrkRefitSourceParameters`；`MR D` 全部 3 项开关默认 `False`。
3. **Layer 1 独立安全、材料覆盖显式闭环且 0 二进制（`R1`/`R3`/`R4`/`R6`）**：彻底删除 `2.27 MB` `.json.gz`（全部 8 个分支与 14 项补丁均为 **`0` 二进制**）；`R1`（`<5`-hit `nDoF` + `NtupleDumperAlg` `nSctMeasurements`/分支同步/纯度/除零保护）、`R3`（3 个诊断 writer 最小安全守卫）与 `§4`（`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护）前移至 `MR B0` 并与 `MR A` 同步；`R4` 硬阻断主动硅片（`wafer_attached_count = 0`）、强制被动 `Disc == hasPolarBinning` + 3D `<= 10 mm`、重复 GID 抛异常与有限 `>=0` & `positiveBins > 0` `ATH_MSG_FATAL`（`material_v3.csv` `18/18` PASS、`r4_negative_probes.txt` 全通过）；`R6` 默认 `NtupleFrameRoundtripPOCA_test` 零 `/eos` 依赖（`--hits-pair 0,12`），`FASER_ENABLE_EOS_TESTS=OFF`。
4. **接口 ABI 零破坏**：`IFaserActsExtrapolationTool` 采用 **Option 4C**（v1.0 非虚 inline 外观，原 6 虚槽字节不变，可选 `covarianceSurfaceTransform` 保持 v1.0 兼容）；`IFaserActsTrackingGeometrySvc` 采用 **Option 4B**（尾槽 `[5]` 并升至 v1.1）。
5. **100% 零冲突合入拓扑与全栈独立构建**：Layer 1 `MR B0` 与 `!529`/`MR A` 0 冲突合并为 `BASE_A`（`3075acae`）；Layer 2 上 `MR B3 → B2 → B1 → D` 线性堆叠，正交 `MR C1`、`MR C2` 分别基于 `BASE_A`，**`13/13` `git merge-tree` 0 冲突**，且完整三方章鱼合并树 `validation/fullstack-v3`（`c1dbcfc9`, tree `8257c665bd11`）独立构建并 **`27/27` CTest PASS**。

---

## 2. 最终 8-MR 零冲突拓扑与依赖 DAG

```mermaid
flowchart LR
    M["official/master (43dc6000)"]
    B0["MR B0: review/prereq-cli-safety (432aae34, 9/9)"]
    P529["Draft !529 verbatim prefix (4af9b1df..da076044)"]
    MRA["MR A: review/geometry-rotation-core (C7..C10 -> e6134c62, 15/15)"]
    BASEA["BASE_A: integration/base-a (3075acae, 17/17)"]
    B3["MR B3: review/tracking-bugfix-writers (d38b6be4, 21/21)"]
    B2["MR B2: review/tracking-bugfix-seeding (9665b214, 22/22)"]
    B1["MR B1 / validation/mra-plus-mrb: review/tracking-bugfix-fitter (1dfa6d01, 23/23)"]
    MRD["MR D: review/optional-features (D1 4ed8a21f -> D2 5afc6279, 24/24)"]
    C1["MR C1: review/material-map-mapping (54bf3562, 20/20)"]
    C2["MR C2: review/material-map-geometry (3d562309, 17/17)"]
    FULL["validation/fullstack-v3 (c1dbcfc9, tree 8257c665bd11, 27/27)"]
    F1["Follow-up F1: SegmentFitAlg MT statics"]
    F2["Follow-up F2: MergeTracksAlg BUG-M2..M5 + R9 7/35"]

    M --> B0 --> BASEA
    M --> P529 --> MRA --> BASEA
    BASEA --> B3 --> B2 --> B1 --> MRD --> FULL
    BASEA --> C1 --> FULL
    BASEA --> C2 --> FULL
    M -.-> F1
    M -.-> F2
```

---

## 3. 各 MR 精确规范、Diffstat 与 13/13 构建 CTest 总表

> 下表所有提交 SHA、文件数、增删行与二进制数均与 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md) 逐字一致，全部为 **`0` 二进制文件**。

| 层级 / MR | 分支名 | 精确 Git 范围 | Commits | Files | Insertions (`+`) | Deletions (`-`) | Net | vs 本地 `!523` (`+19,862`) | vs 远端 `!523` (`+4,416`) | CTests & 核心内容 |
| --- | --- | --- | :-: | :-: | --: | --: | --: | --: | --: | --- |
| 原远端 `!523` | `feat/georotation-tracking-mr` | `841f0218..ebadaa49` | 11 | 55 | `+4,416` | `-1,633` | `+2,783` | `-77.8%` | `100.0%` | 含 `1` 二进制 (`2.27 MB`) |
| 原本地 `!523` | `backup/original-mr523` | `dbe925de..92edaf0d` | 26 | 104 | `+19,862` | `-2,892` | `+16,970` | `100.0%` | `+349.8%` | 含 `1` 二进制 (`2.27 MB`) |
| 上游 Draft `!529` | `geometryRotation-beforeXingMerge` | `43dc6000..da076044` | 6 | 33 | `+1,012` | `-393` | `+619` | `-94.9%` | `-77.1%` | 0 bin；`MR A` 原样前缀 `0001..0006` |
| **L1: MR B0** | `review/prereq-cli-safety` | `43dc6000..432aae34` | 1 | 25 | `+1,624` | `-223` | `+1,401` | **`-91.8%`** | **`-63.2%`** | **`9/9` CTests PASS**；`R1`（`CreateTrkTrackTool` `<5`-hit `nDoF` + `NtupleDumperAlg` `nSctMeasurements`/分支同步/纯度/除零保护）、`R3`（3 个诊断 writer 最小安全守卫）、`§4`（`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护、实数据 `DoOverflowFilter`、4-st `merge`）、`faser_reco.py:211`、`Measurement.h`、`OverlayRDO`/`SelectRDO`、`FASER-TB01` 守卫、`KalmanFitterTool` 判空、`CKF2` `iseed`/互斥 refit 计数器 |
| **L1: MR A** | `review/geometry-rotation-core` | `43dc6000..e6134c62` | 10 | 69 | `+6,831` | `-934` | `+5,897` | **`-65.6%`** | `+54.7%` | **`15/15` CTests PASS**；`C7` `5fcf7554`、`C8` `47e43513`、`C9` `1b627b1b`、`C10` `e6134c62`（Option II + `R1`/`R2`/`R3`/`R4`/`R5`/`R6` 全闭环 + Option 4C/4B ABI + 9 工具守卫 + 2×2 SPD POCA） |
| ↳ MR A vs `!529` | — | `da076044..e6134c62` | 4 | 65 | `+6,240` | `-962` | `+5,278` | **`-68.6%`** | `+41.3%` | 其中 `C10` 测试与文档占 `+3,914/-41` |
| ↳ MR A 仅生产 (`C7..C9`) | — | `da076044..1b627b1b` | 3 | 49 | `+2,326` | `-921` | `+1,405` | **`-88.3%`** | **`-47.3%`** | 审阅聚焦生产增量 |
| **L1 Merge: BASE_A** | `integration/base-a` | `43dc6000..3075acae` | 12 | 78 | `+7,979` | `-1,024` | `+6,955` | **`-59.8%`** | `+80.7%` | **`17/17` CTests PASS**；`432aae34 + e6134c62` 零冲突二父合并 |
| **Control: `b1_ift`** | `validation/b1-ift-control` | `ef44023d -> 5d9e2b4d` | — | — | — | — | — | — | — | **`10/10` CTests PASS**；`R9` 同 IFT 集合 `!529` 对照（仅测试对照，不作独立合并目标） |
| **L2: MR B3** | `review/tracking-bugfix-writers` | `3075acae..d38b6be4` | 1 | 21 | `+3,433` | `-1,807` | `+1,626` | `-82.7%` | `-22.3%` | **`21/21` CTests PASS**；4 个诊断 writers 完整崩溃/OOB/单位/旋转运动学修复、`TruthPDGHelpers`（`MC::charge3` + `Acts::findMass`）、180° 对齐导数修复 |
| **L2: MR B2** | `review/tracking-bugfix-seeding` | `d38b6be4..9665b214` | 1 | 10 | `+1,493` | `-445` | `+1,048` | `-92.5%` | `-66.2%` | **`22/22` CTests PASS**；MT 去静态、`isValid` 后降站回退、$O(N^2)$ `Segment` 修复、`CircleFit`/`LinearFit` 20 TeV 回退、`CKF2` `MinNumberMeasurements` `<= 12` 嵌合鬼径迹剪枝 |
| **L2: MR B1** | `review/tracking-bugfix-fitter` (`validation/mra-plus-mrb`) | `9665b214..1dfa6d01` | 1 | 14 | `+2,252` | `-189` | `+2,063` | `-88.7%` | `-49.0%` | **`23/23` CTests PASS**；`R2` 倾斜晶圆直接 `Trk` refit `buildDirectTrkRefitSourceParameters`；复用 `m_transportPropagator`；`UseStationIdForIFT=true` & `UsePreUpdateInnovationChi2=true` 常开，旋转门控 `F2/F3/F4b` |
| ↳ MR B 栈 (`B3→B2→B1`) | vs `BASE_A` | `3075acae..1dfa6d01` | 3 | 39 | `+7,178` | `-2,441` | `+4,737` | **`-63.9%`** | `+62.5%` | 严格可加：`3,433+1,493+2,252=7,178`，`1,807+445+189=2,441` |
| ↳ 累积 `BASE_A + MR B` | `validation/mra-plus-mrb` vs `master` | `43dc6000..1dfa6d01` | 15 | 101 | `+14,710` | `-3,018` | `+11,692` | `-25.9%` | `+233.1%` | 完整 Phase F-v3 `B6`/`B7` 验证基线 |
| **L2: MR C1** | `review/material-map-mapping` | `3075acae..54bf3562` | 1 | 21 | `+2,332` | `-350` | `+1,982` | **`-88.3%`** | **`-47.2%`** | **`20/20` CTests PASS**；映射配置修复、`MaterialMapJsonNormalization.h`、线程安全 writer、`R4` 加固 `validate_or_rotate_material_map.py`（6/6 负例拦截） |
| **L2: MR C2** | `review/material-map-geometry` | `3075acae..3d562309` | 1 | 8 | `+422` | `-78` | `+344` | **`-97.9%`** | **`-90.4%`** | **`17/17` CTests PASS**；被动层 0 重叠（`FaserActsLayerBuilder.cxx:59–104` 沿 `z` 均分属几何近似，须补 Geantino/积分 $X_0$ 验证）、Veto Y、St0 `approach==1` 精确原位、`shared_ptr` |
| **L2: MR D** | `review/optional-features` | `1dfa6d01..5afc6279` | 2 | 11 | `+771` | `-10` | `+761` | **`-96.1%`** | **`-82.5%`** | **`24/24` CTests PASS**；全默认 OFF：`D1` (`4ed8a21f`, `6f, +213/-10`) + `D2` (`5afc6279`, `7f, +558/-0`，`Eigen::LDLT` SPD 回滚）；Phase F-v3 `B8_def`/`B8_tan`/`B8_tancov`/`B8_smooth` 证明全部 3 开关行为 |
| ↳ 累积 `BASE_A + MR B + MR D` | vs `master` | `43dc6000..5afc6279` | 17 | 103 | `+15,470` | `-3,017` | `+12,453` | `-22.1%` | `+250.3%` | 含全套可选特性 |
| **Full-Stack Integration** | **`validation/fullstack-v3`** | `43dc6000..c1dbcfc9` | 20 | 124 | `+18,181` | `-3,402` | `+14,779` | `-8.5%` | `+311.7%` | **`27/27` CTests PASS**；章鱼合并 `5afc6279 + 54bf3562 + 3d562309`，tree `8257c665bd11` |

*(注：全部 `13/13` 构建——`B0 master`、`B1 !529`、`MR B0`、`MR A`、`BASE_A`、`b1_ift`、`MR B3`、`MR B2`、`MR B1`、`MR D`、`MR C1`、`MR C2`、`validation/fullstack-v3`——均独立编译通过，且 `303/303` Phase F-v3 分片 `100.0%` 通过 R8 构建 SHA 溯源核验。)*

---

## 4. 零冲突合并矩阵（`git merge-tree --write-tree` 实测 `13/13`）

直接核验自 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`，与 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt) 逐项一致：**`12/12` 两两合并 + `1/1` 全栈 3-way 合并 = `13/13` 全部返回 `rc=0, conflicts=0`**。

| 合并组合 | Commit A | Commit B | Merge Base | Exit Code | Conflicts | Merged Tree SHA |
| --- | :-: | :-: | :-: | :-: | :-: | :-: |
| `B0 x !529` | `432aae34` | `da076044` | `43dc6000` | `0` | **0** | `be46fb67e065` |
| `B0 x A` | `432aae34` | `e6134c62` | `43dc6000` | `0` | **0** | `a82f1de2be8f` |
| `b1_ift` 纯合并父提交 `x A` | `ef44023d` | `e6134c62` | `da076044` | `0` | **0** | `a82f1de2be8f` |
| `C1 x C2` | `54bf3562` | `3d562309` | `3075acae` | `0` | **0** | `a14ac6dde524` |
| `B3 x C1` | `d38b6be4` | `54bf3562` | `3075acae` | `0` | **0** | `9b7d9b016da8` |
| `B3 x C2` | `d38b6be4` | `3d562309` | `3075acae` | `0` | **0** | `373403b8801e` |
| `B2 x C1` | `9665b214` | `54bf3562` | `3075acae` | `0` | **0** | `31e682ec3252` |
| `B2 x C2` | `9665b214` | `3d562309` | `3075acae` | `0` | **0** | `27cca8e26a09` |
| `B1 x C1` | `1dfa6d01` | `54bf3562` | `3075acae` | `0` | **0** | `a16471733d52` |
| `B1 x C2` | `1dfa6d01` | `3d562309` | `3075acae` | `0` | **0** | `66b4f505fcb1` |
| `D x C1` | `5afc6279` | `54bf3562` | `3075acae` | `0` | **0** | `1693fbdd0e49` |
| `D x C2` | `5afc6279` | `3d562309` | `3075acae` | `0` | **0** | `b203deb5abc1` |
| `FULL_STACK: (B0+A+B3+B2+B1+D) x (C1+C2)` | `5afc6279` | `a14ac6dde524` | `3075acae` | `0` | **0** | **`8257c665bd11`** |

`FULL_STACK` 合并树 `8257c665bd11` 与 `validation/fullstack-v3` (`c1dbcfc9^{tree}`) 逐字节一致。注：表中 `ef44023d` 为纯 2-parent 合并 `B0 (432aae34) + !529 (da076044)`（对 `MR A e6134c62` 零冲突输出 `a82f1de2be8f`），而实编 `validation/b1-ift-control` HEAD 为 `5d9e2b4d`（在 `ef44023d` 上叠加 1 个仅验证用的 2-guard 提交，修改 `ActsGeometryConfig.py` 与 `RootTrajectorySummaryWriterTool.cxx`）。

---

## 5. 推荐合入顺序、就绪状态与执行路径

| 推荐次序 | MR & 最终 SHA | 就绪状态 | 审阅要点与合入前置条件 |
| :-: | --- | --- | --- |
| **1** | **`MR B0`** (`432aae34`) | **立即可正式送审（Ready）** | 零漂移前置安全与 CLI（`9/9` CTest）：已前置 `R1`（`<5`-hit `nDoF` + `NtupleDumperAlg` 同步/纯度/除零保护）、`R3`（3 个诊断 writer 最小 Layer-1 守卫）、`§4`（`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护、实数据 `DoOverflowFilter`、4-st `merge`）及 `CKF2` `iseed`/4 项互斥 refit 计数。如实披露 4-st `merge` 集合切换的电荷收益（`81/25`, $p = 4.48\times 10^{-8}$）与 `-16` 效率取舍（`+19/-35`，含 `7/35` 上游 `MergeTracksAlg` 阴影缺陷）。 |
| **2** | **`MR A`** (`e6134c62`) | **可正式送审（Ready，已闭环 `R1`–`R6`）** | 推荐将 `C7..C10`（`MR_A_vs_MR529_da076044/`，生产代码 `49f, +2,326/-921`）叠加至共享 Draft `!529`（`da076044`）；备选以 `43dc6000..e6134c62` 直接面向 `master` 开启 MR。与 `MR B0` 零冲突合入形成 `BASE_A`（`3075acae`, `17/17` CTest）。 |
| **3** | **`MR B3`** (`d38b6be4`) → **`MR B2`** (`9665b214`) → **`MR B1`** (`1dfa6d01`) | **`BASE_A` 后线性依次送审** | 线性堆叠 0 冲突：`B3`（`21/21`）补全 4 个诊断 writer 完整修复与 `TruthPDGHelpers` → `B2`（`22/22`）修 seeding MT/回退/$O(N^2)$ 与 `<=12` 剪枝 → `B1`（`23/23`）修 fitter/outlier、`R2` 倾斜晶圆直接 `Trk` refit `buildDirectTrkRefitSourceParameters` 与旋转门控默认策略。 |
| **4a** | **`MR C1`** (`54bf3562`) | **独立可送审（`BASE_A` 后正交并行）** | `20/20` CTest；材料映射/导出管线、ACTS v32 行主序规范化与 `R4` 加固校验器（6/6 负例拦截）。与 `MR B3..D` & `MR C2` 0 冲突。 |
| **4b** | **`MR C2`** (`3d562309`) | **独立正交，待补 Geantino / 积分 $X_0$ 验证** | `17/17` CTest；消除被动闪烁体重叠并精确固定 Station 0 `approach==1` 原位、`shared_ptr` 防 double-free。但 `FaserActsLayerBuilder.cxx:59–104` 沿 `z` 均分重合子体属于**几何近似（`§4`）**，须在宣称与原生几何物理等价前补充专用 Geantino / 集成 $X_0$ 核验；通过后再联合 `MR C1` 在 HTCondor 重建 24-surface 材料图发布至 CVMFS。 |
| **5** | **`MR D`** (`5afc6279`) | **保持全部开关默认 OFF（opt-in）** | `24/24` CTest；Phase F-v3 四臂单因素分解实证全部 3 个开关行为：(a) **`B8_def vs B7`** 全 12/12 分片、含 `110,875` overlay 严格 **`0.0` 零漂移**，证明默认全关安全；(b) **`B8_smooth vs B8_def`** 与 **`B8 vs B8_tancov`** 在全部最终 refit 径迹与 overlay 上严格 **`0.0` 零漂移**，证明隔离平滑仅改善诊断 `states` 树；(c) **`B8_tan vs B8_def`**（`UseLocalTangent` + `SeedBFieldTesla`）overlay 净增 **`+93`**（`242/149`, $p = 2.96\times 10^{-6}$）；(d) **`B8_tancov vs B8_def`**（叠加 `anisotropicRotatedCovPhi`）overlay 净增 **`+133`**（`327/194`, $p = 6.11\times 10^{-9}$）。建议作为 opt-in 合入，不改生产默认。 |
| **后续** | **`Follow-up F1` / `F2`** | 独立小型热修（不混入本批 8-MR） | `F1`：`SegmentFitAlg.{h,cxx}` 3 个可写 `static` 成员 AthenaMT 竞态；`F2`：`MergeTracksAlg.cxx` `BUG-M2..M5` 及 `R9` `7/35` `{st0,st1,st2}` 排序阴影缺陷。 |

**GitLab 推送前必做项**：保留 `!529` 前缀 `4af9b1df..da076044` 原 Saimeng / Pawan / Andrea 署名不动，对新增本地提交统一使用官方 CERN 实名与 `@cern.ch` 邮箱重写 Git Author 后再推送至 CERN GitLab。

---

## 6. 原 `!523` 全部 26 个历史提交到最终 8-MR 的完整映射

### 6.1 远端已推送 `!523`（`841f0218..ebadaa49`，11 commits）

| 原 Commit | 原摘要 | 最终去向（Stage 21 MR & Commit SHA） | 说明 |
| :-: | --- | --- | --- |
| `5d881eb6` | Implement ACTS geometry rotation from z to x | **MR A** `4af9b1df` *(verbatim `!529` C1)* | 原样保留 Saimeng 署名 |
| `2ded6fa8` | frame transform helpers, alignment store flag, rotated B-field | **MR A** `af75819f` (`!529` C2) + `5fcf7554` (C7) + `47e43513` (C8) | 采纳 `!529` `transformation()`；删 `FaserActsFrameTransforms.h` 与 `AlignmentStore` 改动；引入 Option II + `R2` `CurvilinearCovarianceTransforms.h` |
| `6319bbd9` | wire runtime `GeometryRotation` through TrackingGeometrySvc/builders | **MR A** `39b9a80e..f4fb53f4` (`!529` C3–C4) + `5fcf7554` (C7) + **MR B0** `432aae34` | 沿用 `!533` 清理构建器；C7 接入 `R4` 加固 Option 2B-Slim 逐站正厚度审计；B0 加 `TB01` 守卫 |
| `63897010` | `GeometryRotation` flag, bundled `.json.gz`, frame validator & tests | **MR A** `5fcf7554` (C7) + `e6134c62` (C10)；**剔除 `.json.gz` 与 `RotatedMaterialMap.py`** | 正式注册 `TrackingGeometry.ActsGeometryRotation=False` + 内存实时旋转 |
| `97b3f452` | seeding MT/NaN fixes + `UseLocalTangent` & `B_eff=0.473662` | **MR B2** `9665b214` *(bugfix)* + **MR D** `4ed8a21f` *(D1 调优)* | 正确性修复与可选调优彻底解耦 |
| `8cfca247` | `IsolateCandidateSmoothing`, rotated `getUnbiasedResidual`, seed cov defaults | **MR A** `47e43513`/`1b627b1b` (C8/C9) + **MR B1** `1dfa6d01` + **MR D** `5afc6279` (D2) | 赤道 `covPhi=8.41e-6` 与旋转无偏残差归 A；旋转门控 `covLoc0/1` 归 B1；`LDLT` SPD 隔离平滑归 D2 |
| `5a5fff70` | POCA thread-safety/OOB + `FASERNU-05` PixelPreshower in NtupleDumper | **MR A** `47e43513` (C8) | 借 Option 4C 非虚 inline `propagateToGeoModelPlane/Z` 清除 `NtupleDumperAlg` 旋转分支，加 `R2` `UseOriginSurfaceBasis` 与 2×2 SPD 校验 |
| `0fe31d5e` | writers real-data crashes, leaks, stack OOB, clears, rotated truth | **MR B0** `432aae34` + **MR A** `47e43513` *(R3 最小安全守卫)* + **MR B3** `d38b6be4` *(完整修复)* | Layer-1 最小安全守卫前移至 B0/A；全套单位/真值/旋转帧/对齐导数修复归 B3 |
| `17d5d485` | `--geometryRotation` CLI, typos, 4-station merge wiring | **MR B0** `432aae34` + **MR A** `760078ef` (`!529` C5) + `5fcf7554`/`47e43513` (C7/C8) | 统一 `--rotateACTS`；`{args.cond}`、`DoOverflowFilter`、4-st `merge`、`f`-prefix 前置进 B0 |
| `d6d93630` | inflate full seed covariance in `KalmanFitterTool` & drop duplicate `*10` | **MR B1** `1dfa6d01` | 经 Phase F-v2 Part 1 消融冻结为旋转门控默认策略 |
| `ebadaa49` | Merge `calypso:master` into branch | *(rebase 消除)* | Layer 1 直接基于 `43dc6000` |

### 6.2 推送后本地演进提交（`35a75b11..92edaf0d`，15 commits）

| 原 Commit | 原摘要 | 最终去向（Stage 21 MR & Commit SHA） | 说明 |
| :-: | --- | --- | --- |
| `35a75b11` | merge official master `dbe925de` | *(rebase 消除)* | 直接以 `43dc6000` 为基底 |
| `942af8f7` | Option A boundary Jacobians, track transport, interface v2.0 | **MR A** `5fcf7554`/`47e43513` (C7/C8) + **MR B1** `1dfa6d01` | 升级为 Option II + `R2` + Option 4C/4B ABI；删 `FaserActsTrackTransport.h` 与 `ExternalInterfaceConsumer_test` |
| `cef0395e` | `TruthPDGHelpers` exact K/tau masses & checked pulls | **MR B3** `d38b6be4` | 重写为委托 `TruthUtils/AtlasPID.h` `MC::charge3` + `Acts::findMass`（修 `PDG=32` 与核碎片） |
| `37d7ab70` | passive layer overlaps, service/extrap hardening, JSON validator | **MR A** `5fcf7554`/`47e43513` + **MR C1** `54bf3562` + **MR C2** `3d562309` | 按核心旋转（含 `R4`/`R5`）vs 材料映射工具链（`R4` 校验器）vs 被动几何三向解耦 |
| `544296f2` | seed selection termination, dense indexing, 20 TeV collinear fallback | **MR B2** `9665b214` | 补齐 `B2-C2` 有效后回退、`B2-2` $O(N^2)$ 修复、`B2-3` 与 MT 并发测试 |
| `4a54b25c` | physical FASER `Trk::Track`, native refit, 4-st outlier, MT CKF2 | **MR B0** `432aae34` + **MR A** `47e43513` + **MR B2** `9665b214` + **MR B1** `1dfa6d01` | B0 承载 `R1` + `iseed` + 互斥计数器；A 承载 Option II；B2 承载 `MinNumberMeasurements` `<= 12`；B1 承载旋转门控 native refit、`R2` 直接 `Trk` refit 与 IFT `station==0` |
| `80626c61` | states writer `q/p` units, periodic summary `dphi`, shared truth extrap | **MR B3** `d38b6be4` | 补齐 `Eigen::LDLT` SPD `eUnbiased`、空 `cluster`/projector 与旋转 `pT/eta` 修复 |
| `f272a2d1` | physical `Trk::Track`, POCA cov transport, signed-distance extrap | **MR B0** `432aae34` (`OverlayRDO`) + **MR A** `47e43513` (C8) | 统一收敛至 Option II + `R2` 与非虚 inline 外推外观 |
| `9502897b` | decouple flag/presets, centralize priors, `AllConfigFlags` | **MR A** `5fcf7554` (C7)；**剔除 `TrackingPreset`** | 彻底移除 `FaserActsConfigFlags.py` 抽象层 |
| `3db5c791` | exact $SO(2)$ near-pole Jacobian & value-owned `MeasurementCalibrator` | **MR B0** `432aae34` (`Measurement.h`) + **MR A** `47e43513` (C8) | 升级为任意 $SO(3)$ 视差雅可比与 Option II `R=I` 旁路 |
| `67805687` | layout-safe `FaserJsonMaterialDecorator`, post-build audit, IFT envelope | **MR A** `5fcf7554` (`R4` Option 2B-Slim) + **MR C2** `3d562309`（保 St0 原位）；**剔除 `FaserJsonMaterialDecorator`** | 零硬编码 GID 表 + `R4` 硅片硬拦截/被动校验/正厚度 `FATAL`；C2 解决 `M-5` `+5 mm` 偏移 |
| `cd6909a7` | material regen, mapping context/frame fixes, writer backpressure | **MR C1** `54bf3562` | 补齐 `M-4` 配置装配、`MaterialMapJsonNormalization.h`、`M-9` 线程安全、`M-11` 内界投影与 `R4` 校验器 |
| `f52ba75f` | alignment derivatives, pre-update innovation outlier $\chi^2$, legacy guards | **MR A** `47e43513`/`1b627b1b` + **MR B3** `d38b6be4` + **MR B1** `1dfa6d01` | 补齐 `B3-7` 180° 模块翻转与 `B1-6`/`B1-7` 隔离与投影行守卫 |
| `49c755d0` | truth hit time `ns` to ACTS `c*t [mm]` in states writer | **MR B3** `d38b6be4` | 保留 `t_eT` 分支兼容，修正残差/pull |
| `92edaf0d` | COOL default, selected track indexing, layout/unit docs | **MR A** `e6134c62` (C10 `geometry_rotation.md`)；**归档 `NtupleTrackIndexing`** | 精简文档并明确标示对齐导数不支持旋转模式与 Option II/`R2` 契约 |

---

## 7. 已导出并经干净 `/tmp` Archive `git apply` 核验的 14 项补丁清单

路径：`/eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches/`（逐字节镜像至 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/`；`10` 个 `.patch` 文件 + `4` 个 `git format-patch` 目录，**`0` 二进制文件**，`14/14` 在对应精确基底的干净 `/tmp` `git archive` 上通过应用校验）：

| # | 补丁产物（`mr523_audit/patches/`） | Base -> Tip | 格式 | 大小 | 干净 `/tmp` 核验结果 |
| -: | --- | :-: | --- | --: | :-: |
| 1 | `MR_B0_prereq_cli_safety.patch` | `43dc6000` -> `432aae34` | `git format-patch` (1 commit) | `109,759 B` (`108 KB`) | **PASS** (0 ws warn, 0 bin) |
| 2 | `MR_A_vs_MR529_da076044/` (`0001`–`0004`) | `da076044` -> `e6134c62` | `git format-patch` series (4 commits) | `414,687 B` (`405 KB`) | **PASS** (4/4, 0 ws warn, 0 bin) |
| 3 | `MR_A_vs_MR529_da076044.patch` | `da076044` -> `e6134c62` | Combined unified diff | `407,808 B` (`399 KB`) | **PASS** (0 ws warn, 0 bin) |
| 4 | `MR_A_vs_master_43dc6000/` (`0001`–`0010`) | `43dc6000` -> `e6134c62` | `git format-patch` series (10 commits) | `575,813 B` (`563 KB`) | **PASS** (10/10, 0 new ws warn\*, 0 bin) |
| 5 | `MR_A_vs_master_43dc6000.patch` | `43dc6000` -> `e6134c62` | Combined unified diff | `472,978 B` (`462 KB`) | **PASS** (0 new ws warn\*, 0 bin) |
| 6 | `MR_B3_writers.patch` | `3075acae` -> `d38b6be4` | `git format-patch` (1 commit) | `279,435 B` (`273 KB`) | **PASS** (0 ws warn, 0 bin) |
| 7 | `MR_B2_seeding.patch` | `d38b6be4` -> `9665b214` | `git format-patch` (1 commit) | `97,178 B` (`95 KB`) | **PASS** (0 ws warn, 0 bin) |
| 8 | `MR_B1_fitter.patch` | `9665b214` -> `1dfa6d01` | `git format-patch` (1 commit) | `152,094 B` (`149 KB`) | **PASS** (0 ws warn, 0 bin) |
| 9 | `MR_B_stack_on_BASE_A/` (`0001`–`0003`) | `3075acae` -> `1dfa6d01` | `git format-patch` series (`B3->B2->B1`) | `528,719 B` (`517 KB`) | **PASS** (3/3, 0 ws warn, 0 bin) |
| 10 | `MR_B_stack_on_BASE_A.patch` | `3075acae` -> `1dfa6d01` | Combined unified diff | `516,866 B` (`505 KB`) | **PASS** (0 ws warn, 0 bin) |
| 11 | `MR_C1_material_mapping.patch` | `3075acae` -> `54bf3562` | `git format-patch` (1 commit) | `144,245 B` (`141 KB`) | **PASS** (0 ws warn, 0 bin) |
| 12 | `MR_C2_material_geometry.patch` | `3075acae` -> `3d562309` | `git format-patch` (1 commit) | `42,070 B` (`42 KB`) | **PASS** (0 ws warn, 0 bin) |
| 13 | `MR_D_optional_features/` (`0001`–`0002`) | `1dfa6d01` -> `5afc6279` | `git format-patch` series (`4ed8a21f`, `5afc6279`) | `52,720 B` (`52 KB`) | **PASS** (2/2, 0 ws warn, 0 bin) |
| 14 | `MR_D_optional_features.patch` | `1dfa6d01` -> `5afc6279` | Combined unified diff | `48,393 B` (`48 KB`) | **PASS** (0 ws warn, 0 bin) |

*\*注：`MR_A_vs_master_43dc6000` 中的尾部空白告警全部源于原样保留的上游 Draft `!529` 提交 `0001`（110 行）、`0002`（2 行）与 `0005`（1 行）（合并 diff 中存留 68 行），为保留原提交历史与署名未作改写；其余 `12/14` 产物覆盖全部新增提交（`B0_v2`、`C7..C10`、`B3_v2`、`B2_v2`、`B1_v2`、`C1_v2`、`C2_v2`、`D1_v2`、`D2_v2`），均以 `0` 空白告警与 `0` 二进制通过 `git apply --check --whitespace=error`。*
