# Magnitude 能力审计 M1-04：Daemon、Worker 与生命周期管理

基线：仓库 czp3200-code/magnitude-next，分支 fix/p3-reactor-teardown-lifecycle，HEAD 1ca0ab58d（git ls-remote 复核云端一致，main 9f213694）；CI success 但只覆盖 seismic-cuda/runtime，不覆盖本轮范围。只读审计，未改生产源码、未动分支、未推 GitHub，工作区干净。审计机无 GPU。

口径：源码存在≠完整，测试存在≠通过，文档≠实现；未实测标未执行；不确定标待核实。证据 SHA 均为 1ca0ab58d。

## 摘要

80 条能力记录（Daemon D01–D30、Worker W01–W22、Instance/Scheduler I01–I28）：
**已实现 53、部分实现 19、未发现 8、待核实整条 0**（W 分片 18 已实现/3 未发现/1 待核实口径，含 3 处待核实子项；A 14/13/3；C 20/6/2）。

M1-03 三项遗留逐项核实均属实并已修正分层：
1. 关闭排空：ICN 自身无排空 deadline（standalone 可无限拖）；受管路径 ACN 只给 graceful/force 各 500ms，排空基本必然截断，本质硬杀，靠下载 checkpoint 恢复、在途生成无保证。
2. watchdog SIGKILL 竞态为明示 fail-closed 设计，排空期保持 armed，启动期父死/EOF/非法帧同样整组 SIGKILL（退出码 91）。
3. 重启恢复：库存扫描+下载 resume+测量/内核缓存+owner 配置重注入；驻留模型/instance/会话/lease/计数不恢复。

已验证重点：三层所有权链（owner flock 单实例→ACN 监督退避重启→ICN 身份核对→worker ppid watchdog）；worker 一进程一任务、Hello 全等握手、credit 流控；退休证明核心契约（进程 reap 才释放 device hold，RetirementFailed 隔离拒 acquire）；residency 单例 actor 状态机与分级释放。

最大缺口：①排空名存实亡（500ms 截断 vs standalone 无上限，无合理预算档）；②无心跳/探活，worker/daemon 假死无限等、health 硬编码 ready:true；③崩溃不自动重启/不重放，换模型必换进程无热切换；④显存回收只有进程退出证明、无量测证明；⑤loopback HTTP RPC 同机跨账户可 Quit/Restart（为桌面接管有意留口）；⑥stop 未知 id 返回 204 与 OpenAPI 404 不一致；kill 后不 reap 时无界轮询可挂死。

实测数字：本轮测试全部未执行（如实标注）——TS 侧无 node_modules 未装依赖；Rust 侧 magnitude-engine 编译卡 seismic-native-cpu opt-level=3 约 21 分钟未出结果、server 全量编译过重。引用既有实测：M1-01 scheduler 119/120、M1-03 models 372/372。测试存在量为 grep 实测。

---

# M1-04 分片 A：Daemon 管理与信号/优雅关闭（重做）

- 基线：`~/workspace/magnitude-next`，分支 `fix/p3-reactor-teardown-lifecycle`，HEAD `1ca0ab58d`（本轮实查本地一致；云端一致为任务给定已核实）。只读审计，未改生产源码、未动分支、未推 GitHub。
- 范围：`packages/daemon-management/`、`packages/launcher/`、ICN 组装根（`inference/service/server/src/main.rs` + `parent_control.rs`）启动/关闭、parent watchdog、信号处理、daemon 启/停/重启/健康/单实例锁/pidfile、状态持久化与重启恢复边界。ACN/ICN 生命周期（`packages/acn/`、`packages/icn/`）仅追调用链必需部分。已先读 M1-03（`M1-03-service-api.md` B 节 #16/#38–#43 相关记录）并逐项源码复核。
- 证据标准：接口/注释存在 ≠ 端到端可用；测试存在 ≠ 通过；不确定标待核实。上一轮线索全部复核，**一处修正**：跨账户 Quit 不是控制 socket 无鉴权（Unix socket 有 0600 + 私有目录），而是 loopback HTTP RPC（见 D21）。

## 结论摘要

30 项（D01–D30）：**已实现 14、部分实现 13、未发现 3**。

- 架构是三层所有权链：owner（desktop/headless，daemon-management）→ ACN 服务子进程（owned-child，fd3 JSON 行通道）→ ICN 推理子进程（stdin 父通道 + 进程组）→ inference-worker（parent watchdog）。每层都有父死自杀/组回收，单实例靠内核 flock 而非 pidfile，设计完整度高。
- 最大缺口：①ICN 自身优雅排空无超时（M1-03 #39 属实），实际靠 ACN 的 500ms SIGTERM + 500ms SIGKILL 硬截断——排空基本不可能完成，长生成/下载收尾被硬杀；②parent watchdog 在 shutdown 帧后仍 armed，父进程关 stdin 即 SIGKILL 全组，与排空竞态（M1-03 #16 属实）；③Ready 后无周期心跳/健康巡检，ACN/ICN 挂死（进程活着但不响应）无人发现；④同机任意账户可经 loopback RPC Quit/Restart（instance id 可从 /health 取得，无鉴权）。
- 实测数字：daemon-management 非测试 TS 95 文件、测试 76 文件（src 合计约 15,076 行含测试）；launcher src 6 文件。**测试未执行**：仓库无 `node_modules`（根与包内均无），vitest/effect 依赖未安装，本轮不安装依赖（只读审计），故全部标未执行。相关测试文件计数见能力表（grep `it(`/`test(` 计数，仅证明存在）。

## 1. 模块结构

### packages/launcher（@magnitudedev/cli 0.3.21）
极薄转发器，自身不是 daemon：`src/main.ts`（25 行）组装 resolver+spawner；`cli-binary-resolver.ts`（61 行）在已知桌面安装位置找 bundled CLI（mac `/Applications/Magnitude.app` 等、linux `/usr/bin/magnitude-desktop`、win `%LOCALAPPDATA%\Programs\Magnitude`），不搜 PATH（防找到自己）；`cli-process-spawner.ts`（29 行）以交互进程方式转发 argv/env 并回传退出码。测试：resolver/spawner/e2e 共 3 文件。

### packages/daemon-management（@magnitudedev/daemon-management）
导出面（package.json）：`./bun`（原生 addon 懒加载）、`./desktop-native`、`./private-files`、`./application-update`。src 两大块：
- `desktop-native/`：所有权与进程管理主体。核心文件：`application-owner.ts`（136 行，单实例锁/交接）、`application-control.ts`（Unix 控制 socket）、`windows-control.ts`（命名管道适配）、`owned-service.ts`（213 行，ACN 监督/重启状态机）、`owned-child.ts`（124 行，Unix 子进程组所有权）、`windows-owned-child.ts`、`headless-application.ts`（175 行，`magnitude serve` owner）、`application-bootstrap.ts`（144 行，服务命令组装/端口准入）、`application-host.ts`/`application-client.ts`（桌面宿主/CLI 客户端）、`service-port.ts`（92 行，端口探测/接管）、`login-startup.ts`（XDG autostart）、`container-data-lock.ts`、`linux-installation-lease.ts`、`legacy-*.ts`（旧版迁移/吸收）、`tray-host.ts` 等。
- `application-update/`：更新下载/安装/交接（本分片仅涉及与 owner 锁的互斥，细节属更新分片）。
- `native/`：C 原生层——`desktop-host.c`（flock 所有权锁、endpoint）、Windows job/pipe/security/update 签名、mac update lease/filesystem 等。本轮只核 flock 与接口面，未逐行审 C 代码（待核实）。

### ICN 组装根（inference/service/server）
`src/main.rs`：子命令 `serve`（默认 bind `127.0.0.1:8080`，`--exit-on-stdin-eof`、`--auth-token`/`MAGNITUDE_ICN_AUTH_TOKEN`、`--installation` 必填）、`doctor`、`version`、隐藏 `inference-worker`。`parent_control.rs`：stdin 父通道 watchdog。`worker_process.rs`：worker 父 watchdog 与分级释放（M1-03 #42）。`store_runtime.rs`：运行时组装与 shutdown/resume。

## 2. 调用链

```
launcher(magnitude) ──转发──▶ bundled CLI
CLI/desktop ──acquireApplicationOwner(flock application.lock)──▶ owner
owner ──serveApplicationControl(Unix socket 0600 / Win 命名管道)──▶ EnsureRunning/ShowWindow/Observe/Retry/Quit/Yield
owner ──makeApplicationService→makeOwnedService→OwnedChildSpawner(detached 进程组, stdio fd3 JSON行)──▶ ACN(magnitude-service serve)
ACN ──Booted→Start→Health(Starting/Ready/Stopping) / OwnerRequest↔OwnerResponse / Shutdown / StoppingObserved──▶ owner
ACN ──makeAcnIcn→makeIcnProcess→IcnChildSpawner(进程组, stdin=Stream.never)──▶ ICN(magnitude-inference serve --exit-on-stdin-eof --bind 127.0.0.1:0)
ICN ──stdout "MAGNITUDE_ICN_READY {json}" + GET /health 身份核对──▶ ACN Ready
ICN ──WorkerLauncher──▶ inference-worker(MAGNITUDE_ICN_PARENT_PID watchdog)
关闭链: Quit/Yield/信号 ─▶ owner stop ─▶ ACN Shutdown(fd3)/SIGTERM ─▶ beginStopping ─▶ 关 scope(≤5s) ─▶ icn.shutdown(≤2s)
        ─▶ ICN terminate: SIGTERM 组 ─500ms─▶ SIGKILL 组 ─500ms─▶ 证明组消失
        ICN 收到 SIGTERM: axum graceful(无排空超时) ─▶ runtime.shutdown()
        任一父进程死亡: ICN stdin EOF ─▶ watchdog SIGKILL 全组, exit 91; worker ppid 变化 ─▶ _exit(91)
```

关键参数实查：ACN 给 ICN `startupTimeout 150s / gracefulShutdownTimeout 500ms / forceShutdownTimeout 500ms / probeTimeout 10s`（`packages/acn/src/icn/layer.ts:211-213`，上一轮线索属实）；进程组默认 `PROCESS_GROUP_TERM_WAIT=2s / KILL_WAIT=2s`（`packages/utils/src/process-groups/process-group.ts:17-18`，owned-child 停 ACN 时用默认值）；ACN 关闭 `closeApplication` 5s、`boundedShutdownStep` 默认 5s、icn.shutdown 2s（`packages/acn/src/server.ts:151-158,912-914`）。

## 3. 能力记录表

测试状态统一说明：本轮全部**未执行**（无 node_modules，见摘要）；下表“测试位置”仅为存在性证据，计数为 grep 实测。Rust 侧 parent_control 内含 2 个单元测试，同样未执行（本分片未跑 cargo）。

| ID | 名称 | 领域 | 状态 | 源码位置（文件+符号） | 调用链 | 测试位置 | 约束 | 失败行为 | 可信度 |
|---|---|---|---|---|---|---|---|---|---|
| D01 | Launcher 解析并转发 CLI | 启动 | 已实现 | launcher/src/main.ts；cli-binary-resolver.ts `cliBinaryResolverLayer`；cli-process-spawner.ts `cliProcessSpawnerLayer` | magnitude→resolve→runInteractiveProcess→exitCode | cli-binary-resolver.test.ts、cli-process-spawner.test.ts、e2e.test.ts(2) | 只查已知安装位置、不搜 PATH；平台限 darwin/linux/win32 | 未找到→明确报错文案+退出码 1 | 高 |
| D02 | 单实例内核锁 | 单实例 | 已实现 | application-owner.ts `acquireApplicationOwner/ownershipLock`；native/desktop-host.c:255 `flock(LOCK_EX\|LOCK_NB)`；index.ts `NativeHost.acquireOwnership` | owner 启动→prepareOwnershipDirectory(0700,属主校验)→flock application.lock | application-owner.test.ts(11) | 锁文件在 state 目录；目录须属当前用户、非符号链接 | 拿不到锁→Headless 直接拒绝并说明谁在跑；Desktop 走交接（D03） | 高 |
| D03 | Owner 交接（Yield/Forward） | 单实例 | 已实现 | application-owner.ts:72-101 `acquireApplicationOwner`；headless-application.ts dispatch Yield/Quit | 新 owner→Observe→Forward intent 或 Yield→100ms 轮询抢锁，60s 超时 | application-owner.test.ts、application-owner-failure.test.ts | 只有拿到内核锁才算新 owner；Yield 应答不证明已退休 | 60s 未退休→报错“未被替换”，不强杀 | 高 |
| D04 | Unix 控制 socket | 控制面 | 已实现 | application-control.ts `serveApplicationControl/serveApplicationRequests` | owner 持锁后监听→JSON 行单请求→先回 snapshot 再 dispatch | application-control.test.ts(10)、control-channel.test.ts(3) | 路径字节上限 mac 103/linux 107；socket chmod 0600；既存 endpoint 须为本人 socket 否则拒绝；并发上限 16、单请求 20s 超时 | 超限连接直接 destroy；超时静默关闭 | 高 |
| D05 | ACN 监督与自动重启 | 重启 | 已实现 | owned-service.ts `makeOwnedService` worker 循环 | attempt 失败→退避 1s/2s/4s（2^(n-1)）→failures≥3 或 permanent→Failed 等 retry 信号 | owned-service.test.ts(9) | Ready 持续 ≥30s 后失败计数清零；permanent 失败不重启；CleanupFailed 不重启 | Failed 状态保留 message，靠 Retry intent 恢复 | 高 |
| D06 | 启动静默超时 | 健康 | 已实现 | owned-service.ts `STARTUP_SILENCE_LIMIT_MILLIS=5min`；acn/server.ts startupSilence 5min；icn layer startupTimeout 150s | Starting 健康上报刷新 lastStartupReport；静默≥5min→ServiceStartupTimedOut | owned-service.test.ts | 长下载只要持续上报就不算卡死；ICN Ready 记录等待 150s、health 重试 50ms 间隔 | 超时→attempt 失败走 D05 重启计数 | 高 |
| D07 | ICN 启动身份核对 | 启动 | 已实现 | icn/src/lifecycle/index.ts `acquireIcn`（READY 记录+health 双核对）；renderIcnArguments:366-392 | spawn→等 MAGNITUDE_ICN_READY→核 instanceId/pid/apiVersion/nativeBuild→health 再核→FSM Ready | icn lifecycle.test.ts(8)、child.test.ts(3) | origin 必须 loopback http；token 经 env 注入、随机 instanceId | 不符→IcnStartupIdentityMismatch 等类型化错误，子进程被 finalizer 回收 | 高 |
| D08 | ACN 信号处理 | 信号 | 已实现 | acn/src/server.ts:226-291 `AcnProcessHandlersLive` | SIGINT/SIGTERM→beginStopping(signal)；uncaughtException/unhandledRejection→beginStopping(fatal) | acn server.test.ts(17)、service-lifecycle.test.ts(2) | 无 SIGHUP；handler 随 scope 卸载；beginStopping 串行锁、首个原因胜出（commitStopping） | fatal/stopping 后 supervisor 按 D05 重启 | 高 |
| D09 | ICN 信号处理 | 信号 | 已实现 | server/src/main.rs `interrupt_signal`（unix SIGINT+SIGTERM；非 unix 仅 ctrl_c） | 信号/parent shutdown→watch 置 true→axum with_graceful_shutdown→runtime.shutdown() | main.rs 内嵌测试（未执行） | Windows 无 SIGTERM 等价物；信号 handler 安装失败 expect panic | 见 D19 排空无超时 | 高 |
| D10 | ICN parent watchdog（stdin 通道） | Watchdog | 已实现 | server/src/parent_control.rs `install/read_commands`；main.rs run() 启动期安装 | --exit-on-stdin-eof→独立线程读 stdin JSON 帧（≤256B）→EOF/非法帧→SIGKILL 进程组+_exit(91)；Win TerminateProcess(91) | parent_control.rs 内嵌 2 测试（分片帧、非法帧） | 要求 ICN 是进程组组长（getpgrp==getpid 校验）；watchdog 不依赖 Tokio、启动期即装（上一轮线索属实） | 非法输入不解除保护、直接硬杀；退出码 91 | 高 |
| D11 | Worker parent watchdog | Watchdog | 已实现 | server/src/worker_process.rs:303 `install_parent_watchdog` | MAGNITUDE_ICN_PARENT_PID 校验 ppid→100ms 轮询 ppid 变化→_exit(91)；Win 用进程句柄+创建时间防 pid 复用 | 未定位专属测试（待核实） | Unix 靠 ppid 轮询（100ms 窗口）；Win 身份更强 | 父死后 ≤100ms 自杀，不做清理 | 高 |
| D12 | 服务端口探测与接管 | 单实例 | 已实现 | service-port.ts `checkServicePort/requireServicePort/takeOverServicePort/portServedByOtherMagnitude` | spawn 前 probe bind→占用则 GET /health 辨 Magnitude→桌面可发 QuitApplication 后等 30s | service-port.test.ts(5) | 探测是诊断性的，权威仍是服务自身 bind；health 探测 2s 超时 | 非 Magnitude 占用→明确报错不强占 | 高 |
| D13 | 登录自启（XDG） | 启动 | 已实现 | login-startup.ts `makeXdgLoginStartup/renderXdgLoginStartup` | 控制面 login 请求→原子写 autostart .desktop（0600+rename）→回读状态 | login-startup.test.ts(4) | 仅 Linux XDG 实现在此文件；mac/win 登录启动在别处（待核实）；条目被篡改→Unavailable | 写失败→LoginStartupFailed | 中高 |
| D14 | 下载状态持久化与重启恢复 | 持久化 | 已实现 | store_runtime.rs:286-288 resume_requested_downloads；:464-468 shutdown 保 partial+持久请求 | ICN 启动→resume 已请求下载；关闭→停下载不丢 checkpoint | M1-03 已记；本轮未跑 | 仅下载请求/partial 恢复；见 D23 其余状态不恢复 | 恢复失败行为属 M1-06 范围（待核实） | 高 |
| D15 | Daemon 协作停止 | 停止 | 部分实现 | owned-service.ts `shutdown`；owned-child.ts `stop`；headless-application.ts `service.shutdown` | owner stop→fd3 Shutdown→interrupt worker→child.stop（进程组 SIGTERM 等 2s→SIGKILL 等 2s） | owned-service.test.ts、owned-child.test.ts(5) | shutdown uninterruptible 且幂等（quitLock）；但 Shutdown 发送无应答等待、总时长无显式 deadline，靠组回收兜底 | stop 失败→CleanupFailed 状态，不假装 Stopped | 高 |
| D16 | Daemon 重启（RestartService） | 重启 | 部分实现 | headless-application.ts:130-131,42 HeadlessStop=Restart；cli/src/commands/serve-runtime.ts:125 调用方 | RPC RestartApplication→owner 返回 Restart→CLI 以相同参数重新 admit owner | cli serve-turn.test.ts | 重启=整 owner 进程内重新准入（设置在启动时生效）；容器模式只有 RestartService、无 Quit | 调用方循环细节在 cli/，本分片未全审（待核实） | 中高 |
| D17 | 健康检查 | 健康 | 部分实现 | acn/server.ts GET /health（Ready 200/否则 503，匿名只给 state）；ICN /health 恒 ready:true（M1-03 A#3）；owned-service 健康事件核 pid/rpcVersion/id | owner 靠 fd3 Health 事件；外部靠 ACN /health；ACN 靠 ICN 启动期 health | acn server.test.ts | ICN health 不查 residency/worker；ACN health 是生命周期状态非深度检查 | 挂死但进程活着时 health 仍可能 200（见 D28） | 高 |
| D18 | ACN 优雅关闭有界化 | 关闭 | 部分实现 | acn/server.ts:151-158 closeApplication/boundedShutdownStep；:912-914 | beginStopping→subscriptions.terminate(≤5s)→关 application scope(≤5s,disconnect)→icn.shutdown(≤2s) | acn server.test.ts | 超时是 disconnect+timeoutOption：放弃等待而非取消底层工作，残余靠进程退出/组回收 | 超时静默 asVoid，无“未排空”显式记录（仅日志） | 高 |
| D19 | ICN 关闭排空 vs ACN 硬上限 | 关闭 | 部分实现 | icn layer.ts:212-213 graceful/force 各 500ms；icn child.ts:41 groups.stop(termWait/killWait)；main.rs graceful 无 deadline | ACN shutdown→terminate→SIGTERM 组→500ms→SIGKILL 组→500ms 证明组消失 | icn child.test.ts、exact-process.test.ts | ICN 自身排空（连接+runtime.shutdown+下载保全）大概率 >500ms，实际被 SIGKILL 截断；下载靠 checkpoint 恢复（D14） | 长生成被硬杀；在途请求无排空保证 | 高 |
| D20 | Watchdog 与排空竞态 | Watchdog | 部分实现 | parent_control.rs:50-65 注释明示 armed during orderly shutdown；icn child.ts stdin=Stream.never | shutdown 帧→watch 置 true 开始排空；父进程此时关 stdin→EOF→watchdog SIGKILL 全组 | parent_control.rs 测试只覆盖帧解析，未覆盖竞态 | 正常 ACN 路径不发 shutdown 帧、直接 SIGTERM 组，故竞态主要在父进程先关通道的异常/外部 owner 场景 | 排空可被硬杀截断，退出码 91 掩盖正常关闭 | 高 |
| D21 | 同机跨账户 Quit/Restart | 控制面 | 部分实现 | service-port.ts:67-78 takeOver 注释；acn/server.ts POST /rpc Local 分支；remote-access.ts:46 isLocalCaller；boundary/acn.ts:156 QuitApplication；headless-application.ts:127-131 | 任意本机账户→GET /health（Local 全量，含 instance id）→POST /rpc 带 x-magnitude-acn-id→QuitApplication/RestartApplication→owner 停服 | acn-protocol boundary/acn.test.ts（Remote 组排除 Quit） | **修正上一轮线索**：Unix 控制 socket 本身 0600+0700 目录，跨账户连不上；无鉴权面是 loopback HTTP RPC——Local 调用只校验 instance id（可从 /health 取得，非秘密）；Remote 组已排除 Quit，但 RestartApplication 在 Remote 允许集内（需登录会话） | 同机其他账户可停服/重启（设计上为桌面接管端口而留，注释明示）；容器模式 Quit 不支持 | 高 |
| D22 | 进程身份/pid 记录 | 单实例 | 部分实现 | application-control snapshot 含 pid；owned-child ExactProcess identity（pid+启动身份）；service-port health 辨识 | Observe 返回 snapshot.pid；停组前 inspect 核对 leader 未被替换 | owned-child.test.ts、exact-process.test.ts | 无 pidfile（D29），身份靠锁+socket snapshot+exact process 三件套；跨重启无 pid 记录 | leader 被替换→ProcessGroupLeaderReplaced 拒绝发信号（防误杀） | 高 |
| D23 | 状态持久化与重启恢复边界 | 持久化 | 部分实现 | icn lifecycle writeLocalModelsConfiguration 原子写；layer.ts storage 配置文件；store_runtime.rs 启动重建；M1-03 B#43 | 启动前 ACN 原子写 local-models/devices 配置→ICN 读入；重启恢复库存扫描+下载 | icn lifecycle.test.ts | 驻留模型、WS 会话、请求计数、token 统计、运行时改动全丢（M1-03 #43）；配置靠 owner 每次启动重注入而非 ICN 自持久化 | 冷启动首请求付全额加载；运行时 PUT 改动重启后是否保留待核实（M1-03 待核实#3） | 高 |
| D24 | Windows 控制/停止路径 | 平台 | 部分实现 | windows-control.ts serveWindowsApplicationControl（16 并发、命名管道 ACL 在 native）；headless guardParent；main.rs 非 unix 仅 ctrl_c | Win owner→命名管道控制→job 对象回收子进程树 | windows-control.test.ts、windows-owned-child.test.ts | 本机 Linux 无法实测；ACL/job 语义在 native C 层未逐行审；无 SIGTERM，停止靠管道 Shutdown+job | 未实测，标待核实（与 M1-03 待核实#5 一致） | 中 |
| D25 | 重复停止/二次信号 | 关闭 | 部分实现 | owned-service shutdown quitLock+Stopped 早退；icn lifecycle shutdown Effect.cached；acn commitStopping 串行 | 二次 Quit/信号→beginStopping 返回 false/状态不变；ICN shutdown 缓存单次执行 | 未定位专属测试（待核实） | 无“二次信号强制退出”升级路径：排空卡住时再按 Ctrl-C 不加速（ACN 侧 handler 仍在但 beginStopping 已提交） | 卡死关闭只能等各层超时或外部 kill | 中高 |
| D26 | Owner/ACN 崩溃回收 | Watchdog | 部分实现 | owned-child.ts finalizer 组回收+acquireRelease SIGKILL；acn owned-control.ts awaitShutdown 失败→fatal；icn stdin EOF watchdog | owner 活着时 finalizer 回收 ACN 组；ACN 死→ICN stdin EOF 自杀；owner 被 SIGKILL→ACN fd3 通道断→beginStopping(fatal)→supervisor 不在则进程退出 | owned-child.test.ts、application-owner-failure.test.ts | owner SIGKILL 后 ACN 退出依赖通道错误被感知，无独立 ppid watchdog（与 ICN/worker 两层不对称） | 感知失败则 ACN+ICN 可能成孤儿继续占端口，靠 D12 接管 | 中高 |
| D27 | 容器/数据卷单实例 | 单实例 | 部分实现 | container-data-lock.ts holdContainerData；headless container capabilities | 容器启动→volume 上 container.lock flock→持有至 scope 关闭 | container-data-lock.test.ts | 文件系统不支持锁时**降级放行**（仅警告）；他人创建的锁文件拒绝启动 | 不支持锁的卷上双容器可同开，仅日志警告 | 高 |
| D28 | Ready 后周期心跳/健康巡检 | 健康 | 未发现 | owned-service.ts observe 只处理事件流；acn service-lifecycle changes 仅状态变更时发；icn lifecycle 无周期 health 轮询 | Ready 后健康上报只随状态变化；owner 不轮询 ACN、ACN 不轮询 ICN（上一轮线索属实） | — | 进程挂死（活着不响应）无检测；只有退出事件（unexpectedExit→beginStopping icn-exited）与启动期静默超时 | 挂死需外部发现（用户/端口探测） | 高 |
| D29 | pidfile | 单实例 | 未发现 | 全范围 grep pidfile/.pid 无实现（仅 snapshot.pid 与测试 fixture） | 单实例靠 flock+socket+端口三重（D02/D04/D12）替代 | — | 外部脚本无法靠 pidfile 定位 daemon，须走控制 socket Observe 或 /health | 无 pidfile 陈旧问题，但也无传统运维接口 | 高 |
| D30 | ICN 排空超时（自身） | 关闭 | 未发现 | main.rs:279-291 with_graceful_shutdown 无 deadline（M1-03 B#39 复核属实） | axum 等全部连接结束→才 runtime.shutdown() | — | 单独运行 ICN（无 ACN 父进程）时，长 SSE/WS/挂死生成可无限拖住退出；受管模式靠 D19 硬杀兜底 | 无父进程场景只能外部 SIGKILL | 高 |

计数核对：已实现 D01–D14 = 14；部分实现 D15–D27 = 13；未发现 D28–D30 = 3。合计 30。

## 4. 限制与最大缺口（按风险）

1. **排空名存实亡（D19+D30+D20）**：ICN 排空无超时、ACN 只给 500ms+500ms、watchdog 还可能在排空期 SIGKILL。三者叠加，受管关闭本质是硬杀，优雅路径只在极快排空时成立。下载靠 checkpoint 恢复兜底，在途生成无保证。
2. **挂死不可见（D28+D17）**：Ready 后无心跳，health 是状态回显而非深度检查。进程活着但事件循环/生成卡死时，owner 与 ACN 都不会重启它。
3. **同机跨账户停服（D21）**：loopback RPC 的 Local 鉴权只有可公开取得的 instance id。单用户机器无碍；多账户/共享机器上任意账户可 Quit/Restart。这是为桌面接管端口有意留的口（注释明示），但应记录为已知取舍。
4. **owner 被硬杀的孤儿窗口（D26）**：ACN 无 ppid watchdog，靠 fd3 通道错误感知；与 ICN/worker 两层不对称。
5. **无二次信号升级（D25）**、**容器锁降级放行（D27）**、**Windows 路径未实测（D24）**。

## 5. 未解决问题 / 待核实

1. 全部 TS/Rust 测试未执行（无 node_modules；本轮未跑 cargo）。测试计数仅为存在性证据。
2. native C 层（desktop-host.c flock/endpoint、Windows job/pipe ACL、mac lease）未逐行审计；Windows/macOS 行为均为静态阅读。
3. Restart 调用方循环（cli/src/commands/serve-runtime.ts、serve-turn.ts）未全审，Restart 后重新准入的失败处理待核实。
4. mac/win 登录自启实现位置未定位（D13 仅确认 Linux XDG）。
5. 运行时配置改动（PUT model-store/devices/HF 凭据）重启后保留与否，承接 M1-03 待核实#3，未在本分片解决。
6. D20 竞态的实际触发面：正常 ACN 关闭不发 shutdown 帧，外部 owner/手工 stdin 场景才会触发；无测试覆盖。
7. worker watchdog（D11）专属测试未定位。
8. application-update 与 owner 锁的互斥细节（更新期间拒绝启动已确认存在）属更新分片，未展开。

---

# Magnitude 能力审计 M1-04 分片 B：Worker 生命周期

基线：`~/workspace/magnitude-next`，分支 `fix/p3-reactor-teardown-lifecycle`，HEAD `1ca0ab58d`（本轮复核一致，工作树干净）。只读审计，未改生产源码、未动分支、未推 GitHub。审计机无 GPU。
前置：M1-01 C07–C10、C11、C13；M1-02 E11。本分片逐项深核实并修正/细化（见 §6）。
口径：源码存在≠完整，测试存在≠通过；未实测标未执行；不确定标待核实。可信度：已验证=本轮实测通过；源码支持=静态调用链证据；待核实=证据不足。

## 1. 模块结构

| 位置 | 行数 | 职责 |
|---|---|---|
| `inference/engine/src/worker/mod.rs` | 801 | worker 入口 `serve_worker`/`run_worker`、load 组装、`WorkerExit`、`Served::end_process` |
| `inference/engine/src/worker/protocol.rs` | 431 | Host/Worker 消息集、`EngineBuild`、credit 语义 |
| `inference/engine/src/worker/transport.rs` | 353 | u32-LE 帧+postcard（上限 1 GiB）、channel 双形态 |
| `inference/engine/src/worker/client.rs` | 1304 | host 侧 `EngineClient`、reader 线程、连接相位、请求槽 |
| `inference/engine/src/worker/session.rs` | 1112 | worker 侧 session：reader/execution/session 三线程、credit 转发、退休转发 |
| `inference/engine/src/worker/execution.rs` | 5668 | `ExecutionOwner`（单设备）/`ShardedExecutionOwner`、drain、quarantine unload、census |
| `inference/engine/src/worker/preparation.rs` | 1007 | `load_prepared`/`prepare`/`run_priced`、`WorkerProcess` 退休证明契约、`start_worker_process` |
| `inference/engine/src/worker/measure.rs` | 1373 | Measure 一次性 worker |
| `inference/engine/src/worker/binding.rs` | 82 | generation binding |
| `inference/engine/scheduler/src/worker.rs` | 1124 | 线程内 execution pump：`Worker<C>`/`Driven`/`Client`/`Event`（与子进程 worker 同名不同层） |
| `inference/engine/scheduler/src/protocol.rs` | 214 | `WorkerCommand`/`WorkerReply` 封闭词汇 |
| `inference/service/server/src/worker_process.rs` | 624 | contained child spawn、父进程 watchdog（Unix 100ms 轮询 ppid / Windows job+WaitForSingleObject） |
| `inference/service/server/src/residency/worker.rs` | 751 | `EngineWorker`/`SpawnedWorker`/`JobWorker`、退休证明、诊断 tail、退出码 |
| `inference/service/server/src/residency/supervisor.rs` | 361 | `MemorySupervisor`：等 `closed()`、census 发布；明示 nothing reloads |
| `inference/service/server/src/residency/controller.rs` | 2936 | load 编排（`load_prepared` 接线）、`release_worker_process` 优雅关停+强杀 |
| `inference/engine/src/composition.rs` | — | 进程内形态 `start_in_process`/`load_in_process` |

一句话模型：**一 worker 进程 = 一次任务**（Load 服务一个模型 / Prepare 搜索后退出 / Measure 测量后退出）；换模型=停旧进程起新进程；崩溃不自动恢复，下次 acquire 才重载。

## 2. 协议与调用链

### 2.1 Spawn（service 侧）
`controller` load 编排 → `EngineWorker::spawn(launcher, device_hold)`（residency/worker.rs:147）
→ `WorkerLauncher::command(Inference, threads)`（worker_process.rs:124：同一 service 可执行文件子命令 `inference-worker --threads N`，`MAGNITUDE_OTEL=0`、固定 `RUST_LOG`、注入 `MAGNITUDE_ICN_PARENT_PID`；Unix pre_exec 设 `RLIMIT_CORE=0` 并校验 ppid 未变；Windows 注入父进程 creation time）
→ `spawn_blocking_io`（stdin/stdout/stderr 全 piped；Unix tokio 路径 `kill_on_drop(true)`，blocking 路径靠 `EngineWorker` 所有权+Drop reaper；Windows job object `OwnedWindowsChild`）
→ stderr drain 线程（16 KiB tail + 逐行 warn 日志）→ `SpawnedWorker{worker, transport}`。
子进程 main（service/server/src/main.rs:134）：`install_parent_watchdog()` 先于 telemetry/后端初始化 → `run_inference_worker(threads)`：`seismic::threads::set_share(threads)` → `serve_worker(stdio_worker_transport())` → 退出码映射 → `Served::end_process(code)`。

### 2.2 握手与三模式
host `connect_worker`/`prepare_worker`（client.rs）先发 `Hello{build}` 再发首消息（Load/Prepare/Measure），然后才读 worker 的 `Hello` 并校验 build 相等（`EngineBuild` = 包版本+依赖闭包 digest+kernel bundle identity，protocol.rs:29）。worker `serve_worker`（mod.rs:120）先读 Hello：非 Hello→ProtocolViolation；流结束→HostLost；build 不一致→回送自己 Hello 后 BuildMismatch 退出（退出码 13）。随后只接受 Load/Prepare/Measure 之一，其余 ProtocolViolation。
- Load：`serve()` 先回 Hello、起 reader 线程（load 期间 host 消息进 session inbox 排队），`load()` 并行建 execution owner（execution 线程）与 tokenizer/binding（host 线程，`Worker::spawn_ready_with`），成功发 `Ready{ReadyInfo}` 进 `Session::run`；缺 tuning record 且模式 Report→发 `Unprepared` 退出（什么都没 place）；失败发 `LoadFailed{LoadError}` 退出。
- Prepare：`prepare_only` 回 Hello→`execution::search` 逐条发布 record→`Prepared`/`LoadFailed` 后退出，不 load 模型。
- Measure：`measure_only`→Attempting/Opened/MeasureProgress/Recorded→`MeasureFinished` 后退出，不 load。
就绪后 host 消息：Admit/Credit/Stop/Cancel/Status/Observe/ClaimMeasurementRoom/AttachMeasurementProcess/ReleaseMeasurementRoom/Reprice/Shutdown；worker 消息：Admitted/AdmissionRefused/Output/Completed/Failed/Status/Observed/Census/MeasurementRoom/Unloaded/Retired。协议无版本号字段，版本即 build 相等性；无心跳消息（见 W11）。

### 2.3 服务期
host reader 线程（`magnitude-host-reader`）解码→`State::deliver` 分发到请求槽/observation/room/census；worker 三线程：reader（`magnitude-worker-reader`）→Signal inbox；session 线程 bind admission（校验 input、context limit、实例化 constraint matcher）→dispatch `WorkerCommand`；execution 线程（scheduler `Worker` pump）独占 device/scheduler/publication。输出 credit 流控：初始 credit=output_capacity，host 每消费一批回 `Credit{batches:1}`，worker 只在有 credit 时 drain publication queue；unloading 时无视 credit 把有界余量全部转发，防慢消费者拖住已停 worker（session.rs forward_streams）。
请求退休独立于 credit：scheduler `Retirement` 就绪→worker 发 `Retired{request_id}`→host 释放该请求的 `ReleaseGuard` lease（client.rs deliver）。拒绝路径同时发 AdmissionRefused+Retired。

### 2.4 关停 / 卸载
host `EngineClient::shutdown()`（相位 Open→ShuttingDown，此后连接结束一律归因 ModelUnloaded{Shutdown} 而非 WorkerLost）→session 收 Shutdown 立即 finish：清请求（drop receiver=取消）→`execution.stop()`（Event::Close→terminate_all(WorkerClosed)→Draining，in-flight 上限 DRAIN_TIMEOUT=1500ms，超时带 owner 进 Stopped）→`magnitude_executor::settle::settle()` 做完 durable effects→发 `Unloaded{Shutdown}`（**settle 先于答复**，答复即「只剩释放」）→进程 `end_at_once`：`ProgramStore::user().settle()` 后直接 end，跳过 CUDA teardown，靠进程结束释放设备。
自发卸载：memory pressure（owner run 返回 unload→Draining(MemoryPressure)）、device lost/internal（owner run Err→Stopped，ended=None）、sharded quarantine（见 W16）。session 等全部请求 terminal 送达后发 `Unloaded{cause}` 退出；host reader 收 Unloaded→相位 Closed{unloaded:true}，全部在飞请求 terminal Failed(ModelUnloaded)，**不重放**。
service `release_worker_process`（controller.rs:1000）：先 shutdown，GRACEFUL_EXIT=2s 内等 try_wait；收到 answered_shutdown（Unloaded 已达）后重置 2s 界限 post-answer teardown；超时 `terminate("worker_unresponsive")` 强杀（kill 只发不等，退休靠 try_wait 证明）；中断释放界限 INTERRUPTED_ANSWER=500ms；try_wait 出错→terminate + `worker_monitor_failed` 失败返回。

### 2.5 崩溃检测
无心跳、无轮询探活（supervisor 明示「samples nothing」）。检测全靠流结束：host reader `receive()` 返回 None/Err 或 deliver 协议错误→`State::close(lost)`：全部请求槽终结（Pending→Refused、Open→追加 Failed、已 terminal/refused 保留）、observation/room 回复失败、leases 清空、watchers 唤醒。`MemorySupervisor::watch` 等 `engine.closed()`：MemoryPressure unload→ReleaseRequested(memory_pressure)；其余→WorkerFailed（code: device_lost/model_unloaded/worker_exited/worker_failed），reason 经 `ResidencyWorker::loss()` 拼退出状态（ended_status 最多等 1s）+stderr tail。**nothing reloads**（supervisor.rs:9-10 及测试断言）：实例释放/失败后，下次 acquire 才走完整 load 重新 spawn。
worker 侧对称：host 流结束→reader 推 Disconnected→session finish(HostLost)，退出码 0；host 发握手类消息（Hello/Load/Prepare/Measure）于就绪后→ProtocolViolation 退出（14）。

### 2.6 退休证明（retirement proof）
三层契约一致：**进程被 reap（wait 拿到 ExitStatus）才算退休，device hold 在此之前不释放**。
- engine 层：`WorkerProcess{transport, retire: FnOnce(WorkerReport)->Result<WorkerEnd,String>}`；Report 三态 Reported（已报结果，自行退出中）/Ended（流已结束）/Unreported（可能还活着）。`prepare()` 中 retire 失败→`LoadError::WorkerLost` 使整个 load 失败（防与搜索进程共享设备）；Prepare 本身失败/被杀只降级 canonical defaults 不 fail load。通用子进程 `ended()`（preparation.rs）：Reported/Ended→无界 wait（注释明示：报了结果却永不退出的 worker 会把 host 卡在这里）；Unreported→try_wait 后 kill+wait，记 Stopped。
- service 层：`EngineWorker` ProcessState Owned{process,device}/Retiring{pid}/Retired(status)；`retire()` 锁外 stop（kill+wait），成功才 drop device、记 Retired（幂等，pid 清空）；失败把 owner 原样放回。`retire_reported()` 先等 GRACEFUL_EXIT（reported_exit 10ms 轮询）再强停——与 engine 通用版无界 wait 不同，service 侧有界。`into_process()` 把三态映射到此。`JobWorker::retire(reported)` 同理，失败连同 self 返回供重试（RETIREMENT_RETRY=1s 策略）。
- Drop 兜底：`EngineWorker::drop` 未退休→专用 reaper 线程 stop+持 device 直到 reap，失败每 1s 重试；reaper 线程 spawn 失败→同步 stop，不 panic。`try_wait` 观察到退出即转 Retired 并 log_exit（崩溃 NTSTATUS/signal 在此留痕）。

### 2.7 资源释放清理证明
- 设备：device hold（Share=load / Job=独占）随 ProcessState 持有，退休证明后才 drop；job 被 share 抢占时 kill 后等其进程 shown gone 才让 load 进（device_lock.rs）。
- worker 进程内：已载模型靠进程结束释放（end_at_once 跳过设备 teardown，注释称 CUDA teardown 比 kernel 回收慢）；durable effects 由 settle() 在 Unloaded 答复前做完；ProgramStore settle 在 end 前。进程内形态则靠 drop join teardown（Served._held drop / Worker::close join execution 线程）。
- 请求级：Retired 消息证明 scheduler 已释放 execution 资源，host lease 才释放；连接关闭时 leases 全清（worker 已死，资源随进程）。
- prefix cache/KV/checkpoint 纯内存随进程丢，无落盘（M1-01 C02 复核：协议无 checkpoint 消息）。

### 2.8 executor/scheduler 协作接口
session 是唯一 dispatcher：`WorkerCommand` 封闭集 Admit/Stop/Status/Observe/ClaimMeasurementRoom/AttachMeasurementProcess/Reprice（scheduler/protocol.rs:30），具体 executor 类型/设备 lease/闭包不可表示。`Driven` trait（scheduler/worker.rs:47）：command 立即执行不 defer、event（Completion/Publication/Cancel/ReleaseMeasurementRoom/MemoryPressure/Reread/Close）、run 返回 Reread（内存重读的自适应搜索间隔，非固定周期）或 Stopped cause。mailbox 有界（load 时 capacity=usize::MAX，实际靠 admission 资源界；DispatchError::Full→Overloaded，Stopped→ModelUnloaded）。owner panic→seismic_threads 策略终止整个 worker 进程（不 unwind、不 drain），host 侧按崩溃处理。`Worker::stop()`=推 Close+等 stopped；`close()`/Drop=推 Close+join。
单设备 `ExecutionOwner` 包 scheduler `Owner`；mesh `ShardedExecutionOwner` 直管 ShardedMeshExecutor+自有 prefix cache。两者同为 `Box<dyn Driven<Stopped=UnloadCause>>`。

### 2.9 seismic runtime 边界（E11 深核）
worker/server 进程内直链 seismic，无 IPC：worker load 时 `seismic::Devices::discover(&[])` 自建 catalog（mod.rs 两处：prepare_only 与 load factory）；设备打开/账本经 executor（Engine DeviceLedgers 注入 Entry/Store 实现，E11 原记，本轮未展开 executor 内部）；线程份额：server background share、worker 按 duty 全份额（Serving）或 background（Job/optimization），`set_share` 在 engine sizing 任何 pool 之前；全部 spawn 经 seismic::threads（reader/host-reader/execution/stderr/reaper/watchdog），panic 策略统一。协议只跨 device-free 值（manifest/PreparedModelInput/options/ConstraintPlan 描述），StoreIdentity/PointKey/Record 等 seismic 类型出现在 Observed/Measure 消息中（serde 值，非句柄）。ProgramStore::user() 是进程级单例，end_at_once/measure end 前 settle。探针子进程 serve_probe_if_asked 本轮在 worker 路径未见调用（E11 记在 main 最前面，属 executor main_with_setup，待核实其与 worker 的关系细节）。

## 3. 能力记录表

| 编号 | 名称 | 领域 | 状态 | 源码位置（文件+符号） | 调用链 | 测试位置 | 测试状态 | 约束 | 失败行为 | 可信度 |
|---|---|---|---|---|---|---|---|---|---|---|
| W01 | contained spawn | 生命周期 | 已实现 | service worker_process.rs `WorkerLauncher::command/spawn_blocking_io/configure_parent_lifetime`；residency/worker.rs `EngineWorker::spawn` | controller→spawn→同 exe `inference-worker --threads N` | worker_process tests 6（父死 worker 退、spawning thread 死不误杀、命令边界） | 未执行 | 同一可执行文件；stderr 必须被 drain 否则 worker 堵 | spawn 失败→LoadError::WorkerLost；stderr drain 起不来→retire 后报错 | 源码支持 |
| W02 | 父进程 watchdog | 生命周期 | 已实现 | worker_process.rs `install_parent_watchdog`（Unix ppid 100ms 轮询 `_exit(91)`；Windows creation-time 校验+WaitForSingleObject+TerminateProcess(91)） | main InferenceWorker 分支最先安装 | worker_process `worker_exits_when_its_parent_process_dies`（真子进程） | 未执行 | Unix 靠 ppid 变化（reparent 即退）；不用 PDEATHSIG（注释：跟 spawning thread） | 父死→立即硬退不跑 teardown（防孤儿占 GPU） | 源码支持 |
| W03 | Hello build 握手 | 协议 | 已实现 | protocol.rs `EngineBuild::current`；mod.rs `serve_worker`；client.rs `handshake` | host 先发 Hello+首消息→worker 校验→回 Hello→host 再校验 | preparation scripted 夹具间接覆盖；无专测 build mismatch | 未执行（无专测） | build 必须全等（版本+依赖闭包+kernel bundle）；无协商/降级 | 不一致→BuildMismatch 退出码 13，host 报 WorkerLost(build differs) | 源码支持 |
| W04 | 帧传输 | 协议 | 已实现 | transport.rs `FramedTransport/FrameReader/FrameWriter`，MAX_FRAME_BYTES=1GiB | stdio u32-LE+postcard，每帧 flush | transport tests 2（round-trip、超大 buffer 收缩） | 未执行 | stdout 专属协议，诊断走 stderr；buffer 保留上限 1MiB | 超帧/解码错→TransportError→host 侧 WorkerLost、worker 侧 HostLost；BrokenPipe→Closed | 源码支持 |
| W05 | 三模式一进程一任务 | 生命周期 | 已实现 | mod.rs `serve_worker/prepare_only/serve`；measure.rs `measure_only` | Hello 后 Load/Prepare/Measure 三选一 | preparation 9、session 5 间接 | 未执行 | 一 worker 一模型；Prepare/Measure 不 load；Load 永不搜索 | 模式外消息→ProtocolViolation(14)；LoadFailed(12) | 源码支持 |
| W06 | load_prepared 序列 | 模型管理 | 已实现 | preparation.rs `load_prepared/prepare/serve_defaults/run_priced`；controller.rs:1476 接线 | Report 试载→Unprepared→Prepare 进程跑完并证明退休→ServeDefaults 正式载；无 kernel cache→Unshared 直载；pin tunes-nothing→Unneeded | preparation tests 9（事件序、降级、未退休 fail、SIGKILL 命名、run_priced 序） | 未执行 | Prepare 记录逐条发布，停了也留已发布部分 | Prepare 失败/被杀/起不来→Incomplete 降级 defaults 不 fail；**退休证明失败→整个 load fail**；PricesPending 上抛 run_priced 重试 | 源码支持 |
| W07 | 进程内双形态 | 生命周期 | 已实现 | composition.rs `start_in_process/load_in_process`；transport `channel_pair`；mod.rs `run_worker` | channel transport+worker 线程，同一协议；Prepare 仍起子进程 | engine/tests/worker_parity.rs（harness=false，需 MAGNITUDE_TEST_GGUF，无则 skip） | 未执行（无模型） | 进程内无崩溃隔离：owner panic 终止宿主进程；无退休证明（Unobserved/join） | 未载尝试 join 线程确认释放后才返回 | 源码支持 |
| W08 | session 三线程+credit | 服务 | 已实现 | session.rs `Session::run/progress/forward_streams/spawn_reader`；client.rs reader | reader→inbox；session bind/dispatch；execution pump；credit 转发 | session tests 5（admitted 语义、room claim、unloading 无 credit drain、已停即退、queue full observe） | 未执行 | 初始 credit=output_capacity；unloading 无视 credit | transport 写失败→TransportFailed(15) finish | 源码支持 |
| W09 | executor/scheduler 接口 | 计算 | 已实现 | scheduler worker.rs `Driven/Worker/Client/Event/Reread`；protocol.rs `WorkerCommand`；execution.rs `ExecutionOwner/ShardedExecutionOwner` | session dispatch→mailbox→owner command/event/run | scheduler lib（M1-01 实测 119/120，1 失败待定性）；execution tests 15 | 部分已验证（M1-01） | 封闭词汇；command 不 defer；mailbox capacity=usize::MAX | Full→Overloaded；Stopped→ModelUnloaded；owner panic→进程终止 | 源码支持 |
| W10 | 优雅关停 drain+settle | 生命周期 | 已实现 | session.rs `finish`；execution.rs `DRAIN_TIMEOUT=1500ms`；controller.rs `release_worker_process/GRACEFUL_EXIT=2s/INTERRUPTED_ANSWER=500ms`；executor settle.rs `settle()` | Shutdown→terminate_all→drain≤1500ms→settle→Unloaded→end_at_once；service 2s 界+强杀 | controller tests（hang after answer 强杀、fast 不等满、answered 不杀） | 未执行 | drain 界严格小于 GRACEFUL_EXIT（注释明示防 worker_unresponsive 误杀） | 超时强杀 worker_unresponsive；kill 发不出→worker_retirement_failed；try_wait 错→worker_monitor_failed | 源码支持 |
| W11 | 心跳/探活 | 服务 | **未发现** | 全仓 grep heartbeat/ping/keepalive 于 engine/src、service/server/src、scheduler/src 无协议心跳（命中均为 dropping 等误报） | 无；替代：流结束检测+census 变化推送+Observe 按需+closed() 等待 | — | — | supervisor 明示 samples nothing | worker 假死（进程活、流不结束、不答复）只能靠关停界限强杀；服务期无答复超时（见 §4） | 源码支持（grep） |
| W12 | 崩溃检测与隔离 | 服务 | 已实现 | client.rs reader+`State::close/finish_closing`；supervisor.rs `watch/ended`；residency/worker.rs `loss/ended_status` | 流结束/协议错→全请求 terminal→supervisor WorkerFailed/ReleaseRequested | client tests 5（lifecycle 乱序拒绝、unloaded 标记、lease 退休、claim 隔离、stopped 归因）；supervisor tests 3 | 未执行 | 检测延迟=流关闭时刻；exit status 最多等 1s 拼 reason | 在飞请求 Failed(WorkerLost/ModelUnloaded) 不重放；cache 随进程丢；device hold 至退休证明 | 源码支持 |
| W13 | 崩溃自动重启/请求重放/状态恢复 | 服务 | **未发现** | supervisor.rs:9-10「Nothing reloads」+测试 `assert!(notifications.try_recv().is_err(), "nothing reloads")`；grep restart/respawn 无 worker 重启逻辑 | 下次 acquire 才完整重载（新 spawn+load_prepared） | supervisor `engine_unload_for_memory_pressure_releases_the_instance` | 未执行 | load 期唯一重试：Whole 形 InsufficientMemory→Streamed 形重跑 load_prepared 一次（controller，非崩溃恢复） | 崩溃后实例 failed/released 等下次需求 | 源码支持 |
| W14 | worker 内热切换模型 | 模型管理 | **未发现** | protocol HostMessage 无 switch/load-again；session 就绪后 Load→ProtocolViolation；grep hot-swap 无命中 | 换模型=residency 停旧进程起新进程 | — | — | 一进程一 manifest，ReadyInfo 固定 | 就绪后再发 Load 即协议违规退出 | 源码支持（grep+协议枚举） |
| W15 | 退休证明 | 资源管理 | 已实现 | preparation.rs `WorkerProcess/WorkerReport/WorkerEnd/ended`；residency/worker.rs `ProcessState/retire/retire_reported/reported_exit/RETIREMENT_RETRY/reap_ownerless/Drop`；JobWorker::retire | Reported 等 GRACEFUL_EXIT→强停；Unreported 直接 kill+wait；Drop reaper 兜底 | residency/worker tests 5（退休一次+pid 清+device 释放、reaper fallback、tail/lines、退出码）；preparation 真进程 kill 测试 | 未执行 | engine 通用 ended() 对 Reported 无界 wait；service 侧有界 2s | 证明失败保留 owner+device 重试（1s）；Prepare 未证明→load fail | 源码支持 |
| W16 | 自发卸载与 quarantine | 服务 | 已实现（sharded quarantine）；单设备 quarantine 待核实 | error.rs `UnloadCause` 四变体；execution.rs `quarantine_unload:1367`（仅 ShardedExecutionOwner）、Draining/Stopped 状态机；executor mesh `is_quarantined` | MemoryPressure/DeviceLost/Internal→全请求 terminal→Unloaded→退出码 10/11 | execution `sharded_execution_owner_quarantine_settles_active_and_refuses_new_admits` 等 15 | 未执行 | quarantine 触发在 executor mesh 内部（uncertain GPU fault），本轮未深核触发条件 | quarantine：active 全 DeviceLost fail、evict prefix cache、drop executor、拒新 admission、settle | 源码支持/待核实（触发条件） |
| W17 | 协议违规/build 不一致处置 | 协议 | 已实现 | mod.rs serve_worker/session handle；client deliver 乱序拒绝；residency/worker.rs `worker_exit_code` 0/10/11/12/13/14/15 | 违规即退出不尝试恢复；host deliver 出错即 close 连接 | client lifecycle 测试 | 未执行 | 退出码仅诊断，崩溃处理只看进程是否 gone | HostLost 退出码 0（host 先走不算错） | 源码支持 |
| W18 | host 丢失（worker 侧） | 生命周期 | 已实现 | session reader Disconnected→finish(HostLost)；mod.rs serve_worker 各阶段 HostLost | 流结束/读错→stop execution→退出 | 无专测 | 未执行 | load 期间 host 消息排队 inbox，host 死在 load 中靠 reader Disconnected——但 load 本身不中断，load 完进 session 才处理（待核实延迟） | 退出码 0 | 源码支持/待核实（load 期延迟） |
| W19 | 资源释放清理 | 资源管理 | 已实现 | device_lock.rs DeviceHold；mod.rs `end_at_once/Served::end_process`；executor settle.rs；client Retired lease | device 至退休才放；settle 先于 Unloaded；进程结束释放设备跳过 teardown | residency/worker 退休 device 释放断言 | 未执行 | 已载进程不做 CUDA teardown（靠 kernel 回收）；进程内靠 drop join | kill 后资源靠 OS 回收；durable effects 未 settle 前不答 Unloaded | 源码支持 |
| W20 | seismic 边界 | 计算 | 已实现（接口面） | mod.rs Devices::discover×2、ProgramStore settle；worker_process/main set_share；session/client/execution seismic::threads::spawn | 进程内直链非 IPC；协议只跨 device-free 值 | —（M1-02 E11） | 未执行 | 线程份额 spawn 时定死；probe 子进程与 worker 关系待核实 | discover 失败→LoadError::Internal | 源码支持 |
| W21 | 诊断与可观测 | 可观测性 | 已实现 | residency/worker.rs DiagnosticTail 16KiB/drain_diagnostics/log_start/log_exit；worker_process RUST_LOG 固定、OTEL 关 | stderr 逐行 warn+tail 拼 loss reason；pid+exit status 留痕 | worker tests tail/lines | 未执行 | worker 无 OTel（env 强制关）；无 metrics（M1-01 C18） | 诊断丢失不影响退休证明 | 源码支持 |
| W22 | Measure/Job worker 退休 | 生命周期 | 已实现 | residency/worker.rs `JobWorker::spawn/retire`；measure.rs measure_only/end_measured；protocol ClaimMeasurementRoom 等 | background share spawn→Measure→reported 等界→强停；room claim 绑 claim id 防串答 | client claim 测试、session room 测试、measure tests 7 | 未执行 | JobWorker 不持 device share（room 由 resident worker 让） | retire 失败返还 self 重试 | 源码支持 |

计数：22 条。已实现 18（W01–W10、W12、W15–W17、W19–W22），未发现 3（W11 心跳、W13 自动重启/重放、W14 热切换），待核实子项：W16 单设备 quarantine、W18 load 期 host 死延迟、W20 probe 关系。（W07 进程内形态无崩溃隔离属约束非部分实现。）

## 4. 限制

1. **无心跳、无服务期答复超时**：worker 假死（进程活着、流开着、不回消息）时，host reader 永远等、supervisor 永远等 closed()；只有主动 release 时 2s/500ms 界限强杀。Observe/Status/admission 等待均无 deadline（与 M1-01 B23 请求超时未发现一致）。load 握手同样无超时：connect_worker 阻塞读，worker 卡在 load 不发 progress 时 controller 的 blocking 线程无限等（靠外部 stop 时 terminate？load 期 stop 路径本轮未深核，待核实）。
2. **崩溃不恢复**：不自动重启、不重放请求、不恢复 KV/prefix cache；可用性靠下次 acquire 全量重载（含可能的 Prepare）。这是明示设计（nothing reloads），非遗漏证据。
3. **换模型必换进程**：无热切换，切换成本=旧进程退休证明+新进程 spawn+load（含权重 import）。
4. **engine 通用 retire 对 Reported 无界 wait**（preparation.rs ended 注释自认）：用 start_worker_process 的 host（CLI/进程内 Prepare 路径）若 Prepare 报了结果却不退出，host 卡死；service 路径有 GRACEFUL_EXIT 有界版。两条路径行为不一致。
5. **进程内形态无隔离**：owner panic 终止宿主；且无退休证明概念（Unobserved）。
6. **协议无版本协商**：build 必须全等，跨版本 host/worker 直接拒绝（同 exe spawn 下正常不会发生；start_worker_process 外部命令场景才可能）。
7. **stdout 单点**：任何误写 stdout 破坏帧流→解码错→整连接判死；靠约定+OTEL 关闭+RUST_LOG 走 stderr 防护，无运行时防护。
8. Windows 路径（job object、try_retirement、watchdog）本机 Linux 未实测，仅源码。

## 5. 测试证据（本轮实测）

命令（`inference/` 下，`--locked`，CARGO_BUILD_JOBS=2）：
`cargo test -p magnitude-engine --lib -- worker::transport worker::protocol worker::client worker::preparation worker::session worker::tests`
结果：**未执行，无 test result**。编译约 21 分钟仍卡在依赖 `seismic-native-cpu`（opt-level=3 大 SIMD crate，与 M1-02 seismic-runtime 1500s 超时同一瓶颈；中途实测该 rustc RSS 约 2.5 GB），随后 runtime 重启中断该后台命令，日志无输出。未重试。因此本分片全部测试状态为未执行，结论可信度最高为源码支持；W09 引 M1-01 scheduler 实测 119/120（1 可复现失败待定性）为既有证据。

测试清点（存在≠通过）：worker/ 八文件单测 client 5、execution 15、measure 7、mod 1、preparation 9、protocol 1、session 5、transport 2 = 45；residency/worker 5、supervisor 3、worker_process 6；controller 关停相关 3；集成 worker_parity（harness=false，需真模型 env，无则 skip）、residency_lifecycle（harness=false，21 fn）。

## 6. 对 M1-01/M1-02 的修正与细化

- C07 细化：握手顺序 host 先发 Hello+首消息、后校验 worker Hello；三模式 Load/Prepare/Measure；退出码表 0/10–15；协议无心跳消息（新增 W11 未发现）。
- C08 细化：Prepare 失败降级 defaults、但退休证明失败 fail load；service 侧 retire_reported 有界 2s vs engine 通用无界 wait（新发现不一致，§4.4）。
- C09 细化：drain 1500ms < GRACEFUL_EXIT 2s 的防误杀设计；answered 后重置界限；中断 500ms；热切换未发现复核成立（协议枚举+grep）。
- C10 细化：崩溃检测纯靠流结束+supervisor 等 closed()，无轮询；nothing reloads 有测试断言；load 期 Whole→Streamed 一次重试是唯一 load 重试，非崩溃恢复；自动重启/重放未发现复核成立。
- C11 修正：quarantine_unload 只在 ShardedExecutionOwner（execution.rs:1367），单设备 ExecutionOwner 无此路径（靠 owner run Err→Stopped）；`mem::forget` 防回收在本基线 worker/ 内未见，executor mesh/sharded.rs 内有 mem::forget 多处（fallback seqs/logits/launched），与 C11 描述对应关系待核实。触发条件仍待核实（executor mesh is_quarantined）。
- C13 细化：退休证明三层契约与 device hold 释放时点、Drop reaper 兜底、RETIREMENT_RETRY=1s。
- E11 细化：set_share 时点、Devices::discover 两处、ProgramStore settle、协议跨界值清单；probe 子进程与 worker 关系待核实。

## 7. 未解决问题

1. worker 假死无检测：是否需要心跳/答复超时属产品决策；现状只有 release 界限。
2. load 期卡死（不发 progress 不退出）时 controller 如何止损：stop 路径是否 terminate 正在 load 的 worker，待核实。
3. host 死在 load 期间，worker 要等 load 完成进 session 才退出，延迟与设备占用待核实（reader 已推 Disconnected 但 serve() 不查）。
4. 单设备 executor quarantine 是否存在/触发条件；mesh quarantine 触发条件（executor 内部）。
5. engine 通用 retire 无界 wait 与 service 有界版不一致，CLI Prepare 路径卡死风险。
6. Windows 退休/watchdog 路径未实测（需 Windows 机）；物理 GPU 下 end_at_once 跳过 teardown 的回收时延未验证（等 3090Ti）。
7. worker_parity/residency_lifecycle 集成测试本轮未跑（需模型/编译资源）。

---

# Magnitude 能力审计 M1-04 分片 C（重做）

范围：Instance 管理、Engine Scheduler 协作、资源释放与持久化恢复。
基线：`~/workspace/magnitude-next`，分支 `fix/p3-reactor-teardown-lifecycle`，HEAD `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`（本轮 `git rev-parse` 复核一致，工作区干净）。只读审计，未改生产源码、未动分支、未推 GitHub。路径均相对 `inference/`。
前置记录：已读 `magnitude-audit/M1-03-service-api.md` 与 `M1-01-inference-engine.md` 相关条目（residency/health/scheduler C09/C10/C13），本报告对其线索逐项源码复核。

## 摘要

- 计数：**28 条（I01–I28），已实现 20 / 部分实现 6 / 未发现 2**，与上一轮线索一致，全部经源码复核。
- 重点：residency 是**单例 actor**（Vacant/Loading/Ready/Releasing），同一时刻至多一个 instance loading/ready/releasing；换模型 = 停旧 worker 进程、起新进程，worker 内无热切换。释放链有进程退出证明（`verify_worker_retirement`）与 `RetirementFailed` 隔离态，是本分片最扎实的部分。
- 最大缺口：①`/health` 的 `ready:true` 硬编码（`service/api/src/lib.rs:644`），不查 residency/worker/设备，worker 全挂仍报 ready；②显存回收只有进程退出证明、**无量测证明**（I28 未发现）；③stop 未知/已终结 id 返回 Ok→HTTP 204，与 OpenAPI 声明的 404 不一致（I21）；④kill 已发出但进程迟迟不被 reap 时释放无界等待（I25），`RetirementFailed` 只覆盖 kill 发不出/try_wait 出错，不覆盖 reap 挂死。
- 实测数字：本轮**未执行测试**（server crate 无现成测试二进制、全量编译过重，沿用上一轮口径如实标注）。静态测试计数：residency/mod.rs 32、controller.rs 25、supervisor.rs 3、worker.rs 5、engine session.rs 5；`tests/residency_lifecycle.rs` 为 harness=false 集成测试，无 `--bundle` 直接打印 not run 跳过（需设备主机+两个模型），本机/CI 不真正执行全生命周期。关键常量：idle 超时 3600s、优雅释放界 2s、显式 stop 界 500ms、释放后内存 settle 重试窗 1500ms/100ms 轮询、评估等待 600s。

## 模块结构

| 模块 | 文件 | 行数 | 职责 |
|---|---|---|---|
| residency actor | `service/server/src/residency/mod.rs` | 3824 | 单例状态机、队列、lease、stop/释放编排、退休证明、snapshot/revision |
| residency driver/controller | `service/server/src/residency/controller.rs` | 2936 | `ModelInstances`（API 面）、`EngineResidency`（加载/释放驱动）、评估准入、进度映射 |
| supervisor | `service/server/src/residency/supervisor.rs` | 361 | 监听 resident engine 连接结束（内存压力卸载/失败）、census 发布 |
| worker 进程 | `service/server/src/residency/worker.rs` | 751 | `EngineWorker` 进程所有权、try_wait/terminate/shutdown、Drop reaper、诊断尾 |
| worker 启动/父死回收 | `service/server/src/worker_process.rs` | 624 | launcher、parent watchdog、平台进程封装 |
| 服务绑定 | `service/server/src/serving.rs` | 181 | 协议层 invoke→lease→`Invocation`（release guard 随请求结束） |
| 运行时组装/交换 | `service/server/src/store_runtime.rs` | 1625 | `ModelInstances::start_with_revision`、swap、shutdown 分层、下载 resume |
| API 面 | `service/api/src/lib.rs` | 4067 | instances 四端点 + `/health` + OpenAPI 声明 |
| Engine worker session | `engine/src/worker/session.rs` | — | host 消息→scheduler `WorkerCommand` 分发、shutdown 收尾 |
| Scheduler | `engine/scheduler/src/{owner,protocol,worker,publication}.rs` | owner 8042 | 请求准入/取消/retire、publication、测量 room |

## 调用链

### 加载 / ensure / 推理 lease
```
POST /api/v1/instances            api/lib.rs:664 ensure_model_instance
  → ModelInstances::ensure_resident        controller.rs:332
  → serving_target（评估 verdict，等待≤600s） controller.rs:225
  → ResidencyClient::acquire(Warm)         residency/mod.rs:498（unbounded mpsc）
  → actor acquire                          mod.rs:1017
      Vacant→start_loading:1195 / Loading 同 target 合并 waiter / Ready 同 target grant
      异 target→enqueue_by_priority:1146（warm 插队首）+ 可能 cancel_loading 抢占
  → EngineResidency::load                  controller.rs:1318
      preview（准入/计划）→ device share → spawn_load_worker（LoadWorkerStarted 通知 actor）
      → load_prepared（Prepare/Load worker 序列，LoadSequence 门控）
      → ReadyEngine::new 校验 package/template/modalities（controller.rs:1564）
  → LoadFinished → actor load_finished:1504 → Ready + supervise_worker + grant waiter
推理: serving.rs:52 invoke → acquire_for_inference:348 → lease（into_parts，release guard）
      → EngineClient → worker session admit → WorkerCommand::Admit → scheduler Owner::admit
```

### 停止
```
POST /api/v1/instances/{id}/stop  api/lib.rs:720 → stop_instance controller.rs:386
  → ResidencyClient::stop mod.rs:528 → actor stop mod.rs:1330（按 id 精确匹配当前态）
      Loading→cancel_loading:1367（gate.abandon+abort load+worker.end，等序列结束）
      Ready→begin_ready_release(UserStop):1578（不等 lease，立即释放）
      Releasing→escalate_release:1429（Draining→Stopping / interrupt / RetirementFailed 重试）
      其他（未知/已终结/已被替换）→ reply Ok(()) → HTTP 204   ← I21
  → start_worker_release controller.rs:1660 → release_worker_process:1000
      worker.shutdown() → 等 answered_shutdown/退出（2s 或 stop 500ms）→ 超时 terminate
  → ReleaseFinished → release_finished:1663 → verify_worker_retirement:165（try_wait 证明）
      Ok→finish_stopped（terminal Stopped，stop reply Ok，start_next_queued）
      Err→RetirementFailed 隔离（stop/queue waiter 全收错误，acquire/release_packages 被拒）
```

### Scheduler 协作（worker 内）
```
host Admit/Stop/Cancel/Status/Observe/ClaimMeasurementRoom/Shutdown
  → session.rs handle:298 分发 WorkerCommand（scheduler/protocol.rs:28 闭合词表）
  → execution thread（Worker<Client>）→ Owner::admit/cancel/retire（owner.rs:1692/1715）
  → publication 队列回 session，credit 门控转发 host；retirement 独立于 credit 观察
Shutdown → session finish:268 清请求（drop receiver 取消）→ execution.stop()（settle）
  → 回 Unloaded{Shutdown}（answered_shutdown 的依据）→ 进程退出释放全部资源
内存压力 → engine 自行 unload → supervisor ended() → ReleaseRequested(MemoryPressure)
  → actor begin_ready_release；明示 Nothing reloads，下次 acquire 才重载
```

## 能力记录表

测试状态口径：本轮全部**未执行**，只记静态存在与位置。可信度：高=源码直读确认；中=跨模块推断。

| ID | 名称 | 领域 | 状态 | 源码位置（文件+符号） | 调用链 | 测试位置 | 测试状态 | 约束 | 失败行为 | 可信度 |
|---|---|---|---|---|---|---|---|---|---|---|
| I01 | ensure 常驻（warm） | Instance | 已实现 | api/lib.rs:664 `ensure_model_instance`；controller.rs:332 `ensure_resident` | API→serving_target→acquire(Warm)→Ready grant（无 lease） | mod.rs `equivalent_warm_demand_restarts_the_idle_interval` 等 | 未执行 | 同 target 已 Ready 直接返回；异 target 排队/抢占 | 评估拒绝→422 类错误；加载失败→terminal Failed+waiter 收错 | 高 |
| I02 | 推理 lease 绑定 | Instance/Scheduler | 已实现 | controller.rs:348 `acquire_for_inference`；serving.rs:52 `invoke`；mod.rs:1282 `make_lease` | invoke→lease→into_parts(release guard)→EngineClient admit | mod.rs `replacement_drains_the_accepted_lease...` | 未执行 | lease 持有期间 idle 计时停、replacement 等 drain；`lease_exact` 在队列非空时拒绝（mod.rs:1306） | 断开 drop→LeaseReleased 通知 actor | 高 |
| I03 | snapshot/list/get/revision | Instance | 已实现 | mod.rs:1928 `snapshot`、1867 `publish_current`；api/lib.rs:741/763 | actor 状态→terminals（每模型最新一条）+current→revision 单调+ broadcast invalidation | api `exposes_the_authoritative_model_instances_snapshot`；mod.rs `each_models_latest_terminal...` | 未执行 | Ready 且队列非空时 snapshot 投影为 Stopping(Replacement)，实际仍在服务 lease | actor 停→owner_stopped 内部错误 | 高 |
| I04 | 单例 residency 状态机 | Instance | 已实现 | mod.rs:306 `ResidencyState{Vacant,Loading,Ready,Releasing}`；838 `run` | unbounded mpsc 命令串行处理+idle deadline select | mod.rs 32 测试主体 | 未执行 | 全局至多一个 current instance；terminals 仅内存、每模型一条 | 命令通道关闭→shutdown() 分状态 end worker | 高 |
| I05 | 排队/优先级/抢占加载 | Instance | 已实现 | mod.rs:1017 `acquire`、1146 `enqueue_by_priority`、1104 `supersede_queued_warm`、1078 `reconcile_loading` | 异 target 入队；warm 插队首；新 acquire 可抢占进行中 load（cancel_loading Replacement） | mod.rs `warm_load_preempts...`×3、`rapid_warm_switching...`、`conflicting_loading_demand_is_fifo...` | 未执行 | inference FIFO、warm 优先（可饿死 inference，无 aging）；warm 断开不取消加载 | 被 supersede 的 warm waiter 收 model_instance_stopped | 高 |
| I06 | replacement drain | Instance/释放 | 已实现 | mod.rs:1578 `begin_ready_release`（Draining）、1616 `lease_released`、1642 `start_drained_release` | 异模型 acquire→Ready 转 Releasing(Draining)→末 lease 释放→start_worker_release | mod.rs `replacement_drains_the_accepted_lease_before_starting_the_next_model` | 未执行 | 仅非 UserStop 且有 lease 时 drain；UserStop 不等 lease | drain 中 stop→escalate 立即 Stopping | 高 |
| I07 | stop 加载中 instance | Instance/释放 | 已实现 | mod.rs:1367 `cancel_loading`；700 `LoadSequence/LoadGate` | stop→gate.abandon（禁新 worker）+abort load task+worker.end→等序列 ended→LoadingStopCompleted→释放 worker | mod.rs `a_stop_during_a_loads_prepare_starts_no_further_worker...`、`canceled_load_retains_worker...` | 未执行 | 序列门保证 stop 完成前无新 worker 被宣布、下一 load 不与旧 worker 并存 | waiter 全收 stopped 错误；worker 迟到宣布被 end 并保留待释放 | 高 |
| I08 | stop Ready instance（中断执行） | Instance/释放 | 已实现 | mod.rs:1330 `stop`→1578；controller.rs:70 `INTERRUPTED_ANSWER=500ms` | stop→begin_ready_release(UserStop, interrupt_immediately)→shutdown→500ms 未答/未退→terminate | mod.rs `ready_stop_interrupts_active_execution...`；lifecycle `stop_in_flight`（harness） | 未执行 | 不等活跃 lease，附着请求以 ModelUnloaded 终结 | 释放失败→RetirementFailed（I16） | 高 |
| I09 | 释放升级与退休重试 | 释放 | 已实现 | mod.rs:1429 `escalate_release` | Releasing 中再 stop：Draining→Stopping、Stopping→interrupt（缩界至 500ms）、RetirementFailed→重新 start_worker_release | mod.rs `unproven_ready_release_blocks_loads_and_removal_until_exact_stop_retry`、`stop_escalates_preempted_load...` | 未执行 | 只有精确 id 的 stop 能重试退休；reason 改写为 UserStop | 重试再失败回 RetirementFailed | 高 |
| I10 | idle 超时与 release_idle | Instance/释放 | 已实现 | controller.rs:65 `MODEL_IDLE_TIMEOUT=3600s`；mod.rs:1763 `idle_expired`、1351 `release_idle_model` | 无 lease 起计时→到期 begin_ready_release(IdleTimeout)；配置变更走 store_runtime.rs:1154 release_idle_model | mod.rs `inference_lease_blocks_idle_release...`、`equivalent_warm_demand_restarts...`；lifecycle `idle` | 未执行 | release_idle 仅 Ready+无 lease+队列空，否则 no-op Ok | — | 高 |
| I11 | 模型加载绑定（准入/设备/worker/就绪校验） | 加载 | 已实现 | controller.rs:1318 `load`、225 `serving_target`、1564 `ReadyEngine::new` | 评估 verdict→preview→device share→spawn worker→load_prepared→package/template/modalities 校验→PreparedResidency | controller 25 测试（preview/settle/assessed 等）；lifecycle `ensured` | 未执行 | 加载绑定单一 device share；Auto drafter 可在 spawn 前刷新 target（LoadConfigurationUpdated） | mismatch→typed code（worker_package_mismatch 等）+failed release；内存不足→MemoryShortage retryable | 高 |
| I12 | Scheduler 准入/停止/取消/retire 协作 | Scheduler | 已实现 | session.rs:298 `handle`、393 `admit`、470 `retire_stream`；scheduler/protocol.rs:28 `WorkerCommand`；owner.rs:1692 `admit`/1715 `cancel` | host 消息→session bind（校验/context/seed）→dispatch→execution Owner→publication credit 转发 | session.rs 5 测试；scheduler owner 60 测试（静态计数） | 未执行 | scheduler 只在 worker 进程内、单模型；未知 request 的 Stop/Cancel 为 no-op | dispatch Full→Overloaded（上层 503）；unloading 中 admit→ModelUnloaded | 高 |
| I13 | 内存压力卸载协作 | Scheduler/释放 | 已实现 | supervisor.rs `ended`（MemoryPressure 分支）；session.rs:268 `finish` | engine unload→连接结束→ReleaseRequested(MemoryPressure)→begin_ready_release（有 lease 先 drain） | supervisor `engine_unload_for_memory_pressure_releases_the_instance` | 未执行 | 明示 Nothing reloads；release_requested 仅 Ready 态生效，Draining/Releasing 中被忽略 | 不自动重载/重放，在飞请求终结失败 | 高 |
| I14 | worker 失败检测与归因 | 监督 | 已实现 | supervisor.rs `watch/ended/request_failure_code`；worker.rs:410 `loss` | engine.closed()→WorkerFailed→begin_failed_release（interrupt 释放）→terminal Failed | supervisor `worker_loss_fails_the_instance_once`；lifecycle `crash` | 未执行 | 仅 Ready 态 worker_failed 生效；正常 stop 的 Unloaded 通知在 Releasing 态被忽略（不误报） | 失败码 device_lost/model_unloaded/worker_exited/worker_failed，附 exit status+stderr 尾 16KiB | 高 |
| I15 | 分级优雅释放 | 释放 | 已实现 | controller.rs:1000 `release_worker_process`、68 `GRACEFUL_EXIT=2s` | shutdown→等 answered_shutdown（Unloaded 已回）→再等退出一界→超时 terminate(worker_unresponsive) | controller `release_worker_process_force_kills_worker_that_hangs_after_answering_shutdown`、`...does_not_kill_worker_that_exits_promptly...` | 未执行 | 未 ready 的 worker shutdown 即 terminate；answered 后 linger 同样有界 kill | terminate 发不出→worker_retirement_failed；try_wait 出错→worker_monitor_failed 并尝试 kill | 高 |
| I16 | 退休证明与 RetirementFailed 隔离 | 释放 | 已实现 | mod.rs:165 `verify_worker_retirement`、1663 `release_finished`、281 `ReleaseOperation::RetirementFailed` | ReleaseFinished 通知≠证据→try_wait 必须 Ok(Some) 才 finish_stopped；否则隔离 | mod.rs `failed_load_and_ready_worker_retain_ownership_until_cleanup_succeeds`、`unproven_ready_release_blocks...` | 未执行 | 隔离期 acquire 与 release_packages 全被拒（retirement_failure 前置检查），防新旧 worker 并存抢设备 | stop/queue waiter 收 worker_retirement_failed(retryable)；只能精确 stop 重试（I09） | 高 |
| I17 | 设备持有至退休证明 | 资源 | 已实现 | worker.rs:85 `ProcessState::Owned{device}`、223 `retire`；controller.rs:1706 `demand_ended`；mod.rs:869 `publish_demand` | DeviceHold 随进程状态持有，Retired 时才 drop；residency demand 跨 release→next load 不释放 device share | mod.rs `the_device_demand_spans_a_replacement_and_ends_when_nothing_is_resident`；worker `retirement_is_proven_once_and_clears_the_live_pid` | 未执行 | Drop 未退休 worker→reaper 线程 stop 后才 drop device；reaper spawn 失败同步 stop | stop 反复失败 reaper 无界重试（RETIREMENT_RETRY），device 一直被扣 | 高 |
| I18 | 包删除的 residency 协调 | 资源 | 已实现 | mod.rs:1163 `release_packages`；controller.rs:495 `PackageRemover` | 删除→查 Loading/Ready 是否读该包→Keep 拒绝(Loaded)/Stop 走 stop 链→释放完成才删文件+evict 配置缓存 | mod.rs `a_removal_stops_or_keeps_the_model_reading_its_packages` | 未执行 | Releasing/Vacant 视为不读、直接放行；RetirementFailed 期拒绝删除 | Loaded 错误带 package id | 高 |
| I19 | census/allocation 观察发布 | 可观测 | 已实现 | supervisor.rs `publish_census`；mod.rs:992 `allocation_observed` | engine 推 census→instance_allocation 校验→AllocationObserved→更新 Ready allocation+publish | supervisor 3 测试（census 路径部分覆盖） | 未执行 | 仅精确 Ready instance 生效；allocation 未变不发布 | census 越界→WorkerFailed(worker_census_invalid, 不可重试) | 高 |
| I20 | 运行时 swap 与下载恢复 | 持久化 | 已实现 | store_runtime.rs:558 `commit_swap`、286 resume task、245 `start_with_revision` | set_devices/set_root→旧 runtime shutdown→新 activate（revision+1 单调）→失败回滚重建旧配置；启动 resume_requested_downloads | store_runtime swap 测试 3（revision 单调/掉 future/激活失败恢复） | 未执行 | swap 不迁移驻留模型（新 runtime 空驻留）；下载 partial+持久请求保全 | 激活失败且回滚也失败→current 指向已关停 runtime（仅 log） | 高 |
| I21 | stop 未知/已终结 id 语义 | Instance/API | 部分实现 | mod.rs:1330 `stop` 兜底 `_ => reply Ok(())`；api/lib.rs:714-718 OpenAPI 声明 404 | 未知 id→actor Ok→HTTP 204；对照 GET instance 未知→404（api/lib.rs:763） | 无针对未知 id stop 的测试（grep 未发现） | 未执行 | 幂等 stop 本身可辩护，但与 OpenAPI 404/409 声明不一致，客户端无法区分"已停"与"从不存在/已被替换" | 静默成功，误停 successor 的风险被精确 id 匹配挡住（stale stop 不触 successor 有测试） | 高 |
| I22 | health 真实性 | 健康 | 部分实现 | api/lib.rs:638-650 `health`，`ready: true` 硬编码 :644 | GET /health→恒 200 {status:ok, ready:true, version, instance_id, native_build}，免鉴权 | api `private_routes_require_the_owner_capability_but_health_does_not`（只测放行） | 未执行 | 不查 residency 状态、worker 存活、设备、下载、磁盘；RetirementFailed 隔离期也报 ready | 进程活着即 ready，编排层据此放行流量会打到不可用实例 | 高 |
| I23 | 进程关停完成证明 | 释放/关停 | 部分实现 | controller.rs:199 `ModelInstances::shutdown`（只 abort actor task 不 await）；mod.rs:1968 `shutdown`；store_runtime.rs:443 `shutdown_compute` | shutdown_compute→instances.shutdown→abort→actor drop 时分状态 worker.end；不等待 worker 退休 | 无关停完成证明测试（grep 未发现） | 未执行 | 与正常释放链不同：不走 release_worker_process 分级、不 verify 退休；靠 worker Drop reaper+parent watchdog 硬回收 | 关停返回时 worker 可能仍在退出/占显存；swap 新 runtime 可能与旧 worker 短暂并存（device share 已随旧 runtime 丢弃，待核实实际互斥） | 高 |
| I24 | 状态持久化与重启恢复 | 持久化 | 部分实现 | residency/ 全目录无序列化落盘（grep serde 仅测试）；store_runtime.rs:245 启动空驻留；controller.rs:1630 instance id=namespace+计数器从 1 | 重启→inventory 重扫+下载 resume+测量/内核缓存读盘；residency/lease/队列/terminals/revision(进程内从 0)/prefix cache 全丢 | store_runtime swap revision 测试（仅进程内 swap） | 未执行 | 驻留模型不恢复、首请求付全额冷加载；无请求重放/会话恢复；instance id 跨重启靠 namespace 区分（namespace 来源为启动配置） | 冷启动期间 health 已 ready（I22 叠加） | 高 |
| I25 | kill 后 reap 挂死的释放上界 | 释放 | 部分实现 | controller.rs:1000 `release_worker_process`（killed=true 后循环只 sleep 轮询 try_wait，无再 deadline） | terminate 成功→killed→无限等 try_wait Some；verify 阶段同理只在通知到达后判 | controller 释放测试只覆盖 hang→kill→退出，不覆盖 kill 后不 reap | 未执行 | 驱动 teardown 延迟 reap 时 stop 永不返回、residency 卡 Releasing、队列 waiter 无超时陪等；RetirementFailed 不触发（kill 已"成功"） | 无错误面暴露，表现为 stop/ensure 挂死；只能靠外部杀进程 | 高 |
| I26 | residency 层背压 | 资源 | 部分实现 | mod.rs:473 unbounded mpsc；259 `leases: BTreeSet` 无上限；794 queue VecDeque 无容量；1146 入队无检查 | acquire/lease/stop 命令洪泛→actor inbox 无界积压；同模型 lease 无界（背压下沉 engine dispatch Full→503） | 无容量/洪泛测试 | 未执行 | 排队等待无 deadline（评估等待 600s 是唯一例外）；无 429/配额/公平 | 内存随 waiter 线性涨；异模型排队请求到不了 engine、拿不到 503 信号只无限等 | 高 |
| I27 | 多 instance 并发驻留 | Instance | 未发现 | mod.rs:306 单 `state` 字段；supervisor 单 `supervised: Option` 槽 | 任意时刻至多一个 Loading/Ready/Releasing；第二模型必然 replacement | — | 未执行 | 多 GPU mesh 是单 instance 内多设备（PreparedResidency.devices），非多 instance | 无法同驻大小模型/并行服务两模型 | 高 |
| I28 | 显存回收量测证明 | 资源 | 未发现 | 全 residency 域 grep 无释放后 VRAM/内存量测比对；仅 controller.rs:74 settle 重试（下次 preview InsufficientMemory 时 1.5s 内重试） | 释放证明=进程退出（try_wait）；下次加载靠 preview 重新量测可用内存间接发现 | lifecycle harness 只查 worker pid 存活（worker_pid/alive），不量显存 | 未执行 | 进程退出≠驱动显存已回收可见（注释自认 macOS IOGPU teardown 延迟）；无释放前后差值记录/断言 | 显存未及时回收时表现为下次加载 memory_shortage（retryable），无归因证据 | 高 |

## 限制

1. **单例是根本约束**：instance 管理、supervisor、device demand 全部按"至多一个驻留"设计（I04/I27）。这使释放证明可以做得很严（新 load 不与未退休 worker 并存），代价是换模型必付停进程+冷加载、warm 抢占可饿死 inference 排队。
2. **证明边界止于进程**：退休证明（I16）证明的是子进程被 reap、device hold 被释放，不证明 GPU 显存/驱动资源已回收可见（I28）。settle 重试是缓解不是证明。
3. **关停路径弱于释放路径**：正常 stop/replacement 走分级释放+证明；进程关停/swap 走 abort+end+watchdog，无完成证明（I23）。两条路径的保证等级不一致，swap 场景下新旧 worker 并存窗口待核实。
4. **health 与真实可用性脱钩**（I22）：ready 只表示 HTTP 进程活着。residency 隔离、worker 已死未察觉、冷启动未加载时均报 ready。
5. **无界等待面**：排队（I26）、kill 后 reap（I25）、lease 数量、actor inbox 均无界；唯一有界的是评估等待 600s 与释放分级界（2s/500ms，且 kill 后失效）。
6. **恢复面窄**：持久化只覆盖模型库存、下载、测量、内核缓存等"文件型"状态；一切运行时状态（驻留、lease、队列、terminals、prefix cache、会话）重启即丢且不重放（I24）。这是设计取舍，但与 health 叠加会造成重启后"ready 但首请求冷加载/失败"的窗口。
7. **测试证据弱于代码**：residency actor 单测覆盖面其实不错（32 个，含退休隔离、抢占、drain），但本轮未执行；进程级全生命周期只有需设备主机的 harness，CI 不跑。I21/I23/I25/I26 无针对性测试。

## 未解决问题（待核实）

1. swap 关停后新 runtime 加载时，旧 worker 若尚未 reap，device 互斥靠什么保证？`shutdown_compute` 不等 instances 退休，旧 DeviceHold 随 worker Drop reaper 持有，但新 runtime 是新的 DeviceLock——跨 runtime 的设备互斥是否只剩进程退出本身，未追完 device_lock 全链，标待核实。
2. `release_worker_process` kill 后无界轮询（I25）在真实驱动挂死下是否已有外部兜底（如 parent watchdog 只管父死、不管此景），未发现，待核实。
3. stop 204 语义（I21）是刻意幂等还是 OpenAPI 声明过期，代码内无注释说明，待产品口径确认。
4. health 是否有意只做 liveness（ready 字段名与语义不符），待确认；若编排层按 readiness 使用则为真缺口。
5. 本轮测试未执行：residency/controller/supervisor/session 单测与 lifecycle harness 的真实通过状态待在有设备主机或 CI 上补跑后回填。
6. census 发布（I19）在 supervisor 被新 instance 替换时旧 publish 任务靠 instance id 自行退出，已读代码确认逻辑，但无测试覆盖替换竞态，待核实。

---

## 进度账本

| 任务 | 状态 | 证据 |
|---|---|---|
| M1-01 Inference Engine 审计 | 完成 | 57 条记录；templates 50 实测；scheduler 119/120 待定性 |
| M1-02 Seismic 与设备执行 | 完成 | 34 条记录；cuda 138/topology 47/memory 40 实测；量化 29/36 |
| replay quarantine 缺口修复 | 完成并推送 | 1ca0ab58d；144 全过（本地）；CI success |
| M1-03 Service/API | 完成 | 91 条记录；42 路由对账；contracts 24/utils 2/models 372/catalog-tool 12 实测 |
| M1-04 Daemon/Worker 生命周期 | **完成**（本文件） | 80 条记录；M1-03 三项遗留核实属实；本轮测试未执行（无 node_modules / 编译超时），如实标注 |
| M1-05 Agent/Skills/Memory | 未开始 | 下一轮唯一接续任务 |
| M1-06 模型目录/下载/Evaluation | 未开始 | — |
| M1-07 硬件监控与资源管理 | 未开始 | — |
| M1-08 CLI/Web/Desktop | 未开始 | — |
| M1-09 自我优化与受控进化 | 未开始 | — |
| 四份长期资产文件 | 未开始 | — |

相邻风险记账（不在本轮扩大修复）：peer graph OutcomeUnknown 处置、wait_word 出错处置。

**下一轮唯一接续任务：M1-05 Agent、Skills 与 Memory 审计。**


## 统计勘误（2026-12-15）

W18“host 丢失（worker 侧）”的能力表状态为“已实现”，原轮次汇总却将其漏出已实现清单并计为待核实整条。统一按逐条能力表统计后，M1-04 为 **80 条：已实现 53、部分实现 19、未发现 8、待核实 0**。W18 的 load 期间 host 死亡处理延迟仍是条内待核实子项，不改变整条主状态。累计口径与完整勘误见 `M1-COUNT-RECONCILIATION.md`。
