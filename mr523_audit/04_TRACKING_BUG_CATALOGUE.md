# Calypso ACTS Geometry Rotation（MR !523 / Draft !529 / Master `43dc6000`）全链追踪缺陷台账（04_TRACKING_BUG_CATALOGUE）

- **交付日期**：2026-12-29
- **覆盖范围**：全链 5 大技术域（§6.1 坐标变换与磁场、§6.2 径迹参数化与协方差、§6.3 寻迹/拟合/种子/平滑/诊断写出/合轨/多线程、§6.4 外推/`CreateTrkTrackTool`/POCA/`NtupleDumper`/CLI、§6.5 材料图/几何构建/对准），完整汇总 Areas 1–3 与 Phase D 跨模块审视发现的全部条目。
- **对照 Git 基线**：
  - `official/master`：`43dc6000`（含 `!530` 四站追踪、`!531` `tracking-features-mr`、`!532`）
  - Draft `!529`（已合入 `!533` 并 rebase 至 `43dc6000`）：`da076044`
  - MR `!523` 本地完整候选（`backup/original-mr523`）：`92edaf0d`（及远端推送版 `ebadaa49`）
- **分类统计总览**：
  - **Confirmed Bugs / Convention Defects（已确证缺陷）**：**35 项**（`BUG-01`–`BUG-35`，含 1 项已确证接口命名/数学约定缺陷 `BUG-19`）
    - 其中仍在 `92edaf0d` 残留的未关闭缺陷：**8 项**（`BUG-05, BUG-09, BUG-15, BUG-18, BUG-19, BUG-25, BUG-31, BUG-32/33/34` 局部残留）
    - 其中属于未触及上游包的独立高危缺陷：**2 项**（`BUG-21` `MergeTracksAlg`、`BUG-22` `SegmentFitAlg` MT 静态竞争）
  - **Suspected / Latent Issues（潜在/条件隐患）**：**4 项**（`LAT-01`–`LAT-04`；另注明 1 项已证伪疑点 `!533` `FaserActsLayerBuilder.cxx:84`）
  - **Numerical Limitations（坐标系/算法固有数值限制）**：**3 项**（`NUM-01`–`NUM-03`）
  - **Reconstruction Tuning Choices（重建调优与工程选择，非程序缺陷）**：**5 项**（`TUNE-01`–`TUNE-05`）

---

## 0. 全量总览索引表（Master Summary Table）

### 0.1 已确证缺陷总表（`BUG-01`–`BUG-35`）

| ID | 域 | 严重度 | 简述（核心文件） | `master` (`43dc6000`) | `!529` (`da076044`) | `92edaf0d` | 影响帧 | 目标 MR |
| :-: | :-: | :-: | --- | :-: | :-: | :-: | :-: | :-: |
| `BUG-01` | §6.1 | **Critical** | `ActsGeometryConfig.py:19–23` 缺 flag 抛 `RuntimeError` + `AllConfigFlags.py` `six`/`_moduleExists` 缺陷 | 部分 | **YES** | FIXED | Both | **MR A** |
| `BUG-02` | §6.1 | **Med-High** | `FASERMagneticFieldWrapper.h:69,96,98` 对矢量 `B` 误用仿射 `*`、赋值笔误、无 null/`allFinite` 防护 | 部分 | **YES** | FIXED | Both / Rot | **MR A** |
| `BUG-03` | §6.1 | **Medium** | `FaserActsTrackingGeometryTool.cxx:49–53` 无效 `ReadCondHandle` 继续解引用 UB | **YES** | **YES** | FIXED | Both | **MR A** |
| `BUG-04` | §6.1 | **High** | `FaserActsExtrapolationTool.cxx` `loopProtection` 帧依赖 + `Constant` 场缺 `* 1_T`（差 3,336×）/未旋转/强制条件库 | **YES** | **YES** | FIXED | Both | **MR A** |
| `BUG-05` | §6.1 | **Medium** | `FaserActsExtrapolationAlg.cxx:101–134` 旋转系仍沿活动 `+z`（物理 `-x_F`）侧向发射粒子 | **YES** | **YES** | **OPEN** | Rot | **MR A** |
| `BUG-06` | §6.2 | **Critical** | `!529` `CKF2Config.py` 旋转系保留极区 `covPhi=0.1089`（`-20.9/-27.2 pp` 16mm 深坑）并硬编码 `writeMeasurements=True` | N/A | **YES** | FIXED | Rot | **MR A** |
| `BUG-07` | §6.2 | **High** | `CKF2Config.py:55–56` / `TI12CKF2Config.py:51–52` `covLoc0`/`covLoc1` 对调写反（`23.52%` vs `6.30%` 串扰） | **YES** | **YES** | 可选修 | Both | **MR B1** |
| `BUG-08` | §6.2 | **Critical** | `KalmanFitterTool.cxx` 双重 `10×` 仅对角膨胀（`4ST>3ST` 倒挂 + `7.64×` TeV mis-ID）+ 未输运 `-10 mm` 平面/无 IFT 钳位 | **YES** | **YES** | FIXED | Both | **MR B1** |
| `BUG-09` | §6.2 | **Medium** | `CKF2Config.py:66–108` & `CircleFitTrackSeedTool.cxx:40–53` 未拒绝负协方差覆写与非正 `std_cluster` | **YES** | **YES** | **OPEN** | Both | **MR B2** |
| `BUG-10` | §6.3 | **Critical** | `!530` `TrackFitterFunction.cxx:11` `removeIFTClusters` 判 `z < -2000` 对真实 IFT（`-1860.15 mm`）**100% 失效** | **YES** | **YES** | FIXED | Both | **MR B1** |
| `BUG-11` | §6.3 | **High** | `TrackFitterFunction.cxx:25` `FaserActsOutlierFinder` 读取预更新恒为 `0` 的 `state.chi2()`，离群点剔除完全死代码 | **YES** | **YES** | FIXED | Both | **MR B1** |
| `BUG-12` | §6.3 | **Critical** | `!529` `KalmanFitterTool.cxx` `fit()` 读 `position().x()-10` 违背物理 `Trk::Track` 契约 + `getUnbiasedResidualImpl` 完全未旋转 | N/A | **YES** | FIXED | Rot | **MR A** |
| `BUG-13` | §6.3 | **High** | `ActsInterop/Measurement.h:92` `MeasurementCalibratorAdapter` 绑定临时对象致悬垂引用 UB | **YES** | **YES** | FIXED | Both | **MR A / B1** |
| `BUG-14` | §6.3 | **High** | `CircleFitTrackSeedTool.{h,cxx}` & `CircleFit.cxx` 静态 map 致 MT `SIGSEGV` + 去重死循环 + 750 条共线 `NaN` 排序 UB + 稀疏索引 | **YES** | **YES** | FIXED | Both | **MR B2** |
| `BUG-15` | §6.3 | **High** | `CKF2.h:71` & `CKF2.cxx:84–86,243,304–308` 忽略 `MinNumberMeasurements` 放行 3/4-hit 短径迹 + `NaN chi2` 排序未守卫 + 死 `m_fitter` | **YES** | **YES** | **OPEN** | Both | **MR B2** |
| `BUG-16` | §6.3 | **High** | `RootTrajectoryStatesWriterTool.cxx:51,57,378,640` `rMax_fit[3]` 栈溢出 + 双重 `new TTree` 泄漏 + `q/p` & `t` 单位错配 | **YES** | **YES** | FIXED | Both | **MR A(OOB) + B3** |
| `BUG-17` | §6.3 | **Medium** | `RootTrajectorySummaryWriterTool` & `RootSeedWriteTool` 实数据空 `simData` 崩溃、漏 `.clear()`、`continue` 错行、`counts>1` 抛异常、强子 PDG 错 | **YES** | **YES** | FIXED | Both | **MR B3** |
| `BUG-18` | §6.3 | **Medium** | `RootAlignmentDerivativesWriterTool.cxx:148,230,294–315` 每 state 重置 `save=true` 覆盖越界态 + `NaN` 穿透 + 12 导数未检 `-99999.` 哨兵 | **YES** | **YES** | **OPEN** | Both | **MR B3** |
| `BUG-19` | §6.3 | **Medium** | *(Convention Defect)* `RootAlignmentDerivativesWriterTool.cxx:573–586,616` `par_qop` 实算 $\partial x/\partial(p/q)$ 而非 $\partial x/\partial(q/p)$ | **YES** | **YES** | **OPEN** | Both | **MR B3 / Doc** |
| `BUG-20` | §6.3 | **Medium** | `OverlayRDOAlg.cxx:148` & `SelectRDOAlg.cxx:183` 未判空 `dynamic_cast` 解引用 SIGSEGV | **YES** | **YES** | FIXED | Both | **MR B2** |
| `BUG-21` | §6.3 | **High** | *(未触及上游)* `MergeTracksAlg.cxx` `BUG-M2..M5`（漏模块 ID、4-st 短径迹错杀 3-st 长径迹、`SeenByBoth` 控制流、`ndof<=0`） | **YES** | **YES** | 未改 | Both | **Follow-up B5** |
| `BUG-22` | §6.3 | **Critical** | *(未触及上游)* `SegmentFitAlg.h:187,188,286` 3 个可写 `static` 成员致 4 线程 AthenaMT `46/200` 事件漂移（`max 8,412 mm`） | **YES** | **YES** | 未改 | Both | **Follow-up B4** |
| `BUG-23` | §6.3 | **Low-Med** | `!529` `TruthBasedInitialParameterTool` 6 行死 include 且旋转未适配；`!531` `AlignmentTrackFinderAlg.cxx:105,163` 非原子 MT 计数 | 部分 | **YES** | 清理前者 | Rot / MT | **MR A(清) / Follow-up** |
| `BUG-24` | §6.4 | **Critical** | `!529` `CreateTrkTrackTool.cxx:123–130` 持久化旋转系 `Trk::Track`，静默破坏 11+ 下游消费者 | N/A | **YES** | FIXED | Rot | **MR A** |
| `BUG-25` | §6.4 | **High** | `CreateTrkTrackTool.cxx:140` (`master:99`) `<5` hit 径迹 `nMeasurements()-5` 无符号下溢 → `numberDoF=-2147483648` 并绕过 `chi2/ndof<25` | **YES** | **YES** | **OPEN** | Both | **MR A** |
| `BUG-26` | §6.4 | **Medium** | `CreateTrkTrackTool.cxx:66,113–128` 每态 `new FitQualityOnSurface` 永久堆泄漏 + 缺 stereo 2×2 curvilinear 投影（`~18 µm`） | **YES** | **YES** | FIXED | Both | **MR A** |
| `BUG-27` | §6.4 | **Critical** | `PointOfClosestApproachSearchTool` `!529` 旋转下完全损坏 + `master` 4 `mutable` MT 竞争、`i<nSteps-1` 堆越界、`cov(i,4)` 错缩时间行 | 部分 | **YES** | FIXED | Both / Rot | **MR A** |
| `BUG-28` | §6.4 | **Critical** | `!529` `NtupleDumperAlg.cxx:2091–2156` `FASERNU-05` PixelPreshower 留 `// TODO` + `VetoNu`/Preshower/Calo 硬编码方向 | 部分 | **YES** | FIXED | Rot / Both | **MR A** |
| `BUG-29` | §6.4 | **High** | `faser_ntuple_maker.py:369–382` 4-st merge 接线错静默读 3-st、`--overflowFilt` 崩溃、`faser_reco.py:211` `{args.config}` 崩溃 + `Track_hitSet` 索引错位 | **YES** | **YES** | FIXED | Both | **MR A(1行) + MR B3** |
| `BUG-30` | §6.5 | **Critical** | `!529` `FaserActsTrackingGeometrySvc.cxx:88–96` 旋转系直接加载未旋转 CVMFS 材料图（`110051` 左尾 `10.543% → 34.151%`） | N/A | **YES** | FIXED | Rot | **MR A** |
| `BUG-31` | §6.5 | **High** | `92edaf0d` `RotatedMaterialMap.py:237` & `FaserJsonMaterialDecorator.cxx:244` 漏检横向 Y 偏移（`-30 mm` 致 `-44.2%/+54.4%` $X/X_0$ 误差）与重复 `binX` + `validate_or_rotate` 漏 `Volumes` | N/A | N/A | **OPEN** | Both | **Drop(MR A) / MR C** |
| `BUG-32` | §6.5 | **High** | `FaserActsMaterialMapping.cxx:39–40,100–145` `!529` 未旋转化/空 context；`92edaf0d` L136 仍硬编码 `z_ini=-4000` 反向步长错 | **YES** | **YES** | 部分 **OPEN** | Rot / Both | **MR C** |
| `BUG-33` | §6.5 | **Medium** | `FaserActsMaterialJsonWriterTool.cxx:54` 空 `m_cfg.context`（`processSensitives=true` 崩）+ `MaterialTrackWriterSvc` `!529` 缺旋转 context & 全版本忽略 ROOT 写盘失败 | **YES** | **YES** | 部分 **OPEN** | Both | **MR C** |
| `BUG-34` | §6.5 | **Med-High** | `FaserActsLayerBuilder.cxx:108–134,111,225` 重合被动闪烁体（200 告警）、Veto `getXHalfLength` 复制给 Y、Run 15000 IFT `2.43 mm` 超出 `±2 mm` 包络 | **YES** | **YES** | L111 **OPEN** | Both | **MR C** |
| `BUG-35` | §6.5 | **High** | `material-maps-alma9.json` 在 `FASERNU-05`/`FASER-01` 上 GID 漂移静默丢失 St1–3 硅材料 + 2024 图 10 个被动面全 0 厚度 & `NdFeB` chimera | **YES** | **YES** | 局部重映射 | Both | **MR A(告警) + MR C** |

### 0.2 潜在隐患、数值限制与调优选择索引

| ID | 类别 | 域 | 简述 | 目标归属 |
| :-: | :---: | :-: | --- | :-: |
| `LAT-01` | Suspected / Latent | §6.1 | `!529` `FaserActsDetectorElement::getDefaultTransformMutexed` 单缓存不检验 `geomodelToActs` 变化 | MR A 留意 |
| `LAT-02` | Suspected / Latent | §6.1 | `!529` `vec[beamAxis]` 隐式依赖 `Acts::BinningValue` 枚举值（非轴对齐旋转时失效） | 文档化 |
| `LAT-03` | Suspected / Latent | §6.2 | MR A 剥离 `FaserActsTrackTransport.h` 时，`KalmanFitterTool::getParametersFromTrack` 须补 4 行 $J_{\text{loc}}^T$ 逆投影以保未旋转 0 漂移 | **MR A 必查** |
| `LAT-04` | Suspected / Latent | §6.5 | `92edaf0d` `test_rotated_material_map.py` 触发 8 条未 merge `ComponentAccumulator` `ERROR`（附：`!533` `LayerBuilder:84` 已证伪无错） | MR C 清理 |
| `NUM-01` | Numerical Limitation | §6.2 | 未旋转球坐标极点奇异性 $\theta_F \to 0$（$1/\sin\theta_F$ 放大与强 $\phi$–$\theta$ 相关；$SO(2)$ 视差正则化 `1e-12 rad`） | MR A 核心动机 |
| `NUM-02` | Numerical Limitation | §6.2 | 弦角偏置与紧 `covPhi` 物理耦合定律（$\Delta\phi_{\text{chord}} = 85.6\text{ MeV}/p$ 在 20–30 GeV 达 `2.85–4.28 mrad`，无 `UseLocalTangent` 时不可缩至 `1.0 mrad`） | 指导 MR A 选 `2.9e-4` |
| `NUM-03` | Numerical Limitation | §6.2 | 单一固定对角 seed prior 跨全动量/2-st/重尾（Student-$t$ $\nu=1.03\text{--}2.27$）的固有边界 | 未来自适应研究 |
| `TUNE-01` | Tuning Choice | §6.2 | 零调优各向同性 `sigma_phi = sigma_theta = 2.9e-4` (`covPhi=8.41e-6`) vs 调优各向异性 `1.0e-4` (`1.0e-6`, 边际 `+0.02–0.18 pp`) | MR A (`2.9e-4`) vs MR D (`1.0e-4`) |
| `TUNE-02` | Tuning Choice | §6.3 | `UseLocalTangent = True` + `SeedBFieldTesla = 0.473662 T`（`B_eff` 消 seed `+16.1%` 偏置，post-CKF 仅 `-0.0335%`） | MR D |
| `TUNE-03` | Tuning Choice | §6.3 | `IsolateCandidateSmoothing = True`（修复诊断 `states` 共享 slot RTS 覆写；最终 refit 径迹 0 变化） | MR D / B3 |
| `TUNE-04` | Tuning Choice | §6.2 | `initialVarianceInflation[4] = 1000`（保持 `master`/`!529`；历史 `100,000` 致 S1L2/S2L0 `36%` 左尾发散） | MR A 保持不变 |
| `TUNE-05` | Tuning / Arch Choice | §6.1–6.5 | 默认 `--rotateACTS` OFF、剔除 `TrackingPreset`/`LegacyRotatedTrackInput`/`.json.gz`、及消融叙事解耦规范 | MR A 架构铁律 |

---

## §6.1 坐标变换、配置标志与磁场（Coordinate Transforms, Flags & B-Field）

### `BUG-01` `[Confirmed Bug | Critical]`：`!529` `ActsGeometryConfig.py` 缺 Flag 强制抛 `RuntimeError` + `AllConfigFlags.py` 缺陷

1. **Exact source-code location**：`!529` (`da076044`) `Tracking/Acts/FaserActsGeometry/python/ActsGeometryConfig.py:19–23`；`master` (`43dc6000`) & `!529` `Control/CalypsoConfiguration/python/AllConfigFlags.py:8–21`。
2. **Underlying issue**：`!529` 仅在 `faser_reco.py:220` 临时 `addFlag("TrackingGeometry.ActsGeometryRotation", ...)`，却在 `ActsGeometryConfig.py:22` 对缺失该 flag 强制 `raise RuntimeError(...)`；同时 `master` `AllConfigFlags.py` 使用已弃用 `six` 且 `_moduleExists("a.b")` 在父包缺失时抛 `ModuleNotFoundError`。
3. **Mathematical / physical explanation**：软件配置基础设施缺陷，导致所有绕过 `faser_reco.py` 的作业无法实例化 `ActsTrackingGeometrySvc`。
4. **Trigger conditions**：在 `!529` 下运行 `faser_ntuple_maker.py`、`!531` `FaserActsWriteTrackingGeometryConfigNew.py`、`FaserActsMaterialMapping_jobOptions.py` 或任何直接调用 `ActsTrackingGeometrySvcCfg(initConfigFlags())` 的作业。
5. **Exists in `master` / `!529`?**：`RuntimeError` 仅在 **`!529`**；`_moduleExists` 在 **`master` 与 `!529`**；`92edaf0d` 已修复。
6. **Affects rotated / unrotated / both?**：**Both**（未旋转默认作业同样 100% 崩溃）。
7. **Expected physics consequences**：完全阻塞下游 ntuple 制作与几何/材料导出。
8. **Existing numerical evidence**：源码直读确证；Andrea 在 `!533` Thread #7 因同一报错被迫修补边界测试才通过 CI。
9. **Reproducible test**：`python3 -c 'from AthenaConfiguration.AllConfigFlags import initConfigFlags; from FaserActsGeometry.ActsGeometryConfig import ActsTrackingGeometrySvcCfg; ActsTrackingGeometrySvcCfg(initConfigFlags())'`。
10. **Minimal proposed fix**：在 `FaserActsGeometryConfigFlags.py`（~12 行）正式注册 `TrackingGeometry.ActsGeometryRotation = False` 并经修复后的 `AllConfigFlags.py` 自动挂载，删除 `ActsGeometryConfig.py:22` 的 `RuntimeError`。
11. **Recommended MR classification**：**MR A**。

---

### `BUG-02` `[Confirmed Bug | Med-High]`：`!529` `FASERMagneticFieldWrapper` 对自由矢量 `B` 误用仿射变换及空/非有限防护缺失

1. **Exact source-code location**：`!529` (`da076044`) `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/FASERMagneticFieldWrapper.h:69, 96, 98`；`master` (`43dc6000`) 同文件（缺 null/`allFinite()` 防护）；`92edaf0d` 已修复。
2. **Underlying issue**：(a) L69, L96 写作 `m_geomodelToActsTransform * geomodelBFieldVector`（对矢量施加含平移的仿射变换而非 `.linear()`）；(b) L98 存在笔误 `actsBField = actsBField *= m_bFieldUnit;`；(c) `Cache` 构造与 `getField`/`getFieldGradient` 未检查 `m_faserField == nullptr` 或 `position.allFinite()` / `bfield.allFinite()`。
3. **Mathematical / physical explanation**：磁场 $\mathbf{B}$ 是自由矢量，在刚体变换 $T = (R, \tau)$ 下按 $\mathbf{B}_A = R\mathbf{B}_F = T.\mathrm{linear}()\,\mathbf{B}_F$ 变换（而非 $R\mathbf{B}_F + \tau$）；紧邻 L97 的梯度张量 $G_A = R G_F R^\top$ 已正确使用 `.linear()`。
4. **Trigger conditions**：一旦 `transformation()` 加入任意平移（如未来对齐原点或交叉角平移）即立即错算全场磁场；空条件对象或 `NaN` 查询位置触发崩溃/静默污染。
5. **Exists in `master` / `!529`?**：`!529` 存在 (a)(b)(c)；`master` 存在 (c)；`92edaf0d` 已全部修复。
6. **Affects rotated / unrotated / both?**：(a) 影响带平移旋转；(c) 影响 **Both**。
7. **Expected physics consequences**：当前纯旋转（$\tau = 0$）下数值差为 `0`；引入任意平移即灾难性破坏曲率与动量重建。
8. **Existing numerical evidence**：源码代数核查；`92edaf0d` `FaserActsFrameTransforms_test` 实测覆盖 `NaN`/null 保护。
9. **Reproducible test**：向 `FASERMagneticFieldWrapper` 传入带非零平移的 `Transform3` 或 `NaN` 坐标断言精确返回 $R\mathbf{B}_F$ 或拒绝非有限输入。
10. **Minimal proposed fix**：L69/L96 改为 `m_geomodelToActsTransform.linear() * geomodelBFieldVector`，删除 L98 重复赋值，增加 null 与 `allFinite()` 防护。
11. **Recommended MR classification**：**MR A**。

---

### `BUG-03` `[Confirmed Bug | Medium]`：`FaserActsTrackingGeometryTool::getGeometryContext` 对无效 `ReadCondHandle` 继续解引用

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometryTool.cxx:49–53`；`92edaf0d` 已修复。
2. **Underlying issue**：`if (!rch.isValid()) { ATH_MSG_ERROR(...); } return **rch;` 在报错后未返回/抛异常，直接解引用无效条件句柄。
3. **Mathematical / physical explanation**：C++ 空指针解引用未定义行为（UB / SIGSEGV）。
4. **Trigger conditions**：条件库 IOV 缺失或 `AlignmentCondAlg` 未挂载时调用 `getGeometryContext(ctx)`。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：配置/条件异常时发生难以排查的段错误而非清晰报错。
8. **Existing numerical evidence**：源码逐行核实（未测量生产频率）。
9. **Reproducible test**：在不配置 `AlignmentCondAlg` 的单测中调用 `getGeometryContext(ctx)`，断言抛出 `std::runtime_error`。
10. **Minimal proposed fix**：在 `if (!rch.isValid())` 内补 `throw std::runtime_error(...)`。
11. **Recommended MR classification**：**MR A**。

---

### `BUG-04` `[Confirmed Bug | High]`：`FaserActsExtrapolationTool` `loopProtection` 帧依赖 + `Constant` 磁场缺 `* 1_T` 单位与旋转

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationTool.cxx:99–108, 143, 215, 265, 333`；`92edaf0d` 已修复。
2. **Underlying issue**：(a) `loopProtection = (Acts::VectorHelpers::perp(p) < m_ptLoopers * 1_MeV)` 在未旋转系判 $\sqrt{p_{x,F}^2 + p_{y,F}^2}$，在旋转系判 $\sqrt{p_{z,F}^2 + p_{y,F}^2} \approx p_{\text{total}}$；(b) `FieldMode == "Constant"` 未乘 `Acts::UnitConstants::T`（把 `0.55 T` 放大 `3,336×` 成 `1,834 T`）、未旋转常量场向量、且无条件初始化 `m_fieldCondObjInputKey`。
3. **Mathematical / physical explanation**：粒子回旋半径 $R = p_{\perp B}/(|q|B)$ 由垂直于局部磁场的动量 $p_{\perp B} = \|\mathbf{p} \times \hat{\mathbf{b}}\|$ 决定；ACTS 内部磁场单位为 $\text{GeV}/(e\cdot\text{mm})$，$1\text{ T} = 2.99792458\times 10^{-4}$ 内部单位。
4. **Trigger conditions**：(a) 所有前后帧外推对比（前向高能径迹在未旋转系几乎恒触发 `loopProtection=true`，旋转系恒 `false`）；(b) 所有 `FieldMode="Constant"` 作业。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**（破坏旋转/未旋转外推等价性，且 `Constant` 场在两帧单位均错）。
7. **Expected physics consequences**：低动量外推步长上限与中断条件在两坐标系不对称；常量场测试完全错误。
8. **Existing numerical evidence**：`92edaf0d` `FaserActsServices_test.py::test_constant_field_without_conditions_both_frames` 实测闭合。
9. **Reproducible test**：常量场 `{0.55, 0, 0}` T 下分别在 rotated/unrotated 外推 `10 GeV` 径迹，验证弯曲位移相等且符合解析公式。
10. **Minimal proposed fix**：改用帧不变 `momActive.cross(bHatActive).norm()` 计算 `shouldEnableLoopProtection`；常量场乘 `Acts::UnitConstants::T` 并左乘 `gctx.transformation().linear()`，按 `!m_useConstantField` 条件初始化 `m_fieldCondObjInputKey`。
11. **Recommended MR classification**：**MR A**。

---

### `BUG-05` `[Confirmed Bug | Medium]`：`FaserActsExtrapolationAlg` 在旋转系仍沿活动 `+z` 侧向发射粒子 *(92edaf0d 仍残留！)*

1. **Exact source-code location**：`Tracking/Acts/FaserActsGeometry/src/FaserActsExtrapolationAlg.cxx:101–134`（`master 43dc6000`、`!529 da076044`、**`92edaf0d` 均未改**）。
2. **Underlying issue**：随机测试粒子与材料径迹生成算法构造 `momentum(pt*cos(phi), pt*sin(phi), pt*sinh(eta))` 与 z 轴 `PerigeeSurface(0,0,0)`，未依据 `gctx.transformation()` 变换至旋转束流轴 $+x_A$。
3. **Mathematical / physical explanation**：旋转系中 $+z_A = -x_F$ 垂直于束流方向，粒子直接侧向穿出探测器磁铁壁而非沿束流穿过 Station 1–3。
4. **Trigger conditions**：开启 `--rotateACTS` 运行 `FaserActsExtrapolationAlg`（外推测试或 `m_writeMaterialTracks` 扫描）。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；**`92edaf0d` OPEN**（Round 3 Medium #7）。
6. **Affects rotated / unrotated / both?**：Rotated only。
7. **Expected physics consequences**：不影响常规 `faser_reco`，但完全破坏旋转系下的步长/材料径迹诊断工具。
8. **Existing numerical evidence**：源码 L101–134 直接实证（未测量材料径迹差值，因粒子直接偏离接受度）。
9. **Reproducible test**：开启 `--rotateACTS` 运行 `FaserActsExtrapolationAlg.py`，校验粒子穿过 3 站硅层且步长范围与未旋转系一致。
10. **Minimal proposed fix**：用 `const auto trafo = gctx.transformation();` 旋转初动量、起始面及 `RecordedMaterialTrack` 方向（~12 行）。
11. **Recommended MR classification**：**MR A**。

---

## §6.2 径迹参数化与协方差（Track Parameterization & Covariance）

### §6.2.0 种子与协方差改动的五类严格分类总表（Taxonomy）

分类定义：**(a)** 真正数学修正 | **(b)** 必要坐标系转换 | **(c)** 数值稳定性改进 | **(d)** 重建调优选择 | **(e)** 特定分析优化。

| 项 | 改动内容 | 分类 | 旋转系移除后果 | 未旋转系移除/误用后果 | 目标 MR |
| --- | --- | :---: | --- | --- | :-: |
| 旋转 `covPhi = covTheta` (`8.41e-6`, $\sigma_\phi=2.9\text{e-}4$) | 消除未旋转 $1/\sin\theta_F \approx 114$ 极点放大 | **(b)** 纯坐标去奇异（0 调参） | 触发 `-21.9/-27.2 pp` 16mm 深坑（`BUG-06`） | 极区误用将致追踪塌陷（仅旋转系启用） | **MR A** |
| 进一步收紧 `sigma_phi = 1.0e-4` (`1.0e-6`) | 匹配硅条 `2.9×` 弯曲面各向异性 | **(d)** 重建调优选择 | 损失仅 `0.02–0.18 pp`；**无 `UseLocalTangent` 时反伤低动量（`NUM-02`）** | 不可用于未旋转 | **MR D**（与切线角成对） |
| `FixSeedLocCovariance` (`(0.0361, 81.0) mm²`) | 修正 `covLoc0/covLoc1` 写反 | **(a)** 真正数学修正 | 串扰 `6.30% → 23.52%`，overlay 跌 `-3.1~-4.4 pp` | 同属写反笔误（`BUG-07`） | **MR B1** |
| `KalmanFitterTool` 单次整矩阵 `cov *= 10` + 6×6 输运 | 消除双重仅对角 `10×` 膨胀与移面未输运 | **(a) + (c)** | 温和协方差畸变与 refit fallback | `10–40 GeV` `4ST>3ST` 倒挂、`≥1 TeV` mis-ID 增 `7.64×`（`BUG-08`） | **MR B1** |
| Option A `CurvilinearCovarianceTransforms`（含 $J_{\text{loc}}^T$） | 物理 `Trk::Track` $\leftrightarrow$ 活动 ACTS 5×5 协方差 | **(b) + (a)** | 破坏 11+ 下游消费者与 refit 参考面（`BUG-12, 24`） | 未旋转退化为精确 $I_5$（0 漂移，`LAT-03`） | **MR A** |
| `SeedBFieldTesla = 0.473662 T` & `UseLocalTangent` | Halbach 有效场 + 解析圆切线角 | **(a)/(d)** 算法调优 | 低动量 charge-ID 降 `1.01–2.08%`（仅紧 `covPhi=1e-6` 下显著）；`B_eff` 对最终动量仅 `-0.0335%` | 同左（`covPhi=0.1089` 下影响微弱） | **MR D** |
| `initialVarianceInflation[4] = 1000` | 保持 `master` 默认（拒历史 `100,000`） | **(c) + (d)** | 改 `100,000` 会致 S1L2/S2L0 `36%` 左尾发散 | 已是 `1000` | **MR A**（0 diff） |

---

### `BUG-06` `[Confirmed Bug | Critical]`：`!529` `CKF2Config.py` 在旋转系保留极区 `covPhi = 0.1089` 并硬编码 `writeMeasurements = True`

1. **Exact source-code location**：`!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py:48, 57, 87` 与 `TI12CKF2Config.py:44, 53`。
2. **Underlying issue**：开启 `--rotateACTS` 后仍保留未旋转极区 `sigma_phi = 3.3e-2 rad`（`covPhi = 0.1089 rad²`, $\sigma_{\phi,\text{eff}} = 330\text{ mrad}$），并意外硬编码 `trajectory_summary_writer_tool.writeMeasurements = True`。
3. **Mathematical / physical explanation**：未旋转系 $\theta_F \sim 8.8\text{ mrad}$ 时 $\delta\phi_F = \delta\alpha_\perp / \sin\theta_F$ 放大约 $114\times$；旋转到赤道（$\theta_A \approx \pi/2, \sin\theta_A \approx 1$）后该放大因子消失。保留 `0.1089` 使弯曲面角先验比实测 `IQR68 = 29.2 μrad` 宽 **`1,132×`**（方差放大 $1.28\times 10^6$ 倍）。外推 $L \approx 10\text{ mm}$ 到 St.1 Plane 0 时竖直搜索窗张开至 $\pm 13\text{--}16\text{ mm}$，且 Kalman 增益 $K_\phi \approx 0.10\text{ rad/mm}$ 把相距 `16 mm` 邻近径迹的 hit 踢偏 $|\Delta\phi| \ge \pi/2$ 导致径迹反向翻折中止（`lt=2 → lt=0`）。
4. **Trigger conditions**：在 `!529` 下启用 `--rotateACTS` 进行重建（双径迹与高多重度事件灾难性触发）。
5. **Exists in `master` / `!529`?**：`master` N/A（未旋转）；**`!529` YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：`covPhi = 0.1089` 影响 **Rotated**；`writeMeasurements = True` 影响 **Both**。
7. **Expected physics consequences**：近距双径迹效率塌陷超 20 pp，`ckf_lost` 与 `lt0` 激增 40–100 倍。
8. **Existing numerical evidence**：Stage 08/09（6.35M overlay）：`covPhi = 0.1089` 在 $|\Delta Y_0| \approx 15.25/15.75\text{ mm}$ 制造 **`-20.86 ± 0.30 pp` (Data) / `-27.22 ± 0.33 pp` (MC)** 深坑；改零调优各向同性 `covPhi = 8.41e-6`（`pt5_sym29`, 470k 对角配对）立刻消除 99% 深坑（`69.652% → 94.304%`, `+24.65 pp`，且全域胜 `Baseline-Jul8`）；进一步收紧至 `1.0e-6`（`pt3_aniso10`, 6.34M 全量）达 `94.462%`（25/25 格全胜 `Jul8`）。
9. **Reproducible test**：Stage 08/09 4 分片对角 overlay（`PosBin0_NegBin0` 等，`~60k` 事例）+ `test_config_flags_and_priors.py`。
10. **Minimal proposed fix**：MR A 仅 1 行无魔法常数：`sigma_phi = sigma_theta if flags.TrackingGeometry.ActsGeometryRotation else 3.3e-2`（同步改 `TI12CKF2Config.py`），并删除 `!529` `writeMeasurements = True` 硬编码。
11. **Recommended MR classification**：**MR A（必选）**。

---

### `BUG-07` `[Confirmed Bug | High]`：`CKF2Config.py` / `TI12CKF2Config.py` 将 `covLoc0` 与 `covLoc1` 对应标准差写反

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `CKF2Config.py:55–56` 与 `TI12CKF2Config.py:51–52`；`92edaf0d` 通过 `FixSeedLocCovariance`（`tuned` 默认 `True`，`legacy` 默认 `False`）可选修复。
2. **Underlying issue**：代码将 `sigma_loc1 = 0.9 mm`（粗糙轴）赋给 `covLoc0`（得 `81.0 mm²`），将 `sigma_loc0 = 0.019 mm`（精细轴）赋给 `covLoc1`（得 `0.0361 mm²`）。
3. **Mathematical / physical explanation**：`makeTargetPlaneSurface` 在**未旋转与旋转两坐标系**中均定义目标平面 $\hat{u}_0 = +\hat{y}_F$（精细 19 µm 弯曲轴）、$\hat{u}_1 = +\hat{x}_F$（粗糙 0.9 mm 立体角轴）。写反导致弯曲精细轴给了 9 mm 搜索窗，而粗糙轴被压死到 0.19 mm。
4. **Trigger conditions**：所有 `CKF2Cfg` / `TI12CKF2Cfg` 重建（两坐标系均受影响）。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` `tuned` 修复、`legacy` 保留兼容。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：显著抬高双径迹种子交叉串扰，在大 $|x|$ 与小 $|\Delta Y_0|$ 处拉低效率。
8. **Existing numerical evidence**：Stage 04-latest `110051` 实测修复后优质 seed 跨径迹串扰从 **`23.52%` 降至 `6.30%`**；Stage 08 Tier-2（908,731 事件）证实保留颠倒 `covLoc0/1` 的 `7fd40df8` 全域效率落后 `Baseline-Jul8` **`-3.13 pp` (Data) / `-4.39 pp` (MC)**（`small_dY0` 跌 `-6.68 / -8.70 pp`）。
9. **Reproducible test**：检查 `CircleFitTrackSeedTool` 目标面 `loc0` 单位矢量为 `(0, 1, 0)`（`+y_F`）且 `covLoc0 < covLoc1`。
10. **Minimal proposed fix**：2 行更正 `covLoc0 = inflation[0] * sigma_loc0**2`、`covLoc1 = inflation[1] * sigma_loc1**2`（在 `CKF2Config.py` 与 `TI12CKF2Config.py`）。
11. **Recommended MR classification**：**MR B1**（保持 MR A 未旋转 0 漂移；Phase F 以 `B3` vs `B5` 独立量化）。

---

### `BUG-08` `[Confirmed Bug | Critical]`：`KalmanFitterTool` 双重 `10×` 仅对角协方差膨胀 + 未输运 `-10 mm` 参考面与缺 IFT 边界钳位

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx`（`getParametersFromTrack` 与 `fit()`）；`92edaf0d` 修复于 `KalmanFitterTool.cxx` & `FaserActsTrackTransport.h`。
2. **Underlying issue**：(a) `getParametersFromTrack` 仅将协方差对角元乘 `SeedCovarianceScale=10`，随后 `fit()` 再将整矩阵乘 `10`（净结果：对角 `100×`、非对角 `10×`）；(b) `fit()` 将参考面沿束流偏移 `-10 mm` 却未将参数与协方差输运至新平面，且对 4-station IFT（$z_F \approx -1860\text{ mm}$）无受限几何边界钳位。
3. **Mathematical / physical explanation**：仅乘对角元将非对角相关系数压缩 $10\times$（$\rho'_{ij} = \rho_{ij}/10$），彻底撕裂未旋转极区强相关的 $(\phi_F, \theta_F)$ 误差椭圆主轴；移面不输运违背 $C' = J C J^\top$ 线性误差传播，且 IFT `-10 mm` 可能越出 `Station_0` 体积包络触发 refit 失败回退。
4. **Trigger conditions**：所有走 `Trk::Track` 入口的 `KalmanFitterTool::fit()`（未旋转 4-station 与高/低动量极端区间最剧烈）。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**（未旋转极区强相关处灾难性放大）。
7. **Expected physics consequences**：未旋转 `4ST` 动量分辨率反常劣于 `3ST`；高动量 TeV 电荷误判率暴增近 8 倍；IFT refit fallback。
8. **Existing numerical evidence**：Stage 16 实证修复为单次整矩阵 `cov *= 10` 后：(i) `10–40 GeV` 未旋转 `4ST/3ST` 分辨率比由反转 **`1.094–1.235` 恢复至 `0.801–0.944`**；(ii) `mc24_muon` `s16_unrot_3st ≥ 1 TeV` 电荷误判率骤降 **`7.64×`**（`8.029% → 1.050%`）；(iii) `[50,100) GeV` `unrot_4st` 误判由 **`28/16,665` 降至 `0/17,805`**；(iv) 叠加 6×6 输运 + native `TrackProxy` `fit()` 后 V1 实现 **`0 / 37,469`** refit fallbacks。
9. **Reproducible test**：`KalmanFitterCovarianceInflation_test`（`testWholeMatrixInflationAndLegacyCollapseContrast` 与 `testShiftedAndTiltedSurfaceTransportAndSingleC9Inflation`）。
10. **Minimal proposed fix**：移除 `getParametersFromTrack` 的仅对角缩放，仅在 `fit()` 做单次整矩阵 `cov *= scale`；引入 `FaserActsTrackTransport.h` 6×6 混合输运 + 几何钳位 + `CKF2` native `TrackProxy` `fit()` 重载。
11. **Recommended MR classification**：**MR B1**（高优独立修复）。

---

### `BUG-09` `[Confirmed Bug | Medium]`：Python 与 C++ 未拦截负值 Seed 协方差覆写及非正 `std_cluster` *(92edaf0d 仍残留！)*

1. **Exact source-code location**：`92edaf0d` `Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py:66–108`、`src/CircleFitTrackSeedTool.cxx:40–53`（`master` & `!529` 同样无校验）。
2. **Underlying issue**：旋转模式下传入 `covPhi = -1`，或任意模式传入负 `covLoc0/1/Theta/QOverP/Time`、负 `initialVarianceInflation`、或 `std_cluster <= 0` 时，Python 配置与 C++ `initialize()` 均静默接受。
3. **Mathematical / physical explanation**：协方差对角方差非正破坏正定性，使创新协方差 $S = V + H P H^\top$ 奇异或负定，导致 Kalman 增益发散或产生 `NaN`。
4. **Trigger conditions**：用户或测试脚本配置非法负/零协方差或膨胀因子。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；**`92edaf0d` OPEN**（仅检查未旋转 `covPhi < 1e-3`）。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：静默生成损坏物理结果或 `NaN` 拟合态。
8. **Existing numerical evidence**：源码直读确证（生产正常配置未触发）。
9. **Reproducible test**：在 `test_config_flags_and_priors.py` 传入 `covPhi=-1`、`covLoc0=-1`、`std_cluster=0` 断言抛 `ValueError`；C++ 单测断言 `initialize()` 返回 `FAILURE`。
10. **Minimal proposed fix**：在 `CircleFitTrackSeedTool::initialize()` 对全部 6 个 `m_cov*` 与 `m_std_cluster` 校验 `std::isfinite(v) && v > 0.0`（否则返回 `StatusCode::FAILURE`）。
11. **Recommended MR classification**：**MR B2**（可同步加进 MR A 的最小校验）。

---

## §6.3 寻迹、拟合、种子、平滑、诊断写出、合轨与多线程（Finding, Fitting, Seeding, Writers, Merging & MT）

### `BUG-10` `[Confirmed Bug | Critical]`：`!530` `TrackFitterFunction` `removeIFTClusters` 使用 `z < -2000` 导致 100% 漏排真实 IFT

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/src/TrackFitterFunction.cxx:11`；`92edaf0d` 修复于 `TrackFitterFunction.h:99–105`。
2. **Underlying issue**：`!530` 将 `if (removeIFTClusters)` 判定从 `cluster->globalPosition().z() < -100` 改为 `cluster->globalPosition().z() < -2000`。
3. **Mathematical / physical explanation**：`FASERNU-04` 真实 IFT 3 层硅传感器位于 $z_F \in [-1915, -1805]\text{ mm}$（中心 `-1860.15 mm`），严格满足 $z_F > -2000\text{ mm}$。故 `z < -2000` 对 **100% 真实 IFT clusters 恒为 `false`**。
4. **Trigger conditions**：4-station 模式下调用 `KalmanFitterTool::getUnbiasedResidual(..., removeIFTClusters=true)` 或任意启用 `removeIFTClusters=true` 的拟合。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：4-station 无偏残差与对齐研究中无法排除 IFT 测量，完全破坏 IFT 无偏残差评估。
8. **Existing numerical evidence**：`FASERNU-04` 几何实测 IFT $z_F = -1860.15\text{ mm}$；`KalmanFitterCovarianceInflation_test.cxx:839` 实测旧逻辑 0% 剔除、新逻辑 100% 剔除。
9. **Reproducible test**：`KalmanFitterCovarianceInflation_test::testFourStationOutlierFinder()`。
10. **Minimal proposed fix**：使用 `idHelper->station(cluster->identify()) == 0`（无 `idHelper` 时回退 `z < -100.0`）。
11. **Recommended MR classification**：**MR B1**（最高优先级独立热修，针对刚合入的 `!530`）。

---

### `BUG-11` `[Confirmed Bug | High]`：`FaserActsOutlierFinder` 读取预更新恒为 `0` 的 `state.chi2()`，离群点剔除完全失效

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/src/TrackFitterFunction.cxx:25`；`92edaf0d` 修复于 `TrackFitterFunction.h:118–174`。
2. **Underlying issue**：`return bool(state.chi2() > StateChiSquaredPerNumberDoFCut * state.calibratedSize());` 读取尚未被写入的 `state.chi2()`。
3. **Mathematical / physical explanation**：在 ACTS v32.0.2 中，`OutlierFinder` 在 `GainMatrixUpdater` **之前**执行，`state.chi2()` 此时恒为 `0.0`。合法的预更新离群点检验量是创新马氏距离平方 $\chi^2_{\text{innov}} = r^\top (V + H P_{\text{pred}} H^\top)^{-1} r$（对 `eBoundPhi` 需做周期差 `radian_sym`）。
4. **Trigger conditions**：所有经 `KalmanFitterTool` / `FaserActsKalmanFilterAlg` 拟合且含大偏差噪点/串扰 hit 的径迹。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：极端离群 hit（如 δ 电子或错误关联 cluster）永不被拒，拉偏拟合动量与 $\chi^2$。
8. **Existing numerical evidence**：`KalmanFitterCovarianceInflation_test.cxx:1110` 在真实 ACTS `KalmanFitter` 注入 120σ 离群点：`master` 全部接受并破坏拟合，`92edaf0d` 正确剔除恢复无偏参数。
9. **Reproducible test**：`KalmanFitterCovarianceInflation_test::testRealFitterRejects100SigmaOutlier()`。
10. **Minimal proposed fix**：在 `FaserActsOutlierFinder::operator()` 内经 `Acts::visit_measurement` 计算 $r^\top (V + H P H^\top)^{-1} r$（含 `radian_sym` 与 `LDLT` 奇异性检查）。
11. **Recommended MR classification**：**MR B1**。

---

### `BUG-12` `[Confirmed Bug | Critical]`：`!529` `KalmanFitterTool` 坐标系契约矛盾（`position().x()-10`）与 `getUnbiasedResidualImpl` 漏旋转

1. **Exact source-code location**：`!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx`（`fit()` 与 `getUnbiasedResidualImpl()`）；`92edaf0d` 已修复。
2. **Underlying issue**：`!529` 的 `fit()` 在 `geometryRotation==true` 时读 `inputTrack->trackParameters()->front()->position().x() - 10`（隐含假设 `Trk::Track` 在 ACTS 旋转系），与 Option A（物理 GeoModel `Trk::Track`）正面冲突；同时 `getUnbiasedResidualImpl()` 完全未旋转，仍构造法向 `{0,0,-1}` 的未旋转平面并在 `TSOS4Residual` 写未旋转坐标。
3. **Mathematical / physical explanation**：当 `Trk::Track` 在物理 GeoModel 系时，`position().x()` 是横向坐标（$\pm 100\text{ mm}$）而非束流 $z_F$；在旋转几何中用法向 `{0,0,-1}` 构造参考面则与传感器平行于束流轴垂直错位 $90^\circ$。
4. **Trigger conditions**：在 `!529` 下启用 `--rotateACTS` 运行 `KalmanFitterTool::fit()` 或 `getUnbiasedResidual()`。
5. **Exists in `master` / `!529`?**：`master` N/A；**`!529` YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：Rotated only。
7. **Expected physics consequences**：旋转模式下 refit 起始面错置与无偏残差完全错误。
8. **Existing numerical evidence**：`KalmanFitterCovarianceInflation_test.cxx:392`（Option A 极点往返闭合）与 V1 `0 / 37,469` refit fallbacks。
9. **Reproducible test**：Option A 极点往返单测 + 旋转模式下调用 `getUnbiasedResidual` 比对未旋转残差分布。
10. **Minimal proposed fix**：统一贯彻 Option A：`fit()` 读物理 `frontPosFaser.z() - 10` 并经 `geoModelCurvilinearToActsBoundCovariance`（含 $J_{\text{loc}}^T$ 逆投影，见 `LAT-03`）与 `PlaneSurface(gctx, *unrotPlane, fgctx.transformation())` 无分支构造旋转面；`getUnbiasedResidualImpl` 同步采用相同无分支变换并逆转输出。
11. **Recommended MR classification**：**MR A（必选）**。

---

### `BUG-13` `[Confirmed Bug | High]`：`ActsInterop/Measurement.h` `MeasurementCalibratorAdapter` 悬垂引用 UB

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/ActsInterop/ActsInterop/Measurement.h:92`；调用点 `CKF2.cxx`、`KalmanFitterTool.cxx`、`FaserActsKalmanFilterAlg.cxx`。
2. **Underlying issue**：`MeasurementCalibratorAdapter` 以 `const MeasurementCalibrator& m_calibrator;` 保存引用，3 处调用方均传入临时对象 `MeasurementCalibrator()`，临时对象在分号处析构导致整个 CKF/KF 循环持有悬垂引用。
3. **Mathematical / physical explanation**：标准 C++ 对象生命周期 UB（use-after-scope）。
4. **Trigger conditions**：所有调用 `CKF2`、`KalmanFitterTool` 或 `FaserActsKalmanFilterAlg` 的运行（ASan `-fsanitize-address-use-after-scope` 下 100% 立即报错）。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：高优化级别栈槽复用下可引发非确定性崩溃或标定损坏。
8. **Existing numerical evidence**：Round 2 ASan/UBSan + `-fsanitize-address-use-after-scope` 实测验证；`KalmanFitterCovarianceInflation_test.cxx:1302`。
9. **Reproducible test**：ASan 下运行 `KalmanFitterCovarianceInflation_test::testMeasurementCalibratorMultiSeedLifetime()`。
10. **Minimal proposed fix**：1 行改为按值持有 `MeasurementCalibrator m_calibrator;`。
11. **Recommended MR classification**：**MR A**（1 行安全修复，确保 MR A 独立通过 ASan）与 **MR B1** 同步。

---

### `BUG-14` `[Confirmed Bug | High]`：`CircleFitTrackSeedTool` MT 静态 Map `SIGSEGV` + 去重死循环 + `CircleFit` 共线 `NaN` 排序 UB + 稀疏索引错位

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/src/CircleFitTrackSeedTool.{h,cxx}`（`s_indexMap`, `s_spacePointMap`, `run`, `Seed::getY`）、`CircleFit.cxx`、`LinearFit.h`；`92edaf0d` 已修复。
2. **Underlying issue**：(a) `static` 全局 map 在多线程并发写入时发生堆破坏/`SIGSEGV`；(b) 种子去重在 `size >= 10` 且覆盖位数 `<= 6` 时若未无条件 `pop_front()` 可陷入死循环；(c) 近直线高动量三点致单遍 Taubin `CircleFit` 产生 `NaN` 圆心/半径/`chi2`，以及 `getY()` 负根号 `NaN` 破坏 `std::list::sort` 严格弱序；(d) 屏蔽 cluster 引发稀疏索引错位。
3. **Mathematical / physical explanation**：多线程竞态为确定性 UB；Taubin 圆拟合对 $R \to \infty$ 共线点存在 $0/0$ 奇异抵消；`NaN < x` 恒假违反排序严格弱序公理。
4. **Trigger conditions**：(a) 任意多线程 AthenaMT 运行；(b) 多径迹高噪事件；(c) TeV+ 近直线径迹。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：AthenaMT 直接段错误崩溃；单线程偶发挂死；高动量径迹丢失或排序损坏。
8. **Existing numerical evidence**：Stage 18 实测 `master dbe925de` 在 4 线程 AthenaMT 直接 **`SIGSEGV`**，`92edaf0d` `0 crash`；Stage 04-latest 实测 `110051` 存在 **750 条 `NaN`-chi2 seeds**。
9. **Reproducible test**：`CircleFitTrackSeedFixes_test` 全部 6 项测试 + 4-thread AthenaMT 运行。
10. **Minimal proposed fix**：移除 `static` 改为局部容器；`selectNonOverlappingSeeds` 无条件 `pop_front()`；`CircleFit` 2-pass 中心化 `Cov_xy` + 20 TeV 直线回退 + `isValid`/`seedRankLess` 排序守卫；密集索引注册。
11. **Recommended MR classification**：**MR B2**。

---

### `BUG-15` `[Confirmed Bug | High]`：`CKF2` 忽略 `MinNumberMeasurements` 放行 3/4-hit 短径迹 + `NaN chi2` 排序未守卫 + 死 `m_fitter` *(92edaf0d 仍残留！)*

1. **Exact source-code location**：`Tracking/Acts/FaserActsKalmanFilter/src/CKF2.h:71`、`CKF2.cxx:84–86, 243, 304–308`（`master`、`!529`、**`92edaf0d` 全部存在**）。
2. **Underlying issue**：(a) Gaudi 属性 `m_minNumberMeasurements`（默认 12）在 `CKF2.cxx` 中完全未被读取，L306 硬编码 `p.nMeasurements <= 12` 且仅过滤 `allTracks.front()` 之后的径迹，导致首条 3/4-hit 碎片无条件输出；(b) L243 `allTracks.sort` 未防护 `NaN` `chi2`；(c) L84–86 构造从未使用的 `m_fitter`。
3. **Mathematical / physical explanation**：首条 `<5` hit 径迹穿透至 `CreateTrkTrackTool.cxx:140` 立即触发 `BUG-25` 无符号下溢；`NaN` 比较破坏链表排序 UB。
4. **Trigger conditions**：事件中最佳候选测量数 `<5` 或用户调高 `MinNumberMeasurements` 期望过滤时；任意候选产出 `NaN` `chi2`。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；**`92edaf0d` OPEN**（Round 3 审阅确认）。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：配置参数形同虚设，短碎片穿透并诱发下游 `ndof` 溢出。
8. **Existing numerical evidence**：源码逐行核实 `CKF2.h:71` & `CKF2.cxx:84–86, 243, 304–308`（生产高频路径未单独立项计数）。
9. **Reproducible test**：构造仅含 4-hit 候选的模拟轨迹验证 `CKF2` 在选 `front()` 前过滤，及设 `MinNumberMeasurements=15` 验证生效。
10. **Minimal proposed fix**：在选出 `front()` 之前先过滤 `p.nMeasurements < m_minNumberMeasurements`；L243 排序比较器加 `std::isfinite` 守卫；删除死成员与构造 `m_fitter`。
11. **Recommended MR classification**：**MR B2**。

---

### `BUG-16` `[Confirmed Bug | High]`：`RootTrajectoryStatesWriterTool` `rMax_fit[3]` 栈越界 + 双重 `new TTree` 泄漏 + `q/p` & `t` 单位错配

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/RootWriterTools/src/RootTrajectoryStatesWriterTool.cxx:51, 57, 378, 640`；`92edaf0d` 已修复。
2. **Underlying issue**：(a) `std::array<double, 3> rMax_fit` 在循环 `ipar = 0..3`（`eUnbiased == 3`）时写 `rMax_fit[3]` 触发**确定性栈缓冲区溢出 UB**；(b) L51 与 L57 连续两次 `new TTree` 泄漏首个对象；(c) `res_eQOP`/`pull_eQOP` 用 `GeV^-1` 减 `MeV^-1`（差 $10^3$ 倍）；(d) `res_eT`/`pull_eT` 用 `c*t [mm]` 减 `t [ns]`（差 `299.79 mm/ns`）；(e) `eUnbiased` 对 $(H C_{\text{smt}} H^\top - V)$ 求逆无奇异性检查。
3. **Mathematical / physical explanation**：栈越界破坏调用栈；量纲未统一使 `pull_eQOP` 与 `pull_eT` 彻底失真。
4. **Trigger conditions**：任意启用 `RootTrajectoryStatesWriterTool`（`noDiagnostics = False`）的运行。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**（`!529` 仅改 `r`/`pT`，上述 5 项全留）；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：栈越界 UB 崩溃；所有 states 诊断残差与 pull 不可用。
8. **Existing numerical evidence**：Stage 17/18 V5（`100047/48/100130/200006` 200 事例 × 4 态）证实修复后 `res_eQOP` 中位归零（`-2.8e-5` 至 `-1.1e-4 GeV^-1`）、`0` 无穷 pull；`RootTrajectoryStatesWriter_test` 全 6 项单测通过。
9. **Reproducible test**：ASan 下运行旧代码即立刻报 `stack-buffer-overflow`；`RootTrajectoryStatesWriter_test`。
10. **Minimal proposed fix**：**MR A 热修 2 行**（`rMax_fit` 改为 `std::array<double, eSize>` + 删 L57 重复 `new TTree`）；完整单位换算、周期 $\phi$ 与奇异性重构归 **MR B3**。
11. **Recommended MR classification**：**MR A（2 行 OOB/泄漏热修）+ MR B3（完整单位重构）**。

---

### `BUG-17` `[Confirmed Bug | Medium]`：`RootTrajectorySummaryWriterTool` & `RootSeedWriteTool` 实测数据崩溃 / 跨事件污染 / 向量错行

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/src/RootTrajectorySummaryWriterTool.cxx` 与 `RootSeedWriteTool.cxx`；`92edaf0d` 已修复。
2. **Underlying issue**：(a) 实测数据 `isMC=false` 时解引用空 `simData` 崩溃；(b) `m_t_p`/`m_t_pT` 遗漏 `.clear()` 跨事件累积污染；(c) `if (!truthParameters) continue` 使同事件各 vector 分支长度不一致（静默错行）；(d) `res_ePHI` 未做周期包裹、`1/sqrt(var)` 无保护；(e) `counts > 1` 直接 `throw std::runtime_error` 中断整作业；(f) 强子 PDG 电荷及 `K±`/`tau±` 质量硬编码错误；(g) `RootSeedWriteTool` 缺 `m_outputTree` 判空。
3. **Mathematical / physical explanation**：ROOT 并行 `std::vector` 分支要求逐径迹同步填充与逐事件清空；否则行索引静默错位。
4. **Trigger conditions**：实测数据开启诊断（尤其 `!529` 硬编码 `writeMeasurements=True`），或 MC 多事件/含未匹配径迹开启诊断。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：实数据诊断必崩；MC summary 树静默错行。
8. **Existing numerical evidence**：`92edaf0d` 源码 L225–228, 307–314, 559, 652, 665, 792 核实 + V5 `100130`/`200006` 强子验证。
9. **Reproducible test**：2-event 实测数据 + 含 unmatched track 的 MC 开启 `RootTrajectorySummaryWriterTool`，断言 0 crash 且各 vector 长度逐事件一致；`TruthPDGHelpers_test`。
10. **Minimal proposed fix**：加 `isMC && simData != nullptr` 守卫、补 `.clear()`、去 `continue` 改填 `NaN`、接入 `TrackingTruthUtils/TruthPDGHelpers.h`、`counts>1` 改警告。
11. **Recommended MR classification**：**MR B3**。

---

### `BUG-18` `[Confirmed Bug | Medium]`：`RootAlignmentDerivativesWriterTool` L230 重置 `save=true` 放行越界/NaN 导数 + 未检 `-99999.` 哨兵 *(92edaf0d 仍残留！)*

1. **Exact source-code location**：`Tracking/Acts/FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.cxx:148, 230, 294–315`（`master`、`!529`、**`92edaf0d` 全部存在**）。
2. **Underlying issue**：(a) 循环内每个有效 state 都执行 `save = true`（L230），覆盖前面 state 越界设下的 `save = false`；(b) `NaN` 对 `fabs(v) > limit` 恒返回 `false` 穿透过滤；(c) L302–313 的 12 个对齐导数未检查传播失败返回的 `-9999.`/`-99999.` 哨兵即推入输出。
3. **Mathematical / physical explanation**：全局对齐求解器（Millepede）对单个含 `-99999.` 或 `NaN` 的异常雅可比行极度敏感，可污染整块矩阵求逆。
4. **Trigger conditions**：径迹在靠前传感器外推/求导失败，其后仍有至少一个正常传感器 state。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；**`92edaf0d` OPEN**（Round 3 审阅确认）。
6. **Affects rotated / unrotated / both?**：**Both**（另 `!529` 整个对齐导数工具未做旋转适配）。
7. **Expected physics consequences**：异常导数污染离线对齐常数拟合。
8. **Existing numerical evidence**：源码直读确证（具体实数据对齐漂移未单独测量）。
9. **Reproducible test**：在 `test_alignment_derivatives_frame.py` 构造首 state 越界/`NaN`/哨兵 `-99999.`、次 state 正常的轨迹，断言整条径迹被拒绝写入。
10. **Minimal proposed fix**：去掉 L230 循环内重置（改用 `bool hasValidState = false; bool allValid = true;`），所有范围检查加 `!std::isfinite(v)`，并对 12 导数检验哨兵值。
11. **Recommended MR classification**：**MR B3**（旋转适配同步落地）。

---

### `BUG-19` `[Confirmed Convention/Doc Defect | Medium]`：`RootAlignmentDerivativesWriterTool` `par_qop` 实际计算 $\partial(\text{loc}_0)/\partial(p/q)$ *(92edaf0d 仍残留！)*

1. **Exact source-code location**：`Tracking/Acts/FaserActsKalmanFilter/src/RootAlignmentDerivativesWriterTool.cxx:573–586, 616`（`master`、`!529`、**`92edaf0d` 全部存在**）。
2. **Underlying issue**：分支名 `fitParam_align_local_derivation_x_par_qop` 暗示对 $q/p$ 求偏导，但代码实际扰动 $u = 1/(q/p) = p/q$（`± 1 GeV`）并除以 `2 GeV`，产出 $\partial(\text{loc}_0)/\partial(p/q)$（单位 `mm/GeV`）。
3. **Mathematical / physical explanation**：由链式法则 $\frac{\partial x}{\partial(p/q)} = -(q/p)^2 \frac{\partial x}{\partial(q/p)}$，1 TeV 时二者符号相反且差 $10^{-6}$ 倍。
4. **Trigger conditions**：任意下游脚本按字面名称将 `*_par_qop` 当作 `q/p` 导数解析时。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；**`92edaf0d` OPEN**（继承自 `master`，未文档化）。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：若消费端未知该约定，参数尺度与符号全错；反之若 Millepede 消费端按 `p/q` 编写，盲目改数值反会破坏对齐。
8. **Existing numerical evidence**：源码 L573–586, 616 代数核实。
9. **Reproducible test**：解析对比已知均匀场下输出值与 $\partial y/\partial(p/q)$ 相等。
10. **Minimal proposed fix**：与对齐组核对 Millepede 消费端；不破坏现有数值的前提下在代码注释与文档中明确写清该分支实为 $\partial/\partial(p/q)$。
11. **Recommended MR classification**：**MR B3**（文档/注释澄清；若需改定义另提对齐 MR）。

---

### `BUG-20` `[Confirmed Bug | Medium]`：`OverlayRDOAlg` & `SelectRDOAlg` 未判空 `dynamic_cast` 解引用 SIGSEGV

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracker/TrackerRecAlgs/OverlayRDO/src/OverlayRDOAlg.cxx:148`、`SelectRDOAlg.cxx:183`；`92edaf0d` 已修复。
2. **Underlying issue**：`dynamic_cast<const Trk::CurvilinearParameters*>(oldState->trackParameters())` 未检查返回值即解引用 `*oldParam`。
3. **Mathematical / physical explanation**：C++ 空指针解引用 UB。
4. **Trigger conditions**：任意 `TrackStateOnSurface` 参数为空或非 `CurvilinearParameters` 类型时。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：Overlay 样本制作遇非 curvilinear 状态时直接崩溃。
8. **Existing numerical evidence**：源码直读确证（常规作业未触发崩溃）。
9. **Reproducible test**：传入空参数或 `AtaPlane` 状态的 `TrackStateOnSurface` 克隆验证 0 crash。
10. **Minimal proposed fix**：改为 `oldState->trackParameters() ? oldState->trackParameters()->clone() : nullptr`（各 4 行）。
11. **Recommended MR classification**：**MR B2**（与 MR A 彻底解耦）。

---

### `BUG-21` `[Confirmed Bug | High]`：*(未触及上游)* `MergeTracksAlg.cxx` 4 项合轨缺陷（`BUG-M2..M5`）

1. **Exact source-code location**：`Tracking/TrkAlgorithms/src/MergeTracksAlg.cxx:100–106, 116–232, 275–286, 310–315`（`master`、`!529`、`92edaf0d` 均未改）。
2. **Underlying issue**：`BUG-M2`（L157–175）共享 hit 比较遗漏 `phi_module`/`eta_module`；`BUG-M3`（L116–232）4-st 短径迹（`IFT+S1+S2`）错杀完整 3-st 长径迹（`S1+S2+S3`）；`BUG-M4`（L275–286）`SeenByBoth` 内层 `continue` 仅跳内层且漏 `TrackFitter::Unknown`；`BUG-M5`（L100–106, 310–315）未护卫 `ndof <= 0`/`NaN` 的 `chi2/ndof`。
3. **Mathematical / physical explanation**：不含 S3 的短径迹缺失下游磁场杠杆臂，不应覆盖完整 3 站磁谱仪径迹；忽略模块 ID 会将不同硅模块的同 strip 号误判为共享。
4. **Trigger conditions**：启用 4-station `MergeTracksAlg` 合轨。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` 未触及（刻意隔离范围）。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：直接损失有效 `S1+S2+S3` 长径迹效率与高动量分辨率。
8. **Existing numerical evidence**：Stage 16B 10k 金丝雀实测修复 `BUG-M3` 直接挽救 **`+86`（unrot）/ `+56`（rot）** 条有效长径迹且 **`0` 损失**。
9. **Reproducible test**：Stage 16B 10k 金丝雀对照 + 合成 `(IFT+S1+S2)` vs `(S1+S2+S3)` 合轨单测。
10. **Minimal proposed fix**：共享 hit 补全 `phi_module`/`eta_module`、优先保护含 S3 长臂径迹、修复 `SeenByBoth` 控制流与 `ndof > 0` 守卫。
11. **Recommended MR classification**：**Follow-up MR B5**（独立上游修复，不混入 MR A/B1–B3）。

---

### `BUG-22` `[Confirmed Bug | Critical]`：*(未触及上游)* `SegmentFitAlg` 3 个可写 `static` 成员致 4 线程 AthenaMT 严重非确定性

1. **Exact source-code location**：`Tracker/TrackerRecAlgs/TrackerSegmentFit/src/SegmentFitAlg.h:187, 188, 286` 及 `.cxx` 对应引用（`master`、`!529`、`92edaf0d` 均未改）。
2. **Underlying issue**：`AthReentrantAlgorithm` 内部声明 3 个跨线程共享的可写 `static` 成员：`fitInfo::zCenter`（L286）、`clusterInfo::nClusters`（L188）、`clusterInfo::nEdgeStrips`（L187）。
3. **Mathematical / physical explanation**：多线程并发 `execute()` 互相覆写段拟合中心 `zCenter` 与 cluster 计数，破坏可重入性契约。
4. **Trigger conditions**：任意 `--threads > 1` 的 AthenaMT 全链重建。
5. **Exists in `master` / `!529`?**：**ALL YES**（未触及上游）。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：多线程静默破坏约四分之一事件的重建位置与动量。
8. **Existing numerical evidence**：Stage 18 Stage 5A-bis（200 连续事例 MC24 `100047`，1-thread vs 4-thread）实测导致 **`46 / 200` 事件结果漂移，`max_pos_diff = 8,412 mm`**；固定 `Segments` 输入后下游 ACTS 链 `200/200` 逐位一致。
9. **Reproducible test**：同 200 事例分别以 `NumThreads=0` 与 `NumThreads=4` 运行并逐事件比对 `Segments`/`TrackCollection`。
10. **Minimal proposed fix**：将 3 个 `static` 改为普通实例成员（~15 行）。
11. **Recommended MR classification**：**Follow-up MR B4**（高优独立 MT 热修）。

---

### `BUG-23` `[Confirmed Bug | Low-Med]`：`!529` `TruthBasedInitialParameterTool` 死 Diff 与未旋转 + `!531` `AlignmentTrackFinderAlg` MT 竞态

1. **Exact source-code location**：`!529` (`da076044`) `Tracking/Acts/TrackFinders/{TrackFinders/TruthBasedInitialParameterTool.h, src/TruthBasedInitialParameterTool.cxx}`；`master` (`43dc6000`) `AlignmentTrackFinderAlg.cxx:105, 163`。
2. **Underlying issue**：(a) `!529` 对 `TruthBasedInitialParameterTool` 仅继承 `!521` 的 6 行无用 `#include` 与 1 空行，0 旋转逻辑（若启用会生成未旋转 perigee）；(b) `!531` 新增的 `AlignmentTrackFinderAlg` 在 `AthReentrantAlgorithm::execute() const` 内执行非原子 `nTotal++` / `nPassed++`。
3. **Mathematical / physical explanation**：(a) 无用 diff 干扰代码审查且遗留旋转盲区；(b) 非原子自增在多线程下构成数据竞争。
4. **Trigger conditions**：(a) 审阅 `!529` 或旋转模式下调用 truth seed；(b) 启用并多线程运行 `AlignmentTrackFinderAlg`（当前未在 `package_filters.txt` 编译）。
5. **Exists in `master` / `!529`?**：(a) 仅 `!529`（`92edaf0d` 已清为 0 diff）；(b) `master` & `!529`。
6. **Affects rotated / unrotated / both?**：(a) Rotated；(b) Both (MT)。
7. **Expected physics consequences**：低（默认重建均未调用两者）。
8. **Existing numerical evidence**：源码 diff 直读确证。
9. **Reproducible test**：`git diff 43dc6000..da076044 -- Tracking/Acts/TrackFinders`；检查 `AlignmentTrackFinderAlg.cxx:105,163`。
10. **Minimal proposed fix**：在 MR A `C9` 中将 `TruthBasedInitialParameterTool.{h,cxx}` 回退至 `43dc6000`（0 diff）；`AlignmentTrackFinderAlg` 计数器改 `std::atomic<unsigned long>`（Follow-up）。
11. **Recommended MR classification**：(a) **MR A 清理**；(b) **Follow-up**。

---

## §6.4 外推、`CreateTrkTrackTool`、POCA、`NtupleDumper` 与 CLI（Extrapolation, `Trk::Track`, POCA, `NtupleDumper` & CLI）

### `BUG-24` `[Confirmed Bug | Critical]`：`!529` `CreateTrkTrackTool` 持久化旋转系 `Trk::Track`，静默破坏 11+ 下游消费者

1. **Exact source-code location**：`!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx:123–130`（未改，与 `master` 相同）。
2. **Underlying issue**：`ConvertActsTrackParameterToATLAS` 未将旋转 ACTS 坐标 $(z_F, y_F, -x_F)$ 转回物理 GeoModel 坐标 $(x_F, y_F, z_F)$ 即写入 Athena `TrackCollection`。
3. **Mathematical / physical explanation**：Athena `Trk::Track` EDM 契约定义在物理 GeoModel 帧；持久化旋转帧会令全仓 11+ 个读取 `TrackCollection` 的消费者（`NeutrinoSearchAlg`、`TwoTrackOverlayNTuplerAlg`、`!531` `AlignmentTrackFinderAlg`、`OverlayRDO`、`PairVertexAlg`、`HitEfficiencyAlg`、`FineTimeScanAlg`、`MergeTracksAlg`、`VTI12` 等）把 $-x_F$ 当作束流 $z_F$，且破坏新旧 xAOD 混读兼容。
4. **Trigger conditions**：在 `!529` 下以 `--rotateACTS` 重建并运行任意下游消费者。
5. **Exists in `master` / `!529`?**：`master` N/A；**`!529` YES**；`92edaf0d` FIXED（Option A）。
6. **Affects rotated / unrotated / both?**：Rotated only（及跨帧读回）。
7. **Expected physics consequences**：全部未反旋下游物理分析与事件显示直接失效（如 `NeutrinoSearchAlg.cxx:475` `position().z() < 0` 按 $-x_F < 0$ 随机丢弃半数径迹）。
8. **Existing numerical evidence**：Stage 17/18 V3 验证 `92edaf0d` Option A 跨帧读回 8,002 径迹 + 808 POCA 顶点 `max|Δv_z| = 0.0 mm`、7 平面外推差 `<= 8.44e-9 mm`。
9. **Reproducible test**：`ProdRecoPilotTracksRotated` 校验输出 `CKFTrackCollectionWithoutIFT` 满足 `z ∈ [-2000, 2800] mm` 且 `|x|, |y| < 500 mm`。
10. **Minimal proposed fix**：在 `ConvertActsTrackParameterToATLAS` 使用 `fgctx.transformation().inverse()` 与通用 `actsBoundToGeoModelCurvilinearCovariance`（~85 行 `CurvilinearCovarianceTransforms.h`）统一输出物理 GeoModel `Trk::CurvilinearParameters`。
11. **Recommended MR classification**：**MR A（必选核心）**。

---

### `BUG-25` `[Confirmed Bug | High]`：`CreateTrkTrackTool::createTrack` `<5` hit 短径迹 `nMeasurements() - 5` 无符号下溢 *(92edaf0d 仍残留！)*

1. **Exact source-code location**：`Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx:140`（`92edaf0d`）/ `:99`（`master 43dc6000` & `!529 da076044`）。
2. **Underlying issue**：`static_cast<double>(track.nMeasurements() - 5)` 对无符号整型 `nMeasurements() < 5` 发生下溢回绕为 `4.294967e9`，随后 `Trk::FitQuality::numberDoF()` 转 `int` 触发浮点转整型溢出 UB（x86-64 得 `-2147483648`）。
3. **Mathematical / physical explanation**：5 参数径迹自由度 $\text{ndof} = N_{\text{meas}} - 5 \le 0$ 在 $N_{\text{meas}} \le 5$ 时欠定；回绕为负极大值会令 `NtupleDumperAlg` 中 `chi2 / ndof < 25` 误放行劣质短径迹。
4. **Trigger conditions**：任意 `<5` 测量径迹进入 `CreateTrkTrackTool::createTrack`（受 `BUG-15` 助推极易发生）。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；**`92edaf0d` OPEN**（Round 3 High #2）。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：UBSan 立即崩溃；生产环境短碎片 `DoF` 字段损坏并可能绕过质量截断。
8. **Existing numerical evidence**：Round 3 审阅报告定量确认 `nMeasurements = 3, 4 → numberDoF() = -2147483648`。
9. **Reproducible test**：构造 3-hit/4-hit `TrackProxy` 调用 `createTrack`，断言 `numberDoF() == 0` 且 UBSan 0 报错。
10. **Minimal proposed fix**：1 行 `std::max(0, static_cast<int>(track.nMeasurements()) - 5)`（`NtupleDumperAlg` 中 `chi2/0.0 = +inf` 或 `NaN`，`< 25` 均为 `false`，安全拦截）。
11. **Recommended MR classification**：**MR A**（MR A 已修改该文件，1 行直接闭环 UBSan）。

---

### `BUG-26` `[Confirmed Bug | Medium]`：`CreateTrkTrackTool` 每态堆内存泄漏与 Stereo 协方差投影缺失

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsKalmanFilter/src/CreateTrkTrackTool.cxx:66, 113–128`；`92edaf0d` 已修复。
2. **Underlying issue**：(a) L66 `new Trk::FitQualityOnSurface(...)` 解引用按值传入后永不 `delete`，每条径迹每个状态永久泄漏堆内存；(b) L113–128 缺 `q/p == 0`/非有限保护，且直接把传感器局域协方差当作 Athena `CurvilinearParameters` 协方差写入。
3. **Mathematical / physical explanation**：未施加 $J_{\text{loc}} = [\mathbf{U}_F, \mathbf{V}_F]^\top R_{A\to F}[\mathbf{u}_S, \mathbf{v}_S]$ 会丢失 $\pm 20\text{ mrad}$ stereo 晶圆上约 `0.02 × 0.9 mm ≈ 18 µm` 的横向交叉耦合项；`new` 未释放为确定性内存泄漏。
4. **Trigger conditions**：所有 `faser_reco` 作业的每条径迹每个测量态。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：长作业/高多重度事件内存缓慢增长；精顶点误差传播缺失 `18 µm` 交叉项。
8. **Existing numerical evidence**：源码 L66 直接实证；`92edaf0d` 在 ASan/LSan 下零泄漏通过。
9. **Reproducible test**：ASan/LSan 下运行 `CreateTrkTrackTool::createTrack`。
10. **Minimal proposed fix**：L66 改为栈变量 `const Trk::FitQualityOnSurface quality(...)`；协方差经 `actsBoundToGeoModelCurvilinearCovariance` 转换。
11. **Recommended MR classification**：**MR A**（随 Option A 修改自然闭环）。

---

### `BUG-27` `[Confirmed Bug | Critical]`：`PointOfClosestApproachSearchTool` `!529` 旋转损坏 + `master` MT 竞争 / 堆越界 / 协方差错位

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `Tracking/Acts/FaserActsVertexing/src/PointOfClosestApproachSearchTool.cxx:33–34, 48, 99–113, 184–207`；`!529` `NtupleDumperAlg.cxx:2210–2265`；`92edaf0d` 已修复。
2. **Underlying issue**：(a) `!529` 未改 POCA 却在 `NtupleDumperAlg` 反旋 `vertex->position`，导致 `--rotateACTS` 下 POCA 目标面、导航方向与横向坐标全错；(b) `master` 存在 4 个 `mutable` 成员线程竞争、L48 `i < nSteps - 1` 在外推失败时**堆越界读**、L198–203 `cov(i,4) /= 1_MeV` 循环 `i < 6` 错缩第 5 维时间行/列、未检 `cov(0,0), cov(1,1) > 0` 即求逆、`int z` 截断步长。
3. **Mathematical / physical explanation**：旋转系 `PlaneSurface((0,0,z),(0,0,1))` 垂直于物理 $x_F$ 而非束流 $z_F$；外推失败时 `allVertexCandidates.size() < nSteps` 造成越界访问。
4. **Trigger conditions**：`!529` `--rotateACTS` 下任意 `>= 2` good tracks 事件（如 $A'\to e^+e^-$）；`master` 堆越界在任意 POCA 外推失败时触发。
5. **Exists in `master` / `!529`?**：旋转损坏仅 **`!529`**；MT/OOB/cov 缺陷同时存在于 **`master` 与 `!529`**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：旋转适配影响 **Rotated**；MT/OOB/cov 影响 **Both**。
7. **Expected physics consequences**：暗光子/双径迹衰变顶点 `vertex_x/y/z`、`vertex_chi2` 与顶点动量在 `!529` 旋转下完全垃圾化。
8. **Existing numerical evidence**：Stage 12 `110051`（15,449 顶点）& `110033`（5,544 顶点）恢复物理坐标与 $\chi^2$；Stage 18 V3 808 顶点跨帧闭合 `max|Δv_z| = 0.0 mm`。
9. **Reproducible test**：精简版 `PointOfClosestApproachTransport_test` + 2-track `110051` 旋转/未旋转 Ntuple 对比。
10. **Minimal proposed fix**：改调 `IFaserActsExtrapolationTool::propagateToGeoModelZ(...)`（使 POCA 源码 0 行旋转逻辑）、删除 4 个 `mutable` 改局部变量、修循环边界为 `i + 1 < allVertexCandidates.size()`、正定方差检查。
11. **Recommended MR classification**：**MR A**。

---

### `BUG-28` `[Confirmed Bug | Critical]`：`!529` `NtupleDumperAlg` `FASERNU-05` PixelPreshower 留 `// TODO` + 硬编码导航方向

1. **Exact source-code location**：`!529` (`da076044`) `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx:2091–2156`（PixelPS）及 `master`/`!529` `VetoNu`/Preshower/Calo 块；`92edaf0d` 已修复。
2. **Underlying issue**：`!529` 将 `m_usePixelPreshower` 明确留作 `// TODO`，直接把 GeoModel 平面送入旋转外推器；且 `master` & `!529` 对 `VetoNu`、Preshower、`PixelLayer`、Calo 仍硬编码 `Backward`/`Forward`。
3. **Mathematical / physical explanation**：GeoModel 平面未旋转即差 $90^\circ$；硬编码方向无法正确处理 4-station IFT 起点跨越目标面或反向径迹，正确方向由符号不变量 $\operatorname{sgn}[((\mathbf{r}_p - \mathbf{r}_0)\cdot \mathbf{n})(\mathbf{p}\cdot \mathbf{n})]$ 决定。
4. **Trigger conditions**：2025/2026 `FASERNU-05` 数据/MC（如 `020012`/`022404`）在 `!529` `--rotateACTS` 下运行 `NtupleDumper`；4-station 或反向径迹外推。
5. **Exists in `master` / `!529`?**：PixelPS 损坏仅 **`!529`**；硬编码方向在 **`master` 与 `!529`**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：PixelPS 影响 **Rotated**；硬编码方向影响 **Both**。
7. **Expected physics consequences**：2025/2026 全部 12 个 Pixel/Preshower 外推分支失效；4-station 上游外推失败。
8. **Existing numerical evidence**：Stage 12 Run `020012`（10,836 匹配径迹）实测修复后 12 分支跨帧中位差仅 **`|ΔY| = 1.39–5.00 µm`**；Stage 14/18 4-st 外推成功率 **`0% → 99.9986%`**。
9. **Reproducible test**：Run `020012`/`022404`（`FASERNU-05`）单文件旋转 vs 未旋转 Ntuple 对比 + `test_ntuple_frame_roundtrip.py`。
10. **Minimal proposed fix**：将 `NtupleDumperAlg.cxx` 的 10 处平面外推与 2 处顶点动量外推全部替换为 `m_extrapolationTool->propagateToGeoModelPlane/Z(...)`（零旋转分支，净删 26 行代码）。
11. **Recommended MR classification**：**MR A**。

---

### `BUG-29` `[Confirmed Bug | High]`：`faser_ntuple_maker.py` 4-station Merge 接线失效 / CLI 崩溃 + `faser_reco.py` `{args.config}` 崩溃 + `Track_hitSet` 索引错位

1. **Exact source-code location**：`master` (`43dc6000`) & `!529` (`da076044`) `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py:225, 369–382, 404`、`Control/CalypsoExample/Reconstruction/scripts/faser_reco.py:211`、`NtupleDumperAlg.cxx`（`Track_hitSet`）；`92edaf0d` 已修复。
2. **Underlying issue**：(a) `faser_ntuple_maker.py --useIFT --CKFTrackType merge` 未将 `**merge_kwargs` 传给 `MergeTrackCfg` 且硬编码读 3-st 集合，静默丢失 4-station 合并径迹；(b) `--overflowFilt` 传递已删除属性 `DoOverflowFilter` 崩溃；(c) `faser_reco.py:211` `--cond` 触发 `{args.config}` `AttributeError` 崩溃；(d) `Track_hitSet` 含 2-st 径迹与 `longTracks` 向量错位。
3. **Mathematical / physical explanation**：脚本接线错误导致 4-station merge ntuple 静默输出 3-station 数据；索引错位使分析按 `longTracks` 下标读取错误击中掩码。
4. **Trigger conditions**：运行 `faser_ntuple_maker.py --useIFT --CKFTrackType merge`、`--overflowFilt`、或 `faser_reco.py --cond ...`；任意含 2-st 径迹的 ntuple 事例。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` FIXED。
6. **Affects rotated / unrotated / both?**：**Both**（独立于旋转）。
7. **Expected physics consequences**：4-station merge 分析静默读错集合；CLI 崩溃；多径迹 `Track_hitSet` 错位。
8. **Existing numerical evidence**：源码直接确证；V3 验证 8,002 径迹中 511 个 `raw > long` 事例 `NtupleTrackIndexing` 0 违例。
9. **Reproducible test**：`faser_ntuple_maker.py --useIFT --CKFTrackType merge` 检查 `TrackCollection` 与 `MergeTrackAlg` 配置；`faser_reco.py --cond ...`；`NtupleTrackIndexing_test`。
10. **Minimal proposed fix**：`faser_reco.py:211` `{args.cond}` 1 行可顺带入 **MR A**；`faser_ntuple_maker.py` 4-st merge/`--overflowFilt` 修复入 **MR B3**；`NtupleTrackIndexing`（新增 3 branch）拆为独立 schema MR。
11. **Recommended MR classification**：**MR A（1 行 `{args.cond}`）+ MR B3（CLI）+ 独立 schema MR（索引）**。

---

## §6.5 材料图、几何构建与对准（Material Maps, Geometry & Alignment）

### `BUG-30` `[Confirmed Bug | Critical]`：`!529` 旋转几何直接加载未旋转 CVMFS 材料图

1. **Exact source-code location**：`!529` (`da076044`) `Tracking/Acts/FaserActsGeometry/src/FaserActsTrackingGeometrySvc.cxx:88–96` 与 `python/ActsGeometryConfig.py:15–17`。
2. **Underlying issue**：`--rotateACTS` 开启时仍使用标准 `Acts::JsonMaterialDecorator` 加载未旋转 `material-maps-alma9.json`，未变换各 `BinnedSurfaceMaterial` 的 `BinUtility.transform`。
3. **Mathematical / physical explanation**：ACTS 通过 $T_{\text{unrot}}^{-1} p_A = (z_F, y_F, -x_F - z_{\text{plane}})$ 查表，将长达 `±2452 mm` 的束流坐标 $z_F$ 误当作 `binX`（`±122.88 mm`），几乎所有径迹被钳位到边沿支撑框死材料。反之，在内存将 `BinUtility` 左乘 `geomodelToActs` 得 $T_A = T_{F\to A} T_F$，严格满足 $T_A^{-1} p_A \equiv T_F^{-1} p_F$（对 `(binX,binY)` 硅面与 `(binPhi,binR)` 偶极面均 100% 精确）。
4. **Trigger conditions**：在 `!529` 下以 `--rotateACTS` 运行任意含材料图重建。
5. **Exists in `master` / `!529`?**：`master` N/A；**`!529` YES**；`92edaf0d` 通过内置 `.json.gz` 规避（现已证明可用内存变换 0 二进制文件无损替代）。
6. **Affects rotated / unrotated / both?**：Rotated only。
7. **Expected physics consequences**：严重高估散射/能损，电子与高能径迹动量左偏、效率大幅下跌。
8. **Existing numerical evidence**：Stage 03/04 实测 `110051` `p_reco/p_true < 0.5` 左尾由 **`10.543%` 暴增至 `34.151%`**（Good95 效率跌 `4.018 pp`）；Stage 06 原生查表证实正确左乘闭合至 `4.69e-13 mm`（相对动量差 `6.66e-16`）。
9. **Reproducible test**：旋转几何下在硅面中心 $(z_F, y_F, -x_F)$ 查询 `surfaceMaterial()->materialSlab(gp)` 与未旋转 $(x_F, y_F, z_F)$ 比对，断言 slab 逐字段相等。
10. **Minimal proposed fix**：在 `FaserActsTrackingGeometrySvc.cxx` 新增 ~48 行 `TransformingJsonMaterialDecorator`（调用 `MaterialMapJsonConverter::jsonToMaterialMaps` + `Acts::BinUtility(geomodelToActs) += bsm->binUtility()`，含幂等、逆向错配、转置 $R^T$ 与非空 `Volumes` fail-fast），**彻底删除 `2.27 MB` `.json.gz`**。
11. **Recommended MR classification**：**MR A（必选核心）**。

---

### `BUG-31` `[Confirmed Bug | High]`：`92edaf0d` `RotatedMaterialMap.py` / `FaserJsonMaterialDecorator` 漏检横向 Y 偏移与重复 `binX` + `validate_or_rotate` 漏 `Volumes` *(92edaf0d 仍残留！)*

1. **Exact source-code location**：`92edaf0d` `Tracking/Acts/FaserActsGeometry/python/RotatedMaterialMap.py:237–251`、`src/FaserJsonMaterialDecorator.cxx:244–256, 382–394`、`scripts/validate_or_rotate_material_map.py:83–90`。
2. **Underlying issue**：(a) Python 校验将 `translation[1]` 丢弃为 `_ty`，C++ 装饰器仅查单一束流轴 `extractBeamCoord`，漏检横向 Y（及旋转 $z_A$）偏移；(b) 均未校验 `binningData` 轴唯一性（如双 `binX`）；(c) 离线旋转脚本忽略非空 `Volumes.entries` 直接透传。
3. **Mathematical / physical explanation**：横向偏移使 `BinnedSurfaceMaterial` 查表整体错位，把模块边框材料映射到敏感区；未变换的体材料在旋转系沿错轴查表。
4. **Trigger conditions**：向 `92edaf0d` 传入被横向偏移、轴损坏或含体材料的自定义 JSON。
5. **Exists in `master` / `!529`?**：`master` / `!529` 不适用（无此 3 文件）；**`92edaf0d` OPEN**（Round 3 High 发现）。
6. **Affects rotated / unrotated / both?**：**Both**（使用该装饰器时）。
7. **Expected physics consequences**：损坏材料图绕过启动校验导致隐蔽散射/能损偏差。
8. **Existing numerical evidence**：Round 3 实测构造 `translation[1] = -30.0 mm` 的 JSON 绕过双道校验，造成离轴 $X/X_0$ 偏移 **`-44.2% / +54.4%`**。
9. **Reproducible test**：传入 `translation[1] = -30.0`、双 `binX` 或非空 `Volumes.entries` JSON，断言装饰器/脚本抛出异常。
10. **Minimal proposed fix**：**MR A 直接删除这 3 个文件**（改用 `BUG-30` ~48 行原生内存装饰器自动免疫）；MR C 落地布局安全装饰器时补齐三维平移（横向容差 `<= 1 mm`）、轴唯一性与 `Volumes` 非空校验。
11. **Recommended MR classification**：**MR A 删除 / MR C 修复**。

---

### `BUG-32` `[Confirmed Bug | High]`：`FaserActsMaterialMapping` `!529` 未旋转化 + `92edaf0d` 反向步长硬编码 `z_ini = -4000 mm` *(92edaf0d 局部残留！)*

1. **Exact source-code location**：`Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialMapping.cxx:39–40, 100–145`（`master`、`!529`、`92edaf0d` L136）。
2. **Underlying issue**：(a) `master` & `!529` 使用默认空 `m_gctx` 且不将 G4 steps 旋至 ACTS 帧，在 `!529` 中无法生成旋转材料图；(b) `92edaf0d` L136 仍硬编码 `const double z_ini = -4000.0;`，当 geantino 反向（`dz < 0`）时初始外推顶点错置下游。
3. **Mathematical / physical explanation**：`RecordedMaterialTrack` 要求起始顶点位于步长上游且与几何同帧；反向粒子应由 `+4000 mm` 出发。
4. **Trigger conditions**：运行 `FaserActsMaterialMapping_jobOptions.py` 生成材料图（`!529` 旋转必现；`92edaf0d` 反向步长必现）。
5. **Exists in `master` / `!529`?**：`master` 存在 (b)+空 context；`!529` 存在 (a)+(b)；**`92edaf0d` L136 (b) OPEN**。
6. **Affects rotated / unrotated / both?**：(a) Rotated；(b) **Both**。
7. **Expected physics consequences**：阻碍在旋转系从 Geant4 geantino 重生成全新 24-surface 材料图。
8. **Existing numerical evidence**：源码 L136 直接确证 + Round 3 报告（反向 geantino 偏差未单独测量）。
9. **Reproducible test**：输入反向 geantino 步长序列运行 `FaserActsMaterialMapping` 断言起始顶点 $z_F = +4000\text{ mm}$ 且经 `gctx.transformation()` 变换。
10. **Minimal proposed fix**：绑定 `getNominalGeometryContext()`、用 `gctx.transformation()` 变换 steps/方向、按 `z_length >= 0 ? -4000.0 : +4000.0` 选起点并保留 MT 锁。
11. **Recommended MR classification**：**MR C**。

---

### `BUG-33` `[Confirmed Bug | Medium]`：`FaserActsMaterialJsonWriterTool` 空 Context + `FaserActsMaterialTrackWriterSvc` 忽略 ROOT 写盘失败 *(92edaf0d 局部残留！)*

1. **Exact source-code location**：`Tracking/Acts/FaserActsGeometry/src/FaserActsMaterialJsonWriterTool.cxx:42, 54`（全版本）；`FaserActsMaterialTrackWriterSvc.cxx:165–169, 355–364, 431`（全版本）。
2. **Underlying issue**：(a) `FaserActsMaterialJsonWriterTool` 的 `m_cfg.context` 保持默认空 `Acts::GeometryContext{}`（`!531` `ConfigNew.py` 因设 `processSensitives=False` 暂时避开，但 `.h:49` 默认 `true`，一旦启用即抛 `std::bad_any_cast`）；(b) `!529` `MaterialTrackWriterSvc` 缺旋转 context；(c) 全版本均忽略 `p_tree->Fill()`、`FlushBaskets()`、`AutoSave()`、`Write()` 返回值，写盘失败静默报 `SUCCESS`。
3. **Mathematical / physical explanation**：`FaserActsDetectorElement::transform(gctx)` 强制 `any_cast<const FaserActsGeometryContext*>`；I/O 返回值忽略导致损坏/截断文件不被作业捕获。
4. **Trigger conditions**：(a) `processSensitives=true` 导出材料 JSON；(b)(c) 启用 `MaterialTrackWriterSvc` 写 ROOT 文件。
5. **Exists in `master` / `!529`?**：`master` **YES** (a)(c)；`!529` **YES** (a)(b)(c)；**`92edaf0d` OPEN** (a)(c)。
6. **Affects rotated / unrotated / both?**：(b) Rotated；(a)(c) **Both**。
7. **Expected physics consequences**：材料映射导出工具崩溃或静默产出截断 ROOT 文件。
8. **Existing numerical evidence**：源码直读确证 + `verify_material_and_531.md`。
9. **Reproducible test**：以 `processSensitives=True` 运行 `FaserActsWriteTrackingGeometryConfigNew.py`；向只读路径运行 `MaterialTrackWriterSvc` 断言 `finalize()` 返回失败。
10. **Minimal proposed fix**：向 `MaterialJsonWriterTool` 注入 `IFaserActsTrackingGeometryTool` 并设置 `cfg.context = nomGctx.context()`；在 `MaterialTrackWriterSvc` 加 1 行旋转 context 及原子写错标志校验 `Fill() < 0` / `Write() <= 0`。
11. **Recommended MR classification**：**MR C**。

---

### `BUG-34` `[Confirmed Bug | Med-High]`：`FaserActsLayerBuilder` 被动层重合、Veto Y 半长笔误与 IFT `±2 mm` 包络越界 *(L111 在 92edaf0d 仍残留！)*

1. **Exact source-code location**：`Tracking/Acts/FaserActsGeometry/src/FaserActsLayerBuilder.cxx:108–134, 111, 225`（`master` & `!529` 三项全在；`92edaf0d` 已修 (1)(3)，L111 仍残留）。
2. **Underlying issue**：(1) 重合闪烁体/包裹子体未切分，致 `Acts::LayerArrayCreator` 打印 200 条被动层重叠告警；(2) L111 `childshape->getXHalfLength(), childshape->getXHalfLength()` 把 X 半长误传给 Y；(3) L225 固定 `+4_mm` 层厚在 `CONDBR3 + OFLCOND-FASER-06` Run 15000 IFT 对准（位移 `2.43 mm`）下使敏感面越出 approach 边界。
3. **Mathematical / physical explanation**：重叠层破坏导航层序不变量；位移 `2.43 mm > 2.0 mm` 半厚导致边界检验失败。
4. **Trigger conditions**：构建 `FASERNU-04`/`FASERNU-05` 几何（(1)(2) 必现）；在 `CONDBR3 + OFLCOND-FASER-06` Run 15000 运行 4-st 几何边界检验（(3) 必现）。
5. **Exists in `master` / `!529`?**：`master` **YES** (1)(2)(3)；`!529` **YES** (1)(2)(3)；`92edaf0d` **L111 OPEN**。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：大量导航告警、Veto 被动面尺寸偏差、实测数据 IFT 几何越界。
8. **Existing numerical evidence**：Stage 17/18 V2 实测被动重叠告警 `200 → 0`；Round 2 实测 Run 15000 IFT 偏移 `2.43 mm > 2.0 mm`。
9. **Reproducible test**：`FaserActsGeometryBoundary_test.py` 在 `FASERNU-04`/`FASERNU-05` + Run 15000 条件下运行。
10. **Minimal proposed fix**：切分重合子体、将 L111 第二参数改为 `childshape->getYHalfLength()`、引入可配 `IFTLayerEnvelopeMarginMm` 并同步 `CuboidVolumeBuilder::binningRange`。
11. **Recommended MR classification**：**MR C**。

---

### `BUG-35` `[Confirmed Bug | High]`：现役 CVMFS `material-maps-alma9.json` 在 `FASERNU-05`/`FASER-01` GID 漂移丢材料 + 2024 图被动面全 0 与 `NdFeB` Chimera

1. **Exact source-code location**：`/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json` 及 `FaserActsTrackingGeometrySvc.cxx` 标准 GID 装饰逻辑（`master` & `!529`）。
2. **Underlying issue**：(a) 现役图将 4 硅站硬编码在 `vol={2,25,27,29}`，而在 2025/2026 `FASERNU-05`（插入 PixelPreshower 后硅站移至 `vol={2,26,28,30}`）与 `FASER-01` 中，标准 GID 查表静默丢失 Stations 1–3 共 9 个硅面材料；(b) 现役图 10 个被动面非零 bin 全为 `0/4` 或 `0/30`，且 Stage 15 证实 2024 图存在 SCT 外围 `NdFeB` 磁轭 chimera（`51 X0` 假高峰）并缺失 3 偶极空气盘/2 Dipole0 窗口/2 Trigger 闪烁体。
3. **Mathematical / physical explanation**：缺失硅材料低估多重散射（低估协方差与拉大 pull）；`NdFeB` 假高峰与缺失被动面在 4-st/宽角径迹上引入系统能损与散射偏差。
4. **Trigger conditions**：所有 `FASERNU-05`/`FASER-01` 作业触发 (a)；所有使用现役 22-entry 图的作业受 (b) 影响。
5. **Exists in `master` / `!529`?**：`master` **YES**；`!529` **YES**；`92edaf0d` 通过 `FaserJsonMaterialDecorator` 缓解 (a) 但带 `BUG-31`。
6. **Affects rotated / unrotated / both?**：**Both**。
7. **Expected physics consequences**：2025/2026 `FASERNU-05` 硅站材料静默清零；24-surface 升级前 4-station 多重散射预算不完整。
8. **Existing numerical evidence**：直接解析 CVMFS `material-maps-alma9.json` 证实 10/22 被动面全 0 厚度；Stage 14/15 24-surface `FASERNU-04` 核验 I4 辐射长度 `18.052620 X0` vs G4 `18.052740 X0`（差仅 `0.0007%`）。
9. **Reproducible test**：在 `FASERNU-05` 下统计装饰后非零材料硅面数（`master` 仅命中 `3/12`）。
10. **Minimal proposed fix**：**MR A** 在 `TransformingJsonMaterialDecorator` 装饰后若命中 `< 9` 面打印 1 条清晰 `ATH_MSG_WARNING`（不塞 444 行重映射器）；**MR C** 修复 `BUG-31/32/33` 后向 DBRelease/CVMFS 提交分纪元全新 24-surface 材料图。
11. **Recommended MR classification**：**MR A（1 条诊断告警）+ MR C（全面重生成与多纪元支持）**。

---

## 潜在隐患（Suspected / Latent Issues：`LAT-01`–`LAT-04`）

### `LAT-01` `[Latent Issue | Low]`：`!529` `FaserActsDetectorElement::getDefaultTransformMutexed` 单缓存不校验 `geomodelToActs` 变化
1. **Location**：`!529` (`da076044`) `Tracking/Acts/FaserActsGeometry/src/FaserActsDetectorElement.cxx:142–159`。
2. **Issue**：首次调用后将结果缓存于 `m_defTransform`，若同一 `FaserActsDetectorElement` 先后被不同 `geomodelToActs` 调用则返回陈旧变换。
3. **Math/Physics**：缓存键缺少变换标识。
4. **Trigger**：单进程多服务单元测试（常规单服务 Athena 作业不触发）。
5. **Exists in `master` / `!529`?**：仅 `!529`（`92edaf0d` 用双缓存）。
6. **Affects**：Both（跨帧单进程复用）。
7. **Impact**：生产为 0，仅潜在影响单进程双帧测试。
8. **Evidence**：源码直读确证（未测量生产影响）。
9. **Test**：对同一 `FaserActsDetectorElement` 依次传 `Identity` 与 $R_y(+\pi/2)$ 断言变换不同。
10. **Fix**：缓存中记录已缓存的 `Acts::Transform3` 或加 `assert` 校验不变。
11. **MR class**：**MR A**（可选 3 行防呆）。

### `LAT-02` `[Latent Issue | Low]`：`!529` `vec[beamAxis]` 隐式依赖 `Acts::BinningValue` 枚举整数值
1. **Location**：`!529` (`da076044`) `CuboidVolumeBuilder.cxx:105,251,256`、`FaserActsLayerBuilder.cxx:158`、`FaserActsGeometryBoundaryTestAlg.cxx:48,55`。
2. **Issue**：直接将 `Acts::BinningValue`（`binX/binZ`）用作 `Eigen::Vector3` 下标。
3. **Math/Physics**：仅在 ACTS `binX==0, binZ==2` 且旋转为严格 $90^\circ$ 轴置换时正确；若未来引入交叉角等一般旋转将静默失效。
4. **Trigger**：未来升级 ACTS 枚举顺序或扩展至非轴对齐旋转。
5. **Exists in `master` / `!529`?**：仅 `!529`。
6. **Affects**：Rotated（未来一般旋转）。
7. **Impact**：当前 $R_y(+\pi/2)$ + ACTS v32.0.2 下为 0。
8. **Evidence**：CVMFS ACTS v32.0.2 头文件核实 `binX=0, binZ=2`。
9. **Test**：`static_assert(Acts::binX == 0 && Acts::binZ == 2)`。
10. **Fix**：加 `static_assert` 并在 `FaserActsGeometryContext::beamAxis()` 注释写明仅适用轴对齐 $90^\circ$ 旋转。
11. **MR class**：**MR A**（1 行 `static_assert` + 注释）。

### `LAT-03` `[Latent Issue | High — Phase E 必防陷阱]`：MR A 剥离 `FaserActsTrackTransport.h` 后 `KalmanFitterTool::getParametersFromTrack` 的 2×2 横向基底往返陷阱
1. **Location**：Phase E 重构中的 `CreateTrkTrackTool.cxx` 与 `KalmanFitterTool.cxx`（`getParametersFromTrack`）。
2. **Issue**：当 MR A 在 `CreateTrkTrackTool` 引入 $J_{\text{loc}}^{p\to C} = [U_F, V_F]^\top R_{A\to F}[u_S, v_S]$（随径迹方位角 $\phi_F$ 旋转）并把 `FaserActsTrackTransport.h` 移至 MR B1 时，若 `KalmanFitterTool::getParametersFromTrack` 左上 2×2 块仍用单位阵 $I_2$ 而非逆投影 $J_{\text{loc}}^{C\to p} = (J_{\text{loc}}^{p\to C})^\top$，则即使在**未旋转模式**下 `CKF2 → Trk::Track → Refit` 往返协方差也会被方位角 $\phi_F$ 旋转扭曲。
3. **Math/Physics**：只有满足 $J_{\text{loc}}^{C\to p} = [u_{p,F}, v_{p,F}]^\top [U_F, V_F]$ 才能保证 $J^{C\to p} J^{p\to C} \equiv I_5$ 精确闭合至 $10^{-15}$。
4. **Trigger**：MR A 拆分实施时若遗漏该 4 行逆投影。
5. **Exists in `master` / `!529`?**：架构拆分新风险（Strategist Phase D 发现 B）。
6. **Affects**：**Both**（破坏 MR A 未旋转 0 漂移铁律）。
7. **Impact**：未旋转 refit 初始位置协方差异常耦合，导致与 `master` 出现事例差异。
8. **Evidence**：代数证明 + Phase D 交叉核查（未触发于生产）。
9. **Test**：编写未旋转 + 旋转双帧 `actsBound → faserCurvilinear → actsBound` 5×5 往返测试，断言 `max|C_out - C_in| < 1e-13`。
10. **Fix**：在 `geoModelCurvilinearToActsBoundCovariance` 中显式计算 4 行点积 $J_{\text{loc}}^{C\to p} = [u_{p,F}, v_{p,F}]^\top [U_F, V_F]$。
11. **MR class**：**MR A**（Phase E 实施强制门禁）。

### `LAT-04` `[Latent Issue | Low]`：`92edaf0d` `test_rotated_material_map.py` 触发 8 条未 Merge `ComponentAccumulator` `ERROR`（附已证伪疑点记录）
1. **Location**：`92edaf0d` `Tracking/Acts/FaserActsGeometry/test/test_rotated_material_map.py`。
2. **Issue**：部分单测构造 `ComponentAccumulator` 后未调用 `wasMerged()`，析构打印 8 条框架 `ERROR`。
3. **Math/Physics**：Athena Python 配置对象生命周期卫生问题。
4. **Trigger**：运行 `test_rotated_material_map.py`。
5. **Exists in `master` / `!529`?**：仅 `92edaf0d`（Round 3 Low #8）。
6. **Affects**：Both（仅测试日志）。
7. **Impact**：无物理影响，但干扰 CI 日志判读。
8. **Evidence**：Round 3 审阅报告确认 8 条 `ERROR`。
9. **Test**：运行测试并检查 stderr 无 `ComponentAccumulator was never merged`。
10. **Fix**：MR A 删除该文件；MR C 保留精简版时补 `acc.wasMerged()`。
11. **MR class**：**MR C**。
> *已证伪非缺陷备注*：`!533` `FaserActsLayerBuilder.cxx:84`（`volumeConfig.position = surfacecfg.position`）经 Area 1 逐行核实 `buildLayers:229` 本身由 `trafo * (0,0,layerZ)` 生成，横向恒为 `0.0`，**与显式横向归零逐位等价，不是 Bug**。

---

## 数值限制（Numerical Limitations：`NUM-01`–`NUM-03`）

### `NUM-01` `[Numerical Limitation]`：未旋转坐标系 $\theta_F \to 0$ 球面极点奇异性
1. **Location**：ACTS 球坐标绑定参数表示（`CKF2`、`CircleFitTrackSeedTool`、`KalmanFitterTool`、`CurvilinearCovarianceTransforms.h`）。
2. **Issue**：束流沿 $+z_F$ 时前向径迹倾角 $\theta_F \sim 0.3\text{--}3\text{ mrad}$，$\sin\theta_F \sim 10^{-3}$ 造成 $\delta\phi_F = \delta\alpha_\perp / \sin\theta_F$ 放大 $10^3\times$ 且 $(\phi_F, \theta_F)$ 极强相关。
3. **Math/Physics**：球坐标在极点非正则，一阶线性化误差传播与非整矩阵协方差操作条件数急剧恶化；边界转换时需用精确 $SO(2)$ 视差旋转配 `kAngularJacobianMinSinTheta = 1e-12 rad` 正则化。
4. **Trigger**：`GeometryRotation = False` 下所有前向小角径迹（尤其高动量微角与 4-station 长臂）。
5. **Exists in `master` / `!529`?**：坐标卡固有数学特性（`--rotateACTS` 从根源规避）。
6. **Affects**：Unrotated only。
7. **Impact**：叠加 `BUG-08` 时引爆 `4ST>3ST` 倒挂与 `7.64×` TeV mis-ID；即使修复 `BUG-08`，赤道旋转卡仍具备最优条件数与解耦角先验。
8. **Evidence**：S04/S08/S09/S16/S17/S18 全量对比；`3db5c791` 反例 `dF=(0, 5e-7, √(1-2.5e-13))` 中心差分闭合验证。
9. **Test**：`CurvilinearCovarianceTransforms` 极点反例 `theta_F = 5e-7 rad` 中心有限差分测试。
10. **Fix**：启用 `--rotateACTS`（MR A）并在边界转换采用通用 $SO(2)$ 视差旋转。
11. **MR class**：**MR A 核心存在动机**。

### `NUM-02` `[Numerical Limitation]`：S1→S2 弦角偏置与紧 `covPhi` 耦合定律（Phase D 关键发现）
1. **Location**：`CircleFitTrackSeedTool.cxx`（原生 S1→S2 割线弦角）与 `CKF2Config.py`（`sigma_phi` 先验）。
2. **Issue**：在不含 `UseLocalTangent` 的原生圆拟合种子中，弯曲径迹 S1→S2 弦角相对 S1 真实切线存在确定性偏角 $\Delta\phi_{\text{chord}}(p) = \Lambda_1 / p$（Stage 11 测定 $\Lambda_1 = 85.59\text{ MeV}\cdot\text{rad}$），在 $20\text{--}30\text{ GeV}$ 达 `2.85–4.28 mrad`。
3. **Math/Physics**：若强行把旋转先验压至调优值 `sigma_phi = 1.0e-4`（$\sigma_{\phi,\text{eff}} = 1.00\text{ mrad}$）而不开 `UseLocalTangent`，低动量种子将偏离先验中心 **$2.85\sigma\text{--}4.28\sigma$**；而采用零调优各向同性 `sigma_phi = sigma_theta = 2.9e-4`（$\sigma_{\phi,\text{eff}} = 2.90\text{ mrad}$）时，$30\text{ GeV}$ 仅 $0.98\sigma_{\text{eff}}$，天然安全。
4. **Trigger**：紧 `covPhi = 1e-6` 且关闭 `UseLocalTangent` 下的 $p \lesssim 50\text{ GeV}$ 弯曲径迹。
5. **Exists in `master` / `!529`?**：基础物理几何定律（指导 MR A 选型）。
6. **Affects**：Rotated（紧 `covPhi` 时）。
7. **Impact**：无切线角下误用 `1.0e-6` 会在低动量段损失 `1.01%–2.08%` 电荷识别效率。
8. **Evidence**：Stage 09 表 2B（`<20 GeV` $1\sigma_{\text{eff}}$ 覆盖率：`pt5_sym29 98.2%` vs `pt3_aniso10 93.6%`）+ Stage 10/11 低动量 charge-ID 消融。
9. **Test**：低动量 `100116+17` 对比 `2.9e-4` vs `1.0e-4`（关闭 `UseLocalTangent`）。
10. **Fix**：**MR A 采用零调优 `sigma_phi = sigma_theta = 2.9e-4`**；**MR D** 将 `sigma_phi = 1.0e-4` 与 `UseLocalTangent = True` 成对引入。
11. **MR class**：**架构约束（MR A vs MR D 拆分边界）**。

### `NUM-03` `[Numerical Limitation]`：固定对角 Seed Prior 跨全动量谱、2-Station 种子与非高斯重尾的固有边界
1. **Location**：`CKF2Config.py` 静态对角 `covPhi`/`covTheta` 先验模型。
2. **Issue**：实测旋转系 $\Delta\phi_A$ 满足 $\sigma_{\text{IQR68}}(p) = \sqrt{(22.2\,\mu\text{rad})^2 + (6.61\text{ MeV}/p)^2}$ 且 2-st 种子宽达 `493–1,051 μrad`、呈重尾 Student-$t$（$\nu = 1.03\text{--}2.27$），任何单一静态常量都是高低动量与 2-st/3-st 间的折中。
3. **Math/Physics**：多重散射 $\propto 1/p$ 与电子硬韧致辐射非高斯尾决定最优先验应随 $(p_{\text{seed}}, N_{\text{stations}})$ 动态缩放或采用 GSF。
4. **Trigger**：极低动量（`<20 GeV`）、超近距缺 St.1 段的 2-st 种子及硬辐射 $e^\pm$。
5. **Exists in `master` / `!529`?**：全版本固有建模简化。
6. **Affects**：**Both**（旋转系解耦后才具备进一步自适应化条件）。
7. **Impact**：固定 `2.9e-4` 或 `1.0e-4` 已达 `>94%` 双径迹效率；自适应协方差属未来增量优化。
8. **Evidence**：Stage 09 Phase 2（15 万+ $\mu^\pm$ + 7.5 万 $A'$ + $K_S$）精确标度拟合。
9. **Test**：分动量箱与 2-st/3-st 检验 seed pull 分布宽度。
10. **Fix**：当前阶段保持静态先验，未来可在独立研究分支探索 $p$-dependent `covPhi` 或 GSF。
11. **MR class**：**未来研究（不进当前 MRs）**。

---

## 重建调优与架构选择（Reconstruction Tuning Choices：`TUNE-01`–`TUNE-05`）

### `TUNE-01` `[Tuning Choice]`：旋转系零调优各向同性 `2.9e-4` (`8.41e-6`) vs 各向异性调优 `1.0e-4` (`1.0e-6`)
1. **Location**：`CKF2Config.py` & `TI12CKF2Config.py`。
2. **Issue**：在去除极点放大（`0.1089 → 8.41e-6`）后，是否进一步将 `sigma_phi` 从 `2.9e-4` 压紧至 `1.0e-4` 属于重建调优选择而非坐标旋转必需项。
3. **Math/Physics**：`2.9e-4` 为纯赤道对称等价（0 调参）；`1.0e-4` 利用弯曲面硅条 `2.9×` 高精度进一步压窄竖直寻迹窗。
4. **Trigger**：`--rotateACTS` 开启时。
5. **Exists in `master` / `!529`?**：`!529` 两者皆未做（留 `0.1089`）；`92edaf0d` 选 `1.0e-4`。
6. **Affects**：Rotated only。
7. **Impact**：Stage 09 Phase 3 证实 `2.9e-4` 已拿下 99% 收益（`94.304%` vs `94.358%`），`1.0e-4` 的额外边际收益为 `+0.02–0.18 pp`（且必须配合 `UseLocalTangent`）。
8. **Evidence**：Stage 09 表 3A/3B（470,667 对角 overlay + 120k MC24）。
9. **Test**：Phase F `B3` (`2.9e-4`) vs `B7` (`1.0e-4 + UseLocalTangent`)。
10. **Fix**：**MR A 用零调优 `sigma_phi = sigma_theta`（`2.9e-4`）**；`1.0e-4` 随 `UseLocalTangent` 归入 **MR D**。
11. **MR class**：**MR A (`2.9e-4`) + MR D (`1.0e-4`)**。

### `TUNE-02` `[Tuning Choice]`：`UseLocalTangent` + `SeedBFieldTesla = 0.473662 T`
1. **Location**：`CircleFitTrackSeedTool.cxx`、`CircleFitTrackSeedHelpers.h`（`92edaf0d`）。
2. **Issue**：将圆拟合名义场从 `0.55 T` 标定为 S1–S3 帐篷核积分有效场 `0.473662 T`（解析闭包 `0.473654 T`），并用解析圆切线替代 S1→S2 弦角。
3. **Math/Physics**：`B_eff` 消除 `+16.1%` seed 动量正偏（但固定 hits 后最终 KF 动量仅偏移 `-0.0335%`）；解析切线降低弦角偏置 `18–40×`。
4. **Trigger**：启用对应开关时。
5. **Exists in `master` / `!529`?**：仅 `92edaf0d`（`tuned` preset）。
6. **Affects**：`B_eff` 影响 Both；`UseLocalTangent` 主要在紧 `covPhi`（Rotated）下显著。
7. **Impact**：紧 `covPhi=1e-6` 下挽回低动量 charge-ID `+1.01% / +1.12% / +2.08%`；对高动量主效率影响微小。
8. **Evidence**：Stage 04-latest / Stage 10 / Stage 11。
9. **Test**：`CircleFitTrackSeedFixes_test`（`testUseLocalTangentForwardAndBackward`、`testSeedBFieldTesla`）。
10. **Fix**：完全剥离出 MR A，成对放入 **MR D**。
11. **MR class**：**MR D**。

### `TUNE-03` `[Tuning Choice]`：`IsolateCandidateSmoothing`（CKF2 多候选私有态 RTS 重平滑）
1. **Location**：`CKF2.{h,cxx}`（`92edaf0d`）。
2. **Issue**：ACTS `VectorMultiTrajectory` 同 seed 多候选共享上游 state slot，后一条候选的反向 RTS smoother 会覆写前一条候选在诊断 `states` 树中的逐层平滑态。
3. **Math/Physics**：仅影响 CKF 诊断树中的逐层 `smoothed` 态与少量 `rMax` 元数据，**不改变经 `KalmanFitterTool` 独立重拟合后的最终径迹动量与参数**。
4. **Trigger**：开启 `IsolateCandidateSmoothing = True` 且写出 CKF `states` 树。
5. **Exists in `master` / `!529`?**：仅 `92edaf0d`。
6. **Affects**：**Both**（仅诊断态）。
7. **Impact**：零最终重建物理改动；消除九层诊断图平滑态覆写假象。
8. **Evidence**：Stage 04 workbook + `CandidateIsolatedSmoothing_test.cxx`。
9. **Test**：`CandidateIsolatedSmoothing_test`。
10. **Fix**：剥离出 MR A，归入 **MR D**（或 **MR B3** 诊断增强）。
11. **MR class**：**MR D**。

### `TUNE-04` `[Tuning Choice]`：`initialVarianceInflation[4] = 1000`（拒绝历史旋转分支 `100,000`）
1. **Location**：`CKF2Config.py`（`master 43dc6000`、`!529 da076044`、`92edaf0d` 均为 `1000`）。
2. **Issue**：历史旋转分支（`!521` 等）曾将 `q/p` 膨胀因子放大至 `100,000`，导致 S1L2/S2L0 预测动量左尾发散。
3. **Math/Physics**：过度放大初始 $q/p$ 方差使前向滤波在首两站对单层散射过度敏感。
4. **Trigger**：若误将 `initialVarianceInflation[4]` 改为 `100,000`。
5. **Exists in `master` / `!529`?**：当前三者均已安全保持 `1000`。
6. **Affects**：**Both**。
7. **Impact**：保持 `1000` 避免 `36%` S1L2/S2L0 左尾发散。
8. **Evidence**：Stage 04-latest 消融实测。
9. **Test**：配置检查断言 `initial_variance_inflation == [100, 100, 100, 100, 1000]`。
10. **Fix**：保持现状（0 diff）。
11. **MR class**：**MR A（保持不变）**。

### `TUNE-05` `[Tuning / Architectural Choice]`：默认 `--rotateACTS` OFF、去膨胀与消融归因解耦
1. **Location**：`faser_reco.py`、`faser_ntuple_maker.py`、`FaserActsGeometryConfigFlags.py`、`CKF2Config.py`。
2. **Issue**：(a) 默认开启旋转或引入 `TrackingPreset` / `LegacyRotatedTrackInput` / `.json.gz` 会破坏生产稳定性并加重评审负担；(b) `92edaf0d` 将 `covPhi` 绑定于 `GeometryRotation`，导致默认旋转 vs 未旋转对比混杂“坐标旋转 + 先验变化 + 材料图变化”（Round 3 Finding #3）。
3. **Math/Physics**：软件架构与科学消融归因规范。
4. **Trigger**：所有 MR 评审与 Phase F 物理报告。
5. **Exists in `master` / `!529`?**：`!529` 已默认 OFF；消融混杂叙事存在于 `92edaf0d` 描述。
6. **Affects**：**Both**。
7. **Impact**：默认 OFF 保证 MR A 零生产风险（`B2 == B0` 零漂移门禁）；正交 8 臂验证（`B0..B7`）彻底解耦坐标旋转、先验、拟合器与调优各自的物理贡献。
8. **Evidence**：Andrea / Pawan `!523`/`!529` 评审记录 + Round 3 Finding #3。
9. **Test**：Phase F `B2` (`MR A` OFF) vs `B0` (`master`) 0 事例差异门禁；`B5` vs `B4`（同已修 Fitter + 同修 `covLoc0/1`）纯坐标旋转对照。
10. **Fix**：统一采用 `--rotateACTS`（默认 `False`）与 `TrackingGeometry.ActsGeometryRotation`；删除 `TrackingPreset`、`LegacyRotatedTrackInput` 与 `.json.gz`；在 MR 描述中严格区分各项独立消融。
11. **MR class**：**MR A 架构铁律**。
