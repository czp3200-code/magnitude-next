# M1-02 Seismic 与设备执行能力审计记录

- 审计日期：2026-12-13
- 审计性质：只读源码审计 + 窄范围实测。未改生产源码、未建/删/切分支、未推 GitHub。
- 证据标准：沿用 M1-01——源码存在 ≠ 功能完整；测试存在 ≠ 通过；接口存在 ≠ 端到端可用；文档声称 ≠ 实现。不确定标待核实；需 GPU 的写未执行/待硬件验证，不拿 skip/空转算 pass。

## 0. 基线核实（2026-12-13 实查）

| 项 | 结果 |
|---|---|
| 仓库 | czp3200-code/magnitude-next |
| 云端分支 fix/p3-reactor-teardown-lifecycle HEAD | `9113db68602e9532b4134aded655bb80335718ea`（GitHub API 实查，与 M1-01 一致，未变化） |
| 本地克隆 HEAD / 工作区 | 同上 `9113db686`，干净 |
| 云端 main HEAD | `9f213694aca81dc14a5ed0c1ae740ff87e032c74` |
| CI | Phase A-2 在 `9113db686` 上 success；workflow 只 check+test `seismic-cuda` 与 `seismic-runtime`，其余 seismic crate 无 CI 覆盖 |
| 证据提交 SHA | 本记录全部结论对应 `9113db68602e9532b4134aded655bb80335718ea` |
| 审计机 | Linux VM，无 GPU，约 7.8 GB RAM；3090Ti 未到货。物理 GPU 路径全部待硬件验证 |

## 1. 实际模块结构

Seismic 位于 `inference/seismic/`，不是薄封装：自研语言 + 编译器 + 运行时 + 四后端，
合计约 51 万行 Rust（.rs 行数含注释与内嵌测试，2026-12-13 实测）：

| 子目录 | crate | .rs / 行 | 职责（据源码） |
|---|---|---|---|
| `lang/` | seismic-lang | 73 / 103,781 | Seismic 语言本体：parser、checker、registry、reference_math（验证用） |
| `runtime/` | seismic-runtime | 68 / 88,903 | 已准入工作的执行机：devices、native graph、workflow、pool、probes |
| `backends/` | seismic-{cpu,cuda,metal,vulkan} | 91 / 73,808 | 四后端（cuda 27,068 / vulkan 23,067 / metal 15,246 / cpu 8,427） |
| `compiler/` | seismic-compiler | 92 / 48,655 | CheckedModule→PreparedKernel 唯一制品 progression、solver 适配、feedback |
| `native-cpu/` | seismic-native-cpu | 19 / 26,337 | authored native kernel 库（GEMM/quant/repack），非 cpu 后端依赖 |
| `io/` | seismic-io | 33 / 20,952 | 权重文件读引擎（io_uring/O_DIRECT）、卷探针、Store、IoPlane |
| `collectives/` | seismic-collectives | 8 / 18,160 | 自研 AllReduce（无 NCCL） |
| `ir/` | seismic-ir | 19 / 16,122 | 权威 executable IR |
| `api/` | seismic | 10 / 11,436 | 门面：Devices/Device/Tensor/NativeGraph 重导出+组合，无第二实现 |
| `build/` | seismic-build | 3 / 10,801 | build.rs 侧 checked bundle 发射、typed 绑定生成 |
| `discovery/` | seismic-discovery | 26 / 9,879 | 聚合后端 describe + OS 主机报告、活采样 Status、pressure |
| `native-tests/` | —（publish=false） | 30 / 9,168 | 原生内核测试支撑 |
| `topology/` | seismic-topology | 11 / 6,159 | 纯规则建图：PhysicalDevice/Executor/Grant/TransferPath |
| `measure/` | seismic-measure | 10 / 5,596 | 计时会话、统计、成本线拟合、records |
| `memory/` | seismic-memory | 5 / 4,969 | 账本接口 Entry/Store/Charge/Tally、GranulePool、placement |
| `estimator/` | seismic-estimator(+metal) | 5 / 2,894 | 成本代数（纯模型层，无实测校准） |
| `hardware/` | 3 个独立 crate | 3 / 2,267 | **非 workspace member、未接线**的离线证据工具 |
| `threads/`+`threads-tokio/` | seismic-threads(-tokio) | 4 / 1,913 | 全进程线程/panic 政策唯一所有者（lint 强制） |
| `frontends/python/` | seismic-python | 1 / 874 | pyo3 前端，非 default-member、无生产调用方 |
| `cli/`、`corpus/`、`cpu-tiers/`、`native-library/`、`native-target/`、`examples/` | — | 约 5,500 | 薄检查工具、语料、支撑层 |

依赖方向：threads/cpu-tiers/io 为叶子；lang→ir→compiler；discovery 聚合后端；
collectives 直接依赖 CUDA 后端（非纯抽象）；runtime 依赖全部后端；
api 门面依赖 runtime/compiler/collectives/discovery 等。Engine 只应 import `seismic`
与 `seismic-build`（api 文件头自述）；Engine 实际依赖 seismic + collectives + io + threads。

## 2. 核心调用链

```
Engine/Service → seismic api: Devices::discover(paths)
  → runtime devices → discovery Inventory::discover → gather（各后端 topology::describe
    + host_reports + Windows DXGI）→ topology::build → 不可变 DeviceTopology（逐台 Availability）
  → Devices::open_in(id, options, stores)（账本注入；不同 store/账本重开报错；不替代设备）
    → runtime backends::OpenedKind{Cpu,Metal,Cuda,Vulkan} 分发
  → 执行两路线：
    planned/workflow（Cpu/Metal/Cuda）：lang checked → compiler PreparedKernel
      → AdmittedRun::submit → CompletionOwner（drop 未解决先同步，panic 泄漏 fail-closed）
    native graph（四后端，Vulkan 仅此路线）：CompiledWholeStep::launch
      = 1×cuGraphLaunch + 1×cuEventRecord → PendingWholeStepSubmission（F1）
      → finish_ok + mark_handed_off → NativeGraphCompletion；WholeStepTracker hazard 互斥
  → CUDA 后端内：DirectBatch/whole-step issuance 相位机 + MemoryGate（host-gated flight 协调）
  → 完成/取消/故障：flight retire、quarantine 隔离、账本 Charge drop 归还
```

调度不在 Seismic：seismic-runtime 无请求级 scheduler，调度在 Engine（M1-01 B16）；
runtime 自述不做 placement 推断、不选备选、不在调用时编译。

## 3. 能力清单总览

共 **34** 条独立记录（D01–D14 后端与 driver；E01–E12 发现/拓扑/内存/runtime/边界；
F01–F08 collectives/io/语言栈/量化/异构）：

| 实现状态 | 条数 |
|---|---|
| 已实现 | 24 |
| 部分实现 | 7（D05、D12、E05、F01、F06、F07、F08） |
| 未发现 | 3（D09 内 Vulkan planned 路线、E10 温度/功耗/利用率监控、F02 非 AllReduce 集合通信） |
| 待核实（整条） | 0；多条含待核实子项，见各条与第 6 节 |

测试状态口径：除第 5 节实测外均为未执行（仅清点）。GPU 后端测试的门控方式是
运行时探测——无设备时打印并返回（**空转通过**），`SEISMIC_TEST_BACKEND` 选中时
无设备才 panic；因此无 GPU 机器上「测试通过」不证明硬件路径跑过。

---

## 4. 能力记录

路径相对 `inference/seismic/`（engine 侧注明全路径）；行号为基线 SHA 下约数。
每条字段：领域｜状态｜源码｜调用链｜测试（位置；状态）｜约束/失败｜可信度。证据提交均为基线 SHA。

### D. 后端与 driver 层

**D01 后端清单与构建依赖**｜计算｜已实现｜`backends/{cpu,cuda,metal,vulkan}` 四后端均真实实现（全仓无 `todo!`/`unimplemented!`）；后端 crate 自身无 features，门控在依赖方（runtime 中 vulkan optional+coverage、非 macOS 必选；metal 靠 crate 内 cfg 变空）｜runtime `backends.rs` 封闭枚举分发｜测试清点见 D14｜**四后端均不需要外部 SDK/toolkit**：CUDA driver 与自带 NVRTC 12.9 运行时动态加载（`cuda/src/driver.rs:430-460`、`nvrtc.rs:90-196`），Vulkan loader 动态加载 + 静态 glslang/spirv-tools（其构建是否需 C++ 工具链待核实），Metal 用 OS 编译器（链接是否需 Xcode SDK 待核实），CPU 用 Cranelift 0.125.4 JIT。无驱动主机可编译、发现时才失败｜源码支持

**D02 CUDA driver ABI 层**｜计算｜已实现｜`backends/cuda/src/driver.rs`（4,949 行）+ `enqueue.rs`（163，唯一入队途径）；`Driver::load()` OnceLock 动态加载，必需符号缺失即失败、可选符号使用点报错｜每 ordinal 一个 primary context（`Context::retain:841`），`enter()` 线程本地切换+guard 恢复；非阻塞 stream、高优先级变体、pooled blocking event、Windows WDDM flush（cuStreamQuery）；EventPool 预热 256+256、上限 512/类｜cuda 141 个 #[test]（3 ignored 为 graph_cost 探针）；本轮实测见第 5 节｜准入 sm_80+ 且 driver API ≥12000（`profile.rs:232 admit_device`）；wrapper 前置条件违反即本 crate bug｜源码支持 + 部分已验证（CPU-only 测试）

**D03 CUDA 错误保留与分类**｜计算/可观测性｜已实现｜`DriverError{operation,code,description}`（driver.rs:674）经 `cuGetErrorString` 填充，原始三元组全程保留；`is_device_loss/is_busy/is_terminal_device_loss` 分类表（688-733）；`EventQueryOutcome::{Complete,Pending,DeviceLost,UnknownError}`（31-36），`classify_event_query` 仅 terminal loss 归 DeviceLost、其余 UnknownError 保留原错误——不再把任意错误当完成证明｜DirectBatch 三处 `release_when(classify_event_query)` 注册（direct.rs:2632,2855,3012,3088）；EventPool 回收同分类，UnknownError 时 event 不回收不销毁｜driver.rs:4516 起约 11 个分类/MemoryGate 测试，CPU-only；**本轮实测通过（138 内）**｜向上映射 ExecutionError 四类｜**已验证（CPU-only 部分）**+源码支持

**D04 SubmittingUnknown quarantine（P3）**｜计算/资源管理｜已实现｜`WholeStepIssuance` 原子相位机 Prepared→SubmittingUnknown→IssuedUnfenced→FencedInFlight→HandedOff/NotSubmitted（direct.rs:304，未知值 fail-closed 解码为 SubmittingUnknown）；`launch_whole_step_no_sync:2915` 调 driver 前先 mark，OutcomeUnknown 按已提交处理、不做 stream synchronize；`BackendIssuedResources` Drop（476）把 GraphExec 移入进程级 `QUARANTINED_EXECS` 永不销毁、host-gated guard 走 quarantine_uncertain、event forget｜runtime CompiledWholeStep::launch→后端 whole-step｜direct.rs:4773-5459 P2–P8 unwind 矩阵（Sentinel，CPU-only）；**本轮实测通过**｜注入点 test-only，生产不构造；物理 graph launch 行为待硬件验证｜**已验证（CPU-only）**+源码支持

**D05 Graph launch 双入口不一致**｜计算｜**部分实现**｜新 `GraphExec::launch_with_outcome:3456` 区分 NotSubmitted/OutcomeUnknown；旧 `launch:3472` 只返回 DriverError。`DirectBatch::replay:2821`、graph_cost 探针、peer graph（peer.rs:1451）仍用旧入口｜replay 出错时直接普通 drop host-gated guard、exec 未入 replayed——若错误实为 OutcomeUnknown 且图已提交，host-gated 记账被提前释放，**未获得 P3 quarantine 语义**｜无针对性测试发现｜是否为已知取舍待核实；这是本轮最明确的残余缺口｜源码支持

**D06 MemoryGate 持久故障与隔离**｜资源管理｜已实现｜`MemoryGateState`（driver.rs:68）：fault 只记首故障（flight_id+原始 DriverError）永不清除；UnknownError/poll panic/retired drop panic/quarantine_uncertain 均触发，flight/permit 进 quarantine 永不 poll/drop，`active_host_gated` 故意保持非零，`faulted` 只置不清。按 ordinal 共享、跨 context 存活｜分配/graph instantiate/module/registered/peer/direct 全部生产调用点传播 `?`（清单见审计底稿）；waiter 循环顶查 fault 返回同一错误；release_when 唤醒 waiter 转 200µs 轮询 prune｜driver.rs 约 11 测试 + direct.rs:4979 跨层 waiter 测试；**本轮实测通过**｜**leak 优先于 use-after-free/deadlock；进程内无 reset/恢复路径**，gate 故障后该设备内存变更永久失效、只能重启进程（上层重开策略未查，待核实）。仍 infallible 的只有 Drop/teardown/观测路径，以 leak 换安全｜**已验证（CPU-only）**+源码支持

**D07 MemoryGate 锁外单 poller 轮询**｜资源管理｜已实现｜`prune_deferred:145` 单 poller claim，poll 回调与 retired owner drop 在 mutex 外执行；本批 Pending 不重 poll（防忙自旋），只处理 poll 期间新到 flight 且保序；poll/drop panic 以 catch_unwind 转故障隔离；`changing_memory` 仅有 deferred/poller 时 200µs 超时轮询、否则 Condvar 无限等｜release_when/changing_memory 入口｜并发单 poller、重入不死锁、panic 释放 claim 等测试；**本轮实测通过**｜旧忙轮询/停放死锁结构上已消除｜**已验证（CPU-only）**

**D08 CPU 后端**｜计算｜已实现（capability 内核面部分）｜与 CUDA/Metal 同级 planned 后端（PhysicalDialect+native_compiler+NativeExecutor，`cpu/src/lib.rs:80`），runtime `open_host` 正式接线；同步执行，submit 返回已完成；workgroup 切分、team barrier、per-team scratch 计账；Workers 池进程共享、Linux 绑物理核、job panic 捕获后在提交者线程 resume 且 pool 可复用；Cranelift 严格 FP，SimdTier 128/256/512 探测（AVX2/AVX512/NEON）｜runtime OpenedKind::Cpu；native-cpu 是 authored kernel 库、**非 cpu 后端依赖**，经 NativeSteps/run_native 在同一 pool 跑，只共享 cpu-tiers｜cpu 26 个 #[test]（1 ignored 测量）；本轮未执行｜无 capability intrinsics（空枚举，portable 兜底）；仅独立 launch、无 cooperative；workgroup 线程数超参与者 panic；scratch 增长失败是唯一 typed LaunchFailure，其余不变量违反 panic；scratch 只增不减｜源码支持

**D09 Metal 后端**｜计算｜已实现（双路线）；**Vulkan planned 路线未发现**｜Metal 15,246 行：planned（render.rs MSL 发射、capability registry subgroup/matrix、MetalExecutor）+ direct（DirectBatch/SharedEvent）；residency sets/declared 双模式。Vulkan 23,067 行仅 direct（GLSL→SPIR-V formation/uniformity/seal、timeline semaphore、DirectGraph），lib.rs:1 明言无 compiler target，runtime 侧 PreparedKind 等枚举无 Vulkan 变体｜runtime backends.rs:301 Metal、371 Vulkan native 专用接线｜metal 79 个 #[test]（4 ignored 微基准，非 macOS 整 crate 为空零测试）；vulkan 100 个（2 ignored 测量，formation/seal 等离线测试无需 GPU）；本轮均未执行｜Metal 无 graph replay 等价物、无 peer/collectives、无 MemoryGate 类机制、**无持久设备丢失状态**（每次提交独立报错、后续不 fail-fast）；Vulkan 准入 1.3+floor 检查；两者硬件完整性未验证｜源码支持

**D10 设备丢失语义（Vulkan 最完整）**｜计算/资源管理｜已实现｜Vulkan `Inner::lost: OnceLock` 持久首故障，`vk()` 入口 check_lost fail-fast，DEVICE_LOST 时唤醒全部 waiter；Inner Drop 非 lost 先 device_wait_idle 再按序销毁，lost 跳过 wait 直接销毁；staging 销毁前 timeline 确认、非 DeviceLost 失败跳过销毁防 UAF。CUDA 靠 MemoryGate 永久故障+quarantine。CPU 无设备故障概念，Workers Drop join 失败 expect｜各后端 executor/device 层｜vulkan device 19 测试等；未执行｜Drop 普遍 best-effort：CUDA 各对象 Drop 在 enter/changing_memory 失败时跳过 driver 销毁（leak）、destroy 返回码不检查；残余 panic 面：`ChangingMemoryGuard::drop` 对 poisoned mutex 用 expect（driver.rs:294，与其它路径 into_inner 不一致，unwind 中再 panic 有 abort 风险）、EventPool 多处锁 expect、Vulkan Inner Drop 锁 expect｜源码支持

**D11 多 GPU（后端侧）**｜计算/资源管理｜已实现（CUDA）；Vulkan/Metal 仅多实例｜CUDA 每 ordinal 独立 Context/Device、MemoryGate 按 ordinal 隔离（一卡故障不污染他卡 gate，QUARANTINED_EXECS 为进程级）；peer 层完整：can_access/enable、memcpy_peer_async、portable mapped+alias、PeerStream/Event/Buffer/Module/Graph。Vulkan 按 UUID 开单逻辑设备、后端内无 peer/external memory 原语；Metal 枚举全部设备但 runtime 只开 system default；CPU 单 host 设备｜collectives 依赖 CUDA peer 原语建 ring（F01）｜peer 1 测试 + collectives 硬件测试；未执行、需多 GPU｜无 NCCL 依赖（自研 ring）｜源码支持

**D12 故障后恢复**｜服务/资源管理｜**部分实现**（隔离已实现，恢复未发现）｜MemoryGate 无 reset、quarantine 永不释放、registered/peer 映射页不 unmap、Metal 无持久丢失状态、Vulkan lost 后 fail-fast 无重开。进程内恢复路径在后端层未发现；上层设备重开/进程重启策略属 M1-04，未查｜—｜—｜fail-closed 取舍明确；恢复靠重启进程（推断自无 reset 入口，非实测）｜源码支持

**D13 后端准入门槛**｜计算｜已实现｜CUDA sm_80+driver API≥12000；Vulkan 1.3+floor；Metal stage-boundary timestamp 等；CPU 64 位+Cranelift 宿主后端+指令集层级（无可用 tier→Unavailable 给所需特性）｜discovery gather→topology Availability｜profile/device_info 测试；未执行｜3090Ti（sm_86）满足 CUDA 门槛为规格推断，待硬件验证｜源码支持

**D14 后端测试清点**｜可观测性｜已实现（清点口径）｜cpu 26（1 ignored）/ cuda 141（3 ignored）/ metal 79（4 ignored）/ vulkan 100（2 ignored）；GPU 门控为运行时探测空转、非 #[ignore]（D 节首注）；metal_device 直接 unwrap，macOS 无 Metal 时会失败｜—｜cuda lib 本轮实测 138/0/3（第 5 节）；其余未执行｜测试存在≠硬件跑过｜已验证（清点+实测部分）

### E. 发现、拓扑、内存、runtime 与边界

**E01 主 API 门面**｜服务/计算｜已实现｜`api/src/lib.rs`（7,213 行）重导出+组合，自述无第二实现、不暴露 PlanSpace/solver 决策/原始后端 buffer；核心 `Devices`（discover/resolve 不替代/open/open_in 账本注入/probe/status/graph_cost）、`Device`、`Charges`（每次分配必带、不可 Clone）、Tensor/Kernel/NativeGraph/Timeline/Workflow/FlightRing/Pool｜Engine/Service→api→runtime→后端枚举｜api 22 个 #[test]；未执行｜不同 artifact store/账本重开报错；Charges::tally 账本模式 panic、none 模式分配 panic；open_in stores 覆盖完整性校验点待核实｜源码支持

**E02 设备发现**｜资源管理｜已实现｜discovery 不直接枚举 GPU：聚合后端 `topology::describe` + host_reports + Windows DXGI adapters，topology 纯规则建图；`Inventory::refresh` 内容不变保留修订号。CUDA 报告含 UUID/LUID/驱动/admission/total/usable/integrated/L2/peers；Metal 能力探针编译型、结果走 artifact store；Vulkan 句柄按 UUID 存供 status；CPU 恒合成 HostCpu、可用性由指令集 tier 定。macOS 无 Vulkan（不支持 MoltenVK，给 diagnostic）｜Devices::discover→runtime→Inventory::discover→gather→topology::build｜discovery 101、topology 47 个测试；topology 本轮实测 47/47（第 5 节）｜仅两类致命发现错误：volume 识别失败、host page 读不到；其余逐台降级｜源码支持 + topology 已验证

**E03 软件设备与同卡合并**｜资源管理｜已实现｜软件 Vulkan（lavapipe 等）**不排除、降级归类**为 host 的 executor，不建物理设备、不拥显存 store，可用性仍由 floor 定（fixture 中 lavapipe 因缺扩展 Unavailable）；同物理 GPU 的 CUDA/Vulkan 视图按 UUID 合并，内存归属投票定案、分歧→Undecided 且 Unavailable 给原因｜topology/reports.rs:363 建图规则｜`a_software_vulkan_device_is_an_executor_of_the_host` 等；topology 实测内｜Engine 设备选择排除软件 Vulkan 是上层策略（M1-01 B01），Seismic 层保留可见｜源码支持

**E04 逐台不可用原因**｜资源管理/可观测性｜已实现｜`Availability::Unavailable{reason}` 保留 admission/floor 首个缺失项、usable 查询失败、placement 失败、CPU 指令集下限、undecided 等；枚举级问题进 diagnostics；打开 Unavailable 返回 OpenError 带 selector+reason、不替代｜discovery→topology→Devices::open｜topology tests 含 placement 失败断言；实测内｜—｜源码支持

**E05 拓扑采集**｜资源管理｜**部分实现**｜处理器/NUMA 真采：Linux sysfs node/cpulist/siblings（不全退化单节点）、Windows GetLogicalProcessorInformationEx、macOS sysctl perflevel；GPU NUMA 亲和仅 Linux 真采（PCI 位置读 sysfs numa_node），**Windows/macOS device_node 是 stub 恒返回 Any**；互联只采 CUDA peer 能力并**启发式推断**分类（native atomic→NvLink、无→PcieP2p、不可达→HostStaged），无 NVLink 拓扑/PCIe 宽度速率采集；非 CUDA GPU 对一律 HostStaged；TransferPath 规则合成非实测带宽（实测在 collectives measure_links）；静态信息含 CPU 型号/缓存/OS build/固件身份/limits/kinds/WDDM 标记｜gather→reports 建图｜discovery linux 32/macos 19/windows 13 fixture 测试；未执行｜io/fabric 拓扑模型未见外部构造调用，疑似未接线（待核实）｜源码支持

**E06 显存/内存统计**｜资源管理/可观测性｜已实现｜三层：静态容量（host RAM 各 OS 来源、CUDA cuDeviceTotalMem、Vulkan heap、Metal working set、DXGI dedicated，多报告取最小、带 ReportedBy 来源）；Grant（CUDA usable=NVML total−reserve−本进程占用、回退 cuMemGetInfo、WDDM 被 DXGI budget 封顶；Vulkan heap budget 封顶；Metal wired grant）；活采样 Status（Vulkan budget−usage 归因、Metal working set−已分配、CUDA free 与 DXGI 取 min；逐项 Result 不整体失败）。Host 活采样深：Linux PSI+cgroup v2 pressure、cgroup v1/v2 limits、cold/evicted pages，pressure 事件唤醒｜Inventory::sample→discovery/status.rs｜status 归因测试、discovery pressure 8 测试；未执行｜Windows 不读 NVML；NVML 只用内存面（见 E10）｜源码支持

**E07 预算/账本**｜资源管理｜已实现｜Seismic 不记账、账本归嵌入方：`memory/src/entry.rs` Entry/Store trait（take 准入可拒、took 事后永不拒、freed、change 线程内守卫）、Charge RAII 归还、CarvableCharge 切分、Backed 绑定 OS 效应与记账；内置 Tally unbounded/limited、CAS 检查超限 Refused 不分配、took 可破限、多 free panic；GranulePool 块子分配+fence 回收、placement arena 放置。预算数值由 Engine ledger 定（不在 seismic）｜Devices::open_in 注入 stores→runtime Charges→后端分配；与 MemoryGate 无直接关系（charge 先准入、后端分配再过 gate，gate 故障以 DriverError 上抛）｜memory 40 测试；**本轮实测 40/40**｜Charges::none 分配 panic｜**已验证（memory crate）**+源码支持

**E08 runtime 提交/完成模型**｜计算｜已实现｜workflow：descriptor 绑定→graph 级原子准入→AdmittedRun::submit 逐节点发行（部分失败同步收尾已发行）→SubmittedRun 消费式完成；CompletionOwner drop 未解决先同步、完成 panic 泄漏 fail-closed。native：CompiledWholeStep::launch 一次 graph launch+event record，WholeStepTracker O(1) hazard 互斥、quarantine 后冲突访问快速失败。FlightRing host 复用环：条目复用时上次工作未完成则 panic 不等待，shrink 中 in-flight 进 retiring、错误延迟抛出｜Engine→api→runtime execution/native→后端｜runtime 429 个 #[test]；**本轮未执行**（编译超时，第 5 节）｜runtime 无请求级 scheduler；Vulkan 无 workflow 路径（D09）｜源码支持

**E09 F1 pending owner / F3 host guard（runtime 侧）**｜计算/资源管理｜已实现｜`PendingWholeStepSubmission`（native/graph.rs:8751）：后端成功后立即接管、armed Drop 故意泄漏不跑终局同步 Drop、convert 保 pending、finish_ok+mark_handed_off 后才交终局所有者、交接失败 quarantine 返回 SubmissionFailed；CallerGuard 按 phase 决定放行/quarantine。`WholeStepHostGuard::drop`（driver.rs:547）永不 panic：锁毒化 fail-closed 记录终端 quarantine、唤醒 waiter、保留 host 计数；计数下溢同理｜CompiledWholeStep::launch 交接窗口｜p10/p11 unwind 测试、f3 子进程不 abort 测试；未执行（runtime 编译超时）｜tracker 其他入口对毒化锁仍 expect panic（有意分工，毒化后新 acquire panic 而非返错，记录在案）｜源码支持

**E10 温度/功耗/利用率监控**｜可观测性｜**未发现**｜全 seismic 树无 temperature/thermal/watts/GPU utilization 采集；NVML 只用内存面（GetMemoryInfo+进程占用），Windows 不读；measure/clock 是靠工作量顶时钟计时、非读传感器。有的监控是内存面（E06）、卷 I/O 记账、链路曲线、OTel 软件遥测｜—｜grep 证据｜热/功耗节流感知无数据源，明确缺口非待核实｜源码支持

**E11 worker/daemon 边界接口**｜服务｜已实现（接口面；细节 M1-04）｜worker/server 进程内直接链接 seismic（非 IPC）：Devices::discover、Inventory::discover、open_in 经 Engine DeviceLedgers、账本 Entry/Store 由 Engine 实现注入；线程份额 set_share 交接（server background、worker 全份额）；探针子进程 serve_probe_if_asked 须在 main 最前面、load 永不触发 probe；评估路径只读拓扑不打开设备｜service/server、engine/worker→seismic api｜—（M1-04 展开）｜—｜源码支持

**E12 线程与 panic 政策**｜计算/服务｜已实现｜seismic-threads 全进程唯一所有者，workspace lint disallowed_methods=deny 强制；share 一次性、quota 含 affinity+cgroup、STACK_BYTES 9MiB 有推导；panic=不变量违反：无人等待线程 panic 直接终止进程不 unwind，有人等待随等待者语义，recoverable/测试才 unwind 交付 Panic。threads-tokio 唯一 Tokio runtime 构造点，单列 crate 防依赖污染｜全仓 spawn 汇聚；service/server、catalog-tool、engine/cli 用 tokio 面｜threads 14、threads-tokio 2（含子进程信号 6 abort 验证）；未执行｜—｜源码支持

### F. Collectives、IO、语言栈与量化可执行集

**F01 Collectives AllReduce**｜计算｜**部分实现**（真实现、范围窄）｜自研无 NCCL，8 文件/18,160 行；形态 Local(P=1 零分配)/Cuda（自研 kernel+graph 捕获重放+barrier 嵌入 whole-step+pipelined copy 分块）/HostStagedCrossBackend（Vulkan 及混合，pinned staging+timeline）；确定性 FP32 rank 序累加、wire 精度可选、Overwrite/AddResidual；measure_links 实测 pairwise 曲线持久化供成本模型，Engine mesh 构造 group｜Engine execution→collectives→CUDA peer/host staging｜67 测试含 8 个真硬件（bit-exact、graph replay 1000 步等）；未执行、需多 GPU｜**DirectP2p 注释明示 "Unverified on hardware"**（Wave 0 只测 HostStaged）；多处 unsafe 裸指针接口靠调用方契约；FailedRankDisposition 语义待核实｜源码支持

**F02 非 AllReduce 集合通信**｜计算｜**未发现**｜无 all_gather/reduce_scatter/broadcast/send-recv；只有 AllReduce(SUM)｜—｜grep 证据｜多卡张量并行若需其他原语须新做（是否需要属产品决策）｜源码支持

**F03 IO 读引擎**｜资源管理/计算｜已实现｜每 volume 一条 link、Want（deadline+value）分级排序、128KiB coalescing、按曲线切 piece 控深度、Handle drop 取消未启动、失败 piece 只失败其 range 并逐 range 重读；平台读 Linux O_DIRECT+pread 与自研 io_uring（setup 失败回退 pread 池）、macOS F_NOCACHE、Windows NO_BUFFERING+OVERLAPPED；直读被拒降级 cached 并丢页；卷探针实测 rate/depth 曲线；Store 多进程共享发布/锁/淘汰/租约；IoPlane 跨设备传输准入记账（Engine expert copies 生产使用）｜Engine artifacts 以 OpenFile/Reader 读 GGUF；runtime artifacts/measure 经 Store 落盘｜io 138 个 #[test]；**本轮实测 116 过/2 失败**（第 5 节，page-cache 驻留断言，疑环境问题待定性）｜fabric 拓扑模型未见外部构造（E05）｜源码支持 + 部分已验证

**F04 语言栈 lang/compiler/ir**｜计算｜已实现（生产主干）｜lang 103,781 行/597 测试：parser、类型效果 checker、CheckedModule 不透明边界、registry、reference_math 仅验证；compiler 48,655/221：唯一制品 progression、solver 适配、feedback 实测调优、graph_cost；ir 16,122/55：权威 executable IR。被 runtime/api/三后端真实依赖（Vulkan 只依赖 compiler+lang，与 native-only 一致）｜kernels .seismic→build 发射→compiler→后端 PreparedKernel｜测试仅清点、未执行｜正确性/性能未独立验证；属源码结构证据｜源码支持

**F05 estimator/measure/build**｜计算/可观测性｜已实现｜estimator 纯成本代数（无实测校准，校准在 measure/feedback），被 compiler 与三后端在候选选择内真实使用；measure 计时会话/统计（anytime-valid 区间+paired sign test）/成本线，被 api/runtime/collectives/engine cost-model 依赖；build 生成 checked bundle+typed 绑定（契约自述 frozen），被 kernels 以 build-dependency 使用｜编译期与调优期｜estimator 19、measure 46、build 40 测试；未执行｜—｜源码支持

**F06 cli/python 前端/hardware**｜服务｜**部分实现**（可用但未接线）｜seismic-cli 92 行只到 checked-module 边界、无测试；seismic-python pyo3 前端经 api dynamic 面、非 default-member、无生产调用方、README 自述 workload blockers；hardware 三 crate 非 workspace member、无生产依赖，README 明示输出是观察非生产 profile、无完整 qualified objective｜无生产调用链｜cli 0、python 0 Rust 测试、hardware 8；未执行｜不要把 hardware 数字当生产 profile｜源码支持

**F07 量化可执行集（M1-01 A08 回填）**｜模型/计算｜**部分实现**→结论明确：**29/36 可驻留导入，7 种明确拒绝**｜解析集 ggml Encoding 36 种；拒绝逻辑不在 executor：`UnsupportedReason::WeightTypes` 在 engine/artifacts support.rs，未知 type id 与「已知 encoding 无导入」两条路径，分类函数 held_storage/scaled_source_element（engine/executor planning/weights.rs:5443/5480）为 planning/admission 共用唯一分类；注册表 GGUF_SOURCES 28 条/26 种 packed encoding（F8_E4M3 占 3 条 grid 变体）+ F32/F16/BF16 dense = 29 可导入；**Q8_1、Q8_K、I8、I16、I32、I64、F64 明确拒绝**。kernel 证据：Vulkan 最硬（dense.seismic DECODED 硬门 + producers 声明 + forms 测试断言全部 rows16 packed 可解码，探针实测 26 种 packed 在五种 layout 转换全存在）；CUDA 有逐格式生成测试套件（mma16 resident layout）；Metal/CPU 逐格式套件是 rows16、resident layout（rows32/rows8）只有泛型 kernel 证据。矩阵见第 6 节注｜assessment unsupported_weights→held_storage→registry gguf_source（行宽须 packet 倍数）→resident→各后端 projection kernel｜assessment_boundary 计数测试、import_residency 参考解码对照、cuda_projection 逐格式套件；均未执行（无 GPU）｜F8_E4M3 仅带注册 companion grid（UE8M0 1×32/32×32、F32 128×128）可导入，无 grid/未注册 tile 拒绝，I8 只是 grid 载体；NVFP4 自带块 scale+可选 per-tensor 二级因子；operand recipe 仅 NVFP4/F8 有 W4A4/W8A8 类转换、哪后端否决待核实（矩阵只评 Rounded）｜源码支持（驻留集确凿）/待硬件验证（解码数值）

**F08 异构执行**｜计算｜**部分实现**｜单模型跨后端异构靠 collectives HostStagedCrossBackend（CUDA+Vulkan 混合 AllReduce）与 topology TransferPath 模型；后端内无跨后端共享原语（Vulkan/Metal 无 peer），多卡异构只能上层多实例+host 中转（上层是否如此未查）｜Engine mesh→collectives｜collectives 硬件测试；未执行｜DirectP2p 未硬件验证（F01）｜源码支持

## 5. 测试证据（本轮实测，2026-12-13，审计机无 GPU）

命令均在 `inference/` 下、`--locked --lib`、CARGO_BUILD_JOBS=2：

| 命令 | 结果 |
|---|---|
| `cargo test -p seismic-cuda --lib` | **138 passed / 0 failed / 3 ignored**（ignored 为 graph_cost 探针，需 GPU，不算 pass） |
| `cargo test -p seismic-topology --lib` | **47 passed / 0 failed / 0 ignored** |
| `cargo test -p seismic-memory --lib` | **40 passed / 0 failed / 0 ignored** |
| `cargo test -p seismic-io --lib` | 116 passed / **2 failed** / 0 ignored（exit 101） |
| `cargo test -p seismic-runtime --lib` | **未完成，测试未执行**：两次尝试均卡在编译 seismic-native-cpu（opt-level=3 大 SIMD crate），第二次 timeout 1500s 到期，无 test result |

判读（如实，不夸大）：
- cuda/topology/memory 三 crate lib 测试本轮实测全过；cuda 的 138 含 MemoryGate/
  P2–P8 注入矩阵等 CPU-only 用例，硬件路径用例无 GPU 时空转、未真正跑过。
- seismic-io 2 个失败（`a_cached_read_keeps_its_pages`、
  `an_evicted_file_is_read_from_storage`）均为 page-cache 驻留断言，单跑可复现；
  疑似本 VM 文件系统不按预期丢页的环境问题，未证实是代码缺陷，标**待定性**。
- seismic-runtime 429 个测试本轮未执行（编译资源不足）；CI 覆盖 runtime，
  且 CI 在基线 SHA 上 success——但 CI 环境与命令细节（不带 --lib）与本机不同，
  本记录只记 CI 结论为外部证据，不冒充本机实测。
- 其余 seismic crate（lang 597、compiler 221、discovery 101、vulkan 100、
  metal 79、collectives 67、ir 55、measure 46、build 40、cpu 26、api 22 等，
  grep 计数）本轮未执行，CI 亦不覆盖，通过状态待核实。

## 6. 量化可执行集矩阵（F07 展开）

✓=有 kernel 证据可执行（Rounded/W4A16 类）；✗=明确拒绝（WeightTypes）。
全部 ✓ 受行宽为 packet 倍数约束；CUDA/Metal/Vulkan 本机无 GPU 未实测运行；
Metal/CPU 的 ✓ 为泛型 kernel + rows16 逐格式套件证据，resident layout
（rows32/rows8）无逐格式套件。

| Encoding | resident 形态 | CUDA | CPU | Metal | Vulkan |
|---|---|---|---|---|---|
| F32 / F16 / BF16 | dense | ✓ | ✓ | ✓ | ✓ |
| Q4_0/Q4_1/Q5_0/Q5_1/Q8_0 | q4g32s/q4g32/q5g32s/q5g32/q8g32s | ✓ | ✓ | ✓ | ✓ |
| Q2_K/Q3_K/Q4_K/Q5_K/Q6_K | q2k/q3k/q4k/q5k/q6k | ✓ | ✓ | ✓ | ✓ |
| IQ2_XXS/IQ2_XS/IQ3_XXS/IQ1_S/IQ4_NL/IQ3_S/IQ2_S/IQ4_XS/IQ1_M | iq 系列 | ✓ | ✓ | ✓ | ✓ |
| TQ1_0/TQ2_0 | q2g256 | ✓ | ✓ | ✓ | ✓ |
| MXFP4/NVFP4 | mxfp4g32/nvfp4g16 | ✓ | ✓ | ✓ | ✓ |
| Q1_0/Q2_0 | q1g128/q2g64 | ✓ | ✓ | ✓ | ✓ |
| F8_E4M3 | mxfp8g32/fp8g128 | ✓¹ | ✓¹ | ✓¹ | ✓¹ |
| Q8_1/Q8_K/I8/I16/I32/I64/F64 | 无 | ✗ | ✗ | ✗ | ✗ |

¹ 仅带注册 companion grid 时；无 grid/未注册 tile 明确拒绝。

## 7. 已知限制与未解决问题

1. **`DirectBatch::replay` 未获 P3 quarantine 语义**（D05）：旧 launch 入口 +
   出错普通 drop guard，OutcomeUnknown 时可能提前释放 host-gated 记账。
   源码证据确凿，是否为已知取舍待核实——本轮最明确的残余缺口。
2. **故障无进程内恢复**（D06/D12）：MemoryGate 永久故障、quarantine 永不释放，
   只能重启进程；上层重开策略未查（M1-04）。
3. **Vulkan 只有 native 路线**（D09），无 planned/workflow；Metal 无持久设备
   丢失状态、无 graph replay；后端能力不对称是结构事实。
4. **无温度/功耗/利用率监控**（E10）；拓扑互联分类是启发式推断、
   Windows/macOS GPU NUMA 是 stub（E05）。
5. **Collectives 只有 AllReduce，DirectP2p 未硬件验证**（F01/F02）。
6. **测试覆盖缺口**：CI 只覆盖 cuda+runtime；runtime 本机未跑完；
   seismic-io 2 失败待定性；GPU 测试无设备空转，通过≠硬件跑过。
7. 未接线：hardware 三 crate、python 前端、io/fabric 模型（F06/E05）。
8. 待核实子项：glslang/spirv-tools 构建工具链、Metal 链接 SDK 需求、
   open_in stores 校验点、FailedRankDisposition 语义、operand recipe
   后端否决细节、ChangingMemoryGuard poisoned expect 的 abort 风险（D10）。
9. 物理 GPU 路径（CUDA graph/event/host-gate、peer、collectives、Qwen4-35B-A3B
   在 3090Ti 加载）全部待硬件到货验证。

## 8. 后续工程任务建议（仅建议，路线与优先级由志鹏定）

1. 把 `DirectBatch::replay`（及 peer graph）切到 launch_with_outcome +
   quarantine 语义，补注入测试覆盖 replay 路径。
2. 给 seismic 其余 crate（至少 topology/memory/io/discovery/lang/compiler）
   建 CI 测试覆盖；定性 seismic-io 2 个失败。
3. 3090Ti 到货后：物理 CUDA 验证清单（graph launch 不确定性、host-gate、
   peer、collectives HostStaged→DirectP2p、量化逐格式数值对照）。
4. 评估温度/功耗监控是否需要（产品决策）。

## 9. 进度账本

| 任务 | 状态 | 证据 |
|---|---|---|
| M1-01 Inference Engine 审计 | 完成 | 57 条记录；templates 50 实测；scheduler 119/120 待定性 |
| M1-02 Seismic 与设备执行 | **完成**（本文件） | 34 条记录；cuda 138/topology 47/memory 40 实测全过；io 116/118 待定性；runtime 未执行；量化 29/36 可导入、7 拒绝 |
| M1-03 Service/API | 未开始 | 下一轮唯一接续任务 |
| M1-04 Daemon/Worker 生命周期 | 未开始（E11 接口面已记） | — |
| M1-05 Agent/Skills/Memory | 未开始 | — |
| M1-06 模型目录/下载/Evaluation | 未开始 | — |
| M1-07 硬件监控与资源管理 | 未开始（E06/E10 为前置证据） | — |
| M1-08 CLI/Web/Desktop | 未开始（F06 为前置证据） | — |
| M1-09 自我优化与受控进化 | 未开始 | — |
| 四份长期资产文件 | 未开始 | — |

**下一轮唯一接续任务：M1-03 Service 与完整 API 能力审计。**
