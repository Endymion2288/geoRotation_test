# MR !523 上游重叠、分歧与架构收敛分析（`03_UPSTREAM_OVERLAP_ANALYSIS.md`）

- **审计日期**：2026-12-31（Remediation v3 / Round-3 Finalized `#488`；完成 Round 2 `R1`–`R10` + `§4` 与 Round 3 `P1-1`–`P1-4` + `§2` + `P2-1`/`P2-2`/`P3` 全部整改、独立 `MR A` 与 `MR B0` 解耦、`13/13` 零冲突合并矩阵、`13/13` 构建 **`289/289`** CTest、`validation/fullstack-v3` `e92eed79` `27/27` CTest 与 Phase F-v4 **`310/310`** 分片闭环）
- **上游仓库**：`https://gitlab.cern.ch/faser/calypso`（`project_id = 57663`）
- **冻结权威证据来源**：
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)（全部 Round-3 `#488` 最终分支精确 `git diff --numstat`、`0` 二进制与 14 项补丁核验）
  - [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)（`12/12` 两两含 `b1_ift` 纯合并父提交 `ef44023d x A` + `1/1` 全栈 `ea5eb3d30545` = `13/13` 零冲突 `git merge-tree` 证明）
  - [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md)（第三轮独立复审 `P1-1`–`P1-4`、`§2`、`P2-1`/`P2-2`/`P3`）与 [stage20 independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage20_mr523_review/20261230_7118741/independent_review.md)（第二轮 `R1`–`R10` & `§4`）
  - [stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)（`R1`/`R2`/`R6`/`R9`/`§4` 源码与单事例回放取证）
  - [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)（Phase F-v4 14 臂 **`310/310`** 分片、`100.0%` R8 溯源、`B1_ift` 旋转读出修正与 `B5 vs B1_ift`、`B4 vs B0_prereq_aligned_mat` 全量 4,500 事例 `0.0` 证明、`§2` 4-st 尾部清单、`B8_def vs B7` 与 MR D 精确分解）
  - [r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)（Round-3 独立 `MR A` `P1-1` 低命中/分支同步实测与 `P1-2` `+250 mm` x-偏移 fail-closed 实证）
  - [material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)、[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)、[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)

---

## 1. 权威上游拓扑与 MR 状态总览

### 1.1 关键分支与 MR 精确状态（截至 2026-12-31）

| 对象 / MR | 当前状态 | 作者 / 合入人 | 分支拓扑 (`source -> target`) | 关键 SHA（`base` / `head` / `merge`） | 净改动规模 | 与本重构的核心关系 |
| --- | --- | --- | --- | --- | :-: | --- |
| **`official/master`** | 活跃主干 | — | `faser/calypso:master` | HEAD `43dc6000bddc02c05a5526e468edddfbd5855d93`（2026-12-28） | — | Layer 1（`MR B0`、`MR A`）目标主干（已含 `!530`、`!531`、`!532`；`41/41` CTest） |
| **MR !530** | `merged`（2026-12-18） | `papawan` / `coccaro` | `four-st-tracking-mr -> master` | base `dbc9e794` / head `894900f9` / merge `dbe925de` | `5f, +58/-195` | 重构 `KalmanFitterTool::getUnbiasedResidualImpl`、引入 `removeIFTClusters`（含 `z < -2000` 100% 漏排 IFT 缺陷）与 4-st `NtupleDumperAlg` 外推；导致远端 `!523` 合并冲突 |
| **MR !531** | `merged`（2026-12-28） | `papawan` / `coccaro` | `tracking-features-mr -> master` | base `dbe925de` / head `4a07728d` / merge `43dc6000` | `16f, +765/-6` | 新增 `ReadAlignment`、`AlignmentTrackFinder` 与 `FaserActsWriteTrackingGeometryConfigNew.py`；在 `!529` 下触发 `ActsGeometryConfig.py:23` `RuntimeError` 崩溃 |
| **MR !533** | **`merged`（2026-12-28，非 `master`）** | `papawan` / `coccaro` | `papawan/calypso:geometryRotation-beforeXingMerge -> faser/calypso:geometryRotation-beforeXingMerge` | base `78e1ce3c` / head `d4257d57` / merge `4c8acb1d` | 5 commits, 17 files | 已合入 `!529` 共享分支并由 Pawan 线性 rebase 至 `43dc6000`；确立 `FaserActsGeometryContext::transformation()`、`beamAxis()`、`--rotateACTS` 与双帧 CTest |
| **Draft MR !529** | `opened`（Draft，CI PASS `#16878415`） | `papawan`（assignee `sazhang`） | `faser/calypso:geometryRotation-beforeXingMerge -> master` | base `43dc6000` / head **`da076044d19beab5d42c056c2e353efb0aeaf0a4`** | 6 commits, `33f, +1,012/-393`, 0 bin | 上游几何旋转推进基线（`4af9b1df..da076044`；`42/42` CTest）；作为 `MR A` 原样保留的 `0001..0006` 前缀，但自身缺失材料旋转、GeoModel `Trk::Track` 持久化、POCA、PixelPS、旋转 `covPhi`，并在 `b1_ift` 实测中暴露 3 项直接崩溃/错容器缺陷（见 §2.2） |
| **Draft MR !534** | `opened`（Draft，CI FAIL） | `coccaro` | `athena-25-calypso-validation -> master` | base `331c6133` / head `abebda0a` | 7 commits, 36 files | Athena 25.0.82 迁移；原 `92edaf0d` 在 `FaserActsAlignmentStore.cxx` 上与之重叠 1 文件，本重构移除该改动实现 **0 重叠** |
| **MR !523（远端已推）** | `opened`（`has_conflicts = True`） | `xcheng` | `xcheng/calypso:feat/georotation-tracking-mr -> master` | base `841f0218` / head **`ebadaa491aa556e1f6a3575bc3165ccec02f46d1`** | 11 commits, `55f, +4,416/-1,633`, 1 bin (`2.27 MB`) | 落后 `!530` 冲突；默认 ON 且持久化旋转 `Trk::Track` |
| **MR !523（本地全量）** | 本地冻结（`backup/original-mr523`） | `xcheng` | `feat/georotation-tracking-mr` | merge-base `dbe925de` / head **`92edaf0df6653501af30bdbe9a5e997237254914`** | 26 commits, `104f, +19,862/-2,892`, 1 bin (`2.27 MB`) | 原始全量研究/修复分支，捆绑 6 类正交改动与 `2.27 MB` 二进制文件 |

### 1.2 上游评审核心诉求原文锚定

- **Andrea Coccaro（`!523` Thread #7，2026-12-28）**：指出旋转相关特性已在其他 MR 推进且原 `!523` 体量过大、难以人类审阅，要求按主题拆分。
- **Pawan Pawan（`!529` Thread #2，2026-12-18 & 2026-12-26）**：主张在 ACTS 边界统一做 GeoModel ↔ ACTS 转换、尽量不改 `NtupleDumperAlg`、拒绝将大型 `.json.gz` 塞入 Git 仓库，并将独立追踪修复与材料重生成解耦。

---

## 2. 全量文件重叠矩阵、`!529` 实测缺陷与 `B5 vs B1_ift` 同容器旋转读出对照（`R9` + `P1-3`）

### 2.1 全量文件与零冲突合并矩阵（Round-3 Finalized `#488`）

| 对比组 | 重叠 / 基底说明 | 冲突 / 语义关系实测（`git merge-tree --write-tree`） |
| --- | --- | --- |
| `ebadaa49` (55) vs `master` (`841f0218..43dc6000`, 39) | **2 文件重叠** | `!530` 修改的 `NtupleDumperAlg.cxx`、`KalmanFitterTool.cxx` 导致远端 `!523` 合并冲突 |
| `92edaf0d` (104) vs `!533` (17) / `!529` (33) | **17/17** & **31/33** | 仅 `TruthBasedInitialParameterTool.{h,cxx}` 为 `!529` 独有（6 行死 `#include`，在 `MR A C7` `1991336e` 回退至 `43dc6000` 0 diff） |
| `92edaf0d` (104) vs `!534` (36) | **1 文件** (`FaserActsAlignmentStore.cxx`) | 最终 8-MR 全部移除对该文件改动，与 `!534` **0 冲突** |
| **`MR B0` (`432aae34`) x `!529` (`da076044`)** | 共享 `43dc6000` | `rc=0`, **`0` 冲突**（`tree=be46fb67e065`，形成纯 2-parent 合并父提交 `ef44023d`；实编 `validation/b1-ift-control` HEAD 为 `5d9e2b4d`，在 `ef44023d` 上叠加 1 个仅验证用 2-guard 提交） |
| **`MR B0` (`432aae34`) x `MR A` (`3407af97`)** | 共享 `43dc6000` | `rc=0`, **`0` 冲突**（`tree=895e37f124c5`，形成 `BASE_A` `739978fe`；`P1-1` 后 `MR A` 自带逐字节一致的 R1 修复与 `if(NOT TARGET NtupleDumperTestComponents)` 守卫，**两者完全独立且可按任意顺序合入**） |
| **`b1_ift` 纯合并父提交 (`ef44023d`) x `MR A` (`3407af97`)** | 共享 `da076044` | `rc=0`, **`0` 冲突**（`tree=895e37f124c5`，与 `B0 x A` 逐字节一致；`P3` 明确区分纯合并父提交 `ef44023d` 与含内部 2-guard 会在 `ActsGeometryConfig.py` 和 `RootTrajectorySummaryWriterTool.cxx` 冲突的实编验证 tip `5d9e2b4d`） |
| **全栈 `(B0+A+B3+B2+B1+D)` (`172700e9`) x `(C1+C2)` (`7ac6390f412f`)** | 共享 `BASE_A` (`739978fe`) | **`12/12` 两两 + `1/1` 全栈 = `13/13` `0` 冲突**（`tree=ea5eb3d30545` == `validation/fullstack-v3` `e92eed79^{tree}`，`124` 文件，`+18,378/-3,402`，`0` 二进制，`27/27` CTest PASS） |

### 2.2 在 `b1_ift`（`!529 + MR B0`）控制实验现场暴露的 3 项 Draft `!529`（`da076044`）实测缺陷

为了在**相同 4-station IFT 合并集合**上分离 `MR A` 相对 Draft `!529` 的真实增量（响应第二轮审核 `R9`），我们在 `MR B0` (`432aae34`) 与 `!529` (`da076044`) 零冲突合并树 `ef44023d` 上运行控制测试。现场实测直接暴露出 `!529` (`da076044`) 自身的 3 项缺陷（其中前 2 项阻断控制分支在实数据/CTest 下运行，需在验证控制分支 `validation/b1-ift-control` `5d9e2b4d` 上加 2 文件 7 行守卫以完成 `10/10` CTest 与 Phase F-v4 对比）：

1. **`ActsGeometryConfig.py:23` 未注册 flag 直接崩溃**：`!529` 未在 `AllConfigFlags.py` 注册 `TrackingGeometry.ActsGeometryRotation`，却在 `ActsGeometryConfig.py:23` 对缺失该 flag 抛出 `RuntimeError`；任何绕过 `faser_reco.py` 的入口（如 `faser_ntuple_maker.py`、材料工具或 `!531` 配置）均立即崩溃。
2. **`RootTrajectorySummaryWriterTool.cxx:402` 实数据 `*simData` 空指针段错误（SIGSEGV）**：`!529` 在实数据路径（`isMC = False`）启用诊断写出器时，于 L402 无条件解引用空 `simData` 指针直接段错误（在 `MR B0` 与独立 `MR A` 中均已通过 `R3` Layer-1 安全守卫提前闭环）。
3. **`faser_ntuple_maker.py:372–383` 缺失 IFT 合并集合接线**：`!529`（同 `master` `43dc6000`）对 `--useIFT --CKFTrackType merge` 仍使用默认 `MergeTrackCfg` 并读取 3-station `CKFTrackCollectionMergeWithoutIFT`（实测 `Track_InStation0 > 0` 为 **`0/3,318`（`0.0%`）**，而 `B0_prereq`/`B4` 为 `3,258/3,335 = 97.7%`、`B5` 为 `3,252/3,315 = 98.1%`、`B1_ift` 为 `3,191/3,251 = 98.15%`）。

### 2.3 `P1-3` 旋转读出修正与 `B5 vs B1_ift` 同 IFT 集合实证对照（Phase F-v4 `310/310` 分片冻结结果）

- **`P1-3` 读出坐标系修正闭环（`phase_f_v4_b1ift`）**：
  - Round-3 复审指出 Round-2 `phase_f_v3_b1ift` 因 `validation/b1-ift-control` (`5d9e2b4d`) 将缺失的 `ActsGeometryRotation` 默认设为 `False`，使原生 `faser_ntuple_maker.py` 返回 0 并绕过了 `--inject-b1-rot` shim，导致 `B1_ift` 7 个分片将旋转后的 xAOD 按未旋转坐标读出（`6,205` 条 `fwd`/`bwd` 满足 `(x,y,z) -> (z,y,-x)`，`merge` 中 `1,866/3,251` 全部 7 个外推面落入 `999999` 哨兵）。
  - Round-3 修复工作流并重跑 **`phase_f_v4_b1ift`** 全部 7 个分片（6 个 4-st MC 分片 + 1 个 Run 015849 实数据分片），显式记录 **`ntup_readout_mode = "inject_b1_rot"`** 与 **`ntup_readout_acts_rotation = true`**，经 [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json) `b1_ift_frame_and_b1_agreement` 全量核验通过：
    1. **全部 7/7 分片通过束流轴与外推帧一致性门禁**（`all_frame_sanity_pass = true`）：全部方向 `fwd`/`bwd`/`merge`（含实数据 `p5_data_015849_4st` `71` fwd + `76` merge）均满足 **`frac_all_extrap_sentinel = 0.0`**，`median |z0| ≈ 1890 mm`，MC 径迹 `frac_rmax_lt_95 = 70.5%–82.2%`；
    2. **与 `B1`（已注入旋转 flag）逐条精确一致**：在 6 个 4-st MC 分片的共同方向上，**`B1_ift == B1` 严格 `0.0`** —— `fwd` **`3,149`** 条与 `bwd` **`3,040`** 条共同匹配径迹全部满足 `n_gained = 0`, `n_lost = 0`, `max_abs_dx0_mm = 0.0`, `max_abs_dy0_mm = 0.0`, `max_abs_dz0_mm = 0.0`, `max_abs_rel_dp = 0.0`, `max_abs_extrap_mm = 0.0`, `n_extrap_mask_diffs = 0`（`all_b1_common_agree_1e12 = true`）。
- **统一 GeoModel 坐标下的纯净同容器对照**：在修正读出后的 `B1_ift` 上，**`B1_ift vs B1`** 验证了 `fwd`/`bwd` 全字段 `0.0` 一致、而 `merge` 仅因切换至真 4-st IFT 容器就带来 `q_imp/deg = 160/19`（`n=3,186`, $p = 5.75\times 10^{-29}$）与效率 `96.305% → 94.124%`（`+20/-82`, $p = 4.29\times 10^{-10}$），且全部 7 个外推面掩码无差（`n_extrap_mask_diffs = 0`）。在此纯净同容器、同坐标系基线上，**`B5 vs B1_ift`** 给出 `MR A` 叠加于 `!529` 之上的精确单因素净增益：

| 4-station 对比组（`4,000` 事例，`2,842` fiducial truth） | 方向 | Fiducial 效率（Test vs Ref） | Fiducial 新增 / 丢失（双侧 McNemar $p$） | 电荷改善 / 恶化（共同键数，双侧 $p$） | 电荷错判率 `qmis`（Test vs Ref） | 左尾 `<0.5`（Test vs Ref） | 外推掩码差 |
| --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`B5 vs B1_ift`**（**同 IFT 容器 + 旋转读出**：`MR A` 增量 vs `!529`） | `fwd` | **`94.652%`** vs `92.365%` (`2690` vs `2625`) | **`+77 / -12`** ($9.04\times 10^{-13}$) | **`21 / 2`** (`n=3110`, $6.60\times 10^{-5}$) | `0.372%` vs `0.921%` | **`0.838%`** vs `2.509%` | `0` |
| **`B5 vs B1_ift`**（**同 IFT 容器 + 旋转读出**：`MR A` 增量 vs `!529`） | `bwd` | **`94.652%`** vs `90.183%` (`2690` vs `2563`) | **`+134 / -7`** ($1.43\times 10^{-31}$) | **`14 / 3`** (`n=3020`, $1.27\times 10^{-2}$) | `0.499%` vs `0.724%` | **`0.842%`** vs `1.974%` | `0` |
| **`B5 vs B1_ift`**（**同 IFT 容器 + 旋转读出**：`MR A` 增量 vs `!529`） | `merge` | **`95.989%`** vs `94.124%` (`2728` vs `2675`) | **`+62 / -9`** ($7.34\times 10^{-11}$) | **`19 / 2`** (`n=3200`, $2.21\times 10^{-4}$) | **`0.303%`** vs `0.773%` | **`0.819%`** vs `1.638%` | `0` |
| `B1_ift vs B1`（纯 IFT 容器切换，读出同帧） | `fwd`/`bwd` | `92.365%` / `90.183%`（严格相等） | `+0 / -0` ($1.00$) | `0 / 0` (`3149` / `3040`) | `0.921%` / `0.724%` | `2.509%` / `1.974%` | `0`（全 `0.0`） |
| `B1_ift vs B1`（纯 IFT 容器切换，读出同帧） | `merge` | `94.124%` vs `96.305%` (`2675` vs `2737`) | `+20 / -82` ($4.29\times 10^{-10}$) | `160 / 19` (`n=3186`, $5.75\times 10^{-29}$) | `0.773%` vs `4.958%` | `1.638%` vs `9.946%` | `0` |
| `B5 vs B1`（历史对照：含容器切换 + `MR A`） | `merge` | `95.989%` vs `96.305%` (`2728` vs `2737`) | `+22 / -31` ($0.272$) | `161 / 6` (`n=3244`, $3.05\times 10^{-40}$) | `0.303%` vs `4.958%` | `0.819%` vs `9.946%` | `0` |
| **`B5 vs B4`**（同 IFT 容器：`BASE_A` ON vs OFF） | `fwd` | **`94.652%`** vs `90.183%` (`2690` vs `2563`) | **`+150 / -23`** ($4.92\times 10^{-24}$) | **`29 / 3`** (`n=3059`, $2.56\times 10^{-6}$) | `0.372%` vs `1.319%` | `0.838%` vs `2.445%` | `0` |
| **`B5 vs B4`**（同 IFT 容器：`BASE_A` ON vs OFF） | `merge` | `95.989%` vs `95.883%` (`2728` vs `2725`) | `+22 / -19` ($0.755$) | **`24 / 3`** (`n=3263`, $4.92\times 10^{-5}$) | `0.303%` vs `1.058%` | `0.819%` vs `1.843%` | `0` |
| `B0_prereq vs B0`（纯 `MR B0` IFT 集合切换，OFF） | `merge` | `95.883%` vs `96.446%` (`2725` vs `2741`) | `+19 / -35` ($0.0402$) | **`81 / 25`** (`n=3257`, $4.48\times 10^{-8}$) | `1.028%` vs `2.764%` | `1.874%` vs `4.718%` | `0` |

**结论**：在修正 `B1_ift` 旋转读出坐标系并排除 IFT 容器切换混淆因素后，`MR A`（`B5`）相对同容器同坐标系的 `!529`（`B1_ift`）在 4-station `fwd` / `bwd` / `merge` 三条支路均实现高度显著的效率提升（`+2.29 / +4.47 / +1.87 pp`, $p \le 9\times 10^{-11}$）、电荷错判率显著下降（`21/2`, `14/3`, `19/2`）、左尾压缩（`2.51%→0.84%`, `1.97%→0.84%`, `1.64%→0.82%`）且坐标/角度/外推均在统一 GeoModel 帧下闭合（`0` 外推掩码差、`frac_all_extrap_sentinel = 0.0`）。同时，如实披露 `B0_prereq vs B0` 的 `-16`（`19` 增 / `35` 失）由 4-st IFT 物理取舍（`28/35` 软 $\mu$ 跨越 1.9 m IFT–St1 间隙）与上游既有 `MergeTracksAlg` 排序阴影缺陷（`7/35`）共同导致（详见 [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md) `BUG-UP2`）。

---

## 3. Remediation v3 五大架构收敛决策（Round-3 Finalized `#488`）

在 Stage 19 四项架构锁定与 Round 2 `R1`–`R10` / `§4` 加固的基础上，Round 3 完成了 `P1-1`–`P1-4`、`§2`、`P2-1`、`P2-2` 与 `P3` 全部闭环，并在 `validation/fullstack-v3`（`e92eed79`, `27/27` CTest）、`13/13` 构建（`289/289` CTest）与 Phase F-v4（`310/310` 分片）上端到端验证：

### 3.1 Option II 持久化 + `R2` 显式基底转换与 `P2-2` 协方差测试精确边界

- **问题深化（`R2`）**：`stage21_forensics.md` 实测证明 Athena `Trk::CurvilinearUVT(+z_F)` 基底为 `(-y_F, +x_F, +z_F)`，而持久化 `Trk::Track` 携带的 Option II 协方差来自真实硅晶圆面（`±20 mrad` 围绕 `(+y_F, -x_F, +z_F)`）或 CKF 目标面（`(+y_F, +x_F, -z_F)`）。
- **闭环与 `P2-2` 精确实测口径**：
  1. `ActsInterop/CurvilinearCovarianceTransforms.h:248` 新增显式 **`persistedSurfaceLocalToAthenaCurvilinearCovariance`**；
  2. `IFaserActsExtrapolationTool.h:52,143` 为 `GeoModelExtrapolationState` 增加可选 **`covarianceSurfaceTransform`**（非虚 inline，严格维持 **`v1.0` ABI** 零虚槽变化）；
  3. `PointOfClosestApproachSearchTool.{h,cxx}` 新增 **`UseOriginSurfaceBasis`**（默认 `false` 保持历史 `master` 兼容性，开启时按原硅晶圆基底精确转换），并配套 `TrkTrackCovarianceTestAlg`、`PocaAndCovarianceBasis_test.cxx` 与 `test_trk_covariance_storegate_roundtrip.py`；
  4. **`P2-2` 准确测试边界**：`TrkTrackCovarianceTestAlg.cxx:454–525` 与 `test_trk_covariance_storegate_roundtrip.py` 对同一 xAOD 的 OFF 与 ON 读出在通过 SPD 检查且成功外推至 GeoModel `z = -500 mm` 的有效行间逐项比较 `5×5` 与 `2×2` 协方差（归档 `reco_off` 与 `reco_on` 各 3 条，`max |a-b|/max(1,|a|,|b|) = 9.021e-16` / `1.776e-15`），**不宣称其为写前 vs 写后绝对位置/动量误差测试**；常规 ntuple 25/25 往返细分为 **10 组 MC POCA + 15 组实数据仅外推**，`cov_status = "not_in_ntuple"`。
  5. `MR B1`（`9fdbf53c`）`KalmanFitterTool.cxx:1020` 新增 **`buildDirectTrkRefitSourceParameters`**，在直接 `Trk::Track*` refit 路径自动识别倾斜硅晶圆态并执行精确基底对齐。

### 3.2 Option 2B-Slim 材料守卫加固（`R4` + `P1-2` 统一精确 GID 横向中心检验）与 `MR C2` 几何近似边界

- **`R4` + `P1-2` 精确 GID 横向中心漏洞闭环**：
  - Round-3 独立复审 `P1-2` 发现前版 `TransformingJsonMaterialDecorator.h` 精确 GID 分支跳过了材料图横向中心检验（将 `vol=25|lay=2|apr=1` 的 `binUtility.transform.translation[0]` 平移 `+250 mm` 后仍以 `12/12` 初始化成功，而同点查表 `t/X0` 从 `0.0261599` 飙升至 `6.11963`）。
  - `MR A C7`（`1991336e`）在 `TransformingJsonMaterialDecorator.h` 中将精确 GID 与 fallback 硅面路径统一至 **`isValidCenteredSiliconMeta`** 校验：强制要求有限位置、**`|x|, |y| <= 1.0 mm`**、**`|dz| <= 5.0 mm`**、**`!hasPolarBinning`**、**`PlaneSurface`**，且缺少 binned 元数据时仅显式接受 **`HomogeneousSurfaceMaterial`**（拒绝 `ProtoSurfaceMaterial` 与缺失元数据）；同时保留对 `sensitive != 0` 主动硅晶圆的硬拦截（`wafer_attached_count = 0`）、被动面 `Disc == hasPolarBinning` + 3D `<= 10.0 mm` 校验及重复 GID 抛异常。
  - `FaserActsTrackingGeometrySvc.cxx:154–234` 强制逐站审计主动硅面 `approach == 1`（全部 slab 有限非负且 `positiveBins > 0`，否则 `ATH_MSG_FATAL`）。
  - `MR C1`（`8c44ff7f`）`validate_or_rotate_material_map.py` 同步拦截零厚度主动硅面、缺失平面、重复 GID、非正 `Ar`/`Z`、非零 `sensitive != 0` 与横向偏移 `> 1.0 mm`。
  - **冻结实证**：`FaserActsFrameTransforms_test.cxx` **`Case N1..N5`** 与 `FaserActsGeometryBoundary_test.py` **`R4 neg3`** 纳入 `mra_v2` `16/16` CTest；[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json) 与 [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt) §3 实证 `+250.0 mm` x-偏移地图在 live `mra_v2` (`3407af97`) 下返回 `rc=1`（`ERROR ... is undecorated` + `FATAL ... valid positive 11/12`），在 `mrc1_mapping` (`8c44ff7f`) 下返回 `rc=1`（`exceeds transverse centering tolerance (1.0 mm)`）；[material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv) 正例保持 **18/18 PASS**。
- **`MR C2` 几何近似边界（`§4`）**：`FaserActsLayerBuilder.cxx:59–104` 的 `splitCoincidentScintChildren` 将重合被动闪烁体沿 `z` 均分以消除 200 处层重叠，属于**几何近似**；在据此宣称与原生几何物理等价之前，仍须完成独立的 Geantino 路径积分 / 集成 $X_0$ 验证。

### 3.3 `R5` OFF/ON 回旋保护、`P1-4` 对齐材料图 4,500 事例 `0.0` 证明、`§2` 尾部与 `P2-1` `MR D` 精确口径

- **`R5`（`MR A C8` `f2d32cb3`）**：`FaserActsExtrapolationTool.cxx` `evaluateLoopProtection` 在 **OFF 模式严格采用 `Acts::VectorHelpers::perp(mom)` 快速路径**（与 `master` 逐位一致），在 **ON 模式采用物理帧不变 `|p x bHat|`**。
- **`P1-4` 对齐材料图 4,500 事例 `0.0` 证明（`phase_f_v4_aligned_mat`）**：
  - 从 CVMFS `material-maps-alma9.json` 仅移除 4 个错位全零被动条目 `vol=4,7,8,10` 生成 `material-maps-alma9-no4passive.json`，以 `MR B0` (`432aae34`) 重跑全部 7 个 `FASERNU-04` 4-station 分片（`4,000` 4-st MC + `500` Run 015849 实数据 = **4,500 事例**）形成 `B0_prereq_aligned_mat`。
  - **`B4 vs B0_prereq_aligned_mat`** 全 4 组通过严格零漂移门禁（`all_strict_zero_drift_pass = true`）：`mc_4st_muons` (`3,108`)、`mc_4st_muons_bwd` (`3,219`)、`mc_4st_muons_merge` (`3,309`)、`real_data_fasernu04` (`69` fwd / `77` merge) 全部 **`n_gained = 0, n_lost = 0, n_charge_flips = 0, common_max_abs_rel_dp = 0.0, max_abs_dx0/dy0/dz0 = 0.0, n_extrap_mask_diffs = 0, poca_drifted = 0`**，外推机器精度差 `<= 1.14e-13 mm`（MC）。此结果 100% 实证 `B4 vs B0_prereq` 在 4-st OFF 上的全部差异均仅源于 `R4` 剔除 4 个错位全零被动面。
  - 同时如实披露 `B4 vs B0_prereq` 4-st 默认材料对比的 **`§2` 尾部统计**（4,000 事例，3 方向共享输入不可相加）：`fwd` `3,108` 共同、`0/1` 得失、`>1%/>10%` = `6/4`、电荷改善/恶化 `0/0`、`st0==0` 变 `0/259`；`bwd` `3,219` 共同、`0/0`、`>1%/>10%` = `10/5`、电荷 `1/1`、`st0==0` 变 `3/160`；`merge` `3,309` 共同、`0/0`、`>1%/>10%` = `9/5`、电荷 `0/1`、`st0==0` 变 `1/66`。
- **`P2-1` `MR D` 精确验证口径**：`B8_def vs B7` 全部 `1,880` 个 NPZ 数组、**`3,250,073` 个元素逐字节一致（`0` 差异）**；`B8_smooth vs B8_def` 与 `B8 vs B8_tancov` 在全部起始运动学（`x0/y0/z0/p0/charge`）、POCA 与 `110,875` overlay 上严格 `0.0`，但 `IsolateCandidateSmoothing` 分别改变 **`1` 条 `bwd_trk_rmax`（`0.01073 mm`）**与 **`3` 条 `rmax` 元数据（`<= 0.585 mm`）**（均未跨越 `95 mm` 门槛）。

### 3.4 `P1-1` Layer 1 彻底独立安全（`MR B0` `432aae34` 与独立 `MR A` `3407af97` 互不依赖）

- **`P1-1` 独立 `MR A` 闭环**：Round-3 复审发现前版独立 `MR A` (`e6134c62`) 仅包含 `CreateTrkTrackTool` `<5`-hit `nDoF` 钳位，缺少 `NtupleDumperAlg.cxx` R1 修复与低命中测试。Round-3 在 `MR A`（`C8=f2d32cb3`, `C10=3407af97`）中合入与 `MR B0` **逐字节一致的 R1 `NtupleDumperAlg.cxx` 修复 + `NtupleDumperLowHitTestProducerAlg` + `test_low_hit_purity_and_branch_sync.py`**，并在 `PhysicsAnalysis/NtupleDumper/CMakeLists.txt` 中加入 **`if(NOT TARGET NtupleDumperTestComponents)`** 守卫：
  - 独立 `MR A`（`3407af97`）直接通过 **`16/16` CTest** 与 [r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json) 实测（`110038_e780` bwd cand 2 `0.75`、`100047_e1712` bwd `1/3`、`fwd` `0==0`，OFF/ON 全部 `59` `Track_*` + `43` `t_*` 向量分支 `0` 错位）；
  - 与冻结 `MR B0`（`432aae34`）`git merge-tree` **`0` 冲突**合为 `BASE_A`（`739978fe`, tree `895e37f124c5`, `17/17` CTest）—— **`MR B0` 与 `MR A` 现已完全独立，可按任意顺序单独审阅与合入！**
- **`R3` / `R6` / `§4`**：`R3` 最小写出器安全守卫在 `MR B0` 与 `MR A` 双端同步（`test_writer_layer1_safety.py`）；`R6` 默认 `NtupleFrameRoundtripPOCA_test` 零 `/eos` 依赖（`--hits-pair 0,12`），`FASER_ENABLE_EOS_TESTS=OFF`；`§4` `faser_ntuple_maker.py:160,225` `f`-prefix 与 `CKF2` `iseed` 归属 `MR B0`。

### 3.5 `MR B0` + 3 层零冲突 DAG 与 `validation/fullstack-v3` 整栈闭环

- Layer 1：`MR B0`（`432aae34`, `9/9` CTest）与**独立 `MR A`**（`3407af97`, `16/16` CTest）零冲突合为 `BASE_A`（`739978fe`, `17/17` CTest）。
- Layer 2：线性修复栈 `MR B3`（`77782ba2`, `21/21`）→ `MR B2`（`d2f268ae`, `22/22`）→ `MR B1`（`9fdbf53c`, `23/23`）→ `MR D`（`172700e9`, `24/24`）与正交 `MR C1`（`8c44ff7f`, `20/20`）、`MR C2`（`29849731`, `17/17`）全部 `0` 冲突。
- **全栈集成**：三方章鱼合并 `validation/fullstack-v3`（`e92eed79`, tree `ea5eb3d30545`, `124` 文件, `+18,378/-3,402`, `0` 二进制）独立构建并通过 **`27/27` CTest**（全 `13/13` 构建合计 **`289/289` CTest PASS**）。

---

## 4. `!529` / `!533` 采纳 vs 增量修复 vs 废弃总对照

| 策略类别 | 精确内容 | 对应分支 / Commit |
| --- | --- | --- |
| **原样采纳 `!529`/`!533` 前缀** | 保留 `4af9b1df..da076044` 全部 6 个线性提交与 Saimeng/Pawan/Andrea 署名；全面沿用 `transformation()`、`beamAxis()`、无状态 `AlignmentStore`、显式传参 `DetectorElement`、`--rotateACTS`、`TrackingGeometry.ActsGeometryRotation`（默认 `False`） | `MR A` `0001..0006` (`43dc6000..da076044`) |
| **Layer 1 零冲突前置安全与 CLI（独立可先合）** | `R1`（`CreateTrkTrackTool` `<5`-hit `nDoF` + `NtupleDumperAlg` `nSctMeasurements`/分支同步/纯度/除零保护 + 低命中 CTest）、`R3`（3 个诊断 writer 最小安全守卫 + `test_writer_layer1_safety.py`）、`§4`（`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护、实数据 `DoOverflowFilter`、4-st `merge`）、`faser_reco.py:211`、`Measurement.h` UB、`OverlayRDO`/`SelectRDO`、`FASER-TB01` 守卫、`KalmanFitterTool` 判空、`CKF2` `iseed`/互斥 refit 计数器 | **`MR B0`** (`432aae34`, `9/9` CTest) |
| **叠加于 `!529` 之上的旋转增量（完全独立于 B0）** | 正式注册 `ActsGeometryRotation` 并删 `ActsGeometryConfig:23` `RuntimeError`；`FASERMagneticFieldWrapper` `.linear()`/梯度/null；`R4` + **`P1-2`** 统一 `isValidCenteredSiliconMeta`（`|x|,|y|<=1 mm`, `|dz|<=5 mm`, `!hasPolarBinning`, `PlaneSurface`, 显式 `HomogeneousSurfaceMaterial`, `Case N1..N5`, `R4 neg3` + 硬阻断主动硅片、被动 `Disc==hasPolarBinning` + 3D `<=10 mm`、重复 GID 抛异常、有限 `>=0` & `positiveBins>0` `ATH_MSG_FATAL`）；Option 4C/4B ABI + 9 工具守卫；Option II + `R2`（`persistedSurfaceLocalToAthenaCurvilinearCovariance`、可选 `covarianceSurfaceTransform`、POCA `UseOriginSurfaceBasis` 默认 `false`、StoreGate 协方差 CTest）；`R5`（OFF `perp(mom)` vs ON `|p x bHat|`）；**`P1-1`** 完整 R1 修复与低命中 CTest（`if(NOT TARGET NtupleDumperTestComponents)` 0 冲突兼容 B0）+ `R3` Layer-1 守卫；`R6` 无 `/eos` POCA CTest + `FASER_ENABLE_EOS_TESTS=OFF`；旋转赤道 `covPhi=8.41e-6` | **`MR A`** `C7..C10` (`1991336e`, `f2d32cb3`, `79fa5866`, `3407af97`, `16/16` CTest) |
| **Layer 2 线性解耦修复与可选特性** | Writers 完整修复与 `TruthPDGHelpers`（`MR B3` `77782ba2`, `21/21`）→ Seeding MT/回退/$O(N^2)$/`CKF2` `<=12` 剪枝（`MR B2` `d2f268ae`, `22/22`）→ Fitter/Outlier + `R2` 直接 `Trk` refit `buildDirectTrkRefitSourceParameters` + 旋转门控默认先验/输运（`MR B1` `9fdbf53c`, `23/23`）→ 全默认 OFF 调优与 `LDLT` SPD 隔离平滑（`MR D` `172700e9`, `24/24`，经 `B8_def`/`B8_tan`/`B8_tancov`/`B8_smooth` 与 `P2-1` 精确口径实证） | `77782ba2` → `d2f268ae` → `9fdbf53c` → `172700e9` |
| **Layer 2 正交材料工具链与被动几何** | 材料映射/导出管线、行主序规范化与 `R4` + `P1-2` 加固校验 CLI（`MR C1` `8c44ff7f`, `20/20`）；被动层 0 重叠（`FaserActsLayerBuilder.cxx:59–104` 几何近似待 Geantino 积分验证）、Veto Y、St0 `approach==1` 原位保真与 `shared_ptr`（`MR C2` `2984973136411211af630ec684d7501079f345b9`, `17/17`） | `8c44ff7f`、`29849731` |
| **明确剔除 / 归档 / 独立后续** | `2.27 MB` `.json.gz`、`RotatedMaterialMap.py`、`FaserActsFrameTransforms.h`、`FaserActsTrackTransport.h`、`FaserJsonMaterialDecorator.{h,cxx}`、`FaserActsAlignmentStore.{h,cxx}`、`FaserNominalAlignmentCondAlg.cxx`、`TrackingPreset`、`LegacyRotatedTrackInput`、`NtupleTrackIndexing`、`ExternalInterfaceConsumer_test.cxx` 等（`14 REMOVED` + `6 ARCHIVED`）；上游既有 `SegmentFitAlg`（F1）与 `MergeTracksAlg`（F2，含 `R9` `7/35` 排序阴影缺陷）单列不混入 | `REMOVED` (14) / `ARCHIVED` (6) / `Follow-up F1, F2` |
