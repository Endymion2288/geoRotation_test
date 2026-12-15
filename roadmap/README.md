# 几何旋转后的 tracking 研究路线图

本研究要给出三个可复核的答案：动量低估首次出现在哪个运算或候选选择环节、角度分布的剩余结构来自物理混合还是实现问题、μ− 比 μ+ 更易误判电荷的差异在旋转后是否存在及其来源。完成标准包括事件级因果证据、总体发生率及其统计区间、最小修复或经验证的物理解释，以及独立样本回归。

研究起点为本地旋转版Calypso `88c457c1e4bf4154e67b96114ee8e7020d9b1a97`。S00–S05已交付：S03建立五类各10k事件的原版基线，S04完成动量逐运算研究、独立50k母事件的材料配对验证及Calypso内T0–T4控制，S05完成角度主要结构来源、独立控制及限定窗口余量。此前独立ACTS toy退出验收，T5在Calypso实际几何/组件内的完整统计closure未测量，列入S07；[源码与软件来源](../workbook/2026-11-12_stage04_calypso_provenance.md)列明实际路径与patch。

实测入口：[S01](../workbook/2026-11-11_stage01_inputs_and_definitions.md)、[S02](../workbook/2026-11-11_stage02_rotation_and_audit_closure.md)、[S03](../workbook/2026-11-11_stage03_baseline.md)、[S04](../workbook/2026-11-12_stage04_momentum.md)。S04证实current22材料与旋转几何的坐标不一致，主要通过scattering covariance/gain制造大负尾；改用历史legacy-strict配置后，独立110051尾率34.151%→10.543%，Good95效率+4.018个百分点。该旧配置仍有JSON转置错误，数值保留为真实配置比较，撤回“严格物理旋转”解释，见下述decoder更正。接口chart/refit、seed混合和辐射后KF残余保留独立控制；补充G4退出134修复及同sensor truth的2400事件/81153 steps验证已完成。

110051的S04材料对照见[全20文件专项报告](../workbook/2026-11-12_stage04_full110051_pfs.md)：20,000源事件，材料坐标修正前后final尾率33.858%→10.577%。该报告使用S04 Good95/SDO选择，补齐原10文件逐层图，给出predicted/filtered/smoothed的信息范围、同state尾部迁移与曲率不确定度；这些图不代表整体坐标旋转beforeGeo/afterGeo，也不能代替GitHub原宏的复现。

用户指定的[原宏与整体geometry复核](../workbook/2026-11-12_stage04_native_geometry_truth.md)使用110051全20文件、20,000源事件、原生Calypso master/geoRotation及GitHub原宏cuts。afterGeo的566,369个共同有效states上，两种truth的27图逐bin相同；production仅新增约1.02%的truth覆盖，解释不了旧图的大幅结构差异。AFS/strict材料及历史mask012/4station另作控制。产物目录`stage05_geometry_comparison/`属于S04复核；S05角度产物另存`stage05_slopes/`。

[smoothed鼓包来源复核](../workbook/2026-11-12_stage04_smoothing_bump_cause.md)进一步固定旧图的前10文件、10,000事件、strict材料及候选：仅隔离重算smoothing就使S1 L0的residual<−0.8从24.38%降至3.95%，P/F逐值不变；S3 L2的smoothed q/p全部不变，该层主要随SDO purity/final选择减少尾部。旧图右列27个直方图已精确复现；此结果解释逐层states读出，不能当作最终动量修复。

下表保留S03的current22历史基线；strict与独立样本的完整配对表见S04。

| DSID | Good95 匹配粒子 | production p ratio <0.5 / % | charge misID / % |
| --- | --- | --- | --- |
| 100044 | 6965 | 11.357 | 5.298 |
| 100116 μ+ | 4868 | 1.541 | 0.103 |
| 100117 μ− | 5047 | 2.180 | 0.674 |
| 110033 | 12325 | 12.252 | 2.150 |
| 110051 | 12460 | 33.563 | 13.604 |

以上使用 fiducial+H18、SDO purity≥0.7、Good95；完整 cutflow、区间与匹配歧义检查见 S03。μ−−μ+ 总误判率差为 0.571 个百分点，bootstrap95 为 [0.333,0.829] 个百分点；输入谱不同，尚未隔离算法的电荷不对称或旋转净效应。

S05成因定位及A1–A5交付已完成，见[最终结论](../workbook/2026-11-13_stage05_angle_structure_conclusions.md)、[完整实验记录](../workbook/2026-11-12_stage05_slope_structure.md)和[逐项审计](../workbook/2026-11-12_stage05_acceptance.md)。100044每版500k全量完成；beforeGeo额外近零结构来自near-pole方向参数化下的refit update/smoothing。联合regular chart控制在RDO近零109→61（truth58），独立μ+1299→765（truth783）、μ−1321→753（truth749），固定native及same-hit对照均改善，所列窗口剩余差与0相容；角误差核心和大尾同时改善。afterGeo两肩有独立40k strip控制及预留样本response证据，固定窗口保守正过量余量0.4504%/0.6048%；VetoNu宽度主要与靶散射及1/p标度相符。[290页统一图集及来源索引](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage05_slopes/final_report_v1/results/index.md)已逐页核对；独立gun效率下降约2个百分点、pull未校准，正式生产修复留待新输入验收。

## 阅读与执行入口

本次isolated smoothing ON的[S05全量复核](../workbook/2026-11-13_stage05_isolated_validation.md)确认两版各500k的最终量及选样成员与OFF一致，57页ON参考图已交付。[S06全量基线](../workbook/2026-11-13_stage06_charge_baseline.md)使用μ±各500k/版，误判率为μ+0.163695%→0.010923%、μ−0.314528%→0.012519%；after正负差95%为[−0.004386,+0.007578]个百分点。[谱、模式与逐运算控制](../workbook/2026-11-13_stage06_charge_controls.md)已完成production-only平衡、100k模式、119事件r/S/K/C及500k一阶matched prior；56次CKF翻转中31无SDO、25仅primary支持，3例从seed保留。hit过滤恢复17例、6例仍错、36例质量失败；q/B全119路径闭合。100k before refit update为额外错号主因，[独立full-G4与模式计数](../workbook/2026-11-13_stage06_independent_charge_controls.md)提供新样本及全分母证据。Q5的完整纯旋转、剩余纯轨迹机制与后续回归尚未完成。

[联合refit全量回归](../workbook/2026-11-14_stage06_joint_refit_regression.md)已补齐μ±各40k、两类A′各10k源事件、3/4站F/B/merge的48组。所有模式错号计数下降，110051三站forward为1212/13589→297/13648，correct效率+4.9722 pp [4.6127,5.3316]，production-relative半动量尾36.7577%→9.8916%；18页图、fallback/CPU及选择迁移通过核对。merge的控制已实际应用至两个refit方向。Q5完整共同物理先验、材料查询与剩余measurement机制继续执行。

[原生材料decoder与有限物理先验](../workbook/2026-11-14_stage06_physical_prior_material_decoder.md)已定位旧map的rotation数组转置错误：原脚本按列编码而ACTS按行读取，AFS共同12项也有相同编码。修正后176次native查询的bin/raw材料全部一致，7,680点确定性transport最大位置差4.69×10⁻¹³ mm、方向差2.21×10⁻¹⁶ rad、相对p差6.66×10⁻¹⁶，sign差异为0。此为transport闭合，不是完整CKF posterior等价。原历史文件和测量保留；isolated smoothing ON的三个20-event legacy replay分别58/58/56字段精确。[150万事件材料编码重建控制](../workbook/2026-11-14_stage06_material_encoding_reconstruction.md)已完成：μ±仍为同一27/32个wrong，100044为292→291并有双向迁移，truth model精确不变，冻结角峰窗口及角核心变化较小；12页图已验收。该编码修正不能解释本批剩余μ±错号，详细audit继续检验机制。

[测量坐标与实际CKF误差控制](../workbook/2026-11-14_stage06_measurement_coordinates_and_errors.md)完成六条pure wrong与60条normal的330次真实重建。CKF原生measurement固定σ=0.0231 mm；仅放大V至4倍或使用cluster V，均恢复4条pure selected正确且全部更换selected hits，60条normal均通过。固定完整seed的SiHit centroid恢复5条selected正确，另1条符号正确但rmax失败；51839保留同一路径，仅坐标控制恢复。六条native的85个measurement中7个cluster含29条无SDO strips，全部同primary SiHit端点跨度≤0.0005503 mm，不能以track purity=1排除cluster中心偏移。[保留strip量化的SDO中心控制](../workbook/2026-11-14_stage06_sdo_strip_quantization.md)现已完成66事件：恢复5条pure selected正确，439421保留同一路径，60条normal全通过；51839仍为近零错号。29条无SDO strips全部与同wafer barcode0的真实G4 SiHit端点X范围重叠，缺可用SDO贡献不等于电子学噪声；粒子种类及逐strip charge分解未测量。完整非线性CKF共同先验仍未完成。

[固定完整seed与原cluster IDs的过程项控制](../workbook/2026-11-14_stage06_fixed_hits_process_noise.md)完成792次真实Calypso重建、13,540次measurement核对。六条pure wrong全部设置保持完整ordered hits；SDO中心恢复5条，关闭CKF scattering只恢复439421，发生在S3同hit update的恢复能力变化。51839在所有CKF材料设置仍错号、centroid则恢复；60 normal在native/SDO坐标均全部通过，centroid有1条质量失败。四页图已数值核对和全尺寸目视。

[共同有限先验的完整原生链路](../workbook/2026-11-14_stage06_common_prior_full_chain.md)完成四组width/分量数、24个CKF-only和36个conversion/refit作业：10,560个物理分量、42,240条比较记录。四组的CKF首选存在性/sign一致、conversion保留sign；n32 C/256的final有4个版本间sign差异，其中2个same-hit且双方refit成功，2个伴随路径差与after fallback；其他三组无final sign差异。refit仅376/368个成功，CDF单列双方成功子组，width改变仍有明显选择迁移，未验收posterior收敛。primary μ truth gate修正早期exploratory计数，权威结果为`common_prior_component_refit_v1/analysis_v3`。六页图已数值及原始分辨率目视核对；下一步检验实际refit物理mean/C/surface与对角inflation。

[实际 refit 输入审计](../workbook/2026-11-14_stage06_refit_input_covariance.md)已完成15个重建、6组观察精确重放及9组单因素 gate。两版均先对角×10再完整C×10；只取消前者，两条 same-hit/both-success sign 分歧消失，其中一条两版都错。共同组物理C差异中位数100044为0.793→0.286、100116为0.737→0.147、100117为0.283→0.138；CKF/mean/surface不变。其余两条path/fallback差异保留，未闭合上游CKF posterior。三页英文图已验收；下一步以实际CKF update/smoothing chart控制定位上游分叉。

[实际 CKF chart 四模式控制](../workbook/2026-11-14_stage06_ckf_direction_chart.md)完成12个重建及默认关闭精确重放。固定n32 C/256输入，regular update消除全部39条有序hit路径差异；再联合regular smoothing，共同集合smoothed direction-C差异中位数降至约5–7×10⁻⁹，925个首选的最终sign分歧为0。原path/fallback两例变成双方均错号、均fallback，说明版本一致性不等于正确性改善。[四组宽度扫描](../workbook/2026-11-14_stage06_ckf_chart_width_scan.md)新增18个真实重建：4,056个首选全部same ordered hits/sign，只有368个双方成功refit；保留非零极端差异。[只替换after seed C的解析Jacobian](../workbook/2026-11-14_stage06_analytic_seed_covariance.md)新增12次实际重建，输入物理C差异中位数约4×10⁻⁹→10⁻¹⁴，部分smoothed差异下降，hits/refit/sign全部不变；100117最大smoothed direction-C仍1.757×10⁻³，最终|Δq/p|最大9.115×10⁻⁶ GeV⁻¹。三页新图及127页汇编已验收。下一步记录真实smoother求逆、gain和PSD修正的执行中间量；Q5未验收完整posterior闭合。

[真实 smoother 逐步审计](../workbook/2026-11-14_stage06_smoothing_operations.md)已完成默认 OFF / observer ON 各六组完整逐值重放。925 个 selected 分量中 9 个只有终端 state，其余 916 条路径共 13,232 对后向运算；两版 PSD 修正均为零，raw/validated C 完全相同。100117 极端例在 S1 约73 mm 处的大 S 差异已经存在于 inherited next-S；更早约1194 mm 非 measurement state 的 common-chart direction-C 差异指标为1.940×10⁻³。三页新图已通过数值及原始分辨率目视检查。下一步固定完整输入追踪前向 covariance transport、chart Jacobian 和过程噪声，继续完整 posterior 闭合。

[完整C原生surface间传播](../workbook/2026-11-14_stage06_bound_transport.md)已完成24个Calypso作业、816对局部transport，均两侧valid。四条极端路径固定同物理mean/C后，方向差≤3.432×10⁻¹⁶；材料ON最大direction-C指标约3.35×10⁻⁸，OFF≤2.511×10⁻¹⁴。100117长段使用各自native输入时，10 m/100 mm/10 mm上限使方向差4.783×10⁻⁷→4.889×10⁻⁹→8.127×10⁻¹²；这尚非内部CKF全链步长控制。前向位置诊断已按native Plane/Disc类型更正：8,986对有类型、5,171对未测量，方向结论不变。下一项为内部CKF步长与native材料C/J审计；完整有限分布与posterior仍未验收。

[内部CKF完整步长控制](../workbook/2026-11-14_stage06_ckf_step_control.md)已完成18个真实重建、默认六组完整输出精确重放和99,099对states。μ−最大smoothed direction-C差异指标default→10 mm为1.940×10⁻³→1.317×10⁻⁷；首选、完整state拓扑、sign及refit成败不变。selected最大|Δq/p|降至1.820×10⁻¹¹ GeV⁻¹，但final最大差仍约9.117×10⁻⁶ GeV⁻¹。三页英文图已数值和原始分辨率目视验收；继续原生材料噪声与完整有限先验posterior，不将内部步长控制当作refit或生产修复验收。

[真实材料噪声记录](../workbook/2026-11-14_stage06_material_noise.md)已完成24个原生transport的576字段、384旧trace行精确重放。192对实际scattering records显示θ方差精确符合float平方，φ方差符合double平方至3.96×10⁻¹⁶；固定输入的共同方向Q差约3–5×10⁻⁸，同精度算术诊断降至8×10⁻¹⁶内。612对trace序列全部相同，另204对material-OFF links未请求噪声trace。三页英文图保留覆盖和继承输入差；没有改动材料公式或track covariance。继续完整有限先验posterior，不能把局部噪声闭合当作全链验收。

[完整前向states定位](../workbook/2026-11-14_stage06_forward_covariance.md)已覆盖14,157对P/F/S，包括9,259个被动states；5,081对有材料的surface查询raw slab相同，所有共同路径hits/signature一致。μ−极端例约134→1194 mm段的方向差从4.79×10⁻¹²增至2.86×10⁻⁶，保存J差异项同时增加；随后update的scaled C差增约27倍，但绝对C差仅增约6%。三页图和133页汇编已验收，完整固定mean/C/surface的原生transport实验继续执行；未将矩阵余额当作实测Q或宣布posterior闭合。

[S08 双径迹 Overlay 验证与旋转种子 covPhi 缺陷定位](../workbook/2026-11-25_stage08_overlay_2track.md)已完成最新旋转版 Calypso（`fix/latest-seed-momentum-for-sazhang`，`218813c2`）在全量 323 文件（6,354,483 事件；共同配对 322 文件、6,339,599 事件）与真实信号 `110038`（`A' 100 MeV, ε=1e-5`，20,000 事件）上的单步零 xAOD 重建、坐标闭合与配对分析：默认 `218813c2` 在 `110038` 效率大幅提升 `+10.71 pp`（`52.04% → 62.75%`），全量 `All3Data` `+0.46 pp`、`10004X` `-1.35 pp`，同时暴露 $|\Delta Y_0|\approx 16\text{ mm}$ 深坑（`-20.9 pp` Data / `-27.2 pp` MC）。Tier-2 排查将其唯一定位于 `CKF2Config.py:52,67`（旋转系中仍保留未旋转 $1/\sin\theta_F$ 极点遗留方差 `covPhi = 0.1089 rad²`），最小修复补丁（[stage08_ckf2_rotated_seed_covphi.patch](../patches/stage08_ckf2_rotated_seed_covphi.patch)，将非 `legacySwappedCovLoc` 旋转分支 `sigma_phi_rotated` 对齐至 `sigma_theta`，即 `covPhi = 8.41e-6`）在 36 shards / 908,731 事件四路对照中彻底消除深坑，使 Data（`+2.35 pp`）与 MC（`+0.36 pp`）在全 7 个相空间区域全面超越未旋转基线（小 $\Delta R_1<5\text{ mm}$ 分别 `+4.26` / `+1.54 pp`），[22 页统一汇报图集](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage08_overlay_2track/run_20261125_v1/figures/stage08_overlay_2track_report.pdf)已交付；全量 323 shards 及单径迹 MC24 回归留待补丁合入验收。

[S09 旋转种子角不确定度实测、参数锁定与全量 635 万 Overlay 重验](../workbook/2026-11-27_stage09_seed_sigma_and_full_overlay.md)已完成 Phase 1–5 全链闭环：在 9 类 MC24 样本（`580,000` 事件、`399,459` 匹配种子、`94/94` shards）上证实旋转系 $\Delta\phi_A$ 强非高斯重尾（Student-$t$ $\nu = 1.03\text{--}2.27$、$\kappa_4 = 4.8\text{--}43.1$、`100047+48` `IQR68 = 29.2 μrad`、$a_\phi = 22.2\,\mu\text{rad}$、$b_\phi = 6.61\text{ MeV}$、电荷偏移 $c_1 = +5.18\text{ MeV}$、`2st` `IQR68 = 493–1,051 μrad`）而 $\Delta\theta_A$ 近似高斯平坦（`296–312 μrad`），旧 `sigma_phi = 3.3e-2` 为 `1,132×` 异常；7 点扫描（`938/946` MC 微片 + `470,667` 对角 overlay）锁定零退化帕累托最优点 **`pt3_aniso10`**（`sigma_phi_final = 1.0e-4 rad` [`covPhi = 1.0e-6 rad²`]、`sigma_theta_final = 2.9e-4 rad` [`covTheta = 8.41e-6 rad²`]）。已将 [stage09_ckf2_rotated_seed_sigmas.patch](../patches/stage09_ckf2_rotated_seed_sigmas.patch) 提交至 `fix/latest-seed-momentum-for-sazhang`（`d0143aff`）并洁净重编通过 `4/4` CTest 与 200-evt 比特闭合，在零运行时协方差覆写下全量重跑 `323/323` overlay（`6,354,483` 事件，`6,339,599` 共同四元组 `0` 身份失败）与 `10/10` `110038`（`20,000` 事件）：`Stage09-Tuned` 在 `25/25` 数据集×相空间单元格全面胜过全部 3 个历史版本（`All3Data` 全局 **`94.641%`** [`+2.254 pp` vs `Jul8`, `+1.793 pp` vs `Stage08`]、原深坑 **`94.462%`** [`+14.231 pp` vs `Stage08`, `lt0` 降 `100×`]、高原 `ckf_lost` 降 `11.2×` 至 `0.220%`；`10004X` 全局 **`93.695%`** [`+0.392 pp` vs `Jul8`]；`110038` 达 **`63.056%`** [`+11.013 pp` vs `master_dev`, `+0.305 pp` vs `Stage08`]），[26 页统一汇报图集](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/run_20261127_stage09_v1/figures/stage09_seed_sigma_and_overlay_report.pdf)已交付。

[S13 Gluckstern 与精确 Billoir/GBL Cramér–Rao 分辨率自洽检验](../workbook/2026-12-09_stage13_gluckstern_resolution.md)在**零补丁只读**的待合入 MR 版本 `feat/georotation-tracking-mr`（`17d5d485`）上完成五级理论-实验闭环（`L0/L1/L2a/L2b/L3`）、192-wafer 几何与 300 点原生 ACTS 材料查表（`max diff = 0.0`）、C++20 Billoir/GBL 引擎（`--self-test` 7/7、`2.63×10⁻¹²` 闭合），以及 `10–5000 GeV` 干净空气隙单能 $\mu^\pm$ 扫描（`199/200` shards、`69,650` 事件，`1` 个极端 5 TeV Pb 簇射分片透明记录）叠加 Stage 11/12 Prong A 交叉核对：全 14 个 3-station 动量点（$N = 32,855$）**零物理 CRLB 违背**（$z_{\text{CRLB}} = 1.053\text{--}1.232$、$\eta_{\text{med}} = 1.126\text{--}1.262$；`clean_inner_18` 低动量表观偏移已定量证明 100% 源自 25-ray Voronoi 展宽，对照真实非重叠 `0.0714 X_0` 全 14 点通过）、**零先验收缩**（`1 - λ = 0.999944 ± 0.000155`，$p = 0.1594$）、KF 与理论下界闭合 `< 0.9%`（$\kappa_{\text{KF}} = 0.9906\text{--}0.9924$）、相对未旋转高动量实现 **`~5×`** 改善（`0.180–0.211`），并对 `feat/georotation-tracking-mr` **零阻塞**；同时定量定位 4-station refit 剥离 IFT（`TrackFitterFunction.cxx:5-11`，多 TeV 损失 `2.0×`）与 `vol=2, lay=6` 铅墙杠杆臂过短、双峰 `w2`/`w3+` 微观集群结构与非 Joseph 平滑器条件数等后续独立 MR 优化方向，[6 页英文汇报图集](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures/stage13_gluckstern_report.pdf)已验收。

[S14 四站（IFT + Pb）重建修复与 6 曲线 Gluckstern–Billoir 闭合](../workbook/2026-12-10_stage14_4st_fix_and_6curve_gluckstern.md)在隔离 worktree `exp/stage14-4st-fix`（基准 `17d5d485`，零修改冻结 Tier-3）中交付复用补丁 [stage14_4st_fix_17d5d485.patch](../patches/stage14_4st_fix_17d5d485.patch)（`B1–B6` + 金丝雀揭露的 `PlaneLayer::m_layerThickness == 0` `ProtoLayer` 厚度修复）与双坐标系冻结材料图 `material-maps-alma9-4st-fixed*.json.gz`，通过 `12/12` CTest、`850/850` 双坐标系原生 ACTS 材料查表（`0` 重叠、`0.0` 差、`vol=9|lay=2|sen=1` 纯 Pb `17.819590 X0` @ `-1694.65 mm`）、`stage14_crlb_engine` 立体拓扑秩判据升级（`9/9` 自测、`0` Good95 误伤、拒绝 `12,129` 条奇异 stub [含 `35` 条 Good95 真实奇异 stub]），并完成 `S14-B1` 全 14 点四站扫描（`140/140` shards、`43,400` 事件）与 `S14-B2` 100k MC24（`100116/100117`、`100/100` shards）+ 8 核 SSD-staged `S14-B3` 归约：6 曲线对比证实修复后 4-station 全 14 点（$N=30,647$）**零物理 CRLB 违背**（`min eta_2bw = 1.2013`、`min z_2bw = 1.1420`）、`15–100 GeV` 无偏（`1 - λ = 1.000225 ± 0.000163`，消除 `+111 MeV` chimera $dE/dx$ 偏置）、`1/2/3.5/5 TeV` 恢复 **`1.87× / 2.00× / 2.04× / 2.07×`**（`15 GeV` 改善 `1.35×`）、全 14 点旋转胜过未旋转（`4ST Rot/Unrot = 0.377–0.599`、`Unrot FB 34 → 0`）；100k MC24 证实 `3st_fwd/bwd` 严格 `+0.000 pp` 零回归、`4st_merge` 高能 `IQR68` 改善 `-7.02% / -6.26%`、`NtupleDumper` Veto/Trig 外推率 `0% → 99.9986%`（Good95 `100.0000%`），全部未通过预设门控子项均已定量物理归因，[5 页英文汇报图集](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures/stage14_4st_fix_report.pdf)已交付验收（Artist 回读 `2,536/2,536` 差 `1.76×10⁻¹⁶`，全分辨率 **`5/5 [VISUAL PASS]`**）。

[S15 完整 `FASERNU-04` 24-surface 材料图、零混叠 2D `G4Navigator` CRLB 与 6 曲线闭环](../workbook/2026-12-10_stage15_fasernu04_material_and_6curve_closure.md)在隔离 worktree `exp/stage15-fasernu04-material`（基准 `17d5d485`，累计补丁 [stage15_fasernu04_material_17d5d485.patch](../patches/stage15_fasernu04_material_17d5d485.patch)）中通过活体 Geant4 `G4Navigator` `60×120` 3×3 亚射线与 `121×121` 2D 网格补齐全部 24 个非零材料面（12 个无 NdFeB 磁轭 chimera SCT/IFT 层 `max = 0.0708 X0 < 0.25`、5 个 Veto/Pb、2 块交错 Trigger、2 个 Dipole0 窗口与 3 个偶极空气盘），8 纵块误差 `[-0.229%, +0.018%]`，通过 `12/12` CTest、`1,200/1,200` 双坐标系原生 ACTS 查表 + `21/21` `isOnSurface` 边界探针（`0` 重叠、`0.0` 跨系差）、`stage15_crlb_engine` `13/13` 自测（含 `mixIQR68` 与 `I4` Pb 能损涨落，Billoir vs GBL `< 1e-10`），并完成全量 `S15-B1` 3ST（`112/112`、`39,200` ev）+ `S15-B2` 4ST（`140/140`、`43,400` ev）+ `S15-B3` 100k MC24（`100/100`）+ 8 核 SSD-staged `S15-B4` 归约：彻底消除 Stage 14 `3ST 15–40 GeV` 低于下界异常（`14/14` 点严格 `η > 1.00`）；定量拆解 `4ST 10 GeV` 异常为磁孔径截断 `50.21%` 短径迹（`Inclusive 1.818% → Full-4ST 1.393%`）与 `+33.5 MeV` Bethe-vs-G4 中值 Pb 偏移（分电荷 `μ+ 1.218% / μ- 1.274%` 均 `< 3ST 1.338%`），`15–5000 GeV` 13 点合并电荷即满足 `4ST < 3ST`（`0.885 → 0.266`）；`L2a_ACTS/G4` 恢复至 `0.945–1.030`（3ST）/ `0.894–0.943`（4ST），`4ST` 外圈 `1–5 TeV` 改善 `3–6%`，残余 `4ST 15–60 GeV` `pull`（`1.231–1.143`）与 `100 mm Pb` 厚靶物理闭环至 `≤ 0.013`；100k MC24 `G-B3-MC24` **7/7 PASS**（效率 `[-0.010, +0.014] pp`，全 8 模式 fake 降 `0.60–2.80 pp`，`pull_qop` 全面改善，外推 `99.997%–100.000%` / Good95 `100%`），[6 页英文汇报图集](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/figures/stage15_fasernu04_material_report.pdf)已交付验收（`2,678/2,678` 点 Artist 回读 `max_rel_diff = 3.70×10⁻¹⁵`，终版排布微调后全分辨率 **`6/6 [VISUAL PASS]`**）。基于同一冻结 `S15-B1/B2/B3` `352` 分片（`182,600` 事件），[S15 四配置电荷误判专题报告](../workbook/2026-12-11_stage15_charge_misid_4config.md)进一步完成 `3ST/4ST × Rot/Unrot` 全 14 点与 MC24 `100k` 精确统计分析（`0/2,172` arm-stage 偏差）：旋转抑制达 `3ST` `34×–331×`（`p_1%`: `158 GeV → 3.28 TeV`、`5 TeV`: `30.37% → 5.24%`）与 `4ST` `83.0×`（`5 TeV` `>24.9×`），`4ST Rot` 全 14 点仅 `6/28,458`（`0.021%`，`p_0.5%..p_10% > 5 TeV`，`5 TeV` 跨站降 `60.3×` / 配对降 `86.0×`，`6/6` 为 `|pull| > 5` 且 `5/6` 位于外圈 `|s1_x| >= 45 mm`），MC24 `100k` `4ST Fwd = 0.0237%`（较 `3ST Fwd 0.0489%` 降 `2.06×`，`<100 GeV` 全 `0` 例），[2 页英文电荷误判汇报图集](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/figures/stage15_charge_misid_report.pdf)已验收（`876` 点 Artist 回读 `max_rel_diff = 5.00×10⁻¹⁵ <= 1e-12`，[终版渲染日志](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/charge_misid/logs/stage15_charge_misid_figures_polished.log)，`2/2 [VISUAL PASS]`）。随后，[S15 官方 MC24 50 万缪子电荷鉴别报告](../workbook/2026-12-12_stage15_mc24_official_muon_charge_id.md)使用官方 `100047/100048`（`500,000` 事例，`100/100` 4 核分片、`197.17 MB` Zstd-9 紧凑产物）在完全未修改官方 GitLab `master`（`base_9efc808c`，追踪零差异于最新 `5b939388`）与 Stage 15 `Unrot/Rot` 12 条流上按 `arXiv:2412.03186` 径迹选择完成系统对比：官方 `master` 与 EOS `s0013-r0022` `200,000` 重叠事例-方向 `100.00%` 逐事例闭合；定位官方 `KalmanFitterTool::fit()` 硬编码 `cluster_z = -1000000.` 剥离 `master_4st` IFT 击中（`0.01%` 保留）且证伪 `s15_unrot` 等价代表官方 `master`；在 `1–3 TeV` $\theta_{\mathrm{st1}} \to 0$ 扫描中证实 `3ST` 退化根因为未旋转 ACTS 极点奇异性（`master_3st` `2.28% → 23.50%`，旋转压平至 `0.077%`）；`>=1 TeV` 下 `s15_rot_3st` 相对官方 `master_3st` 配对抑制达 **`43.21×`**（Bwd）/ **`59.60×`**（Fwd），`s15_rot_4st` 达 `0.089%`（Bwd）/ `0.018%`（Fwd，`3.0–4.4 TeV` `0/4,594`），15 层 CMH 恢复 $\mu^+/\mu^-$ 对称性（$p = 0.059\text{--}0.227$），并量化钨簇射 `nClusters0 > 12` 对 Bwd 4ST IFT 的权衡；[2 页英文 MC24 电荷鉴别汇报图集](/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/mc24_charge_id/figures/stage15_mc24_charge_id_report.pdf)已验收（`1,127` 点 Artist 回读 `max_rel_diff = 6.601×10⁻¹⁵ <= 1e-12`）。

[S16 统一几何感知 Gluckstern 解析公式、`KalmanFitterTool` 协方差缺陷修复与缪子/电子五数据集矩阵报告（`prelim_v1` 中期提交版）](../workbook/2026-12-15_stage16_unified_gluckstern_and_muon_electron_matrix.md)完成三项核心交付：(1) 对统一几何感知 3ST/4ST Gluckstern 解析公式完成批判性审计并落实 3 项最小修正（RHR 洛伦兹符号、Trigger+Dipole 窗口 $Q_{\mathrm{Trig},11}=5.4387\times 10^{-6}\text{ GeV}^2$、Highland 宏观锚定 $\rho_{\mathrm{air}}=4.0847\times 10^{-7}\text{ GeV}^2/\text{m}$），矩阵与闭式闭合 `3.813×10⁻¹⁶`；(2) 定位并修复 `KalmanFitterTool.cxx` 双重 `10×` 对角协方差膨胀缺陷（累计补丁 [stage16_kf_fix_17d5d485.patch](../patches/stage16_kf_fix_17d5d485.patch)、增量补丁 [stage16_kf_fix_delta_on_stage15.patch](../patches/stage16_kf_fix_delta_on_stage15.patch)，隔离构建 `c0c29d8c` 通过 `12/12` CTest 与 `1,200/1,200` 双坐标系原生材料查表），根除 `private_muon` `10–40 GeV` `U4/U3` 倒挂（`1.094–1.235 → 0.801–0.944`），使 `mc24_muon` `s16_unrot_4st` `[50,100)` GeV 错判归零（`28/16,665 → 0/17,805`）、`s16_unrot_3st` `>=1 TeV` 降 `7.64×`（`8.029% → 1.050%`）而旋转版零退化；(3) 在 `prelim_v1` 中完成 `4/5` 数据集 **`100%` FINAL 全量**（`private_muon` `826k`、`mc24_muon` `500k`、`official_mc24_electron` `90k / 180k e±`、`official_mc22_100020_electron` `40k`）与 `private_electron` `76.4%` 中期快照（`278/364`, `326.7k`，`4ST` Pb 金丝雀未测量）的 5×9=45 张 `faser-mpl-style` 图（`13,848` 点 Artist 回读 `max_rel_diff = 3.590×10⁻¹⁵`），证实几何旋转在全 5 集缪子/电子上实现量级压制；剩余 `86` 片 `gun_e_3st` 与 `2` 片 `4ST` Pb 金丝雀及 3 项轻微视觉/路径打磨待 100% 完成后做二次终版提交。

| 文档 | 内容 |
| --- | --- |
| [00 材料与源码](00_materials_and_source.md) | PDF 页码、历史数值、输入样本、源码检查点及尚缺信息 |
| [01 公共协议](01_common_protocol.md) | frame/units/truth、运行矩阵、诊断数据、统计与 HTCondor |
| [02 动量研究](02_momentum_bias.md) | segment→seed→CKF→conversion→refit→output 的逐环节审计与消融 |
| [03 角度研究](03_slope_structure.md) | 物理方向恢复、峰的量化、条件分布与数值稳定性检查 |
| [04 电荷研究](04_charge_misidentification.md) | Alma 9 复现、配对比较、谱匹配、符号首次翻转与对称性实验 |
| [05 参考图与汇报产物](05_reference_figures.md) | 参考PDF页码到各阶段图清单、共同绘图规范、PNG/PDF与阶段完成标准 |
| [07 物理与重建深度验证蓝图](07_physics_investigations_plan.md) | Stage 11 六项深度物理调查（Tasks 1–4, 7–8）共享数据架构、统计门控与实施方案 |
| [09 Gluckstern 分辨率与 CRLB 自洽检验蓝图](09_gluckstern_resolution_plan.md) | Stage 13 五级 Gluckstern / Billoir-GBL CRLB 理论层级、干净空气隙 μ± 扫描与四站/微观审计方案 |
| [10 四站修复与 6 曲线 Gluckstern 蓝图](10_4st_fix_and_6curve_gluckstern_plan.md) | Stage 14 四站 B1–B6 隔离修复、双坐标系原生材料图、100k MC24 回归与 6 曲线 Gluckstern–Billoir 方案 |
| [11 完整 FASERNU-04 材料图与 6 曲线闭环蓝图](11_fasernu04_complete_material_and_6curve_fix_plan.md) | Stage 15 24-surface `FASERNU-04` 完整材料图、零混叠 2D `G4Navigator` + `mixIQR68` + `I4` 涨落 CRLB、异常 1/2 闭环与全量 3ST/4ST/100k MC24 方案 |

## 目前证据决定的优先级

0. **在修正材料编码后继续完整CKF及错号机制。** `t_eQOP`与同majority production p一致，历史图保留原宏定义；局部bias用同面G4 p。native decoder已证明旧AFS/strict的转置错误，正确map的有限物理点transport闭合；仅改编码的500k/样本角度、charge、momentum和效率配对已完成，μ±无selected correct↔wrong迁移，各0/500k的事件级单侧95%上限为5.99145×10⁻⁶/event。[corrected-map的119事件详细audit](../workbook/2026-11-14_stage06_corrected_material_charge_replay.md)已完成：56次CKF最后穿零、3条seed保留及56个穿零hit均相同，完整seed/ordered hits相同，最终q/p数值全部改变；98页汇报图集已验收。SDO量化控制已拆出宽cluster无truth-link沉积的坐标作用，继续51839同hit路径上的量化/过程噪声控制及完整CKF共同物理先验；不把小样本truth辅助恢复作为生产率改善。AFS/旧strict空条目/法向平移的候选差异仍单列；file0三个mask控制27图相同。
   原生共享smoothed slots与候选隔离重算分开呈现，truth purity分组保留共同母样本；两者对旧图形状的作用已定量，按鼓包复核报告使用各自适用的states。
1. **S05成因定位与生产修复分别验收。** 整体beforeGeo/afterGeo的统一物理面、near-pole联合chart、独立μ± full-G4、after肩峰strip/response余量及A′拓扑均已测量。后续S07在新保留输入上检查chart补丁的全量效率与pull校准；固定输入的成因改善不代替生产验收。同面truth model与实际G4真值继续分别标注。
2. **S06分开处理入口条件与production输入。** 两种overlap均在held-out通过五项|SMD|<0.05、KS<0.05；production-only已使before原始正负差区间包含0。119事件精确重放及100k模式已归约；matched prior的500k率为μ+19/254297、μ−26/262987，仅证明一阶seed C控制。hit/qB/refit、独立gun和模式fallback已测量。[centroid与seed q/p控制](../workbook/2026-11-13_stage06_measurement_seed_controls.md)在59错号中分别恢复23条与0条selected正确；[完整seed固定控制](../workbook/2026-11-14_stage06_fixed_seed_alignment.md)仍为5条pure selected恢复、1条符号正确但rmax=95.0914 mm失败，正常控制59/60通过。MC conditions下192个sensor的alignment与nominal相同；匹配G4/digitization/reco全链通过，default/nominal六组58字段精确相同。before updater-only有角大尾代价，both才联合改善。完整共同先验及留出回归继续执行；原生版本差不冒称纯旋转净效应。
3. **S07逐项处理seed和辐射模型。** 110051 strict有3020条最终祖先seed tail，其中2346条含other-majority segment。固定真hits的电子仍有23条guaranteed local tail，11条在update、12条在smoothing出现同sensor可证实的穿越，并有显著沿程能损。使用纯segment组合/同点方向与field integral、G4 bremsstrahlung控制及piecewise q/p/GSF分别检验。
4. **保留接口、pruning与IFT实验。** S04全量100k观察配对的final p/charge/Good95均一致，少量rmax改变；转换mean闭合不代表covariance已修复。4-station finding会使用IFT，但既有refit将IFT判outlier；完整四站refit须显式控制该策略。候选pruning损失也有独立计数。
5. **验证使用新的保留输入。** S04的独立50k已用于材料验收，后续修复使用新的文件/ranges或随机种子；分别报告效率、fakes、failure、angle和charge。历史truth界待定的类别继续保留发生率和输入定位。

[共同观测的有限混合likelihood](../workbook/2026-11-14_stage06_fixed_observation_posterior.md)完成12个native作业和默认六组58,160条audit、26,464条smoother、348字段精确重放。每版1,760输入分量全部保留，1,297条完整观测路径；16/55个有先验事件的posterior已计算，最大q/p均值版本差8.748×10⁻¹² GeV⁻¹。39个事件仍有463个缺失分量，ESS约1–1.46，未验收全覆盖或采样收敛；继续原生fixed-hit fitter控制及width/分量数扫描。

[实际native fixed-hit fitter控制](../workbook/2026-11-14_stage06_native_fixed_fitter.md)已完成两版构建、12次重建与3,520个实际输入hit集合验收。默认OFF的187,160条audit、76,166条smoother记录、348字段精确重放；完整路径每版仅增14至1,311/1,760，完整posterior仍16/55。27个原生错误均为5,000 steps上限，另422条成功返回路径缺少观测；八个定向日志重放共160条component记录精确不变。external measurement surfaces的pre/post-step boundary语义不一致与部分漏测日志相符，下一项在真实Calypso中只改这一语义并验收全分量覆盖，不以个例或16个幸存事件宣布Q5完成。新增五页图与151页完整报告已核对。

## 阶段、依赖与验收

各阶段规模为预算起点，按有效 truth 粒子数、误判数和测量精度调整。凡达到批量规模的 reconstruction/simulation/扫描均走 HTCondor；交互节点只做少量事件与配置调试。

| 阶段 | 依赖与问题 | 实施与起始规模 | 必交付结果与验收 |
| --- | --- | --- | --- |
| S00 材料研究 | 输入报告与本地软件 | 阅读 3 份 PDF，检查源码、样本路径与现成构建 | 本路线图、补全 AGENTS、中文 workbook；已完成，验证见阶段报告 |
| S01 输入与定义冻结 | S00；历史图究竟比较了什么 | 已完成 metadata/schema 与每类10事件检查，冻结 Good Track、fiducial、frame、units、truth surface | manifest、诊断入口和字段字典已交付，50事件计数闭合，见S01报告；当时的补充G4退出134已在S04修复并验证 |
| S02 旋转与诊断闭合 | S01；观察量与 frame 是否可靠 | 已完成 sensor/field/material/transport/interface 与观察开关配对；保留原版并提供默认关闭的实验修正 | 来源唯一、观察开关前后输出一致；chart/refit问题与material差异已量化，见S02报告；总体物理影响留待S04–S06 |
| S03 原版复现与基线 | S01；与 S02 可交错做原始量检查 | 已完成五类各10k事件，50/50 shards exit0；紧凑审计归档后完整复算 | particle表、图、cutflow、区间、32条代表track与资源已交付，见S03报告；历史selection未恢复、同面truth与完整G0未测量均已记录 |
| S04 动量因果定位 | S02–S03 | current/strict全量逐层、Calypso内T0–T4、独立50k配对、backward/4-station/真实merge已完成；T5完整Calypso统计closure列入S07 | 材料主因与独立改善、seed类别和23条电子local tail运算证据、完整剩余类/资源/测试；[S04报告](../workbook/2026-11-12_stage04_momentum.md) |
| S05 角度结构定位 | S02–S03；共享 S04 的误差与材料观察 | [角度实验 A1–A5](03_slope_structure.md)，完整500k/版、固定候选最小控制与独立full-G4 | 主要来源、固定窗口余量及效率/pull副作用已量化；[最终结论与图集](../workbook/2026-11-13_stage05_angle_structure_conclusions.md)、[A1–A5审计](../workbook/2026-11-12_stage05_acceptance.md)；完整生产修复另在S07验收 |
| S06 电荷与正负差异 | S02–S03；共享 S04 的 curvature trace | [电荷实验 Q1–Q5](04_charge_misidentification.md)；先 pilot，再扩至每电荷至少约 100k 有效选中粒子或所需精度 | before/after 配对表、误判率/效率/差值区间、谱匹配结果、首次符号翻转与解释；无显著差异时给可排除范围 |
| S07 修复与独立验收 | S04–S06 各分支形成可检验解释 | 每次一个修改；保留未调参文件作验证；覆盖μ±、A′两样本、forward/backward、3/4 station；补齐实际Calypso内T5统计closure | 物理指标、效率、失败率与资源回归；中文最终报告、配置、最小patch、测试和各阶段commits |
| S08 双径迹 Overlay 与旋转种子验证 | 最新旋转版 (`218813c2`) 复现 Pawan 双径迹报告并对比未旋转基线 | 全量 323 overlay 文件（6.35M 事件）+ 20k `110038` `A'` 单步零 xAOD 重建，Tier-2 四路 36 shards（908,731 事件）归因对照 | 坐标系闭合、`CKF2Config.py` `covPhi` 最小修复补丁、22 页英文图集与中文报告，见[S08报告](../workbook/2026-11-25_stage08_overlay_2track.md)；全量 323 shards 与单径迹 MC24 回归转入 S09 验收 |
| S09 旋转种子角不确定度与全量 Overlay 重验 | S08 定位 `covPhi` 缺陷后的第一性原理实测、参数锁定与零覆写全量生产验收 | Phase 1–2 (`580k` MC24 9 样本非高斯残差)、Phase 3 (7 点扫描 `938/946` MC + `470,667` overlay)、Phase 4 (`d0143aff` 洁净重编 `4/4` CTest + 200-evt 闭合)、Phase 5 (零覆写 `323/323` overlay `6.35M` + `10/10` `110038` `20k` 四路对比) | 锁定 `sigma_phi=1.0e-4, sigma_theta=2.9e-4`、[stage09_ckf2_rotated_seed_sigmas.patch](../patches/stage09_ckf2_rotated_seed_sigmas.patch)、`25/25` 全面胜出、`110038` `63.06%`、26 页统一汇报 PDF 与[S09报告](../workbook/2026-11-27_stage09_seed_sigma_and_full_overlay.md) |
| S10 MR 重构与 Wave 4 全量回归 | 官方 `master (9efc808c)` 上拆分 7 个功能 MR、集成 `mr/integration (e74961b0caf0)` 与全量 Data/MC 验证 | 7 个原子 MR、Gate C0 0-ULP、Wave 4 16 臂全量 Data/MC/Overlay 矩阵与 8 核 HTCondor 归约 | [S10蓝图](06_mr_refactor_blueprint.md)、`faser-mpl-style` 11 页图集与[S10报告](../workbook/2026-11-27_stage10_mr_refactor_and_validation.md) |
| S11 六项深度物理与重建验证（Tasks 1–4, 7–8） | 基于只读 `mr/integration (e74961b0caf0)` 回应合作组关于有效磁场、切线与电荷识别、μ子能损、12 臂因子消融及 S2 偏置/电荷对称性的 6 项核心问题 | 共享紧凑 tuple `S11-B0/B1/B2`（`816` shards）、`S11-B4` 本地真值 μ± G4（`6k`）、`S11-B3` `[DIAGNOSTIC-ONLY]` Oracle（`30k`）与多核 HTCondor 10k bootstrap / `faser-mpl-style` 出图 | [S11蓝图](07_physics_investigations_plan.md)、27 张 `faser-mpl-style` 英文主图 + 6 份多页 PDF 报告、38/38 单元测试与[S11总报告](../workbook/2026-11-28_stage11_physics_investigations.md) |
| S13 Gluckstern 与 Billoir/GBL CRLB 分辨率自洽检验 | 基于零补丁 Tier-3 `feat/georotation-tracking-mr (17d5d485)` 验证 3/4 站动量分辨率是否违背 CRLB，完成教科书→精确下界→实测的七步定量分解并排查先验收缩与微观/四站机制 | M1 192-wafer + 300 点原生 ACTS 材料核对、M2 C++20 Billoir/GBL 引擎、HTCondor `S13-B0/B1/B2`（`199/200` shards、`69,650` 干净空气隙 μ±）+ Prong A（Stage 11 `185,980` ev / `119,995` R7 Good95 + Stage 12 `105,144` PHYS merge 径迹）交叉验证 + 8 核 `S13-B3` 10k bootstrap 出图 | [S13蓝图](09_gluckstern_resolution_plan.md)、零 CRLB 违背与零 MR 阻塞结论、6 张 `faser-mpl-style` 英文图 + 6 页汇报 PDF 与[S13报告](../workbook/2026-12-09_stage13_gluckstern_resolution.md) |
| S14 四站（IFT + Pb）修复与 6 曲线 Gluckstern–Billoir 闭合 | 在隔离 `exp/stage14-4st-fix` 覆盖层根除 `17d5d485` 的四站 B1–B6 与 `ProtoLayer` 厚度缺陷，验证 3-ST 零回归、纯旋转公平性及 6 曲线全能区零 CRLB 违背 | 4 包覆盖层（`12/12` CTest）、双坐标系新冻结材料图（`850/850` 原生查表、`0` overlaps）、`stage14_crlb_engine`（`9/9` 自测）、`S14-B0` pre/post 金丝雀、`S14-B1`（`140/140`, `43,400` ev）、`S14-B2`（`100/100`, `100k` MC24）+ 8 核 SSD-staged `S14-B3` | [S14蓝图](10_4st_fix_and_6curve_gluckstern_plan.md)、[stage14_4st_fix_17d5d485.patch](../patches/stage14_4st_fix_17d5d485.patch)、`1–5 TeV` `1.87–2.07×` 恢复与全 14 点零 CRLB 违背、5 张 `faser-mpl-style` 英文图 + 5 页汇报 PDF 与[S14报告](../workbook/2026-12-10_stage14_4st_fix_and_6curve_gluckstern.md) |
| S15 完整 `FASERNU-04` 材料图与 6 曲线闭环 | 消除 3ST `15–40 GeV` 低于下界异常、拆解 4ST `10 GeV` 机制并补齐官方 `FASERNU-04` 24-surface ACTS 材料图，重跑全量 3ST + 4ST + 100k MC24 完成闭环与四配置电荷误判研究 | `M0a` 活体 G4 `60×120` + `121×121` 2D 追踪、`M0b` 24-surface 双系图与 `exp_stage15_fasernu04_material`（`12/12` CTest、`1,200/1,200` 原生查表 + `21/21` 边界）、`stage15_crlb_engine`（`13/13` 自测、`mixIQR68` + `I4` 涨落）、`S15-B0..B4`（`352/352` 生产片、`182,600` ev + 8 核 SSD-staged 归约）与四配置 Charge Mis-ID 8 核批处理 | [S15蓝图](11_fasernu04_complete_material_and_6curve_fix_plan.md)、[stage15_fasernu04_material_17d5d485.patch](../patches/stage15_fasernu04_material_17d5d485.patch)、异常 1/2 完整定量闭环、`G-B3-MC24` 7/7 PASS（全 8 模式 fake 降 `0.60–2.80 pp`）、6 张 `faser-mpl-style` 英文图 + 6 页汇报 PDF 与[S15报告](../workbook/2026-12-10_stage15_fasernu04_material_and_6curve_closure.md)；2 页电荷误判图集与[S15电荷误判专题报告](../workbook/2026-12-11_stage15_charge_misid_4config.md)；500k 官方 MC24 `master` vs 四配置 2 页图集与[S15官方MC24电荷鉴别报告](../workbook/2026-12-12_stage15_mc24_official_muon_charge_id.md) |
| S16 统一 Gluckstern、`KF` 协方差修复与五数据集矩阵（`prelim_v1` 中期提交；终版长尾运行中） | 审计并冻结统一几何感知 3ST/4ST Gluckstern 解析公式；根除 `KalmanFitterTool.cxx` 双重 `10×` 对角协方差膨胀缺陷（低动量 `4ST Unrot` 倒挂）；评估 5 大缪子/电子数据集双口径分辨率与电荷误判 | 解析引擎（3 项修正，`3.81×10⁻¹⁶` 闭合）、`exp_stage16_kf_fix`（`c0c29d8c`，`12/12` CTest、`1,200/1,200` 原生材料查表）、`prelim_v1` 8 核归约（`4/5` 100% FINAL: `private_muon` `826k`、`mc24_muon` `500k`、`official_mc24_electron` `90k/180k e±`、`official_mc22_100020_electron` `40k`；`private_electron` `76.4%` 中期快照 `326.7k`；`4ST` Pb e± 金丝雀运行中） | [stage16_kf_fix_delta_on_stage15.patch](../patches/stage16_kf_fix_delta_on_stage15.patch)、[stage16_kf_fix_17d5d485.patch](../patches/stage16_kf_fix_17d5d485.patch)、5×9=45 张 `faser-mpl-style` 图（`13,848` 点回读 `3.59×10⁻¹⁵`）、5 份 9 页 PDF 与[S16中期报告](../workbook/2026-12-15_stage16_unified_gluckstern_and_muon_electron_matrix.md)；待剩余 `86` 片 `gun_e_3st` + `2` 片 `4ST` Pb 金丝雀完成后交付 `100%` 终版二次提交 |

S04、S05、S06 在公共定义与诊断闭合后可以独立推进，结果互相反馈。某一分支暂未找到原因时，记录具体未解类别并继续其他分支；少量离群事件不足以否定整条研究路线。

```mermaid
flowchart TD
    S0["S00: Materials and source review"] --> S1["S01: Inputs and definitions"]
    S1 --> S2["S02: Frame and diagnostics closure"]
    S1 --> S3["S03: Baseline reproduction"]
    S2 --> M["S04: Momentum mechanism"]
    S3 --> M
    S2 --> A["S05: Slope structure"]
    S3 --> A
    S2 --> Q["S06: Charge asymmetry"]
    S3 --> Q
    M --> R["S07: Minimal fixes and validation"]
    A --> R
    Q --> R
```

## 结论成立所需的证据

| 结论类型 | 所需证据 |
| --- | --- |
| 程序缺陷导致某类异常 | 固定输入与候选，在明确函数/更新前后复现偏差；最小修改恢复期望关系；独立事件上对应异常率下降且效率与失败率可解释 |
| 材料、能损或谱混合解释结构 | 使用同一位置的 truth、匹配的输入谱和完整选择，forward simulation/transport 能量化重现结构；关闭相应效应的诊断实验按预期改变结果 |
| 旋转后电荷差异仍存在 | μ± 在共同支持域内的误判率差区间及分箱趋势；同一事件 before/after 的配对比较；重建效率与选择迁移一并给出 |
| 在目标精度内未见问题 | 预先定义指标、区间与等效性范围；给剩余效应的上限或可排除范围；不能用“没有显著性”代替“完全不存在” |

最终比较至少提供 `f(p_reco/p_truth<0.5)`、momentum core median/68% width、angle residual/peak fraction、μ± charge misID、truth reconstruction efficiency、duplicates/fakes、refit failure/fallback 及 CPU/I/O。主效应按事件聚类估计不确定度；逐层与多候选记录不作为独立统计样本。

每阶段同时交付[参考图清单](05_reference_figures.md)规定的分布图，使用参考材料对应的物理量和面板布局，展示before/after及必要的legacy/正确定义对照。PNG、逐图PDF、完整汇报PDF和bin counts写入results，主图嵌入workbook并链接图集。

## 下一轮落地任务

0. 按[原宏复核报告](../workbook/2026-11-12_stage04_native_geometry_truth.md)保留历史图与truth对照；动量后续控制固定物理先验及共同seed/hits，使用同面G4 truth区分实际能损与KF bias。AFS/strict小产额差异保留导航与candidate排查，不将其当作已定位原因。
1. S05按已测来源表保留原生基线、联合chart及独立验证入口；后续比较使用相同physical surface、native固定候选和same-hit子组，继续同时报告效率、残差大尾、pull及窗口余量。完整图表与冻结证据见S05最终结论报告。
2. S06在全500k主率及compact lineage基础上完成59wrong/60normal的详细重放、100k/电荷的实际backward/IFT/merge、production-only与入口谱分离以及matched-prior/qB控制。Alma完整历史selection继续给具体缺项及可执行结果。
3. S07从已定位的other-segment seed、真实radiative loss后的update/smoothing、chart/refit covariance、IFT策略分别做单因素实验。Gaussian mixture能损的文献可行性和典型事件见S04，未把它当作已验证修复。
4. 所有新批量按S04实测CPU/RSS/I/O配置资源，提交前重新比较兼容schedd；所有源码、数据身份与observer开关继续冻结。

每阶段先写 `workbook/YYYY-MM-DD_stageNN_topic.md`，列明事实、假设、配置、统计和产物路径，再提交代码/配置与报告。根因检验使用预先保留的验证事件，最终不以在调参样本上得到更好看的直方图作为验收。
