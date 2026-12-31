# MR !523 Remediation v3（Round 3）与 Phase F-v4 验证复现手册（Reproducibility Record）

- **文档编号**：`10_REPRODUCIBILITY.md`
- **日期**：2026-12-31（Remediation v3 / Round 3 终版）
- **适用范围**：记录 Round 3（`P1-1`–`P1-4`、`§2`、`P2-1`、`P2-2`、`P3`）全部闭环整改后的 8-MR 零冲突重构栈（含独立于 `MR B0` 的 `MR A`）、`validation/fullstack-v3` 全栈构建、14 份零二进制导出补丁、全部 13 套构建与 CTest（`289/289 PASS`）、`P1-1`/`P1-2`/`R4` 专项探针、Phase F-v4（`310/310` 分片：`v4_core` 248 + `v4_mrd` 48 + `v4_b1ift` 7 + `v4_aligned_mat` 7）HTCondor 执行与仓库单测（`34/34 PASS`）的精确可复现路径与命令。

---

## 1. 精确 40 位 Git Commit SHAs、分支拓扑与 14 份导出补丁

### 1.1 上游基准与历史参考

共享对象库位于 `/eos/home-x/xcheng/FASER/calypso/.git`（`core.fsync` 未设置，已验证 `0` 个 0 字节松散对象）；原始工作区未改写历史。本文档全部完整 SHA 均为精确 40 位十六进制并经 `git rev-parse` 逐一核对。

| 角色 / 引用 | 完整 40 位 Commit SHA | 说明 |
| --- | --- | --- |
| `official/master` | `43dc6000bddc02c05a5526e468edddfbd5855d93` | 官方 `master`（含 `!530`, `!531`, `!532`） |
| 上游 Draft `!529` | `da076044d19beab5d42c056c2e353efb0aeaf0a4` | `6 commits` (`43dc6000..da076044`, `33f, +1,012/-393`, 含 `!533`) |
| 原始已推送 `!523` | `ebadaa491aa556e1f6a3575bc3165ccec02f46d1` | `841f0218..ebadaa49` (`11c, 55f, +4,416/-1,633`, 含 `2.27 MB` `.json.gz`) |
| 原始本地 `!523` (`backup/original-mr523`) | `92edaf0df6653501af30bdbe9a5e997237254914` | `dbe925de..92edaf0d` (`26c, 104f, +19,862/-2,892`, 含 `2.27 MB` `.json.gz`) |

### 1.2 Round 3 最终 8-MR 零冲突重构栈与验证分支（全部 `0` 二进制）

| 节点 | Git 分支 | 基底 | 完整 40 位 HEAD SHA | Diffstat（来自 [final_diffstat_comparison.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/final_diffstat_comparison.md)） |
| --- | --- | :-: | --- | --- |
| **MR B0** | `review/prereq-cli-safety` | `43dc6000` | `432aae3481524a42a7e37c294d0bd63f048c676e` | `1c, 25f, +1,624 / -223`（未变；含 `R1`、`R3`、`faser_ntuple_maker.py:160,225` `f`-string 及既有 `iseed` 赋值） |
| **MR A** *(独立于 `MR B0`)* | `review/geometry-rotation-core` | `43dc6000`<br>*(前缀 `!529` `da076044`)* | `3407af97d62d127fe8d897c79caa6b3380967989`<br>*(`C7` `1991336ee487e21ef12d89ad6786b89cf82ebba4`,<br>`C8` `f2d32cb348fc737b98eb45a3b6e02f2ca4c08f80`,<br>`C9` `79fa5866fe450f36edf5fc7ead8473ba0aeadbb0`,<br>`C10` `3407af97d62d127fe8d897c79caa6b3380967989`)* | vs `43dc6000`: `10c, 73f, +7,780 / -950`<br>vs `da076044`: `4c, 69f, +7,189 / -978`<br>生产 `C7..C9` (`da076044..79fa5866`): `3c, 49f, +2,373 / -937`<br>*(含 `P1-1` `NtupleDumperAlg.cxx` 修复+单测与 `P1-2` `isValidCenteredSiliconMeta`)* |
| **BASE_A** | `integration/base-a` | `43dc6000` (`B0 + A`) | `739978feaeba60314260b2312bed75837b5d022d`<br>*(tree `895e37f124c52125bab321f468cdbfc5943034d0`)* | `12c, 78f, +8,176 / -1,024`（`MR B0 x MR A` `0` 冲突合并） |
| **`B1_ift` 控制臂** | `validation/b1-ift-control` | `da076044` + `432aae34`<br>*(纯合并父提交 `ef44023dd6a9a40a7e8fd478449932193738b549`)* | `5d9e2b4dc6cb2abad310f406853f7fcb442cf8fc` | 内部 `R9` 验证分支（未变）：纯合并父提交 `ef44023d` 与 `MR A` 零冲突合并为 `895e37f124c5`；tip `5d9e2b4d` 仅加 2 处验证守卫（`ActsGeometryConfig.py` + `RootTrajectorySummaryWriterTool.cxx`），Phase F-v4 强制以 `--inject-b1-rot` 读出 |
| **MR B3** | `review/tracking-bugfix-writers` | `739978fe` | `77782ba2402dd8b4ed7531bbeeee4ee7c69df19f` | `1c, 21f, +3,433 / -1,807` |
| **MR B2** | `review/tracking-bugfix-seeding` | `77782ba2` | `d2f268ae3adfa93be6bea002e34bb304207e3ff5` | `1c, 10f, +1,493 / -445`（`iseed` 种子传播修复） |
| **MR B1** *(== `validation/mra-plus-mrb`)* | `review/tracking-bugfix-fitter` | `d2f268ae` | `9fdbf53c44f085910de0cb3acd255200b4c3098f` | `1c, 14f, +2,252 / -189`<br>*(B 栈 vs `BASE_A`: `3c, 39f, +7,178 / -2,441`)* |
| **MR C1** | `review/material-map-mapping` | `739978fe` | `8c44ff7f56b68eaeca2c7568c8ebfc7f83c65c56` | `1c, 21f, +2,332 / -350` |
| **MR C2** | `review/material-map-geometry` | `739978fe` | `2984973136411211af630ec684d7501079f345b9` | `1c, 8f, +422 / -78`（修复 `P3` 41 位笔误；精确 40 位 SHA） |
| **MR D** | `review/optional-features` | `9fdbf53c` | `172700e93edea52f39222eed390edf2c25c73556`<br>*(`D1` `6b463e1cee82f180c3edd4b9f2cbcbd47b60ad4d`,<br>`D2` `172700e93edea52f39222eed390edf2c25c73556`)* | `2c, 11f, +771 / -10` (`D1` `6f, +213/-10`; `D2` `7f, +558/-0`) |
| **FULL_STACK** | `validation/fullstack-v3` | `43dc6000` (3-way octopus) | `e92eed79802739dc2231bc83732edd0a9633b1fd`<br>*(tree `ea5eb3d305455c7d5cb5d562dc038ac8f53614bc`)* | `20c, 124f, +18,378 / -3,402`（`27/27` CTest 覆盖全部 7 个改动包） |
| *历史 Part 1 消融树* | *`validation/b1-ablation`* | *旧 `BASE_A`* | *`bd4ed9cd2c98d9d1f95daeb75eccdb52c638f546`* | *仅用于历史 Phase F-v2 Part 1 消融（`ctest_rc=8`, `9/14`），不提交上游，与终版 `MR B1`（`9fdbf53c`, `23/23 PASS`）严格分离* |

**零冲突合并矩阵复核**（[merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/merge_conflicts_v2.txt)）：`12/12` 两两合并（含 `B0 x A` `432aae34 x 3407af97` 与 `b1_ift` 纯合并父提交 `ef44023d x 3407af97` 均产出精确树 `895e37f124c5`）+ `1/1` 全栈 3-way 合并 `(B0+A+B3+B2+B1+D) x (C1+C2)` 全部 `rc = 0`, `conflicts = 0`，合并树 SHA `ea5eb3d305455c7d5cb5d562dc038ac8f53614bc` 与 `validation/fullstack-v3`（`e92eed79^{tree}`）逐字节一致。

### 1.3 全部 14 份导出补丁与精确空白检查结果

目录：`/eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches/`（逐字节镜像至 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/patches/`；`10` 个 `.patch` + `4` 个 `git format-patch` 序列目录，`0` 二进制）：

- **严格空白检验 (`git apply --check --whitespace=error`)**：**`12/14` 份补丁（覆盖全部新增提交 `MR B0`, `C7..C10`, `B3`, `B2`, `B1`, `C1`, `C2`, `D1`, `D2`）以 `0` 空白告警、`0` 二进制通过**；`14/14` 份均在干净 `/tmp` `git archive` 上无冲突 cleanly apply。
- **保留上游 `!529` 原前缀的 2 份全量补丁空白明细**：在 `MR_A_vs_master_43dc6000/`（`0001`–`0010`）与 `MR_A_vs_master_43dc6000.patch` 中，尾随空白告警全部源自未修改的上游 Draft `!529` 前缀提交 `43dc6000..da076044`（`0001`: `110` 行、`0002`: `2` 行、`0005`: `1` 行；合并补丁残存 `68` 行），刻意原样保留以维护 `!529` 原作者与 commit 历史。

| # | 补丁产物 | 范围 | 大小 | 干净 `/tmp` 检验 |
| :-: | --- | :-: | --: | :-: |
| 1 | `MR_B0_prereq_cli_safety.patch` | `43dc6000 -> 432aae34` | `108 KB` | **PASS** (`0` ws, `0` bin) |
| 2 | `MR_A_vs_MR529_da076044/` (`0001`–`0004`) | `da076044 -> 3407af97` | `448 KB` | **PASS** (`4/4`, `0` ws, `0` bin) |
| 3 | `MR_A_vs_MR529_da076044.patch` | `da076044 -> 3407af97` | `441 KB` | **PASS** (`0` ws, `0` bin) |
| 4 | `MR_A_vs_master_43dc6000/` (`0001`–`0010`) | `43dc6000 -> 3407af97` | `606 KB` | **PASS** (`10/10`, 仅 `!529` `0001`:110 / `0002`:2 / `0005`:1) |
| 5 | `MR_A_vs_master_43dc6000.patch` | `43dc6000 -> 3407af97` | `505 KB` | **PASS** (仅 `!529` 前缀残存 `68` 行, `0` 新增 ws) |
| 6 | `MR_B3_writers.patch` | `739978fe -> 77782ba2` | `273 KB` | **PASS** (`0` ws, `0` bin) |
| 7 | `MR_B2_seeding.patch` | `77782ba2 -> d2f268ae` | `95 KB` | **PASS** (`0` ws, `0` bin) |
| 8 | `MR_B1_fitter.patch` | `d2f268ae -> 9fdbf53c` | `149 KB` | **PASS** (`0` ws, `0` bin) |
| 9 | `MR_B_stack_on_BASE_A/` (`0001`–`0003`) | `739978fe -> 9fdbf53c` | `517 KB` | **PASS** (`3/3`, `0` ws, `0` bin) |
| 10 | `MR_B_stack_on_BASE_A.patch` | `739978fe -> 9fdbf53c` | `505 KB` | **PASS** (`0` ws, `0` bin) |
| 11 | `MR_C1_material_mapping.patch` | `739978fe -> 8c44ff7f` | `141 KB` | **PASS** (`0` ws, `0` bin) |
| 12 | `MR_C2_material_geometry.patch` | `739978fe -> 29849731` | `42 KB` | **PASS** (`0` ws, `0` bin) |
| 13 | `MR_D_optional_features/` (`0001`–`0002`) | `9fdbf53c -> 172700e9` | `52 KB` | **PASS** (`2/2`, `0` ws, `0` bin) |
| 14 | `MR_D_optional_features.patch` | `9fdbf53c -> 172700e9` | `48 KB` | **PASS** (`0` ws, `0` bin) |

### 1.4 推送上游前 Git Author 身份规范化命令

```bash
# 仅重写 MR A 新增的 C7..C10，严格保留 !529 原 6 个 commit (4af9b1df..da076044) 署名
git -C /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/mra_core \
  rebase --exec 'git commit --amend --no-edit --author="Xing Cheng <xing.cheng@cern.ch>"' da076044
```

---

## 2. 隔离 Worktrees、13 套构建目录（`289/289` CTest）与编译命令

### 2.1 运行环境与软件栈
- **主机**：`lxplus901.cern.ch`（AlmaLinux 9 / EL9，28 CPUs）
- **Athena / ACTS**：`Athena,24.0.41`、`BINARY_TAG=x86_64-el9-gcc13-opt`（GCC `13.1.0`）、ACTS `v32.0.2`
- **Python 分析环境**：`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`
- **标准材料图**：`/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json`（SHA-256 `0dc70dede972aeb00ef3846a78483aacae93fdb18fab157f4b53fc677ccd33b1`）
- **对齐材料图对照（`P1-4`/`§2`）**：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/material-maps-alma9-no4passive.json`（`45,070,116 B`，SHA-256 `3134205433eaa415488b4e93d51c8ede317a7fe72b01df92288732a514967e92`，仅移除 4 个零厚度被动条目 `(4,1,1),(7,1,1),(8,2,1),(10,2,1)`）

### 2.2 Worktree 与全部 13 套最终构建映射

Worktree 根目录：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/`
Build 根目录：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/`

| 构建目录 | Worktree 目录 | 绑定分支 / SHA | CTest (real, `ctest.log`) |
| --- | --- | --- | :-: |
| `builds/b0_master_43dc6000` | `worktrees/b0_master_43dc6000` | `43dc6000` | **`41/41 PASS`** (`443.57s`) |
| `builds/b1_mr529_da076044` | `worktrees/b1_mr529_da076044` | `da076044` | **`42/42 PASS`** (`459.42s`) |
| `builds/mrb0_prereq` | `worktrees/mrb0_prereq` | `review/prereq-cli-safety` (`432aae34`) | **`9/9 PASS`** (`307.45s`) |
| `builds/mra_v2` | `worktrees/mra_core` | `review/geometry-rotation-core` (`3407af97`) | **`16/16 PASS`** (`654.33s`) |
| `builds/base_a` | `worktrees/base_a` | `integration/base-a` (`739978fe`) | **`17/17 PASS`** (`682.09s`) |
| `builds/b1_ift` | `worktrees/b1_ift` | `validation/b1-ift-control` (`5d9e2b4d`) | **`10/10 PASS`** (`317.26s`) |
| `builds/mrb_writers_v2` | `worktrees/mrb_writers` | `review/tracking-bugfix-writers` (`77782ba2`) | **`21/21 PASS`** (`684.37s`) |
| `builds/mrb_seeding_v2` | `worktrees/mrb_seeding` | `review/tracking-bugfix-seeding` (`d2f268ae`) | **`22/22 PASS`** (`687.27s`) |
| `builds/mra_plus_mrb_v2` | `worktrees/mra_plus_mrb` | `validation/mra-plus-mrb` (`9fdbf53c`) | **`23/23 PASS`** (`572.63s`) |
| `builds/mrd_v2` | `worktrees/mrd_optional` | `review/optional-features` (`172700e9`) | **`24/24 PASS`** (`568.31s`) |
| `builds/mrc1_mapping` | `worktrees/mrc1_mapping` | `review/material-map-mapping` (`8c44ff7f`) | **`20/20 PASS`** (`597.37s`) |
| `builds/mrc2_geometry` | `worktrees/mrc2_geometry` | `review/material-map-geometry` (`29849731`) | **`17/17 PASS`** (`578.23s`) |
| `builds/fullstack_v3` | `worktrees/fullstack_v3` | `validation/fullstack-v3` (`e92eed79`) | **`27/27 PASS`** (`517.53s`) |
| *`builds/b1_ablation` (历史)* | *`worktrees/b1_ablation`* | *`bd4ed9cd` (Part 1 开关专用)* | *`9/14` (`250.33s`, 5 项旧基线失败)* |

### 2.3 构建与 CTest 复现命令

```bash
# 1. 全量基线构建 (B0 / B1)
bash /eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/build_one_baseline.sh \
  b0_master_43dc6000 \
  /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/b0_master_43dc6000 16

bash /eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/build_one_baseline.sh \
  b1_mr529_da076044 \
  /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/b1_mr529_da076044 16

# 2. ABI 闭合 Overlay 构建 (自动执行 install、env -i 校验、build_manifest.json 与 ctest -j4 --output-on-failure)
# 注：默认 -DFASER_ENABLE_EOS_TESTS=OFF，全部必跑 CTest 不依赖 /eos
for spec in \
  "mrb0_prereq:mrb0_prereq" \
  "mra_v2:mra_core" \
  "base_a:base_a" \
  "b1_ift:b1_ift" \
  "mrb_writers_v2:mrb_writers" \
  "mrb_seeding_v2:mrb_seeding" \
  "mra_plus_mrb_v2:mra_plus_mrb" \
  "mrd_v2:mrd_optional" \
  "mrc1_mapping:mrc1_mapping" \
  "mrc2_geometry:mrc2_geometry" \
  "fullstack_v3:fullstack_v3"; do
  name="${spec%%:*}"; wt="${spec##*:}"
  bash /eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/build_overlay_branch.sh \
    "$name" "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/$wt" 16
done
```

---

## 3. 冻结输入样本清单（19 个 EOS 文件，31 分片 / 臂）

配置冻结于 [phase_f_config.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/phase_f_config.py)：

| 组别 | 数据集键 | 精确 EOS 文件路径 | 分片与事件范围 (`skip`, `nevents`) | 几何 / 条件 |
| :-: | --- | --- | --- | --- |
| **P1** | `100047` ($\mu^-$) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100047/rdo/s0013/FaserMC-MC24_PG_mumi_fasernu_5mrad_flukaE-100047-00000-00049-s0013-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,500)`, `s1(500,500)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P1** | `100048` ($\mu^+$) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100048/rdo/s0013/FaserMC-MC24_PG_mupl_fasernu_5mrad_flukaE-100048-00000-00049-s0013-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,500)`, `s1(500,500)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P2** | `100116` ($\mu^+$ `2D_fluka`) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100116/rdo/s0012/FaserMC-MC24_PG_mupl_fasernu_2D_fluka-100116-00000-00009-s0012-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,1000)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P2** | `100117` ($\mu^-$ `2D_fluka`) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100117/rdo/s0012/FaserMC-MC24_PG_mumi_fasernu_2D_fluka-100117-00000-00009-s0012-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,1000)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P3** | `110051_f00..f03` | `/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-{00000-00009,00010-00019,00020-00029,00030-00039}-master_dev-RDO.root` | 4 文件 × `(0, 1000)` = `4,000` (3-st `fwd`+`bwd`) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P3** | `110038_f00..f01` | `/eos/experiment/faser/data0/sim/mc24/foresee/110038/rdo/master_dev/FaserMC-MC24_FS_Aee_100MeV_1Em5-110038-{00000-00003,00004-00007}-master_dev-RDO.root` | 2 文件 × `s0(0,1000), s1(1000,1000)` = `4` 分片 = `4,000` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P4** | `ov_008749_{b00,b22}` | `/eos/experiment/faser/data0/overlay/008749/OverlaidRDOs/myOverlay_{PosBin0_NegBin0,PosBin2_NegBin2}-RDO.pool.root` | 2 分片 × full (`nevents=-1`) | `TI12Data04` / `OFLCOND-FASER-05` |
| **P4** | `ov_10004X_{b00,b22}` | `/eos/experiment/faser/data0/overlay/10004X/OverlaidRDOs/myOverlay_{PosBin0_NegBin0,PosBin2_NegBin2}-RDO.pool.root` | 2 分片 × full (`nevents=-1`) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P5** | `100130` / `200006` (强子) | `.../100130/rdo/s0013/FaserMC-MC24_PG_kshort_end_fasernu_xin-100130-00000-00009-s0013-RDO.root`<br>`.../200006/rdo/dev/FaserMC-MC22_Genie_all_6invab-200006-00080-00089-RDO.root` | 各 `1` 分片 `(0, 200)` = `400` ev (`fwd`+`bwd`) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P5** | `data_015849` (4-st 实数据) | `/eos/experiment/faser/raw/2024/015849/Faser-Physics-015849-00010.raw` | `1` 分片 `(0, 500)` (`use_ift=True`, `fwd`+`merge`) | `TI12Data04` / `OFLCOND-FASER-05` |
| **P5** | `data_020012` / `data_022404` | `/eos/experiment/faser/raw/2025/020012/Faser-Physics-020012-00010.raw`<br>`/eos/experiment/faser/raw/2026/022404/Faser-Physics-022404-00010.raw` | 各 `1` 分片 `(0, 500)` (`use_ift=False`, PixelPS) | `TI12Data05` / `OFLCOND-FASER-06` |

---

## 4. HTCondor Phase F-v4 执行记录（`310/310`）、提交与聚合命令

### 4.1 HTCondor 调度与 Cluster ID 台账

两波提交前均实时查询 `condor_status -schedd` 与 `condor_q -name <schedd> -totals`（完整负载快照与选择依据见 [phase_f_v4_schedd_manifest.json](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_schedd_manifest.json)，两波均选择兼容标准 AFS/EOS/EL9/CVMFS 且运行负载与排队最低的 `bigbird21.cern.ch`：Wave 1 `491/10,055` 运行 `4.88%`、`0` live idle、`0` held；Wave 2 `476/10,055` 运行 `4.73%`、`0` live idle、`0` held）。AFS 提交目录初始提交 `195K`，作业全部完结含 post-run `meta_logs/` 实测 `du -sch ~/condor/geoRotation_test/mr523_audit/phase_f_v4_*` 合计 **`915K`**（`phase_f_v4_core = 688K`、`phase_f_v4_mrd = 151K`、`phase_f_v4_b1ift = 38K`、`phase_f_v4_aligned_mat = 38K`）：

| 套件 | 波次 | 臂范围 | Schedd | Cluster IDs (`longlunch` / `microcentury`) | 作业数 | 状态 |
| --- | :-: | --- | --- | --- | :-: | --- |
| **`phase_f_v4_b1ift`** | Wave 1 | `B1_ift` × 7 个 4-st 分片（`inject_b1_rot`） | `bigbird21.cern.ch` | `2248311` (`6`) / `2248312` (`1`) | **7** | **`7/7 ok`**, `all_frame_sanity_pass`, `0` 违规 |
| **`phase_f_v4_aligned_mat`** | Wave 1 | `B0_prereq_aligned_mat` × 7 个 4-st 分片（`no4passive`） | `bigbird21.cern.ch` | `2248313` (`6`) / `2248314` (`1`) | **7** | **`7/7 ok`**, `B4 vs aligned_mat` 严格 `0.0` |
| **`phase_f_v4_core`** | Wave 2 | `B0`, `B0_prereq`, `B1`, `B4`, `B5`, `B6`, `B7`, `B8` × 31 分片 | `bigbird21.cern.ch` | `2248315` (`192`) / `2248316` (`56`) | **248** | **`248/248 ok`**, `strict_gates PASS`, `0` 违规 |
| **`phase_f_v4_mrd`** | Wave 2 | `B8_def`, `B8_tan`, `B8_tancov`, `B8_smooth` × 12 分片 | `bigbird21.cern.ch` | `2248317` (`8`) / `2248318` (`40`) | **48** | **`48/48 ok`**, `strict_gates PASS`, `0` 违规 |

### 4.2 准备、提交、聚合与仓库单测命令（从仓库根目录直接执行）

```bash
cd /eos/home-x/xcheng/FASER/geoRotation_test

# 1. 仓库 fail-closed 门禁单测 (34/34 PASS，含全部 7 项 P1-4 故障注入)
python3 -B -m unittest discover -s tests -p "test_mr523_audit_validation.py" -v

# 2. Phase F-v4 四套件准备与提交 (强制 40 位构建 SHA 校验，共 310 作业)
python3 scripts/mr523_audit/prepare_phase_f.py \
  --suite v3_b1ift --run-id phase_f_v4_b1ift --submit --schedd bigbird21.cern.ch

python3 scripts/mr523_audit/prepare_phase_f.py \
  --suite v4_aligned_mat --run-id phase_f_v4_aligned_mat --submit --schedd bigbird21.cern.ch

python3 scripts/mr523_audit/prepare_phase_f.py \
  --suite v3_core --run-id phase_f_v4_core --submit --schedd bigbird21.cern.ch

python3 scripts/mr523_audit/prepare_phase_f.py \
  --suite v3_mrd --run-id phase_f_v4_mrd --submit --schedd bigbird21.cern.ch

# 3. 逐套件聚合、Strict Gates 检查、跨套件汇总 (--strict fail-closed) 与出图
source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh

for pair in \
  "v3_core:phase_f_v4_core" \
  "v3_mrd:phase_f_v4_mrd" \
  "v3_b1ift:phase_f_v4_b1ift" \
  "v4_aligned_mat:phase_f_v4_aligned_mat"; do
  suite="${pair%%:*}"; rid="${pair##*:}"
  python3 analysis/mr523_audit/aggregate_and_plot.py \
    --suite "$suite" --run-id "$rid" \
    --out-dir "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/${rid}/report" \
    --strict-gates
done

python3 analysis/mr523_audit/summarize_phase_f_v3.py \
  --core-run phase_f_v4_core --mrd-run phase_f_v4_mrd \
  --b1ift-run phase_f_v4_b1ift --aligned-mat-run phase_f_v4_aligned_mat \
  --out-json /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v4_cross_suite_summary.json \
  --strict
```

---

## 5. `P1-1`/`P1-2`/`R4` 与全栈专项验证复现命令

```bash
# 1. 独立 MR A (3407af97) 专项 CTest (含 P1-1 LowHitPurityAndBranchSync 与 P1-2 Case N1..N5 / R4 neg3)
source /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/mra_v2/install/setup.sh
ctest --test-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/mra_v2/build \
  -R "LowHitPurityAndBranchSync|FaserActsFrameTransforms|FaserActsGeometryBoundary|MultiEpochMaterial|TrkTrackCovarianceStoreGate|PocaAndCovarianceBasis|NtupleFrameRoundtripPOCA|WriterLayer1Safety" \
  --output-on-failure

# 2. 独立 MR A P1-1 定向单事例回放 (110038_f00:780 & 100047:1712)
# 冻结输出: validation/r3_mra_standalone_p1_1_p1_2.json
faser_reco.py /eos/experiment/faser/data0/sim/mc24/foresee/110038/rdo/master_dev/FaserMC-MC24_FS_Aee_100MeV_1Em5-110038-00000-00003-master_dev-RDO.root \
  --geom TI12MC04 --cond OFLCOND-FASER-05 --skip 780 --nevents 1 --isMC --noIFT [--rotateACTS]
faser_ntuple_maker.py "$XAOD" --geom TI12MC04 --cond OFLCOND-FASER-05 --CKFTrackType backward --isMC [--rotateACTS] --outfile bwd_e780.root

# 3. P1-2 +250 mm x 平移坏图负例探针 (MRC1 8c44ff7f rc=1 INVALID + live mra_v2 3407af97 rc=1 FATAL 11/12)
# 冻结输出: validation/r4_negative_probes.txt & validation/r3_mra_standalone_p1_1_p1_2.json
python3 /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/mrc1_mapping/install/bin/validate_or_rotate_material_map.py \
  validate /tmp/neg_shifted_vol25_lay2_apr1_x250.json --frame unrotated

# 4. 全栈 27/27 CTest 一键复测 (validation/fullstack-v3 e92eed79)
ctest --test-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/fullstack_v3/build \
  -j4 --output-on-failure
```
