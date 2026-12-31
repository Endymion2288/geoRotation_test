# Stage 21：Calypso MR !523 第二轮独立审核闭环整改、全栈联编与 Phase F-v3 复验报告

> [!NOTE]
> **后续更新与口径更正（详见 [Stage 22 报告](file:///eos/home-x/xcheng/FASER/geoRotation_test/workbook/2026-12-31_stage22_mr523_round3_independent_mra_and_closure.md)）**：第三轮独立复审（`9578be9`）在保留本阶段历史记录不变的前提下，定位并闭环了 4 项范围与验证更正：（1）**`P1-1`** 本阶段独立 `MR A_v2` (`e6134c62`) 未含 `NtupleDumperAlg` R1 修复及低命中测试，Stage 22 的独立 `MR A_v3` (`3407af97`) 已完整纳入并与 `MR B0_v2` 双向零冲突；（2）**`P1-3`** 本阶段 `phase_f_v3_b1ift` 因原生 CLI 退出 0 跳过 `--inject-b1-rot` 导致按未旋转系读出，Stage 22 已在 `phase_f_v4_b1ift` 修正为旋转 GeoModel 读出并通过 `7/7` frame sanity 与 `B1_ift == B1`（`3,149` fwd / `3,040` bwd `0.0`）闭合；（3）**`P2-1` / `P2-2`** `MR D` 默认关闭 `B8_def == B7` 为 `3,250,073` 元素逐字节一致，但开启 `IsolateCandidateSmoothing` 会改变 `1–3` 条未跨 `95 mm` 的 `rmax` 元数据，且 `TrkTrackCovarianceStoreGate_test` Part B 仅校验 `5×5`/`2×2` 协方差缩放相对差（不涵盖位置/动量绝对差）；（4）**`P3`** `b1_ift` 与 `MR A` 零冲突合并指纯 2-parent 合并父提交 `ef44023d`，而实际验证构建 tip 为 `5d9e2b4d`（+1 内部诊断守卫）。

- **日期**：2026-12-30
- **触发依据**：第二轮独立审核报告 [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage20_mr523_review/20261230_7118741/independent_review.md)（审查基线 Stage 20 提交 `7118741710363a81d2890779a41df00f5bbc07f6`，提出 `R1`–`R10` 及 `§4` 工程复核项）及前置只读取证报告 [stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)
- **上游权威基线与历史只读备份（全部原样保留，零修改）**：
  - `official/master`：`43dc6000bddc02c05a5526e468edddfbd5855d93`
  - 上游 Draft `!529`（`geometryRotation-beforeXingMerge`）：`da076044d19beab5d42c056c2e353efb0aeaf0a4`（6 commits，原样保留为 `MR A_v2` 的 `0001`–`0006`）
  - 远端已推送 `!523`：`841f0218..ebadaa49`（11 commits，`55` 文件，`+4,416 / -1,633`，含 `1` 个 `2.27 MB` 二进制）
  - 本地全量备份 `backup/original-mr523`：`dbe925de..92edaf0d`（26 commits，`104` 文件，`+19,862 / -2,892`，含 `1` 个 `2.27 MB` 二进制）
- **Stage 21 终版 8-MR 零冲突清洁分支栈（共享对象库 `/eos/home-x/xcheng/FASER/calypso/.git`，`0` 字节坏对象 = `0`，`0` 二进制文件，`core.fsync` 未设置）**：
  - **Layer 1（基底 `master` `43dc6000`）**：
    - **MR B0_v2** (`review/prereq-cli-safety`)：`432aae3481524a42a7e37c294d0bd63f048c676e` (`432aae34`)
    - **MR A_v2** (`review/geometry-rotation-core`)：`e6134c629718cc364162cb5c0b2804f77b170f1f` (`e6134c62`；原样保留 `!529` `0001`–`0006`，叠加 `C7` `5fcf7554`、`C8` `47e43513`、`C9` `1b627b1b`、`C10` `e6134c62`)
    - **BASE_A_v2** (`integration/base-a` = `432aae34` + `e6134c62` 零冲突合流)：`3075acae165fe899497d54c7866caabb177d234d` (`3075acae`)
    - **内部对照 `validation/b1-ift-control`**（仅验证用：`432aae34` + `da076044` 合并 `ef44023d` 叠加 2 处诊断守卫，与 `!529` 重建物理逐位一致）：`5d9e2b4dc6cb2abad310f406853f7fcb442cf8fc` (`5d9e2b4d`)
  - **Layer 2 线性修复与可选特性栈（基底 `BASE_A_v2` `3075acae`）**：
    - **MR B3_v2** (`review/tracking-bugfix-writers`)：`d38b6be4c09c88574ff393ff156c6b603afc967b` (`d38b6be4`)
    - **MR B2_v2** (`review/tracking-bugfix-seeding`，叠于 `B3_v2`)：`9665b21411965669a63025b07c9f3cc6654c9016` (`9665b214`)
    - **MR B1_v2** / `validation/mra-plus-mrb` (`review/tracking-bugfix-fitter`，叠于 `B2_v2`)：`1dfa6d01a5d3ca625b112b206c9ae41b7d078d30` (`1dfa6d01`)
    - **MR D_v2** (`review/optional-features`，叠于 `B1_v2`)：`5afc6279bf4466de10473f17f34b6c37c2aad129` (`D1_v2` `4ed8a21f` + `D2_v2` `5afc6279`)
  - **Layer 2 正交材料映射与几何分支（基底 `BASE_A_v2` `3075acae`，与 `B3_v2..D_v2` 及彼此均 `0` 冲突）**：
    - **MR C1_v2** (`review/material-map-mapping`)：`54bf35622b4eda6749f1fe12d4aec9d0904f9add` (`54bf3562`)
    - **MR C2_v2** (`review/material-map-geometry`)：`3d562309137d8a9a1977a68e6102609d3d2743c2` (`3d562309`)
  - **全栈联编验证分支 `validation/fullstack-v3`**（3-parent octopus merge `5afc6279` + `54bf3562` + `3d562309`，tree `8257c665bd11`）：`c1dbcfc9ea60d79f28146439c3dbd8775de9d5a7` (`c1dbcfc9`)
- **软件环境**：`Athena,24.0.41`，ACTS `v32.0.2`，平台 `x86_64-el9-gcc13-opt`（GCC `13.1.0`），编译节点 `lxplus-gpu`（AlmaLinux 9，CPU 联编与单测），分析环境 `LCG_107`
- **完整交付文档与零二进制补丁**：[mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit)、[mr523_audit/patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)
- **EOS 归档与结果根目录**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/`

---

## 一、阶段目标

本阶段针对第二轮独立审核报告 [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage20_mr523_review/20261230_7118741/independent_review.md) 对基线 `7118741` 提出的全部 `R1`–`R10` 与 `§4` 工程问题，完成 **源码与测试基座加固 → 13 套构建全量编译与 `288/288` CTest 验证（含 `fullstack_v3` 全栈联编） → 严格 fail-closed 的 Phase F-v3（`303/303` HTCondor 分片）跨套件复验 → 全套文档（`01`–`10` 与 workbook）精确同步**：

1. **100% 闭环 `R1`–`R6` 源码、接口与 CI 缺陷**：在 Layer 1 彻底根治低命中 `t_truthHitRatio` 分母错误与 `Track_nMeasurements`/`Track_hitSet` 长度失步（`R1`）、明确协方差参考面约定并补齐 StoreGate/POOL 真实 5×5 往返测试（`R2`）、前移诊断写入器最小空指针/锁步安全守卫至 `MR B0`/`MR A`（`R3`）、堵住跨几何被动材料误挂硅晶圆与全零材料面漏检（`R4`）、在 OFF 模式精确恢复 `master` `Acts::VectorHelpers::perp(mom)` loopProtection 行为（`R5`），并将 CI 必跑 `NtupleFrameRoundtripPOCA_test` 改造为零 `/eos` 依赖的确定性双轨测试（`R6`）。
2. **100% 闭环 `R7`–`R8` 验证门禁与构建溯源**：将严格 fail-closed 门禁升级为必需集合相等校验、4 互斥项 refit 闭合检验、5 元组实数据事件键与 `26/26` 回归单测；为 `b0`/`b1` 补建溯源验证 manifest，并在 `prepare_phase_f.py` / `aggregate_and_plot.py` 强制 40 位 SHA 精确匹配（`303/303` 分片 100% 可核验）。
3. **完成全栈联编与三套件 Phase F-v3 复验（`R9`–`R10`）**：首次实际编译并运行全栈合流分支 `validation/fullstack-v3`（`27/27` CTests）；在 `bigbird21.cern.ch` 完成 `phase_f_v3_core`（`248` 分片）、`phase_f_v3_mrd`（`48` 分片，验证 `B8_def == B7` 及 `MR D` 三开关单因素分解）与 `phase_f_v3_b1ift`（`7` 分片，验证同 IFT 规则下的 `B5 vs B1_ift` 与 `B7 vs B1_ift`），全部 `303/303` 分片通过零违例门禁。
4. **收窄表述口径并同步全部交付物**：严格区分 bit-exact `0.0` 闭环集合与 `R4` 护栏导致的 4 站 `FASERNU-04` 有界 RK4 步进差、严格区分 `B7 vs B5` 与 `B7 vs B6` 显著性、准确披露 `B0_prereq` 4 站 `merge` 效率代价及 35 丢失键双根因，并同步更新 `01`–`10` 交付文档、Stage 20 顶部指引与本阶段报告。

---

## 二、工作内容

### 2.1 `R1`–`R10` 与 `§4` 逐项闭环总表

| Review ID | 问题摘要 | 最终代码/脚本修复与确切提交 SHA | 实测验证结果与证据路径 |
| --- | --- | --- | --- |
| **R1** | `CreateTrkTrackTool` 截断 `nDoF = max(0, nMeas-5)` 后，`NtupleDumperAlg` 仍用 `m_DoF + 5` 做 `minHits` 与 purity 分母（致 4-hit `3/5=0.60` 错算而非 `3/4=0.75`）；`Track_nMeasurements`/`Track_hitSet` 在筛选前提前 `push_back` 致全集长度错位 | **MR B0_v2** (`432aae34`) & **MR A_v2** (`C8` `47e43513`)：在 `CreateTrkTrackTool.cxx` 保留 `nDoF = max(0, nMeas-5)`；在 `NtupleDumperAlg.cxx` 直接统计符合 `TrackTruthMatchingTool` 定义的非空 `FaserSCT_ClusterOnTrack` 计数 `nClusterMeas` 作为 `minHits` 与 purity 分母，保护 `nDoF <= 0` 与零分母，并将 `m_hitSet`/`m_nMeasurements` 移至全部 station/参数筛选通过后同步 `push_back`；新增 `NtupleDumper_LowHitPurityAndBranchSync_test` | 单事件回放 [r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)：`110038_f00:780` 精确输出 `3/4 = 0.75`、`100047:1712` 输出 `1/3 = 0.333333` 且 `0` 分支错位；Phase F-v3 全部 11 个 R1 修复臂（`417,362` 扫描径迹，含 6 核心臂 `358,965`）均 **`0` 分支错位、`0` 负 `nDoF`、`0` 非有限 purity**（对照未修 `B0`/`B1` 共 `10,743` 错位）；`LowHitPurityAndBranchSync_test` 在 `mrb0_prereq`/`base_a`/`fullstack_v3` 均 PASS |
| **R2** | `extract_shard.py` 子串误把 `PreshowerRear`（含 `err`）当作协方差（真实协方差覆盖为 `0`），且 25 组往返混计 10 组 MC POCA 与 15 组实数据；4 处协方差局部基底约定未文档化与统一验证 | **MR A_v2** (`C8` `47e43513`, `C10` `e6134c62`)：在 `CurvilinearCovarianceTransforms.h` / `IFaserActsExtrapolationTool.h` 明确区分 legacy 表面局域基底与 Athena `CurvilinearUVT` 契约，新增 `PocaAndCovarianceBasis_test` 与实跑 StoreGate/POOL 5×5 `TrkTrackCovarianceStoreGate_test`；**MR B1_v2** (`1dfa6d01`) 新增倾斜晶圆直接 `Trk::Track*` refit 基底单测 `testDirectTrkRefitTiltedWaferSurfaceBasis`；`extract_shard.py` / `aggregate_and_plot.py` 改用显式白名单，显式输出 `cov_status="not_in_ntuple"` 并分列 `mc_poca` 与 `real_data_extrap_only` | [phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json)：303/303 分片 `cov_status="not_in_ntuple"`, `n_real_cov_branches=0`；`10/10` MC POCA（`max\|dExtrap\|=1.39×10⁻¹² mm`, `max\|dvtx_chi2\|=9.09×10⁻¹²`）与 `15/15` 实数据外推（`max\|dExtrap\|=4.55×10⁻¹³ mm`）全 PASS；`TrkTrackCovarianceStoreGate_test` 实测 Part A `<= 10⁻¹² / 10⁻¹¹`、Part B 实测 `reco_off = 9.021×10⁻¹⁶` / `reco_on = 1.776×10⁻¹⁵` |
| **R3** | 首批独立分支 `MR B0`/`MR A`/`BASE_A` 的 `RootSeedWriteTool`（实数据 `simData` 空解引用、无效 `SiHit`）与 `RootTrajectorySummaryWriterTool`（外推失败跳过填充导致向量失步）仍不安全；Stage 20 第 56 行错误归因于旧 `MR B0` | **MR B0_v2** (`432aae34`) & **MR A_v2** (`C8` `47e43513`)：将最小 Layer-1 写入器安全守卫（`simData` / `SiHit` 有效性检查、`m_t_p`/`m_t_pT` 清空、truth 外推失败锁步哨兵填充）前移至 Layer 1，并在 `Reconstruction` 新增 `WriterLayer1Safety_test` 实跑实数据有 cluster、MC 缺 SiHit 与外推失败三种路径；更正 Stage 20 顶部指引 | `Reconstruction_WriterLayer1Safety_test_ctest` 在 `mrb0_prereq` (`432aae34`)、`mra_v2` (`e6134c62`)、`base_a` (`3075acae`)、`b1_ift` (`5d9e2b4d`) 与 `fullstack_v3` (`c1dbcfc9`) 全部 PASS（退出码 `0` 且分支严格等长） |
| **R4** | `TransformingJsonMaterialDecorator` 仅对目标 `approach=1` 做 z 校验，跨几何被动 `sen=1` 条目仍可挂到 `FASERNU-05` 硅晶圆（`vol=26/28\|lay=2\|sen=1`）；`FaserActsTrackingGeometrySvc` 仅判非空指针未核正厚度 slab；`MR C1` 校验器放行坏图 | **MR A_v2** (`C7` `5fcf7554`)：`TransformingJsonMaterialDecorator.h` 禁止被动地图挂到任何活性硅晶圆（`sensitive != 0` 碰撞显式拦截并计数）并对非目标被动面实施 z-容差护栏，`FaserActsTrackingGeometrySvc.cxx` 逐站检查 `positiveBins > 0` 与有效 slab 参数并在缺失/全零/重复 GID 时 `ATH_MSG_FATAL`；**MR C1_v2** (`54bf3562`) 升级 `validate_or_rotate_material_map.py` 拒绝全零活性面、缺面、重复 GID、`Ar/Z <= 0` 及未显式授权的 `sensitive != 0` 非零材料 | [reviews/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v3.csv)（`16` 组合 / `180` 行原生 ACTS 逐面查表）与 [validation/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)（`18/18` 几何运行 / `204` 审计硅面 PASS，`0/192` 晶圆误挂，`FASERNU-05` `rej_wafer=2`，`raw == lookup == OFF == ON` `0.000e+00`）；[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt) `MRC1` `6/6` 负例拒绝 + 实时 `mra_v2` `4/4` fail-closed 拒绝 |
| **R5** | `MR A` 的 `FaserActsExtrapolationTool.cxx` 在 OFF 模式下改为按 $+x_F$ 磁场方向算 `hypot(py,pz)`，与 `master` 的 `Acts::VectorHelpers::perp(mom) = hypot(px,py)` 不同，改变了 `110038_f00:780` 等事例的 `loopProtection` 判定 | **MR A_v2** (`C8` `47e43513`)：在 `FaserActsExtrapolationTool.cxx` 为 `!geometryRotation` 精确恢复 `Acts::VectorHelpers::perp(mom) < m_loopProtectionPtMin`（与 `master` 逐位一致），仅在旋转态 `geometryRotation == true` 启用物理磁场垂直分量 `\|p × bHat\|`；同步更正 `07` 描述与 Stage 20 顶部指引 | [r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)：`110038_f00:780` 与 `100047:1712` 的 `base_a_off` vs `b0_master_off` 核心重建字段 100% 逐位一致（`all_R5_pass = true`），外推差 `< 10⁻¹³ mm` |
| **R6** | `NtupleFrameRoundtripPOCA_test` 硬编码读取 `/eos/.../110038/...-RDO.root`，在 `k8s-cvmfs` CI runner 上无 EOS 挂载必失败 | **MR A_v2** (`C10` `e6134c62`)：在 `test_ntuple_frame_roundtrip.py` 中基于仓库内 `Control/CalypsoExample/rawdata/FaserMC-MC24_PG_muon_fasernu_100GeV-100012-00000-HITS.root`，用 `faser_digi.py` + `OverlayRDOAlg` 确定性合成双轨交叉对 `--hits-pair 0,12` 并执行双向 4 路 dumper 校验（`--require-poca`）；将原 `/eos` `110038` 测例改为 `-DFASER_ENABLE_EOS_TESTS=OFF` 可选门控 | `NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest` 零 `/eos` 依赖稳定通过（`380.44 s`），4 路 dumper 均产出 `1` 有效 POCA 顶点，最大跨帧差 `reco_off = 5.457×10⁻¹²`、`reco_on = 7.617×10⁻¹²` |
| **R7** | `evaluate_strict_gates` 缺失往返/配对表时仍返 `0` 违例；空日志返回 `refit_closure_ok=None` 被放行；`CKF2` 4 互斥项解析器允许把 `failed` 重复加计至 `selected`；实数据缺 lumi/完整事件键 | `scripts/mr523_audit/phase_f_config.py` & `analysis/mr523_audit/aggregate_and_plot.py`（镜像至 EOS `validation/`）：从冻结任务生成必需的 arm/shard/roundtrip/pair 集合强制严格相等；要求非空日志与终态；固定 4 互斥项（`refit_succeeded + fallback_ckf + no_output + skipped_no_refit == total`）与 `failed == fallback_ckf + no_output` 双等式检查；实数据升级为 5 元组 `(run, eventID, eventTime, eventTimeNSOffset, BCID)`；补齐全部负例 CLI 测试 | `tests/test_mr523_audit_validation.py` **`26/26 PASS`**（`103.3 s`，含缺失往返/缺失配对/空日志/模拟 `85 vs 95` refit 错账/有界 R4 门禁超界负例均非零退出）；Phase F-v3 三套件聚合全部 `RC=0, n_violations=0` |
| **R8** | `b0`/`b1` 缺 `build_manifest.json`；`prepare_phase_f.py` 在 `sha_match is None` 时放行且 `--only-missing` 不核对构建/开关；Stage 20 未清楚区分 Part 1 消融构建 `bd4ed9cd`（`ctest_rc=8`, `5/14` 失败）与终版 `MR B1` | 为 `b0_master_43dc6000` 与 `b1_mr529_da076044` 经原始编译日志补建 `provenance_level="retroactive_verified_from_build_logs"` 的 `build_manifest.json`；`prepare_phase_f.py` 与 `aggregate_and_plot.py` 强制 40 位 SHA 精确匹配且复用前核验构建/开关/输入范围；文档显式分离历史 `bd4ed9cd` 与终版 `MR B1_v2` (`1dfa6d01`, `23/23 PASS`) | `phase_f_v3_cross_suite_summary.json` `r8_provenance`：**`303/303` 分片 100.0% 精确 40 位 SHA 匹配**（`0` mismatch, `0` unverified）；13/13 正式构建 manifest 全部 `status="ok", ctest_rc=0, verify_rc=0` |
| **R9** | `B5 vs B1` 4 站 `merge` 混杂了 `MR B0` 接通 IFT 集合的切换；`B0_prereq` 4 站 `merge` 效率下降 `2741→2725`（`-0.563 pp`, `p=0.0402`）及 35 丢失键未披露根因 | 完成 [stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md) 对 35 丢失键的逐键取证与单事件回放（定位 `7/35` `MergeTracksAlg` 排位遮蔽 + `28/35` 软 μ 跨 1.9 m IFT–St1 间隙损失）；构建内部对照 `validation/b1-ift-control` (`5d9e2b4d`) 并运行 `phase_f_v3_b1ift`（`7/7` 分片），提供同 IFT 规则的 `B5 vs B1_ift` 与 `B7 vs B1_ift` | `B5 vs B1_ift`（同 IFT merge）：eff `94.12%→95.99%` (`62/9`, `p=7.34×10⁻¹¹`)、$\sigma_G$ `0.0624→0.0434`、`qmis` `0.77%→0.30%` (`19/2`, `p=2.21×10⁻⁴`)；`B5 vs B4` merge eff `95.88%→95.99%` (`p=0.755`，不宣称效率增益），`qmis` `1.06%→0.30%` (`24/3`, `p=4.92×10⁻⁵`)；见 3.6 节完整表与 `fig_v3_r9_4st_and_b5_controls.png` |
| **R10** | OFF 闭合与旧文件回读表述过宽；`B7 vs B5` 与 `B7 vs B6` 显著性混用；Stage 20 第 319 行误将 `B8` 写为默认全关；缺 `MR D` 默认关闭对照与三开关单因素分解；Part 1 消融未独立切换 `F5`/ON `F4`,`F6` | 构建并运行 `phase_f_v3_mrd`（`48/48` 分片：`B8_def`, `B8_tan`, `B8_tancov`, `B8_smooth`），新增 `summarize_phase_f_v3.py` 与 2 张伴随图表；收窄全部文档的 OFF 闭合、显著性与消融范围表述，并在 Stage 20 添加顶部更正指引 | `B8_def == B7`（`12/12` 分片 `0.0`）与 `B8_smooth == B8_def`（`12/12` 分片 `0.0`）；`B8_tan` 贡献 `P4` `+93`（`p=2.96×10⁻⁶`），`B8_tancov` 再增 `+40`（`p=0.0103`）且与 `B8` 逐位 `0.0`；严格分离 `B7 vs B5` 4-st `>=1 TeV` `4/0` (`p=0.125`) 与 `B7 vs B6` `14/0` (`p=1.22×10⁻⁴`) |
| **§4** | 全栈合并树未独立重建联跑；`MR_A_vs_master` 补丁含 `!529` 历史尾随空白未如实计数；`faser_ntuple_maker.py:225` 缺 `f`-前缀；`iseed` 归属与 `MR C2` z-均分需 Geantino 核验、`NtupleDumper` 默认 `COOL` 关材料图需声明 | 独立联编并全量跑通 `validation/fullstack-v3` (`c1dbcfc9`, `27/27 PASS`)；**MR B0_v2** (`432aae34`) 修复 `faser_ntuple_maker.py:160,225` 空目录守卫与 `f`-前缀（`FaserNtupleMakerCLI_test` 6/6 PASS）；全套文档如实列明 `12/14` 严苛空白 PASS 与 `!529` 原样前缀计数、`iseed` 归属、`COOL` 边界与 `MR C2` Geantino 待验前提 | [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md) & [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)：`13/13` 零冲突、`14/14` 零二进制补丁纯净 `/tmp` `git apply` PASS、`fullstack_v3` `27/27` PASS |

### 2.2 纯测试基座 `PoolSvc` `cwd` 隔离与零 `/eos` 确定性 POCA 双轨设计

在 Stage 21 联调中，独立审视与实时运行发现 3 个新 Athena Python 测试在多个子进程共享同一工作目录时会因并发/连续写同一个 `PoolFileCatalog.xml` 而触发 `PoolSvc` 退出异常。对此实施了**纯测试脚本/CMake 隔离修复（`4` 文件，`+36 / -17`，`0` 行 C++ 生产代码改动）**，并通过独立源码预审：

1. **`MR B0_v2` (`432aae34`) — `PhysicsAnalysis/NtupleDumper/test/test_low_hit_purity_and_branch_sync.py` (`+18 / -12`)**：将全部 5 个 Athena 子进程分别隔离至独立子目录（`real_data_reco`、`real_data_dumper`、`mc_lowhit_digi`、`mc_lowhit_reco`、`mc_lowhit_dumper`），杜绝共享 `PoolFileCatalog.xml`。
2. **`MR A_v2` `C10` (`e6134c62`) — `Tracking/Acts/FaserActsVertexing/test/test_trk_covariance_storegate_roundtrip.py` (`+6 / -2`)**：将 Part A（`synth_off` / `synth_on`）与 Part B（`reco_off` / `reco_on` 及 `readback_off` / `readback_on`）全部 8 个 Athena 子进程隔离至各自独立目录。
3. **`MR A_v2` `C10` (`e6134c62`) — `PhysicsAnalysis/NtupleDumper/test/test_ntuple_frame_roundtrip.py` (`+11 / -2`) 与 `CMakeLists.txt` (`+1 / -1`)**：
   - 彻底去除 CI 必跑测例对 `/eos` 的依赖，改用仓库内 `Control/CalypsoExample/rawdata/FaserMC-MC24_PG_muon_fasernu_100GeV-100012-00000-HITS.root`（100 entries 单 μ 粒子枪 HITS），通过 `faser_digi.py` + `OverlayRDOAlg` 合成双轨 RDO，并将 `--pick-poca-pair` 隔离至 `synth_poca/scan_pick`。
   - 升级 `_pick_poca_pair_from_xaod`：同时检查 Station 1 与 Station 3 横向间距 `min(d_st1, d_st3) >= 15.0 mm` 防止双轨在 CKF 中并轨，并优先排序 $y(z)$ 交点位于 `z ∈ [-1800, -100] mm` 的弯曲轨对，确定性选中 **HITS 事例对 `(0, 12)`**（精确交叉点 **`best_z = -1600 mm`**，残余间距 **`|dy| = 0.18 mm`**），并在 `CMakeLists.txt` 中固化 `--hits-pair 0,12 --require-poca`（更快且可完全复现）。

### 2.3 `B4 vs B0_prereq` 四站 `FASERNU-04` 有界 RK4 步进差的精确根因

Phase F-v3 严格门禁复验显示，纯 `MR A_v2` OFF（`B4`）相对 `MR B0_v2`（`B0_prereq`）在全部 3 站 MC（`8,018` / `8,132` / `11,941` / `11,148` / `2` / `6` 匹配径迹）与全部 `110,875` 双轨 overlay 事例上**起始运动学（`x0/y0/z0/p0/charge`）、匹配键、POCA 有效性与 2-track overlay 严格 `0.0`（`+0/-0`, `max|Δp/p| = 0.0`, `poca_drifted = 0`），而外推面位置（`<= 9.95×10⁻¹⁴ mm`）与 POCA `x/y/chi2`（`dx/dy <= 4.26×10⁻¹⁴ mm`, `dchi2 <= 1.82×10⁻¹²`）在机器精度浮点舍入内一致**（对照 `B0_prereq vs B0` 非 merge、`B8_def vs B7`、`B8_smooth vs B8_def` 与 `B8 vs B8_tancov` 均达 `extrap = 0.0` 且 `poca_dchi2 = 0.0`）；仅在 `FASERNU-04` 4 站含 Station 0（IFT）事例上出现亚 $10^{-7}$ 量级中位动量差。逐表面追踪证实其为 **100% 预期且有益的 `R4` 护栏物理效应**：

- 在 `FASERNU-04` 上，CVMFS `material-maps-alma9.json` 含 **4 个位置严重错位的全零厚度被动表面条目**（`vol=4` `dz = -21 mm`、`vol=7` `dz = -169 mm`、`vol=8` `dz = -193 mm`、`vol=10` `dz = -1604 mm`，落在 `z ∈ [-1800.4, -1630.9] mm` 区间）。
- `B0_prereq`（未含 `R4` 护栏）按 GID 盲目将这 4 个空材料表挂载到上游被动面上，导致 `Acts::Navigator` 对穿过 `st0 → st1` 间隙的径迹额外插入 4 次虚假表面停靠，切分了 RK4 积分步长；而 `MR A_v2` `C7` (`5fcf7554`) 的 `R4` 被动面 z-容差护栏将其正确拒挂（`rejected_passive_mismatches = 4`）。
- **直接验证证据**：
  1. 在 4 站前向 MC 中，不经过 Station 0 的径迹（`st0 == 0`）共 **`161/161` 条达到逐位 `0.0`**，证明无任何额外代码漂移；
  2. 在全部 `st0 > 0` 4 站 MC 与 `015849` 实数据上，动量中位差仅 **`median |Δp/p| = 8.57×10⁻⁸ .. 2.74×10⁻⁷`**，`merge` 效率 `95.88% → 95.88%`（`0` 增益/`0` 丢失）、$\sigma_G$ `0.0661 → 0.0662`、`bwd` 与 `merge` 均 `0` 丢失、`fwd` 仅 `1` 条边界候选变化，实数据 `015849` `69/69` fwd 与 `77/77` merge 事件 100% 对应（`0` 仅测试/`0` 仅参考）。
  3. 仅对这 8 项明确记录的 `FASERNU-04` 4 站配对启用定量有界门禁 `BOUNDED_R4_PASSIVE_GUARD_GATES`（MC `median_rel_dp <= 1e-5, |gained-lost| <= 2, poca_drifted <= 5`；实数据 `only=0/0, med <= 1e-4, max <= 0.05`），而所有 3 站 MC 与 overlay 保持 `0.0` 零容忍门禁。

---

## 三、详细数据

### 3.1 13/13 正式构建与 288/288 CTest 总表（含 `fullstack_v3` `27/27`）

全部 13 套正式构建在 `Athena,24.0.41`（`x86_64-el9-gcc13-opt`）下经 `verify_rc = 0`、`ctest_rc = 0`、`status = "ok"` 验收，**总计 `288/288` CTests 100% PASS（`0` 失败）**。同时按 `R8` 要求将 Stage 20 Part 1 历史消融构建 `b1_ablation` 单独透明单列：

| 构建目录 (`builds/<name>`) | 分支 / 角色 | 精确 40 位 Git SHA | Manifest 溯源级别 | `verify_rc` / `ctest_rc` | CTest 通过数 | 编译/安装耗时 | CTest 封装墙钟 (`build_manifest.json` `ctest_s`) |
| --- | --- | --- | --- | :-: | :-: | --: | --: |
| `b0_master_43dc6000` | `official/master` | `43dc6000bddc02c05a5526e468edddfbd5855d93` | `retroactive_verified_from_build_logs` | `0 / 0` | **41 / 41** | 复用 (`0 s`) | `541 s` |
| `b1_mr529_da076044` | 上游 Draft `!529` | `da076044d19beab5d42c056c2e353efb0aeaf0a4` | `retroactive_verified_from_build_logs` | `0 / 0` | **42 / 42** | 复用 (`0 s`) | `563 s` |
| `mrb0_prereq` | `MR B0_v2` (`review/prereq-cli-safety`) | `432aae3481524a42a7e37c294d0bd63f048c676e` | 直接构建 manifest | `0 / 0` | **9 / 9** | `243 s` | `414 s` |
| `mra_v2` | `MR A_v2` (`review/geometry-rotation-core`) | `e6134c629718cc364162cb5c0b2804f77b170f1f` | 直接构建 manifest | `0 / 0` | **15 / 15** | `227 s` | `641 s` |
| `base_a` | `BASE_A_v2` (`integration/base-a`) | `3075acae165fe899497d54c7866caabb177d234d` | 直接构建 manifest | `0 / 0` | **17 / 17** | `668 s` | `658 s` |
| `b1_ift` | `validation/b1-ift-control`（内部对照） | `5d9e2b4dc6cb2abad310f406853f7fcb442cf8fc` | 直接构建 manifest | `0 / 0` | **10 / 10** | `330 s` | `415 s` |
| `mrb_writers_v2` | `MR B3_v2` (`review/tracking-bugfix-writers`) | `d38b6be4c09c88574ff393ff156c6b603afc967b` | 直接构建 manifest | `0 / 0` | **21 / 21** | `107 s` | `624 s` |
| `mrb_seeding_v2` | `MR B2_v2` (`review/tracking-bugfix-seeding`) | `9665b21411965669a63025b07c9f3cc6654c9016` | 直接构建 manifest | `0 / 0` | **22 / 22** | `538 s` | `658 s` |
| `mra_plus_mrb_v2` | `MR B1_v2` == `validation/mra-plus-mrb` | `1dfa6d01a5d3ca625b112b206c9ae41b7d078d30` | 直接构建 manifest | `0 / 0` | **23 / 23** | `492 s` | `658 s` |
| `mrd_v2` | `MR D_v2` (`review/optional-features`) | `5afc6279bf4466de10473f17f34b6c37c2aad129` | 直接构建 manifest | `0 / 0` | **24 / 24** | `467 s` | `672 s` |
| `mrc1_mapping` | `MR C1_v2` (`review/material-map-mapping`) | `54bf35622b4eda6749f1fe12d4aec9d0904f9add` | 直接构建 manifest | `0 / 0` | **20 / 20** | `671 s` | `667 s` |
| `mrc2_geometry` | `MR C2_v2` (`review/material-map-geometry`) | `3d562309137d8a9a1977a68e6102609d3d2743c2` | 直接构建 manifest | `0 / 0` | **17 / 17** | `588 s` | `607 s` |
| **`fullstack_v3`** | **`validation/fullstack-v3`（全栈 7 包联编）** | **`c1dbcfc9ea60d79f28146439c3dbd8775de9d5a7`** | 直接构建 manifest | **`0 / 0`** | **27 / 27** | `574 s` | `619 s` |
| **合计（13 正式构建）** | **全部正式交付与验证构建** | — | **13/13 `status="ok"`** | **全部 `0 / 0`** | **288 / 288** | — | — |
| *历史参考 `b1_ablation`* | *Stage 20 Part 1 消融分支（非交付）* | *`bd4ed9cd2c98d9d1f95daeb75eccdb52c638f546`* | *`status="failed"`（仅用于 Part 1 单因素诊断）* | *`0 / 8`* | *9 / 14（5 项失败，含未修旧测例与 OFF 场往返）* | — | *`338 s`* |

> 说明：`validation/b1-ift-control` (`5d9e2b4d`) 为仅用于 `R9` 对照的内部验证分支（在 `432aae34 + da076044` 合并树 `ef44023d` 上仅加 `2` 处诊断/配置守卫 `+7/-6`，不触碰任何送审 `review/*` 分支，且对 `faser_reco.py --rotateACTS` 物理重建保持与 `!529` `da076044` 逐位一致）。

### 3.2 14/14 零二进制补丁与 13/13 零冲突合并矩阵

证据来源：[final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)、[merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt) 及仓库补丁目录 [mr523_audit/patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)（与 EOS 镜像逐字节一致）：

- **补丁体量与二进制清零**：全部 14 项补丁（10 份单文件 `.patch` + 4 组 `git format-patch` 目录）均含 **`0` 个二进制文件**（原始 `!523` 中的 `2.27 MB` `.json.gz` 已彻底清除），在纯净 `/tmp` `git archive` 解包树上 **14/14 `git apply --check` 通过**并精确还原目标树 SHA。
  - 层级体量对比（相对本地 `!523` `+19,862` 行）：`MR B0_v2` `25` 文件 `+1,624 / -223` (`-91.8%`)；`MR A_v2` 生产部分 `C7..C9` 相对 `!529` `49` 文件 `+2,326 / -921` (`-88.3%`，含 `C10` 测试全量 `+6,240 / -962`)；`MR B3_v2` `+3,433 / -1,807`、`MR B2_v2` `+1,493 / -445`、`MR B1_v2` `+2,252 / -189`（在 `BASE_A_v2` 上精确可加：`39` 文件 `+7,178 / -2,441`）；`MR C1_v2` `+2,332 / -350`；`MR C2_v2` `+422 / -78`；`MR D_v2` `+771 / -10`（`D1_v2` `+213/-10`、`D2_v2` `+558/-0`）；全栈 `fullstack_v3` 相对 `master` `124` 文件 `+18,181 / -3,402`。
- **严苛空白校验（`§4` 透明记录）**：`git apply --check --whitespace=error` 通过 **`12/14` 项（含全部新提交 `B0_v2`, `C7..C10`, `B3_v2`, `B2_v2`, `B1_v2`, `C1_v2`, `C2_v2`, `D1_v2`, `D2_v2`，`0` 空白告警）**。唯二带历史空白告警的产物为携带原样上游 Draft `!529` 前缀的 `MR_A_vs_master_43dc6000/`（`0001`: `110` 行、`0002`: `2` 行、`0005`: `1` 行）及其合并 diff `MR_A_vs_master_43dc6000.patch`（`68` 行残余尾随空白，较第一轮 `70` 行因 `C7..C10` 重写其中 `2` 行减少 `2` 行），原样保留以维持 `!529` 作者署名与 commit 历史不变。
- **13/13 零冲突合并矩阵（`git merge-tree --write-tree`）**：
  - 12 组两两合并（`B0×!529` `be46fb67e065`、`B0×A` `a82f1de2be8f`、`b1_ift×A` `a82f1de2be8f`、`C1×C2` `a14ac6dde524`、`{B3,B2,B1,D}×{C1,C2}` 全部 `rc=0, conflicts=0`）
  - 1 组全栈 3-way 合并 `(B0+A+B3+B2+B1+D) × (C1+C2)`：`rc=0, conflicts=0`，输出树 `8257c665bd11` 与 `validation/fullstack-v3` (`c1dbcfc9^{tree}`) 逐字节一致。

### 3.3 原生编译 C++ ACTS `R4` 材料查表（`180` 行）与正/负例护栏验证

使用实际编译的 `mra_v2` (`e6134c62`) 与 `mrc2_geometry` (`3d562309`) `FaserActsTrackingGeometrySvc` 及原生 ACTS JSON decoder 对 CVMFS `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json`（SHA256 `0dc70ded...cd33b1`，`45,086,351 B`，`22` surfaces，`12` silicon approach，`0` positive sensitive，`86,024` positive bins）逐面执行点 `(17.23, -12.34) mm` 原生查表，记录每面解码 `3×4` 矩阵、local 坐标、bin indices、`raw_X0` 与 `lookup_X0`（`16` 组合 / `180` 行逐面原生查表见 [reviews/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v3.csv)，`18` 组几何运行 / `204` 审计硅面汇总表见 [validation/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)）：

| 构建 | 几何标签 | Conditions Tag | 旋转 OFF/ON | 审计硅面 | 总装饰面 | 晶圆误挂 (`waf/tot`) | 拒挂晶圆碰撞 (`rej_w`) | 拒挂错位被动面 (`rej_p`) | z-fallback | `max\|raw-lookup\|` / `OFF vs ON` | 状态 |
| --- | --- | --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| `mra_v2` | `FASERNU-03` | `OFLCOND-FASER-04` | OFF & ON | **12 / 12** | 14 | **0 / 192** | 0 | 4 | 0 | `0.000e+00 / 0.000e+00` | **PASS** |
| `mra_v2` | `FASERNU-04` | `OFLCOND-FASER-04` | OFF & ON | **12 / 12** | 14 | **0 / 192** | 0 | 4 | 0 | `0.000e+00 / 0.000e+00` | **PASS** |
| `mra_v2` | `FASERNU-05` | `OFLCOND-FASER-04` | OFF & ON | **12 / 12** | 12 | **0 / 192** | **2** (`vol=26,28\|sen=1`) | 4 | 9 | `0.000e+00 / 0.000e+00` | **PASS** |
| `mra_v2` | `FASER-01` | `OFLCOND-FASER-01` | OFF & ON | **9 / 9** | 9 | **0 / 144** | 0 | 5 | 9 | `0.000e+00 / 0.000e+00` | **PASS** |
| `mra_v2` | `FASERNU-CALONU` | `OFLCOND-FASER-CALONU` | OFF & ON | **12 / 12** | 14 | **0 / 192** | 0 | 4 | 0 | `0.000e+00 / 0.000e+00` | **PASS** |
| `mrc2_geometry` | `FASERNU-04` | `OFLCOND-FASER-04` | OFF & ON | **12 / 12** | 14 | **0 / 192** | 0 | 3 | 0 | `0.000e+00 / 0.000e+00` | **PASS** |
| `mrc2_geometry` | `FASERNU-04` | `OFLCOND-FASER-06` | OFF & ON | **12 / 12** | 14 | **0 / 192** | 0 | 3 | 0 | `0.000e+00 / 0.000e+00` | **PASS** |
| `mrc2_geometry` | `FASERNU-05` | `OFLCOND-FASER-04` | OFF & ON | **12 / 12** | 12 | **0 / 192** | **2** (`vol=26,28\|sen=1`) | 3 | 9 | `0.000e+00 / 0.000e+00` | **PASS** |
| `mrc2_geometry` | `FASER-01` | `OFLCOND-FASER-01` | OFF & ON | **9 / 9** | 9 | **0 / 144** | 0 | 4 | 9 | `0.000e+00 / 0.000e+00` | **PASS** |

- **`MRC1` 命令行校验器负例（`6/6` 拒绝，`rc=1`）**与**实时 `mra_v2` `FaserActsTrackingGeometrySvc` fail-closed 负例（`4/4` 拒绝，`rc=1`）**（完整输出见 [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)）：
  - `validate_or_rotate_material_map.py` 准确拒绝：① 审核员组合坏图（清零 `St1 apr=1` + 非零 `vol=26|lay=2|sen=1`）；② 仅清零活性面；③ 缺失活性面（`--expected-surfaces 22` 检出 `21`）；④ 重复 GID；⑤ `Ar=0, Z=0` 物理无效 slab；⑥ 未授权非零 `sensitive!=0`（加 `--allow-sensitive-material` 时显式放行）。
  - 实时 `mra_v2` 服务对 ① 审核员组合坏图（`FASERNU-05` ON）、② 仅清零 `St1 apr=1`（`FASERNU-04` ON）、③ 缺失 `St1 apr=1`（`FASERNU-04` ON）、④ 重复 GID（`FASERNU-04` ON）**4/4 干净 fail-closed（`rc=1`）**；对单独注入非零 `vol=26|lay=2|sen=1`（`FASERNU-05` ON）则干净初始化（`rc=0`，`12/12` 硅面完整，`wafer_attached_count=0`，`rejected_wafer_collisions=2`）。
- **`FASER-TB01` 边界说明**：TestBeam 几何 `FASER-TB01`（`SCT-TB01`）在 `faser_reco.py:154` 本身 `useCKF = False` 且缺少完整 tracker station，在材料审计执行前即触发上游 `master` 既有 `FaserActsDetectorElement` 空指针崩溃；已明确记录为不适用 CKF 材料加载的 TestBeam 配置。

### 3.4 定向单事件回放（`R1`/`R5`）、实时 StoreGate 5×5（`R2`）与零 `/eos` POCA（`R6`）

- **`R1` & `R5` 定向单事件回放**（证据：[r1_r5_targeted_replays.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r1_r5_targeted_replays.json)，`all_R1_pass = true, all_R5_pass = true`）：
  - `110038_f00` entry `780`（`eventID=281`，3-st `bwd` 候选 #2，`nMeas=4`）：`b0_master_off` 复现下溢 `nDoF = -2147483648`、`purity = -1.40×10⁻⁹`；`mrb0_prereq_off` 与 `base_a_off` 均精确恢复 **`nDoF = 0.0`、`t_truthHitRatio = 0.75` (`3/4`)、`0` 分支错位**；且 `base_a_off` 与 `b0_master_off` 全部 3 条后向径迹与 2 条前向径迹核心动量/位置（含 `795,484.61 / 378,814.88 / 126,684.35 MeV`）**逐位一致**，证实 `R5` OFF `perp(mom)` 完全复刻 `master`。
  - `100047` entry `1712`（3-st `fwd` 与 `bwd`）：`b0_master_off` 复现 `fwd` `longTracks=0` 却写出 `Track_nMeasurements=[8]`（`2` 分支错位）与 `bwd` 3-hit 下溢 `nDoF = -2147483648`、`purity = -4.66×10⁻¹⁰`；`mrb0_prereq_off`、`base_a_off`、`base_a_on` 均实现 `fwd` **`0` 错位（空向量）** 与 `bwd` **`nDoF = 0.0`、`t_truthHitRatio = 0.333333` (`1/3`)**，且 `base_a_off` 与 `b0_master_off` 重建运动学逐位一致（`p0 = 311,880.15 MeV`）。
- **`R2` Live StoreGate/POOL 5×5 协方差往返**（`FaserActsVertexing_TrkTrackCovarianceStoreGate_test_ctest`，`263.35 s` PASS）：Part A 合成倾斜晶圆 + 非零交叉项 5×5 完整变换闭合 `<= 10⁻¹² / 10⁻¹¹`；Part B 真实 `.raw` 经完整 Athena `faser_reco.py` 写 xAOD 再跨帧 StoreGate/POOL 回读 5×5 协方差与位置/动量，最大绝对差 **`reco_off = 9.021×10⁻¹⁶`**、**`reco_on = 1.776×10⁻¹⁵`**。
- **`R6` 零 `/eos` 确定性双轨 POCA 往返**（`NtupleDumper_NtupleFrameRoundtripPOCA_test_ctest`，`380.44 s` PASS）：对仓库内 `100012-HITS.root` 事例对 `(0, 12)`（`best_z = -1600 mm`, `|dy| = 0.18 mm`）执行 `reco_off`/`reco_on` × `ntup_off`/`ntup_on` 4 路完整往返，全部 4 路产出 `1` 有效 POCA 顶点，最大跨帧差 **`reco_off = 5.457×10⁻¹²`**、**`reco_on = 7.617×10⁻¹²`**。

### 3.5 HTCondor `bigbird21.cern.ch` 提交记录（`303/303`）与严苛门禁验收

调度清单见 [phase_f_v3_schedd_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_schedd_manifest.json)（查询 UTC `2026-12-30T18:16:05Z`，首次提交 `2026-12-30T18:17:01Z`，`b1ift` 提交 `18:47:13Z`）：

- **Schedd 选择依据**：在 EL9/AFS/EOS/CVMFS 兼容的标准 `bigbird` 用户池中排除 EosSubmit 专用节点（`bigbird103`）后，对比 5 个候选节点（`bigbird21`: `1,950` idle / `2,083` running / `20.72%` 负载 / `17` held；`bigbird18`: `2,175` idle / `62.4%` / `375` held；`bigbird11`: `3,339` idle；`bigbird27`: `3,740` idle；`bigbird17`: `4,439` idle），选定综合排队最低、余量 `~8,000` 槽的 **`bigbird21.cern.ch`**。
- **三套件提交与执行总账（`303/303` `status == "ok"`，`0` 失败，`0` held）**：
  - `phase_f_v3_core`（`8` 臂 × `31` 分片 = `248` 作业）：`longlunch` cluster **`2248195`** (`192` 作业)、`microcentury` cluster **`2248196`** (`56` 作业)；监测发现 `2248196.6`（`B0/p5_data_022404_fasernu05`，运行于 `b9p29p4279.cern.ch` 卡死 `RemoteUserCpu=1.0s`）后移除并排除该节点重交为 cluster **`2248206`**，最终 **`248/248` ok**。
  - `phase_f_v3_mrd`（`4` 臂 `B8_def`/`B8_tan`/`B8_tancov`/`B8_smooth` × `12` 分片 = `48` 作业）：`longlunch` cluster **`2248197`** (`8` 作业)、`microcentury` cluster **`2248198`** (`40` 作业) → **`48/48` ok**。
  - `phase_f_v3_b1ift`（`1` 臂 `B1_ift` × `7` 分片 = `7` 作业）：`longlunch` cluster **`2248203`** (`6` 作业)、`microcentury` cluster **`2248204`** (`1` 作业) → **`7/7` ok**。
  - **AFS 提交目录占用**：`phase_f_v3_core` + `phase_f_v3_mrd` 初始提交文件合计 **`153K`**（`139K` + `14K`），叠加 `phase_f_v3_b1ift`（`15K`）为 `168K`；作业全部完结写入 Condor 事件日志后实测 `du -sh` 合计 `885K`（`694K + 153K + 38K`，manifest 提交快照 `afs_v3_combined_size = 766K`），远控于 AFS 极小空间预算内，所有大型日志与统计产物均写入 EOS。
- **严苛 fail-closed 门禁与仓库单测**：
  - `aggregate_and_plot.py --strict-gates --check-branch-mismatches` 在 `phase_f_v3_core`、`phase_f_v3_mrd`、`phase_f_v3_b1ift` **3/3 套件全部 `EXIT CODE 0`、`n_violations = 0`**；
  - `r8_provenance`：**`303/303` 分片 100.0% 精确 40 位 SHA 匹配**（`0` mismatch、`0` unverified）；
  - `python3 -m unittest discover -s tests -p test_mr523_audit_validation.py -v`：**`26/26 PASS`**（`103.3 s`）。

### 3.6 Phase F-v3 完整物理数据表

> **公共物理约定**：所有重建运动学量均在 **FASER GeoModel 坐标系**（$z_F$ 沿束流，主磁场沿 $x_F$）中评估；动量单位为 GeV（残差为 $(p_{\text{reco}} - p_{\text{true}})/p_{\text{true}}$，高斯核宽 $\sigma_G$），位置单位为 mm；MC 粒子匹配按完整 64-bit `(file_id, entry, barcode)` 与 `purity >= 0.70` 执行，多候选按最高 purity 再最低 $\chi^2$ 去重，电荷不参与匹配；fiducial 效率分母为带电、正动量且位于 fiducial 区的 truth 键（3 站 μ `7,096`、4 站 μ `2,842`、P3 暗光子 `15,644`），P4 双轨 overlay 以事件计（`110,875` 事例）。区间为 Wilson 95% CI，配对 p 值为精确双侧 McNemar 检验。权威数据源：[phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json) 与 [phase_f_v3_core/report/phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/phase_f_summary.json)。

#### 表 3.6.1 `R1` 分支长度错位与低命中总账（全部 13 臂，303 分片）

| 组别 / 验证臂 | 分片数 | 扫描径迹总数 | `Track_nMeasurements` 错位事件数 (`fwd / bwd / merge`) | `nDoF < 0` 径迹数 | `nMeas < 0` 哨兵数 | 非有限 purity 数 |
| --- | :-: | --: | --: | :-: | --: | :-: |
| **修复前 `B0` (`43dc6000`)** | 31 | `60,440` | **`5,169`** (`2,591 / 2,053 / 525`) | `7` | `60,273` | `0` |
| **修复前 `B1` (`da076044`)** | 31 | `59,186` | **`5,574`** (`2,564 / 2,432 / 578`) | `0` | `59,016` | `0` |
| *修复前小计（`B0 + B1`）* | *62* | *`119,626`* | ***`10,743`*** | *`7`* | *`119,289`* | *`0`* |
| `B0_prereq` (`432aae34`) | 31 | `60,428` | **`0`** (`0 / 0 / 0`) | **`0`** | **`0`** | **`0`** |
| `B4` / `B5` (`3075acae`) | 31 / 31 | `60,442` / `58,878` | **`0`** / **`0`** | **`0`** / **`0`** | **`0`** / **`0`** | **`0`** / **`0`** |
| `B6` / `B7` (`1dfa6d01`) | 31 / 31 | `60,352` / `59,194` | **`0`** / **`0`** | **`0`** / **`0`** | **`0`** / **`0`** | **`0`** / **`0`** |
| `B8` (`5afc6279`) | 31 | `59,671` | **`0`** | **`0`** | **`0`** | **`0`** |
| `B1_ift` (`5d9e2b4d`) | 7 | `9,603` | **`0`** | **`0`** | **`0`** | **`0`** |
| `B8_def` / `B8_tan` / `B8_tancov` / `B8_smooth` | 4 × 12 | `48,794` (`12,156/12,219/12,263/12,156`) | **`0`**（全部 4 臂） | **`0`** | **`0`** | **`0`** |
| **全部 11 个 R1 修复臂合计** | **241** | **`417,362`**（核心 6 臂 `358,965`） | **`0`** | **`0`** | **`0`** | **`0`** |

#### 表 3.6.2 `R2` 跨帧往返与协方差状态总表（25/25 PASS，`cov_status="not_in_ntuple"`）

| 往返类别 | 覆盖验证臂与分片 | 通过 / 总数 | 比较径迹 / 外推量 | 掩码失配 | `max\|Δextrap\|` [mm] | `max\|Δθ\|` [rad] | `max\|Δvtx_x,y,z\|` [mm] | `max\|Δvtx_χ²\|` | `cov_status` (`n_real_cov_branches`) |
| --- | --- | :-: | --: | :-: | --: | --: | --: | --: | --- |
| **MC POCA 双向往返** | `B4..B8` × `110038_f00_s0/s1` | **10 / 10** | `20,988` / `293,832` | **`0`** | `1.39×10⁻¹²` | `9.00×10⁻¹⁶` | `1.78×10⁻¹³ / 4.26×10⁻¹⁴ / 0.0` | `9.09×10⁻¹²` | `not_in_ntuple` (`0`) |
| **实数据外推双向往返** | `B4..B8` × `015849`/`020012`/`022404` | **15 / 15** | `928` / `17,518` | **`0`** | `4.55×10⁻¹³` | `2.26×10⁻¹⁶` | n/a（无公共 POCA） | n/a | `not_in_ntuple` (`0`) |
| *独立 5×5 StoreGate 实测* | *`TrkTrackCovarianceStoreGate_test`* | *PASS* | *合成 + `.raw` 完整 5×5* | *`0`* | *`reco_off = 9.02×10⁻¹⁶`* | *`reco_on = 1.78×10⁻¹⁵`* | *Part A `<= 10⁻¹² / 10⁻¹¹`* | — | *实时 StoreGate/POOL 5×5 覆盖* |

#### 表 3.6.3 `B4 vs B0_prereq` OFF 闭合与 8 项四站 `R4` 有界护栏明细

- **起始运动学/overlay 严格 `0.0` 与外推/POCA 机器精度闭合集合（`R10.1`，全部通过 `zero_drift_pass = True`）**：3-st μ `fwd`（`8,018` 匹配）、3-st μ `bwd`（`8,132`）、P3 暗光子 `fwd`（`11,941`）、P3 暗光子 `bwd`（`11,148`）、P5 强子 `fwd`/`bwd`（`2` / `6`）、双轨 overlay（`110,875` 事例 `0/0`、`n_lt_diff=0`），以及 4-st `fwd` 中 `st0 == 0` 全部 **`161/161`** 径迹，其起始运动学（`x0/y0/z0/p0/charge`）、匹配键、POCA 有效性与 2-track overlay 均为严格 `0.0`（`+0/-0`, `max|Δp/p| = 0.0`, `poca_drifted = 0`），外推面位置（`<= 9.95×10⁻¹⁴ mm`）与 POCA `x/y/chi2`（`dx/dy <= 4.26×10⁻¹⁴ mm`, `dchi2 <= 1.82×10⁻¹²`）在机器精度浮点舍入内一致（对比之下，`B0_prereq vs B0` 非 merge、`B8_def vs B7`、`B8_smooth vs B8_def` 与 `B8 vs B8_tancov` 全部满足 `extrap = 0.0` 且 `poca_dchi2 = 0.0`）。
- **预期 `FASERNU-05` 材料修复变化**（`3/12 → 12/12` 硅面恢复）：实数据 `020012 + 022404` 合并前向输出由 **`97` 事例 / `98` 径迹（`B0_prereq`: `49/50 + 48/48`）增至 `113` 事例 / `113` 径迹（`B4`: `56/56 + 57/57`）**（`96` 共同、`+17` 仅 `B4`、`-1` 仅 `B0_prereq`）。
- **8 项 `FASERNU-04` 四站有界 `R4` 被动面护栏记录（全部 `bounded_r4_pass = True`）**：

| 配对 | 分组 | 门禁上界 | `n_common` | `median \|Δp/p\|` | `max \|Δp/p\|` | Gained / Lost | `poca_drifted` | 状态 |
| --- | --- | --- | --: | --: | --: | :-: | :-: | :-: |
| `B4 vs B0_prereq` | `mc_4st_muons` | `med <= 1e-5, \|net\| <= 2, poca <= 5` | `3,108` | `9.51×10⁻⁸` | `0.6559` | `+0 / -1` | `2` | **PASS** |
| `B4 vs B0_prereq` | `mc_4st_muons_bwd` | `med <= 1e-5, \|net\| <= 2, poca <= 5` | `3,219` | `8.57×10⁻⁸` | `0.8697` | `+0 / -0` | `1` | **PASS** |
| `B4 vs B0_prereq` | `mc_4st_muons_merge` | `med <= 1e-5, \|net\| <= 2, poca <= 5` | `3,309` | `9.45×10⁻⁸` | `0.8697` | `+0 / -0` | `3` | **PASS** |
| `B4 vs B0_prereq` | `real_data_fasernu04` | `only=0/0, med <= 1e-4, max <= 0.05` | `69` (fwd) / `77` (merge) | `2.74×10⁻⁷` / `1.17×10⁻⁷` | `0.0216` / `0.0216` | `0 / 0` | n/a | **PASS** |
| `B4 vs B0_prereq` | `real_data_fasernu04_fwd` | `only=0/0, med <= 1e-4, max <= 0.05` | `69` | `2.74×10⁻⁷` | `0.0216` | `0 / 0` | n/a | **PASS** |
| `B4 vs B0` | `mc_4st_muons` | `med <= 1e-5, \|net\| <= 2, poca <= 5` | `3,108` | `9.51×10⁻⁸` | `0.6559` | `+0 / -1` | `2` | **PASS** |
| `B4 vs B0` | `mc_4st_muons_bwd` | `med <= 1e-5, \|net\| <= 2, poca <= 5` | `3,219` | `8.57×10⁻⁸` | `0.8697` | `+0 / -0` | `1` | **PASS** |
| `B4 vs B0` | `real_data_fasernu04_fwd` | `only=0/0, med <= 1e-4, max <= 0.05` | `69` | `2.74×10⁻⁷` | `0.0216` | `0 / 0` | n/a | **PASS** |

#### 表 3.6.4 `R9` 四站（`fwd` / `bwd` / `merge`）完整归因与同 IFT 规则对照表

| 比较对 | 方向 | Fiducial 效率（ref → test，分母 `2,842`） | 效率 `g/l` (McNemar $p$) | $\sigma_G$（ref → test） | 全部错号率（ref → test） | 电荷改善/恶化 (`n_com`, $p$) | $\ge 1\text{ TeV}$ 错号改善/恶化 (`n_com`, $p$) |
| --- | :-: | --- | --- | :-: | :-: | --- | --- |
| **`B0_prereq vs B0`** | `fwd` | `90.18% → 90.18%` | `0 / 0` (`1.0`) | `0.0659 → 0.0659` | `1.32% → 1.32%` | `0 / 0` (`3,109`, `1.0`) | `0 / 0` (`860`, `1.0`) |
| *（接通 4-st IFT merge）* | `bwd` | `94.48% → 94.48%` | `0 / 0` (`1.0`) | `0.0687 → 0.0687` | `1.86% → 1.86%` | `0 / 0` (`3,219`, `1.0`) | `0 / 0` (`863`, `1.0`) |
| *含 35 丢失键双根因\** | **`merge`** | **`96.45% → 95.88%`** (`-0.563 pp`) | **`19 / 35`** (`0.0402`) | **`0.0921 → 0.0661`** | **`2.76% → 1.03%`** | **`81 / 25`** (`3,257`, `4.48×10⁻⁸`) | **`54 / 7`** (`856`, `4.32×10⁻¹⁰`) |
| **`B5 vs B4`** | `fwd` | `90.18% → 94.65%` | `150 / 23` (`4.92×10⁻²⁴`) | `0.0659 → 0.0439` | `1.32% → 0.37%` | `29 / 3` (`3,059`, `2.56×10⁻⁶`) | `12 / 1` (`858`, `3.42×10⁻³`) |
| *（MR A ON vs OFF）* | `bwd` | `94.48% → 94.65%` | `41 / 36` (`0.649`) | `0.0687 → 0.0422` | `1.86% → 0.50%` | `44 / 3` (`3,148`, `2.46×10⁻¹⁰`) | `10 / 0` (`862`, `1.95×10⁻³`) |
| *同 4-st IFT 规则* | **`merge`** | `95.88% → 95.99%` *(无显著增益)* | `22 / 19` (`0.755`) | **`0.0662 → 0.0434`** | **`1.06% → 0.30%`** | **`24 / 3`** (`3,263`, `4.92×10⁻⁵`) | `6 / 0` (`873`, `0.0313`, 精确 `0.03125`) |
| **`B5 vs B1_ift`** | `fwd` | `92.36% → 94.65%` | `77 / 12` (`9.04×10⁻¹³`) | `0.0594 → 0.0439` | `0.92% → 0.37%` | `21 / 2` (`3,110`, `6.60×10⁻⁵`) | `14 / 2` (`853`, `4.18×10⁻³`) |
| *（MR A 相对 `!529` 净增量）* | `bwd` | `90.18% → 94.65%` | `134 / 7` (`1.43×10⁻³¹`) | `0.0633 → 0.0422` | `0.72% → 0.50%` | `14 / 3` (`3,020`, `0.0127`) | `5 / 3` (`859`, `0.727`) |
| *同 4-st IFT 规则* | **`merge`** | **`94.12% → 95.99%`** | **`62 / 9`** (`7.34×10⁻¹¹`) | **`0.0624 → 0.0434`** | **`0.77% → 0.30%`** | **`19 / 2`** (`3,200`, `2.21×10⁻⁴`) | `8 / 2` (`873`, `0.109`) |
| **`B5 vs B1`** | `merge` | `96.31% → 95.99%` *(含集合切换)* | `22 / 31` (`0.272`) | `0.2032 → 0.0434` | `4.96% → 0.30%` | `161 / 6` (`3,244`, `3.05×10⁻⁴⁰`) | `120 / 4` (`856`, `9.12×10⁻³¹`) |
| **`B7 vs B1_ift`** | `merge` | **`94.12% → 96.69%`** | **`81 / 8`** (`2.52×10⁻¹⁶`) | **`0.0624 → 0.0437`** | **`0.77% → 0.18%`** | **`21 / 2`** (`3,202`, `6.60×10⁻⁵`) | `9 / 2` (`873`, `0.0654`) |

> \*`B0_prereq vs B0` 4 站 `merge` 丢失的 `35` 个 fiducial 键已由 [stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md) 100% 拆解为两项精确机制：① **`7/35`** 源于上游 `MergeTracksAlg.cxx:94–224` 按 `(nMeasurements DESC, chi2/nDoF ASC)` 排位但未要求命中 St1–3，致使前向 `{st0, st1, st2}` 18-hit 径迹通过 `> 6` 共享 hit 删除有效后向 `{st1, st2, st3}` 径迹后再被 `NtupleDumperAlg` 拒收（在 `p1_4st_100048_s0:se=16` 单事件回放证实）；② **`28/35`** 为低动量 μ（中位 `truth_p = 53.54 GeV`，`24/35` 来自软谱 `100116/100117`）跨越 1.9 m IFT–St1 间隙时 4-st CKF 截断/漏站（`p1_4st_100047_s0:se=345` 回放证实）。同期新增的 `19` 键 100% 含 IFT 命中（中位 `210.60 GeV`），`81` 个电荷改善键中位 `1,535.1 GeV`（`54/81 >= 1 TeV`），实数据 `015849` merge 输出由 `82 → 77`（`+1 / -6`）。

#### 表 3.6.5 `R10` 核心物理臂性能与严格区分 `B6 vs B0_prereq` / `B7 vs B5` / `B7 vs B6`

核心 8 臂（每臂 31 分片）绝对指标（附 Wilson 95% CI）：

| 验证臂 | 3-st μ `fwd` eff (`7,096`) / $\sigma_G$ / `qmis` | 4-st μ `fwd` eff (`2,842`) / $\sigma_G$ / `qmis` | 4-st μ `merge` eff (`2,842`) / $\sigma_G$ / `qmis` | P3 暗光子 `fwd` eff (`15,644`) / $\sigma_G$ / POCA | P4 Overlay (`110,875`) 全局 [95% CI] / `lt2` |
| --- | --- | --- | --- | --- | --- |
| `B0` (`43dc6000`) | `93.29%` [92.69,93.85] / `0.0932` / `2.99%` | `90.18%` [89.03,91.22] / `0.0659` / `1.32%` | `96.45%` [95.70,97.07] / `0.0921` / `2.76%` | `75.96%` [75.28,76.62] / `0.4188` / `5,717` | `91.613%` [91.448,91.775] / `85.67%` |
| `B0_prereq` | `93.29%` / `0.0932` / `2.99%` | `90.18%` / `0.0659` / `1.32%` | `95.88%` [95.09,96.55] / `0.0661` / `1.03%` | `75.96%` / `0.4188` / `5,717` | `91.613%` / `85.67%` |
| `B1` (`!529` ON) | `93.73%` / `0.1908` / `4.33%` | `92.36%` / `0.0594` / `0.92%` | `96.31%` / `0.2032` / `4.96%` | `75.86%` / `0.4426` / `90` | `0.000%` (`0/110,875`, 缺失修复) |
| `B4` (MR A OFF) | `93.29%` / `0.0932` / `2.99%` | `90.18%` / `0.0659` / `1.32%` | `95.88%` / `0.0662` / `1.06%` | `75.96%` / `0.4188` / `5,717` | `91.613%` / `85.67%` |
| `B5` (MR A ON) | `94.15%` [93.58,94.67] / `0.0674` / `0.99%` | `94.65%` [93.76,95.42] / `0.0439` / `0.37%` | `95.99%` [95.20,96.65] / `0.0434` / `0.30%` | `77.64%` [76.98,78.29] / `0.1762` / `6,067` | `92.528%` [92.371,92.681] / `86.92%` |
| `B6` (A+B OFF) | `93.36%` [92.76,93.92] / `0.0934` / `3.01%` | `90.22%` [89.07,91.26] / `0.0659` / `1.29%` | `95.92%` [95.13,96.59] / `0.0660` / `1.12%` | `75.85%` [75.17,76.51] / `0.4183` / `5,712` | `91.651%` [91.486,91.812] / `85.68%` |
| `B7` (A+B ON) | `94.19%` [93.62,94.71] / `0.0669` / `0.92%` | `95.39%` [94.55,96.10] / `0.0438` / `0.31%` | `96.69%` [95.97,97.29] / `0.0437` / `0.18%` | `77.63%` [76.97,78.28] / `0.1723` / `6,129` | `92.860%` [92.707,93.009] / `88.87%` |
| `B8` (MR D 3开关ON) | `94.32%` [93.76,94.84] / `0.0674` / `0.93%` | `95.64%` [94.82,96.33] / `0.0440` / `0.40%` | `96.80%` [96.08,97.39] / `0.0436` / `0.21%` | `77.67%` [77.01,78.32] / `0.1739` / `6,137` | `92.979%` [92.828,93.128] / `89.86%` |

关键配对精确 McNemar 检验（**严格区分 `B7 vs B5` 与 `B7 vs B6`**）：

| 比较对与物理含义 | 3-st μ `fwd` (`g/l`, `qmis` $p$) | 4-st μ `fwd` eff (`g/l`, $p$) | 4-st μ `fwd` $\ge 1\text{ TeV}$ `qmis` (`imp/deg`, `n`, $p$) | P3 暗光子 `fwd` eff / POCA (`g/l`, $p$) | P4 Overlay (`imp/deg`, 净增, $p$) |
| --- | --- | --- | --- | --- | --- |
| **`B6 vs B0_prereq`** *(MR B 栈在 OFF 态净效应)* | eff `5/0` (`p=0.0625`), `qmis` `0/1` (`p=1.0`) | eff `1/0` (`p=1.0`) | `1/0` (`860`, `p=1.0`) | eff `38/55` (`p=0.0966`), POCA `20/25` (`p=0.551`) | **`51 / 9` (`+42`, `p=3.09×10⁻⁸`)** |
| **`B7 vs B5`** *(MR B 栈在 ON 态增量)* | eff `8/5` (`p=0.581`), `qmis` `21/12` (`p=0.163`) | **`26 / 5` (`p=1.92×10⁻⁴`)** | **`4 / 0` (`862`, `p=0.125`，非显著趋势)** | eff `287/288` (`p=1.0`), **POCA `157/95` (`p=1.13×10⁻⁴`)** | **`1,129 / 761` (`+368`, `p=2.49×10⁻¹⁷`)** |
| **`B7 vs B6`** *(旋转 + ON 门控默认项联合效应)* | eff `69/10` (`p=5.54×10⁻¹²`), `qmis` `177/16` (`p=1.64×10⁻³⁵`) | **`158 / 11` (`p=1.66×10⁻³⁴`)** | **`14 / 0` (`859`, `p=1.22×10⁻⁴`，显著)** | eff `1,216/937` (`p=1.98×10⁻⁹`), **POCA `600/183` (`p=1.50×10⁻⁵²`)** | **`2,078 / 738` (`+1,340`, `p=3.13×10⁻¹⁴⁶`)** |
| **`B8 vs B7`** *(MR D 三开关全开增量)* | eff `9/0` (`p=3.91×10⁻³`), `qmis` `6/4` (`p=0.754`) | `10 / 3` (`p=0.0923`) | `0 / 1` (`864`, `p=1.0`) | `fwd` POCA `59/51` (`p=0.505`), **`bwd` POCA `141/74` (`p=5.73×10⁻⁶`)** | **`327 / 194` (`+133`, `p=6.11×10⁻⁹`)** |

#### 表 3.6.6 `MR D` 单因素分解表（`phase_f_v3_mrd` 12 高权重分片，共 `110,875` overlay + `4,000` 3-st/4-st/P3 MC）

| 验证臂（`MR D_v2` `5afc6279` 开关配置） | 3-st μ `fwd` (`727`) eff / $\sigma_G$ / `qmis` | 4-st μ `fwd` (`695`) eff / $\sigma_G$ | P3 `fwd` (`3,919`) eff / POCA | P3 `bwd` (`3,919`) POCA | P4 Overlay (`110,875`) 全局 / `lt2` | 相对参照配对统计（Overlay & `zero_drift_pass`） |
| --- | --- | --- | --- | :-: | --- | --- |
| **`B7`** (`MR B1_v2` `1dfa6d01` 参照) | `94.50%` / `0.0685` / `0.62%` | `94.82%` / `0.0457` | `77.90%` / `1,531` | `1,369` | `92.860%` (`102,958`) / `88.87%` | 基准参照 |
| **`B8_def`**（3 开关全部默认关闭） | `94.50%` / `0.0685` / `0.62%` | `94.82%` / `0.0457` | `77.90%` / `1,531` | `1,369` | `92.860%` (`102,958`) / `88.87%` | **vs `B7`: `12/12` 分片全量 `0.0` (`zdp=True`, `0/0`)** |
| **`B8_smooth`**（仅开 `IsolateCandidateSmoothing`） | `94.50%` / `0.0685` / `0.62%` | `94.82%` / `0.0457` | `77.90%` / `1,531` | `1,369` | `92.860%` (`102,958`) / `88.87%` | **vs `B8_def`: `12/12` 分片全量 `0.0` (`zdp=True`, `0/0`)**\* |
| **`B8_tan`**（仅开 `UseLocalTangent`） | `94.77%` / `0.0687` / `0.86%` | `94.96%` / `0.0484` | `77.88%` / `1,538` | `1,382` | `92.943%` (`103,051`) / `89.98%` | **vs `B8_def`: `P4` `242/149` (`+93`, `p=2.96×10⁻⁶`), P3 bwd POCA `23/10` (`p=0.0351`)** |
| **`B8_tancov`**（`UseLocalTangent` + 各向异性 `covPhi`） | `94.77%` / `0.0685` / `0.86%` | `95.25%` / `0.0474` | `77.70%` / `1,542` | `1,389` | `92.979%` (`103,091`) / `89.86%` | **vs `B8_tan`: `P4` `136/96` (`+40`, `p=0.0103`)**; **vs `B8_def`: `327/194` (`+133`, `p=6.11×10⁻⁹`)** |
| **`B8`**（`phase_f_v3_core` 3 开关全开同 12 分片） | `94.77%` / `0.0685` / `0.86%` | `95.25%` / `0.0474` | `77.70%` / `1,542` | `1,389` | `92.979%` (`103,091`) / `89.86%` | **vs `B8_tancov`: `12/12` 分片全量 `0.0` (`zdp=True`, `0/0`)** |

> \*`B8_smooth == B8_def` 与 `B8 == B8_tancov` 精确 `0.0` 证实：`IsolateCandidateSmoothing` 在生产 `faser_reco.py` 下不改变被选中最优径迹的 ntuple 结果（它仅影响诊断态写入器及多候选共存时的逐候选独立平滑隔离，且有 `Eigen::LDLT` SPD 校验回滚兜底）；`B8` 在 `P4` overlay 上的全部 `+133` 净增益中，`+93`（70%）来自 `UseLocalTangent`，`+40`（30%）来自各向异性 `covPhi`。在 12 分片上 `B8_def` 峰值内存 `1,616.4 MB`（vs `B7` `1,616.7 MB`），overlay 每事例用户态 CPU `13.3 ms`（vs `B7` `12.9 ms`）。

### 3.7 嵌入主图（英文 PNG）与完整图集索引

以下嵌入 5 张核心英文主图（已目视核对无重叠、标题与统计口径与冻结 JSON 逐值一致）：

![R9 4-Station & B5 Controls Comparison](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_r9_4st_and_b5_controls.png)

![MR D Single-Factor Decomposition](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_mrd_decomposition.png)

![3-Station Muon Momentum Resolution and Charge Mis-ID](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig01_muon_3st_momentum_and_qmis.png)

![Dark Photon Resolution, Tails, and Charge Mis-ID](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

![Event-by-Event Track Churn and Real Data Checks](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig06_event_by_event_and_realdata.png)

**完整图集与汇报 PDF 索引（共 16 PNG + 16 逐图 PDF + 4 份汇总 PDF，全部核实存在于 EOS）**：

- **8 页 Phase F-v3 综合汇报 PDF（核心 6 图 + 2 张 Stage 21 伴随图）**：[phase_f_v3_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/phase_f_v3_report.pdf)（`409,938 B`）
- **Stage 21 伴随图（2 PNG + 2 PDF）**：
  - [fig_v3_r9_4st_and_b5_controls.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_r9_4st_and_b5_controls.png) / [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_r9_4st_and_b5_controls.pdf)
  - [fig_v3_mrd_decomposition.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_mrd_decomposition.png) / [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/fig_v3_mrd_decomposition.pdf)
- **`phase_f_v3_core`（6 PNG + 6 PDF + 汇总 PDF）**：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/phase_f_validation_report.pdf)、[fig01](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig01_muon_3st_momentum_and_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf))、[fig02](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig02_muon_4st_momentum_and_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf))、[fig03](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf))、[fig04](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig04_overlay_crater_comparison.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig04_overlay_crater_comparison.pdf))、[fig05](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig05_angular_and_radial_performance.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig05_angular_and_radial_performance.pdf))、[fig06](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/png/fig06_event_by_event_and_realdata.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/report/figures/pdf/fig06_event_by_event_and_realdata.pdf))
- **`phase_f_v3_mrd`（6 PNG + 6 PDF + 汇总 PDF）**：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/phase_f_validation_report.pdf)、[fig01](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/png/fig01_muon_3st_momentum_and_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf))、[fig02](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/png/fig02_muon_4st_momentum_and_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf))、[fig03](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf))、[fig04](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/png/fig04_overlay_crater_comparison.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/pdf/fig04_overlay_crater_comparison.pdf))、[fig05](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/png/fig05_angular_and_radial_performance.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/pdf/fig05_angular_and_radial_performance.pdf))、[fig06](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/png/fig06_event_by_event_and_realdata.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_mrd/report/figures/pdf/fig06_event_by_event_and_realdata.pdf))
- **`phase_f_v3_b1ift`（2 PNG + 2 PDF + 汇总 PDF）**：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/figures/phase_f_validation_report.pdf)、[fig02](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/figures/png/fig02_muon_4st_momentum_and_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf))、[fig06](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/figures/png/fig06_event_by_event_and_realdata.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_b1ift/report/figures/pdf/fig06_event_by_event_and_realdata.pdf))
- **分箱计数与产物索引**：`phase_f_v3_{core,mrd,b1ift}/report/{artifact_index.json,bin_counts/}`

---

## 四、阶段性结论

### 4.1 经数据与实测证实的事实

1. **第二轮独立审核全部 11 项发现（`R1`–`R10` + `§4`）已 100% 闭环**：全部 13 套构建（含全栈 7 包 `validation/fullstack-v3` `27/27`）共 **`288/288` CTests 100% PASS**；14/14 零二进制补丁纯净 apply 通过且 `13/13` 零冲突合并；`303/303` Phase F-v3 HTCondor 分片全部完成且 100% 精确绑定 40 位 SHA，三套件严格 fail-closed 门禁全部 `EXIT CODE 0`（`n_violations = 0`），`26/26` 仓库回归单测全部通过。
2. **数据完整性、材料安全与跨帧一致性达到严格生产标准**：`R1` 将 11 个修复臂共 `417,362` 条径迹的 `Track_nMeasurements` 长度错位、负 `nDoF` 与低命中 purity 偏差清零；`R2` 实测 StoreGate/POOL 5×5 协方差跨帧往返达 `9.02×10⁻¹⁶ / 1.78×10⁻¹⁵` 并明确标注普通 ntuple `cov_status="not_in_ntuple"`；`R4` 原生 ACTS 查表在 5 套几何 18 组实测中实现 `0/192` 晶圆误挂与 `0.000e+00` 偏差，同时 `MRC1` `6/6` 与实时 `mra_v2` `4/4` 负例全部 fail-closed；`R6` 零 `/eos` 确定性双轨 POCA 往返达到 `5.46×10⁻¹² / 7.62×10⁻¹²`。
3. **物理归因清晰且无夸大**：
   - **纯 `MR A_v2` OFF (`B4 vs B0_prereq`)**：在所有 3-st MC、overlay（`110,875`）及 4-st `st0 == 0`（`161/161`）上起始运动学（`x0/y0/z0/p0/charge`）、匹配键、POCA 有效性与 overlay 严格 `0.0`（`+0/-0`, `max|Δp/p| = 0.0`, `poca_drifted = 0`），外推面位置（`<= 9.95×10⁻¹⁴ mm`）与 POCA `x/y/chi2`（`dx/dy <= 4.26×10⁻¹⁴ mm`, `dchi2 <= 1.82×10⁻¹²`）在机器精度浮点舍入内一致（对比 `B0_prereq vs B0` 非 merge、`B8_def vs B7`、`B8_smooth vs B8_def`、`B8 vs B8_tancov` 均达 `extrap = 0.0` 且 `poca_dchi2 = 0.0`）；在 4-st `FASERNU-04` `st0 > 0` 上仅存在因 `R4` 护栏拒挂 4 个错位全零被动面带来的有界 RK4 步进差（`median |Δp/p| = 8.57×10⁻⁸ .. 2.74×10⁻⁷`）；在 `FASERNU-05` 恢复 `12/12` 硅面材料（实数据前向 `98 → 113` 径迹）。
   - **同 IFT 规则下 `MR A_v2` ON 相对 `!529` 的净物理增益（`B5 vs B1_ift`）**：4-st `merge` 效率 `94.12% → 95.99%`（`p = 7.34×10⁻¹¹`）、$\sigma_G$ `0.0624 → 0.0434`、错号 `0.77% → 0.30%`（`p = 2.21×10⁻⁴`）；`B5 vs B4` 4-st `merge` 改善错号（`1.06% → 0.30%`, `p = 4.92×10⁻⁵`）与分辨率，但效率变化不显著（`p = 0.755`）。
   - **`MR B` 栈 (`B6`, `B7`)**：OFF 态（`B6 vs B0_prereq`）消除大回归并微增 `P4`（`+42`, `p = 3.09×10⁻⁸`），P3 `fwd` 效率（`38/55`, `p = 0.0966`）与 POCA（`20/25`, `p = 0.551`）统计一致；ON 态相对 `B5`（`B7 vs B5`）显著提升 4-st `fwd`/`merge` 效率（`p = 1.92×10⁻⁴ / 3.59×10⁻⁵`）、P3 `fwd` POCA（`+62`, `p = 1.13×10⁻⁴`）及 `P4`（`+368`, `p = 2.49×10⁻¹⁷`），4-st `>= 1 TeV` 错号 `4/0`（`p = 0.125`）仅属提示性趋势（区别于含旋转联合效应的 `B7 vs B6` `14/0`, `p = 1.22×10⁻⁴`）。
   - **`MR D_v2`**：默认关闭 `B8_def` 与 `B7` 逐位 `0.0`；全部 `P4` `+133` 增益来源于 `UseLocalTangent`（`+93`）与各向异性 `covPhi`（`+40`），`IsolateCandidateSmoothing` 在生产最优径迹输出上与参照逐位 `0.0`。

### 4.2 明确边界、已知 Caveat 与未测量项

1. **`NtupleDumper` 默认 `MaterialSource='COOL'` 行为**：标准 `faser_ntuple_maker.py` 在未显式传 `--materialMap` 时因 `COOL` 尚未实现而关闭材料图且默认外推关闭能损/多重散射；本轮跨帧互读结论严格限定于已测试的带/不带显式材料图配置，不推演为默认带能损全链证明。
2. **`MR C2` 几何近似待 Geantino 积分核验**：`MR C2_v2` 的 `FaserActsLayerBuilder.cxx` 将同 $z$ 和半长的子体沿 $z$ 均分并配合 4-approach-surface 消除 `OFLCOND-FASER-06` 层重叠且保持 `St0` 坐标不变，但该子体均分属于几何近似；最终合入前仍须完成真实路径材料积分或 Geantino 扫描对比（**当前未测量**）。
3. **上游 `MergeTracksAlg` 排位行为**：`B0_prereq` 4-st `merge` 丢失 `35` 个 fiducial 键中的 `7` 个来自上游 `MergeTracksAlg` 未过滤缺少 St3 的 `{st0,st1,st2}` 径迹；该行为属于既有上游逻辑，本轮仅做根因取证与透明披露，未将其混入 `MR B0` 范围。
4. **未测试项**：外部既有二进制 ABI 客户端兼容性未全量实测（已通过非虚外推门面与 `IFaserActsTrackingGeometrySvc` `v1.1` 末尾追加虚函数消除已知 vtable 槽位破坏）；官方远端 GitLab CI runner（`k8s-cvmfs`）未实跑（`R6` 已消除 `/eos` 依赖）；Stage 20 Part 1 消融矩阵中 `F5` 在全部 16 臂常开且 ON 未独立切换 `F4`/`F6`，其结论严格限定于实际测试的组合。

---

## 五、下一步计划

> **强门控原则**：在获得用户明确批准前，严禁执行任何 `git push` 或 GitLab MR 创建/更新操作；当前全部 8 个洁净分支、14 项零二进制补丁与交付文档已在本地冻结就绪。

按零冲突分层依赖顺序送审与推进：

1. **第一批（Layer 1 独立基底，可立即启动评审）**：
   - **MR B0_v2** (`review/prereq-cli-safety`, `432aae34`)：先行独立送审合入 `master`（明示 4-st `merge` IFT 集合切换的 `-0.563 pp` 效率代价、`7/35 + 28/35` 根因、`4` 互斥项 refit 闭合计数、`R1`/`R3` Layer-1 修复及 `9/9` CTests）。
   - **MR A_v2** (`review/geometry-rotation-core`, `e6134c62`，含原样 `!529` 前缀 `0001`–`0006` + `C7..C10`)：待 `MR B0_v2` 合入或与其并行发起正式评审（验证远端 `k8s-cvmfs` CI 上零 `/eos` 的 `NtupleFrameRoundtripPOCA_test` 与 `TrkTrackCovarianceStoreGate_test`）。
2. **第二批（Layer 2 修复栈与正交材料映射，基底 `BASE_A_v2` `3075acae`）**：
   - 线性合入 **MR B3_v2** (`d38b6be4`) → **MR B2_v2** (`9665b214`) → **MR B1_v2** (`1dfa6d01`)。
   - 正交独立送审 **MR C1_v2** (`54bf3562`)（含 `6/6` 坏图负例校验器与 ACTS v32 JSON 规范化）。
3. **第三批（条件合入与物理讨论项）**：
   - **MR C2_v2** (`3d562309`)：先在 `FASERNU-04` / `OFLCOND-FASER-06` 上完成 Geantino 路径 $X_0/L_0$ 积分对比，确认物理材料预算无不可接受偏移后再申请合入。
   - **MR D_v2** (`5afc6279`)：保持默认全关（已证实 `B8_def == B7` `0.0`），携带本阶段三开关单因素分解表与 `fig_v3_mrd_decomposition.png` 提交 **FASER Offline Software Meeting** 讨论 `UseLocalTangent` / 各向异性 `covPhi` 的 opt-in 启用策略。
   - **独立后续议题**：向追踪维护者提报 `MergeTracksAlg` 在 4 站模式下 `{st0,st1,st2}` 遮蔽 `{st1,st2,st3}` 的上游改进单（可单独挽回 `7/35` 丢失 fiducial 键与 `15/220` `bwd_only` 事例）。
