# MR !523 上游重叠、分歧与架构收敛分析（`03_UPSTREAM_OVERLAP_ANALYSIS.md`）

- **审计日期**：2026-12-30（Remediation v2 最终冻结版；含 `MR B2` `B2-1` `<= 12` 嵌合鬼径迹修复 `6127061e` 与全栈同步）
- **上游仓库**：`https://gitlab.cern.ch/faser/calypso`（`project_id = 57663`）
- **证据来源**：
  - [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)（8 个最终分支精确 diffstat 与 14 项补丁校验）
  - [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)（11/11 两两 + 1/1 全栈零冲突 `git merge-tree` 证明）
  - [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md)（独立审核 §1–§5）
  - [master_remediation_blueprint.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/master_remediation_blueprint.md)（Option II / Option 2B-Slim / Option 4C / `MR B0` 拆分架构证明）
  - [selfaudit_mra_mrc.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_mra_mrc.md)、[selfaudit_mrb_mrd.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_mrb_mrd.md)、[material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)

---

## 1. 权威上游拓扑与 MR 状态总览

### 1.1 关键分支与 MR 精确状态（截至 2026-12-29）

| 对象 / MR | 当前状态 | 作者 / 合入人 | 分支拓扑 (`source -> target`) | 关键 SHA（`base` / `head` / `merge`） | 净改动规模 | 与本重构的核心关系 |
| --- | --- | --- | --- | --- | :-: | --- |
| **`official/master`** | 活跃主干 | — | `faser/calypso:master` | HEAD `43dc6000bddc02c05a5526e468edddfbd5855d93`（2026-12-28） | — | Layer 1（`MR B0`、`MR A`）目标主干（已含 `!530`、`!531`、`!532`） |
| **MR !530** | `merged`（2026-12-18） | `papawan` / `coccaro` | `four-st-tracking-mr -> master` | base `dbc9e794` / head `894900f9` / merge `dbe925de` | `5f, +58/-195` | 重构 `KalmanFitterTool::getUnbiasedResidualImpl`、引入 `removeIFTClusters`（含 `z < -2000` 100% 漏排 IFT 缺陷）与 4-st `NtupleDumperAlg` 外推；导致远端 `!523` 合并冲突 |
| **MR !531** | `merged`（2026-12-28） | `papawan` / `coccaro` | `tracking-features-mr -> master` | base `dbe925de` / head `4a07728d` / merge `43dc6000` | `16f, +765/-6` | 新增 `ReadAlignment`、`AlignmentTrackFinder` 与 `FaserActsWriteTrackingGeometryConfigNew.py`；在 `!529` 下触发 `ActsGeometryConfig.py` `RuntimeError` 崩溃 |
| **MR !533** | **`merged`（2026-12-28，非 `master`）** | `papawan` / `coccaro` | `papawan/calypso:geometryRotation-beforeXingMerge -> faser/calypso:geometryRotation-beforeXingMerge` | base `78e1ce3c` / head `d4257d57` / merge `4c8acb1d` | 5 commits, 17 files | 已合入 `!529` 共享分支并由 Pawan 线性 rebase 至 `43dc6000`；确立 `FaserActsGeometryContext::transformation()`、`beamAxis()`、`--rotateACTS` 与双帧 CTest |
| **Draft MR !529** | `opened`（Draft，CI PASS `#16878415`） | `papawan`（assignee `sazhang`） | `faser/calypso:geometryRotation-beforeXingMerge -> master` | base `43dc6000` / head **`da076044d19beab5d42c056c2e353efb0aeaf0a4`** | 6 commits, `33f, +1,012/-393`, 0 bin | 上游几何旋转推进基线（`4af9b1df..da076044`）；作为 `MR A` 原样保留的 `0001..0006` 前缀，但自身缺失材料旋转、GeoModel `Trk::Track` 持久化、POCA、PixelPS 与旋转 `covPhi` |
| **Draft MR !534** | `opened`（Draft，CI FAIL） | `coccaro` | `athena-25-calypso-validation -> master` | base `331c6133` / head `abebda0a` | 7 commits, 36 files | Athena 25.0.82 迁移；原 `92edaf0d` 在 `FaserActsAlignmentStore.cxx` 上与之重叠 1 文件，本重构放弃该改动实现 **0 重叠** |
| **MR !523（远端已推）** | `opened`（`has_conflicts = True`） | `xcheng` | `xcheng/calypso:feat/georotation-tracking-mr -> master` | base `841f0218` / head **`ebadaa491aa556e1f6a3575bc3165ccec02f46d1`** | 11 commits, `55f, +4,416/-1,633`, 1 bin (`2.27 MB`) | 落后 `!530` 冲突；默认 ON 且持久化旋转 `Trk::Track` |
| **MR !523（本地全量）** | 本地冻结（`backup/original-mr523`） | `xcheng` | `feat/georotation-tracking-mr` | merge-base `dbe925de` / head **`92edaf0df6653501af30bdbe9a5e997237254914`** | 26 commits, `104f, +19,862/-2,892`, 1 bin (`2.27 MB`) | 含多轮自修但体量过大（测试占 `48.6%`）且捆绑 6 类正交改动 |

### 1.2 上游评审核心诉求原文锚定

- **Andrea Coccaro（`!523` Thread #7，2026-12-28）**：指出旋转相关特性已在其他 MR 推进且原 `!523` 体量过大、难以人类审阅，要求按主题拆分。
- **Pawan Pawan（`!529` Thread #2，2026-12-18 & 2026-12-26）**：主张在 ACTS 边界统一做 GeoModel ↔ ACTS 转换、尽量不改 `NtupleDumperAlg`、拒绝将大型 `.json.gz` 塞入 Git 仓库，并将独立追踪修复与材料重生成解耦。

---

## 2. 全量文件与语义重叠矩阵

| 对比组 | 重叠文件数 | 冲突 / 语义关系摘要 |
| --- | :-: | --- |
| `ebadaa49` (55) vs `master` (`841f0218..43dc6000`, 39) | **2** | `!530` 修改的 `NtupleDumperAlg.cxx`、`KalmanFitterTool.cxx` 导致远端 `!523` 合并冲突 |
| `92edaf0d` (104) vs `!533` (17) | **17 / 17** | `!533` 全部 17 文件均在 `92edaf0d` 被修改 |
| `92edaf0d` (104) vs `!529` (33) | **31 / 33** | 仅 2 个文件在 `!529` 独有：`TruthBasedInitialParameterTool.{h,cxx}`（6 行死 `#include`，在 `MR A C7` `6cea44b9` 回退至 `43dc6000` 0 diff） |
| `92edaf0d` (104) vs `!534` (36) | **1** | `FaserActsAlignmentStore.cxx`；最终 8-MR 全部移除对该文件改动，与 `!534` **0 冲突** |
| **最终 `MR B0` (`5420395e`) vs `!529` (`da076044`)** | **2** (`faser_reco.py`, `FaserActsLayerBuilder.cxx` — 不同 hunk) | `git merge-tree --write-tree` 实证 **`0` 冲突**（`tree=79e831fce3be`） |
| **最终 `MR B0` (`5420395e`) vs `MR A` (`a44e6faa`)** | **6**（不同 hunk / 同行自动合并） | `git merge-tree --write-tree` 实证 **`0` 冲突**（形成 `BASE_A` `0f6000ac`） |
| **最终全栈 `(B0+A+B3+B2+B1+D)` vs `(C1+C2)`** | 共享基底 `BASE_A` (`0f6000ac`) | `11/11` 两两 + `1/1` 全栈 `git merge-tree --write-tree` **`0` 冲突**（`tree=b97ed863f6a5`） |

---

## 3. Remediation v2 四大核心架构收敛决策（vs `!529`/`!533` 与 `master`）

Stage 19 独立审核（[independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md)）与深度自审定位了前期重组方案中的 4 类根因级架构分歧：OFF 模式漂移与旧 xAOD 兼容性、`FASERNU-05`/`FASER-01` 材料覆盖缺口、接口 ABI 版本号与虚表位移、以及 `MR A` 与 `MR B` 之间的 10+1 合并冲突。以下 4 项锁定方案已全部在最终 8-MR 栈中实现并通过验证。

### 3.1 决策一：Option II（`localPreserving` 协方差契约 + `!isRotated` 精确旁路）— 解决 OFF 漂移、旧 xAOD 兼容与跨帧闭环

- **上游现状与前期 Option I 失败根因**：
  - `official/master`（`43dc6000`）在 `CreateTrkTrackTool.cxx` 将 ACTS 表面局部 5×5 协方差直接（仅 `q/p` 乘 `1_MeV`）写入 `Trk::CurvilinearParameters`，其前两维为传感器/目标面局部坐标 $(\ell_0^S, \ell_1^S)$（对硅片约 $(+y_F, +x_F)$，带 $\pm 20\text{ mrad}$ 立体角），而非 Athena `CurvilinearUVT`（$(-y_F, +x_F)$）。
  - `!529`（`da076044`）完全未修改 `CreateTrkTrackTool.cxx` 与 `PointOfClosestApproachSearchTool.{h,cxx}`，直接持久化旋转 ACTS 帧 `Trk::Track`，破坏全仓库 11+ 个下游消费者与 POCA。
  - Stage 19 前期 `MR A`（Option I）无条件施加 $J^{S\to C}$ / $J^{C\to S}$ 将硅片协方差旋至 `CurvilinearUVT`，导致四项问题：(1) OFF 后向径迹 `4,562/4,590`（3-st）与 `3,205/3,214`（4-st）漂移（`p95 = 7.081% / 4.607%`）；(2) P3 前向 29 条径迹因未旋转极区 $\theta \approx 5.14\times 10^{-5}$ 下 `1e-16` 舍入被放大 $10^{13}\times$ 触发额外平滑非 SPD 回退（最大 `11.92%`）；(3) P3 100%（`5,676/5,676`）与 P5 100%（`5/5`）POCA 顶点漂移；(4) 用新 `MR A` 读取既有官方 `master` MC24/实数据 xAOD 时，`loc0` 符号翻转导致 POCA **`10,000×` 崩塌**（`z: -75 → +200 mm`, `chi2: 55.87 → 0.00556`）。
- **Option II 代数证明与实现（`MR A C8` `96f0ec50`）**：
  - 在 `FaserActsDetectorElement` 与 `CKF2`/`makeTargetPlaneSurface` 中，旋转几何下每个表面变换严格满足 $T_S^{\text{active}} = R \cdot T_S^{\text{GeoModel}}$（$R = R_y(+\pi/2)$）。因此表面局部坐标 $(\ell_0^S, \ell_1^S)$ 在全局旋转下**严格不变**：
    $$J_{\text{local}}^{A\to F}(\hat{t}_A, R) = \operatorname{blkdiag}\!\big(I_2,\; J_{\text{ang}}^{A\to F}(\hat{t}_A, R),\; 10^{-3}\big), \qquad J_{\text{local}}^{F\to A}(\hat{t}_F, R) = \operatorname{blkdiag}\!\big(I_2,\; J_{\text{ang}}^{F\to A}(\hat{t}_F, R),\; 10^{+3}\big).$$
  - 在 `ActsInterop/CurvilinearCovarianceTransforms.h`（412 行）新增 `localPreservingActsToGeoModelCovariance` / `localPreservingGeoModelToActsCovariance` 及 `R = I` 快速路径；并在 `CreateTrkTrackTool.cxx`、`KalmanFitterTool.cxx`、`PointOfClosestApproachSearchTool.cxx` 加入精确 `!isRotated` 旁路。
  - **同时达成三项硬指标**：
    1. **`MR A OFF == official/master (43dc6000)` 逐位 `0.0` 漂移**（`fwd`、`bwd`、`P3`、`P4`、`P5`、`POCA` 全 0 偏移）；
    2. **100% 向后兼容既有 `master` MC24 / 2022–2025 实数据 xAOD**（无论 `faser_ntuple_maker.py` 处于 OFF 还是 ON，零 `loc0` 反转、零 POCA 崩塌）；
    3. **`OFF ↔ ON` 跨帧读回闭环**（含 POCA 顶点、`vertex_chi2`、`vertex_p{0,1}`，精度 `<= 1e-12`），同时在 `PointOfClosestApproachSearchTool.cxx` 中加入完整 2×2 正定校验 `isPositiveDefinite2x2`（`covXX > 0 && covYY > 0 && det > 0`，拒绝 `[[1,2],[2,1]]`）并在头文件与文档如实说明保留历史对角加权近似（`1/covXX, 1/covYY`）。
- **其他外推与 `NtupleDumper` 收敛**：
  - `FaserActsExtrapolationTool.cxx` 保留帧不变 `shouldEnableLoopProtection()`（$|p \times \hat{b}| < 300\text{ MeV}$；经证对所有 FASER 光谱仪径迹 $p > 0.3\text{ GeV}$ 路径上限 $>5.51\text{ m} \gg 3.12\text{ m}$，与 `master` 0 漂移且 `OFF ↔ ON` 严格不变），修复 `Constant` 场 `* 1_T` + 旋转 + `ERROR` logger，清理重复 `VariantPropagator`。
  - `NtupleDumperAlg.cxx` 全量切至 `propagateToGeoModelZ/Plane`：相对 `master` 为 `+65/-144`（净删 79 行），相对 `!529` 为 `+111/-300`（净删 189 行，0 行旋转分支），一次性补齐 `!529` 遗留的 `FASERNU-05` `PixelPreshower // TODO`、4-st `VetoNu` 导航方向与 POCA。
  - `FaserActsExtrapolationAlg.cxx` 替换退化束流轴 `PerigeeSurface` 为平面起始面 `makeGeoModelPlaneSurface` 并记录真实 `(x0, y0, 0)`。

### 3.2 决策二：Option 2B-Slim（内存材料旋转 + `|z_map - z_srf| <= 5 mm` 守卫 + 强制逐站审计）— 解决 `!529` / `FASERNU-05` / `FASER-01` / `FASER-TB01` 材料与几何缺口

- **上游与前期方案的 4 类真实缺陷**：
  1. `!529`（`da076044`）在 `--rotateACTS` 下加载未旋转 `material-maps-alma9.json`，致 `110051` 左尾从 `10.543%` 恶化至 `34.151%`；
  2. 前期 `MR A` 仅按 exact GID 查找并以总计数 `< 9` 告警，导致：`FASERNU-05` 仅 Station 0 有材料（**`3/12`**，Stations 1–3 `vol=26/28/30` 真空，因 8 个被动 `sen=1` 碰撞拉高计数至 `11 >= 9` 而 0 告警）；`FASER-01` 更严重，Station 1 真空（`0/3`）且 Station 2/3 命中 `-1200 mm` 错站材料（`vol=25/27`）却 0 告警（`M-1`/`M-2`）；
  3. `FASER-TB01`（`numStations=1`）在 `FaserActsLayerBuilder.cxx:129` `iStation = 4 - nStations = 3` 空指针解引用直接 `SIGSEGV`（`M-3`）；
  4. 前期 `MR C M2` 抬升 `IFTLayerEnvelopeMarginMm` (`2 -> 7 mm`) 将 Station 0 携带高达 `196.8 X0` 的物理 `approach==1` 平面顺流推移 `+5.0 mm`（`M-5`）。
- **Option 2B-Slim 最终实现（`MR A C7` `6cea44b9` + `MR B0` `5420395e` + `MR C2` `f7b2d67e`）**：
  - `TransformingJsonMaterialDecorator.h`（208 行，0 二进制文件、0 硬编码 GID 表）：
    1. 接收 `.json`（拒绝非 `.json`/`.json.gz` 并输出明确错误）；
    2. 对 `approach == 1` 硅面**即使 exact GID 命中也强制校验 `|z_map - z_srf| <= 5.0 mm`**（直接阻断 `FASER-01` `vol=25/27` `-1200 mm` 错站碰撞）；
    3. 未命中或错站被拒时，按未旋转 GeoModel 束流坐标 `|z_map - z_srf| <= 5.0 mm` 与横向 `|x_F|, |y_F| <= 1.0 mm` 做唯一匹配回退，仅在服务层打印 1 条汇总告警；
    4. `FaserActsTrackingGeometrySvc::initialize()` 在构建完成后强制遍历全部 `Station_*` 活动层 `approach == 1` 表面，任意硅面缺失即 **`ATH_MSG_FATAL` 返回 `FAILURE`**；对 `MaterialSource == "COOL"` 在 `ActsGeometryConfig.py` 输出显式 Python 告警。
  - **经 [material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv) 实加载验证（Athena `24.0.41`, `material-maps-alma9.json`）**：
    - `mra_v2`：`FASERNU-04` **`12/12`**（OFF/ON）、`FASERNU-05` **`12/12`**（OFF/ON）、`FASER-01` **`9/9`**（OFF/ON），所有抽点 `(17.23, -12.34)` 均精确命中 `bin=(34,54)`，`raw_X0 == lookup_X0`（St0 `lay=6`: `17.9823 X0`，St1 `lay=2`: `0.0261599 X0`）；`FASER-TB01` 在 `MR B0` 防护下洁净报错退出、0 `SIGSEGV`。
    - `mrc2_geometry`（`MR C2` `f7b2d67e`）：4-approach-surface `GenericApproachDescriptor` 容纳 `±7 mm` 对齐包络实现 **0 层重叠**，同时把 Station 0 `approach==1` 物理材料面精确固定在 `-1883.11 / -1851.61 / -1820.11 mm`（**`0.00 mm` 偏移**，与 `mra_v2` 逐位一致），并用 `std::vector<std::shared_ptr<const Acts::Surface>> approachSurfaces` 修复 `CuboidVolumeBuilder` 裸指针 double-free（`M-10`）。
  - `MR C1`（`cf4cf105`）独立承载材料重生成工具链（`MaterialMapJsonNormalization.h` 79 行修复 ACTS v32 `Surfaces`/`Volumes` 列主序与 `"rotation": null` Identity、修复 `M-4` 配置装配与 `processNonMaterial`、`M-9` 线程安全 writer、`M-7`/`M-8` `validate_or_rotate_material_map.py`）。原 560 行硬编码 `FaserJsonMaterialDecorator` 与 `2.27 MB` `.json.gz` 彻底删除。

### 3.3 决策三：Option 4C / 4B（接口二进制 ABI 零破坏 + 9 个未适配工具显式拦截）

- **问题（`independent_review.md` §3.2 & `selfaudit_mra_mrc.md` `A-1`/`A-2`）**：
  - 前期 `MR A` 在 `IFaserActsExtrapolationTool.h` 原有虚函数之前插入纯虚 `propagateToGeoModelPlane`（导致既有 `trackingGeometryTool()` 槽位 `[4]->[5]`、`getMagneticFieldContext()` `[5]->[6]` 位移）且未升版本号 `(1, 0)`；`IFaserActsTrackingGeometrySvc.h` 追加纯虚 `geometryRotation()` 同样保持 `(1, 0)`；同时 `FaserActsPatternRecognition` 与 `TrackFinders` 中 9 个已编译工具在 `--rotateACTS` 下静默产出错误径迹。
- **最终解决（`MR A C7` `6cea44b9` & `C8` `96f0ec50`）**：
  - **`IFaserActsExtrapolationTool.h`（Option 4C）**：实查证实 `propagateToGeoModelPlane/Z` 不访问任何私有成员，仅调用公有虚方法 `trackingGeometryTool()` 与 `propagate(...)`。将其改为**非虚 `inline` 公有外观方法**，保持 `DeclareInterfaceID(IFaserActsExtrapolationTool, 1, 0)` 与 6 个原始虚槽字节 100% 不变（零 ABI 破坏，包含未编译的 `NeutrinoSearch`），同时支持 `Acts::AnyCharge`（`E-7`）。
  - **`IFaserActsTrackingGeometrySvc.h`（Option 4B）**：`geometryRotation()` 保留在尾部虚槽 `[5]`（默认 `return false`）并升级接口版本为 **`DeclareInterfaceID(IFaserActsTrackingGeometrySvc, 1, 1)`**。
  - **9 个未适配已编译工具守卫（`A-2`）**：在 `FaserActsPatternRecognition`（5 个）与 `TrackFinders`（4 个）的 `initialize()` 中加入 `geometryRotation` `ATH_MSG_FATAL` 拦截，消除静默错帧运行风险；同步撤销未编译死代码 `FaserNominalAlignmentCondAlg.cxx` 的 1 行 diff（`E-6`）及 `!529` 残留的 `TruthBasedInitialParameterTool.{h,cxx}` 死 diff。

### 3.4 决策四：`MR B0` 前置拆分与 3 层零冲突 DAG（彻底消除 `!529`/`MR A` 与 `MR B` 之间的 10+1 冲突）

- **问题（`independent_review.md` §3.5 & `selfaudit_mrb_mrd.md` §5）**：
  - 前期将 `MR B1/B2/B3` 直接并列基于 `43dc6000`，经 `git merge-tree` 实测与 `MR A` 存在 **10 个文件冲突**（`CKF2Config.py`、`CKF2.cxx`、`CircleFitTrackSeedTool.{h,cxx}`、`KalmanFitterTool.{h,cxx}`、4 个 `Root*WriterTool.cxx`）且 `B1` 与 `B2` 在 `CMakeLists.txt` 冲突；同时 `MR A` 自身仍残留 `faser_ntuple_maker.py:408` `DoOverflowFilter`（导致 3/3 实数据原生 CLI 失败）与 4-st `merge` CLI 双重缺陷（`C-1`/`C-2`）。
- **精确拆分方案**：
  - **Layer 1 独立前置 `MR B0` (`review/prereq-cli-safety`, `5420395e`, `11f, +348/-75`)**直接基于 `43dc6000`，严格沿 hunk 边界仅包含**零物理漂移**且与 `!529` / `MR A` **0 合并冲突**的安全与 CLI 热修：
    - `faser_reco.py:211` `{args.cond}`、`faser_ntuple_maker.py:372-383,408` 4-st `merge` 与移除 `DoOverflowFilter` + `test_faser_ntuple_maker_cli.py`；
    - `Measurement.h` 按值持有 `MeasurementCalibrator`；
    - `OverlayRDOAlg.cxx` / `SelectRDOAlg.cxx` 多态 `clone()` 与完整空指针守卫；
    - `FaserActsLayerBuilder.cxx` `FASER-TB01` `nStations` 与空 `siDetElement` 防护；
    - `KalmanFitterTool.cxx` 3 处 `getMeasurementsFromTrack` 先判空再解引用与去 use-after-move；
    - `CKF2.{h,cxx}` 修复 `seedNumber(track)=iseed`（消除 `UINT_MAX`）、`NaN`-safe 排序及 4 个互斥 refit 计数器（含 `finalize()` 闭合检验）。
  - **Layer 1 核验合入**：`MR B0` (`5420395e`) 与 `!529` (`da076044`) 0 冲突，与 `MR A` (`a44e6faa`) 0 冲突，二父合并形成 `BASE_A` (`0f6000ac`，13/13 CTests PASS)。
  - **Layer 2 零冲突演进**：
    - `MR B3` (`5e9777c8`) → `MR B2` (`6127061e`) → `MR B1` (`d7e13cca`) → `MR D` (`74a3e030`) 在 `BASE_A` 上线性堆叠，彻底消除全部 10+1 冲突；其中 `MR B3` 完整承载 4 个诊断 writers（含 `RootSeedWriteTool`、`RootTrajectorySummaryWriterTool`、`RootTrajectoryStatesWriterTool`、`RootAlignmentDerivativesWriterTool`）与基于 `TruthUtils/AtlasPID.h` + `Acts::findMass` 的 `TruthPDGHelpers.h`；`MR B2` 经 Phase F-v2 Part 2 物理实证将 `CKF2` `MinNumberMeasurements` 接线为 `<= minSecondaryMeasurements` 以保留 `master` 对三站 `6+6=12` 嵌合鬼径迹的抑制；`MR B1` 在 Phase F-v2 Part 1 单因素消融后冻结默认值（`UseStationIdForIFT=true` & `UsePreUpdateInnovationChi2=true` 常开，`FullMatrixSeedInflation=True`/`RefitTransportMode=2`/`covLoc0/1=(0.0361, 81.0)` 仅在 `ActsGeometryRotation=True` 自动启用，确保 OFF 保持 `master` 默认值且无 overlay/POCA 回归）。
    - `MR C1` (`cf4cf105`) 与 `MR C2` (`f7b2d67e`) 直接基于 `BASE_A` 且互不正交冲突，与 `MR B3..D` 任一组合均为 **0 冲突**（11/11 两两 + 1/1 全栈 `git merge-tree` 全通过）。

---

## 4. `!529` / `!533` 采纳 vs 增量修复 vs 废弃总对照

| 策略类别 | 精确内容 | 对应分支 / Commit |
| --- | --- | --- |
| **原样采纳 `!529`/`!533` 前缀** | 保留 `4af9b1df..da076044` 全部 6 个线性提交与 Saimeng/Pawan/Andrea 署名；全面沿用 `transformation()`、`beamAxis()`、无状态 `AlignmentStore`、显式传参 `DetectorElement`、`--rotateACTS`、`TrackingGeometry.ActsGeometryRotation`（默认 `False`） | `MR A` `0001..0006` (`43dc6000..da076044`) |
| **Layer 1 零冲突前置补齐** | 实数据 `DoOverflowFilter` 与 4-st `merge` CLI、`faser_reco.py:211`、`Measurement.h` UB、`OverlayRDO`/`SelectRDO` 判空、`FASER-TB01` 守卫、`KalmanFitterTool` null-before-deref、`CKF2` `iseed`/互斥计数器 | `MR B0` (`5420395e`) |
| **叠加于 `!529` 之上的旋转增量** | 正式注册 `ActsGeometryRotation` 并删 `ActsGeometryConfig` `RuntimeError`（自动兼容 `!531`）；`FASERMagneticFieldWrapper` `.linear()`/梯度/null；Option 2B-Slim 材料覆盖与 `ATH_MSG_FATAL` 审计；Option 4C/4B ABI；9 个未适配工具守卫；Option II 零漂移 + 旧 xAOD 兼容持久化；POCA 2×2 SPD 校验；`NtupleDumperAlg` 零旋转分支；旋转赤道 `covPhi=8.41e-6`；升级 fail-closed 双帧/材料/POCA CTests | `MR A` `C7..C10` (`6cea44b9`, `96f0ec50`, `7fae79ff`, `a44e6faa`) |
| **Layer 2 线性解耦修复与可选特性** | Writers 安全/真值/单位/旋转运动学（`MR B3`）→ Seeding MT/回退/$O(N^2)$/`CKF2` `MinNumberMeasurements` `<= 12` 嵌合鬼径迹剪枝（`MR B2`）→ Fitter/Outlier 与旋转门控默认先验/输运（`MR B1`）→ 全默认 OFF 调优与 `LDLT` SPD 隔离平滑（`MR D`） | `5e9777c8` → `6127061e` → `d7e13cca` → `74a3e030` |
| **Layer 2 正交材料工具链与被动几何** | 材料映射/导出管线与 ACTS v32 行主序规范化（`MR C1`）；被动层 0 重叠、Veto Y、St0 `approach==1` 原位保真与 `shared_ptr`（`MR C2`） | `cf4cf105`、`f7b2d67e` |
| **明确剔除 / 归档** | `2.27 MB` `.json.gz`、`RotatedMaterialMap.py`、`FaserActsFrameTransforms.h`、`FaserActsTrackTransport.h`、`FaserJsonMaterialDecorator.{h,cxx}`、`FaserActsAlignmentStore.{h,cxx}`、`FaserNominalAlignmentCondAlg.cxx`、`TrackingPreset`、`LegacyRotatedTrackInput`、`NtupleTrackIndexing`、`ExternalInterfaceConsumer_test.cxx`、冗余测试；上游既有 `SegmentFitAlg`（F1）与 `MergeTracksAlg`（F2）单列不混入 | `REMOVED` (15) / `ARCHIVED` (6) / `Follow-up F1, F2` |
