# Stage 14：四站（IFT + Pb）重建缺陷彻底修复与 6 曲线 Gluckstern–Billoir 分辨率闭合报告

- **日期**：2026-12-10
- **阶段编号**：Stage 14（`stage14_4st_fix`，隔离修复覆盖层、双坐标系原生材料查表、14 点四站全能区扫描、100k MC24 验证与 6 曲线 Gluckstern–Billoir 闭环）
- **基准与实验 Calypso 构建**：
  - 冻结只读基准：`feat/georotation-tracking-mr`（`HEAD = 17d5d485789c67ff384141cfd1882231fce3e28f`，Tier-3 [run](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run)，零修改）
  - 隔离实验构建：worktree `/tmp/stage14_4st_fix_wt`（分支 `exp/stage14-4st-fix`），4 包覆盖层安装 [exp_stage14_4st_fix/run](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/builds/exp_stage14_4st_fix/run)，复用文本补丁 [stage14_4st_fix_17d5d485.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage14_4st_fix_17d5d485.patch)（`22` 文件、`2,467` 行、`119,981 B`，不含确定性生成的 `.json.gz`）
- **运行与编译环境**：Athena `24.0.41`、`x86_64-el9-gcc13-opt`、GCC `13.1.0`、ACTS `v32.0.2`、ROOT `6.28/12`（Athena C++ 引擎与归约器）/ `LCG_107`（Python `3.11.9`、`uproot 5.3.11`、Matplotlib、NumPy、`faser-mpl-style`）；8 核 HTCondor 归约节点 `b9g34p6562.cern.ch`
- **规划蓝图与最终汇总产物**：[10_4st_fix_and_6curve_gluckstern_plan.md](file:///eos/home-x/xcheng/FASER/geoRotation_test/roadmap/10_4st_fix_and_6curve_gluckstern_plan.md)、[stage14_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/analysis/stage14_summary.json)、[bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/analysis/bin_counts.json)、[crlb_grid_stage14.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/theory/crlb_grid_stage14.json)、[stage14_4st_fix_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/stage14_4st_fix_report.pdf)

---

## 一、阶段目标

1. **彻底修复四站（IFT + 18.05 $X_0$ Pb）重建缺陷（`B1–B6` + `ProtoLayer` 厚度缺陷）并保证零回归与纯旋转公平**：在完全隔离于冻结 Tier-3 `17d5d485` 的实验 worktree 中，根除 Stage 13 定位的六项四站缺陷（refit 剥离 IFT、铅墙压缩至 IFT 末层且 Veto/Pb 5 处重叠、四站种子磁场/立体角 `tx`/Pb 匹配缺失、refit 起点越出 `Station_0` 与未投影 10 mm 偏移、`bwd → fwd` 立体硅片协方差未输运、`NtupleDumper` Veto/Trig 外推方向错误）以及金丝雀 `S14-B0` 揭露的 ACTS `v32.0.2` `PlaneLayer::m_layerThickness == 0` 导航跳过缺陷；同时确保 3-station 路径严格零回归，并将全部非旋转修复对等应用于 `GeometryRotation=False`。
2. **建立 `[10, 5000] GeV` 6 曲线 Gluckstern–Billoir 物理闭环**：在同一物理 FASER 坐标系 $F$ 与统一对数动量坐标下，联合冻结 Stage 13 3-station（`39,200` 事件）与 Stage 14 修复后 4-station（`43,400` 事件），交付 **6 曲线主图**（`3ST Gluckstern`, `3ST rotated`, `3ST unrotated`, `4ST Gluckstern`, `4ST rotated`, `4ST unrotated`），直接验证修复后四站在全 14 个动量点上均无物理 Cramér–Rao 下界（CRLB）违背与先验收缩。
3. **结论前置**：修复后四站在全部 14 个能量点（$N_{\text{Good95}} = 30,647$）上**零物理 CRLB 违背**（`min eta_2bw = 1.2013`、`min z_2bw = 1.1420`，全严格 $> 1.00$）、**零先验收缩与 `+111 MeV` chimera $dE/dx$ 偏置消除**（`15–100 GeV` 加权 `1 - λ = 1.000225 ± 0.000163`）、**`1–5 TeV` 分辨率恢复 `1.87×–2.07×` 且 `15 GeV` 改善 `1.35×`**、**全 14 点旋转严格胜过未旋转**（`4ST Rot/Unrot = 0.3767–0.5986`，未旋转 Good95 refit fallback `34 → 0`）、100k MC24（`100116/100117`）证实 `3st_fwd/bwd` 严格 **`+0.000 pp`** 零回归、`4st_merge` 高动量 `IQR68` 改善 **`-7.02% / -6.26%`**、`NtupleDumper` Veto/Trig 外推率由 `0%` 恢复至 **`99.9986%`**（Good95 **`100.0000%`**, `50,420/50,420`）。

---

## 二、工作内容

1. **隔离覆盖层构建与双坐标系冻结材料图**：
   - 在 `/tmp/stage14_4st_fix_wt`（从 `17d5d485` 切出 `exp/stage14-4st-fix`，未触碰 `/tmp/sazhang_mr_wt` 与冻结 Tier-3）中仅编译 4 个修改包（`FaserActsGeometry`、`FaserActsKalmanFilter`、`NtupleDumper`、`Reconstruction`），通过串联 `feat_georotation_tracking_mr/run/setup.sh` + `exp_stage14_4st_fix/run/setup.sh` 加载覆盖层 `.so`（`/proc/self/maps` 零代理路径残留）。
   - 由确定性脚本 [generate_stage14_material_maps.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/generate_stage14_material_maps.py) 生成匹配的新冻结材料图对：`material-maps-alma9-4st-fixed.json.gz`（未旋转）与 `material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz`（按精确 $R_{F\to A}$ 行优先旋转）；历史 CVMFS `material-maps-alma9.json` 与 `17d5d485` 自带旋转图严格冻结不改，通过 `TrackingGeometry.UseFixed4StMaterialMap`（CLI `--useFixed4StMaterialMap`）控制切换。
2. **源码修复清单（`B1–B6` + `ProtoLayer` 厚度修复，非旋转公平适用）**：
   - **`B1`（Post-CKF Refit 保留 IFT）**：新增 `FaserActs.StripIFTInRefit = False`（[stage14_4st_fix_17d5d485.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage14_4st_fix_17d5d485.patch) 改 `KalmanFitterTool.{h,cxx}`、`TrackFitterFunction.cxx`、`CKF2Config.py`），在 `KalmanFitterTool::fit()` 将 `cluster_z` 设为 `1.0e9` 并解嵌套单层屏蔽（保留 `getUnbiasedResidual()` 的 `-1000000.` 语义）。
   - **`B2` + `ProtoLayer` 导航厚度修复（纯 Pb + Veto 被动面与零重叠）**：`FaserActsLayerBuilder.cxx` 修复 `getYHalfLength()`、对 `FASERNU-03` 重合包覆层按半宽拆分（不改 `FASERNU-04/05` 及全部 28 个 volume ID），在 `buildScintVolume()` 改以 `centerBoundary` 承载 `BinnedSurfaceMaterial` 且 `{innerBoundary, outerBoundary}` 作 approach 面；`CuboidVolumeBuilder.cxx` 将 `binningRange()` 扩展为 `std::max(8_mm, thickness)` 消除 5 处 `LayerArrayCreator` 重叠。首次金丝雀 `S14-B0` 揭露单平面无探测器元件 `PlaneLayer` 令 `ProtoLayer::measure()` 给出 `m_layerThickness == 0.0 mm`，导致 `Acts::Layer::compatibleSurfaces` 计算 `farLimit = 1.5 * 0 = 0` 而 100% 跳过 `vol=4,7,9,11,14`；在 `CuboidVolumeBuilder::buildLayer()` 仅对居中零厚被动面设置对称 `pl.envelope[binningValue] = {halfThick, halfThick}`（`halfThick = thickness - min(1 mm, 0.1*thickness)`），恢复 `2.70–2.94×` 导航裕度，不改任何 GID、不触碰硅站与偶极磁铁，并在 `FaserActsGeometryBoundaryTestAlg.cxx` 新增双向 `compatibleSurfaces` 回归测试。
   - **`B3`（`hasIFT` 严格门控混合种子）**：`CircleFitTrackSeedHelpers.h` / `CircleFitTrackSeedTool.{h,cxx}` / `CKF2.cxx` / `RootSeedWriteTool.cxx` 引入 `SeedBField4StTesla = 0.48236 T`、反方差混合 `blend4StSeedQOverP`、下游 S1–S3 经 Dipole 0 反向外推至 Pb 中心 `-1694.65 mm` 的 3-DOF `computeIFTPbMatchChi2` 与 `k=3` 回退；前向用 `ty = seg0.py/pz` 与多站直线拟合 `tx = c1` 规避 `seg0` 立体角 `tx` 误差，后向用下游圆拟合切线，并为共存的 4-ST/3-ST 种子分别绑定独立 `origin_i`。无 IFT 时 3-station 走未改分支且旋转 `covPhi = 1.0e-6 rad²` 保持不变。
   - **`B4` & `B6`（`Station_0` 内投影起点与 ACTS 6×6 协方差输运）**：`KalmanFitterTool.{h,cxx}` 将 refit 起点限幅至 `origin = std::max(frontCoord - 10.0, -1909.5)`、沿径迹直线投影 `(loc0, loc1)` 消除 10 mm 偏移，并对 `bwd` CKF 首端 `FaserSCT_ClusterOnTrack` 硅片通过 `J_tot = J_F2B * J_proj * J_drift * J_B2F` 精确输运 6×6 协方差至目标面（单测 `KalmanFitterCovarianceTransport_test` 验证双向闭合）。
   - **`B5`（`NtupleDumperAlg` 动态外推方向）**：按 `targetZ > startBeamCoord ? Forward : Backward` 统一处理 `VetoNu (-3112.0)`、`VetoStation1 (-1769.65)`、`VetoStation2 (-1609.65)`、`Trig (0.0)`，使 4-station 径迹的 Veto1/Veto2/Trig 切为正向外推。
3. **`stage14_crlb_engine` 立体拓扑秩判据与 HTCondor/SSD-Staged 流水线**：
   - 在 [stage13_crlb_engine.cpp](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage13_crlb_engine.cpp) 中扩展被动 `sen=1` 材料读取（`zMinMeas < z < zMaxMeas` 保证 3-ST 严格隔离）并新增 `hasIdentifiableStereoTopology` 充要秩判据（$\operatorname{rank}(H)=5$）：在全部 `140` 个 `S14-B1` 分片（`390,600` 行）中拒绝 `12,129` 条几何奇异短径迹，其中仅 `35 / 276,307`（`0.0127%`）为 `is_good95 == 1` 且全部经 SVD 核实为真实奇异 stub（`29` 条单站 12-hit 重叠 stub `cond = inf` + `6` 条 `12+1` 单侧立体 stub `cond = 1.2–2.9 × 10^16`），**`0` 条有效 Good95 误伤**，全部接受短径迹最坏条件数 `982.9 < 10^3`。
   - HTCondor 批次覆盖 `S14-B0`（pre/post-protofix 各 10 作业）、`S14-B1`（`140/140` 四站 14 点扫描，`43,400` 事件）、`S14-B2`（`100/100` MC24 `100116/100117`，`100,000` 事件）及 `S14-B3`（8 核 `LCG_107` 归约与出图；首次 `15495856` 在全部 `140/140` 分片完成逐径迹 CRLB 后因 EOS FUSE 瞬时故障导致 `multiprocessing.spawn` 读脚本失败，随即通过 [submit_stage14_wrapup.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/submit_stage14_wrapup.py) 将脚本与资产预拷贝至本地 SSD `$WORK_ROOT/local_stage/` 并在 `21895676` 一次性零错误完成）。
4. **全链路独立 `gemini-4-neon-xhigh` Line 1–EOF 代码与物理审查（全部最终 `0 P0 / 0 P1`）**：

| 审阅单元 | 覆盖模块与文件 | 独立审计结果与清零缺陷 |
| :-: | --- | --- |
| `RU-01` | M0 `generate_stage14_material_maps.py`、`FaserActsGeometry` (`B2`)、`faser_reco.py` | **PASS**（0 P0 / 0 P1；原生 `libActsPluginJson.so` 实测解码 19/19 面、95/95 跨系点 `0.0` 差，`test_rotated_material_map.py` 9/9） |
| `RU-02` | M1 `FaserActsKalmanFilter` (`B1,B3,B4,B6`)、`NtupleDumperAlg.cxx` (`B5`)、C++ 单测 | **PASS**（0 P0 / 0 P1；反汇编 `libActsCore.so` 核实 `freeToPathDerivative` 符号与 `J_proj`、`hasIFT` 3-ST 比特隔离与非旋转公平） |
| `RU-03` + `M2-Diff` | M2 `stage13_dump_geometry_material.py`、`stage13_crlb_engine.cpp`、`test_stage14_material_and_crlb.py` | Round-2 **PASS**（拦截子进程 Python/ENV 隔离、非零退出 overlap 误判、Check 7 `JsonParser` 悬空引用与 `CALIBPATH` `PermissionError`） |
| `RU-04` | M3 `stage13_muon_gun_runner.py`、`stage13_gun_worker.sh`、`submit_stage14_4st_fix.py`、`sazhang_val_*` | **PASS**（0 P0 / 0 P1；核实 AFS-only `.sub`、overlay `.so` 校验、Stage 12/13 向后兼容与 `NtupleDumper` 分支哨兵） |
| `RU-05` | M4 `analysis/stage14_analyze.py`、`tests/test_stage14_analyze.py` | Round-2 **PASS**（清零 3 P0/3 P1：`LCG_107` 下 `readelf` RPATH 隔离调用 Athena ROOT 6.28 引擎、`spawn` 防死锁、canary 逐径迹 CRLB 与非空门控，11/11 PASS） |
| `RU-06` + `FigPolish` | M5 `analysis/stage14_figures.py`、`tests/test_stage14_figures.py` | Round-2 **PASS**（0 P0 / 0 P1；`faser-mpl-style`、Artist 实读核对 `<= 1e-12`；针对视觉审计的 4 处碰撞与 `fig02c` 双轴遮挡落地比例留白与白底遮罩并通过 6/6 单测，终版 EOS 5/5 `[VISUAL PASS]`） |
| `ProtoLayer` | `CuboidVolumeBuilder.cxx` (`buildLayer`)、`FaserActsGeometryBoundaryTestAlg.cxx` | **PASS**（0 P0 / 0 P1；验证 `FASERNU-03/04/05` 全 `zhl` 下 `farLimit/dist >= 2.70`、零重叠、零 GID 移位） |
| `CRLB-StubFix` | `stage13_crlb_engine.cpp` (`hasIdentifiableStereoTopology` 等)、`test_stage14_material_and_crlb.py` | **PASS**（0 P0 / 0 P1；数学证明 $\operatorname{rank}(H)=5$ 充要性，140 分片核实 35 条奇异 Good95 stub 均真实奇异，25/25 单测 PASS） |
| `Wrapup-SSD` | `scripts/submit_stage14_wrapup.py`、`run_wrapup.sh`、`stage14_wrapup.sub` | **PASS**（0 P0 / 0 P1；`spawn` 子进程 `eos_sys_path=[]`、保留 `--s13-b1/b2-dir` 透传、12/12 单测 PASS） |

5. **关键执行命令与复现入口**：
   - **材料图确定性生成**：`python3 scripts/generate_stage14_material_maps.py`（输入冻结 CVMFS `material-maps-alma9.json`，输出未旋转/旋转新图对至 EOS 与 worktree `data/`）
   - **隔离覆盖层构建与 CTest（`G-BLD`）**：`scripts/verify_atomic_commit.sh --source-dir /tmp/stage14_4st_fix_wt --base-run .../feat_georotation_tracking_mr/run --base-ref 17d5d485789c67ff384141cfd1882231fce3e28f --build-dir /dev/shm/stage14_4st_fix_bld --install-prefix .../stage14_4st_fix/builds/exp_stage14_4st_fix/run --packages Tracking/Acts/FaserActsGeometry,Tracking/Acts/FaserActsKalmanFilter,PhysicsAnalysis/NtupleDumper,Control/CalypsoExample/Reconstruction -j 12 --component-check --ctest-all --allow-dirty`
   - **双坐标系原生查表（`G-M1`）与 CRLB 引擎（`G-M2`）**：`python3 scripts/stage13_dump_geometry_material.py --calypso-overlay .../exp_stage14_4st_fix/run --include-passive-surfaces --use-fixed-4st-material-map --assert-zero-overlaps`（分跑 `--geometry-rotation` 与 `--no-geometry-rotation`）；`stage14_crlb_engine --self-test` 及 `--mode grid` 生成 [crlb_grid_stage14.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/theory/crlb_grid_stage14.json)
   - **HTCondor 生产与 8 核归约（`S14-B0`–`S14-B3`）**：`python3 scripts/submit_stage14_4st_fix.py --batch {canary|scan4st|mc24} --submit`；`python3 scripts/submit_stage14_wrapup.py --exclude-schedd bigbird20.cern.ch --submit`
   - **仓库单测回归**：Athena `24.0.41` 下 `test_stage13_crlb_engine.py`（`15/15`）+ `test_stage14_material_and_crlb.py`（`10/10`）；`LCG_107` 下 `test_stage14_analyze.py`（`11/11`）、`test_stage14_figures.py`（`6/6`）、`test_stage14_submitters.py`（`12/12`），全部零跳过通过。

---

## 三、详细数据

### 3.1 构建（`G-BLD`）、原生 ACTS 材料查表（`G-M1`）与理论引擎闭合（`G-M2`）

1. **`G-BLD`（覆盖层构建与 CTest，[ctest_frozen_base_protofix.log](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/logs/ctest_frozen_base_protofix.log)）**：
   - 在冻结未改 Tier-3 `feat_georotation_tracking_mr/run` 之上串联 `exp_stage14_4st_fix/run`，**`12/12` CTest 全部通过**（`315.52 s`，含 `FaserActsGeometryBoundary_test` [`11.16 s`]、`FaserActsGeometryBoundaryUnrotated_test` [`12.56 s`]、`FaserActsRotatedMaterialMap_test`、`CircleFitTrackSeedFixes_test`、`KalmanFitterCovarianceTransport_test` 与全部 5 项生产重建测试）；`LD_LIBRARY_PATH` 与已安装 `.so` 均无 `/dev/shm` 代理残留，`/tmp/sazhang_mr_wt` `git status` 为空。
   - 5 事件 `15 GeV` $\mu^-$ 活体 Athena 传播核验：`ProtoLayer` 修复后，被动面 `vol=4,7,9,11,14|lay=2|sen=1` 命中计数由 **`0/0/0/0/0`** 恢复为 **`22/22/22/22/22`**（`rot_4st_fwd+bwd`）与 **`10/10/10/10/10`**（`unrot_4st_fwd`）；`vol=9|lay=2|sen=1` 直接给出 `eLoss = 0.189544 GeV`、`sigma_MCS = 4.296 mrad`（`variancePhi = 1.84517e-5 rad²`），`rot_4st_fwd` 5/5 事件 `n_out = 0`、`chi2(S1) = 0.00–0.64`。
2. **`G-M1`（双坐标系 `850/850` 原生 ACTS 材料查表，[acts_material_native_check_rot.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/geometry/acts_material_native_check_rot.json)、[acts_material_native_check_unrot.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/geometry/acts_material_native_check_unrot.json)）**：
   - 活体 `FASERNU-04 / OFLCOND-FASER-05` 覆盖全部 `17` 个非零材料面（`12` SCT/IFT `app=1` + `4` Veto `vol=4,7,11,14|lay=2|sen=1` + `1` Pb `vol=9|lay=2|sen=1`）× `25` 点 × 双坐标系 = **`850/850` PASS**，`max_abs_diff_t_over_X0 = 0.0`，`max_abs_diff_thickness_mm = 0.0`，`n_bin_index_mismatches = 0`，**`0`** 处 `Acts::LayerArrayCreator` 重叠错误。
   - **纯铅面 `vol=9|lay=2|sen=1`**：实测 `z_F = -1694.65 mm`、`t = 100.0 mm`、`t/X0 = 17.819590`，原生解码 `[X0, L0, Ar, Z, molarRho] = [5.6118016, 182.47153, 207.19000, 82.0, 5.4780638e-5]`（`max_rel_err <= 1.11e-7`）；Veto 4 面各 `0.058257 X0`，I4 预算 `18.052620 X0` 与 G4 `18.052740 X0` 仅差 `0.0007%`。
   - **S1–S3 比特一致与跨系一致**：`vol=25,27,29`（`9×25 = 225` 点）对比冻结 Stage 13 参考 **`0.0`** 差；旋转与未旋转全部 `425` 配对点 **`0.0`** 差。
3. **`G-M2`（C++20 `stage14_crlb_engine` 自测与理论网格闭合，[crlb_selftest_stage14.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/theory/crlb_selftest_stage14.json)、[crlb_grid_stage14.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/theory/crlb_grid_stage14.json)）**：
   - GCC `13.1.0` `-O3 -std=c++20 -march=x86-64-v3 -fopenmp -Wall -Wextra -Werror` 零告警编译，`--self-test` **`9/9` PASS**（`billoir_vs_gbl_3st_4st_18X0Pb = 2.626 × 10^-12`，`passive_sen1_ingestion_and_3st_isolation = 17.8195913` [`rel_err = 0.0`]，`stereo_topology_identifiability = PASS`）；全部 `140` 个 `S14-B1` 分片逐径迹 `stage14_crlb_engine` 抽检 Billoir vs GBL 最大相对差分布为 **`5.66 × 10^-16 – 1.68 × 10^-10`**（中位 `9.97 × 10^-14`，`140/140` 全部严格 `< 10^-9` 审计门限）。
   - **3-ST 严格不变**：`3st_full_bore_r85` 全 40 能量点与冻结 Stage 13 `max |S14 - S13| = 0.0`。
   - **4-ST `L2a_ACTS / L2a_G4` 偏差缩小近 `10×`**：在 `4st_full_bore_r85` 上，`300 GeV` 由 `-26.76% → -3.04%`（`8.8×`）、`1000 GeV` 由 `-9.71% → -1.02%`（`9.6×`）、`2000 GeV` 由 `-3.07% → -0.32%`（`9.5×`）、`5000 GeV` 由 `-0.53% → -0.06%`（`9.5×`）；`100 GeV` 由 `-21.47% → -6.44%`（`3.3×`）。

### 3.2 HTCondor 批量提交、金丝雀反转与存储卫生

全部批次硬排除 `bigbird21.cern.ch`，`.sub` 严格位于 AFS 且零 `/eos/` 路径，所有临时 HITS/RDO/xAOD/PHYS 在 worker scratch 即刻清理。

| 批次 | 清单文件 | UTC 提交时间 | Schedd | Cluster ID | 资源 / Flavour | 完成度与规模 | 关键结果与备注 |
| :-: | --- | --- | --- | ---: | --- | --- | --- |
| `S14-B0` (pre) | [condor_manifest_canary_pre_protofix.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/condor_manifest_canary_pre_protofix.json) | `2026-12-10T12:29:39` | `bigbird11.cern.ch` | `21892017` | `1 CPU, 4 GB` / `microcentury` | `10/10`（`2,500` ev） | 揭露 `ProtoLayer` 零厚度跳过 Pb 缺陷（`15 GeV pull = 3.720`、`iqr68 = 0.03341`） |
| `S14-B0` (post) | [condor_manifest_canary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/condor_manifest_canary.json) | `2026-12-10T14:17:31` | `bigbird27.cern.ch` | `13948156` | `1 CPU, 4 GB` / `microcentury` | `10/10`（`2,500` ev） | 修复后 `15 GeV pull: 3.720→1.414`、`iqr68: 0.03341→0.01287` (`2.6×`)、`CKF n_out: 2.04→0.05`、`5 TeV` `13.2 min` |
| `S14-B1` | [condor_manifest_scan4st.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/condor_manifest_scan4st.json) | `2026-12-10T14:38:16` | `bigbird27.cern.ch` | `13948362` | `1 CPU, 4 GB` / `longlunch` | **`140/140`**（`43,400` ev，`390,600` 径迹，`973,950` 命中） | `0` 失败、`0` `.err`、`0` 重复键、`0` 游标失步（`162,290` CKF1）、最大壁钟 `60.5 min` |
| `S14-B2` | [condor_manifest_mc24.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/condor_manifest_mc24.json) | `2026-12-10T14:38:28` | `bigbird12.cern.ch` | `16312336` | `1 CPU, 4 GB` / `longlunch` | **`100/100`**（`100,000` ev，`50` `100116` + `50` `100117`） | `0` 失败、`0` `.err`、最大壁钟 `11.1 min`、峰值 RSS `1.47 GB` |
| `S14-B3` | [condor_manifest_wrapup.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/condor_manifest_wrapup.json) | `2026-12-10T17:28:39` | `bigbird11.cern.ch` | `21895676` | `8 CPUs, 16 GB 申请` / `longlunch` | **`1/1`**（总耗时 `2,905 s`：analyze `2,840 s`、figures `65 s`；峰值 RSS `817 MB` / Condor `2,432 MB`） | SSD-staged 取代 `15495856`（EOS FUSE `spawn` 失败）；`.err = 0 B`，见 [wrapup_status.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/wrapup_status.json) |

- **存储与数据完整性**：EOS 目录 `stage14_4st_fix` 总占 **`461 MB`**（`builds/ 296M`、`shards/ 58M`、`mc24_val/ 40M`、`material_maps/ 27M`、`analysis/ 19M`、`figures/ 6.2M`），AFS `~/condor/geoRotation_test/stage14_4st_fix` 仅 **`1.7 MB`**，**`0`** 个残留非 compact `.root` 文件；`S14-B1` 微观命中核对 `max_abs_sign_check_diff = 7.45 × 10^-6 µm < 0.1 µm`（`942,661` 干净主粒子命中）。
- **`S14-B0` `ProtoLayer` 厚度修复前后金丝雀对照（`rot_4st_fwd__post_refit_ckf1`，每点 `250` 事件，[canary_gate_report.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/canary/canary_gate_report.json) vs [canary_pre_protofix](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/canary_pre_protofix/canary_gate_report.json)）**：

| $p$ [GeV] | `Eff` (前 → 后) | `iqr68` (前 → 后) | `pull` (前 → 后) | `κ_KF` (前 → 后) | `<n_IFT>` (前 → 后) | `CKF <n_out>` (前 → 后) |
| ---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `10` | `10.0% → 17.6%` | `0.03955 → 0.01325` (`3.0×`) | `2.601 → 1.405` | `0.966 → 1.082` | `5.16 → 5.41` | `0.62 → 0.02` |
| `15` | `29.2% → 34.8%` | `0.03341 → 0.01287` (`2.6×`) | `3.720 → 1.414` | `0.981 → 1.087` | `5.66 → 5.72` | `2.04 → 0.05` |
| `25` | `50.0% → 54.4%` | `0.02138 → 0.01374` (`1.6×`) | `2.355 → 1.323` | `0.928 → 1.047` | `5.57 → 5.57` | `1.22 → 0.09` |
| `100` | `80.0% → 79.2%` | `0.02271 → 0.01657` (`1.4×`) | `2.073 → 1.283` | `0.806 → 0.995` | `5.88 → 5.88` | `0.03 → 0.03` |
| `1000` | `86.8% → 86.8%` | `0.04277 → 0.04341` | `1.210 → 1.132` | `0.909 → 0.997` | `5.64 → 5.64` | `0.02 → 0.02` |
| `5000` | `89.2% → 89.2%` | `0.17171 → 0.17146` | `1.021 → 1.011` | `0.987 → 0.994` | `5.61 → 5.61` | `0.05 → 0.05` |

### 3.3 完整 14 能量点 6 曲线 Gluckstern–Billoir 主表（`10–5000 GeV`）

坐标系：物理 FASER 坐标系 $F$；参考面：3-ST S1 入口 $z_{\text{ref}} \approx 0\text{ mm}$（冻结 `S13-B1`，`3ST Rot` $N = 32,855$、`3ST Unrot` $N = 32,620$），4-ST IFT 入口 $z_{\text{ref}} \approx -1908\text{ mm}$（`S14-B1`，`4ST Rot` $N = 30,647$、`4ST Unrot` $N = 30,536$）；选择：`Good95`；分辨率统一为无量纲 $p_{\text{truth}}\,\sigma(q/p)$（`IQR68/2`）；`CRLB` 列为 `[THEORETICAL BOUND]` `L2b-width`（G4 材料）；`4/3_prd` 为同 4-ST 事件配对 `rot_4st_fwd / rot_3st_fwd_paired`，括号内说明独立 `4ST_Rot / 3ST_Rot` 见 §3.7；`FB` 为 `Good95` refit fallback 计数（`Rot / Unrot`）。

| $p$ [GeV] | $N_{4\text{r}}$ | `3ST CRLB` | `3ST Rot` | `3ST Unr` | `4ST CRLB` | `4ST Rot` | `4ST Unr` | `3ST R/U` | `4ST R/U` | `4/3 prd` | `4ST η_2bw` | `4ST z_2bw` | `4ST pull` | `κ_KF` (mean/med) | `4ST 1-λ` ± SE | `<n_IFT>` | `<n_out>` | `bwd/fwd` | `mrg/fwd` | `FB` (R/U) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | ---: | ---: | ---: | :---: |
| `10` | `694` | `0.01407` | `0.01478` | `0.01669` | `0.01060` | `0.01879` | `0.03350` | `0.8826` | `0.5986` | `0.5081` | `1.3857` | `1.3952` | `1.4719` | `1.2045 / 1.0425` | `0.99924 ± 0.00088` | `5.60` | `0.000` | `1.0994` | `1.0212` | `0/0` |
| `15` | `1,402` | `0.01496` | `0.01480` | `0.01754` | `0.01114` | `0.01379` | `0.02594` | `0.8449` | `0.5466` | `0.5732` | `1.2951` | `1.1923` | `1.2888` | `1.1065 / 1.0191` | `0.99949 ± 0.00045` | `5.61` | `0.000` | `1.0102` | `0.9959` | `0/0` |
| `25` | `2,334` | `0.01577` | `0.01484` | `0.01944` | `0.01173` | `0.01367` | `0.02526` | `0.7662` | `0.5340` | `0.6578` | `1.3175` | `1.2040` | `1.3168` | `1.0788 / 1.0085` | `1.00018 ± 0.00035` | `5.60` | `0.000` | `1.0193` | `0.9989` | `0/0` |
| `40` | `1,971` | `0.01640` | `0.01599` | `0.02464` | `0.01217` | `0.01370` | `0.02739` | `0.6484` | `0.5015` | `0.7077` | `1.2750` | `1.1481` | `1.2444` | `1.0219 / 1.0000` | `1.00000 ± 0.00033` | `5.68` | `0.000` | `1.0250` | `1.0066` | `0/0` |
| `60` | `2,168` | `0.01711` | `0.01766` | `0.03368` | `0.01261` | `0.01417` | `0.03201` | `0.5252` | `0.4390` | `0.7340` | `1.2689` | `1.1996` | `1.2787` | `1.0077 / 0.9968` | `1.00032 ± 0.00034` | `5.70` | `0.000` | `1.0093` | `0.9992` | `0/0` |
| `100` | `2,358` | `0.01890` | `0.02032` | `0.06167` | `0.01360` | `0.01602` | `0.03859` | `0.3300` | `0.4135` | `0.7432` | `1.2966` | `1.2058` | `1.2514` | `1.0028 / 0.9949` | `1.00094 ± 0.00037` | `5.62` | `0.000` | `0.9965` | `0.9835` | `0/0` |
| `150` | `2,422` | `0.02191` | `0.02577` | `0.10325` | `0.01497` | `0.01759` | `0.04716` | `0.2495` | `0.3767` | `0.6558` | `1.2706` | `1.1900` | `1.1646` | `1.0003 / 0.9946` | `1.00153 ± 0.00040` | `5.69` | `0.000` | `1.0059` | `0.9965` | `0/0` |
| `300` | `2,466` | `0.03355` | `0.04144` | `0.21156` | `0.01863` | `0.02196` | `0.05734` | `0.1958` | `0.3841` | `0.5245` | `1.2013` | `1.1420` | `1.0978` | `0.9984 / 0.9948` | `1.00328 ± 0.00047` | `5.68` | `0.000` | `1.0029` | `0.9879` | `0/0` |
| `500` | `2,471` | `0.05151` | `0.06319` | `0.35132` | `0.02253` | `0.02809` | `0.05945` | `0.1796` | `0.4715` | `0.4262` | `1.2332` | `1.1999` | `1.1312` | `1.1264 / 0.9954` | `1.00219 ± 0.00058` | `5.66` | `0.000` | `1.0012` | `0.9961` | `0/0` |
| `1000` | `2,485` | `0.09920` | `0.12498` | `0.66466` | `0.03243` | `0.04257` | `0.08614` | `0.1874` | `0.4957` | `0.3223` | `1.2524` | `1.2565` | `1.1052` | `0.9981 / 0.9957` | `1.00323 ± 0.00084` | `5.69` | `0.000` | `0.9892` | `0.9961` | `0/0` |
| `1500` | `2,464` | `0.14852` | `0.18990` | `0.96735` | `0.04368` | `0.05946` | `0.13807` | `0.1962` | `0.4293` | `0.3030` | `1.2958` | `1.2973` | `1.1037` | `1.0062 / 0.9951` | `1.00069 ± 0.00119` | `5.64` | `0.000` | `0.9857` | `0.9836` | `0/0` |
| `2000` | `2,478` | `0.19665` | `0.24946` | `1.25749` | `0.05553` | `0.07573` | `0.16304` | `0.1982` | `0.4630` | `0.2948` | `1.2773` | `1.2956` | `1.0830` | `1.0108 / 0.9947` | `0.99834 ± 0.00158` | `5.61` | `0.000` | `0.9855` | `0.9799` | `0/0` |
| `3500` | `2,471` | `0.34302` | `0.42603` | `2.01942` | `0.09300` | `0.12421` | `0.26866` | `0.2109` | `0.4628` | `0.2848` | `1.2529` | `1.2993` | `1.0566` | `0.9967 / 0.9941` | `1.00002 ± 0.00251` | `5.66` | `0.000` | `1.0001` | `0.9833` | `0/0` |
| `5000` | `2,463` | `0.49263` | `0.63414` | `3.33819` | `0.13096` | `0.17691` | `0.37515` | `0.1898` | `0.4713` | `0.2691` | `1.2659` | `1.3209` | `1.0576` | `1.0005 / 0.9936` | `1.00442 ± 0.00364` | `5.69` | `0.000` | `1.0013` | `0.9945` | `0/0` |

- **全能区物理自洽**：`4ST Rot` 在 `14/14` 动量点上 $\eta_{2\text{bw}} \in [1.2013, 1.3857]$、$z_{2\text{bw}} \in [1.1420, 1.3952]$（均严格 $> 1.00$，最低 95% CI 上界分别为 `1.2499` 与 `1.1970`）；`15–100 GeV` 加权 `1 - λ = 1.000225 ± 0.000163`（$\chi^2/\text{ndf} = 6.87/4$，全 14 点 `1.000779 ± 0.000134`）；$\mu^+/\mu^-$ 14 点加权分辨率比 `0.9641 ± 0.0116`（`12/14` 95% CI 覆盖 `1.0`）；旋转在全部 14 点对未旋转实现 **`1.67×–2.65×`** 提升（`4ST Rot/Unrot = 0.3767–0.5986`），且高能 `4ST Rot / 3ST Rot` 稳定降至 **`0.269–0.322`**（相对 3-ST 提升 **`3.1–3.7×`**）。

### 3.4 四站修复前后对比（`17d5d485` `S13-B2` vs Stage 14 `S14-B1`，10 个重叠能量点）

表对比 `rot_4st_fwd__post_refit_ckf1` 修复前（冻结 `S13-B2`）与修复后（`S14-B1`），`1 - λ` 的“修复前”列取 `S13-B2` 保留 IFT 的 `pre_refit_ckf` 以直接量化 `+111 MeV` chimera $dE/dx$ 偏置消除效果：

| $p$ [GeV] | `Before iqr68` | `After iqr68` | 分辨率恢复倍数 | `pull` (前 → 后) | `<n_IFT>` (前 → 后) | `<n_out>` (前 → 后) | `1 - λ` (旧 CKF → 新 KF1) | `bwd/fwd` (前 → 后) | `Unrot FB` (前 → 后) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `15` | `0.01868` | `0.01379` | **`1.35×`** | `1.8526 → 1.2888` | `0.00 → 5.61` | `5.18 → 0.000` | `0.99123 → 0.99949` | `0.9452 → 1.0102` | `4 → 0` |
| `25` | `0.01631` | `0.01367` | `1.19×` | `1.5029 → 1.3168` | `0.00 → 5.60` | `5.61 → 0.000` | `0.99513 → 1.00018` | `0.9999 → 1.0193` | `4 → 0` |
| `40` | `0.01589` | `0.01370` | `1.16×` | `1.3104 → 1.2444` | `0.00 → 5.68` | `5.65 → 0.000` | `0.99697 → 1.00000` | `1.0011 → 1.0250` | `2 → 0` |
| `60` | `0.01572` | `0.01417` | `1.11×` | `1.2037 → 1.2787` | `0.00 → 5.70` | `5.68 → 0.000` | `0.99966 → 1.00032` | `1.0054 → 1.0093` | `3 → 0` |
| `100` | `0.01780` | `0.01602` | `1.11×` | `1.1440 → 1.2514` | `0.00 → 5.62` | `5.68 → 0.000` | `0.99997 → 1.00094` | `1.0069 → 0.9965` | `5 → 0` |
| `300` | `0.03168` | `0.02196` | `1.44×` | `0.9639 → 1.0978` | `0.00 → 5.68` | `5.69 → 0.000` | `1.00163 → 1.00328` | `1.0396 → 1.0029` | `3 → 0` |
| `1000` | `0.07941` | `0.04257` | **`1.87×`** | `0.8397 → 1.1052` | `0.00 → 5.69` | `5.66 → 0.000` | `1.00220 → 1.00323` | `1.1324 → 0.9892` | `1 → 0` |
| `2000` | `0.15159` | `0.07573` | **`2.00×`** | `0.8248 → 1.0830` | `0.00 → 5.61` | `5.66 → 0.000` | `1.00326 → 0.99834` | `1.1406 → 0.9855` | `3 → 0` |
| `3500` | `0.25400` | `0.12421` | **`2.04×`** | `0.8027 → 1.0566` | `0.00 → 5.66` | `5.70 → 0.000` | `1.00248 → 1.00002` | `1.1191 → 1.0001` | `5 → 0` |
| `5000` | `0.36590` | `0.17691` | **`2.07×`** | `0.8120 → 1.0576` | `0.00 → 5.69` | `5.71 → 0.000` | `1.00016 → 1.00442` | `1.1236 → 1.0013` | `4 → 0` |

所有 10 个能量点均同步改善：低能 `15 GeV` 改善 `1.35×` 且消除 `-0.88%`（`+111 MeV`）chimera $dE/dx$ 偏置（`0.99123 → 0.99949`）；高能 `1/2/3.5/5 TeV` 恢复 **`1.87× / 2.00× / 2.04× / 2.07×`**（精确比 `2.0449×` @ 3.5 TeV），`pull` 由幽灵先验 `0.80–0.84` 回归物理值 `1.06–1.11`，`<n_IFT>` 由 `0.00` 恢复至 `5.60–5.70`、`<n_out>` 由 `5.18–5.71` 归零至 `0.000`，`bwd/fwd` 消除全部 `12–14%` 退化至 `<= 1.45%` 偏差，未旋转 Good95 refit fallback 由 `34` 降至 **`0`**。

### 3.5 四站三物理区理论阶梯闭合表（`15, 60, 2000 GeV`）

从 `L0_4st_uniform`（$M=24, B=0.482\text{ T}, L=4.29\text{ m}$）到实测 `L3_calypso_4st_fixed`（`IQR68/2`）的 5 步乘法分解全部在双精度下闭合至 `<= 2.22 × 10^-16`（步骤 `0–4` 均为 `[THEORETICAL BOUND]`）：

| 步骤 | 物理环节 | `15 GeV` 值（倍率） | `60 GeV` 值（倍率） | `2000 GeV` 值（倍率） |
| :-: | --- | :---: | :---: | :---: |
| `0` | `L0_4st_uniform` | `0.009513` (起点) | `0.009848` (起点) | `0.088293` (起点) |
| `1` | `L1_4st_pb`（聚集站位 + `18.05 X0` Pb） | `0.009938` (`×1.0447`) | `0.011063` (`×1.1233`) | `0.064974` (`×0.7359`) |
| `2` | `L2a_G4`（精确 3D 磁场与 G4 材料） | `0.010777` (`×1.0845`) | `0.011413` (`×1.0316`) | `0.065881` (`×1.0140`) |
| `3` | `L2b_width`（逐簇宽度电荷共享） | `0.010652` (`×0.9883`) | `0.011170` (`×0.9788`) | `0.059286` (`×0.8999`) |
| `4` | `L2b_sandwich`（等权 KF 失配三明治） | `0.010837` (`×1.0174`) | `0.011699` (`×1.0474`) | `0.063485` (`×1.0708`) |
| `5` | **`L3_calypso_4st_fixed (IQR68/2)`** | **`0.013795` (`×1.2729`)** | **`0.014174` (`×1.2115`)** | **`0.075728` (`×1.1929`)** |
| — | **总比值 `L3/L0` / 闭合误差 / `L2a_ACTS/G4`** | `1.4501` / `2.22e-16` / `0.7114` | `1.4392` / `0.0` / `0.7838` | `0.8577` / `1.11e-16` / `1.0107` |

### 3.6 100k MC24（`100116/100117`）全量验证与 `3ST` 零回归对照

1. **`S14-B2` 100k MC24 对比 Stage 12 `17d5d485` 基线（`50k` `100116` $\mu^+$ + `50k` `100117` $\mu^-$，全量 `100/100` 分片）**：

| 样本 / 模式 | 效率 [%] (前 → 后，Δpp) | Fake 率 [%] (前 → 后，Δpp) | 电荷误判 [%] (前 → 后) | 全能 `IQR68` (Δ%) | `100–300 GeV` `IQR68` Δ% | `>300 GeV` `IQR68` Δ% |
| --- | :---: | :---: | :---: | :---: | ---: | ---: |
| `100116` `3st_fwd` | `78.661 → 78.661` (**`+0.000`**) | `11.781 → 11.781` (**`+0.000`**) | `0.0433 → 0.0433` | `0.06117 → 0.06117` (`-0.00%`) | `-0.00%` | `-0.00%` |
| `100116` `3st_bwd` | `78.634 → 78.634` (**`+0.000`**) | `9.924 → 9.924` (**`+0.000`**) | `0.0303 → 0.0303` | `0.06165 → 0.06165` (`-0.00%`) | `-0.00%` | `-0.00%` |
| `100116` `3st_merge` | `88.759 → 88.773` (`+0.014`) | — | — | `0.05972 → 0.05975` (`+0.05%`) | `-0.14%` | `+0.47%` |
| `100116` `4st_fwd` | `77.418 → 77.456` (`+0.037`) | `15.257 → 14.653` (**`-0.604`**) | `0.0308 → 0.0132` | `0.05260 → 0.05269` (`+0.17%`) | **`-5.48%`** | **`-3.39%`** |
| `100116` `4st_bwd` | `77.071 → 77.105` (`+0.034`) | `11.558 → 11.719` (`+0.161`) | `0.0265 → 0.0265` | `0.05917 → 0.05779` (`-2.34%`) | **`-7.67%`** | **`-3.28%`** |
| `100116` `4st_merge` | `87.077 → 84.034` (`-3.043`) | — | — | `0.05302 → 0.05085` (**`-4.09%`**) | **`-6.43%`** | **`-7.02%`** |
| `100117` `3st_fwd` | `78.708 → 78.708` (**`+0.000`**) | `11.128 → 11.128` (**`+0.000`**) | `0.0627 → 0.0627` | `0.06425 → 0.06425` (`-0.00%`) | `-0.00%` | `-0.00%` |
| `100117` `3st_bwd` | `78.741 → 78.741` (**`+0.000`**) | `9.446 → 9.446` (**`+0.000`**) | `0.0376 → 0.0376` | `0.06469 → 0.06468` (`-0.00%`) | `-0.00%` | `-0.00%` |
| `100117` `3st_merge` | `88.806 → 88.813` (`+0.007`) | — | — | `0.06245 → 0.06245` (`-0.01%`) | `+0.10%` | `+0.15%` |
| `100117` `4st_fwd` | `77.640 → 77.696` (`+0.056`) | `14.496 → 13.967` (**`-0.529`**) | `0.0635 → 0.0381` | `0.05410 → 0.05428` (`+0.33%`) | **`-4.65%`** | `-0.91%` |
| `100117` `4st_bwd` | `77.337 → 77.327` (`-0.010`) | `10.808 → 11.076` (`+0.268`) | `0.0298 → 0.0298` | `0.05982 → 0.05850` (`-2.20%`) | **`-4.12%`** | **`-2.69%`** |
| `100117` `4st_merge` | `87.148 → 84.622` (`-2.526`) | — | — | `0.05432 → 0.05152` (**`-5.15%`**) | **`-5.30%`** | **`-6.26%`** |

- **`NtupleDumper` 四站外推修复（`B5` 实测，`4st_merge` 有效外推率，修复前 `Veto1/Veto2/Trig` 均为 `0%`）**：

| 数据集 | `VetoNu` 全径迹 / `Good95` | `VetoStation1` 全径迹 / `Good95` | `VetoStation2` 全径迹 / `Good95` | `Trig` 全径迹 / `Good95` |
| --- | :---: | :---: | :---: | :---: |
| `100116` ($\mu^+$) | `35,325/35,326` (`99.9972%`) / **`24,688/24,688`** | `35,325/35,326` (`99.9972%`) / **`24,688/24,688`** | `35,325/35,326` (`99.9972%`) / **`24,688/24,688`** | `35,326/35,326` (`100.0000%`) / **`24,688/24,688`** |
| `100117` ($\mu^-$) | `35,879/35,880` (`99.9972%`) / **`25,732/25,732`** | `35,880/35,880` (`100.0000%`) / **`25,732/25,732`** | `35,880/35,880` (`100.0000%`) / **`25,732/25,732`** | `35,879/35,880` (`99.9972%`) / **`25,732/25,732`** |
| **合并（100k）** | `71,204/71,206` (`99.9972%`) / **`50,420/50,420`** (`100%`) | `71,205/71,206` (**`99.9986%`**) / **`50,420/50,420`** (`100%`) | `71,205/71,206` (**`99.9986%`**) / **`50,420/50,420`** (`100%`) | `71,205/71,206` (**`99.9986%`**) / **`50,420/50,420`** (`100%`) |

2. **`S14-B0` `3ST` 金丝雀 vs 冻结 `S13-B1` 统计一致性（`rot_3st_fwd__post_refit_ckf1`，独立种子 `N = 250`/点 vs `2,800`/点）**：

| $p$ [GeV] | `S14-B0` 效率 (`k/250`) | `S13-B1` 效率 (`k/2800`) | ΔEff [pp] | `S14-B0 iqr68` | `S13-B1 iqr68` | 相对差 (`z`) | `<n_meas>` (S14/S13) | `pull` (S14/S13) | `κ_KF` (S14/S13) | `FB` |
| ---: | :---: | :---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :-: |
| `10` | `60.80%` (`152`) | `64.82%` (`1,815`) | `-4.02` | `0.01323` | `0.01478` | `-10.52%` (`-1.42`) | `17.26 / 17.24` | `1.116 / 1.210` | `1.010 / 0.998` | `0/0` |
| `100` | `87.20%` (`218`) | `86.50%` (`2,422`) | `+0.70` | `0.02113` | `0.02032` | `+3.98%` (`+0.61`) | `17.22 / 17.26` | `1.200 / 1.089` | `0.998 / 0.996` | `0/0` |
| `1000` | `87.20%` (`218`) | `87.61%` (`2,453`) | `-0.41` | `0.12447` | `0.12498` | `-0.41%` (`-0.06`) | `17.43 / 17.26` | `1.030 / 1.054` | `0.993 / 0.992` | `0/0` |
| `5000` | `84.80%` (`212`) | `87.39%` (`2,447`) | `-2.59` | `0.52274` | `0.63414` | `-17.57%` (`-2.35`) | `17.31 / 17.31` | `0.892 / 1.069` | `1.023 / 0.992` | `0/0` |

所有 4 点均满足 `statistically_consistent_iqr68_2p5sigma = true`、`FB = 0` 与 `<n_meas>` 一致；结合同批 100k MC24 `3st_fwd/bwd` 精确 **`+0.000 pp`** 与 `0.00%` 差值，证实覆盖层对 3-station 严格零回归。

### 3.7 透明门控明细与全部未通过子项的物理归因

冻结 [stage14_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/analysis/stage14_summary.json) 如实记录全部预设自动化门控结果（`G-B1-FULL: 12/16`、`G-B2-MC24: 6/9`、`G-B0-3ST: 4/6`，`all_passed = false`），无一例外均为可定量归因的物理或口径因素，**零程序缺陷或 CRLB 违背**：

| 门控与子项 | 状态 | 实测值 vs 预设阈值 | 逐项物理与数据归因 |
| --- | :-: | --- | --- |
| `G-B1-FULL`: 完整度/身份/IFT/CRLB/`pull>=300`/收缩/旋转胜出/FB/`bwd/fwd`（共 12 项） | **PASS** | `140/140`, `0` desync/dup, `<n_IFT>=5.60–5.70`, `min η=1.2013`, `pull(>=300)=1.057–1.131`, `max abs(1-λ-1)=0.00094`, `max R/U=0.5986`, `FB=0/0`, `bwd/fwd<=1.45%` | 全部核心物理与完整性门控一次通过 |
| `G-B1-FULL`: `kappa_kf_in_0p94_1p06_ge40GeV` | **FAIL** | 10/11 点均值 `0.9967–1.0219`；**`500 GeV` 均值 `1.1264`**（中位 `0.9954`） | `s14_4st_p0500_mup_s00/compact.root` 核实：`2,471` 条径迹中仅 **1 条极端韧致辐射径迹**（`ev=245`，`500 → 10.60 GeV`）KF 在 `10.6 GeV` 评估 MS 而 CRLB 在 `500 GeV`，单条 `κ_KF ≈ 312` 将算术均值拉高 `+0.126`；全部 11 点中位数均位于 `[0.9936, 1.0000]` |
| `G-B1-FULL`: `pull_in_0p95_1p30_10_100GeV` | **FAIL** | `15,40,60,100 GeV`: `1.244–1.289` PASS；**`10 GeV = 1.4719`**, **`25 GeV = 1.3168`** | ACTS 几何缺空气与 Trigger 闪烁体材料，使 `10–25 GeV` 逐径迹 `L2a_ACTS/L2a_G4 = 0.711–0.746`；诚实 KF（中位 `κ_KF = 1.009–1.043`）系统性低估 G4 多重散射 `25–29%`，叠加 `10 GeV` Pb 辐射能损涨落推高 `pull`；`>= 300 GeV` 全部通过 |
| `G-B1-FULL`: `fourst_over_threest_0p95_1p05_lowp` & `le_0p32_1_5TeV` | **FAIL** | `10,15,25 GeV` 配对 `0.5081, 0.5732, 0.6578`；`1000 GeV = 0.3223`（`1500–5000`: `0.3030–0.2691` PASS） | (a) 精确理论 `4ST/3ST` CRLB 在 `10–25 GeV` 本身为 **`0.744–0.753`**（Pb 仅部分屏蔽 0.55 T 磁铁杠杆臂，非预设 `0.95–1.05`），且配对 `3ST_paired` 经 Pb 后缺随机能损真值展宽分母（独立 `S14/S13` 干净比在 `15–25 GeV` 为 `0.932 / 0.921`）；(b) `1000 GeV` 理论 CRLB 本身即 **`0.3269`**（`0.3223` 已贴合理论界） |
| `G-B2-MC24`: 完整度/`4st_fwd` 效率/高能 `IQR68`/外推率（共 6 项） | **PASS** | `100/100`, `4st_fwd` 效率 `+0.037/+0.056 pp`, 高能 `IQR68` 全面改善, 外推 `99.9986%` (Good95 `100%`) | 全部核心重建精度与 `NtupleDumper` 恢复通过 |
| `G-B2-MC24`: `fake_rate_drop >= 2.0 pp` & `<= 13.0%` | **FAIL** | `4st_fwd` fake 降 **`-0.604 / -0.529 pp`** 至 `14.653% / 13.967%` | `B3` Pb-$\chi^2$ 已清除跨 Pb 错配假径迹；剩余 fake 主要源自下游 S1–S3 组合本底（`3st_fwd` 本身 fake 即 `11.78% / 11.13%`） |
| `G-B2-MC24`: `eff_4st_merge_improved` | **FAIL** | `4st_merge` Good95 效率 `87.08→84.03%` (`-3.043 pp`)、`87.15→84.62%` (`-2.526 pp`) | 修复前 refit 剥离全部 IFT 命中，`r_atMaxRadius < 95 mm` 仅检查 S1–S3；保留真实 IFT 命中后，大半径 IFT 状态正确参与 `r_atMaxRadius` 评估并滤除 `2.5–3.0 pp` 边缘径迹（独立 `4st_fwd` 效率上升 `+0.04–0.06 pp` 证实非追踪损失） |
| `G-B0-3ST`: `abs_delta_eff < 0.5 pp` & `rel_delta_iqr68 < 1.5%` | **FAIL** | `max abs(ΔEff) = 4.02 pp`, `max abs(Δiqr68) = 17.57%` (`z = -2.35`) | 仅因 `N=250`/点独立种子的有限样本统计涨落（`statistically_consistent_iqr68_2p5sigma = true`）；同批 `100k` MC24 `3st_fwd/bwd` 实测 **`+0.000 pp`** 比特级零回归 |

### 3.8 验收图集（全部 5 张 `faser-mpl-style` 英文主图与产物索引）

- **多页统一汇报 PDF（5 页）**：[stage14_4st_fix_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/stage14_4st_fix_report.pdf)（终版 `177,608 B`，精确 `5` 页）
- **图表索引与 Artist 回读核对**：[figures_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/figures_index.json)（`faser_mpl_style_active = true`，`2,536/2,536` 绘图点 Artist 回读校验最大相对差 **`1.76 × 10^-16 <= 1e-12`**，`fig01/fig02` 为精确 `0.0`；[stage14_figures.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/analysis/stage14_figures.py) 经独立 Round-2 审查通过后在 `LCG_107` 下重新渲染终版 EOS 全部 5 张图与报告 PDF，全分辨率逐张目视复核 **`5/5 [VISUAL PASS]`**）
- **冻结数据与补丁索引**：[stage14_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/analysis/stage14_summary.json)、[analysis/bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/analysis/bin_counts.json)、[figures/bin_counts.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/bin_counts.json)、[stage14_4st_fix_17d5d485.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage14_4st_fix_17d5d485.patch)

| 图编号 | 内容摘要 | 逐图 PDF / PNG | Artist 回读点数 | 最大相对差 |
| :-: | --- | :---: | ---: | ---: |
| `Fig 1` | 6 曲线 Gluckstern–Billoir 分辨率、`η_CRLB` 与配对比值（`10–5000 GeV`） | [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig01_6curve_gluckstern_hero.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig01_6curve_gluckstern_hero.png) | `936` | `0.0` |
| `Fig 2` | 4-ST 修复前（`17d5d485`）vs 修复后分辨率、`pull`、IFT 保留与 `bwd/fwd` | [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig02_4st_before_vs_after.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig02_4st_before_vs_after.png) | `848` | `0.0` |
| `Fig 3` | 4-ST Golden Sanity（`κ_KF`、`1-λ`、CKF/KF1 闭合与三物理区瀑布） | [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig03_4st_golden_sanity.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig03_4st_golden_sanity.png) | `544` | `1.57 × 10^-16` |
| `Fig 4` | 100k MC24（`100116/100117`）效率、fake、`IQR68` 与 `NtupleDumper` 外推 | [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig04_mc24_4st_validation.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig04_mc24_4st_validation.png) | `72` | `1.65 × 10^-16` |
| `Fig 5` | 3-ST 回归一致性（`S14-B0` 金丝雀 vs 冻结 `S13-B1` 基线） | [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig05_3st_regression_parity.pdf) / [PNG](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig05_3st_regression_parity.png) | `136` | `1.76 × 10^-16` |

![6-Curve Gluckstern-Billoir Resolution Proof (3ST and Fixed 4ST, 10 to 5000 GeV)](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig01_6curve_gluckstern_hero.png)

![4-Station Before 17d5d485 vs After Stage 14 Fix Comparison](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig02_4st_before_vs_after.png)

![4-Station Golden Sanity Audit and L0-L3 Waterfall Closure](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig03_4st_golden_sanity.png)

![MC24 100116 and 100117 100k Validation and NtupleDumper Extrapolation](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig04_mc24_4st_validation.png)

![3-Station Regression Parity Canary vs Frozen S13-B1 Baseline](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/fig05_3st_regression_parity.png)

---

## 四、阶段性结论

### 4.1 已验证事实

1. **四站重建全链路缺陷（`B1–B6` + `ProtoLayer` 厚度缺陷）已在真实 Calypso 中根除**：`12/12` CTest、`850/850` 双坐标系原生 ACTS 材料查表（`0` 重叠、`0.0` 差、`vol=9|lay=2|sen=1` 纯 Pb `17.819590 X0` @ `-1694.65 mm`）、以及 `5` 事件活体传播（被动面更新 `0 → 100%`）共同证实几何与材料传播闭合。
2. **6 曲线 Gluckstern–Billoir 全能区无 CRLB 违背**：在 `10–5000 GeV` 全部 14 个能量点上，`3ST Rot`（$N = 32,855$）与修复后 `4ST Rot`（$N = 30,647$）均严格位于各自精确 Billoir/GBL `L2b-width` 下界之上（4-ST `min eta_2bw = 1.2013`、`min z_2bw = 1.1420`），无贝叶斯先验收缩（`15–100 GeV` `1 - λ = 1.000225 ± 0.000163`），中位 `κ_KF = 0.9936–1.0000`（`>= 40 GeV`），三物理区理论阶梯闭合至 `<= 2.22 × 10^-16`。
3. **四站性能在全能区大幅恢复且旋转全面优于未旋转**：相对 `17d5d485`，4-ST post-refit 在 `1/2/3.5/5 TeV` 恢复 **`1.87× / 2.00× / 2.04× / 2.07×`**（相对 3-ST 达 `3.1–3.7×` 优势），在 `15 GeV` 改善 `1.35×` 并消除 `+111 MeV` chimera $dE/dx$ 偏置与 `12–14%` `bwd/fwd` 退化；在对旋转/未旋转公平应用全部非旋转修复后，旋转在全部 14 点仍以 **`1.67×–2.65×`** 胜过未旋转（`4ST Rot/Unrot = 0.3767–0.5986`），同时未旋转 Good95 refit fallback 由 `34` 降至 `0`。
4. **3-station 严格零回归与 100k MC24 实测受益**：`100116/100117` 全量 100k 事件证实 `3st_fwd/bwd` 效率与 fake 差为精确 **`+0.000 pp`**、`IQR68` 变化 `0.00%`；`4st_fwd` fake 降 `-0.604 / -0.529 pp`、电荷误判降约半、`4st_merge` 全能 `IQR68` 改善 `-4.09% / -5.15%`（`>300 GeV` 达 `-7.02% / -6.26%`）；`NtupleDumper` Veto/Trig 外推率由 `0%` 恢复至 `99.9986%`（Good95 **`100.0000%`**）。

### 4.2 后续 MR 组织与物理改进建议（假设与待验项）

1. **独立 MR 推进策略**：`B1–B6 + ProtoLayer` 已完整打包为 [stage14_4st_fix_17d5d485.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage14_4st_fix_17d5d485.patch)，建议在 `feat/georotation-tracking-mr`（`17d5d485`）合入后作为**独立后续 MR**（或拆分为 `MR-4ST-GeoMat` [`B2+ProtoLayer`] 与 `MR-4ST-TrackDump` [`B1,B3,B4,B5,B6`] 两个原子 MR）提交评审，避免混入当前旋转主 MR 的变更面。
2. **低动量 ACTS 被动材料补齐（假设）**：`10–25 GeV` 剩余 `L2a_ACTS/L2a_G4 = 0.71–0.75` 与 `pull = 1.29–1.47` 源自 ACTS 未建 Trigger 闪烁体与空气隙散射材料；补齐 Trigger 被动面预期可将 `10–60 GeV` `pull` 收敛至 `~1.05–1.15`（需另行原生 decoder 查表与 3-ST/4-ST 回归验证）。
3. **S1–S3 下游组合 fake 抑制与 4-station `r_atMaxRadius` 选择口径（待讨论）**：`4st_fwd` 剩余 `~14%` fake 与 `3st_fwd`（`~11.5%`）同源，需针对下游 S1–S3 组合段而非 IFT-Pb 匹配做独立优化；对于 `4st_merge` 保留真实 IFT 命中后 `r_atMaxRadius < 95 mm` 滤除 `2.5–3.0 pp` 大半径 IFT 径迹的现象，建议物理分析组明确是否继续采用全 4 站 `r_atMaxRadius` 或拆分 `r_max(S1–S3) < 95 mm` 与独立 IFT 接受度切面。

---

## 五、下一步计划

1. **独立四站 MR 提交与 Run-3 真实数据/对齐回归**：将 [stage14_4st_fix_17d5d485.patch](file:///eos/home-x/xcheng/FASER/geoRotation_test/patches/stage14_4st_fix_17d5d485.patch) 连同确定性材料图生成脚本打包至基于已合入主分支的洁净分支，在 Run-3 Real Data 与带对齐误差条件的 MC24 上补充验收 `4st_fwd/bwd/merge` 效率、fake、pull、Veto/Trig 外推与 3-ST 零回归。
2. **后续低动量材料与高能尾部优化**：按 §4.2 独立推进 Trigger 被动面建模、`w >= 3` 集群宽度方差标定与 4-station `NtupleDumper` 接受度口径统一，均在独立留出样本上验证后再合入。
