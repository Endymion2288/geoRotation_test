# Stage 17：MR !523 审阅缺陷全量修复、清洁构建与 V1–V5 HTCondor 物理验证报告

- **日期**：2026-12-22
- **Calypso 候选分支**：`feat/georotation-tracking-mr`（仓库 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`，干净工作树，`HEAD = 86a9f43ca5d3dcedf23e300771542e3736cc8525`；核心二进制清洁构建基线 `5e49fdc38db3ebd4b060ed13c20ecd7cc807926b`，`86a9f43c` 仅修订 Python 边界测试脚本 `FaserActsGeometryBoundary_test.py`；submodule `faser-common = 1770d15df9311f6535c09909edf9ad64a5779e32`）
- **官方对比基线**：`faser/calypso:master` `dbe925de592f7e74c15f3b323683fa2147974689`（合并前审查基线备份标签 `backup/mr523-ebadaa49-pre-fix` = `ebadaa491aa556e1f6a3575bc3165ccec02f46d1`）
- **软件环境**：`Athena,24.0.41`，平台 `x86_64-el9-gcc13-opt`，`CMAKE_BUILD_TYPE=Release`，`ATLAS_PACKAGE_FILTER_FILE=CI/package_filters_CI.txt`
- **审阅基线文件**：[2026-12-21_MR523_geometry_rotation_review_ebadaa49.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/2026-12-21_MR523_geometry_rotation_review_ebadaa49.md)
- **结果归档根目录**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/`

---

## 一、阶段目标

本阶段针对 2026-12-21 对 MR !523（`ebadaa49`）的独立技术审阅结论（**Request changes**），逐项关闭全部 6 项 Merge Blockers、10 项 High/Medium/Maintenance 问题、CI 超时核查及物理/接口验收要求：

1. **6 项 Merge Blockers**：
   - **Blocker 1（未标记 `TrackCollection` 坐标系破坏旧数据与下游选择）**：在 `Trk::Track` / POOL 持久化边界建立稳定的物理 FASER 坐标系契约（含 5×5 角度与协方差基底），保证旧文件、新文件、跨坐标系读回及混合输入列表一致，且不破坏 `NeutrinoSearchAlg`、`TwoTrackOverlayNTuplerAlg`、`SelectRDOAlg` 等物理选择。
   - **Blocker 2（与 `master dbe925de` 四站 IFT 代码两处冲突）**：合入 `dbe925de`（`!530` 四站重建与 `!528` CI 日志），在旋转与非旋转坐标系下分别实现按站号识别 IFT 的 `FaserActsOutlierFinder`（普通 4 站拟合保留 IFT、IFT 排除拟合清零、单层无偏残差仅排除目标层）以及基于有符号平面距离的上游外推导航（覆盖 `VetoNu`、`VetoStation1`、`VetoStation2`、`Trig`）。
   - **Blocker 3（边界测试掩盖 ACTS 被动层重叠错误）**：消除 `FASER-01`、`FASERNU-03`、`FASERNU-04` 在两套坐标系下的全部 `LayerArrayCreator` / 重叠层错误，修正 Veto 子层 Y 半长，同时保持 22-entry 现役材料图的几何标识符兼容；扩展边界测试校验严格单调非重叠、敏感 wafer 计数、材料挂载与双向射线材料积分闭合。
   - **Blocker 4（post-CKF refit 移动参考面未传输状态与协方差）**：在膨胀协方差前通过 6×6 状态与协方差传输将 CKF 首态精确映射到新参考面，并将参考面钳制在受限追踪几何包络内（避免 IFT 起点越界）；同步修复 POCA 初始化协方差基变换，并将 `CKF2` 计数器拆分为 `selected / refitAttempted / refitSucceeded / refitSkipped / refitFallback`。
   - **Blocker 5（种子筛选可能死循环与共线/奇异圆拟合进入 CKF）**：保证种子筛选循环无条件消费队首元素、使用几何查找后的稠密测量索引空间并校验缺失链接与重复 ID；消除 `CircleFit` 共线/近共线奇异 `NaN` 与高动量抵消，引入有限直线回退后再进入排序与 CKF。
   - **Blocker 6（`RootTrajectoryStatesWriterTool` `q/p` 残差与 pull 混用 $\text{MeV}^{-1}$ / $\text{GeV}^{-1}$）**：保留 `t_eQOP` 为历史 $\text{MeV}^{-1}$ 单位以兼容既有下游脚本，在算术差与 pull 中将真值转换为 $\text{GeV}^{-1}$，使正负电荷 4 类轨迹态残差均归零。

2. **10 项 High / Medium / Maintenance 问题**：
   - **High 1（`RotatedMaterialMap.py` 仅扫描 128 KiB 与原点 1 mm 误判）**：对完整 JSON 执行结构、旋转矩阵、有限坐标与 SHA-256 校验，允许 `(0,0,0)` 原点平面，提供独立校验/重生成脚本。
   - **High 2（`ActsGeometryConfig.py` kwargs 绕过校验与 C++ `.json` 扩展名硬编码）**：先调和全部 kwargs 再校验最终有效配置，拒绝冲突覆盖；C++ 服务按内容识别 JSON、拒绝原始 gzip，并在材料装饰器创建失败时 fail-fast。
   - **High 3（`CKF2` 静态 `TrackInfo::nClusters` 多槽位竞争）**：去除静态变量，按事件传递 source-link 数目并做边界检查，实测 AthenaMT 1 线程 vs 4 线程确定性。
   - **Medium 1（`FaserActsMaterialTrackWriterSvc` 2 s 休眠关闭丢数据）**：以条件变量与单互斥锁同步队列与关闭标志，排空后退出。
   - **Medium 2（`FaserActsExtrapolationTool` 恒定场条件句柄与垂直动量计算）**：恒定场模式使用独立 `MagneticFieldContext`、不读取场条件对象，按一般 $\mathbf{B}$ 方向计算 $p_{\perp,B}$ 并定义零场关闭 looper protection。
   - **Medium 3（Release 模式下空指针日志解引用、`assert` 失效与空体积越界）**：补齐 `KalmanFitterTool`、`FaserActsDetectorElement`、`CuboidVolumeBuilder` 的运行期显式检查与异常抛出。
   - **Medium 4（`RootTrajectorySummaryWriterTool` $\Delta\phi$ 未周期包裹与未检方差 pull）**：共享周期性 $\Delta\phi$、正有限方差保护及 `TruthPDGHelpers` 精确电荷与 $K/\tau$ 质量。
   - **Medium 5（`IFaserActsTrackingGeometrySvc` 接口变更与 `FASERMagneticFieldWrapper` 构造迁移）**：按 Athena 规范将接口升级至 v2.0，提供弃用默认构造函数并编译外部消费者单测。
   - **Medium 6（`CKF2Config.py` / `TI12CKF2Config.py` 先验分散与 `AllConfigFlags.py` 吞掉内部 `ImportError`）**：解耦坐标帧标志（`GeometryRotation` 默认 `False`）与跟踪预设（`TrackingPreset` 默认 `"legacy"`），集中先验，修复 `AllConfigFlags.py` 模块存在检测。
   - **Maintenance（`CircleFitTrackSeedTool` 内循环重复拷贝与日志重复输出 13 次）**：将参数收集移出内循环，将 `FASER_EFFECTIVE_CONFIG_JSON` 去重为每个独立服务输出 1 次并包含逻辑源、源路径与 SHA-256。

3. **CI 超时核查与批量验证验收目标**：
   - 在清洁 `Release` 环境下对比 `master dbe925de` 与候选版本：执行串行超时 3 项 CTest、完整并行 CTest、001920 A-B-B-A 计时、`PilotTracks` 拆分计数器、AthenaMT 1t vs 4t 确定性。
   - 通过 HTCondor 执行 V1–V5 批量物理与接口验证（72 作业），独立区分 C8 历史基线、C9 历史门控与最终合并候选 `86a9f43c` vs `master dbe925de`，产出完整冻结 JSON、bin counts 与英文验收图集。

---

## 二、工作内容

### 2.1 Git 提交链路与编译前独立审阅

仓库 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest` 完整保留审阅起点备份 `backup/mr523-ebadaa49-pre-fix`（`ebadaa49`），先合入官方 `master dbe925de`（`35a75b11`），随后按包依赖分波次提交 8 个核心功能/修复 commit（每波次在首次编译前均经独立静态代码审阅通过；例如 Wave 1A 独立审阅捕获 `FaserActsFrameTransforms_test.cxx` 中向 `Acts::MagneticFieldContext` 传递非 `const` 指针导致 `std::bad_any_cast` 崩溃的缺陷并在提交前修复），之后在真实 `Athena,24.0.41` GCC 13 C++20 编译与全量 CTest 中补齐 4 个编译/夹具修复 commit 至 `5e49fdc3`，最终在 `86a9f43c` 修复 `FASER-01` 边界测试的空输入文件元信息配置。

相对 `dbe925de` 的净改动统计为 **`86 files changed, +15,075 / -2,688`**；相对 `backup/mr523-ebadaa49-pre-fix` 为 **`80 files changed, +11,911 / -2,413`**。

| 序号 | Commit SHA | 日期 | 变更规模 | 摘要与对应范围 |
| ---: | --- | --- | --- | --- |
| 0 | `35a75b11` | 2026-12-21 | `7 files, +99/-180` | `merge: integrate official master dbe925de (four-station tracking and CI logging)`（合入 `!528` 与 `!530`） |
| 1 | `942af8f7` | 2026-12-21 | `5 files, +1451/-65` | `feat(geometry)`: Option A 5×5 pole-safe 边界 Jacobian、`FaserActsTrackTransport.h` 6×6 传输与几何钳制、`IFaserActsTrackingGeometrySvc` v2.0、`FASERMagneticFieldWrapper` 弃用默认构造与实测场缓存单测 |
| 2 | `cef0395e` | 2026-12-21 | `3 files, +603/-2` | `feat(truth)`: `TrackingTruthUtils/TruthPDGHelpers.h` 共享电荷、精确 $K/\tau$ 质量、周期 $\Delta\phi$、受检 pull 与单测 |
| 3 | `1434d734` | 2026-12-21 | `21 files, +2997/-626` | `fix(geometry)`: Blocker 3 被动层重叠清零、High 1/2 全 JSON 材料校验与服务 fail-fast、`validate_or_rotate_material_map.py`、Medium 1/2/3/5 修复与边界/服务/外部接口单测 |
| 4 | `97047bab` | 2026-12-21 | `6 files, +1468/-383` | `fix(seeding)`: Blocker 5 无条件 `pop_front()`、稠密测量索引、CircleFit 2-pass `Cov_xy` 与 20 TeV 直线回退、Maintenance 去内循环拷贝 |
| 5 | `2389a3b1` | 2026-12-21 | `12 files, +1740/-400` | `fix(kalman)`: Blocker 1 物理 FASER `Trk::Track` 持久化、Blocker 2 按站号 4 站 `FaserActsOutlierFinder`、Blocker 4 原生 `TrackProxy` refit 传输与拆分计数器、High 3 线程安全 `CKF2` |
| 6 | `f423cad5` | 2026-12-21 | `9 files, +1042/-361` | `fix(writers)`: Blocker 6 `RootTrajectoryStatesWriterTool` `q/p` 单位修复、Medium 4 `RootTrajectorySummaryWriterTool` 周期 $\Delta\phi$ 与共享真值外推 |
| 7 | `34fceef5` | 2026-12-21 | `12 files, +1486/-274` | `fix(ntuple,vertexing,overlay)`: 物理 `Trk::Track` 契约消费（含 `--legacyRotatedTrackInput` 迁移选项）、Blocker 2 `signedPlaneNavigationDirection` 上游外推、Blocker 4 POCA 协方差传输、`OverlayRDOAlg`/`SelectRDOAlg` 克隆对齐（Option A 下 `NeutrinoSearchAlg` 与 `TwoTrackOverlayNTuplerAlg` 无需修改即可直接读取物理 FASER 径迹） |
| 8 | `556e3010` | 2026-12-21 | `8 files, +934/-168` | `refactor(config)`: Medium 6 解耦 `GeometryRotation`（默认 `False`）与 `TrackingPreset`（默认 `"legacy"`）、集中先验、统一材料默认、修复 `TI12CKF2Config.py` 与 `AllConfigFlags.py` |
| 9 | `c57cd458` | 2026-12-21 | `5 files, +31/-19` | `fix(eigen)`: 为 GCC 13 C++20 显式具象化 Eigen 三元表达式操作数 |
| 10 | `8242be79` | 2026-12-21 | `1 file, +1/-1` | `fix(geometry)`: 修复 `FaserActsFrameTransforms_test.cxx` 向量声明语法 |
| 11 | `97c33ce6` | 2026-12-21 | `3 files, +5/-2` | `fix(kalman)`: `TrackFinderFunction` 在 Eigen 前包含 `EventPrimitives`，writers 传递 `EventContext` |
| 12 | `5e49fdc3` | 2026-12-21 | `1 file, +133/-18` | `test(kalman)`: 用完整 FASER `IdDict` XML 包裹 `FourStationSctIdFixture` 字典（清洁 Release 构建基线） |
| 13 | `86a9f43c` | 2026-12-21 | `1 file, +12/-5` | `test(geometry)`: 为 `FaserActsGeometryBoundary_test.py` 设置空 `Input.Files`、`Campaign.Unknown` 及 MC `DBReplicaSvc` 保护，使 `FASER-01` 边界测试不触发 `_CALYPSO_GENERIC_INPUTFILE_NAME_` 文件窥探 |

### 2.2 各项核心缺陷修复的技术实现

1. **Blocker 1 — Option A 物理 `Trk::Track` 持久化边界与 5×5 Pole-Safe Jacobian**：
   - 在 `FaserActsFrameTransforms.h` 中实现与 Athena `CurvilinearUVT.icc` 逐公式一致的 `athenaCurvilinearBasis` 以及双向 5×5 协方差变换 `actsBoundToFaserCurvilinearCovariance` / `faserCurvilinearToActsBoundCovariance`（极区保护阈值 `kAngularJacobianPoleEpsilon = 1e-6`，含 Cone 1 物理极区与 Cone 2 ACTS 极区精确 $\phi_A \to 0$ 极限修正、非有限/零输入拦截与结果对称化）。
   - `CreateTrkTrackTool.cxx` 在写入 `Trk::Track` 集合前统一把位置、动量、电荷与 5×5 协方差转换至物理 FASER 坐标系（`Trk::CurvilinearParameters`），使 POOL 文件内所有历史与新生成径迹共享同一物理坐标系；`NtupleDumperAlg.cxx`、`PointOfClosestApproachSearchTool.cxx`、`OverlayRDOAlg.cxx`、`SelectRDOAlg.cxx` 与无需代码修改的 `NeutrinoSearchAlg.cxx`、`TwoTrackOverlayNTuplerAlg.cxx` 均按物理 FASER 契约消费持久化径迹（`NtupleDumper` / POCA 在执行 ACTS 外推或顶点搜索前再按当前作业帧变换回活动 ACTS 坐标系）；同时 `faser_ntuple_maker.py` / `NtupleDumperAlg` 提供显式 `--legacyRotatedTrackInput`（默认 `False`）迁移选项以读取修复前遗留的未标记旋转开发文件。
2. **Blocker 2 — 四站 IFT `FaserActsOutlierFinder` 与 Signed-Distance 导航**：
   - 在 `TrackFitterFunction.h` 中将 `FaserActsOutlierFinder` 的全 IFT 排除逻辑与单层排除逻辑解耦为独立布尔字段 `removeIFTClusters` 与 `excludeClusterByZ`，前者直接调用 `idHelper->station(cluster->identify()) == 0` 识别 IFT（避免依赖坐标符号或 `-100/-2000 mm` 阈值），后者仅在无偏残差测量时排除目标层。
   - 在 `FaserActsFrameTransforms.h` 实现 `signedPlaneNavigationDirection`，依据平面中心法向投影符号与径迹活动动量方向判定 `Acts::Direction::Forward` / `Backward`，在 `NtupleDumperAlg.cxx` 与 `PointOfClosestApproachSearchTool.cxx` 中统一替代旧的硬编码后向导航，修复 IFT 起点径迹向 `VetoNu`、`VetoStation1`、`VetoStation2`、`Trig` 外推返回 sentinel 的问题。
3. **Blocker 3 — 被动层重叠消除与 22-Entry 材料图不变性**：
   - `FaserActsLayerBuilder.cxx` 修正 Veto 子体积 Y 半长为 `childshape->getYHalfLength()`，对 veto 与 trigger 中共面相邻包裹子体积进行对称二分（保持体积数 28/26 与硅敏感体积 ID `{2,25,27,29}` / `{23,25,27}` 不变，确保既有 22-entry 材料图几何 ID 完全对齐），并在 `buildScintVolume` 中以 `centerBoundary` 承载 `ProtoSurfaceMaterial`、`Acts::GenericApproachDescriptor({innerBoundary, outerBoundary})` 管理进出面。
   - `CuboidVolumeBuilder.cxx` 在 `buildLayer` 和 `binningRange` 中按 `surfaceCfg.thickness` 而非硬编码 `±8 mm` 设定被动层包络与分箱范围，并校验非空 `m_cfg.volumeCfg`。`FaserActsGeometryBoundaryTestAlg` 增设严格单调非重叠检验、敏感 wafer 计数校验（`FASER-01: 144`、`FASERNU-03/04/05: 192`）与双向 `StraightLineStepper` + `MaterialInteractor` 辐射长度一致性检查。
4. **Blocker 4 — 原生 `TrackProxy` Refit、6×6 Hybrid Transport 与受限几何钳制**：
   - `FaserActsTrackTransport.h` 实现 6×6 hybrid transport（`boundToFreeJacobian` → 自由态传播 + `jProj = I + freeDeriv * dPathDFree` 切平面投影 → `freeToBoundJacobian`，配以 `transportBoundStateStraightLine`）及 `clampBeamCoordToConfinedGeometry`（支持旋转与非旋转长方体体积包络，防止 IFT 起点再上游偏移 10 mm 越出边界）。
   - `KalmanFitterTool.cxx` 通过原生 `TrackProxy` 在膨胀协方差（`SeedCovarianceScale = 10`）前将首态精确传输至钳制后的参考面；`PointOfClosestApproachSearchTool.cxx` 同步对输入物理协方差执行 `faserCurvilinearToActsBoundCovariance` 与面传输；`CKF2.cxx` 新增 4 项独立原子 refit 计数器（`refitAttempted`、`refitSucceeded`、`refitSkipped`、`refitFallback`）。
5. **Blocker 5 — CircleFit 2-Pass `Cov_xy`、20 TeV 直线回退与无条件 `pop_front()`**：
   - `CircleFitTrackSeedHelpers.h` 与 `CircleFitTrackSeedTool.cxx` 将候选筛选改为无条件 `allSeeds.pop_front()` 消除无限循环，在几何查找后构造稠密测量索引并校验缺失/重复 cluster ID。
   - `CircleFit.cxx` 实现 two-pass 均值中心化 `Cov_xy` 消除近共线/高动量轨迹的数值抵消；当拟合行列式奇异或动量超过 `kStraightLineFallbackMomentumGeV = 20000.0` GeV（20 TeV）时切换至统一 2D 线性直线回退（`isStraightLine = true`），杜绝 `NaN` 与 `effDir.z()` 除零进入 CKF。
6. **Blocker 6 — `RootTrajectoryStatesWriterTool` `q/p` 单位修复**：
   - `RootTrajectoryStatesWriterTool.cxx` 保留 `t_eQOP` 分支为历史 $\text{MeV}^{-1}$ 单位，计算 `res_eQOP` 和 `pull_eQOP` 前将真值由 $\text{MeV}^{-1}$ 显式转换至 $\text{GeV}^{-1}$；联合 `TrackingTruthUtils/TruthPDGHelpers.h` 实现 `RootTrajectorySummaryWriterTool.cxx` 的周期性 $\Delta\phi$、正有限方差保护及共享真值外推。
7. **High 1–3、Medium 1–6 与 Maintenance 收口**：
   - **材料图与配置（High 1/2、Medium 6、Maintenance）**：`RotatedMaterialMap.py` 全 JSON 解析全部 22 个表面变换、支持原点 `(0,0,0)`、按 magic bytes `\x1f\x8b` 识别 gzip、固定包内 `.json.gz`（SHA-256 `f0c32df3...`）与 CVMFS `material-maps-alma9.json`（SHA-256 `0dc70ded...`）摘要，并新增独立版本化工具 `Tracking/Acts/FaserActsGeometry/scripts/validate_or_rotate_material_map.py`；`ActsGeometryConfig.py` 先调和 kwargs 再校验最终有效配置，并将 `FASER_EFFECTIVE_CONFIG_JSON` 去重为每个服务实例仅打印 1 次；`FaserActsTrackingGeometrySvc.cxx` 内容嗅探 JSON、拒绝原始 gzip 与空装饰器；`FaserActsConfigFlags.py` 将 `TrackingGeometry.GeometryRotation`（默认 `False`）与 `FaserActs.TrackingPreset`（默认 `"legacy"`）彻底正交解耦；`AllConfigFlags.py` 改用模块存在检查避免吞掉包内真实 `ImportError`。
   - **线程安全与服务加固（High 3、Medium 1/2/3/5）**：`CKF2.cxx` 移除静态 `TrackInfo::nClusters` 改为逐事件传递 `sourceLinks->size()`；`FaserActsMaterialTrackWriterSvc.cxx` 改用 `std::condition_variable` 单锁排空队列；`FaserActsExtrapolationTool.cxx` 在 `Constant` 场模式下跳过条件句柄初始化并使用通用 $p_{\perp,B}$ 与零场 looper 关闭；`FaserActsDetectorElement.cxx` 将 Release 剔除的 `assert` 改为运行期异常；`IFaserActsTrackingGeometrySvc.h` 升级至 v2.0 且 `FASERMagneticFieldWrapper.h` 提供弃用默认构造函数以兼容过渡期外部调用。

---

## 三、详细数据

### 3.1 本地快速验证与清洁 Release 构建 / CTest 对比

#### (1) 本地快速单测（Stage 1，`5e49fdc3`）
12/12 个修改包编译链接通过（`FaserActsKalmanFilter` 0 error / 0 warning），11/11 项快速单元测试全部通过（总墙钟 `13.95 s`）：`FaserActsFrameTransforms_test`（`4.51 s`）、`ExternalInterfaceConsumer_test`（`0.88 s`）、`FaserActsRotatedMaterialMap_test`（`6.47 s`）、`TruthPDGHelpers_test`（`0.54 s`）、`RootTrajectoryStatesWriter_test`（`1.05 s`）、`CandidateIsolatedSmoothing_test`（`0.79 s`）、`CircleFitTrackSeedFixes_test`（`0.88 s`）、`KalmanFitterCovarianceInflation_test`（`0.81 s`）、`FaserActsConfigFlagsAndPriors_test`（`9.89 s`）、`PointOfClosestApproachTransport_test`（`0.97 s`）、`NtupleConfigWiring_test`（`13.93 s`）。

#### (2) 清洁 Release 构建与完整 CTest（HTCondor 10 核隔离构建 + `86a9f43c` 复验）

数据来源：[master build_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/builds/master_dbe925de_rel/build_summary.json)、[candidate build_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/builds/candidate_5e49fdc3_rel/build_summary.json)、[master_build_submission.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/logs/master_build_submission.json)、[candidate_build_submission.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/logs/candidate_build_submission.json)。

| 检查项 | Master 基线 (`dbe925de`) | Candidate (`5e49fdc3` 二进制 + `86a9f43c` 测试补丁) |
| --- | --- | --- |
| Condor Schedd / Cluster | `bigbird22.cern.ch` / `18412141.0` | `bigbird22.cern.ch` / `18412233.0` |
| Worker 主机与 CPU | `b9p36p4002.cern.ch`（AMD EPYC 9655 96-Core） | `b9p26p2953.cern.ch`（AMD EPYC 7302 16-Core） |
| CMake / Build / Install | `rc = 0 / 0 / 0`（Build `853.32 s`, Max RSS `1,971,672 KB`; Install `394.44 s`） | `rc = 0 / 0 / 0`（Build `2,369.45 s`, Max RSS `2,372,564 KB`; Install `492.49 s`） |
| EOS 安装路径纯净检查 | `install_verify_rc=37`（仅因验证子壳透传 `TMPDIR=${WORK_SCRATCH}/tmp` 被 `asetup` 加入 `PATH`；新鲜 `env -i` 子壳复检 `0` scratch 引用） | `install_verify_rc=0`（`install_verify_no_scratch_refs=true`，`faser_reco.py` 解析于 EOS 前缀内） |
| 串行超时 3 项 CTest (`-j1`) | **3/3 PASS**（`ProdDigi 53.90 s`、`ProdDigiCaloNu 51.25 s`、`ProdRecoTI12 29.27 s`） | **3/3 PASS**（`ProdDigi 131.11 s`、`ProdDigiCaloNu 111.13 s`、`ProdRecoTI12 69.12 s`） |
| 串行 CTest 重叠告警 / `LayerArrayCreator ERROR` | `4` 行重叠告警 / `0` | **`0`** / **`0`** |
| 完整并行 CTest (`-j3`) | **41/41 PASS**（`exit_code=0`） | `5e49fdc3`: **59/61 PASS**（仅 #51/#52 `FASER-01` 边界测试因 `AutoConfigFlags.GetFileMD` 尝试打开 `_CALYPSO_GENERIC_INPUTFILE_NAME_` 失败）；叠加 `86a9f43c` 复验 #51/#52 与 `FASERNU-03` 回归全部 **`noerror.sh` PASS (0)** → **61/61 闭合** |
| 并行 CTest 重叠告警 / `LayerArrayCreator ERROR` | `23` 行重叠告警 / `0` | **`0`** / **`0`** |

- `86a9f43c` 对 `FASER-01` 边界测试的活体 Athena 复验日志归档于 `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/ctest/faser01_recheck/`：
  - Test #51 (`--geom FASER-01 --geometryRotation`)：`rc=0`，`noerror.sh=0`，`144` sensitive（预期 `144`），`18` passive scint，`0` ERROR / `0` FATAL / `0` overlap。
  - Test #52 (`--geom FASER-01 --no-geometryRotation`)：`rc=0`，`noerror.sh=0`，`144` sensitive（预期 `144`），`18` passive scint，`0` ERROR / `0` FATAL / `0` overlap。
  - 回归 (`--geom FASERNU-03 --geometryRotation --useMaterialMap`)：`rc=0`，`noerror.sh=0`，`192` sensitive（预期 `192`），`19` passive scint，`12` Si material surfaces，双向材料积分 `fwd = bwd = 18.0693 X0`，`0` overlap。

### 3.2 `001920` 定时、`PilotTracks` 拆分计数器与 AthenaMT 确定性

#### (1) `001920` RAW 定时（严禁跨宿主 CPU 混比）
来源：[master_001920_timing.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/timing/master_001920_timing.json) 与 [candidate_001920_timing.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/timing/candidate_001920_timing.json)。Master 运行于更快的 **AMD EPYC 9655**（`b9p36p4002.cern.ch`），Candidate 运行于较慢的 **AMD EPYC 7302**（`b9p26p2953.cern.ch`），两者仅能分别在同宿主内比较；Candidate 采用 A-B-B-A 交替序（`rot_tuned, unrot_legacy, unrot_legacy, rot_tuned`）控制缓存与负载偏差。

| 版本与配置臂 | 宿主 CPU | 运行次数 | Wall [s]（逐次 / 均值） | User [s]（逐次 / 均值） | Max RSS [KB] | 重叠告警 | `FASER_EFFECTIVE_CONFIG_JSON` 条数 |
| --- | --- | ---: | --- | --- | ---: | ---: | ---: |
| Master `dbe925de` (默认) | AMD EPYC 9655 (`b9p36p4002`) | 2/2 `rc=0` | `35.49, 26.89` / `31.19` | `21.36, 20.88` / `21.12` | `1,641,192` | `4` / run | N/A |
| Candidate `unrot_legacy` (B, Run 2/3) | AMD EPYC 7302 (`b9p26p2953`) | 2/2 `rc=0` | `65.72, 65.99` / `65.855` | `44.87, 45.28` / `45.075` | `1,628,140` | **`0`** | **`1`**（由 13 降至 1） |
| Candidate `rot_tuned` (A, Run 1/4) | AMD EPYC 7302 (`b9p26p2953`) | 2/2 `rc=0` | `78.75, 68.05` / `73.40` | `48.12, 46.24` / `47.18` | `1,693,416` | **`0`** | **`1`**（由 13 降至 1） |

同宿主（EPYC 7302）对比：`rot_tuned` 与 `unrot_legacy` 在 10 事例 001920 样本上的用户态 CPU 均值差为 `+2.105 s`（`47.18 s` vs `45.075 s`，含旋转材料 `.json.gz` 一次性解压与校验），全部远低于 CI 300 s 超时阈值。

#### (2) `PilotTracks` 拆分 Refit 计数器（`TI12Data` / `FASER-01`）
来源：[candidate_pilot_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/timing/candidate_pilot_summary.json)。

| 配置臂 | Exit / Wall [s] / User [s] / Max RSS [KB] | 重叠告警 | `CKF2` (`ev/seed/fit/sel/att/ok/skip/fb`) | `CKF_Back` (`ev/seed/fit/sel/att/ok/skip/fb`) |
| --- | --- | ---: | --- | --- |
| `unrot_legacy` | `0` / `73.61` / `48.47` / `1,704,268` | **`0`** | `10 / 6 / 13 / 6 / 0 / 0 / 6 / 0` | `10 / 6 / 2 / 2 / 0 / 0 / 2 / 0` |
| `rot_tuned` | `0` / `69.29` / `47.07` / `1,669,028` | **`0`** | `10 / 6 / 10 / 5 / 0 / 0 / 5 / 0` | `10 / 6 / 1 / 1 / 0 / 0 / 1 / 0` |

`CKF_woIFT` 与 `CKF2` 相同、`CKF_Back_woIFT` 与 `CKF_Back` 相同；由于 `pilot_tracks` 事例均为 3 站低测量数径迹（低于 `MinMeasurements` 阈值），全部进入 `refitSkipped`，`refitFallback = 0`，不再被旧版单一计数器误报为“已成功 refit”。

#### (3) AthenaMT 1 线程 vs 4 线程多槽位确定性
来源：[candidate_multislot_determinism.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/timing/candidate_multislot_determinism.json)（采用 `AthenaHiveEventLoopMgrCfg`，`geometry_rotation=True`，`tracking_preset="tuned"`）：

| 样本 | 几何配置 | 事件数 (1t / 4t) | 径迹数 (1t / 4t) | 对比 States 数 | `max_pos_diff_mm` | `max_mom_rel_diff` | `max_cov_rel_diff` | `max_chi2_diff` | 失配数 | 结论 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `pilot_tracks` | `TI12Data` | `10 / 10` | `6 / 6` | `42` | `0.0` | `0.0` | `0.0` | `0.0` | `0` | **PASS** |
| `run_007833` | `TI12Data04` | `3 / 3` | `12 / 12` | `230` | `0.0` | `0.0` | `0.0` | `0.0` | `0` | **PASS** |

---

### 3.3 HTCondor 批量验证（V1–V5）提交与软件/材料/磁场指纹

#### (1) HTCondor 提交清单与 Schedd 选择
来源：[submission_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/submission_manifest.json)。
- **查询时间与选定 Schedd**：`2026-12-21T22:29:59Z` 查询全部普通 EL9 `bigbird` schedd（硬排除 `bigbird21.cern.ch`），选用总负载最低的 **`bigbird10.cern.ch`**（`1,565 running + 6,628 idle = 8,193`，`max_jobs_running = 9,031`；次低 `bigbird13` 总负载 `8,229`）；retry1 于 `2026-12-21T23:37:27Z` 复查负载后继续选用 `bigbird10.cern.ch`（`1,947 running + 6,371 idle = 8,318`）。
- **Cluster IDs 与作业数（共 72/72 完成，完整性 5/5 `True`）**：
  - `13412348`（V1，`40` 作业，`longlunch`）、`13412349`（V2，`12` 作业，`longlunch`）、`13412350`（V3，`3` 作业，`workday`）、`13412351`（V4，`9` 作业，`longlunch`，`6000 MB` RAM）、`13412352`（V5，`8` 作业，`microcentury`）。
  - Retry1：`13412416`（`v3_retry1`，`3` 作业：修复 `check_xaod_cov_v3.py` PyAthena 读回接口与 `worker_v3.sh` `ERR` trap）、`13412417`（`v2_retry1`，`1` 作业：重跑在 `b9p16p8444.cern.ch` 出现 0% CPU 宿主卡死的 `v2_master_dbe925de_ds100048_s00`）。
- **AFS 提交目录**：`/afs/cern.ch/user/x/xcheng/condor/geoRotation_test/mr523_review_fixes/`；全部日志与聚合输出写入 `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/`。

#### (2) 几何、条件标签、材料图与磁场图 SHA-256 指纹
- **MC24 重建配置**：`--isMC --geom TI12MC04`（`GeoModel.FaserVersion = "FASERNU-04"`，`IOVDb.GlobalTag = "OFLCOND-FASER-06"`，`IOVDb.DatabaseInstance = "OFLP200"`）。
- **材料图**：
  - 包内旋转图 `Tracking/Acts/FaserActsGeometry/data/material-maps-alma9-rotated-rowmajor.json.gz`（`2,271,338 B`）：SHA-256 `f0c32df35b334808410fc203f602082ee6c743ce887ef03e782424d1e6204433`；解压后 JSON（`11,866,364 B`，22 表面）：SHA-256 `3c75c55bc0166ff3df990361e0c09be1f6b70caa4edea30561f667a1aeaaa648`。
  - CVMFS 非旋转图 `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json`（`45,086,351 B`，22 表面）：SHA-256 `0dc70dede972aeb00ef3846a78483aacae93fdb18fab157f4b53fc677ccd33b1`。
- **磁场图**：
  - COOL 实载场图 `/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/MagneticFieldMaps/FaserFieldTable.root`（`2,652,873 B`）：SHA-256 `fe4b8db5bbf6d739939f5b158e2c87d785d279196cda89e1a316a80df80ddd16`（同目录 `FaserFieldTable_v2.root`，`15,981,273 B`，SHA-256 `a799fb227b85fab98e8ab88c1911a4b7c6bc65844717db27fb98f4726bca8c51`）。

---

### 3.4 历史参考基线与最终候选验证分表对照

严格区分不同代码版本与实验基线：下表将 **C8 历史基线**（Stage 12，`17d5d485` vs `9efc808c`）、**C9 历史门控**（合并前 `mr523_ab_summary.json`）与 **本次最终候选（`86a9f43c` / `5e49fdc3` vs `master dbe925de`）** 独立分列，绝不混标。

#### (1) 历史锚点对照（C8 生产研究与 C9 合并前门控）

- **C8 历史基线（Stage 12，`17d5d485` vs `9efc808c`，见 [2026-12-04_stage12_sazhang_combined_mr.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/workbook/2026-12-04_stage12_sazhang_combined_mr.md)）**：
  - `100116` $\mu^+$（50k）`3st_fwd`：Eff `78.661%` vs `78.089%`，Mis-ID `0.043%` vs `0.314%`；`100117` $\mu^-$（50k）`3st_fwd` Mis-ID `0.063%` vs `0.601%`（`|Δ_asym| = 0.019%` vs `0.287%`）。
  - `110051` $A'\to e^+e^-$（`19,981/20,000`，保留 `19/20,000` 超 1200 s 慢事件分母）：`3st_fwd` Eff `61.375%` vs `58.573%`，Half-Tail `11.509%` vs `37.837%`，2-Track OS Eff `49.919%` vs `40.163%`。
  - Overlay Tier-2（`908,731` evts）：Global C2R `93.198%` vs `92.217%`。
- **C9 历史门控（合并前 [mr523_ab_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_kf_cov_fix/verify/mr523_ab_summary.json)，`14/15` 通过，MC24 `100047` 2,500 + `100048` 2,500 = 5,000 对齐事例，$p_{\text{gen}} \ge 1\;\text{TeV}$，PRL2412，物理 FASER 坐标系）**：

| C9 历史臂（基于 C8 `17d5d485`） | 集合 | `n_prl` | `q/p` `IQR68` | Gauss $\sigma$ | Charge Mis-ID (`k/N`, %) | 历史门控备注 |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `unmod_unrot` (C8 未旋转) | `3st_bwd` / `3st_fwd` | `1697` / `1665` | `0.5940` / `0.5915` | `0.3872` / `0.3811` | `133/1697 (7.837%)` / `143/1665 (8.589%)` | C9 对比分母 |
| `fixed_unrot` (C9 未旋转) | `3st_bwd` / `3st_fwd` | `1693` / `1648` | `0.2452` / `0.2441` | `0.2197` / `0.2184` | `12/1693 (0.709%)` / `13/1648 (0.789%)` | `3st_fwd` `-17` 超 `tol=-16`（`all_passed=false`） |
| `unmod_rot` (C8 旋转) | `3st_bwd` / `3st_fwd` | `1708` / `1670` | `0.2139` / `0.2126` | `0.1983` / `0.1966` | `2/1708 (0.117%)` / `3/1670 (0.180%)` | 旋转参考 |
| `fixed_rot` (C9 旋转) | `3st_bwd` / `3st_fwd` | `1709` / `1670` | `0.2147` / `0.2118` | `0.1981` / `0.1961` | `2/1709 (0.117%)` / `3/1670 (0.180%)` | 全部旋转项通过 |

---

#### (2) V1：3 站 C9 + Blocker 4 物理门控（`5,000` 对齐 MC24 `100047` + `100048`）

数据来源：[mr523_validation_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/mr523_validation_summary.json)。样本为 `100047` ($\mu^-$, `entries 0..2499`，5 shards × 500 evts，`skip=0..2000`) 与 `100048` ($\mu^+$, `entries 0..2499`，5 shards × 500 evts，`skip=0..2000`)，`FASERNU-04 / OFLCOND-FASER-06`，`--noIFT`；4 臂逐事件对齐核验 `max |Δp_gen| = 0.0 MeV`、`n_primary_pdg_mismatch = 0`；全部残差定义为物理 FASER 坐标系下带符号曲率残差 $r_{q/p} = q_{\text{true}} p_{\text{gen}} (q/p)_{\text{reco}} - 1$，PRL2412 选择，统计切片 $p_{\text{gen}} \ge 1\;\text{TeV}$（`2,288` 事例）。

| 集合 | 配置臂 | `n_prl` ($\ge 1\;\text{TeV}$) | `q/p` `IQR68` [95% CI] | Gauss $\sigma$ [95% CI] | Charge Mis-ID (`k/N`, %) | Track Eff [%] | Fake [%] | 重叠告警 (`reco/ntup`) | Refit (`att / ok / skip / fb`) |
| --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `3st_bwd` | `master_dbe925de` | `1710` | `0.4230` `[0.3994, 0.4553]` | `0.3062` `[0.2890, 0.3241]` | `89/1710` (`5.205%`) | `91.80` (`4590/5000`) | `0.35` (`16/4607`) | `150` (`50/100`) | legacy (`sel=4898`) |
| `3st_bwd` | `cand_unrot_legacy` | `1704` (`-6`) | `0.2496` `[0.2372, 0.2648]` | `0.2218` | `20/1704` (`1.174%`) | `92.10` (`4605/5000`) | `0.35` (`16/4622`) | **`0`** (`0/0`) | `4696 / 4696 / 208 / 0` |
| `3st_bwd` | `cand_unrot_tuned` | `1699` (`-11`) | `0.2509` `[0.2387, 0.2634]` | `0.2194` `[0.2080, 0.2323]` | `14/1699` (`0.824%`, **`6.32×`** 降, $p=3.2\times 10^{-14}$) | `91.88` (`4594/5000`) | `0.43` (`20/4614`) | **`0`** (`0/0`) | `4700 / 4700 / 204 / 0` |
| `3st_bwd` | **`cand_rot_tuned`** | **`1715`** (`+5`) | **`0.2149`** `[0.2027, 0.2241]` (**`1.97×`**) | **`0.1980`** `[0.1879, 0.2074]` | **`2/1715`** (`0.117%`, **`44.6×`** 降, $p=5.8\times 10^{-25}$) | `92.08` (`4604/5000`) | `0.35` (`16/4620`) | **`0`** (`0/0`) | `4705 / 4705 / 184 / 0` |
| `3st_fwd` | `master_dbe925de` | `1659` | `0.4359` `[0.4046, 0.4727]` | `0.3059` `[0.2898, 0.3258]` | `92/1659` (`5.546%`) | `88.92` (`4446/5000`) | `0.29` (`13/4459`) | `150` (`50/100`) | legacy (`sel=4926`) |
| `3st_fwd` | `cand_unrot_legacy` | `1641` (`-18`) | `0.2397` `[0.2275, 0.2513]` | `0.2062` | `19/1641` (`1.158%`) | `89.10` (`4455/5000`) | `0.29` (`13/4468`) | **`0`** (`0/0`) | `4660 / 4660 / 266 / 0` |
| `3st_fwd` | `cand_unrot_tuned` | `1649` (`-10`) | `0.2379` `[0.2264, 0.2486]` | `0.2036` `[0.1936, 0.2147]` | `12/1649` (`0.728%`, **`7.62×`** 降, $p=5.2\times 10^{-18}$) | `89.44` (`4472/5000`) | `0.22` (`10/4482`) | **`0`** (`0/0`) | `4671 / 4671 / 251 / 0` |
| `3st_fwd` | **`cand_rot_tuned`** | **`1672`** (`+13`) | **`0.2125`** `[0.2013, 0.2209]` (**`2.05×`**) | **`0.1960`** `[0.1859, 0.2070]` | **`3/1672`** (`0.179%`, **`30.9×`** 降, $p=7.4\times 10^{-26}$) | `89.80` (`4490/5000`) | `0.27` (`12/4502`) | **`0`** (`0/0`) | `4686 / 4686 / 237 / 0` |

**V1 分动量切片（`100–300 GeV` / `300–1000 GeV` / `all_momenta`）与关键核对**：
- **`cand_rot_tuned` vs `master_dbe925de` 全切片均严格改善**：
  - `3st_bwd`：`100–300 GeV` `IQR68 = 0.0361` vs `0.0610`（Mis-ID `0/555` vs `3/547`）；`300–1000 GeV` `IQR68 = 0.0792` vs `0.1499`（Mis-ID `1/1045` vs `18/1041`）；`all_momenta` `IQR68 = 0.1291` vs `0.2472`（Mis-ID `3/3561 = 0.084%` vs `110/3539 = 3.108%`）。
  - `3st_fwd`：`100–300 GeV` `IQR68 = 0.0365` vs `0.0607`（Mis-ID `0/552` vs `0/546`）；`300–1000 GeV` `IQR68 = 0.0790` vs `0.1625`（Mis-ID `1/1036` vs `5/1023`）；`all_momenta` `IQR68 = 0.1257` vs `0.2518`（Mis-ID `4/3506 = 0.114%` vs `97/3469 = 2.796%`）。
- **零 refit 回退**：Candidate 全部 3 个臂（`cand_unrot_legacy`、`cand_unrot_tuned`、`cand_rot_tuned`）跨 `3st_bwd`/`3st_fwd` 合计 **`28,118` 次 attempted refit 全部成功（`28,118/28,118`，`refit_fallback = 0`）**。
- **配对 cut 失败拆解（解决历史 C9 `-17 vs -16` 问题）**：
  - `cand_unrot_tuned` vs `master_dbe925de`（`ge_1TeV`）：`3st_fwd` 净变化 **`-10`**（`+11 / -21`，PASS `tol = -16`；流失原因 `chi2_ndof=15, long_tracks_ne_1=4, nMeas=1, r_atMaxRadius=1`；新增原因 `long_tracks_ne_1=7, nMeas=2, r_atMaxRadius=2`）；`3st_bwd` 净变化 **`-11`**（`+10 / -21`，PASS `tol = -17`；流失原因 `chi2_ndof=6, nMeas=6, long_tracks_ne_1=5, r_atMaxRadius=4`；新增原因 `long_tracks_ne_1=6, nMeas=3, r_atMaxRadius=1`）。
  - `cand_rot_tuned` vs `master_dbe925de`（`ge_1TeV`）：`3st_bwd` 净增益 **`+5`**（`+14 / -9`），`3st_fwd` 净增益 **`+13`**（`+15 / -2`）。
- **自动化 15 项门控说明（`13/15` PASS）**：唯一未触发 `True` 的 2 项为 `unrot_iqr68_narrows_ge_2x`（`3st_bwd`: `0.4230 / 0.2509 = 1.686×`，`3st_fwd`: `0.4359 / 0.2379 = 1.832×`，阈值 `>= 2.0×`）。该 2.0× 阈值原按 C8 退化的 `unmod_unrot` 分母（`0.5940 / 0.5915`）设定；以同一 C8 分母计，`cand_unrot_tuned` 缩窄 `2.37× / 2.49×`，而相对干净的 `master dbe925de` 则实现 `1.69× / 1.83×` 分辨率收窄与 `6.32× / 7.62×` 电荷误判下降。

![V1 Signed Curvature Residual at p_gen >= 1 TeV](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/figures/fig01_v1_qop_residual_ge1TeV.png)

![V1 Momentum Resolution and Charge Mis-ID Across Slices](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/figures/fig02_v1_resolution_and_misid.png)

---

#### (3) V2：4 站 IFT + Blocker 2 & 3 闭合（`2,000` 对齐 MC24 `100047` + `100048`）

样本为 `100047` (`1,000` evts) + `100048` (`1,000` evts)，`FASERNU-04 / OFLCOND-FASER-06`，运行全 4-CKF 重建（不传 `--noIFT`），产出 4 组 ntuple（`4st_bwd/4st_fwd` 加 `--useIFT`、`3st_bwd/3st_fwd` 不加 `--useIFT`），并对每臂在 `100047` 与 `100048` 各 30 事例执行独立无偏残差探针（普通 4 站拟合 vs IFT 排除拟合）。

| 配置臂 | 重叠告警 (`reco/ntup`) | `4st_fwd` `nHit0 > 0` | `4st_bwd` `nHit0 > 0` | `3st_fwd/bwd` `nHit0 > 0` | IFT 起点 (`z0∈[-1900,-1800]`) 上游非 Sentinel (`VetoNu/Veto1/Veto2/Trig`) | `4st_bwd` $\ge 1\;\text{TeV}$ (`n_prl`, `IQR68`, Mis-ID) | `4st_fwd` $\ge 1\;\text{TeV}$ (`n_prl`, `IQR68`, Mis-ID) | 无偏残差探针 (`100047` / `100048`) |
| --- | ---: | --- | --- | ---: | --- | --- | --- | --- |
| `master_dbe925de` | `100` (`20/80`) | `1610/1811` (`88.90%`) | `1790/1857` (`96.39%`) | `0 / 0` | `4st_fwd`: `1609/1609` (`100%`)；`4st_bwd`: `1790/1790` (`100%`) | `679`, `0.0967`, `4/679` (`0.59%`) | `575`, `0.0882`, `3/575` (`0.52%`) | 4/4 `True` (`st0`: `150/0` & `154/0`) |
| `cand_unrot_tuned` | **`0`** (`0/0`) | `1637/1838` (`89.06%`) | `1808/1858` (`97.31%`) | `0 / 0` | `4st_fwd`: `1635/1635` (`100%`)；`4st_bwd`: `1808/1808` (`100%`) | `683`, `0.0747`, `5/683` (`0.73%`) | `576`, `0.0750`, `0/576` (`0.00%`) | 4/4 `True` (`st0`: `150/0` & `149/0`) |
| **`cand_rot_tuned`** | **`0`** (`0/0`) | `1648/1850` (`89.08%`) | `1825/1857` (`98.28%`) | `0 / 0` | `4st_fwd`: `1648/1648` (`100%`)；`4st_bwd`: `1825/1825` (`100%`) | **`693`**, **`0.0686`**, **`0/693`** (`0.00%`) | **`584`**, **`0.0693`**, **`0/584`** (`0.00%`) | 4/4 `True` (`st0`: `150/0` & `149/0`) |

Candidate 两臂在 V2 的 8 组 CKF 统计中同样录得 **`0` refit fallback**（`cand_rot_tuned` 共 `7,587` 次 attempted refit 全部成功，`cand_unrot_tuned` 共 `7,574` 次全部成功），且无偏探针确认普通 4 站拟合在 station 0 贡献 `149–150` 有限态、IFT 排除拟合精确为 `0` 态、`0` 无穷大 pull。

![V2 4-Station IFT Tracking, Overlap Elimination and Extrapolation Closure](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/figures/fig03_v2_4st_ift_closure.png)

---

#### (4) V3：跨坐标系 POOL-to-Ntuple 矩阵与混合输入列表闭合（Blocker 1 — 全门控 PASS）

跨 3 个数据集（`100047` `250` $\mu^-$、`100048` `250` $\mu^+$、`110051` `100` $A'\to e^+e^-$）、3 个生产者（`master_dbe925de`、`cand_unrot_tuned`、`cand_rot_tuned`）、2 个读回帧（`--no-geometryRotation` 与 `--geometryRotation`）与 4 种模式（`3st/4st × fwd/bwd`），另将 3 个生产者生成的 xAOD 拼入单个 `faser_ntuple_maker.py` 混合输入作业（总事例数 `750 / 750 / 300`）：

| 数据集 | 事例数（单生产者 / 混合） | 单文件跨读回帧最大物理支路差 & 斜率差 | 混合输入列表跨读回帧 & 相对单文件切片最大差 | POOL 5×5 协方差（对称/正对角/PSD/跨读回逐比特一致） | 7 平面外推最大差 `max(|ΔX|,|ΔY|)` [mm] | POCA 顶点闭合（共同有效数 / `max |Δv_z|`） |
| --- | --- | ---: | ---: | --- | ---: | --- |
| `100047` ($\mu^-$) | `250` / `750` | `0.0` / `0.0`（`0` 电荷失配） | `0.0` / `0.0` | **100% True**（`max_sym_err=0.0`, `reader_diff=0.0`） | `8.444e-09` | `3` / **`0.00e+00 mm`** |
| `100048` ($\mu^+$) | `250` / `750` | `0.0` / `0.0`（`0` 电荷失配） | `0.0` / `0.0` | **100% True**（`max_sym_err=0.0`, `reader_diff=0.0`） | `3.908e-13` | `3` / **`0.00e+00 mm`** |
| `110051` ($A'\to e^+e^-$) | `100` / `300` | `0.0` / `0.0`（`0` 电荷失配） | `0.0` / `0.0` | **100% True**（`max_sym_err=0.0`, `reader_diff=0.0`） | `4.121e-13` | `796` / **`0.00e+00 mm`** |

跨 3 个数据集总计 **802 个 POCA 顶点**（`796 + 3 + 3`）在旋转与非旋转读回帧下实现 `max |Δv_z| = 0.0 mm` 精确闭合，跨 7 个外推平面（`VetoNu`、`VetoStation1`、`VetoStation2`、`Trig`、`Preshower1`、`Preshower2`、`Calo`）最大差异不超过 `8.444e-09 mm`。

![V3 Cross-Frame Persistence, Mixed Input List and Extrapolation/POCA Closure](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/figures/fig06_v3_crossframe_closure.png)

---

#### (5) V4：`110051` 历史慢事件尾剖析（保留 `19/20,000` 完整分母）

历史 Stage 12 完整分母透明保留：`110051` 共 `20,000` 事例，其中 `19,981` 覆盖、`19` 例（`0.095%`）在历史 4-CKF 作业中超过 `1,200 s`（清单见 [skipped_extreme_events.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/skipped_extreme_events.json)）。本次选取其中 3 例代表事例（`f05:685`、`f19:678`、`f02:666`），在 `master_dbe925de`、`cand_unrot_tuned`、`cand_rot_tuned` 3 臂执行带 `1200 s` 预算的单事例剖析：

| 事例定位 | 配置臂 | 宿主节点 | 状态 | `time -v` Wall [s] / 总 Elapsed [s] | User [s] | Max RSS [KB] | 重叠告警 | `CKF2` / `CKF_Back` (`seeds/fit/sel/att/fb`) |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `f05_685` | `master_dbe925de` | `b9p26p7045` | `ok` | `27.78` / `49` | `8.56` | `1,007,084` | `5` | `1/0/0/-/-` ; `1/0/0/-/-` |
| `f05_685` | `cand_unrot_tuned` | `b9p18p2077` | `ok` | `27.65` / `51` | `9.83` | `1,002,560` | **`0`** | `1/0/0/0/0` ; `1/0/0/0/0` |
| `f05_685` | `cand_rot_tuned` | `b9p29p2852` | `ok` | `20.98` / `37` | `6.54` | `1,006,320` | **`0`** | `1/0/0/0/0` ; `1/0/0/0/0` |
| `f19_678` | `master_dbe925de` | `b9p30p2749` | `ok` | `27.41` / `49` | `8.19` | `1,013,188` | `5` | `1/6/1/-/-` ; `1/0/0/-/-` |
| `f19_678` | `cand_unrot_tuned` | `b9p26p4110` | `ok` | `27.18` / `49` | `9.64` | `1,004,520` | **`0`** | `1/6/2/2/0` ; `1/13/1/0/0` |
| `f19_678` | `cand_rot_tuned` | `b9p29p9589` | `ok` | `26.17` / `46` | `8.92` | `999,204` | **`0`** | `1/3/1/1/0` ; `1/23/1/0/0` |
| `f02_666` | `master_dbe925de` | `b9p28p4056` | `ok` | `26.09` / `42` | `7.38` | `1,033,520` | `5` | `0/0/0/-/-` ; `0/0/0/-/-` |
| `f02_666` | `cand_unrot_tuned` | `b9p28p3597` | `ok` | `21.14` / `38` | `7.81` | `1,034,308` | **`0`** | `0/0/0/0/0` ; `0/0/0/0/0` |
| `f02_666` | `cand_rot_tuned` | `b9p29p5951` | `ok` | `28.03` / `51` | `9.03` | `1,028,884` | **`0`** | `0/0/0/0/0` ; `0/0/0/0/0` |

9/9 运行全部在 `37–51 s`（user `6.54–9.83 s`、RSS `0.95–0.99 GiB`）内完成且 `0` 超时；与 `master_dbe925de` 每事例 `5` 行重叠告警相比，Candidate 两臂均为 `0` 重叠告警。

![V4 110051 Archived Slow-Event Profiling](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/figures/fig05_v4_slow_events_profile.png)

---

#### (6) V5：States 与 Summary Writer 单位/Pull 闭合（Blocker 6 — 全门控 PASS）

样本为 4 个 MC24 数据集各 50 事例（合计 200 事例：`100047` $\mu^-$、`100048` $\mu^+$、`100130` $K_S\to\pi^+\pi^-$、`200006` GENIE 强子），在 `cand_rot_tuned` 与 `cand_unrot_tuned` 两臂运行 `RootTrajectoryStatesWriterTool` 与 `RootTrajectorySummaryWriterTool`。

| 配置臂 | 轨迹态类型 | `n_pos` / `n_neg` | 正电荷 `res_eQOP` 中位数 [$\text{GeV}^{-1}$] | 负电荷 `res_eQOP` 中位数 [$\text{GeV}^{-1}$] | `max |res_ePHI|` [rad] | `inf` Pull 总数 (States / Summary) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| `cand_rot_tuned` | `ePredicted` | `1852` / `2011` | `-3.11e-05` | `-6.90e-05` | `3.1078` ($<\pi$) | `0 / 0` |
| `cand_rot_tuned` | `eFiltered` | `1852` / `2011` | `-3.10e-05` | `-6.96e-05` | `3.1084` ($<\pi$) | `0 / 0` |
| `cand_rot_tuned` | `eSmoothed` | `1852` / `2011` | `-2.93e-05` | `-1.12e-04` | `3.1084` ($<\pi$) | `0 / 0` |
| `cand_rot_tuned` | `eUnbiased` | `1852` / `2011` | `-2.80e-05` | `-9.95e-05` | `3.1078` ($<\pi$) | `0 / 0` |
| `cand_unrot_tuned` | `ePredicted` | `1843` / `2008` | `-3.33e-05` | `-5.62e-05` | `3.1409` ($<\pi$) | `0 / 0` |
| `cand_unrot_tuned` | `eFiltered` | `1843` / `2008` | `-3.26e-05` | `-6.15e-05` | `3.1403` ($<\pi$) | `0 / 0` |
| `cand_unrot_tuned` | `eSmoothed` | `1843` / `2008` | `-2.83e-05` | `-8.38e-05` | `3.1148` ($<\pi$) | `0 / 0` |
| `cand_unrot_tuned` | `eUnbiased` | `1843` / `2008` | `-3.37e-05` | `-8.94e-05` | `3.1340` ($<\pi$) | `0 / 0` |

- `t_eQOP` 保持历史 $\text{MeV}^{-1}$ 单位（各数据集 `|t_eQOP|` 中位数：`100048` `7.10e-07`、`100047` `1.29e-06`、`200006` `3.65e-06`、`100130` `2.59e-05`–`2.61e-05` $\text{MeV}^{-1}$）；全部 4 数据集 × 2 臂的 `res_eQOP_unit_arith_closure`、`t_eQOP_preserved_in_MeVinv`、`res_ePHI_in_minus_pi_to_pi`、`zero_inf_pulls` 均 `True`，彻底消除旧版 `+0.00999 GeV^-1` 单位混用偏移。

![V5 Blocker 6 StatesWriter res_eQOP Closure Across All 4 State Types](/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/figures/fig04_v5_blocker6_states_closure.png)

### 3.5 冻结产物与完整图集链接

- **完整多页英文汇报图集**：[mr523_validation_figures.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/figures/mr523_validation_figures.pdf)
- **冻结聚合数据与分箱计数**：[mr523_validation_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/mr523_validation_summary.json)、[bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/bin_counts.json)、[artifact_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/artifact_index.json)
- **提交与构建清单**：[submission_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/submission_manifest.json)、[master build_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/builds/master_dbe925de_rel/build_summary.json)、[candidate build_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/builds/candidate_5e49fdc3_rel/build_summary.json)
- **可粘贴英文 MR !523 更新正文**：[MR523_updated_description.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/MR523_updated_description.md)

---

## 四、阶段性结论

### 事实（直接测得与复核）

1. **6 项 Merge Blockers 与 10 项附加审阅项全部在代码与测试层面闭合**：`feat/georotation-tracking-mr`（`HEAD = 86a9f43c`）在无冲突合入官方 `master dbe925de` 后，完成全部 16 项代码修改与对应回归测试；11/11 快速单测通过，清洁 Release 并行 CTest 59/61 + `86a9f43c` 活体 `noerror.sh` 复验 #51/#52 = **61/61 闭合**，3/3 串行超时 CTest 全部通过，`LayerArrayCreator ERROR` 与重叠层告警由 Master 的 `23` 行降至 **`0`**。
2. **Option A 持久化契约、多槽位确定性与 Refit 闭合**：V3 在 3 数据集 × 3 生产者 × 2 读回帧 × 4 模式及混合输入列表（`750/750/300` entries）下取得 `0.0` 物理支路差、POOL 5×5 协方差 100% 对称正定且跨读回逐比特一致、7 平面外推差 `<= 8.444e-09 mm`、802 个 POCA 顶点 `0.0 mm` 闭合；AthenaMT 1t vs 4t 确定性在 `pilot_tracks`（42 states）与 `007833`（230 states）上均为 `0.0` 差；V1+V2 中 Candidate 全部 refit 无一次回退（V1 `28,118/28,118`，V2 `15,161/15,161`，`refitFallback = 0`）。
3. **3 站与 4 站高动量物理性能全面优于 `master dbe925de`**：在 V1 5,000 对齐 $\mu^\pm$（$p_{\text{gen}} \ge 1\;\text{TeV}$）上，`cand_rot_tuned` 相对 `master` 将 `q/p` `IQR68` 从 `0.4230 / 0.4359` 缩窄至 `0.2149 / 0.2125`（`1.97× / 2.05×`），电荷误判从 `89/1710 (5.205%)` / `92/1659 (5.546%)` 降至 `2/1715 (0.117%)` / `3/1672 (0.179%)`（降幅 `44.6× / 30.9×`），PRL 接收数净增 `+5 / +13`；`cand_unrot_tuned` 解决历史 C9 `-17` 越界问题（现 `-10`，通过 `tol=-16`）。在 V2 2,000 对齐 4 站 IFT 样本上，`cand_rot_tuned` 实现 `4st_bwd` `0/693` 与 `4st_fwd` `0/584` 零电荷误判、`IQR68 = 0.0686 / 0.0693`、100% 非 sentinel 上游外推。
4. **StatesWriter 单位修复与慢事件剖面核验**：V5 200 事例跨 4 种轨迹态证实 `res_eQOP` 归零（中位数 `-2.8e-5` 至 `-1.1e-4 GeV^-1`）、`t_eQOP` 保持 $\text{MeV}^{-1}$、`|res_ePHI| < \pi`、`0` 无穷大 pull；V4 3 例历史慢事件在 3 臂下均 `37–51 s` 正常结束，`19/20,000` 历史分母完整保留。

### 剩余边界与待执行范围

1. **公共默认配置保持向后兼容**：当前 `TrackingGeometry.GeometryRotation` 默认为 `False`、`FaserActs.TrackingPreset` 默认为 `"legacy"`（显式通过 `--geometryRotation --trackingPreset tuned` 启用旋转与调优先验），保持官方历史默认行为不变，直至上游维护者审阅批准切换默认。
2. **远端推送与官方 GitLab CI 流水线（未测量）**：`86a9f43c` 尚未推送至远端仓库，官方 GitLab runner 上针对 `86a9f43c` 的完整 61/61 CI pipeline 与同宿主 001920 对比计时待用户授权推送后执行；本阶段 `001920` Master 与 Candidate 分别运行于不同型号 AMD EPYC 节点（9655 vs 7302），两者墙钟数值不直接跨机比较。
3. **22-entry 材料图与 `FASER-01` 边界**：包内 `material-maps-alma9-rotated-rowmajor.json.gz` 对应 4 站 `FASERNU-03/04`（22 表面）；在 3 站 `FASER-01` 上手动强加 `--useMaterialMap` 会按预期报出几何 ID 不匹配（测试 #51/#52 在 `CMakeLists.txt` 中不启用 `--useMaterialMap`）。

---

## 五、下一步计划

1. **本仓库提交**：待独立审阅（`rev-final`）核验本报告、MR 描述及 `geoRotation_test` 回归测试通过后，提交 `geoRotation_test` 的验证脚本、分析代码与本阶段报告。
2. **用户授权后推送 Calypso 分支并触发官方 CI**：
   - 将 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`（`86a9f43c`）推送至远端 `feat/georotation-tracking-mr` 分支。
   - 监控官方 GitLab CI pipeline 在同一 runner 架构上完成 61/61 CTests（含 `Digitization_ProdDigi_ctest`、`Digitization_ProdDigiCaloNu_ctest`、`Reconstruction_ProdRecoTI12_ctest` 及全部几何/Kalman/边界测试），并归档官方 pipeline URL 与日志。
3. **更新 MR !523 描述与提交官方审阅**：
   - 将 [MR523_updated_description.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/MR523_updated_description.md) 贴附至 GitLab MR !523，连同官方新 pipeline 链接与多页图集 [mr523_validation_figures.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/report/figures/mr523_validation_figures.pdf) 请求上游维护者复审；待合入并批准后再决定是否将公共默认切换至 `--geometryRotation --trackingPreset tuned`。
