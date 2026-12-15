# M1-09 自我优化与受控进化能力审计（最后一轮）

- 基线（接手实查）：云端分支 `fix/p3-reactor-teardown-lifecycle` HEAD `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`，main `9f213694aca81dc14a5ed0c1ae740ff87e032c74`；本地另有 docs 提交 `abc6c010b`（M1-01~05 审计记录入 reports/，纯文档，不计源码证据）。只读审计，未改生产源码、未建/删/切分支、未推 GitHub。
- CI：Rust 生产测试仅 phase-a2-production，只跑 seismic-cuda+seismic-runtime 且不含 main；bench/性能回归门禁零（分片 C 核查）。
- 证据标准沿用 M1-01~08；重点区分：测量存在≠闭环优化，建议生成≠自动应用，人工审批门是否存在且不可绕过，未知≠成功。文档≠实现，测试存在≠通过，未确定标待核实，不把未来目标写成现有能力。

## 摘要与计数

53 条能力记录（A 自我优化 27 + B 受控进化 26）——**已实现 18、部分实现 24、未发现 11、待核实 0**（子项待核实见条内）。
九轮累计（按修正口径）**660 条：已实现 407、部分实现 170、未发现 77、待核实 6**（M1-08 后 607 条 389/146/66/5 + 本轮 53 条 18/24/11/0）。

一句话结论：**机器/内核层真闭环自优化，产品层只有建议，Agent 层无受控进化闭环。**
- 真闭环：native kernel tuning（首载 60s 预算、真实 workload 实测、challenger 须 confirmed+covered、settled record 复用）、seismic feedback 进化搜索（库层真实现但 Engine 未启用、默认 Analytical）、draft 宽度在线自适应、专家 bank 学习式放置、机器测量 job 回填评估。
- 只有建议：模型/quant/drafter 推荐人工确认，不自动下载/切换；serving-usage 历史只记不用，估算精度永不自我校正。
- 无进化闭环：经验只记录不回读、长期记忆三处断裂复核属实、Memory Ledger 只在 inference 显存域、Skills 无版本/信任/更新生命周期、无候选方案管理、无 Agent 评估门、**无人工审批门**（tool_approved 只有事件定义无生产者/UI，自动 policy 黑名单+allowAll 可整体关闭）。
- 未知处置分化：强在 kernel 搜索与应用分发（Pending/Unavailable/below-resolution 显式建模）；弱在 Agent 面（Shadow VCS 被硬编码关闭且 noop 静默成功、skills 加载失败静默跳过、Observer 失败无事件）——未知当成功样本集中于此。
- 声称核查：用户面文档零「自我优化/进化/自学习」声称；唯一实质文档超前是 feedback-evaluation.md 以现在时写进化搜索而产品零调用。

## 模块结构与调用链（概览）

- 自我优化下层：engine native tuning（preparation 独立进程搜索→settled record→load 复用）+ seismic compiler feedback（候选进化→确认评估）+ generation draft_control 在线自适应 + 专家 interest 预测预取；上层：catalog fit/推荐（静态估算+机器测量回填）→人工确认→下载/加载。
- 受控进化面：Agent 经验（ATIF opt-in 无宿主、compaction 会话内）不回读；skills 随 connect/sync 覆盖写；应用更新（桌面等 Restart / serve 空闲自动安装，新版失败只 hold 不自动回滚）；发布链候选校验→签名→promote 事务为已实现项。

---

# M1-09 分片 A：自我优化能力（只读审计）

- 基线：云端 HEAD `1ca0ab58d`（本地 docs 提交 abc6c010b 不计源码证据）；未改源码/分支，未推 GitHub。
- 沿用 M1-06（Evaluation 两层、速度静态估算、bench 不进产品决策）与 M1-07（产品无 /metrics、利用率/温度仅 rig、OTel metrics 无 provider）证据标准，本分片在其上查闭环。
- 核心区分：**测量存在 ≠ 闭环优化；建议生成 ≠ 自动应用；未知 ≠ 成功**，逐项标注。
- 一句话：Magnitude 在**机器/内核/运行时层是真闭环自优化**（首载 kernel tuning 搜索+持久化、seismic feedback 进化搜索、draft 宽度在线自适应、专家 bank 学习式放置、机器测量 job 回填评估）；在**产品/用户层只有建议**（模型/quant 推荐人工确认）；在**运维层基本空白**（无 CI 性能回归门禁、无历史性能分析、无优化建议面、调度参数不自适应）。

## 计数

27 条：已实现 14、部分实现 7、未发现 6、待核实 0。

## 能力记录

格式：编号 名称｜领域｜状态｜源码位置｜调用链｜测试｜约束/失败行为｜证据SHA｜可信度

**A01 多引擎 serving 性能基准**｜自我优化｜已实现（开发侧）｜`inference/evaluation/bench/src/magnitude_bench/{runner.py:71,client.py,report.py:15 summarize,store.py RunStore}`，7 引擎 adapter（adapters/）｜CLI/rig bench 仪器→顺序起引擎→并发模拟会话→TTFT/时延/tok/s/准确率，证据增量落盘，失败/取消仍写 summary｜bench/tests 8 文件（未执行：本机无 uv/pydantic/pytest，沿 M1-06）；本轮 smoke：PYTHONPATH 直跑 `summarize([],...)` 返回空 rows 正常（见实测）｜超时/截断/协议错误不进时延与速率分母但进 outcome/准确率分母（未知不冒充成功）；单机锁防并发 bench 污染｜1ca0ab58d｜高

**A02 harness 进程内步进/内核基准**｜自我优化｜已实现（开发侧）｜`inference/evaluation/harness/src/{main.rs,engine.rs}`（render/time/logits/draft/prepare/memory）；rig instruments/{step,kernel,draft,served,memory,kl}.py｜mrig step→harness time：冷/热 prefill、decode 中位数+95% 区间、launch 归因；streamed cell 与 resident/性能模型/oracle bar 三方对照，文件缓存污染则 timing void｜rig/tests 13 文件、bench+rig 共 386 个 test 函数（未执行，原因同 A01）｜step 复用宿主 kernel cache（stored tuning 不重搜），--cold 才新 cache；tuning 未完成在 cell 报告明示｜1ca0ab58d｜高

**A03 AB 对照与噪声判定（回归检测的开发侧形态）**｜自我优化｜已实现（开发侧，手动触发）｜`inference/evaluation/rig/src/magnitude_rig/ab.py:89 compare`｜mrig ab INSTRUMENT --base A --candidate B：同机同 hold、默认 3 轮交替（奇偶轮换序抵热漂移）→每 measure 中位数、噪声=max(最宽分辨率区间, 跨轮极差/2)→|Δ|≤双侧噪声判 "below resolution" 而非差异；任一 worse→Answer.ok=False（退出码非零）｜test_instruments/test_engine 等存在（未执行）｜只比两边都有的 measure 名（缺失 measure 静默不比——未知不算 worse 也不算 better）；SHOWN=12 截断展示、余者在 job 结果｜1ca0ab58d｜高

**A04 拓扑正确性门禁 gate**｜自我优化｜已实现（开发侧）｜`rig/.../gate.py`、`inference/evaluation/gates.json`｜mrig gate：每记录拓扑一 run（默认配置、无 tuning 搜索）跑 step/logits/finite，verdict 只 over 记录拓扑，未记录 host 仅信息行不触 verdict/退出码；拓扑自相矛盾→fail｜test_gate.py（未执行）｜无热门禁（不计时）；超时 run 不是结果、跟随到结束｜1ca0ab58d｜高

**A05 CI 自动性能回归检测**｜自我优化｜未发现｜`.github/workflows/` 19 个 workflow 全文 grep bench/mrig/magnitude-bench/performance 仅 release-upload-diagnostic 的 performance.now() 计时；无 criterion/bencher/divan 依赖（*.toml grep 零命中）、无 benches/ 目录｜—｜—｜性能回归只能靠人手动跑 mrig ab/step（A03）并读报告；无基线库、无阈值告警、无 PR 性能门禁。正确性回归有 ledger stale 机制（A20）但不含性能数值｜1ca0ab58d｜高（grep 证据）

**A06 Native kernel 自动参数优化（真闭环）**｜自我优化｜已实现｜`inference/engine/executor/src/native/tuning/mod.rs:1-60,373 STANDARD_TUNING_BUDGET=60s,5104 tune` + allocation.rs（按价值分配预算）+ 20 个 entry case 文件；设计 `inference/docs/tuning.md`｜首载 preparation（独立进程 search_draft，load 本身永不搜索）：mandatory phase 先发布 canonical default 保证合法选择→剩余 60s 预算按 expected gain/second 分配可选搜索→候选在真实 serving workload（4k/64k prefill+decode、真实权重轮转防 cache 污染）实测 device time→service_cost 加权目标→challenger 须 confirmed+covered 才替换 served choice→自动应用、无人工确认｜native/tuning/tests.rs + allocation.rs:3521 等单测（未执行：executor lib 编译过重，沿 M1-07）；物理 GPU 效果待 3090Ti｜数值资格硬约束（α rounding profile，速度不能补偿）；error_rate=1/20 统计判定、无额外 margin；预算外时间只报告不失败；未知 cost 保持未知不编造 forecast（tuning.md 明示）｜1ca0ab58d｜高（机制）/待核实（3090Ti 实测收益）

**A07 Seismic compiler feedback 进化搜索**｜自我优化｜已实现｜`inference/seismic/compiler/src/feedback/{mod.rs,evolution.rs,controller.rs,invocation.rs:605 search,scheduling.rs,confirmation.rs,statistics.rs}`｜preparation-time joint candidate+invocation search：Mutate/Compound/Crossover/Fresh 算子在合法候选域提案→ControlledObserver 实测→统计确认→选优自动应用到编译产物｜compiler 内测试（未执行）；controller_qualification.rs 存在｜与 A06 分工：A06 管 authored native entry，A07 管 compiler 生成候选；合法性/数值适用性由 candidate domain 硬约束，evolution 本身无 score model（文件头明示）｜1ca0ab58d｜中高（读了 mod/evolution 头与结构，未逐行追 controller 全链）

**A08 Tuning 结果持久化与复用/失效**｜自我优化｜已实现｜tuning/mod.rs:7-31,228 TUNING_VERSION,record.rs StoredChoice；kernel_cache TuningCacheKey｜record provisional→settled 两段存储；key 含 tuning version/budget/device+toolchain identity/unit/实现 digest/served shapes；后载只复用 settled、α 不同则从已测选择中重选；fresh 模式不读旧结果全重搜；被抢占/杀进程的搜索不留 settled、下次重搜｜tests.rs（未执行）｜无 stored record 时 load 二选一：Report（停下报 Unprepared，host 另起搜索进程）或 ServeDefaults（canonical default 继续）——未知不冒充已优化；预算不同结果互不复用；nothing shipped（不预置他人机器结果）｜1ca0ab58d｜高

**A09 机器测量 job→评估回填（产品内测量闭环）**｜自我优化｜已实现｜`inference/service/server/src/assessment/measurement.rs`（2182 行，文件头全规格）+ contracts/models.rs:1734-1841 MeasurementState｜service 后台 job（worker 独立进程、DeviceLock 独占或 resident idle 旁测、resident 先缩容让 room）：测 selected executor 成本点→逐条落 kernel cache→发布到 assessment pool→所有已评估模型 re-finish；状态 Unmeasured→Measuring→Measured|Failed{retry_at}，退避 40s 起翻倍至 1h；load/请求到达即抢占杀 job，已存记录保留、被抢 attempts 不计数（抢占不证明点坏）、hang 才计数｜measurement/candidate_tests（未执行，server 编译链，沿 M1-03/06）｜连续 2 job 开不了设备→发布 Unavailable（明示不可得、onboarding 不卡死）且 job 继续重试、恢复后重新发布——未知显式建模；service 进程内永不测量（driver fault/hang 隔离）｜1ca0ab58d｜高

**A10 速度估算：实测机器成本×解析模型（非实测该模型）**｜自我优化｜部分实现｜executor/assessment/estimate.rs:64（M1-06 C03）+ A09 成本点｜测量 job 测的是 executor 通用成本点，某模型 tok/s = 成本×解析模型推算，不跑该模型推理；推荐阈值 TARGET=10 tok/s（candidates.rs:6897、acn-protocol model-state.ts:1960）全押此估算｜candidate_tests 含 Pending/Measured 两态（未执行）｜精度待 3090Ti bench 实测对照（M1-06 遗留）；measurements Pending/Unavailable 时速度为 None、走 fit 兜底（A24），不编造数字｜1ca0ab58d｜高（机制）/低（精度未验）

**A11 模型/quant 选择推荐（建议生成）**｜自我优化｜已实现（建议层）｜`packages/acn/src/recommendations.ts:108 chooseRung,142 projectRecommendations`；server 侧 candidates.rs:6768 recommended_version；cli recommendations.md｜两处同规则：fitting+有磁盘+已测 rung 中，≥10 tok/s 者优先（server：working context→resident 优先→最大；acn：tier 排序 ista-2bit<fp4<2bit<其余），否则 resident/near-fastest(≥90% 最快) 兜底；模型间按 meetsTarget→usable(≥1 tok/s)→有 chosen→无，分组内按 intelligence（Epoch ECI 静态分数，随发布打包不联网刷新）｜recommendations.test.ts、candidate_tests（未执行）｜**只推荐不自动下载/切换**，人工确认（M1-06 C11：下载不被 fit 拦截）；complete=measured===rungs 明示推荐是否基于全量测量；freeBytes 未知时 roomOnDisk=true（乐观假设，唯一未知当可用处，靠下载时再验）｜1ca0ab58d｜高

**A12 Drafter（投机解码）自动选择**｜自我优化｜部分实现｜candidates.rs:1053 recommended_drafter、737-866 drafter fit 记录、custom_models.rs:65 automatic drafter candidates、lineage.rs:11｜lineage hint+目录候选→逐 drafter fit 评估（withheld/unreachable 原因记录）→推荐 drafter 随模型配置呈现；Pending 测量下 plain 与 DFlash 都 fit 则准入 DFlash（candidate_tests:6608）｜candidate_tests（未执行）｜选择依据是 fit+血缘而非实测 acceptance/speed 对比；无按实测收益自动换/关 drafter 的产品闭环（运行时宽度自适应见 A14，是另一层）｜1ca0ab58d｜中高

**A13 Context/placement 自动定档**｜自我优化｜已实现（自动应用）｜candidates.rs served context 阶梯（M1-06 C02：原生→4K 阶梯、floor 32,768）、residency Resident/Streamed 判定｜评估时自动选 served context（fit 的最大 2 的幂、<32K 判不 fit）与 placement（whole GPU/unified 或专家 host/disk 流式），加载按此执行、harness 同步 served context；超长请求 context_length_exceeded 而非 OOM｜candidate_tests（未执行）｜这是少数**自动应用**的产品层决策（用户不可调 conversations，M1-07 B06/B21）；DoesNotFit 报 deficit 不静默降档加载（M1-06 C10）｜1ca0ab58d｜高

**A14 Draft 宽度在线自适应（运行时闭环）**｜自我优化｜已实现｜`inference/engine/generation/src/draft_control.rs`（文件头全规格）+ draft_control/tests.rs｜每 round 选 (draft g, verify v) 最大化 tokens/sec：两张实测表（各深度 acceptance 率、launch 成本中位数 COST_SAMPLES=3）；未验证 proposal 也对最终 commit 打分→普通 round 观测全部深度；探索靠 look（更宽/plain 各占 LOOK_SHARE=1% decode 时间）；confidence calibration 8 bins 分配 verify rows；跨请求 share_rows｜draft_control/tests.rs（未执行：generation 依赖链）｜陈旧深度回落 load 平均 acceptance（DepthMeans）而非当 0/1；plain decode 参考价过期自动重测；MAX_COST_BUCKETS=64 LRU 淘汰防无界增长｜1ca0ab58d｜高（机制）

**A15 专家 bank 学习式放置/预取**｜自我优化｜已实现｜`executor/src/experts/reuse.rs`（placement 唯一 ranking）+ reuse/calibration.rs（route/fell/history/far 四表 epoch 窗口）+ watcher/prefetch.rs + horizon.rs（τ/ā）｜真实路由证据在线校准每层 calibration→Expected uses（first-fall 分解）排序→决定 bank residency/promotion/victim 与 Stack miss curve 定价每种 bank size；shadow bank 影子对照 Δ 跟踪 ranking 质量｜experts 内测试（未执行）；物理效果待 3090Ti｜固定大小分配不随运行时长增长；prompt union 只 seed 不算 decode outcome（证据不串类）；全覆盖 tier 不做选择直接 cover_order｜1ca0ab58d｜中高

**A16 缓存价值淘汰与弹性 bank 资源利用**｜自我优化｜已实现｜`executor/src/memory/ledger/{admission.rs:230,claims.rs:98,estimate.rs:1088 bank_growth_room}`、planning/assessment.rs elastic bank floor｜cache 按 value/byte 升序让出（worth least per byte first）；bank 在 floor 之上弹性生长吃空闲、压力时缩回 floor；relief 阶梯 cache→抢占→等待→unload（M1-07 B14）｜ledger dynamics_tests 等（未执行）｜利用率优化是**反应式**（有压力才让、 有空闲才长），无利用率时序预测/预扩容；产品无利用率指标可观测（M1-07 A23），优化效果对用户不可见｜1ca0ab58d｜高

**A17 调度策略自适应优化**｜自我优化｜未发现（策略固定）｜scheduler/src/policy.rs:10 ServiceLimits{decode_share:0.5}、owner.rs 各构造点硬编码 0.5；api/contracts grep priority 零命中（M1-07 B21）｜phase 公平记债（decode_owed=share/(1-share)）与请求 aging/locality 是固定规则执行，非学习/测量驱动调参；share/conversations 用户不可调、无按负载（prefill/decode 比例、时延目标）自动调 share｜scheduler/tests/policy.rs 5 测试 M1-07 实测 5/5（本轮未复跑）｜warm 插队无 aging 可饿死 inference（M1-07 B16/B22）且无检测/自愈；排队无超时无背压（M1-03）——过载时策略不自适应降级｜1ca0ab58d｜高

**A18 资源利用率驱动的扩缩/放置优化**｜自我优化｜部分实现｜A15/A16 + device_lock.rs Quiet 退避（M1-07 B17）；反面：M1-07 A20-A24 温度/功耗/利用率/时钟产品全缺、NVML 只用内存面｜已有：内存维度弹性（bank/cache/relief）、测量 job 退避防空转、专家流式 placement。缺：SM/CPU 利用率、温度、功耗信号→无热/功耗感知调度、无按利用率选 quant/context 降档、无多模型常驻配比优化｜—（未执行）｜热节流时产品只会变慢、无归因无对策；rig probes 有温度/利用率采样但产品读不到（M1-07）｜1ca0ab58d｜高

**A19 产品历史数据记录（serving usage）**｜自我优化｜部分实现（只记不用）｜`packages/acn/src/serving-usage.ts`（bun:sqlite serving-usage.sqlite：model/completed_at/input/cached/output/generation_ms/first_token_ms/complete）+ boundary/acn.ts:110 GetServingUsage｜chat 完成→record 落库→GetServingUsage 读快照供展示；recordingFailures 计数｜chat adversarial/test-support 含 ServingUsage 替身（未执行）｜**无任何消费方把历史 tok/s/TTFT 回填推荐/评估/调度**（grep 消费仅 boundary 读接口）——实测速度与 A10 估算永不对账，推荐精度无自我校正；complete=false 记录与完整记录同表、读侧如何过滤未深追｜1ca0ab58d｜中高

**A20 开发侧历史结果库与 stale 分析**｜自我优化｜已实现（开发侧）｜rig/{ledger.py,store.py,results.py,engine.py}、bench/store.py RunStore｜每次 run 结果存 results store（不入库）；ledger 记每 test executable 的 sources_digest/后端/硬件类/判定（ran/outside/skipped/host，skipped 永不算 pass、unknown 使 run 不算 run）→stale 集=源码变了没重跑的测试，mrig test --stale 只跑它；gate 估时用历史 build/step 时长定价｜test_ledger/test_gate（未执行）｜历史只用于**测试新鲜度与估时**，不做性能趋势/回归基线分析（A05）；results 本地存储、无跨机聚合分析面（dashboard 仅 300s 利用率历史，dashboard.py:32）｜1ca0ab58d｜高

**A21 Bench 报告中的优化健康告警（建议生成，开发侧）**｜自我优化｜已实现（开发侧）｜bench/report.py:10-12 TUNING_FALLBACK_ALERT_RATE=0.10/TUNING_GAP_MIN_RATIO=1.25、227 tuning_health、344 tuning_health_alert｜bench 读 tuning.jsonl trace→fallback 率>10% 或 gap 超阈→报告 WARNING 行（fallbacks/total 百分比）｜test_bench_*（未执行）；本轮 smoke 调 tuning_health_alert 传错键得 KeyError total_units（证明函数真读字段，非 stub）｜告警只进 bench 报告文本，无自动修复/重搜触发、无产品内对应面；阈值硬编码不可调｜1ca0ab58d｜高

**A22 产品内优化建议面**（如"换 quant 提速 X%""关 drafter""扩 context"主动建议）｜自我优化｜未发现｜全仓 grep suggest/advice 于 service/acn/cli 仅 acquisitionHint（下载提示）、refused version 建议 --context/--force（hugging-face-runtime.ts:609）、catalogComponentHints——均为静态文案提示，非基于实测/历史的优化建议｜—｜—｜A11 推荐是选型时的一次性排序，非使用中基于 A19 历史的持续建议；无建议的预期收益量化、无一键应用/回滚｜1ca0ab58d｜中高（grep 证据）

**A23 自动应用边界总览**｜自我优化｜部分实现｜A06/A07/A13/A14/A15/A16 自动 vs A11/A12 人工确认｜自动应用：kernel 配置、compiler 候选、served context/placement、draft 宽度、专家放置、cache 淘汰——全在机器/运行时层且有数值/合法性硬约束兜底。人工确认：下哪个模型/quant/drafter。缺失中间层：自动应用后无效果验证报告给用户（如 tuning 实际提速多少不进产品 UI，A21 仅 bench）、无用户级开关/回滚（fresh 重搜是 host 级 TuningSettings，非用户面）｜—｜自动层出错靠约束防（数值 profile、fit verdict），不靠事后检测回滚；tuning 选错最坏是慢不是错（error_rate 设计）｜1ca0ab58d｜高

**A24 未知处理总览（未知是否当成功）**｜自我优化｜已实现（总体克制）｜A01 分母规则、A03 below resolution、A06 unknown cost、A08 Report/ServeDefaults、A09 Unavailable、A10 速度 None、A11 complete 标志、A20 skipped≠pass｜正面：测量/评估/推荐全链显式建模 Pending/Unavailable/below-resolution，速度未知时 recommended_version 回落 Q4_K-class+最大（candidates.rs:6768 注释明示）、chooseRung 只选 measured rung。例外两处：①A11 freeBytes 未知→roomOnDisk=true 乐观；②M1-06 C10 Unassessed 放行全上下文加载、评估失败放行——可用性取舍，未知当可加载｜candidate_tests:6338 QA 首目录未测场景（未执行）｜例外均有注释/测试明示为取舍，非静默冒充；但②与 A13 自动定档叠加时，未评估模型 context 无 fit 保证｜1ca0ab58d｜高

**A25 优化验证（建议/自动变更如何证明有效）**｜自我优化｜部分实现｜A06 confirmation+coverage+数值 profile、A07 confirmation.rs/statistics.rs、A03 AB 噪声判定、A15 shadow Δ、A02 oracle bar/model 对照、fixtures 质量打分（M1-06 C16：仅 retrieve/tools 真打分）｜自动层：变更前验证（候选实测+数值资格+统计确认）强；开发层：AB/step 对照可证伪。缺：变更后持续验证（tuning 结果上线后无运行时速度对账、推荐 quant 实际速度 vs 估算无对账 A19、调度策略无 A/B 产品机制）｜相关测试均未执行（原因见各条）｜验证是一次性的（搜索时/手动 AB 时），环境漂移（驱动更新、热、共驻进程）后已存 tuning/估算不自动复验，靠 key 失效（device/toolchain 变）与 fresh 手动重搜｜1ca0ab58d｜高

**A26 用户面参数扫描/调优**（threads/batch/context 手动 sweep 找最优）｜自我优化｜未发现｜全仓 grep autotune/hyperparam/grid.search/parameter.sweep 于非文档源码命中全为内部机制（A06/A07/draft）或无关（sinkhorn 等）；serving/api 无 threads/batch 参数面（M1-07 B21 同类）｜—｜—｜用户无法表达时延/吞吐偏好（如交互优先 vs 批处理），系统也不提供 sweep 工具；唯一偏好输入是选模型本身与 --country 过滤｜1ca0ab58d｜中高

**A27 性能回归检测总览**｜自我优化｜部分实现｜A03+A04+A20+A21 vs A05｜有：手动 AB（噪声感知、退出码）、拓扑 gate、测试 stale ledger、bench tuning 健康告警。无：CI 触发、基线存储与趋势、阈值自动判定、PR 评论/阻断、产品遥测回归（无 metrics 面 M1-07 C01-C03）｜—｜回归发现依赖人记得跑 mrig 并读报告；两次 run 间结果靠人对照（results store 不做 diff 分析，A20）｜1ca0ab58d｜高

## 重点与缺口

1. **真闭环在下层、建议在上层、运维空白**：A06/A07/A14/A15 是少见的完整"测量→决策→自动应用→持久化"闭环且未知处理克制（A24）；但产品层推荐（A11）不回读真实使用历史（A19 只记不用），估算精度（A10）永不自我校正。
2. **无自动性能回归防线**（A05/A27）：AB 工具质量高（交替轮次+噪声判定）但全靠手动，CI 19 个 workflow 无一跑 bench/mrig；改慢了只能靠人发现。
3. **调度不自适应**（A17/A18）：decode_share 硬编码 0.5、warm 可饿死、无利用率/温度信号——运行时优化全在 kernel/draft/expert 层，请求层是固定规则。
4. **自动优化不可见**（A23）：tuning 提速多少、fallback 率如何只进 bench 报告（A21），产品 UI 无对应面，用户无法判断 60s 首载预算花得值不值，也无回滚开关。
5. 待 3090Ti 验证：A06 tuning 实际收益、A10 估算 vs 实测对照、A14/A15 物理效果——机制证据强、数值证据全缺（无 GPU）。

## 实测

- `PYTHONPATH=bench/src:fixtures/src python3 -c summarize([],...)`：正常返回空 rows/outcomes（report 汇总逻辑可直跑）；`tuning_health_alert` 传缺键 dict 得 KeyError: 'total_units'，证明真读 health 字段（非 stub）。合成记录数值验证沿 M1-06 smoke（accuracy=0.5、decode 50 tok/s），本轮不重复。
- grep 实测：CI workflows 性能关键词仅 performance.now() 一处；criterion/bencher/divan 零命中；bench+rig 测试函数共 386 个。
- 未执行：bench/rig Python 测试（无 uv/pydantic/pytest）、executor/generation/server Rust 测试（编译过重，沿 M1-03/06/07 记录）、recommendations TS 测试（未跑 bun test，避免全仓依赖安装）、一切 GPU 实测（无 GPU，待 3090Ti）。测试存在不冒充通过。


---

# M1-09 分片 B：受控进化能力审计

基线：云端 HEAD `1ca0ab58d`（本地 docs 提交 abc6c010b 不计源码证据）；只读审计，未改源码/分支/GitHub。证据标准承 M1-05/M1-08：源码/接口/测试存在 ≠ 端到端闭环，测试存在 ≠ 通过，未知 ≠ 成功。领域均为「受控进化」，证据 SHA 均为 `1ca0ab58d`，下表逐项标注可信度。

## 摘要

- 计数：26 项，**已实现 2、部分实现 17、未发现 7、待核实 0**（个别子项待核实在条目内标注）。
- 一句话：**没有 Agent 层受控进化闭环**——经验只记录不回读、长期记忆三处断裂、Skills 无生命周期、无候选方案管理、无评估门、无人工审批门；真正闭环的只有两条与「自我进化」无关的现行产品链：Magnitude 内置 skill 随连接同步覆盖、应用版本发布/更新（含签名、候选完整性、outcome 记账）。全仓唯一真进化搜索是 Seismic kernel feedback（候选进化+确认评估），但默认 Analytical、Engine 未启用，属 opt-in 库能力。
- 重点缺口：①人工门不存在且自动 policy 可被宿主开关整体关闭（B18/B19）；②回滚实现完整却被硬编码关掉且 noop 静默成功（B23）；③serve 空闲无人值守自动安装更新（B20），与桌面「用户点 Restart 才装」口径不一致；④进化追踪无账本，只有单条 outcome/manifest/traces 碎片（B25）。

## 能力记录

**B01 经验记录（ATIF 轨迹）**｜受控进化｜部分实现｜`packages/agent/src/workers/atif-writer.ts:AtifWriter`、`projections/atif/{projection,serialize,mapping}.ts`、`ambient/atif-ambient.ts:DEFAULT_ATIF_CONFIG`｜调用链：事件→AtifProjection→stepAdded 信号→AtifWriter 原子写（tmp+rename）ATIF v1.7 JSON；仅 `options.atifPath` 显式开启（coding-agent.ts:509/542），默认关；全仓无 `createCodingAgentSession` 宿主调用方（承 M1-05 A01），产品面不产生轨迹｜测试：`packages/agent/tests/atif-projection.vitest.ts` 存在，未执行（无 node_modules）｜约束：只写不读，无回读/学习消费方；LLM 错误无标准记录位（mapping.ts:336 注释）｜失败：写失败无重试/告警面（Effect.promise 抛出由 worker 框架处置，待核实）｜1ca0ab58d｜高

**B02 经验原始记录（会话事件/Chat 持久化）**｜受控进化｜部分实现｜`packages/storage/src/sessions/storage.ts:appendEventsWithCursor/readEvents`、`storage/src/chat/store.ts`、`packages/tracing/src/{types,trace-writer}.ts`、`agent/src/model/agent-model.ts:writeTrace`｜调用链：Agent 事件落 JSONL+投影快照（包内，宿主注入 persistence）；产品面 ACN Chat 走 SQLite 双轨（承 M1-05 C19）；模型调用写 trace（含 actor/scope/callType）｜测试：storage sessions/chat 测试存在，未执行｜约束：记录的是原始事件而非结构化经验（无 outcome 标签/成败归因/可检索索引）；双轨互不回读｜失败：事件文件 recoverableJsonLines 读时修复，损坏尾部静默截断（细节承 M1-05）｜1ca0ab58d｜高

**B03 会话内反思（Compaction reflection）**｜受控进化｜部分实现｜`packages/agent/src/compaction/{prompt,turn,context}.ts:COMPACTION_REFLECTION_PROMPT`、`window/projection.ts:1267`｜调用链：超窗→compaction 回合产出 summary+reflection+files→注入 `<compaction_summary>` 供本会话后续回合｜测试：无专项，未执行｜约束：反思只活在会话窗口内，不落长期记忆、不跨会话；质量无评估，模型自述即采纳｜失败：不调 compact 工具即 compaction 失败（prompt 明示），无降级反思｜1ca0ab58d｜高

**B04 Observer 反思/升级评估**｜受控进化｜部分实现（已禁用）｜`packages/agent/src/observer/{worker,prompt,schema,justifications,state}.ts:ObserverWorker/observeOnce`｜调用链：turn_outcome→observer 模型 pass/escalate（toolChoice required）→observer_outcome 事件；但 coding-agent.ts:179-181 注册被注释禁用，ObserverStateLive 仍装配｜测试：`packages/agent/tests/observer-scheduler.vitest.ts` 存在，未执行｜约束：只升级提醒、不产出改进候选、不写记忆；justification 为固定枚举模板，无自由反思落盘｜失败：评估失败/协议违规只记日志 return null、不发 outcome 事件——「没评估」与「评估通过」在事件面不可区分（未知被静默吞掉，非当成功但无痕）｜1ca0ab58d｜高

**B05 Autopilot/Advisor 自续跑**｜受控进化｜部分实现（已禁用）｜`packages/agent/src/workers/autopilot.ts`、`advisor/orchestrate.ts:parseAutopilotResponse`、`prompts/headless-section.txt`｜调用链：Autopilot 生成续跑消息（synthetic user_message）、Advisor 升级；coding-agent.ts:176-178 注册禁用；headless prompt 明示「proceed without waiting for approval」｜测试：相关测试存在，未执行｜约束：自续跑无总步数刹车、相同响应熔断 tracker 传 null（承 M1-05 A08）；启用即无人工门｜失败：`[AUTOPILOT_OFF]` 标记解析失败则继续续跑（源码路径）｜1ca0ab58d｜高

**B06 长期记忆文件与 diff 应用**｜受控进化｜部分实现（脚手架，生产零调用）｜`packages/agent/src/memory/memory-file.ts:ensureMemoryFile/readMemory/writeMemory/applyMemoryDiff/enforceLineBudget`、`packages/storage/src/memory/storage.ts:makeMemoryStorage`｜调用链：grep 实测四函数生产调用方为零（仅 memory-file.test 引用）；`.magnitude/memory.md` 两节（Codebase/Workflow）bullet 增删改、150 行预算淘汰最旧行｜测试：memory-file.test 4 例，未执行（缺 effect 包，见实测）｜约束：整文件覆盖无锁（storage write 直写）、无版本/来源/时间戳、无条目级身份；diff 目标未找到只给 warnings 数组，无消费方处理｜失败：warnings 被忽略时 diff 部分失效仍返回 changed 可能为 true——部分成功冒充整体（若将来接线须处理）｜1ca0ab58d｜高

**B07 记忆提取管线（transcript + job 队列）**｜受控进化｜部分实现（脚手架，三处断裂承 M1-05 C04/C05）｜`packages/agent/src/memory/transcript.ts:buildExtractionTranscript`、`packages/storage/src/types/session.ts:133 MemoryExtractionJobRecordSchema`、`storage/src/sessions/storage.ts:createMemoryExtractionJobRecord/writePendingMemoryJob/listPendingMemoryJobFiles/markPendingMemoryJobRunning/removePendingMemoryJob`｜调用链：grep 实测 job 五方法仅 contracts+storage 定义处出现，**无生产者、无消费者**；transcript 仅测试引用；job 状态只有 pending/running，无 done/failed 终局态｜测试：transcript.test 实测 3 过 1 失败（截断用例，见实测）；job 队列无覆盖｜约束：transcript 只含 user_message/assistant 文本/agent_created/unexpected_error，工具结果与成败不进提取面；35k 字符预算丢最旧｜失败：job 若被写下将永久 pending，无超时/重试上限/死信｜1ca0ab58d｜高

**B08 记忆提取模型调用（extract-memory-diff）**｜受控进化｜未发现｜全仓 grep：仅 `packages/tracing/src/types.ts:29` 枚举、`tracing/dashboard TurnDetail.svelte:95` 颜色、`agent/src/model/agent-model.ts:170` operationKind 映射三处标签，无任何发起该调用的代码｜调用链：无｜测试：无｜约束：标签预留但管线不存在，trace 里永远不会出现该 callType｜失败：—｜1ca0ab58d｜高

**B09 Memory Ledger（Agent 层记忆账本）**｜受控进化｜未发现｜全仓 grep `Memory Ledger|memoryLedger` 命中全在 inference 显存域（`inference/seismic/discovery/src/status.rs:6`、`inference/engine/executor/src/domain/fixtures.rs:859`、docs scheduling/models/tuning），是显存记账，与 Agent 经验/记忆无关；Agent 层无账本、无条目级增删审计、无来源追溯｜调用链：无｜测试：无｜约束：memory.md 即使将来接线也无账本可回滚/审计（见 B24）｜失败：—｜1ca0ab58d｜高

**B10 长期记忆注入与检索**｜受控进化｜未发现｜`packages/agent/src/util/collect-session-context.ts:collectSessionContext` 只读 AGENTS.md+skills 目录表，不读 memory.md；全仓无 embedding/语义检索（承 M1-05 C06/C15）；跨会话知识仅人维护的 AGENTS.md/Skills 只读消费｜调用链：无｜测试：无｜约束：经验记录（B01/B02）与未来行为之间无通路，闭环在此断开｜失败：—｜1ca0ab58d｜高

**B11 Skills 发现/加载/激活**｜受控进化｜部分实现（包内完整、无产品宿主）｜`packages/skills/src/runtime-loader.ts:loadSkills`（6 目录、后者覆盖同名）、`parser.ts:parseSkill`、`agent/src/tools/skill-tool.ts:skillTool`、`coding-agent.ts:521/556 loadRuntimeSkills`｜调用链：会话初始化扫盘→目录表进系统提示→模型调 skill 工具→四节全文注入上下文（纯提示注入、无代码执行/沙箱）；项目级 skill 自动进提示词、无信任分级（承 M1-05 B03，提示注入面）｜测试：parser.test 8 例未执行（缺 effect）；loader 与 skill 工具零测试｜约束：Skill schema 只有 name/description/thinking/sections/path，**无 version/hash/签名/来源字段**；同名覆盖静默（project 覆盖 global 无告警）；加载失败仅 console.warn 诊断后跳过，技能缺失不报错给用户｜失败：parse 失败的 skill 静默消失，模型只看到「not found+可用列表」｜1ca0ab58d｜高

**B12 Skills 通用生命周期（安装/更新/版本/信任校验/热重载）**｜受控进化｜未发现｜全仓 grep 无 skills 安装器/更新检查/版本比较/签名校验/热重载；`packages/skills` 仅 parser/loader/template（template 零引用，承 M1-05 B05）｜调用链：人手动放文件→下次会话 loadSkills 扫到即生效，无审批、无 diff、无回滚点｜测试：无｜约束：任何能写 6 目录之一的进程即可植入提示词级指令；更新即覆盖、无历史版本｜失败：—｜1ca0ab58d｜高

**B13 Magnitude 内置 Skill 安装/同步更新**｜受控进化｜已实现（现行产品面，唯一 skills 更新链）｜`packages/harness-connections/src/service.ts:45 bundledSkill/313-328 connect/388 sync/496-504 installSkill`、`magnitude-skill.md`、`paths.ts:112 skillFile`｜调用链：Web/CLI connect（installSkill 标志或 skillRequired）→ACN RPC→HarnessConnectionService→writeFileAtomic 覆盖写各 harness 的 `magnitude/SKILL.md`；sync 时对已装连接重写（随应用版本更新内容）；manifest 记 skillInstalled 布尔+updatedAt｜测试：service.test 约 69 例存在，未执行（无 node_modules）｜约束：无版本号/内容 hash 记录，无法判断装的是哪版、是否被用户改过；installSkill 不走 mutationLock（承 M1-05 B21）；disconnect 不删 skill 文件（残留旧版继续被 harness 加载）；覆盖写无备份、无回滚｜失败：写失败抛 HarnessConnectionError 使 connect/sync 失败（不静默）；但 syncStaleConnections 单个失败只 logWarning、其余成功即返回成功列表（service.ts:441-449，部分失败不冒充全失败亦不全报）｜1ca0ab58d｜高

**B14 Agent 候选方案管理（提案/变体/晋升）**｜受控进化｜未发现｜全仓 grep `proposal|candidate` 于 agent/skills/roles/storage：命中全为 task 图 candidateParentId、file-refs、structured-file 解析等无关项；无候选存储、无变体比较、无晋升/淘汰状态机、无 A/B/canary（canary 命中为 kernel 测试哨兵字节与版本号字符串）｜调用链：模型改动直接落工作区文件（fileWrite/fileEdit/shell），无「候选」中间态｜测试：无｜约束：改 prompt/roles/skills/memory 与改普通文件无区别，无专门通道｜失败：—｜1ca0ab58d｜高

**B15 Seismic Feedback 候选进化搜索**｜受控进化｜部分实现（库内完整、产品未启用）｜`inference/seismic/compiler/src/feedback/{controller,evolution,confirmation,preparation,options}.rs`（约 5.7k 行）、`inference/seismic/runtime/src/feedback.rs:Observer`、`api/src/lib.rs:2725 FeedbackPreparation`｜调用链：`PreparationOptions::feedback` 显式 opt-in→FeedbackPreparation::start→候选构造/进化算子（局部改/区域再生/重组/新鲜探索）→受控观测→筛选/确认/保留→selection policy，continue_for 可续跑、report 出 FeedbackReport；但 `PreparationOptions::default` 为 Analytical，grep 实测 inference/engine 与 service 无 Feedback 使用，产品推理准备不走此路｜测试：runtime feedback 多组测试文件（binding/cohort/failure/payload 等）存在，本轮未执行（Rust 全量编译成本，承 M1-02 口径）｜约束：搜索预算/归档上限（archive_points 1024/archive_candidates 4096/experiment_memory 256MiB 默认）；结果是 selection policy 非全局最优声明（docs 明示）｜失败：预算耗尽返回当前 portfolio+可续状态，不冒充完成；测量失败不作语义判定（docs feedback-evaluation.md）｜1ca0ab58d｜中高（未逐行审 controller 1901 行）

**B16 Agent 变更评估/验证门**｜受控进化｜未发现｜agent/skills/roles grep `benchmark|evaluation|score|quality`：仅 Observer evaluation（B04，已禁用）与角色描述文案；无回归测试门、无基准集、无「改动前后对比」、无数值正确性/质量阈值拦截；模型目录 assessment 是选模型评估（M1-06），不评估 Agent 自身变更｜调用链：无——工具执行成功即视为完成，链式续跑靠模型自判停（承 M1-05 A02/A08）｜测试：无｜约束：即使将来接通记忆/skills 更新，也无验证环节可挂｜失败：—｜1ca0ab58d｜高

**B17 Seismic 评估与确认（未知不当成功）**｜受控进化｜部分实现（同 B15 未启用，但机制为全仓标杆）｜`feedback/{confirmation,support,statistics,observation}.rs`、`inference/docs/seismic/compiler/feedback-evaluation.md`｜调用链：仅数值适用候选可实测；私有输入/状态重置/端点明确的受控观测→确认测量→保留；正确性诊断与解释器结果比对｜测试：controller_qualification.rs 及 runtime failure_tests 等存在，未执行｜约束：有限 workload 不证明全输入最优（docs 明示）；测量记录含候选/artifact/环境/重复策略身份｜失败：缺观测/不支持比较/检查预算耗尽**不能**成为成功比较；确定性违规是编译器缺陷、停路径报错而非当普通落选淘汰——未知与失败严格区分｜1ca0ab58d｜中高

**B18 自动 Policy 门（工具权限）**｜受控进化｜部分实现｜`packages/roles/src/policy.ts:evaluatePolicy/denyForbiddenCommands/denyMutatingGit/denyWritesOutside/denyMassDestructiveIn/allowAll`、`roles/leader.ts:17-23`（8 角色同构）、`agent/src/execution/harness-hooks.ts:buildStandardHooks`（turn-executor.ts:265 实际路径）、`harness/src/turn/dispatcher.ts:222-237`｜调用链：工具调用→beforeExecute 逐规则首个非 null 决定→Deny 则 GateRejected 整回合中止；规则链尾 allowAll 无条件放行，即门只拦黑名单（forbidden shell/变更 git/写出界/mass-destructive 受保护目录），其余全放行含写 cwd 内任意文件（含 .magnitude/skills、memory.md、roles 若在 cwd 内）｜测试：roles 包零测试文件；shell-classifier 测试未本轮执行｜约束：`disableShellSafeguards/disableCwdSafeguards` 由宿主 session options 传入（coding-agent.ts:455-456，默认 false），置 true 后四条 deny 规则全部弃权→allowAll 全放行，无二次确认；两条 policy 路径默认不一致：evaluatePolicy 全弃权默认 deny，但实际路径 buildStandardHooks 全弃权默认 Proceed（因 allowAll 恒在链尾暂不触发，属潜伏不一致）；ToolInterceptorTag/buildPolicyInterceptor 装配后无消费方（grep 实测仅定义+注入），为死路径｜失败：Deny 是硬失败（整回合 abort）而非询问用户；classifier 误判无申诉通道｜1ca0ab58d｜高

**B19 人工审批门（变更审批）**｜受控进化｜未发现｜`agent/src/events.ts:647-663 ToolApproved/ToolRejected` 仅事件类型定义+ATIF projection 消费（projection.ts:236），grep 实测无任何生产者发出 tool_approved/tool_rejected，Web/CLI/Desktop/ACN 无审批 UI/RPC；`permission-rejection.ts:26 UserRejection` 类型无构造调用；headless prompt 明示不等审批（B05）｜调用链：无——不存在「人批准后才生效」的变更通道，人工门既不存在、更谈不上不可绕过；唯一近似物是应用更新的 Restart 点击（B20）与发布 CI environment（B21）｜测试：atif-projection 测试含 tool_approved 夹具，未执行｜约束：Agent 改文件/装 skill（B13 为用户发起）/改配置均无逐项人工确认；connect harness 写用户配置靠用户点 Connect 一次授权整包动作｜失败：—｜1ca0ab58d｜高

**B20 应用更新审批与自动安装**｜受控进化｜部分实现（桌面人工、serve 无人值守，两口径并存）｜`packages/daemon-management/src/application-update/application-update.ts:makeApplicationUpdate/check/download/installVersion/setPinnedVersion`、`cli/src/server/serve-updates.ts:makeIdleInstallation/installWhenIdle`、`web/src/components/application-update.tsx`（承 M1-08 B24/C20）｜调用链：定时 check（update-schedule.ts 每小时+jitter）→autoDownload 开且未 pin 且未 held 时自动下载暂存→桌面等用户 Restart to Update 才装；**serve 则空闲点无人值守自动安装并重启**（canInstallUnattended：standalone 目录可写/Linux sudo 免密/mac app 目录可写），失败 held+backoff 防循环；pin 冻结版本、installVersion 指定版本（含降级，Linux 桌面降级须终端 sudo、Docker 拒绝原地）｜测试：application-update 22 测试文件 111 例存在，未执行｜约束：自动安装的授权来自 autoDownload 偏好+可写性而非逐次人工批准；held 版本手动 download 即解除 hold 且随后可无人值守重试（application-update.ts:202 注释）；loopback RPC 跨账户可触发更新类操作（承 M1-08 C11）｜失败：下载/暂存/安装失败分阶段呈现不冒充成功；check 失败记 Failed 状态；偏好读失败降级 Unavailable 且 autoEnabled 为 false（不自动下）｜1ca0ab58d｜高

**B21 发布（候选验收→签名→promote）**｜受控进化｜已实现（源码链完整；CI 人工门配置待核实）｜`packages/release/src/hosted-update/{release-candidate,publication,postgres-publication,manifest}.ts`、`scripts/publish-hosted.ts`、`.github/workflows/release.yml:publish`（environment: apple-release）｜调用链：release workflow build+clippy→assemble 候选→accept-release-candidate 验收→commit-point recheck→Apple receipts 校验→publish GitHub release→publish-hosted：acquireRelease 拉已发布字节（不重建）→hostedDesktopManifests 校验 sourceCommit 与五目标完整 artifact 图→私钥与内嵌公钥一致性校验→verifyGithubRelease→signUpdateManifest 签名→postgres promote（事务，版本单调校验，失败 ROLLBACK）｜测试：hosted-update 12 测试文件（publication/release-candidate/manifest 等）存在，未执行｜约束：候选不完整/commit 不符/签名钥不符即拒发；register-release.yml 可 workflow_dispatch 手动补登记（无 environment 门，靠仓库写权限+secrets）；apple-release environment 是否配 required reviewers 仓库内无法证明，标待核实子项｜失败：promote 冲突/数据库失败抛 ReleasePublicationFailed，不半发布（事务）｜1ca0ab58d｜中高

**B22 应用回滚/版本切换**｜受控进化｜部分实现（手动切换有、自动回滚无）｜`application-update.ts:previousVersion/installVersion`、`prepared-update-installation.ts:reconcilePreparedUpdate/recordStartupFailure`、`desktop-native/prepared-update.ts:previousVersion/outcome/hold`、`web/src/app.tsx:519-522`（承 M1-08 B24）｜调用链：更新 outcome 记账（applied/failed/deferred+reason）→previousVersion 呈现→用户在 About 选 Revert/指定版本→installVersion 下载暂存→重启安装（同 B20 通道）；新版启动失败 recordStartupFailure 记 failed/startup 并 hold 该版、serve 等更新版下载后顶替（serve-updates.ts:startupFailed），**不自动装回 previousVersion**｜测试：prepared-update-installation.test 等存在，未执行｜约束：只记最近一次 outcome（单条记录覆盖，无版本历史账本）；Linux 桌面降级走终端、Docker 靠换镜像；previousVersion 读失败 orElseSucceed none（回滚入口静默消失）｜失败：reconcile 时 outcome 记录失败 Effect.ignore 吞掉（prepared-update-installation.ts:53），可能丢记账但不误报 applied；Attempted 未完成明确记 failed/incomplete，不当成功｜1ca0ab58d｜高

**B23 代码变更回滚（Shadow VCS checkpoint）**｜受控进化｜部分实现（实现完整但被硬编码关闭）｜`packages/vcs/src/{layer,tools,service,noop}.ts:checkpointRollbackTool/checkpointChangesTool/makeNoOpVcsLayer`、`agent/src/coding-agent.ts:458 vcsAvailable:false`、`execution-manager.ts:269`、`turn-executor.ts:233-248`｜调用链：设计为每回合 turn-start checkpoint→checkpoint_rollback 按时间戳+glob 恢复（先 diff 后 restore）；但 initialize 硬编码 vcsAvailable false（无 options 入口）→execution-manager 恒走 makeNoOpVcsLayer→toolkits 不挂 checkpoint 工具（toolkits.ts:200）、系统提示不含 checkpoint 节，turn-executor 仍每回合调 vcs.record（noop 哨兵）｜测试：vcs 13 测试文件存在，未执行（缺 effect）｜约束：即使启用也不跟踪 scratchpad；glob 必填防误滚；与用户 git 隔离的影子仓｜失败：**noop 全部操作静默成功**（record/restore/undo 返回哨兵、isClean 恒 true，noop.ts 注释明示）——未知/未执行当成功的最典型样本；turn-start checkpoint 真失败亦 catchAllCause 吞掉继续回合（turn-executor.ts:241-248），无回滚点不告知模型/用户｜1ca0ab58d｜高

**B24 配置/Skill/Memory 回滚**｜受控进化｜部分实现（harness 配置有、skill/memory 无）｜`packages/harness-connections/src/{service,transaction}.ts:connectionTransaction/restore/disconnect`｜调用链：connect 捕获原配置 restore 快照存 manifest→disconnect 按 restore 还原模型选择；事务补偿：变更前登记 undo、失败逆序补偿、补偿失败抛 ConnectionRecoveryFailed 并列明（transaction.ts）；但 Magnitude skill 文件 disconnect 不删（B13）、memory.md 无版本无备份（B06）、AGENTS.md/skills 文件无回滚｜测试：transaction.test/service.test 存在，未执行｜约束：restore 只存模型选择等结构化字段，非整文件快照（Cline 覆盖不可恢复，承 M1-05 风险点）；manifest 损坏 list 直接报错要求人工恢复文件｜失败：补偿不完全明确报错不冒充已恢复；已 commit 后失败不补偿（transaction.ts committed 分支）｜1ca0ab58d｜高

**B25 进化过程追踪/审计**｜受控进化｜部分实现（碎片记录、无统一账本）｜`packages/tracing/src/*`、`agent ATIF`（B01）、`harness-connections manifest`（updatedAt/skillInstalled/restore）、`prepared-update outcome/hold`（B22）、`seismic FeedbackReport`（B15）｜调用链：各子系统各自记最近状态：trace 写模型调用、manifest 记连接现状、outcome 记最近一次更新结果、FeedbackReport 记单次搜索统计；无跨子系统事件账本、无「谁/何时/依据什么改了什么」记录、无变更历史查询面（Web/CLI 无进化/审计页）｜测试：相邻测试存在，未执行｜约束：manifest/outcome 均为覆盖写现状而非 append-only 历史；skill 内容变更、memory 变更、policy 开关变更均无记录｜失败：记录写失败多为 ignore/log（B22/B04），审计缺口本身无告警｜1ca0ab58d｜高

**B26 未知结果处置（总评）**｜受控进化｜部分实现（强弱分化明显）｜强：Seismic 确认（B17 未知≠成功）、应用更新 outcome（Attempted→failed/incomplete、verify 后才 recordAttempt、fsync 不确定即不调安装器，prepared-update-installation.ts:90-98）、发布候选完整性（B21）、harness 事务补偿（B24）；弱：Shadow VCS noop 静默成功+checkpoint 失败吞掉（B23）、Observer 失败无事件（B04）、skills 加载失败静默跳过（B11）、memory diff warnings 无消费方（B06）、syncStale 部分失败只记日志（B13）、previousVersion/outcome 读失败降级 none/ignore（B22）｜调用链：见各条｜测试：见各条，均未执行除 B07｜约束：强项集中在「应用分发」与「kernel 搜索」两个成熟子系统，Agent 进化相关面恰是弱项集中区｜失败：弱项共同模式是降级为「无事发生」而非显式 Unknown 状态，事后不可审计｜1ca0ab58d｜高

## 实测

- 调用方 grep 实测（生产代码，排除测试）：`ensureMemoryFile/readMemory/writeMemory/applyMemoryDiff/buildExtractionTranscript` 生产调用方 0；storage job 五方法仅定义处；`createCodingAgentSession` 仅定义+导出；`tool_approved` 仅事件定义+ATIF 消费+测试夹具；`self-optim|self-improv|human gate|human-in-the-loop` 全仓 0 命中；`Memory Ledger` 命中全在 inference 显存域。
- `bun test packages/agent/src/memory/__tests__/transcript.test.ts` 实跑：**3 过 1 失败**（截断用例期望丢最旧、实现保留全部，与 M1-05 一致，脚手架腐烂）；同批 memory-file.test、skills parser.test 因无 node_modules 缺 `effect` 包环境失败（0 用例执行，属环境缺失非用例失败）。只读审计未装依赖，其余测试（application-update 111 例、harness-connections 约 115 例、hosted-update/vcs/seismic feedback 等）全部未执行，不记通过。
- 存在量：feedback 编译器约 5.7k 行；application-update 22 测试文件；release hosted-update 12 测试文件；vcs 13 测试文件；roles 0 测试文件。

## 缺口与建议（供排期，非本轮执行）

1. 若要做受控进化，先补三件套再谈自动：候选中间态（B14）+ 评估门（B16，可借 B17 的未知处置纪律）+ 人工审批通道（B19，事件类型已有、缺生产者与 UI）；在此之前任何「自动改 skills/memory/prompt」都无门可守。
2. 长期记忆三断裂（B06-B10）与 Shadow VCS 硬关（B23）二选一处理：接线并补账本/回滚，或删除脚手架止腐烂；noop 静默成功至少应改为显式 Unavailable。
3. serve 无人值守自动安装（B20）与桌面人工 Restart 口径统一说明；held 解除规则（手动 download 即放行无人值守重试）应在 UI 明示。
4. 内置 skill 同步（B13）补版本/hash 记录与 disconnect 清理，否则旧 skill 残留无从审计。


---

# M1-09 分片 C：声称核查与测试面（只读审计）

- 范围：`~/workspace/magnitude-next`，只读，未改源码、未切分支、未推 GitHub。
- 基线：任务给定云端 HEAD `1ca0ab58d`（已复核）；本地 HEAD 为其上一个 docs 提交 `abc6c010b docs(audit): M1-01 to M1-05...`，生产源码与基线一致口径下审计。下文 `reports/capability-audit/` 为本审计自身产物，不计入产品声称。
- 方法：`grep -rniE` 扫全仓 `*.md/*.mdx`（README、docs/、inference/docs/、packages/*/docs、hardware README）与源码注释关键词 `self-optim*/self-improv*/self-learn*/self-evolv*/auto-tun*/自动调优/自我优化/自我进化/evolution/adapt*/learn*/optim*/tuning/feedback/telemetry`，逐条回源码找实现与调用方。存在≠通过，未执行写未执行。

## 1. 声称核查表

### 1.1 总判断

- **用户面文档（README/docs）没有任何「自我优化/自我进化/自学习」声称**：`self-optim*|self-improv*|self-learn*|self-evolv*|auto-tun*|自动调优|自我优化|自我进化` 全仓 md/mdx 零命中（排除审计报告）；`adapt*|learn*` 在 README+docs/ 亦零命中。声称只到「自动调优 kernel / 预测预取 / 自动配置」这一层，且大体有实现——**文档没有超前到进化/学习**。
- 真正的「进化」只出现在开发侧：Seismic compiler feedback 搜索（生产库代码、但引擎服务路径未调用）与 `seismic/hardware/feedback-tuning` 独立原型（文档明说不改生产、非生产证据）。Agent 侧 Observer/Autopilot 被禁用（与 M1-05 一致）。

### 1.2 逐条对照

| # | 声称（出处） | 源码对照 | 判定 |
|---|---|---|---|
| C1 | "Tuned to your chip: compiles and optimizes kernels per model on your exact hardware"（README:46、docs/introduction.mdx:23、docs/faq.mdx:8） | Native tuner 真实现：`inference/docs/tuning.md`（370 行）定义目标函数（加权 `time/time_at_defaults`、数值资格硬约束）；`seismic/runtime/src/native/tune.rs` 12,918 行；`engine/executor/src/native/tuning/` 21 文件；结果落 kernel cache 复用（见 §4）。限定：是「首次加载 allowance 内搜最快已证合法配置」，非持续在线优化；无 cache 目录则不保留结果（kernel_cache.rs 头注） | 已实现（有边界） |
| C2 | "tunes kernels automatically on your actual chip when you download a model"（README:69、faq:16） | `service/server/src/residency/optimization.rs`（842 行）Post-install tuning：catalog 下载后 worker 跑 Prepare 填 kernel cache；`controller.rs:483 optimization::optimize(...)` 真接线。限定：只对 catalog 下载；独占设备、有人占则 Waiting、任何 load 可抢占、中途单位只有 provisional 记录不作选择；acn-protocol 注明 "it ends Installed however it ends"（model-state.ts:719）——调优失败不阻断安装。本地/自定义 GGUF 靠首次 load 搜（execution.rs:2285） | 已实现（范围窄于字面） |
| C3 | "configures itself for your machine, no flags or manual tuning"（README:47、introduction:24） | 自动面真实存在：assessment/profile/推荐（`engine/executor/src/assessment/` 23 文件、service 推荐阶梯）、drafter/context 自动选择（config 不写即 Auto）。但 flags/config 大量存在且可改（CLI 参数、config.json、SetModelDrafter/SetModelContext），「no flags」是营销简化 | 部分（营销口径） |
| C4 | "pairs each model with its best speculative decoding drafter"（README:69、faq:16） | 有 recommended drafter 机制：`service/models/src/custom_models.rs:86 recommended_drafter()` 取自动候选第一位；候选来自 curated drafter / 模型自带 / 引擎 bind+admit 判定 + 本机 fit 评估。未发现「在本机实测多个 drafter 选最快」的搜索——"best" 是策展+准入排序，不是实测最优证明 | 部分（best 未实测） |
| C5 | "predicts and prefetches streamed experts off RAM and SSD ahead of time" / "On every token, predicts and prefetches upcoming experts"（README:65,69、faq:12,16） | 真实现且深：`experts/interest.rs`（4,903 行，unigram/bigram 路由历史预测、confidence 校准、layer+1 预测）、`experts/watcher/prefetch.rs`、cost-model prefetch budget。这是运行时在线预测（内存态学习），非跨会话学习 | 已实现 |
| C6 | "profiles your machine and recommends the best models before you download"（README:73） | assessment + 推荐阶梯 + candidate inspection recommend（contracts/inventory.rs:437,505）真接线（M1-06 已审目录面）。"best" 同 C4，为评估模型结论非实测 | 已实现（best 为估算） |
| C7 | "dynamically shrinks KV memory when sessions go idle" / "flexing KV memory"（README:48,85、faq:20、introduction:25） | 找到 idle checkpoint 释放 KV slabs 的测试（worker/execution.rs:3171,3198）、KV 驱动 bank shrink（draft_control）；未逐行核「idle 时动态收缩」的完整触发链 | 部分（证据间接，待核实细节） |
| C8 | "We write optimized kernels for each of the most popular open-weight families"（README:77、faq:32） | families/kernels 目录与手写 native 声明存在（M1-01/02 已审）；属人工优化声称，非自动 | 已实现（人工） |
| C9 | "Free, private…nothing leaves your machine"（README:50,87、introduction:27） | 服务 telemetry 默认关、env opt-in（见 §4.3）；worker 不导出 telemetry（server/main.rs:130）。但 engine CLI 默认 OTLP endpoint 指向本机 127.0.0.1:27686（telemetry.rs:46）——不出机器，但「默认尝试连本机 collector」与字面有差。HF 下载/更新检查本就联网，声称语境是 prompts/files/models | 基本成立（有注脚） |
| C10 | Feedback evaluation / Evolution 搜索（inference/docs/seismic/compiler/feedback-evaluation.md:54 "Evolution is a search strategy…"） | 库层真实现：`seismic/compiler/src/feedback/` 13 文件 5,718 行（controller 1,901、evolution 318：Mutate/Compound/Crossover/Fresh 算子、confirmation、statistics）；runtime 有 `feedback.rs`+9 个测试文件；api 导出 FeedbackOptions/start_feedback 生成。**但 engine/service/evaluation 对 `start_feedback|FeedbackOptions|FeedbackPreparation|feedback_report` 零命中**——服务路径用的是 native tuning，不是这套进化搜索。文档以现在时描述、无「未接服务路径」标注 | 库已实现、产品未接线（文档超前于产品） |
| C11 | feedback-tuning 原型进化（seismic/hardware/feedback-tuning/README.md:19 "small evolving population, legal mutation, donor crossover"） | `tune.py` 264 行 + Metal worker；README 明说 "Standalone…prototype…does not change Seismic's production estimator…not evidence that Seismic can construct…No Qwen run, Seismic integration…implemented here"（QWEN.md 为后续实验记录）。文档诚实、自我限定 | 原型（文档不超前） |
| C12 | feedback-controller 资格夹具（hardware/feedback-controller/README.md） | 明说 synthetic algorithm qualification、fake compiler、"do not establish superiority"；对应 `controller_qualification.rs` 522 行，3 测试 2 ignored | 夹具（文档不超前） |
| C13 | Agent 自我改进/学习（无用户面声称；packages/agent/docs 仅 "evolves/evolvable" 指状态归约与架构可演进） | Observer/Autopilot 注册被注释禁用（coding-agent.ts:57-61,176-179 "TEMPORARILY DISABLED…for future re-enable"）；skill/memory 进化 grep 零命中 | 未发现（且无声称） |
| C14 | 运行时 adapt/learn 注释声称面 | 真实在线自适应存在但均为会话内控制：DraftPolicy::Adaptive / DraftWidths::Adaptive（draft 宽度自适应，draft_control/tests 63 测试）、adaptive spin/wait（reactor.rs:167-217，按实测 t_layer_compute 缩放）、learned prices/shadow depth（serving_heap、horizon.rs:32，regime 变更即失效）、interest 校准。无跨会话持久学习（见 §4.4） | 已实现（会话内） |

### 1.3 文档超前清单（汇总）

1. **C10 是唯一实质超前**：feedback-evaluation.md 以产品现在时写进化搜索，但引擎服务路径零调用；它目前是 Seismic 库能力 + 资格夹具，不是 Magnitude 服务在用的优化器。服务在用的是 native tuning（C1/C2）。
2. C4/C6 的 "best"：策展/估算排序冒充实测最优，字面超前、机制存在。
3. C3 "no flags"：营销简化。
4. 其余声称（调优、预取、推荐、隐私）与源码大体对得上；进化/学习类声称在用户面不存在，原型文档自我限定写得清楚——这点是加分项。

## 2. CI workflow 覆盖面

19 个 workflow（.github/workflows/）。与优化/进化/性能直接相关结论：

| 面 | 事实 |
|---|---|
| Rust 生产测试 | **只有** `phase-a2-production.yml`（36 行）：push/PR 限三个分支（production/phase-a2-dual-guard、audit/phase-a2-1-panic-matrix-daa0be、fix/p3-reactor-teardown-lifecycle；**不含 main**），只跑 `cargo check/test -p seismic-cuda -p seismic-runtime --locked`。即任务问的「只跑 seismic-cuda/runtime」属实，且分支面更窄 |
| 全 workspace 静态检查 | `release.yml:209` clippy `--workspace --all-targets`，但触发为 push main 的 launcher/package.json、release-plan.json 路径变更或手动 dispatch——是发布门禁，不是日常 PR 门禁 |
| TS 测试 | desktop-native（PR 路径限定 daemon/acn 等）、integrations（PR 路径限定 sdk/acn-protocol/version/release/utils/ai/icn-protocol/openapi-effect/roles）、hosted-update-acceptance（push app 分支路径限定）、release-checks（手动/PR，typecheck+少量 test）——均为路径限定的切片，无全仓 test |
| bench/性能回归 | **零**：全 workflow grep `bench|benchmark` 无命中；无性能基线、阈值、回归对比门禁（grep regression/baseline/threshold 仅包装基线与 issue-triage 分类阈值）。evaluation/bench、rig、gates.json 均不在 CI |
| tuning/feedback 测试 | 不在 CI：native tuning 测试属 magnitude-engine/executor，feedback 属 seismic-compiler/runtime——runtime 部分随 phase-a2 的 seismic-runtime 间接覆盖（限三分支），compiler feedback、engine tuning、service optimization 均无 CI 覆盖 |
| 其余 | 多为 release/签名/更新验收/docker/changesets/issue-triage，手动或 workflow_call 为主 |

结论：CI 是「发布与验收流水线 + 一个窄分支 Rust 切片」，不是覆盖优化/进化/性能的回归网。调优质量退化、feedback 搜索退化、bench 分数退化都不会被 CI 拦住。

## 3. 测试存在量与实测

### 3.1 grep 存在量（文件数，含源码+测试命名文件；存在≠通过）

扫 `inference/ packages/ cli/ web/ desktop/` 的 rs/ts/tsx/py（排除 target/node_modules）：

| 关键词 | 命中文件 | 其中测试命名文件* |
|---|---|---|
| tuning/autotune | 174 | 43 |
| feedback/evolution | 100 | 31 |
| optimize/optimization | 106 | 17 |
| adapt/adaptive | 184 | 62 |
| learn/learned | 92 | 16 |
| bench/benchmark | 100 | 57 |
| telemetry | 58 | 9 |
| prefetch/predict | 204 | 58 |

*测试命名含 test/spec/bench 子串，为粗口径（含 attestation 类误报），只作量级参考；下表为逐文件精确计数。

### 3.2 关键文件精确计数（#[test] 数）

| 文件 | 行数 | #[test] | ignored | 备注 |
|---|---|---|---|---|
| engine/tests/native_tuning.rs | 220 | 3 | **3（全 ignored）** | 需 pinned 4B/35B GGUF + Metal/CUDA，手动 `--ignored` 跑 |
| executor/native/tuning/tests.rs | 5,623 | 52 | 1 | 调优逻辑主体测试 |
| seismic/runtime/native/tune.rs | 12,918 | 48 | 1 | 含内嵌测试 |
| service/residency/optimization.rs | 842 | 1+4 tokio | 0 | 等设备/抢占类 |
| seismic/compiler/feedback/controller.rs | 1,901 | 6 | 0 | |
| seismic/compiler/feedback/evolution.rs | 318 | 3 | 0 | |
| seismic/compiler/feedback/controller_qualification.rs | 522 | 3 | 2 | 资格夹具，手动 ignored 跑 |
| seismic/runtime/feedback/*_tests.rs（9 文件） | — | 44 合计 | — | binding 8/cohort 4/evaluator 2/failure 8/literal 2/natural 2/packed 2/payload 12/reduction 4 |
| generation/draft_control/tests.rs | 4,562 | 63 | 0 | adaptive draft |
| experts/interest.rs（内嵌） | 4,903 | 42 | 0 | 预测/校准 |
| evaluation/bench/tests/test_*.py（8 文件） | — | 77 个 def test_ | — | adapters 17/ollama 16/runner 12/cli 8/client 8/attribution 6/plan 5/record 5 |
| evaluation/rig/tests/*.py（21 文件） | — | 308 个 def test_ | — | 含 test_gate/test_merge_gate/test_ledger 等开发侧门禁 |

### 3.3 本轮实测（轻量）

- 环境无 pytest（`ModuleNotFoundError: No module named 'pytest'`），bench/rig 的 385 个 Python 测试**未执行**（不装依赖、不改环境）。
- 直跑 smoke（PYTHONPATH 指向 bench/src+fixtures/src）：`magnitude_bench.report` 导入成功；`summarize([],...)` 返回结构正确（format/id/status/rows/comparison/cache_policy）；`tuning_health` 对最小 trace 返回 None（无 load 时的规格行为）；`tuning_health_alert` 存在——即 bench 侧有调优健康度报告（fallback 率、default-vs-best gap 告警，report.py:227-359），但只在手动 bench 时产出。
- `py_compile` 通过：feedback-tuning/tune.py、bench/report.py；`tune.py --help` 正常（--algorithm evolution/random/exhaustive）；实际进化运行需 Metal worker（macOS），本机 Linux 无 GPU，**未执行**。
- Rust 测试本轮未跑（tuning/feedback 编译量大且 CI 外；native_tuning 全 ignored 需真权重+GPU）。存在量如上，通过状态以既往轮次/CI 记录为准，本分片不冒充。

## 4. 历史数据存储面

### 4.1 调优/测量历史（核心）

- 位置：`<dataDir>/cache/kernels`（ACN 传 `--cache-dir <dataDir>/cache/kernels`；无 cache 目录则调优结果不保留）。布局（kernel_cache.rs 头注）：`tuning/<key>.json`（每 unit 选择）、`evidence/<key>.<digest>.json`（该选择依据的全部候选与测量，单 unit 可达 MB 级）、`prepared/<key>.json`、`records/<digest>.json`（测量记录）、`measurement-attempts/`（挂驱动的点尝试记录）、`measurement-requests/`、`machine-figures/`（本机通用 figures，如 page-release rate、volume write rate，按机器身份 key、测一次）。
- 保留策略：DirectoryStore 容量上限默认 `DEFAULT_CAPACITY = 1<<30`（1 GiB，seismic/runtime/artifacts/directory.rs:50）；tuning+evidence 作为一个 entry 整体淘汰（choice 先删、evidence 随删、孤儿 evidence 下一轮 opening 清）。**但 records/measurement-attempts/measurement-requests/machine-figures 四目录在 KEPT 名单、eviction 永不删**——靠 key 匹配失效（硬件/driver/kernel 源/配置变了重测；Unobtainable 记录按 executor_build 作用域、升级自动重试），无容量上限、无 TTL：长期看是无界增长面（与 M1-06 磁盘无界结论同族）。
- 完整性：choice 命名 evidence 内容摘要、写序 evidence→choice→删旧、store lock 排序；evidence 缺失/不可读是报错而非 miss——这块做得严谨。

### 4.2 使用历史

- `<storage.root>/serving-usage.sqlite`（packages/acn/src/serving-usage.ts:53，WAL+FULL 同步）：每请求一行（model、completed_at、input/cached/output tokens、generation_ms、first_token_ms、complete），支撑用量统计与速度/TTFT 聚合、53 周活动图。**无 DELETE/prune/retention**（grep 零命中）：无限保留、无上限、无导出/清理入口（本分片范围内未发现）。

### 4.3 Telemetry/日志

- 服务（magnitude-icn）：OTLP traces+logs，**默认关**，仅 `MAGNITUDE_OTEL=1`（默认本机 Motel 127.0.0.1:27686）或 `MAGNITUDE_OTEL_ENDPOINT`/`OTEL_EXPORTER_OTLP_*` env 设置时导出，1 秒 batch，有 RedactingHttpClient（service/server/src/telemetry.rs）。保留策略在 collector 侧，产品内无落盘历史。
- Engine CLI：默认 endpoint 本机 127.0.0.1:27686（可 `--telemetry URL` 改），SimpleSpanProcessor、导出失败忽略；服务 worker 明确不导出 telemetry。
- 日志：`<dataDir>/logs/inference.log`（acn icn/layer.ts:215）；未发现轮转/上限逻辑（grep rotat* 零命中，待核实是否由宿主处理）。
- 运行时专家 telemetry（watcher/telemetry.rs 5,168 行）：内存态成本账（engagement、landed/staged hit、exposed 等），不落盘、进程结束即失。

### 4.4 学习类历史

- 在线学习全部内存态：interest 预测校准、TokenRoutes 路由历史（有界，max_history_tokens 内 unigram/bigram 分配）、learned prices（regime 失效）、draft 自适应——**无一跨会话持久化**。跨会话保留的只有调优选择+证据、测量记录、machine figures、使用统计四类「测量/用量历史」，没有「经验/偏好学习历史」。
- 开发侧：bench 运行目录（results.jsonl/requests.jsonl/tuning.jsonl/footprints/allocations 等，--output 指定、手动保留）、rig ledger/store/gates.json、hardware/results/（README 明说 do not stage）——均为开发工件，无自动保留策略、也不进产品。

## 5. 分片结论

1. 声称面干净：用户面只声称自动调优/预取/自动配置且大体属实；进化只在库层（未接服务）与原型（自带免责），唯一文档超前是 feedback-evaluation.md 的现在时 + "best" 字面。
2. CI 面薄弱：Rust 只跑 seismic-cuda/runtime 且限三分支（无 main），bench/性能/调优/feedback 无任何回归门禁。
3. 测试存在量厚（tuning 100+、feedback 44+、bench/rig Python 385），但关键真机调优测试全 ignored、Python 测试本轮因无 pytest 未执行、CI 不跑——「有测试」与「被持续验证」之间缺一环。
4. 历史数据：调优证据链严谨且有 1 GiB 淘汰，但测量记录四目录与 serving-usage.sqlite 无上限无 TTL；telemetry 默认关、本机导出，隐私声称基本成立；学习不跨会话。


---

## 限制、未解决问题与建议

- 限制：无 GPU，tuning 收益/估算精度/进化实跑待 3090Ti；Python/TS/Rust 多数测试未执行（无依赖/编译过重），存在量≠通过；apple-release environment 是否配 required reviewers 仓库内不可证，标待核实。
- 未解决问题：feedback 进化是否计划接产品；serving-usage 是否回填校正；Shadow VCS 关闭是取舍还是未完成；serve 无人值守自动更新的回滚策略。
- 建议（不擅自改路线）：①CI 加手动/定时 bench 回归门禁（AB 工具已就绪）；②tuning 收益与 fallback 给产品面可见性与回滚；③Agent 进化若要做，先补人工审批门与经验回读，再谈自动应用；④历史数据两处无界增长（tuning records 四目录、serving-usage.sqlite）加保留策略。

## 进度账本

- M1-01~M1-09 九轮审计全部完成，累计 660 条（按修正口径：已实现 407 / 部分 170 / 未发现 77 / 待核实 6）。
- 下一轮唯一接续任务：汇总四份长期文件 `MAGNITUDE-ARCHITECTURE-BASELINE.md`、`MAGNITUDE-CAPABILITY-LEDGER.md`、`MAGNITUDE-GAP-REGISTER.md`、`MAGNITUDE-TARGET-CAPABILITIES.md`（现有能力与未来目标分开），加九轮总账；志鹏决定汇总一起做、打包一次推仓库。


## 统计勘误（2026-12-15）

逐条统计本文件 53 条能力记录：A 分片 27 条为 16 已实现、7 部分实现、4 未发现；B 分片 26 条为 2 已实现、17 部分实现、7 未发现。故本轮应为 **18 已实现、24 部分实现、11 未发现、0 待核实**，原摘要将已实现少计 2 条、未发现多计 2 条。A07 与 B15 的统计范围不同：前者是 compiler 内进化搜索实现，后者是产品路径未启用，保留各自限定状态，不做语义去重。累计勘误见 `M1-COUNT-RECONCILIATION.md`。
