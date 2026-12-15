# Magnitude 能力账本（M1-01 至 M1-09 汇总）

> 来源：九轮审计记录。状态为记录原文口径；限定词（包内/开发侧/接口/建议层等）保留，勿只按四态解读成熟度。计数双口径见 `累计账本-M1-01至M1-09.md`：自述口径 660 条（已实现 403/部分 171/未发现 79/待核实 7）；逐条复算口径 407/170/77/6（另表外待核实 1）。660 为记录条数，含少量交叉计数，非去重独立能力数。
> 基线：M1-01/02 审于 `9113db686`，M1-03~09 审于 `1ca0ab58d`。证据细节（源码位置/调用链/测试/约束/失败行为）以各轮记录为准，本文为索引。

## 逐轮计数表

| 轮次 | 证据文件 | 总数 | 已实现 | 部分 | 未发现 | 待核实 |
|---|---|---|---|---|---|---|
| M1-01 Inference Engine | M1-01-inference-engine.md | 57 | 49 | 6 | 2 | 0 |
| M1-02 Seismic | M1-02-seismic.md | 34 | 24 | 7 | 3 | 0 |
| M1-03 Service/API | M1-03-service-api.md | 91 | 43 | 25 | 21 | 2 |
| M1-04 Daemon/Worker | M1-04-daemon-worker.md | 80 | 52 | 19 | 8 | 1 |
| M1-05 Agent/Skills/Memory | M1-05-agent-skills-memory.md | 70 | 39 | 23 | 8 | 0（表外 1） |
| M1-06 目录/下载/Evaluation | M1-06-catalog-download-evaluation.md | 80 | 57 | 17 | 5 | 1 |
| M1-07 硬件/资源 | M1-07-hardware-resources.md | 86 | 45 | 27 | 13 | 1 |
| M1-08 CLI/Web/Desktop | M1-08-cli-web-desktop.md | 109 | 78 | 23 | 6 | 2 |
| M1-09 自我优化/受控进化 | M1-09-self-optimization-evolution.md | 53 | 16 | 24 | 13 | 0 |
| **累计（自述口径）** | | **660** | **403** | **171** | **79** | **7** |

## 九大领域归类（索引便利，映射，条目可跨领域）

| 领域 | 主要轮次 | 状态概览（记录口径） |
|---|---|---|
| 1 模型能力 | M1-01 A、M1-06 | GGUF 全链路已实现；非 GGUF 未发现；量化 29/36 可导入 |
| 2 计算能力 | M1-01 B/C、M1-02 | 生成/采样/调度/取消已实现；continuous batching 部分；无请求超时 |
| 3 资源管理 | M1-02 E、M1-04、M1-07 B | 记账/预算/退休证明扎实；无探活、回收无量测证明 |
| 4 模型管理 | M1-06 A/B | 目录/下载/校验强；磁盘无界增长、安装后不复验 |
| 5 服务能力 | M1-03、M1-08 | 三协议与客户端面真实；无超时/零背压/鉴权全有全无 |
| 6 Agent 能力 | M1-05 | 包内完整、产品未接线；长期记忆断裂；外部 harness 连接已实现 |
| 7 可观测性 | M1-03 B、M1-07 A/C | traces/logs opt-in 已实现；聚合指标/温度功耗/health 深度缺席 |
| 8 自我优化 | M1-09 A | kernel tuning 等真闭环；无 CI 性能回归、推荐不自我校正 |
| 9 受控进化 | M1-09 B | 发布链已实现；Agent 进化无候选/评估/审批门 |

## 能力清单索引

格式：编号 名称[状态]。状态缩写：实=已实现、部=部分实现、未=未发现、待=待核实；限定词保留要点。

### M1-01 Inference Engine（57：实49/部6/未2）
A01 GGUF解析[实]；A02 非GGUF格式[未]；A03 Split分片合并[实]；A04 Package组装[实]；A05 Family注册表[实]；A06 Family契约[实]；A07 严格header解释[实]；A08 量化/权重编码[部]；A09 元数据与来源追踪[部]；A10 本地发现[实]；A11 Tokenizer适配[实,仅BPE]；A12 Tokenizer运行时[实]；A13 Chat template来源[实]；A14 Template引擎[实]；A15 Prompt组装[实]；A16 Template检查[实]。
B01 设备选择[实]；B02 ExecutorDomain[实]；B03 操作模型[实]；B04 生成状态机[实]；B05 Prefill分块[实]；B06 Decode/Verify[实]；B07 流式与背压[实]；B08 终止条件[实]；B09 temperature[实]；B10 top_k[实]；B11 top_p[实]；B12 min_p[实,仅Chat]；B13 三种惩罚[实]；B14 seed[实]；B15 Grammar约束[实]；B16 调度策略[实]；B17 Continuous batching[部]；B18 并发上限[部]；B19 抢占[实,内存驱动]；B20 Batching校验[实]；B21 取消触发[实]；B22 取消清理[实]；B23 请求超时[未]。
C01 KV结构[实]；C02 Checkpoint[实,内存;落盘未]；C03 Fork[实]；C04 Prefix cache[实]；C05 投机回滚[实]；C06 State增减[实]；C07 Worker协议[实]；C08 加载分工[实]；C09 卸载/切换[实;热切换未]；C10 崩溃恢复[部]；C11 所有权隔离[实]；C12 错误传播[实]；C13 资源释放[实]；C14 Engine↔Seismic[实]；C15 Serving↔Engine[实]；C16 Service↔Engine[实]；C17 engine bin[实,评估]；C18 可观测性[部]。
子项级未发现（不入整条计数）：checkpoint落盘、热切换、崩溃自动重启/重放、用户priority、logprobs、n>1、lazy grammar、unigram tokenizer、OTel metrics。

### M1-02 Seismic（34：实24/部7/未3）
D01 后端清单[实]；D02 CUDA driver ABI[实]；D03 CUDA错误分类[实]；D04 SubmittingUnknown quarantine[实]；D05 Graph launch双入口[部]；D06 MemoryGate持久故障[实]；D07 锁外单poller[实]；D08 CPU后端[实]；D09 Metal后端[实双路线;Vulkan planned未,整条计未]；D10 设备丢失语义[实]；D11 多GPU[实,CUDA]；D12 故障后恢复[部]；D13 准入门槛[实]；D14 测试清点[实]。
E01 API门面[实]；E02 设备发现[实]；E03 同卡合并[实]；E04 不可用原因[实]；E05 拓扑采集[部]；E06 显存统计[实]；E07 预算账本[实]；E08 提交完成模型[实]；E09 F1/F3[实]；E10 温度功耗利用率[未]；E11 worker边界接口[实]；E12 线程panic政策[实]。
F01 AllReduce[部]；F02 非AllReduce集合通信[未]；F03 IO读引擎[实]；F04 语言栈[实]；F05 estimator/measure[实]；F06 cli/python/hardware[部,未接线]；F07 量化可执行集[部,29/36]；F08 异构执行[部]。
注：D05 中 replay 缺口已于 1ca0ab58d 修复；peer graph/wait_word 仍记账。

### M1-03 Service/API（91：实43/部25/未21/待2）
A 路由/协议48：#1 路由组装[实]；#2 Bearer[部]；#3 /health[实]；#4 openapi.json[部]；#5 OpenAPI对账[部]；#6 additionalProperties[部]；#7 Chat非流式[实]；#8 Chat SSE[实]；#9 Chat准入[实]；#10 Chat工具[实]；#11 结构化输出[实]；#12 reasoning[实]；#13 扩展采样[实]；#14 stop/cache[实]；#15 timings[实]；#16 Responses非流式[实]；#17 Responses SSE[部]；#18 sequence_number[实]；#19 Responses WS[实]；#20 WS续接[实]；#21 WS warmup[实]；#22 compaction[实]；#23 hosted工具[部]；#24 function工具[实]；#25 Responses结构化[实]；#26 Anthropic非流式[实]；#27 Anthropic SSE[部]；#28 count_tokens[实]；#29 thinking[实]；#30 Anthropic工具[实]；#31 模板应用[实]；#32 properties[实]；#33 /v1/models[部]；#34 events[实]；#35 n>1[未]；#36 store/续接HTTP[未]；#37 logprobs[未]；#38 多模态[部]；#39 strict[部]；#40 Responses扩展字段[部]；#41 其他OpenAI端点[未]；#42 Chat count_tokens[部]；#43 Anthropic progress[未]；#44 OpenAPI security[未]；#45 Anthropic流式声明[部]；#46 assessments错误声明[部]；#47 未注册路径状态码[待]；#48 三协议端到端[待]。
B 生命周期/鉴权/并发43：#1 请求超时[未]；#2 body上限[实]；#3 阶段超时[未]；#4 评估超时600s[实]；#5 断开取消[实]；#6 warm不取消[部]；#7 loopback绑定[实]；#8 默认鉴权[未]；#9 Bearer[实]；#10 常数时间比较[实]；#11 权限分级[未]；#12 CORS校验[未]；#13 401格式[部]；#14 非loopback护栏[未]；#15 health免鉴权[实]；#16 parent_control[部]；#17 lease上限[未]；#18 排队上限[未]；#19 inbox有界[未]；#20 429限流[未]；#21 配额租户[未]；#22 cache_salt[实]；#23 warm防饿死[部]；#24 背压503[实]；#25 预算定位[部]；#26 准入422[实]；#27 计划不足503[实]；#28 会话状态[部]；#29 OTLP[实]；#30 脱敏[实]；#31 traceparent[实]；#32 /metrics[未]；#33 health深度[未]；#34 请求ID[部]；#35 token聚合[未]；#36 错误映射[实]；#37 流内错误[部]；#38 关闭信号链[实]；#39 排空超时[未]；#40 分层shutdown[实]；#41 shutdown等待[部]；#42 worker释放分级[部]；#43 重启恢复[部]。

### M1-04 Daemon/Worker（80：自述实52/部19/未8/待1；按表实53/待0）
D01 Launcher转发[实]；D02 单实例锁[实]；D03 Owner交接[实]；D04 控制socket[实]；D05 ACN监督重启[实]；D06 启动超时[实]；D07 ICN身份核对[实]；D08 ACN信号[实]；D09 ICN信号[实]；D10 parent watchdog[实]；D11 Worker watchdog[实]；D12 端口接管[实]；D13 登录自启[实]；D14 下载恢复[实]；D15 协作停止[部]；D16 重启[部]；D17 健康检查[部]；D18 ACN关闭有界[部]；D19 排空vs硬上限[部]；D20 watchdog竞态[部]；D21 跨账户Quit[部]；D22 pid记录[部]；D23 持久化边界[部]；D24 Windows路径[部]；D25 二次信号[部]；D26 崩溃回收[部]；D27 容器单实例[部]；D28 周期心跳[未]；D29 pidfile[未]；D30 ICN排空超时[未]。
W01 spawn[实]；W02 父watchdog[实]；W03 Hello握手[实]；W04 帧传输[实]；W05 一进程一任务[实]；W06 load序列[实]；W07 双形态[实]；W08 session credit[实]；W09 executor接口[实]；W10 优雅关停[实]；W11 心跳探活[未]；W12 崩溃隔离[实]；W13 自动重启重放[未]；W14 热切换[未]；W15 退休证明[实]；W16 quarantine[实]；W17 协议违规处置[实]；W18 host丢失[实,汇总记待]；W19 资源释放[实]；W20 seismic边界[实]；W21 诊断[实]；W22 Measure退休[实]。
I01 warm常驻[实]；I02 lease[实]；I03 snapshot[实]；I04 residency状态机[实]；I05 排队抢占[实]；I06 replacement drain[实]；I07 stop加载中[实]；I08 stop Ready[实]；I09 释放升级[实]；I10 idle释放[实]；I11 加载绑定[实]；I12 Scheduler协作[实]；I13 内存压力卸载[实]；I14 失败归因[实]；I15 分级释放[实]；I16 退休隔离[实]；I17 设备持有[实]；I18 删包协调[实]；I19 census[实]；I20 swap恢复[实]；I21 stop未知id[部]；I22 health真实性[部]；I23 关停证明[部]；I24 持久化恢复[部]；I25 reap挂死上界[部]；I26 residency背压[部]；I27 多instance驻留[未]；I28 回收量测证明[未]。

### M1-05 Agent/Skills/Memory（70：实39/部23/未8，表外待1）
A01 会话入口[部,无调用方]；A02 链式续跑[实包内]；A03 单回合[实包内]；A04 工具集[部]；A05 权限门[部]；A06 工具失败[实包内]；A07 重试退避[实包内]；A08 相同响应熔断[部,不触发]；A09 Planning[部]；A10 子Agent[部,禁用]；A11 Goal[部]；A12 上下文窗口[实包内]；A13 压缩[实包内]；A14 引擎协作[部]；A15 持久化水合[实包内]；A16 中断终止[实]；A17 Advisor/Observer[部,禁用]；A18 长期记忆接入[未]；A19 Skills激活[实]；A20 ATIF轨迹[实]；A21 xml-act遗留[部]。
B01 Skills发现[实]；B02 Skills解析[实]；B03 Skills激活[实,无沙箱]；B04 Skills生命周期[未]；B05 Skills死代码[部]；B06 内部Harness[实]；B07 工具派发[实]；B08 Hooks[实]；B09 状态归约[实]；B10 连接服务总线[实]；B11 检测路径[实]；B12 连接巡检[实,不探连通]；B13–B20 八连接器[实,未验真实harness]；B21 内置Skill安装[实]；B22 Pi Companion[部,未接线]；B23 Pi扩展[部,未发布]；B24 远程Setup[实]；B25 CLI connections[实]；B26 Web/Desktop调用链[实]；B27 品牌资产[实]；B28 测试CI[部,路径失效]；B29 自我优化证据[未]。
C01 memory.md格式[部,零调用]；C02 存储层[部]；C03 提取transcript[部]；C04 job队列[部,无产消]；C05 提取模型调用[未]；C06 长期记忆注入[未]；C07 Memory Ledger[未]；C08 持久化契约[部]；C09 会话存储[部]；C10 会话恢复[实包内]；C11 压缩沉淀[实]；C12 工作记忆[实]；C13 Scratchpad[实]；C14 AGENTS.md消费[实]；C15 语义检索[未]；C16 遗忘保留[部]；C17 ATIF记录[部,不回读]；C18 Observer反思[部,禁用]；C19 ACN Chat持久化[实]；C20 全局记忆[未]。表外待核实：本地provider注册端到端。

### M1-06 目录/下载/Evaluation（80：自述实57/部17/未5/待1；按表实58/部16）
A01 精选目录[实]；A02 目录lock[实]；A03 digest身份[实]；A04 Release bundle[实]；A05 Explore[实]；A06 目录更新[部,零远程]；A07 HF搜索[实]；A08 搜索缓存[实]；A09 仓库check[实]；A10 不可变快照[实]；A11 快照缓存[实]；A12 凭据配置[实]；A13 凭据存储[部]；A14 凭据权限[部]；A15 失效回退[实]；A16 header预览[实]；A17 缓存隔离[实]；A18 本地注册[部]；A19 本地扫描[实]；A20 发现更新[实]；A21 GGUF校验[实]；A22 来源签名[未]；A23 来源追踪[部]；A24 更新检查[实]；A25 本地删除[实]；A26 候选入口[实入口/待实现]；A27 header缓存[实]；A28 catalog-tool[实]；A29 Ollama反查[实]。
B01 下载API[实]；B02 bundle去重[实]；B03 路径防护[部]；B04 revision解析[实]；B05 Range续传[部]；B06 重试退避[实]；B07 并发背压[部]；B08 下载限速[未]；B09 空间预留[实]；B10 本地源复用[实]；B11 全文件校验[实]；B12 检查点恢复[部]；B13 blob恢复[部]；B14 原子发布[实]；B15 取消语义[部]；B16 失败确认[实]；B17 重启resume[部]；B18 store装配[实]；B19 header缓存[实]；B20 缓存淘汰[实]；B21 索引缓存[部,无淘汰]；B22 删除引用保留[实]；B23 驻留门禁[实]；B24 drafter清理[实]；B25 垃圾清扫[实]；B26 孤儿GC[未]；B27 加载策略接口[实]；B28 安装后复验[未]；B29 进度投影[实]；B30 凭据错误分类[实]。
C01 准入verdict[实]；C02 上下文阶梯[实]；C03 速度估算[实,静态]；C04 成本测量[实]；C05 评估池[实]；C06 评估持久化[实]；C07 候选路由[实]；C08 推荐规则[实]；C09 Drafter推荐[实]；C10 加载联动[实]；C11 下载联动[部]；C12 intelligence分[实]；C13 目录枚举[实]；C14 assess CLI[实]；C15 bench基准[实开发侧]；C16 fixtures打分[部]；C17 harness评估[实开发侧]；C18 KL保真[实开发侧]；C19 rig编排[实开发侧]；C20 质量驱动选择[未]；C21 复测策略[部]。

### M1-07 硬件/资源（86：实45/部27/未13/待1）
A01 CUDA发现[实]；A02 Metal发现[实]；A03 Vulkan发现[实]；A04 CPU准入[实]；A05 不可用诊断[实]；A06 软件渲染[部]；A07 同卡去重[实]；A08 显存总量[实]；A09 usable显存[部]；A10 实时free[部]；A11 NVML占用[实,Linux]；A12 CPU拓扑[实]；A13 内存supply[实]；A14 内存压力[实]；A15 NUMA/PCIe[部]；A16 P2P互联[部]；A17 传输拓扑[部]；A18 device lost[部]；A19 health真实性[部]；A28 回收量测[未]；A20 温度监控[未]；A21 rig温度探针[实非产品]；A22 功耗[未]；A23 利用率[部,仅rig]；A24 时钟节流[未]；A25 hardware数据链[实]；A26 硬件展示接口[部]；A27 拓扑刷新[部]。
B01 预算三档[实]；B02 fit短缺定位[实]；B03 分配上限[实]；B04 安全边际[实]；B05 pinned预留[实]；B06 KV预算[实]；B07 超预算降级[实]；B08 双账抵扣[实]；B09 账本单点[实]；B10 账本准确性[实]；B11 泄漏检测[部]；B12 回收证明[部]；B13 多模型竞争[实,单例]；B14 多请求竞争[实]；B15 抢占恢复[实]；B16 warm竞争[部]；B17 job竞争[实]；B18 资源背压[部]；B19 phase公平[实]；B20 优先级公式[实]；B21 用户priority[未]；B22 饥饿防护[部]；B23 lease语义[实]；B24 device hold[实]；B25 quarantine泄漏[实取舍]；B26 故障恢复[部]；B27 磁盘写预算[实]；B28 磁盘GC接口[未]；B29 OOM分类[实]；B30 短缺阶梯[实]；B31 资源可观测面[待]；B32 mesh预算[部]。
C01 /metrics[未]；C02 Prometheus[未]；C03 OTel仪器[部,无provider]；C04 硬件快照[实]；C05 利用率温度功耗指标[未]；C06 队列延迟聚合[未]；C07 OTLP traces[实]；C08 OTLP logs[实]；C09 Span覆盖[部]；C10 脱敏[实]；C11 日志结构化[部]；C12 资源事件[实]；C13 日志轮转[部]；C14 耗时分解[部]；C15 token单请求[实]；C16 吞吐TTFT[实]；C17 token聚合[部]；C18 状态查询[实]；C19 状态事件[实]；C20 状态真实性[部]；C21 诊断面[部]；C22 错误聚合[未]；C23 health深度[未]；C24 阈值告警[未]；C25 内存压力信号[实]；C26 内部计数器[部,未暴露]。

### M1-08 CLI/Web/Desktop（109：实78/部23/未6/待2）
CLI A01 入口[实]；A02 app open[实]；A03 serve[实]；A04 status[实]；A05 hardware[实]；A06 devices[实]；A07 models list[实]；A08 recommend[实]；A09 search[实]；A10 show[实]；A11 pull[实]；A12 cancel/rm[实]；A13 load/stop[实]；A14 drafter/context[实]；A15 hide[实]；A16 folders[实]；A17 families[实]；A18 connections[实]；A19 hf[实]；A20 update[实]；A21 docs[实]；A22 隐藏命令11条[实]；A23 调用链[实]；A24 JSON输出[部]；A25 人类输出[实]；A26 退出码[部]；A27 错误处理[实]；A28 非交互[实刻意]；A29 补全/man[部]；A30 配置凭据[部]；A31 参数校验[实]；A32 长任务观察[部]；A33 chat/run[未刻意]；A34 Rust CLI[实]；A35 dev CLI[部]；A36 懒加载[实]；A37 安全边界[实]；A38 测试面[部,零执行]。
Web B01 路由[实]；B02 Onboarding[实]；B03 状态重连[实]；B04 模型列表[实]；B05 Explore[实]；B06 候选检查[部]；B07 下载删除[实]；B08 加载停止[实]；B09 文件夹[实]；B10 Chat列表[实]；B11 Chat流式[实]；B12 采样设置[实]；B13 Markdown[实]；B14 桌面Connect[实]；B15 浏览器Connect[实非一键]；B16 Other apps[实]；B17 硬件展示[部]；B18 GPU选择[部]；B19 Settings[实]；B20 HF登录[实]；B21 Storage[实]；B22 Network/key[实]；B23 Usage[实]；B24 更新版本[实]；B25 远程sign-in[实容器]；B26 本机免鉴权[部]；B27 key处理[部]；B28 接线总账[实]；B29 死操作[部]；B30 错误空状态[实]；B31 Mock清查[部]；B35 外链[待]；B32 构建[实]；B33 部署[实]；B34 CSP[实]；B36 Web测试[待,零执行]；B37 遥测面[未]；B38 Agent管理面[未]。
Desktop C01 Electron[实]；C02 单窗口[实]；C03 UI复用[实]；C04 preload隔离[部,sandbox关]；C05 导航护栏[实]；C06 深链[未]；C07 单实例[实]；C08 监督ACN[实]；C09 ICN间接[实]；C10 takeOverPort[部]；C11 loopback RPC[部]；C12 控制面[实]；C13 托盘[实]；C14 托盘状态[部]；C15 Linux托盘恢复[实]；C16 自启[实]；C17 后台启动[实]；C18 退出链[实]；C19 Restart[实]；C20 更新下载[实]；C21 更新安装[部]；C22 信任链[实]；C23 打包[实]；C24 mac打包[部]；C25 Win打包[部]；C26 Linux打包[实]；C27 平台矩阵[实]；C28 菜单CLI注册[部]；C29 renderer恢复[实]；C30 代理外观[实]；C31 窗口状态等[未]；C32 脚手架残留[未,正面]；C33 测试面[部]。

### M1-09 自我优化/受控进化（53：自述实16/部24/未13；逐条实18/未11）
A01 serving基准[实开发侧]；A02 harness基准[实开发侧]；A03 AB噪声判定[实开发侧]；A04 拓扑门禁[实开发侧]；A05 CI性能回归[未]；A06 kernel自动优化[实]；A07 feedback进化搜索[实,与B15异判]；A08 tuning持久化[实]；A09 测量回填[实]；A10 速度估算[部]；A11 模型推荐[实建议层]；A12 Drafter选择[部]；A13 context定档[实]；A14 draft自适应[实]；A15 专家bank放置[实]；A16 缓存淘汰[实]；A17 调度自适应[未]；A18 资源扩缩[部]；A19 历史记录[部,只记不用]；A20 历史结果库[实开发侧]；A21 健康告警[实开发侧]；A22 优化建议面[未]；A23 自动应用边界[部]；A24 未知处理[实]；A25 优化验证[部]；A26 参数扫描[未]；A27 回归检测总览[部]。
B01 ATIF经验[部]；B02 原始记录[部]；B03 Compaction反思[部]；B04 Observer[部禁用]；B05 Autopilot[部禁用]；B06 记忆文件[部脚手架]；B07 提取管线[部断裂]；B08 提取模型调用[未]；B09 Memory Ledger[未]；B10 记忆注入检索[未]；B11 Skills加载[部无宿主]；B12 Skills生命周期[未]；B13 内置Skill同步[实]；B14 候选管理[未]；B15 Feedback候选搜索[部未启用]；B16 评估门[未]；B17 Seismic评估[部]；B18 自动Policy[部]；B19 人工审批门[未]；B20 更新审批[部]；B21 发布promote[实]；B22 应用回滚[部]；B23 Shadow VCS[部关闭]；B24 配置回滚[部]；B25 进化追踪[部碎片]；B26 未知处置[部]。
分片 C 声称核查 C1–C14 不计入 53 条。
