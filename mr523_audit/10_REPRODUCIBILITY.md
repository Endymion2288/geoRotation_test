# MR !523 Remediation v2 与 Phase F-v2 验证复现手册（Reproducibility Record）

- **文档编号**：`10_REPRODUCIBILITY.md`
- **日期**：2026-12-30（Remediation v2 终版）
- **适用范围**：记录 8-MR 零冲突重构栈、14 份零二进制补丁、全部编译/CTest、Option II 单事件重放、`material_v2.csv` 原生查表、Phase F-v2 Part 1 (`192/192`) 与 Part 2 (`248/248`) HTCondor 验证以及仓库单测的精确可复现路径与命令。

---

## 1. 精确 Git Commit SHAs、分支拓扑与 14 份导出补丁

### 1.1 上游基准与历史参考

共享对象库位于 `/eos/home-x/xcheng/FASER/calypso/.git`（`core.fsync` 未设置，已验证松散对象 `0` 个 0 字节文件）；原始工作区未改写历史。

| 角色 / 引用 | 完整 40 位 Commit SHA | 说明 |
| --- | --- | --- |
| `official/master` | `43dc6000bddc02c05a5526e468edddfbd5855d93` | 官方 `master`（含 `!530`, `!531`, `!532`） |
| 上游 Draft `!529` | `da076044d19beab5d42c056c2e353efb0aeaf0a4` | `6 commits` (`43dc6000..da076044`, `33f, +1,012/-393`, 含 `!533`) |
| 原始已推送 `!523` | `ebadaa491aa556e1f6a3575bc3165ccec02f46d1` | `841f0218..ebadaa49` (`11c, 55f, +4,416/-1,633`, 含 `2.27 MB` `.json.gz`) |
| 原始本地 `!523` (`backup/original-mr523`) | `92edaf0df6653501af30bdbe9a5e997237254914` | `dbe925de..92edaf0d` (`26c, 104f, +19,862/-2,892`, 含 `2.27 MB` `.json.gz`) |

### 1.2 最终 8-MR 零冲突重构栈（全部 `0` 二进制）

| 节点 | Git 分支 | 基底 | 完整 40 位 HEAD SHA | Diffstat（来自 `final_diffstat_comparison.md`） |
| --- | --- | :-: | --- | --- |
| **MR B0** | `review/prereq-cli-safety` | `43dc6000` | `5420395eda416a479b501732b580c88f1b5e9292` | `1c, 11f, +348 / -75` |
| **MR A** | `review/geometry-rotation-core` | `43dc6000` *(前缀 `!529` `da076044`)* | `a44e6faab4edf9f804d0c827e045b2fb084724f6`<br>*(`C7` `6cea44b9`, `C8` `96f0ec50`, `C9` `7fae79ff`, `C10` `a44e6faa`)* | vs `43dc6000`: `10c, 62f, +3,870 / -802`<br>vs `da076044`: `4c, 51f, +3,276 / -827`<br>生产 `C7..C9` (`da076044..7fae79ff`): `3c, 42f, +1,797 / -787` |
| **BASE_A** | `integration/base-a` | `43dc6000` (`B0 + A`) | `0f6000ac9d7decde29997e96379c8ebba39de212` | `12c, 67f, +4,216 / -876` |
| **MR B3** | `review/tracking-bugfix-writers` | `0f6000ac` | `5e9777c8d5a67e46bb847dbd6bfe12d9c047a5f7` | `1c, 21f, +3,441 / -1,792` |
| **MR B2** | `review/tracking-bugfix-seeding` | `5e9777c8` | `6127061e7732337803a6911e8d7bc60ef9bda242` | `1c, 10f, +1,493 / -445` |
| **MR B1** *(== `validation/mra-plus-mrb`)* | `review/tracking-bugfix-fitter` | `6127061e` | `d7e13ccae6e0cef3eb55f1f1e95a97f146fbe3af` | `1c, 14f, +1,893 / -189`<br>*(B 栈 vs `BASE_A`: `3c, 39f, +6,827 / -2,426`)* |
| **MR C1** | `review/material-map-mapping` | `0f6000ac` | `cf4cf105c1de4fa01d136859df8249663af8d561` | `1c, 21f, +1,796 / -350` |
| **MR C2** | `review/material-map-geometry` | `0f6000ac` | `f7b2d67e0936f1ed934047764471ba8fee0d4a7a` | `1c, 8f, +425 / -78` |
| **MR D** | `review/optional-features` | `d7e13cca` | `74a3e0300c9f463c00809af5cfb705f16e9e7780`<br>*(`D1` `1f81421972f83ea93f96ba057cd603ffd02b809a`)* | `2c, 11f, +771 / -10` (`D1` `6f, +213/-10`; `D2` `7f, +558/-0`) |
| **Part 1 消融开关树** | `validation/b1-ablation` | `a6dff5d5` *(相对 `0f6000ac` `0` 生产 diff)* | `builds/b1_ablation`: `bd4ed9cd2c98d9d1f95daeb75eccdb52c638f546`<br>分支 tip (`worktrees/b1_ablation`): `5a57cd61` *(仅测试 `surfaceTolerance` 更新)* | 仅用于 Phase F-v2 Part 1 16 臂单因素开关实验（不提交上游；`bd4ed9cd` 含 3 处修复前 C10 测试差异，`ctest_rc=8`, `verify_rc=0`） |

**零冲突合并矩阵复核**（[merge_conflicts_v2.txt](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/merge_conflicts_v2.txt)）：`11/11` 两两合并 + `1/1` 全栈 3-way 合并 `(B0+A+B3+B2+B1+D) x (C1+C2)` 全部 `rc = 0`, `conflicts = 0`, 合并树 SHA `b97ed863f6a5`。

### 1.3 全部 14 份导出补丁路径（均经干净 `/tmp` `git archive` `git apply --check --whitespace=error` 验证）

目录：`/eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches/`（10 个 `.patch` 文件 + 4 个 `git format-patch` 序列目录，`0` 二进制，`0` 旧补丁残留）：

1. `MR_B0_prereq_cli_safety.patch`（`43dc6000 -> 5420395e`, `37 KB`）
2. `MR_A_vs_MR529_da076044/`（`0001`–`0004`, `da076044 -> a44e6faa`, `259 KB`）
3. `MR_A_vs_MR529_da076044.patch`（`da076044 -> a44e6faa`, `249 KB`）
4. `MR_A_vs_master_43dc6000/`（`0001`–`0010`, `43dc6000 -> a44e6faa`, `417 KB`）
5. `MR_A_vs_master_43dc6000.patch`（`43dc6000 -> a44e6faa`, `318 KB`）
6. `MR_B3_writers.patch`（`0f6000ac -> 5e9777c8`, `272 KB`）
7. `MR_B2_seeding.patch`（`5e9777c8 -> 6127061e`, `95 KB`）
8. `MR_B1_fitter.patch`（`6127061e -> d7e13cca`, `130 KB`）
9. `MR_B_stack_on_BASE_A/`（`0001`–`0003`, `0f6000ac -> d7e13cca`, `501 KB`）
10. `MR_B_stack_on_BASE_A.patch`（`0f6000ac -> d7e13cca`, `485 KB`）
11. `MR_C1_material_mapping.patch`（`0f6000ac -> cf4cf105`, `115 KB`）
12. `MR_C2_material_geometry.patch`（`0f6000ac -> f7b2d67e`, `41 KB`）
13. `MR_D_optional_features/`（`0001`–`0002`, `d7e13cca -> 74a3e030`, `56 KB`）
14. `MR_D_optional_features.patch`（`d7e13cca -> 74a3e030`, `48 KB`）

### 1.4 推送上游前 Git Author 身份规范化检查

新增提交当前署名需在推送 CERN GitLab 前改写为官方实名与 `@cern.ch` 邮箱，**严格保留** `!529` 前缀 `4af9b1df..da076044` 原作者署名：

```bash
# 示例：仅重写 MR A 新增的 C7..C10，不改动 !529 原 6 个提交
git -C /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/mra_core \
  rebase --exec 'git commit --amend --no-edit --author="Xing Cheng <xing.cheng@cern.ch>"' da076044
```

---

## 2. 隔离 Worktrees、构建目录与编译 / CTest 命令

### 2.1 运行环境与软件栈
- **主机**：`lxplus901.cern.ch`（AlmaLinux 9 / EL9，28 CPUs）
- **Athena / ACTS**：`Athena,24.0.41`、`BINARY_TAG=x86_64-el9-gcc13-opt`（GCC `13.1.0`）、ACTS `v32.0.2`
- **Python 分析环境**：`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`
- **材料图**：标准 CVMFS 未旋转材料图 `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json`（SHA-256 `0dc70dede972aeb00ef3846a78483aacae93fdb18fab157f4b53fc677ccd33b1`）

### 2.2 Worktree 与最终构建目录映射

Worktree 根目录：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/`
Build 根目录：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/`

| 构建目录 | Worktree 目录 | 绑定分支 / SHA | `build_manifest.json` 校验 | 逐构建 CTest |
| --- | --- | --- | :-: | :-: |
| `builds/b0_master_43dc6000` | `worktrees/b0_master_43dc6000` | `43dc6000` | `PASS` | `41/41 PASS` (`443.57s`) |
| `builds/b1_mr529_da076044` | `worktrees/b1_mr529_da076044` | `da076044` | `PASS` | `42/42 PASS` (`459.42s`) |
| `builds/mrb0_prereq` | `worktrees/mrb0_prereq` | `review/prereq-cli-safety` (`5420395e`) | `status=ok`, `verify_rc=0` | `7/7 PASS` (`147.46s`) |
| `builds/mra_v2` | `worktrees/mra_core` | `review/geometry-rotation-core` (`a44e6faa`) | `status=ok`, `verify_rc=0` | `12/12 PASS` (`328.67s`) |
| `builds/base_a` | `worktrees/base_a` | `integration/base-a` (`0f6000ac`) | `status=ok`, `verify_rc=0` | `13/13 PASS` (`331.80s`) |
| `builds/mrb_writers_v2` | `worktrees/mrb_writers` | `review/tracking-bugfix-writers` (`5e9777c8`) | `status=ok`, `verify_rc=0` | `17/17 PASS` (`367.88s`) |
| `builds/mrb_seeding_v2` | `worktrees/mrb_seeding` | `review/tracking-bugfix-seeding` (`6127061e`) | `status=ok`, `verify_rc=0` | `18/18 PASS` (`395.78s`) |
| `builds/mra_plus_mrb_v2` | `worktrees/mra_plus_mrb` | `validation/mra-plus-mrb` (`d7e13cca`) | `status=ok`, `verify_rc=0` | `19/19 PASS` (`366.76s`) |
| `builds/mrd_v2` | `worktrees/mrd_optional` | `review/optional-features` (`74a3e030`) | `status=ok`, `verify_rc=0` | `20/20 PASS` (`395.84s`) |
| `builds/mrc1_mapping` | `worktrees/mrc1_mapping` | `review/material-map-mapping` (`cf4cf105`) | `status=ok`, `verify_rc=0` | `16/16 PASS` (`333.11s`) |
| `builds/mrc2_geometry` | `worktrees/mrc2_geometry` | `review/material-map-geometry` (`f7b2d67e`) | `status=ok`, `verify_rc=0` | `13/13 PASS` (`327.33s`) |
| `builds/b1_ablation` | `worktrees/b1_ablation` | 构建提交 `bd4ed9cd` *(父 `a6dff5d5`，相对 `0f6000ac` `0` 生产 diff)*；分支 `validation/b1-ablation` tip `5a57cd61` *(仅测试 `surfaceTolerance` 更新)* | `verify_rc=0` *(Part 1 开关专用)* | `ctest_rc=8` *(3 处修复前 C10 测试差异；仅用于 Part 1 16 臂消融)* |

### 2.3 构建与 CTest 复现命令

驱动脚本均已纳入仓库 `/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/`（EOS 镜像同步于 `builds/`）：

```bash
# 1. 全量基线构建 (B0 / B1)
bash /eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/build_one_baseline.sh \
  b0_master_43dc6000 \
  /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/b0_master_43dc6000 16

bash /eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/build_one_baseline.sh \
  b1_mr529_da076044 \
  /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/b1_mr529_da076044 16

# 2. 15 包 ABI 闭合 Overlay 构建 (自动执行 install、env -i 校验、build_manifest.json 与 ctest -j4 --output-on-failure)
for spec in \
  "mrb0_prereq:mrb0_prereq" \
  "mra_v2:mra_core" \
  "base_a:base_a" \
  "mrb_writers_v2:mrb_writers" \
  "mrb_seeding_v2:mrb_seeding" \
  "mra_plus_mrb_v2:mra_plus_mrb" \
  "mrd_v2:mrd_optional" \
  "mrc1_mapping:mrc1_mapping" \
  "mrc2_geometry:mrc2_geometry"; do
  name="${spec%%:*}"; wt="${spec##*:}"
  bash /eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/build_overlay_branch.sh \
    "$name" "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/$wt" 16
done
```

---

## 3. 冻结输入样本清单（19 个 EOS 文件，31 分片 / 臂）

精确配置冻结于 [phase_f_config.py](file:///eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_audit/phase_f_config.py)：

| 组别 | 数据集键 | 精确 EOS 文件路径 | 分片与事件范围 (`skip`, `nevents`) | 几何 / 条件 |
| :-: | --- | --- | --- | --- |
| **P1** | `100047` ($\mu^-$) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100047/rdo/s0013/FaserMC-MC24_PG_mumi_fasernu_5mrad_flukaE-100047-00000-00049-s0013-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,500)`, `s1(500,500)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P1** | `100048` ($\mu^+$) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100048/rdo/s0013/FaserMC-MC24_PG_mupl_fasernu_5mrad_flukaE-100048-00000-00049-s0013-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,500)`, `s1(500,500)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P2** | `100116` ($\mu^+$ `2D_fluka`) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100116/rdo/s0012/FaserMC-MC24_PG_mupl_fasernu_2D_fluka-100116-00000-00009-s0012-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,1000)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P2** | `100117` ($\mu^-$ `2D_fluka`) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100117/rdo/s0012/FaserMC-MC24_PG_mumi_fasernu_2D_fluka-100117-00000-00009-s0012-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,1000)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P3** | `110051_f00..f03` | `/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-{00000-00009,00010-00019,00020-00029,00030-00039}-master_dev-RDO.root` | 4 文件 × `(0, 1000)` = `4,000` (3-st `fwd`+`bwd`) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P3** | `110038_f00..f01` | `/eos/experiment/faser/data0/sim/mc24/foresee/110038/rdo/master_dev/FaserMC-MC24_FS_Aee_100MeV_1Em5-110038-{00000-00003,00004-00007}-master_dev-RDO.root` | **2 文件 × `s0(0,1000), s1(1000,1000)` = `4` 分片 = `4,000`** | `TI12MC04` / `OFLCOND-FASER-05` |
| **P4** | `ov_008749_{b00,b22}` | `/eos/experiment/faser/data0/overlay/008749/OverlaidRDOs/myOverlay_{PosBin0_NegBin0,PosBin2_NegBin2}-RDO.pool.root` | 2 分片 × full (`nevents=-1`) | `TI12Data04` / `OFLCOND-FASER-05` |
| **P4** | `ov_10004X_{b00,b22}` | `/eos/experiment/faser/data0/overlay/10004X/OverlaidRDOs/myOverlay_{PosBin0_NegBin0,PosBin2_NegBin2}-RDO.pool.root` | 2 分片 × full (`nevents=-1`) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P5** | `100130` / `200006` (强子) | `.../100130/rdo/s0013/FaserMC-MC24_PG_kshort_end_fasernu_xin-100130-00000-00009-s0013-RDO.root`<br>`.../200006/rdo/dev/FaserMC-MC22_Genie_all_6invab-200006-00080-00089-RDO.root` | 各 `1` 分片 `(0, 200)` = `400` ev (`fwd`+`bwd`) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P5** | `data_015849` (4-st 实数据) | `/eos/experiment/faser/raw/2024/015849/Faser-Physics-015849-00010.raw` | `1` 分片 **`(0, 500)`** (`use_ift=True`, `fwd`+`merge`) | `TI12Data04` / `OFLCOND-FASER-05` |
| **P5** | `data_020012` / `data_022404` | `/eos/experiment/faser/raw/2025/020012/Faser-Physics-020012-00010.raw`<br>`/eos/experiment/faser/raw/2026/022404/Faser-Physics-022404-00010.raw` | 各 `1` 分片 **`(0, 500)`** (`use_ift=False`, PixelPS) | `TI12Data05` / `OFLCOND-FASER-06` |

---

## 4. HTCondor Phase F-v2 执行记录、提交与聚合命令

### 4.1 HTCondor 调度与 Cluster ID 台账

所有提交前均实时查询 `condor_status -schedd` 与 `condor_q -name <schedd> -totals` 选择最空闲且兼容 EL9/AFS/EOS 的 `bigbird` schedd（完整快照见 Part 1 [schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/schedd_manifest.md) 与 Part 2 [schedd_manifest.md](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/schedd_manifest.md)）：

| 套件 / 波次 | 臂范围 | Schedd | Cluster IDs (`longlunch` / `microcentury`) | 作业数 | 状态 |
| --- | --- | --- | --- | :-: | --- |
| **Part 1** (`phase_f_v2_part1`) | 16 个单因素 B1 消融臂 × 12 分片 | `bigbird15.cern.ch` | `17177198` (`microcentury`, 192) | **192** | **`192/192 ok`**, `strict_gates PASS` |
| **Part 2 Wave 1** (`w1`) | `B0`, `B0_prereq`, `B1`, `B4`, `B5` | `bigbird28.cern.ch` | `9972724` (`longlunch`, 110) / `9972725` (`microcentury`, 45) | 155 | `154/155 ok`（`B5_p4_ov_10004X_b00` 由 `w1_retry` 补齐） |
| **Part 2 Wave 1 Retry** (`w1_retry`) | `B5_p4_ov_10004X_b00`（转 `longlunch`） | `bigbird17.cern.ch` | `10035857` (`longlunch`, 1) | 1 | **`1/1 ok`**（Wave 1 `155/155` 完成） |
| **Part 2 Wave 2 Final** (`w2_b2fix`) | `B6`, `B7`, `B8`（修复 `MR B2` `<= 12` 后全量重跑，取代初版 `w2` `17177277`/`17177278`） | `bigbird15.cern.ch` | `17177655` (`longlunch`, 72) / `17177656` (`microcentury`, 21) | 93 | **`93/93 ok`**（Part 2 **`248/248` 完成**, `strict_gates PASS`, `0` 违规） |

### 4.2 准备、提交、聚合与单测命令（从仓库根目录直接运行）

```bash
cd /eos/home-x/xcheng/FASER/geoRotation_test

# 1. 仓库验证单测 (16/16 PASS)
python3 -m unittest discover -s tests -p "test_mr523_audit_validation.py" -v

# 2. Phase F-v2 Part 1 准备与提交 (16 arms x 12 shards = 192)
python3 scripts/mr523_audit/prepare_phase_f.py \
  --suite v2_part1 --run-id phase_f_v2_part1 --submit --schedd bigbird15.cern.ch

# 3. Phase F-v2 Part 2 分波准备与提交 (8 arms x 31 shards = 248)
python3 scripts/mr523_audit/prepare_phase_f.py \
  --suite v2_part2 --run-id phase_f_v2_part2 --wave w1 \
  --arms B0 B0_prereq B1 B4 B5 --submit --schedd bigbird28.cern.ch

python3 scripts/mr523_audit/prepare_phase_f.py \
  --suite v2_part2 --run-id phase_f_v2_part2 --wave w1_retry \
  --arms B5 --only-missing --submit --schedd bigbird17.cern.ch

python3 scripts/mr523_audit/prepare_phase_f.py \
  --suite v2_part2 --run-id phase_f_v2_part2 --wave w2_b2fix \
  --arms B6 B7 B8 --submit --schedd bigbird15.cern.ch

# 4. 聚合、Strict Gates 检查与出图 (仓库根目录直接运行，无需外部镜像)
source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh

python3 analysis/mr523_audit/aggregate_and_plot.py \
  --suite v2_part1 --run-id phase_f_v2_part1 \
  --out-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part1/report \
  --strict-gates

python3 analysis/mr523_audit/aggregate_and_plot.py \
  --suite v2_part2 --run-id phase_f_v2_part2 \
  --out-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v2_part2/final_report \
  --strict-gates
```

---

## 5. Option II 单事件重放与多纪元材料原生查表复现命令

### 5.1 Option II 单事件重放与跨版本 xAOD 读取

在独立临时工作目录内分别 `source` `builds/b0_master_43dc6000/install/setup.sh` 或 `builds/mra_v2/install/setup.sh` 后执行（`B0` 因上游 `faser_reco.py:211` 笔误经 `scripts/mr523_audit/run_upstream_reco_compat.py` 调用，`mra_v2` 直接调用原生 CLI）：

```bash
# 例 1: 100047 entry=39 (3-st backward)
faser_reco.py /eos/experiment/faser/data0/sim/mc24/particle_gun/100047/rdo/s0013/FaserMC-MC24_PG_mumi_fasernu_5mrad_flukaE-100047-00000-00049-s0013-RDO.root \
  --geom TI12MC04 --cond OFLCOND-FASER-05 --skip 39 --nevents 1 --isMC --noIFT
faser_ntuple_maker.py "$XAOD" --geom TI12MC04 --cond OFLCOND-FASER-05 --CKFTrackType backward --isMC --outfile bwd_e39.root

# 例 2: 110051_f02 entry=573 (3-st forward) & 110038_f00 entry=1 (双轨有效 POCA 跨读: OFF/ON)
faser_reco.py "$RDO" --geom TI12MC04 --cond OFLCOND-FASER-05 --skip "$ENTRY" --nevents 1 --isMC --noIFT [--rotateACTS]
faser_ntuple_maker.py "$XAOD" --geom TI12MC04 --cond OFLCOND-FASER-05 --CKFTrackType forward --isMC [--rotateACTS] --outfile "$OUT"
```

### 5.2 多纪元材料原生 ACTS Decoder 查表（生成 `material_v2.csv`）

在 Athena `24.0.41` 下分别 `source` `builds/mra_v2/install/setup.sh` 与 `builds/mrc2_geometry/install/setup.sh`，通过真实 `FaserActsTrackingGeometrySvc`（配合 `FaserActsGeometry_FaserActsGeometryMultiEpochMaterial_test_ctest` 覆测 `FASERNU-04` / `FASERNU-05` / `FASER-01` / `FASER-TB01`）读取全部 active layer `approach == 1` surface 的原生解码矩阵、局部坐标、bin 索引与 `materialSlab(global)`；冻结查表输出保存于 [material_v2.csv](file:///eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/reviews/material_v2.csv)。
