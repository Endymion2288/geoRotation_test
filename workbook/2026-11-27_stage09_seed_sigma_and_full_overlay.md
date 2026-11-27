# 阶段 09 报告：旋转坐标系种子角不确定度（`sigma_phi`, `sigma_theta`）第一性原理测量、参数锁定与全量 635 万双径迹 Overlay 重验

- **日期**：2026-11-27
- **状态**：Phase 1–5 全部计算、分析、26 页统一英文图集与全部独立门禁（Gates 1–5）均已 **PASS（0 缺陷）**。
- **核心软件、Commit 与补丁**：
  - **Stage 09 Tuned GeoRotation (`stage09_tuned`)**：`/eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1`，分支 `fix/latest-seed-momentum-for-sazhang`，本地 Commit **`d0143aff8c181ed580536886b2636e392b833dca`**（父提交 `218813c2bcfc656fb8c395a167affcc033250867`，工作树洁净，无 `git push`）；全量洁净重建安装目录 `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/calypso_run`（Athena `24.0.41`，`x86_64-el9-gcc13-opt`，`[Calypso-22.0.49] [fix/d0143aff]`）
  - **可复用补丁**：[stage09_ckf2_rotated_seed_sigmas.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage09_ckf2_rotated_seed_sigmas.patch)（修改 [CKF2Config.py](file:///eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1/Tracking/Acts/FaserActsKalmanFilter/python/CKF2Config.py#L49-L74) `+10/-2` 行：旋转默认分支锁定 `sigma_phi_rotated = 1.0e-4 rad` [`covPhi = 1.0e-6 rad²`]、维持 `sigma_theta = 2.9e-4 rad` [`covTheta = 8.41e-6 rad²`]，`legacySwappedCovLoc=True` 逐比特保留 `sigma_phi_legacy = 3.3e-2 rad` [`covPhi = 0.1089 rad²`]）
  - **对照版本（与 Phase 5 四路严格逐事件配对）**：
    - `Baseline-May30`（`/eos/experiment/faser/data0/overlay/<dataset>/OverlaidNTPs_bug/`）：`54a9026b`（Pawan June 9 原始报告未旋转基线）
    - `Baseline-Jul8`（`/eos/experiment/faser/data0/overlay/<dataset>/OverlaidNTPs/`）：`54a9026b/811b81b8`（3-station 口径未旋转**主基线**）
    - `Stage08-PreFix`（`/eos/home-x/xcheng/FASER/geoRotation_test_results/stage08_overlay_2track/run_20261125_v1/shards/`）：`218813c2`（未修 `covPhi = 0.1089 rad²` 的旋转版，用于 Phase 1–3 扫描基准与 Phase 5 直接对照）
  - **旋转材料图与 Conditions**：[material-maps-alma9-rotated-rowmajor.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_master_sync_v1/material/material-maps-alma9-rotated-rowmajor.json)，`TI12MC04`（`FASERNU-04`），`OFLCOND-FASER-05`（Data `TRACKER-ALIGN-05` / MC `TRACKER-ALIGN-02`）
- **仓库脚本、分析器与测试**：
  - Phase 1–2 种子残差管线：[seed_truth_extract.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/configs/seed_truth_extract.py)、[seed_truth_reduce.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/seed_truth_reduce.cpp)、[seed_truth_worker.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/seed_truth_worker.sh)、[submit_seed_study.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_seed_study.py)、[seed_residual_analyze.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/seed_residual_analyze.cpp)、[seed_distribution_stats.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/seed_distribution_stats.py)、[seed_geometry.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/seed_geometry.py)
  - Phase 3 扫描与可视化：[mc_sigma_scan_track.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/configs/mc_sigma_scan_track.py)、[mc_sigma_scan_reduce.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/mc_sigma_scan_reduce.cpp)、[mc_sigma_scan_worker.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/mc_sigma_scan_worker.sh)、[submit_sigma_scan.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_sigma_scan.py)、[phase3_overlay_scan_eval.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/phase3_overlay_scan_eval.cpp)、[phase3_sigma_scan_analyze.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/phase3_sigma_scan_analyze.py)、[seed_sigma_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/seed_sigma_figures.py)
  - Phase 5 全量重跑与四路分析：[overlay_reco_ntuple.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/configs/overlay_reco_ntuple.py)、[overlay_acts_to_faser.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/overlay_acts_to_faser.cpp)、[overlay_worker.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/overlay_worker.sh)、[overlay_signal_worker.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/overlay_signal_worker.sh)、[submit_overlay_2track.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_overlay_2track.py)、[build_stage09_analysis.sh](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/build_stage09_analysis.sh)、[overlay_stage09_analyze.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/overlay_stage09_analyze.cpp)、[overlay_signal_110038.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/overlay_signal_110038.cpp)、[overlay_stage09_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/overlay_stage09_figures.py)
  - 单元测试：[test_seed_sigma_stats.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_seed_sigma_stats.py)、[test_seed_sigma_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_seed_sigma_figures.py)、[test_overlay_stage09_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/tests/test_overlay_stage09_figures.py)
- **EOS 结果与 HTCondor 提交目录**：
  - 阶段根目录：`/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/`（含 `phase1_seeds/`、`phase2_analysis/`、`phase3_scan_v1/`、`phase3_scan_v1_ov/`、`phase3_analysis/`、`phase3_figures/`、`build_logs/`、`calypso_run/`、`run_20261127_stage09_v1/`）
  - HTCondor 提交目录：`~/condor/geoRotation_test/stage09_{phase1_seeds,phase3_scan_v1,phase3_scan_v1_ov,overlay_2track_run_20261127_stage09_v1}/`（全部 `.sub` 文件 $< 1\text{ KB}$，零残留 xAOD）
- **独立审计门禁状态**：
  - Phase 1 Gate 1（200-evt 比特闭合 + `3,413` 粒子 St.1 L0 `FaserSiHit` 弦长检验）：**PASS**
  - Phase 2 Gate 2（`94/94` 完整度 + PyROOT `RDataFrame` 独立复核 0 直方图差 + SciPy 拟合校验）：**PASS**
  - Phase 3 Gate 3A（`5,964` MC 断言 + `5,717` standalone `uproot` 8 路 overlay 整数校验 + 决策审计 + Suite I 6 图目视）：**PASS**（[stage09_gate3a_audit.md](file:///afs/cern.ch/user/x/xcheng/.gemini/antigravity-cli/brain/fceb3021-6c75-44da-839f-45e5071e4efd/scratch/stage09_gate3a_audit.md)）
  - Phase 4 Gate 4（洁净重编 `d0143aff`、`4/4` CTest、`flake8_atlas`、零覆盖默认协方差审计、200-evt 单步/两步及跨编译比特闭合）：**PASS**（[stage09_gate4_audit.md](file:///afs/cern.ch/user/x/xcheng/.gemini/antigravity-cli/brain/fceb3021-6c75-44da-839f-45e5071e4efd/scratch/stage09_gate4_audit.md)）
  - Phase 5 Gate 5（`323/323` overlay + `10/10` `110038` `TFile::Open` 0 zombies / 0 残留 xAOD、`2,950` JSON 断言、PyROOT `RDataFrame` `16.11M` 原始条目 `144/144` 整数零误差、`008749` 4-way `uproot` McNemar/5×5 迁移 `725/725` 整数零误差、`110038` 3-way 原始 ROOT `255/255` 整数零误差、`26/26` 全图目视与 `figure_index.json` 零偏差、`9/9` 阶段 09 单元测试 OK）：**PASS（0 缺陷）**（[stage09_gate5_audit.md](file:///afs/cern.ch/user/x/xcheng/.gemini/antigravity-cli/brain/fceb3021-6c75-44da-839f-45e5071e4efd/scratch/stage09_gate5_audit.md)、[gate5a_audit.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/gate5_audit/gate5a_audit.json)、[signal_110038_audit.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/gate5_audit/signal_110038_audit.json)）

---

## 阶段目标

Stage 08 在 `218813c2`（`fix/latest-seed-momentum-for-sazhang`）中定位了 `CKF2Config.py` 旋转种子 `sigma_phi = 3.3e-2 rad`（未旋转 $1/\sin\theta_F$ 极点奇异遗留值，`covPhi = 0.1089 rad²`）导致的 $|\Delta Y_0| \approx 16\text{ mm}$ 效率深坑，并在 36 文件对上以对称假设 `sigma_phi = sigma_theta = 2.9e-4 rad` 证明深坑可被完全消除。然而，FASER SCT 模块在精密弯曲方向 $y_F$（$\sigma_y \approx 17$–$20\,\mu\text{m}$）与 $40\text{ mrad}$ 立体角方向 $x_F$（$\sigma_x \approx 580$–$800\,\mu\text{m}$）间存在 **35–50 倍固有各向异性**，设置 `sigma_phi == sigma_theta` 并非先验最优。Stage 09 的目标是在真实 Calypso 中完成从第一性原理到全量生产验证的闭环：

1. **大统计实测旋转系种子残差分布与非高斯性检验（Phase 1–2）**：在 9 类 MC24 样本（580,000 事件，涵盖高/中/低动量 $\mu^\pm$、$A'\to e^+e^-$ 与 $K_S\to\pi^+\pi^-$）上实测 `CircleFitTrackSeedTool` 在旋转 ACTS 种子平面 $(x_A, y_A, z_A) = (z_F, y_F, -x_F)$ 上的 5 维残差（$\Delta\phi_A, \Delta\theta_A, \Delta\text{loc}_0, \Delta\text{loc}_1, \Delta(q/p)$），严格检验高斯性 vs 重尾非高斯性（Student-$t$ $\nu$、超额峰度 $\kappa_4$、2-GMM、Q-Q 与 $R_{3\sigma}/R_{5\sigma}$），并与解析动量标度、电荷符号依赖和双界约束（尾部覆盖下界 vs St.1 Kalman 稳定性上界）闭合。
2. **多基准物理扫描与最优 `(sigma_phi_final, sigma_theta_final)` 参数锁定（Phase 3）**：在 7 个物理锚定工作点上跨单径迹 $\mu^\pm$（`100047+48`, `100116+17`）、$A'\to e^+e^-$（`110038`, `110051`）与 8 路对角双径迹 overlay（`470,667` 配对事件）系统压测，解析 `sigma_phi` 权衡机制并锁定唯一零退化帕累托最优参数对。
3. **洁净修改 Calypso 重编验证与全量 635 万双径迹 Overlay 重验（Phase 4–5）**：将锁定参数提交至 `fix/latest-seed-momentum-for-sazhang`、全量洁净重建并通过 Gate 4 闭合后，在**零运行时协方差覆写**下全量重跑 `323` overlay 文件（`6,354,483` 事件）与 `10` `110038` 文件（`20,000` 事件），完成 4 版本逐事件配对分析与 26 页统一英文图集验收。

---

## 工作内容

### 1. Phase 1–2：旋转坐标系种子-真值提取、Bug 规避与非高斯统计框架

- **旋转系物理映射（`FaserActs::makeTargetPlaneSurface(targetZPosition, rotated=true)`）**：在旋转 ACTS 系 $\mathbf{v}_A = (z_F, y_F, -x_F)$ 中，前向径迹方向 $\hat{\mathbf{d}}_A = (1, t_y, -t_x)/\sqrt{1+t_x^2+t_y^2}$ 满足 $\sin\theta_A \approx 1$（彻底无极点奇异），其中：
  - `eBoundLoc0` $= +y_F$（精密弯曲位置），`eBoundLoc1` $= +x_F$（粗立体角位置）；
  - **`eBoundPhi`** $= \arctan(t_y) \approx t_y$（**精密竖直弯曲斜率**，来自 3 站圆拟合 `fakeFit` + `localTangentAtZ`）；
  - **`eBoundTheta`** $= \arccos(-t_x/\sqrt{1+t_x^2+t_y^2}) \approx \frac{\pi}{2} + t_x$（**粗水平立体斜率**，来自 3 站直线拟合 `linearFit(pointsZX)`）。
- **无重编提取与两类关键物理陷阱消除**：
  1. [seed_truth_extract.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/configs/seed_truth_extract.py) 调用未修改的 `218813c2` 运行环境启用 `CKF2Cfg(maskedLayers=[0..5], noDiagnostics=False, seedWriter=True, StatesWriter=False, SummaryWriter=False)`（零 xAOD 落盘），因 `CircleFitTrackSeedTool::run()` 在 CKF 使用 `covPhi` 之前即完成种子参数计算，所提种子参数 100% 无偏。
  2. **严格规避 `RootSeedWriteTool.cxx:896-911` 的 `t_p`/`t_pT` 未清空缺陷**：[seed_truth_reduce.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/seed_truth_reduce.cpp) 禁用所有无关分支（绝不读取 `t_p`/`t_pT`，写入 provenance 标签 `t_p_branch_read=false`），统一以 `1/|t_QoverP|` 及按 `majorityParticleId == truth_barcode` 关联的 `truth_p` 计算真值动量。
  3. **按物理真值类别严格分组**：**Class A（真空衰变 $A'\to e^+e^-$：`110033`, `110038`, `110051`）**主真值取外推真值 `ext_*`（`t_loc0/1/phi/theta/QoverP`），并与 St.1 局部反推真值 `st1_*` 交叉标定；**Class B（穿过上游 $\sim 1.1\text{ m}$ W + $15\text{ cm}$ Pb 的 $\mu^\pm$ 与 $K_S$：`210010`, `100047`, `100048`, `100116`, `100117`, `100130`）**主真值取局部 St.1 旋转 `FaserSiHit` 方向反推至 `targetZPosition`（规避上游靶散射污染），并经 Gate 1 独立 3,413 粒子 St.1 Layer-0 前传感器弦长校验确认 6 传感器平均仅引入 `1.4 MeV/p`（正交贡献 $<5\%$）与 `1.0 MeV/p` St.1 边缘磁场弯曲。
- **统计与建模**：16 线程 C++17 OpenMP 归约器 [seed_residual_analyze.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/seed_residual_analyze.cpp) 与 [seed_distribution_stats.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/seed_distribution_stats.py) 对 6 样本组 × 5 拓扑切片（`pure_3st`, `high_purity_3st`, `impure_3st`, `2st`, `all_matched`）× 5 参数 × 8 动量分箱 × 正负电荷 × 中心/边缘材料区计算非参数分位数、偏度/超额峰度、Anderson-Darling/KS 检验、单高斯/Student-$t$/2-GMM 似然与 BIC 比较，以及双界覆盖率表（`initial_variance_inflation = [100, 100, 100, 100, 1000]` $\implies \sigma_{\text{eff}} = 10\,\sigma$）。

### 2. Phase 3：7 点参数扫描管线与 8 路配对对角 Overlay 压测

- 在未修改的 `218813c2` 环境上通过 `CKF2Cfg(..., seedToolKwargs={"covPhi": 100*sp*sp, "covTheta": 100*st*st})` 扫描 7 个由 Phase 2 物理尺度锚定的工作点：`pt1_core3` (`30/290 μrad`)、`pt2_conv5` (`50/290`)、`pt3_aniso10` (`100/290`)、`pt4_aniso15` (`150/290`)、`pt5_sym29` (`290/290`)、`pt0_ref` (`33000/290`) 与正交 $\sigma_\theta$ 敏感度点 `pt6_th45` (`150/450`)。
- **MC24 扫描**：[mc_sigma_scan_track.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/configs/mc_sigma_scan_track.py) + [mc_sigma_scan_reduce.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/mc_sigma_scan_reduce.cpp) 覆盖 `100047/48`、`100116/17`、`110051`、`110038`（各 20,000 事件/点，共 946 个规范微片，经用户决策跳过 8 个超时 50-evt `110038` 微片，实载 `938/946` 并单列 `19,900` 与 `19,450` 共同事件交集校验）。
- **8 路配对对角 Overlay**：复用 Stage 08 的 `pt0_ref` 与 `pt5_sym29` 并新增 5 点 × 18 对角文件（`90/90` 作业全成），由 16 线程 C++ [phase3_overlay_scan_eval.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/phase3_overlay_scan_eval.cpp) 在 `18.77 s` 内对全部 `470,667` 事件（`008749_diag` `130,204` + `10004X_diag` `340,463`）完成 8 路逐事件配对归约（`og_identity_verified == true`）。

### 3. Phase 4–5：洁净修改 Calypso、全量重建、零覆写 323+10 生产重跑与四路分析

- **Phase 4 洁净重编与闭合**：在 `/eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1`（`fix/latest-seed-momentum-for-sazhang`）应用 [stage09_ckf2_rotated_seed_sigmas.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage09_ckf2_rotated_seed_sigmas.patch) 并本地提交为 `d0143aff8c181ed580536886b2636e392b833dca`；于 `lxplus905.cern.ch`（28 核）在 `/tmp/xcheng_calypso_stage09_build` 使用 Athena `24.0.41` + `ATLAS_PACKAGE_FILTER_FILE` 并行 24 核全量编译安装至 `stage09_seed_sigma/calypso_run`（总耗时 `2,271 s`：configure `101 s`、build `1,506 s`、install `566 s`、CTest `19 s`、组件验收 `79 s`），随后彻底清理 `/tmp` 构建目录。
- **Gate 4 独立验收**：`flake8_atlas` 0 错误、`4/4` CTest PASS（`GeoGetIds`、`GeoVisitVolumes`、`FaserActsGeometryBoundary`、`CandidateIsolatedSmoothing`）、6 个 `.so` 动态库全部源自 `calypso_run/lib/`、零覆写默认 `covPhi = 1.0e-6` / `covTheta = 8.41e-6`、`legacySwappedCovLoc=True` 保持 `covPhi = 0.1089`；200 事件（`008749` 100 + `10004X` 100）上单步零 xAOD vs 标准两步 **`48/48` 分支 `float32` 逐比特一致（`0.0`）**，且新编译默认 `d0143aff` 与 Phase 3 `pt3_aniso10`（`218813c2 + --seed-cov-phi 1e-6`）**`48/48` 分支 `float64` 逐比特一致（`0.0`）**，证明 236-package 重编零意外 C++ 漂移。
- **Phase 5 全量零覆写重跑与 4 版本分析**：[submit_overlay_2track.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_overlay_2track.py) 指向 `calypso_run`（`seed_cov_phi = null, seed_cov_theta = null`，纯测编译默认值）在 `bigbird20.cern.ch` 提交 `323` overlay（Cluster `1587829`）与 `10` `110038`（Cluster `1587830`）。`323/323` overlay 一次全部通过（`6,354,483` 事件，`12,315,894` 重建径迹，`0` 坐标越界，`0` 残留 xAOD）；16 线程 C++17 [overlay_stage09_analyze.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/overlay_stage09_analyze.cpp) 在 `66.52 s` 内扫描全部 `322 × 4` 个 ROOT 文件（`25,358,396` 条目），硬校验 `6,339,599/6,339,599` `og_Track` 身份 0 失败。

关键复现与验证命令：

```bash
cd /eos/home-x/xcheng/FASER/geoRotation_test
# Phase 1-3: 种子残差提取、统计建模、7点扫描汇总与 Suite I 6页报告
python3 scripts/submit_seed_study.py --run-id phase1_seeds --submit
python3 analysis/seed_distribution_stats.py --input .../phase1_seeds/shards --out-dir .../phase2_analysis
python3 analysis/phase3_sigma_scan_analyze.py --threads 16
python3 analysis/seed_sigma_figures.py --selected-point pt3_aniso10 \
    --phase2 .../phase2_analysis/seed_residuals_summary.json \
    --phase3 .../phase3_analysis/phase3_scan_summary.json --out-dir .../phase3_figures

# Phase 5: 全量零覆写提交与 4-version 16线程分析
python3 scripts/submit_overlay_2track.py \
    --run-id run_20261127_stage09_v1 \
    --out-root /eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1 \
    --submit-dir ~/condor/geoRotation_test/stage09_overlay_2track_run_20261127_stage09_v1 \
    --calypso-source /eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1 \
    --calypso-run /eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/calypso_run \
    --calypso-commit d0143aff8c181ed580536886b2636e392b833dca \
    --include-signal-110038 --signal-flavour workday --exclude-schedd bigbird21.cern.ch --submit
bash analysis/build_stage09_analysis.sh
/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/bin/overlay_stage09_analyze --threads 16 \
    --stage08-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/stage08_overlay_2track/run_20261125_v1/shards \
    --stage09-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/shards \
    --out-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/analysis
python3 -m unittest tests/test_seed_sigma_stats.py tests/test_seed_sigma_figures.py tests/test_overlay_stage09_figures.py -v
```

---

## 详细数据

### 1. HTCondor Schedd 选择与各阶段执行资源汇总

全部批量作业均在提交前实时查询普通两位 EL9 `bigbirdNN` schedd 负载（排除拒绝 EOS 路径的 `bigbird21.cern.ch`），按 `TotalRunningJobs + TotalIdleJobs` 最小原则选中 `bigbird20.cern.ch`（Phase 1 提交时 `636 / 10,055`；Phase 5 提交时刻 `2026-11-27 11:59 UTC` 为 **`4 running / 2 idle = 6 / 10,055`**，次优为 `bigbird13` `4,835`、`bigbird16` `9,705`）。

| 阶段 / 任务批次 | Schedd & Cluster ID | Shards (完成/规范) | 事件总数 | Wall 中位数 / 最大值 | RSS 中位数 / 最大值 | EOS 紧凑产物 | 提交文件 |
| --- | --- | --- | ---: | --- | --- | --- | --- |
| Phase 1 种子残差提取（9 MC24） | `bigbird20` / `1587798` | `94 / 94` | `580,000` | `241 s` / `1,529 s` | `1,086.7 MB` / `1,485.9 MB` | `61.50 MiB` (`94` ROOT) | `894 B` |
| Phase 3 MC24 7 点扫描 | `bigbird20` / `1587799, 1587801, 1587808` | `938 / 946`（跳 8 个超时 `110038` 微片） | `839,600` (`110038`: `19,950`/`19,900`) | — | — | `938` 紧凑 JSON | `899 B` |
| Phase 3 对角 Overlay 5 新点 | `bigbird20` / `1587800` | `90 / 90`（+Stage08 2 臂 = 8 路） | `470,667` / 臂 | — | — | `90` `*_nt.root` | `932 B` |
| **Phase 5 全量 Overlay (`d0143aff`, 零覆写)** | **`bigbird20` / `1587829`** | **`323 / 323`**（0 失败） | **`6,354,483`** | **`135 s` / `900 s`**（p90 `308 s`，全批 `~23 min`） | **`1,053.2 MB` / `1,724.4 MB`** | **`7.136 GB`**（`12,315,894` 径迹，0 越界） | **`929 B`** |
| **Phase 5 信号 `110038` (`d0143aff`, 零覆写)** | **`bigbird20` / `1587830`** | **`10 / 10`**（0 失败） | **`20,000`** | **`7,024 s` / `7,828 s`**（`reco`: `4,960–5,830 s`） | **`1,260.9 MB` / `1,330.9 MB`** | **`113.89 MB`**（`10` `*_phys.root`, `42,785` 径迹，0 xAOD） | **`965 B`** |

### 2. Phase 1–2：旋转系种子残差分布、非高斯性检验与物理标度闭合

数据来源：[seed_residuals_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase2_analysis/seed_residuals_summary.json)（`94/94` shards、`580,000` 事件、`486,726` 种子、`399,459` 真值匹配、`280,817` `pure_3st`、`0` 非有限残差；坐标系 `rotated_ACTS`，参考面 `makeTargetPlaneSurface(targetZPosition, true)`，单位 `μrad` / `mm` / `GeV⁻¹`）。

- **真值参考闭合**：Class A 高动量非辐射 $e^\pm$（`110038+110051`, `p > 500 GeV`, `|p_seed/p_true - 1| < 0.25`, `N = 23,351`）上 `ext - st1` 差值达到亚 4 $\mu$rad / 亚微米闭合：$\Delta\phi_A$ `med = -0.014 μrad, IQR68 = 3.464 μrad`；$\Delta\theta_A$ `med = +0.017 μrad, IQR68 = 3.758 μrad`；$\Delta\text{loc}_0$ `IQR68 = 0.395 μm`；$\Delta\text{loc}_1$ `IQR68 = 0.277 μm`。而在 Class B `100047+48`（`N = 149,761`）上，上游 W+Pb 多重散射将 `ext` 残差放大 **13.2 倍**（$\Delta\phi_A$ `IQR68`: `st1 = 29.16 μrad` vs `ext = 383.6 μrad`），验证了 Class B 采用局部 St.1 真值的必要性。

#### 表 2A — 旋转系角残差 $\Delta\phi_A$ 与 $\Delta\theta_A$ 的显著非高斯性对比（`pure_3st` 与 `2st`）

| 样本组与切片 | 参数 | 有效种子数 $N$ | `IQR68` [$\mu$rad] | $\sigma_{\text{core}}$ [$\mu$rad] | `Q95` [$\mu$rad] | `Q99` [$\mu$rad] | `Q99.5` [$\mu$rad] | 超额峰度 $\kappa_4$ (`Q99.5`) | $R_{3\sigma}$ | $R_{5\sigma}$ | Student-$t$ $\nu$ | $\Delta\text{BIC}_t$ vs Gauss | 2-GMM $(w, \sigma_1, \sigma_2)$ [$\mu$rad] |
| --- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| **`100047+48` ($\mu^\pm$, 5 mrad) `pure_3st`** | **`dphi`** | `149,765` | **29.16** | 25.81 | **86.53** | **227.7** | 327.3 | **+10.90** | **22.0** | **46,715** | **2.27** | **-66,931** | `(0.939, 28.5, 268)` |
| `100047+48` `pure_3st` | `dtheta` | `149,765` | **297.6** | 294.9 | **595.1** | 809.3 | 899.3 | **-0.11** | 2.1 | 291 | **19.18** | -998 | `(0.994, 299, 930)` |
| **`100116+17` ($\mu^\pm$, 2D FLUKA) `pure_3st`** | **`dphi`** | `55,032` | **97.06** | 78.3 | **306.0** | **588.5** | 762.5 | **+4.82** | **31.6** | **50,903** | **2.22** | **-30,389** | `(0.857, 85.8, 391)` |
| `100116+17` `pure_3st` | `dtheta` | `55,032` | **304.9** | 300.0 | **608.3** | 840.1 | 943.3 | **-0.07** | 2.5 | 1,268 | **12.88** | -1,713 | `(0.995, 305, 1269)` |
| **`110038` ($A'$ 100 MeV) `pure_3st`** | **`dphi`** | `24,481` | **35.84** | 31.2 | **122.0** | **598.9** | **1,029** | **+43.08** | **25.2** | **70,680** | **1.71** | **-72,820** | `(0.945, 35.7, 915)` |
| `110038` `pure_3st` | `dtheta` | `24,481` | **295.9** | 285.0 | **626.1** | 888.5 | 1,027 | **+0.24** | 4.3 | 570 | **9.07** | — | `(—, 254, 424)` |
| **`110033+51` ($A'$ 10 MeV) `pure_3st`** | **`dphi`** | `50,243` | **54.49** | 34.8 | **415.7** | **1,612** | **2,479** | **+36.24** | **66.8** | **206,530** | **1.03** | **-144,105** | `(0.846, 46.3, 993)` |
| `110033+51` `pure_3st` | `dtheta` | `50,243` | **311.7** | 302.0 | **662.3** | 946.9 | 1,081 | **+0.26** | 4.6 | 2,291 | **7.94** | — | `(—, 297, 586)` |
| **`100130` ($K_S \to \pi^+\pi^-$) `pure_3st`** | **`dphi`** | `1,133` | **179.6** | — | **689.2** | **1,386** | 1,930 | **+8.13** | **53.3** | **112,385** | **1.49** | -806 | `(0.746, 122, 645)` |
| `100130` `pure_3st` | `dtheta` | `1,133` | **302.5** | — | **646.4** | 912.1 | 1,008 | **+0.17** | 4.6 | 1,540 | **10.00** | -21 | `(0.912, 292, 562)` |
| **`100047+48` `2st`（2 站种子）** | **`dphi`** | `13,807` | **492.8** | 329 | 94,720 | 419,700 | 525,300 | +35.92 | 69.1 | 272,879 | **1.65** | — | `(—, 354, 3300)` |
| **`100116+17` `2st`（2 站种子）** | **`dphi`** | `3,780` | **1,051** | 374 | 9,004 | 154,400 | 291,800 | +106.51 | 114.1 | 406,537 | **0.95** | — | `(—, 349, 3240)` |

- **动量标度、电荷符号偏移与 5 参数约定闭包**：
  1. **正交动量标度 $\sigma_{\text{IQR68}}(p) = \sqrt{a^2 + (b/p)^2}$**：在 `100047+48` 上，**$\Delta\phi_A$ 拟合得 $a_\phi = 22.22 \pm 0.08\,\mu\text{rad}$、$b_\phi = 6.61 \pm 0.05\text{ MeV}$**（`>2 TeV` `22.3 μrad` $\to$ `50–100 GeV` `90.0 μrad` $\to$ `20–50 GeV` `196.5 μrad` $\to$ `<20 GeV` `535.1 μrad`），与解析碰撞项 $24\,\mu\text{rad}$ 吻合至 7%；**$\Delta\theta_A$ 拟合得 $a_\theta = 296.9 \pm 0.9\,\mu\text{rad}$、$b_\theta = 2.72 \pm 0.43\text{ MeV}$**（全动量区间平坦于 `296–303 μrad`）。由此 $\sigma(\theta_A)/\sigma(\phi_A)$ 在 `>2 TeV` 高达 **13.3×**、在 `50–100 GeV` 为 **3.3×**、而在 `<20 GeV` 反转为 **0.65×**。
  2. **常磁场圆拟合电荷符号偏移**：$\text{med}(\Delta\phi_A | q, p) = c_0 + q\,c_1/p$ 在 `100047+48` 测得 **$c_1 = +5.18 \pm 0.03\text{ MeV}$**（`100116+17` 为 $+5.25 \pm 0.02\text{ MeV}$，Class A 真空 `110038` 为 $+2.76\text{ MeV}$），正负电荷对称相反偏移，直接解释了固定中低动量分箱内的轻度双峰（$\kappa_4 \approx -0.65$）与全谱汇总后的强尖峰重尾（$\kappa_4 = +10.9, \nu = 2.27$）。
  3. **边缘高材料区（$2.1\% \to 21.5\%\,X_0$）**：在 `110038` 与 `110033+51` 中，外缘区（$\max(|x|,|y|) \ge 60\text{ mm}$）的 $\Delta\phi_A$ `Q95`/`Q99` 比中心区宽 **30–37%**（`110038 Q95: 110 → 143 μrad`；`110033+51 Q99: 1,358 → 1,861 μrad`）。
  4. **5 参数现行约定核对（`100047+48` `pure_3st`）**：现行 `CKF2Config.py` 中 `sigma_loc0/IQR68 = 1.76×`、`sigma_loc1/IQR68 = 1.77×`、`sigma_theta/IQR68 = 0.974×`、`sigma_qop/IQR68 = 0.56×`（膨胀 $1000\times$），唯独旧 `sigma_phi = 3.3e-2 rad` 为实测 `IQR68 = 29.16 μrad` 的 **`1,132×`** 极端异常值。

#### 表 2B — 双界约束表：有效先验覆盖率（$\sigma_{\phi,\text{eff}} = 10\,\sigma_\phi$）与 St.1 Kalman 稳定性

| 候选点 | $\sigma_\phi$ [$\mu$rad] | $\sigma_{\phi,\text{eff}}$ [mrad] | `covPhi` [rad²] | St.1 P0 $K_\phi$ [rad/mm] | 最大 $5\sigma$ 角踢 [mrad] | St.2 ($1.19\text{ m}$) $5\sigma_y$ [mm] | `100047+48` `20-50` (`1σ/3σ`) | `100047+48` `<20` (`1σ/3σ`) | `100047+48` `2st` (`1σ/3σ`) | `100116+17` `3st` (`1σ/3σ`) | `110038` `3st` (`1σ/3σ`) | `110033+51` `3st` (`1σ/3σ`) | `100130` `3st` (`1σ/3σ`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `pt1_core3` | 30 | 0.30 | `9.00e-8` | `2.58e-5` | 0.025 | 2.02 | 90.4 / 99.9 | **22.9 / 91.4** | **52.0 / 80.4** | 94.8 / 99.7 | 97.9 / 99.4 | **92.9 / 97.9** | **82.4 / 97.0** |
| `pt2_conv5` | 50 | 0.50 | `2.50e-7` | `7.16e-5` | 0.068 | 3.12 | 99.0 / 99.9 | **62.6 / 96.9** | **68.8 / 84.0** | 98.4 / 99.9 | 98.7 / 99.7 | 95.9 / 98.9 | 91.0 / 99.1 |
| **`pt3_aniso10`** | **100** | **1.00** | **`1.00e-6`** | **`2.86e-4`** | **0.272** | **6.03** | **99.9 / 100.0** | **93.6 / 98.5** | **81.5 / 86.3** | **99.8 / 100.0** | **99.5 / 99.9** | **98.2 / 99.6** | **97.6 / 100.0** |
| `pt4_aniso15` | 150 | 1.50 | `2.25e-6` | `6.41e-4` | 0.611 | 8.98 | 99.9 / 100.0 | 96.9 / 99.5 | 84.0 / 87.1 | 99.9 / 100.0 | 99.7 / 99.9 | 98.9 / 99.8 | 99.1 / 100.0 |
| `pt5_sym29` | 290 | 2.90 | `8.41e-6` | `2.35e-3` | 2.262 | 17.28 | 100.0 / 100.0 | 98.2 / 99.8 | 86.2 / 88.5 | 100.0 / 100.0 | 99.9 / 100.0 | 99.6 / 99.9 | 100.0 / 100.0 |
| `pt0_ref` | 33,000 | 330.0 | `1.09e-1` | **`9.49e-2`** | **1,647** ($>\frac{\pi}{2}$) | 1,964 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |

### 3. Phase 3：7 点多基准压测、权衡物理机理与 `pt3_aniso10` 参数锁定

数据来源：[phase3_scan_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_analysis/phase3_scan_summary.json)（MC `938/946` 微片，`100047/48/100116/17/110051` 各全量 `20,000` 事件，`110038` 为 `19,950` [`pt0..pt5`] / `19,900` [`pt6_th45`]，跳过 8 个超时 50-evt 微片 `f03_s01_m07` × 7 及 `pt6_th45 f01_s03_m03`；对角 overlay 8 路严格配对 `470,667` 事件）。完整决策备忘见 [stage09_phase3_decision.md](file:///afs/cern.ch/user/x/xcheng/.gemini/antigravity-cli/brain/fceb3021-6c75-44da-839f-45e5071e4efd/scratch/stage09_phase3_decision.md)。

#### 表 3A — Phase 3 MC24 7 点对比（单径迹 $\mu^\pm$ 与 $A'\to e^+e^-$）

| 工作点 ($\sigma_\phi / \sigma_\theta$ [$\mu$rad]) | `100047+48` (`40k`) FidEff / `<20` / QMisID / `pull_qop` | `100116+17` (`40k`) FidEff / `<20` / HTail / QMisID / $\chi^2/\text{ndf}$ | `110051` (`20k`) FidEff / `c2R_OS` / `50-100` / `100-300` HT / QMisID | `110038` (`19,950`; `pt6: 19,900`) FidEff / `c2R_OS` / `50-100` / `100-300` HT / QMisID |
| --- | :---: | :---: | :---: | :---: |
| `pt1_core3` (`30 / 290`) | 79.946% / 43.85% / 1.170% / 1.388 | 79.080% / 61.78% / 0.540% / 0.0371% / 0.7022 | 69.975% / 62.837% / **62.59%** / **12.89%** / 11.518% | 69.972% / 61.605% / **58.97%** / **13.48%** / 12.201% |
| `pt2_conv5` (`50 / 290`) | 79.949% / 44.39% / 1.158% / 1.373 | 79.097% / 61.89% / 0.524% / 0.0370% / 0.6987 | 69.983% / 62.587% / 63.19% / 11.98% / 11.864% | 69.965% / 61.292% / 59.80% / 12.35% / 12.643% |
| **`pt3_aniso10` (`100 / 290`, 锁定)** | **79.934% / 43.85% / 1.151% / 1.367** | **79.097% / 61.78% / 0.524% / 0.0370% / 0.6964** | **69.817% / 62.232% / 63.36% / 11.73% / 11.968%** | **69.661% / 60.968% / 60.07% / 11.95% / 12.970%** |
| `pt4_aniso15` (`150 / 290`) | 79.919% / 43.85% / 1.155% / 1.366 | 79.084% / 61.78% / 0.524% / 0.0370% / 0.6957 | 69.794% / 62.258% / 63.28% / 11.38% / 12.029% | 69.656% / 60.853% / 60.53% / 11.55% / 13.078% |
| `pt5_sym29` (`290 / 290`) | 79.895% / 43.85% / 1.170% / 1.365 | 79.051% / 61.67% / 0.524% / 0.0371% / 0.6953 | 69.871% / 62.222% / 63.02% / 11.04% / 12.128% | 69.743% / 60.785% / 60.35% / 11.16% / 13.083% |
| `pt0_ref` (`33000 / 290`) | 79.558% / 43.32% / 1.160% / 1.364 | 78.791% / 61.56% / 0.526% / 0.0372% / 0.6947 | 69.581% / 61.680% / 62.76% / 10.92% / 12.222% | 69.465% / 60.321% / 59.98% / 11.58% / 13.133% |
| `pt6_th45` (`150 / 450`) | 79.907% / 43.85% / 1.163% / 1.365 | 79.076% / 61.89% / 0.524% / 0.0371% / 0.6953 | **69.437%** / **62.029%** / 63.19% / 11.43% / 11.725% | **69.221%** / **60.598%** / 60.41% / 11.59% / 12.602% |

- **`110038` 共同事件交集校验**：在精确共享 `19,900` 事件（排除 `f03_s01_m07` 与 `f01_s03_m03`，同分母 `n_fid_total = 40,095`, `n_events_fid2 = 19,103`）上，`pt6_th45 - pt4_aniso15` 为 `ΔFidEff = -0.446 pp`、`Δgood2 = -0.445 pp`、`Δc2R_OS = -0.272 pp`；在严格 7 点共同 `19,450` 事件交集（另排除 `pt1_core3` 未拆分的 `f01_s03`）上，`c2R_OS` 排序完全一致（`pt1 61.658% > pt2 61.332% > pt3 61.000% > pt4 60.876% > pt5 60.785% > pt6 60.608% > pt0 60.309%`）。

#### 表 3B — Phase 3 8 路对角 Overlay（`470,667` 配对事件，`c2R` [%] 与相对 `pt5_sym29` 配对差值 [pp]）

| 试验臂 | `008749_diag` 全局 (`130,204`) | `008749_diag` 深坑 (`18,716`) | `008749_diag` **`small_dY0`** (`8,004`) | `008749_diag` `y=0.25mm` | `008749_diag` `small_dR1` | `10004X_diag` 全局 (`340,463`) | `10004X_diag` **`small_dY0`** (`21,011`) | `10004X_diag` `y=0.25mm` | `10004X_diag` `small_dR1` | 合并 **`small_dY0`** (`ΔSym29`) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `baseline_jul8` | 91.262 (-2.78) | 91.574 (-2.73) | 86.507 (-5.15) | 80.76% | 88.870% | 92.845 (-0.47) | 87.649 (-2.55) | 81.26% | 88.101% | 87.334 (-3.26) |
| `pt0_ref` | 89.214 (-4.83) | 69.652 (-24.65) | 90.242 (-1.41) | 91.14% | 86.851% | 89.257 (-4.05) | 89.310 (-0.89) | 89.04% | 84.220% | 89.567 (-1.03) |
| `pt1_core3` | 94.158 (+0.11±0.02) | 94.417 (+0.11±0.04) | **91.029 (-0.62±0.21)** | **88.63%** | 93.829% | 93.349 (+0.04±0.01) | **89.791 (-0.40±0.14)** | **88.20%** | 89.953% | **90.133 (-0.47±0.11)** |
| `pt2_conv5` | 94.150 (+0.11±0.02) | 94.427 (+0.12±0.04) | **91.229 (-0.42±0.18)** | **89.17%** | 93.368% | 93.343 (+0.03±0.01) | **89.953 (-0.24±0.11)** | **88.91%** | 89.539% | **90.305 (-0.29±0.09)** |
| **`pt3_aniso10`** | **94.147 (+0.10±0.01)** | **94.358 (+0.05±0.03)** | **91.704 (+0.05±0.12)** | **90.65%** | **93.195%** | **93.330 (+0.02±0.01)** | **90.086 (-0.11±0.07)** | **89.40%** | **89.756%** | **90.532 (-0.07±0.06)** |
| `pt4_aniso15` | 94.102 (+0.06±0.01) | 94.342 (+0.04±0.02) | 91.692 (+0.04±0.09) | 90.80% | 93.080% | 93.319 (+0.01±0.01) | 90.172 (-0.02±0.05) | 89.77% | 89.578% | 90.591 (-0.01±0.05) |
| `pt5_sym29` | 94.045 (0.00) | 94.304 (0.00) | 91.654 (0.00) | 90.90% | 93.195% | 93.311 (0.00) | 90.196 (0.00) | 89.76% | 89.618% | 90.598 (0.00) |
| `pt6_th45` | **94.016 (-0.03±0.02)** | **94.256 (-0.05±0.04)** | **91.454 (-0.20±0.18)** | 90.65% | **92.907%** | **93.223 (-0.09±0.01)** | **89.891 (-0.31±0.11)** | 89.47% | **89.322%** | **90.322 (-0.28±0.09)** |

- **`sigma_phi` 权衡物理机制与参数锁定依据**：
  1. **为何过紧的 `pt1_core3`（`30 μrad`）/ `pt2_conv5`（`50 μrad`）损伤 `small_dY0`（$|\Delta Y_0| < 2\text{ mm}$）**：在超近距 $|\Delta Y_0| < 1\text{ mm}$（$\lesssim 12$ strips）区间，两条径迹在 St.1 的 cluster 易合并并导致其中一条缺少 St.1 segment，必须依赖 **2 站种子**（Phase 2 实测 `IQR68 = 493–1,051 μrad`）回溯重建。当 $\sigma_\phi$ 缩至 `30–50 μrad`（$\sigma_{\phi,\text{eff}} = 0.30\text{--}0.50\text{ mrad}$）时，2 站种子 $1\sigma_{\text{eff}}$ 覆盖率由 `81.5%` 断崖跌至 `68.8%` / `52.0%`，`small_dY0` 中缺 St.1 段的 `lt1` 损失数（`lt1_total - ckf_all3gb - gb`）随之激增（Data: `263 → 297 → 314`；MC: `493 → 564 → 633`），直接制造 `|ΔY0|=0.25 mm` 处的效率悬崖（Data `90.65% → 89.17% → 88.63%`）及合并 `small_dY0` 上 `-3.1σ` / `-4.0σ` 的显著退化。
  2. **为何过紧的 `pt1/pt2` 虽抬高高动量 $A'$ `c2R_OS` 却损伤中动量与低动量**：$A'$ `c2R_OS` 增益（`+0.64`/`+0.32 pp`）主要来自 $p > 300\text{ GeV}$（占 `85%`）区间更窄的 St.1$\to$St.2 竖直寻迹窗压低异号交叉抢点与硬韧致辐射符号翻转（单 $\mu$ `100116+17` 错号率跨 `pt1..pt5` 恒为 `0.0370%`）；但在 `50–100 GeV`，`pt1` 已损失 `-1.10/-0.77 pp` 效率，且在 `100–300 GeV` 将 `half_tail` 推高 `+1.53/+1.16 pp`（`pt2` 亦达 `+0.40/+0.25 pp`），同时 `<20 GeV` 单 $\mu$ $1\sigma_{\text{eff}}$ 覆盖率由 `93.6%` 骤降至 `62.6%` / `22.9%`。
  3. **为何 `sigma_theta = 2.9e-4 rad` 确认为全局最优**：Phase 2 实测 `dtheta` 近似高斯且平坦于 `296–305 μrad`，`2.9e-4 rad` 的 $1\sigma_{\text{eff}}$ 已覆盖 `99.97–100.00%`；放宽至 `4.5e-4`（`pt6_th45`）令全部 12/12 Data/MC overlay 区域退化（多出 `+517` 例 CKF 损失），并使 `110051` 与 `110038`（精确 `19,900` 交集）效率分别下跌 `-0.357 pp` 与 `-0.446 pp`（其表面更低的 `HTail`/`QMisID` 为失去 150–300 条硬辐射径迹导致的幸存者选择偏置）。
  4. **锁定 `pt3_aniso10`（`sigma_phi = 1.0e-4 rad`, `sigma_theta = 2.9e-4 rad`）**：该点锚定真实 $\mu$ 谱 `100116+17` `IQR68 = 97.1 μrad`（`1.03×`）、`100047+48` `Q95 = 86.5 μrad` 及 $e^\pm$ 2-GMM 宽尾 $\sigma_2 \approx 0.92\text{--}0.99\text{ mrad} \approx \sigma_{\phi,\text{eff}}$，保留 `2.90×` 物理各向异性，低于 St.1 失稳上限 `19×`（$K_\phi = 2.86\times 10^{-4}\text{ rad/mm}$，最大 $5\sigma$ 踢角 `0.27 mrad`），并在 Phase 3 上**零退化全面胜出**（Data 6/6 区域 $\ge$ `pt5_sym29` [全局 `+7.8σ`，`small_dY0` 居全 8 臂第一 `91.704%`]、Data 6/6 & MC 5/6 胜过 `pt4_aniso15`、`100047+48` 错号率最低 `1.151%`、`100116+17` 效率并列最高 `79.097%`）。

### 4. Phase 5：全量 322 文件对（`6,339,599` 匹配事件）4 版本双径迹 Overlay 重验

数据来源：[overlay_stage09_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/analysis/overlay_stage09_summary.json)（`25,358,396` 条目四路逐事件锁步扫描，`og_identity_checks_passed = 6,339,599`, `failed = 0`；全部 `323` 分片均证实 `calypso_commit = d0143aff...`、`seed_cov_phi = null`、运行时默认 `covPhi = 1.0e-6`, `covTheta = 8.41e-6`；坐标系 **FASER**，位置 **mm**，主指标 `eff_pawan_c2R`）。

#### 表 4A — 全量 6,339,599 事件 4 版本总览与 5 关键相空间区域（`stage09_tuned` 在全部 25/25 单元格全面领先所有 3 个历史版本！）

| 数据集（匹配事件数 $N$） | 版本 | 全局 `c2R` (%) | 深坑 `\|ΔY0\| [12.5,18.5]` (%) | 小间距 `ΔR1 < 5 mm` (%) | 高原 `ΔR1 [30,70]` (%) | 大水平 `\|ΔX0\| [70,100]` (%) | 全局 `lt0` (%) | 全局 `ge2` (%) |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`All3Data`** (`3,487,558`) | `Baseline-May30` | 92.547 | 92.166 | 90.300 | 93.155 | 90.608 | 0.0000 | 92.977 |
| | `Baseline-Jul8` | 92.388 | 92.020 | 90.250 | 92.965 | 90.524 | 0.1151 | 92.805 |
| | `Stage08-PreFix` (`218813c2`) | 92.848 | 80.232 | 88.458 | 93.148 | 91.662 | 0.4165 | 93.094 |
| | **`Stage09-Tuned` (`d0143aff`)** | **94.641** | **94.462** | **93.615** | **95.511** | **92.440** | **0.0412** | **94.891** |
| **`10004X` MC** (`2,852,041`) | `Baseline-May30` | 93.330 | 93.214 | 88.976 | 94.109 | 90.875 | 0.0015 | 93.578 |
| | `Baseline-Jul8` | 93.303 | 93.184 | 89.071 | 94.074 | 90.861 | 1.6089 | 93.541 |
| | `Stage08-PreFix` (`218813c2`) | 91.951 | 81.460 | 85.558 | 92.541 | 90.262 | 2.1157 | 92.130 |
| | **`Stage09-Tuned` (`d0143aff`)** | **93.695** | **93.404** | **91.080** | **94.533** | **91.122** | **1.5889** | **93.872** |
| `008749` (`1,171,836`) | `Jul8` → `Stage08` → **`Stage09`** | 92.054 → 92.505 → **94.350** | 91.691 → 80.143 → **94.301** | 90.086 → 88.307 → **93.772** | 92.610 → 92.833 → **95.260** | 90.311 → 91.375 → **92.169** | **0.0377** | **94.589** |
| `010698` (`1,143,938`) | `Jul8` → `Stage08` → **`Stage09`** | 92.701 → 93.219 → **94.954** | 92.348 → 80.292 → **94.692** | 89.955 → 88.581 → **93.628** | 93.257 → 93.501 → **95.791** | 90.774 → 92.013 → **92.745** | **0.0433** | **95.215** |
| `Pos_008749-Neg_010698` (`1,171,784`) | `Jul8` → `Stage08` → **`Stage09`** | 92.416 → 92.829 → **94.628** | 92.033 → 80.261 → **94.402** | 90.711 → 88.484 → **93.445** | 93.034 → 93.120 → **95.489** | 90.498 → 91.611 → **92.418** | **0.0427** | **94.875** |

- 辅助单文件 `010698/PosBin2_NegBin3`（仅旋转版存在，无基线对应）：`14,035 / 14,884 = 94.296%`（相对 `Stage08` 的 `93.389%` 提升 `+0.907 pp`）。

#### 表 4B — 精确逐事件配对 McNemar 差值（`c2R`, 单位 pp）与多重数迁移

| 配对差值 | 数据集 | 全局 (`g / l`) | 深坑 `[12.5,18.5]` (`g / l`) | 小间距 `ΔR1 < 5` (`g / l`) | 高原 `[30,70]` (`g / l`) | 大水平 `[70,100]` (`g / l`) |
| --- | --- | :---: | :---: | :---: | :---: | :---: |
| **`Stage09 − Baseline-Jul8`** | **`All3Data`** | **`+2.254 ± 0.009`** (`89,558 / 10,958`) | **`+2.442 ± 0.035`** (`7,641 / 1,122`) | **`+3.365 ± 0.239`** (`610 / 210`) | **`+2.547 ± 0.015`** (`36,816 / 3,682`) | **`+1.916 ± 0.023`** (`11,147 / 1,756`) |
| | **`10004X` MC** | **`+0.392 ± 0.006`** (`19,285 / 8,107`) | **`+0.220 ± 0.021`** (`1,304 / 823`) | **`+2.009 ± 0.247`** (`445 / 234`) | **`+0.459 ± 0.009`** (`7,694 / 2,719`) | **`+0.261 ± 0.014`** (`2,069 / 1,042`) |
| **`Stage09 − Stage08-PreFix`** | **`All3Data`** | **`+1.793 ± 0.007`** (`63,758 / 1,222`) | **`+14.231 ± 0.068`** (`38,029 / 37`) | **`+5.157 ± 0.221`** (`668 / 55`) | **`+2.363 ± 0.014`** (`31,285 / 542`) | **`+0.778 ± 0.013`** (`3,943 / 128`) |
| | **`10004X` MC** | **`+1.744 ± 0.008`** (`51,092 / 1,347`) | **`+11.945 ± 0.069`** (`26,168 / 36`) | **`+5.522 ± 0.244`** (`634 / 54`) | **`+1.992 ± 0.014`** (`22,251 / 657`) | **`+0.860 ± 0.015`** (`3,482 / 99`) |
| `Stage09 − Baseline-May30` | `All3Data` / `10004X` | `+2.094 ± 0.009` / `+0.365 ± 0.006` | `+2.296` / `+0.190` | `+3.315` / `+2.104` | `+2.356` / `+0.424` | `+1.832` / `+0.247` |

- **深坑彻底平齐与超近距全线创高（`abs_dY0_zoom`）**：
  - **原深坑极小 bin**：`All3Data` $|\Delta Y_0| = 15.25\text{ mm}$ (`n=22,046`) 由 `Stage08` `71.01%` 跃升至 **`94.33%`**（**`+23.32 pp`** vs `Stage08`，`+2.46 pp` vs `Jul8`）；`10004X` $|\Delta Y_0| = 15.75\text{ mm}$ (`n=18,195`) 由 `66.24%` 跃升至 **`93.70%`**（**`+27.46 pp`** vs `Stage08`，`+0.24 pp` vs `Jul8`）。深坑区内 `Stage09 − Stage08` 的 5×5 多重数迁移近乎纯单向恢复：`All3Data` `0→2 = 10,451`、`1→2 = 27,647` 而 `2→1 = 36`、**`2→0 = 0`**（得失比 **1,028 : 1**）；`10004X` `0→2 = 12,732`、`1→2 = 13,444` 而 `2→1 = 36`、**`2→0 = 0`**（得失比 **727 : 1**）。
  - **超近距 `|ΔY0| = 0.25 mm`**：`All3Data`（`n=23,172`）达 **`89.99%`**（`+7.91 pp` vs `Jul8`, `+0.15 pp` vs `Stage08`）；`10004X`（`n=19,230`）达 **`89.46%`**（`+6.57 pp` vs `Jul8`, `+0.50 pp` vs `Stage08`），在 634 万事件上验证了 `pt3_aniso10` 既保护 2 站种子又提升超近距双径迹分离。

#### 表 4C — 全量 634 万事件逐阶段损失漏斗（`Stage09-Tuned` vs `Stage08-PreFix` vs `Baseline-Jul8`, 占分母 %）

| 样本 / 区域 | 版本 | `pass_c2R` | `c2R` 失败 | `lt>=3` | `lt==0` | `miss_seg` 总 (St1/St2/St3/多站) | `GhostBusters` | `all3gb → ckf_lost` |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `All3Data` 高原 `[30,70]` (`1,301,156`) | `Jul8` / `Stage08` / **`Stage09`** | 92.965 / 93.148 / **95.511** | 0.274 / 0.094 / **0.100** | 0.070 / 0.071 / **0.068** | 0.106 / 0.490 / **0.034** | 3.985 / 3.934 / **3.996** (0.10/1.48/2.14/0.27) | 0.042 / 0.041 / **0.038** | 2.469 / 2.194 / **0.220**（**↓11.2×**） |
| `All3Data` 深坑 `[12.5,18.5]` (`266,971`) | `Jul8` / `Stage08` / **`Stage09`** | 92.020 / 80.232 / **94.462** | 0.264 / 0.123 / **0.149** | 0.007 / 0.001 / **0.002** | 0.117 / 4.473 / **0.045**（**↓100×**） | 4.920 / 4.635 / **5.080** | 0.014 / 0.020 / **0.010** | 2.643 / 10.488 / **0.232**（**↓45×**） |
| `All3Data` 小间距 `ΔR1 < 5` (`11,887`) | `Jul8` / `Stage08` / **`Stage09`** | 90.250 / 88.458 / **93.615** | 0.454 / 0.067 / **0.059** | 4.408 / 2.751 / **2.818** | 0.126 / 1.775 / **0.101** | 1.312 / 1.296 / **1.346** | 0.042 / 0.025 / **0.025** | 3.373 / 5.578 / **1.969** |
| `All3Data` 大 `\|ΔX0\| [70,100]` (`490,258`) | `Jul8` / `Stage08` / **`Stage09`** | 90.524 / 91.662 / **92.440** | 0.385 / 0.282 / **0.294** | 0.017 / 0.020 / **0.018** | 0.125 / 0.092 / **0.050** | 6.958 / 6.948 / **6.933** | 0.031 / 0.046 / **0.037** | 1.900 / 0.915 / **0.175**（**↓10.8×**） |
| `10004X` 高原 `[30,70]` (`1,084,164`) | `Jul8` / `Stage08` / **`Stage09`** | 94.074 / 92.541 / **94.533** | 0.079 / 0.033 / **0.033** | 0.112 / 0.113 / **0.110** | 1.620 / 2.251 / **1.602** | 3.504 / 3.434 / **3.522** (0.12/1.52/1.69/0.19) | 0.042 / 0.042 / **0.041** | 0.489 / 1.561 / **0.132**（**↓3.7×**） |
| `10004X` 深坑 `[12.5,18.5]` (`218,777`) | `Jul8` / `Stage08` / **`Stage09`** | 93.184 / 81.460 / **93.404** | 0.062 / 0.041 / **0.044** | 0.013 / 0.004 / **0.005** | 1.627 / 7.934 / **1.609** | 4.554 / 4.313 / **4.753** | 0.005 / 0.021 / **0.016** | 0.548 / 6.195 / **0.150**（**↓41×**） |
| `10004X` 小间距 `ΔR1 < 5` (`10,504`) | `Jul8` / `Stage08` / **`Stage09`** | 89.071 / 85.558 / **91.080** | 0.181 / 0.086 / **0.076** | 6.093 / 4.227 / **4.160** | 1.447 / 3.646 / **1.495** | 1.285 / 1.314 / **1.419** | 0.029 / 0.019 / **0.010** | 1.828 / 5.093 / **1.704** |
| `10004X` 大 `\|ΔX0\| [70,100]` (`393,193`) | `Jul8` / `Stage08` / **`Stage09`** | 90.861 / 90.262 / **91.122** | 0.084 / 0.088 / **0.088** | 0.023 / 0.027 / **0.028** | 1.595 / 1.690 / **1.579** | 7.018 / 6.969 / **6.988** | 0.041 / 0.060 / **0.051** | 0.319 / 0.872 / **0.096**（**↓3.3×**） |

- **其余物理诊断闭合（核心效率、动量残差与 40-bin `Pz0` 重加权）**：
  1. **核心区横向分层**：在 `Stage09-Tuned` 下，$\max(|x_0|) \in [0, 33]\text{ mm}$ 核心区效率升至 **`97.806%`**（`All3Data`, `1,228,498` evts）与 **`97.010%`**（`10004X`, `1,040,356` evts），而外缘 `[33, 66]` / `[66, 95] mm` 仍受上游 St.2/3 `miss_seg` 支配（`93.31%` / `93.03%` Data；`92.23%` / `91.81%` MC），表明 CKF 环节本身已逼近几乎无损（高原 `ckf_lost` 仅 `0.220%` Data / `0.132%` MC）。
  2. **匹配动量相对残差 $(P_{z0,\text{reco}}/P_{z0,\text{og}} - 1)$**：`Stage09-Tuned` 与 `Stage08-PreFix` 保持一致（`All3Data` `iqr68 = 0.0754` vs `0.0753`，匹配径迹数净增 `+105,639` 条；`10004X` `iqr68 = 0.1103` vs `0.1103`，匹配径迹数净增 `+89,426` 条），无动量分辨率退化。
  3. **40-bin `og_p0` 重加权高原比值（$\Delta R_1 \in [30, 50]\text{ mm}$, $N_{\text{eff}} = 750,516.34$）**：按区间汇总计数口径，MC/Data 比值在 `Baseline-May30` 为 `1.01150 → 1.01204`、`Baseline-Jul8` 为 `1.01333 → 1.01379`、`Stage08-PreFix` 为 `0.99435 → 0.99543`、**`Stage09-Tuned` 为 `0.98960`（未加权：MC `94.610%` / Data `95.604%`）$\to$ `0.99145`（重加权：MC `94.786%`）**（按逐 bin 比值均值口径，与图 `s09_ov_fig19` 标注一致，为 `0.9897 → 0.9914`）。`Stage09-Tuned` 将 Data 高原 `ckf_lost` 压降 11.2 倍至 `0.220%` 后，Data 效率反而高出 MC 约 `0.99 pp`（重加权后 `0.82 pp`），余差完整对应 `10004X` 跨四版本恒定的 `lt0 ≈ 1.60%` 基底（Data 仅 `0.034%`）。

### 5. 真实信号样本 `110038`（`A' 100 MeV, ε=1e-5`, 20,000 事件）3-Way 验证

数据来源：[signal_110038_stage09.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/analysis/signal_110038_stage09.json)（全量 `10/10` 文件、`20,000` 源事件，三版本共享精确相同的 `17,724` 个 truth St.1 & St.3 均在 $R < 95\text{ mm}$ 接受度内的事件；坐标系 **FASER**，位置 **mm**，`stage09_tuned` 为编译 `d0143aff` 零运行时协方差覆写结果）。

#### 表 5A — `110038` 全量 20,000 事件 3-Way 效率总览

| 版本 | 文件数 | 总事件 ($N_{\text{tot}}$) | Truth 接受度 ($N_{\text{fid}}$) | Reco OS `R<95` | Reco OS `c2R` | `Fid & c2R` | 总事件效率 (`R<95`, %) | **相对 Truth 接受度效率 (`c2R`, %)** | `Δ vs master_dev` | `Δ vs stage08_prefix` | $\chi^2/\text{ndof}>25$ 失败 |
| --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| `master_dev` (2025-07 未旋转) | 10 | 20,000 | 17,724 | 9,362 | 9,244 | 9,224 | 46.810 ± 0.353 | **52.042 ± 0.375** | — | — | 118 |
| `Stage08-PreFix` (`218813c2`) | 10 | 20,000 | 17,724 | 11,141 | 11,141 | 11,122 | 55.705 ± 0.351 | **62.751 ± 0.363** | +10.709 pp (`+1,898`) | — | **0** |
| **`Stage09-Tuned` (`d0143aff`)** | **10** | **20,000** | **17,724** | **11,195** | **11,195** | **11,176** | **55.975 ± 0.351** | **63.056 ± 0.363** | **`+11.013 pp` (`+1,952`)** | **`+0.305 pp` (`+54`)** | **0** |

#### 表 5B — `110038` 按 Truth 间距 $\Delta R_1$ 分箱效率（`c2R` 通过 / Truth 接受度分母）

| Truth $\Delta R_1$ 区间 | Truth 接受度事件数 | `master_dev` (%) | `Stage08-PreFix` (%) | **`Stage09-Tuned` (%)** | `Stage09 − master_dev` | `Stage09 − Stage08` | 物理说明 |
| --- | ---: | :---: | :---: | :---: | :---: | :---: | --- |
| `ΔR1 < 2 mm` | `8,098` | 48.79 (3,951) | 63.36 (5,131) | **63.20 (5,118)** | **`+14.41 pp`** | `-0.16 pp` | 超近距高增益完整保留 |
| `ΔR1 ∈ [2, 5] mm` | `6,204` | 51.77 (3,212) | 59.25 (3,676) | **59.59 (3,697)** | **`+7.82 pp`** | **`+0.34 pp`** | 更窄竖直寻迹窗减少交叉抢点 |
| `ΔR1 ∈ [5, 10] mm` | `1,906` | 59.71 (1,138) | 66.74 (1,272) | **67.63 (1,289)** | **`+7.92 pp`** | **`+0.89 pp`** | 中间距持续净增 |
| `ΔR1 ∈ [10, 20] mm` | `912` | 62.94 (574) | 70.61 (644) | **72.26 (659)** | **`+9.32 pp`** | **`+1.65 pp`** | **深坑对应间距区明显恢复！** |

- `Stage09-Tuned` 在真实 $A'\to e^+e^-$ 信号上不仅完整保持旋转几何对未旋转 `master_dev` 的巨大收益（**`+11.013 pp`**，净增 **`+1,952`** 个双径迹异号通过事件，$\chi^2>25$ 失败保持 `0`），更相对 `Stage08-PreFix` 进一步净增 **`+54` 个事件（`+0.305 pp`）**，且增益随 $\Delta R_1$ 增大递增至 `[10, 20] mm` 处的 **`+1.65 pp`**，直接印证了真实 $A'$ 尾部中 `covPhi` 深坑机制的彻底消除。

### 6. 主图展示与 26 页统一图集索引

- **统一 26 页英文发布级汇报 PDF（Suite I 6 页 + Suite II 20 页，`pdfunite` 合并）**：[stage09_seed_sigma_and_overlay_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/stage09_seed_sigma_and_overlay_report.pdf)（`29,030,383 B`，`26` 页）
- **分册 PDF**：
  - Suite I（种子残差与 7 点扫描，6 页，Gate 3A PASS）：[stage09_seed_sigma_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_figures/stage09_seed_sigma_report.pdf)（`6,624,436 B`，`6` 页）
  - Suite II（全量 634 万 4 版本双径迹 Overlay 与 20k `110038`，20 页）：[stage09_overlay_2track_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/stage09_overlay_2track_report.pdf)（`22,405,372 B`，`20` 页）
- **元数据索引与原始分箱表**：统一 26 图索引 [figure_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/figure_index.json)、Phase 3 表格 [phase3_tables/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_analysis/phase3_tables/)、Phase 5 全部 `280` overlay + `42` signal 分箱 CSV [bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/analysis/bin_counts/)。

#### Suite I 图 1：旋转系角残差 $\Delta\phi_A$ / $\Delta\theta_A$ 与单高斯 / Student-$t$ / 2-GMM 拟合对比
![s09_seed_fig01_angular_residuals_and_fits](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_figures/png/s09_seed_fig01_angular_residuals_and_fits.png)

#### Suite I 图 2：非高斯性诊断（Normal Q-Q、Student-$t$ $\nu$ / 超额峰度 $\kappa_4$ 与 $R_{3\sigma}, R_{5\sigma}$ 尾部放大倍数）
![s09_seed_fig02_nongaussianity_qq_and_tails](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_figures/png/s09_seed_fig02_nongaussianity_qq_and_tails.png)

#### Suite I 图 3：动量标度 $\sqrt{a^2+(b/p)^2}$、电荷符号依赖偏移（$c_1 = +5.18\text{ MeV}$）与中心/边缘材料分层
![s09_seed_fig03_momentum_scaling_bias_and_material](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_figures/png/s09_seed_fig03_momentum_scaling_bias_and_material.png)

#### Suite I 图 4：5 参数现行约定比值（$\phi_A$ 为 `1132×` 异常）、双界尾部覆盖曲线与 Class A/B 真值参考闭合
![s09_seed_fig04_five_param_summary_and_truth_closure](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_figures/png/s09_seed_fig04_five_param_summary_and_truth_closure.png)

#### Suite I 图 5：Phase 3 7 点参数扫描（单径迹 $\mu^\pm$、$A'\to e^+e^-$、对角 Overlay 各相空间与 $|\Delta Y_0|$ 深坑曲线）
![s09_seed_fig05_operating_point_scan](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_figures/png/s09_seed_fig05_operating_point_scan.png)

#### Suite I 图 6：单径迹 MC24 回归对比（`pt0_ref` Pre-Fix vs 锁定点 `pt3_aniso10`）
![s09_seed_fig06_single_track_regression](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_figures/png/s09_seed_fig06_single_track_regression.png)

#### Suite II 图 1（Pawan Slide 7 对应）：`Stage09-Tuned` (`d0143aff`, `100/290 μrad`) 效率 vs $\Delta R_1$ 与 `110038` 信号谱
![s09_ov_fig01_dR1_efficiency](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/png/s09_ov_fig01_dR1_efficiency.png)

#### Suite II 图 9：3-Way 全量配对对比（`Baseline-Jul8` vs `Stage08-PreFix` vs `Stage09-Tuned`, $\Delta R_1$）
![s09_ov_fig09_cmp_dR1_3way](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/png/s09_ov_fig09_cmp_dR1_3way.png)

#### Suite II 图 12：3-Way 竖直间距对比（$|\Delta Y_0|$ 深坑全量 634 万事件彻底平齐，$|\Delta Y_1|$）
![s09_ov_fig12_cmp_abs_dY_3way](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/png/s09_ov_fig12_cmp_abs_dY_3way.png)

#### Suite II 图 14：3-Way 动量谱与匹配相对动量残差对比
![s09_ov_fig14_cmp_momentum_and_residual](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/png/s09_ov_fig14_cmp_momentum_and_residual.png)

#### Suite II 图 15：4 版本分数据集总览（`25/25` 全面领先）与 5×5 多重数迁移矩阵
![s09_ov_fig15_dataset_summary_and_migration](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/png/s09_ov_fig15_dataset_summary_and_migration.png)

#### Suite II 图 17：`Stage09-Tuned` 高原区逐阶段损失漏斗（`ckf_lost` 压降至 `0.220%` Data / `0.132%` MC）
![s09_ov_fig17_plateau_stage_of_loss](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/png/s09_ov_fig17_plateau_stage_of_loss.png)

#### Suite II 图 19：40-bin `og_p0` 动量谱重加权闭合（$N_{\text{eff}} = 750,516$）
![s09_ov_fig19_momentum_reweighting](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/png/s09_ov_fig19_momentum_reweighting.png)

#### Suite II 图 20：全量 20,000 事件 `110038` $A'$ 3-Way 效率与直接 `Stage09 − Stage08` 修正增益
![s09_ov_fig20_signal110038_and_s09_fix_gain](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/png/s09_ov_fig20_signal110038_and_s09_fix_gain.png)

其余 12 张 Suite II 附表图（`s09_ov_fig02`–`08` 对应 Pawan Slides 8–13, 16 全量复现；`s09_ov_fig10, 11, 13, 16, 18` 对应 $\Delta R_0, |\Delta X|, \Delta Y_1$ 3-way 配对对比、多重数分解与大 $|\Delta X|$ 2D 损失分布）全部收录于 26 页统一汇报 PDF [stage09_seed_sigma_and_overlay_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/stage09_seed_sigma_and_overlay_report.pdf) 与 [figure_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/figure_index.json)。

---

## 阶段性结论

### 事实（已验证的实测与因果闭合结果）

1. **旋转系种子角残差的非高斯与各向异性实测结论（580,000 MC24 事件、399,459 匹配种子）**：
   - 在旋转 ACTS 坐标系下，精密竖直弯曲角残差 $\Delta\phi_A \approx \Delta t_y$ 呈强尖峰重尾非高斯分布（`pure_3st` Student-$t$ $\nu = 1.03\text{--}2.27$、$\kappa_4 = +4.8\text{ to }+43.1$、$R_{5\sigma} = 4.7\times 10^4\text{--}2.1\times 10^5$、$\Delta\text{BIC}_t = -30{,}389\text{ to }-144{,}105$），高动量碰撞核 `22.2 μrad` 叠加 $6.61\text{ MeV}/p$ 散射与常磁场圆拟合电荷偏移（$c_1 = +5.18\text{ MeV}$），而 2 站种子宽度升至 `493–1,051 μrad`；
   - 水平立体角残差 $\Delta\theta_A \approx \Delta t_x$ 近似高斯且全动量平坦（`IQR68 = 296–312 μrad`, $\nu = 7.9\text{--}19.2$, $\kappa_4 = -0.11\text{ to }+0.26$）；旧版 `sigma_phi = 3.3e-2 rad` 为实测 `IQR68` 的 **`1,132×`** 极端异常值，而 `sigma_theta = 2.9e-4 rad`（`0.974× IQR68`）原本即已精确匹配。
2. **参数锁定 `pt3_aniso10`（`sigma_phi_final = 1.0e-4 rad`, `sigma_theta_final = 2.9e-4 rad`）的物理与实证闭合**：
   - 在 7 点多基准扫描（`938/946` MC 微片 + `470,667` 对角 overlay 配对事件）中，过紧的 `30–50 μrad` 虽略微提升 $p>300\text{ GeV}$ $A'$ `c2R_OS`，却因截断 2 站种子导致 overlay `small_dY0` 出现 `-3.1σ` / `-4.0σ` 退化（Data `y=0.25 mm` 下跌 `-1.48` / `-2.02 pp`）并损伤 `50–300 GeV` $A'$；放宽 `sigma_theta` 至 `450 μrad` 令全部 12/12 overlay 区域与两类 $A'$ 同步退化；
   - `pt3_aniso10`（`covPhi = 1.0e-6 rad²`, `covTheta = 8.41e-6 rad²`）是唯一零退化帕累托最优点，兼具 `2.90×` 物理各向异性、非高斯/2 站覆盖率拐点及 `19×` Kalman 稳定性安全裕度。
3. **洁净重编 `d0143aff` 与零覆写全量 6,354,483 事件（6,339,599 匹配四元组）生产验收**：
   - `d0143aff` 在 `fix/latest-seed-momentum-for-sazhang` 通过 `flake8_atlas`、`4/4` CTest、零覆写默认协方差校验与 200-evt 单步/两步及跨编译逐比特闭合（`48/48` 分支 `0.0`）；
   - 全量 `323/323` overlay 分片（`12,315,894` 径迹，0 越界，0 残留 xAOD，Gate 5 独立 PyROOT `RDataFrame` `144/144` + `uproot` `725/725` 零误差）在 `6,339,599` 共同事件 4 版本对比中实现 **`25/25` 数据集×相空间单元格全面胜出**：`All3Data` 全局 **`94.641%`**（`+2.254 ± 0.009 pp` vs `Baseline-Jul8`, `+1.793 ± 0.007 pp` vs `Stage08-PreFix`），高原 **`95.511%`**（`ckf_lost` 下降 `11.2×` 至 `0.220%`），原深坑 **`94.462%`**（`+14.231 pp` vs `Stage08`, `lt0` 下降 `100×` 至 `0.045%`, `2→0` 仅 `0` 例），小间距 `ΔR1<5 mm` **`93.615%`**（`+3.365 pp` vs `Jul8`）；`10004X` MC 全局 **`93.695%`**（`+0.392 ± 0.006 pp` vs `Jul8`, `+1.744 ± 0.008 pp` vs `Stage08`），深坑 **`93.404%`**（`+11.945 pp` vs `Stage08`），小间距 `ΔR1<5 mm` **`91.080%`**（`+2.009 pp` vs `Jul8`）。
   - 全量 `10/10` 真实信号 `110038`（`20,000` 事件，共享 `17,724` truth-fiducial 事件，Gate 5 独立 PyROOT `RDataFrame` `255/255` 整数零误差）进一步达到 **`63.056 ± 0.363%`**（**`+11.013 pp` / `+1,952` 事件** 领先未旋转 `master_dev`，**`+0.305 pp` / `+54` 事件** 领先 `Stage08-PreFix`，且在 `ΔR1 ∈ [10, 20] mm` 恢复 `+1.65 pp`，$\chi^2>25$ 失败保持 `0`）。

### 假设、覆盖范围说明与未测量项

- **Phase 3 `110038` 覆盖说明**：经用户确认跳过 8 个超时 50-evt `110038` 微片（`f03_s01_m07` × 7 点 + `pt6_th45 f01_s03_m03`），故 Phase 3 中 `110038` 覆盖率为 `19,950/20,000`（`pt0..pt5`）与 `19,900/20,000`（`pt6_th45`）；已通过 `19,900` 与 `19,450` 严格共同事件交集证明所有点排序与 `pt6` 退化结论完全不受缺失微片影响；Phase 5 正式 `110038` 重建已全量完成 `20,000/20,000`（`10/10` 分片）。
- **门禁与回归验收**：Stage 09 全部 5 道独立门禁（Gate 1、Gate 2、Gate 3A、Gate 4、Gate 5）均以 0 缺陷 PASS，全套 `26/26` 图目视审核通过，阶段 09 单元测试 `9/9 OK`。
- **固定对角先验的物理边界**：当前 `CKF2Config.py` 对所有动量与 2/3 站种子采用同一固定对角先验（`sigma_phi_rotated = 1.0e-4`）；若未来进一步追求 `p < 20 GeV` 或 2 站种子/重韧致辐射电子的极限精度，可在 `CircleFitTrackSeedTool.cxx` 内引入基于种子动量 $p_{\text{seed}}$ 与站数（2-st vs 3-st）的自适应协方差或 GSF（Gaussian Sum Filter），本阶段未修改 C++ 种子协方差模型。

---

## 下一步计划

1. **本仓库本地提交**：在 `geoRotation_test` 仓库将 Stage 09 分析/绘图脚本、测试、补丁 [stage09_ckf2_rotated_seed_sigmas.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage09_ckf2_rotated_seed_sigmas.patch)、本报告与 [roadmap/README.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/roadmap/README.md) 统一执行 Angular Conventional Commit 本地提交（不执行远程 `git push`）。
2. **上游 Calypso MR 合入准备**：将本地提交 `d0143aff8c181ed580536886b2636e392b833dca`（[stage09_ckf2_rotated_seed_sigmas.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage09_ckf2_rotated_seed_sigmas.patch)）连同 26 页 Stage 09 报告交付 `sazhang` / FASER tracking 组审阅合入（仅在用户明确指示后才执行远程 `git push`）。
3. **后续可选 C++ 增强研究（Stage 10 候选项）**：基于 Phase 2 实测的 $a_\phi^2 + (b_\phi/p)^2$ 标度与 `2st` 宽度（`493–1,051 μrad`），在独立实验分支评估动量/站数自适应种子协方差（$p$-dependent `covPhi`）与 `CircleFitTrackSeedTool` 边缘场切线修正（$c_1 \approx 5.2\text{ MeV}/p$）对低动量 $\mu^\pm$ 与 $A'\to e^+e^-$ 的增量收益。
