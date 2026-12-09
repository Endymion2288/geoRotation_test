# Stage 13：`feat/georotation-tracking-mr`（`17d5d485`）动量分辨率 Gluckstern 与精确 Billoir/GBL Cramér–Rao 下界物理自洽检验报告

- **日期**：2026-12-09
- **阶段编号**：Stage 13（`stage13_gluckstern`，Phase 1–5 全流程闭环）
- **被测 Calypso 构建（严格只读、零 C++ 补丁）**：`feat/georotation-tracking-mr`（`HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`），Tier-3 清洁安装 [run](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run)（Default Rotated Tracking ON，对照组显式使用 `--no-geometryRotation`）
- **运行与编译环境**：Athena `24.0.41`、`x86_64-el9-gcc13-opt`、GCC `13.1.0`、ACTS `v32.0.2`、ROOT `6.28/12`（Athena C++ 引擎与归约器）/ `LCG_107`（Python `3.11`、Matplotlib `3.8.3`、NumPy `1.26.4`、uproot `5.3.11`、`faser-mpl-style`）；编译节点 `lxplus905.cern.ch`；8 核 HTCondor 归约节点 `b9p13p7703.cern.ch`
- **规划蓝图与最终汇总产物**：[09_gluckstern_resolution_plan.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/roadmap/09_gluckstern_resolution_plan.md)、[stage13_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/stage13_summary.json)、[crlb_grid.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/crlb_grid.json)、[prong_a_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/prong_a_summary.json)、[stage13_gluckstern_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/stage13_gluckstern_report.pdf)

---

## 一、阶段目标

1. **核心物理判据（Gluckstern / CRLB Sanity Check）**：在**零修改**的待合入 MR 版本 `feat/georotation-tracking-mr`（`17d5d485`）上，通过 `10 GeV – 5 TeV` 单能 $\mu^\pm$ 干净空气隙扫描（3-station `14` 个动量点 + 4-station IFT `10` 个动量点，共 `69,650 / 70,000` 源事件）及冻结 Prong A 样本（Stage 11 `185,980` 源事件 / `119,995` 条 `R7` `Good95` 径迹 + Stage 12 `105,144` 条 PHYS `merge` 径迹）交叉核对，直接回答：旋转后重建动量分辨率是否在任何相空间出现**违背频率学派 Cramér–Rao 下界（CRLB）**的虚假“超分辨”（如贝叶斯先验收缩、协方差错误或筛选偏置）。
2. **完整定量分解**：建立从教科书均匀间距 Gluckstern 公式（Level 0）→ 三站聚集解析公式（Level 1）→ 精确 3D 立体角 + 真实 Halbach 磁场 + 精确材料 Billoir/GBL 费雪信息界（Level 2a/2b 与失配 KF Huber–White Sandwich）→ 实测 Calypso 重建（Level 3）的**精确闭合乘法瀑布**，定量解释三站重建相对教科书公式约 `1.7×` 的几何优势，以及实测逐径迹归一化 $z_{\text{CRLB}}$ 高出 `L2b-width` 下界 `+5%–23%`（$\eta_{\text{med}}$ 高出 `+13%–26%`）的物理与统计来源。
3. **结论前置**：`feat/georotation-tracking-mr`（`17d5d485`）在全部三站与四站物理检验中**零物理 CRLB 违背**、**零三站先验收缩**（`1 - λ = 0.999944 ± 0.000155`，$\chi^2/\text{ndf} = 19.15/14$，$p = 0.1594$）、KF 报告误差与精确 Billoir/GBL 下界闭合至 `< 0.9%`（$\kappa_{\text{KF}} = 0.9906\text{--}0.9924$）、相对未旋转基线在高动量段实现 **`~5×` 曲率分辨率提升**（`Rot/Unrot = 0.180–0.211`），**对当前合并 MR 零阻塞项**。同时，本阶段精准定位了继承自 `official/master`（`9efc808c`）的四站 refit 强制剥离 IFT（`TrackFitterFunction.cxx:5-11`）、ACTS `vol=2, lay=6` 铅墙杠杆臂偏短、硬编码等权命中方差及非 Joseph 协方差病态等独立后续优化目标。

---

## 二、工作内容

1. **五级理论-实验层级与坐标系/统计规范**：
   - **坐标系、参考面与单位**：全部分析在物理 FASER 坐标系 $F:(x_F, y_F, z_F)$（$z_F$ 沿束流轴，$y_F$ 为垂直弯曲方向，$B_x < 0$；与旋转 ACTS 坐标系 $A:(z_F, y_F, -x_F)$ 精确互逆）下执行；参考面为 S1 入口目标面（3-station，$z_{\text{ref}} \approx 0\text{ mm}$）或 IFT 入口目标面（4-station，$z_{\text{ref}} \approx -1908\text{ mm}$）；单位统一为 $p\text{ [GeV]}$、$\kappa \equiv q/p\text{ [GeV}^{-1}\text{]}$、位置 `[mm]`、命中残差 `[µm]`、角度 `[rad/mrad]`、磁场 `[T]`。
   - **主观测量与三估计量并行报告**：全部按真值 $p_{\text{truth,ref}}$ 分箱（绝不按 $p_{\text{reco}}$ 分箱），主残差定义为线性曲率相对残差 $r_{q/p} = \frac{(q/p)_{\text{reco}} - (q/p)_{\text{truth,ref}}}{|(q/p)_{\text{truth,ref}}|}$ 与无量纲分辨率 $\delta_{q/p}(p) = p_{\text{truth,ref}}\,\sigma(q/p)$；每个动量点同时报告 `IQR68/2`、迭代 $3\sigma$ 截断高斯核心 `sigma_core`（附保留率 $f_{\text{keep}}$）与全样本 `RMS`，采用 `10,000` 次事件聚类 bootstrap 计算 95% 置信区间。
   - **五级层级**（Level 0–2b 在 JSON、图例与文中均显式标注 `[THEORETICAL BOUND]` / `[ANALYTICAL REFERENCE]`，不替代真实 Calypso 重建）：
     - **Level 0 (`L0-hi / L0-std / L0-lo`)**：教科书均匀间距 Gluckstern 模糊带；基准锚点 `L0-std` 取 $M=18$ 均匀平面（$A_{18}=32.3224$，$C_{18}^{\text{OLS}}=1.3576$）、$B=0.55\text{ T}$、$L=2.00\text{ m}$、$X_{\text{tot}}/X_0=0.114$。
     - **Level 1 (`L1-3st` / `L1-4st-pb` / `L1-4st-nopb`)**：3-station 等分聚集解析公式（$A_{3\text{st}} = 288/18 = 16.000$，仅相对 18 面均匀排布即带来 $\sqrt{16/32.3224} = 0.7036\times$ 几何增益），配合真实轴上有效磁场 $B_{\text{eff}} = 0.473958\text{ T}$、$L_{3\text{st}} = 2.380\text{ m}$ 及 S2 局域化多重散射（S1/S3 散射对矢高无贡献）。
     - **Level 2a (`L2a-ACTS` / `L2a-G4`)**：精确 5 参数 3D 立体角（$\pm 20\text{ mrad}$）RK4 真实 Halbach 磁场 `FaserFieldTable_v2.root` 积分 + 完整相关多重散射矩阵的 Dense Billoir 与 Sparse GBL 双独立求解器，采用 Calypso 硬编码等权命中误差 $\sigma_{\text{KF}} = 80/\sqrt{12} = 23.094\,\mu\text{m}$。
     - **Level 2b (`L2b-global` / `L2b-width` / `L2b-sandwich`)**：引入实测微观 SCT 命中方差（全局 `22.19 µm` 或逐 cluster 宽度 `w1/w2/w3+`），并在网格模式使用 64 次蒙特卡洛逐 wafer 宽度抽样（避免矩阵 Jensen 不等式低估），同时计算等权 KF 面对真实异方差误差时的 Huber–White 失配三明治方差（`L2b-sandwich`）。
     - **Level 3**：未修改 Tier-3 `17d5d485` 全量 Geant4 + Digitization + 旋转/未旋转 CKF/KF1/Merge 实测重建（Prong B），叠加既有 Stage 11 `S11-B4`/`S11-B1`/`S11-B2` 与 Stage 12 冻结汇总（Prong A）。
2. **零补丁 Tier-3 `17d5d485` 空气隙粒子枪设计与双 Writer 零侵入挂载**：
   - 基于实测 `g4_material_raytrace.json` 精确定位干净空气隙：3-station 粒子枪发射面固定在 **`z_F = -10.0 mm`**（位于 Trigger 后端 `-16.25 mm` 与 S1 CFRP 包覆层 `0.00 mm` 之间的 `16.25 mm` 空气隙，$p_{\text{prod}} \equiv p_{\text{G4}}(\text{S1})$ 精度 `< 0.02 MeV`）；4-station 粒子枪发射面固定在 **`z_F = -1915.0 mm`**（位于 FASERnu 乳胶室钢背板 `-1925.68 mm` 与 IFT 包覆层 `-1907.55 mm` 之间的 `18.13 mm` 空气隙，完整保留下游真实 `18.046 X_0` Veto 铅墙 + 1.5 m 上游偶极磁铁 + Trigger）。
   - 仅通过 Python CA 配置钩子同时开启 `CKF2.RootTrajectorySummaryWriterTool`（`pre_refit_ckf`）与 `CKF2.KalmanFitterTool1.RootTrajectorySummaryWriterTool`（`post_refit_ckf1`），并额外读取 `merge_ckf1`、`bwd` 及先验放大消融臂（`prior100`：`SeedCovarianceScale = 100.0` + `initialVarianceInflation`；`prior10k`：`10,000×` 协方差放大）。
   - 绕过 `RootTrajectoryStatesWriterTool.cxx:383` 缺失 `hitPhiDirection` 导致的 52.4% wafer 符号翻转缺陷：在 `writeMeasurements=True` 下直接使用无符号翻转的 3D 全局坐标投影 $du_{\text{hit,MC}} = (\mathbf{r}_{\text{cluster},F} - \mathbf{r}_{\text{SiHit},F}) \cdot \hat{\mathbf{e}}_{\phi,F}$，并在所有命中上强制与 `locX_cluster - hitPhiDir * siHitLocY` 闭合至 `< 0.1 µm`。
3. **M1–M6 模块架构与独立源码实现**：
   - **M1（几何与原生材料核对）**：[stage13_dump_geometry_material.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/stage13_dump_geometry_material.py)、[test_stage13_geometry_material.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_stage13_geometry_material.py)
   - **M2（C++20/OpenMP Billoir & GBL CRLB 引擎与 Python 镜像）**：[stage13_crlb_engine.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage13_crlb_engine.cpp)、[stage13_theory.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage13_theory.py)、[test_stage13_crlb_engine.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_stage13_crlb_engine.py)
   - **M3（粒子枪模拟、数字化与多臂重建入口）**：[stage13_muon_gun_runner.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/configs/stage13_muon_gun_runner.py)、[test_stage13_muon_gun_config.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_stage13_muon_gun_config.py)
   - **M4（C++20 Worker 内归约器与构建脚本）**：[stage13_gun_reduce.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage13_gun_reduce.cpp)、[build_stage13_bins.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/build_stage13_bins.sh)、[test_stage13_gun_reduce.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_stage13_gun_reduce.py)
   - **M5（HTCondor Worker、Schedd 选择与归约提交）**：[stage13_gun_worker.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/stage13_gun_worker.sh)、[submit_stage13_gluckstern.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_stage13_gluckstern.py)、[submit_stage13_wrapup.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_stage13_wrapup.py)
   - **M6（Prong A 提取、10k Bootstrap 统计与 `faser-mpl-style` 绘图）**：[stage13_prong_a_extract.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage13_prong_a_extract.py)、[stage13_analyze.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage13_analyze.py)、[stage13_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage13_figures.py)、[test_stage13_analysis.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_stage13_analysis.py)
4. **编译前全文件独立审阅门禁（`RU-01`–`RU-07`，`gemini-4-neon-xhigh` Line 1–EOF）与后续差分审计**：

| 审阅单元 | 覆盖范围 | Round-1 / 首次审计结论 | 拦截并清零的关键缺陷 | 最终放行结论 |
| :-: | --- | :-: | --- | :-: |
| `RU-01` | M1 `stage13_dump_geometry_material.py` & tests | **PASS**（3 P2） | —（Phase 4A 实测暴露 Cling `-DEIGEN_DONT_VECTORIZE` ABI 偏移 `alignof(Transform3): 16→8` 导致 `addr=0x30` SIGSEGV） | 改为原生 GCC 13 `.so` + `ctypes.CDLL` + 4 项 `static_assert` ABI 门禁；`M1-ABI-Fix` **PASS**（9/9 测试） |
| `RU-02` | M2 `stage13_crlb_engine.cpp`, `stage13_theory.py` & tests | **FAIL**（2 P0, 3 P1, 4 P2） | G4 主材料映射与 Huber–White 失配检验、Vogel 均匀面积盘采样与 `*_rms` 聚合、`bindIfPresent` 模板绑定、OpenMP 异常与边界校验 | Round-2 **PASS**（0 P0/0 P1）；后续 `Phase4A-Build-Diff`（消除注释行尾 `\`）与 `M2-MCGrid-Fix`（64 次 MC 异方差宽度抽样消除矩阵 Jensen 3.2× 低估）均 **PASS**（15/15 测试） |
| `RU-03` | M3 `stage13_muon_gun_runner.py` & tests | **FAIL**（3 P0, 2 P2） | `cmd_simulate` `foreach_component` 撞击 `ParticleGun`、`TruthGunExtractAlg` 注册顺序、`HepMC3::Units::GEV` 在 MeV 动量上的 `1000×` 误标度 | Round-2 **PASS**（17/17 测试） |
| `RU-04` | M4 `stage13_gun_reduce.cpp`, `build_stage13_bins.sh` & tests | **FAIL**（1 P0, 1 P1） | `n_meas < 12` 跳 refit 时的 `ckf ↔ ckf1` 游标对齐、4-st `p_g4_s1_GeV` 与外推 `t_p` 严格分离 | Round-2 **PASS**；Phase 4A 实测暴露 `JsonParser` 悬空 `const std::string&` 与 `-std=c++20` 匹配，经 `M4-JsonFix` 与 `Phase4A-Build-Diff` **PASS**（7/7 测试） |
| `RU-05` | M5 `stage13_gun_worker.sh`, `submit_stage13_*.py` | **FAIL**（1 P0, 5 P1, 3 P2） | `simulate` 缺 `--scan-mode`、EOS 原子提交顺序（先 `compact.root` 后 `summary.json`）、`--expected-events` 校验、`atomic_copy_file`、`B1/B2/B0` 种子全局偏移隔离、Athena/LCG ROOT 环境隔离 | Round-2 **PASS**（同时跨模块拦截 M6 `tasks.json` 列表解析 P0） |
| `RU-06` | M6 `stage13_prong_a_extract.py`, `stage13_analyze.py` & tests | **FAIL**（3 P0, 5 P1, 7 P2） | 列表格式 `tasks.json` 崩溃、预排序聚类权重 bootstrap 提速 `53×`（`1,042 s → 19.7 s`）、残差法 $3\sigma$ 收缩拟合、G4 材料瀑布一致性、非空门禁、S11 PDG/电荷过滤 | Round-2 **PASS**；`S13-B3` 物理复核后修复 Good95 混合 RMS 分母、`clean_inner_18` 半径、`f_2` 4 分箱与非空门禁，`M6-Polish` R2 **PASS**（15/15 测试） |
| `RU-07` | M6 `stage13_figures.py` & figure tests | **FAIL**（2 P0, 3 P1, 5 P2） | 消除全部恒等 `record(y,y)` 改为真实 Artist 回读核对（`48/48` 系列 `< 1e-6`）、Fig 5 共用 CRLB 层级、布局与元数据完整标注 | Round-2 **PASS**；`M6-Polish` R2 新增 4-st Pre-Refit CKF 曲线与 `ylim` 修正，最终全图逐像素目视审计 **6/6 `[VISUAL PASS]`** |

---

## 三、详细数据

### 3.1 M1 192-Wafer 几何、300 点原生 ACTS 材料验证与 M2 C++ 闭合检验

1. **192-Wafer `FASERNU-04 / OFLCOND-FASER-05` 几何冻结（[wafer_geometry_FASERNU04.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/geometry/wafer_geometry_FASERNU04.json)）**：
   - 完整提取全部 `192` 片硅探测器（4 站 × 3 层 × 8 模组 × 2 立体面），实测物理 FASER 站中心：$z_{\text{IFT}} = -1860.15\text{ mm}$、$z_{\text{S1}} = +47.40\text{ mm}$、$z_{\text{S2}} = +1237.40\text{ mm}$、$z_{\text{S3}} = +2427.40\text{ mm}$（3-st 杠杆臂 $L_{3\text{st}} = 2.38000\text{ m}$，4-st 杠杆臂 $L_{4\text{st}} = 4.28755\text{ m}$；立体角 $\alpha = \pm 20.000\text{ mrad}$）。
   - ACTS `DetectorElement` 与 GeoModel `SiDetectorElement` 逐片核对（`192/192`）：`max_center_diff_mm = 0.0`、`max_phi_axis_diff = 3.331 × 10^-16`。
   - 实测 `FaserFieldTable_v2.root` 轴上有效磁场 $B_{\text{eff}} = 0.473958\text{ T}$（$G_{\text{S3}} = -1.350677\text{ T}\cdot\text{m}^2$）。
2. **300 点原生 ACTS 材料解码器查表验证（[acts_material_native_check.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/geometry/acts_material_native_check.json)）**：
   - 直接调用活体 Tier-3 `17d5d485` `FaserActsTrackingGeometrySvc` 的 `ISurfaceMaterial::materialSlab()` 与 `BinnedSurfaceMaterial::binUtility()`，覆盖全部 `12` 个活跃 SCT/IFT approach 表面（`vol ∈ {2, 25, 27, 29}` × `lay ∈ {2, 4, 6}`）× 每面 `25` 个内点 = **`300` 点**：`max_abs_diff_t_over_X0 = 0.0`、`max_abs_diff_thickness_mm = 0.0`、`n_bin_index_mismatches = 0`（`100%` bin 索引一致，`all_surfaces_passed = true`）。
3. **C++20 严格编译与 M2 `--self-test` / 全样本闭合（[build_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/bin/build_manifest.json)、[crlb_selftest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/crlb_selftest.json)）**：
   - 编译参数：`-O3 -std=c++20 -march=x86-64-v3 -fopenmp -Wall -Wextra -Werror`（GCC `13.1.0`，ROOT `6.28/12`，**`0` warnings / `0` errors**），生成 `stage13_crlb_engine`（`371,048 B`）与 `stage13_gun_reduce`（`263,744 B`）。
   - `--self-test` 全部 **`7/7` PASS**：`uniform_M18_exact_A18`（`rel_err = 8.48 × 10^-10`）、`clustered_3station_A3st_16`（`8.63 × 10^-10`）、`pure_MS_continuous_C_KF`（`1.51 × 10^-3`）、**`billoir_vs_gbl_3st_4st_18X0Pb`（`2.626 × 10^-12`）**、`sandwich_equals_crlb_when_Rtrue_eq_Rkf`（`1.56 × 10^-15`）、`sandwich_gauss_markov_ordering`（`8.862e-5 >= 7.864e-5`）、`rk4_vs_paraxial_G_1TeV`（`3.05 × 10^-7`）。
   - 网格模式（`crlb_grid.json`，10 射线组 × 40 动量点）Dense Billoir vs Sparse GBL 最大相对差 **`4.529 × 10^-11`**；逐径迹模式全量 199 分片抽检最大相对差：`S13-B1`（112 个 3-st 分片）**`<= 1.355 × 10^-12`**，`S13-B2`（87 个含 `18.05 X_0` Pb 墙的 4-st 分片）**`<= 3.817 × 10^-10`**。

### 3.2 HTCondor 批量提交、Schedd 记录与存储卫生

全部批次硬排除 `bigbird21.cern.ch`，提交前实时查询 19 个兼容 EL9 `bigbird` schedds（`S13-B2` 另排除已提交 `S13-B1` 的 `bigbird27.cern.ch`，在其余 18 个候选中选取）选取总负载最低节点；全部临时 `HITS`/`RDO`/xAOD 在 worker scratch 归约完成后即刻删除。

| 批次 | 清单文件 | UTC 提交时间 | Schedd | Cluster ID | 资源 / Flavour | 完成度与事件数 | 备注与完整性 |
| :-: | --- | --- | --- | ---: | --- | --- | --- |
| `S13-B0` | [condor_manifest_canary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/condor_manifest_canary.json) | `2026-12-09T12:06:45` | `bigbird27.cern.ch` | `13942096` | `1 CPU, 4 GB` / `microcentury` | `8/8`（`2,000` ev，含 3 臂先验消融） | 端到端金丝雀全通 |
| `S13-B1` | [condor_manifest_scan3st.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/condor_manifest_scan3st.json) | `2026-12-09T12:24:46` | `bigbird27.cern.ch` | `13942149` | `1 CPU, 4 GB` / `longlunch` | **`112/112`**（`39,200` ev，`319,200` 径迹行，`673,715` 命中行） | `0` 重复键、`0` 游标失步、`max sign diff = 1.49 × 10^-5 µm` |
| `S13-B2` | [condor_manifest_scan4st.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/condor_manifest_scan4st.json) | `2026-12-09T12:24:58` | `bigbird25.cern.ch` | `13930185` | `1 CPU, 4 GB` / `longlunch` | **`87/88`**（`30,450 / 30,800` ev，`274,050` 径迹行，`692,041` 命中行） | `0` 重复键、`0` 游标失步、`max sign diff = 3.73 × 10^-6 µm`；1 个极端 Pb 簇射分片透明跳过 |
| `S13-B3` | [condor_manifest_wrapup.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/condor_manifest_wrapup.json) | `2026-12-09T16:24:16` | `bigbird25.cern.ch` | `13932534.0` | `8 CPUs, 12 GB 申请 / 24 GB 分配` / `longlunch` | `1/1`（总耗时 `2,895 s`：selftest `2 s`、analyze `2,828 s`、figures `41 s`；峰值 RSS `2,549 MB`） | 见 [wrapup_status.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/wrapup_status.json)；`.err = 0 B` |

- **透明跳过分片溯源（[skipped_extreme_shards.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/skipped_extreme_shards.json)）**：仅 1 个分片 `s4st_p5000_mup_s00`（`13930185.80`，`b9p20p2494.cern.ch`，`5000 GeV` $\mu^+$，350 事件，seed `1885221`）在 `18.05 X_0` Veto 铅墙内发生灾难性高能电磁簇射导致 Pass R CKF 组合阻塞（`> 70 min`、`4,180 s` CPU，其余 7 个同能量分片仅需 `87–445 s`）。总覆盖率 **`69,650 / 70,000 = 99.5%`**（`5 TeV` 4-st 保留 `7/8` 分片 = `2,450` 事件，`3/4` $\mu^+$ 与 `4/4` $\mu^-$）。
- **EOS / AFS 存储卫生**：EOS 总目录 `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern` 仅占 **`112 MB`**（预算 `< 230 MB`；其中 `shards/ 84M`、`analysis/ 17M`、`figures/ 6.8M`），AFS 提交目录 `~/condor/geoRotation_test/stage13_gluckstern` 仅占 **`1.3 MB`**（预算 `< 5 MB`），**`0`** 个残留 xAOD/HITS/RDO/pool.root 文件（全部 `207` 个 `.root` 均为 `compact.root`）。

### 3.3 三站 `10..5000 GeV` 全量分辨率与 CRLB 对照总表

表为 `rot_3st_fwd__post_refit_ckf1`（物理 FASER 坐标系 $F$，参考面 S1 入口 $z_{\text{ref}} \approx 0\text{ mm}$，`Good95` 选中径迹总数 $N = 32,855$，所有分辨率项均为无量纲 $p_{\text{truth}}\,\sigma(q/p)$；CRLB 列均为 `[THEORETICAL BOUND]`，其中 `L2a_G4` / `L2b_width` / `L2b_sandwich` 为逐径迹 G4 材料 CRLB 中位数，$\eta_{\text{med}} = (\text{IQR}_{68}/2)/\text{median}(\text{CRLB}_{2b\text{-width}})$，$z_{\text{CRLB}} = \text{IQR}_{68}/2\left[\frac{(q/p)_{\text{reco}}-(q/p)_{\text{truth}}}{\sigma_{2b\text{-width,G4}}}\right]$，$\kappa_{\text{KF}} = \text{median}(\sigma_{\text{KF}}/\sigma_{\text{L2a,ACTS}})$）：

| $p$ [GeV] | $N$ | `iqr68` | `core3s` | `rms` | `kf_med` | `L0_std` | `L1_3st` | `L2a_G4` | `L2b_width` | `L2b_sand` | `z_CRLB` [95% CI] | `eta_med` | `kappa_KF` | `pull_iqr` | `1 - λ` ± SE |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `10` | `1,815` | `0.01478` | `0.01476` | `0.01922` | `0.00942` | `0.01502` | `0.01125` | `0.01249` | `0.01221` | `0.01341` | `1.1259 [1.064,1.170]` | `1.2107` | `0.9916` | `1.2098` | `1.00014 ± 0.00040` |
| `15` | `2,038` | `0.01480` | `0.01541` | `0.02248` | `0.00982` | `0.01518` | `0.01132` | `0.01272` | `0.01264` | `0.01373` | `1.0748 [1.008,1.125]` | `1.1706` | `0.9909` | `1.1724` | `0.99933 ± 0.00042` |
| `25` | `2,251` | `0.01484` | `0.01524` | `0.02262` | `0.01011` | `0.01570` | `0.01155` | `0.01314` | `0.01308` | `0.01395` | `1.0620 [1.014,1.110]` | `1.1345` | `0.9924` | `1.1508` | `1.00028 ± 0.00039` |
| `40` | `2,339` | `0.01599` | `0.01592` | `0.02617` | `0.01067` | `0.01688` | `0.01210` | `0.01407` | `0.01384` | `0.01460` | `1.0530 [1.012,1.103]` | `1.1556` | `0.9909` | `1.1455` | `0.99925 ± 0.00039` |
| `60` | `2,384` | `0.01766` | `0.01731` | `0.04219` | `0.01187` | `0.01909` | `0.01314` | `0.01526` | `0.01467` | `0.01534` | `1.1134 [1.068,1.159]` | `1.2038` | `0.9912` | `1.1692` | `0.99975 ± 0.00041` |
| `100` | `2,422` | `0.02032` | `0.01937` | `0.05930` | `0.01517` | `0.02486` | `0.01603` | `0.01778` | `0.01640` | `0.01759` | `1.1014 [1.055,1.147]` | `1.2390` | `0.9921` | `1.0886` | `1.00017 ± 0.00045` |
| `150` | `2,437` | `0.02577` | `0.02518` | `0.07501` | `0.02019` | `0.03337` | `0.02054` | `0.02227` | `0.02042` | `0.02155` | `1.2004 [1.149,1.251]` | `1.2618` | `0.9909` | `1.1107` | `1.00061 ± 0.00056` |
| `300` | `2,432` | `0.04144` | `0.03979` | `0.14067` | `0.03610` | `0.06155` | `0.03621` | `0.03716` | `0.03469` | `0.03587` | `1.1883 [1.142,1.238]` | `1.1946` | `0.9909` | `1.0379` | `1.00138 ± 0.00091` |
| `500` | `2,476` | `0.06319` | `0.06360` | `0.25838` | `0.05894` | `0.10064` | `0.05848` | `0.05897` | `0.05610` | `0.05692` | `1.2149 [1.166,1.265]` | `1.1264` | `0.9907` | `1.0236` | `1.00113 ± 0.00142` |
| `1000` | `2,453` | `0.12498` | `0.12073` | `0.55045` | `0.11505` | `0.19963` | `0.11534` | `0.11535` | `0.10828` | `0.11098` | `1.2282 [1.177,1.286]` | `1.1543` | `0.9906` | `1.0539` | `1.00083 ± 0.00251` |
| `1500` | `2,428` | `0.18990` | `0.18416` | `0.58321` | `0.17093` | `0.29898` | `0.17256` | `0.17230` | `0.16033` | `0.16569` | `1.2188 [1.161,1.266]` | `1.1844` | `0.9906` | `1.0743` | `1.00113 ± 0.00402` |
| `2000` | `2,481` | `0.24946` | `0.24019` | `0.99506` | `0.22752` | `0.39842` | `0.22987` | `0.22939` | `0.21341` | `0.22073` | `1.2323 [1.188,1.268]` | `1.1689` | `0.9907` | `1.0269` | `1.00418 ± 0.00514` |
| `3500` | `2,452` | `0.42603` | `0.42688` | `1.75632` | `0.39743` | `0.69691` | `0.40195` | `0.40091` | `0.37439` | `0.38599` | `1.2053 [1.159,1.269]` | `1.1379` | `0.9906` | `1.0327` | `0.97919 ± 0.00909` |
| `5000` | `2,447` | `0.63414` | `0.59568` | `2.15164` | `0.56750` | `0.99547` | `0.57410` | `0.57254` | `0.53276` | `0.55130` | `1.2191 [1.187,1.260]` | `1.1903` | `0.9907` | `1.0685` | `1.01491 ± 0.01238` |

全部 14 个动量点上，`Good95` 逐径迹归一化 $z_{\text{CRLB}} \in [1.0530, 1.2323]$（最低 95% CI 下界 `1.008`、最高下界 `1.188`，全部严格 $> 1.00$），$\eta_{\text{med}} \in [1.1264, 1.2618]$，$\text{RMS}/\text{RMS}_{\text{CRLB}(2b\text{-width})} \in [1.054, 1.603]$；中位偏移 `|median bias| <= 0.00717`（全过 `< 0.01` 门禁）；`Good95` 效率由 `10 GeV` 的 `64.82%` 平稳上升至 `≥ 60 GeV` 的 `85.14%–88.61%`，`refit_fallback = 0`。高动量段（`>= 300 GeV`）下实测逐径迹归一化 $z_{\text{CRLB}}$ 超过 `L2b-width` 约 `+19%–23%`（对应 $\eta_{\text{med}} = 1.126\text{--}1.195$，即 `+13%–19%`）完整来源于两项可定量统计效应：（1）`93.63%` 命中为 1-strip 均匀盒分布（$\frac{\text{IQR}_{68}/2}{\text{RMS}} = \frac{0.6827}{1/\sqrt{3}} = 1.1825$，实测单 wafer `26.237/22.240 = 1.1797`）；（2）KF 硬编码等权 $\sigma = 23.094\,\mu\text{m}$ 的 Gauss–Markov 失配代价（在 KF 自身等权模型下，`p >= 1 TeV` 实测 `pull_core = 1.014–1.035` [`300–5000 GeV` 为 `1.014–1.057`]，与 `23.85/23.094 = 1.0327` 精确吻合）。

### 3.4 双物理区七步精确乘法瀑布分解（`60 GeV` 与 `2000 GeV`）

从教科书 `L0_naive_std` 到实测 `Calypso 17d5d485 (IQR68/2)` 的 7 步连续乘积在双精度下精确闭合（`60 GeV`：`|\prod f_i - \delta_{\text{emp}}/\delta_{\text{L0}}| = 1.11 \times 10^{-16}`；`2000 GeV`：`0.0`；全程保持纯 G4 材料模型一致，`L2a_ACTS / L2a_G4 = 0.7482` 于 `60 GeV`、`0.9996` 于 `2000 GeV`）：

| 步骤 | 物理环节（`[THEORETICAL BOUND]` 步骤 0–6 → 实测步骤 7） | `60 GeV` 值 | `60 GeV` 因子 | `2000 GeV` 值 | `2000 GeV` 因子 |
| :-: | --- | ---: | ---: | ---: | ---: |
| `0` | `L0 Naive (B=0.55 T, L=2.0 m, M=18 unif)` | `0.019085` | 起点 | `0.398420` | 起点 |
| `1` | `Effective B_eff L²`（`0.4740 T × 2.38² m² = 2.685 T·m²`） | `0.017508` | `×0.9173` (`-8.27%`) | `0.326585` | `×0.8197` (`-18.03%`) |
| `2` | `3-Station Clustering`（`A_18=32.32 → A_3st=16.00`，孔径 MS） | `0.019530` | `×1.1155` (`+11.55%`) | `0.230321` | `×0.7052` (`-29.48%`) |
| `3` | `Exact 3D Field & S2-MS (L2a-G4, clean_inner_18)` | `0.014620` | `×0.7486` (`-25.14%`) | `0.229196` | `×0.9951` (`-0.49%`) |
| `4` | `2-Strip Charge Sharing (L2b-width, clean_inner_18)` | `0.013316` | `×0.9108` (`-8.92%`) | `0.210932` | `×0.9203` (`-7.97%`) |
| `5` | `Misspecified-KF Sandwich (clean_inner_18)` | `0.014456` | `×1.0856` (`+8.56%`) | `0.218586` | `×1.0363` (`+3.63%`) |
| `6` | `Aperture & Overlaps (Good95 median L2b-sandwich)` | `0.015339` | `×1.0611` (`+6.11%`) | `0.220732` | `×1.0098` (`+0.98%`) |
| `7` | **`Calypso 17d5d485 (IQR68/2, Good95)`** | **`0.017661`** | **`×1.1514` (`+15.14%`)** | **`0.249460`** | **`×1.1302` (`+13.02%`)** |
| — | **总比值 $\delta_{\text{emp}} / \delta_{\text{L0}}$（`sigma_core` / `RMS`）** | `0.9254`（`0.9071` / `2.2106`） | 闭合差 `1.11e-16` | `0.6261`（`0.6029` / `2.4975`） | 闭合差 `0.0` |

### 3.5 Golden Sanity 门禁、先验消融（ACTS 非 Joseph 病态发现）与 `clean_inner_18` Voronoi 展宽定量证明

1. **Golden Sanity 门禁与精确矩阵先验闭合（`acceptance_gates`）**：
   - `sign_check_lt_0p1_um = true`；`bias_gate_lt_0p01 = true`（`max |bias| = 0.00717`）；`kappa_kf_in_0p97_1p03 = true`（`0.9906–0.9924`）。
   - **4 位有效数字解析闭合**：在 $z_{\text{S1}} - 10\text{ mm}$ 处，上游斜率与曲率存在几何强相关 $\rho(\phi_1, q/p) = -6/\sqrt{39} = -0.9608$；`KalmanFitterTool.cxx:553,347` 将 CKF 后验协方差对角线放大 `10×10 = 100` 倍、非对角线放大 `10` 倍，使曲率本征方向方差有效放大 `55.94×`，解析预测 $\kappa_{\text{KF}}^{\text{pred}} = 1/\sqrt{1 + 1/55.94} = \mathbf{0.99118}$，与全动量实测中位值 **`0.9906–0.9924`** 精确吻合。
   - **零先验收缩（`shrinkage_gate = true`）**：14 点反方差加权均值 **`1 - λ = 0.999944 ± 0.000155`**（$z = -0.36$，$\chi^2/\text{ndf} = 19.15/14$，$p = 0.1594$），全部 14 个 95% CI 均覆盖 `[0.985, 1.015]`；最大单点偏差位于 `3500 GeV`（`0.97919 ± 0.00909`，仅 `-2.29σ` 统计涨落，14 点检验 `p = 0.268`）。
   - **三项无偏 CRLB 主门禁全部 PASS**：`no_crlb_violation_z_crlb_gate = true`（`min ci_hi = 1.1027`）、`no_crlb_violation_med_eta_gate = true`（`min ci_hi = 1.1790`）、`no_crlb_violation_rms_eta_gate = true`（`min ci_hi = 1.2703`）。

2. **Prior-Inflation 消融（`prior100` / `prior10k`，`10, 100, 1000, 3500 GeV`）与 ACTS 非 Joseph 数值病态发现**：

| 阶段 / 消融臂 | $p$ [GeV] | 全部 Good95 配对 $N$ | $\Delta\sigma_{\text{emp}}^{\text{IQR}}$ (All) [%] | $\Delta\sigma_{\text{KF}}$ (All) [%] | 匹配 `n_meas=18` $N$ | $\Delta\sigma_{\text{emp}}^{\text{IQR}}$ (`nm18`) [%] | $\Delta\sigma_{\text{emp}}^{\text{core}}$ (`nm18`) [%] | 中位 $\Delta\sigma_{\text{KF}}$ (`nm18`) [%] | $\Delta(1-\lambda)$ (`nm18`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `post_refit_ckf1` `prior100` | `10` | `1,686` | `+2.18` | `+7.49` | `763` | `+3.56` | `+5.31` | `+1.28` | `-0.00047` |
| `post_refit_ckf1` `prior100` | `100` | `2,279` | `+1.52` | `+12.18` | `1,517` | `+0.99` | `+0.02` | `+1.17` | `+0.00001` |
| `post_refit_ckf1` `prior100` | `1000` | `2,299` | `+3.26` | `+11.66` | `1,592` | **`-0.11`** | **`+0.04`** | `+3.05` | `+0.00044` |
| `post_refit_ckf1` `prior100` | `3500` | `2,285` | `+1.18` | `+12.31` | `1,537` | `+1.34` | `+1.59` | `+3.17` | `+0.00350` |
| `post_refit_ckf1` `prior10k` | `10` | `1,433` | `+4.16` | `+16.95` | `625` | `+4.01` | `+0.19` | `+4.89` | `-0.00016` |
| `post_refit_ckf1` `prior10k` | `100` | `2,061` | `+16.91` | `+279.39` | `1,381` | `+12.22` | `+12.52` | `+22.30` | `-0.00048` |
| `post_refit_ckf1` `prior10k` | `1000` | `2,082` | `+18.99` | `+169.80` | `1,451` | `+12.50` | `+7.51` | `+28.69` | `+0.00047` |
| `post_refit_ckf1` `prior10k` | `3500` | `2,094` | `+20.30` | `+646.44` | `1,419` | `+18.80` | `+11.94` | `+30.33` | `+0.00914` |
| `pre_refit_ckf` `prior10k` | `1000` | `2,150` | `+39.49` | `+306.86` | `1,484` | `+39.34` | `+33.51` | `+263.59` | `-0.00106` |
| `pre_refit_ckf` `prior10k` | `3500` | `2,158` | `+34.49` | `+312.02` | `1,442` | `+36.07` | `+32.33` | `+264.56` | `+0.01356` |

- **物理机制验证（`prior_non_shrinkage_gate = true`）**：在精确相同的 18-hit 径迹集合（`1000 GeV`, $N=1,592$）上，`prior100` 令 `IQR68` 仅移 `-0.11%`（`core +0.04%`）、收缩率几乎为零偏移（`<= 0.0035`），却令 `err_qop_fit` 上冲至超出零先验 CRLB（`+3.05%` 中位、`+11.66%` 全量均值）；而在 `prior10k`（方差放大 `10^4–10^7×`）下，`err_qop_fit` 暴涨 `+22%..+265%` 且在单径迹上出现非单调发散，同时因过宽 CKF 门控造成显著径迹效率损失（`post_refit_ckf1` 上 `prior100` 下降 `4.61–5.93 pp` [`5.86%–7.11%` 相对]，`prior10k` 下降 `12.79–13.64 pp` [`14.60%–21.05%` 相对]；`pre_refit_ckf` 上 `prior10k` 下降 `7.57–10.82 pp` [`11.68%–12.35%` 相对]）。精确贝叶斯先验放大不可能令 $\sigma_{\text{KF}} > \sigma_{\text{CRLB}}$ 或呈非单调跃变——这直接证实 ACTS 非 Joseph 形式 KF/RTS smoother 与仅对角线 `SeedCovarianceScale`（破坏 $\rho = -0.961$ 相关性）在极端方差放大下发生浮点条件数退化；Stage 09 锁定的 `covPhi = 1.0e-6 rad²` 恰处于零先验收缩且数值良态的最优区。

3. **`clean_inner_18` 子组 `min_eta_clean_inner_18_ci_hi = 0.9413` 的 25-Ray Voronoi 展宽定量证明**：
   - `stage13_summary.json` 中 `no_crlb_violation_clean18_gate = false` 仅源于子组 `clean_inner_18`（$r_{\text{S1}} \le 50\text{ mm}$ 且 `n_meas == 18`，总计 $N = 9,149$，严格非重叠径迹）在低动量 `15 / 25 / 40 GeV` 处 `eta_iqr_rms = 0.849 / 0.911 / 0.898`（`ci_hi = 0.941 / 0.976 / 0.972`）。
   - **确凿根因（100% 为粗网格最近邻分母效应，零物理 CRLB 违背）**：`stage13_crlb_engine.cpp` 对逐径迹 G4 材料采用 2D 最近邻查表（`nearestRay`）映射到 25 射线 `g4_material_raytrace.json`。在 $r_F \le 50\text{ mm}$ 内的 13 条射线中，有 **7 条**直接落在极窄的 `x = 0` 模组重叠缝（5 条，总厚度 `S1_to_S3 = 0.12616 X_0`，为干净区总厚度的 **`1.77×`**；S2 段 `I7 = 0.04383 X_0`，为干净区 `I7` 的 `1.71×`）或 `|x| = 50 mm` 混合区边缘（2 条，总厚度 `0.10646 X_0` [`1.49×`]，`I7 = 0.03727 X_0` [`1.46×`]），仅 6 条代表真实非重叠区 `0.07141 X_0`（`I7 = 0.02558 X_0`）。
   - **逐事件直接核实（结合 `compact.root` 与 [crlb_grid.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/crlb_grid.json)）**：在 `15 / 25 / 40 / 60 GeV` 上，高达 **`46.8% / 46.9% / 47.6% / 50.5%`** 的严格 18-hit 干净径迹被 Voronoi 吸附到了 `0.1262` 或 `0.1065 X_0` 重材料射线（最高达 `50.9%`），将分母 `crlb_2b_width_g4_rms` 虚高 **`+14.4% / +15.0% / +14.8% / +12.8%`**！被吸附到 `0.1262 X_0` 射线的径迹中，**`89.4%–94.6%`** 实际位于 `|x_S1| > 3 mm`（远至 `20.2 mm`），且其真实实测分辨率（`15 GeV`：`iqr = 0.00934`、`rms = 0.01179`）完全匹配干净区径迹（`0.01023 / 0.01146`），而非重材料重叠界（`0.01241`）。
   - **换回真实干净非重叠 `0.07141 X_0` 下界（`crlb_grid["level2"]["3st_on_axis_non_overlap"]["L2b_width_G4_mean"]`）后的全 14 点检验**：
     - `core3s / noov_CRLB` 在 **`14/14`** 动量点全部严格 $> 1.00$（最小 `1.004` 于 `40 GeV`）；
     - `RMS / noov_CRLB` 在 **`14/14`** 动量点全部严格 $> 1.00$（最小 `1.132`）；
     - `IQR68/2 / noov_CRLB` 在 `13/14` 点位于 `1.031–1.203`，`15 GeV` 为 `0.971 [0.891, 1.076]`（95% CI 上界 `1.076 > 1.00`，**`14/14` 全部统计相容**），同时全 14 点 `eta_med` 95% CI 上界均 `>= 1.037`；在发生 Voronoi 展宽的 `10–60 GeV` 多重散射主导区，`obs_iqr / crlb_2a_acts_rms >= 1.105`（`med >= 1.169`；而在 `3500–5000 GeV` 高动量段，`obs_iqr / crlb_2a_acts` 为 `0.981–0.994` 贴近等权 `23.094 µm` 参考线，但仍严格位于非重叠 `L2b-width` 下界之上 `1.144–1.183×`）。

### 3.6 微观 18-Wafer `1.366M`-Hit SCT 集群分辨率审计与多 TeV `f_2-strip` 扫描

合并 3-st（`673,715` 总命中 / `663,259` 干净主粒子命中）与 4-st（`692,041` 总命中 / `673,403` 干净命中）共审计 **`1,365,756`（`1.366M`）** 条真实 SCT 命中；以下为 3-st 主集 `663,259` 条干净命中（`max |du-check| = 1.49 × 10^-5 µm`，0 非有限值）：

| 集群类别 | 命中数 $N$ | 占比 [%] | `IQR68/2` [µm] | `sigma_core` [µm]（$f_{\text{keep}}$） | 全样本 `RMS` [µm] | 物理说明 |
| --- | ---: | ---: | ---: | :---: | ---: | --- |
| **Inclusive（全部干净命中）** | `663,259` | `100.00` | `26.138 ± 0.023` | `22.191 ± 0.014` (`99.31%`) | `23.850 ± 0.040` | 与 KF 硬编码 `23.094 µm` 差 `+3.27%` |
| **`w = 1`（单 strip）** | `620,993` | `93.63` | `26.237 ± 0.024` | `22.240 ± 0.013` (`100.0%`) | `22.240 ± 0.013` | 二值读出近均匀盒分布（`IQR/RMS = 1.180`） |
| **`w = 2`（双 strip）** | `36,692` | `5.53` | `6.432 ± 0.208` | **`1.626 ± 0.012`** (`66.23%`) | **`21.937 ± 0.136`** | **强双峰**：66.2% 极窄边界核心 + 33.8% $\delta$ 射线/串扰重尾 |
| **`w >= 3`（多 strip）** | `5,574` | `0.84` | `100.547 ± 0.702` | `94.704 ± 0.629` (`99.66%`) | `97.025 ± 0.919` | $\delta$ 射线宽集群，在等权 KF 中方差被高权 `17.6×` |

- **18 片 Wafer 均匀性、入射角趋势与立体面独立性**：全部 18 片 wafer `sigma_core` 高度一致于 `[22.082, 22.268] µm`、`f_2-strip ∈ [5.13%, 5.91%]`；随倾斜角 `|tan θ_y|` 从 `[0, 1] mrad` 增至 `[30, 100] mrad`，`f_2-strip` 单调上升 `5.36% → 7.53%`、`sigma_core` 略降 `22.22 → 21.66 µm`。前后面立体配对（$N = 321,811$ 对）实测 Pearson **`r = +0.0061 [+0.0026, +0.0095]`**、Spearman **`ρ_s = +0.0063`**，证实前后立体噪声近似完全独立。
- **多 TeV（$p \ge 2\text{ TeV}$、`Good95 & n_meas == 18`、$N = 4,965$）四分箱 `f_2-strip` 扫描（单位 $10^{-4}\text{ GeV}^{-1}$）**：

| $f_{\text{2-strip}}$ 离散分箱（均值） | 径迹数 $N$ | 实测 `IQR68/2` [95% CI] | 实测 `core3s` | `L2a-ACTS` (med) | `L2b-sandwich` (med / RMS) | `L2b-width` (med) |
| --- | ---: | :---: | ---: | ---: | :---: | ---: |
| `k = 0` (`f_2 = 0.0000`) | `1,778` | `1.1439 [1.0982, 1.2208]` | `1.1593` | `1.1451` | `1.1032 / 1.1843` | `1.1032` |
| `k = 1` (`f_2 = 0.0556`) | `1,893` | `1.1859 [1.1230, 1.2387]` | `1.1510` | `1.1455` | `1.0875 / 1.1586` | `1.0468` |
| `k = 2` (`f_2 = 0.1111`) | `931` | `1.1424 [1.0751, 1.2167]` | `1.1338` | `1.1455` | `1.0633 / 1.1269` | `0.7863` |
| `k >= 3` (`f_2 = 0.1818`) | `363` | `1.2205 [1.0652, 1.3315]` | `1.1936` | `1.1455` | `1.0076 / 1.0680` | `0.6114` |

实测曲率分辨率随 `f_2-strip` 几乎保持平坦（`1.14–1.22 × 10^-4 GeV^-1`），紧密贴合 `L2a-ACTS` (`1.145`) 与 `L2b-sandwich` (`1.07–1.18`) 而未随理想 oracle `L2b-width` 下降至 `0.61`，直接验证了等权 KF 无法收获 `w2` 的 `1.63 µm` 边界核心且 `w2` 总体 RMS（`21.94 µm`）与 `w1`（`22.24 µm`）几乎相等。

### 3.7 四站 IFT + `18.05 X_0` Pb 墙（`15..5000 GeV`）：Pre-Refit 24-Hit CKF vs Post-Refit IFT-Stripped 18-Hit KF1

在 `S13-B2`（10 个动量点，`30,450` 源事件，参考面 IFT 入口 $z_{\text{ref}} \approx -1908\text{ mm}$）上，同时解耦了 **Pre-Refit 24-hit CKF**（保留全部 6 个 IFT 命中，$N = 22,781$）与 **Post-Refit 18-hit KF1**（$N = 22,703$）及同事件配对 3-station（$N = 22,448$）：

| $p$ [GeV] | `CKF(24h)` $N$ | `CKF` `iqr68` | `CKF` `pull` | `CKF` `κ_KF` | `CKF` `1-λ` | `KF1(18h)` `iqr68` | `KF1` `pull` | `KF1` `κ_KF` | 配对 `3-st` `iqr68` | `L2b_sand(4st-Pb)` | `4st_CKF / 3st` | `4st_KF1 / 3st` | `4st_Mrg / 3st` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `15` | `1,598` | `0.02204` | `2.4074` | `1.0264` | `0.99123` | `0.01868` | `1.8526` | `0.8559` | `0.02353` | `0.01358` | `0.8735` | `0.7733` | `0.7665` |
| `25` | `2,546` | `0.01833` | `1.9411` | `1.0209` | `0.99513` | `0.01631` | `1.5029` | `0.8680` | `0.02037` | `0.01387` | `0.8820` | `0.7980` | `0.7919` |
| `40` | `2,030` | `0.01800` | `1.8286` | `1.0177` | `0.99697` | `0.01589` | `1.3104` | `0.8777` | `0.01916` | `0.01433` | `0.9188` | `0.8334` | `0.8291` |
| `60` | `2,212` | `0.01872` | `1.8859` | `1.0179` | `0.99966` | `0.01572` | `1.2037` | `0.8875` | `0.01844` | `0.01496` | `1.0112` | `0.8538` | `0.8519` |
| `100` | `2,370` | `0.01982` | `1.8948` | `1.0149` | `0.99997` | `0.01780` | `1.1440` | `0.8857` | `0.02134` | `0.01623` | `0.9201` | `0.8348` | `0.8376` |
| `300` | `2,461` | `0.02424` | `1.5797` | `1.0145` | `1.00163` | `0.03168` | `0.9639` | `0.8340` | `0.04266` | `0.02055` | `0.5618` | `0.7428` | `0.7737` |
| `1000` | `2,491` | **`0.04196`** | `1.1289` | `1.0110` | `1.00220` | `0.07941` | `0.8397` | `0.7809` | `0.13126` | `0.03664` | **`0.3140`** | `0.6041` | `0.6777` |
| `2000` | `2,455` | **`0.07513`** | `1.0699` | `1.0133` | `1.00326` | `0.15159` | `0.8248` | `0.7711` | `0.25691` | `0.06350` | **`0.2896`** | `0.5990` | `0.6789` |
| `3500` | `2,471` | **`0.12942`** | `1.0454` | `1.0148` | `1.00248` | `0.25400` | `0.8027` | `0.7638` | `0.43106` | `0.10760` | **`0.2973`** | `0.5932` | `0.6568` |
| `5000` | `2,147` | **`0.17864`** | `1.0104` | `1.0159` | `1.00016` | `0.36590` | `0.8120` | `0.7575` | `0.64922` | `0.15250` | **`0.2709`** | `0.5585` | `0.6189` |

- **双面物理机制定位（继承自 `official/master` `9efc808c`）**：
  1. **多 TeV 段 `2.0×` 损失源**：`KalmanFitterTool::fit()`（`KalmanFitterTool.cxx:370`；另见 IFT 无偏残差工具 `getUnbiasedResidual()` `:188,277`）硬编码 `faserActsOutlierFinder.cluster_z = -1000000.` 触发 `TrackFitterFunction.cxx:5-11`（`if (z < -100) return true; // remove the whole IFT`），在 post-CKF refit 时无条件剥离全部 6 个 IFT 命中（`n_meas: 24 → 18`），仅保留来自 24-hit CKF 种子放大 `100×` 后的“幽灵先验”（`pull = 0.80–0.84`、`κ_KF = 0.76`）。保留全部 24 命中的 Pre-Refit CKF 在 `2 TeV` 达到 `0.07513`（**`4st/3st = 0.2896`**，相对 3-st 提升 `3.45×`）、`5 TeV` 达到 `0.17864`（**`4st/3st = 0.2709`**，相对 3-st 提升 `3.69×`），与真实 `18.05 X_0` Pb 屏蔽理论比值（`0.287 / 0.277`）误差仅 `1–2%`！
  2. **低动量（`15–100 GeV`）反向表现根因**：在 `15–60 GeV`，剥离 IFT 的 `KF1`（`1.87% / 1.57%`）反而优于 24-hit `CKF`（`2.20% / 1.87%`，`pull = 2.41 → 1.89`）。根因在于 ACTS 材料图将 `100 mm`（`18.05 X_0`）Veto 铅墙压缩到了 IFT 末层 `vol=2, lay=6`（approach 表面 **`z_F = -1820.11 mm`**，`binUtility` 变换 **`-1822.11 mm`**，距 IFT 中心仅 `38.0–40.0 mm`），而非 Geant4 真实中心 **`z_F = -1694.65 mm`**（距 IFT `165.5 mm`），使散射杠杆臂短了 **`4.13–4.35×`**，导致 24-hit CKF 严重低估铅墙引入的 IFT 横向位移方差（叠加约 `~117 MeV` Pb 能损偏差，使 `15 GeV` 处 `1 - λ = 0.99123`）。因此，在单独重构铅墙被动材料面之前，**当前 MR 保持 `official/master` 的 refit IFT 剥离策略完全正确**。

### 3.8 Prong A 既有全探测器交叉验证、`~5×` 旋转增益、$\mu^+/\mu^-$ 对称性与 $A' \to e^+e^-$ 对比

1. **Prong A `S11-B4` 局部 G4 真值对照（`6,000` 源事件，`N_good95 = 3,625`，发射面 $z_F = -3990\text{ mm}$ 上游穿越 `~258 X_0`）**：
   - 使用上游产生动量 $p_{\text{prod}}$ 时，因上游能损（`15 GeV` 中位 `-22.15%` → `1000 GeV` `-1.59%`），表观分辨率展宽至 `0.3087 → 0.1474` 且表观 `1 - λ_prod = 1.2875 → 1.0273`；切换至局部 S1 入口真实 G4 动量 $p_{\text{G4}}(\text{S1})$ 后，全 6 点回归 `iqr68 = 0.02101 (15), 0.02010 (30), 0.02257 (60), 0.02949 (150), 0.05547 (400), 0.13711 (1000 GeV)` 且 `1 - λ_S1 = 0.9990–1.0027`，与 Prong B 干净空气隙曲线完全一致。
2. **Prong A `S11-B1/B2`（`100116/100117` $\mu^\pm$ $N = 47,002$）与 Stage 12 Merge 核对**：
   - `100116/100117` 在 `p_prod` 下呈现同样的上游能损展宽（`1 - λ = 1.3738 [10-15 GeV] → 1.0305 [500-1000 GeV]`），在 `p_disc,st1` 下迅速收拢至 `1.1363 → 1.0079`。
   - Stage 12 `100116` PHYS `merge`（`3-st` $N = 26,073$ vs `4-st` $N = 25,579$）实测 `4st/3st`：`0.808 (<20)`、`0.894 (20-50)`、`0.933 (50-100)`、`0.862 (100-300)`、**`0.608 (>300 GeV)`**（`100117` 为 `0.594`），精确印证 Prong B Post-Refit IFT-stripped `4st/3st = 0.559–0.604` 的物理成因。
3. **Rotated Default ON vs `--no-geometryRotation` 配对增益（高动量 `~5×`）**：
   - Prong B 3-station 配对（$N = 32,611$）：`Rot/Unrot` 由 `0.8826` (`10 GeV`) → `0.5252` (`60 GeV`) → `0.3300` (`100 GeV`) 骤降至 **`0.1796–0.2109`**（`300–5000 GeV`，即 **`4.7–5.6×`** 曲率分辨率提升）；Prong A `100116/100117` 配对（$N = 22,872 / 23,699$）在 `500–1000 GeV` 同步实测 `0.2040 / 0.2438`。
   - Prong B 4-station `KF1` 配对（$N = 22,098$）：`Rot/Unrot` 在 `300–5000 GeV` 为 `0.5490–0.6729`。
   - 3-station 内部算法闭合（$N = 32,855$）：`KF1 / Pre-Refit CKF` 在全部 14 点位于 `0.9906–1.0215`（`>= 100 GeV` 为 `0.9950–1.0022`），`Merge / Fwd` 位于 `0.9708–1.0023`。
4. **$\mu^+$ vs $\mu^-$ 电荷对称性与 $A' \to e^+e^-$ 电子轫致辐射对比**：
   - 3-station 全部 14 点上 $\mu^+$（$N = 16,409$）与 $\mu^-$（$N = 16,446$）分辨率比 $\sigma(\mu^+)/\sigma(\mu^-) \in [0.902, 1.089]$，全程与 `1.00` 统计相容；总电荷误判计数高度对称：**$\mu^+$ `124` 例 vs $\mu^-$ `120` 例**（`<= 60 GeV` 双方均 `0` 误判，`1 TeV` `0.73%` vs `0.33%`，`2 TeV` `0.89%` vs `0.64%`，`5 TeV` `5.43%` vs `5.28%`）。
   - Dark Photon $A' \to e^+e^-$（Prong A `110051` $N = 23,388$、`110033` $N = 11,540$，相对 `p_disc,st1`）：`15–100 GeV` 为 `2.5%–4.6%`（约 `~2×` $\mu$ 子 CRLB），`500–1000 GeV` 达 `17.4% / 14.2%`，`1–3 TeV` 达 `33.1% / 29.4%`，直观展示电子轫致辐射非高斯展宽与贴近 CRLB 的 $\mu$ 子径迹的本质物理差异。

### 3.9 验收图集（全部 6 张 `faser-mpl-style` 英文图与完整产物索引）

- **完整统一汇报 PDF（6 页）**：[stage13_gluckstern_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/stage13_gluckstern_report.pdf)（同 [stage13_all_figures.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/stage13_all_figures.pdf)）
- **图表索引与 Artist 回读核对**：[figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/figures_index.json)（`faser_mpl_style_active = true`，`4,800` 个绘图数据点回读校验最大相对差 **`1.70 × 10^-16`**，`reconciliation_passed_lt_1e6 = true`；6 张图全分辨率逐张目视核对 **`6/6 [VISUAL PASS]`**）
- **分箱数据与分析汇总 JSON**：[figures/bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/bin_counts.json)、[analysis/bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/bin_counts.json)、[stage13_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/stage13_summary.json)、[crlb_grid.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/crlb_grid.json)、[prong_a_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/prong_a_summary.json)

![Flagship 3-Station Curvature Resolution vs Gluckstern and Billoir/GBL CRLB](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/fig01_resolution_vs_gluckstern_crlb.png)

![Two-Regime Multiplicative Waterfall Decomposition at 60 GeV and 2000 GeV](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/fig02_two_regime_waterfall.png)

![Golden Sanity 4-Metric Proof, Prior-Inflation Ablation and Selection Stratification](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/fig03_golden_sanity_and_prior_ablation.png)

![Microscopic 18-Wafer SCT Cluster Resolution, Stereo Independence and f_2strip Scaling](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/fig04_microscopic_sct_hit_resolution.png)

![3-Station vs 4-Station IFT Pb-Screened Resolution and Crossover](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/fig05_four_station_ift_pb_screening.png)

![Physics Panorama: Charge Symmetry, Rotation Parity, Modes and Muon vs Electron Contrast](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/fig06_panorama_charge_rotation_species.png)

---

## 四、阶段性结论

### 4.1 已验证事实

1. **零物理 CRLB 违背，对 `feat/georotation-tracking-mr`（`17d5d485`）零阻塞**：在全部 14 个 3-station 动量点（`10..5000 GeV`，`N=32,855`）上，逐径迹归一化 $z_{\text{CRLB}} \in [1.053, 1.232]$、$\eta_{\text{med}} \in [1.126, 1.262]$、$\text{RMS}/\text{RMS}_{\text{CRLB}} \in [1.054, 1.603]$ 全部严格高于精确 Billoir/GBL 下界；`clean_inner_18` 低动量表观 `< 1.0` 已定量证明 100% 为 25-ray Voronoi 最近邻将 `46.8%–50.9%` 干净径迹误吸附至 `0.126/0.106 X_0` 重叠射线所致，对照真实干净区 `0.0714 X_0` 下界全部 `14/14` 满足 CRLB。
2. **三站优于教科书公式约 `1.7×` 完全源自真实物理几何与局域散射**：精确 7 步乘法瀑布闭合至 `< 10^-15`，证实 `2000 GeV` 处的 `0.626×`（`0.2495` vs `0.3984`）由有效磁场杠杆臂（`×0.820`）与三站聚集几何（`×0.705`）主导，而实测略高于 `L2b-sandwich` 的 `×1.13–1.15` 由 1-strip 盒分布分位数形态与 Molière 单散射尾共同解释。
3. **零三站贝叶斯先验收缩与 4 位精度协方差闭合**：加权均值 `1 - λ = 0.999944 ± 0.000155`（$p = 0.1594$），$\kappa_{\text{KF}} = 0.9906\text{--}0.9924$ 与解析矩阵预测 `0.99118` 吻合至 4 位有效数字；`prior100`/`prior10k` 消融在固定 18-hit 径迹上证实放大协方差引发的是 ACTS 非 Joseph 滤波/平滑器条件数退化而非先验收缩解除。
4. **旋转默认开启带来 `~5×` 高动量分辨增益且正负电荷高度对称**：`300–5000 GeV` 3-station `Rot/Unrot = 0.180–0.211`，`μ+` 与 `μ-` 分辨率一致且误判计数对称（`124` vs `120`）。
5. **四站追踪发现双面物理机制（均继承自 `official/master`）**：`TrackFitterFunction.cxx:5-11` 在 post-CKF refit 时无条件剔除全部 6 个 IFT 命中，使 `1–5 TeV` 4-station 分辨率相对 24-hit Pre-Refit CKF（`4st/3st = 0.271–0.314`，与 `18.05 X_0` Pb 下界误差 `1–2%`）恶化 **`2.0×`**；但同时因 ACTS 材料图将 Pb 墙压缩至 `vol=2, lay=6`（approach `-1820.11 mm` / `binUtility` `-1822.11 mm`）使杠杆臂短 `4.13–4.35×`，在 `15–100 GeV` 下 24-hit CKF 反而出现 `pull = 2.41` 与分辨率劣于 18-hit KF1 的现象。
6. **微观 SCT 命中结构查明**：`w1 (93.63%)` 呈 `22.24 µm` 均匀盒分布、`w2 (5.53%)` 呈 `1.63 µm` 核心（`66.2%`）+ `21.94 µm` RMS 的强双峰分布、`w3+ (0.84%)` 为 `97.02 µm` $\delta$ 射线宽簇，前后立体噪声独立（`r = +0.0061`）。

### 4.2 后续独立优化建议与假设

以下均为基于实测发现的**后续独立性能优化假设**，均需在独立分支与全新留出样本上另行验证，不纳入当前 `feat/georotation-tracking-mr`：

1. **假设 H1（四站高动量 `2.0×` 增益与低动量拉回）**：将 `18.05 X_0` Veto Pb 墙从 `vol=2, lay=6`（`-1820.11 / -1822.11 mm`）拆分至真实 `z_F = -1694.65 mm` 被动材料面后，预期可在低动量将 24-hit CKF `pull` 由 `2.41` 压回 `~1.0` 并消除低动量退化，使取消强制 IFT 剥离后在全能区安全获得多 TeV `2.0×` 改善（当前为未实现假设，需完整 3D 材料图重造与 Run-3 对齐协方差联合验收）。
2. **假设 H2（按集群宽度加权测量方差）**：将 `w >= 3` $\delta$ 射线集群方差从 `23.1 µm` 放宽至 `~95 µm` 预期可消除约 `14%` 径迹上的 `17.6×` 过度加权、抑制非高斯重尾与高能电荷翻转；对双峰 `w = 2` 需保留完整混合方差 `~21.9 µm` 或采用鲁棒 Huber/双分量权重以避免 `33.8%` 宽尾拉偏（未在 Calypso 中实现测试）。
3. **假设 H3（全矩阵一致缩放改善数值条件数）**：将 `KalmanFitterTool::getParametersFromTrack` 的仅对角线 `SeedCovarianceScale` 改为完整 $5\times 5$ 协方差统一缩放，预期可保持 $|\rho| < 1$ 物理相关性并大幅拓宽 ACTS 非 Joseph 平滑器的稳定区间（未在 Calypso 中实现测试）。

---

## 五、下一步计划

1. **当前合并 MR（`feat/georotation-tracking-mr`，`17d5d485`）直接放行**：无需因 Stage 13 增改任何 Calypso 代码，本报告与 6 页英文图集作为 MR 审阅的独立第一性原理物理背书。
2. **Future MR-A（全保真四站 IFT 追踪）**：（1）在 ACTS 几何/材料图中拆分 `z_F = -1694.65 mm` 独立 Veto Pb 被动材料面并重新通过原生 decoder 查表验证；（2）将 `KalmanFitterTool::fit()`（`KalmanFitterTool.cxx:370`）/ `TrackFitterFunction.cxx:5-11` 的硬编码 `cluster_z = -1000000.` 替换为显式 Gaudi 属性 `StripIFTInRefit`（保留 `getUnbiasedResidual()` `:188,277` 的 IFT 无偏残差剥离语义）与可配置 IFT 对齐误差项，验收标准为 `15–100 GeV` `pull ≈ 1.0` 且无效率/分辨率退化，同时 `1–5 TeV` 解锁完整 `~2.0×` 4-station 分辨率提升。
3. **Future MR-B（集群宽度感知 SCT 测量协方差）**：在 `KalmanFitterTool` / `CKF2` 接入按集群宽度标定的 $\sigma_{\text{meas}}(w)$（重点降权 `w >= 3` 至 `~95 µm`，审慎处理双峰 `w = 2`），在独立 MC24 $\mu^\pm$、$A' \to e^+e^-$、Overlay 与 Real Data 上检验高动量尾部、电荷误判率与 pull 校准。
4. **Future MR-C（Refit 协方差数值条件数护栏）**：在 `KalmanFitterTool::getParametersFromTrack` 实现完整 $5\times 5$ 矩阵一致缩放并记录 `initialVarianceInflation` 安全上限，在极端低/高动量与多径迹事件上回归验证零回归、零 `SmoothFailed` 增长。
