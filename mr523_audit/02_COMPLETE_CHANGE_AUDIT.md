# MR !523 全量变更审计与映射台账（`02_COMPLETE_CHANGE_AUDIT.md`）

- **审计日期**：2026-12-31（Remediation v3 / Round-3 Finalized `#488`；完成 Round 2 `R1`–`R10` + `§4` 与 Round 3 `P1-1`–`P1-4` + `§2` + `P2-1`/`P2-2`/`P3` 全部整改、独立 `MR A` 彻底解耦 `MR B0`、`13/13` 零冲突合并矩阵、`13/13` 构建 **`289/289`** CTest、`validation/fullstack-v3` `e92eed79` `27/27` CTest 与 Phase F-v4 **`310/310`** 分片闭环）
- **审计基准仓库（只读）**：`/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`
- **冻结权威依据**：
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)（全部 Round-3 `#488` 最终分支精确 `git diff --numstat`、`0` 二进制与 14 项补丁核验）
  - [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)（`12/12` 两两含 `b1_ift` 纯合并父提交 `ef44023d x A` + `1/1` 全栈 `ea5eb3d30545` = `13/13` 零冲突 `git merge-tree` 证明）
  - [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md)（第三轮独立复审 `P1-1`–`P1-4`、`§2`、`P2-1`/`P2-2`/`P3`）与 [stage20 independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage20_mr523_review/20261230_7118741/independent_review.md)（第二轮 `R1`–`R10` & `§4`）
  - [stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)（`R1`/`R2`/`R6`/`R9`/`§4` 源码与单事例回放取证）
  - [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)、[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)、[material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)、[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)、[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)

---

## 1. 基线、最终 8-MR 零冲突栈与全量文件闭合总览

### 1.1 历史对照基线与最终 Round-3 `#488` 冻结提交（13/13 构建、`289/289` CTest 通过）

| 代号 / MR | 分支名 | 基底 | 精确 Commit SHA | 规模（Files / Diffstat / CTests） | 说明 |
| --- | --- | :-: | --- | --- | --- |
| 旋转前祖先 | — | — | `9efc808c` | — | `!521` 父提交（2026-11-26） |
| 官方 `master` | `official/master` | — | `43dc6000bddc02c05a5526e468edddfbd5855d93` | **`41/41` CTests PASS** | 已合入 `!530`、`!531`、`!532` |
| 上游 Draft `!529` | `geometryRotation-beforeXingMerge` | `43dc6000` | `da076044d19beab5d42c056c2e353efb0aeaf0a4` | 6 commits, `33f, +1,012/-393`, 0 bin, **`42/42` CTests PASS** | 含 `!533` 并线性 rebase 至 `43dc6000` |
| 远端已推 `!523` | `feat/georotation-tracking-mr` | `841f0218` | `ebadaa491aa556e1f6a3575bc3165ccec02f46d1` | 11 commits, `55f, +4,416/-1,633`, 1 bin (`2.27 MB`) | GitLab 远端 `!523`（含 `!530` 冲突） |
| 本地全量 `!523` | `backup/original-mr523` | `dbe925de` | `92edaf0df6653501af30bdbe9a5e997237254914` | 26 commits, `104f, +19,862/-2,892`, 1 bin (`2.27 MB`) | 原始全量研究/修复分支 |
| **MR B0** | `review/prereq-cli-safety` | `43dc6000` | `432aae3481524a42a7e37c294d0bd63f048c676e` | 1 commit, `25f, +1,624/-223`, 0 bin, **`9/9` CTests PASS** | Layer 1 独立前置安全与 CLI：含 **`R1`**（`<5`-hit `nDoF` + `NtupleDumperAlg` 同步/纯度/除零 + 低命中 CTest）、**`R3`**（3 个 writer 最小 Layer-1 守卫）、**`§4`**（`faser_ntuple_maker.py:160,225` `f`-prefix 与空目录保护、实数据/4-st `merge` CLI）及 `CKF2` `iseed`/4 项互斥计数器 |
| **MR A** | `review/geometry-rotation-core` | `43dc6000` *(prefix `da076044`)* | `3407af97d62d127fe8d897c79caa6b3380967989` (`C7` `1991336e`, `C8` `f2d32cb3`, `C9` `79fa5866`, `C10` `3407af97`) | 10 commits (`73f, +7,780/-950` vs `master`; `69f, +7,189/-978` vs `!529`; 生产 `C7..C9` `49f, +2,373/-937`), 0 bin, **`16/16` CTests PASS** | Layer 1 核心旋转（**完全独立于 `MR B0`！**）：Option II + **`P1-1`** 原生逐字节一致 R1 修复与低命中 CTest（`if(NOT TARGET NtupleDumperTestComponents)` 守卫）+ **`P1-2`** 统一 `isValidCenteredSiliconMeta`（`Case N1..N5`, `R4 neg3`）+ `R2`/`R3`/`R4`/`R5`/`R6` 全闭环、Option 4C/4B ABI、9 工具守卫与无 `/eos` POCA CTest |
| **BASE_A** | `integration/base-a` | `432aae34 + 3407af97` | `739978feaeba60314260b2312bed75837b5d022d` *(tree `895e37f124c5`)* | 12 commits (`78f, +8,176/-1,024` vs `master`), 0 conflicts, **`17/17` CTests PASS** | Layer 2 统一零冲突公共基底（`MR B0` 与 `MR A` 可按任意顺序独立合入） |
| **`b1_ift` 对照** | `validation/b1-ift-control` | `ef44023d` (`B0 + !529`) | `5d9e2b4dc6cb2abad310f406853f7fcb442cf8fc` | 2-file control guard over pure-merge parent `ef44023d`, **`10/10` CTests PASS** | `R9`/`P1-3` 同 IFT 容器 `!529` 对照（`13/13` 零冲突矩阵使用纯合并父提交 `ef44023d`；`5d9e2b4d` 仅验证用，不作合入 MR） |
| **MR B3** | `review/tracking-bugfix-writers` | `739978fe` | `77782ba2402dd8b4ed7531bbeeee4ee7c69df19f` | 1 commit, `21f, +3,433/-1,807`, 0 bin, **`21/21` CTests PASS** | Layer 2 全部 4 个诊断 writers 与 `TruthPDGHelpers` 完整修复 |
| **MR B2** | `review/tracking-bugfix-seeding` | `77782ba2` | `d2f268ae3adfa93be6bea002e34bb304207e3ff5` | 1 commit, `10f, +1,493/-445`, 0 bin, **`22/22` CTests PASS** | Layer 2 Seeding MT/回退/$O(N^2)$ 与 `CKF2` `MinNumberMeasurements` `<= 12` 嵌合鬼径迹剪枝 |
| **MR B1** | `review/tracking-bugfix-fitter` (`validation/mra-plus-mrb`) | `d2f268ae` | `9fdbf53c44f085910de0cb3acd255200b4c3098f` | 1 commit, `14f, +2,252/-189`（累积 `BASE_A+B`: `101f, +14,907/-3,018`）, 0 bin, **`23/23` CTests PASS** | Layer 2 Fitter/Outlier、`R2` 倾斜晶圆直接 `Trk` refit `buildDirectTrkRefitSourceParameters` 与旋转门控默认策略 |
| **MR D** | `review/optional-features` | `9fdbf53c` | `172700e93edea52f39222eed390edf2c25c73556` (`D1` `6b463e1c`, `D2` `172700e9`) | 2 commits, `11f, +771/-10`（累积 `BASE_A+B+D`: `103f, +15,667/-3,017`）, 0 bin, **`24/24` CTests PASS** | Layer 2 全默认 OFF 可选调优与 `Eigen::LDLT` SPD 隔离平滑（`P2-1`：`B8_def vs B7` `0/3,250,073` 逐字节一致；`B8_smooth` 仅影响 `1–3` 条 `rmax <= 0.585 mm` 元数据，起止运动学/POCA/overlay 严格 `0.0`） |
| **MR C1** | `review/material-map-mapping` | `739978fe` | `8c44ff7f56b68eaeca2c7568c8ebfc7f83c65c56` | 1 commit, `21f, +2,332/-350`, 0 bin, **`20/20` CTests PASS** | Layer 2 正交：材料映射/导出管线、row-major 规范化与 `R4`/`P1-2` 加固校验 CLI |
| **MR C2** | `review/material-map-geometry` | `739978fe` | `2984973136411211af630ec684d7501079f345b9` | 1 commit, `8f, +422/-78`, 0 bin, **`17/17` CTests PASS** | Layer 2 正交：被动层 0 重叠（`FaserActsLayerBuilder.cxx:59–104` 沿 `z` 均分几何近似待 Geantino 积分验证）、St0 `approach==1` 原位保真与 `shared_ptr` |
| **FULL_STACK** | `validation/fullstack-v3` | `172700e9 + 8c44ff7f + 29849731` | `e92eed79802739dc2231bc83732edd0a9633b1fd` *(tree `ea5eb3d30545`)* | 20 commits, `124f, +18,378/-3,402`, 0 bin, **`27/27` CTests PASS** | 完整 8-MR 零冲突三方章鱼合并与独立构建验证（全 13 构建合计 **`289/289` CTest PASS**） |

### 1.2 全量文件集合闭合核验（104 原 `!523` + 40 Remediation 新增/首改 + 2 `!529` 回退 + 3 后续 F1/F2）

直接经 `git diff --name-only` 在 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest` 逐集合核对：
- **原本地 `!523`（`dbe925de..92edaf0d`）= 104 文件**（全部 55 个远端已推文件 `841f0218..ebadaa49` 为其严格子集，`55 \ 104 = 0`）：
  - **进入最终全栈合并树 `43dc6000..e92eed79`**：**84 文件**（恢复 `FaserActsVertexing/CMakeLists.txt` 以注册 `R2` StoreGate/POCA 原生 C++ 测试）。
  - **显式 `REMOVED`（14 文件）或 `ARCHIVED`（6 文件）**：**20 文件**（`104 - 84 = 20`，全部逐项列出处置依据，0 静默丢弃）。
- **Remediation v3 最终全栈（`43dc6000..e92eed79`, tree `ea5eb3d30545`）= 124 独立文件**：
  - 其中 **84 文件** 来自原 `!523` 104 文件集合；
  - **40 文件** 为 Remediation v2/v3 新增或首次修改（含 `R1`/`R2`/`R3` 测试与测试组件文件，见 §2.5）。
- **仅在 `!529` 存在且在 `MR A C7` 回退至 `43dc6000`（相对 `master` 0 diff）**：**2 文件**（`TruthBasedInitialParameterTool.{h,cxx}`）。
- **上游既有独立缺陷（刻意不混入本批 8-MR）**：**3 文件**（`SegmentFitAlg.{h,cxx}` 归 `Follow-up F1`；`MergeTracksAlg.cxx` 归 `Follow-up F2`）。
- **总台账覆盖**：`104 + 40 + 2 + 3 = 149` 条文件记录，**100% 与 Git 树 `ea5eb3d30545` 闭合**。

### 1.3 原 `!523` 104 文件与 Remediation 新增 40 文件最终归属统计

| 最终去向 | 最终分支内涉及总文件数 | Remediation 新增/首改（40 文件） | 说明 |
| --- | :-: | :-: | --- |
| **MR B0** (`432aae34`) | 25 | +6 *(与独立 `MR A` 共享 `test_writer_layer1_safety.py` 及 `P1-1` `NtupleDumper` 低命中测试 4 文件，0 冲突合并)* | `R1`（`CreateTrkTrackTool` + `NtupleDumperAlg` + 4 个低命中/分支同步测试文件）、`R3`（3 个 writer 最小守卫 + `test_writer_layer1_safety.py`）、`§4`（`faser_ntuple_maker.py:160,225` `f`-prefix）、CLI/lifetime/TB01/CKF2 `iseed` |
| **MR A** (`3407af97`) | 73 *(vs `master`)* | +23 *(含与 B0 逐字节同步的 `test_writer_layer1_safety.py` 及 `P1-1` `NtupleDumper` 低命中测试 4 文件)* | **完全独立于 `MR B0`**：Option II + **`P1-1`** 完整 R1 修复/低命中 CTest（`if(NOT TARGET NtupleDumperTestComponents)`）+ **`P1-2`** 统一 `isValidCenteredSiliconMeta`（`Case N1..N5`, `R4 neg3`）+ `R2`/`R3`/`R4`/`R5`/`R6` 全闭环、Option 4C/4B ABI、9 工具守卫、`TrkTrackCovarianceTestAlg`/`PocaAndCovarianceBasis_test`/`test_trk_covariance_storegate_roundtrip.py` |
| **MR B3** (`77782ba2`) | 21 | +4 | 全部 4 个诊断 writers 完整修复 + `TruthPDGHelpers`（`AtlasPID` + `Acts::findMass`）+ 4 个单测 |
| **MR B2** (`d2f268ae`) | 10 | +1 (`CircleFit.h`) | MT 去静态、`isValid` 后回退、$O(N^2)$ `Segment` 修复、`CKF2` `MinNumberMeasurements` `<= 12` 嵌合鬼径迹剪枝 |
| **MR B1** (`9fdbf53c`) | 14 | 0 | `R2` 倾斜晶圆直接 `Trk` refit `buildDirectTrkRefitSourceParameters`；复用 `m_transportPropagator`；旋转门控默认先验/输运 |
| **MR C1** (`8c44ff7f`) | 21 | +10 | 材料映射/导出管线、row-major 规范化、线程安全 writer、`R4` + `P1-2` 加固 `validate_or_rotate_material_map.py` |
| **MR C2** (`29849731`) | 8 | 0 | 被动层 0 重叠（几何近似待 Geantino 验证）、Veto Y、Station 0 `approach==1` 零偏移、`shared_ptr` |
| **MR D** (`172700e9`) | 11 | +1 (`CandidateSmoothingHelpers.h`) | 全默认 OFF：`UseLocalTangent`、`SeedBFieldTesla`、`anisotropicRotatedCovPhi`、`IsolateCandidateSmoothing` |
| **REMOVED** | — *(14 原文件)* | — | `2.27 MB` `.json.gz`、`RotatedMaterialMap.py`、`FaserActsFrameTransforms.h`、`FaserActsTrackTransport.h`、`FaserJsonMaterialDecorator.{h,cxx}`、`FaserActsAlignmentStore.{h,cxx}`、`FaserNominalAlignmentCondAlg.cxx`、`FaserActsConfigFlags.py`、`FaserActsKalmanFilter/src/TruthPDGHelpers.h`、`ExternalInterfaceConsumer_test.cxx`、`test_rotated_material_map.py`、`PointOfClosestApproachTransport_test.cxx` |
| **ARCHIVED** | — *(6 原文件)* | — | `NtupleDumperAlg.h`、`NtupleTrackIndexing.{h,_test.cxx}`、`FaserActsServices_test.py`、`test_alignment_derivatives_frame.py`、`test_config_flags_and_priors.py` |
| **全栈合计 (`e92eed79`)** | **124 独立文件** | **+40** | **原 104（84 留 + 14 REMOVED + 6 ARCHIVED）+ 40 新增 = 100% 闭合，0 二进制** |

---

## 2. 完整主审计表

> 阶段标记：`[P55]` = 仅在远端 `ebadaa49` 未再改；`[P55+Post]` = 远端已推且提交后继续修改；`[Post]` = 提交后新增/首改；`[!529]` = 与 Draft `!529` (`da076044`) 重叠；`[Rem-v2]` / `[Rem-v3]` = Remediation v2 / Round 2 (v3) 新增或首次修改文件。

### 2.1 Group 1：`FaserActsGeometry` & `FaserActsGeometryInterfaces`（44 个原 `!523` 文件）

| ID | File | Original problem | Remediation v3 final disposition | Primary Status | Target MR（精确分支 & Commit） |
| --- | --- | --- | --- | --- | --- |
| **G1-01** | `FaserActsGeometryInterfaces/IFaserActsTrackingGeometrySvc.h` `[P55+Post][!529]` | 缺运行期 `geometryRotation()`；`!529` 保持 v1.0 致 ABI 静默变更 | 沿用 `!529` 尾部虚槽 `[5]`，在 `MR A C7` 升级 `DeclareInterfaceID(..., 1, 1)` 并提供默认 `return false`（Option 4B） | `ALREADY_IMPLEMENTED` | **MR A** (`1991336e` C7) |
| **G1-02** | `FaserActsGeometry/FaserActsGeometryContext.h` `[P55+Post][!529]` | 缺统一 `Transform3` / `beamAxis()` | 完整沿用 `!529` 前缀的 `geometryRotation{false}`、`transformation()`、`beamAxis()` | `SUPERSEDED` | **MR A** (`!529` C1–C6) |
| **G1-03** | `FaserActsGeometry/FaserActsFrameTransforms.h` `[P55+Post]` | 481 行显式 `bool rotated` 封装与 `!529` 风格冲突 | **REMOVED**：核心通用 $SO(3)$ 雅可比、Option II `localPreserving` 与 `R2` `persistedSurfaceLocalToAthenaCurvilinearCovariance` 迁移至 `ActsInterop/CurvilinearCovarianceTransforms.h` | `REMOVED` | **REMOVED**（由 `MR A C8` 替代） |
| **G1-04** | `FaserActsGeometry/FaserActsTrackTransport.h` `[Post]` | 322 行手写 6×6 直线输运在磁场中不一致 | **REMOVED**：`MR B1` 改用 `KalmanFitterTool` 真空磁场 `m_transportPropagator` + `KalmanFitterHelpers.h` | `REMOVED` | **REMOVED**（由 `MR B1` 替代） |
| **G1-05** | `FaserActsGeometry/FASERMagneticFieldWrapper.h` `[P55+Post][!529]` | `!529` L69/96 对自由矢量 B 错用仿射 `*`、L98 双赋值笔误、缺 null/`allFinite()` | 在 `!529` 之上修复 `.linear() * B`、$R G R^T$ 梯度、删笔误并补空指针与 `allFinite()` 防护 | `PARTIALLY_IMPLEMENTED` | **MR A** (`1991336e` C7) |
| **G1-06** | `FaserActsGeometry/FaserActsDetectorElement.h` `[P55][!529]` | `!521` `static thread_local` 别名 UB | 原样沿用 `!529` 显式传参 `storeTransform(gas, geomodelToActs)` | `ALREADY_IMPLEMENTED` | **MR A** (`!529` C1–C6) |
| **G1-07** | `FaserActsGeometry/src/FaserActsDetectorElement.cxx` `[P55+Post][!529]` | 同 G1-06 | 原样沿用 `!529` `getDefaultTransformMutexed(geomodelToActs)` | `ALREADY_IMPLEMENTED` | **MR A** (`!529` C1–C6) |
| **G1-08** | `FaserActsGeometry/FaserActsAlignmentStore.h` `[P55]` | 加 `m_geometryRotation` 与 `!534`（Athena 25）冲突 | **REMOVED**：保持与 `master`/`!529` 一致，零冲突兼容 `!534` | `REMOVED` | **REMOVED** |
| **G1-09** | `FaserActsGeometry/src/FaserActsAlignmentStore.cxx` `[P55]` | 同 G1-08 | **REMOVED**：保持与 `master`/`!529` 一致 | `REMOVED` | **REMOVED** |
| **G1-10** | `FaserActsGeometry/src/FaserActsAlignmentCondAlg.cxx` `[P55][!529]` | 未设 `gctx->geometryRotation`；L132 `gctx.release()` 失败泄漏 | 沿用 `!529` 并在 `MR A C7` 改为 `ATH_CHECK(wch.record(range, std::move(gctx)))` | `ALREADY_IMPLEMENTED` | **MR A** (`1991336e` C7) |
| **G1-11** | `FaserActsGeometry/src/FaserNominalAlignmentCondAlg.cxx` `[P55][!529]` | `CMakeLists.txt:57` 笔误致该文件未编译（死代码，`E-6`） | **REMOVED**：`MR A C7` 显式回退 `!529` 的 1 行死 diff，相对 `master` 0 diff | `REMOVED` | **REMOVED**（`MR A C7` 归零） |
| **G1-12** | `FaserActsGeometry/src/FaserActsTrackingGeometryTool.cxx` `[P55][!529]` | `!529` 对无效 `ReadCondHandle` 未保护直接 `return **rch` | 在 `!529` 之上补 `if (!rch.isValid()) throw` | `PARTIALLY_IMPLEMENTED` | **MR A** (`1991336e` C7) |
| **G1-13** | `FaserActsGeometry/src/FaserActsTrackingGeometrySvc.h` `[P55+Post][!529]` | 缺 `GeometryRotation` 属性与 IFT 包络配置 | `MR A` 沿用 `!529` 极简头；`MR C2` 追加被动层/IFT 包络属性 | `PARTIALLY_IMPLEMENTED` | **MR A** (`!529`) + **MR C2** (`29849731`) |
| **G1-14** | `FaserActsGeometry/src/FaserActsTrackingGeometrySvc.cxx` `[P55+Post][!529]` | `!529` 0 行材料旋转；`FASERNU-05`/`FASER-01` 缺或错站材料；`R4` 零厚度硅面与错挂晶圆漏检；`P1-2` 精确 GID 跳过 `+250 mm` 横向中心检验 | `MR A C7` 接入 **`R4` + `P1-2` 加固 Option 2B-Slim** `TransformingJsonMaterialDecorator.h`（统一 `isValidCenteredSiliconMeta`）+ `auditSurfaceMaterial`（L154–234：要求所有主动硅面 `approach==1` 全部 slab 有限 `>=0` 且 `positiveBins > 0`，否则 `ATH_MSG_FATAL`；`material_v3.csv` 18/18 PASS、`r3_mra_standalone_p1_1_p1_2.json` `+250 mm` fail-closed PASS）；`MR C2` 配合 `shared_ptr` `approachSurfaces` 与被动层拆分 | `PARTIALLY_IMPLEMENTED` | **MR A** (`1991336e` C7) + **MR C2** (`29849731`) |
| **G1-15** | `FaserActsGeometry/FaserActsLayerBuilder.h` `[Post]` | 缺被动层拆分与 IFT 包络属性 | `MR C2` 新增解耦的 `ProtoLayer` 对齐包络属性 | `STILL_REQUIRED` | **MR C2** (`29849731`) |
| **G1-16** | `FaserActsGeometry/src/FaserActsLayerBuilder.cxx` `[P55+Post][!529]` | (1) `FASER-TB01` `nStations=1` `SIGSEGV`（`M-3`）；(2) 旋转层构建；(3) 被动闪烁体重叠、Veto Y 笔误、Run-15000 IFT `±7 mm` 包络 | **MR B0** 加无条件 `nStations != 3 && nStations != 4` 与 `siDetElement == nullptr` 防护；**MR A** 沿用 `!529` 旋转构建；**MR C2** 实现 `splitCoincidentScintChildren`（L59–104 沿 `z` 均分几何近似，待 Geantino/积分 $X_0$ 核验）、Veto Y 半长修复及 4-approach-surface（St0 `approach==1` 原位保真） | `PARTIALLY_IMPLEMENTED` | **MR B0** (`432aae34`) + **MR A** (`!529`) + **MR C2** (`29849731`) |
| **G1-17** | `FaserActsGeometry/FaserActsGeometry/CuboidVolumeBuilder.h` `[Post]` | 原生裸指针 `GenericApproachDescriptor*` 双重释放与异常泄漏（`M-10`） | `MR C2` 改为 `std::vector<std::shared_ptr<const Acts::Surface>> approachSurfaces` 与动态 `layerHalfThickness` | `STILL_REQUIRED` | **MR C2** (`29849731`) |
| **G1-18** | `FaserActsGeometry/src/CuboidVolumeBuilder.cxx` `[P55+Post][!529]` | 旋转构建 + 裸指针所有权修复 | **MR A** 沿用 `!529` 旋转构建；**MR C2** 改为安全 `shared_ptr` 与动态包络 | `PARTIALLY_IMPLEMENTED` | **MR A** (`!529`) + **MR C2** (`29849731`) |
| **G1-19** | `FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.h` `[Post]` | 缺主动硅面材料覆盖审计属性 | `MR A C10` 扩充逐站 `approach==1` 材料验证属性 | `STILL_REQUIRED` | **MR A** (`3407af97` C10) |
| **G1-20** | `FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.cxx` `[P55+Post][!529]` | 原边界测试在真空运行且不检多纪元硅面材料 | `MR A C10` 在 `!529` 双帧边界之上增加实加载材料图逐站 `approach==1` 查表核验与 `R4` 晶圆零挂接检验 | `PARTIALLY_IMPLEMENTED` | **MR A** (`3407af97` C10) |
| **G1-21** | `FaserActsGeometry/test/FaserActsGeometryBoundary_test.py` `[P55+Post][!529]` | `!529` L43 `addFlag` 冲突，且仅测真空 `FASERNU-03` | `MR A C10` 改直接赋值并扩展覆盖 CVMFS 材料图 `FASERNU-04`/`05`/`FASER-01` 双帧测试与 `R4` + **`P1-2` `R4 neg3`**（`+250 mm` x-偏移 fail-closed）负例；`MR C2` 补被动 0 重叠与 St0 z 坐标断言 | `PARTIALLY_IMPLEMENTED` | **MR A** (`3407af97` C10) + **MR C2** (`29849731`) |
| **G1-22** | `FaserActsGeometry/python/ActsGeometryConfig.py` `[P55+Post][!529]` | `!529` L23 缺 flag 抛 `RuntimeError` 打断非 `faser_reco` 作业；`MaterialSource="COOL"` 静默真空；`ActsMaterialJsonWriterToolCfg` 未装配 `TrackingGeometryTool` | `MR A C7` 删除 `RuntimeError` 改读正式 flag 并对 `COOL` 显式告警；`MR C1` 为 `ActsMaterialJsonWriterToolCfg(configFlags, ...)` 绑定 `actsTrackingGeometryTool` | `REGRESSION_FIX` | **MR A** (`1991336e` C7) + **MR C1** (`8c44ff7f`) |
| **G1-23** | `FaserActsGeometry/python/FaserActsGeometryConfigFlags.py` `[P55+Post]` | 缺正式注册的 `TrackingGeometry.ActsGeometryRotation` | `MR A C7` 精简注册 `TrackingGeometry.ActsGeometryRotation = False` | `STILL_REQUIRED` | **MR A** (`1991336e` C7) |
| **G1-24** | `FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz` `[P55]` | 2.27 MB 二进制文件入库 | **REMOVED**：由 `MR A C7` 内存实时旋转无损替代，全栈 0 二进制 | `REMOVED` | **REMOVED** |
| **G1-25** | `FaserActsGeometry/python/RotatedMaterialMap.py` `[P55+Post]` | 570 行 `.json.gz` 校验/解压样板且含横向 Y 漏检缺陷 | **REMOVED**：内存旋转后完全无需 | `REMOVED` | **REMOVED** |
| **G1-26** | `FaserActsGeometry/scripts/validate_or_rotate_material_map.py` `[Post]` | 缺 `value.transform` 校验（`M-8`）、非硅面误检（`M-7`）及 `R4` 零厚度硅面/重复 GID/非正 `Ar,Z`/非零 `sensitive!=0` 漏检 | `MR C1` 同步规范化 `value.transform` 与 `binUtility.transform`，并完成 **`R4` + `P1-2` 全面加固**（拦截零正厚度硅面、缺失平面 `--expected-surfaces`、重复 GID、非正 `Ar,Z`、横向偏移 `> 1.0 mm` 及非零 `sensitive!=0` 除非显式 `--allow-sensitive-material`，`r4_negative_probes.txt` 7/7 负例 PASS） | `OPTIONAL_FEATURE` | **MR C1** (`8c44ff7f`) |
| **G1-27** | `FaserActsGeometry/FaserActsGeometry/FaserJsonMaterialDecorator.h` `[Post]` | 560 行硬编码跨纪元 GID 表装饰器 | **REMOVED**：由 `MR A C7` `TransformingJsonMaterialDecorator.h`（`R4` 加固）替代 | `REMOVED` | **REMOVED** |
| **G1-28** | `FaserActsGeometry/src/FaserJsonMaterialDecorator.cxx` `[Post]` | 同 G1-27 | **REMOVED**：同 G1-27 | `REMOVED` | **REMOVED** |
| **G1-29** | `FaserActsGeometry/src/FaserActsMaterialMapping.h` `[Post]` | 缺旋转上下文与互斥锁成员 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`8c44ff7f`) |
| **G1-30** | `FaserActsGeometry/src/FaserActsMaterialMapping.cxx` `[Post]` | 空 context、未旋转 G4 steps、World 边界 `±4000.0` 投影风险与热循环 `INFO` | `MR C1` 绑定名义 `gctx.transformation()`、投影至 `±3990.0 mm` 内界并降级 `ATH_MSG_DEBUG` | `STILL_REQUIRED` | **MR C1** (`8c44ff7f`) |
| **G1-31** | `FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.h` `[Post]` | 缺线程安全同步与旋转上下文 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`8c44ff7f`) |
| **G1-32** | `FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.cxx` `[P55+Post]` | 后台线程无保护调 `TTree::Fill()`、旋转系 `v_eta≈0`、未检 `isValid()`、死 `m_step_*` | `MR C1` 互斥同步写盘、逆旋至 GeoModel 帧、校验 `isValid()`、删死向量并校写盘返回值 | `STILL_REQUIRED` | **MR C1** (`8c44ff7f`) |
| **G1-33** | `FaserActsGeometry/src/FaserActsSurfaceMappingTool.h` `[Post]` | 缺 `trackingGeometryTool()` 暴露 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`8c44ff7f`) |
| **G1-34** | `FaserActsGeometry/src/FaserActsSurfaceMappingTool.cxx` `[Post]` | 同 G1-33 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`8c44ff7f`) |
| **G1-35** | `FaserActsGeometry/src/FaserActsVolumeMappingTool.h` `[Post]` | 缺 `trackingGeometryTool()` 暴露 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`8c44ff7f`) |
| **G1-36** | `FaserActsGeometry/src/FaserActsVolumeMappingTool.cxx` `[Post]` | 同 G1-35 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`8c44ff7f`) |
| **G1-37** | `FaserActsGeometry/src/FaserActsExtrapolationTool.h` `[Post]` | 缺常量场/回旋保护成员 | `MR A C8` 补齐常量场与 `shouldEnableLoopProtection` 声明 | `PARTIALLY_IMPLEMENTED` | **MR A** (`f2d32cb3` C8) |
| **G1-38** | `FaserActsGeometry/src/FaserActsExtrapolationTool.cxx` `[P55+Post][!529]` | `!529` 漏修 `Constant` 场 `* 1_T` 与旋转；`R5` 前版无 OFF 旁路导致 OFF 指标偏离 `master` `perp(mom)` | `MR A C8` 修复常量场 `* 1_T` + 旋转 + `ERROR` logger、实现 **`R5`** `evaluateLoopProtection`（**OFF 精确 `perp(mom)` 快速路径 vs ON 物理 `|p x bHat|`**）、清理重复 `VariantPropagator` | `PARTIALLY_IMPLEMENTED` | **MR A** (`f2d32cb3` C8) |
| **G1-39** | `FaserActsGeometry/CMakeLists.txt` `[P55+Post][!529]` | 注册核心旋转与材料映射单测 | `MR A C7/C10` 注册 `FaserActsFrameTransforms_test` 与升级多纪元/负例材料测试；`MR C1` 注册 3 项材料映射与 `R4` 校验测试 | `STILL_REQUIRED` | **MR A** (`1991336e`, `3407af97`) + **MR C1** (`8c44ff7f`) |
| **G1-40** | `FaserActsGeometry/doc/geometry_rotation.md` `[P55+Post]` | 289 行过长且误称支持旋转对齐（`E-5`） | `MR A C10` 精简开发者参考：记录 Option II + `R2` 基底契约、`R4` 材料守卫、`R5` OFF/ON 回旋保护及对齐导数不支持旋转 | `OPTIONAL_FEATURE` | **MR A** (`3407af97` C10) |
| **G1-41** | `FaserActsGeometry/test/ExternalInterfaceConsumer_test.cxx` `[Post]` | 141 行虚构外部 ABI 桩 | **REMOVED**：彻底删除 | `REMOVED` | **REMOVED** |
| **G1-42** | `FaserActsGeometry/test/FaserActsFrameTransforms_test.cxx` `[P55+Post]` | 原 1,741 行过膨胀且各向同性零梯度 | `MR A C10` 覆盖各向异性磁场 + 非对称梯度、Option II + `R2` 基底转换、`R4` 负例 + **`P1-2` `Case N1..N5`**（`+250 mm` x-偏移、polar-binned、`DiscSurface`、显式 `HomogeneousSurfaceMaterial`、`ProtoSurfaceMaterial`）、`R5` OFF `perp` vs ON `|p x bHat|` 与 2×2 SPD；`MR C2` 补充 St0/被动层回归 | `STILL_REQUIRED` | **MR A** (`3407af97` C10) + **MR C2** (`29849731`) |
| **G1-43** | `FaserActsGeometry/test/FaserActsServices_test.py` `[Post]` | 648 行混合桩测试 | **ARCHIVED**：由 `MR A` 实几何与 `MR C1` 专职测试取代 | `ARCHIVED` | **ARCHIVED** |
| **G1-44** | `FaserActsGeometry/test/test_rotated_material_map.py` `[P55+Post]` | 839 行测已删 `RotatedMaterialMap.py` | **REMOVED**：随 `RotatedMaterialMap.py` 一并删除 | `REMOVED` | **REMOVED** |

---

### 2.2 Group 2：`FaserActsKalmanFilter`、`ActsInterop` & `OverlayRDO`（37 个原 `!523` 文件）

| ID | File | Original problem | Remediation v3 final disposition | Primary Status | Target MR（精确分支 & Commit） |
| --- | --- | --- | --- | --- | --- |
| **G2-01** | `ActsInterop/ActsInterop/Measurement.h` `[Post]` | `const MeasurementCalibrator&` 持有临时量悬垂引用 UB（`F1`） | 归 **MR B0**：按值持有 `MeasurementCalibrator` | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) |
| **G2-02** | `TrackerRecAlgs/OverlayRDO/src/OverlayRDOAlg.cxx` `[Post]` | 未判空 `dynamic_cast<const Trk::CurvilinearParameters*>` 及 `theTrack`/`fitQuality`/`trackStateOnSurfaces` | 归 **MR B0**：多态 `clone()` + 完整空指针守卫 | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) |
| **G2-03** | `TrackerRecAlgs/OverlayRDO/src/SelectRDOAlg.cxx` `[Post]` | 同 G2-02，含 `upstreamParameters == nullptr` 崩溃 | 归 **MR B0**：同 G2-02 | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) |
| **G2-04** | `FaserActsKalmanFilter/python/FaserActsConfigFlags.py` `[P55+Post]` | `TrackingPreset` 过度抽象 | **REMOVED**：彻底废弃 | `REMOVED` | **REMOVED** |
| **G2-05** | `FaserActsKalmanFilter/python/CKF2Config.py` `[P55+Post][!529]` | `!529` 保留旋转 `covPhi=0.1089`（16 mm 深坑）；OFF 下改 `covLoc0/1` 伤 overlay/POCA | **MR A C9**：旋转赤道 `covPhi=8.41e-6`，OFF 保持 `master`；**MR B3**：诊断配置；**MR B1**：`UseStationIdForIFT=True` & `UsePreUpdateInnovationChi2=True` 常开，`F2/F3/F4b` 旋转门控；**MR D**：可选 `anisotropicRotatedCovPhi`（默认 OFF） | `REGRESSION_FIX` | **MR A** (`79fa5866` C9) + **MR B3** (`77782ba2`) + **MR B1** (`9fdbf53c`) + **MR D** (`6b463e1c` D1) |
| **G2-06** | `FaserActsKalmanFilter/python/TI12CKF2Config.py` `[Post]` | 未同步上述配置 | 同步拆入 **MR A C9** + **MR B3** + **MR B1** + **MR D** | `REGRESSION_FIX` | **MR A** (`79fa5866`) + **MR B3** (`77782ba2`) + **MR B1** (`9fdbf53c`) + **MR D** (`6b463e1c`) |
| **G2-07** | `FaserActsKalmanFilter/python/CKF2Alignment.py` `[Post]` | 与 `RootAlignmentDerivativesWriterTool` `FATAL` 矛盾 | **MR A C9** 显式对齐旋转拦截；**MR B1** 追加未旋转范围注释并保留 `master` OFF-mode `covLoc0/1` | `STILL_REQUIRED` | **MR A** (`79fa5866`) + **MR B1** (`9fdbf53c`) |
| **G2-08** | `FaserActsKalmanFilter/python/FaserActsKalmanFilterConfig.py` `[Post]` | 未旋转专用范围说明缺失 | 归 **MR B1**：注释说明未旋转限定范围并保留 `master` OFF-mode `covLoc0/1` | `INDEPENDENT_BUG_FIX` | **MR B1** (`9fdbf53c`) |
| **G2-09** | `FaserActsKalmanFilter/src/FaserActsKalmanFilterAlg.cxx` `[P55+Post][!529]` | 旧算法不支持旋转且 `execute()` 调 `initialize()` | `MR A C8` 保留 `geometryRotation` `ATH_MSG_FATAL` 守卫并清理 `execute()` 内错误调用 | `STILL_REQUIRED` | **MR A** (`f2d32cb3` C8) |
| **G2-10** | `FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx` `[P55+Post]` | `!529` 持久化旋转 `Trk::Track`；`master` 有堆泄漏与 **`R1`** `<5`-hit `nMeasurements()-5` 无符号下溢 | **MR B0**（L99–102）前置 **`R1`** `(nMeasurements > 5u) ? int(nMeas - 5u) : 0` 钳位（与 `NtupleDumperAlg` 同步）；**MR A C8** 实现 **Option II** + 栈 `FitQualityOnSurface` + `R1` 同步 | `STILL_REQUIRED` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3` C8) |
| **G2-11** | `FaserActsKalmanFilter/src/KalmanFitterTool.h` `[Post]` | 缺 `getParametersFromTrack(gctx, ...)`、native `TrackProxy` `fit()` 与 `RefitTransportMode` | **MR A C8** 更新上下文签名；**MR B1** 增加 `RefitTransportMode`、`FullMatrixSeedInflation`、native `fit(TrackProxy)` 与 `m_transportPropagator` | `INDEPENDENT_BUG_FIX` | **MR A** (`f2d32cb3`) + **MR B1** (`9fdbf53c`) |
| **G2-12** | `FaserActsKalmanFilter/src/KalmanFitterTool.cxx` `[P55+Post][!529]` | (1) 3 处 `getMeasurementsFromTrack` 空指针前解引用 + use-after-move（`H-1`）；(2) `!529` 漏旋 `getUnbiasedResidualImpl`；(3) `master` 双重对角膨胀、未输运、无 IFT 钳位、**`R2`** 直接 `Trk` refit 忽略倾斜晶圆基底 | **MR B0**：修 `H-1`；**MR A C8**：Option II + 旋转 `getUnbiasedResidualImpl`；**MR B1**：单次整矩阵缩放、`m_transportPropagator` 输运+钳位、native `fit(TrackProxy)`、**`R2`** L1020 `buildDirectTrkRefitSourceParameters` 倾斜晶圆基底对齐与旋转门控默认 | `REGRESSION_FIX` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3`) + **MR B1** (`9fdbf53c`) |
| **G2-13** | `FaserActsKalmanFilter/src/KalmanFitterHelpers.h` `[P55+Post]` | 协方差缩放、边界钳位与 `R2` 直接 `Trk` refit 源参数构造 | **MR B1**：整合 `clampBeamCoordToConfinedGeometry` 与 `R2` `buildDirectTrkRefitSourceParameters` | `INDEPENDENT_BUG_FIX` | **MR B1** (`9fdbf53c`) |
| **G2-14** | `FaserActsKalmanFilter/src/TrackFitterFunction.h` `[Post]` | `!530` `z < -2000` 100% 漏排 IFT；预更新 `state.chi2()==0` 死代码；`B1-7` 投影行守卫 | **MR B1**：`UseStationIdForIFT=true` 与 `UsePreUpdateInnovationChi2=true` 常开 | `REGRESSION_FIX` | **MR B1** (`9fdbf53c`) |
| **G2-15** | `FaserActsKalmanFilter/src/TrackFitterFunction.cxx` `[Post]` | 删除已内联旧模板 | 归 **MR B1** | `INDEPENDENT_BUG_FIX` | **MR B1** (`9fdbf53c`) |
| **G2-16** | `FaserActsKalmanFilter/src/TrackFinderFunction.h` `[Post]` | Eigen plugin include 序保护 | 归 **MR B1** | `INDEPENDENT_BUG_FIX` | **MR B1** (`9fdbf53c`) |
| **G2-17** | `FaserActsKalmanFilter/src/CKF2.h` `[P55+Post]` | 缺互斥 refit 计数器、死 `m_fitter`、`static` MT 竞争、可选隔离平滑属性 | **MR B0**：4 个互斥 refit 计数器；**MR B2**：删死 `m_fitter` 与静态成员；**MR B1**：native refit；**MR D**：`IsolateCandidateSmoothing` | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) + **MR B2** (`d2f268ae`) + **MR B1** (`9fdbf53c`) + **MR D** (`172700e9`) |
| **G2-18** | `FaserActsKalmanFilter/src/CKF2.cxx` `[P55+Post][!529]` | `nSeed - 1 == UINT_MAX`（`B2-C1`）、`NaN chi2` 排序、漏计 refit、硬编码 `<= 12` 忽略 `MinNumberMeasurements`、native refit、多候选平滑覆写 | **MR B0**：`seedNumber(track)=iseed`（`§4` 明确归属 B0）、`NaN`-safe 排序、4 个互斥 refit 计数器与闭合检验；**MR A**：沿用 `!529` 磁场上下文；**MR B2**：接线 `MinNumberMeasurements` 保持 `<= 12` 嵌合鬼径迹剪枝；**MR B1**：native `TrackProxy` refit；**MR D**：`IsolateCandidateSmoothing` | `PARTIALLY_IMPLEMENTED` | **MR B0** (`432aae34`) + **MR A** (`!529`) + **MR B2** (`d2f268ae`) + **MR B1** (`9fdbf53c`) + **MR D** (`172700e9`) |
| **G2-19** | `FaserActsKalmanFilter/src/CircleFit.cxx` `[Post]` | 共线/TeV+ 三点 Taubin 拟合产生 `NaN` | 归 **MR B2**：2-pass 中心化 + 退化 `r==0` 守卫 | `INDEPENDENT_BUG_FIX` | **MR B2** (`d2f268ae`) |
| **G2-20** | `FaserActsKalmanFilter/src/LinearFit.h` `[Post]` | 零方差/共点/垂直线产生 `NaN` | 归 **MR B2**：有限性/退化守卫 | `INDEPENDENT_BUG_FIX` | **MR B2** (`d2f268ae`) |
| **G2-21** | `FaserActsKalmanFilter/src/CircleFitTrackSeedHelpers.h` `[P55+Post]` | 无状态去重、稠密索引、20 TeV 回退、可选切线与有效 B 场 | **MR B2**（核心 bugfix helpers）；**MR D** `D1` 叠加 `UseLocalTangent`（含 `D1-1` 守卫）与 `SeedBFieldTesla` | `INDEPENDENT_BUG_FIX` | **MR B2** (`d2f268ae`) + **MR D** (`6b463e1c`) |
| **G2-22** | `FaserActsKalmanFilter/src/CircleFitTrackSeedTool.h` `[P55+Post][!529]` | `static` map 致 4 线程 `SIGSEGV`；`Seed` POD 未初始化 | **MR A** 沿用 `!529`；**MR B2** 去静态化与初始化；**MR D** 可选调优属性 | `PARTIALLY_IMPLEMENTED` | **MR A** (`!529`) + **MR B2** (`d2f268ae`) + **MR D** (`6b463e1c`) |
| **G2-23** | `FaserActsKalmanFilter/src/CircleFitTrackSeedTool.cxx` `[P55+Post][!529]` | 旋转 `m_initialSurface`；MT 崩溃；`B2-C2` 过早降站；`B2-2` $O(N^2)$；`B2-3` masked 早推 | **MR A C9** 旋转 `m_initialSurface`；**MR B2** 去静态与全部 bugfix；**MR D** `D1` 叠加可选调优 | `PARTIALLY_IMPLEMENTED` | **MR A** (`79fa5866`) + **MR B2** (`d2f268ae`) + **MR D** (`6b463e1c`) |
| **G2-24** | `FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.h` `[Post]` | `m_outputTree` 未初始化 | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`77782ba2`) |
| **G2-25** | `FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.cxx` `[Post]` | 不支持旋转；`save=true` 重置；哨兵/NaN 穿透；`B3-7` 180° 翻转模块被拒；`trackid++` 提前 | **MR A C9** 保留 `geometryRotation` `ATH_MSG_FATAL` 守卫；**MR B3** 完整关闭全部缺陷 | `INDEPENDENT_BUG_FIX` | **MR A** (`79fa5866`) + **MR B3** (`77782ba2`) |
| **G2-26** | `FaserActsKalmanFilter/src/RootSeedWriteTool.h` `[P55+Post][!529]` | 裸指针未初始化（`W-6`）；Layer-1 `R3` 需条件初始化保护 | **MR B0** + **MR A**（`R3` 裸指针初始化与安全成员）；**MR B3** 按需 MC `ReadHandleKey` 完整修复 | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3`) + **MR B3** (`77782ba2`) |
| **G2-27** | `FaserActsKalmanFilter/src/RootSeedWriteTool.cxx` `[P55+Post][!529]` | `R3` 实数据空 `*simData` 崩溃、无效 `SiHit` 遍历；`W-1..W-4`/`B3-2`/`B3-4`/`B3-8`/`AB-1` | **MR B0** + **MR A C8** 前移 **`R3`** 最小安全守卫（空 `simData`/`SiHit`/`cluster` 判空与清零防错行，确保 Layer 1 独立安全）；**MR B3** 完整关闭 `W-1..W-4`/旋转帧 `pT`/`eta`/`TruthExtrapolationHelpers.h` | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3`) + **MR B3** (`77782ba2`) |
| **G2-28** | `FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.h` `[P55+Post][!529]` | 裸指针未初始化（`W-6`） | **MR B0** + **MR A**（`R3`）；**MR B3** 完整修复 | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3`) + **MR B3** (`77782ba2`) |
| **G2-29** | `FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` `[P55+Post][!529]` | `R3` L402 实数据空 `*simData` 崩溃与 L544 外推失败提前 `continue` 错行；`B3-1`/`B3-C2`/`W-2`/`B3-3`/`B3-4`/`B3-5`/`AB-1` | **MR B0** + **MR A C8** 前移 **`R3`** 最小安全守卫（`isMC && simData != nullptr` 与外推失败填哨兵不提前 `continue`）；**MR B3** 完整关闭全部真值/单位/旋转帧缺陷 | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3`) + **MR B3** (`77782ba2`) |
| **G2-30** | `FaserActsKalmanFilter/src/TruthExtrapolationHelpers.h` `[Post]` | 重复不一致的真值外推逻辑 | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`77782ba2`) |
| **G2-31** | `FaserActsKalmanFilter/src/TruthPDGHelpers.h` `[P55+Post]` | 11 行冗余局部转发头 | **REMOVED**：调用方直接包含 `TrackingTruthUtils/TruthPDGHelpers.h` | `REMOVED` | **REMOVED** |
| **G2-32** | `FaserActsKalmanFilter/CMakeLists.txt` `[P55+Post]` | 按分支线性追加单测避免冲突 | **MR B3** → **MR B2** → **MR B1** → **MR D** | `STILL_REQUIRED` | **MR B3** → **B2** → **B1** → **D** |
| **G2-33** | `FaserActsKalmanFilter/test/CandidateIsolatedSmoothing_test.cxx` `[P55+Post]` | 缺非单位雅可比与非 SPD 回滚测试 | 归 **MR D** `D2`（`172700e9`） | `OPTIONAL_FEATURE` | **MR D** (`172700e9` D2) |
| **G2-34** | `FaserActsKalmanFilter/test/CircleFitTrackSeedFixes_test.cxx` `[P55+Post]` | 补全 seeding/MT/`<=12` 与 D1 切线测试 | **MR B2** + **MR D** `D1` | `INDEPENDENT_BUG_FIX` | **MR B2** (`d2f268ae`) + **MR D** (`6b463e1c`) |
| **G2-35** | `FaserActsKalmanFilter/test/KalmanFitterCovarianceInflation_test.cxx` `[P55+Post]` | 补全 fitter/outlier + `R2` 倾斜晶圆直接 `Trk` refit 回归 | 归 **MR B1**（`9fdbf53c`） | `INDEPENDENT_BUG_FIX` | **MR B1** (`9fdbf53c`) |
| **G2-36** | `FaserActsKalmanFilter/test/test_alignment_derivatives_frame.py` `[Post]` | 652 行臃肿 Python 桩 | **ARCHIVED**：由 `MR B3` C++ `RootAlignmentDerivatives_test.cxx` 替代 | `ARCHIVED` | **ARCHIVED** |
| **G2-37** | `FaserActsKalmanFilter/test/test_config_flags_and_priors.py` `[Post]` | 451 行测试已废弃 `TrackingPreset` | **ARCHIVED** | `ARCHIVED` | **ARCHIVED** |

---

### 2.3 Group 3：`RootWriterTools` & `TrackingTruthUtils`（7 个原 `!523` 文件）

| ID | File | Original problem | Remediation v3 final disposition | Primary Status | Target MR（精确分支 & Commit） |
| --- | --- | --- | --- | --- | --- |
| **G3-01** | `RootWriterTools/CMakeLists.txt` `[Post]` | 注册 `RootTrajectoryStatesWriter_test` | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`77782ba2`) |
| **G3-02** | `RootWriterTools/RootWriterTools/RootTrajectoryStatesWriterTool.h` `[P55][!529]` | 裸指针未初始化（`W-6`） | **MR B0** + **MR A**（`R3`）；**MR B3** 完整修复 | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3`) + **MR B3** (`77782ba2`) |
| **G3-03** | `RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx` `[P55+Post][!529]` | `R3` 实数据/空指针崩溃；`rMax_fit[3]` 栈溢出、双重 `new TTree`、`siHitMap.count()`、单位错配、旋转 `m_eta` | **MR B0** + **MR A C8** 前移 **`R3`** 最小安全守卫（空 `simData`/`SiHit`/`cluster` 守卫）；**MR B3** 完整修复栈溢出、单位、`LDLT` SPD `eUnbiased` 与 GeoModel 帧 `pT`/`m_eta` | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3`) + **MR B3** (`77782ba2`) |
| **G3-04** | `RootWriterTools/test/RootTrajectoryStatesWriter_test.cxx` `[Post]` | 补齐空 `cluster`/projector/单位/旋转帧测试 | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`77782ba2`) |
| **G3-05** | `TrackingTruthUtils/CMakeLists.txt` `[Post]` | 链接 `TruthUtils` + `ActsCore` 并注册 `TruthPDGHelpers_test` | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`77782ba2`) |
| **G3-06** | `TrackingTruthUtils/TrackingTruthUtils/TruthPDGHelpers.h` `[Post]` | 手写 switch 漏核碎片/重子且错映 `PDG=32` 为 `muon()` | 归 **MR B3**（委托 `TruthUtils/AtlasPID.h` `MC::charge3` + `Acts::findMass`） | `INDEPENDENT_BUG_FIX` | **MR B3** (`77782ba2`) |
| **G3-07** | `TrackingTruthUtils/test/TruthPDGHelpers_test.cxx` `[Post]` | 补齐 `PDG=32`/核碎片/重子/边界测试 | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`77782ba2`) |

---

### 2.4 Group 4：`NtupleDumper`、`FaserActsVertexing`、`Reconstruction` & `CalypsoConfiguration`（16 个原 `!523` 文件）

| ID | File | Original problem | Remediation v3 final disposition | Primary Status | Target MR（精确分支 & Commit） |
| --- | --- | --- | --- | --- | --- |
| **G4-01** | `Control/CalypsoConfiguration/python/AllConfigFlags.py` `[P55+Post]` | 未挂载 `FaserActsGeometryConfigFlags`；依赖废弃 `six` | **MR A C7**：改用 `importlib.util.find_spec` 并挂载 `FaserActsGeometryConfigFlags` | `STILL_REQUIRED` | **MR A** (`1991336e` C7) |
| **G4-02** | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py` `[P55+Post][!529]` | (1) L211 `{args.config}` 崩溃；(2) `!529` L220 `addFlag` 冲突 | **MR B0** 修复 L211 `{args.cond}`；**MR A C7** 保留 `--rotateACTS` 直接赋值 | `PARTIALLY_IMPLEMENTED` | **MR B0** (`432aae34`) + **MR A** (`1991336e`) |
| **G4-03** | `Control/CalypsoExample/Reconstruction/CMakeLists.txt` `[Post]` | 注册 Layer-1 writer 安全与旋转重建 CTest | **MR B0** 注册 `test_writer_layer1_safety.py`（`R3`）；**MR A C10** 注册 `ProdRecoPilotTracksRotated` 与 `test_writer_layer1_safety.py` | `OPTIONAL_FEATURE` | **MR B0** (`432aae34`) + **MR A** (`3407af97` C10) |
| **G4-04** | `Control/CalypsoExample/Reconstruction/test/test_reconstruction.py` `[Post]` | 强化 `mom.z()>0`、`covariance()`、`fitQuality()` 与后向校验 | **MR A C10** | `OPTIONAL_FEATURE` | **MR A** (`3407af97` C10) |
| **G4-05** | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.h` `[Post]` | 废弃 `LegacyRotatedTrackInput` 与新 schema | **ARCHIVED**（相对 `master` 0 diff） | `ARCHIVED` | **ARCHIVED** |
| **G4-06** | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx` `[P55+Post][!529]` | (1) **`R1`/`P1-1`** `master` 在筛选前推入 `m_hitSet`/`m_nMeasurements`（`B0` `5,169` 事例错位），且用 `m_DoF + 5` 作 `<5`-hit 门槛/纯度分母并触发 `chi2/0`；(2) `!529` 留 `PixelPreshower // TODO` 与 4-st `VetoNu` 固定方向 | **MR B0**（L1745–1895）与**独立 `MR A C8`**（`f2d32cb3`）均自带逐字节一致的 **`R1`/`P1-1`** 修复（`nSctMeasurements` 计数、筛选后同步 `m_hitSet`/`m_nMeasurements`、`m_DoF > 0` 保护、matcher 一致纯度分母），`MR A C8` 另全量切至 `propagateToGeoModelZ/Plane`（与 B0 0 冲突合并） | `STILL_REQUIRED` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3` C8) |
| **G4-07** | `PhysicsAnalysis/NtupleDumper/src/NtupleTrackIndexing.h` `[Post]` | 独立 PHYS ntuple schema 提案 | **ARCHIVED** | `ARCHIVED` | **ARCHIVED** |
| **G4-08** | `PhysicsAnalysis/NtupleDumper/test/NtupleTrackIndexing_test.cxx` `[Post]` | 配套 G4-07 | **ARCHIVED** | `ARCHIVED` | **ARCHIVED** |
| **G4-09** | `PhysicsAnalysis/NtupleDumper/python/NtupleDumperConfig.py` `[Post]` | 显式装配 `VertexingTool` 的 `TrackingGeometryTool`/`ExtrapolationTool` | **MR A C8** | `STILL_REQUIRED` | **MR A** (`f2d32cb3` C8) |
| **G4-10** | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` `[P55+Post]` | (1) 4-st `merge` 错键名且未传 `**merge_kwargs`（`C-1`）；(2) L408 已删 `DoOverflowFilter`（`C-2`）；(3) **`§4`** L160,L225 缺 `f`-prefix 与空目录保护；(4) 缺 `--rotateACTS` | **MR B0** 修复 (1)(2)(3)（L161,L229 `f"Found no files for {args.path}!"`、空目录保护、4-st `merge`、`DoOverflowFilter`）；**MR A C8** 增 `--rotateACTS` 透传 | `INDEPENDENT_BUG_FIX` | **MR B0** (`432aae34`) + **MR A** (`f2d32cb3` C8) |
| **G4-11** | `PhysicsAnalysis/NtupleDumper/CMakeLists.txt` `[Post]` | 注册 CLI、`R1`/`P1-1` 低命中/同步与 **`R6`** 无 `/eos` 跨帧 POCA 测试 | **MR B0** 注册 `FaserNtupleMakerCLI_test` 与 `NtupleDumper_LowHitPurityAndBranchSync_test`（含测试组件）；**独立 `MR A C10`**（`3407af97`）通过 **`if(NOT TARGET NtupleDumperTestComponents)`** 守卫自带同一 `NtupleDumper_LowHitPurityAndBranchSync_test`（与 B0 0 冲突兼容），并注册无 `/eos` `NtupleFrameRoundtripPOCA_test`（`--synthesize-poca-from-hits --hits-pair 0,12`）与 `option(FASER_ENABLE_EOS_TESTS OFF)` 门控的 EOS 扩展测试 | `STILL_REQUIRED` | **MR B0** (`432aae34`) + **MR A** (`3407af97` C10) |
| **G4-12** | `PhysicsAnalysis/NtupleDumper/test/test_ntuple_frame_roundtrip.py` `[Post]` | 真空运行、0 顶点 PASS、`R6` 硬编码 `/eos` RDO | **MR A C10**：显式加载 CVMFS 材料图、双向 `reco_off`/`reco_on` 读回、`--synthesize-poca-from-hits --hits-pair 0,12 --require-poca` 零 `/eos` 依赖生成真双轨 POCA 正例 | `STILL_REQUIRED` | **MR A** (`3407af97` C10) |
| **G4-13** | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.h` `[P55+Post]` | `mutable` MT 竞态；`R2` 需显式基底选项 | **MR A C8**：去 `mutable`、声明 **`R2`** `UseOriginSurfaceBasis`（默认 `false` 兼容历史 `master`）与对角加权说明 | `STILL_REQUIRED` | **MR A** (`f2d32cb3` C8) |
| **G4-14** | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.cxx` `[P55+Post]` | `!529` 旋转 POCA 损坏；OOB；SPD 缺 `det>0`；`R2` 晶圆基底选项 | **MR A C8**：Option II + **`R2`** `UseOriginSurfaceBasis`（默认 `false` `Rz(+pi/2)`，开启时对齐晶圆原面基底）+ `isPositiveDefinite2x2` + 安全循环边界 | `STILL_REQUIRED` | **MR A** (`f2d32cb3` C8) |
| **G4-15** | `Tracking/Acts/FaserActsVertexing/CMakeLists.txt` `[Post]` | 注册 **`R2`** 原生 C++ 与 StoreGate 真实 `5×5` 协方差往返 CTest | **MR A C10** 恢复并注册 `PocaAndCovarianceBasis_test` 与 `TrkTrackCovarianceStoreGate_test` | `STILL_REQUIRED` | **MR A** (`3407af97` C10) |
| **G4-16** | `Tracking/Acts/FaserActsVertexing/test/PointOfClosestApproachTransport_test.cxx` `[Post]` | 486 行含废弃 legacy 分支的重复测试 | **REMOVED**：由 `MR A C10` 精简准确的 `PocaAndCovarianceBasis_test.cxx` 替代 | `REMOVED` | **REMOVED** |

---

### 2.5 Group 5：Remediation v2/v3 新增/首改 40 文件 + 2 个 `!529` 回退文件 + 3 个 Follow-up 文件（45 文件）

| ID | File | 来源类别 | 变更摘要与修复缺陷 | Target MR |
| --- | --- | --- | --- | --- |
| **N01** | `Control/CalypsoExample/Reconstruction/test/test_writer_layer1_safety.py` | `[Rem-v3]` 新增 | **`R3`** Layer-1 诊断 writer 安全 CTest：覆盖实数据有 cluster、MC 缺 `SiHit` 与真值外推失败，要求可控退出且分支等长 | **MR B0** (`432aae34`) + **MR A** (`3407af97` C10) |
| **N02** | `PhysicsAnalysis/NtupleDumper/test/NtupleDumperLowHitTestProducerAlg.h` | `[Rem-v3]` 新增 | **`R1`/`P1-1`** 合成低命中（3/4/5-hit 与被拒短径迹混排）测试生产者头（B0 与独立 A 逐字节同步） | **MR B0** (`432aae34`) + **MR A** (`3407af97` C10) |
| **N03** | `PhysicsAnalysis/NtupleDumper/test/NtupleDumperLowHitTestProducerAlg.cxx` | `[Rem-v3]` 新增 | **`R1`/`P1-1`** 合成 3/4/5-hit 径迹与被拒短径迹测试生产者实现（B0 与独立 A 逐字节同步） | **MR B0** (`432aae34`) + **MR A** (`3407af97` C10) |
| **N04** | `PhysicsAnalysis/NtupleDumper/test/NtupleDumperTestComponents_entries.cxx` | `[Rem-v3]` 新增 | **`R1`/`P1-1`** 注册 `NtupleDumperLowHitTestProducerAlg` 组件（B0 与独立 A 逐字节同步） | **MR B0** (`432aae34`) + **MR A** (`3407af97` C10) |
| **N05** | `PhysicsAnalysis/NtupleDumper/test/test_faser_ntuple_maker_cli.py` | `[Rem-v2/v3]` 新增 | 原生 CLI 回归测试：覆盖实数据无 `DoOverflowFilter`、4-st `merge` kwargs 与 **`§4`** `f`-prefix / 空目录保护 | **MR B0** (`432aae34`) |
| **N06** | `PhysicsAnalysis/NtupleDumper/test/test_low_hit_purity_and_branch_sync.py` | `[Rem-v3]` 新增 | **`R1`/`P1-1`** CTest：验证 `3/4/5`-hit 径迹非负 `nDoF`、精确 `t_truthHitRatio`（`3/4=0.75`, `1/3=0.3333`）与零 `Track_*` 分支错位（B0 与独立 A 逐字节同步） | **MR B0** (`432aae34`) + **MR A** (`3407af97` C10) |
| **N07** | `Tracking/Acts/ActsInterop/ActsInterop/CurvilinearCovarianceTransforms.h` | `[Rem-v2/v3]` 新增 | 通用 $SO(3)$ 变换头：Option II `localPreserving*` + `R=I` 快速路径 + **`R2`** `persistedSurfaceLocalToAthenaCurvilinearCovariance`（L248）+ `athenaCurvilinearBasis` / `parallacticRotation` | **MR A** (`f2d32cb3` C8) |
| **N08** | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/MaterialMapJsonNormalization.h` | `[Rem-v2]` 新增 | 79 行规范化头：处理 ACTS `v32.0.2` 列主序旋转矩阵转置与 `"rotation": null` Identity（覆盖 `Surfaces`/`Volumes`） | **MR C1** (`8c44ff7f`) |
| **N09** | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/TransformingJsonMaterialDecorator.h` | `[Rem-v2/v3]` 新增 | **`R4` + `P1-2` 加固 Option 2B-Slim**：统一 `isValidCenteredSiliconMeta`（`|x|,|y| <= 1 mm`, `|dz| <= 5 mm`, `!hasPolarBinning`, `PlaneSurface`, 显式 `HomogeneousSurfaceMaterial`，堵死 `+250 mm` x-偏移漏洞）、硬拦截主动硅晶圆、被动 `Disc==hasPolarBinning` + 3D `<= 10.0 mm`、重复 GID 抛异常与唯一 z-fallback | **MR A** (`1991336e` C7) |
| **N10** | `Tracking/Acts/FaserActsGeometry/doc/material_map_regeneration.md` | `[Rem-v2]` 新增 | 材料图重生成与 CVMFS 发布操作指南 | **MR C1** (`8c44ff7f`) |
| **N11** | `Tracking/Acts/FaserActsGeometry/python/FaserActsMaterialMapping_jobOptions.py` | `[Rem-v2]` 首改 | 修复 `M-4`：删不存在导入、绑定 `configFlags` 与 `processNonMaterial` | **MR C1** (`8c44ff7f`) |
| **N12** | `Tracking/Acts/FaserActsGeometry/python/FaserActsWriteTrackingGeometryConfig.py` | `[Rem-v2]` 首改 | 修复 `M-4`：绑定 `TrackingGeometryTool` 与 `processNonMaterial` | **MR C1** (`8c44ff7f`) |
| **N13** | `Tracking/Acts/FaserActsGeometry/python/FaserActsWriteTrackingGeometryConfigNew.py` | `[Rem-v2]` 首改（`!531`） | 修复 `M-4` 并全面兼容 `!531` | **MR C1** (`8c44ff7f`) |
| **N14** | `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationAlg.cxx` | `[Rem-v2]` 首改 | 修复 `E-4`：平面起始面 `makeGeoModelPlaneSurface` 替代退化 `PerigeeSurface` | **MR A** (`f2d32cb3` C8) |
| **N15** | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialJsonWriterTool.cxx` | `[Rem-v2]` 首改 | 接入 `IFaserActsTrackingGeometryTool` + `MaterialMapJsonNormalization.h` | **MR C1** (`8c44ff7f`) |
| **N16** | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialJsonWriterTool.h` | `[Rem-v2]` 首改 | 声明 `m_trackingGeometryTool` 句柄 | **MR C1** (`8c44ff7f`) |
| **N17** | `Tracking/Acts/FaserActsGeometry/test/MaterialMapMapping_test.cxx` | `[Rem-v2]` 新增 | 测试 ACTS v32 `Surfaces` & `Volumes` 行主序与 `"rotation": null` 闭环 | **MR C1** (`8c44ff7f`) |
| **N18** | `Tracking/Acts/FaserActsGeometry/test/test_material_mapping_configs.py` | `[Rem-v2]` 新增 | 测试材料映射与写出配置闭环（防 `M-4` 回归） | **MR C1** (`8c44ff7f`) |
| **N19** | `Tracking/Acts/FaserActsGeometry/test/test_validate_material_map.py` | `[Rem-v2/v3]` 新增 | 测试 `validate_or_rotate_material_map.py`（含 **`R4`** 6 类负例与 CVMFS 正例） | **MR C1** (`8c44ff7f`) |
| **N20** | `Tracking/Acts/FaserActsGeometryInterfaces/FaserActsGeometryInterfaces/IFaserActsExtrapolationTool.h` | `[Rem-v2/v3]` 首改 | **Option 4C v1.0 ABI** + **`R2`** 可选 `covarianceSurfaceTransform`（L52,L143）非虚 inline 外观 | **MR A** (`f2d32cb3` C8) |
| **N21** | `Tracking/Acts/FaserActsKalmanFilter/src/CandidateSmoothingHelpers.h` | `[Rem-v2]` 新增 | 隔离平滑 helper + `Eigen::LDLT` SPD 校验与失败原子回滚 | **MR D** (`172700e9` D2) |
| **N22** | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFit.h` | `[Rem-v2]` 首改 | 配套 `CircleFit.cxx` 共线退化声明清理 | **MR B2** (`d2f268ae`) |
| **N23** | `Tracking/Acts/FaserActsKalmanFilter/src/WriterDiagnosticHelpers.h` | `[Rem-v2]` 新增 | 共享诊断 writer 坐标与安全校验 helper | **MR B3** (`77782ba2`) |
| **N24** | `Tracking/Acts/FaserActsKalmanFilter/test/RootAlignmentDerivatives_test.cxx` | `[Rem-v2]` 新增 | 测试 `RootAlignmentDerivativesWriterTool` 180° 翻转模块与哨兵拦截 | **MR B3** (`77782ba2`) |
| **N25** | `Tracking/Acts/FaserActsKalmanFilter/test/RootSummaryAndSeedWriter_test.cxx` | `[Rem-v2]` 新增 | 测试 `identifierMap` 缺 IFT、空 `production_vertex()`、`m_t_charge` 无 UB、跨事件清零 | **MR B3** (`77782ba2`) |
| **N26–N30** | `Tracking/Acts/FaserActsPatternRecognition/src/{ActsTrackSeed,ClusterTrackSeed,MultiTrackFinder,MyTrackSeed,ThreeStationTrackSeed}Tool.cxx` *(5 文件)* | `[Rem-v2]` 首改 | 修复 `A-2`：5 个已编译未适配旋转的模式识别工具加入 `geometryRotation` `ATH_MSG_FATAL` 守卫 | **MR A** (`1991336e` C7) |
| **N31** | `Tracking/Acts/FaserActsVertexing/src/TrkTrackCovarianceTestAlg.h` | `[Rem-v3]` 新增 | **`R2`** StoreGate 真实 `5×5` 协方差写出/读回验证算法头 | **MR A** (`3407af97` C10) |
| **N32** | `Tracking/Acts/FaserActsVertexing/src/TrkTrackCovarianceTestAlg.cxx` | `[Rem-v3]` 新增 | **`R2`** StoreGate 真实 `5×5` 协方差矩阵、单位与 POCA 权重往返验证实现 | **MR A** (`3407af97` C10) |
| **N33** | `Tracking/Acts/FaserActsVertexing/src/components/FaserActsVertexing_entries.cxx` | `[Rem-v3]` 首改 | **`R2`** 注册 `TrkTrackCovarianceTestAlg` 组件 | **MR A** (`3407af97` C10) |
| **N34** | `Tracking/Acts/FaserActsVertexing/test/PocaAndCovarianceBasis_test.cxx` | `[Rem-v3]` 新增 | **`R2`** 原生 C++ 单元测试：倾斜晶圆、前后向、双法向、非零交叉项 `5×5` 矩阵与 `UseOriginSurfaceBasis` 闭环 | **MR A** (`3407af97` C10) |
| **N35** | `Tracking/Acts/FaserActsVertexing/test/test_trk_covariance_storegate_roundtrip.py` | `[Rem-v3]` 新增 | **`R2` + `P2-2`** StoreGate `Trk::Track` `5×5` & `2×2` 协方差跨帧读回比对 CTest（比较同一 xAOD OFF/ON 读出有效外推轨迹行，相对差 `<= 9.021e-16 / 1.776e-15`；不宣称写前 vs 写后绝对位置/动量差） | **MR A** (`3407af97` C10) |
| **N36** | `Tracking/Acts/RootWriterTools/RootWriterTools/TrajectoryStateHelpers.h` | `[Rem-v2]` 新增 | 共享状态残差/pull/`Eigen::LDLT` SPD `eUnbiased` 计算 helper | **MR B3** (`77782ba2`) |
| **N37–N40** | `Tracking/Acts/TrackFinders/src/{SegmentFitCluster,SegmentFit,TruthSeeded,Truth}TrackFinderTool.cxx` *(4 文件)* | `[Rem-v2]` 首改 | 修复 `A-2`：4 个已编译未适配旋转的 TrackFinder 工具加入 `geometryRotation` `ATH_MSG_FATAL` 守卫 | **MR A** (`1991336e` C7) |
| **G5-01/02** | `Tracking/Acts/TrackFinders/{TrackFinders,src}/TruthBasedInitialParameterTool.{h,cxx}` | `[!529 only]` | `MR A C7` 显式回退 `!529` 残留死 diff（相对 `43dc6000` 0 diff） | **MR A** (`1991336e` C7 归零) |
| **G5-03/04** | `Tracker/TrackerRecAlgs/TrackerSegmentFit/src/SegmentFitAlg.{h,cxx}` | `[未改动]` | 上游既有 3 处可写 `static` 成员致 AthenaMT 4 线程 `46/200` 漂移 | **Follow-up F1** |
| **G5-05** | `Tracking/TrkAlgorithms/src/MergeTracksAlg.cxx` | `[未改动]` | 上游既有 `BUG-M2..M5` 及 `R9` 4-st `7/35` `{st0,st1,st2}` 排序阴影缺陷 | **Follow-up F2** |

---

## 3. 原 `!523` 全部 104 文件机械核销表（104/104 = 100%）

> 严格按 `git diff --name-only dbe925de..92edaf0d` 字母序排列，每条记录的分支成员关系直接对照最终 8 个冻结分支树与全栈合并树 `validation/fullstack-v3` (`e92eed79`, tree `ea5eb3d30545`) 核验。

| # | 原 `!523` 文件路径（`dbe925de..92edaf0d`） | Git | 原增删 | 最终状态与精确目标 MR |
| -: | --- | :-: | :-: | --- |
| 001 | `Control/CalypsoConfiguration/python/AllConfigFlags.py` | M | `+27/-12` | **MR A** (`C7`) |
| 002 | `Control/CalypsoExample/Reconstruction/CMakeLists.txt` | M | `+8/-0` | **MR B0** (`R3`) + **MR A** (`C10`) |
| 003 | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py` | M | `+29/-4` | **MR B0** (`{args.cond}`) + **MR A** (`!529` + `C7` `--rotateACTS`) |
| 004 | `Control/CalypsoExample/Reconstruction/test/test_reconstruction.py` | M | `+255/-5` | **MR A** (`C10`) |
| 005 | `PhysicsAnalysis/NtupleDumper/CMakeLists.txt` | M | `+22/-1` | **MR B0** (`CLI` + `R1`) + **MR A** (`C10` `P1-1` `if(NOT TARGET)` 低命中测试 + `R6` 无 `/eos` POCA + `FASER_ENABLE_EOS_TESTS=OFF`) |
| 006 | `PhysicsAnalysis/NtupleDumper/python/NtupleDumperConfig.py` | M | `+25/-5` | **MR A** (`C8`) |
| 007 | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` | M | `+36/-12` | **MR B0** (`DoOverflowFilter` + 4-st `merge` + `§4` `f`-prefix/空目录) + **MR A** (`C8` `--rotateACTS`) |
| 008 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx` | M | `+301/-235` | **MR B0** (`R1`) + **独立 MR A** (`C8` `P1-1` 逐字节同步 `R1` + `propagateToGeoModel*`) |
| 009 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.h` | M | `+6/-0` | **ARCHIVED**（相对 `master` 0 diff） |
| 010 | `PhysicsAnalysis/NtupleDumper/src/NtupleTrackIndexing.h` | A | `+113/-0` | **ARCHIVED** |
| 011 | `PhysicsAnalysis/NtupleDumper/test/NtupleTrackIndexing_test.cxx` | A | `+180/-0` | **ARCHIVED** |
| 012 | `PhysicsAnalysis/NtupleDumper/test/test_ntuple_frame_roundtrip.py` | A | `+684/-0` | **MR A** (`C10`, `R6` 无 `/eos` `--hits-pair 0,12` 真双轨 POCA 测试) |
| 013 | `Tracker/TrackerRecAlgs/OverlayRDO/src/OverlayRDOAlg.cxx` | M | `+4/-2` | **MR B0**（`clone()` + 空指针守卫） |
| 014 | `Tracker/TrackerRecAlgs/OverlayRDO/src/SelectRDOAlg.cxx` | M | `+4/-2` | **MR B0**（同 #013） |
| 015 | `Tracking/Acts/ActsInterop/ActsInterop/Measurement.h` | M | `+3/-1` | **MR B0**（按值持有 `MeasurementCalibrator`） |
| 016 | `Tracking/Acts/FaserActsGeometry/CMakeLists.txt` | M | `+89/-4` | **MR A** (`C7`/`C10`) + **MR C1** |
| 017 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/CuboidVolumeBuilder.h` | M | `+6/-0` | **MR C2**（`shared_ptr` `approachSurfaces` + 动态层厚） |
| 018 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FASERMagneticFieldWrapper.h` | M | `+73/-24` | **MR A** (`!529` + `C7`) |
| 019 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsAlignmentStore.h` | M | `+7/-2` | **REMOVED**（兼容 `!534`） |
| 020 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsDetectorElement.h` | M | `+8/-7` | **MR A**（`!529`） |
| 021 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsFrameTransforms.h` | A | `+481/-0` | **REMOVED**（由 `CurvilinearCovarianceTransforms.h` 替代） |
| 022 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsGeometryContext.h` | M | `+14/-0` | **MR A**（`!529`） |
| 023 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsLayerBuilder.h` | M | `+2/-0` | **MR C2** |
| 024 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsTrackTransport.h` | A | `+322/-0` | **REMOVED**（`MR B1` 改用 `m_transportPropagator`） |
| 025 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserJsonMaterialDecorator.h` | A | `+116/-0` | **REMOVED**（由 `TransformingJsonMaterialDecorator.h` 替代） |
| 026 | `Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz` | A | `Bin 2.27M` | **REMOVED**（全栈 0 二进制） |
| 027 | `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md` | A | `+289/-0` | **MR A** (`C10`) |
| 028 | `Tracking/Acts/FaserActsGeometry/python/ActsGeometryConfig.py` | M | `+249/-34` | **MR A** (`C7`) + **MR C1** |
| 029 | `Tracking/Acts/FaserActsGeometry/python/FaserActsGeometryConfigFlags.py` | A | `+55/-0` | **MR A** (`C7`) |
| 030 | `Tracking/Acts/FaserActsGeometry/python/RotatedMaterialMap.py` | A | `+570/-0` | **REMOVED** |
| 031 | `Tracking/Acts/FaserActsGeometry/scripts/validate_or_rotate_material_map.py` | A | `+227/-0` | **MR C1** (`8c44ff7f`)（`R4` + `P1-2` 全面加固校验器） |
| 032 | `Tracking/Acts/FaserActsGeometry/src/CuboidVolumeBuilder.cxx` | M | `+105/-46` | **MR A** (`!529`) + **MR C2** |
| 033 | `Tracking/Acts/FaserActsGeometry/src/FaserActsAlignmentCondAlg.cxx` | M | `+9/-1` | **MR A** (`!529` + `C7`) |
| 034 | `Tracking/Acts/FaserActsGeometry/src/FaserActsAlignmentStore.cxx` | M | `+6/-1` | **REMOVED**（兼容 `!534`） |
| 035 | `Tracking/Acts/FaserActsGeometry/src/FaserActsDetectorElement.cxx` | M | `+47/-22` | **MR A** (`!529`) |
| 036 | `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.cxx` | M | `+68/-24` | **MR A** (`C8`, `R5` OFF `perp` vs ON `|p x bHat|`) |
| 037 | `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.h` | M | `+6/-2` | **MR A** (`C8`) |
| 038 | `Tracking/Acts/FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.cxx` | M | `+536/-54` | **MR A** (`!529` + `C10`) |
| 039 | `Tracking/Acts/FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.h` | M | `+14/-1` | **MR A** (`C10`) |
| 040 | `Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx` | M | `+272/-99` | **MR B0** (`TB01`) + **MR A** (`!529`) + **MR C2**（L59–104 沿 `z` 均分几何近似待 Geantino 验证） |
| 041 | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialMapping.cxx` | M | `+128/-72` | **MR C1** |
| 042 | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialMapping.h` | M | `+5/-0` | **MR C1** |
| 043 | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.cxx` | M | `+144/-64` | **MR C1** |
| 044 | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.h` | M | `+15/-5` | **MR C1** |
| 045 | `Tracking/Acts/FaserActsGeometry/src/FaserActsSurfaceMappingTool.cxx` | M | `+2/-1` | **MR C1** |
| 046 | `Tracking/Acts/FaserActsGeometry/src/FaserActsSurfaceMappingTool.h` | M | `+2/-0` | **MR C1** |
| 047 | `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometrySvc.cxx` | M | `+393/-35` | **MR A** (`C7` `R4` 有限 `>=0` & `positiveBins>0` `ATH_MSG_FATAL`) + **MR C2** |
| 048 | `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometrySvc.h` | M | `+22/-2` | **MR A** (`!529`) + **MR C2** |
| 049 | `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometryTool.cxx` | M | `+31/-4` | **MR A** (`!529` + `C7`) |
| 050 | `Tracking/Acts/FaserActsGeometry/src/FaserActsVolumeMappingTool.cxx` | M | `+3/-2` | **MR C1** |
| 051 | `Tracking/Acts/FaserActsGeometry/src/FaserActsVolumeMappingTool.h` | M | `+2/-0` | **MR C1** |
| 052 | `Tracking/Acts/FaserActsGeometry/src/FaserJsonMaterialDecorator.cxx` | A | `+444/-0` | **REMOVED** |
| 053 | `Tracking/Acts/FaserActsGeometry/src/FaserNominalAlignmentCondAlg.cxx` | M | `+12/-0` | **REMOVED**（`MR A C7` 归零） |
| 054 | `Tracking/Acts/FaserActsGeometry/test/ExternalInterfaceConsumer_test.cxx` | A | `+141/-0` | **REMOVED** |
| 055 | `Tracking/Acts/FaserActsGeometry/test/FaserActsFrameTransforms_test.cxx` | A | `+1741/-0` | **MR A** (`C10`) + **MR C2** |
| 056 | `Tracking/Acts/FaserActsGeometry/test/FaserActsGeometryBoundary_test.py` | M | `+110/-15` | **MR A** (`C10`) + **MR C2** |
| 057 | `Tracking/Acts/FaserActsGeometry/test/FaserActsServices_test.py` | A | `+648/-0` | **ARCHIVED** |
| 058 | `Tracking/Acts/FaserActsGeometry/test/test_rotated_material_map.py` | A | `+839/-0` | **REMOVED** |
| 059 | `Tracking/Acts/FaserActsGeometryInterfaces/FaserActsGeometryInterfaces/IFaserActsTrackingGeometrySvc.h` | M | `+5/-1` | **MR A** (`!529` + `C7` v1.1) |
| 060 | `Tracking/Acts/FaserActsKalmanFilter/CMakeLists.txt` | M | `+36/-0` | **MR B3** → **MR B2** → **MR B1** → **MR D** |
| 061 | `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Alignment.py` | M | `+8/-20` | **MR A** (`C9`) + **MR B1** |
| 062 | `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py` | M | `+165/-79` | **MR A** (`C9`) + **MR B3** + **MR B1** + **MR D** (`D1`) |
| 063 | `Tracking/Acts/FaserActsKalmanFilter/python/FaserActsConfigFlags.py` | A | `+115/-0` | **REMOVED** |
| 064 | `Tracking/Acts/FaserActsKalmanFilter/python/FaserActsKalmanFilterConfig.py` | M | `+5/-0` | **MR B1**（保留 `master` OFF-mode `covLoc0/1` 并注释未旋转限定范围） |
| 065 | `Tracking/Acts/FaserActsKalmanFilter/python/TI12CKF2Config.py` | M | `+59/-58` | **MR A** (`C9`) + **MR B3** + **MR B1** + **MR D** (`D1`) |
| 066 | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.cxx` | M | `+150/-83` | **MR B0** (`iseed` + 互斥 refit 计数器) + **MR A** (`!529`) + **MR B2** + **MR B1** + **MR D** (`D2`) |
| 067 | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.h` | M | `+16/-34` | **MR B0** + **MR B2** + **MR B1** + **MR D** (`D2`) |
| 068 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFit.cxx` | M | `+172/-87` | **MR B2** |
| 069 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedHelpers.h` | A | `+472/-0` | **MR B2** + **MR D** (`D1`) |
| 070 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.cxx` | M | `+347/-260` | **MR A** (`!529` + `C9`) + **MR B2** + **MR D** (`D1`) |
| 071 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.h` | M | `+65/-36` | **MR A** (`!529`) + **MR B2** + **MR D** (`D1`) |
| 072 | `Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx` | M | `+114/-53` | **MR B0** (`R1` `<5`-hit `nDoF` 钳位) + **MR A** (`C8` Option II + 栈对象 + `R1`) |
| 073 | `Tracking/Acts/FaserActsKalmanFilter/src/FaserActsKalmanFilterAlg.cxx` | M | `+115/-59` | **MR A** (`!529` + `C8`) |
| 074 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterHelpers.h` | A | `+86/-0` | **MR B1**（含 `R2` `buildDirectTrkRefitSourceParameters`） |
| 075 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx` | M | `+690/-223` | **MR B0** (`H-1`) + **MR A** (`C8`) + **MR B1**（含 `R2` 倾斜晶圆直接 `Trk` refit） |
| 076 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.h` | M | `+38/-2` | **MR A** (`C8`) + **MR B1** |
| 077 | `Tracking/Acts/FaserActsKalmanFilter/src/LinearFit.h` | M | `+99/-9` | **MR B2** |
| 078 | `Tracking/Acts/FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.cxx` | M | `+209/-83` | **MR A** (`C9` 旋转 guard) + **MR B3** |
| 079 | `Tracking/Acts/FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.h` | M | `+9/-4` | **MR B3** |
| 080 | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.cxx` | M | `+279/-387` | **MR B0** (`R3`) + **MR A** (`!529` + `C8` `R3`) + **MR B3** |
| 081 | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.h` | M | `+36/-25` | **MR B0** (`R3`) + **MR A** (`!529` + `C8` `R3`) + **MR B3** |
| 082 | `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` | M | `+302/-184` | **MR B0** (`R3`) + **MR A** (`!529` + `C8` `R3`) + **MR B3** |
| 083 | `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.h` | M | `+71/-52` | **MR B0** (`R3`) + **MR A** (`!529` + `C8` `R3`) + **MR B3** |
| 084 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFinderFunction.h` | M | `+3/-0` | **MR B1** |
| 085 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFitterFunction.cxx` | M | `+0/-23` | **MR B1** |
| 086 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFitterFunction.h` | M | `+118/-4` | **MR B1** |
| 087 | `Tracking/Acts/FaserActsKalmanFilter/src/TruthExtrapolationHelpers.h` | A | `+131/-0` | **MR B3** |
| 088 | `Tracking/Acts/FaserActsKalmanFilter/src/TruthPDGHelpers.h` | A | `+11/-0` | **REMOVED** |
| 089 | `Tracking/Acts/FaserActsKalmanFilter/test/CandidateIsolatedSmoothing_test.cxx` | A | `+389/-0` | **MR D** (`D2`) |
| 090 | `Tracking/Acts/FaserActsKalmanFilter/test/CircleFitTrackSeedFixes_test.cxx` | A | `+709/-0` | **MR B2** + **MR D** (`D1`) |
| 091 | `Tracking/Acts/FaserActsKalmanFilter/test/KalmanFitterCovarianceInflation_test.cxx` | A | `+1365/-0` | **MR B1** |
| 092 | `Tracking/Acts/FaserActsKalmanFilter/test/test_alignment_derivatives_frame.py` | A | `+652/-0` | **ARCHIVED** |
| 093 | `Tracking/Acts/FaserActsKalmanFilter/test/test_config_flags_and_priors.py` | A | `+451/-0` | **ARCHIVED** |
| 094 | `Tracking/Acts/FaserActsVertexing/CMakeLists.txt` | M | `+14/-0` | **MR A** (`C10`, 注册 `R2` `PocaAndCovarianceBasis_test` 与 StoreGate 协方差测试) |
| 095 | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.cxx` | M | `+153/-83` | **MR A** (`C8`, Option II + `R2` `UseOriginSurfaceBasis` + 2×2 SPD) |
| 096 | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.h` | M | `+136/-17` | **MR A** (`C8`, 去 `mutable` + `UseOriginSurfaceBasis` 默认 `false`) |
| 097 | `Tracking/Acts/FaserActsVertexing/test/PointOfClosestApproachTransport_test.cxx` | A | `+486/-0` | **REMOVED**（由 `PocaAndCovarianceBasis_test.cxx` 替代） |
| 098 | `Tracking/Acts/RootWriterTools/CMakeLists.txt` | M | `+14/-2` | **MR B3** |
| 099 | `Tracking/Acts/RootWriterTools/RootWriterTools/RootTrajectoryStatesWriterTool.h` | M | `+5/-2` | **MR B0** (`R3`) + **MR A** (`!529` + `C8` `R3`) + **MR B3** |
| 100 | `Tracking/Acts/RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx` | M | `+356/-220` | **MR B0** (`R3`) + **MR A** (`!529` + `C8` `R3`) + **MR B3** |
| 101 | `Tracking/Acts/RootWriterTools/test/RootTrajectoryStatesWriter_test.cxx` | A | `+653/-0` | **MR B3** |
| 102 | `Tracking/Acts/TrackingTruthUtils/CMakeLists.txt` | M | `+11/-2` | **MR B3** |
| 103 | `Tracking/Acts/TrackingTruthUtils/TrackingTruthUtils/TruthPDGHelpers.h` | A | `+245/-0` | **MR B3** |
| 104 | `Tracking/Acts/TrackingTruthUtils/test/TruthPDGHelpers_test.cxx` | A | `+347/-0` | **MR B3** |

---

*核销结论：原 `!523` 全部 `104/104` 文件（`84` 进最终栈 + `14 REMOVED` + `6 ARCHIVED`）与 Remediation v2/v3 新增/首改 `40/40` 文件全部精确对应至最终 8-MR 零冲突全栈树 `validation/fullstack-v3` (`e92eed79`, tree `ea5eb3d30545`, `124` 独立文件, `0` 二进制, `27/27` CTest PASS, 全 13 构建 `289/289` CTest PASS, `0` 遗漏)。*
