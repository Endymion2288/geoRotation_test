# Stage 16：统一几何感知 Gluckstern 解析公式、`KalmanFitterTool` 与 `MergeTracksAlg` 缺陷修复及缪子/电子六数据集终版矩阵报告（`final_v1`）

> **覆盖率与版本声明（`final_v1` 终版提交）**：本报告基于冻结终版 8 核归约快照 [`wrapup_status_final_v1.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/wrapup_status_final_v1.json)（完成于 `2026-12-15T14:51:25Z`，前期中期归档完整保留于 [`prelim_v1/`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/prelim_v1/wrapup_status.json)）。全部 `6` 个数据集共覆盖 **`1,822,800`** 个独立物理源事例（含 Stage 16B 新增 `500,000` 事例 `mc24_mu_merge` 重建），其中 **`5/6` 达 `100%` 全量终态**：
>
> | 数据集 ID | 覆盖率 | 分片数 | 源事例数 | 终态说明 |
> | --- | :-: | :-: | ---: | --- |
> | `private_muon` | **`100%`** | `332/332` (`160` 3ST + `172` 4ST) | `826,000` | 全 14 点 `3ST/4ST` 终态全量 |
> | `mc24_muon`（pre-W `p_gen`） | **`100%`** | `100/100` | `500,000` | 官方 `100047/100048` 终态全量（未覆写） |
> | `mc24_muon_eloss`（`bwd`/`fwd`/`merge` + `fig10`） | **`100%`** | `100/100/100` | `500,000` | 复用同 500k 事例 + 新增 Stage 16B `mc24_mu_merge` `100/100` 零失败 |
> | `official_mc24_electron` | **`100%`** | `130/130` | `90,000`（`180,000` 主 $e^\pm$） | 官方 FORESEE `110033+110038+111245` 终态全量 |
> | `official_mc22_100020_electron` | **`100%`** | `32/32` | `40,000` | 官方 MC22 `100020` 终态全量 |
> | `private_electron`（`3ST`） | **`90.1%`** | **`328/364`** | **`366,800`** | 全 14 动量点均已填充（`10–2000 GeV` `100%` 满片，`3500 GeV` `34/40`，`5000 GeV` `10/40`）；剩余 `36` 个高能超长尾分片（`6` 片 `3500 GeV` + `30` 片 `5000 GeV`）按用户指令于 `15:31 CET` 执行 `condor_rm` 干净收尾，**不标为 `100%`** |
> | `4ST` 电子 Veto-Pb（`17.82 X_0`）穿透金丝雀 | **未测量** | `0/2` | `0` | `s16_canary_4st_e_pb_{em,ep}` 同步按用户指令（`15:31 CET`）执行 `condor_rm` 取消长尾作业，显式标为**未测量（按用户指令取消长尾作业）** |

- **日期**：2026-12-15（Stage 16A KF 修复覆盖层验证于 `2026-12-14T20:01:38Z`，Stage 16B `MergeTracksAlg` 修复覆盖层构建验证于 `2026-12-15T12:05:58Z`，`final_v1` 8 核归约与 `73` 张图 Artist 回读验收完成于 `2026-12-15T14:51:25Z`）
- **阶段编号**：Stage 16 完整终版（Stage 16A：统一几何感知 Gluckstern 解析公式审计与冻结、`KalmanFitterTool.cxx` 低动量 `4ST Unrotated` 倒挂根因定位与整矩阵协方差膨胀修复、五数据集缪子/电子双口径矩阵；Stage 16B：Calypso `MergeTracksAlg` 策略源码审查 [`BUG-M1`~`BUG-M5`] 与最小修复补丁、10k 同事例金丝雀闭环、500k `mc24_mu_merge` 生产与 Stage 11 Task 4 能损修正 `mc24_muon_eloss` 三方向 [`bwd`/`fwd`/`merge` + `fig10`] 完整评估）
- **基准软件构型**：
  1. **官方未修改 GitLab `master`（`master_3st`）**：冻结预编译构建 [`base_9efc808c/run`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c/run)（commit `9efc808c9b0e0ae1fe517268ef9b75980275b6ac`；`mc24_mu_merge` 中强制 `--noIFT` 仅运行 `3st_merge` 以规避官方 `BUG-M1`）；
  2. **Stage 16A KF 修复覆盖层（`exp_stage16_kf_fix`）**：基座 [`feat_georotation_tracking_mr/run`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run)（`17d5d485789c67ff384141cfd1882231fce3e28f`）叠加 [`exp_stage16_kf_fix/run`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix/run)（源码 HEAD `c0c29d8c5ac76650837d9e398518ca41c9122af7`；相对 Stage 15 增量补丁 [stage16_kf_fix_delta_on_stage15.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_kf_fix_delta_on_stage15.patch)，相对 `17d5d485` 累计补丁 [stage16_kf_fix_17d5d485.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_kf_fix_17d5d485.patch)，SHA-256 `6a65022f98e44a996851d487d4a4ac642de5c12a9155174733527f68c41e49db`，内置完整 24-surface `FASERNU-04` 双坐标系材料图）；
  3. **Stage 16B KF + `MergeTracksAlg` 修复覆盖层（`exp_stage16_kf_merge_fix`）**：在 `stage16_kf_fix_17d5d485.patch` 之上叠加 [stage16_merge_fix_delta.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_merge_fix_delta.patch)（SHA-256 `c298271c1f5abed0ad99aabc77b5a2513f43bc658a84350fad652c16927afc34`），8 核 HTCondor 构建 [`exp_stage16_kf_merge_fix/run`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix/run)（源码 HEAD `742494d5715b515c810512da9304d5b2b76a0ac7`，5 包覆盖层新增 `libTrkAlgorithms.so`）。
- **运行环境与批处理**：Athena `24.0.41`（`x86_64-el9-gcc13-opt`）生产重建 + `LCG_107`（Python `3.11`、ROOT `6.34.02`、uproot、NumPy、SciPy、Matplotlib、`faser-mpl-style`）8 核并行归约出图；Stage 16A 构建主机 `lxplus905.cern.ch`，Stage 16B 构建主机 `b9p20p1163.cern.ch`（Cluster `16723433` @ `bigbird16.cern.ch`，8 核，`elapsed = 1,643 s`），`final_v1` 终版归约主机 `b9p28p6761.cern.ch`（Cluster `16724726` @ `bigbird16.cern.ch`，8 核，`wall = 594 s` [`stage = 197 s`, `analyze = 297 s`, `figures = 280 s`]，本地 stage `1.2G`，峰值 RSS `1,011.0 MiB` [`1,035,268 KB`]）。
- **核心代码与权威产物**：[stage16_unified_gluckstern.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_unified_gluckstern.py)、[build_stage16_kf_fix_overlay.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/build_stage16_kf_fix_overlay.sh)、[build_stage16_kf_merge_fix_overlay.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/build_stage16_kf_merge_fix_overlay.sh)、[stage16_merge_canary_compare.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_merge_canary_compare.py)、[stage16_gun_runner.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/configs/stage16_gun_runner.py)、[stage16_gun_reduce.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_gun_reduce.cpp)、[stage16_official_reduce.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_official_reduce.cpp)、[stage16_gun_worker.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/stage16_gun_worker.sh)、[stage16_official_worker.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/stage16_official_worker.sh)、[submit_stage16_gun.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_stage16_gun.py)、[submit_stage16_official.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_stage16_official.py)、[stage16_matrix_analyze.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_matrix_analyze.py)、[stage16_matrix_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_matrix_figures.py)、[theory_unified_gluckstern.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/theory/theory_unified_gluckstern.json)、[stage16_matrix_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/stage16_matrix_summary.json)、[matrix_figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/matrix_figures_index.json)、[wrapup_status_final_v1.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/wrapup_status_final_v1.json)、[canary_compare_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/mc24_mu_merge_canary/canary_compare_summary.json)。

---

## 一、阶段目标

1. **统一几何感知 Gluckstern 解析公式审计与冻结**：对用户提出的 FASER 3-station / 4-station 统一几何感知 Gluckstern 公式进行第一性原理数学与几何/磁场/材料审计，区分精确成立部分与需最小修正之处，并以 `FaserFieldTable_v2.root` 和 `FASERNU-04` 真实参数冻结全 40 点与 14 点解析参考曲线。
2. **低动量 `4ST Unrotated` 劣于 `3ST Unrotated` 异常根因定位与修复**：定位 Stage 15 中 `10–40 GeV` 单能枪与 `50–100 GeV` MC24 上 `4ST Unrotated` 动量分辨率及电荷误判反差于 `3ST Unrotated` 的代码根因，提交最小可控补丁并验证修复前后对 `3ST/4ST × Unrot/Rot` 的净效应。
3. **Stage 16B `MergeTracksAlg` 策略源码审查、最小修复与能损修正 MC24 三方向闭环**：逐行审查 Calypso 合并策略（官方 `base_9efc808c` vs 旋转 MR `17d5d485` vs Stage 16），修复全部可定位逻辑与健壮性缺陷（`BUG-M2`~`BUG-M5`，规避官方 `BUG-M1`），完成 10k 同事例金丝雀闭环与 500k `mc24_mu_merge` 生产，并在 Stage 11 Task 4 双参考面缪子能损拟合（`upstream_S1` / `upstream_IFT`）上交付非覆写的 `mc24_muon_eloss`（`bwd` / `fwd` / `merge` + `fig10` 方向对比图集）。
4. **六数据集缪子/电子完整终版实验矩阵**：在统一坐标系（FASER 物理系 $F$）、统一曲率残差定义与双口径分辨率（非参数 `IQR68` + 截断分箱 Poisson-NLL `Direct Gaussian Fit σ`）加精确电荷误判率下，系统比较 `Official Master 3ST`、`S16 Unrotated (3ST/4ST)` 与 `S16 Rotated (3ST/4ST)`，交付 **`73` 张 `faser-mpl-style` 英文图**（`73` PNG + `73` 单图 PDF + `8` 份 9 页合订汇报 PDF，完成 3 项终版打磨）。
5. **结论前置**：
   - **统一几何感知 Gluckstern 公式主体 100% 精确，3 项最小修正后闭式与矩阵闭合至 `3.81 × 10^-16`**：在真实 `FASERNU-04` 参数下给出 $\delta_{3\mathrm{st}}(p) = \sqrt{(1.1480\times 10^{-4}\,p)^2 + (0.011244)^2}$ 与 $\delta_{4\mathrm{st}}(p) = \sqrt{(9.8868\times 10^{-10} p^4 + 3.7346\times 10^{-4} p^2 + 3.3754)/(p^2 + 30771.6)}$（$p$ 单位 GeV），交叉动量 $\sqrt{d_4} = 175.4\text{ GeV}$，高能 `3ST/4ST` 极限增益 `3.65×`（`5 TeV` 理论值 `57.41%` vs `15.83%`），与 `S16 Rot 3ST/4ST` 缪子实测高斯核心宽度高度贴合（`5 TeV` 实测 `60.91%` vs `16.21%`）。
   - **彻底根除 `KalmanFitterTool.cxx` 双重 `10×` 对角协方差膨胀缺陷**：改为单一整矩阵缩放 `cov *= covScale` 后，`private_muon` 低动量 `10–40 GeV` `U4/U3` 倒挂（Stage 15 `1.094–1.235`）全部翻转为正常物理序（Stage 16 **`0.801–0.944`**），`1–5 TeV` `Unrot 3ST` `IQR68` 改善 **`3.4–3.6×`**；`mc24_muon` `500,000` 事例上 `s16_unrot_4st` `[50,100)` GeV 错判归零（`28/16,665 → 0/17,805`）、`s16_unrot_3st` `>=1 TeV` 错判降 **`7.64×`**（`8.029% → 1.050%`），`s16_rot_3st/4st` 高能零退化且 `4ST` 低能 `[10,50)` 效率提升 **`+10%–20%`**。
   - **Stage 16B `MergeTracksAlg` 审查定位 5 项缺陷并零损挽救 4ST 长径迹**：`MergeTracksAlg` 为坐标旋转不变的 ntuple 阶段贪心去重；补丁 [stage16_merge_fix_delta.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_merge_fix_delta.patch) 在 `MergeTracksAlg.h` ABI 零改动下根除 `BUG-M2`~`BUG-M5`（`13/13` CTest、`1,200/1,200` 原生材料零偏差）；10k 同事例金丝雀证实 `s16_rot 4st_merge` 挽救 **`+86`** 例、`s16_unrot 4st_merge` 挽救 **`+56`** 例（`0` 例损失），且 `official_master 3st_merge` 与 Stage 15 逐事例闭合（`max_dp = 0.0 MeV`、`outside_union = 0`）。
   - **Stage 11 Task 4 能损修正 `mc24_muon_eloss`（500k `bwd/fwd/merge`）精确消除低动量偏差并展现 `MERGE` 优势**：双参考面拟合（`upstream_S1` / `upstream_IFT`）闭环 `< 0.06%`（`0.0581% / 0.0557%`），使 `[10,25)` GeV `s16_rot_3st/4st` 残差中心 $\mu$ 从 `+21.22% / +19.26%` 归零至 **`+0.01% / +0.01%`**、`IQR68` 收窄 **`2.26× / 2.01×`**（`7.76% → 3.43%`、`6.19% → 3.09%`）；全谱 `MERGE` 相对 `BWD` 在全部 5 条配置上同步提高有效径迹产额（`+0.63%–+1.69%`，`+2,260..+6,043` 条）并降低电荷误判率（`0.561×–0.848×`），其中 `>=1 TeV` `s16_rot_3st` 降至 **`0.097%`**（相对 `master_3st` `4.128%` 压制 `42.6×`）、`s16_rot_4st` 降至 **`0.079%`**（`All p` **`0.040%`**）。
   - **几何旋转在全部 6 个缪子与电子终版数据集上均保持决定性压制**：`private_muon`（`100%`）`1–2 TeV` `Master 3ST / S16 Rot 3ST` 配对抑制 **`93.7×–101.1×`**，`S16 Rot 4ST` 全 14 点仅 **`29/289,784` (`0.010%`)**；全部三套电子数据集 `>=1 TeV` 电荷误判率均被旋转压低一至两个量级——`private_electron`（`90.1%`, `328/364`, `366.8k`）`13.197% → 0.802%`（`1–2 TeV` 配对 `41.1×–49.6×`）、`official_mc24_electron`（`100%`）`14.754% → 1.603%`（`1.5–2 TeV` 配对 `20.0×`）、`official_mc22_100020_electron`（`100%`）`10.245% → 0.930%`（`1.5–2 TeV` 配对 `34.0×`）。

---

## 二、工作内容

### 2.1 统一几何感知 Gluckstern 解析公式审计、三项最小修正与冻结系数

在 [stage16_unified_gluckstern.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_unified_gluckstern.py) 中，对用户推导的统一 3ST/4ST 几何感知 Gluckstern 公式执行逐项推导与 `FASERNU-04` 真实几何/磁场/材料核验：

- **100% 精确成立的核心数学框架**：
  1. 站心薄层平面 $z = (z_0, z_1, z_2, z_3) = (-1.86015, +0.04740, +1.23740, +2.42740)\text{ m}$（杠杆臂 $L_1 = 1.90755\text{ m}$，$L_2 = L_3 = 1.19000\text{ m}$），单站弯曲面分辨率 $\sigma_{\mathrm{st}} = (p_{\mathrm{pitch}}/\sqrt{12}) / (\sqrt{6}\cos\alpha) = 9.42998\,\mu\text{m}$（$p_{\mathrm{pitch}}=80\,\mu\text{m}$，$\alpha = 20\text{ mrad}$）；
  2. 二阶差分算子 $T \in \mathbb{R}^{2\times 4}$ 与测量协方差 $R = \sigma_{\mathrm{st}}^2 T T^\top$（强负相关 $\rho_R = -0.73732$），以及分段线性 Peano 帐篷核 $K_1(z)$（支撑于 $[z_0,z_2]$）与 $K_2(z)$（支撑于 $[z_1,z_3]$）；
  3. 广义最小二乘（BLUE）相对曲率分辨率矩阵式 $\delta(p) = p\,\sigma(q/p) = \big[h^\top (p^2 R + Q)^{-1} h\big]^{-1/2}$ 与 3ST/4ST 解析闭式：
     $$\delta_{3\mathrm{st}}(p) = \sqrt{a_3 p^2 + b_3}, \qquad \delta_{4\mathrm{st}}(p) = \sqrt{\frac{a_4 p^4 + b_4 p^2 + c_4}{p^2 + d_4}}$$
     高能渐近斜率 $\sqrt{a_4} = \sqrt{\det R / \alpha_R}$，低能多散射平台 $\sqrt{c_4 / d_4}$，4ST-to-3ST 杠杆臂交叉动量 $p_{\times} = \sqrt{d_4} = 175.42\text{ GeV}$。
- **审计定位并落实的 3 项最小修正**：
  1. **右手定则（RHR）洛伦兹弯曲符号**：在 FASER 物理右手系 $F = (x_F, y_F, z_F)$ 中束流沿 $+z_F$、偶极场 $B_x(z) < 0$，令正场强 $B(z) = -B_x(z) > 0$，则正确洛伦兹方程为 $d^2 y/dz^2 = +c_B \kappa B_x(z) = -c_B \kappa B(z)$（$c_B = 0.299792458\text{ GeV/(c\cdot T\cdot m)}$，$\kappa = q/p$），从而 $D = T y = -h \kappa + \varepsilon$、无偏估计量 $\hat{\kappa} = -(h^\top V^{-1} D)/(h^\top V^{-1} h)$（$\delta(p)$ 对符号不变，但修正了估计量电荷符号）。
  2. **补齐 Trigger ToF + Dipole0 入口窗散射项 $Q_{\mathrm{Trig},11}$**：基于 Stage 15 活体 Geant4 `FASERNU-04` 预算，在 $z_{\mathrm{Trig}} = -0.0412\text{ m}$ 处存在 $x/X_0 = 0.04182$ 的触发闪烁体与偶极窗材料，其杠杆权重 $((z_{\mathrm{Trig}} - z_0)/L_1)^2 = 0.90926$，贡献 $Q_{\mathrm{Trig},11} = 5.43874\times 10^{-6}\text{ GeV}^2$（占总 $Q_{11}$ 的 `13.25%`）。
  3. **Highland 连续空气散射密度 $\rho_{\mathrm{air}}$ 宏观锚定**：以 3ST 谱仪空气柱 $L_{\mathrm{ref}} = L_2 + L_3 = 2.38\text{ m}$ 与 Geant4 空气辐射长度 $X_{0,\mathrm{air}} = 301.52\text{ m}$ 计算 $\lambda_{\mathrm{air}} = 0.0136\sqrt{L_{\mathrm{ref}}/X_0}(1 + 0.038\ln(L_{\mathrm{ref}}/X_0))$，令 $\rho_{\mathrm{air}} = \lambda_{\mathrm{air}}^2 / L_{\mathrm{ref}} = 4.08467\times 10^{-7}\text{ GeV}^2/\text{m}$，规避微元 $dz\to 0$ 对数发散并保持 $Q_{\mathrm{air}}$ 与连续积分闭合。

- **闭式与矩阵闭合验证**：全 40 点与 14 点网格上，矩阵求逆 $\big[h^\top (p^2 R + Q)^{-1} h\big]^{-1/2}$ 与闭式 $(a_3,b_3)/(a_4,b_4,c_4,d_4)$ 最大相对误差仅 **`3.813 × 10^-16`**（双精度机器精度），单元测试 [test_stage16_unified_gluckstern.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_stage16_unified_gluckstern.py) 全部通过。该解析公式严格对应**非辐射最小电离缪子参考线**；在电子数据集上仅作为不含 Bethe–Heitler 轫致辐射与 Veto-Pb 簇射的非辐射基线。

### 2.2 低动量 `4ST Unrotated` 倒挂根因定位、`KalmanFitterTool.cxx` 修复与覆盖层验证

在 Stage 15 中观察到两项反常的未旋转退化：(i) 干净空气隙单能枪 `10–40 GeV` 上 `4ST Unrotated` `IQR68` 反劣于 `3ST Unrotated`（`U4/U3 = 1.094–1.235`）；(ii) MC24 `50–100 GeV` 上 `s15_unrot_4st` 出现 `28/16,665 (0.168%)` 电荷误判（同期 `s15_unrot_3st` 为 `0/18,058`），且 `s15_unrot_3st` 在 `>=1 TeV` 反而比官方 `master_3st` 差 `1.70×`。源码级解剖唯一定位于 `Tracking/Acts/FaserActsKalmanFilter/src/KalmanFitterTool.cxx` 的两处协方差膨胀耦合缺陷：

1. **缺陷 1（对角-only 膨胀破坏相关系数）**：`KalmanFitterTool::getParametersFromTrack()` 在完成晶片面到目标面直线协方差传输（`transportBoundCovarianceStraightLine`）后，执行 `for (int i = 0; i < 6; ++i) cov(i, i) = m_seedCovarianceScale * cov(i, i);`（默认 `m_seedCovarianceScale = 10`）。仅放大对角元而冻结非对角元会将全部相关系数 $\rho_{ij}$ 强行除以 `10`，直接撕裂未旋转球面系近极点（$\theta_F \to 0$）强 $\phi\text{--}\theta$ 及位置–角度相关性，诱发重拟合滤波增益失真与低动量 IFT-S1 跨越段协方差发散。
2. **缺陷 2（冗余二次 `10×` 放大）**：`KalmanFitterTool::fit()` 在接收 `getParametersFromTrack()` 返回值后，紧接着再次执行 `trackParameters.covariance() = cov * 10;`，导致输入 refit 的起始协方差实际对角放大 **`100×`**、非对角仅 **`10×`**。

**最小修复与冻结构建证据**：
- **补丁**：[stage16_kf_fix_delta_on_stage15.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_kf_fix_delta_on_stage15.patch)（累计完整补丁 [stage16_kf_fix_17d5d485.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_kf_fix_17d5d485.patch)）移除 `fit()` 中冗余的 `cov *= 10`，将 `getParametersFromTrack()` 改为单一整矩阵缩放 `cov *= covScale`（含 `std::isfinite(covScale) && covScale > 0.0` 防护），并在 `KalmanFitterCovarianceTransport_test.cxx` 新增回归单测 `testWholeMatrixCovarianceInflationPreservesCorrelations()`，验证未旋转近极点（$\theta_F \approx 1.4\text{ mrad}$）与旋转系下对称性、严格正定性、特征值线性缩放（`< 1e-13`）及全部 $\rho_{ij}$ 严格守恒（`< 1e-14`）。
- **构建与验证记录**（[build_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix/logs/build_manifest.json)）：隔离 4 包覆盖层（`Reconstruction`、`NtupleDumper`、`FaserActsGeometry`、`FaserActsKalmanFilter`），源码 HEAD `c0c29d8c5ac76650837d9e398518ca41c9122af7`，主机 `lxplus905.cern.ch`，耗时 `1,374 s`；**`12/12` CTest 全通过**（`784.40 s`，[ctest_real_frozen_base.log](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix/logs/ctest_real_frozen_base.log)）；双坐标系原生 ACTS 材料查表（[`acts_material_check_stage16_rot.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix/verify/acts_material_check_stage16_rot.json) / [`acts_material_check_stage16_unrot.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_fix/verify/acts_material_check_stage16_unrot.json)）**`1,200/1,200`** 查表点零偏差（`0.0` / `0` 重叠 / `21/21` 边界探针通过）。

### 2.3 Stage 16B：Calypso `MergeTracksAlg` 策略源码审查、`BUG-M1`~`BUG-M5` 修复与构建验证

为回应合作组关于官方 MC24 缪子在 `bwd` / `fwd` / `merge` 三重建模式下、去除上游钨/铅能损后表现的评估需求，对 Calypso 全链路合并架构（官方 `base_9efc808c`、MR 基座 `17d5d485` 与 `exp_stage16_kf_fix`）执行逐行源码审查：

- **精确架构与旋转不变性证明**：
  - `faser_reco.py:371-403` 仅运行 4 条独立 `CKF2`（`3ST/4ST × fwd/bwd`），**不在重建步执行合并**；`MergeTracksAlg` 仅在 `faser_ntuple_maker.py:381-399` 传入 `--CKFTrackType merge` 时于 ntuple 阶段运行。
  - 默认 `acceptTrackSeenByOne = true`（`MergeTracksAlg.h:41`）执行 `mergeMethodGreatestMeasurements`：先拷贝 `forwardTracks`（保留 `TrackFitter::KalmanFitter`），再拷贝 `backwardTracks`（重标 `TrackFitter::Unknown`，供 `NtupleDumperAlg.cxx:1850-1857` 写入 `Track_isForward`），按 `nMeasurements DESC`、`chi2/ndof ASC` 稳定排序（同值时 `forward` 胜出），逐条原样输出（**不重拟合、不改动任何参数**）并删除共享击中数 `> 6`（即 `>= 7`，与 `CKF2.cxx:300` 一致）的剩余候选。
  - **100% 几何旋转不变性**：`mergeMethodGreatestMeasurements` 仅读取离散击中标识符、`measurementsOnTrack()->size()` 与 `fitQuality()`，**不访问任何局部/全局三维坐标、磁场、协方差或传播器**，因此在 `GeometryRotation=True/False` 下严格坐标不变。同时，`CreateTrkTrackTool.cxx:25-97` 与 `KalmanFitterTool.cxx:342-410` 对 `bwd`/`fwd` 均按上游→下游排列 `trackParameters()`，故 `NtupleDumperAlg.cxx:1764-1809` 写入的 `Track_p0/z0` 永远位于最上游探测面（`3ST` 在 `S1`，`4ST` `in_st0>0` 在 `IFT`），从不落在 `S3`。

- **源码审查定位的 5 项缺陷（`BUG-M1`~`BUG-M5`）**：

| 缺陷编号 | 严重度与影响版本 | 精确源码位置 | 缺陷机制与物理后果 | Stage 16B 处置 |
| :-: | --- | --- | --- | --- |
| **`BUG-M1`** | **CRITICAL**（仅官方 `base_9efc808c`；`17d5d485` 已修） | `PhysicsAnalysis/NtupleDumper/scripts/faser_ntuple_maker.py:366-383`（`9efc808c`） | 错误设置 `merge_kwargs["CKFTrackCollectionWithoutIFT"]`、未向 `MergeTrackCfg(configFlags)` 传入 `**merge_kwargs`（L376）且硬编码 `TrackCollection='CKFTrackCollectionMergeWithoutIFT'`（L379-383），导致官方 `master --useIFT --CKFTrackType merge` 静默输出 `3ST merge` | 在 `stage16_official_worker.sh` 中对 `official_master` 强制 `--noIFT` 仅运行 `3st_merge` |
| **`BUG-M2`** | **HIGH**（三版本共有） | `Tracking/TrkAlgorithms/src/MergeTracksAlg.cxx:157-175`（`id == selectedId` 被注释于 L197-220） | 共享击中去重仅比较 `(station, layer, side, strip)` 而遗漏 `phi_module (0..3)` 与 `eta_module (±1)`；同一 `(station,layer,side)` 的 8 块晶片复用相同条号 `0..767`，多径迹事例（$e^+e^-$、$\nu$）不同晶片径迹可发生虚假碰撞并误删 | `MergeTracksHelpers.h` 改用完整 `Identifier` 精确比较 `id == selectedId`（保留 `> 6` 阈值） |
| **`BUG-M3`** | **MEDIUM**（三版本共有） | `MergeTracksAlg.cxx:116-232` vs `NtupleDumperAlg.cxx:1762` | `MergeTracksAlg` 运行在 `NtupleDumperAlg` 的 `st1 && st2 && st3` 长径迹过滤之前；4ST 中缺 S3 的短径迹（如 `IFT+S1+S2` 最多 18 hits）可凭借更多击中先选中并经 `>6` 共享击中删除有效 `S1+S2+S3` 长径迹（14–17 hits），随后自身又被 `NtupleDumperAlg` 丢弃，造成整事例长径迹归零 | 在 `trackCandidateRankLess` 中以 `isLongS1S2S3 DESC` 作为最高排序键，确保长径迹恒优先于短径迹 |
| **`BUG-M4`** | **MEDIUM**（三版本共有；默认 flag 下未激活） | `MergeTracksAlg.cxx:237-327`（L275-281, L286, L319-322） | `mergeMethodSeenByBothForwardAndBackward` 内 `if (deltaPositionMagnitude > 5) continue;` 仅跳出内层 `parameterIndex` 循环，导致 `trackPairs.push_back` 对任意等长 `(fwd,bwd)` 组合无条件执行；且胜出后向径迹未标记 `TrackFitter::Unknown` | 改为 `allWithinSeparation` 标志加 `break`，并对胜出后向径迹补写 `TrackFitter::Unknown` |
| **`BUG-M5`** | **LOW**（三版本共有） | `MergeTracksAlg.cxx:100-106`, `310-315` | 计算 `chiSquared() / numberDoF()` 缺乏 `FitQuality == nullptr`、`ndof <= 0`、`chi2 < 0`、`NaN/Inf` 保护，违反严格弱序（`nMeas <= 5` 时排序异常或 UB） | `safeReducedChi2()` 将所有无效/非有限值统一映射为 `+inf`，严格满足严格弱序 |

- **最小补丁与 8 核 HTCondor 覆盖层构建验证**：
  - **增量补丁**：[stage16_merge_fix_delta.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_merge_fix_delta.patch)（SHA-256 `c298271c1f5abed0ad99aabc77b5a2513f43bc658a84350fad652c16927afc34`）仅改动 4 个文件：`Tracking/TrkAlgorithms/src/MergeTracksHelpers.h`（新增 283 行纯函数辅助实现）、`src/MergeTracksAlg.cxx`（委派调用 helpers）、`test/MergeTracksAlg_test.cxx`（新增 620 行覆盖 `BUG-M2`~`BUG-M5` 全部边界与随机排序单测）及 `CMakeLists.txt`（注册测试），**`MergeTracksAlg.h` 保持零字节改动（ABI 严格兼容）**。
  - **构建与全链验证**（[build_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix/logs/build_manifest.json)，构建脚本 [build_stage16_kf_merge_fix_overlay.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/build_stage16_kf_merge_fix_overlay.sh)）：
    - HTCondor 8 核构建 `bigbird16.cern.ch:16723433` @ `b9p20p1163.cern.ch`，源码 HEAD `742494d5715b515c810512da9304d5b2b76a0ac7`，耗时 `1,643 s`，安装 5 个共享库（`libFaserActsGeometry.so`、`libFaserActsGeometryLib.so`、`libFaserActsKalmanFilter.so`、`libNtupleDumper.so`、`libTrkAlgorithms.so`）及全部 5 份材料图；
    - **CTest 验证**：真实冻结基座上 **`13/13` 100% 通过**（`443.97 s`，[ctest_real_frozen_base.log](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix/logs/ctest_real_frozen_base.log)），其中新增 `TrkAlgorithms_MergeTracksAlg_test_ctest` 耗时 `0.61 s`、`FaserActsKalmanFilter_KalmanFitterCovarianceTransport_test_ctest` 耗时 `0.56 s`；
    - **双坐标系原生 ACTS 材料查表**：[`acts_material_check_stage16b_rot.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix/verify/acts_material_check_stage16b_rot.json) 与 [`acts_material_check_stage16b_unrot.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix/verify/acts_material_check_stage16b_unrot.json) 合计 **`1,200/1,200`** 查表点（`24` surfaces × `25` pts × `2` frames）**零偏差通过**：`max_abs_diff_t_over_X0 = 0.0`、`max_abs_diff_thickness_mm = 0.0`、`n_bin_index_mismatches = 0`、`overlap_count = 0`、Pb 墙 `17.819590 X_0`、12 层 SCT `max = 0.070827 X_0 < 0.25`（`0` chimera bins）、`21/21` `isOnSurface` 边界探针全通过。

### 2.4 六数据集实验矩阵、统计口径与双口径分辨率定义

全部 `6` 个数据集统一在 **FASER 物理右手系 $F$** 中归约与统计（[stage16_matrix_analyze.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_matrix_analyze.py)），按精确文件与 entry 身份键检查去重（全矩阵 **`n_duplicate_keys = 0`**、**`n_summary_mismatches = 0`**、**`all_datasets_ok = true`**）：

| 数据集 ID | 粒子种类 | 几何与输入样本 | 主方向 | 主选择条件 | 真值动量参考 `p_ref` | 曲线集合 | `final_v1` 覆盖率（分片 / 源事例） |
| --- | :-: | --- | :-: | --- | --- | --- | --- |
| `private_muon` | $\mu^\pm$ | `FASERNU-04` 空气隙单能枪（14 动量点 `10–5000 GeV`，$\theta < 2\text{ mrad}$） | `FWD` | `full_station_good95` | `p_gun (clean air gap)` | `master_3st`, `s16_{unrot,rot}_{3st,4st}` | **`100%` FINAL**（`160/160` 3ST + `172/172` 4ST = `332/332`，**`826,000`** 事例） |
| `mc24_muon` | $\mu^\pm$ | `TI12MC04` 官方 MC24 `100047` ($\mu^-$) + `100048` ($\mu^+$)，10 RDO 文件（冻结 Stage 15 `master` 对齐 Stage 16 `s16_{unrot,rot}` 刷新片） | `BWD` | `prl2412_matched` | `p_gen (pre-FASERnu W)` | `master_3st`, `s16_{unrot,rot}_{3st,4st}` | **`100%` FINAL**（`100/100`，**`500,000`** 事例） |
| `mc24_muon_eloss` | $\mu^\pm$ | 同上 `100047/100048` 三源联合（`frozen` + `refresh` + Stage 16B `mc24_mu_merge`） | `MERGE`（含 `BWD`/`FWD`） | `prl2412_matched` | $p_{\mathrm{corr}} = p_{\mathrm{gen}} - \Delta E_{\mathrm{med}}(p_{\mathrm{gen}})$（`3ST` 用 `S1`，`4ST` 用 `IFT`） | `master_3st`, `s16_{unrot,rot}_{3st,4st}` | **`100%` FINAL**（`100/100/100`，**`500,000`** 事例） |
| `private_electron` | $e^\pm$ | `FASERNU-04` 空气隙单能枪（14 动量点 `10–5000 GeV`；`4ST` Pb 金丝雀取消未测） | `FWD` | `full_station_good95` | `p_gun (clean air gap)` | `master_3st`, `s16_{unrot,rot}_3st` | **`90.1%`（`328/364`，`366,800` 事例**；`10–2000 GeV` 满片，`3500 GeV` `34/40`，`5000 GeV` `10/40`；36 片 + 2 片 `4ST` Pb 金丝雀取消） |
| `official_mc24_electron` | $e^\pm$ | `TI12MC04` 官方 MC24 FORESEE 衰变体积双电子 `110033` (`20k`) + `110038` (`20k`) + `111245` (`50k`)，不施加 `longTracks == 1` | `BWD` | `dv_isolated_good95_matched` (`in_dv==1 & dr_partner_s1>0.5 mm`) | `p_gen (DV e+/e-)` | `master_3st`, `s16_{unrot,rot}_3st` | **`100%` FINAL**（`130/130`，**`90,000`** 事例 / **`180,000`** 主 $e^\pm$） |
| `official_mc22_100020_electron` | $e^\pm$ | `TI12MC03` 官方 MC22 `100020`（`PG_elec_logE`，16 RDO 文件）单电子 MDC 对照 | `BWD` | `good95_matched` | `p_gen (MC22 single e+/-)` | `master_3st`, `s16_{unrot,rot}_3st` | **`100%` FINAL**（`32/32`，**`40,000`** 事例） |

- **统一曲率残差**：$r_{q/p} = q_{\mathrm{true}}\,p_{\mathrm{ref}}\,(q/p)_{\mathrm{fit}} - 1$（无量纲；$r_{q/p} < -1$ 等价于重建电荷翻转，$r_{q/p} > 0$ 对应电子轫致辐射能损或低估能损，对正负粒子同号）。
- **双口径分辨率与电荷误判定义**：
  1. **`IQR68`**：$(Q_{84.1345} - Q_{15.8655}) / 2$（绝不除以 `1.349`），`2,000` 次确定性种子 bootstrap 95% CI；
  2. **`Direct Gaussian Fit σ`**：Half-Sample Mode（HSM）寻峰初值 → 3 轮迭代截断分箱 Baker–Cousins Poisson-NLL 高斯拟合（窗口 $[\mu - 2\sigma, \mu + 2\sigma]$，100 bin，收敛判据 $|\Delta\sigma|/\sigma < 10^{-4}$），精确 3×3 Poisson Fisher SE 与 `500` 次 Fisher-scoring bootstrap 95% CI；
  3. **电荷误判率**：$P_{\mathrm{misID}} = k/N$，给出精确非截断双侧 Clopper–Pearson 95% CI（$k = 0$ 时给出单侧 95% CL 上限 $1 - 0.05^{1/N}$），以及同事例配对抑制比（配对 delta 法 95% CI；$k_{\mathrm{den}} = 0$ 时给保守 Bonferroni $\ge 95\%$ CL 下限）与精确双侧 McNemar 检验。

---

## 三、详细数据

### 3.1 统一几何感知 Gluckstern 解析参考冻结系数与 14 点理论值

坐标系：FASER 物理系 $F$；参考面：薄站中心平面 $z = (-1.86015, +0.04740, +1.23740, +2.42740)\text{ m}$；磁场来源：冻结 `FaserFieldTable_v2.root` 轴上积分；数据来源：[theory_unified_gluckstern.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/theory/theory_unified_gluckstern.json)。

| 参数 / 系数 | 冻结数值 | 单位 | 物理含义 |
| --- | ---: | :---: | --- |
| $h_1,\; B_{\mathrm{eff},1}$ | `0.22642127` / `0.487650` | GeV / T | IFT–S1–S2 Peano 场积分与等效场强 |
| $h_2,\; B_{\mathrm{eff},2}$ | `0.16908579` / `0.473958` | GeV / T | S1–S2–S3 Peano 场积分与等效场强 |
| $\sigma_{\mathrm{st}}$ | `9.429976 × 10^-6` | m | 单站 6 层立体硅条有效弯曲面分辨率 |
| $R_{11}, R_{12}, R_{22}$ ($\rho_R$) | `2.5282e-10`, `-2.2756e-10`, `3.7677e-10` (`-0.73732`) | rad² | 位置测量协方差矩阵（强负相关） |
| $Q_{11}, Q_{12}, Q_{22}$ ($\rho_Q$) | `4.1058e-5`, `8.1013e-8`, `3.6147e-6` (`+0.00665`) | GeV² | 总多散射协方差（`Q_Pb,11=3.1907e-5`, `Q_Trig,11=5.4387e-6`, `Q_st=3.2907e-6`, `Q_air=[4.217e-7, 8.101e-8; 8.101e-8, 3.241e-7]`） |
| $a_3,\; \sqrt{a_3}$ | `1.317845 × 10^-8` / `1.14797 × 10^-4` | GeV⁻² / GeV⁻¹ | 3ST 高动量测量斜率项（`11.48% / TeV`） |
| $b_3,\; \sqrt{b_3}$ | `1.264340 × 10^-4` / `0.011244` | — | 3ST 低动量多散射平台（`1.124%`） |
| $a_4,\; \sqrt{a_4}$ | `9.886780 × 10^-10` / `3.14433 × 10^-5` | GeV⁻² / GeV⁻¹ | 4ST 高动量测量斜率项（`3.144% / TeV`，相对 3ST 优 `3.65×`） |
| $b_4,\; c_4,\; d_4$ | `3.73461 × 10^-4`, `3.37538`, `30,771.64` | — / GeV² / GeV² | 4ST 有理闭式系数（交叉动量 $\sqrt{d_4} = 175.42\text{ GeV}$，低能平台 $\sqrt{c_4/d_4} = 1.047\%$） |
| 矩阵 vs 闭式最大相对差 | `3.813 × 10^-16` | — | 40 点与 14 点网格双精度机器精度闭合 |

| $p$ [GeV] | 理论 `3ST` $\delta_{\mathrm{rel}}$ [%] | 理论 `4ST` $\delta_{\mathrm{rel}}$ [%] | 理论 `3ST/4ST` 比值 | 理论 `3ST` 高斯 $P_{\mathrm{misID}}$ [%] | 理论 `4ST` 高斯 $P_{\mathrm{misID}}$ [%] |
| ---: | ---: | ---: | ---: | ---: | ---: |
| `10` | `1.130%` | `1.051%` | `1.08×` | `0` | `0` |
| `15` | `1.138%` | `1.056%` | `1.08×` | `0` | `0` |
| `25` | `1.160%` | `1.072%` | `1.08×` | `0` | `0` |
| `40` | `1.215%` | `1.108%` | `1.10×` | `0` | `0` |
| `60` | `1.319%` | `1.173%` | `1.12×` | `0` | `0` |
| `100` | `1.607%` | `1.330%` | `1.21×` | `0` | `0` |
| `150` | `2.057%` | `1.518%` | `1.35×` | `0` | `0` |
| `300` | `3.623%` | `1.930%` | `1.88×` | `5.17e-166%` | `0` |
| `500` | `5.849%` | `2.376%` | `2.46×` | `7.81e-64%` | `0` |
| `1,000` | `11.535%` | `3.640%` | `3.17×` | `2.17e-16%` | `1.76e-164%` |
| `1,500` | `17.256%` | `5.064%` | `3.41×` | `3.42e-07%` | `4.24e-85%` |
| `2,000` | `22.987%` | `6.554%` | `3.51×` | `0.0007%` | `7.39e-51%` |
| `3,500` | `40.195%` | `11.160%` | `3.60×` | `0.6425%` | `1.61e-17%` |
| `5,000` | `57.410%` | `15.830%` | `3.63×` | `4.0766%` | `1.33e-08%` |

### 3.2 `KalmanFitterTool.cxx` 修复前后直接对照（`Stage 15` vs `Stage 16`）

#### 表 3.2a：干净空气隙单能枪缪子（`FWD`, `full_station_good95`, `p_gun`）`IQR68` 修复前后对照

坐标系：FASER 物理系 $F$；数据来源：Stage 15 [`stage15_summary.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/analysis/stage15_summary.json) vs Stage 16 [`private_muon/stage16_dataset_summary.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/private_muon/stage16_dataset_summary.json)。

| $p$ [GeV] | `S15 U3` | `S15 U4` | `S15 U4/U3`（倒挂） | **`S16 U3`** | **`S16 U4`** | **`S16 U4/U3`**（恢复） | `S15 → S16 R3` | `S15 → S16 R4` |
| ---: | ---: | ---: | :---: | ---: | ---: | :---: | :---: | :---: |
| `10` | `1.585%` | `1.734%` | **`1.094`** | `1.440%` | `1.359%` | **`0.944`** | `1.338% → 1.349%` | `1.393% → 1.239%` |
| `15` | `1.733%` | `2.140%` | **`1.235`** | `1.571%` | `1.376%` | **`0.876`** | `1.465% → 1.411%` | `1.298% → 1.241%` |
| `25` | `1.930%` | `2.361%` | **`1.223`** | `1.787%` | `1.493%` | **`0.835`** | `1.505% → 1.477%` | `1.312% → 1.263%` |
| `40` | `2.376%` | `2.610%` | **`1.099`** | `1.951%` | `1.563%` | **`0.801`** | `1.488% → 1.547%` | `1.350% → 1.299%` |
| `60` | `3.445%` | `2.975%` | `0.864` | `2.160%` | `1.616%` | `0.748` | `1.722% → 1.715%` | `1.399% → 1.342%` |
| `100` | `6.272%` | `3.546%` | `0.565` | `2.719%` | `1.831%` | `0.673` | `2.021% → 1.991%` | `1.436% → 1.512%` |
| `1,000` | `59.404%` | `8.087%` | `0.136` | **`17.585%`** | **`5.265%`** | `0.299` | `13.006% → 12.654%` | `4.111% → 4.033%` |
| `2,000` | `117.595%` | `13.186%` | `0.112` | **`33.718%`** | **`8.978%`** | `0.266` | `24.861% → 23.613%` | `7.135% → 7.092%` |
| `5,000` | `313.200%` | `31.865%` | `0.102` | **`86.055%`** | **`20.898%`** | `0.243` | `61.810% → 63.196%` | `16.413% → 16.715%` |

- **CKF → Refit 因果证据（`pre_ckf_check` vs `post_refit` `IQR68`）**：在 `1000 / 5000 GeV` 上，仍含对角膨胀缺陷的 `master_3st` 经 post-CKF refit 后分辨率反而恶化（`33.70% → 45.26%`、`156.83% → 229.24%`）；修复后的 `s16_unrot_3st` 经 refit 反而大幅改善 `>2×`（`38.45% → 17.58%`、`175.64% → 86.05%`），`s16_unrot_4st` 亦改善 `2.3×–2.8×`（`11.92% → 5.26%`、`57.54% → 20.90%`）；而 `s16_rot_3st/4st` 在 CKF 阶段即达最优（`1000 GeV`: `12.65% → 12.65%`、`4.05% → 4.03%`）。

#### 表 3.2b：官方 MC24 50 万缪子（`BWD`, `prl2412_matched`, `p_gen`）修复前后对照

坐标系：FASER 物理系 $F$；数据来源：Stage 15 [`mc24_charge_id_summary.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/mc24_charge_id/analysis/mc24_charge_id_summary.json) vs Stage 16 [`mc24_muon/stage16_dataset_summary.json`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/mc24_muon/stage16_dataset_summary.json)。

| 配置演化 | `All p` Mis-ID (`S15 → S16`, 降幅) | `>= 1 TeV` Mis-ID (`S15 → S16`, 降幅) | `[50,100)` GeV Mis-ID & `IQR68` | `[100,200)` GeV Mis-ID & `IQR68` | `[200,350)` GeV Mis-ID & `IQR68` |
| --- | :---: | :---: | :---: | :---: | :---: |
| `master_3st`（冻结对照） | `2.659% → 2.659%` (`1.00×`) | `4.721% → 4.721%` (`1.00×`) | `4/18,081 → 4/18,081` (`3.55%`) | `77/30,641 → 77/30,641` (`5.09%`) | `225/35,444 → 225/35,444` (`8.15%`) |
| **`s15 → s16_unrot_3st`** | **`4.548% → 0.577%` (`7.89×`)** | **`8.029% → 1.050%` (`7.64×`)** | `0/18,058 → 0/18,090` (`3.92% → 3.11%`) | `71/30,628 → 8/30,679` (`6.37% → 3.49%`) | `299/35,390 → 44/35,404` (`10.85% → 5.02%`) |
| **`s15 → s16_unrot_4st`** | **`0.537% → 0.256%` (`2.10×`)** | **`0.811% → 0.467%` (`1.74×`)** | **`28/16,665 → 0/17,805`** (`5.46% → 2.97%`) | **`56/29,817 → 1/30,656`** (`5.42% → 2.89%`) | **`104/35,104 → 8/35,427`** (`5.30% → 3.19%`) |
| `s15 → s16_rot_3st` | `0.067% → 0.067%` (`1.00×`) | `0.124% → 0.123%` (`1.01×`) | `0/18,102 → 0/18,123` (`3.08% → 3.07%`) | `1/30,800 → 1/30,822` (`3.25% → 3.25%`) | `6/35,703 → 6/35,733` (`4.43% → 4.43%`) |
| `s15 → s16_rot_4st` | `0.047% → 0.047%` (`0.99×`) | `0.089% → 0.090%` (`0.99×`) | `0/17,387 → 0/17,947` (`2.66% → 2.67%`) | `0/30,754 → 0/30,902` (`2.55% → 2.55%`) | `2/35,932 → 2/35,943` (`2.84% → 2.84%`) |

- `s16_rot_4st` 在低动量 `[10,25)` 与 `[25,50)` GeV 的选中径迹数从 Stage 15 的 `1,356` / `6,495` 跃升至 **`1,625` (`+19.8%`)** / **`7,147` (`+10.0%`)**，且 `IQR68` 同步改善（`6.223% → 6.194%`、`3.758% → 3.697%`），高能段零退化。

---

### 3.3 Stage 16B：10k 同事例金丝雀闭环、缪子能损模型与 `mc24_muon_eloss`（`500k` 三方向对比）

#### 3.3.1 10k 同事例 `MergeTracksAlg` 修复前后金丝雀闭环验证

样本：官方 MC24 `100047_f00_s00000`（`5,000` $\mu^-$）+ `100048_f00_s00000`（`5,000` $\mu^+$）共 `10,000` 事例；HTCondor 作业 `bigbird17.cern.ch:9989078`（[condor_manifest_mc24_mu_merge_canary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/condor_manifest_mc24_mu_merge_canary.json)）；坐标系：FASER / `NtupleDumper`（$p$ 单位 GeV，$z_0/z_1$ 单位 mm）；数据来源：[canary_compare_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/mc24_mu_merge_canary/canary_compare_summary.json)（`summary_reconciliation.ok = true`、`n_is_forward_missing_total = 0`）。

| 对比组 | 修复前 `unmod`（`tracks` / `ev_w_trk` / `prl_good` / `prl_flip`） | 修复后 `fixed`（`tracks` / `ev_w_trk` / `prl_good` / `prl_flip`） | 净增 `fixed − unmod`（挽救 / 损失） | `isForward` 占比 | 实测中位 `Track_z0` [mm]（`frac(z0 < -1500)`） |
| --- | :---: | :---: | :---: | :-: | :---: |
| `s16_rot` `3st_merge` | `9,308` / `9,274` / `7,236` / `4` | `9,309` / `9,275` / `7,236` / `4` | **`+1` / `0` 损失** (`+0` `prl_good`, `+1` `bwd`) | `42.42%` | **`+17.445`** (`0.00%`, S1) |
| **`s16_rot` `4st_merge`** | `9,262` / `9,228` / `7,385` / `2` | `9,348` / `9,314` / `7,388` / `2` | **`+86` / `0` 损失** (`+3` `prl_good`, `+0` `flip`, `+1` `fwd` / `+85` `bwd`) | `47.89%` | **`-1890.105`** (`96.85%`, IFT) |
| `s16_unrot` `3st_merge` | `9,321` / `9,280` / `7,224` / `25` | `9,321` / `9,280` / `7,224` / `25` | `0` / `0` 损失 | `53.40%` | **`+17.445`** (`0.00%`, S1) |
| **`s16_unrot` `4st_merge`** | `9,308` / `9,265` / `7,366` / `13` | `9,364` / `9,321` / `7,371` / `14` | **`+56` / `0` 损失** (`+5` `prl_good`, `+1` `flip`, `+4` `fwd` / `+52` `bwd`) | `49.91%` | **`-1890.105`** (`97.38%`, IFT) |
| `official_master` `3st_merge`（`--noIFT`） | — | `9,340` / `9,304` / `7,220` / `144` | 与 Stage 15 闭合：`max_dp = 0.0 MeV`、`outside_union = 0` | `37.61%` | **`+17.445`** (`0.00%`, S1) |

- **`BUG-M3` 实证与官方 `master` 闭合**：修复补丁在 10k 事例中实现零损失纯增益（`n_events_lost_tracks = 0`、`n_events_is_forward_changed = 0`、`n_events_z0_changed_gt_1mm = 0`），直接证实 `4st_merge` 下大量 `IFT+S1+S2` 短径迹先前吞噬有效 `S1+S2+S3` 长径迹。`official_master 3st_merge` 与 Stage 15 冻结 `bwd/fwd` 逐事例严格对齐（`10,000/10,000`，`max_align_dp_MeV = 0.0`、`n_merge_outside_union = 0`），恢复 `98/98` 条仅 `fwd` 事例与 `401/405` 条仅 `bwd` 事例（`merge/bwd` 径迹事例比 `1.0102×`、`prl_good` 比 `1.0109×`，且 `prl_flip` 由 `bwd 199` / `fwd 204` 降至 `144`）。
- **500k `mc24_mu_merge` 生产校验**：在 4 个空闲 EL9 schedd 上完成 `100/100` 4 核分片零失败生产（`bigbird17:9989310`、`bigbird28:9895859`、`bigbird22:18388680`、`bigbird16:16723475`，紧凑 ROOT 总计 `105.33 MB` [`105,334,369 B`]，`all_streams_aligned = true`、`max_dp_MeV = 0.0`）。在全部 5 条配置的 `prl2412_matched` 选中集合中，`n_is_forward_unknown = 0`，`3ST` 实测中位 `Track_z0 = +14.355 mm`（`frac(z0 < -1500) = 0.0`），`4ST` 实测中位 `Track_z0 = -1890.105 mm`（`frac(z0 < -1500) = 1.0000`），严格证实拓扑匹配参考面。

#### 3.3.2 Stage 11 Task 4 双参考面缪子能损拟合模型（`< 0.06%` 闭环）

针对官方 MC24 缪子穿过上游 FASER$\nu$ 钨目标及 Veto 铅墙产生的能量损失，采用 Stage 11 Task 4 冻结的 Fermi 平台 Bethe–Bloch + 原子屏蔽辐射中值能损公式（[stage16_matrix_analyze.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage16_matrix_analyze.py#L377-L470)）：

$$\Delta E_{\mathrm{med}}(E) = c_0 + c_1 \ln\!\left(\frac{16 E}{E + E_F}\right) + c_2 \frac{E^2}{E + E_s}, \qquad p_{\mathrm{corr}} = p_{\mathrm{gen}} - \Delta E_{\mathrm{med}}(p_{\mathrm{gen}}) \quad [E, p_{\mathrm{corr}}\text{ 单位 GeV}]$$

| 参考面（适用拓扑） | 材料段与厚度 | $c_0$ [GeV] | $c_1$ [GeV] | $c_2$ | $E_s$ [GeV] | $E_F$ [GeV] | 22 节点闭环最大偏差 $\max|\Delta|/p_{\mathrm{corr}}$ | `p_corr < 10 GeV` 丢弃事例数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| `upstream_S1`（`3ST` 与跨拓扑配对） | `I0..I5` (`1,965.82 g/cm²`, `258.38 X_0`) | `3.2035309` | `0.2284445` | `0.0133255` | `69.5025376` | `150.0` | **`0.0581%`**（`130.06 MeV`, `< 0.06%`） | **`7,261`** |
| `upstream_IFT`（`4ST`） | `I0..I3` (`1,841.21 g/cm²`, `240.28 X_0`) | `3.0009144` | `0.2086253` | `0.0121415` | `69.5314543` | `150.0` | **`0.0557%`**（`124.49 MeV`, `< 0.06%`） | **`7,139`** |

- **低动量截断原则**：所有满足 $p_{\mathrm{corr}} < 10.0\text{ GeV}$ 或非有限的事例按 `drop_p_corr_lt_10GeV_never_floor` 策略严格丢弃（绝不截断至 `10 GeV` 下限，避免向 `[10,25)` GeV 箱注入人工正偏置）。
- **低动量消除效果（`mc24_muon` `p_gen BWD` → `mc24_muon_eloss` `p_corr MERGE`）**：`[10,25)` GeV 上 `s16_rot_3st` 高斯中心 $\mu$ 由 `+21.22%` 归零至 **`+0.01%`**、`IQR68` 降 **`2.26×`**（`7.76% → 3.43%`）、`Gauss σ` 降 **`2.10×`**（`5.32% → 2.53%`）；`s16_rot_4st` $\mu$ 由 `+19.26%` 归零至 **`+0.01%`**、`IQR68` 降 **`2.01×`**（`6.19% → 3.09%`）、`Gauss σ` 降 **`1.96×`**（`4.51% → 2.30%`），残余低能宽度与上游 `258.4 / 240.3 X_0` 能损涨落 $\sigma(\Delta E)/p_{\mathrm{corr}}$ 叠加空气隙 Gluckstern 定量吻合。

#### 3.3.3 数据集 3（Stage 16B 新增）：`mc24_muon_eloss`（`100%` FINAL，`100/100/100`，`500,000` 源事例）

坐标系：FASER 物理系 $F$；选择：`prl2412_matched`；真值参考：$p_{\mathrm{corr}}$（`3ST` 用 `upstream_S1`，`4ST` 用 `upstream_IFT`）；`n_duplicate_keys = 0`；数据来源：[mc24_muon_eloss/stage16_dataset_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/mc24_muon_eloss/stage16_dataset_summary.json)。

##### 表 3.3a：`mc24_muon_eloss` 全谱与高能三方向汇总（`BWD` / `FWD` / `MERGE`）及 `MERGE/BWD` 对比

| 配置 | 动量区 | `BWD` Mis-ID (`k/N`, 率) | `FWD` Mis-ID (`k/N`, 率) | **`MERGE` Mis-ID (`k/N`, 率)** | `MERGE/BWD` 产额比 ($\Delta N$) | `MERGE/BWD` 误判比 ($\Delta$ pp) |
| --- | :-: | :---: | :---: | :---: | :---: | :---: |
| `master_3st` | `All p` | `9,497/357,087` (`2.660%`) | `10,090/349,952` (`2.883%`) | **`7,790/360,845` (`2.159%`)** | `1.0105×` (`+3,758`) | **`0.812×`** (`-0.501 pp`) |
| `master_3st` | `>= 1 TeV` | `7,931/166,538` (`4.762%`) | `8,784/162,096` (`5.419%`) | **`6,939/168,082` (`4.128%`)** | `1.0093×` (`+1,544`) | **`0.867×`** (`-0.634 pp`) |
| `s16_unrot_3st` | `All p` | `2,056/356,362` (`0.577%`) | `1,257/347,253` (`0.362%`) | **`1,167/360,607` (`0.324%`)** | `1.0119×` (`+4,245`) | **`0.561×`** (`-0.253 pp`) |
| `s16_unrot_3st` | `>= 1 TeV` | `1,757/166,075` (`1.058%`) | `1,104/160,588` (`0.687%`) | **`1,039/167,873` (`0.619%`)** | `1.0108×` (`+1,798`) | **`0.585×`** (`-0.439 pp`) |
| **`s16_rot_3st`** | `All p` | `240/359,163` (`0.067%`) | `179/352,952` (`0.051%`) | **`193/361,423` (`0.053%`)** | `1.0063×` (`+2,260`) | **`0.799×`** (`-0.013 pp`) |
| **`s16_rot_3st`** | `>= 1 TeV` | `208/167,402` (`0.124%`) | `164/163,222` (`0.100%`) | **`163/168,320` (`0.097%`)** | `1.0055×` (`+918`) | **`0.779×`** (`-0.027 pp`) |
| `s16_unrot_4st` | `All p` | `914/357,536` (`0.256%`) | `386/313,851` (`0.123%`) | **`682/363,579` (`0.188%`)** | `1.0169×` (`+6,043`) | **`0.734×`** (`-0.068 pp`) |
| `s16_unrot_4st` | `>= 1 TeV` | `791/167,683` (`0.472%`) | `297/137,020` (`0.217%`) | **`613/169,927` (`0.361%`)** | `1.0134×` (`+2,244`) | **`0.765×`** (`-0.111 pp`) |
| **`s16_rot_4st`** | `All p` | `171/362,040` (`0.047%`) | `28/319,926` (`0.009%`) | **`146/364,654` (`0.040%`)** | `1.0072×` (`+2,614`) | **`0.848×`** (`-0.007 pp`) |
| **`s16_rot_4st`** | `>= 1 TeV` | `153/169,725` (`0.090%`) | `24/139,912` (`0.017%`) | **`135/170,669` (`0.079%`)** | `1.0056×` (`+944`) | **`0.877×`** (`-0.011 pp`) |

##### 表 3.3b：`mc24_muon_eloss` 主要能箱三方向对比（`N`, `IQR68` / `Gauss σ`, `μ`, `Mis-ID`）

| 配置与能箱 [GeV] | `BWD`（`N`, `IQR68`/`σ`, `μ`, `Mis-ID`） | `FWD`（`N`, `IQR68`/`σ`, `μ`, `Mis-ID`） | **`MERGE`**（`N`, `IQR68`/`σ`, `μ`, `Mis-ID`） |
| --- | :---: | :---: | :---: |
| `master_3st` `[10,25)` | `2,350`, `3.43%`/`2.56%`, `-0.00%`, `0 (0.000%)` | `2,367`, `3.49%`/`2.55%`, `+0.08%`, `0 (0.000%)` | `2,479`, `3.42%`/`2.53%`, `+0.02%`, `0 (0.000%)` |
| `master_3st` `[1000,1300)` | `37,441`, `28.40%`/`22.48%`, `+0.88%`, `834 (2.228%)` | `36,695`, `30.27%`/`23.50%`, `+1.13%`, `924 (2.518%)` | `37,806`, `27.63%`/`22.52%`, `+0.90%`, `613 (1.621%)` |
| `master_3st` `[2000,2500)` | `32,775`, `54.61%`/`42.93%`, `+1.76%`, `2,184 (6.664%)` | `31,731`, `57.17%`/`43.79%`, `+2.39%`, `2,311 (7.283%)` | `33,080`, `52.95%`/`42.55%`, `+2.01%`, `1,951 (5.898%)` |
| `master_3st` `[3400,4400)` | `1,498`, `110.12%`/`78.57%`, `+2.72%`, `257 (17.156%)` | `1,448`, `125.49%`/`92.52%`, `-3.34%`, `285 (19.682%)` | `1,517`, `98.98%`/`77.37%`, `+0.77%`, `233 (15.359%)` |
| `s16_rot_3st` `[10,25)` | `2,456`, `3.43%`/`2.53%`, `+0.01%`, `0 (0.000%)` | `2,459`, `3.42%`/`2.53%`, `+0.02%`, `0 (0.000%)` | `2,491`, `3.43%`/`2.53%`, `+0.01%`, `0 (0.000%)` |
| `s16_rot_3st` `[1000,1300)` | `37,656`, `14.59%`/`14.04%`, `+0.70%`, `14 (0.037%)` | `36,958`, `14.52%`/`14.00%`, `+0.70%`, `12 (0.032%)` | `37,874`, `14.56%`/`14.02%`, `+0.71%`, `11 (0.029%)` |
| `s16_rot_3st` `[2000,2500)` | `32,951`, `27.23%`/`26.38%`, `+0.93%`, `57 (0.173%)` | `31,977`, `27.17%`/`26.41%`, `+0.85%`, `38 (0.119%)` | `33,121`, `27.22%`/`26.41%`, `+0.90%`, `35 (0.106%)` |
| `s16_rot_3st` `[3400,4400)` | `1,506`, `42.40%`/`41.60%`, `+2.26%`, `17 (1.129%)` | `1,456`, `42.39%`/`41.74%`, `+1.80%`, `13 (0.893%)` | `1,515`, `42.35%`/`41.63%`, `+2.20%`, `14 (0.924%)` |
| `s16_rot_4st` `[10,25)` | `2,253`, `3.07%`/`2.30%`, `+0.02%`, `0 (0.000%)` | `2,277`, `3.07%`/`2.31%`, `+0.02%`, `0 (0.000%)` | `2,373`, `3.09%`/`2.30%`, `+0.01%`, `0 (0.000%)` |
| `s16_rot_4st` `[1000,1300)` | `38,004`, `5.09%`/`4.72%`, `+0.52%`, `11 (0.029%)` | `32,918`, `4.96%`/`4.67%`, `+0.45%`, `3 (0.009%)` | `38,231`, `5.09%`/`4.73%`, `+0.53%`, `7 (0.018%)` |
| `s16_rot_4st` `[2000,2500)` | `33,513`, `8.76%`/`8.11%`, `+0.73%`, `47 (0.140%)` | `26,731`, `8.40%`/`7.96%`, `+0.63%`, `6 (0.022%)` | `33,680`, `8.76%`/`8.14%`, `+0.74%`, `41 (0.122%)` |
| `s16_rot_4st` `[3400,4400)` | `1,540`, `13.05%`/`11.91%`, `+1.00%`, `5 (0.325%)` | `1,096`, `12.17%`/`11.47%`, `+0.71%`, `0 (0.000%)` | `1,543`, `13.09%`/`12.06%`, `+1.02%`, `5 (0.324%)` |

- **关键配对抑制比（`mc24_muon_eloss`, `MERGE`）**：`Master 3ST / S16 Rot 3ST` 在 `[1000,1300)` / `[1650,2000)` / `[2000,2500)` / `[3400,4400)` 达 **`60.80×`** / **`68.53×`** / **`58.85×`** / **`17.92×`**（$p \le 6.1\times 10^{-59}$）；纯旋转 `S16 Unrot 3ST / S16 Rot 3ST` 达 **`8.40×`** / **`9.26×`** / **`8.90×`** / **`4.92×`**（$p \le 8.6\times 10^{-14}$），`S16 Unrot 4ST / S16 Rot 4ST` 在 `[1000,1300)` / `[1650,2000)` / `[2000,2500)` 达 **`20.00×`** / **`6.00×`** / **`4.60×`**（$p \le 2.1\times 10^{-16}$）。注意 `4ST FWD` 在高动量段受钨靶簇射影响而损失约 `~13%–29%` 效率（如 `[2000,2500)` `N = 26,731` vs `BWD 33,513`），但 `MERGE` 既完整保留了 `BWD` 的高效率（`33,680`，较 `BWD` 再增 `+167`）又继承了 `FWD` 较优子集的低误判率（`0.140% → 0.122%`）。

---

### 3.4 数据集 1：`private_muon`（`100%` FINAL，`332/332` 分片，`826,000` 源事例）

坐标系：FASER 物理系 $F$；方向：`FWD`；选择：`full_station_good95`；真值参考：`p_gun (clean air gap)`；输入：`160/160` 3ST 分片（`392,000` 事例）+ `172/172` 4ST 分片（`434,000` 事例），`n_duplicate_keys = 0`；数据来源：[private_muon/stage16_dataset_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/private_muon/stage16_dataset_summary.json)（与 `prelim_v1` 全部点值闭合至 `max|Δσ| = 1.77×10^-9`）。

#### 表 3.4a：`private_muon` 全 14 点样本量 $N$、双口径分辨率（`IQR68` / `Direct Gaussian Fit σ`）

| 动量点 [GeV] | `Master 3ST` (`N`, `IQR68` / `Gauss σ`) | `S16 Unrot 3ST` (`N`, `IQR68` / `Gauss σ`) | **`S16 Rot 3ST`** (`N`, `IQR68` / `Gauss σ`) | `S16 Unrot 4ST` (`N`, `IQR68` / `Gauss σ`) | **`S16 Rot 4ST`** (`N`, `IQR68` / `Gauss σ`) |
| --- | :---: | :---: | :---: | :---: | :---: |
| `10` | `16,934`, `1.49%` / `1.24%` | `17,761`, `1.44%` / `1.23%` | `17,896`, `1.35%` / `1.17%` | `3,941`, `1.36%` / `1.16%` | `3,938`, `1.24%` / `1.09%` |
| `15` | `19,939`, `1.56%` / `1.31%` | `20,211`, `1.57%` / `1.29%` | `20,346`, `1.41%` / `1.21%` | `13,532`, `1.38%` / `1.18%` | `13,504`, `1.24%` / `1.08%` |
| `25` | `21,692`, `1.90%` / `1.52%` | `21,981`, `1.79%` / `1.33%` | `22,126`, `1.48%` / `1.26%` | `23,245`, `1.49%` / `1.23%` | `23,340`, `1.26%` / `1.11%` |
| `40` | `21,936`, `2.80%` / `1.88%` | `22,803`, `1.95%` / `1.47%` | `23,018`, `1.55%` / `1.36%` | `19,099`, `1.56%` / `1.32%` | `19,325`, `1.30%` / `1.16%` |
| `60` | `22,501`, `3.77%` / `2.45%` | `23,318`, `2.16%` / `1.71%` | `23,584`, `1.71%` / `1.52%` | `20,650`, `1.62%` / `1.37%` | `21,119`, `1.34%` / `1.22%` |
| `100` | `23,158`, `6.26%` / `3.48%` | `23,337`, `2.72%` / `2.18%` | `23,905`, `1.99%` / `1.86%` | `21,494`, `1.83%` / `1.55%` | `22,253`, `1.51%` / `1.41%` |
| `150` | `23,269`, `8.81%` / `4.77%` | `23,101`, `3.42%` / `2.78%` | `23,992`, `2.47%` / `2.38%` | `21,840`, `2.25%` / `1.89%` | `22,872`, `1.72%` / `1.64%` |
| `300` | `23,539`, `14.28%` / `8.60%` | `22,814`, `5.55%` / `4.67%` | `24,089`, `4.08%` / `3.99%` | `22,002`, `3.12%` / `2.57%` | `23,378`, `2.22%` / `2.16%` |
| `500` | `23,489`, `23.37%` / `14.45%` | `22,615`, `8.82%` / `7.44%` | `24,018`, `6.41%` / `6.17%` | `21,857`, `3.71%` / `3.08%` | `23,456`, `2.69%` / `2.64%` |
| `1,000` | `23,627`, `45.26%` / `29.17%` | `22,654`, `17.58%` / `14.79%` | `24,158`, `12.65%` / `12.35%` | `21,613`, `5.26%` / `4.43%` | `23,329`, `4.03%` / `4.01%` |
| `1,500` | `23,515`, `66.80%` / `43.57%` | `22,709`, `25.65%` / `21.79%` | `24,016`, `18.81%` / `17.93%` | `21,442`, `7.08%` / `6.04%` | `23,266`, `5.54%` / `5.42%` |
| `2,000` | `23,592`, `90.17%` / `56.57%` | `22,686`, `33.72%` / `27.94%` | `24,096`, `23.61%` / `24.08%` | `21,498`, `8.98%` / `7.77%` | `23,442`, `7.09%` / `6.98%` |
| `3,500` | `23,642`, `161.11%` / `102.03%` | `22,625`, `59.59%` / `49.54%` | `24,053`, `41.97%` / `41.20%` | `21,220`, `14.93%` / `13.16%` | `23,305`, `12.01%` / `11.88%` |
| `5,000` | `23,623`, `229.24%` / `148.94%` | `22,623`, `86.05%` / `71.66%` | `24,016`, `63.20%` / `60.91%` | `21,144`, `20.90%` / `18.13%` | `23,257`, `16.72%` / `16.21%` |

#### 表 3.4b：`private_muon` 全 14 点电荷误判率（含精确 CP95 CI / 单侧 95% CL 上限）

| 动量点 [GeV] | `Master 3ST` | `S16 Unrot 3ST` | **`S16 Rot 3ST`** | `S16 Unrot 4ST` | **`S16 Rot 4ST`** |
| --- | :---: | :---: | :---: | :---: | :---: |
| `10` | `0/16,934` (`<0.018%`) | `0/17,761` (`<0.017%`) | `0/17,896` (`<0.017%`) | `0/3,941` (`<0.076%`) | `0/3,938` (`<0.076%`) |
| `15` | `0/19,939` (`<0.015%`) | `0/20,211` (`<0.015%`) | `0/20,346` (`<0.015%`) | `0/13,532` (`<0.022%`) | `0/13,504` (`<0.022%`) |
| `25` | `0/21,692` (`<0.014%`) | `0/21,981` (`<0.014%`) | `0/22,126` (`<0.014%`) | `0/23,245` (`<0.013%`) | `0/23,340` (`<0.013%`) |
| `40` | `0/21,936` (`<0.014%`) | `0/22,803` (`<0.013%`) | `0/23,018` (`<0.013%`) | `0/19,099` (`<0.016%`) | `0/19,325` (`<0.016%`) |
| `60` | `2/22,501` (`0.009%` `[0.001,0.032]`) | `0/23,318` (`<0.013%`) | `0/23,584` (`<0.013%`) | `0/20,650` (`<0.015%`) | `0/21,119` (`<0.014%`) |
| `100` | `12/23,158` (`0.052%` `[0.027,0.090]`) | `3/23,337` (`0.013%` `[0.003,0.038]`) | `1/23,905` (`0.004%` `[0.000,0.023]`) | `1/21,494` (`0.005%` `[0.000,0.026]`) | `0/22,253` (`<0.013%`) |
| `150` | `114/23,269` (`0.490%` `[0.404,0.588]`) | `20/23,101` (`0.087%` `[0.053,0.134]`) | `3/23,992` (`0.013%` `[0.003,0.037]`) | `2/21,840` (`0.009%` `[0.001,0.033]`) | `0/22,872` (`<0.013%`) |
| `300` | `357/23,539` (`1.517%` `[1.364,1.681]`) | `85/22,814` (`0.373%` `[0.298,0.460]`) | `9/24,089` (`0.037%` `[0.017,0.071]`) | `18/22,002` (`0.082%` `[0.048,0.129]`) | `2/23,378` (`0.009%` `[0.001,0.031]`) |
| `500` | `656/23,489` (`2.793%` `[2.586,3.012]`) | `164/22,615` (`0.725%` `[0.619,0.845]`) | `15/24,018` (`0.062%` `[0.035,0.103]`) | `65/21,857` (`0.297%` `[0.230,0.379]`) | `3/23,456` (`0.013%` `[0.003,0.037]`) |
| `1,000` | `1,620/23,627` (`6.857%` `[6.538,7.186]`) | `421/22,654` (`1.858%` `[1.687,2.043]`) | `18/24,158` (`0.075%` `[0.044,0.118]`) | `254/21,613` (`1.175%` `[1.036,1.328]`) | `1/23,329` (`0.004%` `[0.000,0.024]`) |
| `1,500` | `2,391/23,515` (`10.168%` `[9.785,10.561]`) | `598/22,709` (`2.633%` `[2.429,2.850]`) | `30/24,016` (`0.125%` `[0.084,0.178]`) | `284/21,442` (`1.325%` `[1.176,1.487]`) | `3/23,266` (`0.013%` `[0.003,0.038]`) |
| `2,000` | `3,279/23,592` (`13.899%` `[13.460,14.347]`) | `801/22,686` (`3.531%` `[3.294,3.779]`) | `38/24,096` (`0.158%` `[0.112,0.216]`) | `291/21,498` (`1.354%` `[1.203,1.517]`) | `5/23,442` (`0.021%` `[0.007,0.050]`) |
| `3,500` | `5,426/23,642` (`22.951%` `[22.416,23.492]`) | `1,628/22,625` (`7.196%` `[6.862,7.540]`) | `328/24,053` (`1.364%` `[1.221,1.518]`) | `417/21,220` (`1.965%` `[1.783,2.161]`) | `4/23,305` (`0.017%` `[0.005,0.044]`) |
| `5,000` | `6,809/23,623` (`28.824%` `[28.247,29.406]`) | `2,818/22,623` (`12.456%` `[12.029,12.894]`) | `1,251/24,016` (`5.209%` `[4.931,5.498]`) | `484/21,144` (`2.289%` `[2.092,2.500]`) | `11/23,257` (`0.047%` `[0.024,0.085]`) |
| **全谱汇总 `All p`** | **`20,666/314,456`** (`6.572%`) | **`6,538/311,238`** (`2.101%`) | **`1,693/323,313`** (`0.524%`) | **`1,816/274,577`** (`0.661%`) | **`29/289,784`** (`0.010%`) |
| **高能汇总 `>= 1 TeV`** | **`19,525/117,999`** (`16.547%`) | **`6,266/113,297`** (`5.531%`) | **`1,665/120,339`** (`1.384%`) | **`1,730/106,917`** (`1.618%`) | **`24/116,599`** (`0.021%`) |
| **极高能汇总 `>= 2 TeV`** | **`15,514/70,857`** (`21.895%`) | **`5,247/67,934`** (`7.724%`) | **`1,617/72,165`** (`2.241%`) | **`1,192/63,862`** (`1.867%`) | **`20/70,004`** (`0.029%`) |

- **关键同事例配对抑制比（`private_muon`, `FWD`）**：`Master 3ST / S16 Rot 3ST` 在 `1 / 1.5 / 2 / 3.5 / 5 TeV` 达 **`101.06×`** `[61.95,164.86]` / **`95.40×`** / **`93.66×`** / **`17.09×`** / **`5.57×`**（McNemar $p < 10^{-300}$）；`S16 Unrot 4ST / S16 Rot 4ST` 在 `1 / 1.5 / 2 / 3.5 / 5 TeV` 达 **`>60.44×`**（Bonferroni 95% 下限，`253/0`）/ **`283.00×`** / **`95.67×`** / **`137.67×`** / **`59.62×`**（$p \le 1.4\times 10^{-76}$）。

---

### 3.5 数据集 2：`mc24_muon`（`100%` FINAL，`100/100` 分片，`500,000` 源事例，未覆写 pre-W `p_gen`）

坐标系：FASER 物理系 $F$；方向：`BWD`；选择：`prl2412_matched`；真值参考：`p_gen (pre-FASERnu W)`；输入：官方 `100047` $\mu^-$（`250,000`）+ `100048` $\mu^+$（`250,000`），10 RDO 文件 / `100` 分片，`n_duplicate_keys = 0`；数据来源：[mc24_muon/stage16_dataset_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/mc24_muon/stage16_dataset_summary.json)（与 `prelim_v1` 闭合至 `max|Δσ| = 2.64×10^-9`）。

#### 表 3.5a：`mc24_muon` 全 15 箱样本量 $N$、双口径分辨率（`IQR68` / `Direct Gaussian Fit σ`）

| 动量区间 [GeV] ($\langle p \rangle$) | `Master 3ST` (`N`, `IQR68` / `Gauss σ`) | `S16 Unrot 3ST` (`N`, `IQR68` / `Gauss σ`) | **`S16 Rot 3ST`** (`N`, `IQR68` / `Gauss σ`) | `S16 Unrot 4ST` (`N`, `IQR68` / `Gauss σ`) | **`S16 Rot 4ST`** (`N`, `IQR68` / `Gauss σ`) |
| --- | :---: | :---: | :---: | :---: | :---: |
| `[10,25)` (`19.8`) | `1,688`, `7.40%` / `5.18%` | `1,756`, `7.63%` / `5.35%` | `1,811`, `7.76%` / `5.32%` | `1,590`, `6.74%` / `4.96%` | `1,625`, `6.19%` / `4.51%` |
| `[25,50)` (`38.5`) | `7,231`, `4.18%` / `3.36%` | `7,237`, `4.04%` / `3.27%` | `7,287`, `4.05%` / `3.28%` | `6,998`, `4.05%` / `3.20%` | `7,147`, `3.70%` / `2.92%` |
| `[50,100)` (`74.8`) | `18,081`, `3.55%` / `2.77%` | `18,090`, `3.11%` / `2.52%` | `18,123`, `3.07%` / `2.50%` | `17,805`, `2.97%` / `2.36%` | `17,947`, `2.67%` / `2.13%` |
| `[100,200)` (`148.4`) | `30,641`, `5.09%` / `3.77%` | `30,679`, `3.49%` / `2.95%` | `30,822`, `3.25%` / `2.81%` | `30,656`, `2.89%` / `2.36%` | `30,902`, `2.55%` / `2.13%` |
| `[200,350)` (`272.6`) | `35,444`, `8.15%` / `5.98%` | `35,404`, `5.02%` / `4.36%` | `35,733`, `4.43%` / `4.00%` | `35,427`, `3.19%` / `2.66%` | `35,943`, `2.84%` / `2.45%` |
| `[350,500)` (`422.3`) | `29,865`, `11.85%` / `8.98%` | `29,743`, `7.02%` / `6.30%` | `30,045`, `6.11%` / `5.70%` | `29,850`, `3.58%` / `3.02%` | `30,328`, `3.20%` / `2.82%` |
| `[500,750)` (`616.4`) | `35,384`, `16.11%` / `12.67%` | `35,274`, `9.59%` / `8.65%` | `35,601`, `8.23%` / `7.78%` | `35,379`, `3.99%` / `3.46%` | `35,901`, `3.64%` / `3.30%` |
| `[750,1000)` (`874.3`) | `30,261`, `22.26%` / `17.60%` | `30,177`, `13.33%` / `12.27%` | `30,408`, `11.30%` / `10.86%` | `30,338`, `4.70%` / `4.10%` | `30,693`, `4.30%` / `3.92%` |
| `[1000,1300)` (`1150.0`) | `37,068`, `28.46%` / `22.65%` | `36,975`, `17.31%` / `15.84%` | `37,283`, `14.65%` / `14.10%` | `37,253`, `5.56%` / `4.96%` | `37,668`, `5.14%` / `4.76%` |
| `[1300,1650)` (`1472.7`) | `40,592`, `35.72%` / `28.85%` | `40,467`, `21.99%` / `20.34%` | `40,763`, `18.48%` / `17.78%` | `40,744`, `6.59%` / `5.87%` | `41,210`, `6.08%` / `5.66%` |
| `[1650,2000)` (`1819.3`) | `35,831`, `42.55%` / `35.94%` | `35,767`, `26.87%` / `25.28%` | `36,044`, `22.75%` / `22.23%` | `36,165`, `7.78%` / `6.94%` | `36,586`, `7.25%` / `6.71%` |
| `[2000,2500)` (`2222.3`) | `33,794`, `54.30%` / `42.70%` | `33,702`, `32.55%` / `29.57%` | `33,961`, `27.31%` / `26.32%` | `34,014`, `9.54%` / `8.44%` | `34,464`, `8.77%` / `8.14%` |
| `[2500,3000)` (`2708.8`) | `15,199`, `69.05%` / `52.91%` | `15,135`, `39.77%` / `35.98%` | `15,276`, `32.71%` / `31.59%` | `15,292`, `11.31%` / `10.01%` | `15,519`, `10.17%` / `9.49%` |
| `[3000,3400)` (`3165.1`) | `4,327`, `89.70%` / `68.42%` | `4,310`, `48.25%` / `43.61%` | `4,353`, `38.89%` / `38.25%` | `4,324`, `12.95%` / `11.60%` | `4,374`, `11.66%` / `10.66%` |
| `[3400,4400)` (`3616.1`) | `1,772`, `110.06%` / `79.51%` | `1,766`, `55.78%` / `50.62%` | `1,780`, `42.74%` / `41.83%` | `1,765`, `14.98%` / `12.95%` | `1,796`, `13.23%` / `12.05%` |

#### 表 3.5b：`mc24_muon` 全 15 箱电荷误判率（含精确 CP95 CI / 单侧 95% CL 上限）

| 动量区间 [GeV] ($\langle p \rangle$) | `Master 3ST` | `S16 Unrot 3ST` | **`S16 Rot 3ST`** | `S16 Unrot 4ST` | **`S16 Rot 4ST`** |
| --- | :---: | :---: | :---: | :---: | :---: |
| `[10,25)` (`19.8`) | `0/1,688` (`<0.177%`) | `0/1,756` (`<0.170%`) | `0/1,811` (`<0.165%`) | `0/1,590` (`<0.188%`) | `0/1,625` (`<0.184%`) |
| `[25,50)` (`38.5`) | `0/7,231` (`<0.041%`) | `0/7,237` (`<0.041%`) | `0/7,287` (`<0.041%`) | `0/6,998` (`<0.043%`) | `0/7,147` (`<0.042%`) |
| `[50,100)` (`74.8`) | `4/18,081` (`0.022%` `[0.006,0.057]`) | `0/18,090` (`<0.017%`) | `0/18,123` (`<0.017%`) | `0/17,805` (`<0.017%`) | `0/17,947` (`<0.017%`) |
| `[100,200)` (`148.4`) | `77/30,641` (`0.251%` `[0.198,0.314]`) | `8/30,679` (`0.026%` `[0.011,0.051]`) | `1/30,822` (`0.003%` `[0.000,0.018]`) | `1/30,656` (`0.003%` `[0.000,0.018]`) | `0/30,902` (`<0.010%`) |
| `[200,350)` (`272.6`) | `225/35,444` (`0.635%` `[0.555,0.723]`) | `44/35,404` (`0.124%` `[0.090,0.167]`) | `6/35,733` (`0.017%` `[0.006,0.037]`) | `8/35,427` (`0.023%` `[0.010,0.044]`) | `2/35,943` (`0.006%` `[0.001,0.020]`) |
| `[350,500)` (`422.3`) | `301/29,865` (`1.008%` `[0.898,1.128]`) | `62/29,743` (`0.208%` `[0.160,0.267]`) | `7/30,045` (`0.023%` `[0.009,0.048]`) | `34/29,850` (`0.114%` `[0.079,0.159]`) | `6/30,328` (`0.020%` `[0.007,0.043]`) |
| `[500,750)` (`616.4`) | `425/35,384` (`1.201%` `[1.090,1.320]`) | `86/35,274` (`0.244%` `[0.195,0.301]`) | `8/35,601` (`0.022%` `[0.010,0.044]`) | `26/35,379` (`0.073%` `[0.048,0.108]`) | `5/35,901` (`0.014%` `[0.005,0.032]`) |
| `[750,1000)` (`874.3`) | `506/30,261` (`1.672%` `[1.531,1.823]`) | `90/30,177` (`0.298%` `[0.240,0.366]`) | `9/30,408` (`0.030%` `[0.014,0.056]`) | `53/30,338` (`0.175%` `[0.131,0.228]`) | `4/30,693` (`0.013%` `[0.004,0.033]`) |
| `[1000,1300)` (`1150.0`) | `800/37,068` (`2.158%` `[2.013,2.311]`) | `175/36,975` (`0.473%` `[0.406,0.549]`) | `14/37,283` (`0.038%` `[0.021,0.063]`) | `81/37,253` (`0.217%` `[0.173,0.270]`) | `12/37,668` (`0.032%` `[0.016,0.056]`) |
| `[1300,1650)` (`1472.7`) | `1,253/40,592` (`3.087%` `[2.921,3.260]`) | `241/40,467` (`0.596%` `[0.523,0.675]`) | `23/40,763` (`0.056%` `[0.036,0.085]`) | `126/40,744` (`0.309%` `[0.258,0.368]`) | `14/41,210` (`0.034%` `[0.019,0.057]`) |
| `[1650,2000)` (`1819.3`) | `1,396/35,831` (`3.896%` `[3.698,4.102]`) | `285/35,767` (`0.797%` `[0.707,0.894]`) | `30/36,044` (`0.083%` `[0.056,0.119]`) | `164/36,165` (`0.453%` `[0.387,0.528]`) | `28/36,586` (`0.077%` `[0.051,0.111]`) |
| `[2000,2500)` (`2222.3`) | `2,191/33,794` (`6.483%` `[6.223,6.751]`) | `489/33,702` (`1.451%` `[1.326,1.584]`) | `58/33,961` (`0.171%` `[0.130,0.221]`) | `225/34,014` (`0.661%` `[0.578,0.753]`) | `45/34,464` (`0.131%` `[0.095,0.175]`) |
| `[2500,3000)` (`2708.8`) | `1,458/15,199` (`9.593%` `[9.129,10.072]`) | `323/15,135` (`2.134%` `[1.910,2.377]`) | `35/15,276` (`0.229%` `[0.160,0.319]`) | `131/15,292` (`0.857%` `[0.717,1.016]`) | `34/15,519` (`0.219%` `[0.152,0.306]`) |
| `[3000,3400)` (`3165.1`) | `565/4,327` (`13.058%` `[12.067,14.098]`) | `153/4,310` (`3.550%` `[3.018,4.146]`) | `30/4,353` (`0.689%` `[0.465,0.982]`) | `42/4,324` (`0.971%` `[0.701,1.311]`) | `15/4,374` (`0.343%` `[0.192,0.565]`) |
| `[3400,4400)` (`3616.1`) | `296/1,772` (`16.704%` `[14.996,18.524]`) | `100/1,766` (`5.663%` `[4.631,6.845]`) | `19/1,780` (`1.067%` `[0.644,1.662]`) | `23/1,765` (`1.303%` `[0.828,1.949]`) | `6/1,796` (`0.334%` `[0.123,0.726]`) |
| **全谱汇总 `All p`** | **`9,497/357,178`** (`2.659%`) | **`2,056/356,482`** (`0.577%`) | **`240/359,290`** (`0.067%`) | **`914/357,600`** (`0.256%`) | **`171/362,103`** (`0.047%`) |
| **高能汇总 `>= 1 TeV`** | **`7,959/168,583`** (`4.721%`) | **`1,766/168,122`** (`1.050%`) | **`209/169,460`** (`0.123%`) | **`792/169,557`** (`0.467%`) | **`154/171,617`** (`0.090%`) |
| **极高能汇总 `>= 2 TeV`** | **`4,510/55,092`** (`8.186%`) | **`1,065/54,913`** (`1.939%`) | **`142/55,370`** (`0.256%`) | **`421/55,395`** (`0.760%`) | **`100/56,153`** (`0.178%`) |

- **关键同事例配对抑制比（`mc24_muon`, `BWD`）**：`Master 3ST / S16 Rot 3ST` 在 `[1000,1300)` / `[1300,1650)` / `[2000,2500)` / `[3400,4400)` 达 **`71.55×`** / **`61.65×`** / **`45.25×`** / **`16.39×`**（$p \le 1.7\times 10^{-74}$）；纯旋转效应 `S16 Unrot 3ST / S16 Rot 3ST` 在相同区间仍高达 **`13.31×`** / **`14.69×`** / **`10.28×`** / **`5.88×`**（$p \le 5.0\times 10^{-23}$），`S16 Unrot 4ST / S16 Rot 4ST` 达 **`12.17×`** / **`9.82×`** / **`5.54×`** / **`3.33×`**。

---

### 3.6 数据集 4：`private_electron`（`90.1%` 终版快照，`328/364` 分片，`366,800` 源事例；`4ST` Pb 金丝雀未测量）

> **覆盖说明（严格不标为 `100%`）**：本数据集终版覆盖 **`90.1%`（`328/364` 分片、`366,800` / `392,000` 计划源事例）**：`10–2000 GeV` 全部 `12` 个动量点达 `100%` 满片（`284/284`），`3500 GeV` 达 `34/40`（`~20k` 选中径迹），`5000 GeV` 达 `10/40`（`~5.8k` 选中径迹）。剩余 `36` 个高能超长尾分片（`6` 片 `3500 GeV` + `30` 片 `5000 GeV`）及 `2` 个 `4ST` 电子 Veto-Pb（`17.82 X_0`）穿透金丝雀作业（`s16_canary_4st_e_pb_{em,ep}`）按用户指令（`15:31 CET`）经 `condor_rm` 取消以完成终版收尾；**`4ST` 电子实测标为未测量（按用户指令取消长尾作业）**。

坐标系：FASER 物理系 $F$；方向：`FWD`；选择：`full_station_good95`；真值参考：`p_gun (clean air gap)`；`n_duplicate_keys = 0`；数据来源：[private_electron/stage16_dataset_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/private_electron/stage16_dataset_summary.json)。

| 动量点 [GeV] | `Master 3ST` (`N`, `IQR68` / `Gauss σ`) | `S16 Unrot 3ST` (`N`, `IQR68` / `Gauss σ`) | **`S16 Rot 3ST`** (`N`, `IQR68` / `Gauss σ`) | `Master 3ST` Mis-ID | `S16 Unrot 3ST` Mis-ID | **`S16 Rot 3ST`** Mis-ID |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `10` | `13,789`, `3.09%` / `1.37%` | `15,537`, `4.78%` / `1.47%` | `15,597`, `4.60%` / `1.42%` | `0/13,789` (`<0.022%`) | `0/15,537` (`<0.019%`) | `0/15,597` (`<0.019%`) |
| `15` | `17,244`, `4.47%` / `1.54%` | `18,276`, `6.23%` / `1.70%` | `18,332`, `5.87%` / `1.49%` | `0/17,244` (`<0.017%`) | `0/18,276` (`<0.016%`) | `0/18,332` (`<0.016%`) |
| `25` | `19,703`, `7.18%` / `2.03%` | `20,394`, `8.50%` / `2.09%` | `20,501`, `7.68%` / `1.70%` | `0/19,703` (`<0.015%`) | `0/20,394` (`<0.015%`) | `0/20,501` (`<0.015%`) |
| `40` | `20,871`, `10.59%` / `2.88%` | `21,901`, `9.94%` / `2.24%` | `22,093`, `8.29%` / `1.78%` | `2/20,871` (`0.010%` `[0.001,0.035]`) | `1/21,901` (`0.005%` `[0.000,0.025]`) | `1/22,093` (`0.005%` `[0.000,0.025]`) |
| `60` | `21,483`, `12.51%` / `3.70%` | `22,416`, `11.08%` / `2.46%` | `22,662`, `8.99%` / `1.90%` | `8/21,483` (`0.037%` `[0.016,0.073]`) | `3/22,416` (`0.013%` `[0.003,0.039]`) | `3/22,662` (`0.013%` `[0.003,0.039]`) |
| `100` | `22,343`, `18.49%` / `5.77%` | `22,768`, `12.95%` / `3.18%` | `23,248`, `10.34%` / `2.34%` | `19/22,343` (`0.085%` `[0.051,0.133]`) | `11/22,768` (`0.048%` `[0.024,0.086]`) | `9/23,248` (`0.039%` `[0.018,0.073]`) |
| `150` | `22,740`, `22.11%` / `7.49%` | `22,679`, `13.78%` / `3.69%` | `23,524`, `10.82%` / `2.73%` | `132/22,740` (`0.580%` `[0.486,0.688]`) | `27/22,679` (`0.119%` `[0.078,0.173]`) | `9/23,524` (`0.038%` `[0.017,0.073]`) |
| `300` | `22,976`, `30.61%` / `12.22%` | `22,336`, `17.38%` / `5.97%` | `23,626`, `13.09%` / `4.46%` | `378/22,976` (`1.645%` `[1.485,1.818]`) | `113/22,336` (`0.506%` `[0.417,0.608]`) | `31/23,626` (`0.131%` `[0.089,0.186]`) |
| `500` | `23,054`, `39.56%` / `18.62%` | `22,270`, `21.09%` / `8.79%` | `23,620`, `14.64%` / `6.98%` | `671/23,054` (`2.911%` `[2.697,3.136]`) | `152/22,270` (`0.683%` `[0.579,0.800]`) | `25/23,620` (`0.106%` `[0.069,0.156]`) |
| `1,000` | `23,159`, `63.61%` / `35.15%` | `22,230`, `30.06%` / `16.67%` | `23,660`, `19.90%` / `13.54%` | `1,511/23,159` (`6.524%` `[6.210,6.850]`) | `348/22,230` (`1.565%` `[1.406,1.737]`) | `39/23,660` (`0.165%` `[0.117,0.225]`) |
| `1,500` | `23,182`, `89.62%` / `50.84%` | `22,258`, `38.43%` / `23.88%` | `23,654`, `26.40%` / `19.58%` | `2,300/23,182` (`9.921%` `[9.540,10.314]`) | `597/22,258` (`2.682%` `[2.474,2.903]`) | `53/23,654` (`0.224%` `[0.168,0.293]`) |
| `2,000` | `23,075`, `110.09%` / `64.93%` | `22,174`, `44.60%` / `31.31%` | `23,553`, `32.88%` / `26.05%` | `2,975/23,075` (`12.893%` `[12.463,13.332]`) | `781/22,174` (`3.522%` `[3.283,3.773]`) | `85/23,553` (`0.361%` `[0.288,0.446]`) |
| `3,500` | `19,735`, `185.38%` / `108.56%` | `18,989`, `72.79%` / `52.49%` | `20,086`, `50.35%` / `44.17%` | `4,211/19,735` (`21.338%` `[20.768,21.916]`) | `1,303/18,989` (`6.862%` `[6.506,7.231]`) | `336/20,086` (`1.673%` `[1.500,1.860]`) |
| `5,000` | `5,699`, `256.69%` / `157.32%` | `5,478`, `99.94%` / `77.43%` | `5,815`, `71.49%` / `64.36%` | `1,520/5,699` (`26.671%` `[25.527,27.840]`) | `633/5,478` (`11.555%` `[10.720,12.432]`) | `263/5,815` (`4.523%` `[4.003,5.089]`) |
| **全谱汇总 `All p`** | — | — | — | **`13,727/279,053`** (`4.919%`) | **`3,969/279,706`** (`1.419%`) | **`854/289,971`** (`0.295%`) |
| **高能汇总 `>= 1 TeV`** | — | — | — | **`12,517/94,850`** (`13.197%`) | **`3,662/91,129`** (`4.018%`) | **`776/96,768`** (`0.802%`) |
| **极高能汇总 `>= 2 TeV`** | — | — | — | **`8,706/48,509`** (`17.947%`) | **`2,717/46,641`** (`5.825%`) | **`684/49,454`** (`1.383%`) |

- **关键配对抑制比（`private_electron`, `FWD`, `328/364`）**：`Master 3ST / S16 Rot 3ST` 在 `1 / 1.5 / 2 / 3.5 / 5 TeV` 达 **`44.06×`** `[31.55,61.54]` / **`49.57×`** / **`41.14×`** / **`12.95×`** / **`5.92×`**（$p \le 1.2\times 10^{-285}$）；纯旋转 `S16 Unrot 3ST / S16 Rot 3ST` 达 **`10.36×`** / **`12.53×`** / **`12.40×`** / **`4.14×`** / **`2.58×`**（$p \le 8.0\times 10^{-82}$）。同时注意 `10–25 GeV` 上 `S16 Rot 3ST` 的 `IQR68`（`4.60%–7.68%`）略宽于 `Master 3ST`（`3.09%–7.18%`），源于 `S16 Rot` 多找回了 `+1,808` 条（`10 GeV`）经历显著低能轫致辐射的电子径迹，而高斯核心 $\sigma$（`1.42% / 1.49% / 1.70%`）仍紧密贴近非辐射理论值（`1.13% / 1.14% / 1.16%`）。

---

### 3.7 数据集 5：`official_mc24_electron`（`100%` FINAL，`130/130` 分片，`90,000` 源事例 / `180,000` 主 $e^\pm$）

坐标系：FASER 物理系 $F$；方向：`BWD`；选择：`dv_isolated_good95_matched`（不施加 `longTracks == 1`，要求 `in_dv == 1 & dr_partner_s1_mm > 0.5 mm`）；真值参考：`p_gen (DV e+/e-)`；输入：官方 `TI12MC04` FORESEE `110033`（10 文件/`20k`）+ `110038`（10 文件/`20k`）+ `111245`（50 文件/`50k`），共 `70` RDO 文件 / `130` 分片，`n_duplicate_keys = 0`；数据来源：[official_mc24_electron/stage16_dataset_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/official_mc24_electron/stage16_dataset_summary.json)（与 `prelim_v1` 闭合至 `max|Δσ| = 1.14×10^-9`）。

| 动量区间 [GeV] ($\langle p \rangle$) | `Master 3ST` (`N`, `IQR68` / `Gauss σ`) | `S16 Unrot 3ST` (`N`, `IQR68` / `Gauss σ`) | **`S16 Rot 3ST`** (`N`, `IQR68` / `Gauss σ`) | `Master 3ST` Mis-ID | `S16 Unrot 3ST` Mis-ID | **`S16 Rot 3ST`** Mis-ID |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `[10,25)` (`18.2`) | `2,120`, `8.08%` / `2.03%` | `2,135`, `9.40%` / `2.13%` | `2,210`, `9.38%` / `2.13%` | `0/2,120` (`<0.141%`) | `0/2,135` (`<0.140%`) | `0/2,210` (`<0.135%`) |
| `[25,50)` (`37.2`) | `4,042`, `12.19%` / `2.81%` | `3,874`, `12.89%` / `2.68%` | `3,937`, `13.67%` / `2.76%` | `2/4,042` (`0.049%` `[0.006,0.179]`) | `0/3,874` (`<0.077%`) | `1/3,937` (`0.025%` `[0.001,0.141]`) |
| `[50,100)` (`73.4`) | `6,466`, `16.99%` / `4.06%` | `6,220`, `15.86%` / `3.25%` | `6,319`, `16.45%` / `3.28%` | `22/6,466` (`0.340%` `[0.213,0.515]`) | `15/6,220` (`0.241%` `[0.135,0.397]`) | `16/6,319` (`0.253%` `[0.145,0.411]`) |
| `[100,200)` (`144.5`) | `7,344`, `22.14%` / `6.77%` | `7,138`, `18.87%` / `4.34%` | `7,295`, `18.33%` / `3.96%` | `40/7,344` (`0.545%` `[0.389,0.741]`) | `27/7,138` (`0.378%` `[0.249,0.550]`) | `31/7,295` (`0.425%` `[0.289,0.603]`) |
| `[200,350)` (`267.1`) | `5,399`, `39.60%` / `14.49%` | `5,217`, `27.25%` / `7.18%` | `5,413`, `23.15%` / `5.70%` | `70/5,399` (`1.297%` `[1.012,1.635]`) | `42/5,217` (`0.805%` `[0.581,1.087]`) | `41/5,413` (`0.757%` `[0.544,1.026]`) |
| `[350,500)` (`417.9`) | `2,959`, `62.55%` / `25.69%` | `2,864`, `32.67%` / `9.92%` | `3,042`, `23.80%` / `6.99%` | `79/2,959` (`2.670%` `[2.119,3.316]`) | `54/2,864` (`1.885%` `[1.420,2.453]`) | `37/3,042` (`1.216%` `[0.858,1.673]`) |
| `[500,750)` (`612.1`) | `3,014`, `95.89%` / `41.25%` | `2,806`, `40.79%` / `13.35%` | `3,071`, `23.78%` / `9.63%` | `133/3,014` (`4.413%` `[3.708,5.208]`) | `67/2,806` (`2.388%` `[1.855,3.023]`) | `36/3,071` (`1.172%` `[0.822,1.619]`) |
| `[750,1000)` (`867.0`) | `1,826`, `132.83%` / `62.01%` | `1,633`, `51.58%` / `20.74%` | `1,843`, `26.11%` / `12.80%` | `135/1,826` (`7.393%` `[6.235,8.691]`) | `63/1,633` (`3.858%` `[2.977,4.909]`) | `36/1,843` (`1.953%` `[1.372,2.694]`) |
| `[1000,1500)` (`1222.2`) | `2,134`, `195.77%` / `102.69%` | `1,924`, `80.23%` / `29.48%` | `2,258`, `28.84%` / `16.09%` | `231/2,134` (`10.825%` `[9.538,12.221]`) | `128/1,924` (`6.653%` `[5.580,7.860]`) | `34/2,258` (`1.506%` `[1.045,2.098]`) |
| `[1500,2000)` (`1706.4`) | `778`, `239.75%` / `142.90%` | `687`, `98.31%` / `47.22%` | `823`, `32.79%` / `21.02%` | `130/778` (`16.710%` `[14.154,19.520]`) | `65/687` (`9.461%` `[7.378,11.900]`) | `13/823` (`1.580%` `[0.844,2.686]`) |
| `[2000,3000)` (`2422.7`) | `587`, `411.48%` / `309.97%` | `498`, `156.06%` / `73.99%` | `610`, `42.27%` / `30.99%` | `132/587` (`22.487%` `[19.170,26.084]`) | `61/498` (`12.249%` `[9.500,15.455]`) | `10/610` (`1.639%` `[0.789,2.994]`) |
| `[3000,4500)` (`3512.3`) | `222`, `490.19%` / `490.19%`* | `195`, `210.42%` / `210.42%`* | `238`, `50.12%` / `38.95%` | `56/222` (`25.225%` `[19.653,31.472]`) | `40/195` (`20.513%` `[15.078,26.868]`) | `6/238` (`2.521%` `[0.931,5.406]`) |
| **全谱汇总 `All p`** | — | — | — | **`1,030/36,891`** (`2.792%`) | **`562/35,191`** (`1.597%`) | **`261/37,059`** (`0.704%`) |
| **高能汇总 `>= 1 TeV`** | — | — | — | **`549/3,721`** (`14.754%`) | **`294/3,304`** (`8.898%`) | **`63/3,929`** (`1.603%`) |
| **极高能汇总 `>= 2 TeV`** | — | — | — | **`188/809`** (`23.239%`) | **`101/693`** (`14.574%`) | **`16/848`** (`1.887%`) |

- **`*` `3000–4500 GeV`（$\langle p \rangle \approx 3.51\text{ TeV}$）高斯拟合边界说明**：该最高能箱内未旋转 `master_3st`（`N = 222`）与 `s16_unrot_3st`（`N = 195`）残差呈宽平非高斯分布（`IQR68 = 490.19% / 210.42%`），截断 Poisson-NLL 拟合停驻于初值 `sigma == IQR68`；而同箱 `s16_rot_3st`（`N = 238`）正常收敛至 **`38.95%`** `[33.24%, 45.32%]`（$\chi^2/\mathrm{ndof} = 1.13$）。
- **关键配对抑制比（`official_mc24_electron`, `BWD`）**：`Master 3ST / S16 Rot 3ST` 在 `[1000,1500)` / `[1500,2000)` / `[2000,3000)` / `[3000,4500)` 达 **`8.71×`** / **`20.00×`** / **`15.25×`** / **`10.60×`**（$p \le 9.1\times 10^{-14}$）；纯旋转 `S16 Unrot 3ST / S16 Rot 3ST` 达 **`6.26×`** / **`12.60×`** / **`8.29×`** / **`8.00×`**（$p \le 5.6\times 10^{-10}$）。

---

### 3.8 数据集 6：`official_mc22_100020_electron`（`100%` FINAL，`32/32` 分片，`40,000` 源事例）

坐标系：FASER 物理系 $F$；方向：`BWD`；选择：`good95_matched`；真值参考：`p_gen (MC22 single e+/-)`；输入：官方 `TI12MC03` MC22 `100020`（`PG_elec_logE`）16 RDO 文件 / `32` 分片，`n_duplicate_keys = 0`；数据来源：[official_mc22_100020_electron/stage16_dataset_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/official_mc22_100020_electron/stage16_dataset_summary.json)（与 `prelim_v1` 闭合至 `max|Δσ| = 1.81×10^-9`）。

| 动量区间 [GeV] ($\langle p \rangle$) | `Master 3ST` (`N`, `IQR68` / `Gauss σ`) | `S16 Unrot 3ST` (`N`, `IQR68` / `Gauss σ`) | **`S16 Rot 3ST`** (`N`, `IQR68` / `Gauss σ`) | `Master 3ST` Mis-ID | `S16 Unrot 3ST` Mis-ID | **`S16 Rot 3ST`** Mis-ID |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `[10,25)` (`17.1`) | `2,752`, `6.09%` / `1.61%` | `2,809`, `6.46%` / `1.61%` | `2,918`, `6.73%` / `1.64%` | `0/2,752` (`<0.109%`) | `0/2,809` (`<0.107%`) | `0/2,918` (`<0.103%`) |
| `[25,50)` (`36.4`) | `2,884`, `8.94%` / `2.05%` | `2,859`, `8.91%` / `1.87%` | `2,897`, `9.28%` / `1.91%` | `0/2,884` (`<0.104%`) | `0/2,859` (`<0.105%`) | `0/2,897` (`<0.103%`) |
| `[50,100)` (`72.4`) | `3,221`, `11.86%` / `3.03%` | `3,205`, `11.07%` / `2.47%` | `3,219`, `11.25%` / `2.41%` | `2/3,221` (`0.062%` `[0.008,0.224]`) | `0/3,205` (`<0.093%`) | `0/3,219` (`<0.093%`) |
| `[100,200)` (`144.5`) | `3,436`, `17.60%` / `5.01%` | `3,436`, `15.07%` / `3.47%` | `3,455`, `14.89%` / `3.22%` | `8/3,436` (`0.233%` `[0.101,0.458]`) | `3/3,436` (`0.087%` `[0.018,0.255]`) | `2/3,455` (`0.058%` `[0.007,0.209]`) |
| `[200,350)` (`268.3`) | `2,725`, `23.26%` / `8.10%` | `2,710`, `17.62%` / `5.06%` | `2,730`, `15.85%` / `4.42%` | `23/2,725` (`0.844%` `[0.536,1.264]`) | `6/2,710` (`0.221%` `[0.081,0.481]`) | `5/2,730` (`0.183%` `[0.059,0.427]`) |
| `[350,500)` (`419.1`) | `1,787`, `26.22%` / `11.74%` | `1,761`, `18.65%` / `7.28%` | `1,798`, `15.67%` / `6.55%` | `16/1,787` (`0.895%` `[0.513,1.450]`) | `1/1,761` (`0.057%` `[0.001,0.316]`) | `3/1,798` (`0.167%` `[0.034,0.487]`) |
| `[500,750)` (`615.9`) | `2,054`, `36.66%` / `16.80%` | `2,009`, `22.32%` / `10.36%` | `2,046`, `18.70%` / `8.74%` | `56/2,054` (`2.726%` `[2.066,3.526]`) | `11/2,009` (`0.548%` `[0.274,0.978]`) | `4/2,046` (`0.196%` `[0.053,0.500]`) |
| `[750,1000)` (`869.0`) | `1,415`, `44.60%` / `21.35%` | `1,395`, `28.63%` / `14.37%` | `1,420`, `21.08%` / `12.62%` | `52/1,415` (`3.675%` `[2.757,4.791]`) | `19/1,395` (`1.362%` `[0.822,2.119]`) | `4/1,420` (`0.282%` `[0.077,0.720]`) |
| `[1000,1500)` (`1233.7`) | `2,020`, `56.78%` / `27.94%` | `1,982`, `29.61%` / `17.78%` | `2,032`, `23.43%` / `16.51%` | `91/2,020` (`4.505%` `[3.642,5.502]`) | `32/1,982` (`1.615%` `[1.107,2.272]`) | `9/2,032` (`0.443%` `[0.203,0.839]`) |
| `[1500,2000)` (`1738.0`) | `1,453`, `78.46%` / `37.85%` | `1,429`, `40.51%` / `26.23%` | `1,467`, `30.32%` / `22.15%` | `106/1,453` (`7.295%` `[6.011,8.755]`) | `27/1,429` (`1.889%` `[1.249,2.737]`) | `4/1,467` (`0.273%` `[0.074,0.697]`) |
| `[2000,3000)` (`2469.8`) | `2,055`, `106.33%` / `55.95%` | `2,008`, `56.03%` / `36.03%` | `2,061`, `38.97%` / `30.30%` | `224/2,055` (`10.900%` `[9.585,12.328]`) | `62/2,008` (`3.088%` `[2.375,3.941]`) | `11/2,061` (`0.534%` `[0.267,0.953]`) |
| `[3000,4000)` (`3472.1`) | `1,438`, `124.32%` / `76.99%` | `1,419`, `65.88%` / `49.89%` | `1,446`, `50.77%` / `44.85%` | `208/1,438` (`14.465%` `[12.686,16.390]`) | `88/1,419` (`6.202%` `[5.003,7.585]`) | `25/1,446` (`1.729%` `[1.122,2.542]`) |
| `[4000,5100)` (`4490.4`) | `1,155`, `162.86%` / `97.66%` | `1,134`, `86.01%` / `66.93%` | `1,166`, `67.01%` / `59.56%` | `203/1,155` (`17.576%` `[15.422,19.896]`) | `79/1,134` (`6.966%` `[5.554,8.607]`) | `27/1,166` (`2.316%` `[1.531,3.351]`) |
| **全谱汇总 `All p`** | — | — | — | **`989/28,395`** (`3.483%`) | **`328/28,156`** (`1.165%`) | **`94/28,655`** (`0.328%`) |
| **高能汇总 `>= 1 TeV`** | — | — | — | **`832/8,121`** (`10.245%`) | **`288/7,972`** (`3.613%`) | **`76/8,172`** (`0.930%`) |
| **极高能汇总 `>= 2 TeV`** | — | — | — | **`635/4,648`** (`13.662%`) | **`229/4,561`** (`5.021%`) | **`63/4,673`** (`1.348%`) |

- **关键配对抑制比（`official_mc22_100020_electron`, `BWD`）**：`Master 3ST / S16 Rot 3ST` 在 `[1000,1500)` / `[1500,2000)` / `[2000,3000)` / `[3000,4000)` / `[4000,5100)` 达 **`17.80×`** / **`34.00×`** / **`21.60×`** / **`8.20×`** / **`7.69×`**（$p \le 2.3\times 10^{-24}$）；纯旋转 `S16 Unrot 3ST / S16 Rot 3ST` 达 **`5.33×`** / **`13.00×`** / **`7.38×`** / **`3.58×`** / **`3.29×`**（$p \le 1.2\times 10^{-7}$）。

---

### 3.9 HTCondor 批处理清单、紧凑存储统计与复现入口

| 批次 | 作业数 / 计划事例数 | Schedd 与 Cluster ID（硬排除 `bigbird20/21`） | `final_v1` 终态 | 紧凑 ROOT 体积 | 清单路径 |
| --- | :---: | --- | :-: | ---: | --- |
| `gun_canary`（含 `4ST` Pb e± `retry1/2`） | `5`（`4ST` e± `2` 片 / `1,300`） | `bigbird17` (`9984016`, `9984255`), `bigbird19/11` (`21359629`, `21929630`) | `4ST` e± `0/2` **按指令取消（未测量）** | — | [condor_manifest_gun_canary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/gun/condor_manifest_gun_canary.json) |
| `gun_mu_3st` (+`retry1/2`) | `160` / `392,000` | `bigbird17/11/28/25` (`9984257`, `21929418`, `9893910`, `14001622`); `retry1/2` (`21360587`, `21929633`, `9986507`, `9894899`, `9986794`) | **`160/160` (100%)** | `255.34 MB` | [condor_manifest_gun_mu_3st.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/gun/condor_manifest_gun_mu_3st.json) |
| `gun_mu_4st` (+`retry1`) | `172` / `434,000` | `bigbird17/11/19/10` (`9984258`, `21929419`, `21329121`, `13359700`); `retry1` (`21360565`, `21929632`, `9986504`, `9894898`) | **`172/172` (100%)** | `190.13 MB` | [condor_manifest_gun_mu_4st.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/gun/condor_manifest_gun_mu_4st.json) |
| `gun_e_3st` (+`retry1`) | `364` / `392,000` | `bigbird17/11/19/10/28/25` (`9984259`, `21929420`, `21329122`, `13359701`, `9893914`, `14001625`); `retry1` (`21359630`, `21929631`, `9986452`, `9894874`, `13359756`, `18384909`) | **`328/364` (90.1%)**（`36` 片取消） | `234.96 MB` | [condor_manifest_gun_e_3st.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/gun/condor_manifest_gun_e_3st.json) |
| `official_canary` | `4` / `7,000` | `bigbird17` (`9984017`) | **`4/4` (100%)** | — | [condor_manifest_official_canary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/condor_manifest_official_canary.json) |
| `mc24_mu_refresh` (+`retry1`) | `100` / `500,000` | `bigbird17/11/19/10` (`9984256`, `21929417`, `21329119`, `13359698`); `retry1` (`21360919`, `21929635`) | **`100/100` (100%)** | `141.04 MB` | [condor_manifest_mc24_mu_refresh.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/condor_manifest_mc24_mu_refresh.json) |
| `official_mc24_e` (+`retry1/2`) | `130` / `90,000` | `bigbird19/10/28/25` (`21329120`, `13359699`, `9893912`, `14001623`); `retry1/2` (`21360918`, `21929634`, `9986560`, `9894926`, `9986795`) | **`130/130` (100%)** | `33.44 MB` | [condor_manifest_official_mc24_e.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/condor_manifest_official_mc24_e.json) |
| `official_mc22_e` (+`retry1`) | `32` / `40,000` | `bigbird28/25` (`9893913`, `14001624`); `retry1` (`21360921`, `21929636`) | **`32/32` (100%)** | `9.15 MB` | [condor_manifest_official_mc22_e.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/condor_manifest_official_mc22_e.json) |
| **Stage 16B 构建**（8 核） | `1`（5 包覆盖层） | `bigbird16.cern.ch` (`16723433` @ `b9p20p1163.cern.ch`, `elapsed=1,643 s`, `13/13` CTest) | **`1/1` (100%)** | — | [build_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/builds/exp_stage16_kf_merge_fix/logs/build_manifest.json) |
| **Stage 16B `mc24_mu_merge_canary`** | `2` / `10,000` | `bigbird17.cern.ch` (`9989078`, 5 构建同事例闭环) | **`2/2` (100%)** | `2.18 MB` | [condor_manifest_mc24_mu_merge_canary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/condor_manifest_mc24_mu_merge_canary.json) |
| **Stage 16B `mc24_mu_merge`** | `100` / `500,000` | `bigbird17` (`9989310`), `bigbird28` (`9895859`), `bigbird22` (`18388680`), `bigbird16` (`16723475`) | **`100/100` (100%)** | **`105.33 MB`** | [condor_manifest_mc24_mu_merge.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/condor_manifest_mc24_mu_merge.json) |
| **`wrapup` (`final_v1`, 8 核)** | `1` / 全 6 集（`1,822,800` 独立事例） | `bigbird16.cern.ch` (`16724726` @ `b9p28p6761.cern.ch`, `wall=594 s`, `stage=197 s`, `analyze=297 s`, `figures=280 s`, RSS `1,011.0 MiB`) | **`1/1` (100%)** | 本地 stage `1.2G` | [condor_manifest_wrapup_final_v1.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/condor_manifest_wrapup_final_v1.json) |

- **复现命令**：
  ```bash
  # 1. 冻结统一几何感知 Gluckstern 解析参考 JSON
  python3 analysis/stage16_unified_gluckstern.py --output /eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/theory/theory_unified_gluckstern.json
  # 2. Stage 16B KF + MergeTracksAlg 隔离构建（13/13 CTest + 1,200/1,200 原生材料查表）
  bash scripts/build_stage16_kf_merge_fix_overlay.sh
  # 3. 500k mc24_mu_merge 生产与 final_v1 8 核归约出图（实际提交须显式查 schedd 后加 --submit）
  python3 scripts/submit_stage16_official.py --batch mc24_mu_merge --n-schedds 4 --dry-run
  python3 scripts/submit_stage16_official.py --batch wrapup --wrapup-dataset all --wrapup-tag final_v1 --dry-run
  ```

---

### 3.10 终版验收图集与完整产物索引（`73` 张 `faser-mpl-style` 英文图）

全矩阵总览索引：[matrix_figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/matrix_figures_index.json) 证实 **`all_reconciliation_ok = true`**、**`faser_mpl_style_active = true`**，全部 **`73` 张 PNG、`73` 张单图 PDF 与 `8` 份 9 页合订汇报 PDF**（合计 `81` 份 PDF）、**`27,008` 个活体 Artist 绘制数据点**与冻结 [stage16_matrix_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis/stage16_matrix_summary.json) 逐点闭合，全局 **`max_rel_diff = 3.590 × 10^-15 <= 1e-12`**。全部 3 项终版视觉与元数据打磨已完成：(1) 全局图例 `LEGEND_HANDLELENGTH = 2.8`；(2) 低计数 Bonferroni 下限仅在 `k_num >= 3` 且 `lb95 >= 0.2` 时标注；(3) `stage16_matrix_summary.json`、`matrix_figures_index.json` 与全部 9 个子目录 `figures_index.json`/`bin_counts.json` 全部改用规范相对路径（含 **`0`** 条 `/pool/condor/` 路径；各子集 `stage16_dataset_summary.json` 仅在 `metadata` 保留 worker 暂存 provenance）。前期归档快照仍完整保存在 [`prelim_v1/`](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/prelim_v1/figures/matrix_figures_index.json)。

| 图集子目录 | 覆盖率与源事例数 | 汇报 PDF | 逐集索引与分箱计数 | Artist 回读点数 / `max_rel_diff` |
| --- | --- | :---: | :---: | :---: |
| `private_muon` | **`100%` FINAL** (`332/332`, `826,000` ev) | [stage16_private_muon_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_muon/stage16_private_muon_report.pdf) (`164,094 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_muon/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_muon/bin_counts.json) | `3,428` / `2.599×10^-15`, **`[PASS]`** |
| `mc24_muon`（pre-W `p_gen`） | **`100%` FINAL** (`100/100`, `500,000` ev) | [stage16_mc24_muon_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon/stage16_mc24_muon_report.pdf) (`171,200 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon/bin_counts.json) | `3,688` / `3.590×10^-15`, **`[PASS]`** |
| `mc24_muon_eloss_bwd` | **`100%` FINAL** (`100/100`, `500,000` ev) | [stage16_mc24_muon_eloss_bwd_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_bwd/stage16_mc24_muon_eloss_bwd_report.pdf) (`176,351 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_bwd/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_bwd/bin_counts.json) | `3,692` / `1.676×10^-15`, **`[PASS]`** |
| `mc24_muon_eloss_fwd` | **`100%` FINAL** (`100/100`, `500,000` ev) | [stage16_mc24_muon_eloss_fwd_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_fwd/stage16_mc24_muon_eloss_fwd_report.pdf) (`176,777 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_fwd/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_fwd/bin_counts.json) | `3,680` / `3.229×10^-15`, **`[PASS]`** |
| `mc24_muon_eloss_merge` | **`100%` FINAL** (`100/100`, `500,000` ev) | [stage16_mc24_muon_eloss_merge_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_merge/stage16_mc24_muon_eloss_merge_report.pdf) (`174,877 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_merge/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_merge/bin_counts.json) | `3,684` / `3.009×10^-15`, **`[PASS]`** |
| `mc24_muon_eloss_compare` | **`100%` FINAL**（`BWD`/`FWD`/`MERGE` 同轴对比） | [fig10_eloss_direction_compare.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_compare/fig10_eloss_direction_compare.pdf) (`95,990 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_compare/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_compare/bin_counts.json) | `2,132` / `3.229×10^-15`, **`[PASS]`** |
| `private_electron` | **`90.1%`** (`328/364`, `366,800` ev; `4ST` 未测量) | [stage16_private_electron_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_electron/stage16_private_electron_report.pdf) (`132,126 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_electron/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_electron/bin_counts.json) | `2,352` / `3.141×10^-15`, **`[PASS]`** |
| `official_mc24_electron` | **`100%` FINAL** (`130/130`, `90,000` ev / `180,000` $e^\pm$) | [stage16_official_mc24_electron_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc24_electron/stage16_official_mc24_electron_report.pdf) (`131,276 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc24_electron/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc24_electron/bin_counts.json) | `2,116` / `1.054×10^-15`, **`[PASS]`** |
| `official_mc22_100020_electron` | **`100%` FINAL** (`32/32`, `40,000` ev) | [stage16_official_mc22_100020_electron_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc22_100020_electron/stage16_official_mc22_100020_electron_report.pdf) (`131,695 B`) | [figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc22_100020_electron/figures_index.json) / [bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc22_100020_electron/bin_counts.json) | `2,236` / `5.892×10^-16`, **`[PASS]`** |

#### 代表性终版主图预览

![Private Gun Muons (100% FINAL, 332/332 shards, 826k evts) - IQR68 Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_muon/fig03_res_iqr68_combined.png)

![Private Gun Muons (100% FINAL, 332/332 shards, 826k evts) - Direct Gaussian Fit Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_muon/fig06_res_gauss_combined.png)

![Private Gun Muons (100% FINAL, 332/332 shards, 826k evts) - Charge Mis-ID Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_muon/fig09_misid_combined.png)

![Official MC24 FLUKA Muons (100% FINAL, 100/100 shards, 500k evts, pre-W p_gen) - IQR68 Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon/fig03_res_iqr68_combined.png)

![Official MC24 FLUKA Muons (100% FINAL, 100/100 shards, 500k evts, pre-W p_gen) - Charge Mis-ID Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon/fig09_misid_combined.png)

![Official MC24 FLUKA Muons Eloss-Corrected MERGE (100% FINAL, 100/100/100 shards, 500k evts) - IQR68 Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_merge/fig03_res_iqr68_combined.png)

![Official MC24 FLUKA Muons Eloss-Corrected MERGE (100% FINAL, 100/100/100 shards, 500k evts) - Direct Gaussian Fit Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_merge/fig06_res_gauss_combined.png)

![Official MC24 FLUKA Muons Eloss-Corrected MERGE (100% FINAL, 100/100/100 shards, 500k evts) - Charge Mis-ID Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_merge/fig09_misid_combined.png)

![Official MC24 FLUKA Muons Eloss-Corrected (100% FINAL, 500k evts) - BWD vs FWD vs MERGE Comparison](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/mc24_muon_eloss_compare/fig10_eloss_direction_compare.png)

![Private Gun Electrons (90.1% final_v1, 328/364 shards, 366.8k evts; 4ST unmeasured) - Direct Gaussian Fit Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_electron/fig06_res_gauss_combined.png)

![Private Gun Electrons (90.1% final_v1, 328/364 shards, 366.8k evts; 4ST unmeasured) - Charge Mis-ID Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/private_electron/fig09_misid_combined.png)

![Official MC24 FORESEE DV Electrons (100% FINAL, 130/130 shards, 90k evts / 180k e+/-) - Direct Gaussian Fit Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc24_electron/fig06_res_gauss_combined.png)

![Official MC24 FORESEE DV Electrons (100% FINAL, 130/130 shards, 90k evts / 180k e+/-) - Charge Mis-ID Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc24_electron/fig09_misid_combined.png)

![Official MC22 100020 Single Electrons (100% FINAL, 32/32 shards, 40k evts) - Charge Mis-ID Combined](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/figures/official_mc22_100020_electron/fig09_misid_combined.png)

---

## 四、阶段性结论

### 4.1 数据证实的事实

1. **统一几何感知 Gluckstern 公式经 3 项最小修正后与实测精确自洽**：补正 RHR 洛伦兹符号、Trigger+Dipole 窗口 $Q_{\mathrm{Trig},11} = 5.4387\times 10^{-6}\text{ GeV}^2$ 及宏观锚定 Highland 空气密度 $\rho_{\mathrm{air}} = 4.0847\times 10^{-7}\text{ GeV}^2/\text{m}$ 后，2×2 矩阵与解析闭式闭合至 `3.813 × 10^-16`。在干净空气隙 `private_muon` 全量 `826,000` 事例上，`S16 Rot 3ST/4ST` 的 `Direct Gaussian Fit σ` 与理论曲线在全 `10–5000 GeV` 高度吻合（`5 TeV`: `3ST` `60.91%` vs 理论 `57.41%`，`4ST` `16.21%` vs 理论 `15.83%`），且无任何物理 CRLB 违背。
2. **`KalmanFitterTool.cxx` 双重 `10×` 对角协方差膨胀缺陷是低动量 `4ST Unrotated` 倒挂及 Stage 15 `Unrot 3ST` 劣于 `Master 3ST` 的直接根因**：改为单一整矩阵缩放 `cov *= covScale` 后，`private_muon` `10–40 GeV` `U4/U3` 由 `1.094–1.235` 彻底恢复为 `0.801–0.944`，`1–5 TeV` `Unrot 3ST` `IQR68` 改善 `3.4–3.6×`；`mc24_muon` `500,000` 事例上 `s16_unrot_4st` `[50,100)` GeV 误判由 `28/16,665 (0.168%)` 归零至 `0/17,805 (<0.017%)`，`s16_unrot_3st` `>=1 TeV` 误判降 `7.64×`（`8.029% → 1.050%`），而 `s16_rot_3st/4st` 高能零退化且低能 `4ST` 效率提升 `+10%–20%`。
3. **Stage 16B `MergeTracksAlg` 补丁根除 `BUG-M2`~`BUG-M5` 并经 10k 金丝雀与 500k 生产闭环验收**：`exp_stage16_kf_merge_fix` 在 `MergeTracksAlg.h` ABI 零改动下通过 `13/13` CTest 与 `1,200/1,200` 原生材料零偏差查表；10k 同事例金丝雀证实 `s16_rot 4st_merge` 挽救 `+86` 例、`s16_unrot 4st_merge` 挽救 `+56` 例且 `0` 例损失；`500k` `mc24_mu_merge`（`100/100` 零失败）结合 Stage 11 Task 4 双参考面能损模型（闭环 `0.0581% / 0.0557% < 0.06%`）将 `[10,25)` GeV 残差中心 $\mu$ 归零至 `+0.01%`、分辨率收窄 `2.0×–2.3×`，且 `MERGE` 在全部 5 配置上相对 `BWD` 同步增产（`+0.63%–+1.69%`）并降误判（`0.561×–0.848×`，`>=1 TeV` `s16_rot_3st = 0.097%`、`s16_rot_4st = 0.079%`）。
4. **几何旋转在缪子与电子全 6 大终版数据集上均提供不可替代的决定性增益**：即使在同时修复 `KalmanFitterTool` 协方差与 `MergeTracksAlg` 缺陷后，未旋转构型在近极点奇异性下的残余退化依然导致显著分辨率展宽与高电荷误判；开启几何旋转后：
   - 缪子：`private_muon` `1–2 TeV` `Master 3ST / S16 Rot 3ST` 误判配对压低 **`93.7×–101.1×`**，`S16 Rot 4ST` 全 14 点仅 **`29/289,784` (`0.010%`)**；`mc24_muon_eloss` `MERGE` `>=1 TeV` `Master 3ST` `4.128%` → `S16 Unrot 3ST` `0.619%` → **`S16 Rot 3ST` `0.097%`** → **`S16 Rot 4ST` `0.079%`**；
   - 电子：全部三套样本 `>=1 TeV` 误判率均被压低 `~10×–16×`（`private_electron` `90.1%`: `13.197% → 0.802%`；`official_mc24_electron` `100%`: `14.754% → 1.603%`；`official_mc22_100020_electron` `100%`: `10.245% → 0.930%`），且高能 `IQR68` 与 `Direct Gaussian Fit σ` 同步收窄 `~3×–10×`。
5. **双口径分辨率清晰分离电子轫致辐射非高斯尾部与谱仪核心精度**：在 `10–300 GeV` 电子样本中，非参数 `IQR68` 因辐射能损呈 `~5%–23%` 展宽，而截断高斯核心 $\sigma$ 仍稳定在 `~1.4%–5.7%`（紧随非辐射 Gluckstern 理论线），为同时评估探测器核心精度与辐射系统学提供了互补量度。

### 4.2 物理解释与机制推论

1. **为何修复对角膨胀后 `s16_unrot_3st` 一举反超官方 `master_3st`，但仍远逊于 `s16_rot_3st`**：Stage 15 中 `FixSeedLocCovariance` 在未旋转系收紧了种子初值局域方差，随后在 `KalmanFitterTool` 内遭遇对角-only `10×` 破坏 $\phi\text{--}\theta$ 相关性与二次 `10×` 过膨胀，放大了近极点发散；改为整矩阵等比缩放保留了直线传输后的协方差结构，释放了有效磁场种子与独立平滑的真实收益，使 `s16_unrot_3st` 在 `mc24_muon` `>=1 TeV` 反超 `master_3st` `4.5×`（`MERGE` 反超 `6.7×`）。但未旋转球面坐标在 $\theta_F \to 0$ 处的 $1/\sin\theta_F$ 雅可比奇异性仍内禀存在于滤波更新中，故 `s16_unrot_3st` 误判率仍高于 `s16_rot_3st` 约 `6×–9×`。
2. **`mc24_muon_eloss` 中 `MERGE` 相对 `BWD`/`FWD` 的系统优势来源**：在官方 MC24 钨靶环境下，`4ST FWD` 因上游强簇射在高动量段损失 `13%–29%` 找迹效率，但幸存径迹具有更洁净的 IFT 击中与最低电荷误判率（`>=1 TeV` `0.017%`）；`BWD` 从相对洁净的下游 S3 反推可保持高效率但更易在 IFT 混入簇射杂击中。修复 `BUG-M3` 后的 `MERGE` 在单事例层面按 `(isLongS1S2S3, nMeasurements, -chi2/ndof)` 择优，在 `3ST/4ST` 均实现了“产额高于任一单方向、误判低于 `BWD`”的帕累托改进。
3. **`official_mc24_electron` 高能 `3.51 TeV` 未旋转高斯拟合停驻行为**：在 `110033/110038/111245` 衰变体积双电子样本最高能箱（`3000–4500 GeV`），未旋转 `master_3st` 与 `s16_unrot_3st` 在极点奇异性叠加轫致辐射双重作用下残差呈数百百分比级宽平分布（`IQR68 = 490% / 210%`），在 `N = 195–222` 上缺乏尖锐核峰，导致截断 Poisson-NLL 停驻于初值 `IQR68`；而 `s16_rot_3st` 恢复了尖锐核心（$\sigma = 38.95\%$, $\chi^2/\mathrm{ndof} = 1.13$）。

---

## 五、下一步计划

1. **上游 Calypso MR 合入与分层打包**：
   - 将经过完整验证的 Stage 14/15（24-surface `FASERNU-04` 完整双坐标系材料图与 4ST IFT/Pb 链路修复）、Stage 16A（`KalmanFitterTool.cxx` 整矩阵协方差缩放，[stage16_kf_fix_delta_on_stage15.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_kf_fix_delta_on_stage15.patch)）与 Stage 16B（`MergeTracksAlg` `BUG-M2`~`BUG-M5` 修复，[stage16_merge_fix_delta.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage16_merge_fix_delta.patch)）整理为清晰可独立审阅的上游 MR 补丁序列；
   - 将本报告的 `8` 份 9 页汇报 PDF、`fig10_eloss_direction_compare.pdf` 及 `BUG-M1`~`BUG-M5` 源码审查清单提交合作组追踪组评审。
2. **可选后续补充（非当前阻塞项）**：
   - 如合作组需要 `4ST` Veto-Pb（`17.82 X_0`）电子穿透率的实测上限或 `5 TeV` 私有单能枪电子的额外统计，可按现有冻结配置单独重提已取消的 `2` 个金丝雀与 `36` 个高能电子分片；
   - 在多径迹密集环境（高能中微子或双电子 `merge` 模式）进一步量化 `BUG-M2` 完整 `Identifier` 去重的实测增益。
