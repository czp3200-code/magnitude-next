# M1-05 Agent、Skills 与 Memory 能力审计

## 基线
- 仓库 czp3200-code/magnitude-next，分支 fix/p3-reactor-teardown-lifecycle，云端与本地 HEAD 均为 `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`（接手复核一致），main `9f213694`。
- CI success 但只覆盖 seismic-cuda/runtime，不覆盖本轮 TS 包。
- 只读审计：未改生产源码、未动分支、未推 GitHub，工作区干净。
- 证据标准沿用 M1-01~04：源码存在≠完整，测试存在≠通过，接口存在≠端到端可用，文档≠实现；不确定标待核实。自我优化/受控进化只记证据，结论留 M1-09。

## 摘要
70 条记录（A Agent 核心 21 + B Skills/Harness 29 + C Memory 20，A18/A19 与 B/C 有交叉）：**已实现 39、部分实现 23、未发现 8**（另 1 项待核实：本地 provider 注册端到端）。
核心结论：Agent 运行时实现相当完整（37k 行 TS、事件投影架构），但**仓库内无宿主调用方，端到端未接线**；外部 harness 连接层（8 个连接器）是真接线的产品面；长期记忆只有脚手架，链路三处断裂，跨会话语义记忆为零。

## 模块结构
- `packages/agent` 348 文件（src 289、约 37,073 行 TS）：projections 35、models 29、tools 24、window 18、prompts 17、workers 14、compaction 6、memory 5 等。event-core 事件引擎（21 projection + 10 worker），原生 tool calling 经内部 harness 执行单回合，回合间 chain_continue 续跑。
- `packages/skills` 8 文件 408 行：parser/runtime-loader/template。仅被 agent 调用。
- `packages/harness` 27 文件 3,987 行：**内部**回合运行时（createHarness/dispatcher/reducers）。
- `packages/harness-connections` 44 文件 6,724 行：**外部** harness 配置写入器（8 连接器 pi/opencode/hermes/openclaw/codex/claude-code/oh-my-pi/cline）。与内部 harness 互不调用。
- `integrations/pi` 20 文件：可选 Pi 扩展，private 未发布。
- Memory 相关：agent/src/memory（memory-file/transcript）、storage memory/sessions/chat、scratchpad 包。`inference/seismic/memory` 是显存管理，非 Agent 记忆。

## 核心调用链
- Agent（包内）：宿主注入 persistence/providerClient/slot 配置 → createCodingAgentSession → 事件 → TurnProjection 触发器 → TurnInitiator → TurnExecutor → createHarness.runTurn（模型流+工具派发）→ turn_outcome → chain_continue 续跑。**全仓无 createCodingAgentSession 调用方**；cli/web/desktop 经 SDK→ACN，ACN 聊天是另一套 `packages/acn/src/chat` 引擎；acn 仅引用 agent 的类型与模型槽配置助手。
- Skills：会话初始化 loadSkills(cwd) 扫 6 目录 → 系统提示注入目录表 → 模型调 skill 工具 → 四节全文进上下文（纯提示注入，无代码执行）。
- 外部 Harness：web 一键 Connect / CLI connections 命令 → acn RPC → HarnessConnectionService → 连接器写各 harness 配置文件指向 `127.0.0.1:10100/inference/v1`（或专用代理）+ 安装 Magnitude skill + manifest 记账；inspect 只读比对字段，**不启动 harness、不做推理连通性探测**。
- Memory（会话内）：事件 → WindowProjection/inbox → prompt；超窗 → compaction 摘要注入；事件落盘 → 重启水合重放。长期 memory.md 无生产调用链。

## 能力记录

### A. Agent 核心（21 条：已实现 10 / 部分 10 / 未发现 1）
| 编号 | 能力 | 状态 | 源码证据 | 测试 |
|---|---|---|---|---|
| A01 | 会话生命周期入口 | 部分（包内完整、无宿主调用方） | coding-agent.ts:createCodingAgentSession，全仓零调用 | 无专项，未执行 |
| A02 | 回合发起与链式续跑 | 已实现（包内） | workers/turn-initiator.ts；projections/turn.ts | turn-initiator.test，未执行 |
| A03 | 单回合执行 | 已实现（包内） | workers/turn-executor.ts；execution/harness-adapter.ts | harness-adapter 测试，未执行 |
| A04 | 工具集与角色选工具 | 部分（task/subagent 工具禁用、advisor 过滤、vcs 硬编码 false） | tools/toolkits.ts | task-tools 等，未执行 |
| A05 | 工具权限门 | 部分（自动 policy 有；交互审批无生产者） | execution/permission-gate.ts；harness-hooks.ts | 无专项 |
| A06 | 工具失败处理 | 已实现（包内） | tools/errors.ts；adapter ToolExecutionError 续跑 | streaming-schema 等，未执行 |
| A07 | 连接失败重试 | 已实现（包内，5 次指数退避） | util/retry-backoff.ts；workers/retry-controller.ts | model-start-failure 等，未执行 |
| A08 | 相同响应熔断 | 部分（tracker 传 null，永不触发） | harness-adapter.ts；turn-executor.ts:326 | 无 |
| A09 | Planning/任务图 | 部分（任务图完整但 leader 无工具入口；无显式 planner） | projections/task-graph.ts；tools/task-tools.ts | task-tools，未执行 |
| A10 | 子 Agent fork | 部分（机制完整，spawn 入口禁用） | execution/execution-manager.ts；workers/agent-lifecycle.ts | agent-lifecycle.test，未执行 |
| A11 | Goal 模式 | 部分（finish_goal 可用；goal_started 无发出方） | projections/goal.ts；tools/goal.ts | goal-mode，未执行 |
| A12 | 上下文窗口/渲染/截断 | 已实现（包内，token 为字符估算） | window/projection.ts(1330行)；truncation/* | window 测试，未执行 |
| A13 | 上下文压缩 | 已实现（包内） | compaction/*；projections/compaction.ts | 无专项 |
| A14 | 与推理引擎协作 | 部分（经 ProviderClient slot 抽象；无直连 Inference Service） | model/model-resolver.ts；agent-model.ts | agent-model 测试，未执行 |
| A15 | 持久化/水合/崩溃恢复 | 已实现（包内；后端宿主注入） | persistence/*；workers/lifecycle-coordinator.ts | persistence 测试，未执行 |
| A16 | 中断与终止 | 已实现（包内） | coding-agent.ts:interrupt | display-interrupt，未执行 |
| A17 | Advisor/Observer/Autopilot | 部分（代码齐全，全部禁用） | advisor/*；observer/*；workers/autopilot.ts | 测禁用逻辑，未执行 |
| A18 | 长期记忆接入 | 未发现（memory-file/transcript 孤儿） | memory/* 零生产调用 | memory 测试，未执行 |
| A19 | Skills 加载激活 | 已实现（包内，见 B01-B03） | coding-agent loadSkills；tools/skill-tool.ts | 未执行 |
| A20 | 展示/内省/ATIF 轨迹 | 已实现（包内；宿主消费未接） | display/*；introspection/*；projections/atif/* | display 测试，未执行 |
| A21 | 遗留 xml-act 路径 | 部分（孤儿代码，注释与实际不符） | index.ts:191；engine/index.ts 空文件 | — |

约束/失败行为要点：每响应工具上限 10；链式续跑无总步数上限（A08 熔断未接通，理论可无限续跑，靠模型停调/用户中断/上下文上限收敛）；工具错误靠模型续跑自纠、无工具级重试；initialize 失败 orDie；水合时活跃回合发 Cancelled、残留进程发 exited(143)。

### B. Skills 与 Harness（29 条：已实现 23 / 部分 4 / 未发现 2）
| 编号 | 能力 | 状态 | 源码证据 | 测试 |
|---|---|---|---|---|
| B01 | Skills 发现/加载 | 已实现 | skills/runtime-loader.ts:loadSkills（6 目录，Bun 专有 API） | loader 零测试 |
| B02 | Skills 解析 | 已实现 | skills/parser.ts:parseSkill（frontmatter+分节） | parser.test 8 例，未执行 |
| B03 | Skills 激活 | 已实现（纯提示注入，无沙箱；项目级自动进提示词无信任分级） | agent/tools/skill-tool.ts | 无专项 |
| B04 | Skills 安装/更新/热重载 | 未发现 | 全仓 grep 无 | — |
| B05 | Skills 死代码 | 部分（template/thinking/acn schema 零引用） | skills/template.ts 等 | — |
| B06 | 内部 Harness 回合 | 已实现 | harness/turn/harness.ts:createHarness | queue-race 2 例，未执行 |
| B07 | 工具派发管线 | 已实现（错误一律 fast-fail 整回合） | harness/turn/dispatcher.ts | dispatch-fast-fail 9 例，未执行 |
| B08 | 工具/Hooks/格式化 | 已实现 | harness/tool/*；hooks.ts | 无专项 |
| B09 | 状态归约/恢复缓存 | 已实现 | harness/turn/reducers.ts | partial-input，未执行 |
| B10 | 外部连接服务总线 | 已实现（manifest/锁/事务补偿） | harness-connections/service.ts | service.test 69 例，未执行 |
| B11 | 检测/路径/环境 | 已实现 | executable.ts；paths.ts；shell-env.ts | 20 例，未执行 |
| B12 | 连接巡检 | 已实现（只读，不探推理连通性） | inspection.ts | service.test 组 |
| B13-B20 | 8 连接器 pi/opencode/hermes/openclaw/codex/claude-code/omp/cline | 已实现（源码；真实 harness 未验） | connectors/*.ts | 部分有测试，未执行 |
| B21 | Magnitude 内置 Skill 安装/更新 | 已实现（disconnect 不删文件；installSkill 不走锁） | magnitude-skill.md；service.ts:installSkill | service.test 组 |
| B22 | Pi Companion 生命周期 | 部分（生产未接线，registry 不注入） | connectors/pi-package.ts | ~15 例，未执行 |
| B23 | Pi 扩展本体 | 部分（private 未发布） | integrations/pi/extensions/* | ~33 例，未执行 |
| B24 | 远程手动 Setup prompt | 已实现 | setup.ts:describeHarnessSetup | setup.test 4 例 |
| B25 | CLI connections 命令 | 已实现（需服务已运行） | cli/commands/connections.ts | 未执行 |
| B26 | Web/Desktop/ACN 调用链 | 已实现（launchOnStartup 恒 false） | web/app.tsx；acn/harness-connections.ts | 未执行 |
| B27 | 品牌资产 | 已实现 | assets/brand/harnesses/*.svg | — |
| B28 | 测试与 CI | 部分（workflow 路径失效，workspace 不含 skills/harness/pi） | vitest.workspace.ts；.github/workflows/integrations.yml | 全部未执行 |
| B29 | 自我优化/进化证据 | 未发现（仅记证据，结论留 M1-09） | grep 无命中；Observer/Autopilot 禁用 | — |

风险点：B20 Cline 连接覆盖用户既有 openai-compatible 配置且不可恢复；B18 Claude Code 改用户级 settings 全局生效；B03 项目级 skill 自动进系统提示是提示注入面。

### C. Memory（20 条：已实现 6 / 部分 9 / 未发现 5）
| 编号 | 能力 | 状态 | 源码证据 | 测试 |
|---|---|---|---|---|
| C01 | memory.md 格式与增删改 | 部分（脚手架，生产零调用） | agent/memory/memory-file.ts | 4 例，未执行 |
| C02 | memory.md 存储层 | 部分（装配有，调用方零；整文件覆盖无锁） | storage/memory/* | 无专项 |
| C03 | 提取 transcript | 部分（脚手架） | agent/memory/transcript.ts | 实跑 3 过 1 失败 |
| C04 | MemoryExtractionJob 队列 | 部分（无生产者/消费者） | storage/sessions/* | 无覆盖 |
| C05 | extract-memory-diff 模型调用 | 未发现（仅 tracing 标签） | agent-model.ts:170 等三处 | 无 |
| C06 | 长期记忆注入上下文 | 未发现 | collect-session-context 不读 memory.md | 无 |
| C07 | Memory Ledger（Agent 层） | 未发现（该词只在 inference 显存域） | 全仓 grep | — |
| C08 | 会话事件持久化契约 | 部分（包内完整，生产实现/宿主不在仓内） | agent/persistence/* | 未执行 |
| C09 | storage 会话存储 | 部分（实现完整，agent 调用方缺失） | storage/sessions/storage.ts | 未执行 |
| C10 | 会话恢复/水合 | 已实现（包内） | runtime/projection-snapshot-hydration.ts | 未执行 |
| C11 | 上下文压缩沉淀 | 已实现（会话内，不跨会话） | compaction/*；window 注入摘要 | 无专项 |
| C12 | Window/Inbox 工作记忆 | 已实现 | window/projection.ts；inbox/* | 未执行 |
| C13 | Scratchpad 工作区 | 已实现 | scratchpad/expand.ts；result-persistence | 实跑 37 过 0 失败 |
| C14 | AGENTS.md/Skills 跨会话知识 | 已实现（只读消费，人维护） | collect-session-context.ts；skills loader | 未执行 |
| C15 | Embedding/语义检索 | 未发现 | 全仓 grep 无 | — |
| C16 | 遗忘/删除/保留 | 部分（整会话删除有；无 TTL/条目级入口） | storage deleteSession 等 | 未执行 |
| C17 | 经验记录 ATIF/traces | 部分（只记录不回读） | workers/atif-writer.ts | 未执行 |
| C18 | Observer 反思 | 部分（已禁用） | observer/*；coding-agent 禁用注释 | 未执行 |
| C19 | ACN Chat 持久化（现行产品面） | 已实现（SQLite，与 agent 体系双轨） | storage/chat/store.ts；acn/chat/service.ts | 未执行 |
| C20 | 全局记忆/用户画像 | 未发现 | 只有项目级 .magnitude/memory.md | — |

## 测试证据（实测）
- 仓库无 node_modules，未装依赖。实跑仅：scratchpad expand+file-refs **37 过 0 失败**；transcript.test **3 过 1 失败**（截断用例期望与实现不一致，脚手架腐烂证据）；其余 bun test 因缺 `effect` 包环境失败（0 pass，属环境缺失非用例失败）。
- 测试文件存在性：agent 78 文件约 597 处 it/test；harness-connections 约 115 例；harness 14 例；skills 8 例；pi 扩展约 33 例。**全部未执行**，不记通过。
- TESTING.md 已过时（引用不存在路径）；CI workflow 路径失效（B28）。

## 最大缺口
1. **Agent 端到端未接线**：createCodingAgentSession 全仓零调用，产品聊天走 ACN 另一套引擎；37k 行 Agent 逻辑未在产品路径行使。本地模型能否被 agent 用上取决于 ACN/providers 注册，待核实。
2. **长期记忆链路三处断裂**：提取无模型调用（C05）、job 队列无生产者/消费者（C04）、memory.md 不注入上下文（C06）；跨会话语义记忆为零，无检索/账本/全局记忆。
3. **多 Agent/Planning 入口被关**：task/spawn/advisor/observer/autopilot 代码都在但禁用，leader 实为单 agent；无显式 planner；链式续跑无总步数刹车、熔断未接通（A08）。
4. **连接成功≠能用**：8 外部 harness 只写配置+巡检字段，无启动/推理冒烟验证，格式漂移靠用户报错；Pi companion 大面积未接线。
5. **Skills 无生命周期**：无安装/更新/版本/信任校验；loader 与 skill 工具零测试；包依赖声明缺失（effect/harness 未声明）。
6. **无交互式工具审批**：只有自动 policy 放行/拒绝，无“问用户”中间态。

## 建议（供后续排期，非本轮执行）
- 决定 agent 包定位：接线进产品（宿主实现 persistence+slot 注册）或明确标注为预留运行时，避免维护成本与功能脱节。
- 长期记忆要么补齐三处断链做端到端，要么删除脚手架止腐烂。
- 修 A08 熔断接线并给 chain 续跑加上限；修 B28 CI 路径使既有测试真跑。
- 外部 harness 连接后加推理冒烟探测；Cline 配置覆盖问题单独立项。

## 进度账本
| 任务 | 状态 | 证据 |
|---|---|---|
| M1-01 Inference Engine | 完成 | 57 条；templates 50 实测；scheduler 119/120 待定性 |
| M1-02 Seismic | 完成 | 34 条；cuda 138/topology 47/memory 40；量化 29/36 |
| replay 修复 | 完成并推送 | 1ca0ab58d；144 全过；CI success |
| M1-03 Service/API | 完成 | 91 条；42 路由对账；contracts 24/models 372 实测 |
| M1-04 Daemon/Worker | 完成 | 80 条；测试未执行如实标注 |
| M1-05 Agent/Skills/Memory | **完成**（本文件） | 70 条；scratchpad 37 实测；transcript 3/4；其余未执行 |
| M1-06 模型目录/下载/Evaluation | 未开始 | 下一轮唯一接续任务 |
| M1-07 硬件监控与资源管理 | 未开始 | — |
| M1-08 CLI/Web/Desktop | 未开始 | — |
| M1-09 自我优化与受控进化 | 未开始 | — |
| 四份长期资产文件 | 未开始 | — |

下一轮唯一接续任务：**M1-06 模型目录、下载与 Evaluation 审计**。
