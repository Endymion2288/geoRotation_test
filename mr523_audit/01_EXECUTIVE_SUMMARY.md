# MR !523 全面审计、问题整改与 Phase F-v2 验证执行摘要（Executive Summary）

- **文档编号**：`01_EXECUTIVE_SUMMARY.md`
- **日期**：2026-12-30（Remediation v2 终版）
- **审计对象**：`faser/calypso` MR `!523`（远端已推送 `ebadaa49` / 本地全量演进 `92edaf0d`）相对上游 `official/master`（`43dc6000`）与 Draft `!529`（`da076044`，已含 `!533`）
- **核心结论**：原始 `!523`（本地 `104 files, +19,862 / -2,892`, 含 `2.27 MB` 二进制 `.json.gz`）经过独立代码审核（[independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md)）与全面源码自查后，已彻底重组为**8 个零冲突、零二进制的独立 MR 栈**（`11/11` 两两合并 + `1/1` 全栈 3-way 合并全部 **`0` 冲突**，见 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)），全部 11 套构建通过纯净 `env -i` 校验与逐构建 CTest（`100% PASS`），仓库验证单测 `tests/test_mr523_audit_validation.py` **`16/16 PASS`**。在 **Phase F-v2 Part 1**（`192/192` 分片，`strict_gates.passed=True`）与 **Part 2**（`248/248` 分片，`strict_gates.passed=True`，`0` 违规）全量实测中：
  1. **严格默认零漂移门禁闭合**：`MR B0`（`5420395e`）相对 `master` 在全部 9 组非 merge MC/overlay、`015849 fwd` 与 `FASERNU-05` 实现严格 `0.0` 零漂移，同时修复了 4-station `merge` CLI 缺陷（电荷误判改善 `81 vs 25`, `p = 4.48×10⁻⁸`）；纯 `MR A`（`a44e6faa`，集成态 `BASE_A` `0f6000ac`）相对 `MR B0` 在 **100% `FASERNU-04`**（含 `fwd`、`bwd`、`4-st merge`、`015849 fwd+merge`、`P3`、`P4`、`P5`、`POCA`）达成严格 `0.0` 零漂移，并通过 Option 2B-Slim 修复 `FASERNU-05` 硅层材料挂载（`3/12 → 12/12`），实数据净增 `+16` 事例（`97 → 113`）。
  2. **Part 1 单因素消融确定 MR B1 证据冻结默认策略**：实测证实 `F2`（整矩阵协方差膨胀）在未旋转 OFF 极点奇异模式下会导致 overlay 效率下降 `-2.280 pp`（`p = 0.0`）、`P3` 有效 POCA 下降 `-12.50 pp`（`1,424 → 1,174`）及 $\sigma(\Delta t_x)$ 展宽（`0.609 → 0.761 mrad`），而在旋转 ON 模式下无任何退化且提升 4-st 效率、overlay 与日志洁净度。因此最终 `MR B1`（`d7e13cca`）将 `F2`/`F3`/`F4b` 门控在旋转 ON 模式启用，保证 OFF 模式零回归、ON 模式全收益。
  3. **零调参 MR A+B ON（`B7`）全面超越 Draft `!529`（`B1`）并显著优于纯 MR A ON（`B5`）与 OFF 态（`B6`）**：`B5`/`B7`/`B8` 的 `CKF2` refit 失败与回退全部归零（`0` failed / `0` fallback / `0` closure failures），`25/25` 跨坐标系双向往返全部通过（`max|ΔExtrap| ≤ 1.39×10⁻¹² mm`），原生 CLI 崩溃归零（`0/0/0`）；实测中还在线捕获并修复了早期 `MR B2` 草案（`c8f75da8`）将 `master` 的 `<= 12` 误改为严格 `< 12` 导致的 2-station `6+6=12` 嵌合鬼径迹回归（`6127061e` 恢复 `<= minSecondaryMeasurements` 后，`B6` P4 `89.130% → 91.651%`，`B7` P4 `92.579% → 92.860%`）。

---

## 1. 上游开发基线与独立审核关闭总览

截至 2026-12-30，上游基线与原始 `!523` 状态如下（详见 [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) 与 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md)）：

- **`official/master` (`43dc6000bddc02c05a5526e468edddfbd5855d93`)**：包含 `!530`（Four Station Tracking，`dbe925de`）、`!531`（`tracking-features-mr`）与 `!532`（乳胶几何），不含 ACTS 几何旋转。
- **Draft `!529` (`da076044d19beab5d42c056c2e353efb0aeaf0a4`)**：Pawan 推进的 ACTS 几何旋转草案，线性 rebase 至 `43dc6000`（`6 commits, 33 files, +1,012 / -393`, `0` 二进制），已包含 Andrea 合入的 `!533` 清理。
- **原始 `!523`**：远端已推送 `841f0218..ebadaa49`（`11 commits, 55 files, +4,416 / -1,633` + `2.27 MB` `.json.gz`）；本地全量 `dbe925de..92edaf0d`（`26 commits, 104 files, +19,862 / -2,892` + `2.27 MB` `.json.gz`）。
- **独立审核全部阻塞项闭环**：针对 [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage19_mr523_review/20261229_3f8abb3/independent_review.md) 指出的默认 OFF 漂移（§1.1）、`FASERNU-05` 仅 `3/12` 材料覆盖（§1.2）、MR B1 默认配置在 OFF 下损失 overlay/POCA（§1.3）、fiducial 效率分子分母未取交集与事件索引/样本描述误差（§2.1）、日志解析器漏报与无兼容包装隔离（§2.2）、POCA 往返测试缺少真实双轨顶点（§2.3）、统计归因与 `covPhi`/`sigma_loc` 数值不精确（§2.4）以及跨分支合并冲突与源码边界缺陷（§3.1–§3.5），**已全部通过源码修复与 Phase F-v2 严格门禁复测关闭**。

---

## 2. Draft `!529`（实测臂 `B1`）阻塞性缺口与新栈修复对照

在 Phase F-v2 Part 2（`248/248` 分片）中，上游 Draft `!529`（`B1`，开启 `--rotateACTS`）仍存在 5 类直接阻断生产的实测故障，均已被 `MR B0 + MR A`（`B5`）与 `MR A+B`（`B7`）彻底消除：

| 缺口类别 | `!529` (`da076044`) 根因 | Phase F-v2 Part 2 实测后果（`B1` vs `B0` `master`） | 新栈解决方式（`B5` / `B7`） |
| --- | --- | --- | --- |
| **未旋转材料图 & 磁场变换缺陷** | 直接读取未旋转 CVMFS 材料图；`FASERMagneticFieldWrapper` 缺少 `.linear()` 矢量旋转与梯度保护 | 3-st 单 $\mu$ $\sigma(\Delta p/p)$ 恶化至 `0.1908`（`B0` `0.0932`）；`qmis(≥1T)` `7.41% → 13.02%`；日志 `ERROR` 暴增至 `307,936` | `MR A` 内存旋转材料装饰器 + 磁场线性变换：`B5` $\sigma = 0.0674$, `qmis(≥1T) = 1.99%`；`B7` `ERROR` 降至 `5,968` |
| **`Trk::Track` 留在旋转系** | `CreateTrkTrackTool` 将 ACTS 旋转系参数写入持久化 `Trk::Track`，下游坐标系错配 | `P3` 暗光子有效 POCA 崩塌 `98.5%`（`5,717 → 86`）；`P4` 2-track overlay 归零（`91.613% → 0.000%`） | `MR A` Option II 持久化契约 + 非虚外推门面：`B5` POCA `6,067`、overlay `92.528%`；`B7` POCA `6,129`、overlay `92.860%` |
| **ConfigFlags 与上游 CLI 崩溃** | 未注册 `TrackingGeometry.ActsGeometryRotation`；沿用 `faser_reco.py:211` `{args.config}` 与 `DoOverflowFilter` / 4-st `merge` CLI 缺陷 | `faser_reco.py` `27/27` 崩、`faser_ntuple_maker.py` `27/27` 崩、`4-st merge` IFT 匹配率 `0.00%` | `MR B0` + `MR A` 实现 `0/0/0` 原生 CLI 崩溃；`4-st merge` IFT 恢复至 `98.01%–98.53%` |
| **`FASERNU-05` 仅 `3/12` 材料覆盖** | 按 GID 精确匹配在 `FASERNU-05`（Station 1–3 volume 26/28/30）漏挂 9 个硅层且不报错 | `FASERNU-05` 实数据仅 3 层有材料（无告警） | `MR A` Option 2B-Slim 逐站覆盖校验：`FASERNU-04` `12/12`、`FASERNU-05` `12/12`、`FASER-01` `9/9`，`FASER-TB01` 明确 `StatusCode::FAILURE` |
| **极点先验未适配赤道 & 独立追踪缺陷** | 旋转态沿用未旋转极点先验 `covPhi = 0.1089 rad²`（膨胀后）；遗留 `CKF2`/Seeding/Fitter/Writer 缺陷 | 3-st `left<0.5 = 10.07%`；后向 4-st 效率跌至 `90.18%` | `MR A` 赤道各向同性先验 `covPhi = 8.41×10⁻⁶ rad²`（`scale=100`）+ `MR B3/B2/B1` 证据门控修复：`B7` 4-st 效率 `95.39%`（后向 `95.32%`），`qmis(≥1T) = 0.35%` |

---

## 3. 最终 8-MR 零冲突拆分拓扑与 Diffstat 总表

所有最终分支均位于 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest`（共享对象库 `/eos/home-x/xcheng/FASER/calypso/.git`，`0` 个 0 字节对象），**全部 `0` 二进制文件**（彻底消除原 `2.27 MB` `.json.gz`）。以下数据逐字取自 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md) 与 [numbers_digest.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/numbers_digest.txt)：

| MR / 集成节点 | Git 分支 | 基底 → 最终 SHA | Commits / Files / Diffstat | 相对本地 `!523` 增行削减 | 构建名 & 逐构建唯一 CTest | 角色与合入层级 |
| --- | --- | --- | --- | --: | --- | --- |
| **MR B0** | `review/prereq-cli-safety` | `43dc6000` → `5420395e` | `1c, 11f, +348 / -75` | **`-98.2%`** | `mrb0_prereq` **`7/7 PASS`** | **Layer 1（直接对 `master`）**：零漂移前置 CLI（`DoOverflowFilter`、4-st `merge`、`args.config`）、生命周期/空指针与 `CKF2` 互斥 refit 计数 |
| **MR A** | `review/geometry-rotation-core` | `43dc6000` → `a44e6faa`<br>*(vs `!529` `da076044`)* | `10c, 62f, +3,870 / -802`<br>*(`4c, 51f, +3,276 / -827`; 生产 `C7..C9` `42f, +1,797 / -787`)* | **`-80.5%`**<br>*(生产 **`-91.0%`**)* | `mra_v2` **`12/12 PASS`** | **Layer 1（提向 Draft `!529`）**：保留 `!529` 前 6 个 commit；Option II GeoModel 持久化、v1.0 非虚外推门面、Option 2B-Slim 多纪元材料覆盖、赤道先验与 POCA 双向往返测试 |
| **BASE_A** | `integration/base-a` | `43dc6000` → `0f6000ac` | `12c, 67f, +4,216 / -876` | `-78.8%` | `base_a` **`13/13 PASS`** | 内部 Layer 1 零冲突集成基底（`B0 + A`，`0` 冲突），供 Layer 2 全栈对齐 |
| **MR B3** | `review/tracking-bugfix-writers` | `0f6000ac` → `5e9777c8` | `1c, 21f, +3,441 / -1,792` | `-82.7%` | `mrb_writers_v2` **`17/17 PASS`** | **Layer 2（B 栈第 1 环）**：加固 4 个 ACTS 诊断 Writer、`TruthPDGHelpers`（`TruthUtils/AtlasPID` + `Acts::findMass`）、旋转运动学与单测 |
| **MR B2** | `review/tracking-bugfix-seeding` | `5e9777c8` → `6127061e` | `1c, 10f, +1,493 / -445` | `-92.5%` | `mrb_seeding_v2` **`18/18 PASS`** | **Layer 2（B 栈第 2 环）**：`CircleFit`/Seeding MT 线程安全、共线回退、`iseed` 种子身份修复与 `CKF2` 次优剪枝（含 `<= 12` 2-station `6+6=12` 嵌合鬼径迹修复） |
| **MR B1** | `review/tracking-bugfix-fitter`<br>*(`== validation/mra-plus-mrb`)* | `6127061e` → `d7e13cca` | `1c, 14f, +1,893 / -189`<br>*(B 栈合计 `39f, +6,827 / -2,426`)* | `-90.5%` | `mra_plus_mrb_v2` **`19/19 PASS`** | **Layer 2（B 栈第 3 环）**：基于 Part 1 消融冻结的 ON-only Fitter/Prior 门控修复 + 4-st IFT `station == 0` + 预更新创新 $\chi^2$ outlier 判定 |
| **MR C1** | `review/material-map-mapping` | `0f6000ac` → `cf4cf105` | `1c, 21f, +1,796 / -350` | **`-91.0%`** | `mrc1_mapping` **`16/16 PASS`** | **Layer 2（正交于 B 栈）**：旋转材料映射/Writer 线程安全、配置接线与 ACTS v32 JSON 行主序写出规范化 |
| **MR C2** | `review/material-map-geometry` | `0f6000ac` → `f7b2d67e` | `1c, 8f, +425 / -78` | **`-97.9%`** | `mrc2_geometry` **`13/13 PASS`** | **Layer 2（正交于 B 栈 & C1）**：消除被动体几何重叠、保持 Station 0 `approach == 1` 材料面位置（`-1883.11 / -1851.61 / -1820.11 mm`）与 `shared_ptr` 所有权修复 |
| **MR D** | `review/optional-features` | `d7e13cca` → `74a3e030`<br>*(`D1` `1f814219`, `D2` `74a3e030`)* | `2c, 11f, +771 / -10` | **`-96.1%`** | `mrd_v2` **`20/20 PASS`** | **暂缓提交（Defer / Opt-in）**：`UseLocalTangent`、`SeedBFieldTesla`、各向异性 `covPhi` 与 `IsolateCandidateSmoothing`（`Eigen::LDLT` SPD 回退） |

> *说明*：全量基线构建 `b0_master_43dc6000` 为 **`41/41 PASS`**，`b1_mr529_da076044` 为 **`42/42 PASS`**。各 overlay 构建包含各自增量包的 CTest 子集，逐构建单独汇报，不跨构建重复累加。全部 **14 份导出补丁**（[patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)）均在干净 `/tmp` `git archive` 快照上 100% 通过 `git apply --check --whitespace=error`（新增提交 `0` 空白告警、`0` 二进制）。

---

## 4. 核心物理与工程验证结论（Phase F-v2 Part 1 + Part 2）

完整数据表、单事件重放、逐面材料查表及 12 张英文对照图见 [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md)。以下仅汇总 Part 2（`248/248` 分片，`strict_gates.passed = True`，`0` 违规）核心物理指标（FASER GeoModel 坐标系，Majority-Hit Purity $\ge 0.70$，忠实效率严格取 `matched ∩ fiducial` 交集）：

| 验证臂 | 3-st Muons (`10k`) fid / $\sigma$ / `left<0.5` / `qmis(≥1T)` | 4-st Muons (`4k`) fid / $\sigma$ / `qmis(≥1T)` | 4-st Merge (`4k`) fid / $\sigma$ / `qmis(≥1T)` / IFT | Dark Photons `P3` (`8k`) fid / $\sigma$ / `left<0.5` / `qmis(≥1T)` / POCA | 2-Track Overlay `P4` (`110,875` ev) global / crater / `<2mm` | `CKF2` Refit 失败/回退 & CLI 崩溃 (`reco`/`ntup`/`b1`) |
| --- | --- | --- | --- | --- | --- | --- |
| **`B0`** (`master` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `96.45%` / `0.0921` / `2.76%` (`6.42%`) / `0.00%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | n/a (`27/3/0`) |
| **`B0_prereq`** (`MR B0` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `95.88%` / `0.0661` / `1.03%` (`1.15%`) / `98.01%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | `1 / 1` (`0/0/0`) |
| **`B1`** (`!529` ON) | `93.73%` / `0.1908` / `10.07%` / `4.33%` (`13.02%`) | `92.36%` / `0.0594` / `0.92%` (`2.22%`) | `96.31%` / `0.2032` / `4.96%` (`14.02%`) / `0.00%` | `75.86%` / `0.4426` / `32.96%` / `13.19%` (`19.80%`) / **`86`** | **`0.000%` / `0.00%` / `0.00%`** | n/a (`27/3/27`) |
| **`B4`** (`BASE_A` OFF) | `93.29%` / `0.0932` / `5.21%` / `2.99%` (`7.41%`) | `90.18%` / `0.0659` / `1.32%` (`2.33%`) | `95.88%` / `0.0661` / `1.03%` (`1.15%`) / `98.01%` | `75.96%` / `0.4188` / `39.47%` / `10.66%` (`17.67%`) / `5,717` | `91.613%` / `92.68%` / `85.67%` | `1 / 1` (`0/0/0`) |
| **`B5`** (**`BASE_A` ON**) | `94.14%` / `0.0674` / `1.93%` / `0.99%` (`1.99%`) | `94.65%` / `0.0439` / `0.37%` (`0.81%`) | `95.99%` / `0.0433` / `0.30%` (`0.46%`) / `98.30%` | `77.64%` / `0.1762` / `11.88%` / `3.06%` (`4.61%`) / `6,067` | `92.528%` / `93.55%` / `86.92%` | **`0 / 0`** (`0/0/0`) |
| **`B6`** (`MR A+B` OFF) | `93.36%` / `0.0934` / `5.21%` / `3.01%` (`7.49%`) | `90.22%` / `0.0659` / `1.29%` (`2.20%`) | `95.92%` / `0.0659` / `1.09%` (`1.26%`) / `97.98%` | `75.85%` / `0.4183` / `39.34%` / `10.58%` (`17.56%`) / `5,712` | `91.651%` / `92.74%` / `85.68%` | `1 / 1` (`0/0/0`) |
| **`B7`** (**`MR A+B` ON**) | `94.19%` / `0.0669` / `1.35%` / `0.92%` (`1.69%`) | `95.39%` / `0.0438` / `0.31%` (`0.35%`) | `96.69%` / `0.0437` / `0.18%` (`0.34%`) / `98.53%` | `77.63%` / `0.1723` / `11.29%` / `2.92%` (`4.57%`) / `6,129` | `92.860%` / `93.75%` / `88.87%` | **`0 / 0`** (`0/0/0`) |
| **`B8`** (**`MR D` ON**) | `94.32%` / `0.0674` / `1.30%` / `0.93%` (`1.60%`) | `95.64%` / `0.0440` / `0.40%` (`0.58%`) | `96.80%` / `0.0436` / `0.21%` (`0.34%`) / `98.50%` | `77.67%` / `0.1739` / `11.51%` / `3.00%` (`4.68%`) / `6,137` | `92.979%` / `93.68%` / `89.86%` | **`0 / 0`** (`0/0/0`) |

### 关键发现（严格区分事实与统计强度）
1. **严格零漂移门禁完全闭合（事实）**：`B4 vs B0_prereq` 在全部 9 个 MC/overlay 组及 `015849 fwd+merge` 上全部为 `max|Δp/p| = 0.0`、`max|Δx| = 0.0`、`0` 增删、`p = 1.0`；唯一的预期变化是 `MR A` Option 2B-Slim 修复 `FASERNU-05` 硅层材料后，`020012`/`022404` 实数据重建事例从 `97` 增至 `113`（`96` 共同、`+17/-1`，净增 `+16` 事例；径迹 `98 → 113`）。
2. **`MR A+B` ON vs OFF（`B7 vs B6`）是“坐标旋转 + ON 模式先验/默认修复”的联合效应（事实）**：在相同源码下开启 `--rotateACTS`（同步将膨胀后 `covPhi` 从 `0.1089 rad²` 切至 `8.41×10⁻⁶ rad²` 并启用 Part 1 验证的 ON-mode Fitter 修复），带来全线高度显著收益：3-st `qmis` `177 vs 16`（`p = 1.64×10⁻³⁵`）、4-st `qmis(≥1T)` `14 vs 0`（`p = 1.22×10⁻⁴`）、`P3` `qmis` `940 vs 166`（`p = 1.22×10⁻¹³¹`）、`P4` overlay `+1,340` 事例（`p = 3.13×10⁻¹⁴⁶`）。
3. **旋转态下 `MR B` 净增益（`B7 vs B5`）的统计严谨性（事实）**：`B7` 相对 `B5` 在 `P4` overlay 净增 `+368` 事例（`1,129 vs 761`, `p = 2.49×10⁻¹⁷`，`<2 mm` 由 `86.92%` 升至 `88.87%`）、4-st 忠实效率 `+0.74 pp`（`94.65% → 95.39%`）、3-st `left<0.5` 由 `1.93%` 降至 `1.35%`、日志 `ERROR` 减少 `18.7%`（`7,342 → 5,968`）。4-st `≥1 TeV` 电荷误判率由 `0.81%` 降至 `0.35%`（配对 `4` 改善 / `0` 恶化，双侧精确 McNemar `p = 0.125`），**属于统计提示性趋势而非 $\alpha = 0.05$ 显著结论**，不作倍数断言。
4. **`MR D` 实测对照（`B8 vs B7`）支持暂缓合入（事实）**：首次在相同新栈上对真实 `MR D`（`74a3e030`）做直接开关对照，显示 `B8` 在 `P4` overlay 小幅提升 `+0.119 pp`（`net = +133`, `p = 6.11×10⁻⁹`, `<2 mm` `88.87% → 89.86%`），但 3-st/4-st/P3 核心分辨率与 `qmis` 与 `B7` 基本持平（`B8` 4-st `qmis(≥1T)` `0.58%` 略高于 `B7` `0.35%`，`p = 1.0`；`P3` `qmis` `3.00% vs 2.92%`，`p = 0.327`）。因此维持 `MR D` 暂缓合入（Defer）的结论有完整实测支撑。

---

## 5. 推荐合入顺序与下一步行动

1. **推送前必做：规范化新增提交的 Git Author 身份**（仅重写新增提交，严格保留 `!529` 前 6 个 commit `4af9b1df..da076044` 的原署名，命令见 [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md)）。
2. **第 1 批合入（Layer 1，并行审阅、`0` 冲突）**：
   - 将 `MR B0`（`5420395e`，`+348 / -75`）直接提交至 `official/master`；
   - 将 `MR A` 新增 4 个提交 `C7..C10`（`da076044..a44e6faa`，生产 `+1,797 / -787`）直接叠加至 Draft `!529`。
3. **第 2 批合入（Layer 2，基于 `BASE_A = B0 + A`，零冲突）**：
   - 按序合入追踪修复栈 `MR B3`（`5e9777c8`）→ `MR B2`（`6127061e`）→ `MR B1`（`d7e13cca`）；
   - 并行合入正交材料/几何修复 `MR C1`（`cf4cf105`）与 `MR C2`（`f7b2d67e`），随后与 Pawan 协同基于 `MR C1+C2` 重生成原生 `DBRelease` 旋转材料图。
4. **暂缓项**：`MR D`（`74a3e030`）保留为可选研究分支，不随主栈强制合入。

---

## 关联交付物索引

- [02_COMPLETE_CHANGE_AUDIT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/02_COMPLETE_CHANGE_AUDIT.md) — 全文件审计台账
- [03_UPSTREAM_OVERLAP_ANALYSIS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/03_UPSTREAM_OVERLAP_ANALYSIS.md) — 上游 `!529` / `!530` / `!531` / `!533` / `!534` 重叠分析
- [04_TRACKING_BUG_CATALOGUE.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/04_TRACKING_BUG_CATALOGUE.md) — 追踪、Seeding、Fitter 与 Writer 缺陷目录
- [05_MR_REORGANIZATION_PLAN.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/05_MR_REORGANIZATION_PLAN.md) — 8-MR 零冲突拓扑、精确 SHA 与依赖矩阵
- [06_VALIDATION_REPORT.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/06_VALIDATION_REPORT.md) — Phase F-v2 Part 1 (`192/192`) + Part 2 (`248/248`)、Option II 重放与 `material_v2.csv` 完整验证报告
- [07_GEOMETRY_ROTATION_MR_DESCRIPTION.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/07_GEOMETRY_ROTATION_MR_DESCRIPTION.md) — MR A 英文 GitLab MR 文案
- [08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/08_INDEPENDENT_BUGFIX_MR_DESCRIPTIONS.md) — MR B0 / B3 / B2 / B1 / C1 / C2 / D 英文 GitLab MR 文案
- [09_OFFLINE_MEETING_BRIEF.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/09_OFFLINE_MEETING_BRIEF.md) — FASER Offline Software Meeting 英文汇报简报
- [10_REPRODUCIBILITY.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/10_REPRODUCIBILITY.md) — 精确 SHA、构建、CTest、HTCondor 与单测复现手册
- [patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches) — 14 份已校验零二进制导出补丁
- [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md) — 精确 Git diffstat、零冲突合并矩阵与补丁清单
- [numbers_digest.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report/numbers_digest.txt) — 全部构建、Part 1 与 Part 2 权威汇总数值摘要
