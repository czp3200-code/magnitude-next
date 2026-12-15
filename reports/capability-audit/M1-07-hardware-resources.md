# Magnitude 能力审计 M1-07：硬件监控与资源管理

审计日期：2026-12-14。只读审计，未改生产源码、未建/删/切分支、未推 GitHub。

## 基线（接手复核，实查）

- 仓库 `czp3200-code/magnitude-next`，分支 `fix/p3-reactor-teardown-lifecycle`，云端 HEAD `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`，main `9f213694aca81dc14a5ed0c1ae740ff87e032c74`（git ls-remote 实查）。
- 本地另有 docs 提交 `abc6c010b`（M1-01~05 审计记录入 reports/capability-audit/，6 文件纯文档，志鹏推送中），不计入源码证据；本轮结论基于 `1ca0ab58d`。
- CI 只覆盖 seismic-cuda/runtime，不覆盖本轮 discovery/topology/server/TS 测试。

## 摘要

86 条能力记录（A 硬件发现/拓扑/监控 28 + B 资源预算/竞争/调度 32 + C 可观测性资源指标 26）：

| 状态 | A | B | C | 合计 |
|---|---|---|---|---|
| 已实现 | 13 | 22 | 10 | **45** |
| 部分实现 | 11 | 7 | 9 | **27** |
| 未发现 | 4 | 2 | 7 | **13** |
| 待核实 | 0 | 1 | 0 | **1** |

累计七轮 498 条：已实现 309、部分实现 124、未发现 60、待核实 5。

一句话：硬件发现与资源记账是真功夫（四后端真枚举、UUID 去重合并、预算三档单点所有权、每 store 一本账、短缺 relief 阶梯）；缺口集中在「看不见」——产品无温度/功耗/利用率/时钟监控、无 /metrics、OTel metrics 仪器存在但无 MeterProvider 静默丢弃、health 硬编码与设备状态脱钩；以及「等代替背压」——排队无界无超时、warm 插队可饿死 inference、回收只有进程证明无量测。

前置结论复核与修正：
- M1-02「温度/功耗/利用率未发现」产品运行时属实；全仓 evaluation rig 有真采样探针（温度/利用率），产品读不到；功耗/时钟全仓零命中（A20–A24）。
- M1-01「OTel metrics 未发现」需修正机理：seismic runtime 有 5 个 metrics 仪器且有真调用方，但全仓无 set_meter_provider，记录进 no-op 静默丢弃（C03）。
- M1-03「无 token 聚合」仅 ICN 本体口径成立，ACN 侧有 sqlite 聚合（C17）。
- M1-04「health 硬编码 ready:true」「显存回收无量测证明」复核属实（A19/A28、B11）。

## 最大缺口（跨分片归纳）

1. 聚合指标面整体缺席：无 /metrics、无 Prometheus、OTel metrics 死记录；请求数/错误率/队列深度/延迟分布全无，与零背压叠加为「排队无界且不可见」（C01–C03）。
2. 产品无温度/功耗/利用率/时钟监控，热节流不可见；NVML 只用内存面（A20–A24）。
3. health 与 device lost/拓扑可用性完全脱钩，Metal 无 DeviceLost 映射，无主动探活（A19、C20）。
4. 等待代替背压：conversations=1 定价 + residency/内存排队无界无超时无拒绝信号，warm 插队无 aging（B06/B13/B16/B18/B22）；用户可控 priority 未发现（B21）。
5. 回收只有进程证明：跨进程显存回收无量测差值，leak/quarantine 无计量无 entry 级定位，accounting_violations 只计数不自愈（B11/B12/B25）。
6. 拓扑进程内固定：Inventory::refresh 无生产调用方，热插拔需重启，CUDA usable 只读一次；互联分类启发式（native atomic⇒NVLink 无实证）、无带宽量测（A 分片）。
7. 磁盘只有写入准入、无存量统计/GC 接口（B27/B28，承 M1-06 无界增长）。

## 实测数字（本机无 GPU）

- `cargo test -j1 -p seismic-topology --lib`：**47 passed / 0 failed**。
- `cargo test -p magnitude-scheduler --test policy --locked`：**5 passed / 0 failed**。
- 未执行（如实标注，不冒充通过）：seismic-discovery 测试（并行编译 OOM + cargo lock 超时未开始）；magnitude-executor 窄测（编译约 13 分钟未进入执行，主动终止）；magnitude-service-server telemetry/hardware 7 测（两轮 570s/1500s 卡依赖编译，0 测运行）；TS 侧全部（无 node_modules，未装依赖）；GPU 真机路径待 3090Ti。

---

# M1-07 分片 A：硬件发现 / 拓扑 / 监控（只读审计分片记录）

- 源码基线：`1ca0ab58d`（分支 `fix/p3-reactor-teardown-lifecycle`；本地另有 docs 提交 `abc6c010b` 仅审计文档，未计入源码证据）
- 范围：GPU/设备发现、显存统计、CPU/内存统计、设备拓扑、设备健康、温度/功耗/利用率/时钟监控、硬件信息对外暴露面（接口层）
- 方法：全仓 grep（`temperature/thermal/power/utilization/clock/throttle/nvml` 等，含 `inference/ packages/ cli/ web/ desktop/ scripts/`）+ 源码逐文件核读；文档≠实现，测试存在≠通过
- 本机：Linux VM、无 GPU；GPU 路径只能源码核实，物理验证待 3090Ti
- 前置结论复核：M1-02 E10「温度/功耗/利用率监控未发现」——**产品运行时属实**，但全仓并非全无：`inference/evaluation/rig` 测量工具链有真采样探针（见 A21/A23），M1-02 只查了 seismic 树。M1-04「health 硬编码 ready:true」「显存回收无量测证明」——本轮复核均属实（A19/A28）。

## 模块结构

| 模块 | 路径 | 职责 |
|---|---|---|
| 发现汇聚 | `inference/seismic/discovery/src/{lib,inventory,gather,status,pressure,processors,volume,adapters}.rs` | Inventory（拓扑修订+采样）、gather（各后端+OS 报告汇聚）、status（Sample/RuntimeStatus）、内存压力事件、DXGI 适配器（Windows） |
| host 平台层 | `discovery/src/host/{mod,linux,macos,windows}/` | RAM 容量/采样、CPU 型号/身份、processors/NUMA、device_node、固件身份；三平台各一份实现 |
| 拓扑模型 | `inference/seismic/topology/src/{model,reports,processors,placement,selector,system,normalized}.rs`（约 5.2k 行 + tests 1646 行） | Reports→DeviceTopology 构建：物理设备去重合并、store/grant、executor 可用性、传输路径与互联分类 |
| CUDA 后端 | `seismic/backends/cuda/src/{topology,profile,open,nvml,driver,peer}.rs` | cuDevice* 枚举/描述、准入、usable memory、NVML 内存面、P2P 探测 |
| Metal 后端 | `seismic/backends/metal/src/{topology,device,profile}.rs` | MTLCopyAllDevices、working set、能力探针准入 |
| Vulkan 后端 | `seismic/backends/vulkan/src/{topology,device_info,device,instance}.rs` | 物理设备枚举、floor 准入、heap budget |
| CPU 后端 | `seismic/backends/cpu/` + `native-cpu` tier | 指令集 tier 准入 |
| 服务暴露 | `inference/service/server/src/hardware.rs`、`service/api/src/lib.rs`（`/health`、`/api/v1/hardware[/devices]`）、`service/contracts` | HardwareSnapshot 组装与 HTTP 接口 |
| 测量工具链（非产品） | `inference/evaluation/rig/src/magnitude_rig/host/{probes,gate,facts,memory}.py` | mrig 热门禁/温度/利用率探针——**不进产品运行时** |

数据流：`Inventory::discover`（inventory.rs:34）→ `gather::gather`（gather.rs:64）依次读 host（OS）、Metal（仅 macOS）、CUDA、Vulkan（非 macOS）、DXGI adapters（仅 Windows）、volumes → `seismic_topology::build`（reports.rs:348）合并为 DeviceTopology 修订 → `Inventory::sample`（inventory.rs:89）按需采样 host RAM/卷/grant 余量；已打开 executor 的实时读数经 `RuntimeStatus` 由 runtime 另行报告（status.rs:58）。

## 能力记录

字段顺序：编号｜名称｜领域｜状态｜源码位置｜调用链｜测试｜约束｜失败行为｜可信度。证据 SHA 均为 `1ca0ab58d`。

### 1. GPU/设备发现

**A01 CUDA 设备发现**｜资源管理｜**已实现**｜`backends/cuda/src/topology.rs:30 describe`、`profile.rs:570 device_count`、`profile.rs:594 describe`、`driver.rs:425 load_library`（动态加载 `libcuda.so.1`/`nvcuda.dll`，无链接期依赖）｜gather.rs:105 → topology::describe → device_count（cuDeviceGetCount）→ 逐 ordinal describe：cuDeviceGetName/TotalMem_v2/GetUuid_v2（缺失即 UnsupportedDriver，profile.rs:601）、属性 INTEGRATED/L2/PCI domain-bus-device/COMPUTE_CAPABILITY/NUMA_CONFIG、cuDeviceGetLuid（WDDM）、allocation granularity、properties（SM 数/warp/共享内存等属性，profile.rs:668 read_properties）｜topology.rs 内 4 个单测（准入跳过 usable 读等）；真机枚举无测试（本机无 GPU，未执行）｜不建 context 即可描述（usable 读除外，见 A09）；MIG 分区以 UUID 区分（profile.rs:500 注释）｜驱动缺失/计数失败→diagnostic + 空列表，不阻断其他后端（topology.rs:36-52）；单个 ordinal 描述失败→diagnostic 跳过该设备｜源码支持

**A02 Metal 设备发现**｜资源管理｜**已实现**（仅 macOS 构建）｜`backends/metal/src/topology.rs:52 describe`、`device.rs:44 DeviceHandle::discover`（MTLCopyAllDevices）｜gather.rs:85（`#[cfg(target_os="macos")]`）→ describe → 逐设备 registry_id/name/hasUnifiedMemory/recommendedMaxWorkingSetSize/maxBufferLength + 能力探针（profile::probe_answers，答案缓存于 program store，缺失才编译探针）｜无专用发现单测（plane_tests 需真机，未执行）｜非 macOS 构建无 Metal 代码路径；residency sets 缺失仅 diagnostic 降级为 per-encoder 声明（topology.rs:64）｜无设备→Diagnostic::no_device；探针语言支持失败→admission Err（设备仍列出但不可用）｜源码支持

**A03 Vulkan 设备发现**｜资源管理｜**已实现**（非 macOS；macOS 明确无 Vulkan/MoltenVK，gather.rs:135-144 写 diagnostic）｜`backends/vulkan/src/topology.rs:63 describe`、`lib.rs:56 discover_reported`、`device_info.rs:622 describe`（floor）｜gather.rs:118 → describe → instance 物理设备枚举 → 逐设备 describe（UUID/LUID/PCI/vendor/device_type/heap 布局/limits/driver）→ GPU 排前排序（lib.rs:82）｜topology.rs:148/187 两个单测（kinds 对照 fixtures、heap budget clamp）；lib.rs:129 真机 floor 开设备测试未执行（无 GPU）｜发现不打开 logical device（lib.rs:46）；floor：Vulkan 1.3+ 及一组能力要求（device_info.rs:1066 起 requirements，首个不满足项为拒绝原因）｜loader 缺失→diagnostic+空；单设备查询失败/pre-1.3→skipped diagnostic，不连累其他设备（lib.rs:60-80）；floor 不过→设备列出但 Unavailable｜源码支持

**A04 CPU 设备发现与准入**｜资源管理｜**已实现**｜`discovery/src/gather.rs:193 host_reports`、`gather.rs:237 cpu_availability`、`backends/cpu/src/topology.rs kind()`｜host_reports 汇 CPU 型号/身份/LLC/processors → CpuReport；native-cpu Tier::detected() 无 tier（指令集低于地板，如 QEMU 默认 vCPU）→ Unavailable + 明确原因文案（gather.rs:243）｜gather.rs:257 `cpu_discovery_enforces_the_native_instruction_set_floor`；discovery tests.rs:182 CPU 无地板不可用（本轮实测见测试证据）｜CPU 恒为一个 executor（HostCpu），核数细节在 Processors（A12）｜不可用时 access_paths 为空，靠 GPU executor 或整体不可用｜源码支持（单测存在，本轮未执行，见测试证据）

**A05 不可用原因与诊断**｜可观测性｜**已实现**｜`topology/src/model.rs:334 Availability`、`model.rs:710 Diagnostic/DiagnosticSource`、`model.rs:732 Diagnostic::no_device`、`reports.rs:246 availability()`｜各后端 admission/floor/placement 失败原因字符串 → Availability::Unavailable{reason}；后端级失败（无驱动/无设备/枚举错误）→ Diagnostic 列表随拓扑保存 → /api/v1/hardware 的 backend_diagnostics（hardware.rs:361）｜topology tests 覆盖多 fixture 的可用性判定（本轮 topology 实测 47 过）｜原因文案为自由文本，无错误码枚举；diagnostic 无时间戳/等级｜—（本身即失败行为的载体）｜已验证（单测）+源码支持

**A06 软件渲染设备处理**｜资源管理｜**部分实现**｜`vulkan/src/device_info.rs:348 DeviceType::Cpu`（lavapipe）、`reports.rs:366-390`（软件 Vulkan 不建独立物理设备，executor 归 host）、`device_info.rs:1068`（floor 拒绝 Other/virtual 类型）｜lavapipe 若过 floor，作为 host 的 Cpu-kind executor 可用；virtual GPU（Other）被 floor 拒绝并给原因｜fixtures 含 CPU-kind Vulkan 场景（topology tests）｜无 SwiftShader/llvmpipe 名称黑名单，靠 device_type 分类；无「真 GPU 不可用时自动降级软件渲染」的显式策略在本分片范围（选择策略归其他分片）；Metal/CUDA 无软件设备概念｜软件设备与真 CPU executor 并存，靠选择层区分｜源码支持

**A07 同一物理 GPU 去重合并**｜资源管理｜**已实现**｜`topology/src/reports.rs:348 build`、`reports.rs:253-340 stated_memory/device_memory/device_cache/device_host_node/adapter_luid`、`model.rs:1005 Builder::physical`（同 identity 复用、属性不一致 assert）｜CUDA 与 Vulkan 报告以 device UUID 为同一 PhysicalIdentity::Uuid 合并为一个物理设备、两个 executor；内存归属（host/own）由两视图一致决定，分歧或无人声明→Undecided→两 executor 均 Unavailable 并给原因（reports.rs:337 undecided）；own 内存容量取各报告最小值（reports.rs:443）；L2 只取 CUDA 视图；host_node/LUID 任一视图提供即可。Metal 以 registry_id 独立（与 CUDA/Vulkan 不合并，平台互斥实际无冲突）｜topology tests.rs 40 个测试含多后端同卡 fixtures（rtx3090 CUDA+Vulkan、gb10、strix halo 等，本轮实测）｜合并键只有 UUID，无 PCI/LUID 二次匹配：驱动若两视图 UUID 不一致（已知某些 Windows 驱动问题）会当两张卡——源码无兜底，待核实是否实测过｜分歧时整卡不可用（fail-closed，不猜）｜已验证（fixtures 单测）+源码支持

### 2. 显存统计

**A08 显存总量**｜资源管理｜**已实现**｜CUDA `cuDeviceTotalMem_v2`（profile.rs:630）；Vulkan device-local heap 之和（reports.rs:413-430）；Metal 非 unified 用 recommendedMaxWorkingSetSize（reports.rs:401）；host 内存型 GPU 用 DXGI DedicatedVideoMemory（reports.rs:435，Windows）｜build 时写入 DeviceMemory store capacity，带 ReportedBy 来源标记（CudaTotalMemory/VulkanHeap/MetalRecommendedWorkingSet/DxgiDedicatedMemory）｜topology fixtures 单测断言容量（本轮 topology 实测 47 过）｜多报告取最小（保守）；集成显卡无独立总量（归 host RAM store）｜任一报告缺失则用其余；全缺则无 device store（executor 放置失败→不可用）｜已验证（fixtures）+源码支持

**A09 CUDA 可用显存（usable）**｜资源管理｜**部分实现**｜`backends/cuda/src/open.rs:45 usable_memory_report`、`topology.rs:191 usable_at_first_read`、`nvml.rs:185 sample`（nvmlDeviceGetMemoryInfo_v2）、`reports.rs:627` WDDM budget cap｜发现期对已准入的独立显存卡建一次 context 读 usable：Linux 优先 NVML total−reserved−本进程 context 占用（不含其他进程占用，open.rs:33-37），NVML 不可用回退 cuMemGetInfo free（含其他进程占用，diagnostic 提示）；Windows 用 cuMemGetInfo free 再被 DXGI local budget 封顶（reports.rs:635-646，防 WDDM sysmem fallback）｜open.rs:196 起 4 个 usable_capacity 单测、topology.rs 3 个缓存/跳过单测（本轮未跑 cuda crate，见测试证据）｜**进程内只读一次并按 UUID 缓存**（topology.rs:197 OnceLock）：刷新/其他进程后来占用不反映，靠运行时 free 读（A10）补；NVML 仅 Linux（`libnvidia-ml.so.1`，nvml.rs:107），Windows 无 NVML 路径；已有 context 时 NVML 路径跳过（open.rs:62 fresh 检查）｜读失败不缓存、下次重试；usable 读失败→executor Unavailable「its CUDA context could not be created」（reports.rs:585）｜源码支持（真机未验，待 3090Ti）

**A10 显存实时 free/已用**｜可观测性｜**部分实现**｜`discovery/src/status.rs:41 Sample / 58 RuntimeStatus / 96 grant_left`；CUDA `executor.rs:343 memory_info`（cuMemGetInfo_v2 free+total）；Vulkan `device.rs:2035 heap_budgets`（VK_EXT_memory_budget budget+usage）；Metal `device.rs:111 current_allocated_bytes`；DXGI `adapters.rs:30 QueryVideoMemoryInfo`｜三路：①Sample（无需打开 executor）：Vulkan heap budget−usage（status.rs:189 attributed 分摊）、Metal working set−本进程已分配、DXGI Budget−CurrentUsage；②RuntimeStatus（已打开 executor，runtime 报告）：CUDA cuMemGetInfo free（ReportedBy::CudaFree）、集成 CUDA grant−已持有；③/hardware 快照：device_memory.current_free_bytes 仅当有 resident worker 时由 worker 读数合并（hardware.rs:110 merge_resident），无 worker 时为 None（hardware.rs:311）｜status.rs:310/332 两个单测（grant 取 min、heap 分摊）；hardware.rs:413 resident 合并单测｜**无统一「已用」字段**，只有 grant 余量/free；CUDA free 含其他进程占用（cuMemGetInfo 语义），Vulkan usage 为本进程（VK_EXT_memory_budget 语义），Metal allocated 为本进程，DXGI CurrentUsage 为本进程——四者口径不一致且接口层不标注口径（仅 ReportedBy 枚举可推）；未打开 executor 时 CUDA 无实时读数；采样时机为按需（fit 评估、/hardware 请求、catalog 采样 catalog.rs:235），无周期轮询｜单路失败→ObservationError，grant_left 在 runtime 有读数时忽略 sample 错误（status.rs:130 combine）；/hardware 中 resident 观察失败→省略该字段仍返回快照（hardware.rs:157）｜源码支持

**A11 NVML 进程级显存占用**｜可观测性｜**已实现**（仅 Linux）｜`backends/cuda/src/nvml.rs` 全文件（369 行）：动态加载 libnvidia-ml.so.1，nvmlDeviceGetHandleByUUID（GPU-/MIG- 前缀）、GetMemoryInfo_v2、GetCompute/GraphicsRunningProcesses_v3（回退 v2）｜usable 计算（A09）与 process_footprint（nvml.rs:289，供 native-target DriverMemory 记账）｜nvml.rs 内 5 个单测（own_bytes 求和/取大/Unreported/Unlisted、结构体布局、UUID 文本、无设备 unobserved）｜Windows 无 NVML（不加载 nvml.dll）；容器 PID namespace 不同→Unlisted→Unobserved 不猜（nvml.rs:227）；只用内存面，无温度/功耗/利用率入口（见 A20-A24）｜库/入口/初始化缺失→None 回退 cuMemGetInfo；进程未列出/未报告→类型化错误→Unobserved｜源码支持

### 3. CPU/内存统计

**A12 CPU 核数与处理器拓扑**｜资源管理｜**已实现**｜`topology/src/processors.rs:79 chip_cores / 84 logical_cpus / 117 cores()`（worker 核数）；Linux `host/linux/topology.rs:69 sysfs_nodes`（/sys/devices/system/{cpu,node}、cpulist、sched_getaffinity、cgroup quota）；macOS `host/macos/topology.rs:22`（hw.nperflevels/perflevel physicalcpu/logicalcpu）；Windows `host/windows/topology.rs:148`（GetLogicalProcessorInformationEx RelationProcessorCore/NumaNode[Ex]、EfficiencyClass、group affinity）｜gather host_reports → Processors（nodes→cores→threads、performance 标记、allowed 集合、quota）→ 拓扑 Host.processors → /hardware 的 chip_cores/logical_cpus/cpu_pool_cores（hardware.rs:385）｜linux/tests.rs 32 个、macos/windows tests 各有 fixture 单测（本轮未执行，见测试证据）｜macOS 单 memory node（无 NUMA 概念）；任一平台读不到→flat_nodes 单节点降级（allowed/quota 核数）；hybrid 大小核靠 performance 标记（Linux cpu_core/cpus、Win EfficiencyClass、mac perflevel0）｜解析失败整表降级 flat，不报错阻断发现｜源码支持（Linux 单测存在，本轮未执行）

**A13 系统内存总量与可用量（supply）**｜资源管理｜**已实现**｜`discovery/src/host/mod.rs:115 host_sample / 144 HostSample / 225 Supply`；Linux `host/linux/memory.rs:14`（/proc/meminfo MemTotal/MemFree 等、sysinfo 回退、cgroup v2 limit/current、RLIMIT_AS、zoneinfo 水位）；macOS vm.* sysctl + host_statistics64 + IOGPU wired；Windows GlobalMemoryStatusEx 类接口 + job limit（host/windows/memory.rs）｜host_sample() 每次现读：total=min(物理 RAM, cgroup/RLIMIT/job 上限)，supply=free_beyond_target+clean_cache+cold_reclaimable 三段（mod.rs:225-260），含其他进程占用（整机口径，ledger 再归因本进程份额）；Sample.host 随每次 inventory.sample 刷新｜linux host tests 覆盖 meminfo/cgroup 解析；discovery tests.rs:170 断言本机 sample total/supply>0（均未执行）｜「可用」不是 MemAvailable 直读，是自研 supply 模型（扣 OS floor、排除 mapped file cache 等），口径与系统工具不同；Windows cold_reclaimable=0、evicted_anon=0（mod.rs:196/206）｜单源缺失按 resolve 顺序回退 documented value；非「未回答」类 IO 错误 panic（mod.rs:34 read，invariant）｜源码支持（本机 sample 单测存在，本轮未执行）

**A14 系统内存压力**｜可观测性｜**已实现**｜`host/mod.rs:413 PressureLevel`（Normal/Warn/Critical 类）；Linux PSI `/proc/pressure/memory` + cgroup memory.pressure（linux/memory.rs:388-507，含瞬时 stall 率分类）；macOS kern.memorystatus_vm_pressure_level（macos/memory.rs:395）；Windows low/high memory resource notification（pressure.rs:582）；事件源 `pressure.rs:9 PressureEvents`（Linux PSI trigger epoll / macOS DISPATCH_SOURCE_TYPE_MEMORYPRESSURE / Windows notification wait）｜HostSample.pressure 随采样给 level；PressureEvents.wait() 给事件唤醒（executor 域据此触发 bank 收缩读数，domain/mod.rs:1725 注释链）｜linux PSI 解析/分类单测（未执行）｜Linux 无 PSI（内核未编/psi=0）→pressure=None、事件源 open 失败→None（pressure.rs:40）；压力只针对 host RAM，无 GPU 显存压力事件｜无压力源时靠采样 supply 兜底，不报错｜源码支持（Linux 解析单测存在，本轮未执行）

### 4. 设备拓扑

**A15 NUMA / PCIe 位置**｜资源管理｜**部分实现**｜Linux `host/linux/topology.rs:165 device_node`（/sys/bus/pci/devices/{domain:bus:device}.0/numa_node，-1→Any）；CUDA PCI 属性（profile.rs:656）、Vulkan pci（topology.rs:95）；Windows NUMA nodes 真读（windows/topology.rs:188）但 `device_node` 是 stub 恒 Any（windows/topology.rs:260，文件头自述 stub）；macOS device_node stub 恒 Any（macos/topology.rs:93）｜gather 把 PCI location 映射 host_node 写入 Cuda/Vulkan report（gather.rs:107/126）→ build device_host_node 合并 → PhysicalDevice.host_node｜linux topology tests：numa_node 解析/-1/缺失（未执行）；windows/macos tests 断言 stub 返回 Any｜PCIe 只读 domain/bus/device 位置，**无 link speed/width、带宽、ACS/IOMMU、PCIe 拓扑树**；function 号写死 .0（linux/topology.rs:167，MIG/多 function 设备待核实）；Windows/macOS 设备↔NUMA 亲和缺失｜numa_node 缺失/拒绝→Any（无偏好），不阻断｜源码支持（Linux 单测存在，本轮未执行）

**A16 GPU P2P 与互联分类**｜资源管理｜**部分实现**｜`backends/cuda/src/topology.rs:123 probe_peers`（cuDeviceCanAccessPeer + cuDeviceGetP2PAttribute：performance_rank=1、native_atomic=3、cuda_array_access=4）；`topology/src/reports.rs:149 interconnect_kind`；`model.rs:663 InterconnectKind{NvLink,PcieP2p,HostStaged}`；peer 启用 `peer.rs:220 enable_peer_access`（cuCtxEnablePeerAccess）｜发现期逐对探测（实测驱动能力，非纯启发式）→ CudaPeerReport → build 生成 GPU-GPU transfer path 时分类：can_access=false→HostStaged；can_access+ native_atomic→**NvLink**；否则 PcieP2p｜topology tests.rs:1367 起互联分类 fixture（本轮 topology 实测 47 过）｜**NvLink 判定是启发式推断**：native atomic 支持被当作 NVLink 标志（reports.rs:152），无 NVML topology/link 查询实证，PCIe 上支持 native atomic 的平台会被误分类（待真机核实）；performance_rank 与 cuda_array_access 采集了但全仓无消费方（grep 仅报告结构与测试）；仅 CUDA-CUDA 对探测，Vulkan/Metal 无 P2P 能力探测；无带宽量测（互联只有三档定性）｜单对查询失败→diagnostic + can_access=false（保守降 HostStaged）｜源码支持

**A17 传输路径拓扑构建**｜资源管理｜**部分实现**｜`topology/src/reports.rs:795-860`（host↔device、volume→host、GPU↔GPU pairwise）｜build 末段：每 executor 的 host_ram↔所达 store 双向路径；CPU 可用时 volume→host；同后端、不同 device store 的可用 GPU executor 两两建 GPU-GPU 路径（CUDA 查 peers 分类，其余 HostStaged）｜topology tests transfer path 断言（本轮 topology 实测 47 过）｜跨后端 GPU-GPU（如 CUDA↔Vulkan 同卡两 executor、异卡跨后端）不建直达路径；路径无带宽/延迟属性（量测归 measure/cost-model，非拓扑）；不可用 executor 不参与 GPU-GPU 路径｜—｜源码支持

### 5. 设备健康状态

**A18 device lost 检测与分类**｜可观测性｜**部分实现**｜统一错误 `seismic/compiler/src/errors.rs:195 ExecutionError::DeviceLost`；Vulkan `device.rs:23/112` VK_ERROR_DEVICE_LOST 映射 + `device.rs:765 is_lost / 789 lose`（OnceLock 锁存首个 lost 错误、后续调用 fail-fast）；CUDA `driver.rs:708 is_terminal_device_loss`（错误码 201/226/709/721/810/911 + is_device_loss，排除 46 DEVICE_UNAVAILABLE 可恢复）+ `direct.rs:99 submission` 分类；engine 层 `executor/src/error.rs:290 is_device_lost`｜执行期提交/同步/事件查询失败时分类为 DeviceLost 向上传播；Vulkan 逻辑设备锁存 lost 状态｜vulkan device.rs:2800/3280、direct.rs:2042 模拟 lost 单测；cuda direct.rs:3694、driver.rs:4929 分类单测（均未本轮执行）｜**Metal 无 DeviceLost 映射**（command buffer error 只分 OOM 与其他→SynchronizationFailed，metal/device.rs:513）；无主动健康探活（不周期 ping 设备），lost 只在实际操作失败时发现；lost 后无设备级恢复/重发现流程在本分片证据内（进程/worker 层处置归 M1-04）；健康状态不进拓扑 Availability（发现期可用性与运行期 lost 脱钩）｜lost 后 Vulkan 调用持续返回锁存错误；CUDA context 视为终端（隔离语义归 P3 修复范围）｜源码支持

**A19 健康检查端点真实性**｜可观测性｜**部分实现**｜`service/api/src/lib.rs:640 health`（`ready: true` 硬编码 :644）；ACN 侧 /health 为生命周期状态（M1-04 D17，本轮未重复深挖 TS 侧）｜GET /health → 恒 200 {status:"ok", ready:true, version, api_version, instance_id, native_build}，免鉴权｜api 测试只测免鉴权放行（M1-04 I22 记录）｜不查 residency/worker 存活/设备 lost/显存/下载/磁盘；与 A18 的 device lost 状态无任何联动；冷启动未加载模型也报 ready｜进程活着即 ready——编排层按 readiness 用会打到不可用实例（M1-04 结论本轮复核属实）｜源码支持（已验证硬编码存在）

**A28 显存回收量测证明**｜可观测性｜**未发现**｜全 residency/discovery 域 grep 无释放后 VRAM 量测比对（复核 M1-04 I28）；相邻机制只有下次 preview 时重新量测可用内存 + settle 重试｜释放证明=worker 进程退出；A10 的 free 读数存在但无人拿它做释放前后差值断言/记录｜lifecycle harness 只查 pid 存活｜驱动显存回收延迟（如 macOS IOGPU teardown）无归因证据｜未及时回收表现为下次加载 memory_shortage（retryable）｜源码支持

### 6. 温度/功耗/利用率/时钟监控

**A20 产品运行时温度监控**｜可观测性｜**未发现**｜全仓 grep `temperature|thermal|nvmlDeviceGetTemperature`：产品代码（seismic/engine/service/packages/cli/web）命中全为采样温度参数（batching/rows.rs:27 等）与注释（executor/compute.rs:845 SoC 热共享注释）；NVML 只加载内存面 4 类入口（nvml.rs:107-141），无温度入口；无 hwmon/thermal zone/SMC 读取｜—｜—｜热节流感知无数据源；measure 的 sustained clock 是靠工作量 gauge 推断时钟状态（measure/src/clock.rs:1-55），非读温度传感器｜—｜源码支持（grep 证据）

**A21 evaluation rig 温度探针（非产品）**｜可观测性｜**已实现**（测量工具链，不进产品）｜`inference/evaluation/rig/src/magnitude_rig/host/probes.py:1-130`：Linux /sys/class/thermal + hwmon + nvidia-smi temperature.gpu；macOS AppleSMC + thermal pressure + IOAccelerator；Windows 仅 nvidia-smi（CPU 温度报 unsupported）；`host/gate.py` 热门禁（温度平稳+thermal pressure nominal 才开始计时量测）；`host/__main__.py:14` thermal.jsonl trace｜mrig 远程量测时 host 侧探针采样 → gate 判定 → trace 落 runs 目录｜rig 自带测试未本轮执行｜与产品进程完全隔离：产品运行时读不到这些数据，用户界面无温度展示；nvidia-smi 子进程调用（10s 超时）｜探针失败记 errors 字段不中断量测（probes.py:45）｜源码支持

**A22 功耗监控**｜可观测性｜**未发现**｜全仓 grep `power.draw|power_draw|watts|nvmlDeviceGetPower|fan.speed` 零命中（产品+rig+测试均无）；NVML 无 power 入口；nvidia-smi 查询字段只有 index/temperature/utilization/memory（probes.py:75）｜—｜—｜功耗封顶/能效调度无数据源｜—｜源码支持（grep 证据）

**A23 利用率监控**｜可观测性｜**部分实现**（仅 rig/测试，产品未发现）｜产品：grep `utilization` 无 GPU/CPU 利用率采集（/proc/stat、GetSystemTimes、host_processor_info 均无）；rig：probes.py:75 nvidia-smi utilization.gpu、CPU ticks 差分利用率（probes.py:220 起三平台）、macOS IOAccelerator utilization（probes.py:250）；测试：kernels/tests/routed.rs:12762 nvidia-smi utilization.gpu 读数、mesh_gguf_e2e.rs:4397｜rig 量测 trace 记录 utilization_pct｜未执行｜产品内无 SM 占用/CPU 利用率时序，调度/扩缩无此信号；rig 利用率为采样间隔差分｜nvidia-smi 缺失→None/errors 记录｜源码支持

**A24 时钟频率/节流监控**｜可观测性｜**未发现**｜全仓 grep `clock.*mhz|sm_clock|nvmlDeviceGetClock|throttle.*reason|clocks_throttle` 零命中；`throttle` 命中均为软件限流（prefetch 节流、cost-model CPU throttle 注释）；measure/clock.rs 是工作量 gauge 推断 sustained clock 状态（不读 SM clock 寄存器/驱动时钟）｜—｜—｜降频归因（热/功耗/电流）无数据；量测靠 gauge 绕开时钟读数｜—｜源码支持（grep 证据）

### 7. 硬件信息对外暴露面（接口层，展示细节归 M1-08）

**A25 GET /api/v1/hardware 数据链**｜可观测性｜**已实现**｜`service/api/src/lib.rs:303` 路由、`:884 hardware` handler；`service/server/src/hardware.rs:84 snapshot_with / 181 snapshot`；contracts HardwareSnapshot｜请求→resident worker 内存观察（失败省略）→blocking 线程内 inventory.topology()（当前修订，不重新发现）+ inventory.sample(全部 executor) 现采样 + Fit 计算 stable/headroom → 组装：platform/arch、system 产品名/机器身份/form_factor、cpu_model、chip_cores/logical_cpus/cpu_pool_cores、backend_diagnostics、topology_fingerprint（normalized 拓扑 SHA256，hardware.rs:394）、physical_devices（含每 executor availability+stable_capacity 或 reason）、selected executor(s)/selection mode/interconnect、host_ram（total+current_free）、device_memory（total+current_free 仅 resident 时有值）、volumes、access_paths（grant bytes/basis/remaining）、transfer_paths（interconnect 三档）｜hardware.rs 4 个单测（resident 合并、volume roles、快照引用完整性、resident 失败仍成功）；api lib.rs:2486 endpoint stub 测试｜快照不触发重新发现（拓扑是进程启动/上次 refresh 的修订，见 A27）；无温度/功耗/利用率字段（contracts 无此字段，与 A20-A24 一致）；current_free 口径随来源不同（A10）接口不标注｜provider 未配置→500「hardware discovery is not configured」（lib.rs:888）；grant 读失败→observation_error 整请求失败（hardware.rs:348）｜源码支持

**A26 CLI/Web 硬件展示接口**｜可观测性｜**部分实现**（仅记接口）｜CLI：`cli/src/commands/inference-format.ts:31` 消费 LocalInferenceHardware（roles/devices/dedicatedMemoryBytes/gpuUnusedReason/deviceSelectionMode）格式化 GPU 行；`inference-client.ts:7` getGpuDevices/setGpuDevices（对应 PUT/GET /api/v1/hardware/devices，lib.rs:305）；Web：`web/src/components/hardware-details.ts:51` hardwareDetails 消费同结构 + assets/hardware/facts.json 静态事实目录补 processor/GPU 规格文案｜API HardwareSnapshot → client-common 归一为 LocalInferenceHardware → CLI/Web 展示（归一层细节归 M1-08）｜hardware-details.test.ts、cli inference.test.ts 存在（未执行）｜Web 规格文案部分来自静态 facts.json 按名称匹配（hardware-details.ts:19-31），非实测——名称匹配不上则无规格行；展示层无温度/功耗/利用率（数据源不存在）｜gpuUnusedReason 透传不可用原因（inference-format.ts:51）｜源码支持

**A27 拓扑刷新与热插拔**｜资源管理｜**部分实现**｜`discovery/src/inventory.rs:67 refresh`（重新 gather，读数变化→新 revision+新 ID，不变保 revision）；`inventory.rs:34 discover`｜refresh 存在且有测试（discovery tests.rs:178 断言同机 refresh 保 revision）｜**生产代码无 refresh 调用方**（全仓 grep `inventory.refresh` 仅测试命中）：拓扑在进程生命周期内固定，GPU 热插拔/驱动重载/eGPU 接入不反映，需重启进程；CUDA usable 进程级缓存（A09）使 refresh 后 usable 也不更新；sample 则是每次现读（A10/A13）｜refresh 时 volume 读失败→DiscoveryError 整次失败，旧拓扑保留（inventory.rs:67-70 先 gather 后 advance）｜源码支持

## 测试证据

- **已执行通过**：`cargo test -j1 -p seismic-topology --lib` → **47 passed; 0 failed; 0 ignored**（0.05s）。覆盖 A05/A07/A08/A16/A17 的 fixtures：同 UUID 两视图合并为一物理设备、内存归属分歧整卡不可用、双独显 separate stores、互联分类（NVLink/PcieP2p/HostStaged）、WDDM budget cap、heap budget grant 等。
- **未执行（discovery）**：`cargo test -p seismic-discovery -p seismic-topology --lib` 首轮并行编译 OOM（rustc 被 SIGKILL，本机 6GB/1.5CPU）；改 `-j1` 单跑 topology 通过后，discovery 单跑因另一分片的 `magnitude-service-server` 编译占用 cargo build lock，550s 超时内未开始编译，如实记未执行。discovery 含 Linux host 32 个单测（meminfo/cgroup/PSI/NUMA 解析）、tests.rs 4 个（含本机真发现+sample+refresh）、status.rs 2 个、gather.rs CPU 地板 1 个——均只核源码存在与断言内容，不算通过。
- **未执行（后端真机）**：CUDA/Metal/Vulkan 发现与 usable/free/P2P/device-lost 的真机路径本机无 GPU，未执行；各后端纯逻辑单测（cuda topology/open/nvml、vulkan topology kinds/budget）本轮未跑（编译资源让给 topology），记未执行。
- **未执行（暴露面）**：hardware.rs 4 单测、api endpoint 测试、CLI/Web 测试未跑（server 编译被另一分片占用）。
- grep 证据（A20-A24）：全仓 `power.draw|watts|nvmlDeviceGetPower|fan.speed|clock.*mhz|sm_clock|nvmlDeviceGetClock|throttl.*reason` 零命中；`temperature|thermal` 产品命中全为采样参数/注释；rig probes.py 为唯一温度/利用率真采样。

## 缺口清单

1. **产品运行时无温度/功耗/利用率/时钟监控**（A20/A22/A23/A24）：NVML 只用内存面；温度/利用率只有 evaluation rig 探针（A21/A23），产品读不到。热/功耗节流对产品不可见。
2. **health 与设备健康脱钩**（A19+A18）：ready 硬编码；device lost 状态（Vulkan 锁存/CUDA 分类）不进 health、不进拓扑 Availability；Metal 无 DeviceLost 映射；无主动探活。
3. **拓扑不刷新**（A27）：refresh 无生产调用方，热插拔/驱动变化需重启；CUDA usable 进程级只读一次（A09）。
4. **互联分类启发式**（A16）：native atomic ⇒ NVLink 无实证；performance_rank 采集未用；无带宽量测；Vulkan/Metal 无 P2P 探测；跨后端 GPU-GPU 路径不建（A17）。
5. **NUMA 亲和平台缺口**（A15）：Windows/macOS device_node stub；PCIe 无 link speed/width；Linux function 号写死 .0。
6. **显存口径不统一**（A10）：CUDA free 含他进程、Vulkan/Metal/DXGI 为本进程口径，接口不标注；无统一 used 字段；未打开 executor 时 CUDA 无实时读数，/hardware device current_free 无 resident worker 时为 None。
7. **显存回收无量测证明**（A28，复核 M1-04 I28 属实）。
8. **去重只靠 UUID**（A07）：两视图 UUID 不一致时同卡变两卡，无 PCI/LUID 兜底匹配（是否实测过待核实）。
9. NVML 仅 Linux（A11）：Windows 进程级显存占用无对应读数（靠 DXGI budget 封顶补偿，口径不同）。


---

# M1-07 分片 B：资源预算 / 竞争 / 调度 / 生命周期资源侧（只读审计）

- 源码基线：`1ca0ab58d`（分支 `fix/p3-reactor-teardown-lifecycle`；本地另有 docs 提交 `abc6c010b` 仅审计文档，未计入证据）
- 范围：`~/workspace/magnitude-next/inference/` 资源管理层。承接 M1-01（调度/抢占/Replay）、M1-02（MemoryGate/隔离、Seismic 账本归嵌入方）、M1-03（Service 零背压/无超时）、M1-04（退休证明/显存回收无量测证明）、M1-06（磁盘无界增长），本分片在资源层逐项核实并给新定位，不重复抄录前轮结论。
- 口径：文档≠实现，测试存在≠通过；未实测标未执行及原因；不确定标待核实。路径均相对 `inference/`。

## 摘要计数

32 条：已实现 22、部分实现 7、未发现 2、待核实 1（子项级未发现另注）。

## 逐项记录

### 1. 资源预算

**B01 预算单点所有权与三档预算**｜资源管理｜已实现｜`engine/executor/src/planning/budget.rs:123 MemoryBudget::stable`、`:145 live_status`、`:164 live_ledger`（文件头 1-14 明示三档用途）｜静态目录评估用 stable（available==capacity）；device-free load preview 用 live_status（Status 快照 live headroom）；opened-device Prepare/Load 用 live_ledger（`reading.room_after(ledgers)` + held）。所有 fit/room/host-left 只经 `AssessmentMemoryCharge::store_demands` 对单一 MemoryBudget 计算｜`budget.rs` 内 `elastic_bank_budget_tests::memory_budget_for_elastic_bank_matches_wddm_policy_and_leaves_linux_cuda_full`（约 :1138）；本轮实测见文末｜三档口径不同，stable 会高估当下可用（设计如此，仅供缓存的静态评估）；live 两档是快照，preview 与 load 之间外部进程抢内存靠 B07 降级/拒绝兜底｜超预算不分配、走 B02/B07 拒绝面｜1ca0ab58d｜高

**B02 模型加载计划 fit 与短缺定位**｜资源管理｜已实现｜`budget.rs:546 fit`、`:783 fit_whole`、`:798 fit_whole_resident`、`:810 fit_startup`；`engine/executor/src/planning/assessment.rs:965 AssessmentMemoryCharge`（state_bytes/startup_state_bytes）、`:2979 store_demands`、`:2995 resident_store_demands`、`:3312 startup_store_demands`｜charge 分解为 Unified/Split 两类 store demands → 逐 store DomainFit（capacity/required/remaining 有符号）→ verdict Fits 或 DoesNotFit{limiting, deficit_bytes}，取最大缺口 store 为 limiting；startup 峰值（不含按需弹性 KV）与 resident 全量（max(qualification, loading, serving+idle)）分开定价｜assessment/execution_plan 内大量单测（如 `execution_plan.rs:5119` Placed::Short 断言）；本轮未执行（executor lib 测试编译过重，见文末）｜fit 是算术定价，定价模型本身（cost-model/planning 价格正确性）本分片未深审，沿 M1-01 待核实｜DoesNotFit 带 limiting store 与精确 deficit，不静默降级｜1ca0ab58d｜高

**B03 单次分配上限纳入 fit**｜资源管理｜已实现｜`budget.rs:704 single_allocation_shortfall`、`max_allocation_bytes`（构造时取 `executor.limits().max_allocation`）｜charge 的 largest_single_allocation_bytes 超上限时，即使总量 fit 也判 DoesNotFit，deficit 取两者较大者｜`budget.rs` `with_max_allocation_bytes` 测试钩子；针对性测试未定位，本轮未执行｜只查 charge 已声明的最大单分配，运行时临时大分配不在此面｜拒绝而非拆分分配｜1ca0ab58d｜高

**B04 离散 GPU 弹性缓存预留与安全边际**｜资源管理｜已实现｜`engine/executor/src/memory/supply.rs:248 discrete_device_cache_reserve`（75% TTM spill 点上下分段）、`:294 wddm_local_cache_reserve`（512MiB–1GiB，16GiB 时 dxgi/16）、`:303 DiscreteCacheReservePolicy{Fixed,WddmLocal,TtmSpill}`、`:333 safe_occupancy`；`budget.rs:536 for_elastic_bank`｜预留只压弹性 bank 槽位上限（bank_device_available），resident 与 bank floor 的可准入性仍按全量 device.available 判——边际不误杀常驻加载｜`supply.rs:114 wddm_local_cache_reserve_is_monotone_continuous_and_bounded` 等 m5_supply_derivation_tests（15 个 #[test]）；本轮实测见文末｜边际数值是启发式（注释自述），无 3090Ti 实测校准证据；Linux 离散 CUDA 走 Fixed（只扣 primary-context 实测预留 `:221 cuda_primary_ctx_reserve`）｜弹性槽位少给，不报错｜1ca0ab58d｜高

**B05 Host RAM pinned 预留与稀缺阈值**｜资源管理｜已实现｜`supply.rs:204 scarcity_threshold`（reclaim_band+unit+others_step）、`:800 pinned_reserve`、`:814 pinned_headroom`（immediate_supply − reserve − guarantee，下限 0）、`:428 unified_gpu_bank_reserve`（Linux UMA zoneinfo 解析、Windows max(2×reclaim_band, 512MiB–2GiB)）｜不可回收 pinned 分配只从 immediate supply（free_beyond_target+clean_cache，不含 cold_reclaimable）里取，保留 OS reclaim band 与他人增长 guarantee｜supply 内单测；本轮实测见文末｜guarantee（others_step）由 ledger estimate 给（B10），其预测质量未独立验证｜headroom 为 0 时 pinned 增长被拒/等待，不挤占 OS 保留带｜1ca0ab58d｜高

**B06 KV/state 预算：按 conversations×fit depth 定价，服务默认 1**｜资源管理｜已实现｜`engine/scheduler/src/policy.rs:16-19 ServiceLimits::conversations`（注释明示服务为 1，其余请求等内存）、`engine/executor/src/planning/resources.rs:139 ResourceLimits::conversations`、`:2299-2308`（page rule slabs = conversations 份 history @ fit depth）、`assessment.rs:969 state_bytes` vs `:971 startup_state_bytes`｜加载计划只为 1 份全深度会话预留 state 预算；并发请求的 KV 靠运行时 ledger 准入+relief（B14/B15）动态争用，不预留 N 份。startup 只含启动 state，弹性 KV 按需长｜resources.rs:3038 slabs 定价单测；本轮未执行｜这是根本取舍：多长上下文并发必然触发等待/抢占，计划层不承诺并发 KV 容量；用户不可调 conversations（serving/api 无入口，见 B21 同类 grep）｜单请求 context 超内存→ContextExceedsMemory 失败（`engine/src/error.rs:437,556`）；多请求→排队等待无超时（M1-01 B23）｜1ca0ab58d｜高

**B07 超预算拒绝与降级路径（加载侧）**｜资源管理｜已实现｜`service/server/src/residency/controller.rs:787 preview_failure`、`:818 load_failure`（InsufficientMemory→MemoryShortage::Blocked{required,available}，带 store）、`:71-76 POST_RELEASE_MEMORY_SETTLE=1500ms/100ms`、`:985 preview_with_settle`、`:1488-1530` Whole 加载遇 InsufficientMemory 时 re-preview 并以 PlanForm::Streamed 重跑 load_prepared；`budget.rs:517 for_streamable_whole`（preview 期 Whole/Streamed 一次决定、写入 manifest）｜三级：①preview 期 fit 不过→拒绝并报 required/available；②刚释放 worker 后 1.5s 内 preview 短缺→轮询重试等 OS 回收可见；③Whole 实载被外部进程抢内存→降级 Streamed（专家流式 bank）重载而非直接失败｜controller.rs:1996 `a_load_preempts_a_background_job_before_preview_observes_memory`、:2569 起 settle 重试三测；本轮未执行（server 编译链过重，M1-03 已记）｜降级只对 streamable MoE 有效；dense 模型无中间档（不缩 context 重试——assessment 候选层有 served context 分档 `service/server/src/assessment/candidates.rs:5699`，属评估选型而非加载失败降级，衔接待核实）；settle 重试只覆盖 preview，不覆盖实载期短缺（靠③或失败）｜最终失败为 retryable memory_shortage，不半载｜1ca0ab58d｜高

**B08 统一/分离内存双账与自有足迹抵扣**｜资源管理｜已实现｜`budget.rs:164 live_ledger`（unified 时 host=None、Metal wired 时另立 unified_host_ram 双约束 device≤wired 且 device+host≤RAM）、`:292-352 credit_own_host_footprint/effective_host_credit`（抵扣 phys_footprint−ledger_allocated，但封顶于 runtime+vocabulary(+programs)，防虚构 headroom）｜split GPU 分开记 VRAM 与 host staging；unified 合一记；worker 自身已驻留 host 足迹不重复收费｜budget/assessment 单测；本轮未执行｜抵扣封顶是防错设计，但 phys_footprint 读取准确性依赖 OS，未实测｜抵扣不足只会更保守拒绝，不超发｜1ca0ab58d｜高

### 2. 资源记账

**B09 账本单点：每 store 一本账、无 entry 不分配**｜资源管理｜已实现｜`engine/executor/src/memory/ledger.rs:1-65`（设计契约）、`ledger/claims.rs:80 claim_at`、`:104 claim`、`:131 cache`、`ledger/admission.rs:104 Admit`、`:63 Short`、`ledger/reservation.rs:35 reserve/:51 extend`（请求 state 行预留）｜committed 只能经 Ledger::claim、cache 只能经 Ledger::cache，分配路径（granule pool block、arena、weights）以 entry 为分配权，Drop 即归还；Seismic 侧 Entry take/took/freed 是唯一移动 allocated 的路径（承 M1-02 E07，账本归嵌入方即此处）｜`ledger/tests.rs`（4920 行，含 :2187 admit_or_reclaim 系列、:4039 reclaim_until 有界终止）；本轮未执行（编译过重）｜账本在 worker 进程内，进程死账本即弃，靠进程退出回收（B11）；跨进程无总账，service 层只持 device hold 不记字节账（B24）｜准入不过返回 Short{required,available 类}，不先分配后补账｜1ca0ab58d｜高

**B10 账本准确性：journal 对齐采样、others 归因**｜资源管理｜已实现｜`ledger.rs:36-52`（journal 记录每次分配变更的时刻与序，reading 与 ledger 按 store lag 对齐，others = used − allocated_visible）、`ledger/estimate.rs:383 others`、`:538 guarantee`（他人增长保证金）、`:474 budget`（min(grant, in_use+supply)）、`ledger/view.rs:111 read/:132 estimate/:277 shortage`｜每次决策只读一份 Estimate（entries+reading 同一瞬间），不混读；自身分配不移动 others 归因；GPU fence 未完成字节仍记在原 entry 直到 free 返回｜`ledger/dynamics_tests.rs:964`（unobserved/violations 精确断言）等；本轮未执行｜lag 窗口内归因是推算而非实测；guarantee 预测他人增长的质量无硬件/长跑证据｜归因错只影响预算保守度，不产生超发（budget 取 min）｜1ca0ab58d｜高

**B11 泄漏/记账错误检测**｜资源管理｜部分实现｜`ledger/estimate.rs:416 accounting_violations`、`:1336-1352`（OS 精确报告时 ledger 驻留 > store used → violations+1 + tracing::error；非精确平台只计 unobserved_readings）、`ledger/state.rs:382`（shed 不变量注释）｜检测面：记账与 OS 实测对不上时计数+日志，预算按安全侧下调；不 panic、不自愈、不定位到具体 entry。未发现：entry 级泄漏扫描（长期不释放 entry 的枚举/告警）、进程退出时账本残余审计、quarantine 泄漏量统计（M1-02 D06 故意 leak 无计量面）｜dynamics_tests:964 覆盖计数语义；本轮未执行｜只有总量级对账，无归因定位；violations 计数是否对外暴露见 B12｜fail-safe 方向（少发预算），但泄漏本身不被回收，只能等进程重启｜1ca0ab58d｜高

**B12 回收量测证明**｜资源管理｜部分实现（进程内有账面回收，跨进程无量测证明）｜进程内：`ledger/estimate.rs:358 releasing`、`:363 shed`、`view.rs:206 pool_releasing/:215 reconcile_pool_releasing`（granule pool 释放对账，防 shed 永久泄漏）；`engine/scheduler/src/owner.rs:1763 observe`（readings + store_allocations 按类 + serving census）、`engine/src/worker/protocol.rs` HostMessage::Observe / ClaimMeasurementRoom｜进程内释放有 releasing→归还的账面跟踪与对账；但 worker 退出后显存是否已被驱动回收可见，仍只有进程 reap 证明 + 下次 preview 的 settle 重试（B07②），无释放前后 VRAM 差值记录/断言——与 M1-04 I28 一致，本轮在资源层复核无新增量测面。Observe/census 只到 worker 协议与 server 内部（`service/server/src/hardware.rs:414`、`memory_domains.rs:44`），公开 API 是否暴露账本/violations 未发现入口（待核实子项）｜owner observe 相关测试未定位；本轮未执行｜回收未及时可见时表现为下次加载 memory_shortage（retryable），无归因证据区分「真不够」与「还没回收」｜1ca0ab58d｜高

### 3. 资源竞争

**B13 多模型竞争：单例驻留、替换而非共存**｜资源管理｜已实现（单例约束本身）｜`service/server/src/residency/mod.rs:1017 acquire`（状态机 Vacant/Loading/Ready/Releasing 单实例）、`:1146 enqueue_by_priority`｜至多一个模型驻留占显存；异模型请求排队等替换（旧进程退休证明后新进程加载），不存在两模型分显存共存、也无显存配额划分。代价与收益同 M1-04：释放证明严、换模型付冷加载｜mod.rs residency 单测 32 个（M1-04 记）；本轮未执行｜多 instance 并行服务在资源层未发现（非缺陷判定，属架构约束）；排队无上限无超时（M1-03 #18）｜排队者只等不拒（除 retirement failure，B24）｜1ca0ab58d｜高

**B14 多请求竞争显存：准入等待 + relief 阶梯**｜资源管理｜已实现｜`engine/executor/src/memory/shortage.rs:36 Cause{FloorShort,RiseShort,Harm,Pressure}`、`:112 respond`（relief/admission_waits/unload 三段响应）、`engine/scheduler/src/owner.rs:3375 make_resident`（admission_waits 时新请求停在 WaitsOn::Memory；relieve_excluding 先取 cache）、`:2541` admission_waits 状态迁移唤醒｜短缺分四因判定（committed 超 budget / 加 guarantee 超 / 他人 harm / OS pressure）；响应阶梯：cache 按价值让 → 抢占低价值请求（B15）→ 新准入等待 → floor 短缺持续且无 pending 才 unload（B30）。pressure 只 shed cache 不抢请求｜owner.rs:5493 `relief_evicts_exactly_the_requests_its_plan_names`、:5529 `relief_uses_full_over_budget_shortfall...`；本轮未执行（scheduler lib 全量含已知 1 个可复现失败，M1-01 §5，未在本轮复跑定性）｜等待无超时（M1-01 B23）；`owner.rs:4756 check_no_unwakeable_wait` 以 invariant panic 防静默死等——panic 即进程级失败，属 fail-closed 但代价大｜新请求等待不报错；已准入请求被抢占后保留历史待恢复（B15）｜1ca0ab58d｜高

**B15 抢占与恢复（请求级）**｜资源管理｜已实现（仅内存驱动）｜`owner.rs:4745 evict`、`:4804 evicted`（preemption_debt+1、prefix 失效、Parked 轮作废）、`:4895 evictable`（chain holder 不可抢）、`:4900 preempt`（assert relief 只点名可驱逐者）；恢复经 prefix cache fork 或 Replay（M1-01 B19）｜relief plan 点名最低价值请求（永不抢最早准入者，shortage.rs 文件头）→ release_state → 非驻留等待 → 内存回来后 make_resident 重开（prefix 重查，eviction 可能已丢）｜owner/generation 测试；本轮未执行｜无时间片/优先级抢占；被抢请求恢复成本（Replay 全历史）无预算上限，长上下文反复抢占可 thrash——未发现防 thrash 的最小驻留/冷却（待核实子项）｜抢占不丢已接受历史、不给用户报错，表现为延迟｜1ca0ab58d｜高

**B16 warm 与 inference 竞争**｜资源管理｜部分实现｜`residency/mod.rs:1146 enqueue_by_priority`（warm push_front、inference FIFO push_back）、`:1052`（Loading 中来 warm 或无 live inference 时 cancel_loading 抢占进行中加载）、`:1104 supersede_queued_warm`（新 acquire 取代排队中的异 target warm）、`:1076 reconcile_loading`（warm 无竞争时断开不取消）｜warm（显式 ensure 常驻）优先于排队 inference 且可抢占正在进行的异模型加载；inference 之间 FIFO。缺口：无 aging/防饿死，连续 warm 切换可无限推迟排队 inference（M1-03 #23、M1-04 I05 一致，本轮复核代码无新增防护）；warm 插队只到队首一位，后来 warm 再插队首，inference 相对序不变但绝对等待无界｜mod.rs `warm_load_preempts...`×3 等；本轮未执行｜warm 断开不取消加载（有意），inference 断开则可能取消其加载——不对称是设计取舍｜被 supersede 的 warm 收 stopped 错误；inference 只等不拒｜1ca0ab58d｜高

**B17 测量/优化 job 与 inference 竞争**｜资源管理｜已实现｜`service/server/src/device_lock.rs:427 DeviceHold{Share,Job}`、`:441 share`（等待并抢占 job）、`:451 share_after_measurement`（不抢占版）、`:521 admit_request`（被抢 job  gone 后才服务请求）、`:551 try_job`、`:100 Quiet`（被抢 job 退避：clamp(2×p90 gaps,5s,10min)×2^preemptions，上限 10min）；`protocol.rs` ClaimMeasurementRoom（idle resident 旁测量先向 resident worker claim 字节、cache 立即让）｜设备互斥分 Share（residency 加载）/Job（测量）两级：share 到来抢占 job 并等其进程 gone 才 preview/加载（防 spurious memory_shortage，controller.rs:1996 测试）；idle 模型旁测量走 room claim 缩 resident 占用，请求 lease 到来即抢占；job 反复被抢有指数退避防空转｜controller.rs:1996、device_lock 内测试；本轮未执行｜退避只护测量 job 不护 inference 排队（与 B16 对照）；job 进程 kill 后回收仍靠进程退出（B12）｜job 被抢丢弃本轮测量点，不影响 inference 正确性｜1ca0ab58d｜高

**B18 背压在资源层的有无**｜资源管理｜部分实现｜Engine 内：publication credit 有界（M1-01 B07）、请求容量满→Overloaded→503+Retry-After:1（M1-03 #24，`engine/src/worker/session.rs:828`）；资源层本体：admission_waits 是「停准入」而非「拒绝」（B14），residency lease/队列/inbox 全无界（M1-03 #17-19）｜背压信号只在 Engine 入口与输出 credit 两处；排队等 residency/等内存的请求拿不到拒绝信号、只无限等，无 429、无队列深度上限、无等待超时——资源层以等待代替背压｜session/serving 测试；本轮未执行｜与 B06 叠加：conversations=1 的计划 + 无界排队 = 长尾延迟无界且不可见（队列深度是否对外暴露待核实）｜客户端断开是唯一释放排队者的路径｜1ca0ab58d｜高

### 4. 调度优先级

**B19 phase 公平：decode_share 时间份额记债**｜计算｜已实现｜`engine/scheduler/src/policy.rs:110 Scheduler`、`:132 select`、`:200 completed`（contended 时 prefill 轮按 decode_owed=share/(1−share) 记债、decode 轮偿债；默认 share 0.5，M1-01 B16）｜每轮单 phase；prefill/decode 都有等待者时按已完成服务时长记债选 phase，非轮次计数｜`engine/scheduler/tests/policy.rs` 5 测试，本轮实测 5/5 通过（见文末）｜share 为内部 ServiceLimits，用户不可调（B21）；单 phase 轮次使长 prefill 轮内 decode 全等（chunk 上限界定，M1-01 B05）｜—｜1ca0ab58d｜高（已验证）

**B20 请求优先级公式与 chain 绝对优先**｜计算｜已实现｜`policy.rs:72 Operation{waiting_since_ns,service_ns,preemption_debt,holds_chain}`、`:165-185`（chain holder 独占续跑优先于一切；同 phase priority = 等待时长 + locality_seconds×(active+resident+preemption_debt)，平局比 service_ns 再比 identity 确定性排序）｜等待时长项随时间无界增长，理论上防饥饿；locality 项给驻留/被抢者固定加成（秒级）；chain（长 prompt 分块链）持有者绕过优先级独占到链结束｜policy.rs `fairness_is_deterministic_and_selects_all_ready_requests`、`decode_arriving_during_a_chain_is_seen_and_charged`，本轮实测通过｜chain 独占时长 = 整条 prompt 链，无上限抢占点，decode 在链后等待靠记债补偿（B19）而非打断；locality_seconds 数值未核默认值来源（待核实子项）｜—｜1ca0ab58d｜高（已验证）

**B21 用户可控 priority**｜资源管理｜未发现｜`engine/src/worker/protocol.rs:73 Admission{request_id,input,options,constraint,retention,output_capacity}` 无 priority 字段；`engine/serving/src`、`service/api/src`、`service/contracts/src` 全文 grep `priority` 零命中（本轮实测 grep）；scheduler Operation 亦无外部 priority 输入｜用户/租户无法表达请求优先级、权重或配额；唯一「优先」通道是 warm ensure（模型级，B16）与 locality 内部项｜—｜多租户/交互 vs 批处理混跑时无隔离手段，只能靠部署层分实例（而单例约束 B13 使同机分实例亦受限）｜—｜1ca0ab58d｜高

**B22 饥饿防护总览**｜资源管理｜部分实现｜请求级：等待时长进优先级（B20）+ preemption_debt 补偿（B15）+ relief 永不抢最早准入者（shortage.rs 文件头）；phase 级：decode 记债（B19）；job 级：Quiet 退避（B17）。缺口：residency 队列 warm 插队无 aging（B16）、排队等内存/等 residency 无超时淘汰（B18）、chain 独占无打断（B20）｜三层防护在 worker 内完整，service 层（residency 队列）无防护——饿死风险集中在模型切换面而非请求调度面｜policy 5/5 实测覆盖请求/phase 级；residency 级无针对性饿死测试（grep 未发现）｜—｜1ca0ab58d｜高

### 5. Instance/Worker 生命周期资源侧

**B23 acquire/release 与 lease 资源语义**｜资源管理｜已实现｜`residency/mod.rs:498 acquire`、`:1282 make_lease`（token 入 leases BTreeSet、resident_leased 先于发放）、`:41-57 LeaseRelease Drop 通知`、idle 超时 3600s（controller.rs:65 MODEL_IDLE_TIMEOUT）｜lease 持有期间 instance 不 idle-release 不 drain；lease 数无上限（M1-03 #17），资源界靠 worker 内 ledger 而非 lease 计数；drop 即释放 hold，actor 收 LeaseReleased 后 reconcile｜mod.rs lease/idle 测试；本轮未执行｜lease 不携带字节配额，单个 lease 可发任意多请求（B18）｜lease 泄漏（客户端不释放）靠连接断开 drop，无租约超时回收（待核实子项）｜1ca0ab58d｜高

**B24 device hold 与隔离期拒绝**｜资源管理｜已实现｜`device_lock.rs:203 DeviceShare`、`:427 DeviceHold`（worker 持至退休证明）；`residency/mod.rs:1017-1025 acquire` 前置 retirement_failure 检查、`:1163 release_packages` 同查、`:1698 retirement_failure`｜退休未证明期间 acquire 与 release_packages 全拒（防新旧 worker 并存抢设备），只能精确 id stop 重试（M1-04 I09/I16）；device demand 跨 release→next load 不释放 share，测量 job 在此窗口亦被挡（B17）｜mod.rs `unproven_ready_release_blocks_loads_and_removal_until_exact_stop_retry`；本轮未执行｜隔离期拒绝是全有全无（连同模型 acquire 也拒），无降级服务；kill 后 reap 挂死时隔离无界（M1-04 I25）｜waiter 收 worker_retirement_failed（retryable）｜1ca0ab58d｜高

**B25 故障后资源处置：quarantine 故意泄漏**｜资源管理｜已实现（fail-closed 取舍）｜CUDA MemoryGate 持久故障+quarantine 永不释放（M1-02 D06，本轮复核其资源后果）；`engine/scheduler/src/owner.rs:4856 unload`（floor 短缺持续→terminalize_all ModelUnloaded{MemoryPressure}）；sharded quarantine_unload（M1-04 C11 修正：仅 ShardedExecutionOwner）｜不确定 GPU 工作是否完成时，资源宁 leak 不回收（防 use-after-free），进程内无 reset；模型级故障以 unload 全请求终结换资源确定性｜M1-02 实测 138 内含 MemoryGate 测试（前轮证据，本轮未复跑）｜leak 量无计量（B11）；Metal 无持久丢失状态、故障后不 fail-fast（M1-02 D09），三后端故障资源语义不一致｜故障后该设备内存变更永久失效，只能重启进程｜1ca0ab58d｜高

**B26 故障后恢复路径**｜资源管理｜部分实现｜检测+隔离+退休证明已实现（M1-01 C10/M1-04 W12）；恢复只有「下次 acquire 重新加载」一条：无自动重启、无请求重放、无 cache/checkpoint 恢复（纯内存随进程丢）；Whole→Streamed 降级重载（B07③）是加载期恢复而非运行期恢复｜supervisor 明示 Nothing reloads（M1-01 C10）；本轮复核 residency/controller 无新增自动恢复入口（grep restart/reload 仅手动路径，待核实子项：未逐行审 supervisor.rs 全文）｜运行期 OOM/设备丢失后服务停摆到下次请求触发冷加载，首请求付全量加载延迟且可能再遇 memory_shortage｜在飞请求 terminal Failed 不重放｜1ca0ab58d｜中高

### 6. 磁盘资源

**B27 磁盘写入预算：volume reserve + 写账本**｜资源管理｜已实现｜`service/models/src/download.rs:46 VolumeWrites`（written+committed 双账）、`:107 admit_batch`（原子准入 sum≤available）、`:162 DownloadWrites::admit`（每 chunk 写前复查）、`service/models/src/inventory.rs:449 DownloadSpace` trait、`service/server/src/model_store.rs:23-63`（VolumeReserves 注入，reserve 先验为 kernel cache 写速率）｜下载与 kernel cache 共用同一 volume reserve 所有者；并发下载的 committed 互相可见不双花；空间不足保 partial 可续（M1-06 B09）｜download.rs:4199 `concurrent_downloads_are_admitted_only_together_within_the_volume`；本轮未执行｜reserve 数值策略（写速率先验）未深审；账本只记本进程下载写入，外部程序占用靠 available_bytes 实时读数兜底｜InsufficientDiskSpace{required,available}，retryable=false、resumable=true｜1ca0ab58d｜高

**B28 磁盘占用统计与淘汰/GC 的资源侧接口**｜资源管理｜未发现（总量统计与 GC 接口）｜承 M1-06 B21/B26：ModelCache indexes 无淘汰/TTL/总量上限、孤儿 partial/blob 无周期 GC；本轮复核资源侧：header_cache 有 512MiB LRU+pin+grace 与 stored_bytes 统计（`service/models/src/header_cache.rs:872`，M1-06 B20），但模型缓存总量、indexes、partial 的统一占用统计接口与资源管理（预算/淘汰触发）衔接未发现——磁盘只有写入准入（B27）没有存量治理，占用无界增长不触发任何资源层响应（不告警、不淘汰、不拒新下载之外的动作）｜—｜长跑磁盘耗尽可能先于显存成为故障源，且 B27 的拒绝只在下载时出现、无提前预警｜—｜1ca0ab58d｜高

### 7. 资源不足/故障失败行为

**B29 OOM/容量拒绝分类与错误面**｜资源管理｜已实现｜`engine/executor/src/error.rs:206 CapacityError`、`:302`（AllocationCapacity/DeviceRefused/AllocationFailed→Capacity，terminal loss→DeviceError::Lost）、`engine/src/error.rs:434 InsufficientMemory/:437 ContextExceedsMemory/:499 Overloaded`、`:535-556`（State Capacity→InsufficientMemory、LiveSequence 等→Overloaded）、`engine/serving/src/error.rs:277`（InsufficientMemory→503 retryable insufficient_memory）｜容量拒绝与设备丢失严格分开（防把 OOM 当设备死 unload 模型，owner.rs:8003 测试名明示）；错误带 required/available 与 store 身份，retryable 分类明确｜error.rs:884、:975 分类单测；本轮未执行｜AllocationFailed 映射为 CapacityError{DeviceMemory,1,0}（executor/error.rs:315）丢失真实 required/available，错误面数字为占位；驱动层真 OOM（cuMemAlloc 失败）是否全路径走此分类需 GPU 验证（待硬件）｜503+retryable，不静默吞、不假成功｜1ca0ab58d｜高

**B30 短缺响应阶梯与 fail-closed 边界**｜资源管理｜已实现｜`shortage.rs:112 respond`（unload 仅 FloorShort 且跨读数持续 >max(lag,50ms) 且 relief=None 且 releasing=0 且无 pending；admission_waits 条件）、`owner.rs:2526-2549`（unload/admission_waits 执行与唤醒）｜阶梯：cache 让 → 抢请求 → 停准入 → 持续 floor 短缺才 unload 全请求。fail-closed 点：不确定即 leak（B25）、无唤醒路径即 invariant panic（B14）、退休未证明即全拒（B24）。反面：等待无超时是 fail-open 式挂起（B18），与 fail-closed 取向不一致，是本分片最明显的行为不对称｜owner.rs:7363/7386（capacity refusal 不 unload）、:6927 起 unload 条件测试；本轮未执行｜unload 阈值 50ms 跨读数在真实 OS pressure 下是否误触发，无硬件证据｜unload 时全请求 ModelUnloaded{MemoryPressure} 终结，不半死不活｜1ca0ab58d｜高

**B31 资源可观测面（账本/队列/预算对外）**｜资源管理｜待核实｜worker 内 Observe/Census 齐全（B12）；server 内部 hardware/memory_domains 消费 census；但公开 API（/metrics、hardware 端点）是否暴露 ledger 分配、accounting_violations、residency 队列深度、admission_waits 状态，本轮未追完 api 路由全表（M1-03 记无 /metrics 聚合、health 硬编码 ready）｜倾向未发现公开资源指标面，与 M1-01 C18（OTel metrics 未发现）一致；标待核实不下定论｜资源问题（排队、抢占、leak）对运维不可见，只能看日志/tracing｜—｜1ca0ab58d｜中

**B32 多设备（mesh）预算**｜资源管理｜部分实现｜`budget.rs:960 MeshBudget`（per-rank StoreBudget、共享 host 取 min、fits_per_rank 全 rank 同时满足）、`:1017 from_budgets`（P>1 时 unified/wired/own-credit 归零）｜预算层支持多 rank 且 P=1 与单设备零语义分叉；但 P>1 时 Metal unified 与自有足迹抵扣被禁用（更保守）；mesh 执行路径本身 M1-01 B02 记待核实，本轮只核预算面｜budget 内 mesh 单测未定位；本轮未执行｜多卡真实竞争/故障隔离（MemoryGate 按 ordinal，M1-02 D11）无硬件验证｜任一 rank 不 fit 全拒，不部分加载｜1ca0ab58d｜中高

## 本轮实测

- `cargo test -p magnitude-scheduler --test policy --locked`（CARGO_BUILD_JOBS=2）：**5 passed / 0 failed**（availability_reconsideration_is_epoch_gated、contended_phase_share_is_charged_by_completed_service_time、decode_arriving_during_a_chain_is_seen_and_charged、fairness_is_deterministic_and_selects_all_ready_requests、selection_has_no_request_count_limit）。编译含 executor/generation 依赖，executor lib 195 条 warning（未统计分类）。
- executor supply/budget 过滤测试（`cargo test -p magnitude-executor --lib --locked -- supply:: budget::`）：**未执行**——编译约 13 分钟未进入测试执行（tail 缓冲无输出），主动终止；与 M1-01/M1-03 executor 编译过重记录一致。B01/B04/B05 相关单测存在但本轮通过状态待核实。
- 其余（executor lib 全量、scheduler lib 全量、server/residency、models）：未执行。原因：executor lib 测试编译过重（M1-01/M1-03 多次超时记录）、scheduler lib 已知 1 个可复现失败待定性（M1-01 §5，本轮不复跑冒充）、server 依赖链编译超时（M1-03 §C.3）；无 GPU，物理显存行为全部待 3090Ti。

## 最大缺口（资源侧）

1. **等待代替背压**：conversations=1 的 KV 计划（B06）+ residency/内存排队无界无超时无拒绝信号（B13/B16/B18），长尾延迟无界且（B31）不可见；warm 插队无 aging 可饿死 inference。
2. **回收只有进程证明**：跨进程显存回收无量测差值（B12），leak/quarantine 无计量无定位（B11/B25），故障恢复只有下次 acquire 冷加载（B26）。
3. **磁盘只有写入准入、没有存量治理**：总量统计与 GC 接口未发现（B28，承 M1-06 无界增长）。
4. **无用户 priority/配额**（B21），多租户隔离在资源层无手段。


---

# M1-07 分片 C：可观测性中的资源指标（分片审计记录）

- 审计对象：`~/workspace/magnitude-next`，分支 `fix/p3-reactor-teardown-lifecycle`，源码基线 `1ca0ab58d`（本地另有 docs 提交 `abc6c010b` 仅审计文档，已核 diff 只有 `reports/capability-audit/` 6 文件）。下文行号均为基线行号。
- 范围：Metrics / Tracing / 日志 / 推理可观测 / Worker·Instance 状态可观测 / 系统诊断 / 告警·阈值，全仓（Rust `inference/` + TS `packages/`、`cli/`、`desktop/`、`web/`）核实。
- 前序结论复核：M1-01 C18「OTel metrics 未发现」——**需修正**：seismic runtime 有 OTel metrics 仪器且有调用方（C03），但全仓无 MeterProvider 安装，实际记录进 no-op，结论效果不变、机理不同。M1-03「无 /metrics、health 恒 ready、OTLP opt-in」属实（C01/C20/C07）。M1-04「无心跳探活」属实且本分片不重复立条（见 C23）。M1-03「无 token 聚合」仅 ICN 侧属实，ACN 侧有聚合（C17）。
- 测试执行说明：TS 侧仓库无 `node_modules`，未装依赖，TS 测试全部**未执行**（如实标注）。Rust 窄测试实测结果见各条「测试状态」与文末汇总。

计数：26 条——已实现 10、部分实现 9、未发现 7、待核实 0（见文末汇总表）。

---

### C01 /metrics 端点
- 领域：可观测性
- 实现状态：**未发现**
- 源码位置：`inference/service/api/src/lib.rs:301-395` `app()` 全路由表（protected 34 条 + `/health` + merge serving 7 条），无 `/metrics`；全仓 `git grep '"/metrics"'`（*.rs/*.ts/*.tsx）零命中。ACN（`packages/acn/src/server.ts` 路由）亦无。
- 调用链：无。
- 测试位置：无。
- 测试状态：未执行（无此功能，无测试可跑）。
- 约束：观测只能靠日志/trace/状态接口拉取（C18/C19），无 Prometheus scrape 面。
- 失败行为：请求 `/metrics` 得 404（axum 默认），无指标可抓。
- 证据 SHA：1ca0ab58d
- 可信度：高（全路由表 + 全仓 grep）

### C02 Prometheus 指标导出
- 领域：可观测性
- 实现状态：**未发现**
- 源码位置：全仓 `git grep -i prometheus`（*.rs/*.toml/*.ts/*.tsx/*.json，除 bun.lock）零命中；无 prometheus exporter 依赖。
- 调用链：无。
- 测试位置：无。测试状态：未执行。
- 约束：与 C01 同；外部监控系统（Prometheus/Grafana）无接入点，只能接 OTLP traces/logs（C07/C08）。
- 失败行为：无导出。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C03 OTel metrics 仪器（seismic 层）
- 领域：可观测性
- 实现状态：**部分实现**（仪器与调用方真接线，但无 provider 承接，实际为死记录）
- 源码位置：`inference/seismic/runtime/src/telemetry.rs:78-112` `Instruments`/`instruments()`/`record_preparation`/`record_call`，5 个仪器：`seismic.preparations`（counter）、`seismic.preparation.duration_ms`（histogram）、`seismic.calls`（counter）、`seismic.call.duration_ms`（histogram）、`seismic.call.allocated_bytes`（histogram），属性 `seismic.entry`/`seismic.backend`（driver.rs `Prepared::attributes`）。
- 调用链：`inference/seismic/runtime/src/driver.rs:1791` prepare 完成→`record_preparation`；`driver.rs:2166` `PreparedHandle::call` 成功→`record_call(elapsed, allocated_bytes)`。但全仓 `git grep set_meter_provider` 零命中；ICN telemetry（`inference/service/server/src/telemetry.rs:62-146` `init`）只装 tracer+logger provider；engine CLI `Telemetry::open`（`inference/engine/src/telemetry.rs:56-71`）只装 tracer；ACN `packages/acn/src/tracing.ts` Otlp layer 只 traces+logs。global meter 恒为 no-op。
- 测试位置：无专测（telemetry.rs 无 tests 模块）。
- 测试状态：未执行（无测试）。
- 约束：仅 kernel prepare/call 两类、仅成功路径记录（call 失败 `?` 提前返回不记录，driver.rs:2163-2166）；无资源类 gauge（显存/队列/延迟分布均不在内）。
- 失败行为：静默丢弃——记录调用本身不报错、无日志，运维无从知道指标没出去。
- 证据 SHA：1ca0ab58d
- 可信度：高（仪器+调用方+provider 缺席三方核实）

### C04 资源指标真采集：硬件快照（显存/内存/磁盘 free bytes）
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：`GET /api/v1/hardware`（`inference/service/api/src/lib.rs:303` 路由、`:884-894` `hardware` handler）；`inference/service/server/src/hardware.rs:88-105` `snapshot_with`、`:111-121` `merge_resident`、`:181-411` `snapshot`。字段：host RAM `current_free_bytes`（真采样）、device memory `current_free_bytes: Option`、volumes free、access path grant remaining、executor availability+stable_capacity、backend_diagnostics、captured_at、topology_fingerprint。契约 `inference/service/contracts/src/inventory.rs:161,180,192`。
- 调用链：HTTP→`HardwareInventory::snapshot`（hardware.rs:159-179）→`inventory.sample()` 新鲜采样 + `resident.observe()`（worker `Observe` 协议，`inference/engine/src/worker/protocol.rs:128,308-310` `MemoryObservation{ census, stores: Vec<StoreHeadroom> }`）合并显存 headroom。
- 测试位置：`hardware.rs` tests：`resident_readings_update_only_their_physical_store`(:413)、`served_volumes_carry_their_roles`(:457)、`snapshot_keeps_physical_identity_and_all_placement_references`(:481)、`snapshot_succeeds_when_resident_memory_observation_fails`(:541)；api `hardware_endpoint_returns_the_provider_snapshot`（lib.rs:2486）。
- 测试状态：未执行（见文末实测说明：server crate 编译超时）。
- 约束：**显存 live free 仅在有 resident worker 时才有值**（service 不开 executor，hardware.rs:5-6 注释；无驻留模型时 `current_free_bytes=None`，:290）；拉取式快照，无历史序列、无推送（变化靠 C19 invalidation 触发重拉）；字段是 headroom（可用量）而非 used/utilization。
- 失败行为：resident 观察失败→warn 日志 + 省略显存读数、快照仍 200（:166-175）；采样错误→`memory_observation_unavailable`（retryable）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C05 GPU/CPU 利用率、温度、功耗指标
- 领域：可观测性
- 实现状态：**未发现**
- 源码位置：全仓 grep `utilization|nvml|gpu_util|power_draw|temperature`（*.rs/*.toml）无硬件利用率采集（temperature 命中均为采样参数；NVML 仅 `inference/engine/executor/src/memory/ledger/grant.rs:20` 注释提及计数口径，无调用）。CPU% 仅 agent 侧 shell 子进程采样：`packages/agent/src/workers/process-metrics.ts`（5s 周期 `ps` 采样 detached shell 进程 cpu/rss，发布 `shell_process_metrics` 事件），**不覆盖 inference worker/ICN/ACN 自身**。
- 调用链：无（推理面）。
- 测试位置：无（推理面）。测试状态：未执行。
- 约束：判断「GPU 是否在忙/热降频」无任何信号；只能从请求 timings（C14）与 census（C18）侧面推。
- 失败行为：无信号。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C06 队列深度 / 请求延迟聚合指标
- 领域：可观测性
- 实现状态：**未发现**
- 源码位置：无 queue_depth/in_flight/active_requests 暴露面（grep engine/scheduler/service 仅内部调度变量）；worker 协议只有单请求 `Status{request_id}→RequestProgress{state,prompt/cached/resident/output_tokens}`（protocol.rs:125-127,197-205）与 census 推送（:313-315），无聚合计数。ICN 无请求数/错误率/延迟直方图（C01/C03 均无）。
- 调用链：无聚合链；单请求进度经 serving progress 事件（chat.rs `ChatCompletionProgress::Prefill{completed,total,cached}`）给请求方本人。
- 测试位置：无。测试状态：未执行。
- 约束：过载（排队堆积）从外部不可见；与 M1-03「Service 层零背压」叠加，排队无界且不可观测。
- 失败行为：无信号，只能事后从完成日志（C12）数。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C07 OTLP traces（opt-in）
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：ICN `inference/service/server/src/telemetry.rs:62-146` `init(export)`：env `MAGNITUDE_OTEL_ENDPOINT`/`OTEL_EXPORTER_OTLP_ENDPOINT`/`MAGNITUDE_OTEL=1`（默认本地 Motel `http://127.0.0.1:27686`）/`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`（:219-255 `otlp_endpoints`），HttpJson、BatchSpanProcessor 1s（:82-96）；仅 `Serve` 命令启用（main.rs:163）。ACN `packages/acn/src/tracing.ts:24-44` `TracingLayer` 同 env 规则，`Otlp.layerJson` 1s 导出。Engine CLI 独立：`--telemetry <endpoint>` 默认 `http://127.0.0.1:27686/v1/traces`（`inference/engine/cli/src/main.rs:120,165,350`；`inference/engine/src/telemetry.rs:49,56-71` SimpleSpanProcessor）。消费方：`packages/acn-dashboard/src/server.ts:122` 查 Motel `/api/traces/search`。
- 调用链：env→provider 安装→tracing span 层（ICN）/Effect tracer（ACN）→OTLP-HTTP JSON 批量导出；W3C traceparent 入站传播（telemetry.rs:169-186 `http_request_span` set_parent + TraceContextPropagator :63）。
- 测试位置：`telemetry.rs:559` `signal_endpoints_accept_a_base_or_signal_url`（仅 endpoint 拼接）。
- 测试状态：未执行（见文末实测说明：server crate 编译超时）。
- 约束：默认关（无 env 零导出、零开销）；**worker 进程强制关**（worker_process.rs:142-148 清 OTEL env + `init_worker` 只 stderr，main.rs:135）——推理执行本体（prefill/decode/kernel）不在 trace 内；导出失败静默（engine 侧注释明示 ignore，ICN batch processor 无失败上报面）。
- 失败行为：collector 不可达→批次丢弃，服务不受影响、无告警。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C08 OTLP logs（opt-in）
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：ICN telemetry.rs:98-146 `LogExporter`+`BatchLogProcessor` 1s + `OpenTelemetryTracingBridge`，`EventTimestampProcessor`(:151-167) 补事件时间；env 同 C07（`OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`）。ACN tracing.ts 同 layer 含 logger 1s 导出。
- 调用链：tracing 事件→stderr 层 + OTel log 层双写（telemetry.rs:128-133）；导出 payload 经 `RedactingHttpClient` 脱敏（C10）。
- 测试位置：无 logs 导出专测。测试状态：未执行（无测试）。
- 约束：默认关；worker 日志不进 OTLP（只 stderr→ICN 转记，见 C12）；otel/reqwest/hyper 自身日志被 filter 关掉（:211-217）。
- 失败行为：同 C07 静默丢弃。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C09 Span 覆盖面
- 领域：可观测性
- 实现状态：**部分实现**
- 源码位置：ICN：`http.request` span（telemetry.rs:174-185，method/route/path/version）+ TraceLayer on_response INFO（main.rs:273-276）；`#[tracing::instrument]` 全仓 service+engine 共 24 处（如 api lib.rs:883 `icn.hardware.snapshot`、:668 ensure、:722 stop、:705 preview）。Seismic：`seismic.prepare`（driver.rs:1697，含 variants/planning solver work/elapsed/memory 属性 :1752-1790）、`seismic.call`（driver.rs:2163）、`seismic.workflow.reached-admit`（workflow/native.rs:636）。Engine：`compile grammar`/`loosen schemas`/`nonconforming output`（engine/src/telemetry.rs:104,163,187，有调用方 chat/operations.rs:66,70、chat/session.rs:523,535）。
- 调用链：ICN 进程内 span 树完整（HTTP→instrument）；但 worker 进程无 provider（C07），seismic/engine span 在生产路径（worker 内）全部 no-op，仅 engine CLI 独立运行时才导出。
- 测试位置：无 span 专测。测试状态：未执行。
- 约束：`span_import`（engine/src/telemetry.rs:214-230 权重导入 span）**零调用方**（M1-01 C18 属实）；无 per-request 推理 span（prefill/decode/admission 无 span，耗时只在响应 timings C14 与完成日志）；span 属性无 token/队列/显存字段。
- 失败行为：无 provider 时 no-op，不影响执行。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C10 日志/导出凭据脱敏
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：Rust `inference/service/server/src/telemetry.rs:260-376` `redact`/`credential_at`/`Redacted` writer/`RedactingHttpClient`：HF token `hf_<≥8 字符>`→`hf_***`、Bearer→`Bearer ***`；stderr 层与 worker subscriber 与 OTLP 导出三处全覆盖（:192-200,203-209,84,100）。TS `packages/utils/src/redact-secrets.ts` 同规则（HF + Authorization bearer/basic），`openLogFile` 写入前脱敏（log-file.ts:57）。
- 调用链：tracing 事件→Redacted writer→stderr；OTLP payload→RedactingHttpClient→collector；子进程输出→log-file append→redactSecrets→磁盘。
- 测试位置：telemetry.rs:404 `hugging_face_tokens_and_bearer_credentials_are_masked`、:469 `a_configured_token_never_reaches_the_log`（真起本地 HTTP 401 场景全链断言）。
- 测试状态：未执行（见文末实测说明：server crate 编译超时）。
- 约束：规则仅 HF token 与 Bearer/Basic（TS 含 basic、Rust 不含）；其他密钥形态（API key、URL query token、cookie）不在规则内；ACN OTLP 导出（tracing.ts）无脱敏层（靠不记录凭据，待核实子项：未全查 ACN 日志点）。
- 失败行为：未命中规则的凭据原样落日志/导出。
- 证据 SHA：1ca0ab58d
- 可信度：高（Rust 侧）；ACN 侧中

### C11 日志结构化程度与级别
- 领域：可观测性
- 实现状态：**部分实现**
- 源码位置：Rust 三进程均 `tracing_subscriber::fmt` **文本格式**（无 `.json()`，全仓 grep 零命中）：ICN stderr 层带 thread names（telemetry.rs:203-209），worker 无色（:192-200），engine CLI `log_to_stderr`（engine/src/telemetry.rs:36-44）。级别：`RUST_LOG` EnvFilter、默认 info、非法 filter 拒绝启动（engine/src/telemetry.rs:18-26）；worker 被 launcher 固定 `RUST_LOG=error,magnitude_engine=info,magnitude_executor=info,magnitude_scheduler=info,seismic_vulkan=warn`（worker_process.rs:144）；ICN 由 icn lifecycle 默认 `info,tower_http=warn`（packages/icn/src/lifecycle/index.ts:416）。事件量：engine/src 60 处、service 145 处、seismic/runtime 35 处、seismic/io 11 处 tracing 事件；带结构化字段（同行 `=` 粗计）约 engine 10/60、service 45/145、seismic 10/106——字段化不一致。TS agent logger 为结构化 JSON entry（packages/logger/src/index.ts:65-95，level/timestamp/msg+字段），落 session jsonl。
- 调用链：tracing 宏→fmt 文本→stderr（→TS 侧 log-file 落盘 C13）或 OTLP logs（C08，结构化由 bridge 保留字段）。
- 测试位置：无格式专测。测试状态：未执行。
- 约束：stderr 文本非 JSON，外部采集需解析；无 request-id 贯穿日志（x-request-id 仅错误响应头，api lib.rs:621-637，每错误新生成、与日志无关联）；无采样/限速（高频 warn 可刷屏，靠级别过滤）。
- 失败行为：`RUST_LOG` 非法→进程启动失败报错（fail-closed，好行为）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C12 资源事件日志
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：worker 启停 `residency/worker.rs:67` started(pid)、`:74-76` exited(pid,status,非正常 warn)、`:419` terminating(pid,code,reason)、`:545` worker stderr 逐行转记 warn(pid,message) + DiagnosticTail 16KiB 拼 loss reason（M1-04 W21）；模型 ready `residency/controller.rs:1604`（device,active_devices）；状态发布 `residency/mod.rs:1870-1915`（Loading/Ready/Releasing/Vacant info）；内存压力卸载 `residency/supervisor.rs:136` warn；kill 失败 error（controller.rs:1068、mod.rs:150）；请求完成 `serving/src/chat.rs:1894-1901` info（completion.id,model.id,finish.reason,input/output tokens,prompt.ms,decode.ms）；硬件快照 resident 观察失败 warn（hardware.rs:169-172）；OS 压力事件源丢失 warn（executor memory/ledger/pressure.rs `lose()`）。
- 调用链：事件→tracing→stderr/OTLP（C08/C11）；worker stderr→ICN drain→warn 转记+tail。
- 测试位置：worker tail/lines 测试（M1-04 W21 已记）；本轮未单独跑。
- 测试状态：未执行（沿 M1-04 记录，本分片窄测未覆盖）。
- 约束：无周期性资源水位日志（显存/队列不打点，只能拉 C04/C18）；census 变化不打日志（只推送状态 C18）。
- 失败行为：日志丢失不影响退休证明/状态机（M1-04 W21）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C13 日志轮转与保留
- 领域：可观测性
- 实现状态：**部分实现**
- 源码位置：TS `packages/utils/src/log-file.ts:19-60` `openLogFile(file,maxBytes)`：单文件上限、轮转一次到 `<file>.1`（即保留约 2×上限）、dropping queue 4096、写失败静默、目录 0700/文件 0600、写入前脱敏。调用方：desktop.log 10MiB（desktop/src/desktop-log.ts:8）、ICN 子进程日志 10MiB（packages/icn/src/lifecycle/index.ts:468）、daemon child-output 10MiB（child-output.ts:8,13）。Rust 侧无文件日志（只 stderr，轮转全靠 TS launcher 的 log-file；裸跑 ICN/worker 时 stderr 无界、由外部重定向决定）。TS session 诊断 jsonl（packages/storage/src/io/storage.ts:531-539 `appendDiagnosticJsonLines`）**无容量上限**；serving-usage sqlite（C17）无 prune/保留期。
- 调用链：子进程 stdout/stderr→child-output/icn lifecycle→openLogFile append→磁盘。
- 测试位置：`packages/utils/src/log-file.test.ts` 3 测（:15 append+close flush、:29 超限轮转、:41 打开时已超限轮转）。
- 测试状态：未执行（无 node_modules，未装依赖）。
- 约束：只保留一代 `.1`（约 20MiB 上限/文件），无按天保留、无压缩；队列满时丢日志（dropping）；session jsonl 与 usage DB 无界增长。
- 失败行为：打不开文件→append 变 no-op，服务照常（log-file.ts:52）；写失败→close 后续丢弃。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C14 推理耗时分解（prefill/decode/TTFT）
- 领域：可观测性
- 实现状态：**部分实现**
- 源码位置：`GenerationTimings{prompt_ms,decode_ms,time_to_first_token_ms,sampler_ms,parser_ms,draft_tokens,accepted_draft_tokens}`（`inference/engine/chat/src/output.rs:84-92`）；完成时真填充：prompt/decode 为 engine 物理计时 ns（`inference/engine/src/chat/session.rs:388-389` ← worker `ExecutionTimings{prompt_ns,predicted_ns}` protocol.rs:213-217）、TTFT=host 观察 first_output-started（session.rs:390）、parser 实测（:392）；流式快照为 host 观察 elapsed（:446-449）。暴露：Chat 响应 `timings` 全字段（serving/chat.rs:500,669-690 `timing_values`，含 prompt/predicted per-token 与 per-second）；流式 `timings_per_token=true` 时逐 chunk 累计快照（chat.rs:1876-1882），终帧恒带（:1902-1927）。
- 调用链：worker Completed{timings}→session 组装 Completion→serving timing_values→HTTP 响应/SSE。
- 测试位置：serving tests.rs:2120 `streams_cumulative_timings_on_group_terminal_deltas`、:2182、:2201、:2237、:1627。
- 测试状态：未执行（serving 包未单独跑；本轮编译预算耗在 server crate，见文末）。
- 约束：**`sampler_ms` 硬编码 0.0 占位**（session.rs:391,449 两处），字段在、值假；Responses/Anthropic 协议**不暴露 timings**（responses.rs/anthropic.rs 只有 usage，grep 核实）；排队等待时间不单独分解（TTFT 含排队+prefill，无法拆）；无 admission/queue 段。
- 失败行为：失败请求无 timings（只有 error）；throughput 在 0 token/0ms 时回 0（chat.rs:694-700）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C15 Token usage 统计（单请求）
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：`TokenUsage{input,cached_input,output,reasoning_output}`（chat/output.rs:75-81），worker `DetailedUsage` 上报（protocol.rs Completed）；三协议暴露：Chat `usage{prompt,completion,total,prompt_tokens_details.cached}`（serving/chat.rs:541-545,653-664）、Responses `usage{input,cached,output,reasoning,total}`（responses.rs:645-654,1197-1205）、Anthropic `usage{input(扣 cache),cache_read,output}`（anthropic.rs:790-801）。另有 `POST /v1/...count` 类 token 计数端点（chat.rs:1965-1968 count）。
- 调用链：engine usage→session Completion→各协议 usage_values。
- 测试位置：serving tests（usage 断言多处，如 tests.rs:2237）；未单独跑。
- 测试状态：未执行（本分片窄测未覆盖，见文末）。
- 约束：reasoning tokens 为 host 重新 encode 估算（session.rs:371-384），非 engine 直报；Anthropic 流式 start 事件 cache 证据为 0（observer 注释，serving-usage-observer.ts:48-51）。
- 失败行为：失败/取消请求 usage 不完整（ACN 侧记 incomplete，C17）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C16 吞吐与 TTFT 暴露
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：单请求：Chat timings `prompt_per_second`/`predicted_per_second`/`time_to_first_token_ms`（serving/chat.rs:670-683，decode 吞吐按 generated-1 计）；聚合：ACN `ServingUsageSnapshot{tokensPerSecond,timeToFirstTokenMs(均值),speedSamples,latencySamples}`（packages/acn-protocol/src/schemas/serving-usage.ts:13-33；serving-usage.ts:115-121 SQL AVG+decodeRate），web 消费 `web/src/components/serving-usage.tsx`。
- 调用链：响应 timings→ACN observer 抽取（C17）→sqlite→GetServingUsage RPC（acn boundary/acn.ts:110）→web。
- 测试位置：serving-usage.test.ts:43,52（样本排除/decode 速度口径）；observer.test.ts:13,25。
- 测试状态：未执行（无 node_modules）。
- 约束：聚合 TTFT 只有均值、无分位数；吞吐为完成请求的事后均值，非实时速率；直连 ICN（绕过 ACN 网关）的请求不进聚合。
- 失败行为：无样本→null（不造假 0）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C17 Token 聚合统计（跨请求）
- 领域：可观测性
- 实现状态：**部分实现**（ACN 侧真聚合；ICN 本体无）
- 源码位置：`packages/acn/src/serving-usage.ts:31-141` `ServingUsageLive`：sqlite `serving-usage.sqlite`（WAL+FULL sync，:52-64），record/read（Today/AllTime、按模型、53 周日活动、incomplete 计数、recordingFailures）；采集靠**旁路嗅探**：`serving-usage-observer.ts` `makeUsageFetch`（:98-141 pull-through 解析 chat/responses/messages 响应 usage+timings，16MiB 上限）+ `makeUsageWebSocket`（:144-179）。
- 调用链：ACN inference gateway fetch/WS→observer→usage.record→sqlite；读经 GetServingUsage RPC。
- 测试位置：serving-usage.test.ts 9 测（:17-115）、serving-usage-observer.test.ts 8 测（:13-77）。
- 测试状态：未执行（无 node_modules）。
- 约束：只统计经 ACN 网关的流量；嗅探失败/超限/压缩响应记 incomplete 或丢弃（observer.ts:106-130）；无保留期/prune（C13）；ICN 自身无计数器，直连 ICN 无聚合（M1-03 结论在此口径下属实）。
- 失败行为：记录失败只计数+logError、不影响 serving（serving-usage.ts:92）；DB 损坏→read 回 Unavailable 而非空历史（:139）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C18 Worker/Instance 状态查询面
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：`GET /api/v1/instances` + `GET /api/v1/instances/{id}`（api lib.rs:355-359,741-781）；快照 `{revision,instances[]}`，lifecycle Loading{stage,fraction,planned_allocation}/Ready{allocation,device,devices,mesh}/Stopping/Stopped/Failed{failure{code,message,retryable,MemoryShortage}}（contracts/models.rs:325-374）。allocation 来自 worker census 真推送：`AllocationCensus{stores: Vec<StoreAllocation{model,context,compute,auxiliary bytes}>, serving: ServingCensus{group_places,group_capacity,experts}}`（engine/src/census.rs:15-18、executor domain/state.rs:114-128、scheduler serving.rs:9-17），supervisor `publish_census`（residency/supervisor.rs:166-）→`allocation_observed`（residency/mod.rs:992-）更新 Ready allocation 并 publish。单请求状态：worker `Status→RequestProgress`（protocol.rs:197-205，含 MemoryBlocked/Preempted/OutputBlocked）。
- 调用链：worker Census 推送（变化时、非定时，protocol.rs:311-315）→supervisor 校验→residency actor→snapshot/HTTP；Observe 按需拉 MemoryObservation（C04）。
- 测试位置：api `exposes_the_authoritative_model_instances_snapshot`；supervisor census 3 测（M1-04 I19）。
- 测试状态：未执行（本分片窄测未覆盖）。
- 约束：无 worker pid/进程指标在实例面（pid 只在日志 C12 与 ACN health）；无队列/活跃请求数（C06）；terminals 每模型只留最新一条、仅内存（M1-04 I03/I24）。
- 失败行为：census 越界→WorkerFailed(worker_census_invalid)（M1-04 I19）；actor 停→500。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C19 状态事件接口（SSE invalidation）
- 领域：可观测性
- 实现状态：**已实现**
- 源码位置：`GET /api/v1/events?topics=`（api lib.rs:360 路由、:793-877 `watch_inference_events`）：多路复用 instances/local-models/downloads/model-assessments/hardware 五 topic，事件 `event: invalidation` + `{topic,revision}`，KeepAlive、shutdown 时结束；instances 变化同时发 instances+hardware 两 topic（:835-847）。
- 调用链：residency publish→broadcast invalidation→SSE；客户端收到后重拉 snapshot/hardware（拉模型，非推送状态本身）。
- 测试位置：未定位专测（grep events SSE 测试无明确命中）。
- 测试状态：未执行。
- 约束：只发 revision 失效通知、无状态 payload、无历史回放（断线重连靠 revision 对账）；无资源水位事件（显存变化只在 census 改变 allocation 时顺带触发 instances invalidation）。
- 失败行为：topic 非法→400；controller 未配置→500。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C20 状态真实性（硬编码 vs 实测）
- 领域：可观测性
- 实现状态：**部分实现**
- 源码位置：假：ICN `/health` `ready:true` 硬编码（api lib.rs:641-650），不查 residency/worker/设备（M1-03 #33/M1-04 I22 属实）；`sampler_ms=0.0`（C14）；`/v1/models` `created=0`（M1-03）。真：instance lifecycle/allocation（C18 census 实测）、hardware free bytes（C04 实测、显存无驻留时诚实 None）、load fraction 按实测工作量单调（contracts/models.rs:335-339）、usage/timings（C14/C15）。投影偏差：Ready 且 replacement 队列非空时 snapshot 投影 Stopping 而实际仍服务（M1-04 I03）。
- 调用链：见各条。
- 测试位置：api lib.rs:2854 health 只测放行不测 ready 语义。
- 测试状态：未执行（本分片未跑 api 包）。
- 约束：编排层若按 readiness 用 health 会放行到不可用实例；其余状态面基本诚实（缺数据用 None/null 而非造数，C04/C16）。
- 失败行为：worker 全挂/RetirementFailed 隔离期 health 仍 200 ready:true。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C21 系统诊断面（命令/端点）
- 领域：可观测性
- 实现状态：**部分实现**
- 源码位置：有：`GET /api/v1/hardware` 含 backend_diagnostics（发现层诊断，hardware.rs:337-351）；SIGUSR1 线程栈+owner 状态报告、致命信号自动报告（`inference/engine/executor/src/diagnostics.rs:1-40`，install 于 process.rs:32，register 于 watchdog.rs:189/watched.rs:264）；worker stderr DiagnosticTail 16KiB（C12）；测量 job 失败诊断落盘（assessment/measurement.rs:564,821-945 hang timeout+stderr）；catalog diagnostics（models/catalog.rs:143,3160）。无：doctor/diagnose CLI 命令（cli/src/commands/ 无，grep doctor 零命中）、无 `/diagnostics` 端点、无一键打包日志/状态的支持包导出（grep 未发现）。
- 调用链：kill -USR1→reporter 线程→stderr/文件；其余为拉取式接口与日志。
- 测试位置：executor tests/diagnostics_stacks.rs；measurement.rs:2118 hang 诊断测。
- 测试状态：未执行（窄测未覆盖）。
- 约束：SIGUSR1 仅 Unix；诊断信息分散在日志/接口/文件三处，无统一入口；无远程诊断（桌面用户报障靠手动收集 log-file C13）。
- 失败行为：owner 卡死时报告明示 held、不阻塞（diagnostics.rs 注释）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C22 错误聚合
- 领域：可观测性
- 实现状态：**未发现**
- 源码位置：全仓 grep `sentry|crashpad|crash.?report|bugsnag|rollbar|error.?aggregat`（*.rs/*.ts/*.toml/*.json）无命中（仅 Sinkhorn 误报）。错误只落：日志（C11/C12）、instance terminal Failed{code,message,retryable}（C18）、请求 error 响应、measurement attempt 诊断（C21）。无错误计数/率、无跨进程错误汇总、无上报。
- 调用链：无。
- 测试位置：无。测试状态：未执行。
- 约束：故障率趋势不可见；与 C06 叠加，过载与故障只能事后翻日志。
- 失败行为：无聚合信号。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C23 健康检查深度
- 领域：可观测性
- 实现状态：**未发现**（深度检查；浅层 health 存在见 C20）
- 源码位置：ICN health 不查 residency/worker/设备/磁盘（api lib.rs:641-650）；ACN health 只回生命周期 state、Ready 才 200 否则 503、匿名只给 state（packages/acn/src/server.ts:677-688），不查 ICN/worker/模型可用性；Ready 后无周期心跳/探活（M1-04 D28/W11 属实，本轮 grep heartbeat 于协议面无新增）。
- 调用链：外部探活→health→状态回显。
- 测试位置：acn server.test.ts（M1-04 D17）；api lib.rs:2854。
- 测试状态：未执行（TS 无依赖；api 包未跑）。
- 约束：进程挂死（活着不响应）health 仍可能 200；worker 假死无检测（M1-04）。
- 失败行为：假阳性 ready（C20）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C24 资源阈值告警
- 领域：可观测性
- 实现状态：**未发现**
- 源码位置：全仓 grep `alert` 于 service/engine/acn 无告警机制（notification 命中均为 residency 内部通知枚举）；无显存/内存/磁盘阈值配置、无 webhook/桌面通知/邮件告警。阈值类逻辑只有内部控制用途：idle 超时释放（M1-04 I10）、内存压力卸载（C25）、准入 fit 拒绝——均不产生面向运维/用户的告警信号。
- 调用链：无。
- 测试位置：无。测试状态：未执行。
- 约束：资源耗尽的第一信号是请求失败/模型被卸载，而非事前告警。
- 失败行为：无告警。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C25 内存压力信号（产生与消费）
- 领域：可观测性
- 实现状态：**已实现**（内部消费闭环；不对外告警，见 C24）
- 源码位置：产生：OS 事件（macOS memorypressure / Linux PSI trigger / Windows low-memory，`seismic::PressureEvents`）→`inference/engine/executor/src/memory/ledger/pressure.rs:1-120` `Pressure`（每 store 一 watch、事件计数、唤醒所有 watching load；OS 不给事件时降级为其它事件时读）；`domain/reader.rs:193-196` `watch_pressure`；scheduler `owner.rs:1654` `domain.watch_pressure(wakes.pressure())`。消费：`scheduler/worker.rs:437-452` `Wakes::pressure`→`Event::MemoryPressure`→owner 驱逐 idle prefix cache/卸载（owner.rs:1207 `ModelUnloadCause::MemoryPressure`）→worker `Unloaded{MemoryPressure}`（execution.rs:280 Draining）→supervisor 释放实例 reason=memory_pressure（supervisor.rs:133-142）→instance Stopping/Stopped 可见（C18）+ warn 日志（C12）。退出码 10（residency/worker.rs:39）。
- 调用链：OS→ledger Pressure→owner wake→卸载→supervisor→状态面/日志。有人消费：是，内部自动处置；无人告警：是（C24）。
- 测试位置：scheduler worker.rs:867 `a_memory_pressure_event_runs_the_owner`；supervisor.rs:319 `engine_unload_for_memory_pressure_releases_the_instance`；execution.rs:4813 压力驱逐测。
- 测试状态：未执行（窄测未覆盖）。
- 约束：仅 host RAM 压力有 OS 信号，显存压力无对应事件源（靠 ledger 读数/准入）；Linux 无可写 PSI 时静默降级（pressure.rs:14-16）；不自动重载（M1-04 I13）。
- 失败行为：事件源丢失→warn 一次后只靠其它事件读压力（pressure.rs `lose()`）。
- 证据 SHA：1ca0ab58d
- 可信度：高

### C26 内部资源计数器（未暴露面）
- 领域：可观测性
- 实现状态：**部分实现**（采集真、暴露缺）
- 源码位置：seismic-io 链路账本 `inference/seismic/io/src/metrics.rs:15-80` `LinkLedger{queued/submitting/in_flight/completed bytes+ops by class,busy_ns,depth_integral,contention}` + `FabricMetricsStore`(:307)——供内部 quote/调度读，无 HTTP/OTel 暴露。专家预取 `DriveEngagement` 累计计数器（executor experts/watcher/telemetry.rs:1470-2238）仅 debug/info 日志输出（:3681,4157,4238），无接口。transport 诊断计数器（experts/transport.rs:2250）同。
- 调用链：内部调度/日志；外部无。
- 测试位置：telemetry.rs:4714,4751 engagement 计数测。
- 测试状态：未执行（窄测未覆盖）。
- 约束：排障需开 debug 日志重跑；无历史。
- 失败行为：无外部信号。
- 证据 SHA：1ca0ab58d
- 可信度：高

---

## 汇总

| 状态 | 条数 | 编号 |
|---|---|---|
| 已实现 | 10 | C04 C07 C08 C10 C12 C15 C16 C18 C19 C25 |
| 部分实现 | 9 | C03 C09 C11 C13 C14 C17 C20 C21 C26 |
| 未发现 | 7 | C01 C02 C05 C06 C22 C23 C24 |
| 待核实 | 0 | （子项：C10 ACN OTLP 脱敏未全查） |
| 合计 | 26 | |

### 实测（窄测试）
- 尝试：`cargo test -p magnitude-service-server --lib -- telemetry::tests hardware::tests`（目标 3+4=7 测），两轮分别 timeout 570s、1500s 均在依赖编译阶段（第二轮已进 `magnitude-executor` 编译）被杀，**0 个测试实际运行**。本机共享约 1.5 CPU、依赖缓存不全（`--offline` 先报缺 opentelemetry 0.32 缓存），在线拉取后编译仍超预算。结论：本分片 Rust 测试全部**未执行**，不冒充通过；测试存在性与断言内容已逐条读源码核实。
- TS 测试（log-file 3 测、serving-usage 9 测、observer 8 测等）：仓库无 `node_modules`，未装依赖，全部**未执行**。

### 最大缺口（本分片口径）
1. **聚合指标面整体缺席**：无 /metrics、无 Prometheus、OTel metrics 仪器装了却没 provider（C01-C03）；请求数/错误率/队列/延迟分布全无（C06/C22），过载与故障只能事后翻日志。
2. **health 假 ready + 无深度检查/心跳**（C20/C23，与 M1-03/M1-04 一致）。
3. **推理本体在 trace 之外**：worker 强制关 OTLP，prefill/decode/kernel 无 span（C07/C09）；耗时只剩响应 timings，且 sampler_ms 占位、Responses/Anthropic 无 timings（C14）。
4. **无告警**：内存压力有内部处置闭环（C25）但不通知任何人；显存/磁盘阈值无信号（C24/C05）。

---

## 限制与未解决问题

- 本机无 GPU：四后端发现/显存统计/P2P 的物理行为均为源码核实，待 3090Ti 到货后硬件验证（尤其 Windows WDDM usable 口径、DXGI budget 封顶、16-pin 供电下满载温度——产品无温度监控，验收靠外部工具）。
- 显存 free 口径四后端不一致（CUDA 含他进程、其余本进程）且接口不标注、无统一 used 字段，跨后端比较会误读。
- B31 公开资源指标面待核实；C10 ACN OTLP 脱敏未全查。
- 编译过重导致 executor/server/discovery 测试本轮未执行，与 CI 不覆盖互为因果（承 M1-03 发现）。

## 建议（供志鹏定优先级，非审计结论）

1. 先装 MeterProvider 或删死仪器：5 个 OTel metrics 已有调用方，装 provider 是小改动、收益是整条指标链复活；再补 /metrics 聚合面（队列深度优先，与零背压问题绑定）。
2. health 改为真检查：至少反映 device lost/隔离期/residency 状态，ready 不再硬编码。
3. 温度/利用率进产品：rig 探针已有 nvidia-smi/hwmon/SMC 采样实现可借鉴，NVML 内存面旁加温度/利用率面。
4. 排队加界：residency/内存排队给超时与拒绝信号，warm 插队加 aging；用户 priority 字段进 Admission 协议。
5. 回收量测：worker 退出前后显存差值采样，给 leak/quarantine 计量与 entry 级定位。

## 进度账本

- M1-01 至 M1-07 完成，累计 498 条（已实现 309 / 部分 124 / 未发现 60 / 待核实 5）。
- 下一轮唯一接续任务：**M1-08 CLI、Web、Desktop 审计**。其后 M1-09 自我优化与受控进化，之后汇总四份长期文件（架构基线/能力账本/缺口登记/目标能力）。
