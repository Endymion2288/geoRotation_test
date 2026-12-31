# Stage 22：Calypso MR !523 第三轮独立审核闭环、独立 MR A 解耦与 Phase F-v4 全量复验报告

- **日期**：2026-12-31
- **触发依据**：第三轮独立复审报告 [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md)（审查基线研究仓库提交 `9578be9fc9ed97b914e9bd7e0d8a69d5f923468b`，提出 `P1-1`–`P1-4`、`§2`、`P2-1`、`P2-2`、`P3` 共 8 项问题与口径更正）
- **上游权威基线与历史只读备份（全部原样保留，零修改）**：
  - `official/master`：`43dc6000bddc02c05a5526e468edddfbd5855d93`
  - 上游 Draft `!529`（`geometryRotation-beforeXingMerge`）：`da076044d19beab5d42c056c2e353efb0aeaf0a4`（6 commits，原样保留为 `MR A_v3` 的 `0001`–`0006`）
  - 远端已推送 `!523`：`841f0218..ebadaa49`（11 commits，`55` 文件，`+4,416 / -1,633`，含 `1` 个 `2.27 MB` 二进制）
  - 本地全量备份 `backup/original-mr523`：`dbe925de..92edaf0d`（26 commits，`104` 文件，`+19,862 / -2,892`，含 `1` 个 `2.27 MB` 二进制）
- **Stage 22 终版 8-MR 零冲突清洁分支栈（共享对象库 `/eos/home-x/xcheng/FASER/calypso/.git`，`0` 字节坏对象 = `0`，`0` 二进制文件，`core.fsync` 未设置）**：
  - **Layer 1（基底 `master` `43dc6000`，`MR B0_v2` 与 `MR A_v3` 完全独立，任意合入顺序均 0 冲突）**：
    - **MR B0_v2** (`review/prereq-cli-safety`，冻结未动)：`432aae3481524a42a7e37c294d0bd63f048c676e` (`432aae34`)
    - **MR A_v3** (`review/geometry-rotation-core`，完全独立于 `MR B0`)：`3407af97d62d127fe8d897c79caa6b3380967989` (`3407af97`；原样保留 `!529` `0001`–`0006`，叠加 `C7` `1991336e`、`C8` `f2d32cb3`、`C9` `79fa5866`、`C10` `3407af97`)
    - **BASE_A_v3** (`integration/base-a` = `432aae34` + `3407af97` 零冲突合流，tree `895e37f124c52125bab321f468cdbfc5943034d0`)：`739978feaeba60314260b2312bed75837b5d022d` (`739978fe`)
    - **内部对照 `validation/b1-ift-control`**（冻结未动，仅验证用：纯 2-parent 合并父提交 `ef44023d` = `432aae34 + da076044`；实际构建验证 tip `5d9e2b4d` 叠加 +1 内部诊断守卫提交）：`5d9e2b4dc6cb2abad310f406853f7fcb442cf8fc` (`5d9e2b4d`)
  - **Layer 2 线性修复与可选特性栈（基底 `BASE_A_v3` `739978fe`，`git range-diff` 相对 v2 为严格 `=` 零补丁漂移）**：
    - **MR B3_v3** (`review/tracking-bugfix-writers`)：`77782ba2402dd8b4ed7531bbeeee4ee7c69df19f` (`77782ba2`)
    - **MR B2_v3** (`review/tracking-bugfix-seeding`，叠于 `B3_v3`)：`d2f268ae3adfa93be6bea002e34bb304207e3ff5` (`d2f268ae`)
    - **MR B1_v3** / `validation/mra-plus-mrb` (`review/tracking-bugfix-fitter`，叠于 `B2_v3`)：`9fdbf53c44f085910de0cb3acd255200b4c3098f` (`9fdbf53c`)
    - **MR D_v3** (`review/optional-features`，叠于 `B1_v3`)：`172700e93edea52f39222eed390edf2c25c73556` (`D1_v3` `6b463e1c` + `D2_v3` `172700e9`)
  - **Layer 2 正交材料映射与几何分支（基底 `BASE_A_v3` `739978fe`，与 `B3_v3..D_v3` 及彼此均 `0` 冲突）**：
    - **MR C1_v3** (`review/material-map-mapping`)：`8c44ff7f56b68eaeca2c7568c8ebfc7f83c65c56` (`8c44ff7f`)
    - **MR C2_v3** (`review/material-map-geometry`)：`2984973136411211af630ec684d7501079f345b9` (`29849731`)
  - **全栈联编验证分支 `validation/fullstack-v3`**（3-parent octopus merge `172700e9` + `8c44ff7f` + `29849731`，tree `ea5eb3d305455c7d5cb5d562dc038ac8f53614bc`）：`e92eed79802739dc2231bc83732edd0a9633b1fd` (`e92eed79`)
- **软件环境**：`Athena,24.0.41`，ACTS `v32.0.2`，平台 `x86_64-el9-gcc13-opt`（GCC `13.1.0`），编译与验证节点 `lxplus901.cern.ch`（AlmaLinux 9），分析环境 `LCG_107`
- **完整交付文档与零二进制补丁**：[mr523_audit/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit)、[mr523_audit/patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)
- **EOS 归档与结果根目录**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/`

---

## 一、阶段目标

本阶段针对第三轮独立复审报告 [independent_review.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/stage21_mr523_review/20261231_9578be9/independent_review.md) 对基线 `9578be9` 提出的全部 `P1-1`–`P1-4`、`§2`、`P2-1`、`P2-2` 与 `P3` 问题，完成 **独立 `MR A` 源码解耦与材料精确 GID 护栏加固 → 9 套受影响 overlay 全量重编（13/13 构建与 `289/289` CTest 全过） → 独立 pre-compile / pre-submit 预审闭环 → Phase F-v4（`310/310` HTCondor 分片、4 套件严苛门禁）全量复验 → `01`–`10` 交付文档与 Stage 21/22 workbook 同步**：

1. **彻底解耦独立 `MR A` 与 `MR B0`（`P1-1`）**：将 `NtupleDumperAlg.cxx` 的 R1 低命中精确计数、延迟 `push_back`、零分母保护及 `NtupleDumper_LowHitPurityAndBranchSync_test` 完整纳入独立 `MR A_v3`（`3407af97`），使 `MR A_v3` 与 `MR B0_v2`（`432aae34`）在任意合入顺序下均保持 **`0` 冲突**且 `BASE_A_v3` 与独立 `MR A_v3` 的 `NtupleDumperAlg.cxx` 逐字节一致，并在独立 `mra_v2` 安装上实时复测 `110038_f00:780` 与 `100047:1712`（OFF 与 ON）。
2. **统一材料装饰器精确 GID 与 fallback 有效性护栏（`P1-2`）**：在 `MR A_v3` `C7` (`1991336e`) 的 `TransformingJsonMaterialDecorator.h` 中对精确 GID 与 fallback 使用同一横向居中与元数据谓词 `isValidCenteredSiliconMeta`，拒绝 `+250 mm` 横向平移、`ProtoSurfaceMaterial`、`NaN` 中心、极坐标 binning 与非平面表面，并将 `+250 mm` 硅面平移负例加入原生 C++ 与 Python CTest（`FaserActsFrameTransforms_test` `Case N1..N5` + `FaserActsGeometryMultiEpochMaterial_test` (`FaserActsGeometryBoundary_test.py` `R4 neg3`)）。
3. **修复 `B1_ift` 旋转读出并收紧四站 OFF 严苛门禁（`P1-3`, `P1-4`, `§2`）**：修复 `worker_phase_f.sh` 对 `b1_compat_ntup` 臂强制使用 `--inject-b1-rot` 生成旋转 GeoModel 分析产物（同时独立记录原生 CLI 探针状态），加入逐片 frame sanity 与 `B1_ift == B1` 共同方向校验；新增对齐去 4 被动面材料图的 `phase_f_v4_aligned_mat`（`B0_prereq_aligned_mat`，7 分片）验证 4,000 MC + 500 实数据逐事例严格 `0.0`；全面加固 `aggregate_and_plot.py` 四站有界门禁与 `summarize_phase_f_v3.py --strict` 非零退出门控，完整披露 `B4 vs B0_prereq` 四站各方向尾部与变号统计。
4. **重建全部 9 套更新 overlay 并全量复验 Phase F-v4**：完成全部 `13/13` 构建（`mra_v2` `16/16`、`fullstack_v3` `27/27`，总计 **`289/289` CTests 100% PASS**）、`14/14` 零二进制补丁与 `13/13` 零冲突合并矩阵刷新；在 `bigbird21.cern.ch` 完成 `310/310` Phase F-v4 分片（`core 248 + mrd 48 + b1ift 7 + aligned_mat 7`）与 `4/4` 严苛门禁 PASS；更正 `P2-1`（`MR D` smoothing `rmax` 全数组差异）、`P2-2`（`TrkTrackCovarianceStoreGate_test` Part B 实测范围）与 `P3`（`C2` 40 位 SHA 与 `b1_ift` 纯合并父提交 `ef44023d` vs live tip `5d9e2b4d`）并同步 `01`–`10` 交付文档与 Stage 21 顶部指引。

---

## 二、工作内容

### 2.1 `P1-1`–`P1-4`、`§2`、`P2-1`/`P2-2`/`P3` 逐项闭环总表

| Review ID | 第三轮审核发现 | 终版源码 / 验证修复与精确提交 / 行号 | 实测闭环证据与产物路径 |
| --- | --- | --- | --- |
| **P1-1** | 独立 `MR A` (`e6134c62`) 仅含 `CreateTrkTrackTool` 的 `nDoF` 截断，缺 `NtupleDumperAlg.cxx` R1 修复及低命中测试；单独读出 `110038_f00:780` 错算 `0.60`、`100047:1712` 错算 `0.20` 且前向分支错位 | **MR A_v3 `C8`** (`f2d32cb3`): `PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx:1733-1891` 引入与 `MR B0_v2` (`432aae34`) 逐字节一致的 `nSctMeasurements` 精确计数、延迟同步 `push_back` 与除零保护；**`C10`** (`3407af97`): `PhysicsAnalysis/NtupleDumper/CMakeLists.txt:36-64` 以 `if(NOT TARGET NtupleDumperTestComponents)` 注册同 blob SHA 的 4 个 R1 测试文件与 `NtupleDumper_LowHitPurityAndBranchSync_test`，与冻结 `MR B0_v2` (`432aae34`) 双向 **`0` 冲突** | [r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json)：独立 `mra_v2` (`3407af97`) OFF 回放 `110038_f00:780` bwd 候选 2 得 `4` hits/`nDoF=0`/`purity=0.75`、`100047:1712` bwd 得 `3` hits/`nDoF=0`/`purity=0.333333`、fwd `longTracks=0` 且 `59` `Track_*` + `43` `t_*` 分支 `0` 错位（ON 同零错位）；`mra_v2` CTest 增至 **`16/16 PASS`**；`B0×A` `rc=0, conflicts=0` |
| **P1-2** | 精确 GID 路径跳过材料图横向中心检查（`TransformingJsonMaterialDecorator.h:147-156,186-192`），将 `vol=25\|lay=2\|apr=1` 沿 GeoModel `x` 平移 `+250 mm` 后仍初始化成功并查错至 `bin (0,54)` (`t/X₀=6.11963`) | **MR A_v3 `C7`** (`1991336e`): `Tracking/Acts/FaserActsGeometry/FaserActsGeometry/TransformingJsonMaterialDecorator.h:150-152,168-203,284-288` 抽取统一谓词 `isValidCenteredSiliconMeta`（检查 `validPos && !hasPolarBinning && |x|,|y| <= 1.0 mm`），对精确 GID `approach==1` 同样强制 `Acts::Surface::Plane`、`posFaser.allFinite()`、`|x|,|y| <= 1.0 mm`、`BinnedSurfaceMaterial` `|dz| <= 5.0 mm` 或显式 `HomogeneousSurfaceMaterial`，拒绝 `ProtoSurfaceMaterial`/平移/极坐标/非平面并落入 fail-closed；**`C10`** (`3407af97`): 新增 `FaserActsFrameTransforms_test.cxx:668-757` (`Case N1..N5`) 与 `FaserActsGeometryBoundary_test.py:199-256` (`R4 neg3`) | [r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json) & [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt) §3：同 `+250 mm` 坏图在 `mra_v2` (`3407af97`, `FASERNU-04` ON `OFLCOND-FASER-06`) 实测 `rc=1`（`is undecorated after material loading` + `FATAL 11/12 approach==1 planes`），`mrc1_mapping` (`8c44ff7f`) `rc=1`（`exceeds transverse centering tolerance (1.0 mm)`）；全部正常几何 `12/12` 与跨几何 fallback 正例维持 PASS |
| **P1-3** | `B1_ift` (`5d9e2b4d`) 原生 `faser_ntuple_maker.py` 退出 `0` 后 `worker_phase_f.sh` 跳过了 `--inject-b1-rot`，导致 7 个分片按未旋转单位矩阵读出旋转态 xAOD，6,205 条轨迹呈 `(z,y,-x)` 旋转错位且 1,866/3,251 条 merge 外推全 `999999` | `scripts/mr523_audit/worker_phase_f.sh:118-132,385-430`、`prepare_phase_f.py:168-175,395`、`extract_shard.py`、`aggregate_and_plot.py`：对 `b1_compat_ntup` 臂单列原生 CLI 探针状态（后删临时文件）并**无条件**通过 `--inject-b1-rot` 生成旋转 GeoModel 分析产物，写入 `ntup_readout_mode="inject_b1_rot"` / `ntup_readout_acts_rotation=True`；新增逐片束流轴/外推 sentinel/`rmax` frame sanity 与 `B1_ift == B1` 共同方向校验；`prepare_phase_f.py` 与 worker 均校核读出模式以拒绝复用旧坏分片 | [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json) (`b1_ift_frame_and_b1_agreement`)：重跑 `phase_f_v4_b1ift` (`7/7` 分片) 全部 `ntup_readout_mode="inject_b1_rot"`、**`7/7` frame sanity PASS**（`frac_all_extrap_sentinel = 0.0`、`median|z0| ≈ 1890 mm`、`frac_rmax<95 = 70.5%–82.2%`），`B1_ift vs B1` 共同前向 `3,149` 与后向 `3,040` 条坐标/动量全量 **`0.0`**；`phase_f_v3_b1ift` 负例验证返回 `RC=2`（捕获 60 项 `frame_sanity_fail`） |
| **P1-4** | 四站 OFF 例外门禁放行电荷全反号、`+250 mm` 起点平移、外推掩码全空、POCA 全丢及 20% 动量 `×20` 故障；`summarize_phase_f_v3.py` 跨套件布尔失败未强制非零退出 | `scripts/mr523_audit/phase_f_config.py` & `run_phase_f_reco.py:391-415`：新增去 4 全零被动面材料图 `material-maps-alma9-no4passive.json`（SHA256 `31342054...`）与对齐控制套件 `phase_f_v4_aligned_mat`（`B0_prereq_aligned_mat`, 7 分片）；`analysis/mr523_audit/aggregate_and_plot.py:2328-2513`：四站有界门禁强制校核电荷变号、起点 `dx0/dy0/dz0/dpos`、外推有效性掩码、POCA 得失、`>10%` 动量尾部计数及 CSV 非空 fail-closed；`analysis/mr523_audit/summarize_phase_f_v3.py:1350-1363`：新增 `--strict` 模式对全部必需套件、配对、frame sanity、SHA、`B8_def==B7` 与 `aligned_mat` 零漂移失败均返回非零退出码 | `tests/test_mr523_audit_validation.py` **`34/34 PASS`**（含 `independent_review.md` 全部 7 项故障注入 + `#493` 全部 5 项缺口回归均触发失败）；`phase_f_v4_aligned_mat` `7/7` 分片确认 `B4 vs B0_prereq_aligned_mat` 全量 4,000 MC + 500 实数据 **`0.0` 严格零漂移**；`4/4` 套件与 `summarize_phase_f_v3.py --strict` 均 **`RC=0, n_violations=0`** |
| **§2** | Stage 21 与 `07` 缺少 `B4 vs B0_prereq` 四站各方向 `>1%`/`>10%` 尾部、变号及 `st0==0` 精确分母（`161/161` 未标注选择条件） | 在 `summarize_phase_f_v3.py` 导出完整 `b4_vs_b0_prereq_4st_detail`（含 `fwd`/`bwd`/`merge` 共同匹配、增益/丢失、中位/95%/最大差、`>1%`/`>10%`、电荷改善/恶化及 `st0==0` 精确计数），并在 `06`/`07`/Stage 22 完整公开 | [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json) 精确复现 `fwd 6/4 (q 0/0)`、`bwd 10/5 (q 1/1)`、`merge 9/5 (q 0/1)` 及 `st0==0` 精确分母 `fwd 259/259 (fid 224)`、`bwd 3/160 (fid 122)`、`merge 1/66 (fid 49)`，且对齐材料图对照全部归零 |
| **P2-1** | `MR D` `IsolateCandidateSmoothing` 在全量 NPZ 数组中改变 `1` 条（`B8_smooth vs B8_def`）和 `3` 条（`B8 vs B8_tancov`）`rmax` 元数据，不可笼统宣称全数组逐位一致 | 在 `summarize_phase_f_v3.py` 新增 `full_npz_field_diffs` 逐元素比对全部 `1,880` 个 NPZ 数组（`3,250,073` / `3,257,456` 元素），精确区分 `B8_def vs B7` 全数组零差异与 `IsolateCandidateSmoothing` 的 `1–3` 条 `rmax` 差异；同步更正 `05`/`06`/`08`/Stage 21 顶部指引与 Stage 22 | `B8_def vs B7` **`0 / 3,250,073` 逐字节一致**；`B8_smooth vs B8_def` 仅 **`1` 条 `bwd_trk_rmax`**（`0.01073 mm`）；`B8 vs B8_tancov` 仅 **`3` 条 `rmax`**（`2` bwd `<= 0.585 mm` + `1` fwd `<= 0.563 mm`，均未跨 `95 mm`），全部起始运动学、电荷、POCA 与 `P4` 严格 `0.0` |
| **P2-2** | Stage 21 第 146 行将 `TrkTrackCovarianceStoreGate_test` Part B 描述超出实测范围（Part B 仅在同一 xAOD 的两种读法间比对成功输出行的 `5×5`/`2×2` 缩放相对差） | 核对 `mra_v2/LastTest.log` 与测试源码 `TrkTrackCovarianceTestAlg.cxx:454-525`、`test_trk_covariance_storegate_roundtrip.py:33-40,287-305`，在 Stage 21 顶部指引、`06`/`07`/Stage 22 中删去 Part B 位置/动量最大绝对差说法并准确限定为 `3` 条 POOL 轨的 `5×5`/`2×2` 缩放相对差 | `mra_v2` (`3407af97`) `LastTest.log` 实测：`PASS [Part B reco_off]: 3 POOL tracks, max OFF vs ON cov diff=9.021e-16`、`PASS [Part B reco_on]: 3 POOL tracks, max OFF vs ON cov diff=1.776e-15`（度量 `\|a-b\|/max(1,\|a\|,\|b\|)`）；普通 ntuple `310/310` 分片持续标注 `cov_status="not_in_ntuple"` |
| **P3** | `10_REPRODUCIBILITY.md:34` `MR C2` SHA 误写为 41 位；Stage 21 第 116 行未区分 `b1_ift` 纯合流父提交 `ef44023d` 与 live tip `5d9e2b4d` | 全量校核所有 40 位 SHA（新 `MR C2_v3` = `2984973136411211af630ec684d7501079f345b9`），在 [merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)、[final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)、`01`–`10` 与 Stage 21/22 显式区分 `ef44023d`（纯 2-parent 合并 `B0 + !529`，与 `MR A_v3` 合并 `0` 冲突）与 `5d9e2b4d`（+1 内部验证守卫，不属送审拓扑） | `40/40` 十六进制 SHA 校验无误；`ef44023d × 3407af97` `rc=0, conflicts=0`, tree `895e37f124c5` 与 `BASE_A_v3` 逐字节一致 |

### 2.2 编译前与提交前两次独立 `Neon XHigh` 预审闭环

为在耗时的 9 套 overlay 重编与 310 分片 HTCondor 提交前消灭隐蔽缺口，本阶段在编码完成后执行了两次独立 `Neon XHigh` 源码与实时 Athena/EOS 预审：

1. **Calypso 源码编译前预审（Board `#495`，结论 `PASS`，`0` 项必改缺陷）**：
   - 独立审查 `MR A_v3` `C7` (`1991336e`)、`C8` (`f2d32cb3`)、`C10` (`3407af97`) 及下游 7 个分支的 `git range-diff`。
   - 针对实时 `libActsPluginJson.so` 与 CVMFS `material-maps-alma9.json` 独立编译运行了 ACTS v32 探针，实测 `R4 neg3`（`+250 mm` `x_F` 平移）在 OFF/ON 下均返回 `mat=0, dec=0, fb=0, rej=1` 触发 `FaserActsTrackingGeometrySvc` `FATAL`；验证 `ProtoSurfaceMaterial`、`NaN` 中心、极坐标与 `DiscSurface` 全部拒挂，而 `HomogeneousSurfaceMaterial` 与全套正常几何（`FASERNU-03/04/05/CALONU`, `FASER-01`）`12/12` 正常通过。
   - 确认 `git diff 3407af97 739978fe -- PhysicsAnalysis/NtupleDumper/src/NtupleDumperAlg.cxx` 为空、4 个 R1 测试文件在 `3407af97` 与 `432aae34` 中 blob SHA 完全一致、`if(NOT TARGET NtupleDumperTestComponents)` 在 `BASE_A_v3` 与 `fullstack_v3` 零重复注册，且 `B3..D`/`C1`/`C2` 相对 v2 `range-diff` 严格无漂移。
2. **验证脚本提交前预审（Board `#493` `MUST-FIX` → 全部修复 → `#500` `PASS`，`0` 项残留缺陷）**：
   - 首轮预审 `#493` 捕获并拦截了 **5 项提交前若未修复会削弱 fail-closed 完整性的隐蔽缺口**：
     1. **[HIGH]** `_shard_provenance_matches()`（`prepare_phase_f.py` & `worker_phase_f.sh`）未核查 `ntup_readout_mode` / `ntup_readout_acts_rotation`，原地重跑 `B1_ift` 时会静默跳过旧未旋转分片；修复后在全部 `7/7` 历史坏分片上实测 `ok=False` / `rc=1` 强制重跑。
     2. **[MEDIUM]** `aggregate_and_plot.py` `_check_rd_block` 因优先读取 `max_abs_dx0_mm` 而忽略 `dy0`/`dz0` 平移；修复后强制校验 `max_abs_dpos_mm <= 5.0` 及 `dx0/dy0/dz0` 三轴，并要求有径迹时 `charge_checked_count > 0` 与 `extrap_mask_checked > 0`。
     3. **[MEDIUM]** `check_pairwise_csv_strict` 对有界 R4 CSV 空白单元格默认补 `0` 且放行 `q_flips is None`；修复后统一改为 `is not None` 且 `math.isfinite` fail-closed。
     4. **[MEDIUM]** `summarize_phase_f_v3.py` `evaluate_cross_suite_strict` 用 `if "phase_f_v4_aligned_mat" in suite_status:` 导致该套件摘要缺失时静默跳过；修复后无条件要求其存在并触发 `missing_suite_summary:phase_f_v4_aligned_mat`。
     5. **[LOW/HYGIENE]** `run_phase_f_reco.py` 在同时使用 `--material-map` 与 CKF2 wrap 时导入顺序过早绑定 `ActsTrackingGeometrySvcCfg`，及 `worker_phase_f.sh` 的 `grep -q "DoOverflowFilter"` 误匹配 `b1_ift` 废弃提示行；修复为先包 `ActsTrackingGeometrySvcCfg` 再导入 `CKF2Config`，并用 `grep -qE "DoOverflowFilter[[:space:]]*="` 精准匹配。
   - 复审 `#500` 对全部 5 项修复、13/13 EOS 镜像 `cmp -s`、4/4 `bash -n`、`git diff --check` 及新增 `test_r3_1`..`test_r3_5` 后的 **`34/34` 单测 PASS**（`98.7 s`）出具独立 **`PASS`** 结论后，方启动 Phase F-v4 HTCondor 提交。

---

## 三、详细数据

### 3.1 13/13 正式构建与 289/289 CTest 总表（含 `mra_v2 16/16` 与 `fullstack_v3 27/27`）

4 套冻结未动构建（`b0_master_43dc6000`、`b1_mr529_da076044`、`mrb0_prereq`、`b1_ift`）按 `AGENTS.md` 复用现成安装，全部 **9 套更新 overlay（`mra_v2`、`base_a`、`mrb_writers_v2`、`mrb_seeding_v2`、`mra_plus_mrb_v2`、`mrd_v2`、`mrc1_mapping`、`mrc2_geometry`、`fullstack_v3`）** 在 `lxplus901.cern.ch`（`Athena,24.0.41`, `x86_64-el9-gcc13-opt`）全新编译并全量通过 `verify_install.log`（`verify_rc = 0`）与 CTest（`ctest_rc = 0`）。总计 **`289/289` CTests 100% PASS**（较 Stage 21 `288/288` 净增 `1` 项为独立 `mra_v2` 新增的 `NtupleDumper_LowHitPurityAndBranchSync_test`）。下表同时明确列示 `build.log` 编译安装总时长、`build_manifest.json` 封装墙钟 `ctest_s` 与 `ctest.log` 原生 `Total Test time (real)`，消除任何时钟口径歧义：

| 构建目录 (`builds/<name>`) | 分支 / 角色 | 精确 40 位 Git SHA | Manifest 溯源级别 / 状态 | `verify_rc` / `ctest_rc` | CTest 通过数 | `build.log` `total_build_install_s` | `build_manifest.json` 封装墙钟 `ctest_s` | `ctest.log` `Total Test time (real)` |
| --- | --- | --- | --- | :-: | :-: | --: | --: | --: |
| `b0_master_43dc6000` | `official/master`（复用） | `43dc6000bddc02c05a5526e468edddfbd5855d93` | `retroactive_verified_from_build_logs` / `ok` | `0 / 0` | **41 / 41** | `2,543 s` | `541 s` | `443.57 s` |
| `b1_mr529_da076044` | 上游 Draft `!529`（复用） | `da076044d19beab5d42c056c2e353efb0aeaf0a4` | `retroactive_verified_from_build_logs` / `ok` | `0 / 0` | **42 / 42** | `2,889 s` | `563 s` | `459.42 s` |
| `mrb0_prereq` | `MR B0_v2`（复用） | `432aae3481524a42a7e37c294d0bd63f048c676e` | `direct` / `ok` | `0 / 0` | **9 / 9** | `243 s` | `414 s` | `307.45 s` |
| **`mra_v2`** | **`MR A_v3`（独立，重编）** | **`3407af97d62d127fe8d897c79caa6b3380967989`** | `direct` / `ok` | **`0 / 0`** | **16 / 16** | `474 s` | `771 s` | `654.33 s` |
| **`base_a`** | **`BASE_A_v3`（重编）** | **`739978feaeba60314260b2312bed75837b5d022d`** | `direct` / `ok` | **`0 / 0`** | **17 / 17** | `455 s` | `818 s` | `682.09 s` |
| `b1_ift` | `validation/b1-ift-control`（复用） | `5d9e2b4dc6cb2abad310f406853f7fcb442cf8fc` | `direct` / `ok` | `0 / 0` | **10 / 10** | `330 s` | `415 s` | `317.26 s` |
| **`mrb_writers_v2`** | **`MR B3_v3`（重编）** | **`77782ba2402dd8b4ed7531bbeeee4ee7c69df19f`** | `direct` / `ok` | **`0 / 0`** | **21 / 21** | `446 s` | `828 s` | `684.37 s` |
| **`mrb_seeding_v2`** | **`MR B2_v3`（重编）** | **`d2f268ae3adfa93be6bea002e34bb304207e3ff5`** | `direct` / `ok` | **`0 / 0`** | **22 / 22** | `443 s` | `834 s` | `687.27 s` |
| **`mra_plus_mrb_v2`** | **`MR B1_v3` == `mra-plus-mrb`（重编）** | **`9fdbf53c44f085910de0cb3acd255200b4c3098f`** | `direct` / `ok` | **`0 / 0`** | **23 / 23** | `338 s` | `673 s` | `572.63 s` |
| **`mrd_v2`** | **`MR D_v3`（重编）** | **`172700e93edea52f39222eed390edf2c25c73556`** | `direct` / `ok` | **`0 / 0`** | **24 / 24** | `338 s` | `672 s` | `568.31 s` |
| **`mrc1_mapping`** | **`MR C1_v3`（重编）** | **`8c44ff7f56b68eaeca2c7568c8ebfc7f83c65c56`** | `direct` / `ok` | **`0 / 0`** | **20 / 20** | `320 s` | `721 s` | `597.37 s` |
| **`mrc2_geometry`** | **`MR C2_v3`（重编）** | **`2984973136411211af630ec684d7501079f345b9`** | `direct` / `ok` | **`0 / 0`** | **17 / 17** | `312 s` | `709 s` | `578.23 s` |
| **`fullstack_v3`** | **`validation/fullstack-v3`（重编）** | **`e92eed79802739dc2231bc83732edd0a9633b1fd`** | `direct` / `ok` | **`0 / 0`** | **27 / 27** | `258 s` | `611 s` | `517.53 s` |
| **合计（13 正式构建）** | **4 复用 + 9 重编** | — | **13/13 `status="ok"`** | **全部 `0 / 0`** | **289 / 289** | — | — | — |
| *历史参考 `b1_ablation`* | *Stage 20 Part 1 消融（非交付）* | *`bd4ed9cd2c98d9d1f95daeb75eccdb52c638f546`* | *`direct` / `failed`* | *`0 / 8`* | *9 / 14（5 项历史失败）* | — | *`338 s`* | *`250.33 s`* |

### 3.2 14/14 零二进制补丁与 13/13 零冲突合并矩阵

权威记录：[final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)、[merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt) 与仓库补丁目录 [mr523_audit/patches/](file:///eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches)（`diff -qr` 与 EOS 镜像 100% 逐字节一致）：

- **14/14 零二进制补丁纯净验证**：10 份单文件 `.patch` + 4 组 `git format-patch` 系列目录在纯净 `/tmp` `git archive` 解包树上 **14/14 `git apply --check` PASS**，**`0` 个二进制文件**（彻底消除原 `!523` 的 `2.27 MB` `.json.gz`）。
  - 关键体量（相对本地 `!523` `+19,862` 行）：`MR B0_v2` `25` 文件 `+1,624 / -223` (`-91.8%`)；`MR A_v3` 相对 `master` `10` commits `73` 文件 `+7,780 / -950`（`-60.8%`），其中相对 `!529` 的生产部分 `C7..C9` 仅 `49` 文件 `+2,373 / -937`（`-88.1%`），`C10` 补齐测试含独立 `MR A` R1 与 `P1-2` 负例测试；`MR B` 栈在 `BASE_A_v3` 上精确可加（`B3_v3` `+3,433 / -1,807`、`B2_v3` `+1,493 / -445`、`B1_v3` `+2,252 / -189`，合计 `39` 文件 `+7,178 / -2,441`）；`MR C1_v3` `+2,332 / -350`；`MR C2_v3` `+422 / -78`；`MR D_v3` `+771 / -10`（`D1_v3` `+213/-10` + `D2_v3` `+558/-0`）；全栈 `validation/fullstack-v3` 相对 `master` `124` 文件 `+18,378 / -3,402`。
  - **严苛空白检查**：`12/14` 产物（覆盖全部新增提交 `B0_v2`, `C7..C10`, `B3_v3..D2_v3`, `C1_v3`, `C2_v3`）以 `0` 空白告警通过 `git apply --check --whitespace=error`。仅携带原样上游 Draft `!529` 前缀的 `MR_A_vs_master_43dc6000/`（`0001`: `110` 行、`0002`: `2` 行、`0005`: `1` 行）与合并 diff `MR_A_vs_master_43dc6000.patch`（`68` 行残余尾随空白）保留 `!529` 历史空白以维持原始作者与 commit 历史。
- **13/13 零冲突合并矩阵（`git merge-tree --write-tree`）**：
  - 12 组两两合并全部 `rc=0, conflicts=0`：`B0 × !529` (`432aae34 × da076044` → tree `be46fb67e065`)、`B0 × A` (`432aae34 × 3407af97` → tree `895e37f124c5`)、**`b1_ift` 纯合流父提交 `ef44023d`（`B0 + !529`）`× A` (`3407af97`) → tree `895e37f124c5`**（精确等于 `BASE_A_v3` `739978fe^{tree}`；显式区分内部验证 live tip `5d9e2b4d`，后者在 `ef44023d` 上叠加 1 项验证专用守卫，非送审拓扑）、`C1 × C2` (`7ac6390f412f`) 及 `{B3, B2, B1, D} × {C1, C2}` 8 组全部 `0` 冲突。
  - 1 组全栈 3-way 合并 `(B0+A+B3+B2+B1+D) × (C1+C2)` (`172700e9 × tree(7ac6390f412f)`)：`rc=0, conflicts=0`，输出树 `ea5eb3d305455c7d5cb5d562dc038ac8f53614bc` 与 `validation/fullstack-v3` (`e92eed79^{tree}`) 逐字节一致。

### 3.3 独立 `MR A` (`3407af97`) `P1-1` 与 `P1-2` 实时实测证明

权威记录：[r3_mra_standalone_p1_1_p1_2.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r3_mra_standalone_p1_1_p1_2.json) 与 [r4_negative_probes.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/r4_negative_probes.txt)（§3），全部在冻结独立安装 `mra_v2` (`3407af97`) 与 `mrc1_mapping` (`8c44ff7f`) 上直接运行原生 Athena 24.0.41 命令实测：

| 检验项 | 测试对象与配置 | 独立 `MR A_v3` (`mra_v2` `3407af97`) 实测结果 | 闭环判定 |
| --- | --- | --- | :-: |
| **P1-1 例 1** | `110038_f00`, entry `780`, `TI12MC04`, `mra_v2` OFF `bwd` 候选 2 | `Track_nMeasurements = 4`, `Track_nDoF = 0.0`, **`t_truthHitRatio = 0.75`** (`3/4`，修复前独立 `MR A` 错为 `0.60`), `59` `Track_*` + `43` `t_*` 分支 **`0` 错位**；`fwd` `2` 轨 `0` 错位；ON `fwd` `2` 轨/`bwd` `4` 轨均 `0` 错位且 `min(nDoF) >= 6.0` | **PASS**（与 `BASE_A` 逐值一致） |
| **P1-1 例 2** | `100047`, entry `1712`, `TI12MC04`, `mra_v2` OFF & ON | OFF `bwd` `longTracks = 1`: `nMeasurements = 3`, `nDoF = 0.0`, **`t_truthHitRatio = 0.333333`** (`1/3`，修复前错为 `0.20`)；OFF `fwd` `longTracks = 0`: `Track_nMeasurements = []`, `Track_hitSet = []`（`0` 错位，修复前为 `[8]`/`[259136]`）；ON `bwd` 同得 `3` hits / `nDoF = 0.0` / `0.333333`，ON `fwd` 空向量 `0` 错位 | **PASS** |
| **P1-2 原生服务** | CVMFS `material-maps-alma9.json` 仅对 `vol=25\|lay=2\|apr=1` `translation[0] += 250.0 mm`，`FASERNU-04` ON `OFLCOND-FASER-06` | `mra_v2` (`3407af97`) `FaserActsTrackingGeometrySvc` **`rc = 1` fail-closed**：日志输出 `ERROR Active silicon approach==1 surface in Station_1 (vol=25\|lay=2\|apr=1) is undecorated after material loading.` 与 `FATAL Active silicon material coverage audit failed: valid positive 11/12 approach==1 planes (expected 12 for 4 stations; anyInvalidSlab=false; total decorated=13).` | **PASS** |
| **P1-2 独立校验器** | 同一 `+250.0 mm` 坏图传入 `mrc1_mapping` (`8c44ff7f`) `validate_or_rotate_material_map.py validate --frame unrotated` | **`rc = 1` (`INVALID`)**：`ERROR: Silicon approach surface entry #11 (vol=25, lay=2, app=1) exceeds transverse centering tolerance (1.0 mm): GeoModel (x, y) = (250.000, 0.000) mm.` | **PASS** |

### 3.4 Phase F-v4 HTCondor 批量执行与严苛门禁验收

调度清单与提交证据：[phase_f_v4_schedd_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_schedd_manifest.json)。两波提交前（`2026-12-31T10:39:58Z` 与 `11:32:00Z`）均实时查询 CERN 兼容标准 EL9/AFS/EOS/CVMFS `bigbird` schedd 池（排除 EosSubmit 专用 `bigbird101..103`），两次均择优锁定负载最低的 **`bigbird21.cern.ch`**（Wave 1：`491/10,055` running = `4.88%`, `0` live idle, `0` held；Wave 2：`476/10,055` running = `4.73%`, `0` live idle, `0` held）：

| 套件目录 (`validation_runs/`) | Wave / 臂配置 | HTCondor Cluster IDs (`bigbird21.cern.ch`) | 分片完成情况 | 实测实时 AFS 目录占用 (`du -sch`) | 严格门禁结果 (`--strict-gates`) |
| --- | --- | --- | :-: | --: | :-: |
| `phase_f_v4_b1ift` | Wave 1 (`B1_ift`, `b1_compat_ntup=True`) | `2248311` (`6` longlunch) + `2248312` (`1` microcentury) | **7 / 7 ok** (`0` held/fail/retry) | `38K` | **PASS (`RC=0, 0` violations)** |
| `phase_f_v4_aligned_mat` | Wave 1 (`B0_prereq_aligned_mat`, 去 4 被动面材料图) | `2248313` (`6` longlunch) + `2248314` (`1` microcentury) | **7 / 7 ok** (`0` held/fail/retry) | `38K` | **PASS (`RC=0, 0` violations)** |
| `phase_f_v4_core` | Wave 2 (`B0`, `B0_prereq`, `B1`, `B4`, `B5`, `B6`, `B7`, `B8`) | `2248315` (`192` longlunch) + `2248316` (`56` microcentury) | **248 / 248 ok** (`0` held/fail/retry) | `688K` | **PASS (`RC=0, 0` violations)** |
| `phase_f_v4_mrd` | Wave 2 (`B8_def`, `B8_tan`, `B8_tancov`, `B8_smooth`) | `2248317` (`8` longlunch) + `2248318` (`40` microcentury) | **48 / 48 ok** (`0` held/fail/retry) | `151K` | **PASS (`RC=0, 0` violations)** |
| **合计 / 跨套件汇总** | **14 臂 × 精确 40 位 SHA 100% 匹配 (`310/310`)** | **`2248311..2248318`** | **310 / 310 ok** | **`915K` total** | **`summarize_phase_f_v3.py --strict` `RC=0, 0` violations；仓库单测 `34/34 PASS`** |

> 实时目录大小经 `du -sch ~/condor/geoRotation_test/mr523_audit/phase_f_v4_*` 核验（含全部作业完成后回写的 Condor event log：`38K + 38K + 688K + 151K = 915K`）；所有大型中间 ROOT 与作业日志均写入 EOS，AFS 提交目录保持精简。

### 3.5 Phase F-v4 核心物理与对照数据表

以下全部数据均直接取自冻结跨套件汇总 [phase_f_v4_cross_suite_summary.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json) 与 [arm_headline_summary.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/bin_counts/arm_headline_summary.csv)（所有物理坐标与外推均在原始 **FASER GeoModel frame** 下，单位 mm / GeV，真值匹配采用 hit/SDO/barcode，purity $\ge 0.70$）：

#### 表 3.5.1 `P1-3` `B1_ift` 旋转读出闭环与同 IFT 对照（`phase_f_v4_b1ift`, `7/7` frame sanity PASS）

- **逐片 frame sanity（`7/7` PASS）**：全部 7 个分片均以 `ntup_readout_mode = "inject_b1_rot"`、`ntup_readout_acts_rotation = True` 读出；6 个 4 站 MC 分片（`100047/48/116/117`）`median |x0| = 35.59–41.83 mm`、`median |z0| = 1890.10–1894.08 mm`、`frac(rmax < 95 mm) = 70.45%–82.24%`、`frac(all extrap sentinel) = 0.0`；Run 015849 实数据分片 `fwd (71 轨)` `median |z0| = 1889.95 mm`, `frac_rmax<95 = 50.70%`, `sentinel = 0.0`；`merge (76 轨)` `median |z0| = 1890.56 mm`, `frac_rmax<95 = 47.37%`, `sentinel = 0.0`。
- **`B1_ift vs B1` 共同方向逐值闭合**：前向 **`3,149`** 条共同匹配（`+0/-0`）与后向 **`3,040`** 条共同匹配（`+0/-0`）的 `max|dx0|`、`max|dy0|`、`max|dz0|` 与 `max|Δp/p|` 全部严格等于 **`0.0`**（`all_b1_common_agree_1e12 = true`）。
- **同 IFT 规则下 `B5 vs B1_ift` 与 `B7 vs B1_ift` 全方向对照（4,000 4-st MC 事例，`2,842` fiducial truth）**：

| 比较对与方向 | `B1_ift` eff / $\sigma_G$ / `qmis` | 测试臂 eff / $\sigma_G$ / `qmis` | 共同匹配 (`+g/-l`) | Fiducial eff 精确 McNemar (`g/l`, $p$) | 电荷正确性精确 McNemar (`imp/deg`, $p$) | $\ge 1\text{ TeV}$ `qmis` (`imp/deg`, $p$) |
| --- | --- | --- | :-: | --- | --- | --- |
| **`B5 vs B1_ift` `fwd`** | `92.36%` / `0.0594` / `0.92%` (`29/3149`) | `94.65%` / `0.0439` / `0.37%` (`12/3223`) | `3,110` (`+113/-39`) | **`77 / 12` (`p = 9.04×10⁻¹³`)** | **`21 / 2` (`p = 6.60×10⁻⁵`)** | **`14 / 2` (`p = 4.18×10⁻³`)** |
| **`B5 vs B1_ift` `bwd`** | `90.18%` / `0.0633` / `0.72%` (`22/3040`) | `94.65%` / `0.0422` / `0.50%` (`16/3207`) | `3,020` (`+187/-20`) | **`134 / 7` (`p = 1.43×10⁻³¹`)** | **`14 / 3` (`p = 0.0127`)** | `5 / 3` (`p = 0.727`) |
| **`B5 vs B1_ift` `merge`** | `94.12%` / `0.0624` / `0.77%` (`25/3235`) | `95.99%` / `0.0434` / `0.30%` (`10/3296`) | `3,200` (`+96/-35`) | **`62 / 9` (`p = 7.34×10⁻¹¹`)** | **`19 / 2` (`p = 2.21×10⁻⁴`)** | `8 / 2` (`p = 0.109`) |
| **`B7 vs B1_ift` `fwd`** | `92.36%` / `0.0594` / `0.92%` | `95.39%` / `0.0438` / `0.31%` (`10/3262`) | `3,108` (`+154/-41`) | **`100 / 14` (`p = 3.49×10⁻¹⁷`)** | **`23 / 4` (`p = 3.11×10⁻⁴`)** | **`18 / 2` (`p = 4.02×10⁻⁴`)** |
| **`B7 vs B1_ift` `bwd`** | `90.18%` / `0.0633` / `0.72%` | `95.32%` / `0.0435` / `0.34%` (`11/3223`) | `3,003` (`+220/-37`) | **`167 / 21` (`p = 2.04×10⁻²⁹`)** | **`14 / 3` (`p = 0.0127`)** | `5 / 2` (`p = 0.453`) |
| **`B7 vs B1_ift` `merge`** | `94.12%` / `0.0624` / `0.77%` | `96.69%` / `0.0437` / `0.18%` (`6/3324`) | `3,202` (`+122/-33`) | **`81 / 8` (`p = 2.52×10⁻¹⁶`)** | **`21 / 2` (`p = 6.60×10⁻⁵`)** | `9 / 2` (`p = 0.0654`) |

#### 表 3.5.2 `P1-4` + `§2` 对齐材料图零漂移控制 (`B4 vs B0_prereq_aligned_mat`) 与标准图四站尾部全账 (`B4 vs B0_prereq`)

**Part A — 对齐材料图控制 `B4 vs B0_prereq_aligned_mat`（`phase_f_v4_aligned_mat`, 7 分片 = 4,000 4-st MC + 500 Run 015849 实数据，`all_strict_zero_drift_pass = True`）**：

| 数据子集与方向 | 共同匹配 / 事例数 | 增益/丢失 | `max\|Δp/p\|` | `max\|dx0,dy0,dz0\|` (mm) | 电荷翻转 | 外推掩码差异 / 检查数 | `max\|dExtrap\|` (mm) | POCA (`common`, `g/l`, `drift`, `max\|dchi2\|`) | `zero_drift_pass` |
| --- | --: | :-: | --: | --: | :-: | :-: | --: | --- | :-: |
| 4-st MC `fwd` (`4,000` ev) | `3,108` | `0 / 0` | **`0.0`** | **`0.0 / 0.0 / 0.0`** | **`0`** | `0 / 43,512` | `3.20×10⁻¹⁴` | `2` (`0/0`, `drift=0`, `dchi2=0.0`) | **`True`** |
| 4-st MC `bwd` (`4,000` ev) | `3,219` | `0 / 0` | **`0.0`** | **`0.0 / 0.0 / 0.0`** | **`0`** | `0 / 45,066` | `1.14×10⁻¹³` | `1` (`0/0`, `drift=0`, `dchi2=0.0`) | **`True`** |
| 4-st MC `merge` (`4,000` ev) | `3,309` | `0 / 0` | **`0.0`** | **`0.0 / 0.0 / 0.0`** | **`0`** | `0 / 46,326` | `4.26×10⁻¹⁴` | `3` (`0/0`, `drift=0`, `dchi2=5.55×10⁻¹⁷`) | **`True`** |
| Run 015849 `fwd` (`500` ev) | `69` ev / `69` trk | `0 / 0` | **`0.0`** | **`0.0` (`max_dpos`)** | **`0`** | `0 / 966` | — | `0` (`0` mismatch) | **`True`** |
| Run 015849 `merge` (`500` ev) | `77` ev / `77` trk | `0 / 0` | **`0.0`** | **`0.0` (`max_dpos`)** | **`0`** | `0 / 1,078` | — | `0` (`0` mismatch) | **`True`** |

**Part B — 标准 CVMFS 材料图 `B4 vs B0_prereq` 四站方向尾部全账（单因素归因：仅来自 `R4` 护栏拒挂 `vol=4,7,8,10` 4 处错位全零被动面）**：

| 方向（4,000 4-st MC 共享输入） | 共同匹配 | 新增/丢失 | 中位 `\|Δp/p\|` | P95 `\|Δp/p\|` | 最大 `\|Δp/p\|` | `> 1%` / `> 10%` | 电荷正确性改善/恶化 (`q_flips`) | `Track_InStation0 == 0` 精确分母（改变数 / 共同匹配数，含 fiducial） |
| --- | --: | :-: | --: | --: | --: | :-: | :-: | --- |
| `fwd` (`mc_4st_muons`) | `3,108` | `0 / 1` | `9.51×10⁻⁸` | `2.46×10⁻⁵` | `65.59%` | **`6 / 4`** | **`0 / 0`** (`0`) | **`0 / 259` 改变**（`259/259` 逐位 `0.0`，其中 `224` fiducial） |
| `bwd` (`mc_4st_muons_bwd`) | `3,219` | `0 / 0` | `8.57×10⁻⁸` | `1.52×10⁻⁵` | `86.97%` | **`10 / 5`** | **`1 / 1`** (`2`) | **`3 / 160` 改变**（`max = 2.88×10⁻⁴`，其中 `122` fiducial） |
| `merge` (`mc_4st_muons_merge`) | `3,309` | `0 / 0` | `9.45×10⁻⁸` | `1.76×10⁻⁵` | `86.97%` | **`9 / 5`** | **`0 / 1`** (`1`) | **`1 / 66` 改变**（`max = 2.95×10⁻⁵`，其中 `49` fiducial） |

> 同步核验：在全部 18 个 3 站 MC 分片（`8,018` / `8,132` / `11,941` / `11,148` / `2` / `6` 匹配径迹）与全部 `110,875` 双轨 overlay 事例上，`B4 vs B0_prereq` 均保持起始运动学、匹配键与 overlay 决策严格 `0.0`（`zero_drift_pass = True`）；与 Part A 对齐材料图 `4,000 MC + 500 实数据` 全量 `0.0` 共同确证，Part B 中的全部 `25` 条方向尾部记录与 `3` 次电荷翻转 100% 源于 `4` 个错位全零被动面条目，而非 `MR A` 存在额外 OFF 漂移。

#### 表 3.5.3 `R1` 14 臂数据完整性总账与 `R2` 协方差/往返口径

| 类别与臂列表 | 分片数 | 扫描非 overlay 径迹数 | 分支长度错位事件数 (`Track_nMeasurements`) | `nDoF < 0` 径迹数 | `nDoF == 0` 合法低命中径迹 | 非有限 `purity/p0/chi2/nDoF` |
| --- | :-: | --: | --: | :-: | :-: | :-: |
| **修复前对照（2 臂）**：`B0` (`5,169` 错位, `7` `nDoF<0`) + `B1` (`5,574` 错位) | `62` | `119,626` | **`10,743`** | `7` | `12` | `0` |
| **全部 12 个 R1 修复臂**（`B0_prereq`, `B1_ift`, `B4`, `B5`, `B6`, `B7`, `B8`, `B8_def`, `B8_tan`, `B8_tancov`, `B8_smooth`, `B0_prereq_aligned_mat`） | `248` | **`427,196`** | **`0`** | **`0`** | `79`（均精确分母保护） | **`0`** |

- **`R2` 协方差与跨帧往返准确口径**：
  - **普通 ntuple 往返（`310/310` 分片）**：显式标注 `cov_status = "not_in_ntuple"`、`max_n_real_cov_branches = 0`（无真实协方差分支）；全部 `25/25` 往返检查 100% PASS，准确拆分为 **`10/10` MC POCA**（`20,988` 轨、`293,832` 外推、`0` 掩码差、`max|dx0,dy0,dz0,dp0,dq,dchi2,dndof,drmax| = 0.0`、`max|dExtrap| = 1.39×10⁻¹² mm`、`max|dvtx_chi2| = 9.09×10⁻¹²`）与 **`15/15` 实数据外推**（`max|dx0..drmax| = 0.0`、`max|dExtrap| = 4.55×10⁻¹³ mm`）。
  - **StoreGate/POOL 5×5 真实协方差测试（`mra_v2` `3407af97` `TrkTrackCovarianceStoreGate_test`）**：Part B 对同一真实重建 xAOD（`reco_off` 与 `reco_on` 各 **`3` 条 POOL 轨**）在两种读出帧间按事件和径迹序号比对成功输出行的 `5×5` 与 `2×2` 协方差矩阵缩放相对差 `|a-b|/max(1,|a|,|b|)`，实测 **`reco_off = 9.021×10⁻¹⁶`**、**`reco_on = 1.776×10⁻¹⁵`**（准确限定于 `5×5`/`2×2` 协方差缩放差，不外推为位置/动量最大绝对差或写前逐状态保真证明）。

#### 表 3.5.4 `P2-1` `MR D` 单因素分解与全数组逐元素比对（`phase_f_v4_mrd`, 12 高权重分片 = `110,875` overlay + `4,000` MC）

| 比较对（`MR D_v3` `172700e9` vs `MR B1_v3` `9fdbf53c`） | 全 NPZ 数组比对（差异元素 / 总元素） | `rmax` 差异详情（含分片与最大差） | 起始运动学/电荷/POCA 差 | `P4` Overlay (`110,875`) 精确 McNemar (`imp/deg`, 净增, $p$) |
| --- | :-: | --- | :-: | --- |
| **`B8_def vs B7`**（3 开关全默认关闭 vs `MR B1_v3`） | **`0 / 3,250,073`**（`1,880` 数组，严格逐字节 `0.0`） | **`0`** | **`0.0`** | `0 / 0` (`+0`, `p = 1.0`, `zdp = True`) |
| **`B8_smooth vs B8_def`**（仅开 `IsolateCandidateSmoothing`） | **`1 / 3,250,073`**（`1,880` 数组） | 仅 **`1` 条 `bwd_trk_rmax`**（`abl_p3_3st_110051_f00`, `max = 0.01073 mm`，未跨 `95 mm`） | **`0.0`**（全部 `p0/q/POCA` 严格 `0.0`） | `0 / 0` (`+0`, `p = 1.0`, `zdp = True`) |
| **`B8 vs B8_tancov`**（3 开关全开 vs 仅 `Tan + Cov`） | **`3 / 3,257,456`**（`1,880` 数组） | 仅 **`3` 条 `rmax`**：`2` 条 `bwd_trk_rmax`（`110051_f00/f02`, `max = 0.585 mm`）+ `1` 条 `fwd_trk_rmax`（`110038_f01`, `max = 0.563 mm`，均未跨 `95 mm`） | **`0.0`**（全部 `p0/q/POCA` 严格 `0.0`） | `0 / 0` (`+0`, `p = 1.0`, `zdp = True`) |
| **`B8_tan vs B8_def`**（单开 `UseLocalTangent`） | —（预期物理变化） | 3-st/4-st/P3 有物理微调 | P3 `fwd` `15/16` | **`242 / 149` (`+93`, `p = 2.96×10⁻⁶`)** |
| **`B8_tancov vs B8_tan`**（叠加各向异性 `covPhi`） | —（预期物理变化） | 3-st/4-st/P3 有物理微调 | P3 `fwd` fid `20/27`（all-matched `21/28`） | **`136 / 96` (`+40`, `p = 0.0103`)** |
| **`B8 vs B7`**（3 开关全开总增量） | —（预期物理变化） | 合计精确分解为 **`+93` (`UseLocalTangent`) + `+40` (`covPhi`) = `+133`** | 12-shard 切片 3-st μ `fwd` `2/0` (`p = 0.50`)；31-shard core `9/0` (`p = 3.91×10⁻³`) | **`327 / 194` (`+133`, `p = 6.11×10⁻⁹`)** |

> 性能核验：在同 12 高权重分片上，`B8_def` 峰值内存 `1,628.0 MB`（对照 `B7` `1,626.3 MB`），`P4` overlay 每事例平均用户态 CPU `11.95 ms`（对照 `B7` `12.83 ms`），证明默认关闭 `MR D_v3` 零物理漂移且无显著运行时开销。

#### 表 3.5.5 `phase_f_v4_core` 8 臂核心物理性能汇总（完整 248 分片，验证与 Stage 21 完全一致）

| 验证臂 | 3-st μ `fwd` eff (`7,096`) / $\sigma_G$ / `qmis` | 4-st μ `fwd` eff (`2,842`) / $\sigma_G$ / `qmis` | 4-st μ `merge` eff (`2,842`) / $\sigma_G$ / `qmis` | P3 暗光子 `fwd` eff (`15,644`) / $\sigma_G$ / POCA | P4 Overlay (`110,875`) 全局 / `lt2` |
| --- | --- | --- | --- | --- | --- |
| `B0` (`43dc6000`) | `93.29%` / `0.0932` / `2.99%` | `90.18%` / `0.0659` / `1.32%` | `96.45%` / `0.0921` / `2.76%` | `75.96%` / `0.4188` / `5,717` | `91.613%` / `85.67%` |
| `B0_prereq` (`432aae34`) | `93.29%` / `0.0932` / `2.99%` | `90.18%` / `0.0659` / `1.32%` | `95.88%` / `0.0661` / `1.03%` | `75.96%` / `0.4188` / `5,717` | `91.613%` / `85.67%` |
| `B1` (`!529` ON `da076044`) | `93.73%` / `0.1908` / `4.33%` | `92.36%` / `0.0594` / `0.92%` | `96.31%` / `0.2032` / `4.96%` | `75.86%` / `0.4426` / `100` | `0.000%`（缺失修复） |
| `B4` (`BASE_A_v3` OFF) | `93.29%` / `0.0932` / `2.99%` | `90.18%` / `0.0659` / `1.32%` | `95.88%` / `0.0662` / `1.06%` | `75.96%` / `0.4188` / `5,717` | `91.613%` / `85.67%` |
| `B5` (`BASE_A_v3` ON) | `94.15%` / `0.0674` / `0.99%` | `94.65%` / `0.0439` / `0.37%` | `95.99%` / `0.0434` / `0.30%` | `77.64%` / `0.1762` / `6,067` | `92.528%` / `86.92%` |
| `B6` (`A+B` OFF `9fdbf53c`) | `93.36%` / `0.0934` / `3.01%` | `90.22%` / `0.0659` / `1.29%` | `95.92%` / `0.0660` / `1.12%` | `75.85%` / `0.4183` / `5,712` | `91.651%` / `85.68%` |
| `B7` (`A+B` ON `9fdbf53c`) | `94.19%` / `0.0669` / `0.92%` | `95.39%` / `0.0438` / `0.31%` | `96.69%` / `0.0437` / `0.18%` | `77.63%` / `0.1723` / `6,129` | `92.860%` / `88.87%` |
| `B8` (`MR D_v3` 3 开关 ON) | `94.32%` / `0.0674` / `0.93%` | `95.64%` / `0.0440` / `0.40%` | `96.80%` / `0.0436` / `0.21%` | `77.67%` / `0.1739` / `6,137` | `92.979%` / `89.86%` |

### 3.6 嵌入 Phase F-v4 英文主图与完整图集索引

以下嵌入 5 张 Phase F-v4 英文主图（已目视检查导出清晰度与图注，并与冻结 `phase_f_v4_cross_suite_summary.json` 逐值核对一致）：

![Phase F-v4 R9 4-Station & B5 Controls Comparison](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_r9_4st_and_b5_controls.png)

![Phase F-v4 MR D Single-Factor Decomposition](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_mrd_decomposition.png)

![Phase F-v4 3-Station Muon Momentum Resolution and Charge Mis-ID](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig01_muon_3st_momentum_and_qmis.png)

![Phase F-v4 Dark Photon Resolution, Tails, and Charge Mis-ID](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png)

![Phase F-v4 Event-by-Event Track Churn and Real Data Checks](/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig06_event_by_event_and_realdata.png)

**完整 Phase F-v4 图集与汇报 PDF 索引（全部文件已核实存在于 EOS）**：

- **8 页 Phase F-v4 综合汇报 PDF（核心 6 图 + 2 张伴随图）**：[phase_f_v4_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/phase_f_v4_report.pdf)（`8` 页，`409,905 B`）
- **`phase_f_v4_core` 全部 8 张主图（8 PNG + 8 逐图 PDF + 6 页核心汇总 PDF）**：
  - 伴随图 1：[fig_v3_r9_4st_and_b5_controls.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_r9_4st_and_b5_controls.png) / [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_r9_4st_and_b5_controls.pdf)
  - 伴随图 2：[fig_v3_mrd_decomposition.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_mrd_decomposition.png) / [PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/plots/fig_v3_mrd_decomposition.pdf)
  - 核心 6 图：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/phase_f_validation_report.pdf)、[fig01_muon_3st_momentum_and_qmis.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig01_muon_3st_momentum_and_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig01_muon_3st_momentum_and_qmis.pdf))、[fig02_muon_4st_momentum_and_qmis.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig02_muon_4st_momentum_and_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig02_muon_4st_momentum_and_qmis.pdf))、[fig03_dark_photon_resolution_tails_qmis.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig03_dark_photon_resolution_tails_qmis.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig03_dark_photon_resolution_tails_qmis.pdf))、[fig04_overlay_crater_comparison.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig04_overlay_crater_comparison.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig04_overlay_crater_comparison.pdf))、[fig05_angular_and_radial_performance.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig05_angular_and_radial_performance.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig05_angular_and_radial_performance.pdf))、[fig06_event_by_event_and_realdata.png](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/png/fig06_event_by_event_and_realdata.png) ([PDF](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/figures/pdf/fig06_event_by_event_and_realdata.pdf))
- **专项套件图集与汇总 PDF**：
  - `phase_f_v4_mrd`（6 PNG + 6 PDF）：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_mrd/report/figures/phase_f_validation_report.pdf)
  - `phase_f_v4_b1ift`（2 PNG + 2 PDF）：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_b1ift/report/figures/phase_f_validation_report.pdf)
  - `phase_f_v4_aligned_mat`（2 PNG + 2 PDF）：[phase_f_validation_report.pdf](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_aligned_mat/report/figures/phase_f_validation_report.pdf)
- **分箱计数与产物索引**：[artifact_index.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/artifact_index.json)、[arm_headline_summary.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/bin_counts/arm_headline_summary.csv)、[pairwise_comparisons.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_core/report/bin_counts/pairwise_comparisons.csv)

---

## 四、阶段性结论

### 4.1 经数据与实测证实的事实

1. **第三轮独立复审全部 8 项问题（`P1-1`–`P1-4`, `§2`, `P2-1`, `P2-2`, `P3`）已 100% 闭环**：
   - **`MR A_v3` (`3407af97`) 现已完全独立于 `MR B0_v2` (`432aae34`)**：两者均以 `official/master` (`43dc6000`) 为基底，任意合入顺序均实现 **`0` 冲突**（`B0 × A` 与 `ef44023d × A` 均精确收敛到 `BASE_A_v3` 树 `895e37f124c5`）；独立 `mra_v2` 安装已包含完整 `NtupleDumperAlg` R1 修复与 `NtupleDumper_LowHitPurityAndBranchSync_test`（`16/16 PASS`），实时回放 `110038_f00:780`（`0.75`）与 `100047:1712`（`0.333333`）OFF/ON 均 `0` 分支错位。
   - **`P1-2` 精确 GID 材料横向居中护栏生效**：`+250 mm` 硅面平移坏图在原生 `mra_v2` 服务与 `mrc1_mapping` 校验器上均以 `rc = 1` fail-closed 拦截，且纳入原生 C++/Python CTest。
   - **全部 `13/13` 构建与 `289/289` CTests 100% PASS**（含 `fullstack_v3` `27/27`），`14/14` 零二进制补丁纯净 apply 通过（`12/14` 严苛空白 `0` 告警）且 `13/13` 合并矩阵 `0` 冲突。
2. **Phase F-v4 全量验证严苛门禁 100% 通过**：`bigbird21.cern.ch` 完成全部 `310/310` 分片（`0` 失败/挂起/重试，100% 精确 40 位 SHA 匹配），4 套件门禁与 `summarize_phase_f_v3.py --strict` 全部 `RC=0, n_violations=0`，仓库回归单测 `34/34 PASS`。
   - **`P1-3` `B1_ift` 旋转读出闭环**：`7/7` 分片 frame sanity 全部通过，`B1_ift == B1` 共同前向 `3,149` + 后向 `3,040` 条坐标/动量全部 `0.0`，同 IFT 规则下 `B5 vs B1_ift` 确认 `fwd`/`bwd`/`merge` 效率（`p = 9.04×10⁻¹³ / 1.43×10⁻³¹ / 7.34×10⁻¹¹`）与电荷正确性（`p = 6.60×10⁻⁵ / 0.0127 / 2.21×10⁻⁴`）全面显著提升。
   - **`P1-4` + `§2` 四站 OFF 归因彻底闭合**：在对齐去 4 错位全零被动面材料图下，`B4 vs B0_prereq_aligned_mat` 全部 `4,000` 4-st MC（`fwd 3,108`、`bwd 3,219`、`merge 3,309`）与 `500` Run 015849 实数据（`fwd 69`、`merge 77`）均达到严格 `0.0` 零漂移；标准 CVMFS 图的 25 条方向尾部与 3 次电荷翻转已完整公开并单因素闭环归因于 4 处错位全零被动面。
   - **`R1` 与 `P2-1` / `P2-2` 口径精确无误**：12 个修复臂 `427,196` 扫描径迹 `0` 分支错位/`0` 负 `nDoF`/`0` 非有限值；`MR D_v3` 默认关闭 `B8_def vs B7` 在 `3,250,073` 个 NPZ 数组元素上严格 `0` 差异，`IsolateCandidateSmoothing` 仅改变 `1` 条（`B8_smooth vs B8_def`, `0.01073 mm`）或 `3` 条（`B8 vs B8_tancov`, `<= 0.585 mm`）未跨 `95 mm` 的 `rmax` 元数据，而 `P4` `+133` 净增益精确分解为 `UseLocalTangent` `+93` + `covPhi` `+40`。

### 4.2 明确边界、保留 Caveat 与未测量项

1. **`MR C2_v3` 几何近似待 Geantino 路径积分核验**：`MR C2_v3` (`29849731`) 的 `FaserActsLayerBuilder.cxx` 通过同 $z$ 子体沿 $z$ 均分配合 4-approach-surface 消除 `OFLCOND-FASER-06` 层重叠，该子体均分仍属几何近似；合入前须补充 Geantino 扫描或真实路径 $X_0/L_0$ 积分对比（**当前未测量**）。
2. **`NtupleDumper` 默认 `MaterialSource='COOL'` 材料关闭边界**：标准 `faser_ntuple_maker.py` 在未显式传入 `--materialMap` 时因 `COOL` 尚未实现而关闭材料图且默认外推关闭能损/多重散射；本阶段跨帧读出结论严格限定于实测配置。
3. **上游 `MergeTracksAlg` 四站排位遮蔽**：`MR B0_v2` 接回 IFT 容器后 4-st `merge` 丢失 `35` 个 fiducial 键中的 `7` 个源自上游 `MergeTracksAlg` 未过滤缺 St3 的 `{st0,st1,st2}` 径迹，属既有上游逻辑，未混入 `MR B0_v2` 或 `MR A_v3`。
4. **未实测项**：外部第三方二进制 ABI 客户端未全量重编实测；远端 GitLab `k8s-cvmfs` CI runner 尚未触发实跑（`NtupleFrameRoundtripPOCA_test` 已消除 `/eos` 依赖）。

---

## 五、下一步计划

> **强门控原则**：在获得用户明确批准前，**严禁执行任何 `git push`、远端分支推送或 GitLab MR 创建/更新操作**；全部 8 个终版分支、14 项零二进制补丁与 `01`–`10` 交付文档已在本地与 EOS 冻结就绪。

待用户审阅确认后，按零冲突分层拓扑推进评审与合入：

1. **Layer 1 独立基底（`MR B0_v2` 与 `MR A_v3` 现已完全解耦，可并行或任意顺序送审合入 `master`）**：
   - **MR B0_v2** (`review/prereq-cli-safety`, `432aae34`)：CLI/空目录/4-st IFT 容器修复、R1/R3 Layer-1 防护与 4 互斥项 refit 闭合计数（`9/9` CTests）。
   - **MR A_v3** (`review/geometry-rotation-core`, `3407af97`，保留 `!529` `0001`–`0006` + `C7..C10`)：可独立于 `MR B0_v2` 直接送审（含 `P1-1` 完整 R1 修复与测试、`P1-2` 精确 GID 横向居中护栏与 `+250 mm` 负例测试、`16/16` CTests，并与 `MR B0_v2` 双向 `0` 冲突）。
2. **Layer 2 修复栈与正交材料映射（基底 `BASE_A_v3` `739978fe`）**：
   - 线性合入 **MR B3_v3** (`77782ba2`) → **MR B2_v3** (`d2f268ae`) → **MR B1_v3** (`9fdbf53c`)。
   - 正交独立送审 **MR C1_v3** (`8c44ff7f`)（`20/20` CTests，含 `+250 mm` 硅面平移等全套坏图负例校验器）。
3. **条件合入与离线软件会议讨论项**：
   - **MR C2_v3** (`29849731`)：合入前在 `FASERNU-04` / `OFLCOND-FASER-06` 上完成 Geantino $X_0/L_0$ 路径积分对比。
   - **MR D_v3** (`172700e9`)：保持 3 开关默认全关（`B8_def == B7` `0/3,250,073` 逐字节一致），携带单因素分解表与 `fig_v3_mrd_decomposition.png` 提交 **FASER Offline Software Meeting** 讨论 opt-in 策略。
   - **独立上游议题**：另案向追踪维护者提报 `MergeTracksAlg` 4-st `{st0,st1,st2}` 遮蔽问题。
