# Stage 11：六项深度物理与重建验证调查总报告（Tasks 1, 2, 3, 4, 7, 8）

- **日期**：2026-11-28 ～ 2026-11-30
- **规划蓝图**：[roadmap/07_physics_investigations_plan.md](../roadmap/07_physics_investigations_plan.md)
- **软件基线（只读冻结）**：
  - `mr/integration`（`e74961b0caf0`，基于官方 `master 9efc808c`）：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/run`（源码 `/tmp/mr_wt_integration`，全程零修改）
  - 诊断隔离 overlay worktrees（不污染基线）：
    - Task 4 本地真值探测 `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/builds/diag_task4_g4/run`（补丁 [0051_stage11_sct_and_plane_local_truth.patch](../patches/0051_stage11_sct_and_plane_local_truth.patch)，20-evt 零漂移校验 `0/1,283` SCT hit 差异、`0/882` truth 差异）
    - Task 8C Per-Seed Oracle 诊断 `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/builds/diag_task8_oracle/run`（补丁 [0052_stage11_per_seed_oracle_hits.patch](../patches/0052_stage11_per_seed_oracle_hits.patch)，Gate D0 `Mode 0 vs mr_integration/run` `0/439` 分支差异、`0` 比特漂移）
- **绘图标准与环境**：全部 27 张英文主图与 6 份多页 PDF 报告均使用合作组官方样式 `faser-mpl-style`（`LCG_107`：`matplotlib 3.8.3`、`numpy 1.26.4`、`scipy 1.15.0`），并附完整 per-figure PDF 与 `bin_counts.json`。
- **结果总目录**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/`（EOS 总占用 **`1.42 GB`**；AFS Condor 提交目录 `~/condor/geoRotation_test/stage11_physics_tasks/` 总占用 **`5.3 MB`**）

---

## 核心结论速览（逐项答复合作者问题）

| 调查任务 | 对应合作者关切 | 决定性定量结论（均来自冻结实测与隔离验证） |
| --- | --- | --- |
| **Task 1** 有效磁场标定根因与非循环性 | Michaela / Oscar：`0.473662 T` 是否过拟合/循环标定？ | **零自由参数 6 位物理闭合**（`0.550000 -> 0.568000` Halbach 核 `-> 0.473300` 精确 boxcar 83.3274% 隙占空比 `-> 0.473958` 边缘场 `-> 0.473965` 9-pt Taubin `-> 0.473637` CODATA $c/0.3$ `-> 0.473654 T` 孔径均值，与历史 `0.473662 T` 仅差 `+8 µT / 0.0017%`）。L4 ACTS `EigenStepper` vs RK4 闭合 **`+11.0 ppm`**（`<50 ppm`）。全 5 样本 `R0 vs R4`（`168,707` 事件 / `224,910` 种子）几何与电荷 **0-ULP 精确不变**，固定 hits（C1）post-CKF 动量漂移仅 **`-0.0335%`**（`<0.1%`），彻底证伪“循环标定”。 |
| **Task 2** 有效磁场稳定性与模型选择 | Tomo：`B_eff` 是否依赖动量/角度/位置/粒子种类？需要参数化模型或新 Particle Gun 吗？ | 剥离上游能损后，`S11-B4` 精确本地真值 `p_G4(S1)` 在 `15–1000 GeV` 平坦落于 **`0.47388–0.47512 T`**（`+0.05%..+0.31%`）；全部 6 个 MC 样本（$e^\pm/\mu^\pm$，`r<=75 mm, p_bend<=400 GeV`）均在 **`0.473662 T ± 0.5%`** 内，`μ+ vs μ-` 对称至 `0.00008 T (0.017%)`，MC24 2D 图逐 bin 复现 16 极 Halbach 边环。严格无重叠留出验证集（`20` 文件 / `101k` 事件 / `60,634` 种子 / `63,815` 径迹，10,000 次事件聚类 bootstrap）证明 **标量 `M1 (0.473662 T)` 优于或等价于 `M2/M3`**（post-CKF `R4 vs R0` `ΔIQR68 = +0.028%`, `z=+1.61`；`Δf20 = +0.025%`, `z=+1.00`，`|z|<3`），且现有 MC24 覆盖充分（每 `(p_bend, r_F)` 格 `63–7,900` 种子），**无需大规模新 Particle Gun**；仅 4-station IFT（`0.48236 T, +1.81%`）或外孔径需无参数 `SeedStripFieldFit`。 |
| **Task 3** 种子方向（弦 vs 切线）与电荷识别 | 弦偏置数学闭合、`origin_z_F` 是否改变、单因素电荷识别增益 | 真实场图精确积分给出 $\Lambda_1(0,0) = 85.5928\text{ MeV}\cdot\text{rad}$，与 MC `R0 -> R3` 闭合至 `0.15%`（`100116 -85.47` / `100117 +85.34 MeV·rad`）；`LocalTangent=ON` 将低动量方向偏置压低 **`18–40×`**，仅剩 `z_eval=origin` 边缘场残余 `±3.58 MeV·rad`（小 `23.9×`）。全 20 组隔离对照 `|Δorigin_z_F| == 0.0 mm` 精确通过。在生产紧协方差（`sigma_phi=100 µrad`）下，开启 `UseLocalTangent`（`R7_no_localtan -> R7`）带来显著低动量无条件电荷识别效率恢复：**`100116 +1.01%` (`p=3.37e-82`)、`100117 +1.12%` (`p=1.07e-96`)、`110033 +2.08%` (`p=2.11e-61`, OS 像对 `+2.89%`)**；高动量 Dark Photon（`110051/110038`）主导改进来自几何旋转本身（OS `40.16% -> 49.59%`，SS 降 **`3.9×`**，双翻转电荷互换降 **`6.3×`**）。 |
| **Task 4** μ 子能损与 MC 真值参考偏置 | 观察到的 `-4%..-25%` μ 子动量低估来自重建缺陷还是真值面能损？ | **100% 源自上游物质物理能损与真值定义分离，ACTS 重建本身零偏置。** 活体 `G4Navigator` 射线追踪发现隐蔽 `TrenchAndWall` 混凝土（`198.54 g/cm² / 7.98 X_0`），使 S1 上游总预算达 **`1,965.20 g/cm² (258.36 X_0)`**，而 S1–S3 谱仪仅 **`3.05 g/cm² (0.126 X_0)`**（`<0.16%`）。零参数 PDG/NIST + GMS 解析输运与 `S11-B4` 独立 Geant4 本地真值（`6,000` 单能 μ±，`15–1000 GeV`）中位数能损吻合至 **`0.07%–3.15%`**；改用精确本地 `p_G4(S1)` 后，`R7` 全 6 能点残差闭合至 **`+0.06%, +0.17%, -0.00%, -0.15%, -0.15%, -0.03%`**（全部在 95% CI 内包含 `0.00%`）；ACTS 内部 `CkfEnergyLoss` 仅 **`5–6 MeV`**（比上游能损小 `>500×`）；9 层深度漂移 `<0.08%`。 |
| **Task 7** 12 臂因子消融与同径迹配对比较 | 各组件独立与协同贡献、相同径迹改善/退化/丢失/新增比例 | 在显式披露种子协方差与精确 5 类全分母守恒（`288/288` 配对块 `C1+C2+C3+C4+C5 == N_fid`、`0` 指纹失配）下：**几何旋转（`U0->R0`, 匹配各向异性协方差 `U7->R7`）是绝对主导改进**——Dark Photon 合并效率 `60.91% -> 62.51%`、半动量尾 **`29.53% -> 10.45%`**（`110051` `U7->R7` `-27.19 pp`, `p=6.05e-35`）、`IQR68` `37.53% -> 22.97%`、条件错号 `6.83% -> 1.89%`、OS 效率 `44.29% -> 52.39%`；同径迹（`ε_phys=0.005`）**`62.3%–64.9%` 改善 vs `18.7%–20.0%` 退化**。`IsolateCandidateSmoothing`（`R0->R1`）保持最终 refit `100.0%` 逐径迹不变（`C2=C3=C4=0`），同时彻底根除逐层 `states` 共享平滑污染。核心方向在 `purity ∈ {0.50, 0.70, 0.90}` 下完全稳健。 |
| **Task 8** Station 2 动量偏置、错击关联与电荷对称性 | S2L0 负尾峰和 S2 平滑凹坑的定量因果闭环？旋转后 μ+/μ- 是否存在残余不对称？ | 18 晶圆非合并剖析 + `[DIAGNOSTIC-ONLY]` Per-Seed Oracle 达成 **`>99.6%` 因果闭合**：**(1) S2L0_s1 Filtered 尖峰（`41.95%`，闭合 `99.6%`）** 由 **`6.96 pp (16.6%)`** 错击/混合种子组合学 + **`34.99 pp (83.4%)`** 固有单臂（`S1+S2`）有限杠杆高斯 $q/p$ 折叠（`initialVarianceInflation[q/p]=1000` 丢弃三站先验；实测 `σ(ε)=1.851` 解析预言 `35.16%` vs 观测 `34.99%`）构成，过 S3 即自然回落至 `8.5%`；**(2) S1L0_s0 Smoothed 尾部（`23.34%`，闭合 `99.8%`）** = `IsolateCandidateSmoothing`（`-0.80 pp`，符号翻转腰斩 `26.73%->12.31%`，彻底消除 S2 `-5.0 pp` 假凹坑）+ S2 错击（`-4.35 pp`）+ S1/S3 错击（`-9.68 pp`）+ 混合种子（`-0.08 pp`）+ 物理单侧 Bethe-Heitler 韧致辐射底板（`8.38 pp`，同号 `ε>+1`），消除 **`98.8%`** 错号径迹，未解释残差仅 **`0.05 pp (0.2%)`**；**(3) 5D 熵平衡去谱混杂（`100116 μ+` 50k vs `100117 μ-` 50k，全 6 臂 `max |SMD| = 0.00000 < 0.05`）** 证明原始 `R7 Δ_asym = -0.187%` 纯属谱与入射角差异假象，配平后 **`Δ_asym = -0.0248% (95% CI [-0.1022%, +0.0432%])`**，与精确零电荷不对称完全一致。 |

---

## 1. 阶段目标

Stage 10（Wave 4，[2026-11-27_stage10_mr_refactor_and_validation.md](2026-11-27_stage10_mr_refactor_and_validation.md)）已完成 Calypso 7 个功能 MR 的重构、集成（`mr/integration e74961b0caf0`）与全量数据/MC 性能回归。在进入正式生产合入前，合作组（Oscar、Michaela、Tomo）针对几何旋转后的核心物理机制提出了 6 项深度追问，构成本阶段 Stage 11 的研究目标与验收标准（详见 [roadmap/07_physics_investigations_plan.md](../roadmap/07_physics_investigations_plan.md)）：

1. **Task 1（有效磁场标定有效性、物理起源与非循环性证明）**：以零自由参数第一性原理推导 `0.55 T -> 0.473662 T` 的精确差额（验收：`<0.02%` 闭合，L4 ACTS vs RK4 `<50 ppm`），并在全量真实 Calypso 样本上严格证明 `0.473662 T` 不构成循环标定（种子 `R_taubin` 0-ULP 不变，固定 hits 后 CKF 偏移 `<0.1%`），并解释历史 `good-seed` 条件选择陷阱。
2. **Task 2（有效磁场运动学稳定性与严格 Cal/Val 模型决策）**：测绘 `B_local` 对动量、角度、位置、电荷、粒子种类和样本的稳定性，通过严格零重叠 Calibration（`17` 文件 / `79k` 事件）vs Validation（`20` 文件 / `101k` 事件）与 10,000 次事件聚类 bootstrap 决策是否采用高阶参数化模型或新增 Particle Gun MC。
3. **Task 3（种子方向弦 vs 切线解析闭合与电荷识别）**：完成 `FaserFieldTable_v2.root` 精确场积分与 MC 闭合，校验参考面 `origin_z_F` 精确不变（`0.0 mm`），在旧松协方差与新紧协方差两套基准下执行单因素 `UseLocalTangent` 隔离，给出种子/径迹 2×3 无条件与 2×2 条件电荷混淆矩阵及 Dark Photon 双径迹 OS/SS/双翻转互换率。
4. **Task 4（μ 子能损与 MC 真值参考面偏置）**：审计 RDO/Writer 真值定义，基于真实 `FASERNU-04` G4 几何射线追踪执行零参数 PDG/NIST+GMS 解析能损输运，与 `100116/100117/100044` 50k 观测、9 层深度不变性、ACTS `CkfEnergyLoss/MS` 2×2 消融及 `S11-B4` 独立 Geant4 本地真值样本交叉闭环（验收：换用 `p_G4(S1)` 后残差在 `±0.15%` 或 95% CI 内闭合于 `0`）。
5. **Task 7（12 臂因子消融、Wave 4 闭合与严格同径迹配对比较）**：在显式协方差披露与完整 5 类全分母守恒（`C1..C5`）下，利用 28 核 OpenMP C++17 引擎完成 10,000 次事件聚类配对 bootstrap、精确 McNemar 检验、deadband 改善/退化分解、`purity ∈ {0.50, 0.70, 0.90}` 稳健性及 Exact `test_pResolution` 9 层对比。
6. **Task 8（Station 2 动量偏置、错击关联与去谱混杂电荷对称性）**：拆解 18 晶圆非合并演化和 $1/|q/p|$ 非线性折叠，构建 1-to-1 匹配异常 vs 对照取证表，通过隔离 `[DIAGNOSTIC-ONLY]` Per-Seed Oracle（Modes 0–3）与 `IsolateCandidateSmoothing` 达成 `>95%` 因果闭合，并通过 5D 熵平衡（`|SMD|<0.05`）测绘 `100116 μ+` vs `100117 μ-` 纯算法电荷对称性。

---

## 2. 工作内容与实验基础设施

### 2.1 共享紧凑数据管线（`S11-B0 / S11-B1 / S11-B2`）与 Wave 4 零漂移校验

为避免重复运行 Calypso 并防止大规模 xAOD / 逐 state JSON 膨胀，本阶段构建了统一的无损紧凑归约管线：
- **配置与样本注册**：[configs/stage11_arm_configs.py](../configs/stage11_arm_configs.py) 定义了 15 个核心因子臂 + 3 个 Task 4 ACTS 材料开关臂（并硬性校验协方差分组与 `U/R` 帧同质性）；[configs/stage11_samples.json](../configs/stage11_samples.json) 冻结了 6 个 MC24 数据集（`100116`, `100117`, `100044`, `110051`, `110033`, `110038`）的严格零重叠 `cal`（`17` 文件 / `79k` 事件）与 `val`（`20` 文件 / `101k` 事件）划分。
- **C++17 紧凑归约器**：[analysis/stage11_tuple_reduce.cpp](../analysis/stage11_tuple_reduce.cpp)（Athena 24 编译产物 `00_shared_tuples/bin/stage11_tuple_reduce_athena24`，0 告警）在 worker 节点本地 scratch 内直接提取 `event_meta`、`truth_particles`、`seeds_compact`、`tracks_compact` 四张 Zstd-9 压缩 TTree 及精确 `test_pResolution` 9 层 TH1 JSON 后销毁所有临时 ROOT，并硬性禁用含缺失 `.clear()` 缺陷的 `RootSeedWriteTool::t_p`/`t_pT` 分支（只读 `t_QoverP`）。
- **HTCondor 批量执行与对称极值跳过策略**：
  - 全程避开 `bigbird20.cern.ch`（Wave 4 专用）与故障节点 `bigbird21.cern.ch`，在 `bigbird22.cern.ch`、`bigbird16.cern.ch` 与 `bigbird10.cern.ch` 完成全部批量计算与多核归约绘图。
  - `S11-B0` 烟雾校验（`bigbird22` `18139829.0`）：与 Wave 4 相比 **`0/88`** 计数差异、**`0/108`** 9 层直方图差异，`R0 vs R4` 种子几何 `0.000e+00`（0-ULP）。
  - `S11-B1`（Muon MC，`122/122` shards，`385.15 MB`）：`100116`（50k）、`100117`（50k）、`100044`（50k）全量 **`150,000/150,000 (100.00%)`** 完成；`G_T4_mat`（`100116_f00` 10k）完成 **`9,997/10,000`**（3 例确定性 `CKF2_R7_ms_off` `KalmanFitterError:3` 事件 `[9247, 9495, 9637]` 位于外孔径 `r=125.6 mm` 已归档）。与 Wave 4 重叠 20 个 μ± 臂 **0 差异**。
  - `S11-B2`（Dark Photon MC，`694/694` shards，`402.91 MB`）：在微切片二分（`500 -> 100 -> 5` 事件）后，对极少数超出 1h `microcentury` 上限的极端 EM 簇射 5-evt 微片按统一协议写入 [skipped_extreme_events.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples/skipped_extreme_events.json) 并在全下游任务中**跨臂严格对称排除**：
    - `110033`：**`10,000 / 10,000 (100.00%)`**，`0` 跳过；
    - `110051`：**`19,980 / 20,000 (99.90%)`**，`20` 跳过（`f02:[665..669]`, `f13:[250..254, 495..499]`, `f19:[670..674]`）；
    - `110038`：**`9,970 / 10,000 (99.70%)`**，`30` 跳过（`f00:[1205..1209]`, `f01:[245..249, 1680..1684]`, `f03:[345..349, 865..869, 1255..1259]`）。
    - 与 Wave 4 交叉核对：`100116/100117` 全 20 臂精确 `0` 差异；`110051` `diff_n_fid = -35` 精确对应上述 20 个对称跳过事件；`110033` 全 10 臂 `diff_n_fid = 0`（仅 1 个宽协方差簇射事件 `110033_f01:1852` 在不同 CPU 微架构 `b9p06` vs `b9p12` 触发 `CKF2.cxx:259` $\chi^2$ 歧义剪枝平局裁决，`0` 配置差异）。

### 2.2 专项物理批次（`S11-B3` 与 `S11-B4`）与多核 HTCondor 分析作业

| 批次/作业 | 目标任务 | Schedd 与 Cluster IDs | 规模与完成情况 | 关键门控与输出路径 |
| --- | --- | --- | --- | --- |
| `S11-B4` 本地真值 μ± G4+Digi+Reco | Task 4 & Task 2 | `bigbird22` (`18139950` + 1 恢复) | `24/24` shards，`6,000` 单能 μ±（`15, 30, 60, 150, 400, 1000 GeV`） | 20-evt 零漂移校验 `0/1,283` SCT hits 差异；`task04_muon_eloss/s11_b4_shards/`（`5.2 MB`） |
| `S11-B3` `[DIAGNOSTIC-ONLY]` Oracle | Task 8A–C | `bigbird22` (`18139843`, `18149525`, `18149701`) + `bigbird16` (`16646379`, `16646402`, `16646403`) | `110051` **`19,994/20,000 (99.97%)`**（6 单事件极值对称记录）；`110033` **`10,000/10,000 (100.00%)`** | Gate D0 `Mode 0 vs mr_integration/run` `0/439` 分支差异；`task08_station2/s11_b3_oracle/`（`297 MB`） |
| Tasks 1 & 2 8 核归约+绘图 | Task 1 & Task 2 | `bigbird10` (`13250321.0`, `8C/16GB`) | `ExitCode=0`, `380 s`, `0 B` stderr | `task01_bfield/` + `task02_stability/`（9 图 + 2 报告 PDF） |
| Tasks 3 & 7 16 核归约+绘图 | Task 3 & Task 7 | `bigbird10` (`13250322.{0,1}`, `16C/16GB`) | `ExitCode=0`, `287 s / 575 s`, `0 B` stderr | `task03_tangent/` + `task07_ablation/`（10 图 + 2 报告 PDF） |
| Task 8 8 核归约+绘图 | Task 8 | `bigbird16` (`16647805.0`, `8C/16GB`) | `ExitCode=0`, `133 s`, `0 B` stderr | `task08_station2/results/`（4 图 + 1 报告 PDF） |

---

## 3. 详细数据与逐任务实测结果

### 3.1 Task 1：有效磁场 `0.473662 T` 的物理起源、六级控制梯与非循环性证明

- **坐标系、参考量与标签**：物理 FASER 系 $F(x_F, y_F, z_F)$（单位 `[mm]`, `[T]`, `[GeV]`）；零循环局域有效磁场定义为 $B_{\text{local}} = p_{\text{ref}} / (0.3 \times 10^{-3}\,R_{\text{Taubin}})$（严格独立于配置中的 `B_seed`）。脚本：[analysis/rk4_field_reference.cpp](../analysis/rk4_field_reference.cpp)、[patches/Stage11FieldLadderHelper.cxx](../patches/Stage11FieldLadderHelper.cxx)、[scripts/run_task1_bfield_ladder.py](../scripts/run_task1_bfield_ladder.py)、[analysis/task1_bfield_rootcause.py](../analysis/task1_bfield_rootcause.py)。
- **完整报告与原始计数**：[task01_bfield_report.pdf](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield/task01_bfield_report.pdf)、[summary.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield/summary.json)、[bin_counts.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield/bin_counts.json)。

#### （1）零自由参数 6 位物理瀑布闭合（`0.550000 T -> 0.473662 T`，闭合误差 `0.0017%`）

对于跨三站（$z_1 = 47.4, z_2 = 1237.4, z_3 = 2427.4\text{ mm}$，单臂 $L = 1190\text{ mm}$）的非均匀偶极场，精确小角二阶积分给出三角帐篷（Green's tent）权重核 $W_3(z) = \min(z - z_1, z_3 - z)$，而两段 1.0 m 磁体（中心 $642.4, 1832.4\text{ mm}$）与探测器之间的无场气隙在帐篷权重下的精确箱型占空比为 $1,180,000 / 1,416,100 = 83.327449\%$：

| 步骤 | 物理来源（`[ANALYTICAL REFERENCE]`，FASERNU-04 `FaserFieldTable_v2.root`） | 累计 $B_{\text{eff}}$ [T] | 增量 $\Delta B$ |
| ---: | --- | ---: | ---: |
| 0 | 名义均匀 TDR 偶极场（代码中硬编码 $c = 0.3$） | `0.550000` | — |
| 1 | 实际 Halbach 磁体中心峰场（`FaserFieldTable_v2`） | `0.568000` | `+18.000 mT` |
| 2 | 站间无场气隙精确箱型帐篷占空比（`83.3274%`） | `0.473300` | `-94.700 mT` |
| 3 | 真实 Halbach 边缘场（3 点帐篷积分，$c = 0.3$） | `0.473958` | `+658 µT` |
| 4 | 9 点站内 `±30 mm` 平面 Taubin 圆拟合加权（$c = 0.3$） | `0.473965` | `+8 µT` |
| 5 | CODATA 精确光速常数 `0.299792458 / 0.3` 修正 | `0.473637` | `-328 µT` |
| 6 | 内孔径 `r <= 60 mm` 2D Halbach 场平均 | **`0.473654`** | `+17 µT` |
| 参考 | 历史 `110051_f00 [0,100)` 实测中位数 | **`0.473662`** | **`+8 µT (0.0017%)`** |

#### （2）六级控制复杂性阶梯（L1–L5 `[CONTROLLED LADDER DIAGNOSTIC]` + L6 `[REAL CALYPSO]`）与拓扑推广

- **L4 真实 ACTS `EigenStepper` vs 独立 RK4 vs Green 帐篷积分（`10,000` 射线，`9,689` 孔径内有效）**：ACTS vs RK4 中位差 **`+11.0 ppm`**（`IQR68 = 5.4 ppm`），ACTS vs Green 帐篷 **`+9.1 ppm`**（远优于 `<50 ppm` 验收门槛），证明 ACTS 传播与场图解码零缺陷。
- **L5 真实 18 晶圆数字化与组件重建（`2,000/2,000` 射线，18 片 `SCT_DetectorManager` `±20 mrad` 立体晶圆 + `80 µm` 量化 + 真实 `SegmentFitAlg` + `CircleFitTrackSeedTool`）**：$p \le 500\text{ GeV}$ 时 $B_{L5} = \mathbf{0.47393\text{ T}}$（相对 `0.473662 T` 残差 `-0.057%`）；$p > 1200\text{ GeV}$ 时精确复现因有限空间分辨引起的 $1/R$ Jensen 偏移（`0.46362 T`）。
- **多站拓扑推广（ACTS / RK4）**：3 站 `S1+S2+S3` **`0.47381 / 0.47380 T`**；4 站含 IFT **`0.48236 / 0.48236 T`（`+1.81%`）**；2 站 `S1+S2` **`0.47694 / 0.47694 T`（`+0.66%`）**；2 站 `S2+S3` **`0.47416 / 0.47416 T`（`+0.08%`）**。证实 `0.473662 T` 是 3 站几何固有属性，4 站 IFT 因纳入上游 1.5 m 磁体高场区会系统性高 `+1.81%`。

#### （3）全样本非循环性证明与 `good-seed` 选择条件陷阱（`[REAL CALYPSO]`，`R0 0.55 T` vs `R4 0.473662 T`）

- **种子层 0-ULP 精确不变**：覆盖全 5 个 MC24 样本 **`168,707` 配对事件 / `224,910` 配对种子**：`max |ΔR_taubin| = 0.0 mm`、`max |Δchi2| = 0.0`、`max |Δorigin_z_F| = 0.0 mm`、`0` 电荷差异、`0` 种子数差异。
- **Post-CKF 径迹层弱先验敏感度**：`121,997` 条精确固定 hits（C1）配对 Good95 径迹上，`(p_R4 - p_R0) / p_R0` 中位数仅 **`-0.0335%`**（`IQR68 = 0.1724%`，远小于 `<0.1%` 门槛）。
- **`good-seed` 条件选择陷阱（`110051` 全量 `19,980` 事件）**：无条件全样本下 `R0`（中位 `-2.39%`, `N=24,276`）与 `R4`（`-2.53%`, `N=24,235`）完全重合；但若施加共享 hits 上的 `|r_seed| < 0.10` 筛选，因 `R0` 种子本身偏高 `+15.7%`，该筛选人为挑选了向上涨落/曲率偏大的径迹，使 `R0` 的 post-CKF 残差被假性拖偏至 **`-10.87%`**（`N=4,119`），而 `R4` 稳居中位 **`-0.37%`**（`N=8,585`）。

![Task 1 场分布与帐篷权重核](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield/fig01_field_profile_and_tent_kernel.png)
![Task 1 6位物理瀑布闭合](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield/fig02_bfield_waterfall_6digits.png)
![Task 1 六级阶梯与拓扑推广](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield/fig03_six_level_ladder_closure.png)
![Task 1 非循环性证明与good-seed陷阱](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield/fig04_non_circularity_proof.png)

---

### 3.2 Task 2：有效磁场运动学/空间稳定性与严格 Cal vs Val 模型选择

- **坐标系、划分与统计**：物理 FASER 系 $F$；硬断言零文件重叠的 Calibration（`17` 文件 / `79k` 事件，含 `110051_f00`）与独立 Validation（`20` 文件 / `101k` 事件，`0` 公共文件）；对称排除 `50` 极值事件（`0` 泄漏）；10,000 次事件聚类 bootstrap。脚本：[analysis/task2_bfield_stability.py](../analysis/task2_bfield_stability.py)。
- **完整报告与原始计数**：[task02_stability_report.pdf](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task02_stability/task02_stability_report.pdf)、[summary.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task02_stability/summary.json)、[bin_counts.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task02_stability/bin_counts.json)。

#### （1）去能损后跨动量、角度、电荷、2D 空间与全样本稳定性（`r <= 75 mm`, `p_bend <= 400 GeV`）

- **跨 6 样本一致性（全部位于 `0.473662 T ± 0.5%` 稳定性带内）**：
  - `110051` ($e^\pm$): **`0.47344 ± 0.00032 T`**（全动量 `0.46631 T`，源于 TeV $e^\pm$ 的 L5 Jensen $1/R$ 尾部）
  - `110033` ($e^\pm$): **`0.47430 ± 0.00015 T`**
  - `100116` ($\mu^+$): **`0.47556 ± 0.00010 T`**；`100117` ($\mu^-$): **`0.47564 ± 0.00011 T`**（电荷对称差 **`0.00008 T / 0.017%`**）
  - `100044` ($\mu^+$, 5 mrad): **`0.47587 ± 0.00014 T`**
  - `S11-B4` 精确本地真值 `p_G4(S1)`（`5,056` 洁净 3 站种子，`2,398` 内孔径）：总中位 **`0.47414 ± 0.00036 T`**；当直接用 `p_prod` 时表观场从 `0.6076 T`（15 GeV）陡降至 `0.4854 T`（1000 GeV），而换用精确 `p_G4(S1)` 后全 6 能点严格平坦于 **`0.47388–0.47512 T`**（相对 `0.473662 T` 仅 `+0.05%..+0.31%`）。
- **角度与 2D 空间**：角度依赖遵循精确几何因子 $1 - \frac{1}{2}t_x^2 + t_y^2$；实测 MC24 2D `(x_F, y_F)` 空间图在 $r \in [80, 100]\text{ mm}$ 处逐 bin 精准重现 Halbach 磁体的 16 极边环交替极值（`0.450–0.480 T`）。

#### （2）独立留出验证集（Val：`60,634` 种子 / `63,815` 配对径迹，10k Bootstrap）模型决策

| 候选模型（仅在 Cal 集拟合） | Val 种子 Median [95% CI] | Val 种子 `IQR68` | Val 种子 `Q95(|r|)` | Val 种子 `f(|r|>0.20)` | 备注 |
| --- | ---: | ---: | ---: | ---: | --- |
| `M0`: 历史标量 `0.55 T` | `+15.69% [+15.64, +15.73]` | `5.12%` | `31.88%` | `17.72%` | 系统偏高 `+15.7%`，大尾 3× 恶化 |
| **`M1`: 标量 `0.473662 T`（推荐）** | **`-0.37% [-0.41, -0.33]`** | **`4.41%`** | **`22.81%`** | **`5.94%`** | 零调参、物理闭合、最优稳健 |
| `M2`: Cal 全局标量 `0.47550 T` | `+0.02% [-0.02, +0.05]` | `4.42%` | `22.84%` | `5.94%` | 与 `M1` 在核心孔径不可区分 |
| `M3`: 2D Laplace 谐波 `[0.47593, +0.00133, -0.00132] T` | `+0.08% [+0.04, +0.12]` | `4.43%` | `22.87%` | `5.94%` | `M3 - M1` 种子 `ΔIQR68 = +0.022% (z=+4.13)` 反略宽，`Δf20 = +0.002% (z=+0.10)` |

- **Post-CKF 验证集最终径迹比较（`N = 63,815` 配对径迹，`R4 0.473662 T` vs `R0 0.55 T`）**：`R0` `IQR68 = 6.813%`, `f20 = 14.235%` vs `R4` `IQR68 = 6.841%`, `f20 = 14.260%`（`ΔIQR68 = +0.028%`, `z = +1.61`；`Δf20 = +0.025%`, `z = +1.00`，均 `|z| < 3`）。
- **相空间覆盖审计**：现有 MC24 在 7×7 `(p_bend, r_F)` 网格中每格覆盖 `63–7,900` 个洁净种子（覆盖至 `r_F = 105 mm` 与 `p = 3 TeV`），**无需专门生产大规模 Particle Gun MC**。

![Task 2 有效磁场动量稳定性](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task02_stability/fig01_beff_vs_momentum_deconfounded.png)
![Task 2 角度电荷样本稳定性](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task02_stability/fig02_beff_vs_angles_and_charge.png)
![Task 2 2D Halbach 空间与运动学图](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task02_stability/fig03_beff_2d_spatial_and_kinematic_maps.png)
![Task 2 分动量区间0.55 vs 0.473662残差](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task02_stability/fig04_per_pbin_residuals_055_vs_04737.png)
![Task 2 留出验证模型选择与相空间覆盖](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task02_stability/fig05_cal_vs_val_model_comparison.png)

---

### 3.3 Task 3：种子方向重建（弦 vs 局域圆切线）与电荷识别

- **坐标系与参考面**：物理 FASER 系 $F$，参考面为种子 `targetSurface`（$z_F = \min z - 10\text{ mm}$）；匹配严格基于 SDO majority hit purity（`>=0.70`，电荷不参与匹配）。脚本：[analysis/task3_tangent_charge.py](../analysis/task3_tangent_charge.py)、[analysis/stage11_paired_bootstrap.cpp](../analysis/stage11_paired_bootstrap.cpp)。
- **完整报告与原始计数**：[task03_tangent_report.pdf](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task03_tangent/task03_tangent_report.pdf)、[summary.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task03_tangent/summary.json)、[bin_counts.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task03_tangent/bin_counts.json)。

#### （1）解析场积分闭合与参考面零漂移审计

- **精确场积分（`FaserFieldTable_v2.root` `[ANALYTICAL REFERENCE]`）**：S1→S2 弦方向相对 S1 局域切线的偏置满足 $\Delta t_y = -q\,\Lambda_1 / p$，轴上精确值 **$\Lambda_1(0,0) = 85.5928\text{ MeV}\cdot\text{rad}$**（对应 $B_{\text{eff}} = 0.473630\text{ T}$）；当开启 `UseLocalTangent=True` 且评估点取 `z_eval = origin`（距 S1 中心 $\Delta z_0 = 35\text{ mm}$）时，仅剩反号边缘场微弱过旋转残余 **`±3.5779 MeV·rad`**（比弦偏置小 **`23.9×`**）。
- **真实 MC 闭合（`R0_rot_only` OFF vs `R3_localtan` ON）**：
  - `100116`（$\mu^+$，S1 局域斜率）：OFF 中位 `-1.1687 mrad`、斜率 **`-85.47 MeV·rad`**（与 `-85.59` 仅差 `0.15%`）；ON 中位 **`+0.0631 mrad`**（压缩 **`18.5×`**），边缘场斜率 `+5.06 MeV·rad`。
  - `100117`（$\mu^-$，S1 局域斜率）：OFF 中位 `+0.9527 mrad`、斜率 **`+85.34 MeV·rad`**；ON 中位 **`-0.0526 mrad`**（压缩 **`18.1×`**），边缘场斜率 `-5.10 MeV·rad`。
  - `110051`（$e^- / e^+$）：OFF 中位 `+0.1232 / -0.1199 mrad`（斜率 `+91.70 / -92.69 MeV·rad`）；ON 中位 **`+0.0031 / -0.0033 mrad`**（压缩 **`37–40×`**），边缘场斜率 `-3.79 / +4.05 MeV·rad`，并同步消除 $e^\pm$ 反推至 `targetSurface` 的 $\pm 2996\,\mu\text{m}\cdot\text{GeV}/p$ 位置偏移。
- **参考面审计**：全部 5 个 DSID × 4 对隔离配置（20/20 组，`R0 vs R3` `121,752` 多站配对事件）满足 **`|origin_z_F(OFF) - origin_z_F(ON)| == 0.0 mm`**（`0` 例外）；单站回退种子（`p_seed = 9,999,999 GeV`）显式隔离计数（`100116: 3,584`, `100117: 3,520`, `110051: 831`），post-CKF refit fallback 为 `0`。

#### （2）双协方差基准单因素隔离与 Dark Photon 双径迹电荷配对（`purity >= 0.70`, 10k Bootstrap）

在旧松协方差（`R0 -> R3`，`covPhi = 8.41e-6`, `covLoc0 = 81 mm²`）下，CKF 宽松的搜索窗口掩盖了低动量弦方向误差；而在生产紧协方差（`R7_no_localtan -> R7_all_stage09`，`sigma_phi = 100 µrad`, `covLoc0 = 0.036 mm²`）下，`UseLocalTangent=True` 成为低动量恢复的关键：

| 样本（有效 $N_{\text{fid}}$ / 像对 $N_{\text{pairs}}$） | 对比配置 | 无条件电荷识别率 `uQID` | 条件错号率 `cMis` | 精确 McNemar $p$ | Dark Photon OS / SS / 双翻转互换 |
| --- | --- | --- | --- | ---: | --- |
| `100116` $\mu^+$ (`29,378`) | `R0 -> R3` (松 cov) | `78.44% -> 78.46%` | `0.030% -> 0.030%` | `0.19` | — |
| `100116` $\mu^+$ (`29,378`) | **`R7_no_localtan -> R7` (紧 cov)** | **`77.62% -> 78.63% (+1.01%)`** | `0.035% -> 0.035%` | **`3.37e-82`** | — |
| `100116` $\mu^+$ (`29,378`) | `U7_no_localtan -> U7` (未旋紧 cov) | `77.42% -> 78.42% (+0.99%)` | `0.250% -> 0.160%` | `4.87e-56` | — |
| `100117` $\mu^-$ (`30,411`) | `R0 -> R3` (松 cov) | `78.49% -> 78.51%` | `0.060% -> 0.060%` | `0.15` | — |
| `100117` $\mu^-$ (`30,411`) | **`R7_no_localtan -> R7` (紧 cov)** | **`77.54% -> 78.66% (+1.12%)`** | `0.067% -> 0.071%` | **`1.07e-96`** | — |
| `110033` 低 $p$ $A'$ (`17,193` / `7,105`) | **`R7_no_localtan -> R7` (紧 cov)** | **`65.87% -> 67.95% (+2.08%)`** | `0.38% -> 0.42%` | **`2.11e-61`** | **OS `57.06% -> 59.94% (+2.89%, p=2.46e-35)`**, SS `36 -> 39`, swap `2 -> 2` |
| `110051` 高 $p$ $A'$ (`40,272` / `19,142`) | `R7_no_localtan -> R7` | `58.48% -> 58.50%` | `2.54% -> 2.55%` | `0.74` | OS `49.62% -> 49.59%`, SS `392 -> 411`, swap `7 -> 9` |
| `110051` 高 $p$ $A'$ (`40,272` / `19,142`) | **`U0 -> R7` (含几何旋转)** | **`52.98% -> 58.50% (+5.52%)`** | **`9.54% -> 2.55%`** | **`<1e-300`** | **OS `40.16% -> 49.59% (+9.43 pp)`**, SS **`1,590 -> 408 (3.9×)`**, swap **`57 -> 9 (6.3×)`** |
| `110038` $A'$ (`20,112` / `9,589`) | **`U0 -> R7` (含几何旋转)** | `52.14% -> 57.68%` | — | **`<1e-100`** | **OS `38.59% -> 47.73% (+9.14 pp)`**, SS **`877 -> 239 (3.7×)`**, swap **`28 -> 8 (3.5×)`** |

- **合并轻子 2×3 无条件 (+ 2×2 条件) 电荷混淆矩阵（`e± + μ±`，`R7_all_stage09`）**：
  - **Seed 层**：`True+` = `87.61% (59,290)` Reco+, `2.25% (1,525)` Reco-, `10.13% (6,857)` Lost（条件 `97.49% / 2.51%`）；`True-` = `3.29% (2,292)` Reco+, `86.46% (60,258)` Reco-, `10.25% (7,144)` Lost（条件 `3.66% / 96.34%`）。
  - **Track Good95 层**：`True+` = **`68.31% (46,224)`** Reco+, `0.72% (489)` Reco-, `30.97% (20,959)` Lost（条件 **`98.95% / 1.05%`**）；`True-` = `0.81% (562)` Reco+, **`68.35% (47,639)`** Reco-, `30.84% (21,493)` Lost（条件 **`1.17% / 98.83%`**），较 `R7_no_localtan`（`67.63% / 67.60%`）净提升 **`+0.72 pp`** 无条件正确电荷重建率。

![Task 3 弦与切线解析闭合](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task03_tangent/fig01_chord_vs_tangent_analytical_closure.png)
![Task 3 2x3 无条件与2x2条件电荷混淆矩阵](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task03_tangent/fig02_seed_track_charge_confusion_matrices.png)
![Task 3 电荷识别效率与q/p残差随动量变化](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task03_tangent/fig03_charge_id_and_qop_vs_momentum.png)
![Task 3 Dark Photon OS/SS/互换率](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task03_tangent/fig04_dark_photon_pair_os_ss_swap.png)

---

### 3.4 Task 4：μ 子能量损失与 MC 真值参考面偏置

- **坐标系与真值审计**：物理 FASER 系 $F$，MC24 μ 子生成于 $z_F = -3990\text{ mm}$；代码审计证实 `FaserSiHit` 不存储本地动量，现有 RDO 无 `TrackRecordCollection`，且 `RootTrajectoryStatesWriterTool`（`t_eQOP`）、`RootTrajectorySummaryWriterTool`（`t_p`）、`RootSeedWriteTool`（`t_QoverP`）均使用默认关闭能损的 `FaserActsExtrapolationTool`（`InteractionEloss=False`）或直接读取 HepMC 产生顶点动量 `p_prod`，因此所有默认残差均以产生处动量 $p_{\text{prod}}(z_F=-3990\text{ mm})$ 为分母。脚本：[scripts/probe_full_g4_material.py](../scripts/probe_full_g4_material.py)、[analysis/muon_eloss_transport.cpp](../analysis/muon_eloss_transport.cpp)、[configs/stage11_muon_gun_sim.py](../configs/stage11_muon_gun_sim.py)、[analysis/task4_muon_eloss.py](../analysis/task4_muon_eloss.py)。
- **完整报告与原始计数**：[task04_muon_eloss_report.pdf](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/task04_muon_eloss_report.pdf)、[summary.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/summary.json)、[bin_counts.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/bin_counts.json)。

#### （1）`FASERNU-04` 活体 `G4Navigator` 物质预算（25 条射线，$r \le 95\text{ mm}$）

| 区间 | 探测器/结构子系统（轴向 $x_F=y_F=0$） | $z_F$ 范围 [mm] | 质量厚度 [$\text{g/cm}^2$] | 辐射长度 [$X_0$] |
| --- | --- | ---: | ---: | ---: |
| I0 | **隐蔽 `TrenchAndWall` 混凝土**（`Trench.gdml`） | `[-3990, -3162]` | **`198.54`** | **`7.980`** |
| I1 | VetoNu + FASERnu 箱前板 | `[-3162, -3027]` | `19.88` | `1.225` |
| I2 | **FASERnu 钨/乳胶/聚苯乙烯 + 推板/后板** | `[-3027, -1920]` | **`1,621.05`** | **`231.012`** |
| I3 | IFT Station 0 | `[-1920, -1805]` | `0.95` | `0.040` |
| I4 | **Veto 闪烁体 + 100 mm 铅屏蔽** | `[-1805, -1580]` | **`122.84`** | **`18.053`** |
| I5 | 衰变体积 + Trigger + 空气 | `[-1580, +5]` | `1.94` | `0.050` |
| **上游小计** | **Station 1 之前全部物质（I0–I5）** | `[-3990, +5]` | **`1,965.20`**（25 射线均值 `1,965.82`） | **`258.360`** |
| **谱仪小计** | **Station 1 → Station 3 硅+CFRP+空气（I6–I8）** | `[+5, +2500]` | **`3.05`（仅上游 `0.155%`）** | **`0.126`** |

#### （2）零参数解析输运、`S11-B4` 本地真值 Geant4 闭环与 ACTS `CkfEnergyLoss` 消融

| 束流 $E_0$ [GeV] | `S11-B4` 孔径内 G4 中位 / 均值 $\Delta E$ [GeV] | 解析 PDG/GMS 中位 $\Delta E$ [GeV]（差） | `S11-B4` `R7` vs `p_prod` | 独立卷积预言（偏态尾 × 谱仪分辨） | **`S11-B4` `R7` vs 精确 `p_G4(S1)` [95% CI]** | S1→S3 G4 $\Delta E$ | ACTS `Eloss ON-OFF` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `15` | `3.332 / 3.569` | `3.324` (`-0.25%`) | `-21.88%` | `-21.95%` | **`+0.062% [-0.09, +0.31]`** | `3.37 MeV` | `+4.68 MeV` |
| `30` | `3.591 / 4.009` | `3.541` (`-1.41%`) | `-12.09%` | `-12.10%` | **`+0.171% [-0.02, +0.33]`** | `3.03 MeV` | `+5.13 MeV` |
| `60` | `4.049 / 4.721` | `3.921` (`-3.15%`) | `-6.92%` | `-7.00%` | **`-0.004% [-0.15, +0.25]`** | `3.32 MeV` | `+5.98 MeV` |
| `150` | `5.132 / 7.310` | `5.053` (`-1.54%`) | `-4.05%` | **`-4.05%`** | **`-0.153% [-0.43, +0.14]`** | `3.61 MeV` | `+6.31 MeV` |
| `400` | `8.293 / 13.341` | `8.286` (`-0.07%`) | `-2.90%` | **`-2.85%`** | **`-0.145% [-0.58, +0.29]`** | `3.34 MeV` | `+6.31 MeV` |
| `1000` | `15.767 / 29.008` | `16.189` (`+2.68%`) | `-2.57%` | **`-2.32%`** | **`-0.025% [-1.29, +1.29]`** | `3.38 MeV` | `+6.52 MeV` |

- **高能端“中位数向均值迁移”的物理解释**：在 $E_0 \ge 150\text{ GeV}$ 时，`R7 vs p_prod` 的观测中位数（`-4.05% / -2.90% / -2.57%`）系统性略低于纯中位能损 $-\text{med}(\Delta E)/E$（`-3.43% / -2.08% / -1.59%`）。在 `S11-B4` Good95 子集上对实测能损分布与实测谱仪对称分辨率（$\sigma_{68} = 2.93\% / 5.50\% / 13.59\%$）执行独立卷积，精确复现 `-4.05% / -2.85% / -2.32%`——表明该额外偏移完全是**右偏辐射能损长尾与随动量增长的对称谱仪分辨率卷积**的数学效应，而 `R7 vs p_G4(S1)` 始终精确归零。
- **9 层深度不变性与 ACTS 2×2 消融（`S11-B1`）**：S1L0 → S3L2 平滑残差漂移仅 **`-0.041%` (`100116`)、`-0.077%` (`100117`)、`-0.012%` (`100044`)**；`100116_f00`（`G_T4_mat`）中关闭 ACTS `CkfEnergyLoss` 仅偏移 **`-5.59 MeV`**（`-0.008%`），关闭 `CkfMultipleScattering` 偏移 `+0.36 MeV`，两者同关 `-4.17 MeV`——与上游 `>3,300 MeV` 的物理能损相差近三个量级。

![Task 4 FASERNU-04 活体 G4 物质预算](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/fig01_fasernu04_material_budget_raytrace.png)
![Task 4 解析能损 Mean/Median/MPV 与子系统分解](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/fig02_analytical_eloss_mean_median_mpv.png)
![Task 4 观测偏置对比与9层深度不变性](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/fig03_observed_bias_vs_analytical_and_depth.png)
![Task 4 S11-B4 本地真值闭合与ACTS消融](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/fig04_step4_local_truth_g4_and_acts_ablation.png)

---

### 3.5 Task 7：12 臂因子消融、同径迹配对分析与 Exact 9 层 P/F/S 对比

- **协方差披露与配对不变性**：显式区分 `F0/F2/F3/F4/F8a`（未旋转旧各向同性协方差 `U0 cov`）、`F1/F5/F6/F7/F9a`（旋转 MR1 各向同性协方差 `R0 cov`）与 `F8b/F9b`（生产紧各向异性协方差 `sigma_phi=100 µrad, sigma_theta=10 mrad`），绝不将跨协方差差异冒充纯几何旋转效应。全部 **`288/288`** 配对块（`purity ∈ {0.50, 0.70, 0.90}`）严格满足 `C1+C2+C3+C4+C5 == N_fid`、`0` 事件指纹失配。脚本：[analysis/task7_factorial_ablation.py](../analysis/task7_factorial_ablation.py)、[analysis/stage11_paired_bootstrap.cpp](../analysis/stage11_paired_bootstrap.cpp)。
- **完整报告与原始计数**：[task07_ablation_report.pdf](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/task07_ablation_report.pdf)、[summary.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/summary.json)、[bin_counts.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/bin_counts.json)、[wave4_anchors.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/wave4_anchors.json)。

#### （1）12 臂因子总表（`purity >= 0.70`，10,000 次事件聚类 Bootstrap 95% CI）

| 臂 ID | 配置名（协方差披露） | Muons (`100116+100117`) Eff / Half-Tail / `IQR68` / `cMis` | Dark Photons (`110051+110033`) Eff / Half-Tail / `IQR68` / `cMis` / OS / Fake |
| --- | --- | --- | --- |
| `F0` | `U0_baseline` (U0 cov) | `78.145% [77.80,78.48]` / `1.453%` / `7.017%` / `0.460%` | `60.908% [60.43,61.39]` / `29.528%` / `37.532%` / `6.834%` / `44.29%` / `23.82%` |
| **`F1`** | **`R0_rot_only` (MR1 iso cov)** | **`78.499% [78.16,78.83]` / `0.452%` / `5.149%` / `0.045%`** | **`62.381% [61.90,62.87]` / `10.277%` / `22.829%` / `1.810%` / `52.17%` / `20.86%`** |
| `F2` | `U1_smoothing` (U0 cov) | `78.145%` / `1.453%` / `7.017%` / `0.460%` | `60.908%` / `29.528%` / `37.532%` / `6.834%` / `44.29%` / `23.82%` |
| `F3` | `U4_seedb` (U0 cov) | `78.259%` / `1.509%` / `7.186%` / `0.415%` | `60.783%` / `29.526%` / `37.347%` / `6.674%` / `44.33%` / `24.17%` |
| `F4` | `U3_localtan` (U0 cov) | `78.361%` / `1.603%` / `6.623%` / `0.309%` | `60.468%` / `30.462%` / `37.543%` / `6.858%` / `43.70%` / `24.32%` |
| `F5` | `R1_smoothing` (R0 cov) | `78.499%` / `0.452%` / `5.149%` / `0.045%` | `62.381%` / `10.277%` / `22.829%` / `1.810%` / `52.17%` / `20.86%` |
| `F6` | `R4_seedb` (R0 cov) | `78.518%` / `0.479%` / `5.276%` / `0.045%` | `62.332%` / `10.475%` / `22.954%` / `1.859%` / `52.12%` / `21.19%` |
| `F7` | `R3_localtan` (R0 cov) | `78.521%` / `0.456%` / `5.156%` / `0.045%` | `62.405%` / `10.309%` / `22.865%` / `1.838%` / `52.18%` / `20.90%` |
| `F8a` | `U_134_fixedcov` (U0 cov) | `78.404%` / `1.662%` / `6.722%` / `0.273%` | `60.390%` / `30.245%` / `37.372%` / `6.688%` / `43.84%` / `24.73%` |
| `F8b` | `U7_all_mr2` (aniso cov) | `78.560%` / `1.629%` / `6.810%` / `0.236%` | `60.729%` / `30.563%` / `37.930%` / `7.041%` / `44.21%` / `25.77%` |
| `F9a` | `R_134_fixedcov` (R0 cov) | `78.570%` / `0.498%` / `5.293%` / `0.045%` | `62.375%` / `10.535%` / `22.967%` / `1.914%` / `52.11%` / `21.21%` |
| **`F9b`** | **`R7_all_stage09` (aniso cov)** | **`78.685% [78.35,79.01]` / `0.500%` / `5.296%` / `0.053%`** | **`62.506% [62.02,62.99]` / `10.449%` / `22.968%` / `1.885%` / `52.39%` / `21.86%`** |

#### （2）核心同径迹 5 类配对与精确 McNemar 检验（`110051` $N_{\text{fid}}=40,272$，`100116` $N_{\text{fid}}=29,378$，`purity >= 0.70`）

| 样本与配对 | `C1` 同 hits | `C2` 异 hits | `C3` 丢失 | `C4` 新增 | `C5` 均未建 | 效率 McNemar $p$ | 关键物理机制 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `110051`: `U0 -> R0` | `19,514` | `2,370` | `1,703` | `2,270` | `14,415` | `2.37e-19` | 几何旋转主导：`ΔHalf = -26.24 pp`, `ΔEff = +1.41 pp` |
| `110051`: `U7 -> R7` (等 aniso cov) | `19,316` | `2,682` | `1,438` | `2,178` | `14,658` | **`6.05e-35`** | 纯旋转净效应：`ΔHalf = -27.19 pp`, `ΔEff = +1.84 pp`, `62.3–64.9%` 改善 vs `18.7–20.0%` 退化 |
| `110051`: `U0 -> R7` (端到端) | `18,637` | `3,041` | `1,909` | `2,498` | `14,187` | **`7.29e-19`** | 净增 `+589` 径迹，端到端 `ΔEff = +1.46 pp`，`purity=0.50/0.70/0.90` 稳健 `+0.34/+1.46/+2.17 pp` |
| `110051`: `R0 -> R1` (平滑隔离) | `24,154` | **`0`** | **`0`** | **`0`** | `16,118` | `1.00` | 最终 refit `100.0%` 逐径迹不变，仅根除 `states` 共享平滑伪峰 |
| `100116`: `U0 -> R7` (端到端) | `21,515` | `1,415` | `11` | `179` | `6,258` | **`<1e-35`** | 净增 `+168` μ+（`ΔEff = +0.572 pp` 在 3 档 purity 恒定），半尾降 `3×`、错号降 `9×` |

![Task 7 12臂因子消融总览](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/fig01_10arm_factorial_dashboard.png)
![Task 7 同径迹 2D 动量与残差关联](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/fig02_2d_correlation_p_and_res.png)
![Task 7 逐事件动量变化与5类分类](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/fig03_same_track_delta_p_and_outcomes.png)
![Task 7 丢失与新增径迹运动学分布](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/fig04_lost_vs_gained_kinematics.png)
![Task 7 110051 Exact 9层 P/F/S 对比](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/fig05_nine_layer_pfs_factorial.png)
![Task 7 100116 Exact 9层 P/F/S 对比](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/fig05b_nine_layer_pfs_factorial_muon100116.png)

---

### 3.6 Task 8：Station 2 动量偏置、错击因果闭环与去谱混杂电荷对称性

- **坐标系、门控与诊断标识**：18 晶圆状态处于旋转 ACTS 系，物理斜率 $t_{x,F}, t_{y,F}$ 与伴随分离 $\Delta R_{S1}$ 处于物理 FASER 系 $F$。Part C Oracle 全部显式标注 **`[DIAGNOSTIC-ONLY]`**（使用真值 barcode 过滤候选测量，仅用于因果分解，非生产重建）。Gate D0（`Mode 0 vs mr_integration/run`）`0/439` 分支差异通过。`S11-B3` 覆盖 `110051` `19,994/20,000 (99.97%)`（6 个单事件极值已记录于 `s11_b3_oracle/skipped_extreme_events.json`）与 `110033` `10,000/10,000 (100.00%)`。脚本：[configs/stage11_oracle_runner.py](../configs/stage11_oracle_runner.py)、[analysis/stage11_wafer18_reduce.cpp](../analysis/stage11_wafer18_reduce.cpp)、[analysis/task8_station2_study.py](../analysis/task8_station2_study.py)。
- **完整报告与原始计数**：[task08_station2_report.pdf](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/results/task08_station2_report.pdf)、[summary.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/results/summary.json)、[bin_counts.json](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/results/bin_counts.json)。

#### （1）Part A–C：18 晶圆演化、异常取证（497 配对 + 20 案例表）与 `>99.6%` 因果瀑布（`110051`）

1. **18 晶圆非合并精确起点与非线性折叠**：`S2L0` Predicted 尾率从 `22%` 跳至 `31.6%/31.7%`（再至 Filtered `42.0%`，`S3L0` Predicted 镜像重现 `31.8%`），源于 FASER SCT 模块沿束流交替朝向的 `side=0/side=1` 前后晶圆（50% 站前 + 50% 过首晶圆后）。在有号曲率偏差 $\varepsilon = (q/p)_{\text{reco}}/(q/p)_{\text{truth}} - 1$ 空间，精确验证了非线性折叠恒等式：$r_p = 1/|1+\varepsilon| - 1 < -0.5 \iff \varepsilon > +1$ 或 $\varepsilon < -3$——在 `R0 M0 S2L0_s1` Filtered 上实测 `f(r_p < -0.5) = 41.95%` 精确等于 `f(ε > +1) [29.39%] + f(ε < -3) [12.58%] = 41.97%`（伴 `26.39%` 错号 `ε < -1`）。
2. **Part B 1-to-1 运动学匹配取证（`497` 对洁净种子异常 vs 对照）**：异常 S2 径迹相较匹配对照表现为 S2 错击率 **`10.06% vs 5.23%`**（`1.92×`，均值 `0.402 vs 0.207`）、S1 错击率 **`49.10% vs 29.18%`**（`1.68×`）、S2 卡尔曼曲率跳变 $|\Delta(q/p)|/|q/p|_{\text{true}}$ 中位 **`1.957 vs 0.807`**（`2.43×`）、最大 S2 创新 pull **`1.783 vs 1.347`**、伴随电子分离 $\Delta R_{S1}$ 更近（**`1.09 vs 2.11 mm`**）。完整 20 典型事件定位表（含精确 `file_id, source_entry, event_nr, track_nr, barcode`）已冻结于 `summary.json`。
3. **Part C `[DIAGNOSTIC-ONLY]` 因果瀑布闭环（`>95%` 验收双通过）**：

| 观测量（`110051` 20k） | 初始 `R0 M0` | 因果分解贡献项（顺序累加） | 剩余未解释残差 | 因果闭合率 |
| --- | ---: | --- | ---: | ---: |
| **`S2L0_s1` Filtered 尖峰** | **`41.95%`** | 错击+混合种子组合学（`M0 -> M3`）：**`-6.96 pp (16.6%)`**；固有 1 臂（`S1+S2`）有限杠杆高斯 $q/p$ 折叠（`initialVarianceInflation[q/p]=1000` 丢弃三站先验；`M3` 实测 $\sigma(\varepsilon)=1.851$ 解析预言 `35.16%` vs 实测 `34.99%`，且随动量从 `<200 GeV` `5.3%` 单调升至 `>2 TeV` `67.1%`，到 S3 回落至 `8.5%`）：**`34.99 pp (83.4%)`** | `0.17 pp`（观测 vs 高斯解析差） | **`99.6%`** |
| **`S1L0_s0` Smoothed 负尾** | **`23.34%`** | `IsolateCandidateSmoothing`（`R0->R1`，根除 S2 `-5.0 pp` 假凹坑，符号翻转腰斩 `26.73%->12.31%`，`IQR68(ε)` 缩 `42%`）：**`-0.80 pp`**；S2 错击（`M2`）：**`-4.35 pp`**；S1+S3 错击（`M1`）：**`-9.68 pp`**；混合种子（`M3`）：**`-0.08 pp`**；物理单侧 Bethe-Heitler 辐射底板（同号 $\varepsilon>+1$，从 `200 GeV` 到 `>2 TeV` 平坦 `7.9–10.0%`）：**`8.38 pp`**（错号总量削减 **`98.8%`**：`26.73% -> 0.31%`） | **`0.05 pp` (`ε<-3` 残余)** | **`99.8%`** |

独立样本 `110033`（10k）完全复现相同机制（`S2L0_s1` flt `11.20% -> 7.97%`；`S1L0_s0` smt `8.76% -> 6.12%`）。

#### （2）Part D：5D 熵平衡去谱混杂电荷对称性审计（`100116 μ+` 50k vs `100117 μ-` 50k）

在 5D 运动学变量 `(log10 p, x_F, y_F, theta_X, theta_Y)` 上，原始样本存在显著入射角与动量谱失衡（`|SMD(theta_Y)| = 1.068`, `|SMD(y_F)| = 0.252`, `|SMD(log10 p)| = 0.202`）。经共同支撑域 5D 熵平衡加权后，全部 6 个配置均以 **`max |SMD| = 0.00000`** 远优于 `<0.05` 平衡门控：

| 配置臂 | 未加权原始 $\Delta_{\text{asym}}$（受谱混杂） | **5D 配平后纯电荷反对称残余 $\Delta_{\text{asym}}$ [95% CI]** | 5D 配平后电荷对称偏置 $\Delta_{\text{sym}}$（能损） | `max \|SMD\|` (配平后) |
| --- | ---: | ---: | ---: | ---: |
| `U0_baseline` | `-0.1250%` | **`-0.0417% [-0.1346%, +0.0552%]`** | `-6.7065%` | `0.00000` |
| `R0_rot_only` | `-0.1887%` | **`-0.0415% [-0.1086%, +0.0261%]`** | `-5.7369%` | `0.00000` |
| `R1_smoothing` | `-0.1887%` | **`-0.0415% [-0.1086%, +0.0261%]`** | `-5.7369%` | `0.00000` |
| `R3_localtan` | `-0.1864%` | **`-0.0472% [-0.1218%, +0.0293%]`** | `-5.7534%` | `0.00000` |
| `R4_seedb` | `-0.1984%` | **`-0.0382% [-0.1151%, +0.0336%]`** | `-5.9529%` | `0.00000` |
| **`R7_all_stage09`** | `-0.1866%` | **`-0.0248% [-0.1022%, +0.0432%]`** | `-5.9677%` | **`0.00000`** |

全配置、全动量分箱与各重建阶段（`Seed +0.0023%`, `S1L0_smt +0.0497%`, `S3L2_smt +0.0519%`）均与精确零电荷不对称完全兼容，同时清晰分离出物理上电荷对称的 `-5.97%` 上游能损偏置。

![Task 8A 18晶圆非合并演化与非线性折叠](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/results/fig01_18wafer_unmerged_p_and_qop_folding.png)
![Task 8B 异常与对照径迹取证](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/results/fig02_anomalous_vs_control_forensics.png)
![Task 8C Oracle 与 Smoothing 因果瀑布](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/results/fig03_oracle_and_smoothing_causal_decomposition.png)
![Task 8D 5D去谱混杂电荷对称性](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/results/fig04_muplus_vs_muminus_charge_symmetry.png)

---

### 3.7 执行验证、单元测试与磁盘账目

- **单元测试全量通过（共 38 项，0 失败）**：
  - `LCG_107` 环境（`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh && export PYTHONPATH=".:/eos/home-x/xcheng/FASER/faser-mpl-style/src:${PYTHONPATH:-}"`）：`test_stage11_task12_bfield.py`（**7/7**）、`test_stage11_task37.py`（**12/12**，含 `stage11_paired_bootstrap` C++17 引擎与 `faser-mpl-style` 检查）、`test_stage11_task4_eloss.py`（**5/5**）、`test_stage11_task8_s2.py`（**6/6**）共 **30/30 PASS**。
  - 纯 EL9 + Athena 24 环境：`test_stage11_tuple_infra.py` **8/8 PASS**（含合成 ROOT 端到端 `stage11_tuple_reduce_athena24` 校验与 `t_p`/`t_pT` 硬禁用守卫）。
- **代码卫生与基线隔离**：`git diff --check` 零告警；`git -C /tmp/mr_wt_integration status --short` 为空（零改动）；`stage10_mr_refactor/` Wave 4 目录全程只读未触动。
- **紧凑磁盘占用**：EOS `stage11_physics_tasks/` 共 **`1.42 GB`**（`00_shared_tuples 800 MB`, `task08_station2 301 MB`, `builds 238 MB`, `task07_ablation 30 MB`, `task01_bfield 27 MB`, `task04_muon_eloss 11 MB`, `task03_tangent 8.8 MB`, `task02_stability 3.3 MB`, `bin 180 KB`, `00_plan 91 KB`）；AFS `~/condor/geoRotation_test/stage11_physics_tasks/` 仅 **`5.3 MB`**。

---

## 4. 阶段性结论

### 4.1 经证据证实的物理与重建事实

1. **`0.473662 T` 是 3 站 FASERNU-04 磁体与气隙几何的固有物理常数，非循环过拟合**：6 步零自由参数推导闭合至 `0.473654 T`（`+8 µT / 0.0017%`），ACTS vs RK4 闭合 `+11.0 ppm`，`R0 vs R4` 种子几何 0-ULP 不变、C1 固定 hits post-CKF 漂移仅 `-0.0335%`。此前观察到的显著 post-CKF 偏移来自共享 hits 上对偏置 `R0` 种子施加 `|r_seed|<0.10` 的条件选择陷阱（`-10.87%`）。
2. **标量 `M1 (0.473662 T)` 是 3 站生产的最优选择，无需 2D 谐波模型或新 Particle Gun**：去能损后全 6 个 MC 样本（$e^\pm/\mu^\pm$）在核心孔径内均落于 `0.473662 T ± 0.5%`，留出验证集上 `M1/M2/M3` 不可区分且 post-CKF `|z| < 3`。
3. **`UseLocalTangent=True` 在生产紧协方差下提供显著低动量与低能 Dark Photon 恢复**：解析闭合至 `0.15%`，参考面 `origin_z_F` 零漂移（`0.0 mm`），低动量方向偏置压低 `18–40×`，在 `R7` 紧协方差下使 `100116/100117/110033` 无条件电荷识别率显著提升 `+1.01% / +1.12% / +2.08%`（`110033` OS `+2.89%`）。
4. **MC24 μ 子 `-4%..-25%` 动量低估 100% 是上游 `1,965.2 g/cm² (258.36 X_0)` 物质物理能损与产生处真值参考面分离所致**：换用精确本地 `p_G4(S1)` 后全 6 能点（`15–1000 GeV`）闭合至 `0.00%`（95% CI 内）；ACTS 内部 `CkfEnergyLoss` 仅 `5–6 MeV`，9 层漂移 `<0.08%`。
5. **几何旋转（MR1）是全链性能跃升的绝对主因，`IsolateCandidateSmoothing` 精准修复逐层 `states` 读出而不扰动最终 refit**：12 臂因子消融与匹配协方差配对证实几何旋转贡献 `-27.19 pp` `110051` 半动量尾削减、OS `40.16% -> 49.59%`、SS 降 `3.9×`、双翻转互换降 `6.3×`，且在 3 档 purity 下完全稳健。
6. **Station 2 动量偏置已实现 `>99.6%` 因果闭环，且旋转后 μ+/μ- 严格电荷对称**：`S2L0_s1` Filtered 尖峰（`41.95%`）= `83.4%` 单臂有限杠杆高斯 $q/p$ 折叠 + `16.6%` 错击/混合种子；`S1L0_s0` Smoothed 负尾（`23.34%`）= 错击组合（`14.11 pp`）+ 共享平滑污染（`0.80 pp`）+ 物理单侧 Bethe-Heitler 韧致辐射（`8.38 pp`），残余仅 `0.05 pp`；5D 配平后 `R7 Δ_asym = -0.0248% [-0.1022%, +0.0432%]`，排除 `>0.10%` 级电荷不对称。

### 4.2 明确界定的范围与未外推项

- Task 8C 的 Per-Seed Oracle 属于 `[DIAGNOSTIC-ONLY]` 因果分解实验，其对错击的消除幅度标定了组合学上限，**不得**当作实际生产重建率改善声明。
- Task 1/2 的 `0.473662 T` 标量结论严格针对 **3 站（`S1+S2+S3`）内孔径（`r <= 75 mm`）** 拓扑；若转向 4 站含 IFT（`0.48236 T, +1.81%`）或外孔径（`r > 80 mm`），需依赖磁场图实时积分。
- `S11-B2` 与 `S11-B3` 中极少数超出单作业时间上限的极端 EM 簇射事件（`110051`: `0.10%` / `0.03%`；`110038`: `0.30%`）已对称排除并精确记录于 `skipped_extreme_events.json`，结论覆盖 `99.70%–100.00%` 的标准相空间。

---

## 5. 下一步计划

1. **MR 正式合入与文档引用**：将本报告的 6 项核心证据链与 27 张 `faser-mpl-style` 英文图表纳入 `MR1 (mr/geo-rotation)` 与 `MR2 (mr/tracking-improvements)` 的合入评审材料，直接回应合作组对有效磁场、切线方向、μ 子能损偏置、Station 2 行为及电荷对称性的全部关切。
2. **4 站 IFT 扩展与无参数 `SeedStripFieldFit` 回归**（下一独立阶段）：在含 IFT 的 4 站重建配置下验证无参数 `SeedStripFieldFit` 对 `+1.81%` 拓扑差异及 `r > 80 mm` Halbach 边环的自动适配（输入：3/4 站 MC24；验收：4 站种子残差中位数 `<0.3%` 且无效率/CPU 回退）。
3. **MC 生产本地真值增强建议**：建议后续 MC24/MC25 生产中在 `TrackRecordCollection` 或 Station-1 入口处保存局域粒子动量，从源头消除物理分析中因使用 $z_F = -3990\text{ mm}$ 产生动量导致的表观 `-4%..-25%` μ 子能损偏置。
4. **密集双电子错击抑制方向（基于 Task 8C 量化上限）**：Task 8C 证明在 `IsolateCandidateSmoothing` 修复之后，残余非辐射负尾（`14.03 pp`）与错号（`98.8%`）几乎全部来自双电子密集区的错击关联（尤其是 $\Delta R_{S1} \approx 1\text{ mm}$）；后续重建算法改进应聚焦于双径迹联合歧义消解（如基于集群宽度/电荷沉积或全局双径迹指派）而非调参种子场或平滑器。
