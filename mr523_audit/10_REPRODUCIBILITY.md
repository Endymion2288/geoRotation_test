# MR !523 重构与 Phase F 验证复现手册（Reproducibility Record）

> **更新日期**：2026-12-29
> **适用范围**：记录 Calypso ACTS Geometry Rotation MR `!523` 全量审计、8 个重构分支、导出补丁、构建环境、冻结输入数据集与 HTCondor Phase F 验证的精确可复现信息。所有 SHA、路径、命令与实测耗时均直接采自运行日志（全部 11 套构建 `179/179` CTests 与 `279/279` Condor 分片均已完成）。

---

## 1. 精确 Git Commit Hashes、引用与导出补丁

### 1.1 上游历史与基准引用

共享主仓库位于 `/eos/home-x/xcheng/FASER/calypso/.git`（所有独立 worktree 通过该共享对象库挂载，原始工作区 `/eos/home-x/xcheng/FASER/calypso`、`/eos/home-x/xcheng/FASER/geoRotation_calypso`、`/eos/home-x/xcheng/FASER/geoRotation_calypso_latest` 均未改写历史）。

| 角色 / 引用 | 完整 40 位 Commit SHA | 说明 |
| --- | --- | --- |
| `official/master` | `43dc6000bddc02c05a5526e468edddfbd5855d93` | 2026-12-28 官方最新 `master`（含 `!530` 四站、`!531` `tracking-features-mr`、`!532` 乳胶几何）；`faser-common` submodule `1770d15df9311f6535c09909edf9ad64a5779e32` |
| 上游 Draft `!529` (`geometryRotation-beforeXingMerge`) | `da076044d19beab5d42c056c2e353efb0aeaf0a4` | 6 commits (`4af9b1df..da076044`)，已线性 rebase 到 `43dc6000` 并含 `!533` 与边界测试 |
| 上游 `!533` (`Clean ups on GeoRotation`) | head `d4257d5713363f40d7aee88006da32edb6c5ffad`<br>merge `4c8acb1de131fe44700066ea7b7969c220112262` | 已由 Andrea 合入 `!529` 共享分支（尚未合入 `master`） |
| 历史 `!521` (Saimeng 草稿) | `5d881eb645791d710c498b94e80ded4a9eaa4c9f` | 原 `!523` 起点 commit |
| 原始已推送 `!523` (`xcheng/calypso`) | base `841f02182c8c4631eab9bf4453ac6207ee144baf`<br>head `ebadaa491aa556e1f6a3575bc3165ccec02f46d1` | 11 commits，55 files，`+4,416 / -1,633`，含 `2.27 MB` `.json.gz` 二进制 |
| 原始本地 `!523` (`backup/original-mr523`) | base `dbe925de592f7e74c15f3b323683fa2147974689`<br>head `92edaf0df6653501af30bdbe9a5e997237254914` | 26 commits，104 files，`+19,862 / -2,892`，含 1 二进制；已冻结于预构建安装 `round2_validation_92edaf0d/install` |

### 1.2 8 个重构清洁分支（全部通过独立 Neon XHigh 编译前审查 `0/0/0`）

| 分支名 | 基底 | HEAD 完整 SHA | Commits | Files (`+/-`) | 二进制 |
| --- | :-: | --- | :-: | --- | :-: |
| `review/geometry-rotation-core` (**MR A**) | `43dc6000` (前缀 `!529` `da076044`) | `5c0ce3973eda14c029f24598b3ab8da802dc3ac8` *(Condor `B4/B5` 运行于前版 `c4407a8c`)* | 10 (`C1..C6` + `c8b7c770..5c0ce397`) | vs `43dc6000`: `54` (`+2,518/-666`)<br>vs `da076044`: `41` (`+1,920/-687`) | 0 |
| `review/tracking-bugfix-fitter` (**MR B1**) | `43dc6000` | `c4526ccf2e3e805490c251d5845471bef77f2970` | 1 | `14` (`+1,534/-309`) | 0 |
| `review/tracking-bugfix-seeding` (**MR B2**) | `43dc6000` | `c18c6a53bfd3d63f0d97dda57e8e3f65d9290a74` | 1 | `11` (`+1,076/-374`) | 0 |
| `review/tracking-bugfix-writers` (**MR B3**) | `43dc6000` | `dd6557953c4341d2403d95cc74c5f5cee2118cc1` | 1 | `16` (`+1,381/-461`) | 0 |
| `review/tracking-bugfixes` (**MR B 合并栈**) | `43dc6000` | `2835ca6f3b957d4fcb28cc7ba7fe67ac9e7dc4a2` | 3 (`B1->B2->B3`) | `39` (`+3,991/-1,144`) | 0 |
| `validation/mra-plus-mrb` (**MR A + B 集成**) | `c4407a8c` + `2835ca6f` | `dd7f9ae8d61d97b48fe4d32de4b3a2adae2637bd` | 14 (merge) | vs `43dc6000`: `78` (`+6,528/-1,716`)<br>vs `c4407a8c`: `38` (`+4,033/-1,274`) | 0 |
| `review/material-map` (**MR C**) | `5c0ce397` | `95f491abb81ad614760377a72ac8b88f94ad792e` | 3 (`0bced929`, `73cb4d91`, `95f491ab`) | `22` (`+2,291/-280`) | 0 |
| `review/optional-features` (**MR D**) | `dd7f9ae8` | `c3582481e67e40c190a2b2817a45f5969e85d25c` *(D1 `46293209`, D2 `c3582481`)* | 2 | `10` (`+570/-9`) | 0 |

### 1.3 已导出且经 `git apply --check` 验证的补丁路径

全部 8 套补丁均位于 `/eos/home-x/xcheng/FASER/geoRotation_test/mr523_audit/patches/`，并已逐套在纯净 `/tmp` base 归档上通过 `git apply --check` 验证（0 二进制文件；完整核验表见 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/baseline/final_diffstat_comparison.md`）：

- `MR_A_vs_master_43dc6000/` (`0001`–`0010`, `335 KB`) 及 `MR_A_vs_master_43dc6000.patch` (`238 KB`)
- `MR_A_vs_MR529_da076044/` (`0001`–`0004`, `176 KB`) 及 `MR_A_vs_MR529_da076044.patch` (`167 KB`)
- `MR_B1_fitter.patch` (`108 KB`)、`MR_B2_seeding.patch` (`75 KB`)、`MR_B3_writers.patch` (`114 KB`)
- `MR_B_combined/` (`0001`–`0003`, `300 KB`) 及 `MR_B_combined.patch` (`290 KB`)
- `MR_C_material_map/` (`0001`–`0003`, `147 KB`) 及 `MR_C_material_map.patch` (`139 KB`)
- `MR_D_optional_features/` (`0001`–`0002`, `42 KB`) 及 `MR_D_optional_features.patch` (`36 KB`)

---

## 2. 隔离 Worktrees 与 EOS Git 对象库操作规范

所有审计与构建均在独立 worktree 中执行（`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/`）：

| Worktree 路径 | 绑定分支 / Detached HEAD | 用途 |
| --- | --- | --- |
| `.../worktrees/b0_master_43dc6000` | `43dc6000` (detached) | 全量 `B0` 官方基线编译 |
| `.../worktrees/b1_mr529_da076044` | `da076044` (detached) | 全量 `B1` 上游 Draft `!529` 编译 |
| `.../worktrees/mra_core` | `review/geometry-rotation-core` (`5c0ce397`) | MR A 开发与 `B4`/`B5` (`c4407a8c`) / `mra_final` (`5c0ce397`) Overlay 构建 |
| `.../worktrees/mrb_fitter` | `review/tracking-bugfix-fitter` (`c4526ccf`) | MR B1 开发与 `A1` 消融构建 |
| `.../worktrees/mrb_seeding` | `review/tracking-bugfix-seeding` (`c18c6a53`) | MR B2 独立分支 |
| `.../worktrees/mrb_writers` | `review/tracking-bugfix-writers` (`dd655795`) | MR B3 独立分支 |
| `.../worktrees/mrb_combined` | `review/tracking-bugfixes` (`2835ca6f`) | MR B 线性合并栈独立编译验证 |
| `.../worktrees/mra_plus_mrb` | `validation/mra-plus-mrb` (`dd7f9ae8`) | MR A+B 集成与 `B6`/`B7` Overlay 构建 |
| `.../worktrees/mrc_material` | `review/material-map` (`95f491ab`) | MR C 材料映射与验证工具 |
| `.../worktrees/mrd_optional` | `review/optional-features` (`c3582481`) | MR D 可选调优与隔离平滑 |

**安全规则与 EOS FUSE 注意事项**：
1. 原始工作区 `/eos/home-x/xcheng/FASER/calypso`、`geoRotation_calypso`、`geoRotation_calypso_latest` 始终保持只读未改动。
2. 所有并发修改共享 `.git` 的命令均通过 `flock /tmp/xcheng_calypso_git.lock ...` 串行化，避免 `.git/index.lock` / ref 竞态。
3. **EOS FUSE `core.fsync` 避坑记录**：在 Git `2.52.1` + CERN EOS FUSE 上，启用 `core.fsync=loose-object,pack,reference` 会触发 `fsync()+link()` 产生 0 字节松散对象文件；共享仓库已保持 `core.fsync` 未设置，并验证 `/eos/home-x/xcheng/FASER/calypso/.git/objects/??/*` 下 0 字节文件数为 `0`。

### 2.1 推送上游前必查清单（Pre-Push Identity Checklist）
- 当前本地提交的 Git Author 为 `Endymion in lxplus <chengx22@mails.tsinghua.edu.cn>`（上游 `!529` 前缀 `C1..C6` 保持 Saimeng / Pawan / Andrea 原署名不变）。
- **向 CERN GitLab 推送任何重构分支前**，务必仅对新增提交（`da076044..HEAD` 或 `43dc6000..HEAD`）重写 Author/Committer 为官方 CERN GitLab 身份（例如 `Xing Cheng <xing.cheng@cern.ch>`），切勿改写 `C1..C6` 的上游署名：
  ```bash
  # 示例（仅针对 MR A 新增的 C7..C10，保留 C1..C6 原作者）：
  git -C .../mra_core rebase --exec 'git commit --amend --no-edit --author="Xing Cheng <xing.cheng@cern.ch>"' da076044
  ```

---

## 3. 构建命令与运行环境

### 3.1 硬件与软件栈
- **编译主机**：`lxplus901.cern.ch`（AlmaLinux 9 / EL9，28 CPU cores，NVIDIA Tesla T4 15360 MiB）
- **Athena / 编译器**：`Athena,24.0.41`、`BINARY_TAG=x86_64-el9-gcc13-opt`（GCC `13.1.0`）、ACTS `v32.0.2`
- **Python 分析视图**：`/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`
- **加速与暂存**：构建目录 `/tmp/xcheng_mr523_build/<name>`，共享缓存 `CCACHE_DIR=/tmp/xcheng_ccache`（`CCACHE_MAXSIZE=20G`, `CCACHE_NOHASHDIR=1`, `CCACHE_BASEDIR=/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees`, `CCACHE_SLOPPINESS=time_macros,include_file_mtime,pch_defines`）。安装先 `DESTDIR` 暂存 `/tmp` 再 `rsync -a --delete` 同步至 EOS，随后在纯净 `env -i` 子壳验证 **0 处 `/tmp` 路径泄漏** 与 `ldd` 完整性。
- **重要细节**：Athena `asetup` 会注入 `MAKEFLAGS="-jN -lN"`（当共享节点负载超过 `N` 时会限速至 `-j1`），脚本中显式 `unset MAKEFLAGS MFLAGS CMAKE_BUILD_PARALLEL_LEVEL` 以确保 `cmake --build --parallel` 正常工作。

### 3.2 全量基线构建（`B0`, `B1`）

驱动脚本：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/build_one_baseline.sh`

```bash
bash /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/build_one_baseline.sh \
  b0_master_43dc6000 \
  /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/b0_master_43dc6000 16

bash /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/build_one_baseline.sh \
  b1_mr529_da076044 \
  /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/b1_mr529_da076044 16
```

### 3.3 15 包闭合选择性 Overlay 构建

驱动脚本：`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/build_overlay_branch.sh`
基于 `WorkDir` + `find_package(Calypso REQUIRED)` 链式叠加在 `b0_master_43dc6000/install` 上，覆盖全部 15 个 ABI 闭合包（`Control/CalypsoConfiguration`, `Control/CalypsoExample/Reconstruction`, `PhysicsAnalysis/NtupleDumper`, `PhysicsAnalysis/TwoTrackOverlayStudies`, `Tracker/TrackerRecAlgs/OverlayRDO`, `Tracking/Acts/{ActsInterop,FaserActsGeometry,FaserActsGeometryInterfaces,FaserActsKalmanFilter,FaserActsPatternRecognition,FaserActsToolInterfaces,FaserActsVertexing,RootWriterTools,TrackFinders,TrackingTruthUtils}`），生成的 `install/setup.sh` 自动串联 `b0` `setup.sh` 与 `overlay_setup.sh`。

```bash
bash /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/build_overlay_branch.sh \
  <name> /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/worktrees/<worktree> 16
```

### 3.4 构建与 CTest 实测记录

| 构建名 | Git Ref | 模式 | Configure / Build / Install / Total | 产物 `.so` & `env -i` 校验 | CTest 结果 |
| --- | :-: | :-: | --- | --- | --- |
| `b0_master_43dc6000` (**B0**) | `43dc6000` | Full Release (`-j16`) | `52s` / `1832s` / `574s` / **`2543s`** | `218 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`41/41 PASS`** (`rc=0`, real `443.57s`, wall `541s`) |
| `b1_mr529_da076044` (**B1**) | `da076044` | Full Release (`-j16`) | `113s` / `1991s` / `672s` / **`2889s`** | `218 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`42/42 PASS`** (`rc=0`, real `459.42s`, wall `563s`) |
| `round2_validation_92edaf0d` (**B2/B3**) | `92edaf0d` | Prebuilt (复用) | 0s (已冻结) | `217 .so`, `0` `/tmp` refs | Round 2 `67/67 PASS` + ASan |
| `mra` (**B4/B5**) | `c4407a8c` | 15-pkg Overlay (`-j16`) | `88s` / `80s` / `10s` / **`262s`** *(增量重编)* | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`11/11 PASS`** (`rc=0`, real `310.48s`, wall `478s`, `ctest_c4407a8c.log`) |
| `mrb_fitter` (**A1**) | `c4526ccf` | 15-pkg Overlay (`-j16`) | `77s` / `120s` / `84s` / **`355s`** | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`7/7 PASS`** (`rc=0`, wall `223s`) |
| `mra_plus_mrb` (**B6/B7**) | `dd7f9ae8` | 15-pkg Overlay (`-j16`) | `229s` / `224s` / `33s` / **`637s`** | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`15/15 PASS`** (`rc=0`, wall `457s`) |
| `mrb_seeding` | `c18c6a53` | 15-pkg Overlay (`-j16`) | `113s` / `365s` / `98s` / **`655s`** | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`7/7 PASS`** (`rc=0`, wall `218s`) |
| `mrb_writers` | `dd655795` | 15-pkg Overlay (`-j16`) | `76s` / `273s` / `78s` / **`502s`** | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`8/8 PASS`** (`rc=0`, wall `229s`) |
| `mrb_combined` | `2835ca6f` | 15-pkg Overlay (`-j16`) | `74s` / `287s` / `78s` / **`527s`** | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`10/10 PASS`** (`rc=0`, wall `366s`) |
| `mrd_optional` | `c3582481` | 15-pkg Overlay (`-j16`) | `295s` / `378s` / `90s` / **`998s`** | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`16/16 PASS`** (`rc=0`, wall `330s`) |
| `mra_final` | `5c0ce397` | 15-pkg Overlay (`-j16`) | `270s` / `162s` / `100s` / **`719s`** | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`10/10 PASS`** (`rc=0`, wall `457s`) |
| `mrc_material` | `95f491ab` | 15-pkg Overlay (`-j16`) | `56s` / `180s` / `76s` / **`394s`** | `13 .so`, `VERIFY_OK=true` (0 `/tmp`) | **`12/12 PASS`** (`rc=0`, wall `327s`, 含 `MaterialMapValidation_test` & `MaterialMapValidator_test`; `95f491ab` 修复 `TransformingJsonMaterialDecorator.h:160` Eigen `Acts::Vector2(0.0, 0.0)` 重载歧义) |

> **总计**：全部 **11 套构建**（`b0_master`, `b1_mr529`, `mra`, `mra_final`, `mrb_fitter`, `mrb_seeding`, `mrb_writers`, `mrb_combined`, `mra_plus_mrb`, `mrc_material`, `mrd_optional`）编译 `0` 错误、`env -i` 校验 `11/11 PASS`、CTest 合计 **`179/179 PASS`（100%）**。

---

## 4. 配置标志、材料图与几何/条件标签

- **旋转开关**：
  - `B0` / `A1`：无开关（始终未旋转）；
  - `B1` (`!529`)：`faser_reco.py --rotateACTS`；`faser_ntuple_maker.py` 在 `!529` 下因未注册 `ActsGeometryRotation` 抛 `RuntimeError`，worker 记录该回归 RC (`b1_raw_ntup_rc=1`) 后再通过兼容包装补测下游输出；
  - `B2` / `B3` (`92edaf0d`)：`--no-geometryRotation` vs `--geometryRotation --trackingPreset tuned`；
  - `B4` / `B6`（MR A / MR A+B OFF）：默认不传 `--rotateACTS`（`TrackingGeometry.ActsGeometryRotation = False`）；
  - `B5` / `B7`（MR A / MR A+B ON）：`faser_reco.py --rotateACTS` + `faser_ntuple_maker.py --rotateACTS`（`TrackingGeometry.ActsGeometryRotation = True`）。
- **上游未修改二进制的实测 CLI 回归记录**：在 `B0`/`B1` 中，`faser_reco.py:211` 的 `{args.config}` 笔误在传 `--cond` 时抛 `AttributeError`（`raw_reco_cond_bug_rc=1`），在 `B0`/`B4`/`B5` 中实数据调用 `faser_ntuple_maker.py:408` 时因 `DoOverflowFilter` 抛 `AttributeError`（`raw_ntup_overflow_bug_rc=1`）；在 `B6`/`B7` (`mra_plus_mrb`) 中两者均归零（`raw_reco_cond_bug_rc=0`, `raw_ntup_overflow_bug_rc=0`），无需任何兼容包装。
- **材料图来源**：标准 CVMFS 未旋转材料图 `/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json`（`22` surfaces 含 `12` silicon approach、`0` volumes、`45,086,351` bytes、SHA-256 `0dc70dede972aeb00ef3846a78483aacae93fdb18fab157f4b53fc677ccd33b1`）。MR A 的 `TransformingJsonMaterialDecorator` 在旋转模式下自动于内存中按 $T_A = T_{F\to A} T_F$ 旋转表面材料，无需单独二进制 `.json.gz`。
- **几何与条件标签**（精确冻结于 `validation/phase_f_config.py`）：
  - MC24 3-station / 4-station (`P1`, `P2`, `P3`, `P4` MC overlay, `P5` `100130`/`200006`)：`--geom TI12MC04 --cond OFLCOND-FASER-05`；
  - 2024 实数据与 Data Overlay (`P4` `008749`, `P5` `015849` 4-station)：`--geom TI12Data04 --cond OFLCOND-FASER-05`；
  - 2025/2026 `FASERNU-05` 含 PixelPreshower 实数据 (`P5` `020012`, `022404`)：`--geom TI12Data05 --cond OFLCOND-FASER-06`。

---

## 5. 冻结输入样本清单（19 个 EOS 文件，31 个分片 / 臂）

全部 19 个输入文件已于 2026-12-29 核验存在于 EOS（定义于 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/phase_f_config.py`）：

| 组别 | 数据集键 | 精确 EOS 文件路径 | 分片与事件范围 (`skip` / `nevents`) | 几何 / 条件 |
| :-: | --- | --- | --- | --- |
| **P1** | `100047` ($\mu^-$) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100047/rdo/s0013/FaserMC-MC24_PG_mumi_fasernu_5mrad_flukaE-100047-00000-00049-s0013-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,500)`, `s1(500,500)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P1** | `100048` ($\mu^+$) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100048/rdo/s0013/FaserMC-MC24_PG_mupl_fasernu_5mrad_flukaE-100048-00000-00049-s0013-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,500)`, `s1(500,500)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P2** | `100116` ($\mu^+$ 2D) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100116/rdo/s0012/FaserMC-MC24_PG_mupl_fasernu_2D_fluka-100116-00000-00009-s0012-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,1000)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P2** | `100117` ($\mu^-$ 2D) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100117/rdo/s0012/FaserMC-MC24_PG_mumi_fasernu_2D_fluka-100117-00000-00009-s0012-RDO.root` | 3-st: `s0(0,1250)`, `s1(1250,1250)`<br>4-st: `s0(0,1000)` | `TI12MC04` / `OFLCOND-FASER-05` |
| **P3** | `110051_f00..f03` ($A'\to e^+e^-$ 10 MeV) | `/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-{00000-00009,00010-00019,00020-00029,00030-00039}-master_dev-RDO.root` | 4 files × `(0, 1000)` = `4,000` (3-st) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P3** | `110038_f00..f01` ($A'\to e^+e^-$ 100 MeV) | `/eos/experiment/faser/data0/sim/mc24/foresee/110038/rdo/master_dev/FaserMC-MC24_FS_Aee_100MeV_1Em5-110038-{00000-00003,00004-00007}-master_dev-RDO.root` | 2 files × `s0(0,1000), s1(1000,1000)` = `4,000` (3-st) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P4** | `ov_008749_{b00,b22}` (Data Overlay) | `/eos/experiment/faser/data0/overlay/008749/OverlaidRDOs/myOverlay_{PosBin0_NegBin0,PosBin2_NegBin2}-RDO.pool.root` | 2 shards × full (`nevents=-1`, overlay) | `TI12Data04` / `OFLCOND-FASER-05` |
| **P4** | `ov_10004X_{b00,b22}` (MC Overlay) | `/eos/experiment/faser/data0/overlay/10004X/OverlaidRDOs/myOverlay_{PosBin0_NegBin0,PosBin2_NegBin2}-RDO.pool.root` | 2 shards × full (`nevents=-1`, overlay) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P5** | `100130` ($K_S$) | `/eos/experiment/faser/data0/sim/mc24/particle_gun/100130/rdo/s0013/FaserMC-MC24_PG_kshort_end_fasernu_xin-100130-00000-00009-s0013-RDO.root` | `1` shard `(0, 200)` (3-st) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P5** | `200006` (GENIE) | `/eos/experiment/faser/data0/sim/mc24/genie/200006/rdo/dev/FaserMC-MC22_Genie_all_6invab-200006-00080-00089-RDO.root` | `1` shard `(0, 200)` (3-st) | `TI12MC04` / `OFLCOND-FASER-05` |
| **P5** | `data_015849` (2024 Data 4-st) | `/eos/experiment/faser/raw/2024/015849/Faser-Physics-015849-00010.raw` | `1` shard `(0, 500)` (`use_ift=True`) | `TI12Data04` / `OFLCOND-FASER-05` |
| **P5** | `data_020012` / `data_022404` (2025/2026 `FASERNU-05`) | `/eos/experiment/faser/raw/2025/020012/Faser-Physics-020012-00010.raw`<br>`/eos/experiment/faser/raw/2026/022404/Faser-Physics-022404-00010.raw` | 各 `1` shard `(0, 500)` (`use_ift=False`) | `TI12Data05` / `OFLCOND-FASER-06` |

---

## 6. 验证脚本与 HTCondor 执行记录（全部 9 臂 = 279 分片）

### 6.1 核心验证脚本（`/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/`）
- `phase_f_config.py`：冻结 9 臂（`B0–B7 + A1`）、19 文件、31 分片/臂与日志解析器；
- `prepare_phase_f.py`：校验输入文件与 `setup.sh`，按 `--wave` 生成 AFS 极小 `.sub`（`~/condor/geoRotation_test/mr523_audit/phase_f_v1/`）与冻结 `tasks_<wave>.json`，并在 `--submit --schedd <schedd>` 时提交；
- `worker_phase_f.sh`：单次 `asetup` 在 worker `$_CONDOR_SCRATCH_DIR` 内完成 `faser_reco.py`（或 `overlay_phase_f.py`）-> `faser_ntuple_maker.py` -> `extract_shard.py` 紧凑提取，仅写回 `.npz`/`.json` 至 EOS 后清理全部临时 xAOD/PHYS ROOT；
- `extract_shard.py`：基于 `(dataset_id, source_entry, truth_barcode)` 提取逐事例匹配/得失径迹、残差、POCA、PixelPreshower 与耗时/RSS；
- `aggregate_and_plot.py`：汇总全部臂并计算高斯核心拟合、IQR68、左/右尾、Wilson 95% 电荷误判率、`B4 == B0` 零漂移门禁与导出英文 PNG/PDF/`phase_f_validation_report.pdf`。

### 6.2 HTCondor 全波次提交记录（均于提交前实时查询负载并选用 `bigbird21.cern.ch`）

完整 schedd 快照与本地 smoke test 记录见 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/schedd_manifest.md`（AFS 目录总计 `808K`，全部日志与输出落盘 EOS）：

| 波次 | 臂与分片范围 | Schedd | Cluster IDs (`longlunch` / `microcentury`) | 提交作业数 | 状态 |
| --- | --- | --- | --- | :-: | --- |
| **Wave 1** (`w1`) | `B0`, `B2`, `B3` (初版 93) | `bigbird21.cern.ch` | `2247975` (66) / `2247976` (27) | 93 | `54/93` ok（`B2`/`B3` 非 `P4` 完成；39 例由 `w1_fix_b1` 补跑） |
| **Wave 1b** (`w1_fix_b1`) | `B0` (31) + `B1` (31) + `B2`/`B3` `P4` (8) | `bigbird21.cern.ch` | `2247997` (44) / `2247998` (26) | 70 | **70/70 ok**（`B0`–`B3` `124/124` 完成） |
| **Wave 2a** (`w2_mra`) | `B4` (31) + `B5` (31) (`mra` `c4407a8c`) | `bigbird21.cern.ch` | `2247999` (44) / `2248000` (18) | 62 | **62/62 ok**（`B0`–`B5` `186/186` 完成） |
| **Wave 2b-A1** (`w2_a1`) | `A1` (31) (`mrb_fitter` `c4526ccf`) | `bigbird21.cern.ch` | `2248001` (22) / `2248002` (9) | 31 | **31/31 ok**（`217/217` 完成） |
| **Wave 2b-Final** (`w2_mra_mrb`) | `B6` (31) + `B7` (31) (`mra_plus_mrb` `dd7f9ae8`) | `bigbird21.cern.ch` | `2248005` (44) / `2248006` (18) | 62 | **62/62 ok**（**全部 9 臂 `279/279` 完成，`0` 失败、`0` held、`0` 重复事件键**） |

### 6.3 汇总与出图复现命令及最终产物路径

已完成全量 9 臂汇总与 6 张英文汇报图目视核验（`6/6 VISUAL PASS`），输出路径位于 `/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report/`：

```bash
source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh
python3 /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation/aggregate_and_plot.py \
  --run-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1 \
  --output-dir /eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1/final_report
```

- 统计摘要与索引：`final_report/phase_f_summary.json`、`final_report/artifact_index.json`
- 分箱原始计数 CSV：`final_report/bin_counts/{arm_headline_summary,muon_3st_momentum_bins,muon_4st_momentum_bins,pairwise_comparisons}.csv`
- 英文汇报图集：`final_report/figures/phase_f_validation_report.pdf` 及 `figures/{png,pdf}/fig01..fig06.*`
