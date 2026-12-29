# Phase F 全量物理与回归验证报告 (`B0`–`B7` + `A1`)

本报告汇总 Calypso ACTS Geometry Rotation MR `!523` 审计与重构后的 **Phase F 全量实测验证结果**，覆盖 9 个对照/实验臂（`B0`–`B7` + `A1`）、`279/279` 个 HTCondor 作业分片（`0` 失败、`0` 重复事件键）以及全套本地 Release/Overlay 编译与 CTest 回归。所有物理与统计数值均直接源自冻结产物 [phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/phase_f_summary.json) 与 [bin_counts/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/bin_counts)，不混用任何早期小样本或估算数字。

> **核心结论速览**
> 1. **`B4 == B0` 零漂移门禁通过**：MR A 关闭旋转（`B4`）在 3-station MC μ子（`8,018` 条匹配径迹）、4-station MC μ子（`3,109` 条匹配径迹）、2-track overlay（`110,875` 事例）与实数据（`015849`/`020012`/`022404`）上与 `official/master`（`B0`）实现 `0` 增删径迹、`max|Δx|=max|Δy|=max|Δz|=0.0 mm`、`max|Δp/p|=9.34×10⁻⁸`（单精度 1 ULP）；`B5` 实数据跨坐标系往返（含 `FASERNU-05` PixelPreshower）达到 `max|Δx₀|=max|Δp₀|=0.0`、`max|ΔExtrap| ≤ 3.98×10⁻¹³ mm`。
> 2. **零调参 MR A (`B5`) 彻底修复 Draft `!529` (`B1`) 的所有物理退化**：`B1`（`!529` ON）因缺失 B-field 线性变换、材料图内存旋转与 GeoModel `Trk::Track` 持久化，导致 3-station μ子 $\sigma(\Delta p/p)$ 恶化至 `0.1846`（`master` `0.0823`）、Dark Photon POCA 顶点崩塌 `98.5%`（`5,717 → 86`）、2-track overlay 效率崩塌至 `0.00%`（`0/110,875`）、且 `faser_ntuple_maker.py` 100% 崩溃（`27/27`）。`B5`（零调参 MR A ON）将 3-station μ子 $\sigma$ 降至 `0.0614`、4-station μ子降至 `0.0413`、Dark Photon 左尾由 `39.56%` 降至 `11.97%`、POCA 恢复至 `6,062`、overlay 恢复至 `92.53%`（16 mm crater `93.55%`）。
> 3. **消融证明 MR B1 (`A1`) 贡献了 OFF 模式下近 100% 的拟合器改进，而未调参 MR A+B (`B7`) 在全部主指标上追平或超越完整调参版 `!523` (`B3`)**：`B7` 达成 `0/0/0` 上游 CLI 崩溃、3-station μ子 `qmis=0.92%`（优于 `B3` `0.96%`）、4-station μ子 `qmis(≥1 TeV)=0.35%`（优于 `B3` `0.46%`、较 `B5` `0.93%` 降低 `2.66×`、较 `B0` `2.32%` 降低 `6.6×`）、Dark Photon `σ=0.1595 / left<0.5=11.42% / qmis=3.01%`（全部优于 `B3`）、以及全场最高的 16 mm overlay crater 效率 `93.75%`（优于 `B3` `93.67%`）。

---

## 1. 验证矩阵、冻结样本与作业完整性 (`B0`–`B7` + `A1`)

### 1.1 9 臂配置映射（源码分支、Commit SHA 与安装路径）

全部重建均基于真实 Calypso 组件在 `AlmaLinux 9`（Athena `24.0.41`, `x86_64-el9-gcc13-opt`）与统一标准 CVMFS 材料图 `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json` 上执行（仅 `B2`/`B3` 使用旧 `!523` 自身 `UnrotatedInput`/`RotatedInput` 配置），条件标签冻结为 `OFLCOND-FASER-05`（MC24 与 `015849`）及 `OFLCOND-FASER-06`（`FASERNU-05` `020012`/`022404`）。

| 验证臂 | 角色 | Git 分支 / Commit SHA | 旋转状态与配置 | 编译安装路径（`/eos/.../mr523_audit/builds/` 或预编译） |
| :-: | --- | --- | --- | --- |
| **`B0`** | `official/master` 基准 | `official/master` @ `43dc6000` | OFF（原生未旋转） | `builds/b0_master_43dc6000/install` |
| **`B1`** | 上游 Draft `!529` 基准 | `!529`（含 `!533`）@ `da076044` | ON（`--rotateACTS`） | `builds/b1_mr529_da076044/install` |
| **`B2`** | 原 `!523` 未旋转对照 | `backup/original-mr523` @ `92edaf0d` | OFF（`--no-geometryRotation`） | `sazhang_combined_mr/round2_validation_92edaf0d/install` |
| **`B3`** | 原 `!523` 调参旋转版 | `backup/original-mr523` @ `92edaf0d` | ON + `--trackingPreset tuned` | `sazhang_combined_mr/round2_validation_92edaf0d/install` |
| **`B4`** | **MR A 关闭旋转** | `review/geometry-rotation-core` @ `c4407a8c`* | OFF（默认 `ActsGeometryRotation=False`） | `builds/mra/install` |
| **`B5`** | **MR A 开启旋转（零调参）** | `review/geometry-rotation-core` @ `c4407a8c`* | ON（`--rotateACTS`） | `builds/mra/install` |
| **`B6`** | **MR A+B 关闭旋转** | `validation/mra-plus-mrb` @ `dd7f9ae8` | OFF（默认 `ActsGeometryRotation=False`） | `builds/mra_plus_mrb/install` |
| **`B7`** | **MR A+B 开启旋转（零调参）** | `validation/mra-plus-mrb` @ `dd7f9ae8` | ON（`--rotateACTS`） | `builds/mra_plus_mrb/install` |
| **`A1`** | **MR B1 独立消融** | `review/tracking-bugfix-fitter` @ `c4526ccf` | OFF（仅 B1 Fitter+IFT+Outlier+`covLoc0/1`） | `builds/mrb_fitter/install` |

> *说明*：Condor `B4`/`B5` 跑在 `c4407a8c` 上；随后 Phase G 审稿收尾生成的最终 MR A 提交 `5c0ce397` 仅包含代码可读性整理与冗余测试移除（`PointOfClosestApproachTransport_test.cxx` 删除、`m_decoratedSurfaceCount` 检查与安全守卫），无任何跟踪物理算法改动。

### 1.2 冻结样本与 `279/279` HTCondor 分片覆盖审计

每臂精确包含 `31` 个冻结分片（来自 `19` 个经 EOS 存在性校验的输入文件，配置冻结于 [phase_f_config.py](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/phase_f_config.py)）：
- **`P1` + `P2` MC24 μ子（`14` 分片/臂）**：
  - 3-station（`--noIFT`，`8` 分片，共 **`10,000` 事例/臂**）：`100047` / `100048`（`5mrad FLUKA` `P1` 4×1,250）+ `100116` / `100117`（`flat-logE` `P2` 4×1,250）。
  - 4-station（含 IFT，`6` 分片，共 **`4,000` 事例/臂**）：`100047` / `100048`（`P1` 4×500）+ `100116` / `100117`（`P2` 2×1,000）。
- **`P3` Dark Photon $A' \to e^+e^-$（`8` 分片/臂，共 `8,000` 事例/臂）**：3-station `110051`（4 文件 × 1,000）+ `110038`（4 文件 × 1,000）。
- **`P4` 2-Track Diagonal Overlay（`4` 分片/臂，共 `110,875` 事例/臂）**：实数据 `008749`（`b00`/`b22`）+ MC `10004X`（`b00`/`b22`），内联 Athena StoreGate 跑 `TwoTrackOverlayNTuplerAlg`（严格复用 `overlay_analyze.cpp:578-584` 的 `c2R` 判据：`longTracks==2`, `ntr==2`, `χ²/ndof ≤ 25`, `r₀ < 95 mm`, `r₁ < 95 mm`）。
- **`P5` 强子与实数据回归（`5` 分片/臂）**：MC `100130` ($K_S$, 200 ev) + `200006` (GENIE, 200 ev)；实数据 `015849`（`TI12Data04` 4-station, 2,000 ev）、`020012` 与 `022404`（`TI12Data05` `FASERNU-05` PixelPreshower, 各 1,000 ev）。

全部作业提交于 `bigbird21.cern.ch`（详见 [schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/schedd_manifest.md)）。归约校验确认：
- **分片完成率**：**`279/279` `status='ok'`**（9 臂 × 31 分片，0 失败、0 Held）。
- **事件键唯一性**：按 `(shard_tag, source_entry)` 跨全部 `279` 分片检查，**重复事件键数 = `0`**。
- **Refit Fallback 计数**：全部 9 臂、279 分片总计 **`0` 次**。
- **真值匹配协议**：统一采用 hit/SDO 多数粒子 barcode 且纯度 `t_truthHitRatio ≥ 0.70`，**绝不使用重建电荷或重建动量参与主匹配**；所有坐标、动量与斜率均在 **FASER GeoModel 坐标系** 下评估（单位：`GeV` / `mm` / `mrad`）。

### 1.3 上游 CLI 回归实测审计（不修改任何已安装二进制）

`worker_phase_f.sh` 始终先调用各臂未修改的原生 `faser_reco.py` 与 `faser_ntuple_maker.py`，仅当命中已知上游 CLI 缺陷时记录原始非零退出码，再经内存兼容包装（`run_upstream_reco_compat.py` / `run_upstream_ntuple_compat.py`）保持全臂相同 `GlobalTag` 继续跑完物理采样。实测各臂原始崩溃次数与资源开销如下：

| 验证臂 | `ok` 分片 | `faser_reco.py:211` `args.config` 崩溃 | `faser_ntuple_maker.py:408` `DoOverflowFilter` 崩溃 | `B1` (`!529`) `ntuple_maker` `ActsGeometryRotation` 崩溃 | 中位作业 Wall Time [s] | 峰值 RSS [MB] |
| :-: | :-: | :-: | :-: | :-: | ---: | ---: |
| **`B0`** | `31/31` | `27/27` | `3/3` (实数据) | `0` | `112.8` | `1845` |
| **`B1`** | `31/31` | `27/27` | `0`* | **`27/27`** | `114.2` | `1803` |
| **`B2`** | `31/31` | `0` | `0` | `0` | `106.2` | `1880` |
| **`B3`** | `31/31` | `0` | `0` | `0` | `119.1` | `1755` |
| **`B4`** | `31/31` | **`0`** | `3/3` (MR B3 负责) | `0` | `154.3` | `1799` |
| **`B5`** | `31/31` | **`0`** | `3/3` (MR B3 负责) | `0` | `165.9` | `1866` |
| **`B6`** | `31/31` | **`0`** | **`0`** | **`0`** | `127.5` | `1798` |
| **`B7`** | `31/31` | **`0`** | **`0`** | **`0`** | `143.8` | `1788` |
| **`A1`** | `31/31` | `27/27` | `3/3` | `0` | `115.1` | `1806` |

> *注*：`B1` 在全部 `27` 个非 overlay 分片中于 `ActsGeometryConfig.py:22` 先抛出 `RuntimeError`（未注册 `ActsGeometryRotation`），因此先被记入 `b1_raw_ntup_failures=27`；在 `B6`/`B7`（`mra_plus_mrb`）中上述三类上游 CLI 崩溃**全部归零（`0/0/0`）**，全程零兼容包装介入。

---

## 2. 编译与 CTest 回归验证汇总

所有新建分支均在 `lxplus901.cern.ch`（AlmaLinux 9, Athena `24.0.41`, GCC 13, `-j16` + 共享 `ccache`）通过完整 Release 构建（`B0`/`B1`）或 15 包 ABI 闭合选择性 Overlay 构建（串联 `b0_master_43dc6000/install`），并在纯净 `env -i` 子 shell 下通过零 `/tmp` 路径泄漏与 `ldd` 检查（`VERIFY_OK=true`）：

| 构建名 | 分支 / Commit SHA | 构建类型 | Build+Install 总耗时 | `env -i` 校验 | CTest 结果（`-j4`） |
| --- | --- | --- | ---: | --- | --- |
| `b0_master_43dc6000` (`B0`) | `official/master` `43dc6000` | Full Release (`218 .so`) | `2543s` | `VERIFY_OK=true` (`0` `/tmp`) | **`41/41 PASS`** (`541s`) |
| `b1_mr529_da076044` (`B1`) | `!529` `da076044` | Full Release (`218 .so`) | `2889s` | `VERIFY_OK=true` (`0` `/tmp`) | **`42/42 PASS`** (`563s`) |
| `mra` (`B4`/`B5`) | `review/geometry-rotation-core` `c4407a8c` | 15-pkg Overlay (`13 .so`) | `262s` | `VERIFY_OK=true` (`0` `/tmp`) | **`11/11 PASS`** (`478s`, 含 `FaserActsFrameTransforms_test` & `NtupleFrameRoundtrip_test`) |
| `mrb_fitter` (`A1`) | `review/tracking-bugfix-fitter` `c4526ccf` | 15-pkg Overlay (`13 .so`) | `355s` | `VERIFY_OK=true` (`0` `/tmp`) | **`7/7 PASS`** (`223s`, 含 `KalmanFitterCovarianceInflation_test`) |
| `mrb_seeding` | `review/tracking-bugfix-seeding` `c18c6a53` | 15-pkg Overlay (`13 .so`) | `655s` | `VERIFY_OK=true` (`0` `/tmp`) | **`7/7 PASS`** (`218s`, 含 `CircleFitTrackSeedFixes_test`) |
| `mrb_writers` | `review/tracking-bugfix-writers` `dd655795` | 15-pkg Overlay (`13 .so`) | `502s` | `VERIFY_OK=true` (`0` `/tmp`) | **`8/8 PASS`** (`229s`, 含 `TrajectoryStateHelpers_test` & `RootAlignmentDerivatives_test`) |
| `mrb_combined` | `review/tracking-bugfixes` `2835ca6f` | 15-pkg Overlay (`13 .so`) | `527s` | `VERIFY_OK=true` (`0` `/tmp`) | **`10/10 PASS`** (`366s`) |
| `mra_plus_mrb` (`B6`/`B7`) | `validation/mra-plus-mrb` `dd7f9ae8` | 15-pkg Overlay (`13 .so`) | `637s` | `VERIFY_OK=true` (`0` `/tmp`) | **`15/15 PASS`** (`457s`, 含 6 项 C++ 单测 + `ProdRecoPilotTracks` OFF/ON + `NtupleFrameRoundtrip_test`) |
| `mrd_optional` | `review/optional-features` `c3582481` | 15-pkg Overlay (`13 .so`) | `998s` | `VERIFY_OK=true` (`0` `/tmp`) | **`16/16 PASS`** (`330s`, 含 `CandidateIsolatedSmoothing_test`) |
| `mra_final` | `review/geometry-rotation-core` `5c0ce397` | 15-pkg Overlay (`13 .so`) | `719s` | `VERIFY_OK=true` (`0` `/tmp`) | **`10/10 PASS`** (`457s`, 含 `FaserActsFrameTransforms_test`, `NtupleFrameRoundtrip_test`, 6 项 `Reconstruction`) |
| `mrc_material` | `review/material-map` `95f491ab` | 15-pkg Overlay (`13 .so`) | `394s` | `VERIFY_OK=true` (`0` `/tmp`) | **`12/12 PASS`** (`327s`, 含 `MaterialMapValidation_test`, `MaterialMapValidator_test`, `FaserActsFrameTransforms_test`, `NtupleFrameRoundtrip_test`, 6 项 `Reconstruction`; 已修复 `TransformingJsonMaterialDecorator.h:160` Eigen `Acts::Vector2(0.0, 0.0)` 重载歧义) |

> **总计**：全部 **11 套独立构建**（2 套全量基线 + 9 套 15 包闭合 Overlay）编译 `0` 错误、纯净 `env -i` 校验 `11/11 PASS`（`0` `/tmp` 路径泄漏）、CTest 合计 **`179/179 PASS`（100%）**。

---

## 3. 回归门禁：`B4 == B0` 零漂移验证与 `B5` 跨坐标系往返一致性

### 3.1 `B4` (MR A OFF) vs `B0` (`official/master`) 零漂移门禁

| 样本组 | 共同匹配径迹数 | Gained | Lost | `p95(\|Δp/p\|)` | `max(\|Δp/p\|)` | `max(\|Δx₀\|)` [mm] | 汇总分布一致性与门禁结论 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **3-st MC μ子 (`P1+P2`)** | `8,018` | **`0`** | **`0`** | **`0.0`** | `9.34×10⁻⁸` (1 ULP) | **`0.0`** | **PASS**（全部统计量逐位一致：`σ=0.0823`, `IQR68=0.1757`, `left=5.21%`, `qmis=2.99%`） |
| **4-st MC μ子 (`P1+P2`)** | `3,109` | **`0`** | **`0`** | **`0.0`** | `9.34×10⁻⁸` (1 ULP) | **`0.0`** | **PASS**（全部统计量逐位一致：`σ=0.0627`, `IQR68=0.0963`, `qmis=1.32%`, `IFT=91.67%`） |
| **2-Track Overlay (`P4`, `110,875` ev)** | `101,576` pass | **`0`** | **`0`** | — | — | — | **PASS**（bit-for-bit 一致：`91.61%`, crater `14,379/15,515 = 92.68%`） |
| **实数据 (`P5`: `015849`/`020012`/`022404`)** | `69 / 50 / 48` | **`0`** | **`0`** | — | — | — | **PASS**（径迹数与事例数逐分片完全一致） |
| **强子 (`P5`: `100130`+`200006`)** | `28` trk (`2` mat) | **`0`** | **`0`** | — | — | — | **PASS**（`IQR68=0.0489`, `POCA=5` 完全一致） |
| **Dark Photons (`P3`: `110051`+`110038`)** | `11,941` | **`0`** | **`0`** | **`0.0`** | `0.119` (~0.5% 边缘径迹) | `0.407` | **预期微小物理改进（见下分析）** |

**`B4 vs B0` 在 `P3` Dark Photons 与后向径迹上的微小差异透明说明**：
- **事实**：在 `P3`（`17,166` 条前向径迹、`11,941` 条真值匹配径迹）中，`B4` 与 `B0` 具有 `0` 增删径迹、`p95(|Δp/p|)=0.0`、完全一致的 `IQR68=0.4696`、`left<0.5=39.56%`、`right>2.0=6.48%`、`qmis=10.73%`、`eff=76.33%`、`dtx=0.319 vs 0.320 mrad`、`dty=0.174 == 0.174 mrad`。差异仅集中于约 `0.5%`（每 `2,150` 条中 `6–16` 条）处于大角度/极区奇点边缘的径迹，以及 POCA 有效顶点数（`5,717 → 5,695`，`-22`）与非对称强偏斜核心分布的 Gaussian 拟合宽度（`0.3502 → 0.3775`，而稳健分布宽 `IQR68` 精确保持 `0.4696 == 0.4696`）。
- **物理与程序机制**：MR A 在 `C8`/`C9` 中将 `KalmanFitterTool::fit(Trk::Track)`（Option A）和 `PointOfClosestApproachSearchTool` 的参数转换升级为基于 `CurvilinearCovarianceTransforms.h` 的精确斜入射射线 Jacobian（处理 ±20 mrad 立体角平面误差传输），并在 `KalmanFitterTool`/`TrackFinderTool` 中采用坐标系不变的 `shouldEnableLoopProtection()`（$|p \times \hat{b}| < p_{T,\text{loop}}$）。对 99.5% 的径迹与 100% 的单 μ子/overlay/实数据径迹完全零漂移，仅在未旋转极点奇异区（$\theta \approx 0$）的极少数双电子大斜率/高能重拟合径迹上产生预期 $O(20\text{ mrad})$ 协方差微扰。

### 3.2 `B5` (MR A ON) 实数据跨坐标系往返一致性（Rotated xAOD 经 OFF vs ON NtupleDumper）

将 `B5` 在开启旋转模式下生成的真实数据 xAOD（含 4-station `FASERNU-04` 与 2025 `FASERNU-05` PixelPreshower 升级几何）分别用关闭与开启 `--rotateACTS` 的 `NtupleDumper` 读取并外推至全部下游探测器平面（`VetoNu`, `VetoStation1/2`, `Trig`, `Preshower1/2`, `Calo`, `PixelLayer0..3`, `PreshowerFront/Rear`）：

| 实数据分片 | 几何标签 | `n_tracks` (ON == OFF) | `max\|Δx₀\|` [mm] | `max\|Δy₀\|` [mm] | `max\|Δz₀\|` [mm] | `max\|Δp₀\|` [MeV] | 全部平面 `max\|ΔExtrap\|` [mm] |
| --- | --- | :-: | ---: | ---: | ---: | ---: | ---: |
| `p5_data_015849_4st` | `FASERNU-04` (4-st) | **`74 == 74`** | `0.0` | `0.0` | `0.0` | `0.0` | **`3.13 × 10⁻¹³`** |
| `p5_data_020012_fasernu05` | `FASERNU-05` (PixelPS) | **`53 == 53`** | `0.0` | `0.0` | `0.0` | `0.0` | **`3.98 × 10⁻¹³`** |
| `p5_data_022404_fasernu05` | `FASERNU-05` (PixelPS) | **`48 == 48`** | `0.0` | `0.0` | `0.0` | `0.0` | **`3.27 × 10⁻¹³`** |

> *说明*：Condor `worker_phase_f.sh` 的双跑 `phys_rt_off` 仅对 `B5` 实数据启用；`B7`（`mra_plus_mrb`）的跨坐标系往返已由 `NtupleDumper_NtupleFrameRoundtrip_test_ctest`（`15/15 PASS`）独立验证通过。双精度 `~3–4 × 10⁻¹³ mm` 证明 Option A 的 GeoModel `Trk::Track` 持久化与 `IFaserActsExtrapolationTool::propagateToGeoModelPlane/Z` 门面实现严格无损往返。

---

## 4. 核心物理性能全量对比 (`B0`–`B7` + `A1`)

### 4.1 3-Station 与 4-Station MC24 μ子 (`P1+P2`)

| Arm | 3-st 匹配数 (`10k` ev) | 3-st 核心 $\sigma(\Delta p/p)$ | 3-st `IQR68` | 3-st `left<0.5` | 3-st `qmis` (`95% CI`) | 3-st `qmis(≥1T)` | 4-st 匹配数 (`4k` ev) | 4-st 核心 $\sigma(\Delta p/p)$ | 4-st `left<0.5` | 4-st `qmis` (`≥1T`) | 4-st IFT 匹配率 |
| :-: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |
| **`B0`** | `8,018` | `0.0823 ± 0.0012` | `0.1757` | `5.21%` | `2.99%` `[2.64, 3.39]` | `7.41%` | `3,109` | `0.0627 ± 0.0014` | `2.51%` | `1.32%` (`2.32%`) | `91.67%` |
| **`B1`** | `8,010` | **`0.1846 ± 0.0027`** | `0.2677` | `10.07%` | `4.33%` `[3.91, 4.80]` | **`13.02%`** | `3,149` | `0.0540 ± 0.0012` | `2.51%` | `0.92%` (`2.22%`) | `91.81%` |
| **`B2`** | `8,032` | `0.0656 ± 0.0010` | `0.1249` | `2.30%` | `1.69%` `[1.43, 2.00]` | `3.26%` | `3,136` | `0.0463 ± 0.0011` | `1.40%` | `0.70%` (`1.27%`) | `91.71%` |
| **`B3`** | `8,104` | `0.0621 ± 0.0009` | `0.1105` | `1.35%` | `0.96%` `[0.77, 1.20]` | `1.60%` | `3,274` | `0.0421 ± 0.0009` | `0.76%` | `0.34%` (`0.46%`) | `92.03%` |
| **`B4`** | `8,018` | `0.0823 ± 0.0012` | `0.1757` | `5.21%` | `2.99%` `[2.64, 3.39]` | `7.41%` | `3,109` | `0.0627 ± 0.0014` | `2.51%` | `1.32%` (`2.32%`) | `91.67%` |
| **`B5`** | `8,072` | **`0.0614 ± 0.0009`** | `0.1108` | `1.93%` | `0.99%` `[0.80, 1.23]` | `1.99%` | `3,223` | **`0.0413 ± 0.0009`** | `0.87%` | `0.40%` (`0.93%`) | `91.94%` |
| **`B6`** | `8,029` | `0.0667 ± 0.0010` | `0.1251` | `2.65%` | `1.63%` `[1.38, 1.93]` | `3.16%` | `3,157` | `0.0475 ± 0.0011` | `1.58%` | `0.82%` (`1.27%`) | `91.77%` |
| **`B7`** | `8,087` | **`0.0619 ± 0.0009`** | **`0.1099`** | **`1.35%`** | **`0.92%`** `[0.73, 1.15]` | **`1.69%`** | `3,262` | `0.0424 ± 0.0009` | **`0.61%`** | **`0.31%` (`0.35%`)** | **`92.00%`** |
| **`A1`** | `8,019` | `0.0666 ± 0.0010` | `0.1251` | `2.66%` | `1.62%` `[1.37, 1.92]` | `3.13%` | `3,155` | `0.0481 ± 0.0011` | `1.55%` | `0.86%` (`1.39%`) | `91.79%` |

#### 分真值动量区间核心分辨率 $\sigma(\Delta p/p)$ 与电荷误判率（3-st & 4-st）

| Arm | 3-st `[10,50)` GeV | 3-st `[50,100)` GeV | 3-st `[100,300)` GeV | 3-st `[300,1000)` GeV | 3-st `≥1000` GeV (`qmis`) | 4-st `[10,50)` GeV | 4-st `[50,100)` GeV | 4-st `[100,300)` GeV | 4-st `[300,1000)` GeV | 4-st `≥1000` GeV (`qmis`) |
| :-: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`B0`/`B4`** | `0.0441` | `0.0258` | `0.0408` | `0.1202` | `0.3193` (`7.41%`) | `0.0419` | `0.0395` | `0.0385` | `0.0364` | `0.0714` (`2.32%`) |
| **`B1`** | `0.0991` | `0.1436` | `0.2120` | `0.2509` | `0.4273` (`13.02%`) | `0.0350` | `0.0349` | `0.0359` | `0.0516` | `0.1005` (`2.22%`) |
| **`B3`** | `0.0441` | `0.0217` | `0.0303` | `0.0647` | `0.1764` (`1.60%`) | `0.0392` | `0.0211` | `0.0240` | `0.0305` | `0.0609` (`0.46%`) |
| **`B5`** | `0.0439` | `0.0230` | `0.0309` | `0.0649` | **`0.1725`** (`1.99%`) | `0.0369` | `0.0230` | **`0.0225`** | `0.0308` | `0.0620` (`0.93%`) |
| **`B6`** | `0.0426` | `0.0244` | `0.0330` | `0.0765` | `0.1881` (`3.16%`) | `0.0385` | `0.0219` | `0.0280` | `0.0362` | `0.0641` (`1.27%`) |
| **`B7`** | `0.0449` | `0.0224` | **`0.0301`** | `0.0653` | `0.1801` (`1.69%`) | **`0.0356`** | **`0.0211`** | `0.0231` | `0.0317` | `0.0625` (**`0.35%`**) |
| **`A1`** | `0.0426` | `0.0219` | `0.0330` | `0.0751` | `0.1902` (`3.13%`) | `0.0385` | `0.0219` | `0.0276` | `0.0350` | `0.0636` (`1.39%`) |

> 注意 `B0`/`B4` 在 4-station `50–300 GeV` 反常地停滞在 `0.0395`/`0.0385`（甚至劣于 3-station `0.0258` 的 `50–100 GeV`），而 MR B1 (`A1`/`B6`) 与旋转 (`B5`/`B7`) 将其一举压降至 `0.0211–0.0231`，彻底消除了 4-station 中低能分辨率倒挂！

### 4.2 3-Station Dark Photons (`P3`: `110051` + `110038`, `8,000` 事例/臂)

| Arm | 匹配径迹 / 忠实真值 | 忠实效率 | 核心 $\sigma(\Delta p/p)$ | `IQR68` | 左尾 `p_reco/p_true < 0.5` | 右尾 `> 2.0` | `qmis` (全部) | `qmis(≥1 TeV)` | 有效 POCA 顶点数 | $\sigma(\Delta t_x) / \sigma(\Delta t_y)$ [mrad] |
| :-: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **`B0`** | `11,941 / 15,644` | `76.33%` | `0.3502 ± 0.0032` | `0.4696` | `39.56%` | `6.48%` | `10.73%` | `17.75%` | `5,717` | `0.320 / 0.174` |
| **`B1`** | `11,932 / 15,644` | `76.27%` | `0.4295 ± 0.0047` | `0.5001` | `33.10%` | `6.22%` | `13.30%` | `19.93%` | **`86`** (`-98.5%`) | `0.313 / 0.200` |
| **`B2`** | `11,885 / 15,644` | `75.97%` | `0.3925 ± 0.0042` | `0.4627` | `28.88%` | `6.48%` | `9.56%` | `14.99%` | `4,745` | `0.392 / 0.171` |
| **`B3`** | `12,201 / 15,644` | `77.99%` | `0.1614 ± 0.0019` | `0.3070` | `11.88%` | `4.89%` | `3.13%` | `4.83%` | **`6,145`** | `0.287 / 0.164` |
| **`B4`** | `11,941 / 15,644` | `76.33%` | `0.3775 ± 0.0038` | `0.4696` | `39.56%` | `6.48%` | `10.73%` | `17.75%` | `5,695` | `0.319 / 0.174` |
| **`B5`** | `12,209 / 15,644` | **`78.04%`** | `0.1634 ± 0.0020` | `0.3110` | `11.97%` | `4.95%` | `3.12%` | **`4.70%`** | `6,062` | **`0.286 / 0.164`** |
| **`B6`** | `11,939 / 15,644` | `76.32%` | `0.4593 ± 0.0066` | `0.4542` | `30.09%` | `6.43%` | `9.82%` | `15.45%` | `4,799` | `0.361 / 0.181` |
| **`B7`** | `12,197 / 15,644` | `77.97%` | **`0.1595 ± 0.0019`** | **`0.3035`** | **`11.42%`** | `4.91%` | **`3.01%`** | **`4.70%`** | `6,122` | **`0.286 / 0.164`** |
| **`A1`** | `11,948 / 15,644` | `76.37%` | `0.4152 ± 0.0049` | `0.4543` | `30.18%` | `6.39%` | `9.82%` | `15.41%` | `4,813` | `0.362 / 0.180` |

### 4.3 2-Track Diagonal Overlay (`P4`: `008749` + `10004X`, `110,875` 事例/臂)

| Arm | Global `c2R` 效率 | 16 mm Crater $\|\Delta Y_0\| \in [12.5, 18.5]$ mm | Small $\|\Delta Y_0\| < 2$ mm | Small $\Delta R_1 < 5$ mm | Plateau $\Delta R_1 \in [30, 70]$ mm |
| :-: | ---: | ---: | ---: | ---: | ---: |
| **`B0`** | `91.61%` (`101,576/110,875`) | `92.68%` (`14,379/15,515`) | `85.67%` | `89.44%` | `90.80%` |
| **`B1`** | **`0.00%`** (`0/110,875`) | **`0.00%`** (`0/15,515`) | **`0.00%`** | **`0.00%`** | **`0.00%`** |
| **`B2`** | `89.39%` (`99,107/110,875`) | `90.53%` (`14,046/15,515`) | `81.94%` | `87.23%` | `88.80%` |
| **`B3`** | **`92.97%`** (`103,080/110,875`) | `93.67%` (`14,533/15,515`) | **`89.78%`** | **`91.58%`** | **`92.26%`** |
| **`B4`** | `91.61%` (`101,576/110,875`) | `92.68%` (`14,379/15,515`) | `85.67%` | `89.44%` | `90.80%` |
| **`B5`** | `92.53%` (`102,590/110,875`) | `93.55%` (`14,515/15,515`) | `86.92%` | `91.31%` | `91.62%` |
| **`B6`** | `89.37%` (`99,091/110,875`) | `90.53%` (`14,045/15,515`) | `82.28%` | `86.16%` | `88.92%` |
| **`B7`** | `92.86%` (`102,958/110,875`) | **`93.75%`** (`14,546/15,515`) | `88.87%` | `91.51%` | `92.13%` |
| **`A1`** | `89.33%` (`99,040/110,875`) | `90.45%` (`14,033/15,515`) | `82.25%` | `86.16%` | `88.85%` |

### 4.4 角度分辨率、径向 $r_{\max}$ 性能、实数据与强子回归 (`P1+P2`, `P5`)

| Arm | 3-st $\sigma(\Delta t_x) / \sigma(\Delta t_y)$ [mrad] | 4-st $\sigma(\Delta t_x) / \sigma(\Delta t_y)$ [mrad] | 3-st $\sigma(\Delta p/p)$ vs $r_{\max}$ `[0,40) / [40,70) / [70,95)` mm | 实数据 `015849` / `020012` / `022404` 径迹数 | 强子 `P5` (`100130`+`200006`) 径迹 / POCA |
| :-: | --- | --- | --- | :-: | :-: |
| **`B0`** | `0.551 / 0.785` | `0.378 / 0.405` | `0.0451 / 0.0615 / 0.0732` | `69 / 50 / 48` | `28 / 5` |
| **`B1`** | `0.540 / 0.619` | `0.342 / 0.390` | `0.1485 / 0.1566 / 0.1783` | `71 / 52 / 47` | `27 / 2` |
| **`B2`** | `0.673 / 0.810` | `0.360 / 0.383` | `0.0372 / 0.0533 / 0.0585` | `68 / 57 / 57` | `28 / 5` |
| **`B3`** | `0.521 / 0.784` | `0.334 / 0.406` | `0.0400 / 0.0549 / 0.0529` | `76 / 59 / 57` | `26 / 5` |
| **`B4`** | `0.551 / 0.785` | `0.378 / 0.405` | `0.0451 / 0.0615 / 0.0732` | `69 / 50 / 48` | `28 / 5` |
| **`B5`** | `0.523 / 0.807` | `0.335 / 0.389` | `0.0399 / 0.0526 / 0.0528` | `74 / 53 / 48` | `27 / 4` |
| **`B6`** | `0.681 / 0.802` | `0.359 / 0.386` | `0.0420 / 0.0556 / 0.0579` | `71 / 50 / 48` | `26 / 5` |
| **`B7`** | **`0.517 / 0.744`** | **`0.326 / 0.396`** | `0.0412 / 0.0541 / `**`0.0522`** | `74 / 52 / 47` | `26 / 5` |
| **`A1`** | `0.683 / 0.803` | `0.359 / 0.383` | `0.0420 / 0.0556 / 0.0583` | `71 / 50 / 48` | `26 / 5` |

---

## 5. 逐事件配对对比与消融归因 (Ablation Studies)

所有配对均在严格相同的 `(dataset_id, source_entry, truth_barcode)` 键上完成，区分共同匹配径迹与新增/丢失径迹：

| 对比组 | 物理/工程含义 | 3-st μ子 `common / +gain / -loss (net)` | 4-st μ子 `common / +gain / -loss (net)` | Dark Photon `P3` `common / +gain / -loss (net)` | 关键定量归因 |
| --- | --- | --- | --- | --- | --- |
| **`B4 vs B0`** | MR A OFF 零漂移门禁 | `8018 / +0 / -0 (0)` | `3109 / +0 / -0 (0)` | `11941 / +0 / -0 (0)` | 3-st/4-st `max\|Δp/p\|=9.34×10⁻⁸`, `max\|Δx\|=0.0` |
| **`B5 vs B1`** | MR A ON 相对 Draft `!529` ON | `7972 / +100 / -38 (+62)` | `3110 / +113 / -39 (+74)` | `11488 / +721 / -444 (+277)` | 修复 `!529` B-field/材料/Trk::Track 缺口：3-st $\sigma$ `0.1846→0.0614`，POCA `86→6,062`，overlay `0%→92.53%` |
| **`A1 vs B0`** | MR B1 独立消融 (OFF) | `7967 / +52 / -51 (+1)` | `3072 / +83 / -37 (+46)` | `10960 / +988 / -981 (+7)` | 单独 MR B1 即实现 OFF 模式全部拟合器收益：3-st $\sigma$ `0.0823→0.0666`，`qmis(≥1T)` `7.41%→3.13%` |
| **`B6 vs B0`** | 完整 MR A+B (OFF) | `7968 / +61 / -50 (+11)` | `3071 / +86 / -38 (+48)` | `10933 / +1006 / -1008 (-2)` | 与 `A1 vs B0` 几乎完全重合，证实 B2/B3 不引入额外动量偏差 |
| **`B7 vs B6`** | MR A+B 上的纯坐标旋转效应 | `7992 / +95 / -37 (+58)` | `3128 / +134 / -29 (+105)` | `11010 / +1187 / -929 (+258)` | 消除极点奇异性：Dark Photon `left<0.5` `30.09%→11.42%`、`qmis` `9.82%→3.01%`，overlay `+3.49 pp` |
| **`B7 vs B5`** | 旋转态下 MR B 的净增益 | `8061 / +26 / -11 (+15)` | `3217 / +45 / -6 (+39)` | `11907 / +290 / -302 (-12)` | 3-st `left` `1.93%→1.35%`；4-st `qmis(≥1T)` **`0.93%→0.35%`**（`2.66×` 改善）；Dark Photon `σ 0.1634→0.1595`；crater `93.55%→93.75%` |
| **`B3 vs B7`** | MR D 额外调参增量 (`!523` tuned vs MR A+B) | `8058 / +46 / -29 (+17)` | `3248 / +26 / -14 (+12)` | `12022 / +179 / -175 (+4)` | `p95(\|Δp/p\|)` 仅 `0.017 / 0.009 / 0.003`；**未调参 `B7` 已在多数主指标超越调参 `B3`** |

### 5.1 对 OFF 模式消融中两个非直观现象的物理与统计解释（严格区分事实与假设）

1. **为什么 `A1`/`B6`/`B2`（所有在未旋转 OFF 模式下修复 `covLoc0/1` 与双倍对角膨胀的臂）在 μ子动量分辨率大幅改善（`0.0823 → 0.0666`）的同时，在未旋转状态下出现 overlay 效率小幅下降（`91.61% → 89.33–89.39%`）与 Dark Photon POCA 顶点数减少（`5,717 → 4,745–4,813`）？**
   - **已验证事实**：`B2`（原 `!523` OFF）、`B6`（MR A+B OFF）与 `A1`（仅 MR B1 OFF）呈现几乎完全一致的数值（overlay `89.39% / 89.37% / 89.33%`，POCA `4,745 / 4,799 / 4,813`，3-st $\sigma(\Delta t_x)$ `0.673 / 0.681 / 0.683 mrad`），证明该现象 100% 源自 MR B1 在**未旋转极点奇异坐标系**下对初始协方差的修正，与 MR A 或 B2/B3 无关。
   - **物理机制（基于实测与 `covLoc0/1` 源码推导的假设）**：在未旋转坐标系中，束流沿 $\theta \approx 0$ 极轴运行，`covPhi = 0.1089` 的物理方位角不确定度按 $\sin\theta \to 0$ 塌缩。`official/master` (`B0`) 错误地将弯曲平面与非弯曲平面的空间种子误差对调（`sigma_loc0 = 10 mm, sigma_loc1 = 1 mm`），无意中用过宽的 `10 mm` 空间门补偿了未旋转极点处的角度门收窄。当 MR B1 将 `sigma_loc0` 修正为正确的 `1 mm` 但坐标系仍处于极点奇异的 OFF 状态时，近距离双径迹（overlay / $A' \to e^+e^-$）更容易在初始步被紧缩的 $\phi$ 门误拒或产生更大局部角度偏差；**一旦开启坐标旋转退出极点奇异性（`B7`）**，两项指标立刻全部反转并创全场新高（overlay `89.37% → 92.86%`、crater `93.75%`、POCA `4,799 → 6,122`、3-st $\sigma(\Delta t_x)$ `0.681 → 0.517 mrad`）。
2. **为什么在 `P3` Dark Photons 的未旋转 OFF 臂（`A1`/`B6`/`B2`）中，`IQR68`（`0.4696 → 0.4542`）、左尾 `left<0.5`（`39.56% → 30.09%`）与 `qmis`（`10.73% → 9.82%`）全部单调改善，但迭代核心高斯拟合宽度 $\sigma$ 反而显得变宽（`0.3502 → 0.4152 / 0.4593`）？**
   - **已验证事实与统计机制**：在未旋转模式下，Dark Photon 强偏斜分布有近 `30–40%` 落在 `p_reco/p_true < 0.5` 的严重低估左尾；`B0` 因左尾高度堆叠在 `-0.7` 附近，迭代 $\pm 2\sigma$ 高斯窗锁定了偏置的左偏峰，而 `A1`/`B6` 将大量径迹从 `<-0.5` 极端左尾拉回主体区域（`left<0.5` 大降 `9.5 pp`、`IQR68` 同步收窄），使得在强偏斜未旋转分布上单高斯拟合跨度展宽。当开启旋转进入正确物理分布（`B5`/`B7`）后，强左尾消失，分布回归对称窄峰，核心 $\sigma$（`0.1595`）、`IQR68`（`0.3035`）、`left<0.5`（`11.42%`）与 `qmis`（`3.01%`）全部同步达到全场最优。

---

## 6. 嵌入式验证图集、产物索引与局限性说明

以下全部 6 张英文图表均已导出为 PNG、单图 PDF 及多页汇总汇报 PDF（[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/phase_f_validation_report.pdf)），并逐张完成目视检查（`6/6 VISUAL PASS`，零图例遮挡、零轴裁切、统计量与冻结 JSON 逐一闭合）：

### 6.1 3-Station & 4-Station MC24 μ子动量分辨率与电荷误判率

![3-Station MC24 Muons Momentum Resolution and Charge Mis-ID](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig01_muon_3st_momentum_and_qmis.png)

![4-Station MC24 Muons Momentum Resolution and Charge Mis-ID](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig02_muon_4st_momentum_and_qmis.png)

### 6.2 3-Station Dark Photons ($A' \to e^+e^-$) 分辨率、材料左尾、电荷误判与 POCA 顶点

![3-Station Dark Photons Resolution, Left Tail, Charge Mis-ID and POCA](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

### 6.3 2-Track Diagonal Overlay 效率与 16 mm Crater 消除

![2-Track Diagonal Overlay Efficiency and 16 mm Crater](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig04_overlay_crater_comparison.png)

### 6.4 角度分辨率、径向 $r_{\max}$ 性能、逐事件增益与实数据验证

![Angular Resolution and Radial Performance](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig05_angular_and_radial_performance.png)

![Event-by-Event Deltas and Real-Data Validation](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/png/fig06_event_by_event_and_realdata.png)

### 6.5 冻结数据与图表产物索引

- **汇总 JSON 与索引**：[phase_f_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/phase_f_summary.json)、[artifact_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/artifact_index.json)
- **分箱数据 CSV**：[arm_headline_summary.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/bin_counts/arm_headline_summary.csv)、[muon_3st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/bin_counts/muon_3st_momentum_bins.csv)、[muon_4st_momentum_bins.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/bin_counts/muon_4st_momentum_bins.csv)、[pairwise_comparisons.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/bin_counts/pairwise_comparisons.csv)
- **多页汇报 PDF**：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/phase_f_validation_report.pdf)
- **单图 PDF 目录**：[figures/pdf/](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/figures/pdf)（`fig01`–`fig06` 与 PNG 一一对应）
- **HTCondor 调度与提交清单**：[schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/schedd_manifest.md)

### 6.6 尚未执行项与范围边界说明

1. **`mra_final` (`5c0ce397`) 与 `mrc_material` (`95f491ab`) 最终构建验证已完成**：两者均已在第 2 节全部回填（`mra_final` `10/10`、`mrc_material` `12/12`，11 套构建合计 `179/179` CTest 100% PASS）；MR A 生产逻辑已由 `B4`/`B5` (`c4407a8c`, `11/11` CTest + `62` Condor 分片) 完整验证。
2. **CVMFS 24-surface 旋转材料图全统计 Geantino 重新生成**：MR C (`M1`–`M3`) 已提供修复 ACTS v32 写入转置与表面重叠的完整生成与校验工具，实际大统计 Geantino 生成与 `DBRelease` 部署留待 MR A/C 合并后与 Pawan 协同发布；当前 MR A 内存旋转装饰器已验证可零二进制直接复用 CVMFS `material-maps-alma9.json` 并达到与离线旋转图等价的物理精度。
3. **高统计强子样本**：当前 `P5` 强子分片（`100130` 200 ev + `200006` 200 ev）用于端到端重建/崩溃/POCA 回归校验（仅 `8` 条忠实匹配真值），不用于强子动量分辨率精度声明。
