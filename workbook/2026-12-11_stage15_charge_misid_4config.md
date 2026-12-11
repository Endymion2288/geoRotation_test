# Stage 15：完整 `FASERNU-04` 24-surface 材料图下四配置电荷误判（Charge Mis-ID）系统研究报告

- **日期**：2026-12-11（归约与出图完成于 `2026-12-11T18:08:03Z`）
- **阶段编号**：Stage 15 专题研究（`stage15_fasernu04_material/charge_misid`：`3ST Rotated`、`3ST Unrotated`、`4ST Rotated`、`4ST Unrotated` 全 14 点 `10–5000 GeV` 单能 $\mu^\pm$ + MC24 `100k` `100116/100117` 电荷误判率、抑制倍率与物理机制剖析）
- **基准软件与数据来源**：冻结 Stage 15 隔离覆盖层构建 `exp/stage15-fasernu04-material`（基准 `17d5d485789c67ff384141cfd1882231fce3e28f+stage15_fasernu04_material`，复用补丁 [stage15_fasernu04_material_17d5d485.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage15_fasernu04_material_17d5d485.patch)，主阶段报告见 [2026-12-10_stage15_fasernu04_material_and_6curve_closure.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/workbook/2026-12-10_stage15_fasernu04_material_and_6curve_closure.md)），零重跑生产作业，直接基于冻结 `S15-B1`、`S15-B2`、`S15-B3` 全部 `352` 个紧凑分片（`182,600` 事件）开展全量精确统计分析与可视化
- **运行环境与分析工具**：HTCondor 8 核 SSD-staged `LCG_107`（`x86_64-el9-gcc13-opt`，Python `3.11`、NumPy `1.26.4`、SciPy `1.15.0`、uproot `5.3.11`、Matplotlib `3.8.3`、`faser-mpl-style`）；执行节点 `b9g34p3197.cern.ch`（Schedd `bigbird11.cern.ch`，Cluster `21908892`）
- **核心代码与权威产物**：[stage15_charge_misid.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage15_charge_misid.py)、[stage15_charge_misid_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage15_charge_misid_figures.py)、[submit_stage15_charge_misid.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_stage15_charge_misid.py)、[charge_misid_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/analysis/charge_misid_summary.json)、[charge_misid_status.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/charge_misid_status.json)、[condor_manifest_charge_misid.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/condor_manifest_charge_misid.json)、[figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/figures_index.json)、[bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/bin_counts.json)、[stage15_charge_misid_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/stage15_charge_misid_report.pdf)

---

## 一、阶段目标

1. **四配置全能区电荷误判率定量基线**：在完整 `FASERNU-04` 24-surface 材料图（Stage 15）下，系统测量并对比 `3ST Rotated`、`3ST Unrotated`、`4ST Rotated`、`4ST Unrotated` 4 种配置在全部 14 个单能 $\mu^\pm$ 动量点（`10–5000 GeV`）上的电荷误判率 $P_{\mathrm{misID}} = P(q_{\mathrm{reco}} \neq q_{\mathrm{true}})$ 及阈值动量 $p_{0.5\%}, p_{1\%}, p_{5\%}, p_{10\%}$。
2. **抑制倍率与物理/算法机制解耦**：通过同事件配对检验、跨站型对比、`Pre-Refit CKF` vs `Post-Refit KF1` 阶段拆解、选择条件嵌套敏感性、$\mu^+$ vs $\mu^-$ 电荷对称性、`3ST` 种子先验消融及翻转径迹逐项剖析（`|pull_qop_true|`、`obs / KF-Gauss`、`|s1_x| >= 45 mm` 外圈框架分布），定量区分几何旋转与第 4 站（IFT）各自的贡献与物理/数值机理。
3. **真实能谱 MC24 基准**：在冻结 `100k` MC24 样本（`100116` $\mu^+$ + `100117` $\mu^-$）上给出 4 个旋转重建模式（`3ST`/`4ST` × `Forward`/`Backward`）的总体与分动量箱电荷误判率。
4. **结论前置**：
   - **几何旋转在双站型上均实现量级压制**：在主键 `Full-Station Good95`（`post_refit_ckf1`）下，`3ST` 同事件配对 `Unrot / Rot` 在 `300–2000 GeV` 达 **`34×–331×`**（`1.5 TeV` 峰值 `331×`、`5 TeV` `5.82×`、`30.37% → 5.24%`，全能合并 **`14.92×`**，$p < 10^{-300}$），$p_{1\%}$ 阈值由 `158 GeV` 跃升至 **`3.28 TeV`**（**`20.8×`**）；`4ST` 同事件配对 `Unrot / Rot` 在 `5 TeV` 达 **`>24.9×`**（Bonferroni $\ge 95\%$ CL 下限，`111` vs `0`，$p = 7.70\times 10^{-34}$，全能合并 **`83.0×`**，$p = 3.03\times 10^{-97}$）。
   - **第 4 站（IFT）将旋转配置推至 `>5 TeV` 无阈值区间**：`4ST Rot` 在全 14 个能量点总计仅 **`6 / 28,458`** 例误判（`0.021%`），`5 TeV` 仅 `2/2,301`（`0.087%`），全部 4 档阈值 $p_{0.5\%}, p_{1\%}, p_{5\%}, p_{10\%}$ 均 **`> 5000 GeV`**；`5 TeV` 跨站型 `3ST Rot / 4ST Rot` 增益达 **`60.3×`**（Fisher $p = 8.67\times 10^{-35}$），`S15-B2` 同事件配对更达 **`86.0×`**（`86` vs `1`，$p = 1.14\times 10^{-24}$）。
   - **反转机制清晰分离**：`3ST Rot` 高能翻转本质为有限曲率分辨率下的高斯零穿越（`3.5 → 5 TeV` `obs/KF-Gauss = 1.61 → 1.18`，`1–5 TeV` `82.3%` 位于 `|pull| <= 3`）；`4ST Rot` 全部 `6/6`（`100%`）翻转均为 `|pull| > 5` 的罕见非高斯极端尾，且 **`5/6`（`83.3%`）位于外圈 `|s1_x| >= 45 mm` 机械框架区**（相对薄硅区富集 `8.57×`，Fisher $p = 0.0282$）；未旋转配置在 `KF1` 重拟合呈现截然相反行为——`3ST Unrot` 恶化（`5 TeV`: `23.72% → 30.37%`）而 `4ST Unrot` 减半（`10.26% → 5.27%`），旋转配置在 CKF 与 KF1 间高度稳定；4 配置均无显著 $\mu^+/\mu^-$ 电荷不对称（合并 $p = 0.474–1.000$）。
   - **MC24 `100k` 真实能谱**：`3ST Forward` 为 `23/47,042`（`0.0489%`），`4ST Forward` 降至 `11/46,379`（`0.0237%`，降 **`2.06×`**，Fisher $p = 0.0578$），且 `p < 100 GeV` 区间内 `3ST Fwd`、`4ST Fwd`、`4ST Bwd` 全部为 **`0`** 例。

---

## 二、工作内容

1. **冻结数据源与坐标系/符号定义**：
   - 完整复用 Stage 15 冻结紧凑输出（共 `352` 分片、`182,600` 事件，零重跑模拟/重建）：
     - **`S15-B1` (`scan3st`)**：`112/112` 分片、`39,200` 源事件、`319,200` 径迹行，覆盖 14 个单能 $\mu^\pm$ 点（`10, 15, 25, 40, 60, 100, 150, 300, 500, 1000, 1500, 2000, 3500, 5000 GeV`），包含 `3st_rot`（`rot_3st_fwd`）、`3st_unrot`（`unrot_3st_fwd`）、`rot_3st_bwd` 及 `10/100/1000/3500 GeV` 种子先验消融臂（`rot_3st_fwd_prior100`、`rot_3st_fwd_prior10k`）。
     - **`S15-B2` (`scan4st`)**：`140/140` 分片、`43,400` 源事件、`390,600` 径迹行，覆盖相同 14 个能量点，包含 `4st_rot`（`rot_4st_fwd`）、`4st_unrot`（`unrot_4st_fwd`）、`rot_4st_bwd` 及同事件配对 3 站对照臂 `rot_3st_fwd_paired`。
     - **`S15-B3` (`mc24_val`)**：`100/100` 分片、`100,000` 源事件（`50k` `100116` $\mu^+$ + `50k` `100117` $\mu^-$），覆盖 4 个旋转重建模式（`3station_forward`、`3station_backward`、`4station_ift_forward`、`4station_ift_backward`）。
   - **坐标系、单位与符号约定**：空间坐标统一在 **FASER 物理全局系 $F$**（单位 `mm`，用于 `s1_x_F_mm`、`x0_F_mm`、`rmax_hit_mm`），动量与曲率单位分别为 `GeV` 与 `GeV^-1`；参考面：`3ST` 取 S1 入口 $z_{\text{ref}} \approx 0\text{ mm}$，`4ST` 取 IFT 入口 $z_{\text{ref}} \approx -1908\text{ mm}$；真值电荷 $q_{\text{true}}$ 由 PDG 编码定义（$-13\,(\mu^+)\to +1$，$+13\,(\mu^-)\to -1$），重建电荷 $q_{\text{reco}} = \operatorname{sign}((q/p)_{\text{fit}})$（有限非零时取 $\pm 1$，否则记为无效 `0`）。
   - **主选择与嵌套选择**：主口径 `Full-Station Good95`（`has_track == 1 & is_good95 == 1`，且 `3ST` 要求 `{25, 27, 29} <= wafer_vol_vec`、`4ST` 要求 `{2, 25, 27, 29} <= wafer_vol_vec`），辅以 `Inclusive Good95`（匹配分片 `summary.json` 口径）与 `All Reconstructed`（`has_track == 1`，检验坏 $\chi^2$ 翻转）。
   - **完整一致性校验（`integrity.all_passed = true`）**：`S15-B1`（`912` 组 arm-stage）与 `S15-B2`（`1,260` 组 arm-stage）共计 **`0 / 2,172`** 项与分片 `summary.json` 的 `n_charge_misid` 或 `n_good95` 偏差；全部 `352` 分片 **`0`** 个重复 `EventKey`、**`0`** 例 `q_true`/PDG 错配、**`0`** 例 `q_reco`/符号错配、**`0`** 例无效或零值 `q_reco`。
2. **精确统计与理论方法（[stage15_charge_misid.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage15_charge_misid.py)）**：
   - **区间与上限**：所有 $k > 0$ 误判率采用精确 Clopper–Pearson 95% 双侧置信区间（同步保存 Wilson 95% CI），$k = 0$ 给出精确单侧 95% CL 上限 $1 - 0.05^{1/N}$。
   - **配对与跨站型检验**：同一事件内的 `Unrot` vs `Rot`、`4ST Rot` vs `3ST Rot paired`、`Default` vs `prior100/10k` 采用精确双侧 McNemar 二项检验；当分母臂 $k_{\text{den}} = 0$ 且分子臂 $k_{\text{num}} > 0$ 时，给出保守 Bonferroni $\ge 95\%$ CL 比值下限 $\mathrm{CI}_{95,\mathrm{lo}}^{\mathrm{num}} / \mathrm{CI}_{95,\mathrm{hi}}^{\mathrm{den}}$（在独立样本及配对联合覆盖下均保守保证 $\ge 95\%$ 置信水平）。跨批次比较（`3ST Rot` vs `4ST Rot`）、$\mu^+$ vs $\mu^-$ 电荷对称性与径向区比较采用精确双侧 Fisher 检验。
   - **高斯零穿越预期与阈值动量**：逐径迹 KF 预期 $P_{\mathrm{misID}}^{\mathrm{KF-Gauss}} = \frac{1}{N}\sum_{i=1}^N \Phi(-|q/p|_{\text{true},i}/\sigma_{\text{KF},i})$；理论下界 `L2b-width`（`121×121` 2D G4 + `I4` 能损涨落，40 点加密网格）预期 $P_{\mathrm{misID}}^{\mathrm{L2b-Gauss}} = \Phi(-1 / (p\,\sigma_{q/p}^{\mathrm{L2b}}))$；阈值动量 $p_{0.5\%}, p_{1\%}, p_{5\%}, p_{10\%}$ 在相邻能量点间按 $\log p$–$\operatorname{logit}(P_{\mathrm{misID}})$（零括号点按 $\log p$–线性率）插值并同步传递 95% CI。
3. **8 核 HTCondor 批处理、代码审查与回归测试**：
   - 通过 [submit_stage15_charge_misid.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_stage15_charge_misid.py) 在提交前实时探查 18 个兼容 EL9 schedd（硬排除 `bigbird20/21`），择优选择综合负载最低的 **`bigbird11.cern.ch`**（`total=9,294, idle=6,663, running=2,631, capacity=9,033`），提交 Cluster **`21908892`**（`8 CPUs, 16 GB RAM, 8 GB disk, microcentury`，`AFS` 提交目录 `/afs/cern.ch/user/x/xcheng/condor/geoRotation_test/stage15_fasernu04_material/charge_misid`，`.sub = 938 B`）。
   - 作业在 `b9g34p3197.cern.ch` 将全部输入暂存至本地 SSD（`181 MiB`，`81 s`），随后并行执行分析（`25 s`）与出图（`17 s`），Condor 总执行时间 **`133 s`**（`peak_rss = 383,988 KiB ≈ 0.37 GiB`，`.err = 0 B`）。
   - 全部核心分析与绘图脚本在提交生产前均经独立 `gemini-4-neon-xhigh` 审阅者逐行（Line 1–EOF）审查通过（`rev-cmisid-ana-r2`、`rev-cmisid-fig-r2` 均 **`0 P0 / 0 P1`**），仓库单元测试 [test_stage15_charge_misid.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_stage15_charge_misid.py)（`13` 项）与 [test_stage15_charge_misid_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_stage15_charge_misid_figures.py)（`8` 项）合计 **`21/21` 全部通过**。
   - **复现命令**：`python3 scripts/submit_stage15_charge_misid.py --submit`（分析入口 `analysis/stage15_charge_misid.py --workers 8`，出图入口 `analysis/stage15_charge_misid_figures.py`）。

---

## 三、详细数据

### 3.1 四配置全 14 能量点电荷误判率与抑制/增益倍率主表（`Full-Station Good95`，`post_refit_ckf1`）

坐标系：FASER 物理系 $F$；参考面：`3ST` 为 S1 入口 $z_{\text{ref}} \approx 0\text{ mm}$（`S15-B1`），`4ST` 为 IFT 入口 $z_{\text{ref}} \approx -1908\text{ mm}$（`S15-B2`）；选择：`Full-Station Good95`；阶段：`post_refit_ckf1`；单位：动量 `GeV`，误判率 `%`（$k=0$ 给精确单侧 95% CL 上限 `<UL95`，其余给精确 Clopper–Pearson 95% CI）；抑制/增益比在 $k_{\text{den}}=0$ 且 $k_{\text{num}}>0$ 时标注保守 Bonferroni $\ge 95\%$ CL 下限（`>LB`）。

| $p$ [GeV] | `3ST Rot` ($k/N$, 率 / CI 或 UL) | `3ST Unrot` ($k/N$, 率 / CI 或 UL) | `4ST Rot` ($k/N$, 率 / CI 或 UL) | `4ST Unrot` ($k/N$, 率 / CI 或 UL) | 配对 `3ST Unr/Rot` (McNemar $p$) | 配对 `4ST Unr/Rot` (McNemar $p$) | 跨站型 `3ST Rot / 4ST Rot` (Fisher $p$) |
| ---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `10` | `0/1,829` (`<0.164%`) | `0/1,817` (`<0.165%`) | `0/351` (`<0.850%`) | `0/346` (`<0.862%`) | `—` (`1.00`) | `—` (`1.00`) | `—` (`1.00`) |
| `15` | `0/2,042` (`<0.147%`) | `0/2,033` (`<0.147%`) | `0/1,234` (`<0.242%`) | `0/1,268` (`<0.236%`) | `—` (`1.00`) | `—` (`1.00`) | `—` (`1.00`) |
| `25` | `0/2,220` (`<0.135%`) | `0/2,206` (`<0.136%`) | `0/2,194` (`<0.136%`) | `0/2,233` (`<0.134%`) | `—` (`1.00`) | `—` (`1.00`) | `—` (`1.00`) |
| `40` | `0/2,296` (`<0.130%`) | `0/2,280` (`<0.131%`) | `0/1,782` (`<0.168%`) | `0/1,780` (`<0.168%`) | `—` (`1.00`) | `—` (`1.00`) | `—` (`1.00`) |
| `60` | `0/2,348` (`<0.128%`) | `0/2,328` (`<0.129%`) | `0/2,035` (`<0.147%`) | `0/1,986` (`<0.151%`) | `—` (`1.00`) | `—` (`1.00`) | `—` (`1.00`) |
| `100` | `0/2,366` (`<0.127%`) | `0/2,348` (`<0.128%`) | `0/2,203` (`<0.136%`) | `1/2,130` (`0.047% [0.001, 0.261]`) | `—` (`1.00`) | `>0.01×` (`1.00`) | `—` (`1.00`) |
| `150` | `0/2,407` (`<0.124%`) | `22/2,367` (`0.929% [0.583, 1.404]`) | `1/2,330` (`0.043% [0.001, 0.239]`) | `3/2,195` (`0.137% [0.028, 0.399]`) | **`>3.75×`** (`4.77e-07`) | `3.0×` (`0.500`) | `0.00×` (`0.492`) |
| `300` | `1/2,409` (`0.042% [0.001, 0.231]`) | `58/2,361` (`2.457% [1.871, 3.164]`) | `0/2,346` (`<0.128%`) | `13/2,201` (`0.591% [0.315, 1.008]`) | **`58.0×`** (`1.39e-17`) | **`>1.88×`** (`2.44e-04`) | `>0.01×` (`1.00`) |
| `500` | `3/2,414` (`0.124% [0.026, 0.363]`) | `102/2,373` (`4.298% [3.518, 5.194]`) | `1/2,338` (`0.043% [0.001, 0.238]`) | `16/2,185` (`0.732% [0.419, 1.186]`) | **`34.0×`** (`9.52e-27`) | **`16.0×`** (`2.75e-04`) | `2.91×` (`0.625`) |
| `1000` | `2/2,388` (`0.084% [0.010, 0.302]`) | `204/2,341` (`8.714% [7.603, 9.930]`) | `0/2,353` (`<0.127%`) | `29/2,195` (`1.321% [0.887, 1.892]`) | **`102.0×`** (`1.59e-59`) | **`>5.06×`** (`7.45e-09`) | `>0.06×` (`0.500`) |
| `1500` | `2/2,398` (`0.083% [0.010, 0.301]`) | `332/2,376` (`13.973% [12.603, 15.433]`) | `2/2,317` (`0.086% [0.010, 0.311]`) | `48/2,172` (`2.210% [1.634, 2.919]`) | **`331.0×`** (`7.61e-98`) | **`23.5×`** (`5.68e-14`) | `0.97×` (`1.00`) |
| `2000` | `4/2,398` (`0.167% [0.045, 0.427]`) | `394/2,347` (`16.787% [15.296, 18.362]`) | `0/2,341` (`<0.128%`) | `47/2,183` (`2.153% [1.586, 2.853]`) | **`98.5×`** (`7.93e-118`) | **`>9.39×`** (`1.42e-14`) | `>0.29×` (`0.125`) |
| `3500` | `30/2,377` (`1.262% [0.853, 1.797]`) | `605/2,341` (`25.844% [24.080, 27.668]`) | `0/2,333` (`<0.128%`) | `67/2,189` (`3.061% [2.380, 3.871]`) | **`20.86×`** (`2.44e-151`) | **`>13.89×`** (`2.71e-20`) | **`>5.40×`** (`1.76e-09`) |
| `5000` | `126/2,405` (`5.239% [4.383, 6.206]`) | `718/2,364` (`30.372% [28.523, 32.271]`) | `2/2,301` (`0.087% [0.011, 0.314]`) | `113/2,144` (`5.271% [4.363, 6.303]`) | **`5.82×`** (`2.18e-133`) | **`>24.89×`** (`7.70e-34`) | **`60.28×`** (`8.67e-35`) |
| **全 14 点汇总** | **`168/32,297`** (`0.520% [0.445, 0.605]`) | **`2,435/31,882`** (`7.638% [7.348, 7.935]`) | **`6/28,458`** (`0.021% [0.008, 0.046]`) | **`337/27,207`** (`1.239% [1.111, 1.377]`) | **`14.92×`** (`N=31,863`, $p<10^{-300}$) | **`83.0×`** (`N=26,753`, `3.03e-97`) | 配对见下注 (`43.0×` / `86.0×`) |

- **配对子集与 `S15-B2` 同事件 `3ST Rot vs 4ST Rot` 说明**：
  - 在 `5000 GeV`，`4ST Rot` 独立总体为 `2/2,301`（`0.087%`），但这 2 例翻转径迹在 `4ST Unrot` 下均未通过 `Full-Station Good95`，因此在 `4ST Rot vs Unrot` 同事件配对集合（$N_{\text{pair}} = 2,136$）中 `4ST Rot` 计为 **`0`** 例、而 `4ST Unrot` 计为 **`111`** 例（不对称对 `111` vs `0`，McNemar $p = 7.70\times 10^{-34}$，Bonferroni 下限 **`>24.89×`**）；在 `1500 GeV` 的 `3ST` 配对集合（$N_{\text{pair}} = 2,374$）中为 `331` vs `1`（`331.0×`）。
  - 在 `S15-B2` 同一批事件上同时运行的配对臂 `4st_rot_vs_3st_rot_paired` 给出严格同事件站型增益：全 14 点合并（$N_{\text{pair}} = 27,634$）为 `129` vs `3`（**`43.0×`**，不对称对 `127` vs `1`，McNemar $p = 7.58\times 10^{-37}$）；`1–5 TeV` 合并（$N_{\text{pair}} = 11,107$）为 `128` vs `2`（**`64.0×`**）；`3.5 TeV`（$N_{\text{pair}} = 2,225$）为 `31` vs `0`（McNemar $p = 9.31\times 10^{-10}$）；**`5 TeV`（$N_{\text{pair}} = 2,107$）为 `86`（`4.082%`）vs `1`（`0.047%`），同事件配对增益达 `86.0×`**（McNemar $p = 1.14\times 10^{-24}$）。
  - 未旋转配置的跨站型增益 `3ST Unrot / 4ST Unrot` 在 `150–5000 GeV` 为 **`4.16×–8.44×`**（`5 TeV`: `30.37% / 5.27% = 5.76×`，Fisher $p = 5.61\times 10^{-115}$）。

### 3.2 阈值动量与三种选择口径嵌套对比

#### 表 3.2a：电荷误判阈值动量 $p_{0.5\%}, p_{1\%}, p_{5\%}, p_{10\%}$ [GeV]（`Full-Station Good95`，`post_refit_ckf1` + `pre_refit_ckf` 及理论 `L2b-width` 对照）

坐标系：FASER 物理系 $F$；参考面：S1 (`3ST`) / IFT (`4ST`)；选择：`Full-Station Good95`（`post_refit_ckf1` 分母 $N$ 同表 3.1：`32,297 / 31,882 / 28,458 / 27,207`；`pre_refit_ckf` 分母 $N_{\text{pre}} = 32,301 / 31,959 / 29,030 / 27,846$）；插值方法：$\log p$–$\operatorname{logit}(P_{\mathrm{misID}})$（带 95% CI 括号）；理论下界基于 40 点 `121×121` 2D G4 + `I4` 能损涨落 `L2b-width`（及理想 `L1`）CRLB 高斯预期。

| 配置 / 理论下界 | 阶段 | $p_{0.5\%}$ [GeV] (`95% CI`) | $p_{1\%}$ [GeV] (`95% CI`) | $p_{5\%}$ [GeV] (`95% CI`) | $p_{10\%}$ [GeV] (`95% CI`) |
| --- | :---: | :---: | :---: | :---: | :---: |
| **`3ST Rotated`** | `post_refit_ckf1` | **`2,707.4`** `[2,127, 3,159]` | **`3,280.6`** `[2,784, 3,622]` | **`4,940.4`** `[4,692, >5000]` | **`>5000`** |
| `3ST Unrotated` | `post_refit_ckf1` | `124.4` `[124, 142]` | `158.0` `[141, 206]` | `578.5` `[481, 683]` | `1,122.8` `[1,006, 1,242]` |
| **`4ST Rotated`** | `post_refit_ckf1` | **`>5000`** | **`>5000`** | **`>5000`** | **`>5000`** |
| `4ST Unrotated` | `post_refit_ckf1` | `277.2` `[178, 589]` | `720.6` `[298, 1,083]` | `4,828.2` `[4,216, >5000]` | `>5000` |
| `3ST Rotated` | `pre_refit_ckf` | `2,782.2` `[2,228, 3,195]` | `3,284.2` `[2,830, 3,595]` | `4,969.9` `[4,712, >5000]` | `>5000` |
| `3ST Unrotated` | `pre_refit_ckf` | `247.5` `[166, 311]` | `336.0` `[265, 394]` | `967.3` `[791, 1,163]` | `1,977.6` `[1,750, 2,218]` |
| `4ST Rotated` | `pre_refit_ckf` | `>5000` | `>5000` | `>5000` | `>5000` |
| `4ST Unrotated` | `pre_refit_ckf` | `475.5` `[287, 634]` | `687.2` `[517, 847]` | `2,477.3` `[2,037, 2,942]` | `4,873.2` `[4,267, >5000]` |
| `[THEORY] 3ST L2b-width` | CRLB 40pt | `4,287.6` | `4,752.6` | `>5000` | `>5000` |
| `[THEORY] 3ST L1 clean` | CRLB 40pt | `3,392.6` | `3,752.1` | `>5000` | `>5000` |
| `[THEORY] 4ST+Pb L2b-width` | CRLB 40pt | `>5000` | `>5000` | `>5000` | `>5000` |

- `3ST Rotated` 的 $p_{1\%} = 3,280.6\text{ GeV}$ 达到真实 3 站 `L2b-width` 理论极限 `4,752.6 GeV` 的 `69.0%`（主要受限于当前等权 KF 测量误差设定 $\sigma_{\text{KF}} = 23.1\,\mu\text{m}$ 导致高动量分辨率较 `L2b-width` 宽约 `1.36×`），而相较 `3ST Unrotated`（`158.0 GeV`）将可用动量上限提升 **`20.8×`**；`4ST Rotated` 与 `4ST+Pb L2b-width` 一致，在 `5 TeV` 以内全线维持 `<0.1%`。

#### 表 3.2b：三种嵌套选择口径对比（`post_refit_ckf1`，全 14 点汇总与代表能量点）

坐标系：FASER 物理系 $F$；参考面：S1 (`3ST`) / IFT (`4ST`)；阶段：`post_refit_ckf1`；展示 `Full-Station Good95` $\subset$ `Inclusive Good95` $\subset$ `All Reconstructed` 逐级放宽选择时的误判率变化。

| 配置 | 选择口径 | 全 14 点汇总 ($k/N$, 率) | `10 GeV` | `1000 GeV` | `3500 GeV` | `5000 GeV` | 阈值 $p_{0.5\%}$ / $p_{1\%}$ [GeV] |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`3ST Rot`** | `Full-Station Good95` | `168/32,297` (`0.520%`) | `0/1,829` (`0.00%`) | `2/2,388` (`0.08%`) | `30/2,377` (`1.26%`) | `126/2,405` (`5.24%`) | `2,707` / `3,281` |
| `3ST Rot` | `Inclusive Good95` | `282/32,963` (`0.856%`) | `0/1,864` (`0.00%`) | `13/2,430` (`0.53%`) | `48/2,420` (`1.98%`) | `145/2,444` (`5.93%`) | `462` / `1,479` |
| `3ST Rot` | `All Reconstructed` | `619/38,929` (`1.590%`) | `21/2,782` (`0.75%`) | `43/2,782` (`1.55%`) | `88/2,783` (`3.16%`) | `202/2,778` (`7.27%`) | `149` / `324` |
| `3ST Unrot` | `Full-Station Good95` | `2,435/31,882` (`7.638%`) | `0/1,817` (`0.00%`) | `204/2,341` (`8.71%`) | `605/2,341` (`25.84%`) | `718/2,364` (`30.37%`) | `124` / `158` |
| `3ST Unrot` | `Inclusive Good95` | `2,622/32,745` (`8.007%`) | `0/1,852` (`0.00%`) | `226/2,410` (`9.38%`) | `624/2,401` (`25.99%`) | `752/2,431` (`30.93%`) | `127` / `143` |
| `3ST Unrot` | `All Reconstructed` | `3,273/38,929` (`8.408%`) | `20/2,782` (`0.72%`) | `282/2,782` (`10.14%`) | `738/2,783` (`26.52%`) | `884/2,778` (`31.82%`) | `102` / `126` |
| **`4ST Rot`** | `Full-Station Good95` | **`6/28,458`** (`0.021%`) | `0/351` (`0.00%`) | `0/2,353` (`0.00%`) | `0/2,333` (`0.00%`) | `2/2,301` (`0.09%`) | `>5000` / `>5000` |
| `4ST Rot` | `Inclusive Good95` | `52/30,712` (`0.169%`) | `0/705` (`0.00%`) | `7/2,482` (`0.28%`) | `8/2,457` (`0.33%`) | `17/2,443` (`0.70%`) | `4,280` / `>5000` |
| `4ST Rot` | `All Reconstructed` | `330/43,229` (`0.763%`) | `72/4,193` (`1.72%`) | `13/2,788` (`0.47%`) | `37/2,788` (`1.33%`) | `51/2,789` (`1.83%`) | `1,041` / `1,958` |
| `4ST Unrot` | `Full-Station Good95` | `337/27,207` (`1.239%`) | `0/346` (`0.00%`) | `29/2,195` (`1.32%`) | `67/2,189` (`3.06%`) | `113/2,144` (`5.27%`) | `277` / `721` |
| `4ST Unrot` | `Inclusive Good95` | `716/30,569` (`2.342%`) | `0/731` (`0.00%`) | `79/2,453` (`3.22%`) | `142/2,426` (`5.85%`) | `200/2,417` (`8.27%`) | `143` / `222` |
| `4ST Unrot` | `All Reconstructed` | `1,161/43,232` (`2.686%`) | `69/4,193` (`1.65%`) | `104/2,788` (`3.73%`) | `201/2,790` (`7.20%`) | `258/2,789` (`9.25%`) | `73` / `129` |

- `Inclusive Good95` 相比 `Full-Station Good95` 仅多纳入少量缺失 1 站的短径迹（`3ST Rot` 多 `666` 条即新增 `114` 例误判，`4ST Rot` 多 `2,254` 条即新增 `46` 例误判，令 `4ST Rot` `5 TeV` 率从 `0.09%` 升至 `0.70%`），而取消 `Good95` 质量切（`All Reconstructed`）进一步引入坏 $\chi^2$ 径迹（尤其在 `10 GeV` `4ST` 因 Pb 大角度散射出现 `1.72%` 坏拟合翻转）。这直接印证全站杠杆臂与 `Good95` 质量切对压制非高斯误判的决定性作用。

### 3.3 `Pre-Refit CKF` vs `Post-Refit KF1`、$\mu^+/\mu^-$ 对称性、Backward 对照与种子先验消融

#### 表 3.3a：`Pre-Refit CKF` vs `Post-Refit KF1` 阶段演化（`Full-Station Good95`）

坐标系：FASER 物理系 $F$；参考面：S1 (`3ST`) / IFT (`4ST`)；选择：`Full-Station Good95`（全 14 点汇总分母：`pre_refit_ckf` $N_{\text{pre}} = 32,301 / 31,959 / 29,030 / 27,846$，`post_refit_ckf1` $N_{\text{post}} = 32,297 / 31,882 / 28,458 / 27,207$，对应 `3ST Rot / 3ST Unrot / 4ST Rot / 4ST Unrot`）；单位：误判率 `%`。

| 配置 | `150 GeV` (`Pre → Post`) | `300 GeV` (`Pre → Post`) | `1000 GeV` (`Pre → Post`) | `2000 GeV` (`Pre → Post`) | `3500 GeV` (`Pre → Post`) | `5000 GeV` (`Pre → Post`) | 全 14 点汇总 (`Pre → Post`) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`3ST Rot`** | `0.000% → 0.000%` | `0.042% → 0.042%` | `0.084% → 0.084%` | `0.125% → 0.167%` | `1.303% → 1.262%` | `5.114% → 5.239%` | `0.508% → 0.520%` (`164 → 168`) |
| **`3ST Unrot`** | `0.168% → 0.929%` | `0.759% → 2.457%` | `5.164% → 8.714%` | `10.119% → 16.787%` | `17.690% → 25.844%` | **`23.715% → 30.372%`** | **`5.000% → 7.638%`** (`1,598 → 2,435`) |
| **`4ST Rot`** | `0.043% → 0.043%` | `0.000% → 0.000%` | `0.000% → 0.000%` | `0.000% → 0.000%` | `0.043% → 0.000%` | `0.087% → 0.087%` | `0.024% → 0.021%` (`7 → 6`) |
| **`4ST Unrot`** | `0.045% → 0.137%` | `0.225% → 0.591%` | `2.034% → 1.321%` | `4.007% → 2.153%` | `7.107% → 3.061%` | **`10.264% → 5.271%`** | **`2.180% → 1.239%`** (`607 → 337`) |

- **CKF → KF1 分岔机制**：旋转配置（`3ST Rot` 与 `4ST Rot`）在 `Pre-Refit CKF` 与 `Post-Refit KF1` 间高度一致（全能汇总仅 `164 → 168` 与 `7 → 6`）；而未旋转配置出现截然相反的方向分化——`3ST Unrot` 经 `KF1` 重拟合后在全部 $\ge 150\text{ GeV}$ 点全面恶化（`5 TeV`: `23.72% → 30.37%`，`150 GeV`: `0.168% → 0.929%` 激增 `5.5×`），源于未旋转球面坐标近极点（$\theta_F \to 0$）方向参数化下，`KF1` 重拟合输入协方差放大（对角膨胀）与 $1/\sin\theta_F$ 雅可比病态在短 3 站杠杆臂上放大了符号穿越；相反，`4ST Unrot` 在 `p >= 1 TeV` 经 `KF1` 重拟合后误判率**减半**（`5 TeV`: `10.26% → 5.27%`、`3.5 TeV`: `7.11% → 3.06%`），说明在 4 站完整重拟合中纳入上游 IFT 命中后的长杠杆臂全局约束修正了约半数在 CKF 寻迹阶段发生的未旋转方向漂移。

#### 表 3.3b：$\mu^+$ vs $\mu^-$ 电荷对称性与 Backward 对照（`Full-Station Good95`，`post_refit_ckf1`）

坐标系：FASER 物理系 $F$；参考面：S1 (`3ST`) / IFT (`4ST`)；选择：`Full-Station Good95`；阶段：`post_refit_ckf1`；单位：误判率 `%`。

| 配置 / 对照臂 | $\mu^+$ 全 14 点 ($k/N$, 率) | $\mu^-$ 全 14 点 ($k/N$, 率) | 合并 Fisher $p$ | `5 TeV` $\mu^+$ vs $\mu^-$ (Fisher $p$) | 14 点最小单点 Fisher $p$ |
| --- | :---: | :---: | :---: | :---: | :---: |
| `3ST Rot` (Fwd) | `83/16,227` (`0.511%`) | `85/16,070` (`0.529%`) | **`0.8771`** | `5.12%` (`62/1,210`) vs `5.36%` (`64/1,195`) (`0.8549`) | `0.3698` (`2 TeV`) |
| `3ST Unrot` (Fwd) | `1,207/16,027` (`7.531%`) | `1,228/15,855` (`7.745%`) | **`0.4735`** | `30.63%` (`363/1,185`) vs `30.11%` (`355/1,179`) (`0.7886`) | `0.0894` (`3.5 TeV`) |
| `4ST Rot` (Fwd) | `3/14,220` (`0.021%`) | `3/14,238` (`0.021%`) | **`1.0000`** | `0.00%` (`0/1,151`) vs `0.17%` (`2/1,150`) (`0.2497`) | `0.2497` (`5 TeV`) |
| `4ST Unrot` (Fwd) | `174/13,597` (`1.280%`) | `163/13,610` (`1.198%`) | **`0.5470`** | `5.52%` (`59/1,068`) vs `5.02%` (`54/1,076`) (`0.6296`) | `0.1887` (`1.5 TeV`) |
| `rot_3st_bwd` (伴随臂) | 全 14 点合并 `178/32,457` (`0.548%`) | — | — | `3.5 TeV`: `34/2,398` (`1.418%`)；`5 TeV`: `128/2,423` (`5.283%`) | 与 Fwd (`5.239%`) 一致 |
| `rot_4st_bwd` (伴随臂) | 全 14 点合并 `8/28,401` (`0.028%`) | — | — | `3.5 TeV`: `2/2,356` (`0.085%`)；`5 TeV`: `1/2,317` (`0.043%`) | 与 Fwd (`0.087%`) 一致 |

- 全部 4 种配置在合并全 14 点上均无显著 $\mu^+/\mu^-$ 电荷不对称（$p \ge 0.4735$），单个能量点最小 $p$ 亦与统计涨落相容（注：若按表 3.3b 全 14 点单点检验，旋转配置最小 $p = 0.2497$，未旋转 `3ST` 在 `3.5 TeV` 最小 $p = 0.0894$）；`Backward` 伴随臂与 `Forward` 主臂完全一致。

#### 表 3.3c：`3ST Rot` 种子先验协方差消融配对比较（`Full-Station Good95`，`post_refit_ckf1`）

坐标系：FASER 物理系 $F$；参考面：S1 入口；样本：`S15-B1` `10, 100, 1000, 3500 GeV` 同事件配对（`Default` vs `prior x100` / `prior x10k`）。

| $p$ [GeV] | `Default` vs `prior x100` ($N_{\text{pair}}$, 率对比) | 不对称对 (`def_ok/p100_fl` vs `def_fl/p100_ok`) | McNemar $p$ | `Default` vs `prior x10k` ($N_{\text{pair}}$, 率对比) | 不对称对 (`def_ok/p10k_fl` vs `def_fl/p10k_ok`) | 比值 (`p10k/def`) & McNemar $p$ |
| ---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `10` | `1,690`: `0.000%` vs `0.000%` | `0` vs `0` | `1.00` | `1,450`: `0.000%` vs `0.000%` | `0` vs `0` | `—` (`1.00`) |
| `100` | `2,215`: `0.000%` vs `0.000%` | `0` vs `0` | `1.00` | `2,016`: `0.000%` vs `0.000%` | `0` vs `0` | `—` (`1.00`) |
| `1000` | `2,227`: `0.090%` vs `0.135%` | `1` vs `0` | `1.00` | `2,037`: `0.098%` vs **`0.982%`** | **`18` vs `0`** | **`10.00×`** (`7.63e-06`) |
| `3500` | `2,226`: `1.168%` vs `1.168%` | `2` vs `2` | `1.00` | `2,043`: **`1.126%` vs `4.699%`** | **`79` vs `6`** | **`4.17×`** (`2.44e-17`) |

- 适度放宽种子协方差 **`×100`** 对电荷误判率零统计影响（`3.5 TeV` 同为 `1.168%`，不对称对 `2` vs `2`，$p = 1.00$），证实 Stage 15 默认旋转先验不存在先验收缩失真；而过度膨胀至 **`×10k`** 导致高动量滤波器数值病态/先验过度失约束，使 `1 TeV` 误判率飙升 `10.0×`、`3.5 TeV` 飙升 **`4.17×`**（`1.13% → 4.70%`）。

### 3.4 翻转径迹物理解剖：`obs / KF-Gauss`、`|pull|` 分类与外圈径向分布

#### 表 3.4a：实测误判率与逐径迹 KF 高斯零穿越预期及 `L2b-width` 理论预期比值（`Full-Station Good95`，`post_refit_ckf1`）

坐标系：FASER 物理系 $F$；参考面：S1 (`3ST`) / IFT (`4ST`)；选择：`Full-Station Good95`（各能量点分母 $N$ 同表 3.1）；单位：`P_obs`、`P_KF-Gauss`、`P_L2b-Gauss` 为 `%`。

| 配置 | 指标 | `300 GeV` | `500 GeV` | `1000 GeV` | `1500 GeV` | `2000 GeV` | `3500 GeV` | `5000 GeV` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`3ST Rot`** | `P_obs` / `P_KF-Gauss` | `0.042% / ~0` | `0.124% / 0.006%` | `0.084% / 0.014%` | `0.083% / 0.001%` | `0.167% / 0.010%` | `1.262% / 0.785%` | `5.239% / 4.433%` |
| `3ST Rot` | **`obs / KF-Gauss`** (`obs / L2b`) | `>1e40` | `21.79` | `5.90` | `62.36` | `16.59` | **`1.61`** (`15.64`) | **`1.18`** (`3.87`) |
| `3ST Unrot` | `P_obs` / `P_KF-Gauss` | `2.457% / 0.332%` | `4.298% / 1.103%` | `8.714% / 4.964%` | `13.973% / 8.830%` | `16.787% / 12.721%` | `25.844% / 20.621%` | `30.372% / 26.498%` |
| `3ST Unrot` | `obs / KF-Gauss` (`obs / L2b`) | `7.40` | `3.90` | `1.76` | `1.58` | `1.32` | `1.25` (`320.2`) | `1.15` (`22.42`) |
| **`4ST Rot`** | `P_obs` / `P_KF-Gauss` | `0.000% / ~0` | `0.043% / ~0` | `0.000% / ~0` | `0.086% / 0.007%` | `0.000% / ~0` | `0.000% / ~0` | `0.087% / 0.016%` |
| `4ST Rot` | `obs / KF-Gauss` | `—` | `>1e40` | `—` | `12.72` | `—` | `—` | **`5.42`** |
| `4ST Unrot` | `P_obs` / `P_KF-Gauss` | `0.591% / ~0` | `0.732% / 0.005%` | `1.321% / 0.021%` | `2.210% / 0.080%` | `2.153% / 0.182%` | `3.061% / 0.580%` | `5.271% / 1.440%` |
| `4ST Unrot` | `obs / KF-Gauss` | `4,077` | `142.9` | `61.53` | `27.59` | `11.82` | `5.27` | `3.66` |

#### 表 3.4b：翻转径迹 `|pull_qop_true|`、拟合质量与径向框架区（`|s1_x| >= 45 mm`）剖析（`Full-Station Good95`，`post_refit_ckf1`）

坐标系：FASER 物理系 $F$；参考面：S1 (`3ST`) / IFT (`4ST`)；空间分区：内圈薄硅区 `|s1_x_F| < 45 mm` vs 外圈机械框架区 `|s1_x_F| >= 45 mm`；汇总窗口：全 14 点（`all_energies`）与高动量 `1–5 TeV`（`high_p_1000_5000`）。

| 配置 | 统计窗口 | 翻转数 $N_{\text{flip}}$ | `\|pull\| <= 3` 占比 | `\|pull\| > 5` 占比 | 中位 `\|pull\|` | 中位 $\chi^2/\text{ndof}$ (`flip` vs `ok`) | 中位 `\|qop_fit/true\|` | 外圈 `\|s1_x\| >= 45 mm` 占比 (`flip` vs `ok`) |
| --- | :---: | ---: | :---: | :---: | ---: | :---: | ---: | :---: |
| **`3ST Rot`** | `all_energies` | `168` | `136/168` (`81.0%`) | `14/168` (`8.3%`) | `2.18` | `0.74` vs `0.68` | `0.191` | `74/168` (`44.0%`) vs `36.9%` |
| **`3ST Rot`** | `1–5 TeV` | `164` | **`135/164` (`82.3%`)** | `11/164` (`6.7%`) | **`2.15`** | `0.74` vs `0.68` | `0.191` | `71/164` (`43.3%`) vs `36.9%` |
| `3ST Unrot` | `all_energies` | `2,435` | `1,715/2,435` (`70.4%`) | `331/2,435` (`13.6%`) | `1.98` | `0.95` vs `0.71` | `1.522` | `911/2,435` (`37.4%`) vs `36.9%` |
| **`4ST Rot`** | `all_energies` | **`6`** | **`0/6` (`0.0%`)** | **`6/6` (`100.0%`)** | **`34.27`** | **`1.77` vs `0.76`** | `0.600` | **`5/6` (`83.3%`)** vs `36.8%` |
| `4ST Unrot` | `all_energies` | `337` | `59/337` (`17.5%`) | `227/337` (`67.4%`) | `7.89` | **`4.61` vs `0.84`** | `1.817` | `118/337` (`35.0%`) vs `36.8%` |

- **径向分层定量检验（`all_energies` 合并）**：
  - `4ST Rot` 在薄硅内圈 `|s1_x| < 45 mm` 仅 **`1 / 17,972`（`0.0056%`）**（唯一 1 例出现在 `1.5 TeV`），在外圈框架区 `|s1_x| >= 45 mm` 为 **`5 / 10,486`（`0.0477%`）**（`150 GeV` 1 例、`500 GeV` 1 例、`1.5 TeV` 1 例、`5 TeV` 2 例），外圈富集 **`8.57×`**（精确双侧 Fisher $p = 0.0282$），证实 `4ST Rot` 几乎全部残余翻转均来自外圈机械结构处的罕见非高斯大角度散射/宽簇尾（全部 `6/6` 为 `|pull| > 5`）。
  - `3ST Rot` 全能合并内圈 `94 / 20,378`（`0.461%`）vs 外圈 `74 / 11,919`（`0.621%`，比值 `1.35×`，Fisher $p = 0.0649$）；其中 `2 TeV` 外圈 `4/897` vs 内圈 `0/1,501`（$p = 0.0195$）反映中能区非高斯框架尾，而在 `5 TeV` 纯曲率零穿越主导下内圈 `5.020%` 与外圈 `5.612%` 已高度趋同（$p = 0.570$）。

### 3.5 MC24 `100k` 真实能谱电荷误判率（`S15-B3`：`100116` $\mu^+$ + `100117` $\mu^-$）

坐标系：FASER 物理系 $F$；参考面：`3ST` 为 S1 入口、`4ST` 为 IFT 入口；选择：`MC24 fiducial Good95`（`S15-B3` `100/100` 分片、`100,000` 源事件、`59,789` fiducial 粒子、`0` 无效 `q/p`、`0` refit 失败）；第 3 列按真值电荷 `q_true = ±1` 分组（`combined_100116_100117.modes.<mode>.mup_100116/mum_100117`）；全部 4 模式均为旋转配置。

| 重建模式 | 合并总误判 ($k/N$, 率与 `95% CI`) | `100116` $\mu^+$ / `100117` $\mu^-$ (Fisher $p$) | `<20 GeV` ($k/N$, UL95) | `20–50 GeV` ($k/N$, UL95) | `50–100 GeV` ($k/N$, UL95 或率) | `100–300 GeV` ($k/N$, 率 & CI) | `>300 GeV` ($k/N$, 率 & CI) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`3station_forward`** | **`23/47,042`** (`0.0489% [0.0310, 0.0734]`) | `10/23,107` (`0.0433%`) / `13/23,935` (`0.0543%`) (`0.679`) | `0/1,430` (`<0.209%`) | `0/10,858` (`<0.028%`) | `0/14,174` (`<0.021%`) | `14/16,854` (`0.0831% [0.0454, 0.1393]`) | `9/3,726` (`0.2415% [0.1105, 0.4580]`) |
| `3station_backward` | `16/47,025` (`0.0340% [0.0194, 0.0552]`) | `6/23,087` (`0.0260%`) / `10/23,938` (`0.0418%`) (`0.456`) | `0/1,365` (`<0.219%`) | `0/10,788` (`<0.028%`) | `1/14,196` (`0.0070% [0.0002, 0.0392]`) | `9/16,924` (`0.0532% [0.0243, 0.1009]`) | `6/3,752` (`0.1599% [0.0587, 0.3477]`) |
| **`4station_ift_forward`** | **`11/46,379`** (`0.0237% [0.0118, 0.0424]`) | `3/22,753` (`0.0132%`) / `8/23,626` (`0.0339%`) (`0.227`) | `0/1,309` (`<0.229%`) | `0/10,428` (`<0.029%`) | `0/13,959` (`<0.021%`) | `4/16,921` (`0.0236% [0.0064, 0.0605]`) | `7/3,762` (`0.1861% [0.0748, 0.3830]`) |
| `4station_ift_backward` | `13/46,144` (`0.0282% [0.0150, 0.0482]`) | `6/22,639` (`0.0265%`) / `7/23,505` (`0.0298%`) (`1.000`) | `0/1,274` (`<0.235%`) | `0/10,350` (`<0.029%`) | `0/13,914` (`<0.022%`) | `5/16,845` (`0.0297% [0.0096, 0.0693]`) | `8/3,761` (`0.2127% [0.0919, 0.4187]`) |

- 在真实 LHC 远前向 $\mu^\pm$ 能谱下，`4station_ift_forward` 相对 `3station_forward` 将总电荷误判率压低 **`2.06×`**（`0.0489% → 0.0237%`，其中 `100–300 GeV` 关键箱由 `0.0831%` 降至 `0.0236%`，降 **`3.51×`**，总率双侧 Fisher $p = 0.0578$）；全部 4 个模式在 `<100 GeV` 几乎零误判——`3ST Fwd`、`4ST Fwd`、`4ST Bwd` 全部 `0` 例（分箱单侧 95% CL 上限：`20–100 GeV` `<0.021%–<0.029%`、`<20 GeV` `<0.209%–<0.235%`；合并 `<100 GeV` 为 `0/26,462`、`0/25,696`、`0/25,538`，单侧 95% CL 上限 **`<0.0113%–<0.0117%`**），且 `100116` vs `100117` 无显著电荷不对称（$p \ge 0.227$）。

### 3.6 验收图集与产物索引（`faser-mpl-style` 英文双主图）

- **2 页合订汇报 PDF**：[stage15_charge_misid_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/stage15_charge_misid_report.pdf)（精确 `2` 页，`faser_mpl_style_active = true`，终版微调渲染日志见 [stage15_charge_misid_figures_polished.log](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/logs/stage15_charge_misid_figures_polished.log)）
- **Artist 点位回读与目视验收**：[figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/figures_index.json) 确认全部 **`876`** 个绘制数据点（`fig01`: `15` 条曲线 `306` 点；`fig02`: `36` 条曲线 `570` 点）通过活体 Matplotlib Artist 回读校验且 **`max_rel_diff = 5.00 × 10^-15 <= 1e-12`**，全分辨率目视审查 **`2/2 [VISUAL PASS]`**。
- **冻结数据与运行清单**：[charge_misid_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/analysis/charge_misid_summary.json)、[bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/bin_counts.json)、[charge_misid_status.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/charge_misid_status.json)、[condor_manifest_charge_misid.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/condor_manifest_charge_misid.json)。

| 图编号 | 内容摘要 | 逐图 PDF / PNG | Artist 回读曲线 / 点数 | 验收状态 |
| :-: | --- | :---: | :---: | :-: |
| `Fig 1` | 四配置电荷误判主图（`10–5000 GeV` `Full-Station Good95`、`L2b-width` CRLB 参考线，及下栏 `3ST/4ST` 旋转抑制与跨站型增益倍率含 Bonferroni $\ge 95\%$ CL 下限） | [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/fig01_charge_misid_4config_hero.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/fig01_charge_misid_4config_hero.png) | `15` / `306` | `max_rel_diff = 5.00×10^-15 <= 1e-12`, **`[VISUAL PASS]`** |
| `Fig 2` | 四面板深度物理诊断（(a) `Pre-Refit CKF` vs `Post-Refit KF1`、(b) 三种选择嵌套与 $\mu^+/\mu^-$ 对称性、(c) `obs / KF-Gauss`、`obs / L2b-Gauss` 与 `\|pull\| <= 3` 占比、(d) 内/外圈径向、`3ST` 种子先验消融与 MC24 `100k` 分箱） | [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/fig02_charge_misid_diagnostics.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/fig02_charge_misid_diagnostics.png) | `36` / `570` | `max_rel_diff = 5.00×10^-15 <= 1e-12`, **`[VISUAL PASS]`** |

![Stage 15 4-Configuration Charge Mis-ID Rate (10-5000 GeV) and Suppression/Gain Factors](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/fig01_charge_misid_4config_hero.png)

![Stage 15 Charge Mis-ID Deep Physics Diagnostics](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/fig02_charge_misid_diagnostics.png)

---

## 四、阶段性结论

### 4.1 已验证事实

1. **几何旋转是电荷识别的首要提升因素**：在完整 Stage 15 `FASERNU-04` 24-surface 材料图上，仅打开几何旋转即在 `3ST` 上实现 `300–2000 GeV` **`34×–331×`** 配对抑制（`5 TeV` `30.37% → 5.24%`，全能合并 `14.92×`，$p < 10^{-300}$，$p_{1\%}$ 由 `158 GeV` 推至 `3.28 TeV`），并在 `4ST` 上实现全能合并 **`83.0×`**（`5 TeV` `>24.89×`，`111` vs `0`，$p = 7.70\times 10^{-34}$）压制。
2. **第 4 站（IFT）与几何旋转协同消除 5 TeV 内电荷误判瓶颈**：`4ST Rot` 全 14 点仅 `6/28,458` 例误判（`0.021%`），`5 TeV` 仅 `0.087%`（较 `3ST Rot` 独立跨站降 **`60.3×`**、`S15-B2` 同事件配对降 **`86.0×`**），全部阈值 $p_{0.5\%}, p_{1\%}, p_{5\%}, p_{10\%}$ 均突破 `>5000 GeV`。
3. **翻转物理起源在 `3ST Rot` 与 `4ST Rot` 上彻底分化**：`3ST Rot` 在 `3.5–5 TeV` 已贴近高斯曲率零穿越极限（`obs/KF-Gauss = 1.61 → 1.18`，`1–5 TeV` `82.3%` 为 `|pull| <= 3`、正常 $\chi^2/\text{ndof} = 0.74$）；`4ST Rot` 的全部 `6/6` 例翻转均为 `|pull| > 5`（中位 `34.27`）的极端非高斯尾，且 `5/6`（`83.3%`）集中在外圈 `|s1_x| >= 45 mm` 机械框架区（富集 `8.57×`，Fisher $p = 0.0282$）。
4. **阶段稳定性、电荷对称性与真实能谱验证全部闭合**：旋转配置在 `Pre-Refit CKF` 与 `Post-Refit KF1` 间保持稳定，`3ST` `×100` 种子先验零退化而 `×10k` 导致 `3.5 TeV` 暴涨 `4.17×`；全部 4 配置在单能扫描（$p \ge 0.474$）及 MC24 `100k`（$p \ge 0.227$）上均无显著 $\mu^+/\mu^-$ 电荷不对称；MC24 `100k` 真实能谱下 `4ST Forward` 电荷误判率仅 **`0.0237%`**（较 `3ST Forward` `0.0489%` 降 `2.06×`，`<100 GeV` 全为 `0` 例）。

### 4.2 机制推断与剩余物理限制

1. **未旋转 `KF1` 重拟合在 `3ST` 与 `4ST` 的反方向分化机制**：在未旋转球面坐标近极点（$\theta_F \to 0$）条件下，`KF1` 重拟合输入协方差放大触发的极点雅可比数值失真在短 3 站杠杆臂上缺少足够远程几何约束，直接推高曲率穿越概率（`23.72% → 30.37%`）；而在 4 站完整重拟合中，IFT 命中引入的 `~4.3 m` 长基线强几何约束反过来压制并修正了一半 CKF 寻迹期的符号漂移（`10.26% → 5.27%`）。
2. **`3ST Rot` 高能 `obs / L2b-Gauss = 3.87`（`5 TeV`）的剩余优化空间**：与 Stage 15 动量分辨率闭环一致，`3ST Rot` 在 `5 TeV` 与 `L2b-width` 理论零穿越率（`1.355%` vs 实测 `5.239%`）的差距主要由等权 KF 测量误差 $\sigma_{\text{KF}} = 23.1\,\mu\text{m}$（未按集群宽度 `w=1, 2, >=3` 区分误差）引起的分辨率宽化因子 `~1.36×` 经高斯尾指数放大所致。
3. **`4ST Rot` 外圈 `|s1_x| >= 45 mm` 罕见非高斯极端尾**：全部 `6` 例翻转径迹的高 `|pull|`（中位 `34.27`）、偏高 $\chi^2/\text{ndof}$（中位 `1.77`）及外圈聚集特征（`5/6`）指向支撑结构/框架处的非高斯大角度散射或宽电荷共享集群，而非曲率分辨率耗尽。

---

## 五、下一步计划

1. **与 Stage 15 主线 MR 打包评估**：将本报告的 4 配置电荷误判定量结果（旋转抑制 `34–331×` / `83×`、IFT `5 TeV` `60.3×`–`86.0×` 增益、MC24 `0.0237%` 及零 $\mu^+/\mu^-$ 不对称性）作为 Stage 14+15 后续上游 MR 的物理验收材料，同步在 Run-3 Real Data 与含真实探测器对齐误差的 MC24 留出样本上复核 `3ST/4ST` 电荷识别稳定性（特别是真实对齐残差对 `>1 TeV` 曲率零穿越偏移的影响）。
2. **面向 `3ST` 高能压缩与 `4ST` 外圈尾的定向后续研究**：
   - 在独立留出样本上测试按集群宽度（`w = 1, 2, >=3`）标定的 KF 测量误差，评估其将 `3ST Rot` `5 TeV` 误判率向 `L2b-width` 高斯下限（`1.36%`）与 $p_{1\%}$ 向 `4.75 TeV` 推进的实际幅度。
   - 对 `4ST Rot` 全 14 点中唯有的 `6` 条 `|pull| > 5` 翻转径迹开展事件级 G4/cluster 回放，确认外圈框架处是否存在可由单层 outlier 拒绝门限或宽簇误差放大消除的局部离群命中。
