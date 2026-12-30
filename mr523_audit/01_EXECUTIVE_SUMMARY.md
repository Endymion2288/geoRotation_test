# MR !523 全面审计、第二轮整改（Remediation v3）与 Phase F-v3 验证执行摘要

- **文档编号**：`01_EXECUTIVE_SUMMARY.md`
- **日期**：2026-12-30（Remediation v3 / Stage 21 终版）
- **审计对象**：`faser/calypso` MR `!523`（远端已推送 `ebadaa49` / 本地全量 `92edaf0d`）相对上游 `official/master`（`43dc6000`）与 Draft `!529`（`da076044`，已含 `!533`）
- **核心结论**：原始 `!523`（本地 `104 files, +19,862 / -2,892`, 含 `2.27 MB` 二进制 `.json.gz`）在完成首轮整改与第二轮独立审核（[independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage20_mr523_review/20261230_7118741/independent_review.md)）后，已针对全部 **`R1`–`R10` 及 `§4` 审查发现**完成源码级闭环整改，冻结为 **8 个零冲突、零二进制的独立 MR 栈**（`12/12` 两两合并 + `1/1` 全栈 3-way 合并全部 **`0` 冲突**，见 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)），全部 **13/13 套最终/基线/全栈构建**（含 `validation/fullstack-v3` `c1dbcfc9`、`27/27 PASS` 覆盖全部 7 个改动包）通过纯净 `env -i` 校验与逐构建 CTest（`100% PASS`），仓库验证单测 `tests/test_mr523_audit_validation.py` **`26/26 PASS`**，并在 **Phase F-v3** 全量 **`303/303` 分片**（`v3_core` `248` + `v3_mrd` `48` + `v3_b1ift` `7`）上以 `strict_gates.passed = True`、`0` 违规、`303/303` 40 位 SHA 精确匹配通过验收：
  1. **`R1`–`R6` 源码阻塞项全部关闭**：低命中 `nDoF` 截断、基于实际 `FaserSCT_ClusterOnTrack` 计数的 `t_truthHitRatio` 与 `Track_*` 分支等长同步前移至 `MR B0`（`432aae34`），11 个 R1 修复臂累计 `417,362` 条扫描径迹实现 `0` 错位、`0` `nDoF<0`、`0` 非有限 purity；`R2` 显式区分 ntuple 无协方差分支（`cov_status="not_in_ntuple"`, `n_real_cov_branches=0`）、`10` 组 MC POCA 与 `15` 组实数据外推往返，并由独立 `TrkTrackCovarianceStoreGate_test`、`PocaAndCovarianceBasis_test` 与 `MR B1` 倾斜 wafer 直接 `Trk::Track` refit 单测提供完整 5×5 协方差覆盖；`R3` 最小 Layer-1 writer 安全守卫落地 `MR B0`+`MR A`（`WriterLayer1Safety_test PASS`）；`R4` 原生 ACTS 材料查表（[reviews/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v3.csv) `16` 组合 / `180` 逐面查表行，[validation/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv) `18` 组几何运行 / `204` 审计硅面汇总）确认 `0/192` wafer 错挂与 `4/4` live fail-closed 负例拦截；`R5` 保持 OFF `!geometryRotation` 与 `master` `Acts::VectorHelpers::perp(mom)` 逐位一致；`R6` 实现无 `/eos` 依赖的 `NtupleFrameRoundtripPOCA_test`（`100012-HITS.root` 经 `OverlayRDOAlg` 合成双轨），`/eos` 测试门控在 `-DFASER_ENABLE_EOS_TESTS=OFF`。
  2. **`R7`–`R10` 验证门禁、同规则 4-st 对照与单因素拆解全部闭合**：`R7`/`R8` 强制 303/303 分片 40 位构建 SHA 绑定、4 项互斥 refit 计数闭合、实数据 5 元组事件键与 `b0`/`b1` 追溯校验 manifest；`R9` 新增同 IFT 合并规则对照 `B1_ift`（`5d9e2b4d`），确认 `B5 vs B1_ift` 4-st `merge` 效率 `94.12% → 95.99%`（`p = 7.34×10⁻¹¹`）、$\sigma$ `0.0624 → 0.0434`、`qmis` `0.77% → 0.30%`（`p = 2.21×10⁻⁴`），而 `B5 vs B4` 4-st `merge` 效率 `95.88% → 95.99%`（`p = 0.755`，不宣称效率提升）仅确认电荷改善（`1.06% → 0.30%`, `p = 4.92×10⁻⁵`），并完成 `B0_prereq vs B0` 4-st `merge` 丢失 `35` 个 fiducial 键的逐事例归因（`7/35` 为 `MergeTracksAlg` `{st0,st1,st2}` 遮蔽缺陷，`28/35` 为 1.9 m IFT–St1 间隙软 $\mu$ 损失）；`R10` 缩窄 OFF 闭合表述并精确界定 `R4` 被动面守卫在 `FASERNU-04` 4-st `st0>0` 轨迹上的有界微小增量（`median |Δp/p| = 8.57×10⁻⁸–2.74×10⁻⁷`，而 `st0==0` 与全部 3-st MC/overlay 起始运动学/匹配键/POCA 有效性/overlay 严格 `0.0`，外推/POCA 达机器精度 `<= 9.95×10⁻¹⁴ mm` / `dchi2 <= 1.82×10⁻¹²`），并在 `v3_mrd`（`48` 分片）上完成 `MR D` 单因素拆解（`B8_def == B7` `0.0`、`B8_smooth == B8_def` `0.0`、`B8_tan` 贡献 overlay `+93`、`B8_tancov` 叠加 `+40` 达 `+133` 且与 `B8` 逐位一致）。

---

## 1. 上游基线与第二轮独立审核（`R1`–`R10` + `§4`）关闭总表

- **`official/master` (`43dc6000bddc02c05a5526e468edddfbd5855d93`)**：含 `!530`（4-st）、`!531`、`!532`，不含 ACTS 几何旋转。
- **Draft `!529` (`da076044d19beab5d42c056c2e353efb0aeaf0a4`)**：`6 commits, 33 files, +1,012 / -393`, `0` 二进制（含 `!533`）。
- **原始 `!523`**：远端已推送 `841f0218..ebadaa49`（`11c, 55f, +4,416 / -1,633` + `2.27 MB` `.json.gz`）；本地全量 `dbe925de..92edaf0d`（`26c, 104f, +19,862 / -2,892` + `2.27 MB` `.json.gz`）。

| 审查项 | 第二轮审查核心问题 | Round 2 源码与验证闭环结果（冻结实测证据） | 状态 |
| :-: | --- | --- | :-: |
| **`R1`** | 低命中 `nDoF+5` purity 错算、`Chi2/0` 与 `Track_nMeasurements` 分支不等长 | `MR B0`（`432aae34`）前移 `nDoF` 截断、按 `FaserSCT_ClusterOnTrack` 计数计算 purity 与筛选后同步写入。`B0`（`5,169` 错位、`7` `nDoF<0`）与 `B1`（`5,574` 错位）在全部 11 个修复臂（`417,362` 径迹）降至 **`0` 错位、`0` `nDoF<0`、`0` 非有限 purity**；实测回放 `110038_f00:780`（`3/4 = 0.75`）与 `100047:1712`（`1/3 = 0.333333`）及 `NtupleDumper_LowHitPurityAndBranchSync_test` PASS | **CLOSED** |
| **`R2`** | 25 组往返未测真实协方差（误把 `PreshowerRear` 当 `err`）；4 处参考面基底不统一 | 全部 303 分片显式标记 `cov_status="not_in_ntuple"`（`n_real_cov_branches=0`）；拆分 `10` 组 MC POCA（`max\|ΔExtrap\|=1.39×10⁻¹² mm`, `max\|Δvtx_chi2\|=9.09×10⁻¹²`）与 `15` 组实数据外推（`max\|ΔExtrap\|=4.55×10⁻¹³ mm`）；新增 `TrkTrackCovarianceStoreGate_test`（Part A `≤1e-12/1e-11`, Part B `reco_off=9.021×10⁻¹⁶`, `reco_on=1.776×10⁻¹⁵`）、`PocaAndCovarianceBasis_test` 与 `MR B1` `testDirectTrkRefitTiltedWaferSurfaceBasis` 全部 PASS | **CLOSED** |
| **`R3`** | Layer-1 首批分支可进入不安全诊断 writer | 最小安全守卫落地 `MR B0` + `MR A`；`WriterLayer1Safety_test` 在 `mrb0_prereq`、`mra_v2`、`base_a`、`fullstack_v3` 全部 PASS | **CLOSED** |
| **`R4`** | 跨几何 passive 碰撞 wafer 及全零主动硅层漏检 | `MR A` `C7` 阻断 `sensitive!=0` 碰撞与跨 z 错位被动面并校验正厚度；[validation/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material_v3.csv)（`18` 组几何运行 / `204` 审计硅面汇总；对应 [reviews/material_v3.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v3.csv) `16` 组合 / `180` 逐面查表行）全为 `0.000e+00` 偏差、`0/192` wafer 挂载（`FASERNU-05` `rej_wafer=2`）、`12/12`（`03/04/05/CALONU`）与 `9/9`（`FASER-01`）；`MRC1` `6/6` + live `mra_v2` `4/4` fail-closed 负例拦截 PASS（[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)）；明确记录 `FASER-TB01` 不适用 CKF 材料加载 | **CLOSED** |
| **`R5`** | OFF `loopProtection` 与 `master` `perp(mom)` 不一致 | OFF `!geometryRotation` 保留 `master` `Acts::VectorHelpers::perp(mom)` 逐位一致（`110038_f00:780` & `100047:1712` live 回放验证）；ON 使用物理 `\|p × bHat\|` | **CLOSED** |
| **`R6`** | 必跑 `NtupleFrameRoundtripPOCA_test` 硬依赖 `/eos` | 改为仓内 `100012-HITS.root` 经 `OverlayRDOAlg`（`--hits-pair 0,12`）无 `/eos` 运行（`reco_off=5.457×10⁻¹²`, `reco_on=7.617×10⁻¹²`）；`/eos` `110038` 测试门控在 `-DFASER_ENABLE_EOS_TESTS=OFF` | **CLOSED** |
| **`R7`/`R8`** | 门禁漏检、refit 双算、`b0`/`b1` 缺 manifest、消融构建未区分 | 严格 fail-closed 校验（`26/26` 仓库单测 PASS）；`303/303` 分片 40 位 SHA 精确匹配；4 项互斥 refit 闭合；实数据 5 元组键；补齐 `b0`/`b1` 追溯验证 `build_manifest.json`；明确区分 Part 1 消融构建 `bd4ed9cd`（`ctest_rc=8`, `9/14`）与终版 `MR B1`（`1dfa6d01`, `23/23 PASS`） | **CLOSED** |
| **`R9`** | 4-st `merge` 归因混入集合切换、未披露效率代价 | 新增同 IFT 规则控制臂 `B1_ift`（`5d9e2b4d`）：`B5 vs B1_ift` 确认 `merge` 效率/分辨/电荷三项改善；`B5 vs B4` 诚实报告 `merge` 效率无显著变化（`p=0.755`）、仅电荷显著改善（`p=4.92×10⁻⁵`）；完整归因 `B0_prereq vs B0` `-0.563 pp`（`35` 丢失键 = `7` `MergeTracksAlg` 遮蔽 + `28` 1.9 m 间隙软 $\mu$） | **CLOSED** |
| **`R10`/`§4`** | 过宽零漂移声明、`MR D` 缺单因素拆解、`fullstack` 未实测、补丁空白/`f`-string/`iseed` | 缩窄 OFF 闭合口径并界定 `R4` 4-st 有界增量；完成 `MR D` 4 臂单因素拆解（`v3_mrd` `48` 分片）；编译并全过 `validation/fullstack-v3`（`c1dbcfc9`, `27/27 PASS`）；准确记录 `12/14` 补丁严格空白 PASS 与 `!529` 前缀空白行数、修复 `faser_ntuple_maker.py:160,225` 缺 `f`-prefix、修正 `iseed` 归属与 `MR C2` z-subdivision 物理验证前提 | **CLOSED** |

---

## 2. Draft `!529`（实测臂 `B1` / `B1_ift`）阻塞性缺口与新栈修复对照

在 Phase F-v3（`303/303` 分片）中，上游 Draft `!529`（`B1` 与同 IFT 规则控制臂 `B1_ift`）仍存在 5 类阻断生产的实测故障，均已被 `MR B0 + MR A`（`B5`）与 `MR A+B`（`B7`）彻底消除：

| 缺口类别 | `!529` (`da076044`) 根因 | Phase F-v3 实测后果（`B1` / `B1_ift` vs `B0`） | 新栈解决方式（`B5` / `B7`） |
| --- | --- | --- | --- |
| **未旋转材料图 & 磁场变换缺陷** | 直接读取未旋转 CVMFS 材料图；`FASERMagneticFieldWrapper` 缺少 `.linear()` 矢量旋转与梯度保护 | 3-st 单 $\mu$ $\sigma(\Delta p/p)$ 恶化至 `0.1908`（`B0` `0.0932`）；`qmis(≥1T)` `7.41% → 13.02%`；`ERROR` 暴增至 `308,100`；即使接通 IFT 合并规则，`B1_ift` 4-st `merge` 效率仍仅 `94.12%`、$\sigma = 0.0624$、`qmis = 0.77%` | `MR A` 内存旋转材料装饰器 + 磁场线性变换：`B5` 3-st $\sigma = 0.0674$, `qmis(≥1T) = 1.99%`，4-st `merge` `95.99%` / $\sigma = 0.0434$ / `qmis = 0.30%`；`B7` `ERROR` 降至 `5,968` |
| **`Trk::Track` 留在旋转系** | `CreateTrkTrackTool` 将 ACTS 旋转系参数写入持久化 `Trk::Track`，下游坐标系错配 | `P3` 暗光子有效 POCA 崩塌 `98.4%`（`5,717 → 90`）；`P4` 2-track overlay 归零（`91.613% → 0.000%`） | `MR A` Option II 持久化契约 + 非虚外推门面：`B5` POCA `6,067`、overlay `92.528%`；`B7` POCA `6,129`、overlay `92.860%` |
| **ConfigFlags、CLI 崩溃与 `R1`/`R3` 缺陷** | 未注册 `TrackingGeometry.ActsGeometryRotation`；沿用 `faser_reco.py:211`、`DoOverflowFilter`、4-st `merge` CLI、`Track_nMeasurements` 错位与 writer 未防护 | `faser_reco.py` `27/27` 崩、`faser_ntuple_maker.py` `27/27` 崩；`B1` `5,574` 个分支错位事件；`4-st merge` IFT `0.00%` | `MR B0` + `MR A` 实现 `0/0/0` 原生 CLI 崩溃、`0` 分支错位、`0` `nDoF<0`、`WriterLayer1Safety_test PASS`、`4-st merge` IFT `98.01%–98.53%` |
| **`FASERNU-05` 仅 `3/12` 材料覆盖 & `R4` 碰撞** | 按 GID 精确匹配在 `FASERNU-05` 漏挂 9 层，且 `vol=26/28\|lay=2\|sen=1` 碰撞 silicon wafer | `FASERNU-05` 仅 3/12 覆盖且无防错拦截 | `MR A` `C7` Option 2B-Slim + `R4` 守卫：`FASERNU-03/04/05/CALONU` `12/12`、`FASER-01` `9/9`、`0/192` wafer 挂载、`4/4` live 负例 fail-closed |
| **极点先验未适配赤道 & 独立追踪缺陷** | 旋转态沿用未旋转极点先验 `covPhi = 0.1089 rad²`（膨胀后）；遗留 `CKF2`/Seeding/Fitter/Writer 缺陷 | 3-st `left<0.5 = 10.07%`；后向 4-st 效率跌至 `90.18%` | `MR A` 赤道各向同性先验 `covPhi = 8.41×10⁻⁶ rad²`（`scale=100`）+ `MR B3/B2/B1` 证据门控修复：`B7` 4-st `fwd` `95.39%`、`bwd` `95.32%`、`merge` `96.69%`、`qmis(≥1T) = 0.35%` |

---

## 3. 最终 8-MR 零冲突拆分拓扑、Exact SHAs 与 13/13 构建总表

全部最终分支位于 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`（共享对象库 `/eos/home-x/xcheng/FASER/calypso/.git`，`0` 个 0 字节对象），**`0` 二进制文件**。Diffstat 逐字取自 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)：

| MR / 集成节点 | Git 分支 | 基底 → 最终 SHA | Commits / Files / Diffstat | 相对本地 `!523` 增行削减 | 构建名 & 逐构建 CTest (`100% PASS`) | 角色与合入层级 |
| --- | --- | --- | --- | --: | --- | --- |
| **Baseline `B0`** | `official/master` | `43dc6000` | 基线 | — | `b0_master_43dc6000` **`41/41 PASS`** | 上游 `master`（已补齐追溯验证 `build_manifest.json`） |
| **Baseline `B1`** | Draft `!529` | `43dc6000` → `da076044` | `6c, 33f, +1,012 / -393` | `-94.9%` | `b1_mr529_da076044` **`42/42 PASS`** | 上游 `!529`（已补齐追溯验证 `build_manifest.json`） |
| **MR B0** | `review/prereq-cli-safety` | `43dc6000` → `432aae34` | `1c, 25f, +1,624 / -223` | **`-91.8%`** | `mrb0_prereq` **`9/9 PASS`** | **Layer 1（直接对 `master`）**：零漂移前置 CLI（含 `faser_ntuple_maker.py:160,225` `f`-string、`DoOverflowFilter`、4-st `merge`）、`R1` 低命中/分支同步、`R3` Layer-1 writer 安全守卫、`CKF2` 4 项互斥 refit 计数 |
| **MR A** | `review/geometry-rotation-core` | `43dc6000` → `e6134c62`<br>*(`C7=5fcf7554`, `C8=47e43513`, `C9=1b627b1b`, `C10=e6134c62`)* | `10c, 69f, +6,831 / -934`<br>*(vs `!529`: `4c, 65f, +6,240 / -962`; 生产 `C7..C9`: `49f, +2,326 / -921`)* | **`-65.6%`**<br>*(生产 **`-88.3%`**)* | `mra_v2` **`15/15 PASS`** | **Layer 1（提向 Draft `!529`）**：保留 `!529` 前 6 个 commit；Option II GeoModel 持久化、非虚外推门面、`R2` 基底与 StoreGate 单测、`R3` 安全守卫、`R4` 主动/被动材料硬校验、`R5` OFF `perp(mom)`、`R6` 无 `/eos` POCA CTest |
| **BASE_A** | `integration/base-a` | `43dc6000` → `3075acae` | `12c, 78f, +7,979 / -1,024` | `-59.8%` | `base_a` **`17/17 PASS`** | 内部 Layer 1 零冲突集成基底（`B0 + A`，`0` 冲突） |
| **`B1_ift` 控制臂** | `validation/b1-ift-control` | `da076044` + `432aae34` → `5d9e2b4d` | 内部 `R9` 验证控制分支 | — | `b1_ift` **`10/10 PASS`** | 仅用于 `R9` 同 IFT 合并规则对照（含 1 个内部验证提交 `5d9e2b4d` 加 2 处防崩溃守卫，不改 `da076044` 重建物理） |
| **MR B3** | `review/tracking-bugfix-writers` | `3075acae` → `d38b6be4` | `1c, 21f, +3,433 / -1,807` | `-82.7%` | `mrb_writers_v2` **`21/21 PASS`** | **Layer 2（B 栈第 1 环）**：4 个 ACTS 诊断 Writer 加固、`TruthPDGHelpers`（`TruthUtils/AtlasPID` + `Acts::findMass`）、旋转运动学与单测 |
| **MR B2** | `review/tracking-bugfix-seeding` | `d38b6be4` → `9665b214` | `1c, 10f, +1,493 / -445` | `-92.5%` | `mrb_seeding_v2` **`22/22 PASS`** | **Layer 2（B 栈第 2 环）**：`CircleFit`/Seeding MT 线程安全、共线回退、`iseed` 种子传播修复与 `CKF2` `<= 12` 2-station 鬼径迹剪枝 |
| **MR B1** *(== `validation/mra-plus-mrb`)* | `review/tracking-bugfix-fitter` | `9665b214` → `1dfa6d01` | `1c, 14f, +2,252 / -189`<br>*(B 栈合计 `39f, +7,178 / -2,441`)* | `-88.7%` | `mra_plus_mrb_v2` **`23/23 PASS`** | **Layer 2（B 栈第 3 环）**：ON-only Fitter/Prior 门控修复、4-st IFT `station == 0`、预更新创新 $\chi^2$ outlier 判定与 `R2` 倾斜 wafer 直接 `Trk::Track` refit |
| **MR C1** | `review/material-map-mapping` | `3075acae` → `54bf3562` | `1c, 21f, +2,332 / -350` | **`-88.3%`** | `mrc1_mapping` **`20/20 PASS`** | **Layer 2（正交于 B 栈）**：旋转材料映射/Writer 线程安全、配置接线、ACTS v32 JSON 行主序写出与 `R4` 负例 validator 强化 |
| **MR C2** | `review/material-map-geometry` | `3075acae` → `3d562309` | `1c, 8f, +422 / -78` | **`-97.9%`** | `mrc2_geometry` **`17/17 PASS`** | **Layer 2（正交于 B 栈 & C1）**：消除被动体几何重叠、保持 Station 0 `approach == 1` 材料面位置与 `shared_ptr` 所有权修复（z-subdivision 需后续 Geantino 材料积分验证） |
| **MR D** | `review/optional-features` | `1dfa6d01` → `5afc6279`<br>*(`D1=4ed8a21f`, `D2=5afc6279`)* | `2c, 11f, +771 / -10` | **`-96.1%`** | `mrd_v2` **`24/24 PASS`** | **暂缓提交（Defer / Opt-in）**：`UseLocalTangent`、`SeedBFieldTesla`、各向异性 `covPhi` 与 `IsolateCandidateSmoothing`（`Eigen::LDLT` SPD 回退） |
| **FULL_STACK** | `validation/fullstack-v3` | `43dc6000` → `c1dbcfc9`<br>*(tree `8257c665bd11`)* | `20c, 124f, +18,181 / -3,402` | `-8.5%` | `fullstack_v3` **`27/27 PASS`** | **全 8-MR 实际集成构建验证**：覆盖全部 7 个改动包（`0` 冲突编译 + 全部 27 项 CTest 100% PASS） |

---

## 4. 核心物理与工程验证结论（Phase F-v3：`303/303` 分片）

完整数据表、单事件重放、逐面材料查表、`R9` 控制臂与 `MR D` 4 臂单因素拆解见 [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md)，跨套件权威汇总见 [phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json)。下表汇总核心 8 臂（`v3_core` `248/248`）及 `B1_ift`（`7/7`）核心物理指标（FASER GeoModel 坐标系，Majority-Hit Purity $\ge 0.70$，忠实效率严格取 `matched ∩ fiducial`）：

| 验证臂 | 3-st Muons (`10k`) fid / $\sigma$ / `left<0.5` / `qmis(≥1T)` | 4-st Muons `fwd` (`4k`) fid / $\sigma$ / `qmis(≥1T)` | 4-st `merge` (`4k`) fid / $\sigma$ / `qmis(≥1T)` / IFT | Dark Photons `P3` (`8k`) fid / $\sigma$ / `left<0.5` / `qmis(≥1T)` / POCA | 2-Track Overlay `P4` (`110,875` ev) global / crater / `<2mm` | `R1` 错位 / `CKF2` Refit 失败回退 / CLI 崩溃 |
| --- | --- | --- | --- | --- | --- | --- |
| **`B0`** (`43dc6000` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `96.45%` / `0.0921` / `2.76%` (`6.42%`) / `0.00%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | `5,169` / n/a / `27/3/0` |
| **`B0_prereq`** (`432aae34` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `95.88%` / `0.0661` / `1.03%` (`1.15%`) / `98.01%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | **`0`** / `1/1` / `0/0/0` |
| **`B1`** (`da076044` ON) | `93.73%` / `0.1908` / `10.07%` / `4.33%` (`13.02%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) | `96.31%` / `0.2032` / `4.96%` (`14.02%`) / `0.00%` | `75.86%` / `0.4426` / `32.96%` / `13.19%` (`19.80%`) / **`90`** | **`0.000%` / `0.00%` / `0.00%`** | `5,574` / n/a / `27/3/27` |
| **`B1_ift`** (`5d9e2b4d` ON, 4-st 对照) | *(仅跑 7 个 4-st 分片)* | `92.36%` / `0.0594` / `0.92%` (`2.22%`) | `94.12%` / `0.0624` / `0.77%` (`1.15%`) / `98.15%` | *(未跑 3-st)* | *(未跑 P4)* | **`0`** / `1/1` / `0/0/0` |
| **`B4`** (`3075acae` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `95.88%` / `0.0662` / `1.06%` (`1.15%`) / `98.01%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | **`0`** / `1/1` / `0/0/0` |
| **`B5`** (**`3075acae` ON**) | `94.15%` / `0.0674` / `1.94%` / `0.99%` (`1.99%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) | `95.99%` / `0.0434` / `0.30%` (`0.46%`) / `98.30%` | `77.64%` / `0.1762` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `92.528%` / `93.55%` / `86.92%` | **`0`** / **`0/0`** / `0/0/0` |
| **`B6`** (`1dfa6d01` OFF) | `93.36%` / `0.0934` / `5.21%` / `3.01%` (`7.49%`) | `90.22%` / `0.0659` / `1.29%` (`2.20%`) | `95.92%` / `0.0660` / `1.12%` (`1.26%`) / `97.98%` | `75.85%` / `0.4183` / `39.34%` / `10.58%` (`17.56%`) / `5,712` | `91.651%` / `92.74%` / `85.68%` | **`0`** / `1/1` / `0/0/0` |
| **`B7`** (**`1dfa6d01` ON**) | `94.19%` / `0.0669` / `1.35%` / `0.92%` (`1.69%`) | `95.39%` / `0.0438` / `0.31%` (`0.35%`) | `96.69%` / `0.0437` / `0.18%` (`0.34%`) / `98.53%` | `77.63%` / `0.1723` / `11.29%` / `2.92%` (`4.57%`) / `6,129` | `92.860%` / `93.75%` / `88.87%` | **`0`** / **`0/0`** / `0/0/0` |
| **`B8`** (**`5afc6279` ON+D**) | `94.32%` / `0.0674` / `1.30%` / `0.93%` (`1.60%`) | `95.64%` / `0.0440` / `0.40%` (`0.58%`) | `96.80%` / `0.0436` / `0.21%` (`0.34%`) / `98.50%` | `77.67%` / `0.1739` / `11.51%` / `3.00%` (`4.68%`) / `6,137` | `92.979%` / `93.68%` / `89.86%` | **`0`** / **`0/0`** / `0/0/0` |

### 关键发现（严格区分事实、统计强度与适用范围）
1. **精确缩窄后的 OFF 闭合结论（事实，`R10`）**：
   - **严格 `0.0` 与机器精度 OFF 闭合（`R10.1`）**：`B0_prereq vs B0` 在全部非 merge、非 R1 组（3-st/4-st `fwd`/`bwd`、`P3`、`P4` `110,875`、`P5`、`015849 fwd`、`FASERNU-05`），以及 `B8_def vs B7`、`B8_smooth vs B8_def`、`B8 vs B8_tancov`（`12/12` 分片）均为全字段严格 `0.0`（含 `extrap = 0.0`、`poca_dchi2 = 0.0`）；`B4 vs B0_prereq` 在全部 3-st MC（`8,018` / `8,132` / `11,941` / `11,148` 共同匹配键）、`P4` overlay（`110,875`）及 4-st `st0==0` 前向径迹（`161/161`）上起始运动学（`x0/y0/z0/p0/charge`）、匹配键、POCA 有效性与 2-track overlay 严格 `0.0`（`+0/-0`, `max|Δp/p| = 0.0`, `poca_drifted = 0`），而外推面位置（`<= 9.95×10⁻¹⁴ mm`）与 POCA `x/y/chi2`（`dx/dy <= 4.26×10⁻¹⁴ mm`, `dchi2 <= 1.82×10⁻¹²`）在机器精度浮点舍入内一致。
   - **明确有界的 `R4` 材料守卫增量（`B4 vs B0_prereq`）**：除预期修复 `FASERNU-05`（`3/12 → 12/12`，实数据前向径迹 `98 → 113`）外，`MR A C7` 拒绝了 `FASERNU-04` 上 4 个跨 z 错位的全零被动材料面（`vol=4,7,8,10`, `dz = -21..-1604 mm`），仅对穿越 `z ∈ [-1800.4, -1630.9] mm` 的 4-st `st0>0` 轨迹移除 4 次无效 Navigator 步停，引起极微小的浮点步进差（`median |Δp/p| = 8.57×10⁻⁸–2.74×10⁻⁷`，4-st `merge` 效率 `95.88% → 95.88%`、`σ 0.0661 → 0.0662`，`bwd`/`merge` `0` 丢失、`fwd` `1` 非 fiducial 匹配丢失）。
2. **`R9` 4-station 同规则对照与效率代价归因（事实）**：
   - 在相同 IFT 合并规则下，`B5 vs B1_ift` 实现 4-st `merge` 效率 `94.12% → 95.99%`（`+62/-9`, `p = 7.34×10⁻¹¹`）、$\sigma$ `0.0624 → 0.0434`、`qmis` `0.77% → 0.30%`（`19/2`, `p = 2.21×10⁻⁴`）；`B7 vs B1_ift` 进一步达 `96.69%`（`+81/-8`, `p = 2.52×10⁻¹⁶`）。
   - `B5 vs B4` 4-st `merge` 效率 `95.88% → 95.99%`（`+22/-19`, `p = 0.755`），**不宣称 `merge` 效率提升**，仅确立电荷改善（`1.06% → 0.30%`, `24/3`, `p = 4.92×10⁻⁵`）；4-st `fwd` 则同步提升效率（`+150/-23`, `p = 4.92×10⁻²⁴`）与电荷（`29/3`, `p = 2.56×10⁻⁶`）。
   - `B0_prereq vs B0` 4-st `merge` 效率下降 `-0.563 pp`（`19/35`, `p = 4.02×10⁻²`）而电荷大幅改善 `81/25`（`p = 4.48×10⁻⁸`，`81` 个改善键中位动量 `1.54 TeV`）；`35` 个丢失 fiducial 键由 [stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md) 全部定位为：`7/35` 源自 `MergeTracksAlg` 按 `(nMeas, chi2/ndof)` 排序使 `{st0,st1,st2}` 前向径迹遮蔽有效 `{st1,st2,st3}` 后向径迹，`28/35` 源自软 $\mu$（中位 `53.5 GeV`）穿越 1.9 m IFT–St1 间隙时的 4-st 寻迹损失。
3. **`B7 vs B5`、`B7 vs B6` 与 `MR D` 单因素拆解（事实，`R10`）**：
   - `B7 vs B6`（旋转 + ON 先验/门控修复联合效应）在全样本高度显著，含 4-st `fwd ≥1 TeV` 电荷 `14/0`（`p = 1.22×10⁻⁴`）与 `P4` `+1,340`（`p = 3.13×10⁻¹⁴⁶`）。
   - `B7 vs B5`（旋转态下 `MR B` 净增益）在 `P4`（`1,129/761`, `+368`, `p = 2.49×10⁻¹⁷`）、4-st `fwd`/`merge` 效率（`p = 1.92×10⁻⁴` / `3.59×10⁻⁵`）与 `P3` POCA（`p = 1.13×10⁻⁴`）显著；4-st `fwd ≥1 TeV` 电荷 `4/0`（`p = 0.125`）**非 $\alpha=0.05$ 显著，严禁与 `B7 vs B6` 混淆**。
   - `MR D` 实测 4 臂单因素拆解（`v3_mrd`, `48/48` 分片）证实：`B8_def` 与 `B7` 在全部 12 分片严格 `0.0` 一致（证明默认全关零开销零漂移）；`B8_smooth` 与 `B8_def` 严格 `0.0` 一致（单候选隔离平滑无独立物理漂移）；`P4` `+133` 增益完全来自 `UseLocalTangent`（`B8_tan`: `+93`, `242/149`, `p = 2.96×10⁻⁶`）与各向异性 `covPhi` 叠加（`B8_tancov`: 再增 `+40`, `136/96`, `p = 0.0103`，且 `B8 == B8_tancov` 严格 `0.0`），但伴随 `P3` `qmis` 轻微趋弱（`0/6`, `p = 0.0312`），充分支持 `MR D` **暂缓默认启用（Defer）**。

---

## 5. 推荐合入顺序与下一步行动

1. **推送前规范化新增提交的 Git Author 身份**（仅重写新增提交，严格保留 `!529` 前 6 个 commit `4af9b1df..da076044` 的原署名，命令见 [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md)）。
2. **第 1 批合入（Layer 1，并行审阅、`0` 冲突）**：
   - 将 `MR B0`（`432aae34`，`+1,624 / -223`）直接送审至 `official/master`（含 `R1`/`R3` 前移修复与 `9/9` CTest）；
   - 将 `MR A` 新增 4 个提交 `C7..C10`（`da076044..e6134c62`，生产 `+2,326 / -921`）叠加至 Draft `!529`（含 `R2`/`R3`/`R4`/`R5`/`R6` 全套闭环与 `15/15` CTest）。
3. **第 2 批合入（Layer 2，基于 `BASE_A` `3075acae`，全栈 `c1dbcfc9` 已实测 `27/27 PASS`）**：
   - 按序合入追踪修复栈 `MR B3`（`d38b6be4`）→ `MR B2`（`9665b214`）→ `MR B1`（`1dfa6d01`）；
   - 并行合入 `MR C1`（`54bf3562`）与 `MR C2`（`3d562309`）；`MR C2` 的 z-subdivision 在发布新原生旋转材料图前须配合 Geantino 路径材料积分检验。
4. **暂缓项**：`MR D`（`5afc6279`）保持 opt-in 研究分支，不默认启用。

---

## 关联交付物索引

- [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md) — 全文件审计台账
- [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) — 上游 `!529`/`!530`/`!531`/`!533`/`!534` 重叠分析
- [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md) — 追踪、Seeding、Fitter 与 Writer 缺陷目录
- [05_MR_REORGANIZATION_PLAN.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/05_MR_REORGANIZATION_PLAN.md) — 8-MR 零冲突拓扑、精确 SHA 与依赖矩阵
- [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md) — Phase F-v3（`303/303` 分片）、`R1`–`R10` 闭环验证与完整图集报告
- [07_GEOMETRY_ROTATION_MR_DESCRIPTION.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/07_GEOMETRY_ROTATION_MR_DESCRIPTION.md) — MR A 英文 GitLab MR 文案
- [08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md) — MR B0 / B3 / B2 / B1 / C1 / C2 / D 英文 GitLab MR 文案
- [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) — FASER Offline Software Meeting 英文汇报简报
- [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md) — Round 2 精确 SHA、13 套构建、CTest、HTCondor 与单测复现手册
- [patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches) — 14 份已校验零二进制导出补丁
- [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md) — 精确 Git diffstat、零冲突合并矩阵与补丁清单
- [phase_f_v3_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_cross_suite_summary.json) — Phase F-v3 303 分片跨套件权威数值摘要
- [phase_f_v3_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v3_core/plots/phase_f_v3_report.pdf) — Phase F-v3 多页汇总图集 PDF
