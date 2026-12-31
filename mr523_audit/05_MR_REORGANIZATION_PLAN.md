# MR !523 重构拆分与合入规划（`05_MR_REORGANIZATION_PLAN.md`）

- **日期**：2026-12-31（Remediation v3 / Round-3 Finalized `#488`；完成 Round 2 `R1`–`R10` + `§4` 与 Round 3 `P1-1`–`P1-4` + `§2` + `P2-1`/`P2-2`/`P3` 全部整改、独立 `MR A` 彻底解耦 `MR B0`、`13/13` 零冲突合并矩阵、`13/13` 构建 **`289/289`** CTest、`validation/fullstack-v3` `e92eed79` `27/27` CTest 与 Phase F-v4 **`310/310`** 分片验证）
- **上游基线**：
  - `official/master`：`43dc6000bddc02c05a5526e468edddfbd5855d93`（已合入 `!530` 四站追踪、`!531` `tracking-features-mr`、`!532` 乳胶几何；`41/41` CTest）
  - 上游共享 Draft `!529`（已合入 `!533` 并线性 rebase 至 `43dc6000`）：`da076044d19beab5d42c056c2e353efb0aeaf0a4`（6 commits，`33f, +1,012/-393`，0 bin；`42/42` CTest）
- **重构对照基线**：
  - 远端已推送 `!523`：`841f0218..ebadaa491aa556e1f6a3575bc3165ccec02f46d1`（11 commits，`55f, +4,416/-1,633`，含 `1` 个 `2.27 MB` `.json.gz`）
  - 本地全量 `!523`（`backup/original-mr523`）：`dbe925de..92edaf0df6653501af30bdbe9a5e997237254914`（26 commits，`104f, +19,862/-2,892`，含 `1` 个 `2.27 MB` `.json.gz`）
- **关联文档与冻结实证**：
  - [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md)（104 原文件 + 40 新增/首改文件 = 124 全栈文件全口径核销台账）
  - [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md)（与 `!529`/`!530`/`!531`/`!533`/`!534` 重叠、`b1_ift` 暴露的 3 项 `!529` 缺陷与 `P1-3` 修正旋转读出后的 `B5 vs B1_ift` `R9` 同容器实证）
  - [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md)（全链缺陷台账，含 Round 2 `R1`–`R10` 与 Round 3 `P1-1`–`P1-4`/`§2`/`P2-1`/`P2-2`/`P3` 精确源码与实测证据）
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)（Round-3 `#488` 最终分支精确 `git diff --numstat`、`0` 二进制与 14 项补丁校验）
  - [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)（`13/13` 零冲突 `git merge-tree` 原始记录）
  - [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md)（第三轮独立复审）
  - [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)（14 臂 **`310/310`** 分片、`100.0%` R8 溯源、`B4 vs B0_prereq_aligned_mat`、`B1_ift` 帧门禁、`§2` 尾部清单与全套严格门禁）
  - [r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)、[material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)、[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)、[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)

---

## 1. 重构背景与五项硬工程原则

原本地 `!523`（`92edaf0d`）在单一分支捆绑了 ACTS 坐标旋转、独立追踪/Fitter/Seeding/Writer 修复、材料映射/被动几何、可选物理调优、研究诊断框架与 `2.27 MB` 二进制材料图（`104f, +19,862/-2,892`）。经 Stage 19、Stage 20 第二轮与 Stage 21 第三轮独立复审（[independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md) `P1-1`–`P1-4`、`§2`、`P2-1`/`P2-2`/`P3`），Remediation v3（Round-3 Finalized `#488`）在零冲突 **8-MR DAG** 上完成全部加固，并经 `13/13` 独立构建（**`289/289`** CTest）、`validation/fullstack-v3`（`e92eed79`, `27/27` CTest）与 Phase F-v4（**`310/310`** 分片）闭环：

1. **精确前缀叠层（Exact-Prefix Stacking）**：`MR A`（`3407af97`）在 `official/master` (`43dc6000`) 上原样保留 Draft `!529` 的 6 个线性提交（`4af9b1df..da076044`），完整保留 Saimeng / Pawan / Andrea 原署名，仅追加 4 个聚焦提交（`C7..C10`）。
2. **默认 OFF 精确闭合口径与 100% 旧 xAOD 兼容（`R5`/`R10`/`P1-4`/`§2`/`P2-1`）**：
   - **逐字节精确 `0.0` 与机器精度 OFF 闭合**：`MR B0` 非 merge 全部样本与 **`MR D` 默认全关对照 `B8_def vs B7`**（`12/12` 分片、`1,880` NPZ 数组、**`0 / 3,250,073`** 元素差异）全字段逐字节 `0.0`；**`P2-1` 精确区分隔离平滑范围**：`B8_smooth vs B8_def` 与 `B8 vs B8_tancov` 在全部起始运动学（`x0/y0/z0/p0/charge`）、POCA 与 `110,875` P4 overlay 上严格 `0.0`，但 `IsolateCandidateSmoothing` 分别改变 **`1` 条 `bwd_trk_rmax`（`0.01073 mm`）**与 **`3` 条 `rmax` 元数据（`<= 0.585 mm`）**（均未跨越 `95 mm` 门槛）。`MR A`（`B4 vs B0_prereq`）在全部 **3-station MC**、`overlay`（`110,875` 事例）上起始运动学、匹配键、POCA 有效性与 overlay 严格 `0.0`（`max_abs_extrap_mm <= 9.95e-14 mm`, `poca dx/dy <= 4.26e-14 mm`, `dchi2 <= 1.82e-12`）。
   - **`P1-4` 对齐材料图 4,500 事例 `0.0` 证明（`phase_f_v4_aligned_mat`）**：在 `FASERNU-04` 4-station 全部 7 分片（`4,000` 4-st MC + `500` Run 015849 实数据）上对比 `B4` 与去除 4 个错位全零被动条目后的 `B0_prereq_aligned_mat`，全部 4 组（`fwd 3,108`、`bwd 3,219`、`merge 3,309`、实数据 `69` fwd / `77` merge）实现 **`0/0` 得失、`0` 变号、`common_max_abs_rel_dp = 0.0`、`max_abs_dx0/dy0/dz0 = 0.0`、`0` 外推掩码差、`0` POCA 漂移**（`max_abs_extrap_mm <= 1.14e-13 mm`），100% 证明默认材料对比 `B4 vs B0_prereq` 的 4-st OFF 变化仅源于 `R4` 剔除 `vol=4,7,8,10` 4 个错位全零被动面（`dz = -21, -169, -193, -1604 mm`）。
   - **有意且如实披露的 `R4` 差异与 `§2` 4-st 尾部表**：(1) **`FASERNU-05`** 硅材料覆盖从 `3/12` 修复至 `12/12`（实数据 `96` 共同、`+17` 增、`-1` 失）；(2) **`FASERNU-04` 4-station 默认材料对比 `B4 vs B0_prereq`**（4,000 事例，3 方向共享输入不可相加，除中位数 `~9×10⁻⁸` 外单轨尾部如下）：`fwd` `3,108` 共同、`0/1` 得失、最大 `65.59%`、`>1%/>10%` = **`6/4`**、电荷改善/恶化 **`0/0`**、`st0==0` 变 **`0/259`**（`224` fiducial）；`bwd` `3,219` 共同、`0/0`、最大 `86.97%`、`>1%/>10%` = **`10/5`**、电荷 **`1/1`**、`st0==0` 变 **`3/160`**；`merge` `3,309` 共同、`0/0`、最大 `86.97%`、`>1%/>10%` = **`9/5`**、电荷 **`0/1`**、`st0==0` 变 **`1/66`**。
   - `MR A` 保持 Option II + `R2` 显式基底转换（`persistedSurfaceLocalToAthenaCurvilinearCovariance`、可选 `covarianceSurfaceTransform`、POCA `UseOriginSurfaceBasis` 默认 `false`）兼容全部既有 `master` xAOD（`P2-2` 协方差 StoreGate CTest 在同一 xAOD OFF/ON 读出有效外推轨迹间闭合 `5×5` / `2×2`，相对差 `<= 9.021e-16 / 1.776e-15`）；`MR B1` 旋转门控 `F2/F3/F4b` 并新增直接 `Trk` refit `buildDirectTrkRefitSourceParameters`；`MR D` 全部 3 项开关默认 `False`。
3. **Layer 1 彻底独立安全、统一精确 GID 材料验证且 0 二进制（`P1-1`/`P1-2`/`R1`/`R3`/`R4`/`R6`）**：彻底删除 `2.27 MB` `.json.gz`（全部 8 个分支与 14 项补丁均为 **`0` 二进制**）；**`P1-1`**：`MR A`（`3407af97`）现自带与 `MR B0` **逐字节一致的 R1 `NtupleDumperAlg.cxx` 修复 + `NtupleDumperLowHitTestProducerAlg` + `test_low_hit_purity_and_branch_sync.py`**（配合 `CMakeLists.txt` `if(NOT TARGET NtupleDumperTestComponents)` 守卫），独立通过 **`16/16` CTest** 与 [r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json) 实测，且与 `MR B0` 零冲突合入，**`MR B0` 与 `MR A` 彼此完全独立、可按任意顺序单独送审与合入**；**`P1-2`**：`TransformingJsonMaterialDecorator.h` 统一 `isValidCenteredSiliconMeta`（`|x|,|y| <= 1 mm`, `|dz| <= 5 mm`, `!hasPolarBinning`, `PlaneSurface`, 显式 `HomogeneousSurfaceMaterial`），堵死 `+250 mm` x-偏移漏洞（`Case N1..N5` + `R4 neg3` + `r4_negative_probes.txt` §3 全通过）；`R3`（3 个诊断 writer 最小安全守卫）双端同步；`R6` 默认 `NtupleFrameRoundtripPOCA_test` 零 `/eos` 依赖（`--hits-pair 0,12`），`FASER_ENABLE_EOS_TESTS=OFF`。
4. **接口 ABI 零破坏**：`IFaserActsExtrapolationTool` 采用 **Option 4C**（v1.0 非虚 inline 外观，原 6 虚槽字节不变，可选 `covarianceSurfaceTransform` 保持 v1.0 兼容）；`IFaserActsTrackingGeometrySvc` 采用 **Option 4B**（尾槽 `[5]` 并升至 v1.1）。
5. **100% 零冲突合入拓扑与全栈独立构建**：Layer 1 `MR B0` 与独立 `MR A` 0 冲突合并为 `BASE_A`（`739978fe`, tree `895e37f124c5`）；Layer 2 上 `MR B3 → B2 → B1 → D` 线性堆叠，正交 `MR C1`、`MR C2` 分别基于 `BASE_A`，**`13/13` `git merge-tree` 0 冲突**，且完整三方章鱼合并树 `validation/fullstack-v3`（`e92eed79`, tree `ea5eb3d30545`）独立构建并 **`27/27` CTest PASS**（`13/13` 构建合计 **`289/289` CTest PASS**）。

---

## 2. 最终 8-MR 零冲突拓扑与依赖 DAG

```mermaid
flowchart LR
    M["official/master (43dc6000, 41/41)"]
    B0["MR B0: review/prereq-cli-safety (432aae34, 9/9) — Independent"]
    P529["Draft !529 verbatim prefix (4af9b1df..da076044, 42/42)"]
    MRA["MR A: review/geometry-rotation-core (C7..C10 -> 3407af97, 16/16) — Independent of B0"]
    BASEA["BASE_A: integration/base-a (739978fe, tree 895e37f124c5, 17/17)"]
    B3["MR B3: review/tracking-bugfix-writers (77782ba2, 21/21)"]
    B2["MR B2: review/tracking-bugfix-seeding (d2f268ae, 22/22)"]
    B1["MR B1 / validation/mra-plus-mrb: review/tracking-bugfix-fitter (9fdbf53c, 23/23)"]
    MRD["MR D: review/optional-features (D1 6b463e1c -> D2 172700e9, 24/24)"]
    C1["MR C1: review/material-map-mapping (8c44ff7f, 20/20)"]
    C2["MR C2: review/material-map-geometry (29849731, 17/17)"]
    FULL["validation/fullstack-v3 (e92eed79, tree ea5eb3d30545, 27/27)"]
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

## 3. 各 MR 精确规范、Diffstat 与 13/13 构建 CTest（`289/289`）总表

> 下表所有提交 SHA、文件数、增删行与二进制数均与 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md) 逐字一致，全部为 **`0` 二进制文件**。

| 层级 / MR | 分支名 | 精确 Git 范围 | Commits | Files | Insertions (`+`) | Deletions (`-`) | Net | vs 本地 `!523` (`+19,862`) | vs 远端 `!523` (`+4,416`) | CTests & 核心内容 |
| --- | --- | --- | :-: | :-: | --: | --: | --: | --: | --: | --- |
| 原远端 `!523` | `feat/georotation-tracking-mr` | `841f0218..ebadaa49` | 11 | 55 | `+4,416` | `-1,633` | `+2,783` | `-77.8%` | `100.0%` | 含 `1` 二进制 (`2.27 MB`) |
| 原本地 `!523` | `backup/original-mr523` | `dbe925de..92edaf0d` | 26 | 104 | `+19,862` | `-2,892` | `+16,970` | `100.0%` | `+349.8%` | 含 `1` 二进制 (`2.27 MB`) |
| 官方 `master` | `official/master` | `43dc6000` | — | — | — | — | — | — | — | **`41/41` CTests PASS**；Layer-1 共同主干 |
| 上游 Draft `!529` | `geometryRotation-beforeXingMerge` | `43dc6000..da076044` | 6 | 33 | `+1,012` | `-393` | `+619` | `-94.9%` | `-77.1%` | **`42/42` CTests PASS**；0 bin；`MR A` 原样前缀 `0001..0006` |
| **L1: MR B0** | `review/prereq-cli-safety` | `43dc6000..432aae34` | 1 | 25 | `+1,624` | `-223` | `+1,401` | **`-91.8%`** | **`-63.2%`** | **`9/9` CTests PASS**（独立于 `MR A`）；`R1`（`CreateTrkTrackTool` `<5`-hit `nDoF` + `NtupleDumperAlg` `nSctMeasurements`/分支同步/纯度/除零保护 + 低命中 CTest）、`R3`（3 个诊断 writer 最小安全守卫）、`§4`（`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护、实数据 `DoOverflowFilter`、4-st `merge`）、`faser_reco.py:211`、`Measurement.h`、`OverlayRDO`/`SelectRDO`、`FASER-TB01` 守卫、`KalmanFitterTool` 判空、`CKF2` `iseed`/互斥 refit 计数器 |
| **L1: MR A** | `review/geometry-rotation-core` | `43dc6000..3407af97` | 10 | 73 | `+7,780` | `-950` | `+6,830` | **`-60.8%`** | `+76.2%` | **`16/16` CTests PASS**（**完全独立于 `MR B0`！**）；`C7` `1991336e`、`C8` `f2d32cb3`、`C9` `79fa5866`、`C10` `3407af97`（Option II + **`P1-1`** 完整 R1 `NtupleDumperAlg` 修复与低命中 CTest + **`P1-2`** 统一 `isValidCenteredSiliconMeta` / `Case N1..N5` / `R4 neg3` + `R2`/`R3`/`R4`/`R5`/`R6` 全闭环 + Option 4C/4B ABI + 9 工具守卫 + 2×2 SPD POCA） |
| ↳ MR A vs `!529` | — | `da076044..3407af97` | 4 | 69 | `+7,189` | `-978` | `+6,211` | **`-63.8%`** | `+62.8%` | 其中 `C10` 测试与文档占 `+4,816/-41` |
| ↳ MR A 仅生产 (`C7..C9`) | — | `da076044..79fa5866` | 3 | 49 | `+2,373` | `-937` | `+1,436` | **`-88.1%`** | **`-46.3%`** | 审阅聚焦生产增量 |
| **L1 Merge: BASE_A** | `integration/base-a` | `43dc6000..739978fe` | 12 | 78 | `+8,176` | `-1,024` | `+7,152` | **`-58.8%`** | `+85.1%` | **`17/17` CTests PASS**；`432aae34 + 3407af97` 零冲突二父合并（tree `895e37f124c5`） |
| **Control: `b1_ift`** | `validation/b1-ift-control` | `ef44023d -> 5d9e2b4d` | — | — | — | — | — | — | — | **`10/10` CTests PASS**；纯合并父提交 `ef44023d`（`B0 + !529`）用于 `13/13` 零冲突矩阵，实编 HEAD `5d9e2b4d` 叠加 1 个验证专用 2-guard 提交（仅测试对照，不作独立合并目标） |
| **L2: MR B3** | `review/tracking-bugfix-writers` | `739978fe..77782ba2` | 1 | 21 | `+3,433` | `-1,807` | `+1,626` | `-82.7%` | `-22.3%` | **`21/21` CTests PASS**；4 个诊断 writers 完整崩溃/OOB/单位/旋转运动学修复、`TruthPDGHelpers`（`MC::charge3` + `Acts::findMass`）、180° 对齐导数修复 |
| **L2: MR B2** | `review/tracking-bugfix-seeding` | `77782ba2..d2f268ae` | 1 | 10 | `+1,493` | `-445` | `+1,048` | `-92.5%` | `-66.2%` | **`22/22` CTests PASS**；MT 去静态、`isValid` 后降站回退、$O(N^2)$ `Segment` 修复、`CircleFit`/`LinearFit` 20 TeV 回退、`CKF2` `MinNumberMeasurements` `<= 12` 嵌合鬼径迹剪枝 |
| **L2: MR B1** | `review/tracking-bugfix-fitter` (`validation/mra-plus-mrb`) | `d2f268ae..9fdbf53c` | 1 | 14 | `+2,252` | `-189` | `+2,063` | `-88.7%` | `-49.0%` | **`23/23` CTests PASS**；`R2` 倾斜晶圆直接 `Trk` refit `buildDirectTrkRefitSourceParameters`；复用 `m_transportPropagator`；`UseStationIdForIFT=true` & `UsePreUpdateInnovationChi2=true` 常开，旋转门控 `F2/F3/F4b` |
| ↳ MR B 栈 (`B3→B2→B1`) | vs `BASE_A` | `739978fe..9fdbf53c` | 3 | 39 | `+7,178` | `-2,441` | `+4,737` | **`-63.9%`** | `+62.5%` | 严格可加：`3,433+1,493+2,252=7,178`，`1,807+445+189=2,441` |
| ↳ 累积 `BASE_A + MR B` | `validation/mra-plus-mrb` vs `master` | `43dc6000..9fdbf53c` | 15 | 101 | `+14,907` | `-3,018` | `+11,889` | `-24.9%` | `+237.6%` | 完整 Phase F-v4 `B6`/`B7` 验证基线 |
| **L2: MR C1** | `review/material-map-mapping` | `739978fe..8c44ff7f` | 1 | 21 | `+2,332` | `-350` | `+1,982` | **`-88.3%`** | **`-47.2%`** | **`20/20` CTests PASS**；映射配置修复、`MaterialMapJsonNormalization.h`、线程安全 writer、`R4` + `P1-2` 加固 `validate_or_rotate_material_map.py`（7/7 负例含 `+250 mm` x-偏移拦截） |
| **L2: MR C2** | `review/material-map-geometry` | `739978fe..29849731` | 1 | 8 | `+422` | `-78` | `+344` | **`-97.9%`** | **`-90.4%`** | **`17/17` CTests PASS**（全 40 位 SHA `2984973136411211af630ec684d7501079f345b9`）；被动层 0 重叠（`FaserActsLayerBuilder.cxx:59–104` 沿 `z` 均分属几何近似，须补 Geantino/积分 $X_0$ 验证）、Veto Y、St0 `approach==1` 精确原位、`shared_ptr` |
| **L2: MR D** | `review/optional-features` | `9fdbf53c..172700e9` | 2 | 11 | `+771` | `-10` | `+761` | **`-96.1%`** | **`-82.5%`** | **`24/24` CTests PASS**；全默认 OFF：`D1` (`6b463e1c`, `6f, +213/-10`) + `D2` (`172700e9`, `7f, +558/-0`，`Eigen::LDLT` SPD 回滚）；Phase F-v4 `B8_def`/`B8_tan`/`B8_tancov`/`B8_smooth` 实证全部 3 开关精确范围 |
| ↳ 累积 `BASE_A + MR B + MR D` | vs `master` | `43dc6000..172700e9` | 17 | 103 | `+15,667` | `-3,017` | `+12,650` | `-21.1%` | `+254.8%` | 含全套可选特性 |
| **Full-Stack Integration** | **`validation/fullstack-v3`** | `43dc6000..e92eed79` | 20 | 124 | `+18,378` | `-3,402` | `+14,976` | `-7.5%` | `+316.2%` | **`27/27` CTests PASS**；章鱼合并 `172700e9 + 8c44ff7f + 29849731`，tree `ea5eb3d30545` |

*(注：全部 `13/13` 构建——`B0 master` `41/41`、`B1 !529` `42/42`、`MR B0` `9/9`、`MR A` `16/16`、`BASE_A` `17/17`、`b1_ift` `10/10`、`MR B3` `21/21`、`MR B2` `22/22`、`MR B1` `23/23`、`MR D` `24/24`、`MR C1` `20/20`、`MR C2` `17/17`、`validation/fullstack-v3` `27/27`——合计 **`289/289` CTest PASS**，且 Phase F-v4 **`310/310`** 分片 `100.0%` 通过 R8 构建 SHA 溯源核验。)*

---

## 4. 零冲突合并矩阵（`git merge-tree --write-tree` 实测 `13/13`）

直接核验自 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`，与 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt) 逐项一致：**`12/12` 两两合并 + `1/1` 全栈 3-way 合并 = `13/13` 全部返回 `rc=0, conflicts=0`**。

| 合并组合 | Commit A | Commit B | Merge Base | Exit Code | Conflicts | Merged Tree SHA |
| --- | :-: | :-: | :-: | :-: | :-: | :-: |
| `B0 x !529` | `432aae34` | `da076044` | `43dc6000` | `0` | **0** | `be46fb67e065` |
| `B0 x A` | `432aae34` | `3407af97` | `43dc6000` | `0` | **0** | `895e37f124c5` |
| `b1_ift` 纯合并父提交 (`B0 + !529`) `x A` | `ef44023d` | `3407af97` | `da076044` | `0` | **0** | `895e37f124c5` |
| `C1 x C2` | `8c44ff7f` | `29849731` | `739978fe` | `0` | **0** | `7ac6390f412f` |
| `B3 x C1` | `77782ba2` | `8c44ff7f` | `739978fe` | `0` | **0** | `de228731588c` |
| `B3 x C2` | `77782ba2` | `29849731` | `739978fe` | `0` | **0** | `0f92ef3e2de1` |
| `B2 x C1` | `d2f268ae` | `8c44ff7f` | `739978fe` | `0` | **0** | `d0336c8b3fb0` |
| `B2 x C2` | `d2f268ae` | `29849731` | `739978fe` | `0` | **0** | `f8ac7e662049` |
| `B1 x C1` | `9fdbf53c` | `8c44ff7f` | `739978fe` | `0` | **0** | `f76d4faf4927` |
| `B1 x C2` | `9fdbf53c` | `29849731` | `739978fe` | `0` | **0** | `c56f07f61587` |
| `D x C1` | `172700e9` | `8c44ff7f` | `739978fe` | `0` | **0** | `8962e0fcf9ed` |
| `D x C2` | `172700e9` | `29849731` | `739978fe` | `0` | **0** | `b3d3653e70cf` |
| `FULL_STACK: (B0+A+B3+B2+B1+D) x (C1+C2)` | `172700e9` | `7ac6390f412f` | `739978fe` | `0` | **0** | **`ea5eb3d30545`** |

`B0 x A`（`432aae34 x 3407af97`）与 `b1_ift` 纯合并父提交 `x A`（`ef44023d x 3407af97`）均给出完全一致的树 `895e37f124c5`（`BASE_A` `739978fe^{tree}`）；`FULL_STACK` 合并树 `ea5eb3d30545` 与 `validation/fullstack-v3` (`e92eed79^{tree}`) 逐字节一致。`P3` 明确说明：表中 `ef44023d` 为纯 2-parent 合并 `B0 (432aae34) + !529 (da076044)`，而实编 `validation/b1-ift-control` HEAD 为 `5d9e2b4d`（在 `ef44023d` 上叠加 1 个仅验证用的 2-guard 提交，修改 `ActsGeometryConfig.py` 与 `RootTrajectorySummaryWriterTool.cxx`，因此若将验证专用 tip `5d9e2b4d` 直接与 `MR A` 合并会在该 2 文件冲突，不影响正式 8-MR 拓扑）。

---

## 5. 推荐合入顺序、就绪状态与执行路径

| 推荐次序 | MR & 最终 SHA | 就绪状态 | 审阅要点与合入前置条件 |
| :-: | --- | --- | --- |
| **1a / 1b（任意顺序并行独立）** | **`MR B0`** (`432aae34`) | **立即可正式送审（Ready，独立于 `MR A`）** | 零漂移前置安全与 CLI（`9/9` CTest）：已前置 `R1`（`<5`-hit `nDoF` + `NtupleDumperAlg` 同步/纯度/除零保护 + 低命中 CTest）、`R3`（3 个诊断 writer 最小 Layer-1 守卫）、`§4`（`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护、实数据 `DoOverflowFilter`、4-st `merge`）及 `CKF2` `iseed`/4 项互斥 refit 计数。如实披露 4-st `merge` 集合切换的电荷收益（`81/25`, $p = 4.48\times 10^{-8}$）与 `-16` 效率取舍（`+19/-35`, $p = 0.0402$，含 `7/35` 上游 `MergeTracksAlg` 阴影缺陷）。 |
| **1a / 1b（任意顺序并行独立）** | **`MR A`** (`3407af97`) | **立即可正式送审（Ready，完全独立于 `MR B0`，已闭环 `P1-1`/`P1-2`/`R1`–`R6`）** | **`P1-1` 彻底解除 `MR B0` 依赖**：`MR A` 原生自带逐字节一致的 R1 `NtupleDumperAlg.cxx` 修复 + `NtupleDumperLowHitTestProducerAlg` + `test_low_hit_purity_and_branch_sync.py`（配合 `if(NOT TARGET NtupleDumperTestComponents)` 守卫），独立通过 **`16/16` CTest** 与 `r3_mra_standalone_p1_1_p1_2.json`，且已闭环 `P1-2` 统一 `isValidCenteredSiliconMeta`。**`MR B0` 与 `MR A` 可按任意顺序独立审阅与合入**（推荐将 `C7..C10` `MR_A_vs_MR529_da076044/` 叠加至共享 Draft `!529`，生产增量 `49f, +2,373/-937`；或以 `43dc6000..3407af97` 直接面向 `master`），两者 0 冲突合并形成 `BASE_A`（`739978fe`, `17/17` CTest）。 |
| **2** | **`MR B3`** (`77782ba2`) → **`MR B2`** (`d2f268ae`) → **`MR B1`** (`9fdbf53c`) | **`BASE_A` 后线性依次送审** | 线性堆叠 0 冲突：`B3`（`21/21`）补全 4 个诊断 writer 完整修复与 `TruthPDGHelpers` → `B2`（`22/22`）修 seeding MT/回退/$O(N^2)$ 与 `<=12` 剪枝 → `B1`（`23/23`）修 fitter/outlier、`R2` 倾斜晶圆直接 `Trk` refit `buildDirectTrkRefitSourceParameters` 与旋转门控默认策略。 |
| **3a** | **`MR C1`** (`8c44ff7f`) | **独立可送审（`BASE_A` 后正交并行）** | `20/20` CTest；材料映射/导出管线、ACTS v32 行主序规范化与 `R4` + `P1-2` 加固校验器（7/7 负例拦截）。与 `MR B3..D` & `MR C2` 0 冲突。 |
| **3b** | **`MR C2`** (`29849731`) | **独立正交，待补 Geantino / 积分 $X_0$ 验证** | `17/17` CTest（`2984973136411211af630ec684d7501079f345b9`）；消除被动闪烁体重叠并精确固定 Station 0 `approach==1` 原位、`shared_ptr` 防 double-free。但 `FaserActsLayerBuilder.cxx:59–104` 沿 `z` 均分重合子体属于**几何近似（`§4`）**，须在宣称与原生几何物理等价前补充专用 Geantino / 集成 $X_0$ 核验；通过后再联合 `MR C1` 在 HTCondor 重建 24-surface 材料图发布至 CVMFS。 |
| **4** | **`MR D`** (`172700e9`) | **保持全部开关默认 OFF（opt-in）** | `24/24` CTest；Phase F-v4 四臂单因素分解与 **`P2-1`** 精确范围实证：(a) **`B8_def vs B7`** 全 `12/12` 分片、`1,880` NPZ 数组、**`0 / 3,250,073`** 元素差异（含 `110,875` overlay 严格 `0.0`），证明默认全关逐字节安全；(b) **`B8_smooth vs B8_def`**（`1` 条 `bwd_trk_rmax` 差 `0.01073 mm`）与 **`B8 vs B8_tancov`**（`2` 条 `bwd_trk_rmax <= 0.585 mm` + `1` 条 `fwd_trk_rmax = 0.563 mm`，均未跨 `95 mm`）在全部起始运动学、`p0`、电荷、POCA 与 `110,875` P4 overlay 上严格 **`0.0`**；(c) **`B8_tan vs B8_def`**（`UseLocalTangent` + `SeedBFieldTesla`）overlay 净增 **`+93`**（`242/149`, $p = 2.96\times 10^{-6}$）；(d) **`B8_tancov vs B8_def`**（叠加 `anisotropicRotatedCovPhi`）overlay 净增 **`+133`**（`327/194`, $p = 6.11\times 10^{-9}$）。建议作为 opt-in 合入，不改生产默认。 |
| **后续** | **`Follow-up F1` / `F2`** | 独立小型热修（不混入本批 8-MR） | `F1`：`SegmentFitAlg.{h,cxx}` 3 个可写 `static` 成员 AthenaMT 竞态；`F2`：`MergeTracksAlg.cxx` `BUG-M2..M5` 及 `R9` `7/35` `{st0,st1,st2}` 排序阴影缺陷。 |

**GitLab 推送前必做项**：保留 `!529` 前缀 `4af9b1df..da076044` 原 Saimeng / Pawan / Andrea 署名不动，对新增本地提交统一使用官方 CERN 实名与 `@cern.ch` 邮箱重写 Git Author 后再推送至 CERN GitLab。

---

## 6. 原 `!523` 全部 26 个历史提交到最终 8-MR 的完整映射

### 6.1 远端已推送 `!523`（`841f0218..ebadaa49`，11 commits）

| 原 Commit | 原摘要 | 最终去向（Round-3 MR & Commit SHA） | 说明 |
| :-: | --- | --- | --- |
| `5d881eb6` | Implement ACTS geometry rotation from z to x | **MR A** `4af9b1df` *(verbatim `!529` C1)* | 原样保留 Saimeng 署名 |
| `2ded6fa8` | frame transform helpers, alignment store flag, rotated B-field | **MR A** `af75819f` (`!529` C2) + `1991336e` (C7) + `f2d32cb3` (C8) | 采纳 `!529` `transformation()`；删 `FaserActsFrameTransforms.h` 与 `AlignmentStore` 改动；引入 Option II + `R2` `CurvilinearCovarianceTransforms.h` |
| `6319bbd9` | wire runtime `GeometryRotation` through TrackingGeometrySvc/builders | **MR A** `39b9a80e..f4fb53f4` (`!529` C3–C4) + `1991336e` (C7) + **MR B0** `432aae34` | 沿用 `!533` 清理构建器；C7 接入 `R4` + `P1-2` 统一 `isValidCenteredSiliconMeta` 与逐站正厚度审计；B0 加 `TB01` 守卫 |
| `63897010` | `GeometryRotation` flag, bundled `.json.gz`, frame validator & tests | **MR A** `1991336e` (C7) + `3407af97` (C10)；**剔除 `.json.gz` 与 `RotatedMaterialMap.py`** | 正式注册 `TrackingGeometry.ActsGeometryRotation=False` + 内存实时旋转 |
| `97b3f452` | seeding MT/NaN fixes + `UseLocalTangent` & `B_eff=0.473662` | **MR B2** `d2f268ae` *(bugfix)* + **MR D** `6b463e1c` *(D1 调优)* | 正确性修复与可选调优彻底解耦 |
| `8cfca247` | `IsolateCandidateSmoothing`, rotated `getUnbiasedResidual`, seed cov defaults | **MR A** `f2d32cb3`/`79fa5866` (C8/C9) + **MR B1** `9fdbf53c` + **MR D** `172700e9` (D2) | 赤道 `covPhi=8.41e-6` 与旋转无偏残差归 A；旋转门控 `covLoc0/1` 归 B1；`LDLT` SPD 隔离平滑归 D2 |
| `5a5fff70` | POCA thread-safety/OOB + `FASERNU-05` PixelPreshower in NtupleDumper | **MR A** `f2d32cb3` (C8) | 借 Option 4C 非虚 inline `propagateToGeoModelPlane/Z` 清除 `NtupleDumperAlg` 旋转分支，加 `R2` `UseOriginSurfaceBasis` 与 2×2 SPD 校验 |
| `0fe31d5e` | writers real-data crashes, leaks, stack OOB, clears, rotated truth | **MR B0** `432aae34` + **MR A** `f2d32cb3` *(R3 最小安全守卫)* + **MR B3** `77782ba2` *(完整修复)* | Layer-1 最小安全守卫在 B0/A 双端同步；全套单位/真值/旋转帧/对齐导数修复归 B3 |
| `17d5d485` | `--geometryRotation` CLI, typos, 4-station merge wiring | **MR B0** `432aae34` + **MR A** `760078ef` (`!529` C5) + `1991336e`/`f2d32cb3` (C7/C8) | 统一 `--rotateACTS`；`{args.cond}`、`DoOverflowFilter`、4-st `merge`、`f`-prefix 前置进 B0 |
| `d6d93630` | inflate full seed covariance in `KalmanFitterTool` & drop duplicate `*10` | **MR B1** `9fdbf53c` | 经 Phase F-v2 Part 1 消融冻结为旋转门控默认策略 |
| `ebadaa49` | Merge `calypso:master` into branch | *(rebase 消除)* | Layer 1 直接基于 `43dc6000` |

### 6.2 推送后本地演进提交（`35a75b11..92edaf0d`，15 commits）

| 原 Commit | 原摘要 | 最终去向（Round-3 MR & Commit SHA） | 说明 |
| :-: | --- | --- | --- |
| `35a75b11` | merge official master `dbe925de` | *(rebase 消除)* | 直接以 `43dc6000` 为基底 |
| `942af8f7` | Option A boundary Jacobians, track transport, interface v2.0 | **MR A** `1991336e`/`f2d32cb3` (C7/C8) + **MR B1** `9fdbf53c` | 升级为 Option II + `R2` + Option 4C/4B ABI；删 `FaserActsTrackTransport.h` 与 `ExternalInterfaceConsumer_test` |
| `cef0395e` | `TruthPDGHelpers` exact K/tau masses & checked pulls | **MR B3** `77782ba2` | 重写为委托 `TruthUtils/AtlasPID.h` `MC::charge3` + `Acts::findMass`（修 `PDG=32` 与核碎片） |
| `37d7ab70` | passive layer overlaps, service/extrap hardening, JSON validator | **MR A** `1991336e`/`f2d32cb3` + **MR C1** `8c44ff7f` + **MR C2** `29849731` | 按核心旋转（含 `R4`/`P1-2`/`R5`）vs 材料映射工具链（`R4`/`P1-2` 校验器）vs 被动几何三向解耦 |
| `544296f2` | seed selection termination, dense indexing, 20 TeV collinear fallback | **MR B2** `d2f268ae` | 补齐 `B2-C2` 有效后回退、`B2-2` $O(N^2)$ 修复、`B2-3` 与 MT 并发测试 |
| `4a54b25c` | physical FASER `Trk::Track`, native refit, 4-st outlier, MT CKF2 | **MR B0** `432aae34` + **MR A** `f2d32cb3`/`3407af97` + **MR B2** `d2f268ae` + **MR B1** `9fdbf53c` | B0 与独立 A 均承载逐字节一致 `R1`（`P1-1`）；B0 承载 `iseed` + 互斥计数器；A 承载 Option II；B2 承载 `MinNumberMeasurements` `<= 12`；B1 承载旋转门控 native refit、`R2` 直接 `Trk` refit 与 IFT `station==0` |
| `80626c61` | states writer `q/p` units, periodic summary `dphi`, shared truth extrap | **MR B3** `77782ba2` | 补齐 `Eigen::LDLT` SPD `eUnbiased`、空 `cluster`/projector 与旋转 `pT/eta` 修复 |
| `f272a2d1` | physical `Trk::Track`, POCA cov transport, signed-distance extrap | **MR B0** `432aae34` (`OverlayRDO`) + **MR A** `f2d32cb3` (C8) | 统一收敛至 Option II + `R2` 与非虚 inline 外推外观 |
| `9502897b` | decouple flag/presets, centralize priors, `AllConfigFlags` | **MR A** `1991336e` (C7)；**剔除 `TrackingPreset`** | 彻底移除 `FaserActsConfigFlags.py` 抽象层 |
| `3db5c791` | exact $SO(2)$ near-pole Jacobian & value-owned `MeasurementCalibrator` | **MR B0** `432aae34` (`Measurement.h`) + **MR A** `f2d32cb3` (C8) | 升级为任意 $SO(3)$ 视差雅可比与 Option II `R=I` 旁路 |
| `67805687` | layout-safe `FaserJsonMaterialDecorator`, post-build audit, IFT envelope | **MR A** `1991336e` (`R4` + `P1-2` Option 2B-Slim) + **MR C2** `29849731`（保 St0 原位）；**剔除 `FaserJsonMaterialDecorator`** | 零硬编码 GID 表 + `P1-2` 统一 `isValidCenteredSiliconMeta` / 硅片硬拦截 / 被动校验 / 正厚度 `FATAL`；C2 解决 `M-5` `+5 mm` 偏移 |
| `cd6909a7` | material regen, mapping context/frame fixes, writer backpressure | **MR C1** `8c44ff7f` | 补齐 `M-4` 配置装配、`MaterialMapJsonNormalization.h`、`M-9` 线程安全、`M-11` 内界投影与 `R4`/`P1-2` 校验器 |
| `f52ba75f` | alignment derivatives, pre-update innovation outlier $\chi^2$, legacy guards | **MR A** `f2d32cb3`/`79fa5866` + **MR B3** `77782ba2` + **MR B1** `9fdbf53c` | 补齐 `B3-7` 180° 模块翻转与 `B1-6`/`B1-7` 隔离与投影行守卫 |
| `49c755d0` | truth hit time `ns` to ACTS `c*t [mm]` in states writer | **MR B3** `77782ba2` | 保留 `t_eT` 分支兼容，修正残差/pull |
| `92edaf0d` | COOL default, selected track indexing, layout/unit docs | **MR A** `3407af97` (C10 `geometry_rotation.md`)；**归档 `NtupleTrackIndexing`** | 精简文档并明确标示对齐导数不支持旋转模式与 Option II/`R2` 契约 |

---

## 7. 已导出并经干净 `/tmp` Archive `git apply` 核验的 14 项补丁清单

路径：`/eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches/`（逐字节镜像至 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/`；`10` 个 `.patch` 文件 + `4` 个 `git format-patch` 目录，**`0` 二进制文件**，`14/14` 在对应精确基底的干净 `/tmp` `git archive` 上通过应用校验）：

| # | 补丁产物（`mr523_audit/patches/`） | Base -> Tip | 格式 | 大小 | 干净 `/tmp` 核验结果 |
| -: | --- | :-: | --- | --: | :-: |
| 1 | `MR_B0_prereq_cli_safety.patch` | `43dc6000` -> `432aae34` | `git format-patch` (1 commit) | `109,759 B` (`108 KB`) | **PASS** (0 ws warn, 0 bin) |
| 2 | `MR_A_vs_MR529_da076044/` (`0001`–`0004`) | `da076044` -> `3407af97` | `git format-patch` series (4 commits) | `458,740 B` (`448 KB`) | **PASS** (4/4, 0 ws warn, 0 bin) |
| 3 | `MR_A_vs_MR529_da076044.patch` | `da076044` -> `3407af97` | Combined unified diff | `451,217 B` (`441 KB`) | **PASS** (0 ws warn, 0 bin) |
| 4 | `MR_A_vs_master_43dc6000/` (`0001`–`0010`) | `43dc6000` -> `3407af97` | `git format-patch` series (10 commits) | `619,866 B` (`606 KB`) | **PASS** (10/10, 0 new ws warn\*, 0 bin) |
| 5 | `MR_A_vs_master_43dc6000.patch` | `43dc6000` -> `3407af97` | Combined unified diff | `516,387 B` (`505 KB`) | **PASS** (0 new ws warn\*, 0 bin) |
| 6 | `MR_B3_writers.patch` | `739978fe` -> `77782ba2` | `git format-patch` (1 commit) | `279,435 B` (`273 KB`) | **PASS** (0 ws warn, 0 bin) |
| 7 | `MR_B2_seeding.patch` | `77782ba2` -> `d2f268ae` | `git format-patch` (1 commit) | `97,178 B` (`95 KB`) | **PASS** (0 ws warn, 0 bin) |
| 8 | `MR_B1_fitter.patch` | `d2f268ae` -> `9fdbf53c` | `git format-patch` (1 commit) | `152,094 B` (`149 KB`) | **PASS** (0 ws warn, 0 bin) |
| 9 | `MR_B_stack_on_BASE_A/` (`0001`–`0003`) | `739978fe` -> `9fdbf53c` | `git format-patch` series (`B3->B2->B1`) | `528,719 B` (`517 KB`) | **PASS** (3/3, 0 ws warn, 0 bin) |
| 10 | `MR_B_stack_on_BASE_A.patch` | `739978fe` -> `9fdbf53c` | Combined unified diff | `516,866 B` (`505 KB`) | **PASS** (0 ws warn, 0 bin) |
| 11 | `MR_C1_material_mapping.patch` | `739978fe` -> `8c44ff7f` | `git format-patch` (1 commit) | `144,245 B` (`141 KB`) | **PASS** (0 ws warn, 0 bin) |
| 12 | `MR_C2_material_geometry.patch` | `739978fe` -> `29849731` | `git format-patch` (1 commit) | `42,071 B` (`42 KB`) | **PASS** (0 ws warn, 0 bin) |
| 13 | `MR_D_optional_features/` (`0001`–`0002`) | `9fdbf53c` -> `172700e9` | `git format-patch` series (`6b463e1c`, `172700e9`) | `52,720 B` (`52 KB`) | **PASS** (2/2, 0 ws warn, 0 bin) |
| 14 | `MR_D_optional_features.patch` | `9fdbf53c` -> `172700e9` | Combined unified diff | `48,393 B` (`48 KB`) | **PASS** (0 ws warn, 0 bin) |

*\*注：`MR_A_vs_master_43dc6000` 中的尾部空白告警全部源于原样保留的上游 Draft `!529` 提交 `0001`（110 行）、`0002`（2 行）与 `0005`（1 行）（合并 diff 中存留 68 行），为保留原提交历史与署名未作改写；其余 `12/14` 产物覆盖全部新增提交（`B0_v2`、`C7..C10`、`B3_v3`、`B2_v3`、`B1_v3`、`C1_v3`、`C2_v3`、`D1_v3`、`D2_v3`），均以 `0` 空白告警与 `0` 二进制通过 `git apply --check --whitespace=error`。*
