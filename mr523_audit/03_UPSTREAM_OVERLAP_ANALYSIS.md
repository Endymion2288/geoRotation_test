# MR !523 上游重叠、分歧与架构收敛分析（`03_UPSTREAM_OVERLAP_ANALYSIS.md`）

- **审计日期**：2026-12-30（Remediation v3 / Stage 21 最终冻结版；完成 Round 2 全部 `R1`–`R10` + `§4` 整改、13/13 零冲突合并矩阵、`validation/fullstack-v3` `27/27` CTest 与 Phase F-v3 `303/303` 分片闭环）
- **上游仓库**：`https://gitlab.cern.ch/faser/calypso`（`project_id = 57663`）
- **冻结权威证据来源**：
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)（全部 Stage 21 最终分支精确 `git diff --numstat`、`0` 二进制与 14 项补丁核验）
  - [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)（`12/12` 两两含 `b1_ift x A` + `1/1` 全栈 `8257c665bd11` = `13/13` 零冲突 `git merge-tree` 证明）
  - [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage20_mr523_review/20261230_7118741/independent_review.md)（第二轮独立审核 `R1`–`R10` & `§4`）
  - [stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)（`R1`/`R2`/`R6`/`R9`/`§4` 源码与单事例回放取证）
  - [phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json)（Phase F-v3 13 臂 `303/303` 分片、`100.0%` R8 溯源、`B5 vs B1_ift`、`B8_def vs B7` 与 MR D 单因素分解）
  - [material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)、[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)、[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)

---

## 1. 权威上游拓扑与 MR 状态总览

### 1.1 关键分支与 MR 精确状态（截至 2026-12-30）

| 对象 / MR | 当前状态 | 作者 / 合入人 | 分支拓扑 (`source -> target`) | 关键 SHA（`base` / `head` / `merge`） | 净改动规模 | 与本重构的核心关系 |
| --- | --- | --- | --- | --- | :-: | --- |
| **`official/master`** | 活跃主干 | — | `faser/calypso:master` | HEAD `43dc6000bddc02c05a5526e468edddfbd5855d93`（2026-12-28） | — | Layer 1（`MR B0`、`MR A`）目标主干（已含 `!530`、`!531`、`!532`） |
| **MR !530** | `merged`（2026-12-18） | `papawan` / `coccaro` | `four-st-tracking-mr -> master` | base `dbc9e794` / head `894900f9` / merge `dbe925de` | `5f, +58/-195` | 重构 `KalmanFitterTool::getUnbiasedResidualImpl`、引入 `removeIFTClusters`（含 `z < -2000` 100% 漏排 IFT 缺陷）与 4-st `NtupleDumperAlg` 外推；导致远端 `!523` 合并冲突 |
| **MR !531** | `merged`（2026-12-28） | `papawan` / `coccaro` | `tracking-features-mr -> master` | base `dbe925de` / head `4a07728d` / merge `43dc6000` | `16f, +765/-6` | 新增 `ReadAlignment`、`AlignmentTrackFinder` 与 `FaserActsWriteTrackingGeometryConfigNew.py`；在 `!529` 下触发 `ActsGeometryConfig.py:23` `RuntimeError` 崩溃 |
| **MR !533** | **`merged`（2026-12-28，非 `master`）** | `papawan` / `coccaro` | `papawan/calypso:geometryRotation-beforeXingMerge -> faser/calypso:geometryRotation-beforeXingMerge` | base `78e1ce3c` / head `d4257d57` / merge `4c8acb1d` | 5 commits, 17 files | 已合入 `!529` 共享分支并由 Pawan 线性 rebase 至 `43dc6000`；确立 `FaserActsGeometryContext::transformation()`、`beamAxis()`、`--rotateACTS` 与双帧 CTest |
| **Draft MR !529** | `opened`（Draft，CI PASS `#16878415`） | `papawan`（assignee `sazhang`） | `faser/calypso:geometryRotation-beforeXingMerge -> master` | base `43dc6000` / head **`da076044d19beab5d42c056c2e353efb0aeaf0a4`** | 6 commits, `33f, +1,012/-393`, 0 bin | 上游几何旋转推进基线（`4af9b1df..da076044`）；作为 `MR A` 原样保留的 `0001..0006` 前缀，但自身缺失材料旋转、GeoModel `Trk::Track` 持久化、POCA、PixelPS、旋转 `covPhi`，并在 `b1_ift` 实测中暴露 3 项直接崩溃/错容器缺陷（见 §2.2） |
| **Draft MR !534** | `opened`（Draft，CI FAIL） | `coccaro` | `athena-25-calypso-validation -> master` | base `331c6133` / head `abebda0a` | 7 commits, 36 files | Athena 25.0.82 迁移；原 `92edaf0d` 在 `FaserActsAlignmentStore.cxx` 上与之重叠 1 文件，本重构移除该改动实现 **0 重叠** |
| **MR !523（远端已推）** | `opened`（`has_conflicts = True`） | `xcheng` | `xcheng/calypso:feat/georotation-tracking-mr -> master` | base `841f0218` / head **`ebadaa491aa556e1f6a3575bc3165ccec02f46d1`** | 11 commits, `55f, +4,416/-1,633`, 1 bin (`2.27 MB`) | 落后 `!530` 冲突；默认 ON 且持久化旋转 `Trk::Track` |
| **MR !523（本地全量）** | 本地冻结（`backup/original-mr523`） | `xcheng` | `feat/georotation-tracking-mr` | merge-base `dbe925de` / head **`92edaf0df6653501af30bdbe9a5e997237254914`** | 26 commits, `104f, +19,862/-2,892`, 1 bin (`2.27 MB`) | 原始全量研究/修复分支，捆绑 6 类正交改动与 `2.27 MB` 二进制文件 |

### 1.2 上游评审核心诉求原文锚定

- **Andrea Coccaro（`!523` Thread #7，2026-12-28）**：指出旋转相关特性已在其他 MR 推进且原 `!523` 体量过大、难以人类审阅，要求按主题拆分。
- **Pawan Pawan（`!529` Thread #2，2026-12-18 & 2026-12-26）**：主张在 ACTS 边界统一做 GeoModel ↔ ACTS 转换、尽量不改 `NtupleDumperAlg`、拒绝将大型 `.json.gz` 塞入 Git 仓库，并将独立追踪修复与材料重生成解耦。

---

## 2. 全量文件重叠矩阵、`!529` 实测缺陷与 `B5 vs B1_ift` 同容器对照（`R9`）

### 2.1 全量文件与零冲突合并矩阵

| 对比组 | 重叠 / 基底说明 | 冲突 / 语义关系实测（`git merge-tree --write-tree`） |
| --- | --- | --- |
| `ebadaa49` (55) vs `master` (`841f0218..43dc6000`, 39) | **2 文件重叠** | `!530` 修改的 `NtupleDumperAlg.cxx`、`KalmanFitterTool.cxx` 导致远端 `!523` 合并冲突 |
| `92edaf0d` (104) vs `!533` (17) / `!529` (33) | **17/17** & **31/33** | 仅 `TruthBasedInitialParameterTool.{h,cxx}` 为 `!529` 独有（6 行死 `#include`，在 `MR A C7` `5fcf7554` 回退至 `43dc6000` 0 diff） |
| `92edaf0d` (104) vs `!534` (36) | **1 文件** (`FaserActsAlignmentStore.cxx`) | 最终 8-MR 全部移除对该文件改动，与 `!534` **0 冲突** |
| **`MR B0` (`432aae34`) x `!529` (`da076044`)** | 共享 `43dc6000` | `rc=0`, **`0` 冲突**（`tree=be46fb67e065`，形成纯 2-parent 合并父提交 `ef44023d`；实编 `validation/b1-ift-control` HEAD 为 `5d9e2b4d`，在 `ef44023d` 上叠加 1 个仅验证用 2-guard 提交） |
| **`MR B0` (`432aae34`) x `MR A` (`e6134c62`)** | 共享 `43dc6000` | `rc=0`, **`0` 冲突**（`tree=a82f1de2be8f`，形成 `BASE_A` `3075acae`） |
| **`b1_ift` 纯合并父提交 (`ef44023d`) x `MR A` (`e6134c62`)** | 共享 `da076044` | `rc=0`, **`0` 冲突**（`tree=a82f1de2be8f`，与 `B0 x A` 逐字节一致；区别于含内部 2-guard 的实编 `validation/b1-ift-control` HEAD `5d9e2b4d`） |
| **全栈 `(B0+A+B3+B2+B1+D)` (`5afc6279`) x `(C1+C2)` (`a14ac6dde524`)** | 共享 `BASE_A` (`3075acae`) | **`12/12` 两两 + `1/1` 全栈 = `13/13` `0` 冲突**（`tree=8257c665bd11` == `validation/fullstack-v3` `c1dbcfc9^{tree}`，`27/27` CTest PASS） |

### 2.2 在 `b1_ift`（`!529 + MR B0`）控制实验现场暴露的 3 项 Draft `!529`（`da076044`）实测缺陷

为了在**相同 4-station IFT 合并集合**上分离 `MR A` 相对 Draft `!529` 的真实增量（响应第二轮审核 `R9`），我们在 `MR B0` (`432aae34`) 与 `!529` (`da076044`) 零冲突合并树 `ef44023d` 上运行控制测试。现场实测直接暴露出 `!529` (`da076044`) 自身的 3 项缺陷（其中前 2 项阻断控制分支在实数据/CTest 下运行，需在验证控制分支 `validation/b1-ift-control` `5d9e2b4d` 上加 2 文件 7 行守卫以完成 `10/10` CTest 与 Phase F-v3 对比）：

1. **`ActsGeometryConfig.py:23` 未注册 flag 直接崩溃**：`!529` 未在 `AllConfigFlags.py` 注册 `TrackingGeometry.ActsGeometryRotation`，却在 `ActsGeometryConfig.py:23` 对缺失该 flag 抛出 `RuntimeError`；任何绕过 `faser_reco.py` 的入口（如 `faser_ntuple_maker.py`、材料工具或 `!531` 配置）均立即崩溃。
2. **`RootTrajectorySummaryWriterTool.cxx:402` 实数据 `*simData` 空指针段错误（SIGSEGV）**：`!529` 在实数据路径（`isMC = False`）启用诊断写出器时，于 L402 无条件解引用空 `simData` 指针直接段错误（在 `MR B0` / `MR A` 中已通过 `R3` Layer-1 安全守卫提前闭环）。
3. **`faser_ntuple_maker.py:372–383` 缺失 IFT 合并集合接线**：`!529`（同 `master` `43dc6000`）对 `--useIFT --CKFTrackType merge` 仍使用默认 `MergeTrackCfg` 并读取 3-station `CKFTrackCollectionMergeWithoutIFT`（实测 `Track_InStation0 > 0` 为 **`0/3,318`（`0.0%`）**，而 `B0_prereq`/`B4` 为 `3,258/3,335 = 97.7%`、`B5` 为 `3,252/3,315 = 98.1%`）。

### 2.3 `B5 vs B1_ift` 同 IFT 集合实证对照（`R9` — Phase F-v3 `303/303` 分片冻结结果）

原始 `B5 vs B1`（`!529`）在 4-station `merge` 上的 `161/6` 电荷改善混合了“切换至真 4-st IFT 集合”与“`MR A` 旋转修复”两项因素。将 `!529` 切换至与 `B5` 完全一致的 4-st IFT 集合（`B1_ift` `5d9e2b4d`）后，**`B1_ift vs B1`** 验证了 `fwd`/`bwd` 逐条 `0/0` 一致、而 `merge` 仅因切容器就带来 `q_imp/deg = 160/19`（$p = 5.75\times 10^{-29}$）与效率 `96.305% → 94.124%`（`20/82`, $p = 4.30\times 10^{-10}$）。在此纯净同容器基线上，**`B5 vs B1_ift`** 给出 `MR A` 叠加于 `!529` 之上的精确单因素净增益：

| 4-station 对比组（`4,000` 事例，`2,842` fiducial truth） | 方向 | Fiducial 效率（Test vs Ref） | Fiducial 新增 / 丢失（双侧 McNemar $p$） | 电荷改善 / 恶化（共同键数，双侧 $p$） | 电荷错判率 `qmis`（Test vs Ref） | 左尾 `<0.5`（Test vs Ref） |
| --- | :-: | :-: | :-: | :-: | :-: | :-: |
| **`B5 vs B1_ift`**（**同 IFT 容器**：`MR A` 增量 vs `!529`） | `fwd` | **`94.652%`** vs `92.365%` (`2690` vs `2625`) | **`+77 / -12`** ($9.04\times 10^{-13}$) | **`21 / 2`** (`n=3110`, $6.60\times 10^{-5}$) | `0.372%` vs `0.921%` | **`0.838%`** vs `2.509%` |
| **`B5 vs B1_ift`**（**同 IFT 容器**：`MR A` 增量 vs `!529`） | `bwd` | **`94.652%`** vs `90.183%` (`2690` vs `2563`) | **`+134 / -7`** ($1.43\times 10^{-31}$) | **`14 / 3`** (`n=3020`, $1.27\times 10^{-2}$) | `0.499%` vs `0.724%` | **`0.842%`** vs `1.974%` |
| **`B5 vs B1_ift`**（**同 IFT 容器**：`MR A` 增量 vs `!529`） | `merge` | **`95.989%`** vs `94.124%` (`2728` vs `2675`) | **`+62 / -9`** ($7.34\times 10^{-11}$) | **`19 / 2`** (`n=3200`, $2.21\times 10^{-4}$) | **`0.303%`** vs `0.773%` | **`0.819%`** vs `1.638%` |
| `B5 vs B1`（历史对照：含容器切换 + `MR A`） | `merge` | `95.989%` vs `96.305%` (`2728` vs `2737`) | `+22 / -31` ($0.272$) | `161 / 6` (`n=3244`, $3.05\times 10^{-40}$) | `0.303%` vs `4.958%` | `0.819%` vs `9.946%` |
| **`B5 vs B4`**（同 IFT 容器：`BASE_A` ON vs OFF） | `fwd` | **`94.652%`** vs `90.183%` (`2690` vs `2563`) | **`+150 / -23`** ($4.92\times 10^{-24}$) | **`29 / 3`** (`n=3059`, $2.56\times 10^{-6}$) | `0.372%` vs `1.319%` | `0.838%` vs `2.445%` |
| **`B5 vs B4`**（同 IFT 容器：`BASE_A` ON vs OFF） | `merge` | `95.989%` vs `95.883%` (`2728` vs `2725`) | `+22 / -19` ($0.755$) | **`24 / 3`** (`n=3263`, $4.92\times 10^{-5}$) | `0.303%` vs `1.058%` | `0.819%` vs `1.843%` |
| `B0_prereq vs B0`（纯 `MR B0` IFT 集合切换，OFF） | `merge` | `95.883%` vs `96.446%` (`2725` vs `2741`) | `+19 / -35` ($0.0402$) | **`81 / 25`** (`n=3257`, $4.48\times 10^{-8}$) | `1.028%` vs `2.764%` | `1.874%` vs `4.718%` |

**结论**：在排除 IFT 容器切换混淆因素后，`MR A`（`B5`）相对同容器 `!529`（`B1_ift`）在 4-station `fwd` / `bwd` / `merge` 三条支路均实现高度显著的效率提升（`+2.29 / +4.47 / +1.87 pp`, $p \le 9\times 10^{-11}$）、电荷错判率显著下降（`21/2`, `14/3`, `19/2`）与左尾压缩（`2.51%→0.84%`, `1.97%→0.84%`, `1.64%→0.82%`）。同时，如实披露 `B0_prereq vs B0` 的 `-16`（`19` 增 / `35` 失）由 4-st IFT 物理取舍（`28/35` 软 $\mu$ 跨越 1.9 m IFT–St1 间隙）与上游既有 `MergeTracksAlg` 排序阴影缺陷（`7/35`）共同导致（详见 [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md) `BUG-UP2`）。

---

## 3. Remediation v3 五大架构收敛决策（vs `!529`/`!533` 与 `master`）

在 Stage 19 四项架构锁定的基础上，Round 2（Stage 21）完成了 `R1`–`R10` 与 `§4` 全部加固，并在 `validation/fullstack-v3`（`c1dbcfc9`, `27/27` CTest）与 Phase F-v3（`303/303` 分片）上端到端闭合：

### 3.1 Option II 持久化 + `R2` 显式基底转换与直接 `Trk` Refit 修复

- **问题深化（`R2`）**：`stage21_forensics.md` 实测证明 Athena `Trk::CurvilinearUVT(+z_F)` 基底为 `(-y_F, +x_F, +z_F)`，而持久化 `Trk::Track` 携带的 Option II 协方差来自真实硅晶圆面（`±20 mrad` 围绕 `(+y_F, -x_F, +z_F)`）或 CKF 目标面（`(+y_F, +x_F, -z_F)`），旧版 `PointOfClosestApproachSearchTool` 假设 `Rz(+pi/2)` `(+y_F, -x_F, +z_F)`，旧版 `MR B1` 直接 `Trk::Track*` refit 误用 `(+y_F, +x_F, -z_F)`，且旧版验证脚本因 `"PreshowerRear"` 含 `"err"` 子串造成 `0` 条真实协方差被检查。
- **Round 2 最终闭环**：
  1. `ActsInterop/CurvilinearCovarianceTransforms.h:248` 新增显式 **`persistedSurfaceLocalToAthenaCurvilinearCovariance`**；
  2. `IFaserActsExtrapolationTool.h:52,143` 为 `GeoModelExtrapolationState` 增加可选 **`covarianceSurfaceTransform`**（非虚 inline，严格维持 **`v1.0` ABI** 零虚槽变化）；
  3. `PointOfClosestApproachSearchTool.{h,cxx}` 新增 **`UseOriginSurfaceBasis`**（默认 `false` 保持历史 `master` 兼容性，开启时按原硅晶圆基底精确转换），并配套 `TrkTrackCovarianceTestAlg`、`PocaAndCovarianceBasis_test.cxx` 与 `test_trk_covariance_storegate_roundtrip.py` 提供非空真实 `5×5` StoreGate 协方差验证；
  4. `MR B1`（`1dfa6d01`）`KalmanFitterTool.cxx:1020` 新增 **`buildDirectTrkRefitSourceParameters`**，在直接 `Trk::Track*` refit 路径自动识别倾斜硅晶圆态并执行精确基底对齐。
  5. Phase F-v3 显式将 25/25 往返细分为 **10 组 MC POCA + 15 组实数据仅外推**，并在 `phase_f_v3_cross_suite_summary.json` 明确标示 `cov_status = "not_in_ntuple"`（真实 `5×5` 协方差覆盖由原生 StoreGate CTest 承担）。

### 3.2 Option 2B-Slim 材料守卫加固（`R4`）与 `MR C2` 几何近似边界（`§4`）

- **Round 2 `R4` 漏检根除**：
  - `TransformingJsonMaterialDecorator.h`（`MR A C7` `5fcf7554`）：(a) **硬拦截**所有主动硅晶圆（`sensitive != 0`，`wafer_attached_count = 0`；在 `FASERNU-05` 明确拦截 `vol=26/28|lay=2|sen=1` 2 处跨几何碰撞）；(b) 对被动面强制 **`Disc == hasPolarBinning`** 类型校验与 **3D `<= 10.0 mm`** 位置容差（在 `FASERNU-04` 拒绝 4 个错位全零被动条目 `vol=4,7,8,10`，`dz = -21, -169, -193, -1604 mm`）；(c) 对重复 GID 抛异常。
  - `FaserActsTrackingGeometrySvc.cxx:154–234`：逐站审计所有主动硅面 `approach == 1`，要求全部 slab 有限非负且 **`positiveBins > 0`**，否则 **`ATH_MSG_FATAL`**。
  - `MR C1`（`54bf3562`）`validate_or_rotate_material_map.py` 同步加固：拒绝零厚度主动硅面、缺失平面（`--expected-surfaces`）、重复 GID、正厚度下的非正 `Ar`/`Z` 及未声明 `--allow-sensitive-material` 的非零 `sensitive != 0` 条目。
  - **冻结实证**：[material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv) 覆盖 `mra_v2`（`FASERNU-03/04/05`, `FASER-01`, `FASERNU-CALONU`）与 `mrc2_geometry`（`FASERNU-04` `OFLCOND-04/06`, `FASERNU-05`, `FASER-01`）共 **18/18 PASS**（`wafer_attached_count = 0`, `max_abs_raw_minus_lookup_X0 = 0.0`, `off_vs_on_max_dtX0 = 0.0`）；[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt) 验证 `MRC1` 6 项负例 + 1 项 opt-in 与 `mra_v2` 5 项 live fail-closed / wafer-block 探针 **100% PASS**。
- **`MR C2` 几何近似边界（`§4`）**：`FaserActsLayerBuilder.cxx:59–104` 的 `splitCoincidentScintChildren` 将重合被动闪烁体沿 `z` 均分以消除 200 处层重叠，属于**几何近似**；在据此宣称与原生几何物理等价之前，仍须完成独立的 Geantino 路径积分 / 集成 $X_0$ 验证。

### 3.3 `R5` OFF/ON 回旋保护严格解耦与 `R10` 零漂移精确边界

- **`R5`（`MR A C8` `47e43513`）**：`FaserActsExtrapolationTool.cxx:131,192,236,294,313`（`shouldEnableLoopProtection` → `evaluateLoopProtection`）在 **OFF 模式严格采用 `Acts::VectorHelpers::perp(mom)` 快速路径**（与 `master` 逐位一致），在 **ON 模式采用物理帧不变 `|p x bHat|`**。经 [r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json) 验证：`110038_e780` 与 `100047_e1712` 上 `base_a_off` 与 `b0_master_off`/`mrb0_prereq_off` 核心重建分支 **0 差异**（最大外推舍入差 `<= 8.88e-15`）。
- **`R10` 精确零漂移口径**：
  - **严格 `0.0` 与机器精度 OFF 闭合（`R10.1`）**：`B0_prereq vs B0` 非 merge 全部样本、`B8_def vs B7`、`B8_smooth vs B8_def` 与 `B8 vs B8_tancov`（`12/12` 分片全组）全字段严格 `0.0`（`extrap=0.0`, `poca_dchi2=0.0`）；`B4 vs B0_prereq` 在全部 3-station MC（`mc_3st_muons`/`bwd`/`mc_3st_dark_photon`/`bwd`）、`overlay`（`110,875` 事例）与 `st0 == 0` 径迹上起始运动学（`x0/y0/z0/p0/charge`）、匹配键、POCA 有效性与 2-track overlay 严格 `0.0`（`+0/-0`, `max|Δp/p|=0.0`, `poca_drifted=0`），而外推面位置（`<= 9.95e-14 mm`）与 POCA `x/y/chi2`（`dx/dy <= 4.26e-14 mm`, `dchi2 <= 1.82e-12`）在机器精度浮点舍入内一致。
  - **有意且记录在案的 `R4` 材料守卫差异**：(1) `FASERNU-05` 实数据因硅材料覆盖从 `3/12` 修复至 `12/12`（`96` 共同、`+17` 增、`-1` 失）；(2) `FASERNU-04` 4-station `st0 > 0` 径迹因 `R4` 拒绝 `vol=4,7,8,10` 4 个错位全零被动面而移除了 4 次伪 Navigator 步长截断，引入极微小 RK4 步长变化（中位 `|Δp/p| = 9.51e-8` fwd / `8.57e-8` bwd / `9.45e-8` merge / `2.74e-7` 实数据 fwd，全部通过 `bounded_r4_passive_guard`）。

### 3.4 Layer 1 独立安全前置（`MR B0` `432aae34` + `MR A` `e6134c62` 同步关闭 `R1`/`R3`/`R6`/`§4`）

- **`R1` 前移至 `MR B0`（+ `MR A C8` 同步）**：将 `CreateTrkTrackTool.cxx:99–102` `<5`-hit `nDoF` 钳位与 `NtupleDumperAlg.cxx:1745–1895`（`nSctMeasurements` 计数、筛选后同步 `m_hitSet`/`m_nMeasurements`、`m_DoF > 0` 除零保护与 matcher 一致纯度分母）前置进 `MR B0`，使 Phase F-v3 全部 11 个修复臂的分支错位事例从 `B0` `5,169` / `B1` `5,574` 降至 **`0`**。
- **`R3` 最小 Layer-1 写出器安全守卫前移至 `MR B0` + `MR A`**：在 `RootSeedWriteTool`、`RootTrajectorySummaryWriterTool`、`RootTrajectoryStatesWriterTool` 补齐实数据 `simData`/`SiHit`/`cluster` 判空与 `SummaryWriter` L544 防提前 `continue` 错行，确保 Layer 1 在合入 `MR B3` 前单独运行也安全，由 `test_writer_layer1_safety.py` 实证。
- **`§4` CLI 修复与归属澄清**：`MR B0` 修复 `faser_ntuple_maker.py:160,225`（修复后 L161,L229）缺失 `f`-prefix 及空目录保护，并如实记录 `CKF2.cxx` `seedNumber(track)=iseed` 在 `MR B0` 中即已就位。
- **`R6` 无 `/eos` 必跑 CTest**：`PhysicsAnalysis/NtupleDumper/CMakeLists.txt:36–55` 将默认 `NtupleFrameRoundtripPOCA_test` 改为基于仓内 HITS 文件的 `--synthesize-poca-from-hits --hits-pair 0,12 --require-poca`，零依赖 `/eos`（适配 `k8s-cvmfs` CI），将依赖 `/eos` 的 `NtupleFrameRoundtripPOCA_EOS_110038_test` 置于 `option(FASER_ENABLE_EOS_TESTS OFF)` 之后。

### 3.5 `MR B0` + 3 层零冲突 DAG 与 `validation/fullstack-v3` 整栈闭环

- Layer 1：`MR B0`（`432aae34`, `9/9` CTest）与 `MR A`（`e6134c62`, `15/15` CTest）零冲突合为 `BASE_A`（`3075acae`, `17/17` CTest）。
- Layer 2：线性修复栈 `MR B3`（`d38b6be4`, `21/21`）→ `MR B2`（`9665b214`, `22/22`）→ `MR B1`（`1dfa6d01`, `23/23`）→ `MR D`（`5afc6279`, `24/24`）与正交 `MR C1`（`54bf3562`, `20/20`）、`MR C2`（`3d562309`, `17/17`）全部 `0` 冲突。
- **全栈集成**：三方章鱼合并 `validation/fullstack-v3`（`c1dbcfc9`, tree `8257c665bd11`, `124` 文件, `+18,181/-3,402`, `0` 二进制）独立构建并通过 **`27/27` CTest**。

---

## 4. `!529` / `!533` 采纳 vs 增量修复 vs 废弃总对照

| 策略类别 | 精确内容 | 对应分支 / Commit |
| --- | --- | --- |
| **原样采纳 `!529`/`!533` 前缀** | 保留 `4af9b1df..da076044` 全部 6 个线性提交与 Saimeng/Pawan/Andrea 署名；全面沿用 `transformation()`、`beamAxis()`、无状态 `AlignmentStore`、显式传参 `DetectorElement`、`--rotateACTS`、`TrackingGeometry.ActsGeometryRotation`（默认 `False`） | `MR A` `0001..0006` (`43dc6000..da076044`) |
| **Layer 1 零冲突前置安全与 CLI** | `R1`（`CreateTrkTrackTool` `<5`-hit `nDoF` + `NtupleDumperAlg` `nSctMeasurements`/分支同步/纯度/除零保护）、`R3`（3 个诊断 writer 最小安全守卫 + `test_writer_layer1_safety.py`）、`§4`（`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护、实数据 `DoOverflowFilter`、4-st `merge`）、`faser_reco.py:211`、`Measurement.h` UB、`OverlayRDO`/`SelectRDO`、`FASER-TB01` 守卫、`KalmanFitterTool` 判空、`CKF2` `iseed`/互斥 refit 计数器 | **`MR B0`** (`432aae34`, `9/9` CTest) |
| **叠加于 `!529` 之上的旋转增量** | 正式注册 `ActsGeometryRotation` 并删 `ActsGeometryConfig:23` `RuntimeError`；`FASERMagneticFieldWrapper` `.linear()`/梯度/null；`R4` Option 2B-Slim（硬阻断主动硅片、被动 `Disc==hasPolarBinning` + 3D `<=10 mm`、重复 GID 抛异常、有限 `>=0` & `positiveBins>0` `ATH_MSG_FATAL`）；Option 4C/4B ABI + 9 工具守卫；Option II + `R2`（`persistedSurfaceLocalToAthenaCurvilinearCovariance`、可选 `covarianceSurfaceTransform`、POCA `UseOriginSurfaceBasis` 默认 `false`、StoreGate 协方差 CTest）；`R5`（OFF `perp(mom)` vs ON `|p x bHat|`）；`R1`/`R3` Layer-1 同步；`R6` 无 `/eos` POCA CTest + `FASER_ENABLE_EOS_TESTS=OFF`；旋转赤道 `covPhi=8.41e-6` | **`MR A`** `C7..C10` (`5fcf7554`, `47e43513`, `1b627b1b`, `e6134c62`, `15/15` CTest) |
| **Layer 2 线性解耦修复与可选特性** | Writers 完整修复与 `TruthPDGHelpers`（`MR B3` `d38b6be4`）→ Seeding MT/回退/$O(N^2)$/`CKF2` `<=12` 剪枝（`MR B2` `9665b214`）→ Fitter/Outlier + `R2` 直接 `Trk` refit `buildDirectTrkRefitSourceParameters` + 旋转门控默认先验/输运（`MR B1` `1dfa6d01`）→ 全默认 OFF 调优与 `LDLT` SPD 隔离平滑（`MR D` `5afc6279`，经 `B8_def`/`B8_tan`/`B8_tancov`/`B8_smooth` 实证） | `d38b6be4` → `9665b214` → `1dfa6d01` → `5afc6279` |
| **Layer 2 正交材料工具链与被动几何** | 材料映射/导出管线、行主序规范化与 `R4` 加固校验 CLI（`MR C1` `54bf3562`）；被动层 0 重叠（`FaserActsLayerBuilder.cxx:59–104` 几何近似待 Geantino 积分验证）、Veto Y、St0 `approach==1` 原位保真与 `shared_ptr`（`MR C2` `3d562309`） | `54bf3562`、`3d562309` |
| **明确剔除 / 归档 / 独立后续** | `2.27 MB` `.json.gz`、`RotatedMaterialMap.py`、`FaserActsFrameTransforms.h`、`FaserActsTrackTransport.h`、`FaserJsonMaterialDecorator.{h,cxx}`、`FaserActsAlignmentStore.{h,cxx}`、`FaserNominalAlignmentCondAlg.cxx`、`TrackingPreset`、`LegacyRotatedTrackInput`、`NtupleTrackIndexing`、`ExternalInterfaceConsumer_test.cxx` 等（`14 REMOVED` + `6 ARCHIVED`）；上游既有 `SegmentFitAlg`（F1）与 `MergeTracksAlg`（F2，含 `R9` `7/35` 排序阴影缺陷）单列不混入 | `REMOVED` (14) / `ARCHIVED` (6) / `Follow-up F1, F2` |
