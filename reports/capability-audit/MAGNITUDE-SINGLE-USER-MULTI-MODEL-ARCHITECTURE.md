# 单机单用户、多模型多任务并行架构契约

> 状态：架构决策 / 实施基线  
> 仓库：`czp3200-code/magnitude-next`  
> 依据分支基线：`fix/p3-reactor-teardown-lifecycle`  
> 依据提交：`b6c79991c2e4cbf7568fbf95569580719c7c9d2d`  
> 本文只固化目标约束、现状差距和验收标准；不把目标能力描述为已经实现。

## 1. 决策

系统采用：

**单机、单用户；允许多个独立模型、多个 Agent、多个任务和多个线程/进程并行运行；共享资源由明确的协调者管理；每个权威状态域保持单一写入所有者。**

“单机单用户”只限定部署和身份边界，不限制模型数量、任务数量、线程数量或进程数量。

这不是分布式系统，也不引入多租户账户体系。系统可以在一台机器上同时运行两个或更多彼此独立的模型实例，只要资源预算和后端能力允许。

## 2. 术语边界

| 概念 | 本架构中的含义 | 不代表什么 |
|---|---|---|
| 单机 | 一个主机拥有本地服务、数据和资源协调边界 | 不代表单进程 |
| 单用户 | 一个受信任的本地使用者/控制主体 | 不代表只有一个 Agent 或会话 |
| 多模型 | 多个独立模型实例可同时加载、驻留并接受推理任务 | 不代表每个模型必须占用独立 GPU |
| 多任务 | 多个会话、Agent、推理和后台任务可并行推进 | 不代表所有任务都同时占用计算设备 |
| 多线程/多进程 | 允许按执行边界使用线程、worker 和子进程 | 不代表可以无约束地产生执行单元 |
| 单写者 | 每个权威共享状态域有一个明确的逻辑写入所有者 | 不代表全系统只有一个线程写入或所有工作串行 |

## 3. 必须遵守的架构约束

### 3.1 模型与会话隔离

1. 每个模型实例有稳定且唯一的 instance ID，并绑定明确的模型身份、配置、设备分配和生命周期。
2. 每个模型实例拥有独立的 worker 生命周期；沿用“一 worker 一模型”的边界，不把不同模型塞进一个含混的共享状态机。
3. 会话上下文、KV 状态、取消信号、输出流、错误状态和资源租约必须可归属到具体模型实例及任务。
4. 模型 A 的取消、崩溃、卸载或重载，不得误取消、释放或污染模型 B 的状态和资源。
5. 允许不同模型使用不同 provider、参数和执行策略；不能用全局可变的“当前模型”状态隐式切换并覆盖并行任务。

### 3.2 并行执行与资源协调

1. 模型加载、准备、推理、文件读取、网络等待和后台维护任务可以并行。
2. 多模型可同时驻留；是否能在同一 GPU 上物理重叠执行，由后端能力和资源预算决定。
3. 设备、显存、系统内存、CPU、磁盘带宽等共享资源必须有统一、可观测的准入与预算协调，不能靠模型之间互相覆盖或隐式抢占。
4. 资源不足时必须采用明确策略：排队、限流、拒绝并给出可诊断原因，或按已声明策略回收真正空闲的实例。不得静默破坏正在使用的实例。
5. 调度应避免某一模型或任务长期饥饿；公平性、优先级、取消和超时语义必须明确。
6. 不要求每个模型同时执行 GPU kernel；要求不同模型的任务生命周期能够独立存在并由调度器正确推进。

### 3.3 单写者与数据一致性

1. “单写者”按状态域/聚合划分：每个权威状态域有一个逻辑 owner 或事务入口。
2. 单写者约束用于消除同一状态的竞争写入，不得扩展成全局大锁或全局串行执行。
3. 不同模型实例的私有状态可以由各自 owner 并行更新；互不冲突的任务可以并行提交。
4. 共享 SQLite 数据必须通过事务和明确的写入边界维护原子性；不能以“单用户”为由省略事务、并发控制或崩溃一致性。
5. 跨模型共享的账本、资源分配和全局事件序列必须由单一权威入口排序提交；提交顺序不能依赖模型返回的先后顺序。
6. 文件写入采用明确的所有权、原子替换和冲突检测；一个模型不得覆盖另一个模型尚未提交的产物。

### 3.4 用户与安全边界

1. 当前产品目标是单机单用户，不建设多租户、组织成员、跨用户数据隔离或远程集群控制平面。
2. 本地工具权限仍须受控；单用户不等于任意子进程、任意模型或任意工具天然可信。
3. 不为多模型并行引入不必要的分布式锁、远程协调服务或多节点一致性协议。

## 4. 当前源码现状与差距

以下是对依据提交的源码/审计记录核查所得，不是目标状态：

| 能力 | 当前证据 | 判断 |
|---|---|---|
| 单模型内多请求调度 | `inference/engine/scheduler/src/owner.rs` 的 Owner 管理一个 executor resource domain 内的逻辑请求；M1-01 B16/B18 记录调度策略和资源界 | 已有基础，但不等于跨模型调度 |
| 一 worker 一模型 | M1-01 C07/C09；worker 协议和生命周期按单模型组织 | 保留为模型隔离边界 |
| 多模型同时驻留 | `inference/service/server/src/residency/mod.rs` 的状态是 `Vacant / Loading / Ready / Releasing` 单一状态机；M1-04 记录 residency 至多一个 instance | **当前明确缺口** |
| 共享资源持有与退休证明 | residency worker 将 DeviceHold 与进程生命周期绑定，退休证明后才释放 | 可复用，但需要扩展到多个实例 |
| 多 Agent 产品接线 | M1-05 记录 `createCodingAgentSession` 无宿主调用方，task/spawn/advisor 等入口存在禁用项 | **产品级多 Agent 编排尚未完成** |
| 并发请求数量与背压 | M1-01 B18 记录无请求数硬上限，主要依赖 token/内存/发布队列等资源界 | 需要补齐明确准入上限和过载语义 |

因此必须区分：

- **当前已有**：单个模型实例内的多请求调度、worker 生命周期管理、设备资源持有和部分资源预算。
- **当前未证明/未实现**：两个不同模型实例同时驻留并独立接受推理、跨模型资源公平协调、产品路径上的多 Agent 并行编排。
- README 中“built for concurrent agents”或 scheduler 中多请求能力，不能单独作为“多模型同时驻留”的验收证据。

## 4.1 MMP-01 源码级核查补充

对 `inference/service/server/src/residency/mod.rs` 的逐段核查进一步确认：当前不是“已有多模型并发驻留，只缺文档”。

- 文件开头将其明确描述为 **singleton residency actor**。
- `ResidencyState`（约第 306 行）只有一个状态值：`Vacant / Loading / Ready / Releasing`；actor 持有一个 `state` 字段，而不是按 instance ID 索引的状态集合。
- `acquire`（约第 1017 行）遇到不同目标时会将 waiter 放入队列；当前 Ready 实例不会与新模型并列保留。
- `start_loading`（约第 1195 行）把单一 actor 状态切换为 `Loading`。
- `start_next_queued`（约第 1854 行）只有在当前状态为 `Vacant` 时才启动下一个加载；这形成了明确的单实例替换链。
- `snapshot`（约第 1928 行）只从当前单一状态产生一个 current instance，再与 terminals 合并；它不是多个活跃 Ready 实例的集合。
- 现有测试中，先 acquire `model-a` 再 acquire `model-b` 的用例验证的是 replacement 期间的 device demand 连续性，不是 A/B 同时驻留。

因此 MMP-01 的实际改造不是简单增加一个并发计数器：必须将 actor 内部的单状态机改成多实例生命周期集合，同时保留每个实例的退休证明、租约、加载合并、替换/停止和失败隔离语义。应先明确状态所有权与命令路由，再改动 API/快照和调用方。

## 5. 目标结构

```text
单一用户 / 本机控制面
        |
        v
任务与模型编排层
   |             |
   v             v
模型实例 A       模型实例 B       ... 模型实例 N
独立 worker      独立 worker
独立会话状态     独立会话状态
独立生命周期     独立生命周期
   |             |
   +------共享资源协调层------+
          设备/显存/内存预算
          准入/排队/公平调度
          取消/超时/过载语义
                    |
                    v
         按状态域划分的权威写入者
         SQLite 事务 / 事件账本 / 文件提交
```

共享资源协调层负责决定“谁可以使用多少资源、何时执行、何时等待或拒绝”；它不负责把所有模型推理变成串行任务。各模型 worker 仍然独立运行，资源协调只在真正共享的资源边界发生作用。

## 6. 必须补齐的实现任务

### MMP-01：多实例 Residency（最高优先）

- 将当前单一 `ResidencyState` 改为按 `ModelInstanceId` 管理的多实例状态集合。
- 每个实例独立经历 Vacant/Loading/Ready/Releasing/RetirementFailed 等生命周期；具体状态可按现有类型和所有权模型收敛。
- Acquire/lease/stop/snapshot/watch 必须显式指定实例或模型目标，不得隐式操作“当前唯一实例”。
- 同一模型的并发 acquire 应合并到同一加载过程；不同模型的加载不得互相覆盖。
- 资源不足时走资源协调策略，不得通过全局单例状态机偷偷替换正在使用的模型。

### MMP-02：共享设备与内存准入

- 将 DeviceHold、显存预算、系统内存预算与实例生命周期关联。
- 支持多个实例同时持有经验证的资源份额；总分配不得超过准入预算。
- 设备不支持并行执行时允许调度串行化 kernel/flight，但不能销毁另一个模型的驻留状态。
- 设备丢失、worker 退出和退休失败必须按实例隔离，并正确更新全局预算。

### MMP-03：跨模型调度与过载语义

- 明确每实例队列、全局队列及其优先级/公平策略。
- 为排队、加载、推理、取消和关闭建立有界等待/截止时间。
- 资源耗尽时返回可区分的 Overloaded/NotReady/DeviceUnavailable 等错误，避免无限等待和假 ready。
- 同时保护同一模型的请求公平性与不同模型之间的公平性。

### MMP-04：多模型端到端回归

至少覆盖：
1. 两个不同模型并行加载，最终 snapshot 同时包含两个 Ready instance。
2. 两个模型各自发起推理，两个响应流独立推进。
3. A 的 cancel/stop 不影响 B 的生成、lease、worker PID 和 DeviceHold。
4. A 的加载失败、worker 崩溃或退休失败不污染 B 的状态。
5. 总资源预算不足时，第三个实例按确定策略排队或拒绝，已有活跃实例不被误释放。
6. 同一模型多个会话仍能共享该模型的调度和 prefix cache，不发生跨模型 cache 污染。
7. 服务关闭时所有实例均有独立退休证明；任何未证明退休的资源继续保留/隔离。
8. 并发压力下 SQLite/账本/文件提交保持事务一致性，不丢事件、不重复提交、不静默覆盖。

### MMP-05：Agent/多任务产品接线

- 明确产品聊天、Agent runtime、外部 harness 与 inference worker 的实际调用边界。
- 只有在宿主接线、权限策略、任务取消和端到端测试齐备后，才把多 Agent 并行列为产品能力。
- 不以启用现有禁用开关代替完整接线和安全验证。

## 7. 实施顺序与门禁

1. **先完成 MMP-01 的源码级设计**：列出所有单实例假设、状态转移、所有权和调用点。
2. **再完成 MMP-02**：证明多实例 DeviceHold/预算不会超发，也不会提前释放。
3. **随后完成 MMP-03**：补充有界准入、公平调度、过载和超时语义。
4. **再完成 MMP-04**：先 CPU-only 确定性测试，再按受影响后端做最小硬件验证。
5. **最后完成 MMP-05**：按产品承诺接线 Agent，不把包内实现当作端到端功能。

每个生产改动必须在可运行 checkout 中完成窄范围编译/测试、Clippy 和准确 SHA 的 CI 验证。GitHub 源码浏览或文档提交不等于生产代码测试。不得为了实现多模型而削弱现有 worker 退休证明、资源隔离、G-03 安全门禁或冻结的 M1 审计基线。

## 8. 明确不做

- 不做多用户、多租户、组织/角色/账户系统。
- 不做多机集群、分布式调度、远程协调和分布式锁。
- 不做全局大锁或把所有模型/任务强制串行。
- 不把模型数量硬编码为 2；架构按资源预算支持 N 个实例，两个模型是最低并行验收场景。
- 不宣称所有硬件上都能物理并发执行 GPU kernel；验收的是多实例独立驻留、请求独立推进及正确资源仲裁。
- 不以多模型需求为由扩大当前 P0 安全修复范围。

## 9. 与现有 P0/P1 主线的关系

- G-03/G-04 仍按现有部署场景门禁推进；单用户本地场景不自动等同于多账户或外部监听场景。
- G-01/G-02/G-05/G-06/G-13 等可靠性任务与多模型并行直接相关：多实例必须有界排队、真实健康状态、可观测资源指标和可证明的关闭/退休。
- 本文不改变 M1 冻结审计基线，不修改生产源码，也不宣告任何 MMP 项目已实现。
- 当前分支在依据 SHA `b6c799991c2e4cbf7568fbf95569580719c7c9d2d` 上已有 G-03 Run 30 与 Phase A-2 Run 68 成功记录；后续生产变更仍必须针对各自新 SHA 独立验证，不得复用旧 SHA 的 CI 结果。

## 10. 本决策的验收定义

只有当 MMP-01 至 MMP-04 的生产实现和端到端测试通过，才可以说系统支持“单机单用户、多模型并行推理”。只有 MMP-05 也完成，才可以进一步声称产品具备多 Agent 并行协作能力。

**最终原则：单用户是身份边界，单机是部署边界；模型、任务和执行单元可以并行；共享状态有明确 owner，共享资源有统一协调，任何一个模型的故障都不能拖垮或污染其他模型。**

## 4.2 MMP-01 实施拆解：Residency actor 多实例化

源码核查显示，MMP-01 的核心改造边界是 `mod.rs` 的 actor，而不是 worker 进程协议：

### 现有关键结构

- `ModelResidency<D>` 目前只有一个 `state: ResidencyState<D::Resident>`、一个全局 `queue` 和一个 `idle: Option<ModelInstanceId>`。
- `ResidencyCommand` 已经携带 `instance_id`；`ResidencyNotification` 的多数变更事件也携带 `instance_id`。这为多实例事件路由提供了基础。
- `ResidencyLease`、`LeaseRelease`、`LoadCompletion`、`LoadGate`、worker retirement proof 都已按 instance ID 或单次 load sequence 关联，应优先保留其所有权模型。
- `ModelInstancesSnapshot` 已经是 instances 集合；当前 snapshot 只因 actor 内部单状态机而最多发布一个非终态实例。
- `EngineResidency` 的 `demand` 是一个跨加载/释放间隙持有的 `Arc<DeviceShare>`。它是 residency 对共享设备锁的生命周期占用，不是可以不经预算核算就无限复制的每模型配额。

### 目标内部结构

把当前单一状态替换为按稳定实例 ID 索引的状态集合，并保留显式的目标索引与排队策略：

```rust
struct ModelResidency<D: ModelResidencyDriver> {
    controller: D,
    instances: BTreeMap<ModelInstanceId, ResidencyState<D::Resident>>,
    target_index: HashMap<ResidencyTargetKey, ModelInstanceId>,
    queues: ...,
    terminals: Vec<ModelInstance>,
    revision: u64,
    next_lease_token: u64,
    ...
}
```

以上是结构意图，不是可直接粘贴的完整代码；`ResidencyTargetKey` 必须复用当前 `target_matches` 的配置兼容语义，不能只用 model_id，否则同一模型的配置切换和 Auto drafter 稳定键会发生错误合并。

### 必须逐一改造的方法

| 当前方法/状态 | 多实例化要求 |
|---|---|
| `publish_idle` / `idle` | 按实例维护空闲状态；driver 的 `resident_idle` 不能只记一个“最后空闲实例” |
| `publish_demand` / `demanded` | 从单状态判断改为集合级需求；仅所有 loading/ready/releasing/queued 需求结束时释放共享设备占用 |
| `handle` / `notify` | 以 instance_id 路由 LoadWorkerStarted、LoadProgress、AllocationObserved、LeaseReleased、ReleaseFinished、WorkerFailed 等事件；未知/已退休实例的迟到 worker 仍必须被终止并证明退休 |
| `acquire` / `reconcile_waiters` | 同目标请求合并到同一 Loading/Ready；不同目标不再通过替换当前 Ready 来互斥，但准入必须受全局资源预算控制 |
| `lease_exact` / `stop` | 只操作目标实例；停止 A 不得更改 B 的 leases、worker 或 DeviceHold |
| `release_idle_model` / `release_packages` | 对所有匹配实例分别判定；包删除前必须确认没有匹配实例仍在加载、服务或退休未证明 |
| `load_finished` / `release_finished` / `worker_failed` | 只完成对应实例状态；退休失败实例继续保留资源所有权，不能因另一实例状态变化被覆盖 |
| `idle_expired` / `start_next_queued` | 按实例定时和全局准入策略推进；不能因某个实例进入 Releasing 就错误阻塞或提前启动其他实例 |
| `snapshot` / `publish_current` | 发布所有非终态实例及必要终态记录；revision 单调递增，任何实例状态变化都产生 invalidation |
| `shutdown` | 对每个实例执行独立关闭；未证明退出的 worker 与 DeviceHold 必须继续被保留/隔离 |

### 安全实施顺序

1. 先补多实例 actor 的纯状态测试：两个不同 ID 的 Loading/Ready/Releasing 同时存在，事件只命中对应 ID；暂不放宽实际设备准入。
2. 将 actor 数据结构和命令路由改为多实例集合，先保留有界、保守的 admission policy，确保在资源协调未完成前不会超发 worker。
3. 将 package removal、idle release、shutdown 和 snapshot 改成集合语义，重点验证退休失败的实例不能被 map 删除或覆盖。
4. 再与 MMP-02 联合放开两个实例同时驻留；在资源预算证明完成前，不把“map 里能存两个状态”宣传为“两个模型已能安全同时加载”。
5. 最后补真实双模型 worker/HTTP 推理测试和 A/B 故障隔离测试。

### 当前实施环境限制

本轮通过 GitHub 文件接口完成了源码审查和架构文档提交，但当前执行环境没有仓库 checkout、Rust 工具链或本地测试运行器。不能据此声称已修改并验证生产 Rust 代码。生产改动应在可运行 checkout 中完成并通过准确 SHA 的编译、单测、Clippy 和 CI；本限制不能用源码浏览或文档提交替代。
