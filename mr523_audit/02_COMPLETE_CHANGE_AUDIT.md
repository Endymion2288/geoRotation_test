# MR !523 全量变更审计与映射台账（`02_COMPLETE_CHANGE_AUDIT.md`）

- **审计日期**：2026-12-30（Remediation v2 最终冻结版；含 `MR B2` `B2-1` `<= 12` 嵌合鬼径迹修复 `6127061e` 与全栈同步）
- **审计基准仓库（只读）**：`/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`
- **权威依据**：
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)（8 个重构分支精确 `git diff --numstat`、0 二进制与 14 项补丁核验）
  - [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)（11/11 两两 + 1/1 全栈零冲突 `git merge-tree` 证明）
  - [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md)（Stage 19 独立审核 §1–§5）
  - [master_remediation_blueprint.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/master_remediation_blueprint.md)（Remediation v2 架构蓝图：Option II / Option 2B-Slim / Option 4C / 8-MR 零冲突 DAG）
  - [selfaudit_mra_mrc.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_mra_mrc.md)、[selfaudit_mrb_mrd.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_mrb_mrd.md)、[selfaudit_val_docs.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_val_docs.md)、[material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)

---

## 1. 基线、最终 8-MR 零冲突栈与全量文件闭合总览

### 1.1 五方历史对照基线与最终 8-MR 冻结提交

| 代号 / MR | 分支名 | 基底 | 精确 Commit SHA | 规模（Files / Diffstat / CTests） | 说明 |
| --- | --- | :-: | --- | --- | --- |
| 旋转前祖先 | — | — | `9efc808c` | — | `!521` 父提交（2026-11-26） |
| 官方 `master` | `official/master` | — | `43dc6000bddc02c05a5526e468edddfbd5855d93` | — | 已合入 `!530`、`!531`、`!532` |
| 上游 Draft `!529` | `geometryRotation-beforeXingMerge` | `43dc6000` | `da076044d19beab5d42c056c2e353efb0aeaf0a4` | 6 commits, `33f, +1,012/-393`, 0 bin | 含 `!533` 并线性 rebase 至 `43dc6000` |
| 远端已推 `!523` | `feat/georotation-tracking-mr` | `841f0218` | `ebadaa491aa556e1f6a3575bc3165ccec02f46d1` | 11 commits, `55f, +4,416/-1,633`, 1 bin (`2.27 MB`) | GitLab 远端 `!523`（含 `!530` 冲突） |
| 本地全量 `!523` | `backup/original-mr523` | `dbe925de` | `92edaf0df6653501af30bdbe9a5e997237254914` | 26 commits, `104f, +19,862/-2,892`, 1 bin (`2.27 MB`) | 原始全量研究/修复分支 |
| **MR B0** | `review/prereq-cli-safety` | `43dc6000` | `5420395eda416a479b501732b580c88f1b5e9292` | 1 commit, `11f, +348/-75`, 0 bin | Layer 1 零漂移前置安全与 CLI 修复（与 `!529` & `MR A` 0 冲突） |
| **MR A** | `review/geometry-rotation-core` | `43dc6000` *(prefix `da076044`)* | `a44e6faab4edf9f804d0c827e045b2fb084724f6` (`C7` `6cea44b9`, `C8` `96f0ec50`, `C9` `7fae79ff`, `C10` `a44e6faa`) | 10 commits (`62f, +3,870/-802` vs `master`; `51f, +3,276/-827` vs `!529`; 生产 `C7..C9` `42f, +1,797/-787`), 0 bin, **12/12 CTests PASS** | Layer 1 核心旋转：Option II 零漂移 + 100% 旧 xAOD 兼容、Option 2B-Slim 材料、Option 4C ABI |
| **BASE_A** | `integration/base-a` | `5420395e + a44e6faa` | `0f6000ac9d7decde29997e96379c8ebba39de212` | 2-parent merge (`67f, +4,216/-876` vs `master`), 0 conflicts, **13/13 CTests PASS** | Layer 2 统一零冲突公共基底 |
| **MR B3** | `review/tracking-bugfix-writers` | `0f6000ac` | `5e9777c8d5a67e46bb847dbd6bfe12d9c047a5f7` | 1 commit, `21f, +3,441/-1,792`, 0 bin, **17/17 CTests PASS** | Layer 2 全部 4 个诊断 writers 与 `TruthPDGHelpers` 修复 |
| **MR B2** | `review/tracking-bugfix-seeding` | `5e9777c8` | `6127061e7732337803a6911e8d7bc60ef9bda242` | 1 commit, `10f, +1,493/-445`, 0 bin, **18/18 CTests PASS** | Layer 2 Seeding MT/回退/$O(N^2)$ 与 `CKF2` `MinNumberMeasurements` `<= 12` 嵌合鬼径迹剪枝接线 |
| **MR B1** | `review/tracking-bugfix-fitter` (`validation/mra-plus-mrb`) | `6127061e` | `d7e13ccae6e0cef3eb55f1f1e95a97f146fbe3af` | 1 commit, `14f, +1,893/-189`（累积 `BASE_A+B`: `90f, +10,735/-2,994`）, 0 bin, **19/19 CTests PASS** | Layer 2 Fitter/Outlier 修复与 Phase F-v2 Part 1 实证冻结默认策略 |
| **MR D** | `review/optional-features` | `d7e13cca` | `74a3e0300c9f463c00809af5cfb705f16e9e7780` (`D1` `1f814219`, `D2` `74a3e030`) | 2 commits, `11f, +771/-10`, 0 bin, **20/20 CTests PASS** | Layer 2 全默认 OFF 可选调优与 `Eigen::LDLT` SPD 隔离平滑 |
| **MR C1** | `review/material-map-mapping` | `0f6000ac` | `cf4cf105c1de4fa01d136859df8249663af8d561` | 1 commit, `21f, +1,796/-350`, 0 bin, **16/16 CTests PASS** | Layer 2 正交：材料映射/导出管线、row-major 规范化与校验 CLI |
| **MR C2** | `review/material-map-geometry` | `0f6000ac` | `f7b2d67e0936f1ed934047764471ba8fee0d4a7a` | 1 commit, `8f, +425/-78`, 0 bin, **13/13 CTests PASS** | Layer 2 正交：被动层 0 重叠、Station 0 `approach==1` 原位保真与 `shared_ptr` |

*(注：前期 Stage 19 草案提交已被上述 Remediation v2 最终提交全面取代，本文档仅保留最终冻结提交与全栈核销关系。)*

### 1.2 全量文件集合闭合核验（104 原 `!523` + 30 Remediation 新增 + 2 `!529` 回退 + 3 后续 F1/F2）

直接经 `git diff --name-only` 逐集合核对：
- **原本地 `!523`（`dbe925de..92edaf0d`）= 104 文件**（全部 55 个远端已推文件 `841f0218..ebadaa49` 为其严格子集，`55 \ 104 = 0`）：
  - **进入最终全栈合并树 `43dc6000..b97ed863f6a5`**：**83 文件**（分布于 `MR B0`, `MR A`, `MR B3`, `MR B2`, `MR B1`, `MR C1`, `MR C2`, `MR D`）。
  - **显式 `REMOVED` 或 `ARCHIVED`（未入最终栈）**：**21 文件**（`104 - 83 = 21`，全部逐项列出处置依据，0 静默丢弃）。
- **Remediation v2 最终全栈（`43dc6000..b97ed863f6a5`）= 113 文件**：
  - 其中 **83 文件** 来自原 `!523` 104 文件集合；
  - **30 文件** 为 Remediation v2 为关闭独立审核与深度自审缺陷而新增或首次修改（含 `CurvilinearCovarianceTransforms.h`、`TransformingJsonMaterialDecorator.h`、`IFaserActsExtrapolationTool.h`、9 个未适配工具 `ATH_MSG_FATAL` 守卫、`MaterialMapJsonNormalization.h`、3 个材料映射配置修复、新单测与共享诊断头等，见 §2.5）。
- **仅在 `!529` 存在且在 `MR A C7` 回退至 `43dc6000`（相对 `master` 0 diff）**：**2 文件**（`TruthBasedInitialParameterTool.{h,cxx}`）。
- **上游既有独立缺陷（刻意不混入本批 8-MR）**：**3 文件**（`SegmentFitAlg.{h,cxx}` 归 `Follow-up F1`；`MergeTracksAlg.cxx` 归 `Follow-up F2`）。
- **总台账覆盖**：`104 + 30 + 2 + 3 = 139` 条文件记录，**100% 与 Git 树闭合**。

### 1.3 原 `!523` 104 文件最终归属统计（主归属 + 次级协同）

| 最终去向 | 原 104 文件主归属 | Remediation 新增/首改（30 文件） | 最终栈内涉及总文件数 | 说明 |
| --- | :-: | :-: | :-: | --- |
| **MR B0** (`5420395e`) | 6 | +1 (`test_faser_ntuple_maker_cli.py`) | 11 *(含 4 个与 A/B/C2 协同文件)* | CLI、lifetime、null-guard、TB01 防崩溃、CKF2 `iseed`/互斥计数器 |
| **MR A** (`a44e6faa`) | 34 | +13 | 62 *(vs `master`)* | Option II、Option 2B-Slim、Option 4C/4B ABI、9 工具守卫、双帧/POCA CTests |
| **MR B3** (`5e9777c8`) | 14 | +4 | 21 | 全部 4 个诊断 writers + `TruthPDGHelpers`（`AtlasPID` + `Acts::findMass`）+ 4 个单测 |
| **MR B2** (`6127061e`) | 7 | +1 (`CircleFit.h`) | 10 | MT 去静态、`isValid` 后回退、$O(N^2)$ `Segment` 修复、`CKF2` `MinNumberMeasurements` `<= 12` 嵌合鬼径迹剪枝 |
| **MR B1** (`d7e13cca`) | 7 | 0 | 14 *(含配置与 `CKF2`/`KalmanFitterTool` 叠层)* | 弃 256L `FaserActsTrackTransport.h` 改复用 `m_transportPropagator`；Phase F-v2 Part 1 冻结默认 |
| **MR C1** (`cf4cf105`) | 9 | +10 | 21 | 材料映射/导出管线、row-major 规范化、线程安全 writer、`validate_or_rotate_material_map.py` |
| **MR C2** (`f7b2d67e`) | 4 | 0 | 8 *(含 `TrackingGeometrySvc`/测试叠层)* | 被动层 0 重叠、Veto Y、Station 0 `approach==1` 零偏移、`shared_ptr` |
| **MR D** (`74a3e030`) | 2 | +1 (`CandidateSmoothingHelpers.h`) | 11 *(含 `CKF2`/`CircleFit`/配置叠层)* | 全默认 OFF：`UseLocalTangent`、`SeedBFieldTesla`、`anisotropicRotatedCovPhi`、`IsolateCandidateSmoothing` |
| **REMOVED** | 15 | — | — | `2.27 MB` `.json.gz`、`RotatedMaterialMap.py`、`FaserActsFrameTransforms.h`、`FaserActsTrackTransport.h`、`FaserJsonMaterialDecorator.{h,cxx}`、`FaserActsAlignmentStore.{h,cxx}`、`FaserNominalAlignmentCondAlg.cxx`、`FaserActsConfigFlags.py`、`FaserActsKalmanFilter/src/TruthPDGHelpers.h`、`ExternalInterfaceConsumer_test.cxx`、`test_rotated_material_map.py`、`FaserActsVertexing/CMakeLists.txt`、`PointOfClosestApproachTransport_test.cxx` |
| **ARCHIVED** | 6 | — | — | `NtupleDumperAlg.h`、`NtupleTrackIndexing.{h,_test.cxx}`、`FaserActsServices_test.py`、`test_alignment_derivatives_frame.py`、`test_config_flags_and_priors.py` |
| **合计** | **104** | **+30** | **113 独立全栈文件** | **104/104 原文件 + 30/30 新增文件 100% 闭合** |

---

## 2. 完整主审计表

> 阶段标记：`[P55]` = 仅在远端 `ebadaa49` 未再改；`[P55+Post]` = 远端已推且提交后继续修改；`[Post]` = 提交后新增/首改；`[!529]` = 与 Draft `!529` (`da076044`) 重叠；`[Rem-v2]` = Remediation v2 新增或首次修改文件。

### 2.1 Group 1：`FaserActsGeometry` & `FaserActsGeometryInterfaces`（44 个原 `!523` 文件）

| ID | File | Original problem | Remediation v2 final disposition | Primary Status | Target MR（精确分支 & Commit） |
| --- | --- | --- | --- | --- | --- |
| **G1-01** | `FaserActsGeometryInterfaces/IFaserActsTrackingGeometrySvc.h` `[P55+Post][!529]` | 缺运行期 `geometryRotation()`；`!529` 保持 v1.0 致 ABI 静默变更 | 沿用 `!529` 尾部虚槽 `[5]`，在 `MR A C7` 升级 `DeclareInterfaceID(..., 1, 1)` 并提供默认 `return false`（Option 4B） | `ALREADY_IMPLEMENTED` | **MR A** (`6cea44b9` C7) |
| **G1-02** | `FaserActsGeometry/FaserActsGeometryContext.h` `[P55+Post][!529]` | 缺统一 `Transform3` / `beamAxis()` | 完整沿用 `!529` 前缀的 `geometryRotation{false}`、`transformation()`、`beamAxis()` | `SUPERSEDED` | **MR A** (`!529` C1–C6) |
| **G1-03** | `FaserActsGeometry/FaserActsFrameTransforms.h` `[P55+Post]` | 481 行显式 `bool rotated` 封装与 `!529` 风格冲突 | **REMOVED**：删除 481 行旧头，核心通用 $SO(3)$ 雅可比与 Option II `localPreserving` 迁移至 `ActsInterop/CurvilinearCovarianceTransforms.h`（412 行） | `REMOVED` | **REMOVED**（由 `MR A C8` `CurvilinearCovarianceTransforms.h` 替代） |
| **G1-04** | `FaserActsGeometry/FaserActsTrackTransport.h` `[Post]` | 322 行手写 6×6 直线输运在磁场中不一致且重复造轮子 | **REMOVED**：彻底删除；`MR B1` 改用 `KalmanFitterTool` 已有真空磁场 `m_transportPropagator` + `KalmanFitterHelpers.h`（209 行）内的紧凑边界钳位 helper | `REMOVED` | **REMOVED**（由 `MR B1` `KalmanFitterHelpers.h` + `m_transportPropagator` 替代） |
| **G1-05** | `FaserActsGeometry/FASERMagneticFieldWrapper.h` `[P55+Post][!529]` | `!529` L69/96 对自由矢量 B 错用仿射 `*`、L98 `actsBField = actsBField *=` 笔误、缺 null/`allFinite()` | 在 `!529` 之上修复 `.linear() * B`、$R G R^T$ 梯度、删笔误并补空指针与 `allFinite()` 防护 | `PARTIALLY_IMPLEMENTED` | **MR A** (`6cea44b9` C7) |
| **G1-06** | `FaserActsGeometry/FaserActsDetectorElement.h` `[P55][!529]` | `!521` `static thread_local` 别名 UB | 原样沿用 `!529` 显式传参 `storeTransform(gas, geomodelToActs)` | `ALREADY_IMPLEMENTED` | **MR A** (`!529` C1–C6) |
| **G1-07** | `FaserActsGeometry/src/FaserActsDetectorElement.cxx` `[P55+Post][!529]` | 同 G1-06 | 原样沿用 `!529` `getDefaultTransformMutexed(geomodelToActs)` | `ALREADY_IMPLEMENTED` | **MR A** (`!529` C1–C6) |
| **G1-08** | `FaserActsGeometry/FaserActsAlignmentStore.h` `[P55]` | 加 `m_geometryRotation` 与 `!534`（Athena 25）冲突 | **REMOVED**：保持与 `master`/`!529` 一致，零冲突兼容 `!534` | `REMOVED` | **REMOVED** |
| **G1-09** | `FaserActsGeometry/src/FaserActsAlignmentStore.cxx` `[P55]` | 同 G1-08 | **REMOVED**：保持与 `master`/`!529` 一致 | `REMOVED` | **REMOVED** |
| **G1-10** | `FaserActsGeometry/src/FaserActsAlignmentCondAlg.cxx` `[P55][!529]` | 未设 `gctx->geometryRotation`；L132 `gctx.release()` 失败泄漏 | 沿用 `!529` 并在 `MR A C7` 改为 `ATH_CHECK(wch.record(range, std::move(gctx)))` 消除泄漏 | `ALREADY_IMPLEMENTED` | **MR A** (`6cea44b9` C7) |
| **G1-11** | `FaserActsGeometry/src/FaserNominalAlignmentCondAlg.cxx` `[P55][!529]` | `CMakeLists.txt:57` 笔误致该文件未编译（死代码，`E-6`） | **REMOVED**：`MR A C7` 显式回退 `!529` 的 1 行死 diff，相对 `master` 0 diff | `REMOVED` | **REMOVED**（`MR A C7` 回退 `!529` 1 行，相对 `master` 0 diff） |
| **G1-12** | `FaserActsGeometry/src/FaserActsTrackingGeometryTool.cxx` `[P55][!529]` | `!529` 对无效 `ReadCondHandle` 未保护直接 `return **rch` | 在 `!529` 之上补 `if (!rch.isValid()) throw` | `PARTIALLY_IMPLEMENTED` | **MR A** (`6cea44b9` C7) |
| **G1-13** | `FaserActsGeometry/src/FaserActsTrackingGeometrySvc.h` `[P55+Post][!529]` | 缺 `GeometryRotation` 属性与 IFT 包络配置 | `MR A` 沿用 `!529` 极简头；`MR C2` 追加被动层/IFT 包络属性 | `PARTIALLY_IMPLEMENTED` | **MR A** (`!529`) + **MR C2** (`f7b2d67e`) |
| **G1-14** | `FaserActsGeometry/src/FaserActsTrackingGeometrySvc.cxx` `[P55+Post][!529]` | `!529` 0 行材料旋转致 `110051` 左尾 `10.5%→34.2%`；`FASERNU-05`/`FASER-01` 缺材料或错站材料 | `MR A C7` 接入 **Option 2B-Slim** `TransformingJsonMaterialDecorator.h`（208L）+ 强制逐站 `approach==1` 覆盖审计（缺失即 `ATH_MSG_FATAL`；`FASERNU-04 12/12`、`FASERNU-05 12/12`、`FASER-01 9/9`）；`MR C2` 配合 `std::vector<std::shared_ptr<const Acts::Surface>> approachSurfaces` 与被动层拆分 | `PARTIALLY_IMPLEMENTED` | **MR A** (`6cea44b9` C7) + **MR C2** (`f7b2d67e`) |
| **G1-15** | `FaserActsGeometry/FaserActsLayerBuilder.h` `[Post]` | 缺被动层拆分与 IFT 包络属性 | `MR C2` 新增解耦的 `ProtoLayer` 对齐包络属性 | `STILL_REQUIRED` | **MR C2** (`f7b2d67e`) |
| **G1-16** | `FaserActsGeometry/src/FaserActsLayerBuilder.cxx` `[P55+Post][!529]` | (1) `FASER-TB01` `nStations=1` `SIGSEGV`（`M-3`）；(2) 旋转层构建；(3) 被动闪烁体重叠、Veto Y 笔误、Run-15000 IFT `±7 mm` 包络 | **MR B0** 加无条件 `nStations != 3 && nStations != 4` 与 `siDetElement == nullptr` 防护；**MR A** 沿用 `!529` 旋转构建；**MR C2** 实现 `splitCoincidentScintChildren`、Veto Y 半长修复及 4-approach-surface `GenericApproachDescriptor`（0 重叠且保持 Station 0 `approach==1` 在精确 `-1883.11/-1851.61/-1820.11 mm`，经 `material_v2.csv` 核验） | `PARTIALLY_IMPLEMENTED` | **MR B0** (`5420395e`) + **MR A** (`!529`) + **MR C2** (`f7b2d67e`) |
| **G1-17** | `FaserActsGeometry/FaserActsGeometry/CuboidVolumeBuilder.h` `[Post]` | 原生裸指针 `GenericApproachDescriptor*` 双重释放与异常泄漏（`M-10`） | `MR C2` 改为 `std::vector<std::shared_ptr<const Acts::Surface>> approachSurfaces` 与动态 `layerHalfThickness` | `STILL_REQUIRED` | **MR C2** (`f7b2d67e`) |
| **G1-18** | `FaserActsGeometry/src/CuboidVolumeBuilder.cxx` `[P55+Post][!529]` | 旋转构建 + 裸指针所有权修复 | **MR A** 沿用 `!529` 旋转构建；**MR C2** 改为安全 `shared_ptr` 复制所有权（零 double-free）与动态包络 | `PARTIALLY_IMPLEMENTED` | **MR A** (`!529`) + **MR C2** (`f7b2d67e`) |
| **G1-19** | `FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.h` `[Post]` | 缺主动硅面材料覆盖审计属性 | `MR A C10` 扩充逐站 `approach==1` 材料验证属性 | `STILL_REQUIRED` | **MR A** (`a44e6faa` C10) |
| **G1-20** | `FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.cxx` `[P55+Post][!529]` | 原边界测试在真空运行且不检查 `FASERNU-04`/`05`/`FASER-01` 硅面材料 | `MR A C10` 在 `!529` 双帧边界之上增加实加载材料图逐站 `approach==1` 查表核验 | `PARTIALLY_IMPLEMENTED` | **MR A** (`a44e6faa` C10) |
| **G1-21** | `FaserActsGeometry/test/FaserActsGeometryBoundary_test.py` `[P55+Post][!529]` | `!529` L43 `addFlag` 冲突，且仅测真空 `FASERNU-03` | `MR A C10` 改直接赋值并扩展覆盖加载 CVMFS 材料图的 `FASERNU-04`/`05`/`FASER-01` 双帧测试；`MR C2` 补被动 0 重叠与 St0 z 坐标断言 | `PARTIALLY_IMPLEMENTED` | **MR A** (`a44e6faa` C10) + **MR C2** (`f7b2d67e`) |
| **G1-22** | `FaserActsGeometry/python/ActsGeometryConfig.py` `[P55+Post][!529]` | `!529` 缺 flag 抛 `RuntimeError` 打断非 `faser_reco` 作业；`MaterialSource="COOL"` 静默真空；`ActsMaterialJsonWriterToolCfg` 未装配 `TrackingGeometryTool` | `MR A C7` 删除 `RuntimeError` 改读正式 flag 并对 `COOL` 显式告警；`MR C1` 为 `ActsMaterialJsonWriterToolCfg(configFlags, ...)` 绑定 `actsTrackingGeometryTool` | `REGRESSION_FIX` | **MR A** (`6cea44b9` C7) + **MR C1** (`cf4cf105`) |
| **G1-23** | `FaserActsGeometry/python/FaserActsGeometryConfigFlags.py` `[P55+Post]` | 缺正式注册的 `TrackingGeometry.ActsGeometryRotation` | `MR A C7` 精简注册 `TrackingGeometry.ActsGeometryRotation = False` | `STILL_REQUIRED` | **MR A** (`6cea44b9` C7) |
| **G1-24** | `FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz` `[P55]` | 2.27 MB 二进制文件入库 | **REMOVED**：由 `MR A C7` 内存实时旋转无损替代，全栈 0 二进制 | `REMOVED` | **REMOVED** |
| **G1-25** | `FaserActsGeometry/python/RotatedMaterialMap.py` `[P55+Post]` | 570 行 `.json.gz` 校验/解压样板且含横向 Y 漏检缺陷 | **REMOVED**：内存旋转后完全无需 | `REMOVED` | **REMOVED** |
| **G1-26** | `FaserActsGeometry/scripts/validate_or_rotate_material_map.py` `[Post]` | 缺 `entry["value"]["transform"]` 旋转/校验（`M-8`）且对非硅面误施 1 mm 横向检查（`M-7`） | `MR C1` 修复 `value.transform` 与 `binUtility.transform` 同步规范化，将 1 mm 横向校验严格限定于硅站面（469 行） | `OPTIONAL_FEATURE` | **MR C1** (`cf4cf105`) |
| **G1-27** | `FaserActsGeometry/FaserActsGeometry/FaserJsonMaterialDecorator.h` `[Post]` | 560 行硬编码跨纪元 GID 表装饰器，含横向 Y 漏洞且被 Option 2B-Slim 取代 | **REMOVED**：由 `MR A C7` 208 行 `TransformingJsonMaterialDecorator.h`（z-match 校验 + 唯一 z-fallback，零硬编码 GID 表）取代 | `REMOVED` | **REMOVED**（由 `MR A C7` `TransformingJsonMaterialDecorator.h` 替代） |
| **G1-28** | `FaserActsGeometry/src/FaserJsonMaterialDecorator.cxx` `[Post]` | 同 G1-27 | **REMOVED**：同 G1-27 | `REMOVED` | **REMOVED** |
| **G1-29** | `FaserActsGeometry/src/FaserActsMaterialMapping.h` `[Post]` | 缺旋转上下文与互斥锁成员 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`cf4cf105`) |
| **G1-30** | `FaserActsGeometry/src/FaserActsMaterialMapping.cxx` `[Post]` | 空 context、未旋转 G4 steps、World 边界 `±4000.0` 投影风险与热循环 `INFO`（`M-11`） | `MR C1` 绑定名义 `gctx.transformation()`、投影至 `±3990.0 mm` 内界并降级 `ATH_MSG_DEBUG` | `STILL_REQUIRED` | **MR C1** (`cf4cf105`) |
| **G1-31** | `FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.h` `[Post]` | 缺线程安全同步与旋转上下文 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`cf4cf105`) |
| **G1-32** | `FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.cxx` `[P55+Post]` | 后台线程无保护调 ROOT `TTree::Fill()`、旋转系 `v_eta≈0`、未检 `sfIntersection.isValid()`、死 `m_step_*` 分配（`M-9`） | `MR C1` 改为互斥同步写盘/启用 ROOT 线程安全、将导出顶点运动学逆旋至 GeoModel 帧、校验 `isValid()`、删死向量并校写盘返回值 | `STILL_REQUIRED` | **MR C1** (`cf4cf105`) |
| **G1-33** | `FaserActsGeometry/src/FaserActsSurfaceMappingTool.h` `[Post]` | 缺 `trackingGeometryTool()` 暴露 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`cf4cf105`) |
| **G1-34** | `FaserActsGeometry/src/FaserActsSurfaceMappingTool.cxx` `[Post]` | 同 G1-33 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`cf4cf105`) |
| **G1-35** | `FaserActsGeometry/src/FaserActsVolumeMappingTool.h` `[Post]` | 缺 `trackingGeometryTool()` 暴露 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`cf4cf105`) |
| **G1-36** | `FaserActsGeometry/src/FaserActsVolumeMappingTool.cxx` `[Post]` | 同 G1-35 | 归 `MR C1` | `STILL_REQUIRED` | **MR C1** (`cf4cf105`) |
| **G1-37** | `FaserActsGeometry/src/FaserActsExtrapolationTool.h` `[Post]` | 缺常量场/帧不变 `loopProtection` 成员 | `MR A C8` 补齐常量场与 `shouldEnableLoopProtection` 声明（外推外观改放 `IFaserActsExtrapolationTool.h` 非虚 inline，不污染 `.h`） | `PARTIALLY_IMPLEMENTED` | **MR A** (`96f0ec50` C8) |
| **G1-38** | `FaserActsGeometry/src/FaserActsExtrapolationTool.cxx` `[P55+Post][!529]` | `!529` 漏修 `Constant` 场 `* 1_T`（强 3,336×）与旋转、漏修 `loopProtection` 帧依赖、保留重复 `boost::variant` | `MR A C8` 修复常量场 `* 1_T` + 旋转 + `ERROR` logger、采用帧不变 `p × bHat` `loopProtection`、清理重复 `VariantPropagator` | `PARTIALLY_IMPLEMENTED` | **MR A** (`96f0ec50` C8) |
| **G1-39** | `FaserActsGeometry/CMakeLists.txt` `[P55+Post][!529]` | 注册核心旋转与材料映射单测 | `MR A C7/C10` 注册精简 `FaserActsFrameTransforms_test` 与升级双帧边界测试；`MR C1` 注册 `MaterialMapMapping_test`、`test_material_mapping_configs.py`、`test_validate_material_map.py` | `STILL_REQUIRED` | **MR A** (`6cea44b9`, `a44e6faa`) + **MR C1** (`cf4cf105`) |
| **G1-40** | `FaserActsGeometry/doc/geometry_rotation.md` `[P55+Post]` | 289 行过长且误称支持旋转对齐（`E-5`） | `MR A C10` 精简为 74 行开发者参考：记录 Option II xAOD 兼容契约、Option 2B-Slim 覆盖范围、POCA SPD 校验 + 对角加权说明，并明确标示对齐导数写入不支持旋转模式 | `OPTIONAL_FEATURE` | **MR A** (`a44e6faa` C10) |
| **G1-41** | `FaserActsGeometry/test/ExternalInterfaceConsumer_test.cxx` `[Post]` | 141 行虚构外部 ABI 桩 | **REMOVED**：彻底删除 | `REMOVED` | **REMOVED** |
| **G1-42** | `FaserActsGeometry/test/FaserActsFrameTransforms_test.cxx` `[P55+Post]` | 原 1,741 行过膨胀；前版测试用各向同性 `(d,d,d)` 磁场与零梯度（`N-06`） | `MR A C10` 重写为 590 行严格测试：各向异性合成 `FaserFieldMap` + 非零不对称 3×3 梯度 $R G R^T$、Option II `R=I` 逐位等价与 `LLT` SPD、`approach==1` `FASERNU-05`/`FASER-01` 错站碰撞拦截、2×2 SPD 判别；`MR C2` 补充 St0/被动层回归 | `STILL_REQUIRED` | **MR A** (`a44e6faa` C10) + **MR C2** (`f7b2d67e`) |
| **G1-43** | `FaserActsGeometry/test/FaserActsServices_test.py` `[Post]` | 648 行混合桩测试 | **ARCHIVED**：由 `MR A` 实几何边界测试与 `MR C1` 专职配置/校验测试取代，归档留存 | `ARCHIVED` | **ARCHIVED** |
| **G1-44** | `FaserActsGeometry/test/test_rotated_material_map.py` `[P55+Post]` | 839 行测已删 `RotatedMaterialMap.py` 且含 8 条 CA ERROR | **REMOVED**：随 `RotatedMaterialMap.py` 一并删除 | `REMOVED` | **REMOVED** |

---

### 2.2 Group 2：`FaserActsKalmanFilter`、`ActsInterop` & `OverlayRDO`（37 个原 `!523` 文件）

| ID | File | Original problem | Remediation v2 final disposition | Primary Status | Target MR（精确分支 & Commit） |
| --- | --- | --- | --- | --- | --- |
| **G2-01** | `ActsInterop/ActsInterop/Measurement.h` `[Post]` | `const MeasurementCalibrator&` 持有临时量构成悬垂引用 UB（`F1`） | 归 **MR B0**：按值持有 `MeasurementCalibrator`，零物理漂移且提前于所有下游分支 | `INDEPENDENT_BUG_FIX` | **MR B0** (`5420395e`) |
| **G2-02** | `TrackerRecAlgs/OverlayRDO/src/OverlayRDOAlg.cxx` `[Post]` | 未判空 `dynamic_cast<const Trk::CurvilinearParameters*>` 及 `theTrack`/`fitQuality`/`trackStateOnSurfaces` 空指针（`B2-4`） | 归 **MR B0**：改多态 `clone()` 并补齐全部空指针守卫 | `INDEPENDENT_BUG_FIX` | **MR B0** (`5420395e`) |
| **G2-03** | `TrackerRecAlgs/OverlayRDO/src/SelectRDOAlg.cxx` `[Post]` | 同 G2-02，含 `upstreamParameters == nullptr` 崩溃 | 归 **MR B0**：同 G2-02 | `INDEPENDENT_BUG_FIX` | **MR B0** (`5420395e`) |
| **G2-04** | `FaserActsKalmanFilter/python/FaserActsConfigFlags.py` `[P55+Post]` | `TrackingPreset` 过度抽象 | **REMOVED**：彻底废弃 | `REMOVED` | **REMOVED** |
| **G2-05** | `FaserActsKalmanFilter/python/CKF2Config.py` `[P55+Post][!529]` | `!529` 保留旋转 `covPhi=0.1089`（16 mm 双径迹 `-20.9/-27.2 pp`）；`covLoc0/1` 在 OFF 下直接翻转导致 `-2.29 pp` overlay / `-11.30 pp` POCA 回归 | **MR A C9**：旋转时设为赤道 `sigma_phi=sigma_theta`（`covPhi=8.41e-6`），OFF 保持 `master` 不变（`!529` 的 `writeMeasurements=True` 仍继承，在默认 `noDiagnostics=True` 下为惰性无影响）；**MR B3**：配套诊断 writer 配置；**MR B1**：按 Phase F-v2 Part 1 实证冻结默认策略（`UseStationIdForIFT=True` & `UsePreUpdateInnovationChi2=True` 常开，`FullMatrixSeedInflation=True`/`RefitTransportMode=2`/`covLoc0/1=(0.0361, 81.0)` 仅在 `ActsGeometryRotation=True` 自动启用，确保 OFF 零 overlay/POCA 回归）；**MR D**：可选 `anisotropicRotatedCovPhi`（含 OFF-mode 校验） | `REGRESSION_FIX` | **MR A** (`7fae79ff` C9) + **MR B3** (`5e9777c8`) + **MR B1** (`d7e13cca`) + **MR D** (`1f814219` D1) |
| **G2-06** | `FaserActsKalmanFilter/python/TI12CKF2Config.py` `[Post]` | 未同步旋转 `covPhi`、诊断配置、旋转门控 `covLoc0/1` 与可选调优 | 同步拆入 **MR A C9** + **MR B3** + **MR B1** + **MR D**（与 `CKF2Config.py` 完全一致） | `REGRESSION_FIX` | **MR A** (`7fae79ff` C9) + **MR B3** (`5e9777c8`) + **MR B1** (`d7e13cca`) + **MR D** (`1f814219` D1) |
| **G2-07** | `FaserActsKalmanFilter/python/CKF2Alignment.py` `[Post]` | 前版误声称支持旋转对齐，与 `RootAlignmentDerivativesWriterTool` `FATAL` 矛盾（`E-5`） | **MR A C9** 显式对齐旋转拦截；**MR B1** 追加 1 行注释说明仅限未旋转对齐流并保留 `master` OFF-mode `covLoc0/1` 先验 | `STILL_REQUIRED` | **MR A** (`7fae79ff` C9) + **MR B1** (`d7e13cca`) |
| **G2-08** | `FaserActsKalmanFilter/python/FaserActsKalmanFilterConfig.py` `[Post]` | `covLoc0/1` 范围说明缺失（`B1-5`；旧 `FaserActsKalmanFilterAlg` 拒绝 `ActsGeometryRotation=True`） | 归 **MR B1**：仅追加 2 行注释文档化未旋转专用范围并保留 `master` OFF-mode `covLoc0/1`（旋转门控 `covLoc0/1` 应用于 `CKF2Config.py` 与 `TI12CKF2Config.py`） | `INDEPENDENT_BUG_FIX` | **MR B1** (`d7e13cca`) |
| **G2-09** | `FaserActsKalmanFilter/src/FaserActsKalmanFilterAlg.cxx` `[P55+Post][!529]` | 旧算法不支持旋转且在 `execute()` 调 `initialize()`（`H-3`） | `MR A C8` 保留 `geometryRotation` `ATH_MSG_FATAL` 守卫并清理 `execute()` 内错误调用 | `STILL_REQUIRED` | **MR A** (`96f0ec50` C8) |
| **G2-10** | `FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx` `[P55+Post]` | `!529` 持久化旋转 `Trk::Track` 破坏 11+ 消费者；前版 Option I 导致 OFF 后向/P3/POCA 漂移与旧 xAOD `10,000×` POCA 崩塌；`master` 有堆泄漏与 `nMeasurements()-5` 无符号下溢 | **MR A C8**：实现 **Option II**（`!isRotated` 精确逐位 passthrough，`isRotated` 调 `localPreservingActsToGeoModelCovariance`）+ 栈 `FitQualityOnSurface` + `std::max(0, int(nMeas)-5)` 修下溢 | `STILL_REQUIRED` | **MR A** (`96f0ec50` C8) |
| **G2-11** | `FaserActsKalmanFilter/src/KalmanFitterTool.h` `[Post]` | 缺 `getParametersFromTrack(gctx, ...)` 与 native `TrackProxy` `fit()` / `RefitTransportMode` 属性 | **MR A C8** 更新上下文签名；**MR B1** 增加 `RefitTransportMode`、`FullMatrixSeedInflation`、native `fit(TrackProxy)` 与 `m_transportPropagator` | `INDEPENDENT_BUG_FIX` | **MR A** (`96f0ec50` C8) + **MR B1** (`d7e13cca`) |
| **G2-12** | `FaserActsKalmanFilter/src/KalmanFitterTool.cxx` `[P55+Post][!529]` | (1) 3 处 `getMeasurementsFromTrack` 先解引用 `clusterOnTrack->prepRawData()` 再判空 + `std::move` 后使用（`H-1`）；(2) `!529` 漏旋 `getUnbiasedResidualImpl` 且违背 GeoModel 持久化；(3) `master` 双重对角膨胀、未输运、无 IFT 钳位、独立 B1-1 `loc0` 反转与 B1-6 残差污染 | **MR B0**：修复 3 处空指针解引用前移与 use-after-move；**MR A C8**：实现 **Option II**（`!isRotated` 逐位匹配 `master`，`isRotated` 用 `localPreservingGeoModelToActsCovariance`）+ 旋转 `getUnbiasedResidualImpl`；**MR B1**：单次整矩阵缩放、`m_transportPropagator` 输运 + 钳位、native `fit(TrackProxy)`、修 `B1-1`/`B1-2`/`B1-6` 并按 Phase F-v2 Part 1 策略冻结默认值 | `REGRESSION_FIX` | **MR B0** (`5420395e`) + **MR A** (`96f0ec50` C8) + **MR B1** (`d7e13cca`) |
| **G2-13** | `FaserActsKalmanFilter/src/KalmanFitterHelpers.h` `[P55+Post]` | 协方差缩放与边界钳位逻辑需可单测 | **MR B1**：精简整合（209 行），含 `clampBeamCoordToConfinedGeometry`（带 `B1-4` `<= firstHitZ - 0.1 mm` 保护）替代已删除的 `FaserActsTrackTransport.h` | `INDEPENDENT_BUG_FIX` | **MR B1** (`d7e13cca`) |
| **G2-14** | `FaserActsKalmanFilter/src/TrackFitterFunction.h` `[Post]` | `!530` `z < -2000` 100% 漏排 IFT；`FaserActsOutlierFinder` 读更新前恒 0 的 `state.chi2()`；`eBoundPhi` 周期包裹未检投影行（`B1-7`） | **MR B1**：`UseStationIdForIFT=true`（`station(id)==0` + `z < -100` 回退）与 `UsePreUpdateInnovationChi2=true`（`radian_sym` + 投影行守卫 `B1-7` + `LDLT`）常开 | `REGRESSION_FIX` | **MR B1** (`d7e13cca`) |
| **G2-15** | `FaserActsKalmanFilter/src/TrackFitterFunction.cxx` `[Post]` | 删除已内联至 `.h` 的旧缺陷模板 | 归 **MR B1** | `INDEPENDENT_BUG_FIX` | **MR B1** (`d7e13cca`) |
| **G2-16** | `FaserActsKalmanFilter/src/TrackFinderFunction.h` `[Post]` | Eigen plugin include 序保护 | 归 **MR B1**（核实 `6127061e..d7e13cca` 实际包含，纠正旧文档误记为 Dropped） | `INDEPENDENT_BUG_FIX` | **MR B1** (`d7e13cca`) |
| **G2-17** | `FaserActsKalmanFilter/src/CKF2.h` `[P55+Post]` | 缺互斥 refit 计数器、死 `m_fitter`、`static TrackInfo::nClusters` MT 竞争、可选隔离平滑属性 | **MR B0**：4 个互斥 refit 计数器；**MR B2**：删死 `m_fitter` 与静态成员；**MR B1**：native refit 属性；**MR D**：`IsolateCandidateSmoothing` 属性 | `INDEPENDENT_BUG_FIX` | **MR B0** (`5420395e`) + **MR B2** (`6127061e`) + **MR B1** (`d7e13cca`) + **MR D** (`74a3e030` D2) |
| **G2-18** | `FaserActsKalmanFilter/src/CKF2.cxx` `[P55+Post][!529]` | `nSeed - 1 == UINT_MAX` 溢出（`B2-C1`）、`NaN chi2` 排序、日志漏计 refit 状态、硬编码 `<= 12` 忽略 `MinNumberMeasurements`（`B2-1`，须保持 `<=` 以阻断三站 `6+6=12` 嵌合鬼径迹）、native refit、多候选平滑覆写 | **MR B0**：修 `seedNumber(track)=iseed`、`NaN`-safe 排序、4 个互斥 refit 计数器及 `finalize()` 闭合检查；**MR A**：沿用 `!529` 磁场上下文；**MR B2**：接线 `MinNumberMeasurements`（默认 `12`，`<= 0` 钳位 `0UL`）并保持 `<= minSecondaryMeasurements` 剔除三站 `6+6=12` 嵌合鬼径迹（同时无条件保留 `allTracks.front()` 兼容 2-station / Pilot Data）+ `std::move`/`pop_front`；**MR B1**：`RefitTransportMode=2` native `TrackProxy` refit；**MR D**：`IsolateCandidateSmoothing` | `PARTIALLY_IMPLEMENTED` | **MR B0** (`5420395e`) + **MR A** (`!529`) + **MR B2** (`6127061e`) + **MR B1** (`d7e13cca`) + **MR D** (`74a3e030` D2) |
| **G2-19** | `FaserActsKalmanFilter/src/CircleFit.cxx` `[Post]` | 共线/TeV+ 三点 Taubin 拟合产生 `NaN`（`110051` 750 条）破坏排序 | 归 **MR B2**：2-pass 中心化 `Cov_xy` + 稳定 Newton/`DET` 守卫 + 退化 `r==0` | `INDEPENDENT_BUG_FIX` | **MR B2** (`6127061e`) |
| **G2-20** | `FaserActsKalmanFilter/src/LinearFit.h` `[Post]` | 零方差/共点/垂直线产生 `NaN` | 归 **MR B2**：有限性/退化守卫与 `Eigen/Eigenvalues` | `INDEPENDENT_BUG_FIX` | **MR B2** (`6127061e`) |
| **G2-21** | `FaserActsKalmanFilter/src/CircleFitTrackSeedHelpers.h` `[P55+Post]` | 无状态去重防死循环、稠密索引、20 TeV 回退、可选切线与有效 B 场（含 `D1-1` 极斜率回退缺陷） | **MR B2**（367 行核心 bugfix helpers）；**MR D** `D1` 叠加 `UseLocalTangent`（加 `hasSafeDirectionZ` 守卫修 `D1-1`）与 `SeedBFieldTesla` | `INDEPENDENT_BUG_FIX` | **MR B2** (`6127061e`) + **MR D** (`1f814219` D1) |
| **G2-22** | `FaserActsKalmanFilter/src/CircleFitTrackSeedTool.h` `[P55+Post][!529]` | `static` `s_indexMap`/`s_spacePointMap` 4 线程 `SIGSEGV`；`Seed` POD 未初始化 | **MR A** 沿用 `!529` 4 参 `get_params`；**MR B2** 去静态化与 POD 初始化；**MR D** 增可选调优属性 | `PARTIALLY_IMPLEMENTED` | **MR A** (`!529`) + **MR B2** (`6127061e`) + **MR D** (`1f814219` D1) |
| **G2-23** | `FaserActsKalmanFilter/src/CircleFitTrackSeedTool.cxx` `[P55+Post][!529]` | 旋转 `m_initialSurface`；MT 崩溃；`go()` 校验前判 `seeds.size()<2` 阻断降站回退（`B2-C2`）；`Segment` 内嵌 $O(N^2)$ 重复与空指针（`B2-2`）；masked 测点早推（`B2-3`）；可选调优 | **MR A C9** 旋转 `m_initialSurface`；**MR B2** 去静态、修 `B2-C2` 有效种子过滤后再回退、修 `B2-2` $O(N^2)$ 循环外移与判空、修 `B2-3`、`std::sqrt(std::max(0.0,...))` 与正定协方差初始化校验；**MR D** `D1` 叠加可选调优 | `PARTIALLY_IMPLEMENTED` | **MR A** (`7fae79ff` C9) + **MR B2** (`6127061e`) + **MR D** (`1f814219` D1) |
| **G2-24** | `FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.h` `[Post]` | `m_outputTree` 未初始化；Eigen include 序 | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`5e9777c8`) |
| **G2-25** | `FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.cxx` `[Post]` | 不支持旋转；`save=true` 重置；哨兵/NaN 穿透；L247 `|deri_x_x-1.0|<=2.0` 误拒 180° 翻转模块（`B3-7`）；未护 `sqrt`；选轨前 `trackid++` | **MR A C9** 保留 `geometryRotation` `ATH_MSG_FATAL` 守卫；**MR B3** 完整关闭 Round 3 与 `B3-7`（对称 `|deri_x_x|<=3.0`、`safeError`、选轨通过后递增 `trackid`） | `INDEPENDENT_BUG_FIX` | **MR A** (`7fae79ff` C9) + **MR B3** (`5e9777c8`) |
| **G2-26** | `FaserActsKalmanFilter/src/RootSeedWriteTool.h` `[P55+Post][!529]` | 裸指针 `m_outputFile`/`m_outputTree` 未初始化（`W-6`） | **MR A** 沿用 `!529`；**MR B3** 补 `{nullptr}` 与按需 MC `ReadHandleKey` 初始化（`B3-8`） | `INDEPENDENT_BUG_FIX` | **MR A** (`!529`) + **MR B3** (`5e9777c8`) |
| **G2-27** | `FaserActsKalmanFilter/src/RootSeedWriteTool.cxx` `[P55+Post][!529]` | 缺 `m_t_p`/`m_t_pT` clear（`W-1`）、`production_vertex()` 崩溃（`W-2`）、实测 `*simData` 崩溃（`W-3`）、`clusters[i]` 越界（`B3-2`）、旋转系 `pT`/`eta` 错算（`W-4`/`AB-1`）、`nMajorityHits` 分母错（`B3-8`）、`int NaN==0`（`B3-4`） | **MR A** 沿用 `!529`；**MR B3** 一次修复全部 `W-1..W-4`/`B3-2`/`B3-4`/`B3-8`/`AB-1`，接入 `TruthExtrapolationHelpers.h` 与 GeoModel 帧 `pT`/`eta` | `INDEPENDENT_BUG_FIX` | **MR A** (`!529`) + **MR B3** (`5e9777c8`) |
| **G2-28** | `FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.h` `[P55+Post][!529]` | 裸指针未初始化（`W-6`） | **MR A** 沿用 `!529`；**MR B3** 补 `{nullptr}` 与条件 handle 初始化 | `INDEPENDENT_BUG_FIX` | **MR A** (`!529`) + **MR B3** (`5e9777c8`) |
| **G2-29** | `FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` `[P55+Post][!529]` | `identifierMap->at(id)` `--noIFT` 抛异常（`B3-1`）、空 `cluster` 崩溃（`B3-C2`）、`production_vertex()` 崩溃（`W-2`）、`float NaN->int` UB（`B3-3`）、`int NaN==0`（`B3-4`）、未护 `effectiveProjector/Calibrated`（`B3-5`）、实测/外推失步（`W-3`）、旋转系 `pT`/`eta`/混合帧（`W-4`/`AB-1`） | **MR A** 沿用 `!529`；**MR B3** 彻底关闭全部上述缺陷，统一经 `TruthExtrapolationHelpers.h` 与 GeoModel 帧输出 | `INDEPENDENT_BUG_FIX` | **MR A** (`!529`) + **MR B3** (`5e9777c8`) |
| **G2-30** | `FaserActsKalmanFilter/src/TruthExtrapolationHelpers.h` `[Post]` | 重复不一致的真值外推逻辑 | 归 **MR B3**（121 行，支持 `geomodelToActs` 与符号不变导航） | `INDEPENDENT_BUG_FIX` | **MR B3** (`5e9777c8`) |
| **G2-31** | `FaserActsKalmanFilter/src/TruthPDGHelpers.h` `[P55+Post]` | 11 行冗余局部转发头 | **REMOVED**：调用方直接包含 `TrackingTruthUtils/TruthPDGHelpers.h` | `REMOVED` | **REMOVED** |
| **G2-32** | `FaserActsKalmanFilter/CMakeLists.txt` `[P55+Post]` | 按分支注册各自单测，避免并列冲突 | 沿线性栈依次追加：**MR B3** (`RootSummaryAndSeedWriter_test`, `RootAlignmentDerivatives_test`) → **MR B2** (`CircleFitTrackSeedFixes_test`) → **MR B1** (`KalmanFitterCovarianceInflation_test`) → **MR D** (`CandidateIsolatedSmoothing_test`) | `STILL_REQUIRED` | **MR B3** → **MR B2** → **MR B1** → **MR D** |
| **G2-33** | `FaserActsKalmanFilter/test/CandidateIsolatedSmoothing_test.cxx` `[P55+Post]` | 前版仅测 `jac=Identity` 且未测非 SPD 回滚（`D2-1`/`N-25`） | 归 **MR D** `D2`（423 行）：新增非单位输运雅可比测试与负对角/非 SPD `Eigen::LDLT` 原子回滚测试 | `OPTIONAL_FEATURE` | **MR D** (`74a3e030` D2) |
| **G2-34** | `FaserActsKalmanFilter/test/CircleFitTrackSeedFixes_test.cxx` `[P55+Post]` | 前版缺多 seed `trackGroup`、`isValid` 后回退、$O(N^2)$ `Segment`、4 线程并发、次级径迹 `<= 12` 嵌合鬼径迹剪枝覆盖（`N-25`） | **MR B2** 补齐上述全部核心/MT/回归单测（含 `testSecondaryTrackPruningB21`）；**MR D** `D1` 追加局部切线极斜率回退与配置校验用例 | `INDEPENDENT_BUG_FIX` | **MR B2** (`6127061e`) + **MR D** (`1f814219` D1) |
| **G2-35** | `FaserActsKalmanFilter/test/KalmanFitterCovarianceInflation_test.cxx` `[P55+Post]` | 前版缺 B1-1/B1-2/B1-6 及真实非零磁场与旋转测试（`N-25`） | 归 **MR B1**：补充真实磁场/旋转 `fit`、`removeIFTClusters` 无 $\chi^2$ 污染、`B1-1`/`B1-2`/`B1-7` 闭环测试 | `INDEPENDENT_BUG_FIX` | **MR B1** (`d7e13cca`) |
| **G2-36** | `FaserActsKalmanFilter/test/test_alignment_derivatives_frame.py` `[Post]` | 652 行臃肿 Python 桩 | **ARCHIVED**：由 `MR B3` 原生 C++ `RootAlignmentDerivatives_test.cxx` 替代 | `ARCHIVED` | **ARCHIVED** |
| **G2-37** | `FaserActsKalmanFilter/test/test_config_flags_and_priors.py` `[Post]` | 451 行测试已废弃 `TrackingPreset` | **ARCHIVED**：随 `FaserActsConfigFlags.py` 废弃而归档 | `ARCHIVED` | **ARCHIVED** |

---

### 2.3 Group 3：`RootWriterTools` & `TrackingTruthUtils`（7 个原 `!523` 文件）

| ID | File | Original problem | Remediation v2 final disposition | Primary Status | Target MR（精确分支 & Commit） |
| --- | --- | --- | --- | --- | --- |
| **G3-01** | `RootWriterTools/CMakeLists.txt` `[Post]` | 注册 `RootTrajectoryStatesWriter_test` | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`5e9777c8`) |
| **G3-02** | `RootWriterTools/RootWriterTools/RootTrajectoryStatesWriterTool.h` `[P55][!529]` | 裸指针未初始化（`W-6`） | **MR A** 沿用 `!529`；**MR B3** 补 `{nullptr}` 与条件 MC handle 初始化 | `INDEPENDENT_BUG_FIX` | **MR A** (`!529`) + **MR B3** (`5e9777c8`) |
| **G3-03** | `RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx` `[P55+Post][!529]` | `rMax_fit[3]` 栈越界、双重 `new TTree`、`siHitMap.count()` 恒 `<=1`（`W-5`）、`q/p` `1000×` 与 `c*t` `299.79×` 单位错配、空 `cluster`/`element` 崩溃（`B3-C1`）、未护 `effectiveProjector/Calibrated`（`B3-5`）、实测状态向量失步、旋转系 `m_eta` 错算（`AB-1`） | **MR A** 沿用 `!529`；**MR B3** 彻底修复全部上述缺陷，抽取 `TrajectoryStateHelpers.h`（75 行，`Eigen::LDLT` SPD `eUnbiased`）并统一 GeoModel 帧 `pT`/`eta` | `INDEPENDENT_BUG_FIX` | **MR A** (`!529`) + **MR B3** (`5e9777c8`) |
| **G3-04** | `RootWriterTools/test/RootTrajectoryStatesWriter_test.cxx` `[Post]` | 前版缺空 `cluster`、缺 projector、实测同步与旋转 `pT`/`eta` 用例（`N-25`） | 归 **MR B3**：补齐全部缺失回归测试 | `INDEPENDENT_BUG_FIX` | **MR B3** (`5e9777c8`) |
| **G3-05** | `TrackingTruthUtils/CMakeLists.txt` `[Post]` | 缺 `TruthUtils`、`ActsCore` 链接与单测注册 | 归 **MR B3**：链接 Athena `TruthUtils` + `ActsCore` 并注册 `TruthPDGHelpers_test` | `INDEPENDENT_BUG_FIX` | **MR B3** (`5e9777c8`) |
| **G3-06** | `TrackingTruthUtils/TrackingTruthUtils/TruthPDGHelpers.h` `[Post]` | 手写 switch 漏掉核碎片/重子/共振态，且对未列出中性粒子（含暗光子 `PDG=32`）误返回带电 `muon()`（`B3-6`） | 归 **MR B3**（166 行）：直接委托 Athena `TruthUtils/AtlasPID.h`（`MC::charge3`）与 `Acts::findMass` / `Acts::AnyCharge`，精准处理 `PDG=32`、$J/\psi$、核碎片（$\alpha$, $^{184}$W）、$\Delta^{++}$、`INT_MIN` | `INDEPENDENT_BUG_FIX` | **MR B3** (`5e9777c8`) |
| **G3-07** | `TrackingTruthUtils/test/TruthPDGHelpers_test.cxx` `[Post]` | 补齐 `PDG=32`、核碎片、重子、边界单测 | 归 **MR B3** | `INDEPENDENT_BUG_FIX` | **MR B3** (`5e9777c8`) |

---

### 2.4 Group 4：`NtupleDumper`、`FaserActsVertexing`、`Reconstruction` & `CalypsoConfiguration`（16 个原 `!523` 文件）

| ID | File | Original problem | Remediation v2 final disposition | Primary Status | Target MR（精确分支 & Commit） |
| --- | --- | --- | --- | --- | --- |
| **G4-01** | `Control/CalypsoConfiguration/python/AllConfigFlags.py` `[P55+Post]` | 未挂载 `FaserActsGeometryConfigFlags`；`_moduleExists` 依赖废弃 `six` | **MR A C7**：改用 `importlib.util.find_spec` 并正式挂载 `FaserActsGeometryConfigFlags` | `STILL_REQUIRED` | **MR A** (`6cea44b9` C7) |
| **G4-02** | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py` `[P55+Post][!529]` | (1) L211 `{args.config}` 崩溃；(2) `!529` L220 `addFlag` 冲突 | **MR B0** 修复 L211 `{args.cond}`（0 冲突）；**MR A C7** 保留 `--rotateACTS` 并改为直接赋值 | `PARTIALLY_IMPLEMENTED` | **MR B0** (`5420395e`) + **MR A** (`6cea44b9` C7) |
| **G4-03** | `Control/CalypsoExample/Reconstruction/CMakeLists.txt` `[Post]` | 缺旋转重建 CTest | **MR A C10** 注册 `ProdRecoPilotTracksRotated` | `OPTIONAL_FEATURE` | **MR A** (`a44e6faa` C10) |
| **G4-04** | `Control/CalypsoExample/Reconstruction/test/test_reconstruction.py` `[Post]` | 前版未检 `mom.z()>0`、`covariance()`、`fitQuality()` 与后向径迹（`N-24`） | **MR A C10** 强化校验：`mom.z()>0`、$|p_z|>|p_y|$、SPD `covariance()`、`numberDoF>=0`、`chiSquared>=0` 与后向集合核验 | `OPTIONAL_FEATURE` | **MR A** (`a44e6faa` C10) |
| **G4-05** | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.h` `[Post]` | 含已废弃 `LegacyRotatedTrackInput` 与独立 schema 成员 | **ARCHIVED**：删除过渡层后 `NtupleDumperAlg.h` 相对 `master` 0 改动 | `ARCHIVED` | **ARCHIVED** |
| **G4-06** | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx` `[P55+Post][!529]` | `!529` 改 ±406 行仍留 `PixelPreshower // TODO`、4-st `VetoNu` 固定 Backward 与 POCA 损坏 | **MR A C8**：全量切至 `IFaserActsExtrapolationTool::propagateToGeoModelZ/Plane`（vs `master` `+65/-144` 净删 79 行；vs `!529` `+111/-300` 净删 189 行，0 行旋转分支，自动修复 PixelPS、4-st `VetoNu` 与 POCA） | `STILL_REQUIRED` | **MR A** (`96f0ec50` C8) |
| **G4-07** | `PhysicsAnalysis/NtupleDumper/src/NtupleTrackIndexing.h` `[Post]` | 引入新 PHYS ntuple schema 分支 | **ARCHIVED**：与旋转/修复解耦，留待物理组独立审阅 schema | `ARCHIVED` | **ARCHIVED** |
| **G4-08** | `PhysicsAnalysis/NtupleDumper/test/NtupleTrackIndexing_test.cxx` `[Post]` | 配套 G4-07 | **ARCHIVED** | `ARCHIVED` | **ARCHIVED** |
| **G4-09** | `PhysicsAnalysis/NtupleDumper/python/NtupleDumperConfig.py` `[Post]` | 未显式装配 `VertexingTool` 的 `TrackingGeometryTool`/`ExtrapolationTool` | **MR A C8** 显式装配 `VertexingTool`，删 `LegacyRotatedTrackInput` | `STILL_REQUIRED` | **MR A** (`96f0ec50` C8) |
| **G4-10** | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` `[P55+Post]` | (1) 4-st `merge` 键名错且未传 `**merge_kwargs`（`C-1`）；(2) L408 传已删 `DoOverflowFilter` 致 3/3 实数据崩溃（`C-2`）；(3) 缺 `--rotateACTS` | **MR B0** 修复 (1)(2) 与 L225 `f""`（零冲突）；**MR A C8** 仅增 `--rotateACTS` 透传 | `INDEPENDENT_BUG_FIX` | **MR B0** (`5420395e`) + **MR A** (`96f0ec50` C8) |
| **G4-11** | `PhysicsAnalysis/NtupleDumper/CMakeLists.txt` `[Post]` | 注册 CLI 与跨帧 roundtrip 测试 | **MR B0** 注册 `test_faser_ntuple_maker_cli.py`；**MR A C10** 注册 `test_ntuple_frame_roundtrip.py` | `STILL_REQUIRED` | **MR B0** (`5420395e`) + **MR A** (`a44e6faa` C10) |
| **G4-12** | `PhysicsAnalysis/NtupleDumper/test/test_ntuple_frame_roundtrip.py` `[Post]` | 前版在真空运行（`N-05`）、0 个有效 POCA 顶点即 PASS（`§2.3`）、`TI12Data05` 崩溃（`H-2`） | **MR A C10** 重写为 479 行 fail-closed 测试：显式加载 CVMFS 材料图、覆盖 `reco_off` 与 `reco_on` 双向读回、强制 `n_valid_vertices >= 1`（真双轨有效 POCA 正例）与 `!= 999999` 有限掩码相等、支持 `TI12Data05` 动态 PixelPreshower 分支 | `STILL_REQUIRED` | **MR A** (`a44e6faa` C10) |
| **G4-13** | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.h` `[P55+Post]` | 4 个 `mutable` 成员导致 MT 竞争；历史对角加权近似未准确文档化 | **MR A C8** 移除全部 `mutable` 成员，并在注释中明确记录校验完整 2×2 SPD 且保留历史对角加权以维持 OFF 逐位兼容 | `STILL_REQUIRED` | **MR A** (`96f0ec50` C8) |
| **G4-14** | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.cxx` `[P55+Post]` | `!529` 旋转下 POCA 损坏；`i < nSteps-1` 越界；仅检对角元未检 `det > 0`（`E-3`）；前版 Option I 破坏旧 xAOD POCA | **MR A C8** 实现 **Option II**（`!isRotated` 逐位匹配 `master`，`isRotated` 用 `localPreservingGeoModelToActsCovariance`）+ `isPositiveDefinite2x2`（`covXX > 0 && covYY > 0 && det > 0`）+ 安全边界 `i + 1 < size()` | `STILL_REQUIRED` | **MR A** (`96f0ec50` C8) |
| **G4-15** | `Tracking/Acts/FaserActsVertexing/CMakeLists.txt` `[Post]` | 注册已合并入 `FaserActsFrameTransforms_test.cxx` 的重复测试 | **REMOVED**：POCA 2×2 SPD 与协方差单元测试已整合至 `FaserActsFrameTransforms_test.cxx` | `REMOVED` | **REMOVED** |
| **G4-16** | `Tracking/Acts/FaserActsVertexing/test/PointOfClosestApproachTransport_test.cxx` `[Post]` | 486 行含废弃 legacy 分支的重复测试 | **REMOVED**：精简后的 SPD/Option II 覆盖合并入 `MR A C10` `FaserActsFrameTransforms_test.cxx` | `REMOVED` | **REMOVED** |

---

### 2.5 Group 5：Remediation v2 新增/首改 30 文件 + 2 个 `!529` 回退文件 + 3 个 Follow-up 文件（35 文件）

| ID | File | 来源类别 | 变更摘要与修复缺陷 | Target MR |
| --- | --- | --- | --- | --- |
| **N01** | `PhysicsAnalysis/NtupleDumper/test/test_faser_ntuple_maker_cli.py` | `[Rem-v2]` 新增 | 151 行原生 CLI 回归测试，覆盖实数据无 `DoOverflowFilter` 与 4-st `merge` kwargs 核验（`C-1`/`C-2`） | **MR B0** (`5420395e`) |
| **N02** | `Tracking/Acts/ActsInterop/ActsInterop/CurvilinearCovarianceTransforms.h` | `[Rem-v2]` 新增 | 412 行通用 $SO(3)$ 变换头：Option II `localPreservingActsToGeoModelCovariance` / `localPreservingGeoModelToActsCovariance` + `R=I` 快速路径 + 精确 `athenaCurvilinearBasis` / `parallacticRotation` / `signedPlaneNavigationDirection` | **MR A** (`96f0ec50` C8) |
| **N03** | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/MaterialMapJsonNormalization.h` | `[Rem-v2]` 新增 | 79 行共享规范化头：处理 ACTS `v32.0.2` 列主序旋转矩阵转置及 `"rotation": null` Identity（同时覆盖 `Surfaces` 与 `Volumes`） | **MR C1** (`cf4cf105`) |
| **N04** | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/TransformingJsonMaterialDecorator.h` | `[Rem-v2]` 新增 | 208 行 **Option 2B-Slim** 内存材料装饰器：`.json` 校验、exact GID `approach==1` 强制 `|z_map - z_srf| <= 5 mm`（阻断 `FASER-01` `-1200 mm` 错站碰撞）、唯一 z-fallback（`FASERNU-05 12/12`, `FASER-01 9/9`） | **MR A** (`6cea44b9` C7) |
| **N05** | `Tracking/Acts/FaserActsGeometry/doc/material_map_regeneration.md` | `[Rem-v2]` 新增 | 材料图重生成与 CVMFS 发布操作指南 | **MR C1** (`cf4cf105`) |
| **N06** | `Tracking/Acts/FaserActsGeometry/python/FaserActsMaterialMapping_jobOptions.py` | `[Rem-v2]` 首改 | 修复 `M-4`：删除不存在的 `ActsMaterialStepConverterToolCfg` 导入、传 `configFlags` 至 `ActsMaterialJsonWriterToolCfg`、修 `processNonMaterial` 大小写 | **MR C1** (`cf4cf105`) |
| **N07** | `Tracking/Acts/FaserActsGeometry/python/FaserActsWriteTrackingGeometryConfig.py` | `[Rem-v2]` 首改 | 修复 `M-4`：绑定 `TrackingGeometryTool` 与 `processNonMaterial` 大小写 | **MR C1** (`cf4cf105`) |
| **N08** | `Tracking/Acts/FaserActsGeometry/python/FaserActsWriteTrackingGeometryConfigNew.py` | `[Rem-v2]` 首改（`!531`） | 修复 `M-4`：绑定 `TrackingGeometryTool` 与 `processNonMaterial`（与 `MR A C7` 正式注册 flag 配合全面兼容 `!531`） | **MR C1** (`cf4cf105`) |
| **N09** | `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationAlg.cxx` | `[Rem-v2]` 首改 | 修复 `E-4`：用平面起始面 `makeGeoModelPlaneSurface` 替代退化束流轴 `PerigeeSurface` 并记录实际 `(x0, y0, 0)` 起点 | **MR A** (`96f0ec50` C8) |
| **N10** | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialJsonWriterTool.cxx` | `[Rem-v2]` 首改 | 接入 `IFaserActsTrackingGeometryTool` 提供名义 `gctx`（消除 `bad_any_cast`）+ `MaterialMapJsonNormalization.h` 行主序规范化 | **MR C1** (`cf4cf105`) |
| **N11** | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialJsonWriterTool.h` | `[Rem-v2]` 首改 | 声明 `m_trackingGeometryTool` 句柄（配套 N10） | **MR C1** (`cf4cf105`) |
| **N12** | `Tracking/Acts/FaserActsGeometry/test/MaterialMapMapping_test.cxx` | `[Rem-v2]` 新增 | 测试 ACTS v32 `Surfaces` & `Volumes` 行主序与 `"rotation": null` 规范化闭环 | **MR C1** (`cf4cf105`) |
| **N13** | `Tracking/Acts/FaserActsGeometry/test/test_material_mapping_configs.py` | `[Rem-v2]` 新增 | 测试 `ActsMaterialMapping` 与 `FaserActsWriteTrackingGeometryConfig{,New}` 配置及初始化闭环（防 `M-4` 回归） | **MR C1** (`cf4cf105`) |
| **N14** | `Tracking/Acts/FaserActsGeometry/test/test_validate_material_map.py` | `[Rem-v2]` 新增 | 测试 `validate_or_rotate_material_map.py` 的 `value.transform` 旋转、非硅面豁免、CLI 退出码与真实 CVMFS JSON | **MR C1** (`cf4cf105`) |
| **N15** | `Tracking/Acts/FaserActsGeometryInterfaces/FaserActsGeometryInterfaces/IFaserActsExtrapolationTool.h` | `[Rem-v2]` 首改 | **Option 4C ABI**：保持 `(1, 0)` 与 6 个原有虚槽字节完全不变，以**非虚 inline** 方式新增 `GeoModelExtrapolationState` 与 `propagateToGeoModelPlane/Z`（支持 `Acts::AnyCharge`） | **MR A** (`96f0ec50` C8) |
| **N16** | `Tracking/Acts/FaserActsKalmanFilter/src/CandidateSmoothingHelpers.h` | `[Rem-v2]` 新增 | 112 行独立隔离平滑 helper，含 `Eigen::LDLT` SPD 校验与失败原子回滚（`D2-1`） | **MR D** (`74a3e030` D2) |
| **N17** | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFit.h` | `[Rem-v2]` 首改 | 配套 `CircleFit.cxx` 共线退化声明清理 | **MR B2** (`6127061e`) |
| **N18** | `Tracking/Acts/FaserActsKalmanFilter/src/WriterDiagnosticHelpers.h` | `[Rem-v2]` 新增 | 80 行共享诊断 writer 坐标与安全校验 helper | **MR B3** (`5e9777c8`) |
| **N19** | `Tracking/Acts/FaserActsKalmanFilter/test/RootAlignmentDerivatives_test.cxx` | `[Rem-v2]` 新增 | 测试 `RootAlignmentDerivativesWriterTool` 180° 翻转模块 `deri_x_x=-1.005` 接纳、哨兵拦截与 `safeError`（`B3-7`/`N-09`） | **MR B3** (`5e9777c8`) |
| **N20** | `Tracking/Acts/FaserActsKalmanFilter/test/RootSummaryAndSeedWriter_test.cxx` | `[Rem-v2]` 新增 | 测试 `identifierMap` 缺 IFT、空 `production_vertex()`、`m_t_charge` 无 UB、`m_t_p`/`m_t_pT` 跨事件清空与 `clusters[i]` 越界保护 | **MR B3** (`5e9777c8`) |
| **N21** | `Tracking/Acts/FaserActsPatternRecognition/src/ActsTrackSeedTool.cxx` | `[Rem-v2]` 首改 | 修复 `A-2`：在已编译但未适配旋转的模式识别工具 `initialize()` 加入 `geometryRotation` `ATH_MSG_FATAL` 守卫 | **MR A** (`6cea44b9` C7) |
| **N22** | `Tracking/Acts/FaserActsPatternRecognition/src/ClusterTrackSeedTool.cxx` | `[Rem-v2]` 首改 | 同 N21（`A-2` 未适配旋转 `ATH_MSG_FATAL` 守卫） | **MR A** (`6cea44b9` C7) |
| **N23** | `Tracking/Acts/FaserActsPatternRecognition/src/MultiTrackFinderTool.cxx` | `[Rem-v2]` 首改 | 同 N21（`A-2` 未适配旋转 `ATH_MSG_FATAL` 守卫） | **MR A** (`6cea44b9` C7) |
| **N24** | `Tracking/Acts/FaserActsPatternRecognition/src/MyTrackSeedTool.cxx` | `[Rem-v2]` 首改 | 同 N21（`A-2` 未适配旋转 `ATH_MSG_FATAL` 守卫） | **MR A** (`6cea44b9` C7) |
| **N25** | `Tracking/Acts/FaserActsPatternRecognition/src/ThreeStationTrackSeedTool.cxx` | `[Rem-v2]` 首改 | 同 N21（`A-2` 未适配旋转 `ATH_MSG_FATAL` 守卫） | **MR A** (`6cea44b9` C7) |
| **N26** | `Tracking/Acts/RootWriterTools/RootWriterTools/TrajectoryStateHelpers.h` | `[Rem-v2]` 新增 | 75 行共享状态残差/pull/`Eigen::LDLT` SPD `eUnbiased` 计算 helper | **MR B3** (`5e9777c8`) |
| **N27** | `Tracking/Acts/TrackFinders/src/SegmentFitClusterTrackFinderTool.cxx` | `[Rem-v2]` 首改 | 修复 `A-2`：在已编译但未适配旋转的 TrackFinder 工具 `initialize()` 加入 `geometryRotation` `ATH_MSG_FATAL` 守卫 | **MR A** (`6cea44b9` C7) |
| **N28** | `Tracking/Acts/TrackFinders/src/SegmentFitTrackFinderTool.cxx` | `[Rem-v2]` 首改 | 同 N27（`A-2` 未适配旋转 `ATH_MSG_FATAL` 守卫） | **MR A** (`6cea44b9` C7) |
| **N29** | `Tracking/Acts/TrackFinders/src/TruthSeededTrackFinderTool.cxx` | `[Rem-v2]` 首改 | 同 N27（`A-2` 未适配旋转 `ATH_MSG_FATAL` 守卫） | **MR A** (`6cea44b9` C7) |
| **N30** | `Tracking/Acts/TrackFinders/src/TruthTrackFinderTool.cxx` | `[Rem-v2]` 首改 | 同 N27（`A-2` 未适配旋转 `ATH_MSG_FATAL` 守卫） | **MR A** (`6cea44b9` C7) |
| **G5-01** | `Tracking/Acts/TrackFinders/TrackFinders/TruthBasedInitialParameterTool.h` | `[!529 only]` | `MR A C7` 显式回退 `!529` 残留的 4 行无用 `#include`（相对 `43dc6000` 0 diff） | **MR A** (`6cea44b9` C7 归零) |
| **G5-02** | `Tracking/Acts/TrackFinders/src/TruthBasedInitialParameterTool.cxx` | `[!529 only]` | `MR A C7` 显式回退 `!529` 残留的 7 行死 diff（相对 `43dc6000` 0 diff） | **MR A** (`6cea44b9` C7 归零) |
| **G5-03/04** | `Tracker/TrackerRecAlgs/TrackerSegmentFit/src/SegmentFitAlg.{h,cxx}` | `[未改动]` | 上游既有 3 处可写 `static` 成员致 AthenaMT 4 线程 `46/200` 漂移（`max=8,412 mm`） | **Follow-up F1**（不混入本批 8-MR） |
| **G5-05** | `Tracking/TrkAlgorithms/src/MergeTracksAlg.cxx` | `[未改动]` | 上游既有 `BUG-M2..M5`（`!530` 四站合并缺陷） | **Follow-up F2**（不混入本批 8-MR） |

---

## 3. 原 `!523` 全部 104 文件机械核销表（104/104 = 100%）

> 严格按 `git diff --name-only dbe925de..92edaf0d` 字母序排列，每条记录的分支成员关系经由脚本直接对照最终 8 个冻结分支树与全栈合并树 `b97ed863f6a5` 核验。

| # | 原 `!523` 文件路径（`dbe925de..92edaf0d`） | Git | 原增删 | 最终状态与精确目标 MR |
| -: | --- | :-: | :-: | --- |
| 001 | `Control/CalypsoConfiguration/python/AllConfigFlags.py` | M | `+27/-12` | **MR A** (`C7`) |
| 002 | `Control/CalypsoExample/Reconstruction/CMakeLists.txt` | M | `+8/-0` | **MR A** (`C10`) |
| 003 | `Control/CalypsoExample/Reconstruction/scripts/faser_reco.py` | M | `+29/-4` | **MR B0** (`{args.cond}`) + **MR A** (`!529` + `C7` `--rotateACTS`) |
| 004 | `Control/CalypsoExample/Reconstruction/test/test_reconstruction.py` | M | `+255/-5` | **MR A** (`C10`) |
| 005 | `PhysicsAnalysis/NtupleDumper/CMakeLists.txt` | M | `+22/-1` | **MR B0** (`test_faser_ntuple_maker_cli`) + **MR A** (`C10` `test_ntuple_frame_roundtrip`) |
| 006 | `PhysicsAnalysis/NtupleDumper/python/NtupleDumperConfig.py` | M | `+25/-5` | **MR A** (`C8`) |
| 007 | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py` | M | `+36/-12` | **MR B0** (`DoOverflowFilter` + 4-st `merge`) + **MR A** (`C8` `--rotateACTS`) |
| 008 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx` | M | `+301/-235` | **MR A** (`C8`, vs `master` `+65/-144`, vs `!529` `+111/-300`) |
| 009 | `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.h` | M | `+6/-0` | **ARCHIVED**（删过渡/新 schema 后相对 `master` 0 diff） |
| 010 | `PhysicsAnalysis/NtupleDumper/src/NtupleTrackIndexing.h` | A | `+113/-0` | **ARCHIVED**（独立 ntuple schema 提案） |
| 011 | `PhysicsAnalysis/NtupleDumper/test/NtupleTrackIndexing_test.cxx` | A | `+180/-0` | **ARCHIVED**（配套 #010） |
| 012 | `PhysicsAnalysis/NtupleDumper/test/test_ntuple_frame_roundtrip.py` | A | `+684/-0` | **MR A** (`C10`, 479L fail-closed 实材料 + 真双轨 POCA 测试) |
| 013 | `Tracker/TrackerRecAlgs/OverlayRDO/src/OverlayRDOAlg.cxx` | M | `+4/-2` | **MR B0**（`clone()` + 完整空指针守卫） |
| 014 | `Tracker/TrackerRecAlgs/OverlayRDO/src/SelectRDOAlg.cxx` | M | `+4/-2` | **MR B0**（同 #013） |
| 015 | `Tracking/Acts/ActsInterop/ActsInterop/Measurement.h` | M | `+3/-1` | **MR B0**（按值持有 `MeasurementCalibrator`） |
| 016 | `Tracking/Acts/FaserActsGeometry/CMakeLists.txt` | M | `+89/-4` | **MR A** (`C7`/`C10`) + **MR C1**（材料映射/校验测试） |
| 017 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/CuboidVolumeBuilder.h` | M | `+6/-0` | **MR C2**（`std::vector<std::shared_ptr<const Acts::Surface>> approachSurfaces` + 动态层厚） |
| 018 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FASERMagneticFieldWrapper.h` | M | `+73/-24` | **MR A** (`!529` + `C7` `.linear()`/梯度/null/`allFinite`) |
| 019 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsAlignmentStore.h` | M | `+7/-2` | **REMOVED**（采纳 `!529` 无状态设计，兼容 `!534`） |
| 020 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsDetectorElement.h` | M | `+8/-7` | **MR A**（沿用 `!529` 前缀） |
| 021 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsFrameTransforms.h` | A | `+481/-0` | **REMOVED**（由 `MR A C8` `CurvilinearCovarianceTransforms.h` 412L 替代） |
| 022 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsGeometryContext.h` | M | `+14/-0` | **MR A**（沿用 `!529` `transformation()`/`beamAxis()`） |
| 023 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsLayerBuilder.h` | M | `+2/-0` | **MR C2** |
| 024 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserActsTrackTransport.h` | A | `+322/-0` | **REMOVED**（`MR B1` 改用 `m_transportPropagator` + `KalmanFitterHelpers.h`） |
| 025 | `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FaserJsonMaterialDecorator.h` | A | `+116/-0` | **REMOVED**（由 `MR A C7` Option 2B-Slim `TransformingJsonMaterialDecorator.h` 替代） |
| 026 | `Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz` | A | `Bin 2.27M` | **REMOVED**（全栈 0 二进制） |
| 027 | `Tracking/Acts/FaserActsGeometry/doc/geometry_rotation.md` | A | `+289/-0` | **MR A** (`C10`, 74L 精简开发者文档) |
| 028 | `Tracking/Acts/FaserActsGeometry/python/ActsGeometryConfig.py` | M | `+249/-34` | **MR A** (`C7`) + **MR C1**（`ActsMaterialJsonWriterToolCfg` 绑定） |
| 029 | `Tracking/Acts/FaserActsGeometry/python/FaserActsGeometryConfigFlags.py` | A | `+55/-0` | **MR A** (`C7`) |
| 030 | `Tracking/Acts/FaserActsGeometry/python/RotatedMaterialMap.py` | A | `+570/-0` | **REMOVED** |
| 031 | `Tracking/Acts/FaserActsGeometry/scripts/validate_or_rotate_material_map.py` | A | `+227/-0` | **MR C1**（469L，补 `value.transform` 与硅面范围校验） |
| 032 | `Tracking/Acts/FaserActsGeometry/src/CuboidVolumeBuilder.cxx` | M | `+105/-46` | **MR A**（`!529` 旋转）+ **MR C2**（`shared_ptr` + 动态包络） |
| 033 | `Tracking/Acts/FaserActsGeometry/src/FaserActsAlignmentCondAlg.cxx` | M | `+9/-1` | **MR A**（`!529` + `C7` 去 `gctx.release()` 泄漏） |
| 034 | `Tracking/Acts/FaserActsGeometry/src/FaserActsAlignmentStore.cxx` | M | `+6/-1` | **REMOVED**（配套 #019，兼容 `!534`） |
| 035 | `Tracking/Acts/FaserActsGeometry/src/FaserActsDetectorElement.cxx` | M | `+47/-22` | **MR A**（沿用 `!529` 前缀） |
| 036 | `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.cxx` | M | `+68/-24` | **MR A** (`C8`) |
| 037 | `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.h` | M | `+6/-2` | **MR A** (`C8`) |
| 038 | `Tracking/Acts/FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.cxx` | M | `+536/-54` | **MR A** (`!529` + `C10` 硅面材料实测验证) |
| 039 | `Tracking/Acts/FaserActsGeometry/src/FaserActsGeometryBoundaryTestAlg.h` | M | `+14/-1` | **MR A** (`C10`) |
| 040 | `Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx` | M | `+272/-99` | **MR B0** (`TB01` 守卫) + **MR A** (`!529`) + **MR C2**（0 重叠 + St0 原位保真） |
| 041 | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialMapping.cxx` | M | `+128/-72` | **MR C1** |
| 042 | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialMapping.h` | M | `+5/-0` | **MR C1** |
| 043 | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.cxx` | M | `+144/-64` | **MR C1** |
| 044 | `Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialTrackWriterSvc.h` | M | `+15/-5` | **MR C1** |
| 045 | `Tracking/Acts/FaserActsGeometry/src/FaserActsSurfaceMappingTool.cxx` | M | `+2/-1` | **MR C1** |
| 046 | `Tracking/Acts/FaserActsGeometry/src/FaserActsSurfaceMappingTool.h` | M | `+2/-0` | **MR C1** |
| 047 | `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometrySvc.cxx` | M | `+393/-35` | **MR A** (`C7` Option 2B-Slim + 逐站审计) + **MR C2** |
| 048 | `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometrySvc.h` | M | `+22/-2` | **MR A** (`!529`) + **MR C2** |
| 049 | `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometryTool.cxx` | M | `+31/-4` | **MR A** (`!529` + `C7` 无效 `rch` 抛异常) |
| 050 | `Tracking/Acts/FaserActsGeometry/src/FaserActsVolumeMappingTool.cxx` | M | `+3/-2` | **MR C1** |
| 051 | `Tracking/Acts/FaserActsGeometry/src/FaserActsVolumeMappingTool.h` | M | `+2/-0` | **MR C1** |
| 052 | `Tracking/Acts/FaserActsGeometry/src/FaserJsonMaterialDecorator.cxx` | A | `+444/-0` | **REMOVED**（由 Option 2B-Slim 替代） |
| 053 | `Tracking/Acts/FaserActsGeometry/src/FaserNominalAlignmentCondAlg.cxx` | M | `+12/-0` | **REMOVED**（未编译死代码，`MR A C7` 回退 `!529` 1 行至 0 diff） |
| 054 | `Tracking/Acts/FaserActsGeometry/test/ExternalInterfaceConsumer_test.cxx` | A | `+141/-0` | **REMOVED** |
| 055 | `Tracking/Acts/FaserActsGeometry/test/FaserActsFrameTransforms_test.cxx` | A | `+1741/-0` | **MR A** (`C10`, 590L) + **MR C2** |
| 056 | `Tracking/Acts/FaserActsGeometry/test/FaserActsGeometryBoundary_test.py` | M | `+110/-15` | **MR A** (`C10`) + **MR C2** |
| 057 | `Tracking/Acts/FaserActsGeometry/test/FaserActsServices_test.py` | A | `+648/-0` | **ARCHIVED** |
| 058 | `Tracking/Acts/FaserActsGeometry/test/test_rotated_material_map.py` | A | `+839/-0` | **REMOVED** |
| 059 | `Tracking/Acts/FaserActsGeometryInterfaces/FaserActsGeometryInterfaces/IFaserActsTrackingGeometrySvc.h` | M | `+5/-1` | **MR A** (`!529` + `C7` v1.1 尾槽升级) |
| 060 | `Tracking/Acts/FaserActsKalmanFilter/CMakeLists.txt` | M | `+36/-0` | **MR B3** → **MR B2** → **MR B1** → **MR D**（线性栈零冲突追加） |
| 061 | `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Alignment.py` | M | `+8/-20` | **MR A** (`C9`) + **MR B1** |
| 062 | `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py` | M | `+165/-79` | **MR A** (`C9`) + **MR B3** + **MR B1** + **MR D** (`D1`) |
| 063 | `Tracking/Acts/FaserActsKalmanFilter/python/FaserActsConfigFlags.py` | A | `+115/-0` | **REMOVED** |
| 064 | `Tracking/Acts/FaserActsKalmanFilter/python/FaserActsKalmanFilterConfig.py` | M | `+5/-0` | **MR B1**（旧未旋转专用配置，仅加 2 行注释说明未旋转范围并保留 `master` OFF-mode `covLoc0/1`；旋转门控 `covLoc0/1` 位于 `CKF2Config.py` 与 `TI12CKF2Config.py`） |
| 065 | `Tracking/Acts/FaserActsKalmanFilter/python/TI12CKF2Config.py` | M | `+59/-58` | **MR A** (`C9`) + **MR B3** + **MR B1** + **MR D** (`D1`) |
| 066 | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.cxx` | M | `+150/-83` | **MR B0** + **MR A** (`!529`) + **MR B2** + **MR B1** + **MR D** (`D2`) |
| 067 | `Tracking/Acts/FaserActsKalmanFilter/src/CKF2.h` | M | `+16/-34` | **MR B0** + **MR B2** + **MR B1** + **MR D** (`D2`) |
| 068 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFit.cxx` | M | `+172/-87` | **MR B2** |
| 069 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedHelpers.h` | A | `+472/-0` | **MR B2** (367L) + **MR D** (`D1`) |
| 070 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.cxx` | M | `+347/-260` | **MR A** (`!529` + `C9`) + **MR B2** + **MR D** (`D1`) |
| 071 | `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.h` | M | `+65/-36` | **MR A** (`!529`) + **MR B2** + **MR D** (`D1`) |
| 072 | `Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx` | M | `+114/-53` | **MR A** (`C8` Option II + 下溢/堆泄漏修复) |
| 073 | `Tracking/Acts/FaserActsKalmanFilter/src/FaserActsKalmanFilterAlg.cxx` | M | `+115/-59` | **MR A** (`!529` + `C8` fail-fast) |
| 074 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterHelpers.h` | A | `+86/-0` | **MR B1**（209L，含边界钳位 helper） |
| 075 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx` | M | `+690/-223` | **MR B0** (`H-1`) + **MR A** (`C8` Option II + 旋转无偏残差) + **MR B1** |
| 076 | `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.h` | M | `+38/-2` | **MR A** (`C8`) + **MR B1** |
| 077 | `Tracking/Acts/FaserActsKalmanFilter/src/LinearFit.h` | M | `+99/-9` | **MR B2** |
| 078 | `Tracking/Acts/FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.cxx` | M | `+209/-83` | **MR A** (`C9` 旋转 guard) + **MR B3**（含 `B3-7` 180° 翻转修复） |
| 079 | `Tracking/Acts/FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.h` | M | `+9/-4` | **MR B3** |
| 080 | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.cxx` | M | `+279/-387` | **MR A** (`!529`) + **MR B3** |
| 081 | `Tracking/Acts/FaserActsKalmanFilter/src/RootSeedWriteTool.h` | M | `+36/-25` | **MR A** (`!529`) + **MR B3** |
| 082 | `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` | M | `+302/-184` | **MR A** (`!529`) + **MR B3** |
| 083 | `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.h` | M | `+71/-52` | **MR A** (`!529`) + **MR B3** |
| 084 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFinderFunction.h` | M | `+3/-0` | **MR B1** |
| 085 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFitterFunction.cxx` | M | `+0/-23` | **MR B1** |
| 086 | `Tracking/Acts/FaserActsKalmanFilter/src/TrackFitterFunction.h` | M | `+118/-4` | **MR B1** |
| 087 | `Tracking/Acts/FaserActsKalmanFilter/src/TruthExtrapolationHelpers.h` | A | `+131/-0` | **MR B3**（121L） |
| 088 | `Tracking/Acts/FaserActsKalmanFilter/src/TruthPDGHelpers.h` | A | `+11/-0` | **REMOVED**（冗余转发头） |
| 089 | `Tracking/Acts/FaserActsKalmanFilter/test/CandidateIsolatedSmoothing_test.cxx` | A | `+389/-0` | **MR D** (`D2`, 423L 含非单位雅可比与 LDLT SPD 回滚测试) |
| 090 | `Tracking/Acts/FaserActsKalmanFilter/test/CircleFitTrackSeedFixes_test.cxx` | A | `+709/-0` | **MR B2** + **MR D** (`D1`) |
| 091 | `Tracking/Acts/FaserActsKalmanFilter/test/KalmanFitterCovarianceInflation_test.cxx` | A | `+1365/-0` | **MR B1** |
| 092 | `Tracking/Acts/FaserActsKalmanFilter/test/test_alignment_derivatives_frame.py` | A | `+652/-0` | **ARCHIVED** |
| 093 | `Tracking/Acts/FaserActsKalmanFilter/test/test_config_flags_and_priors.py` | A | `+451/-0` | **ARCHIVED** |
| 094 | `Tracking/Acts/FaserActsVertexing/CMakeLists.txt` | M | `+14/-0` | **REMOVED**（合并至 `FaserActsFrameTransforms_test`） |
| 095 | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.cxx` | M | `+153/-83` | **MR A** (`C8` Option II + 2×2 SPD 校验) |
| 096 | `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.h` | M | `+136/-17` | **MR A** (`C8` 去 `mutable` + 对角加权说明) |
| 097 | `Tracking/Acts/FaserActsVertexing/test/PointOfClosestApproachTransport_test.cxx` | A | `+486/-0` | **REMOVED**（核心测试并入 `FaserActsFrameTransforms_test.cxx`） |
| 098 | `Tracking/Acts/RootWriterTools/CMakeLists.txt` | M | `+14/-2` | **MR B3** |
| 099 | `Tracking/Acts/RootWriterTools/RootWriterTools/RootTrajectoryStatesWriterTool.h` | M | `+5/-2` | **MR A** (`!529`) + **MR B3** |
| 100 | `Tracking/Acts/RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx` | M | `+356/-220` | **MR A** (`!529`) + **MR B3** |
| 101 | `Tracking/Acts/RootWriterTools/test/RootTrajectoryStatesWriter_test.cxx` | A | `+653/-0` | **MR B3** |
| 102 | `Tracking/Acts/TrackingTruthUtils/CMakeLists.txt` | M | `+11/-2` | **MR B3** |
| 103 | `Tracking/Acts/TrackingTruthUtils/TrackingTruthUtils/TruthPDGHelpers.h` | A | `+245/-0` | **MR B3**（166L，`TruthUtils/AtlasPID.h` + `Acts::findMass`） |
| 104 | `Tracking/Acts/TrackingTruthUtils/test/TruthPDGHelpers_test.cxx` | A | `+347/-0` | **MR B3** |

---

*核销结论：原 `!523` 全部 `104/104` 文件（`83` 进最终栈 + `15 REMOVED` + `6 ARCHIVED`）与 Remediation v2 新增/首改 `30/30` 文件全部精确对应至最终 8-MR 零冲突全栈树 `43dc6000..b97ed863f6a5`（113 独立文件，0 二进制，0 遗漏）。*
