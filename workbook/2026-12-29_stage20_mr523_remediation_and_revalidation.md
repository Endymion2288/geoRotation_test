# Stage 20：Calypso MR !523 独立审核闭环整改、深度自审修复与 Phase F-v2 全量复验报告

> [!NOTE]
> **后续更新指引（Stage 21 取代说明）**：本报告保留 2026-12-29–30 基线 `7118741` 的历史记录；针对第二轮独立审核 `R1`–`R10` 与 `§4` 的全部闭环整改、最终分支 SHA、13/13 构建（`288/288` CTest，含 `fullstack_v3` `27/27`）与严格 fail-closed **Phase F-v3（`303/303` 分片）**复验结果，请以 [2026-12-30_stage21_mr523_round2_remediation_and_revalidation.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/workbook/2026-12-30_stage21_mr523_round2_remediation_and_revalidation.md) 为准。
> 关键历史表述更正（行号按基线 `7118741` 原第 47/56/319 行，现第 51/60/323 行）：① `R3` 最小写入器安全守卫在 Stage 21 已正式前移至 Layer 1（`MR B0_v2` + `MR A_v2`，基线 `7118741` 原第 56 行／现第 60 行曾误归因于旧 `MR B0`）；② `R5` 在 Stage 21 已为 OFF 模式精确恢复 `master` 的 `Acts::VectorHelpers::perp(mom)`（更正基线 `7118741` 原第 47 行／现第 51 行）；③ `R10` 明确 `B8` 为 `MR D` 三项可选开关同时开启（更正基线 `7118741` 原第 319 行／现第 323 行），收窄 OFF 闭合口径（区分 3-st/overlay 起始运动学与 overlay 严格 `0.0` + 外推/POCA 机器精度一致 vs 4-st `R4` 有界护栏），并严格区分 `B7 vs B5` 与 `B7 vs B6` 显著性。

- **日期**：2026-12-29 – 2026-12-30
- **触发依据**：独立审核报告 [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md)（针对 Stage 19 提交 `3f8abb3` 提出 `Request changes`）及 4 份深度对抗式自审报告（[forensics_b4_off_drift.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/forensics_b4_off_drift.md)、[selfaudit_mra_mrc.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_mra_mrc.md)、[selfaudit_mrb_mrd.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_mrb_mrd.md)、[selfaudit_val_docs.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_val_docs.md)）
- **上游权威基线与历史只读备份（全部原样保留）**：
  - `official/master`：`43dc6000bddc02c05a5526e468edddfbd5855d93`
  - 上游 Draft `!529`（`geometryRotation-beforeXingMerge`）：`da076044d19beab5d42c056c2e353efb0aeaf0a4`（6 commits，已含 Pawan `!533`）
  - 远端已推送 `!523`：`841f0218..ebadaa49`（11 commits，`55` 文件，`+4,416 / -1,633`，含 `1` 个 `2.27 MB` 二进制）
  - 本地全量备份 `backup/original-mr523`：`dbe925de..92edaf0d`（26 commits，`104` 文件，`+19,862 / -2,892`，含 `1` 个 `2.27 MB` 二进制）
- **最终 8-MR 零冲突清洁分支栈（共享对象库 `/eos/home-x/xcheng/FASER/calypso/.git`，`0` 字节坏对象 = `0`，`0` 二进制文件）**：
  - **Layer 1（基底 `master` `43dc6000`）**：
    - **MR B0** (`review/prereq-cli-safety`)：`5420395eda416a479b501732b580c88f1b5e9292` (`5420395e`)
    - **MR A** (`review/geometry-rotation-core`)：`a44e6faab4edf9f804d0c827e045b2fb084724f6` (`a44e6faa`；精确保留 `!529` 前 6 个 commit，叠加 `C7` `6cea44b9`、`C8` `96f0ec50`、`C9` `7fae79ff`、`C10` `a44e6faa`)
    - **BASE_A** (`integration/base-a` = `5420395e` + `a44e6faa` 零冲突合流)：`0f6000ac9d7decde29997e96379c8ebba39de212` (`0f6000ac`)
  - **Layer 2 线性修复与可选特性栈（基底 `BASE_A` `0f6000ac`）**：
    - **MR B3** (`review/tracking-bugfix-writers`)：`5e9777c8d5a67e46bb847dbd6bfe12d9c047a5f7` (`5e9777c8`)
    - **MR B2** (`review/tracking-bugfix-seeding`，叠于 `B3`)：`6127061e7732337803a6911e8d7bc60ef9bda242` (`6127061e`)
    - **MR B1** / `validation/mra-plus-mrb` (`review/tracking-bugfix-fitter`，叠于 `B2`)：`d7e13ccae6e0cef3eb55f1f1e95a97f146fbe3af` (`d7e13cca`)
    - **MR D** (`review/optional-features`，叠于 `B1`)：`74a3e0300c9f463c00809af5cfb705f16e9e7780` (`D1` `1f814219` + `D2` `74a3e030`)
  - **Layer 2 正交材料映射与几何分支（基底 `BASE_A` `0f6000ac`，与 `B3..D` 及彼此均 `0` 冲突）**：
    - **MR C1** (`review/material-map-mapping`)：`cf4cf105c1de4fa01d136859df8249663af8d561` (`cf4cf105`)
    - **MR C2** (`review/material-map-geometry`)：`f7b2d67e0936f1ed934047764471ba8fee0d4a7a` (`f7b2d67e`)
- **软件环境**：`Athena,24.0.41`，ACTS `v32.0.2`，平台 `x86_64-el9-gcc13-opt`（GCC `13.1.0`），编译节点 `lxplus901.cern.ch`（AlmaLinux 9，28 cores，NVIDIA Tesla T4），分析环境 `LCG_107`
- **完整交付文档与零二进制补丁**：[mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit)、[mr523_audit/patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)
- **EOS 归档与结果根目录**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/`

---

## 一、阶段目标

本阶段面向独立审核报告 [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md) 的全部技术阻断项与方法学缺陷，同时主动开展覆盖全部代码分支、编译测试与验证脚本的深度对抗式自审，完成 **根因定位 → 架构整改 → 全新独立预审 → 9 套隔离重建与 CTest → 440 分片 Phase F-v2 复验** 完整闭环：

1. **彻底消除 MR A 默认 OFF 漂移并保障 100% 历史 `master` xAOD 兼容**：追查 `B4 vs B0` 在后向径迹、P3 暗光子前向及 POCA 顶点的精确数值根因，使纯 MR A 在 `ActsGeometryRotation = False` 下相对前驱达到逐位 `0.0` 零漂移，同时维持 `OFF ↔ ON` 双向跨帧 POCA 机器精度闭合。
2. **补齐跨几何材料覆盖与防崩溃护栏**：解决 `FASERNU-05` `3/12` 硅面缺材料、自审新发现的 `FASER-01` `-1200 mm` 错站材料碰撞与 `FASER-TB01` `SIGSEGV`，并在 MR C2 消除被动层重叠时严格保持 Station 0 `approach == 1` 原位坐标。
3. **完成 MR B1 单因素消融与全量安全/写入器/寻迹修复**：在 HTCondor 上以单因素开关拆解 `F2`–`F6` 在 OFF 与 ON 模式下的净效应，按实测数据冻结 MR B1 默认策略；根治 B0/B3/B2/B1/C1/C2/D 中全部崩溃、UB、ABI 兼容与 10 文件跨 MR 合并冲突。
4. **重建严格 fail-closed 的 Phase F-v2 验证流水线并全量复验**：修复验证与绘图脚本全部统计/对齐/日志/测试漏洞，补齐 `tests/test_mr523_audit_validation.py`（`16/16 PASS`），在 HTCondor 完成 **Phase F-v2 Part 1（`192/192` 分片）** 与 **Phase F-v2 Part 2（`248/248` 分片）**，含 `fwd` / `bwd` / 4-st `merge`、`25/25` 双向带有效 POCA 往返闭合、`CKF2` 互斥 refit 闭环计数与精确双侧 McNemar 检验。
5. **透明更新全套文档与历史记录**：为 Stage 19 报告添加顶部取代说明，撰写 Stage 20 整改闭环报告，并确保仓库内 `01`–`10` 交付文档与 14 项补丁全部与最终 SHA 和实测数据逐值一致。

---

## 二、工作内容

### 2.1 `independent_review.md` 逐项闭环矩阵（§1.1–§1.3, §2.1–§2.4, §3.1–§3.5, §4–§6 全覆盖）

| 审核条目 | 审核发现摘要 | 精确根因 | 实施修复（目标 MR / 提交 / 关键文件） | 最终实证验证 |
| --- | --- | --- | --- | --- |
| **§1.1** | `B4 vs B0` OFF 模式未过门禁（前向 P3 `29/11,941`、后向 3-st `4,562/4,590`、4-st `3,205/3,214`、POCA `5,676/5,676` 漂移）；汇总忽略 `bwd_` 且失败仍返回 `0` | 旧 MR A 在 `R = I` 仍无条件经 `CurvilinearUVT` 旋转 $2\times 2$ 局域块（引发后向 $\pm 20\text{ mrad}$ 晶圆协方差跳变、前向极点 `5.79e-13` ULP 放大及 POCA `loc0` 反转），且 `shouldEnableLoopProtection` 改动 OFF 物理 | **MR A** (`a44e6faa`) 实施 **Option II**：`CurvilinearCovarianceTransforms.h` 改为 `localPreserving{ActsToGeoModel,GeoModelToActs}Covariance` + `R == I` 恒等短路；`CreateTrkTrackTool.cxx` / `KalmanFitterTool.cxx` / `FaserActsExtrapolationTool.cxx` 对 `!isRotated` 精确逐位直通。`aggregate_and_plot.py` 默认开启 `--strict-gates` 并覆盖 `fwd` / `bwd` / `merge` / `POCA` / `real_data` / `overlay` | 单事件回放 `0.000e+00`；Part 2 **`B4_vs_B0_prereq` 100% FASERNU-04（含 3-st/4-st `fwd`+`bwd`+`merge`、P3 `fwd`+`bwd`+POCA、`P4`、`P5`、`015849`）全部 `max_dp = 0.0, max_dx = 0.0, g/l = 0/0`**；`strict_gates.passed = True` (`0` violations) |
| **§1.2** | `FASERNU-05` 在旧 MR A 上仅 `3/12` 硅面挂载材料，Stations 1–3 (`vol=26/28/30`) 真空且零告警 | `TransformingJsonMaterialDecorator` 仅按精确 GID 匹配；8 个被动 `sen=1` 碰撞使 `m_decoratedSurfaceCount = 11 >= 9` 吞掉旧告警 | **MR A** (`a44e6faa`) 实施 **Option 2B-Slim**：`TransformingJsonMaterialDecorator.h` 加入 `|z_map - z_srf| <= 5.0 mm` 校验与唯一居中 `approach==1` z-fallback；`FaserActsTrackingGeometrySvc.cxx` 强制逐站审计全部 `numStations * 3` 硅面，缺失即 `ATH_MSG_FATAL` | [material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)：`mra_v2` & `mrc2_geometry` 在 `FASERNU-04` `12/12`、`FASERNU-05` **`12/12`**、`FASER-01` **`9/9`**（`OFF == ON`, `raw_X0 == lookup_X0`）；`FaserActsGeometryMultiEpochMaterial_test` PASS |
| **§1.3** | MR B1 (`A1`) 默认配置导致 OFF 模式 P4 overlay `-2.287 pp`、P3 有效 POCA `-11.30 pp`，多项修改耦合无法归因 | `F2`（将双重 `100×` 对角膨胀改为单次 `10×` 全矩阵）在未旋转极点奇异系中收紧了早期参考面先验，导致未旋转双径迹/低 $p$ POCA 损失；与安全修复、`F3`–`F6` 耦合 | 安全修复（`Measurement.h` 值持有）与 CLI/防崩溃拆分；在 `validation/b1-ablation` (`bd4ed9cd`) 上实施 16 臂单因素消融；**MR B1** (`d7e13cca`) 按实测冻结策略：`F5`（`UseStationIdForIFT`）与 `F6`（`UsePreUpdateInnovationChi2`）常开，**`F2`/`F4b`/`F3` 仅在 `ActsGeometryRotation = True` 自动启用** | Part 1 (`192/192` 分片) 实证：`OFF_onlyF2` 单独造成 P4 `-2.280 pp` (`p=0.0`)、P3 POCA `-250` (`-12.50 pp`)、`dtx` `0.609→0.761 mrad`；而 `ON_FullB1` 零回落并提升 4-st eff (`+1.15 pp`)、P4 (`+0.293 pp`, `p=5.26e-14`) 与 P3 POCA (`+14`)；Part 2 `B6` OFF 全面消除回归（P4 `91.651%` vs `B0` `91.613%`） |
| **§2.1** | Fiducial 效率分子包含非 fiducial 匹配并截断至 `100%`；`extract_shard.py` 用输出序号推断 `source_entry` 且全局展平截断错位分支；16 位 CRC/entry 碰撞；数据集计数笔误 | `aggregate_and_plot.py:213–238` 未做键交集；`extract_shard.py:113,146` 错误假设输出行号即输入 entry 并对变长分支 `ak.flatten(a[:,:])[:n_trk]`；手抄数据集描述 | `aggregate_and_plot.py` 改为精确 `intersect1d` 交集计算（无 `min` 截断），单列 `nonfid`、`dup`、`fake`、`sec`，升级为完整 64-bit `(file_id, entry, barcode)` 结构化键；`extract_shard.py` 禁止截断错位分支（计入 `branch_length_mismatches`）并以 `(runNumber, lumiBlock, eventID)` 键控筛选后实数据；同步修正全部文档数据集事实 | `tests/test_mr523_audit_validation.py` 在归档 B0 上复现并锁死真实效率（3-st `93.29%`、4-st `90.18%`、P3 `75.96%`），捕捉错位 `Track_nMeasurements` 不再静默移位；全量文档已修正 `110038`（2 文件×2 切片）、`100116/100117`（`2D_fluka`）及实数据（`500/500/500` 请求事例） |
| **§2.2** | `parse_reco_log` 缺失日志返 `0` 且正则完全漏报 `LastTest.log` 真实 refit/overlap；缺 `CKF2` 互斥 refit 计数与 4-st `merge` 端到端测试；`DoOverflowFilter` 崩溃；仓库根目录运行 `aggregate_and_plot.py` `ModuleNotFoundError` | 正则匹配了未截断类名 `"KalmanFitterTool"`/`"LayerArrayCreator"`；`worker_phase_f.sh` 删光日志；`faser_ntuple_maker.py:408` 传已移除参数；未将 `scripts/mr523_audit` 加入 `sys.path` | **MR B0** (`5420395e`) 在 `CKF2.cxx` 输出 5 项互斥 refit 闭合计数并修复 `DoOverflowFilter` 与 4-st `merge` CLI；`phase_f_config.py` / `worker_phase_f.sh` 重写精确正则、持久化 `log_summary.json` 并端到端运行 `fwd`+`bwd`+`merge`；`aggregate_and_plot.py` 修复仓库根导入并按原生 CLI / 包装器分列计数 | `tests/test_mr523_audit_validation.py` 用真实 `LastTest.log` 验证 `35` refit / `47` overlap 零漏报及缺日志 fail-closed；Part 2 `248/248` 分片 `any_log_missing = False`、`0` refit 闭合失败、`B0_prereq`/`B4`/`B5`/`B6`/`B7`/`B8` 全部 `0/0/0` 原生 CLI 失败，4-st `merge` 完整验收 |
| **§2.3** | `test_ntuple_frame_roundtrip.py` 在 `0` 个双轨顶点上空过；Phase F roundtrip 漏查掩码/POCA/协方差；`PointOfClosestApproachSearchTool` SPD 校验漏检 `[[1,2],[2,1]]` 且舍弃非对角项 | 测试输入无 2-track 事例且未断言 `n_valid_poca >= 1`；`extract_shard.py` `np.nanmax` 忽略 NaN 掩码差；旧检查只判 `covXX>0 && covYY>0` | **MR A** (`a44e6faa`) 新增带真实 2-track 有效 POCA 顶点与材料图的 `NtupleFrameRoundtripPOCA_test`（双向校验 `n_valid_poca >= 1`、顶点坐标/$\chi^2$/双径迹动量/外推非哨兵），并在 `CurvilinearCovarianceTransforms.h` 新增 `isPositiveDefinite2x2`（`det > 0`），同时在头文件与文档中诚实标注历史 POCA 沿用对角加权近似；`extract_shard.py` 升级严格双向 roundtrip 校验 | `NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest` PASS；Part 2 **`25/25`** 双向跨帧 roundtrip 全部 PASS（含 `B4`–`B8` 在 `110038_f00_s0/s1` 共 `713`–`768` 个有效 POCA 顶点、`0` 掩码失配、`max|dExtrap| <= 1.39e-12 mm`、`max|dvtx| <= 1.78e-13 mm`、`max|dchi2| <= 9.10e-12`） |
| **§2.4** | 将 `B7 vs B6` 误称为纯旋转、将 `B3 vs B7` 误标为 MR D 增量；`covPhi` 混用膨胀前后值、`sigma_loc0/1` 误写 `10/1 mm`；4-st `>= 1 TeV` `B7 vs B5` 错号 `4/0` (`p=0.125`) 统计强度夸大 | `aggregate_and_plot.py` 静态标签不准确；`B3` 实为旧 `!523` (`92edaf0d`) 而非 MR D；未对所有配对输出精确双侧 McNemar p 值 | Part 2 直接运行真实 **MR D** (`74a3e030`) 作为 `B8` 臂；修正所有比较标签（`B7 vs B6` 标为旋转 + ON 模式先验/默认项）；精确区分膨胀前后数值（`covPhi`: OFF `0.1089` vs ON `8.41e-6 rad²` @ `scale=100`；`sigma_loc0/1`: `9.0/0.19` vs `0.19/9.0 mm`）；全量输出去重后精确双侧 McNemar p 值，撤回无统计显著性的倍数断言 | `numbers_digest.txt` 与全部报告逐项核对：`B7 vs B5` 4-st `>= 1 TeV` `qmis` `4/0` (`p=0.125`) 明确标为提示性趋势而非 `p < 0.05` 确认增益；显著增益仅用于 `p < 0.001` 项（如 `B7 vs B6` 4-st `>=1T` `14/0` `p=1.22e-4`、`B7 vs B5` P4 `+368` `p=2.49e-17`） |
| **§3.1** | 参考面与协方差：`CreateTrkTrackTool` 前/后向 `fittedParams` 位置不同、`KalmanFitterTool` 前移 `-10 mm` 与 `CurvilinearCovarianceTransforms` 在 `R=I` 的数值扰动 | [forensics_b4_off_drift.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/forensics_b4_off_drift.md) 逐态回放证实：前向与后向 CKF 寻迹 100% 逐位一致，全部漂移来自 `CreateTrkTrackTool`/`KalmanFitterTool`/`POCA` 的无条件 `CurvilinearUVT` 变换 | **MR A** Option II 保持局域 $2\times 2$ 块不变并对 `!isRotated` 精确旁路；**MR B1** 在旋转态启用精确 6×6 输运与原生 `fit(TrackProxy)` 彻底消除 `-10 mm` 未输运偏置 | 逐态诊断 + Part 2 `B4_vs_B0_prereq` 证实 `0.0` OFF 漂移，同时 `B5`/`B7` ON 态双向跨帧闭合至 `<= 4.26e-13 mm` |
| **§3.2** | `IFaserActsExtrapolationTool` 在已有虚方法前插入纯虚方法且保持 `(1,0)`；`IFaserActsTrackingGeometrySvc` 新增纯虚方法未升版本 | 破坏 vtable 槽位 ABI 兼容 | **Option 4C/4B**（**MR A** `a44e6faa`）：`propagateToGeoModelPlane/Z` 改为**非虚 `inline` 门面方法**（vtable 零变化，保持 `v1.0`）；`IFaserActsTrackingGeometrySvc` 升级 `v1.1` 并在末尾槽追加带默认实现的 `virtual bool geometryRotation() const { return false; }` | 全量调用方盘点 + `mra_v2` `12/12` 及全部下游分支重建编译 100% PASS |
| **§3.3** | 独立分支诊断崩溃：`RootSeedWriteTool` 实数据 `simData` 空解引用、无效 `SiHit`；`RootTrajectorySummaryWriterTool` 跳过外推失败导致向量失步；B3 仍漏守卫 `cluster` 空指针 | 诊断写入器缺少空指针检查与分支锁步填充 | **MR B0** (`5420395e`) 在基底先修关键崩溃；**MR B3** (`5e9777c8`) 全面引入 `extractStateSourceLinkInfo`、`hasValidMeasurementPayload`、`safeClusterAt` 与全分支锁步哨兵填充 | `mrb_writers_v2` `17/17` CTests PASS（含新增 `RootSummaryAndSeedWriter_test`、`RootAlignmentDerivatives_test`、`RootTrajectoryStatesWriter_test`） |
| **§3.4** | B2 `CKF2.cxx` 中 `unsigned nSeed = 0` 写入 `nSeed - 1 == UINT_MAX`；`CircleFitTrackSeedTool` 在剔除无效种子前用 `seeds.size() < 2` 决定降站回退 | 继承自 `master` 的无符号下溢与校验顺序错误 | **MR B2** (`6127061e`) 改写为 `seedNumber(track) = static_cast<unsigned int>(iseed)`；仅对 `cand.isValid` 种子计入有效数后再执行 4→3→2→1 站回退，并补充多种子/首种子失败/全高站无效单测 | `mrb_seeding_v2` `18/18` CTests PASS（`CircleFitTrackSeedFixes_test` 全覆盖） |
| **§3.5** | 可合入性：旧 MR A 与 B1/B2/B3 存在 10 个文件冲突 + B1/B2 CMake 冲突；Stage 19 临时集成基于 Phase G 修改前旧提交，未覆盖终版验证 | 平行分支修改同一批 `FaserActsKalmanFilter` 文件且未按清晰分层堆叠；Phase G 修改后未重跑 Condor | 重组为 **3 层 8-MR 零冲突 DAG**（Layer 1 `MR B0` + `MR A` → `BASE_A`；Layer 2 线性栈 `B3 → B2 → B1 → D` + 正交 `C1`、`C2`）；所有构建与 Condor 均以 `build_manifest.json` 锁死最终 SHA 全量重跑 | [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)：**`11/11` 两两 + `1/1` 全栈 = `0` 冲突**；全部 14 项补丁通过纯净 `/tmp` `git apply --check --whitespace=error`；9/9 构建与 `440/440` Condor 分片均绑定最终 SHA |
| **§4–§6** | 建议合入顺序（先验收脚本→独立 CLI/安全→MR A 零漂移+材料→单因素 B1→拆 C1/C2→可选 D）、单事件重放与反例证据核验 | 对应上述全链路缺陷与验收缺口 | 严格按 §4 建议顺序落地整改；单事件重放（`100047:e39`、`110051_f02:e573`、`110038_f00:e1`）与 `outliers.csv` 反例均用于回归验收，并固化入 `tests/test_mr523_audit_validation.py` | 见第三节 3.1–3.4 完整数据、16/16 仓库回归单测与 440/440 分片结果 |

---

### 2.2 超越 `independent_review.md` 的 40+ 项深度自审与实测新发现汇总表

在独立审核之外，4 轮只读对抗自审（`selfaudit_mra_mrc.md` 26 项新发现、`selfaudit_mrb_mrd.md` 22 项新发现、`selfaudit_val_docs.md` 25 项新发现、`forensics_b4_off_drift.md` 跨读崩塌证明）及 Phase F-v2 现场执行共额外发现并根治 **40+ 项高价值真实缺陷**，按模块汇总如下：

| 类别 | 发现编号与来源 | 严重度 | 实际缺陷与量化影响 | 根治方案与验证归属 |
| --- | --- | :-: | --- | --- |
| **旧 xAOD 跨读崩塌** | `forensics_b4_off_drift` | **BLOCKER** | 旧 MR A 改存 `CurvilinearUVT`（`loc0 ≈ -y_F`），与 `master` 原始晶圆协方差（`loc0 ≈ +y_F`）反号；跨版本读取（`B0 → 旧MRA` 或 `旧MRA → B0`）致 `110038_f00:e1` POCA 跳至 `z=+200 mm, chi2=0.004–0.0056`（**`10,000×` $\chi^2$ 崩塌**） | **MR A** (`a44e6faa`) **Option II**：保持表面局域 $2\times 2$ 块不变，新旧 xAOD 与 OFF/ON 读回 100% 互通（`B0→MRA(OFF)` `0.000e+00`，`B0→MRA(ON)` `|dvx|=1.78e-15 mm`） |
| **跨几何材料与崩溃** | `M-1`, `M-3`, `M-6` (`selfaudit_mra_mrc`) | **BLOCKER** | `FASER-01`（3 站）`vol={23,25,27}` 按 GID 查表致 Station 1 真空且 Station 2/3 **错套 `-1200 mm` 上游站材料**且零告警；`FASER-TB01` (`numStations=1`) 触发 `0x20` 空指针 **`SIGSEGV`**；`MaterialSource="COOL"` 或非 `.json` 路径静默变真空 | **MR A** (`a44e6faa`) **Option 2B-Slim**（`|z_map - z_srf| <= 5 mm` 校验 + 唯一 z-fallback + 强制逐站 `ATH_MSG_FATAL` + 非 `.json` 拦截）+ **MR B0** (`5420395e`) 无条件 `numStations ∈ {3,4}` 守卫；`material_v2.csv` 实测 `FASER-01 9/9`、`FASER-TB01` 干净返回 `FAILURE`（`0 SIGSEGV`） |
| **4-st `merge` CLI 双重失效** | `C-1` (`selfaudit_mra_mrc`，更正审核 §2.2) | **BLOCKER** | `faser_ntuple_maker.py:372–383` 既传错属性名（`CKFTrackCollectionWithoutIFT` 而非 `TrackCollectionForward/Backward`），又根本未把 `**merge_kwargs` 传给 `MergeTrackCfg()`，导致 `master` 4-st `merge` 退化读错容器 | **MR B0** (`5420395e`) 修正属性名并透传 `**merge_kwargs`；Part 2 `B0_prereq vs B0` 实测 4-st `merge` $\sigma$ `0.0921→0.0661`、错号 **`2.76%→1.03%`**（净改善 **`81 vs 25`**, `p = 4.48×10⁻⁸`；`>=1 TeV` `54 vs 7`, `p = 4.32×10⁻¹⁰`） |
| **ACTS `v32` PDG 表失效 & 暗光子/核子** | `B3-6` (`selfaudit_mrb_mrd` + 实测) | **BLOCKER** | CVMFS ACTS `v32.0.2` 编译产物中 `Acts::findParticleData()` 恒返 `std::nullopt`；原 `TruthPDGHelpers.h` 对未列中性粒子（含暗光子 `PDG=32`、`443`、`5122`）返回带电 `muon()` 且对核碎片（`d/t/α/C12/W184`）与重味重子返回 `q = 0` | **MR B3** (`5e9777c8`) 改用 `Acts::findMass` + Athena `TruthUtils/HepMCHelpers.h` `MC::charge3` 与 `Acts::AnyCharge`，对 `PDG=32` 等中性粒子正确返回 `geantino()`；`TruthPDGHelpers_test` 全覆盖 PASS |
| **MR B3 Writer 崩溃与 UB 群** | `B3-1`, `B3-2`, `B3-3`, `B3-4`, `B3-5`, `B3-7`, `B3-8`, `W-1`..`W-6`, `AB-1` | **BLOCKER / MAJOR** | `SummaryWriter` `identifierMap->at(id)` 在 `--noIFT` 4-st MC 抛 `std::out_of_range`；`SeedWriter` `clusters[i]` 堆越界、`m_t_p`/`m_t_pT` 漏清空；`production_vertex()` 空解引用；`float NaN → int` 写 `INT_MIN` UB；`numeric_limits<int>::quiet_NaN() == 0`；未守卫 `effectiveProjector/Calibrated`；`StatesWriter` `siHitMap.count()` 恒 `0/1` 及 `truthQOP` `1000×` 单位错；`RootAlignmentDerivativesWriterTool` `|deri_x_x - 1| <= 2` 丢弃 180° 翻转模块；旋转系 `pT`/`eta` 绕 `z_A` 错算（`eta ≈ 0`）；未初始化 `TFile*/TTree*` | **MR B3** (`5e9777c8`) + **MR B0** (`5420395e`) 逐项根治：改用 `find()`、`safeClusterAt`、`tryConvertTruthChargeToInt`、`-1` 哨兵、`hasValidMeasurementPayload`、对称 `|deri_x_x| <= 3.0`、`beamAxisPt/Eta`（旋转回 GeoModel）、`siHitMap->second.size()`、`MeV⁻¹→GeV⁻¹`、`nullptr` 初始化与条件 `isMC` `ReadHandleKey`；`mrb_writers_v2` `17/17` CTests PASS |
| **MR B2 寻迹修复 & 现场捕获 `<= 12` 嵌合幽灵回归** | `B2-2`, `B2-3`, `B2-4`, `B2-C1`, `B2-C2` + **Part 2 现场因果发现** | **BLOCKER / MAJOR** | (1) `CircleFitTrackSeedTool.cxx:266–269` 内层 `trackParameters()` 循环误嵌套于 `trackStateOnSurfaces()` 致 `$O(N^2)$` 6–24× 复制与空解引用；`CKF2` `nSeed-1 == UINT_MAX`；`SelectRDOAlg`/`OverlayRDOAlg` 残余空指针。<br>(2) **Part 2 现场重大发现**：曾将 `master` `p.nMeasurements <= 12` 改为 `< 12`，实测在 `P4` 上引发 `5.9×` 双站 `6+6=12` 嵌合幽灵径迹暴增（从两条真轨各偷 1 站 6 hit，与每条真轨共享 `<= 6` hit 绕过 `> 6` 去重门），令 `B6` `small |ΔY₀| < 2 mm` 从 `85.67%` 骤降至 `73.04%`、全局 `P4` 降至 `89.130%`，`B7` `lt2` 降至 `85.93%`！实测 `MinNumberMeasurements=13`（即 `<= 12`）在 `10004X_b00` 前 1,500 事例将 `lt==2` 从 `1,349` 精确恢复至 `1,384`（`== B4`）、`lt>=3` 从 `50` 降至 `6`（`== B4`） | **MR B2** (`6127061e`) 修复 `$O(N^2)$`、`iseed`、空指针与有效种子后置回退，并恢复 **`<= minSecondaryMeasurements`**（默认 `12`，接线属性替换硬编码，同时无条件保留 `allTracks.front()` 兼容 2-st/Pilot Data）；重跑 `w2_b2fix` 实证 **`B6` P4 `89.130% → 91.651%` (`lt2 73.04% → 85.68%`)、`B7` P4 `92.579% → 92.860%` (`lt2 85.93% → 88.87%`)**，`18/18` CTests PASS |
| **MR B1 Fitter 内存/符号/离群污染** | `B1-1`, `B1-2`, `B1-6`, `H-1` (`selfaudit_mrb_mrd`, `selfaudit_mra_mrc`) | **MAJOR** | 独立 `master` 下 `CurvilinearUVT` 反转 `loc0` 符号（`B1-1`）；钳位 `origin` 未同步平移 `inputVector`（`B1-2`）；`getUnbiasedResidualImpl` 将 $\chi^2$ 离群点混入无偏残差（`B1-6`）；3 处 `getMeasurementsFromTrack` 先解引用 `clusterOnTrack->prepRawData()` 再判空并 `std::move` 后使用 `sourceLink`（`H-1`） | **MR B1** (`d7e13cca`) 堆叠于 `BASE_A` 改用 `localPreservingGeoModelToActsCovariance`、平移/校验 `inputVector`、在无偏残差模式按显式排除条件过滤并消除先解引用后判空及 use-after-move；`19/19` CTests PASS |
| **MR C1 映射管道与 ACTS v32 JSON 规范化** | `M-4`, `M-7`, `M-8`, `M-9`, `M-11` (`selfaudit_mra_mrc`) | **BLOCKER / MAJOR** | ACTS `v32.0.2` `Transform3JsonConverter::toJson` 默认列主序写出且对恒等旋转写出 `"rotation": null`；`FaserActsMaterialJsonWriterTool` 未接线 `TrackingGeometryTool`；`FaserActsMaterialMapping_jobOptions.py` 导入不存在的 `ActsMaterialStepConverterToolCfg` 且 3 份配置拼错 `processnonmaterial`；`FaserActsMaterialTrackWriterSvc` 后台线程无锁调 `TTree::Fill()` UB 且未转 GeoModel 坐标系；映射起点落于世界边界 `±4000.0 mm` | **MR C1** (`cf4cf105`) 抽提 `MaterialMapJsonNormalization.h` 同时规范化 `Surfaces` 与 `Volumes` 的列主序矩阵及 `"rotation": null` 恒等矩阵，完整接线配置与属性名，加 `ROOT::EnableThreadSafety()` 与同步写锁、转回 GeoModel 运动学并内缩起点至世界体内；`16/16` CTests PASS |
| **MR C2 St0 `+5 mm` 位移与双释放** | `M-5`, `M-10` (`selfaudit_mra_mrc`) | **MAJOR** | 简单将 `IFTLayerEnvelopeMarginMm` 从 `2 → 7 mm` 会把承载高达 `196.8 X₀`（测点 `17.98 X₀`）的 Station 0 `approach==1` 物理材料面整体下游平移 `+5.0 mm`（违反 `FASERNU-04` OFF 稳定）；`CuboidVolumeBuilder` 浅拷贝原始 `GenericApproachDescriptor*` 在二次调用时触发双重释放 | **MR C2** (`f7b2d67e`) 采用 **4-approach-surface `GenericApproachDescriptor`** 兼顾 `±7 mm` 对齐包络（0 层重叠）与精确保持 Station 0 `approach==1` 于 **`-1883.11 / -1851.61 / -1820.11 mm`**（`material_v2.csv` `max|dz| = 0.000e+00 mm`），并改为 `std::shared_ptr<const Acts::Surface>` 消除双释放；`13/13` CTests PASS |
| **MR D2 平滑非 SPD 静默提交** | `D2-1`, `D1-1`, `D1-2` (`selfaudit_mrb_mrd`) | **MAJOR / MINOR** | RTS 平滑减法产生的有限负对角/非 SPD 协方差可绕过 `allFinite()` 提交；`circleLocalTangentAtZ` 极端斜率可令有效种子失效；未旋转请求 `anisotropicRotatedCovPhi` 静默忽略 | **MR D** (`74a3e030`: `D1` `1f814219`, `D2` `74a3e030`) 在 `CandidateSmoothingHelpers.h` 加入 `Eigen::LDLT` 严格 SPD 校验与原子回滚，并补齐 `D1-1`/`D1-2` 守卫；`20/20` CTests PASS |
| **验证框架、单测与文档缺陷群** | `N-01`–`N-25` (`selfaudit_val_docs`) | **BLOCKER / MAJOR** | `qmis_hi` 遮蔽致 36/36 条目全局上限被 `>=1T` 覆盖；`extract_shard.py` 错位 `trk_nmeas`（B0 `100116` 101/877 出现 `nmeas < nlayers`）；`rmax_bins` 静默丢弃 `23.7%–24.3%` 径迹；`NtupleFrameRoundtrip_test` 在真空运行；`FaserActsFrameTransforms_test` 用各向同性 `(d,d,d)` 磁场与零梯度；`build_one_baseline.sh:199` 无条件 `exit 0`；`10_REPRODUCIBILITY.md` CLI 参数错；`06` 虚构 CTest 名；`fig06` 硬编码虚假标题；未编译包缺 `geometryRotation` 守卫（`A-2`） | 全面重写 `phase_f_config.py` / `extract_shard.py` / `worker_phase_f.sh` / `aggregate_and_plot.py` / `build_one_baseline.sh`；新增 `>=95 mm` 溢出箱、动态图表标题、去重指标、各向异性磁场与非零梯度 $R G R^\top$ 单元测试、9 个未适配工具 `ATH_MSG_FATAL` 守卫及 **`tests/test_mr523_audit_validation.py`（`16/16 PASS`）** |

---

### 2.3 最终 8-MR 零冲突 DAG 拓扑、精确 Diffstat 与 14 项零二进制补丁

```mermaid
flowchart LR
    M["official/master (43dc6000)"] --> B0["MR B0: prereq-cli-safety (5420395e)"]
    M --> P529["Draft !529 (da076044, 6 commits)"]
    P529 --> MRA["MR A: geometry-rotation-core (a44e6faa, +C7..C10)"]
    B0 --> BASEA["BASE_A: integration/base-a (0f6000ac, 0 conflicts)"]
    MRA --> BASEA
    BASEA --> B3["MR B3: writers (5e9777c8)"]
    B3 --> B2["MR B2: seeding (6127061e)"]
    B2 --> B1["MR B1: fitter / mra-plus-mrb (d7e13cca)"]
    B1 --> MRD["MR D: optional-features (74a3e030: D1 1f814219 + D2 74a3e030)"]
    BASEA --> C1["MR C1: material-map-mapping (cf4cf105)"]
    BASEA --> C2["MR C2: material-map-geometry (f7b2d67e)"]
```

全部 diffstat 直接由 `git rev-list --count` 与 `git diff --numstat` 算得（详见 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)）：

| 分支 / 范围 | 精确 Git 范围 | Commits | Files | Insertions (`+`) | Deletions (`-`) | 相对本地 `!523` (`+19,862`) | 二进制 |
| --- | --- | :-: | :-: | --: | --: | --: | :-: |
| 原远端 `!523`（只读基线） | `841f0218..ebadaa49` | 11 | 55 | `+4,416` | `-1,633` | `-77.8%` | 1 (`2.27 MB`) |
| 原本地 `!523`（`backup/original-mr523`） | `dbe925de..92edaf0d` | 26 | 104 | `+19,862` | `-2,892` | `0.0%` | 1 (`2.27 MB`) |
| 上游 Draft `!529`（基底 `43dc6000`） | `43dc6000..da076044` | 6 | 33 | `+1,012` | `-393` | `-94.9%` | 0 |
| **MR B0** (`review/prereq-cli-safety`) | `43dc6000..5420395e` | 1 | 11 | `+348` | `-75` | **`-98.2%`** | **0** |
| **MR A** (`review/geometry-rotation-core`) | `43dc6000..a44e6faa` | 10 | 62 | `+3,870` | `-802` | **`-80.5%`** | **0** |
| ↳ MR A (`C7..C10`) vs `!529` | `da076044..a44e6faa` | 4 | 51 | `+3,276` | `-827` | **`-83.5%`** | **0** |
| ↳ MR A 仅生产代码 (`C7..C9`) vs `!529` | `da076044..7fae79ff` | 3 | 42 | `+1,797` | `-787` | **`-91.0%`** | **0** |
| **BASE_A** (`integration/base-a` = `B0`+`A`) | `43dc6000..0f6000ac` | 12 | 67 | `+4,216` | `-876` | **`-78.8%`** | **0** |
| **MR B3** (`review/tracking-bugfix-writers`) | `0f6000ac..5e9777c8` | 1 | 21 | `+3,441` | `-1,792` | `-82.7%` | **0** |
| **MR B2** (`review/tracking-bugfix-seeding`) | `5e9777c8..6127061e` | 1 | 10 | `+1,493` | `-445` | `-92.5%` | **0** |
| **MR B1** (`review/tracking-bugfix-fitter`) | `6127061e..d7e13cca` | 1 | 14 | `+1,893` | `-189` | `-90.5%` | **0** |
| ↳ **MR B 合并栈** (`B3→B2→B1` on `BASE_A`) | `0f6000ac..d7e13cca` | 3 | 39 | `+6,827` | `-2,426` | **`-65.6%`** | **0** |
| **MR C1** (`review/material-map-mapping`) | `0f6000ac..cf4cf105` | 1 | 21 | `+1,796` | `-350` | **`-91.0%`** | **0** |
| **MR C2** (`review/material-map-geometry`) | `0f6000ac..f7b2d67e` | 1 | 8 | `+425` | `-78` | **`-97.9%`** | **0** |
| **MR D** (`review/optional-features`, `D1`+`D2`) | `d7e13cca..74a3e030` | 2 | 11 | `+771` | `-10` | **`-96.1%`** | **0** |

**零冲突 `git merge-tree --write-tree` 矩阵（`11/11` 两两 + `1/1` 全栈 = `0` 冲突）**（完整输出见 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)）：

| 合并对 | Commit A | Commit B | Merge Base | 冲突数 | Merged Tree SHA |
| --- | :-: | :-: | :-: | :-: | :-: |
| `B0 × !529` / `B0 × A` | `5420395e` | `da076044` / `a44e6faa` | `43dc6000` | **0 / 0** | `79e831fce3be` / `dd277dd6e8f9` |
| `C1 × C2` | `cf4cf105` | `f7b2d67e` | `0f6000ac` | **0** | `e55fe6a82130` |
| `B3 × C1` / `B3 × C2` | `5e9777c8` | `cf4cf105` / `f7b2d67e` | `0f6000ac` | **0 / 0** | `a55b85486351` / `beabb929209c` |
| `B2 × C1` / `B2 × C2` | `6127061e` | `cf4cf105` / `f7b2d67e` | `0f6000ac` | **0 / 0** | `4f0be56639f0` / `68583f7183c2` |
| `B1 × C1` / `B1 × C2` | `d7e13cca` | `cf4cf105` / `f7b2d67e` | `0f6000ac` | **0 / 0** | `f17f0dce995e` / `ffb5cbe898af` |
| `D × C1` / `D × C2` | `74a3e030` | `cf4cf105` / `f7b2d67e` | `0f6000ac` | **0 / 0** | `2cd0f498e622` / `0e3a548af2ec` |
| **FULL_STACK**: `(B0+A+B3+B2+B1+D) × (C1+C2)` | `74a3e030` | `e55fe6a82130` | `0f6000ac` | **0** | **`b97ed863f6a5`** |

全部 14 项导出补丁（10 份单文件 `.patch` + 4 组 `git format-patch` 序列）归档于 [mr523_audit/patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)，全部旧补丁已清空，14/14 在纯净 `/tmp` `git archive` 上通过 `git apply --check --whitespace=error`（所有新增提交 `0` 空白告警、`0` 二进制）。

---

## 三、详细数据

### 3.1 全线 9 套整改 Overlay + 2 套基线构建、唯一 CTest 矩阵与仓库回归单测

所有构建均在 `lxplus901.cern.ch`（Athena `24.0.41`, `x86_64-el9-gcc13-opt`, `-j16`）完成，安装前缀写入 `build_manifest.json` 并在纯净 `env -i` 子壳检验 `0` 处 `/tmp` 路径泄漏与 `0` `not found` 动态库。下表按构建单独列出各自真实 CTest 数（不做跨构建重复累加，无虚构测试名）：

| 构建目录 | 分支 | 精确 Commit SHA | 构建类型 | `verify_rc` | CTest 结果（唯一计数） | CTest 耗时 | 状态 |
| --- | --- | :-: | --- | :-: | :-: | --: | :-: |
| `b0_master_43dc6000` (`B0`) | `official/master` | `43dc6000` | Full Release | `0` | **`41/41 PASS`** | `444 s` | `ok` |
| `b1_mr529_da076044` (`B1`) | Draft `!529` | `da076044` | Full Release | `0` | **`42/42 PASS`** | `459 s` | `ok` |
| **`mrb0_prereq`** (`B0_prereq`) | `review/prereq-cli-safety` | `5420395e` | Overlay | `0` | **`7/7 PASS`** | `248 s` | `ok` |
| **`mra_v2`** | `review/geometry-rotation-core` | `a44e6faa` | Overlay | `0` | **`12/12 PASS`** | `405 s` | `ok` |
| **`base_a`** (`B4`/`B5`) | `integration/base-a` | `0f6000ac` | Overlay | `0` | **`13/13 PASS`** | `436 s` | `ok` |
| **`mrb_writers_v2`** | `review/tracking-bugfix-writers` | `5e9777c8` | Overlay | `0` | **`17/17 PASS`** | `462 s` | `ok` |
| **`mrb_seeding_v2`** | `review/tracking-bugfix-seeding` | `6127061e` | Overlay | `0` | **`18/18 PASS`** | `578 s` | `ok` |
| **`mra_plus_mrb_v2`** (`B6`/`B7`) | `validation/mra-plus-mrb` (`MR B1`) | `d7e13cca` | Overlay | `0` | **`19/19 PASS`** | `582 s` | `ok` |
| **`mrd_v2`** (`B8`) | `review/optional-features` (`MR D`) | `74a3e030` | Overlay | `0` | **`20/20 PASS`** | `576 s` | `ok` |
| **`mrc1_mapping`** | `review/material-map-mapping` | `cf4cf105` | Overlay | `0` | **`16/16 PASS`** | `430 s` | `ok` |
| **`mrc2_geometry`** | `review/material-map-geometry` | `f7b2d67e` | Overlay | `0` | **`13/13 PASS`** | `415 s` | `ok` |

**本仓库验证脚本与反例回归单测（`16/16 PASS`）**：

```bash
cd /eos/home-x/xcheng/FASER/geoRotation_test
python3 -m unittest discover -s tests -p "test_mr523_audit_validation.py" -v
# Ran 16 tests in 61.857s — OK (覆盖 fiducial 交集、qmis_hi 遮蔽、trk_nmeas 错位拦截、
# 归档 B4_vs_B0 严格门禁失败、真实 LastTest.log 与缺失日志、CKF2 refit 闭合、空 POCA/NaN roundtrip、
# Part 1/Part 2 干跑与 fail-closed 开关、RFC 8259 无 NaN JSON、动态 fig06 绘图)
```

### 3.2 Option II 单事件 2×2+1 复放与 `material_v2.csv` 多纪元原生查表审计

1. **Option II 单事件复放验证（对应 `independent_review.md` §5 全部反例 + `110038_f00:e1` 跨读崩塌证伪）**：
   - `100047` entry `39`（3-st backward，$\mu^-$）：`mra_v2` OFF vs `b0_master` OFF — **`0.000e+00`**（完全逐位恢复 `q = -1, p₀ = 85.4320 GeV`，彻底消除原 `q = +1, p₀ = 98.3985 GeV` 错号）。
   - `110051_f02` entry `573`（3-st forward，$A' \to e^+e^-$）：`mra_v2` OFF vs `b0_master` OFF — **`0.000e+00`**（完全逐位一致）。
   - `110038_f00` entry `1`（3-st forward 双径迹 POCA，`t_prodVtx_z = -434.61 mm`）2×2+1 跨版本读取实测：
     - `B0(OFF) → MRA(OFF)` 与 `MRA(OFF) → B0(OFF)`：POCA 坐标与 $\chi^2$ 差均为 **`0.000e+00`**（彻底根治整改前 `z = +200 mm, chi2 = 0.004–0.0056` 的 `10,000×` 崩塌）；
     - `B0(OFF) → MRA(ON)`：跨帧读取历史 `master` xAOD，`max|Δvtx_x| = 1.78×10⁻¹⁵ mm`，`|Δchi2| = 7.11×10⁻¹⁵`；
     - `MRA(ON) → MRA(OFF)` vs `MRA(ON) → MRA(ON)`：`max|Δvtx_x| = 1.24×10⁻¹⁴ mm`。
2. **实时原生多纪元材料查表审计**（[material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)，`132` 行实测，加载实际 `libFaserActsGeometry.so` + `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json`，测试点 GeoModel `(17.23, -12.34) mm`，`bin_01 = "34,54"`）：

| 构建 | `FASERNU-04` (OFF / ON) | `FASERNU-05` (OFF / ON) | `FASER-01` (OFF / ON) | Station 0 `approach == 1` $z_F$ [mm] | 抽点 `raw_X0 == lookup_X0` (`St0 lay=6` / `St1 lay=2` / 其余) | `FASER-TB01` (`numStations=1`) |
| --- | :-: | :-: | :-: | --- | --- | --- |
| **`mra_v2`** (`a44e6faa`) | `12/12` / `12/12` | **`12/12` / `12/12`** *(旧 `3/12`)* | **`9/9` / `9/9`** *(旧 `-1200 mm` 错站)* | `-1883.11 / -1851.61 / -1820.11` | `17.9823` / `0.0261599` / `0.00608566 X₀` (`max\|ΔX₀\|=0`) | `base_a` / `mrb0_prereq` `5/5` 干净 `StatusCode::FAILURE` (`0 SIGSEGV`) |
| **`mrc2_geometry`** (`f7b2d67e`) | `12/12` / `12/12` (`0` 重叠) | `12/12` / `12/12` (`0` 重叠) | `9/9` / `9/9` (`0` 重叠) | **`-1883.11 / -1851.61 / -1820.11`** (`max\|Δz\|=0.000e+00 mm`) | 同上（`OFF == ON`, `max\|ΔX₀\|=0`） | 干净 `StatusCode::FAILURE` (`0 SIGSEGV`) |

### 3.3 Phase F-v2 Part 1（`192/192` 分片，`strict_gates PASS`）：16 臂单因素 MR B1 消融

- **执行与 Schedd 记录**（[schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/schedd_manifest.md)）：冻结单因素消融构建 `builds/b1_ablation/install`（`bd4ed9cd`，`verify_rc = 0`），经 5/5 本地烟测后于 `2026-12-29T19:55:09Z` 提交至 `bigbird15.cern.ch`（Cluster **`17177198`**，`microcentury`，`16 臂 × 12 分片 = 192` 作业，AFS `540 KB` `phase_f_v2_part1`）。全部 `192/192` 分片 `status = 'ok'`，`strict_gates = {'passed': True, 'n_violations': 0}`。
- **因子定义**：`F2` = `FullMatrixSeedInflation`（消除双重对角 `100×` 改为单次 `10×` 全矩阵）、`F3` = `SwapSeedCovLoc01`（`sigma_loc0/1`: `9.0 / 0.19 mm → 0.19 / 9.0 mm`）、`F4a`/`F4b` = `RefitTransportMode=1/2`（6×6 输运 / 原生 `fit(TrackProxy)`）、`F5` = `UseStationIdForIFT`（`station == 0`）、`F6` = `UsePreUpdateInnovationChi2`（预更新创新 $\chi^2 > 10000$）。

| 消融臂 | `ERROR` / `WARNING` | 3-st $\sigma$ / $\sigma(\Delta t_x)$ [mrad] / `qm1T` | 4-st `fid eff` / $\sigma$ | P3 `fid eff` / `left<0.5` / `POCA` | P4 `c2R` (`N=110,875`) / `<2 mm` | 对照配对 P4 净差（`imp/deg/net`, 双侧 McNemar $p$） |
| --- | --: | --- | --- | --- | --- | --- |
| **`OFF_Base`** | `1,471 / 25,055` | `0.0959` / `0.609` / `6.38%` | `89.35%` / `0.0641` | `75.68%` / `40.0%` / `1,424` | `91.613%` / `85.67%` | 基线（`OFF`） |
| **`OFF_onlyF2`** | `1,468 / 25,055` | `0.0722` / **`0.761`** / `2.66%` | `89.78%` / `0.0511` | `75.53%` / `29.9%` / **`1,174`** | **`89.333%`** / **`81.94%`** | vs `OFF_Base`: `59 / 2,587 / -2,528` (**`p = 0.0`**, 唯一主因!) |
| `OFF_onlyF3` | `1,332 / 24,973` | `0.0938` / `0.638` / `8.99%` | `89.78%` / `0.0649` | `75.84%` / `43.2%` / `1,409` | `91.717%` / `86.76%` | vs `OFF_Base`: `1,593 / 1,478 / +115` (`p = 0.0397`) |
| `OFF_onlyF4a` | `1,474 / 25,056` | `0.0971` / `0.620` / `6.38%` | `89.35%` / `0.0644` | `75.71%` / `40.0%` / `1,426` | `91.603%` / `85.62%` | vs `OFF_Base`: `29 / 40 / -11` (`p = 0.228`) |
| `OFF_onlyF4b` | `1,471 / 24,067` | `0.0971` / `0.620` / `6.38%` | `89.35%` / `0.0644` | `75.71%` / `40.0%` / `1,426` | `91.603%` / `85.62%` | vs `OFF_Base`: `29 / 40 / -11` (`p = 0.228`) |
| `OFF_onlyF6` | `1,468 / 25,053` | `0.0959` / `0.609` / `6.38%` | `89.35%` / `0.0641` | `75.68%` / `40.0%` / `1,424` | `91.613%` / `85.67%` | vs `OFF_Base`: `0 / 0 / 0` (`p = 1.0`) |
| **`OFF_noF2`** | `1,330 / 23,992` | `0.0933` / `0.643` / `9.52%` | `89.21%` / `0.0661` | `75.81%` / `43.2%` / `1,398` | **`91.703%`** / **`86.74%`** | vs `OFF_FullB1`: **`2,803 / 162 / +2,641`** (`p = 0.0`) |
| `OFF_noF3` | `1,468 / 24,066` | `0.0739` / `0.758` / `2.66%` | `90.22%` / `0.0512` | `75.48%` / `30.6%` / `1,176` | `89.358%` / `81.98%` | vs `OFF_FullB1`: `2,462 / 2,421 / +41` (`p = 0.567`) |
| `OFF_noF4` | `1,330 / 24,975` | `0.0760` / `0.774` / `3.17%` | `90.22%` / `0.0526` | `75.27%` / `31.4%` / `1,198` | `89.321%` / `82.31%` | vs `OFF_FullB1`: `120 / 120 / 0` (`p = 1.0`) |
| `OFF_noF6` | `1,330 / 23,990` | `0.0768` / `0.790` / `3.17%` | `90.36%` / `0.0503` | `75.25%` / `31.3%` / `1,195` | `89.310%` / `82.17%` | vs `OFF_FullB1`: `0 / 12 / -12` (`p = 4.88e-4`) |
| `OFF_FullB1` | `1,330 / 23,991` | `0.0768` / `0.790` / `3.17%` | `90.36%` / `0.0503` | `75.22%` / `31.3%` / `1,195` | `89.321%` / `82.23%` | vs `OFF_Base`: `1,352 / 3,893 / -2,541` (`p = 4.91e-281`) |
| **`ON_Base`** | `1,642 / 25,148` | `0.0691` / `0.600` / `0.53%` | `93.53%` / `0.0482` | `77.83%` / `12.7%` / `1,516` | `92.528%` / `86.92%` | 基线（`ON`） |
| `ON_onlyF2` | `1,642 / 25,148` | `0.0698` / `0.617` / `0.53%` | **`94.82%`** / `0.0458` | `77.83%` / `12.6%` / `1,518` | `92.530%` / `86.91%` | vs `ON_Base`: `6 / 3 / +3` (`p = 0.508`，4-st `+12/-0`) |
| `ON_onlyF3` | `1,326 / 24,965` | `0.0683` / `0.612` / `0.53%` | `93.38%` / `0.0478` | `77.83%` / `12.4%` / `1,529` | **`92.818%`** / **`88.83%`** | vs `ON_Base`: **`1,092 / 770 / +322`** (`p = 8.83e-14`) |
| `ON_noF3` | `1,642 / 24,180` | `0.0690` / `0.615` / `0.53%` | `94.82%` / `0.0464` | `77.83%` / `12.6%` / `1,518` | `92.530%` / `86.91%` | vs `ON_FullB1`: `769 / 1,091 / -322` (`p = 8.56e-14`) |
| **`ON_FullB1`** | **`1,326 / 24,010`** | **`0.0684`** / `0.618` / `0.53%` | **`94.68%`** / **`0.0457`** | **`77.85%`** / **`12.1%`** / **`1,530`** | **`92.821%`** / **`88.83%`** | vs `ON_Base`: **`1,094 / 769 / +325`** (**`p = 5.26e-14`**) |

**单因素归因结论（直接否定 Stage 19 将 OFF 回落全归因于 `covLoc0/1` 的旧假设）**：在未旋转极点奇异系（`OFF`）中，**`F2`（单次全矩阵膨胀）是造成 P4 `-2.280 pp`、P3 POCA `-250`（`-12.50 pp`）与 $\sigma(\Delta t_x)$ `0.609→0.761 mrad` 回落的唯一主因**，而 `F3`（`covLoc0/1` 修正）在 OFF 下反而小幅提升 P4（`+115`, `p=0.0397`）；在旋转赤道系（`ON`）中，`F2` 零惩罚且将 4-st 效率推升 `+1.29 pp`（`+12/-0`），`F3` 显著提升 P4（`+322`, `<2 mm` `86.92%→88.83%`, `p=8.83e-14`）并削减 `ERROR` `1,642→1,326`，`F4b` 削减 `WARNING` `25,148→24,180`。据此 **MR B1** (`d7e13cca`) 冻结为旋转门控默认开启 `F2`/`F3`/`F4b`、常开 `F5`/`F6`。

多页汇报图集：[phase_f_v2_part1/report/figures/phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/phase_f_validation_report.pdf)；CSV 位于 [phase_f_v2_part1/report/bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/bin_counts)。

![Part 1 Single-Factor B1 Ablation: Dark Photons Resolution, Left Tail, Charge Mis-ID and POCA](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

*图 1（Part 1）：16 臂单因素 MR B1 消融 — Dark Photons 核心分辨、左尾、电荷误判与有效 POCA 顶点对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf)）。*

![Part 1 Single-Factor B1 Ablation: 2-Track Overlay Efficiency](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig04_overlay_crater_comparison.png)

*图 2（Part 1）：16 臂单因素 MR B1 消融 — 2-Track Diagonal Overlay 全局与 16 mm Crater 效率对比（清晰锁定 `OFF_onlyF2` 为唯一回落项，`ON_onlyF3`/`ON_FullB1` 显著增益；[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig04_overlay_crater_comparison.pdf)）。*

![Part 1 Single-Factor B1 Ablation: Angular Resolution and Radial Performance](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/png/fig05_angular_and_radial_performance.png)

*图 3（Part 1）：16 臂单因素 MR B1 消融 — 角度分辨与含 `>= 95 mm` 全范围 $r_{\max}$ 动量分辨（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/pdf/fig05_angular_and_radial_performance.pdf)）。*

---

### 3.4 Phase F-v2 Part 2（`248/248` 分片，`strict_gates PASS`，`0` 违规）：8 臂全量物理与回归复验

#### 3.4.1 HTCondor 波次调度与执行命令

全部波次在提交前实时查询 EL9 `bigbird` schedds 负载（完整日志见 [schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/schedd_manifest.md)，AFS 提交目录 `~/condor/geoRotation_test/mr523_audit/phase_f_v2_part2/` 总计 `961 KB`，与 `phase_f_v2_part1` `540 KB` 合计 `phase_f_v2` = **`1.5 MB`**；含历史 `phase_f_v1` `988 KB` 在内 `~/condor/geoRotation_test/mr523_audit/` 总计 **`2.5 MB`**）：
- **Wave 1 (`B0`, `B0_prereq`, `B1`, `B4`, `B5`，`155` 作业)**：经 4/4 本地烟测后提交至 `bigbird28.cern.ch`（Cluster **`9972724`** `longlunch` 110 作业 + **`9972725`** `microcentury` 45 作业）；唯一超时分片 `B5_p4_ov_10004X_b00` 调整为 `longlunch` 提交至 `bigbird17.cern.ch`（Cluster **`10035857`** `w1_retry` 1 作业），Wave 1 **`155/155 ok`**。
- **Wave 2 重跑 (`w2_b2fix`：`B6`, `B7`, `B8` 经 `MR B2` `<= 12` 嵌合幽灵修复与全栈 rebase 后刷新为 `d7e13cca`/`74a3e030`，`93` 作业)**：提交至 `bigbird15.cern.ch`（Cluster **`17177655`** `longlunch` 72 作业 + **`17177656`** `microcentury` 21 作业），Wave 2 **`93/93 ok`**。
- **总计**：**`248/248 ok`**，`0` 失败、`0` Held、`0` 缺失日志（`any_log_missing = False`）、`0` refit 闭合失败、`0` 重复事件键。

```bash
cd /eos/home-x/xcheng/FASER/geoRotation_test
python3 analysis/mr523_audit/aggregate_and_plot.py \
  --suite v2_part2 --run-id phase_f_v2_part2 \
  --out-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report \
  --strict-gates
# 退出码 0；strict_gates = {"passed": true, "n_violations": 0, "violations": []}
```

#### 3.4.2 8 臂完整物理指标、互斥 Refit 闭合、原生 CLI 与日志总量

全部数值直接取自冻结 [numbers_digest.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/numbers_digest.txt) 与 [phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/phase_f_summary.json)（FASER 坐标系，去重匹配真值 `purity >= 0.70`，`fid` 为精确交集效率，`110038` = 2 文件×2 切片，`100116/100117` = `2D_fluka`，实数据 `015849`/`020012`/`022404` 各请求 `500` 事例，强子 `P5` `100130`+`200006` = `400` 事例）：

| Arm | 3-st μ (`10k`) `fwd` / `bwd`<br>`fid` \| $\sigma$ \| `qm` (`qm1T`) | 4-st μ (`4k`) `fwd` / `bwd` / `merge`<br>`fid` \| $\sigma$ \| `qm` (`qm1T`) | Dark Photons `P3` (`8k`) `fwd` / `bwd`<br>`fid` \| $\sigma$ \| `left<0.5` \| `qm` (`qm1T`) \| `POCA` | `P4` Overlay (`110,875`)<br>Global / Crater / `<2 mm` | `P5` 实数据 (`500` req)<br>`015849(f/m)` \| `020012` \| `022404` | 原生 CLI 失败 (`reco/ntup/b1`) \| `CKF2` refit (`succ / not_att / fail`) \| 日志 (`ERR / WARN / ovlp`) |
| :-: | --- | --- | --- | --- | --- | --- |
| **`B0`** (`master` `43dc6000` OFF) | `f`: `93.29%` \| `0.0932` \| `2.99%` (`7.41%`)<br>`b`: `95.59%` \| `0.0910` \| `3.46%` (`8.08%`) | `f`: `90.18%` \| `0.0659` \| `1.32%` (`2.33%`)<br>`b`: `94.48%` \| `0.0687` \| `1.86%` (`2.09%`)<br>`m`: `96.45%` \| `0.0921` \| `2.76%` (`6.42%`) | `f`: `75.96%` \| `0.4188` \| `39.47%` \| `10.66%` (`17.67%`) \| `5,717`<br>`b`: `71.00%` \| `0.4295` \| `36.82%` \| `13.32%` (`20.73%`) \| `5,261` | `91.613%` / `92.68%` / `85.67%` | `69/82` \| `50` \| `48` | `27/3/0` \| `N/A` (`fb=4,657`) \| `6,530 / 86,384 / 155` |
| **`B0_prereq`** (`MR B0` `5420395e` OFF) | `f`: `93.29%` \| `0.0932` \| `2.99%` (`7.41%`)<br>`b`: `95.59%` \| `0.0910` \| `3.46%` (`8.08%`) | `f`: `90.18%` \| `0.0659` \| `1.32%` (`2.33%`)<br>`b`: `94.48%` \| `0.0687` \| `1.86%` (`2.09%`)<br>**`m`: `95.88%` \| `0.0661` \| `1.03%` (`1.15%`)** | `f`: `75.96%` \| `0.4188` \| `39.47%` \| `10.66%` (`17.67%`) \| `5,717`<br>`b`: `71.00%` \| `0.4295` \| `36.82%` \| `13.32%` (`20.73%`) \| `5,261` | `91.613%` / `92.68%` / `85.67%` | `69/77` \| `50` \| `48` | **`0/0/0`** \| `279,600 / 4,656 / 1` (`0` 闭合错) \| `6,533 / 86,388 / 155` |
| **`B1`** (`!529` `da076044` ON) | `f`: `93.73%` \| `0.1908` \| `4.33%` (`13.02%`)<br>`b`: `95.24%` \| `0.1983` \| `3.99%` (`11.59%`) | `f`: `92.36%` \| `0.0594` \| `0.92%` (`2.22%`)<br>`b`: `90.18%` \| `0.0633` \| `0.72%` (`1.05%`)<br>`m`: `96.31%` \| `0.2032` \| `4.96%` (`14.02%`) | `f`: `75.86%` \| `0.4426` \| `32.96%` \| `13.19%` (`19.80%`) \| **`86`**<br>`b`: `67.81%` \| `0.4392` \| `28.40%` \| `12.25%` (`18.44%`) \| **`100`** | **`0.000%` / `0.00%` / `0.00%`** | `71/81` \| `52` \| `47` | `27/3/27` \| `N/A` (`fb=5,063`) \| `307,936 / 88,278 / 155` |
| **`B4`** (`BASE_A` `0f6000ac` OFF) | `f`: `93.29%` \| `0.0932` \| `2.99%` (`7.41%`)<br>`b`: `95.59%` \| `0.0910` \| `3.46%` (`8.08%`) | `f`: `90.18%` \| `0.0659` \| `1.32%` (`2.33%`)<br>`b`: `94.48%` \| `0.0687` \| `1.86%` (`2.09%`)<br>`m`: `95.88%` \| `0.0661` \| `1.03%` (`1.15%`) | `f`: `75.96%` \| `0.4188` \| `39.47%` \| `10.66%` (`17.67%`) \| `5,717`<br>`b`: `71.00%` \| `0.4295` \| `36.82%` \| `13.32%` (`20.73%`) \| `5,261` | `91.613%` / `92.68%` / `85.67%` | `69/77` \| **`56`** \| **`57`** | **`0/0/0`** \| `279,621 / 4,634 / 1` (`0` 闭合错) \| `6,560 / 87,706 / 155` |
| **`B5`** (`BASE_A` `0f6000ac` ON) | `f`: `94.14%` \| `0.0674` \| `0.99%` (`1.99%`)<br>`b`: `95.96%` \| `0.0665` \| `1.12%` (`2.23%`) | `f`: `94.65%` \| `0.0439` \| `0.37%` (`0.81%`)<br>`b`: `94.65%` \| `0.0423` \| `0.50%` (`0.92%`)<br>`m`: `95.99%` \| `0.0433` \| `0.30%` (`0.46%`) | `f`: `77.64%` \| `0.1762` \| `11.88%` \| `3.06%` (`4.61%`) \| `6,067`<br>`b`: `72.00%` \| `0.1671` \| `12.04%` \| `2.95%` (`4.35%`) \| `5,479` | `92.528%` / `93.55%` / `86.92%` | `74/78` \| `57` \| `56` | **`0/0/0`** \| `278,494 / 4,502 / 0` (`0` 闭合错) \| `7,342 / 87,988 / 155` |
| **`B6`** (`MR A+B` `d7e13cca` OFF) | `f`: `93.36%` \| `0.0934` \| `3.01%` (`7.49%`)<br>`b`: `95.67%` \| `0.0914` \| `3.47%` (`8.13%`) | `f`: `90.22%` \| `0.0659` \| `1.29%` (`2.20%`)<br>`b`: `94.51%` \| `0.0686` \| `1.95%` (`2.19%`)<br>`m`: `95.92%` \| `0.0659` \| `1.09%` (`1.26%`) | `f`: `75.85%` \| `0.4183` \| `39.34%` \| `10.58%` (`17.56%`) \| `5,712`<br>`b`: `70.95%` \| `0.4298` \| `36.76%` \| `13.33%` (`20.78%`) \| `5,259` | **`91.651%`** / **`92.74%`** / **`85.68%`** | `69/77` \| `56` \| `57` | **`0/0/0`** \| `279,745 / 4,533 / 1` (`0` 闭合错) \| `6,564 / 79,320 / 155` |
| **`B7`** (**`MR A+B` `d7e13cca` ON**) | `f`: `94.19%` \| `0.0669` \| `0.92%` (`1.69%`)<br>`b`: `95.67%` \| `0.0664` \| `0.99%` (`1.89%`) | `f`: `95.39%` \| `0.0438` \| `0.31%` (`0.35%`)<br>`b`: `95.32%` \| `0.0435` \| `0.34%` (`0.69%`)<br>**`m`: `96.69%` \| `0.0437` \| `0.18%` (`0.34%`)** | `f`: `77.63%` \| **`0.1723`** \| **`11.29%`** \| **`2.92%`** (`4.57%`) \| `6,129`<br>`b`: `72.25%` \| **`0.1641`** \| **`11.21%`** \| **`2.84%`** (`4.34%`) \| `5,464` | **`92.860%`** / **`93.75%`** / **`88.87%`** | `74/77` \| `58` \| `56` | **`0/0/0`** \| `279,153 / 4,402 / 0` (`0` 闭合错) \| **`5,968 / 74,455 / 155`** |
| **`B8`** (`MR D` `74a3e030` ON) | `f`: `94.32%` \| `0.0674` \| `0.93%` (`1.60%`)<br>`b`: `96.10%` \| `0.0664` \| `0.88%` (`1.79%`) | `f`: `95.64%` \| `0.0440` \| `0.40%` (`0.58%`)<br>`b`: `95.64%` \| `0.0431` \| `0.28%` (`0.46%`)<br>`m`: `96.80%` \| `0.0436` \| `0.21%` (`0.34%`) | `f`: `77.67%` \| `0.1739` \| `11.51%` \| `3.00%` (`4.68%`) \| `6,137`<br>`b`: `72.58%` \| `0.1646` \| `11.45%` \| `2.88%` (`4.46%`) \| `5,531` | **`92.979%`** / `93.68%` / **`89.86%`** | `75/78` \| `58` \| `56` | **`0/0/0`** \| `279,693 / 4,156 / 0` (`0` 闭合错) \| **`5,924 / 74,188 / 155`** |

- **`P5` 强子 MC 回归（`100130` $K_S$ + `200006` GENIE = `400` 事例，`8` fiducial 真值，仅作崩溃与 POCA 回归，不作动量分辨声明）**：`B0`/`B0_prereq`/`B4`/`B6` 前向 `28` 径迹（`1/8` fiducial、`16` 次级、POCA=`5`）、后向 `59`–`65` 径迹（`4/8` fiducial、POCA=`10`）；`B5`/`B7`/`B8` 前向 `26`–`27` 径迹（POCA=`4`–`5`）、后向 `53`–`56` 径迹（POCA=`10`），`0` 崩溃。
- **`25/25` 双向跨帧 Roundtrip 闭合（`B4`/`B6`: `reco_off → ntup off vs on`；`B5`/`B7`/`B8`: `reco_on → ntup on vs off`，每臂 5 个分片 = `110038_f00_s0`, `110038_f00_s1`, `015849`, `020012`, `022404`）**：**`25/25 PASS`**，`0` 掩码失配、`0.0` 运动学/电荷/$\chi^2$ 差：
  - `B4`/`B6`（OFF 产出）：`max|ΔExtrap| <= 1.39×10⁻¹² mm`，`110038` 有效共同 POCA 顶点 `719 / 713`（`B4`）与 `716 / 715`（`B6`），`max|Δvtx_x| <= 1.49×10⁻¹³ mm`，`max|Δvtx_y| <= 2.84×10⁻¹⁴ mm`，`max|Δvtx_z| = 0.0 mm`，`max|Δchi2| <= 3.14×10⁻¹²`。
  - `B5`/`B7`/`B8`（ON 产出）：`max|ΔExtrap| <= 4.55×10⁻¹³ mm`，`110038` 有效共同 POCA 顶点 `752/750`（`B5`）、`762/768`（`B7`）、`766/761`（`B8`），`max|Δvtx_x| <= 1.78×10⁻¹³ mm`，`max|Δvtx_y| <= 4.26×10⁻¹⁴ mm`，`max|Δvtx_z| = 0.0 mm`，`max|Δchi2| <= 9.10×10⁻¹²`（实测最大 `9.094947×10⁻¹²` 位于 `B7` `110038_f00_s0`）。

#### 3.4.3 零漂移门禁三层精确拆解（`0` 违规，每一处非零差异均有独立因果隔离）

| 配对 | 严格 `0.0` 零漂移通过范围（`g/l = 0/0, max_dp = 0.0, max_dx = 0.0, POCA drift = 0`） | 已文档化且独立归因的预期增益项 |
| --- | --- | --- |
| **`B0_prereq_vs_B0`**（MR B0 vs `master`） | 全部 9 组非 merge 样本：**3-st `fwd`/`bwd`、4-st `fwd`/`bwd`、P3 `fwd`/`bwd`、P5 强子 `fwd`/`bwd`、`P4` overlay (`110,875`)、`015849 fwd` (`69/69`)、`FASERNU-05` (`97/97`)** 全部 `zd = True` (`0.0`) | 仅 `mc_4st_muons_merge` 与 `015849 merge`：源于 **MR B0 `C-1`** 修复 `faser_ntuple_maker.py:372–383` 失效 `merge` CLI，4-st `merge` 错号净改善 **`81 vs 25` (`p = 4.48×10⁻⁸`)**、`>=1 TeV` **`54 vs 7` (`p = 4.32×10⁻¹⁰`)** |
| **`B4_vs_B0_prereq`**（纯 MR A OFF vs MR B0） | **100% 全部 `FASERNU-04` 样本**：3-st `fwd`/`bwd`、4-st `fwd`/`bwd`/`merge` (`3,309` 逐位 `0.0`)、P3 `fwd`/`bwd`+POCA (`5,717` & `5,261` 零漂移)、P5 强子 `fwd`/`bwd`、`P4` overlay (`110,875`) 及 **`015849 fwd+merge` (`69` & `77`)** 全部 `zd = True` (**`0.0`**) | 仅 `real_data_fasernu05`（`020012`/`022404`）：源于 **MR A Option 2B-Slim** 恢复 `FASERNU-05` 缺失的 9/12 硅面材料（`3/12 → 12/12`），实数据重建净增 `+16` 事例（`only_t = 17, only_r = 1`，`97 → 113`，`96` 共同；径迹 `98 → 113`，净增 `+15` 径迹） |
| **`B4_vs_B0`**（`BASE_A` OFF vs `master`） | 3-st `fwd`/`bwd`、4-st `fwd`/`bwd`、P3 `fwd`/`bwd`+POCA、P5 强子 `fwd`/`bwd`、`P4` overlay (`110,875`)、`015849 fwd` 全部 `zd = True` (`0.0`) | 恰好为上述两项之和：`MR B0 C-1`（4-st `merge`）+ `MR A Option 2B-Slim`（`FASERNU-05`），`0` 未解释漂移 |

#### 3.4.4 精确两两配对与双侧 McNemar 显著性检验表

| 配对（精确物理含义） | 3-st μ `fwd` (`g/l` \| `qm1T imp/deg, p`) | 4-st μ `fwd` (`g/l` \| `qm1T imp/deg, p`) | 4-st μ `merge` (`g/l` \| `qm imp/deg, p`) | P3 Dark Photons `fwd` (`g/l` \| `qm imp/deg, p`) | P4 Overlay (`imp/deg/net`, McNemar $p$) |
| --- | --- | --- | --- | --- | --- |
| **`B5 vs B1`**（MR A ON 修复 Draft `!529` ON） | `+100/-38` \| **`226/2` (`p=1.21e-64`)** | `+113/-39` \| **`14/2` (`p=4.18e-3`)** | `+52/-64` \| **`161/6` (`p=3.05e-40`)** | `+721/-444` \| **`1,245/132` (`p=2.01e-227`)** | **`102,590 / 0 / +102,590`** (`p = 0.0`) |
| **`B6 vs B0`**（MR A+B OFF vs `master` OFF） | `+9/-0` \| `0/1` (`p=1.0`) | `+3/-1` \| `1/0` (`p=1.0`) | `+55/-70` \| **`81/25` (`p=4.48e-8`)** | `+39/-55` \| `32/23` (`p=0.281`) | **`51 / 9 / +42`** (`p = 3.09e-8`) |
| **`B7 vs B6`**（MR A+B **旋转 + ON 先验/默认项** vs OFF） | `+104/-44` \| **`127/8` (`p=1.08e-28`)** | `+180/-29` \| **`14/0` (`p=1.22e-4`)** | `+37/-26` \| **`26/1` (`p=4.17e-7`)** | `+1,227/-955` \| **`940/166` (`p=1.22e-131`)** | **`2,078 / 738 / +1,340`** (`p = 3.13e-146`) |
| **`B7 vs B5`**（旋转态下 MR B 净增益） | `+26/-11` \| `13/5` (`p=0.096`) | `+45/-6` \| `4/0` (`p=0.125`, 提示性) | `+36/-8` \| `3/0` (`p=0.250`) | `+290/-302` \| `70/51` (`p=0.101`) | **`1,129 / 761 / +368`** (**`p = 2.49e-17`**) |
| **`B8 vs B7`**（真实 **MR D `74a3e030`** ON 增量） | `+33/-13` \| `2/0` (`p=0.500`) | `+26/-12` \| `0/1` (`p=1.0`) | `+15/-11` \| `0/0` (`p=1.0`) | `+151/-145` \| `10/16` (`p=0.327`) | **`327 / 194 / +133`** (`p = 6.11e-9`) |

*(注：`B7 vs B6` 同步改变坐标旋转与 ON 模式先验：`covPhi` 在 `scale = 100` 下由 OFF `0.1089 rad²` 变为 ON `8.41×10⁻⁶ rad²`，`sigma_loc0/1` 由 `9.0 / 0.19 mm` 变为 `0.19 / 9.0 mm` 并启用 `F2`/`F4b`，因此明确不称作“纯坐标旋转”。`B7 vs B5` 4-st `>= 1 TeV` 错号 `4/0` (`p = 0.125`) 与 3-st `13/5` (`p = 0.096`) 属提示性改善趋势，未达 `p < 0.05`；而 `B7 vs B5` P4 `+368` (`p = 2.49×10⁻¹⁷`) 与 `ERROR` 削减 `7,342 → 5,968`（`-18.7%`）、`WARNING` 削减 `87,988 → 74,455`（`-15.4%`）具备极高统计与工程确定性。)*

#### 3.4.5 嵌入式 Phase F-v2 Part 2 全部 6 张英文主图（全部 `6/6` 目视核验 PASS）

多页汇报图集：[phase_f_v2_part2/final_report/figures/phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/phase_f_validation_report.pdf)；逐图 PDF 位于 [figures/pdf/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf)；全部分箱与配对 CSV 位于 [bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/bin_counts)。

![Part 2: 3-Station MC24 Muons Momentum Resolution and Charge Mis-ID](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig01_muon_3st_momentum_and_qmis.png)

*图 4（Part 2）：3-Station MC24 μ子（`10,000` 事例/臂）去重核心动量分辨与电荷误判率（含真实 Wilson 95% CI）8 臂对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf)）。*

![Part 2: 4-Station MC24 Muons Momentum Resolution and Charge Mis-ID](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig02_muon_4st_momentum_and_qmis.png)

*图 5（Part 2）：4-Station (+IFT) MC24 μ子（`4,000` 事例/臂）动量分辨与电荷误判率 8 臂对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf)）。*

![Part 2: 3-Station Dark Photons Resolution, Left Tail, Charge Mis-ID and POCA](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

*图 6（Part 2）：3-Station Dark Photons（`8,000` 事例/臂）核心 $\sigma$/`IQR68`、材料左尾、全动量 vs `>= 1 TeV` 电荷误判（Wilson 95% CI）及有效 POCA 顶点与真实交集 fiducial 效率（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf)）。*

![Part 2: 2-Track Diagonal Overlay Efficiency and 16 mm Crater](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig04_overlay_crater_comparison.png)

*图 7（Part 2）：2-Track Diagonal Overlay（`110,875` 事例/臂）全局、16 mm Crater、`< 2 mm` 与平台区效率 8 臂对比（`MR B2 <= 12` 修复后 `B6` `91.651%` 零回归、`B7` `92.860%`、`B8` `92.979%`；[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig04_overlay_crater_comparison.pdf)）。*

![Part 2: Angular Resolution and Radial Performance](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig05_angular_and_radial_performance.png)

*图 8（Part 2）：3-Station / 4-Station 角度分辨与含 `>= 95 mm` 全范围溢出箱的径向 $r_{\max}$ 动量分辨 8 臂对比（[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig05_angular_and_radial_performance.pdf)）。*

![Part 2: Event-by-Event Track Churn and Real-Data Cross-Frame Validation](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/png/fig06_event_by_event_and_realdata.png)

*图 9（Part 2）：逐事件正负径迹增减（堆叠展示 `+gained / -lost` 与净值，无隐藏换手）及 2024/2025/2026 实数据回归与 `25/25` 双向跨帧闭合（`max|ΔExtrap| = 1.39e-12 mm`；[PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/pdf/fig06_event_by_event_and_realdata.pdf)）。*

---

## 四、阶段性结论

### 已验证事实（全部有源码、构建日志、唯一 CTest、`material_v2.csv`、`16/16` 单测及 `440/440` Condor 冻结结果支撑）

1. **`independent_review.md` 全部阻断项与 40+ 项深度自审新缺陷实现 100% 闭环**：最终 8-MR 零冲突栈（`MR B0` `5420395e`、`MR A` `a44e6faa`、`BASE_A` `0f6000ac`、`MR B3` `5e9777c8`、`MR B2` `6127061e`、`MR B1` `d7e13cca`、`MR C1` `cf4cf105`、`MR C2` `f7b2d67e`、`MR D` `74a3e030`）全部 `0` 二进制、通过 `11/11` 两两 + `1/1` 全栈（`b97ed863f6a5`）零冲突 `git merge-tree`、14/14 补丁通过纯净 `/tmp` `git apply --check --whitespace=error`，且 9/9 Overlay + 2/2 基线构建 100% 通过 `env -i` 校验与各自全部 CTest。
2. **Option II 同时实现 `0.0` OFF 零漂移、100% 历史 `master` xAOD 兼容与 `10⁻¹² mm` 跨帧 POCA 闭环**：`B4_vs_B0_prereq` 在全部 `FASERNU-04` 样本（含 3-st/4-st `fwd`+`bwd`+`merge`、P3 `fwd`+`bwd`+POCA、`P4`、`P5`、`015849`）全部 `max_dp = 0.0, max_dx = 0.0`；`110038_f00:e1` 跨读 `B0 ↔ MRA` 彻底根除 `10,000×` POCA 崩塌；`25/25` 双向 roundtrip（含 `713`–`768` 个有效 POCA 顶点）全部通过。
3. **Option 2B-Slim + MR B0/C2 彻底闭环跨几何材料覆盖与防崩溃**：`material_v2.csv` 实证 `mra_v2` 与 `mrc2_geometry` 在 `FASERNU-04` (`12/12`)、`FASERNU-05` (`12/12`)、`FASER-01` (`9/9`) 双帧逐点一致；`MR C2` 消除被动层重叠同时精确维持 Station 0 `approach == 1` 于 `-1883.11/-1851.61/-1820.11 mm`；`FASER-TB01` 干净返回 `StatusCode::FAILURE`（`0 SIGSEGV`）。
4. **单因素消融与全量复验给出清晰且无回归的默认配置**：Part 1（`192/192`）证明 `F2` 是 OFF 模式 P4/POCA 回归唯一主因，而在 ON 模式 `F2+F3+F4b+F5+F6` 零惩罚并全面增益；Part 2 现场捕获并修复早期 `MR B2` 草案（`c8f75da8`）将 `master` `<= 12` 误改为严格 `< 12` 引发的 `6+6=12` 嵌合幽灵回归（`6127061e` 恢复 `<= minSecondaryMeasurements`）后，`B6` OFF 在全量样本零回归（P4 `91.651% > B0 91.613%`, `p = 3.09×10⁻⁸`），`B7` ON 在 3-st/4-st（含 `merge` 错号 `0.18%`、`>=1T` `0.34%`）、P3（左尾 `11.29%`、错号 `2.92%`）、P4（`92.860%`, crater `93.75%`, `<2 mm` `88.87%`）与日志健康度（`0/0/0` 原生 CLI 失败、`0` refit 失败、`ERROR -18.7%`）均显著优于 `B0`/`B1`/`B5`。`MR D` (`B8`, `74a3e030`) 在默认全关闭下已验证仅带来小幅 P4 增量（`+133`, `p = 6.11×10⁻⁹`），可安全暂缓至首批 MR 合入之后。

### 假设、边界与待决项（明确区分）

1. **未执行的大统计原生材料图重建与部署**：使用已修复的 `MR C1`（`cf4cf105`）与 `MR C2`（`f7b2d67e`）在 HTCondor 上重新开展高统计 Geantino 24-surface 原生材料图映射及 CVMFS `DBRelease` 部署 — **未测量/未执行**，待与 FASER Offline 团队对齐 `MR A` / `C1` / `C2` 合入节奏后协同推进。
2. **上游 `master` 固有残留问题（刻意隔离不混入本栈）**：`SegmentFitAlg.{h,cxx}` 3 个可写 `static` 成员（`MR F1`）与 `MergeTracksAlg.cxx` `BUG-M2..M5`（`MR F2`），以及 `NtupleDumperAlg.cxx:1752–1762` 在 3-st 筛选前写入 `Track_nMeasurements` 的既有分支错位行为，均未在本轮强行修改上游语义。
3. **小统计/假设边界**：`P5` 强子分片（`400` 事例、`8` fiducial 真值）仅作崩溃与 POCA 回归，不作强子动量精度声明；`B7 vs B5` 4-st `>= 1 TeV` 错号 `4/0`（`p = 0.125`）受高能统计量限制仅为提示性改善，需更大高能样本确认；`P4` overlay 置信区间采用独立事件近似（源径迹复用可能轻微缩窄名义 CI，正式论文级区间应按源事例聚类）。
4. **远端操作门禁**：按仓库安全规则，远端 GitLab 推送、创建/更新 MR、执行 GitLab CI 及重写本地提交作者身份均**尚未执行**，待用户显式确认后进行。

---

## 五、下一步计划

1. **FASER Offline Software Meeting 对齐与首轮评审**：使用更新后的 [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) 与 Pawan、Saimeng、Andrea 确认 3 层零冲突合入路径：**Layer 1**（`MR B0` `5420395e` 基于 `master` + `MR A` `a44e6faa` 基于 `!529`）→ 合流 `BASE_A` → **Layer 2** 线性修复栈（`MR B3` → `MR B2` → `MR B1`）与正交材料分支（`MR C1`、`MR C2`），**`MR D` 保持可选暂缓**。
2. **推送前作者署名规范化**：按 [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md) 仅将新增提交的 Git Author 改写为 CERN 官方实名与 `@cern.ch` 邮箱，严格保留 `!529` 前缀 `0001`–`0006` 的原上游作者与历史，并复验全部补丁与 `merge-tree`。
3. **经用户批准后分批推送与官方 CI 验收**：按 Layer 1 → Layer 2 顺序推送分支、更新 `!523` 描述并触发官方 `.gitlab-ci.yml` 全量流水线；待首批落地后在独立后续 MR 中推进 `MR F1`、`MR F2` 及 `MR C1`/`C2` 原生材料图重建。

---

## 六、完整交付物与产物索引

### 6.1 阶段报告、审查证据与验证代码（本仓库 + EOS Reviews）

- **Stage 19 历史报告（已加顶部取代横幅）**：[2026-12-29_stage19_mr523_audit_refactor_and_validation.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/workbook/2026-12-29_stage19_mr523_audit_refactor_and_validation.md)
- **独立审核与 4 份深度自审证据**：[independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md)、[forensics_b4_off_drift.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/forensics_b4_off_drift.md)、[selfaudit_mra_mrc.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_mra_mrc.md)、[selfaudit_mrb_mrd.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_mrb_mrd.md)、[selfaudit_val_docs.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/selfaudit_val_docs.md)
- **基线 Diffstat、零冲突矩阵与材料实测表**：[final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)、[merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)、[material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)
- **验证脚本、汇总脚本与 `16/16` 回归单测**：[scripts/mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit)、[aggregate_and_plot.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/mr523_audit/aggregate_and_plot.py)、[test_mr523_audit_validation.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_mr523_audit_validation.py)

### 6.2 10 份专题交付文档与 14 项零二进制补丁（`mr523_audit/`）

- [01_EXECUTIVE_SUMMARY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/01_EXECUTIVE_SUMMARY.md) | [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md) | [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) | [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md) | [05_MR_REORGANIZATION_PLAN.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/05_MR_REORGANIZATION_PLAN.md)
- [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md) | [07_GEOMETRY_ROTATION_MR_DESCRIPTION.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/07_GEOMETRY_ROTATION_MR_DESCRIPTION.md) | [08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md) | [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) | [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md)
- [mr523_audit/patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)（全部 14 项零二进制补丁包与 `git format-patch` 序列）

### 6.3 Phase F-v2 冻结统计、Schedd 清单与多页图集

- **Phase F-v2 Part 1（`192/192` 分片）**：[schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/schedd_manifest.md)、[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/phase_f_summary.json)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/bin_counts)、[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report/figures/phase_f_validation_report.pdf)
- **Phase F-v2 Part 2（`248/248` 分片）**：[schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/schedd_manifest.md)、[numbers_digest.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/numbers_digest.txt)、[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/phase_f_summary.json)、[bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/bin_counts)、[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/figures/phase_f_validation_report.pdf)
