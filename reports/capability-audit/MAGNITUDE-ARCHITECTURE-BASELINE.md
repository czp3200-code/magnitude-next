# Magnitude 架构基线（M1-01 至 M1-09 汇总）

> 来源：`magnitude-audit/` 九轮只读审计记录（M1-01 至 M1-09）。本文只引用记录已有证据；跨轮归纳标。不新增无证据结论。
> 基线：仓库 `czp3200-code/magnitude-next`，分支 `fix/p3-reactor-teardown-lifecycle`。M1-01/M1-02 审于 `9113db686`；M1-03 至 M1-09 审于 `1ca0ab58d`（replay quarantine 修复后，CI success）。main `9f213694`。本地 docs 提交 `abc6c010b` 为审计文档，不计源码证据。九轮非同一快照：M1-02 记的 `DirectBatch::replay` 缺口已在 `1ca0ab58d` 修复，peer graph 与 wait_word 相邻风险仍记账。
> 证据标准：源码存在 ≠ 功能完整；测试存在 ≠ 通过；接口存在 ≠ 端到端可用；文档声称 ≠ 实现。审计机无 GPU，物理 CUDA 路径全未验证，待 3090Ti。

## 1. 子系统总览

| 子系统 | 位置/形态 | 审计轮次 | 一句话现状（记录口径） |
|---|---|---|---|
| Inference Engine | `inference/engine/`，主 crate `magnitude-engine` + 子 crate 群 | M1-01 | GGUF 全链路、调度、取消、状态真实实现；仅 GGUF、无请求超时、状态不落盘 |
| Seismic | `inference/seismic/`，约 51 万行 Rust | M1-02、M1-07 | 自研语言+编译器+运行时+四后端（CUDA/CPU/Metal/Vulkan），非薄封装；故障 fail-closed、无进程内恢复 |
| Service/API（ICN 侧） | `inference/service/` 8 crate，server 为组装根 | M1-03、M1-06 | 42 路由、三协议真实实现；全链无超时、鉴权全有全无、零背压 |
| Daemon/Worker/Residency | `packages/daemon-management`、`packages/launcher`、ICN server、engine worker | M1-04 | 三层所有权链+退休证明扎实；无心跳探活、排空名存实亡、单例驻留 |
| Agent/Skills/Memory | `packages/agent`（约 37k 行 TS）、`packages/skills`、`packages/harness*` | M1-05、M1-09 | 包内完整但端到端未接线；长期记忆三处断裂；外部 harness 连接真接线 |
| 模型目录/下载/Evaluation | `inference/service/models`（46,066 行）、`inference/evaluation/`（约 6 万行，开发侧） | M1-06、M1-09 | 目录 lock 不可变、下载校验扎实；磁盘无界增长、质量闭环缺失 |
| 硬件/资源/可观测 | `seismic/discovery`、`seismic/topology`、planning、memory ledger | M1-07 | 记账与预算扎实；聚合指标面整体缺席、产品无温度/功耗监控 |
| CLI/Web/Desktop | Commander CLI、React Web、Electron 43 Desktop | M1-08 | 客户端面真实、无 stub/mock；loopback 跨账户面为最大缺口 |
| 自我优化/受控进化 | evaluation、kernel tuning、seismic feedback、发布链 | M1-09 | 机器/内核层有真闭环；Agent 层无进化闭环、无人工审批门 |

注：ACN（`packages/acn/`）是产品面枢纽：监督 ICN、承载产品聊天引擎与外部 harness 连接 RPC、内嵌托管 Web 静态产物。ICN 为推理服务进程。Desktop 与 ICN 无直连，经 ACN 间接。

## 2. 模块边界与依赖

### 2.1 Engine（M1-01 §1、C14–C17）
- 子 crate 分工：artifacts、families、executor（327 文件/452,453 行，最大）、kernels 系列（240 文件/约 117,000 行）、generation、scheduler、state、serving、chat、templates、grammar、batching、cost-model、cli/source-identity。
- Engine 直接依赖 `seismic`、`seismic-collectives`、`seismic-io`、`seismic-threads`。
- serving 以 `ServedModels` trait 为协议 handler 唯一入口且无 Seismic 依赖；server 是 Service 侧唯一直接消费者；api 只依赖 serving，contracts 为纯 DTO；api/contracts 直连 Engine 未发现。
- 唯一依赖方向倒置：engine/serving 与 magnitude-engine 反向依赖挂在 service 名下的 service-utils（M1-03 C§1）。

### 2.2 Seismic（M1-02 §1、E01/E11/E12）
- lang→ir→compiler；discovery 聚合后端 describe 与 OS 报告；runtime 依赖全部后端；api 门面重导出组合、无第二实现；collectives 直接依赖 CUDA 后端；threads/cpu-tiers/io 为叶子。
- api 自述 Engine 只应 import `seismic` 与 `seismic-build`，实际 Engine 还依赖 collectives/io/threads。
- worker/server 进程内直接链接 Seismic，非 IPC；账本 Entry/Store 由 Engine 实现并注入（账本归嵌入方，Seismic 不记账）。
- `seismic-threads` 是全进程线程/panic 政策唯一所有者，lint 强制。
- hardware 三 crate 非 workspace member、未接线；python 前端非 default-member、无生产调用方；cli/python/hardware 数字非生产 profile。
- 四后端均真实实现、无 stub，均不需外部 SDK/toolkit（动态加载 driver/loader）；CPU 后端能跑完整推理；Vulkan 只有 native 路线，Metal 无 graph replay/peer/collectives/MemoryGate 类机制。

### 2.3 Service/API（M1-03 C§1）
- 8 crate：service-api（管理路由/OpenAPI）、service-server（`magnitude-inference` bin，含 `inference-worker` 子命令；residency/assessment/hardware/store_runtime/worker_process/telemetry）、service-contracts（零 workspace 内依赖的线协议）、service-models（目录/下载/HF/库存）、catalog-tool、kernel-formation（非 default-member，发布流水线工具）、service-utils、engine/serving（协议唯一实现）。
- server 是唯一同时直连 engine+executor+seismic 的装配点，自身不注册路由；kernel-formation 反向依赖 server。

### 2.4 Daemon/Worker/Residency（M1-04）
- 三层所有权链：owner（desktop/headless，`packages/daemon-management`，flock 单实例）→ ACN 服务子进程（owned-child，fd3 JSON 行通道）→ ICN 推理子进程（stdin 父通道+进程组）→ inference-worker（ppid watchdog）。每层有父死自杀/组回收；launcher 只是转发 bundled CLI 的极薄层，不搜 PATH。
- Worker：一进程一任务（Load 服务一个模型 / Prepare 搜索后退出 / Measure 测量后退出）；同 exe 子命令 `inference-worker` spawn；Hello build 全等握手（版本+依赖闭包 digest+kernel bundle identity，无版本协商）；stdio u32-LE+postcard 帧（上限 1 GiB），stdout 专属协议、诊断走 stderr；credit 流控，请求退休（Retired）独立于 credit；session 三线程，session 是到 scheduler 的唯一 dispatcher。
- Residency：单例 actor（Vacant/Loading/Ready/Releasing），至多一个 instance；warm 优先排队、可抢占 load；replacement 先 drain lease；idle 3600s 释放；评估 verdict 等待 ≤600s 才 load。

### 2.5 Agent/Skills/Memory（M1-05）
- `packages/agent`：348 文件、约 37,073 行 TS，event-core 事件引擎（21 projection + 10 worker）。`packages/skills` 8 文件 408 行，仅被 agent 调用。`packages/harness` 内部回合运行时；`packages/harness-connections` 外部 harness 配置写入器（8 连接器，与内部 harness 互不调用）；`integrations/pi` 可选扩展，private 未发布。
- `inference/seismic/memory` 是显存管理，非 Agent 记忆；Agent 层无 Memory Ledger（该词只在 inference 显存域）。
- 关键边界事实：`createCodingAgentSession` 全仓零调用方；产品聊天走 ACN 另一套 `packages/acn/src/chat` 引擎；acn 仅引用 agent 的类型与模型槽配置助手。

### 2.6 目录/下载/Evaluation（M1-06）
- 目录数据 `models.json`+`models.lock.json`：实测 15 模型、46 variant、34 仓库、11 lab、9 family，lock 精确覆盖（脚本核对）。
- Evaluation 两层不联动：产品内 fit 是 header 算术（不跑推理）；开发侧 `inference/evaluation/` 五子包约 59,550 行真跑推理，不进产品决策。

### 2.7 硬件/资源（M1-07）
- 发现汇聚（`seismic/discovery`）+ host 平台层（三平台各一份）+ 拓扑模型（`seismic/topology`，约 5.2k 行）+ 四后端 + 服务暴露（`/api/v1/hardware` 等）+ 测量工具链（`evaluation/rig`，不进产品运行时）。
- 资源层：planning（budget/assessment）、memory ledger（claims/admission/reservation/estimate）、scheduler policy/owner、residency、download 写账本。

### 2.8 客户端（M1-08）
- CLI：Commander 14+Effect+Bun，公开 38 叶子命令+隐藏 11 条，零 stub；绝大多数经 HTTP RPC 调本机 ACN（默认 127.0.0.1:10100，`autoStart:false` 不自启、不直连 ICN）；三处进程内例外：connections 直写 home 配置、serve 进程内 headless、update/app open/status 走 owner 面。刻意全非交互（无 chat/run/prompt）。
- Web：React 19+Vite，约 17.3k 行，5 页；不直连 ICN，只同源调 ACN；生成客户端 40 操作与 OpenAPI 40 条逐一对应；生产无 mock；静态 SPA 内嵌 ACN 托管。
- Desktop：Electron 43，main 为 owner：flock 单实例→监督内嵌 ACN→renderer 经 `magnitude://app` 载 Web（近乎全量复用）；preload contextBridge 窄桥（contextIsolation 开、sandbox 关）；托盘 FSM、三平台自启、自研验签更新、五目标打包矩阵。控制面双路：Unix socket 0600/Win 命名管道（有护栏）与 loopback HTTP RPC（Local=loopback+instance id，id 可从 /health 取得）。

## 3. 核心调用链与数据流

### 3.1 推理主链（M1-01 §2）
service/server residency（lease/进程管理）→ worker 子进程 `serve_worker`（stdio 帧或进程内 channel 双形态）→ Load（`Package::open` GGUF→`families::recognize`→ModelDefinition→tokenizer BPE profile+template bundle→Seismic 设备选择→规划/封图/权重导入→`ExecutorDomain::new`）→ Admit（serving 协议层→chat preparation 模板渲染/tokenize/grammar 编译→scheduler `Owner::admit`）→ 每轮 policy select（prefill/decode 单 phase，非混批）→ group 合并 launch→`ExecutorDomain::reserve/submit_*`→flight completion→reconcile→PublicationQueue credit 背压→SSE/聚合响应→stop/cancel 四路汇一→retire→domain.close。换模型=停旧 worker 起新进程。

### 3.2 Seismic 执行链（M1-02 §2）
`Devices::discover`→discovery Inventory gather（后端 describe+host reports+Windows DXGI）→topology build 不可变 DeviceTopology（逐台 Availability，同卡 UUID 去重合并）→`open_in` 账本注入打开→两条路线：planned/workflow（CPU/Metal/CUDA，lang checked→compiler PreparedKernel→AdmittedRun）与 native graph（四后端，Vulkan 仅此路线，1×cuGraphLaunch+1×cuEventRecord→PendingWholeStepSubmission→finish_ok+mark_handed_off）→CUDA 内 DirectBatch/whole-step 相位机+MemoryGate→flight retire/quarantine/Charge drop 归还。请求级调度不在 Seismic，在 Engine scheduler；runtime 不做 placement 推断。账本顺序：charge 先准入、后端分配再过 MemoryGate。

### 3.3 Service 链（M1-03）
server/main 组装根→`api::app`（protected 34+`/health`，merge serving 7 条，合计 42 方法-路径/36 distinct 路径，OpenAPI 声明 40）→handler→adapt/validate→`ServedModels::invoke/host`→GenerationStream→collect/SSE/WS 投影；冷请求经 residency 排队/加载/acquire lease，Engine 容量满回 Overloaded→503+Retry-After。host-only 操作（count/template/properties）不 lease、不 load。`/api/v1/events` 为四路 watch 合流的失效通知流（仅 `{topic,revision}`，客户端重拉）。三协议：Chat 最全，Responses 有 SSE+WebSocket 续接/compaction，Anthropic Messages+count_tokens 齐全。

### 3.4 Agent 与外部 harness（M1-05）
- Agent 包内链：宿主注入 persistence/providerClient/slot → createCodingAgentSession → 事件 → TurnProjection → TurnInitiator → TurnExecutor → harness.runTurn → chain_continue 续跑。**无宿主调用方，未在产品路径行使。**
- Skills：会话初始化扫 6 目录 → 系统提示注入目录表 → 模型调 skill 工具 → 全文进上下文（纯提示注入，无沙箱）。
- 外部 harness：web Connect / CLI connections → acn RPC → HarnessConnectionService → 连接器写各 harness 配置指向本地推理服务 + 安装 Magnitude skill + manifest 记账；inspect 只读比对，不启动 harness、不探推理连通性。
- Memory：会话内事件→WindowProjection/inbox→prompt；超窗→compaction 摘要；事件落盘→重启水合。长期 memory.md 无生产调用链；ACN Chat 走 SQLite，与 agent 体系双轨。

### 3.5 下载与评估（M1-06）
api 路由→contracts trait→models/server 实现→HF 远程或本地扫描；下载经 ManagedModelDownloads（bundle 状态机）→ManagedModelStore（包准入/空间预留）→Range 流→全文件 SHA-256→snapshot 原子发布；检查点每 256MiB 落盘，恢复截断到检查点；删除三层引用保留+驻留门禁+跨进程 lease，外部文件永不删。fit 评估 header-only，加载等 verdict ≤600s；候选自动推荐、人工确认；下载不被 fit 拦截，加载被 verdict 拦截。

### 3.6 资源与调度（M1-07）
`Inventory::discover`→gather（host→Metal→CUDA→Vulkan→DXGI→volumes）→topology build（UUID 合并、store/grant、传输路径）→`Inventory::sample` 按需现读；`/hardware` 快照=拓扑修订+现采样+resident worker Observe+Fit。预算三档单点所有权（stable/live_status/live_ledger），所有 fit 只经 `store_demands` 对单一 MemoryBudget 计算；每 store 一本账、无 entry 不分配。竞争：单例驻留替换；请求级 relief 阶梯 cache 让→抢占→停准入等待→持续 floor 短缺才 unload；warm 插队首；测量 job 与 inference 经 DeviceHold 互斥；phase 公平 decode_share=0.5 记债；优先级=等待时长+locality 加成，chain holder 独占。

### 3.7 自我优化分层（M1-09）
- 真闭环层：native kernel tuning（首载 preparation 独立进程、60s 预算、实测、settled record 落 kernel cache）；seismic feedback 进化搜索（库层完整，默认 Analytical、Engine/service 零调用、opt-in）；draft 宽度在线自适应；专家 bank 学习式放置；机器测量 job 回填评估；缓存价值淘汰/弹性 bank。
- 建议层：catalog fit 静态估算+机器成本点回填→模型/quant/drafter/context/placement 推荐或自动定档（context/placement 自动应用，模型/quant/drafter 人工确认）；serving-usage sqlite 只记不用。
- Agent 层无闭环：经验不回读、长期记忆三处断裂、Observer/Autopilot 禁用、无候选/评估/审批门。
- 应用分发层真闭环：发布候选验收→签名→promote 事务；应用更新桌面等 Restart、serve 空闲无人值守自动安装、手动回滚有、自动回滚无。

## 4. 生命周期与运行方式

- **驻留与切换**：一 worker 一模型；Prepare 缺 tuning record 时独立进程搜索，失败降级 canonical defaults；卸载 drain 上限 1500ms；residency 做 lease/FIFO replacement/idle release/退休证明；换模型必换进程，无热切换；至多一个 instance 并发驻留（M1-01 C07–C09、M1-04 I27）。
- **退休证明**：进程被 reap 才算退休，device hold 在此之前不释放；`RetirementFailed` 隔离态拒绝 acquire/删包；分级释放（shutdown→等 Unloaded→2s 界→terminate；显式 stop 500ms）；settle 先于 Unloaded 答复；进程结束释放设备、跳过 CUDA teardown。
- **崩溃语义**：无心跳，检测靠流结束；supervisor 明示 nothing reloads，下次 acquire 才全量重载；在飞请求 terminal Failed 不重放；KV/prefix cache/checkpoint 随进程丢（全内存、不落盘）；无法证明 GPU quiescence 时 `mem::forget` 防回收。Seismic 故障 fail-closed：MemoryGate 首故障永不清除、quarantine 永不释放，恢复靠重启进程；Vulkan lost 持久 fail-fast；Metal 无持久丢失状态。
- **关闭链**：Quit/信号→owner stop→ACN Shutdown/SIGTERM→关 scope ≤5s→icn.shutdown ≤2s→ICN SIGTERM 组 500ms→SIGKILL 组 500ms；ICN 自身 axum graceful 无排空 deadline；watchdog 排空期保持 armed，父死/EOF/非法帧整组 SIGKILL（退出码 91）。受管排空基本必然被 500ms 截断，本质硬杀，靠下载 checkpoint 恢复。
- **重启恢复边界**：恢复库存扫描、下载 resume、测量/内核缓存、owner 配置重注入；驻留模型、instance、会话、lease、计数、prefix cache 不恢复。
- **默认运行面**：Service 默认绑定 `127.0.0.1:8080`、默认无 token；CLI/Web/Desktop 经 ACN（默认 127.0.0.1:10100）；OTLP traces/logs opt-in（env 开、默认关、worker 强制关）；拓扑进程内固定，热插拔需重启；CUDA usable 进程内只读一次。
- **量化可执行集**：解析认 36 种 encoding，29/36 可驻留导入（26 packed + F32/F16/BF16），7 种明确拒绝（Q8_1、Q8_K、I8/I16/I32/I64、F64）；F8_E4M3 仅带注册 companion grid；数值解码待硬件验证（M1-02 F07）。

## 5. 测试与 CI 现状（记录口径）

- CI 只覆盖 seismic-cuda/runtime（phase-a2 三分支，不含 main），不覆盖 Engine/Service/TS 客户端/Agent 等其余范围；无 bench/性能回归门禁。
- 实测通过（审计机无 GPU）：seismic-cuda 144/0/3 ignored（replay 修复后）、topology 47/47、seismic-memory 40/40、scheduler policy 5/5、templates 50/50、contracts 24/24、models 有效 372/372（原始 371/372，唯一失败定性 /tmp 写满后单测复跑）、catalog-tool 12/12、scratchpad 37 过。
- 已知失败/未定性：scheduler lib 1 个可复现失败（fixture ledger 容量，环境或记账缺陷待核实）；seismic-io 2 失败待定性；transcript 3 过 1 失败（脚手架腐烂证据）。
- 大量测试未执行（编译超时/无 node_modules/需 GPU），各轮记录逐项标注，未记通过。存在量≠通过。
