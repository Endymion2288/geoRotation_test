# MR !523 全面审计、第三轮整改（Remediation v3 / Round 3）与 Phase F-v4 验证执行摘要

- **文档编号**：`01_EXECUTIVE_SUMMARY.md`
- **日期**：2026-12-31（Remediation v3 / Round 3 终版）
- **审计对象**：`faser/calypso` MR `!523`（远端已推送 `ebadaa49` / 本地全量 `92edaf0d`）相对上游 `official/master`（`43dc6000`）与 Draft `!529`（`da076044`，已含 `!533`）
- **核心结论**：原始 `!523`（本地 `104 files, +19,862 / -2,892`, 含 `2.27 MB` 二进制 `.json.gz`）在完成第二轮（`R1`–`R10` + `§4`）与第三轮独立审核（[independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md)）整改后，已针对全部 **`P1-1`–`P1-4`、`§2`、`P2-1`、`P2-2` 与 `P3` 审查发现**完成源码与验证双闭环，冻结为 **8 个零冲突、零二进制的独立 MR 栈**（`12/12` 两两合并 + `1/1` 全栈 3-way 合并全部 **`0` 冲突**，见 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)），全部 **13/13 套最终/基线/全栈构建**通过纯净 `env -i` 校验与逐构建 CTest（13 套构建实测合计 **`289/289 PASS`**，含独立 `MR A` `3407af97` **`16/16 PASS`** 与 `validation/fullstack-v3` `e92eed79` **`27/27 PASS`** 覆盖全部 7 个改动包），仓库 fail-closed 门禁回归单测 `tests/test_mr523_audit_validation.py` **`34/34 PASS`**（含全部 7 项 `P1-4` 故障注入），并在 **Phase F-v4** 全量 **`310/310` 分片**（4 套套件：`v4_core` `248` + `v4_mrd` `48` + `v4_b1ift` `7` + `v4_aligned_mat` `7`）上以 `strict_gates.passed = True`、`cross_suite_strict_gates.passed = True`、`0` 违规、`310/310` 40 位 SHA 精确匹配通过验收：
  1. **`P1-1` 独立 `MR A` 彻底解除对 `MR B0` 的前置依赖**：`MR A`（`3407af97`，`C7..C10`）现已直接纳入与 `MR B0` 逐字节一致的 `R1` `NtupleDumperAlg.cxx` 修复及 `NtupleDumper_LowHitPurityAndBranchSync_test`（`CMakeLists.txt` 采用 `if(NOT TARGET NtupleDumperTestComponents)` 零冲突守卫，确保 `MR B0 x MR A` 仍以 **`0` 冲突**合并出精确 `BASE_A` 树 `895e37f124c5`）。独立 `mra_v2` 安装 live 回放（[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)）实测 `110038_f00:780` `bwd` cand 2 为 `3/4 = 0.75`（`nDoF = 0.0`），`100047:1712` `bwd` 为 `1/3 = 0.333333`（`nDoF = 0.0`）、`fwd` 为 `longTracks = 0, []/[]`（`0` 分支错位）；Phase F-v4 全部 **12 个 R1 修复臂**累计 **`427,196` 条扫描径迹**实现 **`0` 错位、`0` `nDoF<0`、`0` 非有限 purity**。
  2. **`P1-2` 精确 GID 与 fallback 统一硅面横向中心及元数据硬校验**：`TransformingJsonMaterialDecorator.h` 通过 `isValidCenteredSiliconMeta` 统一校验精确 GID 与 fallback 路径（`|x|,|y| <= 1 mm`、`|dz| <= 5 mm`、`!hasPolarBinning`、`PlaneSurface`，且仅无分箱时允许 `HomogeneousSurfaceMaterial`）；`FaserActsGeometryBoundary_test.py` `R4 neg3`（`+250 mm` x 平移）与 `FaserActsFrameTransforms_test.cxx` `Case N1..N5` 全部 PASS；live `mra_v2`（`3407af97`）对 `+250 mm` x 平移坏图 `rc = 1` fail-closed（`11/12` `FATAL`），`mrc1_mapping`（`8c44ff7f`）同坏图 `rc = 1` `INVALID`（见 [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)）。
  3. **`P1-3` 修复 `B1_ift` 旋转系读出与坐标系自检**：`worker_phase_f.sh` 对 `b1_compat_ntup=True` 独立探测原生 CLI 后，无条件使用 `run_upstream_ntuple_compat.py --inject-b1-rot` 生成分析 PHYS 并记录 `ntup_readout_mode="inject_b1_rot"`、`ntup_readout_acts_rotation=True`。Phase F-v4 `phase_f_v4_b1ift`（`7/7` 分片）实现 `all_frame_sanity_pass = True`、`median|z0| ~ 1890–1894 mm`、`frac(rmax<95) = 0.70–0.82`（MC）、`frac_all_extrap_sentinel = 0.0`、`ERROR` 由 `48,118` 骤降至 `930`，且 **`B1_ift vs B1` 在全部 `3,149` 条 `fwd` 与 `3,040` 条 `bwd` 共同匹配径迹上严格 `0.0` 一致**（`max|dx0| = |dy0| = |dz0| = |Δp/p| = 0.0`）。
  4. **`P1-4` & `§2` 收紧四站 OFF 门禁、补齐对齐材料图对照 `B0_prereq_aligned_mat` 并公开完整四站尾部表**：
     - **`B4 vs B0_prereq_aligned_mat`**（`phase_f_v4_aligned_mat` `7/7` 分片，采用仅移除 4 个零厚度被动条目 `(4,1,1),(7,1,1),(8,2,1),(10,2,1)` 的 `material-maps-alma9-no4passive.json`，SHA-256 `31342054...`，42/42 bin `thickness == 0`）：在全部 `3,108` `fwd` / `3,219` `bwd` / `3,309` `merge` MC 径迹与 Run `015849` `69/69` `fwd` + `77/77` `merge` 上实现**起始运动学严格 `0.0`、`0` 增删、`0` 变号、`0` 外推掩码差异、`0` POCA 得失/漂移**（`max|dExtrap| <= 1.14×10⁻¹³ mm`），单因素证实四站 OFF 尾部差异全部源自该 4 个错位全零被动面。
     - **完整披露 `§2` 四站 `B4 vs B0_prereq` 方向尾部表与 `st0==0` 精确计数**（`fwd` `259/259` 相等 [224 fiducial]、`bwd` `3/160` 改变、`merge` `1/66` 改变，明确说明 `st0==0` 不排除后向径迹穿越 `z ∈ [-1800.4, -1630.9] mm`），并升级 `_evaluate_bounded_r4_gate` + `summarize_phase_f_v3.py --strict` 非零 fail-closed 退出（`34/34` 单测覆盖全部 7 项故障注入）。
  5. **`P2-1`、`P2-2` & `P3` 精确口径修订**：`MR D` 全量 NPZ 逐元素核对证实 `B8_def vs B7` 为 **`0 / 3,250,073`** 元素（`1,880` 数组 `100%` 逐字节一致），而 `B8_smooth vs B8_def` 存在 `1 / 3,250,073`（`bwd_trk_rmax` `0.01073 mm`）、`B8 vs B8_tancov` 存在 `3 / 3,257,456`（`2 bwd + 1 fwd`, `rmax <= 0.585 mm`），起始运动学/动量/电荷/POCA/P4 overlay 均严格 `0.0`（与 `AGENTS.md` 已知 `rmax` smoothing 元数据变化一致）；`TrkTrackCovarianceStoreGate_test` Part B 精确界定为在 `3` 条存活 POOL 径迹上检验 5×5 与 2×2 外推协方差缩放差（`9.021×10⁻¹⁶` / `1.776×10⁻¹⁵`）；修正 `MR C2` 40 位 SHA（`2984973136411211af630ec684d7501079f345b9`），消除 `P3` 41 位笔误。

---

## 1. 上游基线与第三轮独立审核（`P1-1`–`P1-4`、`§2`、`P2-1`、`P2-2`、`P3`）关闭总表

- **`official/master` (`43dc6000bddc02c05a5526e468edddfbd5855d93`)**：含 `!530`（4-st）、`!531`、`!532`，不含 ACTS 几何旋转。
- **Draft `!529` (`da076044d19beab5d42c056c2e353efb0aeaf0a4`)**：`6 commits, 33 files, +1,012 / -393`, `0` 二进制（含 `!533`）。
- **原始 `!523`**：远端已推送 `841f0218..ebadaa49`（`11c, 55f, +4,416 / -1,633` + `2.27 MB` `.json.gz`）；本地全量 `dbe925de..92edaf0d`（`26c, 104f, +19,862 / -2,892` + `2.27 MB` `.json.gz`）。

| 审查项 | 第三轮审查核心问题 | Round 3 源码与验证闭环结果（冻结实测证据） | 状态 |
| :-: | --- | --- | :-: |
| **`P1-1`** | 独立 `MR A` 仍缺 `NtupleDumperAlg.cxx` 低命中 purity/分支同步修复与测试 | `MR A`（`3407af97`）直接纳入逐字节一致的 `R1` `NtupleDumperAlg.cxx` 修复 + `NtupleDumper_LowHitPurityAndBranchSync_test`（`CMakeLists.txt` 加 `if(NOT TARGET NtupleDumperTestComponents)` 零冲突守卫，`MR B0 x MR A` 仍 **`0` 冲突** → `BASE_A` 树 `895e37f124c5`）；`mra_v2` **`16/16 PASS`**，独立回放（[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)）实测 `110038_f00:780` `bwd` cand 2 = `3/4 = 0.75`、`100047:1712` `bwd` = `1/3 = 0.333333`、`fwd` = `longTracks=0, []/[]`（`0` 错位）。`MR A` 现**完全独立于 `MR B0`** | **CLOSED** |
| **`P1-2`** | 精确 GID 路径跳过硅面横向中心与元数据检查，接受 `+250 mm` x 平移坏图 | `TransformingJsonMaterialDecorator.h` 统一精确 GID 与 fallback 至 `isValidCenteredSiliconMeta`（`\|x\|,\|y\| <= 1 mm`, `\|dz\| <= 5 mm`, `!hasPolarBinning`, `PlaneSurface`, 仅无分箱允许 `HomogeneousSurfaceMaterial`）；`FaserActsGeometryBoundary_test.py` `R4 neg3` + `FaserActsFrameTransforms_test.cxx` `Case N1..N5` PASS；live `mra_v2`（`3407af97`）`rc=1` fail-closed（`11/12` `FATAL`）+ `mrc1_mapping`（`8c44ff7f`）`rc=1` `INVALID`（[r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)） | **CLOSED** |
| **`P1-3`** | `B1_ift` 将旋转后 xAOD 按未旋转系读出，导致坐标旋转 `(z,y,-x)` 与 `1,866` 条外推失效 | `worker_phase_f.sh` 对 `b1_compat_ntup=True` 独立探测原生 CLI 后，无条件运行 `run_upstream_ntuple_compat.py --inject-b1-rot` 输出分析 PHYS 并记录 `ntup_readout_mode="inject_b1_rot"`、`ntup_readout_acts_rotation=True`；Phase F-v4 `phase_f_v4_b1ift`（`7/7`）`all_frame_sanity_pass=True`、`median\|z0\|~1890 mm`、`frac(rmax<95)=0.70–0.82`（MC）、`frac_all_extrap_sentinel=0.0`、`ERROR` `48,118 → 930`，`B1_ift vs B1` 在 `3,149` `fwd` + `3,040` `bwd` 径迹上 **`0.0` 逐位一致**，并刷新 `B5/B7 vs B1_ift`（含 extrap/POCA） | **CLOSED** |
| **`P1-4` & `§2`** | 四站 OFF 门禁允许严重回归通过；缺对齐材料图对照与完整方向尾部表 | 收紧 `_evaluate_bounded_r4_gate` 并为 `summarize_phase_f_v3.py --strict` 增加 fail-closed 非零退出（**`34/34`** 仓库单测 PASS，覆盖全部 7 项 `P1-4` 故障注入）；新增 `phase_f_v4_aligned_mat`（`7/7` 分片，`material-maps-alma9-no4passive.json` SHA-256 `31342054...`），`B4 vs B0_prereq_aligned_mat` 在全部 `3,108`/`3,219`/`3,309` MC 与 Run `015849` `69/69` `fwd` + `77/77` `merge` 上**严格 `0.0` 闭合**（`max\|dExtrap\| <= 1.14×10⁻¹³ mm`）；完整披露 `§2` 四站 `fwd`/`bwd`/`merge` 方向尾部表及 `st0==0` 精确计数（`fwd 259/259`、`bwd 3/160`、`merge 1/66`） | **CLOSED** |
| **`P2-1`** | `MR D` 平滑开关会改变极少数 `rmax`，原表述误称全字段逐位一致 | 全量 NPZ 逐元素核对精确区分：`B8_def vs B7` **`0 / 3,250,073`**（`1,880` 数组 `100%` 逐字节一致）；`B8_smooth vs B8_def` **`1 / 3,250,073`**（`bwd_trk_rmax` `0.01073 mm`）；`B8 vs B8_tancov` **`3 / 3,257,456`**（`2 bwd + 1 fwd`, `rmax <= 0.585 mm`），起始运动学/`p0`/电荷/POCA/P4 overlay 均严格 `0.0`（符合 `AGENTS.md` 已知 `rmax` smoothing 元数据特性） | **CLOSED** |
| **`P2-2`** | `TrkTrackCovarianceStoreGate_test` Part B 描述超出实测覆盖范围 | 精确限定为在 `3` 条存活 POOL 径迹上比较 5×5 与 2×2 外推协方差缩放差（`9.021×10⁻¹⁶` / `1.776×10⁻¹⁵`），不再宣称位置/动量最大绝对差或跳过径迹的写前/写后保真 | **CLOSED** |
| **`P3`** | `10_REPRODUCIBILITY.md` 中 `MR C2` SHA 误写 41 位；未显式区分 `b1_ift` 纯合并父提交 | 全部文档统一刷新至 Round 3 精确 40 位 SHA（`MR C2` = **`2984973136411211af630ec684d7501079f345b9`**），显式区分 `b1_ift` 纯合并父提交 `ef44023d`（合并矩阵零冲突）与实测 tip `5d9e2b4d`（仅用于验证，+1 内部 2-guard 提交） | **CLOSED** |

*(前期 Round 2 审查项 `R1`–`R10` 与 `§4` 均在 Round 3 中保持 100% 关闭并在 Phase F-v4 全量 `310/310` 分片上复验通过，明细见 [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md)。)*

---

## 2. Draft `!529`（实测臂 `B1` / `B1_ift`）阻塞性缺口与新栈修复对照

在 Phase F-v4（`310/310` 分片）中，上游 Draft `!529`（`B1` 与修复旋转读出后的同 IFT 规则控制臂 `B1_ift`）仍存在 5 类阻断生产的实测故障，均已被 `MR B0 + MR A`（`B5`）与 `MR A+B`（`B7`）彻底消除：

| 缺口类别 | `!529` (`da076044`) 根因 | Phase F-v4 实测后果（`B1` / `B1_ift` vs `B0`） | 新栈解决方式（`B5` / `B7`） |
| --- | --- | --- | --- |
| **未旋转材料图 & 磁场变换缺陷** | 直接读取未旋转 CVMFS 材料图；`FASERMagneticFieldWrapper` 缺少 `.linear()` 矢量旋转与梯度保护 | 3-st 单 $\mu$ $\sigma(\Delta p/p)$ 恶化至 `0.1908`（`B0` `0.0932`）；`qmis(≥1T)` `7.41% → 13.02%`；`B1` `ERROR` 暴增至 `308,221`；即使接通 IFT 合并规则并修正旋转读出，`B1_ift` 4-st `merge` 效率仍仅 `94.12%`、$\sigma = 0.0624$、`qmis = 0.77%` | `MR A` 内存旋转材料装饰器 + 磁场线性变换：`B5` 3-st $\sigma = 0.0674$, `qmis(≥1T) = 1.99%`，4-st `merge` `95.99%` / $\sigma = 0.0434$ / `qmis = 0.30%`；`B7` `ERROR` 降至 `5,968` |
| **`Trk::Track` 留在旋转系** | `CreateTrkTrackTool` 将 ACTS 旋转系参数写入持久化 `Trk::Track`，下游坐标系错配 | `P3` 暗光子有效 POCA 崩塌 `98.3%`（`5,717 → 100`）；`P4` 2-track overlay 归零（`91.613% → 0.000%`） | `MR A` Option II 持久化契约 + 非虚外推门面：`B5` POCA `6,067`、overlay `92.528%`；`B7` POCA `6,129`、overlay `92.860%` |
| **ConfigFlags、CLI 崩溃与 `R1`/`R3` 缺陷** | 未注册 `TrackingGeometry.ActsGeometryRotation`；沿用 `faser_reco.py:211`、`DoOverflowFilter`、4-st `merge` CLI、`Track_nMeasurements` 错位与 writer 未防护 | `faser_reco.py` `27/27` 崩、`faser_ntuple_maker.py` `27/27` 崩；`B1` `5,574` 个分支错位事件；`4-st merge` IFT `0.00%` | 独立 `MR A` 与 `MR B0` 均含 `R1`/`R3` 修复；`B4`–`B8` 实现 `0/0/0` 原生 CLI 崩溃、`0` 分支错位、`0` `nDoF<0`、`WriterLayer1Safety_test PASS`、`4-st merge` IFT `98.01%–98.53%` |
| **`FASERNU-05` 仅 `3/12` 材料覆盖 & `R4`/`P1-2` 缺陷** | 按 GID 精确匹配在 `FASERNU-05` 漏挂 9 层，且 `vol=26/28\|lay=2\|sen=1` 碰撞 silicon wafer、无横向中心校验 | `FASERNU-05` 仅 3/12 覆盖且无防错拦截 | `MR A` `C7` Option 2B-Slim + `isValidCenteredSiliconMeta`：`FASERNU-03/04/05/CALONU` `12/12`、`FASER-01` `9/9`、`0/192` wafer 挂载、`5/5` live 负例 fail-closed（含 `+250 mm` 平移坏图） |
| **极点先验未适配赤道 & 独立追踪缺陷** | 旋转态沿用未旋转极点先验 `covPhi = 0.1089 rad²`（膨胀后）；遗留 `CKF2`/Seeding/Fitter/Writer 缺陷 | 3-st `left<0.5 = 10.07%`；后向 4-st 效率跌至 `90.18%` | `MR A` 赤道各向同性先验 `covPhi = 8.41×10⁻⁶ rad²`（`scale=100`）+ `MR B3/B2/B1` 证据门控修复：`B7` 4-st `fwd` `95.39%`、`bwd` `95.32%`、`merge` `96.69%`、`qmis(≥1T) = 0.35%` |

---

## 3. Round 3 最终 8-MR 零冲突拆分拓扑、Exact SHAs 与 13/13 构建总表（`289/289` CTest PASS）

全部最终分支位于 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`（共享对象库 `/eos/home-x/xcheng/FASER/calypso/.git`，`0` 个 0 字节对象），**`0` 二进制文件**。Diffstat 逐字取自 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)：

| MR / 集成节点 | Git 分支 | 基底 → 最终 SHA | Commits / Files / Diffstat | 相对本地 `!523` 增行削减 | 构建名 & 逐构建 CTest (`289/289 PASS`) | 角色与合入层级 |
| --- | --- | --- | --- | --: | --- | --- |
| **Baseline `B0`** | `official/master` | `43dc6000` | 基线 | — | `b0_master_43dc6000` **`41/41 PASS`** | 上游 `master`（未变） |
| **Baseline `B1`** | Draft `!529` | `43dc6000` → `da076044` | `6c, 33f, +1,012 / -393` | `-94.9%` | `b1_mr529_da076044` **`42/42 PASS`** | 上游 `!529`（未变） |
| **MR B0** | `review/prereq-cli-safety` | `43dc6000` → `432aae34` | `1c, 25f, +1,624 / -223` | **`-91.8%`** | `mrb0_prereq` **`9/9 PASS`** | **Layer 1（直接对 `master`，未变）**：零漂移前置 CLI（含 `faser_ntuple_maker.py:160,225` `f`-string、`DoOverflowFilter`、4-st `merge`）、`R1` 低命中/分支同步、`R3` Layer-1 writer 安全守卫、`CKF2` 4 项互斥 refit 计数 |
| **MR A** | `review/geometry-rotation-core` | `43dc6000` → `3407af97`<br>*(`C7=1991336e`, `C8=f2d32cb3`, `C9=79fa5866`, `C10=3407af97`)* | `10c, 73f, +7,780 / -950`<br>*(vs `!529`: `4c, 69f, +7,189 / -978`; 生产 `C7..C9`: `49f, +2,373 / -937`)* | **`-60.8%`**<br>*(生产 **`-88.1%`**)* | `mra_v2` **`16/16 PASS`** | **Layer 1（提向 Draft `!529` 或独立对 `master`，完全独立于 `MR B0`）**：保留 `!529` 前 6 个 commit；含 `P1-1` `NtupleDumperAlg.cxx` 修复+单测（`if(NOT TARGET ...)` 零冲突守卫）、`P1-2` `isValidCenteredSiliconMeta` + `R4 neg3` / `Case N1..N5`、Option II 持久化、非虚外推门面、`R2`/`R3`/`R4`/`R5`/`R6` 全套闭环 |
| **BASE_A** | `integration/base-a` | `43dc6000` → `739978fe`<br>*(tree `895e37f124c5`)* | `12c, 78f, +8,176 / -1,024` | `-58.8%` | `base_a` **`17/17 PASS`** | 内部 Layer 1 零冲突集成基底（`B0 + A`，`0` 冲突） |
| **`B1_ift` 控制臂** | `validation/b1-ift-control` | `da076044` + `432aae34` (`ef44023d`) → `5d9e2b4d` | 内部 `R9` 验证控制分支 | — | `b1_ift` **`10/10 PASS`** | 仅用于 `R9` 同 IFT 规则对照（纯合并父提交 `ef44023d` 与 `MR A` 合并 `0` 冲突；实测 tip `5d9e2b4d` 加 2 处验证守卫，不改 `da076044` 物理；Phase F-v4 修复为旋转系读出） |
| **MR B3** | `review/tracking-bugfix-writers` | `739978fe` → `77782ba2` | `1c, 21f, +3,433 / -1,807` | `-82.7%` | `mrb_writers_v2` **`21/21 PASS`** | **Layer 2（B 栈第 1 环）**：4 个 ACTS 诊断 Writer 加固、`TruthPDGHelpers`、旋转运动学与单测 |
| **MR B2** | `review/tracking-bugfix-seeding` | `77782ba2` → `d2f268ae` | `1c, 10f, +1,493 / -445` | `-92.5%` | `mrb_seeding_v2` **`22/22 PASS`** | **Layer 2（B 栈第 2 环）**：`CircleFit`/Seeding MT 线程安全、共线回退、`iseed` 种子传播修复与 `CKF2` `<= 12` 2-station 鬼径迹剪枝 |
| **MR B1** *(== `validation/mra-plus-mrb`)* | `review/tracking-bugfix-fitter` | `d2f268ae` → `9fdbf53c` | `1c, 14f, +2,252 / -189`<br>*(B 栈合计 `39f, +7,178 / -2,441`)* | `-88.7%` | `mra_plus_mrb_v2` **`23/23 PASS`** | **Layer 2（B 栈第 3 环）**：ON-only Fitter/Prior 门控修复、4-st IFT `station == 0`、预更新创新 $\chi^2$ outlier 判定与 `R2` 倾斜 wafer 直接 `Trk::Track` refit |
| **MR C1** | `review/material-map-mapping` | `739978fe` → `8c44ff7f` | `1c, 21f, +2,332 / -350` | **`-88.3%`** | `mrc1_mapping` **`20/20 PASS`** | **Layer 2（正交于 B 栈）**：旋转材料映射/Writer 线程安全、配置接线、ACTS v32 JSON 行主序写出与 `R4`/`P1-2` 负例 validator 强化 |
| **MR C2** | `review/material-map-geometry` | `739978fe` → `29849731`<br>*(`2984973136411211af630ec684d7501079f345b9`)* | `1c, 8f, +422 / -78` | **`-97.9%`** | `mrc2_geometry` **`17/17 PASS`** | **Layer 2（正交于 B 栈 & C1）**：消除被动体几何重叠、保持 Station 0 `approach == 1` 材料面位置与 `shared_ptr` 所有权修复（z-subdivision 需后续 Geantino 材料积分验证） |
| **MR D** | `review/optional-features` | `9fdbf53c` → `172700e9`<br>*(`D1=6b463e1c`, `D2=172700e9`)* | `2c, 11f, +771 / -10` | **`-96.1%`** | `mrd_v2` **`24/24 PASS`** | **暂缓提交（Defer / Opt-in）**：`UseLocalTangent`、`SeedBFieldTesla`、各向异性 `covPhi` 与 `IsolateCandidateSmoothing`（`Eigen::LDLT` SPD 回退） |
| **FULL_STACK** | `validation/fullstack-v3` | `43dc6000` → `e92eed79`<br>*(tree `ea5eb3d30545`)* | `20c, 124f, +18,378 / -3,402` | `-7.5%` | `fullstack_v3` **`27/27 PASS`** | **全 8-MR 实际集成构建验证**：覆盖全部 7 个改动包（`0` 冲突编译 + 全部 27 项 CTest 100% PASS） |

---

## 4. 核心物理与工程验证结论（Phase F-v4：`310/310` 分片）

完整数据表、单事件重放、逐面材料查表、`P1-1`–`P1-4`/`§2` 取证、`B0_prereq_aligned_mat` 单因素对照与 `MR D` 4 臂单因素拆解见 [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md)，跨套件权威汇总见 [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json)。下表汇总核心 8 臂（`v4_core` `248/248`）及 `B1_ift`（`7/7`）核心物理指标（FASER GeoModel 坐标系，Majority-Hit Purity $\ge 0.70$，忠实效率严格取 `matched ∩ fiducial`）：

| 验证臂 | 3-st Muons (`10k`) fid / $\sigma$ / `left<0.5` / `qmis(≥1T)` | 4-st Muons `fwd` (`4k`) fid / $\sigma$ / `qmis(≥1T)` | 4-st `merge` (`4k`) fid / $\sigma$ / `qmis(≥1T)` / IFT | Dark Photons `P3` (`8k`) fid / $\sigma$ / `left<0.5` / `qmis(≥1T)` / POCA | 2-Track Overlay `P4` (`110,875` ev) global / crater / `<2mm` | `R1` 错位 / `CKF2` Refit 失败回退 / CLI 崩溃 |
| --- | --- | --- | --- | --- | --- | --- |
| **`B0`** (`43dc6000` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `96.45%` / `0.0921` / `2.76%` (`6.42%`) / `0.00%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | `5,169` / n/a / `27/3/0` |
| **`B0_prereq`** (`432aae34` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `95.88%` / `0.0661` / `1.03%` (`1.15%`) / `98.01%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | **`0`** / `1/1` / `0/0/0` |
| **`B1`** (`da076044` ON) | `93.73%` / `0.1908` / `10.07%` / `4.33%` (`13.02%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) | `96.31%` / `0.2032` / `4.96%` (`14.02%`) / `0.00%` | `75.86%` / `0.4426` / `32.96%` / `13.19%` (`19.80%`) / **`100`** | **`0.000%` / `0.00%` / `0.00%`** | `5,574` / n/a / `27/3/27` |
| **`B1_ift`** (`5d9e2b4d` ON, 旋转读出已修) | *(仅跑 7 个 4-st 分片)* | `92.36%` / `0.0594` / `0.92%` (`2.22%`) | `94.12%` / `0.0624` / `0.77%` (`1.15%`) / `98.15%` | *(未跑 3-st)* | *(未跑 P4)* | **`0`** / `1/1` / `0/0/0` |
| **`B4`** (`739978fe` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `95.88%` / `0.0662` / `1.06%` (`1.15%`) / `98.01%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | **`0`** / `1/1` / `0/0/0` |
| **`B5`** (**`739978fe` ON**) | `94.15%` / `0.0674` / `1.94%` / `0.99%` (`1.99%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) | `95.99%` / `0.0434` / `0.30%` (`0.46%`) / `98.30%` | `77.64%` / `0.1762` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `92.528%` / `93.55%` / `86.92%` | **`0`** / **`0/0`** / `0/0/0` |
| **`B6`** (`9fdbf53c` OFF) | `93.36%` / `0.0934` / `5.21%` / `3.01%` (`7.49%`) | `90.22%` / `0.0659` / `1.29%` (`2.20%`) | `95.92%` / `0.0660` / `1.12%` (`1.26%`) / `97.98%` | `75.85%` / `0.4183` / `39.34%` / `10.58%` (`17.56%`) / `5,712` | `91.651%` / `92.74%` / `85.68%` | **`0`** / `1/1` / `0/0/0` |
| **`B7`** (**`9fdbf53c` ON**) | `94.19%` / `0.0669` / `1.35%` / `0.92%` (`1.69%`) | `95.39%` / `0.0438` / `0.31%` (`0.35%`) | `96.69%` / `0.0437` / `0.18%` (`0.34%`) / `98.53%` | `77.63%` / `0.1723` / `11.29%` / `2.92%` (`4.57%`) / `6,129` | `92.860%` / `93.75%` / `88.87%` | **`0`** / **`0/0`** / `0/0/0` |
| **`B8`** (**`172700e9` ON+D**) | `94.32%` / `0.0674` / `1.30%` / `0.93%` (`1.60%`) | `95.64%` / `0.0440` / `0.40%` (`0.58%`) | `96.80%` / `0.0436` / `0.21%` (`0.34%`) / `98.50%` | `77.67%` / `0.1739` / `11.51%` / `3.00%` (`4.68%`) / `6,137` | `92.979%` / `93.68%` / `89.86%` | **`0`** / **`0/0`** / `0/0/0` |

### 关键发现（严格区分事实、统计强度与适用范围）
1. **对齐材料对照与四站 OFF 完整因果闭合（事实，`P1-4` & `§2`）**：
   - **对齐材料图对照严格 `0.0`**：`B4 vs B0_prereq_aligned_mat`（`phase_f_v4_aligned_mat` `7/7` 分片，仅移除 4 个全零被动条目 `(4,1,1),(7,1,1),(8,2,1),(10,2,1)`）在全部 `3,108` `fwd` / `3,219` `bwd` / `3,309` `merge` MC 径迹及 Run `015849` `69/69` `fwd` + `77/77` `merge` 上均实现起始运动学 **`0.0`**、`0` 增删、`0` 变号、`0` 外推掩码差、`0` POCA 得失/漂移（`max|dExtrap| <= 1.14×10⁻¹³ mm`）。
   - **标准 CVMFS 材料图下的四站 `B4 vs B0_prereq` 完整尾部**：中位 `|Δp/p|` 为 `9.51×10⁻⁸`（`fwd`）/ `8.57×10⁻⁸`（`bwd`）/ `9.45×10⁻⁸`（`merge`），`p95` 为 `2.46×10⁻⁵` / `1.52×10⁻⁵` / `1.76×10⁻⁵`，尾部最大值 `65.59%` / `86.97%` / `86.97%`（`>1%`: `6/10/9`；`>10%`: `4/5/5`；电荷改善/恶化 `0/0`, `1/1`, `0/1`；`fwd` 丢失 `1` 非 fiducial 匹配）；全部 6 个完整 MC 分片上 `st0==0` 精确计数为 `fwd 259/259` 相等（`224` fiducial）、`bwd 3/160` 改变、`merge 1/66` 改变（因 `st0==0` 不排除后向径迹穿过 `z ∈ [-1800.4, -1630.9] mm`）。其余全部 3-st MC、`P4` overlay（`110,875`）与 `P5` 强子起始运动学/匹配键/POCA 有效性严格 `0.0`，外推/POCA 达机器精度（`<= 9.95×10⁻¹⁴ mm` / `dchi2 <= 1.82×10⁻¹²`）。
2. **`P1-3` 修复后的 `B1_ift` 与 `R9` 四站同规则对照（事实）**：
   - `B1_ift` 修正旋转系读出后（`ntup_readout_mode="inject_b1_rot"`、`ntup_readout_acts_rotation=True`），`all_frame_sanity_pass = True`，与 `B1` 在全部 `3,149` `fwd` + `3,040` `bwd` 径迹上 `0.0` 一致；`B5 vs B1_ift` 4-st `merge` 效率 `94.12% → 95.99%`（`+62/-9`, `p = 7.34×10⁻¹¹`）、$\sigma$ `0.0624 → 0.0434`、`qmis` `0.77% → 0.30%`（`19/2`, `p = 2.21×10⁻⁴`）、`44,800` 外推对比 `0` 掩码差、POCA 有效数 `1 → 3`（`+2/-0`）；`B7 vs B1_ift` `merge` 进一步达 `96.69%`（`+81/-8`, `p = 2.52×10⁻¹⁶`）。
   - `B5 vs B4` 4-st `merge` 效率 `95.88% → 95.99%`（`+22/-19`, `p = 0.755`），**不宣称 `merge` 效率提升**，仅确立电荷显著改善（`1.06% → 0.30%`, `24/3`, `p = 4.92×10⁻⁵`）；`B0_prereq vs B0` 4-st `merge` `-0.563 pp`（`19/35`, `p = 4.02×10⁻²`）与电荷 `81/25`（`p = 4.48×10⁻⁸`）的逐事例归因见 [stage21_forensics.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/stage21_forensics.md)。
3. **`B7 vs B5`、`B7 vs B6` 与 `MR D` 单因素拆解（事实，`P2-1` & `R10`）**：
   - `B7 vs B6`（旋转 + ON 先验/门控联合效应）全线极显著（4-st `fwd ≥1 TeV` 电荷 `14/0`, `p = 1.22×10⁻⁴`；`P4` `+1,340`, `p = 3.13×10⁻¹⁴⁶`）；`B7 vs B5`（旋转态 `MR B` 净增）在 `P4`（`+368`, `p = 2.49×10⁻¹⁷`）、4-st `fwd`/`merge` 效率与 `P3` POCA 显著，而 4-st `fwd ≥1 TeV` 电荷 `4/0`（`p = 0.125`）**非 $\alpha=0.05$ 显著**。
   - `MR D` 4 臂单因素拆解（`v4_mrd`, `48/48` 分片）：`B8_def vs B7` 全量 NPZ **`0 / 3,250,073`** 元素（`1,880` 数组 `100%` 逐字节一致）；`B8_smooth vs B8_def` 仅 `1 / 3,250,073`（`bwd_trk_rmax` `0.01073 mm`），`B8 vs B8_tancov` 仅 `3 / 3,257,456`（`2 bwd + 1 fwd`, `rmax <= 0.585 mm`），均未跨越 `95 mm`，起始运动学/动量/电荷/POCA/P4 overlay 严格 `0.0`；`P4` `+133` 完全来自 `UseLocalTangent`（`+93`, `p = 2.96×10⁻⁶`）与各向异性 `covPhi`（再增 `+40`, `p = 0.0103`），支持 `MR D` **暂缓默认启用（Defer）**。

---

## 5. 推荐合入顺序与下一步行动

1. **推送前规范化新增提交的 Git Author 身份**（仅重写新增提交，严格保留 `!529` 前 6 个 commit `4af9b1df..da076044` 的原署名，命令见 [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md)）。
2. **第 1 批合入（Layer 1，完全独立、并行审阅、`0` 冲突）**：
   - 将 `MR B0`（`432aae34`，`+1,624 / -223`）直接送审至 `official/master`（`9/9` CTest）；
   - 将 `MR A` 新增 4 个提交 `C7..C10`（`da076044..3407af97`，生产 `+2,373 / -937`，`16/16` CTest）叠加至 Draft `!529`（或独立送审 `master` — 已完全独立于 `MR B0` 且与 `MR B0` 零冲突合并为 `BASE_A` 树 `895e37f124c5`）。
3. **第 2 批合入（Layer 2，基于 `BASE_A` `739978fe`，全栈 `e92eed79` 已实测 `27/27 PASS`）**：
   - 按序合入追踪修复栈 `MR B3`（`77782ba2`）→ `MR B2`（`d2f268ae`）→ `MR B1`（`9fdbf53c`）；
   - 并行合入 `MR C1`（`8c44ff7f`）与 `MR C2`（`29849731`）；`MR C2` 的 z-subdivision 在发布新原生旋转材料图前须配合 Geantino 路径材料积分检验。
4. **暂缓项**：`MR D`（`172700e9`）保持 opt-in 研究分支，不默认启用。

---

## 关联交付物索引

- [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md) — 全文件审计台账
- [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) — 上游 `!529`/`!530`/`!531`/`!533`/`!534` 重叠分析
- [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md) — 追踪、Seeding、Fitter 与 Writer 缺陷目录
- [05_MR_REORGANIZATION_PLAN.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/05_MR_REORGANIZATION_PLAN.md) — 8-MR 零冲突拓扑、精确 SHA 与依赖矩阵
- [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md) — Phase F-v4（`310/310` 分片）、Round 3（`P1-1`–`P1-4`/`§2`/`P2`/`P3`）与完整图集报告
- [07_GEOMETRY_ROTATION_MR_DESCRIPTION.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/07_GEOMETRY_ROTATION_MR_DESCRIPTION.md) — MR A 英文 GitLab MR 文案
- [08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md) — MR B0 / B3 / B2 / B1 / C1 / C2 / D 英文 GitLab MR 文案
- [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) — FASER Offline Software Meeting 英文汇报简报
- [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md) — Round 3 精确 40 位 SHA、13 套构建（`289/289` CTest）、HTCondor Phase F-v4 与单测复现手册
- [patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches) — 14 份已校验零二进制导出补丁
- [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md) — Round 3 精确 Git diffstat、零冲突合并矩阵与补丁清单
- [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json) — Phase F-v4 310 分片跨套件权威数值摘要
- [phase_f_v4_schedd_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_schedd_manifest.json) — Phase F-v4 HTCondor 调度与 Cluster ID 清单
- [phase_f_v4_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/phase_f_v4_report.pdf) — Phase F-v4 多页汇总图集 PDF
