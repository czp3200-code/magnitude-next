# M1-08 CLI、Web、Desktop 能力审计

只读审计，未改生产源码、未建/删/切分支、未推 GitHub，magnitude-next 工作区干净。

## 基线（接手复核，实查）

- 云端分支 `fix/p3-reactor-teardown-lifecycle` HEAD `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`（git ls-remote 实查），main `9f213694aca81dc14a5ed0c1ae740ff87e032c74`；本地另有 docs 提交 `abc6c010b`（M1-01~05 审计记录入 reports/，志鹏推送中），纯文档不计入源码证据。
- CI 只覆盖 seismic-cuda/runtime，不覆盖本轮 TS 客户端面；CI 绿不作客户端测试通过证据。

## 能力计数

109 条（A CLI 38 + B Web 38 + C Desktop 33）——**已实现 78、部分实现 23、未发现 6、待核实 2**（子项级待核实在条内标注）。
累计八轮 607 条：已实现 387、部分 147、未发现 66、待核实 7。

## 摘要

- **CLI**：公开 38 条叶子命令 + 隐藏 11 条，全部有真实 runtime、零 stub；绝大多数经 HTTP RPC 调本机 ACN（不直连 ICN、不自启服务），serve 进程内 headless，connections 进程内直写 home 配置（修正 M1-05 B25 口径）。刻意非交互（无 chat/run、无 prompt），hardware/models/hf 全族 --json。缺口：status/connections/update 无 --json、无补全/man、退出码不细分、无 --wait/进度原语、不能连远程服务。干净克隆因缺生成模块不能直接跑。
- **Web**：5 页真接线，生产代码无 mock；不直连 ICN，只同源调 ACN，生成客户端 40 操作与 M1-03 OpenAPI 40 条逐一对应、逐页 endpoint 全真实存在。一键 Connect 桌面独占，浏览器只有 setup prompt 无回检闭环；远程 sign-in 仅容器形态。死操作 6 个（目录推送失效时无手动刷新入口）；硬件规格文案为静态目录按名称匹配，与实测同屏。
- **Desktop**：Electron 43 + electron-vite 真应用非脚手架：owner flock 单实例、监督内嵌 ACN、托盘 FSM、三平台登录自启、自研验签更新、五目标打包矩阵（mac 公证/Win NSIS/Linux 三格式）。Web UI 近乎全量复用。loopback RPC 跨账户面复核 M1-04 D21 属实且入口明确（id 可从 /health 免费取得、同机任意账户可 Quit/Restart、takeOverPort 无确认请退另一账户）；renderer sandbox:false；Linux 更新非应用内静默原地；深链 magnitude:// 实际未注册（过期注释）。

## 测试证据（实测）

- 本轮测试全部未执行，如实标注：仓库无 node_modules，只读审计未装依赖。CLI `--help` 实测启动失败（缺生成模块 ./rpc-version）；Desktop `bun test tray-menu` 0 pass/1 fail（缺 effect 包，环境问题非用例失败）。
- 存在量 grep 实测：CLI 29 测试文件约 302 例；Web 约 17,303 行、47 测试文件约 312 例、endpoint 对账 40/40；Desktop 21 文件 58 例、application-update 111 例、release build 138 例。存在≠通过。
- 三平台托盘/自启/签名本机 Linux VM 无法实机验；端到端待装依赖/3090Ti 后验。

## 进度账本

- M1-01~M1-08 完成（607 条）。下一轮唯一接续任务：**M1-09 自我优化与受控进化能力审计**；其后汇总四份长期文件（架构基线/能力账本/缺口登记/目标能力）。

---
# M1-08 分片 A：CLI（只读审计分片记录）

- 源码基线：`1ca0ab58d`（分支 `fix/p3-reactor-teardown-lifecycle`；本地另有 docs 提交 `abc6c010b` 仅审计文档，未计入源码证据）
- 范围：产品 CLI `cli/`（命令名 `magnitude`，Commander 14 + Effect + Bun，约 8.6k 行含测试）；附带核 Rust 侧 `magnitude-inference` 二进制 CLI 与 dev 工具 CLI（A34/A35）。Web/Desktop 展示归其他分片。
- 方法：逐命令枚举注册面（`cli/src/index.ts` + `cli/src/commands/*.ts` 注册文件）→ 追 runtime → SDK/daemon-management/harness-connections 调用链；grep TODO/stub/补全/man/凭据/退出码。文档≠实现，测试存在≠通过。
- 本机：无 `node_modules`，`bun run cli/src/index.ts --help` 实测因缺生成模块 `./rpc-version`（packages/acn-protocol）无法启动；全部 TS 测试**未执行**（未装依赖），只核源码与断言内容。

## 命令面总览（实查枚举）

公开命令 38 条（叶子）：`app open`、`status`、`serve`、`hardware`、`devices list|set`、`models list|recommend|search|show|pull|cancel|load|stop|rm|drafter|context|hide|unhide|families`、`models folders list|add|remove|enable|disable`、`hf login|status|logout`、`connections list|connect|sync|remove`、`update [check|status|download|install|discard|pin|unpin] [version]`、`docs [topic-id]`；全局仅 `-v/--version` 与 Commander 自动 `-h/--help`。隐藏命令 10 条（A22）。**无 chat/run/prompt/推理命令**（A33，刻意非交互，entrypoint.test 明示拒绝 `--prompt/--resume` 等已移除交互输入）。

调用链总览：绝大多数命令 = CLI 进程 → HTTP（FetchHttpClient）→ 本机 ACN 服务（`desktopServiceOrigin`，默认 127.0.0.1:10100）→ SDK `MagnitudeClient` RPC；**不直连 ICN/Engine，不自启服务**（`autoStart:false`，无服务即报错退出 1）。例外三处进程内直连：`connections` 在 CLI 进程内写用户 home 的 harness 配置（A18，修正 M1-05「CLI→acn RPC」口径）；`serve` 在本进程内跑 headless 应用（daemon-management）；`update/app open/status` 经 daemon-management 的 owner 观察/控制面 + 本地维护路径。

## 能力记录

字段顺序：编号｜名称｜领域｜状态｜源码位置｜调用链｜测试｜约束｜失败行为｜可信度。证据 SHA 均为 `1ca0ab58d`。

### 1. 入口与应用命令

**A01 入口、全局 flag、help/version**｜CLI｜**已实现**｜`cli/src/index.ts:20-96`（Commander，name=magnitude）；`version.ts` 转 `@magnitudedev/version`｜无子命令→`outputHelp()` 退出 0；`-v/--version`→只打一行版本；各命令 `-h/--help` 由 Commander 自动生成（description/argument/option 文案齐全）｜entrypoint.test：无参 help 退出 0 无 ANSI、--version 单行、8 个命令族 --help 有限返回（未执行）｜全局 flag 只有 version/help：无 `--json` 全局、无 `--host/--port/--config/--verbose/--quiet`；命令组（models/devices/connections/hf/app/folders）无 action，裸跑行为靠 Commander 默认（未实测，待核实退出码）；无命令别名（grep `.alias(` 零命中，模型 legacy alias 是另一回事 A31）｜未知命令/选项/多余参数→Commander 报错 stderr 非零退出（entrypoint.test 断言 unknown option/too many arguments）｜源码支持

**A02 `app open`**｜CLI｜**已实现**｜`commands/application.ts:4`、`application-runtime.ts:41 openApplication`｜standalone（CLI-only）→查服务在跑→平台浏览器命令打开 origin（mac open/Win rundll32/Linux xdg-open，无 DISPLAY 则只打地址）；桌面版→`desktopApplication.ensure("ShowWindow")`（daemon-management owner 控制面）｜无专用测试文件（application.test 在 server/，未执行）｜无 `--json`；Windows 无交互桌面（SSH）先经 NativeHost 检查不误报已打开｜服务未跑→AppNotServing 文案指引 `magnitude serve`，退出 1（runCommand 通道 A27）｜源码支持

**A03 `serve`**｜CLI｜**已实现**｜`commands/serve.ts:4`（无任何 flag）、`serve-runtime.ts:24 runServe`（152 行）、`server/serve-turn.ts/serve-updates.ts/model-resumption.ts`｜本进程内前台跑 headless 应用：resolveInstalledApplicationRuntime→profile/owner 解析→`runHeadlessApplication`（daemon-management）拉起 ACN+ICN；信号（SIGINT/SIGTERM/SIGHUP，Win SIGBREAK）优雅停；桌面接管时让位等待、退出后恢复；空闲自动装更新并重启、恢复驻留模型；ready 后 stderr 打 reach 信息（本机/局域网/Tailscale 地址，apiKey 打码）｜serve-signals/serve-owner/serve-turn/serve-updates/model-resumption/container/server-reach 共 7 个测试文件（未执行）；entrypoint.test 断言 `--port/--data-dir/--host` 被拒（未执行）｜**零配置 flag**：端口/数据目录/bind 全由 profile/config.json/环境决定，CLI 面不可调（entrypoint.test 明示拒绝）；通知走 stderr 不污染 stdout｜启动失败→stderr 一行 message + exitCode 1；被桌面版吸收替换→Win 退出 75 / Unix exec 续跑或退出 1；legacy server 未转换→ServeRefused 指引 systemctl restart｜源码支持

**A04 `status`**｜CLI｜**已实现**｜`commands/status.ts:6`、`status-runtime.ts:203 runStatus`（206 行）｜`desktopApplication.observe`（owner 观察面）+ Ready 时经 existingAcnConnection 读 catalog 找 active model（2s 超时降级 Unavailable）+ 本机端口 `/health` 探「他人账号/其他 profile 的服务」（Linux 读 /proc/net/tcp 归属 uid）+ update 状态/登录自启/reach｜status.test 137 行（render 各状态，含 Stopped/elsewhere/容器镜像提示；未执行）；entrypoint.test 断言无服务时退出 0 打 Stopped/Owner None 且不建 profile（未执行）｜无 `--json`（脚本化只能解析文本，见 A24）；不启动任何东西、不建 profile 目录｜服务缺席是成功输出退出 0（非错误）；子读数失败各自降级为 Unavailable/省略，不整命令失败｜源码支持

### 2. 硬件与设备

**A05 `hardware [--json]`**｜CLI｜**已实现**｜`commands/inference.ts:10`、`inference-runtime.ts:showHardware/renderHardware`、`inference-format.ts`｜withClient→`client.models.getLocalEnvironment` + `getCatalog`（ACN RPC）→本地格式化：系统/加速器/内存域 used-free 与 weights/context/overhead/system 分解/当前模型与多 GPU placement｜inference.test 1586 行含 hardware 渲染（未执行）｜数据源是 ACN 归一的 LocalInferenceHardware，非直连 ICN `/api/v1/hardware`（承 M1-07 A26）；无温度/功耗/利用率（数据源不存在，M1-07 A20-A24）｜无服务→NoServiceRunning 退出 1（A23）；内存读数不可用→文案降级不报错｜源码支持

**A06 `devices list|set <auto|编号...>`**｜CLI｜**已实现**｜`inference.ts:15-24`、`inference-runtime.ts:listDevices/setDevices/devicesViewFromHardware`｜list：getLocalEnvironment→本地派生设备表（编号/名/显存/backend/active/mode/interconnect）；set：编号或 deviceId→`client.configuration.setGpuDevices({mode,deviceIds})`（ACN RPC，最终落 ICN PUT /hardware/devices）→回读 hardware 渲染｜inference.test 含 devices（未执行）｜编号是 list 的 1-based 序号（逗号分隔亦可），非稳定 ID（JSON 也不暴露 deviceId，json-schemas 明示剥离内部身份）；configuration 缺失的连接直接报错｜未知编号→ModelCommandError 指引先 list，退出 1；set 失败透传服务 message｜源码支持

### 3. models 命令族

**A07 `models list [--all] [--json]`**｜CLI｜**已实现**｜`inference.ts:27`、`models-status-runtime.ts:637 listModels/readModelsList/renderModelsList`｜`client.models.getCatalog`→本地渲染（quant/速度/context/来源/状态，--all 含不可运行与隐藏，含 assessment 进度与 catalog warnings）｜model-commands.test 640 行 + inference.test（未执行）｜Initializing 态返回准备中文案而非等待；速度为评估估算（承 M1-06）｜无服务退出 1；catalog failures 以 warning 行呈现不整命令失败｜源码支持

**A08 `models recommend [--country] [--limit=10] [--json]`**｜CLI｜**已实现**｜`inference.ts:32`、`inference-runtime.ts:showRecommendations`（parseCountry/parseLimit 本地校验）｜并行 getCatalog+getLocalEnvironment+getRecommendations{developerCountry}→本地组装推荐（chosen quant、ladder、intelligence、below-target 标记、未测完提示）｜inference.test（未执行）｜limit 无上限校验（search 才限 50）；country 本地先校验 ISO 两字母再发 RPC｜非法 country/limit→本地 ModelCommandError 退出 1，不发请求｜源码支持

**A09 `models search <query> [--limit 1-50] [--more cursor] [--json]`**｜CLI｜**已实现**｜`inference.ts:39`、`hugging-face-runtime.ts:222 searchHuggingFace/readSearch`｜`client.models.searchHuggingFaceModels{query,limit,cursor}` + getLocalEnvironment + 逐结果 `checkHuggingFaceRepository` 标注本机可运行性→渲染分页与下一页命令｜hugging-face-runtime.test 162 行（未执行）｜HF 搜索经 ACN 转发，CLI 不直连 huggingface.co；分页靠 cursor 手工传 `--more`｜limit 越界本地报错；HF 不可达等错误透传服务 message/code｜源码支持

**A10 `models show <model> [--json]`**｜CLI｜**已实现**｜`inference.ts:46`、`inference-runtime.ts:showModel`、`models-status-runtime.ts:587 readModelDetail`、`hugging-face-runtime.ts:472 readInspection`（streamModelCandidateInspection）｜引用解析分流：canonical/legacy ID→catalog 解析→readModelDetail（+listDrafterCandidates）；Explore slug→推荐 chosen；HF 引用/未装的 hf: ID→仓库 inspection（各 quant verdict/placement/速度）｜inference.test/model-commands.test（未执行）｜只读不改状态（description 明示）；inspection 是流式 RPC 但 CLI 等齐才输出一文档（无增量打印）｜未知模型/HF 引用非法→本地或服务错误退出 1｜源码支持

**A11 `models pull <model> [--drafter] [--context] [--force] [--only projector|drafter] [--json]`**｜CLI｜**已实现**｜`inference.ts:51`、`hugging-face-runtime.ts:721 pullModel/pull/addHuggingFaceModel/pullPart`｜本地校验 flag 组合（--only 与 --drafter/--context/--force/HF 引用互斥；非 HF 引用拒 --drafter/--force 并给改道命令）→`syncLocalModel`/`addHuggingFaceModel`/`downloadModelPart` RPC **启动**下载即返回（outcome: Installing/Updating/AlreadyCurrent…），打「Check progress: magnitude models show <id>」｜model-commands.test/hugging-face-runtime.test/model-failure.test（未执行）｜**不等待下载完成、无进度条/百分比流**（A32）；--force 只对 HF 引用；DoesNotFit 拒绝时本地改写为带 --context/--force 的可复制命令（versionRefusal）｜版本不可运行→ModelVersionNotRunnable 本地文案化退出 1；HF gated→HuggingFaceAccessRequired 文案指引 hf login（output.ts messageOf）｜源码支持

**A12 `models cancel|rm <model-id> [--json]`**｜CLI｜**已实现**｜`inference.ts:60,76`、`models-status-runtime.ts:107 cancelDownload/128 removeModel`｜resolveModelId→`cancelLocalModelSync`/`removeLocalModel` RPC；rm 语义：自下载的删文件、他处发现的只隐藏（description 明示，服务端执行）｜model-commands.test（未执行）｜无确认提示、无 `--yes/--force`（非交互设计 A28，误删防护靠服务端语义）；cancel 只取消下载/更新不卸模型｜未知 ID 本地解析失败退出 1｜源码支持

**A13 `models load|stop [model-id] [--json]`**｜CLI｜**已实现**｜`inference.ts:65,71`、`models-status-runtime.ts:643 loadInstance/651 stopInstance`｜load→`client.models.load{modelId}`；stop 无参→`client.models.stop{}`（停 active）、有参→`stopModel` 回 stopped 布尔｜model-commands.test（未执行）｜load 是请求驻留即返回，不等 Ready（观察靠 show/hardware/status，A32）；无 context/drafter 临时覆盖 flag（须先 models context/drafter 改持久设置）｜加载失败（内存等）以 residency failure reason 在后续观察面呈现，load 命令本身只报 RPC 成败（与 M1-04 单例驻留一致）｜源码支持

**A14 `models drafter <id> <drafter>` / `models context <id> [context]`**｜CLI｜**已实现**｜`inference.ts:81,88`、`custom-models-runtime.ts:69 setModelDrafter/168 manageModelContext`、`model-references.ts:196 parseContextArgument`（auto/<n>k/<n>m/≥4096 token 数）｜drafter：parseDrafterArgument（auto/none/built-in/ID/HF 引用/GGUF 路径）→`setModelDrafter`（Lookup 型先 listDrafterCandidates 解析）；context 无参→`listContextRungs` 列档位，有参→`setModelContext`｜custom-models 相关 inference.test/expert-streaming.test（未执行）｜持久设置非单次覆盖；context 下限 4096 本地校验｜非法 drafter/context 本地报错退出 1；drafter 不可用→DrafterNotUsable 文案化｜源码支持

**A15 `models hide|unhide <model-id> [--json]`**｜CLI｜**已实现**｜`inference.ts:95,100`、`custom-models-runtime.ts:207/215`｜resolveModelId（含隐藏模型可寻址）→`hideModel/unhideModel` RPC，文件不动｜model-commands.test（未执行）｜仅影响目录可见性｜未知 ID 退出 1｜源码支持

**A16 `models folders list|add|remove|enable|disable`**｜CLI｜**已实现**｜`inference.ts:106-130`、`custom-models-runtime.ts:283-327`（parseAutomaticLocation 限 huggingface-cache/lm-studio/llama-cpp/ollama）｜`listModelLocations/addModelFolder/removeModelFolder/setModelLocationEnabled` RPC；路径本地 resolve 后传入｜inference.test/no-prompt.test 覆盖命令面（未执行）｜CLI 不直接读写 config.json，落盘在 ACN 侧；add 不校验路径存在性（本地只 resolve，存在性待核实服务端行为）｜非法 location 本地报错退出 1｜源码支持

**A17 `models families [--json]`**｜CLI｜**已实现**｜`inference.ts:132`、`inference-runtime.ts:showFamilies`｜`getRecommendations` 取 families→表格（family/developer/country/architectures/status，ComingSoon 标注）｜inference.test（未执行）｜借道 recommendations RPC，无独立 families 接口｜无服务退出 1｜源码支持

### 4. connections / hf / update / docs

**A18 `connections list|connect <harness> [--set-model] [--install-skill]|sync [harness]|remove <harness>`**｜CLI｜**已实现**｜`commands/connections.ts`、`connections-runtime.ts`（129 行）、`server/local-harness-connections.ts`｜**修正 M1-05 B25 口径**：CLI 侧不是 acn RPC 写配置——`localHarnessConnections` 在 CLI 进程内 `makeHarnessConnectionService`（harness-connections 包 + Bun sqlite）直接写**运行者自己 home** 的 harness 配置（服务可能以另一账号运行，故不代写）；ACN 只参与两处：connect/sync 前 `requireLocalService` GET /health（3s 超时）确认本机服务在、--set-model 时经 withClient 读 catalog 做 legacy ID 规范化（读不到则原样用）；list/remove 不要求服务在跑。harness ID 本地 Schema 校验（8 个：pi/opencode/hermes/openclaw/codex/claude-code/oh-my-pi/cline，承 M1-05）｜connections.test 100 行 + connections-aliases.test + local-harness-connections.test（未执行）｜无 `--json`（四命令全文本，A24）；launchOnStartup 恒 false（承 M1-05 B26）；connect 不启动 harness、不探推理连通（承 M1-05）｜不支持的 harness/非法 model ID 本地报错退出 1；服务不在→NoServiceRunning（connect/sync）｜源码支持

**A19 `hf login|status|logout [--json]`**｜CLI｜**已实现**｜`commands/hugging-face-account.ts`、`hugging-face-account-runtime.ts`（160 行）｜status/logout→`client.huggingFace.getHuggingFaceAccount/signOutOfHuggingFace` RPC（凭据归 ACN 服务、与桌面共享，CLI 不存 token、不问 token）；login→`startHuggingFaceDeviceSignIn` 打印 verificationUri+userCode（device flow，不开浏览器，SSH 可用）→1s 轮询 `getHuggingFaceSignInAttempt` 等**本 attempt** 终局；--json 时先一行 code 文档、再一行 account 文档（NDJSON 两行，非单文档）｜hugging-face-account-runtime.test 224 行 + hugging-face-access.test（未执行）｜login 是全 CLI 唯一长等待命令；无 `--token` 登录方式（刻意）｜denied/expired/failed/superseded/restart 各有稳定 code（hugging_face_sign_in_*）退出 1；Ctrl+C/SIGTERM/SIGHUP→取消 attempt（cancelHuggingFaceSignIn）退出 **130**｜源码支持

**A20 `update [action] [version]`**｜CLI｜**已实现**｜`commands/update.ts`（choices 校验，默认 check）、`update-runtime.ts:107 updateCommand`、`server/application.ts:updateApplication`、`server/update-maintenance.ts`｜有 owner（桌面/serve）→`updateDesktopApplication` 控制面；无 owner→本进程 `runLocalUpdateMaintenance` 本地维护；check 轮询 status 至多 2 分钟等结果；install [version] 装并 pin、pin/unpin 冻结/恢复（版本本地 isValidVersion 校验，非 install/pin 带 version 报错）｜update-runtime.test 172 行（未执行）｜无 `--json`；docs/cli.md 命令表 synopsis 漏 pin/unpin 与 models context（正文有述，文档小缺口）；容器内只提示拉镜像不自装｜check/transfer 失败态→UpdateCommandFailed 退出 1（不只打状态装成功）；下载中 install 只报进度指引 status｜源码支持

**A21 `docs [topic-id]`**｜CLI｜**已实现**｜`commands/docs.ts`、`agent-docs/topics.ts`（7 主题 markdown 以 text import 打包：headless/cli/recommendations/custom-models/speculative-methods/custom-endpoints/remote-access）｜纯本地：无参打主题目录表，有参打该主题 markdown 全文；不连服务｜docs.test 125 行（未执行）｜无 `--json`；主题是打包静态文档，与命令面同步靠人工（A20 漏项即例）；allowExcessArguments(false)｜未知主题→stderr 列可用主题退出 1｜源码支持

**A22 隐藏命令（10 条）**｜CLI｜**已实现**（内部接线）｜`index.ts:27-85`：`native-runtime-check`（sqlite+Bun 探针，`commands/native-runtime-check.ts`）、`_convert-server [--unit]`、`_verify-windows-installation`、`_install-application-update`（root/pkexec，allowUnknownOption 自校验 argv）、`_complete-application-update`、`_install-mac-application-update`、`_install-mac-application`、`_install-cli`、`_set-update-pin/_clear-update-pin`、`_complete-windows-application-update`（实为 11 条含 native-runtime-check）｜各懒加载 `startup/*.ts`→daemon-management/release 包执行安装/转换/pin 落盘｜pkexec-admission.test/update-handoff-channel.test（未执行）｜hidden 不进 help；`_install-application-update` helpOption(false)；无 stub——每条都有真实 runtime 入口（grep TODO/FIXME/stub 在 cli/src 非测试代码零命中）｜失败统一 stderr message + exitCode 1（linux 安装按 reason 映射退出码，linuxPackageUpdateExitCode）｜源码支持

### 5. 横切面

**A23 调用链与服务依赖**｜CLI｜**已实现**｜`server/acn-connection.ts:existingAcnConnection`、`commands/inference-client.ts:13 CliModelsConnection`、`server/application.ts`（makeDesktopApplicationHost）｜models/hardware/devices/hf/status(active model) = desktopApplication.observe 先确认 owner 可观察 → `MagnitudeClient.layer({origin: desktopServiceOrigin, autoStart:false})` + FetchHttpClient + makeFirstPartyConnection → HTTP RPC 到本机 ACN；**CLI 从不直连 ICN（magnitude-inference）或 Engine，也不拉起服务**（entrypoint.test 断言无服务时不建 profile、stderr 固定文案、退出 1）；serve/update/app/status 观察面走 daemon-management owner 控制面（非 HTTP 推理面）；connections 进程内直写（A18）｜entrypoint.test/no-prompt.test 覆盖无服务路径（未执行）｜origin 由 profile 决定（默认 10100，隔离 profile 异端口），CLI 无 --host 覆盖、不能连远程服务（远程靠 SSH 转发，docs remote-access）；first-party 连接的鉴权细节在 client-common（本分片未深挖，待核实 token 形态）｜无服务→NoServiceRunning 固定文案「Run `magnitude serve`…」退出 1，--json 时 code=no_service_running｜源码支持

**A24 JSON 输出**｜CLI｜**部分实现**｜`commands/output.ts:commandEffect/jsonDocument/asJson/renderCommandError`、`commands/json-schemas.ts`（195 行剥离内部 ID 的镜像 schema）｜hardware/devices/models 全族/hf 三命令支持 `--json`：成功打**单个** pretty JSON 文档（2 空格缩进，Schema encode 投影，剥 assessment/environment/device 内部 ID 与托管路径）；错误打 stderr 单文档 `{"error":{message,code}}`，code 取产品 code 或 _tag 转 snake_case；hf login 例外为两行 NDJSON（A19）｜output.test 124 行 + inference.test JSON 断言（未执行）｜**status/connections/update/app open/serve/docs 无 --json**，脚本化只能解析人类文本（status 尤其，字段对齐空格）；JSON schema 无版本号字段，演进兼容性无承诺面（待核实）；optional 字段省略而非 null（devices vramBytes/interconnect 例外为 null）｜JSON encode 失败走同一错误通道退出 1（message 为 ParseError 文案，可读性待核实）｜源码支持

**A25 人类输出格式**｜CLI｜**已实现**｜`output.ts:renderTable/renderFields`（string-width 计算，超终端宽降级为标签-值块）、各 runtime render*｜stdout 只打产品信息、表格无边框、ID 原样打印可复制进下一命令、长任务打下一步命令提示；serve 通知走 stderr；**全程无 ANSI 颜色**（grep color/NO_COLOR 零命中，entrypoint.test 断言 help 无转义）｜output.test/model-format.test/status.test（未执行）｜无 --color/--no-color、无分页器、无进度条；表格宽度按 TTY columns，非 TTY 不限宽（管道输出不折行，利于脚本）｜EPIPE（`| head`）被 ignoreClosedOutput 吞掉安静退出 0（startup/closed-output.ts，entrypoint.test 断言）｜源码支持

**A26 退出码**｜CLI｜**部分实现**｜`output.ts:77`（失败 exitCode=1）、`hugging-face-account-runtime.ts:157`（130）、`serve-runtime.ts:100,151`（75/1）、`index.ts:17`（pkexec 拒绝 1）、startup/*（1，linux 安装按 reason 映射）｜成功 0；命令失败统一 1；hf login 中断 130；serve 被吸收 Win 75；Commander 解析错误非零（其默认 1，未实测）｜entrypoint.test/no-prompt.test 断言 0/1（未执行）｜**无细分退出码表**（用法错误/服务缺席/业务拒绝同为 1，脚本只能靠 stderr JSON code 区分，且仅 --json 命令有 code）；status 服务缺席退出 0（A04）与 models 无服务退出 1 口径不同（设计如此，脚本需知）｜未捕获异常路径：commandEffect catchAllCause 兜底转 1；但 action 层若在 Effect 外抛（如懒加载 import 失败）靠 Bun 默认非零+堆栈（待核实）｜源码支持

**A27 错误处理**｜CLI｜**已实现**｜`output.ts:messageOf/errorCode/renderCommandError/commandEffect`（catchAllCause→stderr+exitCode 1）｜产品错误本地文案化：ModelVersionNotRunnable/DrafterNotUsable/HuggingFaceAccessRequired 有专用文案（与桌面共用 client-common）；其余取 error.message/reason；拒绝类错误常附可复制的修复命令（pull --force/--context、devices list、hf login）｜model-failure.test/output.test（未执行）｜无 --verbose/堆栈开关，排障信息只有一行 message（+JSON code）；服务侧 detail 只在 show --json 的结构化 reason 里（docs/cli.md 述）｜错误永不打 stdout；--json 错误仍单文档（A24）｜源码支持

**A28 交互式 vs 脚本化**｜CLI｜**已实现**（刻意全非交互）｜全 cli/src grep `process.stdin|readline|prompt(|confirm(` 非测试零命中；`commands/no-prompt.test.ts` 以源码扫描+stdin 敞开跑 26 命令×(文本/--json) 双模式断言不挂起｜无确认、无选择菜单、无 REPL/TUI；需要选择处取应用默认并打印所选（docs/cli.md 明示）；rm/remove/logout 不确认直接执行｜no-prompt.test/entrypoint.test（未执行）｜脚本友好但破坏性命令无护栏（靠服务端语义：rm 外部模型只隐藏、folders remove 不动文件）；hf login 长等待是唯一阻塞交互（等外部设备输入码）｜stdin 关闭/敞开均不影响；信号处理见 A03/A19｜源码支持

**A29 help / 补全 / man**｜CLI｜**部分实现**｜Commander 自动 help（每命令 description+参数说明齐全，A01）；`docs` 内置 7 主题（A21）｜grep completion/zsh/fish/man 在 cli 与 packaging 零命中（headless.md 里 shell 片段是 PATH 设置非补全）；无 `magnitude completion` 命令、无 man page 生成/安装、无 --help 的 JSON/机器形态｜entrypoint.test help 断言（未执行）｜补全/man **未发现**；help 文案质量高但命令组裸跑行为待核实（A01）｜—｜源码支持（grep 证据）

**A30 配置与凭据处理**｜CLI｜**部分实现**｜CLI 侧几乎不持配置：grep `process.env.*` 非测试仅 MAGNITUDE_DESKTOP_STATE_DIR（状态目录覆盖）、DISPLAY/WAYLAND_DISPLAY、SSH_*、INVOCATION_ID/SYSTEMD_EXEC_PID；测试用 MAGNITUDE_DEV_DATA_DIR/MAGNITUDE_DEV_PORT（dev profile，daemon-management 解析）｜配置真源是数据目录 `config.json`（network.apiKey、pinnedVersion、autoDownloadUpdates、custom endpoints 等），由 ACN/serve 读写；CLI 只经 RPC 改模型/设备/folders/hf 登录态，经 update pin 改 pinnedVersion；serve/status 只**展示** apiKey 位置且打码（server-reach.ts:45-49 `Bearer <redacted>`）；HF 凭据归服务（A19），CLI 不接触 token；无 `config get/set` 命令（改配置靠手编 config.json + docs 主题）｜docs.test 断言主题含 autoDownloadUpdates（未执行）｜无 --config/--profile flag（隔离靠环境变量，未在 help 暴露）；CLI 连本机 ACN 的 first-party 鉴权形态待核实（A23）｜config.json 写坏的报错面在服务侧，CLI 只透传 message｜源码支持

**A31 参数校验与模型引用解析**｜CLI｜**已实现**｜`commands/model-references.ts`（209 行：canonical hf:/local: ID、legacy `<base>:<variant>` alias、Explore slug、HF URL/owner/repo[:QUANT][@revision]、drafter/context 解析）、各 runtime 本地校验（limit/country/part/location/harness/version）｜原则：语法校验在连服务前本地完成（withResolvedModelId 注释明示），语义解析（alias→canonical、slug→chosen quant）经 catalog/recommendations RPC｜model-references.test 184 行（未执行）｜引用形态多但错误文案统一给期望格式；devices set 编号非稳定（A06）｜非法引用本地退出 1 不发请求（no-prompt/entrypoint 间接覆盖）｜源码支持

**A32 长任务观察模型**｜CLI｜**部分实现**｜pull/load/cancel/update download 均为「启动即返回+打印观察命令」（A11/A13/A20）；观察靠 show/list/hardware/status 轮询重跑｜无 `--wait`、无 `watch`/tail、无进度流式输出（inspection 流式 RPC 也等齐，A10）；update check 是唯一等到终局的（2 分钟轮询，A20）、hf login 等 attempt（A19）｜model-commands.test 断言 outcome 文案（未执行）｜脚本要等下载/加载完成只能自己轮询 show --json 解析状态（状态字段齐全，可行但无官方等待原语）；assessment 未测完时 recommend/list 明示可能变化｜后台任务失败不在启动命令的退出码里体现（pull 成功启动≠下载成功）｜源码支持

**A33 chat/run/推理命令**｜CLI｜**未发现**（刻意缺席）｜命令面枚举无 chat/run/generate/serve-model 之外推理入口；entrypoint.test 明示拒绝已移除的 `--prompt/--resume/--system-override/--atif` 与 `setup/service` 旧命令｜推理只能经 HTTP API（OpenAI/Anthropic 兼容端点）或桌面/Web/harness；CLI 定位是管理面（docs/cli.md「Use Desktop or magnitude serve to run inference」）｜entrypoint.test（未执行）｜终端里无法一句话试模型；与 ollama run 类体验不同，属产品取舍非 stub（无 TODO 占位）｜误用旧 flag→Commander unknown option 非零退出｜源码支持

**A34 Rust `magnitude-inference` 二进制 CLI**｜CLI｜**已实现**（内部服务面）｜`inference/service/server/src/main.rs:35-95`（clap）：`serve --bind/--instance-id/--exit-on-stdin-eof/--auth-token(env MAGNITUDE_ICN_AUTH_TOKEN, hide_env_values)/--model-store(alias models-dir)/--cache-root/--local-models-config/--devices-config/--installation` + 隐藏 eval flag（weight-cap/context-tokens/plain）；`doctor`；`version [--json]`；隐藏 `inference-worker --threads`｜由 ACN/daemon 拉起（owner capability token 经 env 优先），非用户面；auth token 可走 argv（注释自警 prefer env，argv 在 ps 可见）｜main.rs 内 parse/version_json 单测（本轮未跑，承 M1-03 server 测试未执行口径）｜clap 自带 --help/--version；无补全/man 同 A29｜anyhow Result 冒泡，错误退出非零（clap 解析错误 2，clap 默认）｜源码支持

**A35 dev/工具 CLI**｜CLI｜**部分实现**（非产品面）｜`inference/engine/cli`（magnitude-engine：手写 USAGE 解析，单模型 in-process serve /health /v1/models /v1/count，benchmark adapter 用）；`inference/seismic/cli`（seismic check/entries，手写解析，退出码 0/1/2）；`inference/service/catalog-tool`（clap：update-lock/intelligence/build-bundle 等目录构建，承 M1-06）｜均不进产品安装包命令面（待核实打包清单）；engine cli 与产品 CLI 无调用关系｜各自测试未本轮执行｜手写解析的两个无 --json/补全；catalog-tool 需网络拉上游（intelligence 拉 ECI csv）｜seismic 未知命令/选项→usage+退出 2｜源码支持

**A36 懒加载与启动边界**｜CLI｜**已实现**｜注册文件只 import Commander 类型，runtime 经单点动态 `import()`（inference/connections/hf/status/serve/update/application/docs 例外 docs 本地直连）；`lazy-runtime-boundaries.test.ts` 源码扫描强制此边界｜help/version/docs 不加载重 runtime（Effect/SDK/daemon）；命令执行才拉对应 runtime｜lazy-runtime-boundaries.test（未执行）｜启动延迟无实测数字（本机跑不起来，见测试证据）；docs 主题 markdown 打包进二进制体积待核实｜runtime import 失败无本地兜底文案（A26 待核实项）｜源码支持

**A37 安全边界（pkexec/EPIPE/root）**｜CLI｜**已实现**｜`startup/pkexec-admission.ts`（pkexec 下只准 `_install-application-update`，其余 argv 一律 stderr+退出 1，index.ts:15 在解析前拦截）；`startup/closed-output.ts` EPIPE 吞没；root 安装命令自校验 raw argv（index.ts:53 注释）｜pkexec-admission.test（未执行）｜普通命令以 root 直跑（非 pkexec）无拦截（靠 profile/owner 语义，待核实）；serve 以 service 账号运行的 owner 解析在 daemon-management（A03）｜pkexec 误用→固定文案退出 1｜源码支持

**A38 测试面**｜CLI｜**部分实现**（覆盖广、本轮零执行）｜cli 内 29 个测试文件、约 302 处 it/test（grep 估算，含 it.each 展开前）：commands 19（inference 1586 行、model-commands 640、entrypoint/no-prompt 真子进程跑入口、output/docs/status/update/connections/hf 各族）、server 8、startup 2｜测试设计强项：真子进程断言退出码/stdout/stderr 精确文案、无服务不建 profile、stdin 敞开不挂、源码扫描禁 prompt 与懒加载边界｜**全部未执行**：无 node_modules 且缺生成模块（rpc-version），`bun run cli/src/index.ts --help` 实测启动失败；CI 是否跑 cli 测试本分片未核（待核实，承 M1-07「CI 只覆盖 seismic-cuda/runtime」口径大概率不跑）｜测试存在≠通过；子进程类测试依赖 bun 与生成代码，干净克隆需先 bootstrap｜源码支持

## 测试证据

- **已执行**：`bun run cli/src/index.ts --help` → 启动失败 `Cannot find module './rpc-version'`（packages/acn-protocol 生成代码缺失 + 无 node_modules），退出码被管道吞没未取。证明干净克隆不能直接跑 CLI，需 bootstrap/装依赖+生成协议代码。
- **未执行（全部 TS）**：cli 29 个测试文件约 302 例、Rust main.rs parse 单测——原因同上（未装依赖，不擅自 install 改克隆状态）。所有「已实现」均为源码接线核实（注册→runtime→RPC/本地调用链完整、无 stub），非端到端实测；真机端到端（serve 起服务后跑 models 全族）待 3090Ti/装好依赖后验。
- grep 证据：TODO/FIXME/stub 非测试零命中；补全/man 零命中；stdin/prompt/confirm 非测试零命中；`.alias(` 零命中；color/NO_COLOR 零命中。

## 缺口清单

1. **JSON 面不全**（A24）：status/connections/update/app/docs 无 --json，脚本化解析人类文本；JSON 无 schema 版本。
2. **无补全、无 man**（A29）；命令组裸跑行为未实测（A01）。
3. **退出码无细分**（A26）：全 1（+130/75），区分靠 stderr 文案/JSON code；status 缺席 0 与 models 缺席 1 口径不一。
4. **无等待/进度原语**（A32）：pull/load 启动即返回，无 --wait/watch/进度流，脚本自轮询；后台失败不进退出码。
5. **无 chat/run**（A33，刻意）：终端不能直接试推理。
6. **配置面缺位**（A30）：无 config 命令、无 --host/--port/--profile，改配置手编 config.json；不能连远程服务。
7. **serve 零 flag**（A03）：端口/目录/bind 不可命令行调（entrypoint.test 明示拒绝）。
8. **文档小缺口**（A20）：docs/cli.md 命令表漏 `models context` 与 update pin/unpin synopsis。
9. **干净克隆跑不起来**（A38）：需 bootstrap 生成 rpc-version 等，CLI 测试 CI 覆盖待核实。
10. 与 M1-05 修正：connections 是 CLI 进程内直写 home，非 acn RPC（A18）；M1-05 B25「需服务已运行」仅 connect/sync 成立，list/remove 不需要。
# M1-08 分片 B：Web（只读审计分片记录）

- 源码基线：`1ca0ab58d`（分支 `fix/p3-reactor-teardown-lifecycle`；本地另有 docs 提交 `abc6c010b` 仅审计文档，未计入源码证据）
- 范围：`web/`（React 19 + Vite，src 约 17.3k 行含测试）全部页面/功能面，及其接线链 `web → packages/client-common（operations/hooks）→ packages/sdk（ACN RPC 客户端）→ POST /rpc（ACN）→ packages/acn → packages/icn-protocol 生成客户端 → ICN Service（Rust）`；一键 Connect、鉴权/token、错误与空状态、构建与部署。桌面 Electron 壳本身归其他分片，仅记 Web 与其分界。
- 口径：文档≠实现，测试存在≠通过；界面存在≠功能接线≠端到端可用；未实测标未执行及原因；不确定标待核实。字段顺序沿 M1-07：编号｜名称｜领域｜状态｜源码位置｜调用链｜测试｜约束｜失败行为｜证据 SHA｜可信度。
- 关键架构事实：**Web 不直连 ICN 的 `/api/v1/*`**。浏览器只同源访问 ACN 的 `/rpc`、`/auth/*`、`/health`、`/inference/*`（vite 代理表 `web/vite.config.ts`、CSP `connect-src 'self'` 佐证）；管理面全部经 ACN RPC 转发，ICN endpoint 对账在 ACN→ICN 一段完成（B28/B29）。

## 摘要计数

38 条：已实现 27、部分实现 7、未发现 2、待核实 2。

一句话：Web 是真产品面而非壳——5 页全接线、无 mock 数据进生产、错误/空/骨架成体系；缺口在「浏览器≠桌面」的能力落差（一键 Connect、远程 app 仅容器）、少数已定义未用操作、静态硬件规格文案冒充实测的风险、以及本轮零实测（无 node_modules，312 个测试一个没跑）。

## 页面/路由枚举（实查）

`ApplicationPage = models | chat | connections | usage | settings`（`packages/client-common/src/application/contracts.ts:5`）。主区三页：`/`=chat（默认）、`/models`、`/connections`；`usage`/`settings` 不是独立页，是叠在主区上的 Settings 模态（`web/src/app.tsx:716`，settingsTabFor 把 usage 映射到 Usage tab，其余进 General）。Settings 内 6 tab：General/Chat/Storage/Network/Usage/About（app.tsx:601-608）+ Model locations 子视图。Models 页内双 tab：Your models / Explore。另有全屏态：Onboarding、SignIn（远程）、BootShell 骨架、服务 Failed/Unreachable/Reconnecting 整页通知。浏览器用 location 路由（reload/back/forward 可用，未知路径 replace 回 `/`，`client-common/src/application/router.ts` ApplicationRouterLocation）；桌面用 memory 路由。无深链到具体 chat/model（chat 选择是内存 atom，URL 不带 id）。

## 逐项记录

### 1. 框架与导航

**B01 页面枚举与路由**｜Web/导航｜已实现｜`contracts.ts:5 ApplicationPage`、`router.ts:pagePath/pageFromPath/ApplicationRouterLocation/ApplicationRouterMemory`、`web/src/app.tsx:688 App`（main 三页分发 + SettingsModal 叠加）、`app.tsx:601 settingsTabs`｜侧栏 Navigation（Models/Connections/Chat + 最近 chats + Docs 外链 + Settings 按钮）→ session.navigate → router atom（浏览器同步 pushState）→ App 按 main 渲染；窄屏切 NarrowBar+抽屉，页面不卸载保状态（AppShell）｜`client-common/src/application/router.test.ts`、`web/src/app-shell.test.tsx` 存在，未执行（无 node_modules，见 B36）｜usage/settings 无独立 URL 语义之外的深链；具体 chat/model 不进 URL，刷新回默认 chat 页；未知路径静默回 `/` 不报错｜路由目标不存在→回 chat；Settings 打开时主区保留在其后｜1ca0ab58d｜高

**B02 启动序列与 Onboarding 门**｜Web/启动｜已实现｜`web/src/run.tsx:renderApplication`（appearance→BootShell→远程 sign-in 检查→makeFirstPartyConnection→SessionGate）、`web/src/entry/browser.tsx`（origin=location.origin、canSignIn、OnConnect 重连）、`app.tsx:695-707` onboarding 判定（服务端 onboardingPending 与 localStorage 记录 `components/models/onboarding-record.ts` 双源）、`components/models/onboarding-screen.tsx`｜boot 任一步失败→ErrorNotice 整页（run.tsx catch）；未完成 onboarding→OnboardingScreen 覆盖，选推荐模型下载后落 Your models 看进度；CompleteOnboarding RPC 落服务端状态｜`components/models/onboarding.test.tsx` 存在，未执行｜onboarding 完成态双写（服务端 + 本浏览器 localStorage），换浏览器靠服务端值；localStorage 不可用时 onboardingCompletedHere 返回 false（靠服务端纠正）｜appearance 读失败→system 主题 + Settings 内提示，不阻断｜1ca0ab58d｜高

**B03 服务状态观察与重连**｜Web/连接｜已实现｜`web/src/service-view.tsx:useServiceObservation/browserReachability`、`app.tsx:CannotReachMagnitude/ReconnectingToMagnitude/MagnitudeCouldNotStart`｜桌面：owner 快照给 Ready/Starting/Failed/CleanupFailed + 可 Retry；浏览器：connection.changes 断开→Reconnecting，2s 间隔重试 30s→Unreachable 后退避至 1min，online/focus/visibility 唤醒立即重试，每次先查是否需重新 sign-in（useSignInRecheck）｜无专用 service-view 测试文件（app-shell/restart-notice 测试相邻），未执行｜浏览器不能重启服务（canRetry=false），只能等；Failed 原因只展示首行（截 240 字），全文在 Settings→General｜服务不可达时各页不发请求、整页通知替代，避免逐组件报错｜1ca0ab58d｜高

### 2. 模型管理

**B04 Your models 列表与空状态**｜Web/模型｜已实现｜`app.tsx:ModelsPage`（ownedCount 决定初始 tab、MachineStrip）、`components/models/models-screen.tsx`、`your-models.tsx`（Find 过滤、Hidden 过滤+Unhide）、`expanding-model.tsx`｜useLocalModels（client-common LocalModels 服务，GetCatalog/GetSlots/GetLocalEnvironment 聚合 + Changes 订阅失效）→ 列表含已装/外部/下载中；0 模型默认落 Explore；下载开始不抢 tab（initialDefault 锁定）｜`owned-models.test.tsx`、`explore-view.test.tsx` 等存在，未执行｜列表数据为 ACN 投影（catalog+slots+local 合成），非 ICN 单 endpoint 直读；staleTime Infinity 靠 Changes 推送失效，推送断了靠重连（B03）｜models 查询失败→ErrorNotice「Couldn't check available models」；服务未 Ready→骨架/整页通知，不显空列表冒充无模型｜1ca0ab58d｜高

**B05 Explore：推荐与 Hugging Face 搜索**｜Web/模型｜已实现｜`components/models/explore.tsx`（SearchHuggingFaceModels:620、CheckHuggingFaceRepository:691/729、AddHuggingFaceModel:454）、`explore-view.tsx`、`recommended-for-your-machine.tsx`、`recommendations.ts:97 GetRecommendations`、`PopularModelsPreloader`｜搜索/粘贴 repo 链接→ACN RPC→ICN `POST /api/v1/sources/hugging-face/search|check|resolve`（M1-03 路由 #30-32，真实存在）；推荐按本机 servingMemory 评估（GetRecommendations→ICN explore+assessments，#7/#18）｜`explore.test.ts`、`recommendations.test.ts`、`recommended-for-your-machine.test.tsx` 存在，未执行｜搜索结果依赖 HF 在线与凭据（B20）；「Coming soon」家族行是占位不可点（B31）；推荐是静态 fit 评估非实测速度（承 M1-06）｜搜索失败/仓库不可用有 candidate-errors 文案面（`components/candidate-errors.ts`）；无结果显空态不报错｜1ca0ab58d｜高

**B06 候选检查：量化/context/drafter 选择**｜Web/模型｜部分实现｜`explore.tsx:186/271 InspectModelCandidate`、`components/models/quant-list`（quant-list.test.tsx）、`context-picker.tsx:110 ListContextRungs`、`drafter-picker.tsx:43 ListDrafterCandidates`、`candidate-errors.ts`｜选 repo→InspectModelCandidate（ACN→ICN `POST /api/v1/candidates/inspect` #14）出量化梯队→context rungs（#17）/drafter 候选（#16）→AddHuggingFaceModel/SetModelContext/SetModelDrafter 落配置｜`context-picker.test.tsx`、`gpu-picker.test.tsx` 存在，未执行｜**流式检查未接线**：StreamModelCandidateInspection 操作已定义（client-common operations/models.ts:183）且 ACN 有 handler（acn boundary/acn.ts:203→ICN `POST /candidates/inspect/stream` #15），但 Web 无任何调用方，检查走非流式 query，长检查只能等/骨架；drafter 手输 repo/文件路径靠后端校验｜检查失败按 candidate-errors 分类展示（含 HF 仓库外链）；context/drafter 不可选时禁用并给原因｜1ca0ab58d｜高

**B07 下载/同步/取消/失败确认/删除/隐藏**｜Web/模型｜已实现｜client-common operations/models.ts：SyncLocalModel/DownloadModelPart/CancelLocalModelSync/AcknowledgeLocalModelSyncFailure/RemoveLocalModel/HideModel/UnhideModel（均有 Web 调用方，grep 实查）；`components/model-error.tsx`、`failure-details.tsx`｜mutation（按 modelId scope 串行）→ACN→ICN downloads（#20-23）/local-models files DELETE（#12）/configuration（#8-9）；完成后 synchronizeCatalog refetch；下载进度经 Changes 推送刷新列表｜`model-error.test.tsx`、client-common operations.test.ts 存在，未执行｜删除只删受管文件（承 M1-06 外部文件永不删，Web 侧无绕过）；隐藏是 ACN 侧投影状态非 ICN 概念｜失败需用户 Acknowledge 才清（与 ICN acknowledge-failure 对应）；错误详情可展开 failure-details｜1ca0ab58d｜高

**B08 加载/停止/槽位/收藏/load-plan 预览**｜Web/模型｜已实现｜operations：LoadLocalModel/StopActiveLocalModel/LoadSlot/StopSlot/AssignSlot/ClearSlot/SetFavorite/PreviewSlotLoad（Web/hooks 均有调用方）；`hooks/use-local-inference-state.ts:usePreviewModelLoad`、`components/memory-breakdown.tsx`、`serving` 状态行（settings-status.tsx）｜加载→ACN model-commands→ICN `POST /api/v1/instances`（#26 ensure）/stop（#29）；预览→`POST /api/v1/models/{id}/load-plan`（#24，acn model-commands.ts:192 实查）出内存分解（memory-breakdown 展示）；slot primary/secondary 两槽位是 ACN 概念，ICN 仍单例驻留（承 M1-07 B13）｜`memory-breakdown.test.tsx`、model-slots service.test.ts 存在，未执行｜StopLocalModel 操作已定义但 Web 无调用方（用 StopActiveLocalModel/StopSlot 替代，死操作，见 B29）；预览是 advisory，加载时仍可能 memory_shortage｜加载失败（DoesNotFit/短缺）以 model-error 展示 required/available 类信息；停止无确认弹窗（即时）｜1ca0ab58d｜高

**B09 模型位置/文件夹管理**｜Web/模型｜已实现｜`components/model-locations.tsx`（ListModelLocations/AddModelFolder/RemoveModelFolder/SetModelLocationEnabled 全接线）、`folder-picker.tsx:82 BrowseDirectories`、app.tsx Model folders 模态 + Settings→Storage 入口｜文件夹增删/启停→ACN→ICN local-models configuration（#8-9）+ refresh（#11）；目录浏览走 ACN BrowseDirectories（服务端文件系统，非浏览器 File API），桌面有原生 choosePath 时优先原生对话框｜`model-locations.test.tsx` 存在，未执行｜远程浏览器也能浏览服务端目录（权限随 sign-in，B25）；路径校验在 ACN/ICN 侧｜位置不可用/无权限以 ErrorNotice 展示，ErrorBoundary 兜底模态崩溃｜1ca0ab58d｜高

### 3. 聊天

**B10 Chat 列表/新建/重命名/删除**｜Web/聊天｜已实现｜`components/chat/sidebar-list.tsx`（ListChats/RenameChat/RemoveChat）、`chat/chat-title.tsx`、operations/chat.ts（List/Watch/Start/Send/Retry/Stop/Rename/Remove 全定义且 Web 全用）｜列表/会话存 ACN（chat RPC），WatchChat streamQuery 增量 applyChatUpdate；选中 chat 是内存 atom 不进 URL（B01）｜`sidebar-list.test.tsx`、`rename.test.ts` 存在，未执行｜chat 历史在 ACN 侧持久化（非浏览器 localStorage，换浏览器可见，承 M1-05 跨会话记忆为零指的是 Agent 语义记忆，chat 记录本身有）；无搜索/导出/分支 UI（未发现）｜chat 被删（removed 态/ChatNotFound）显已移除态不崩；列表加载骨架（chat/skeletons.tsx）｜1ca0ab58d｜高

**B11 Chat 发送/流式/停止/重试**｜Web/聊天｜已实现｜`components/chat.tsx:ChatView`（Start/Send/Retry/Stop、submitBlocked 统一规则、paste 长度上限 MESSAGE_CHARS、草稿 chatDraft 按 chat 保存）、`chat/activity.tsx`（请求状态/思考活动）、`chat/composer-alert.tsx`｜发送→ACN chat 服务→ICN `POST /v1/chat/completions`（#36，acn 侧 createChatCompletion 有调用方实查）流式回 WatchChat 增量渲染；停止→StopChatResponse；失败→Retry（chatRetry）或新开 chat 承接超 context 的消息｜`chat.test.tsx`（385 行）、`composer-alert.test.tsx`、`submit-blocked.test.ts`、`paste.test.ts`、`chat-loading.test.tsx` 存在，未执行｜纯文本输入：无附件/图片上传（grep attach/upload 零命中）；粘贴超长截断提示；服务未 Ready 时整页骨架/通知不可发｜发送失败 composer-alert 给原因（模型未加载/服务不可用等分类）；生成中可停；草稿不丢｜1ca0ab58d｜高

**B12 Chat 模型选择与采样设置/默认值**｜Web/聊天｜已实现｜`chat/model-picker.tsx`、`chat/served-models.ts:50 ListServableModels`、`chat/model-settings.tsx`（List/Save/ClearChatModelDefaults）、`chat/settings.tsx`（temperature/topP/topK/minP/repetition/presence/frequency penalty/seed/stop sequences，ChangedDot 标偏离标准值）｜可选模型=ListServableModels（ACN→ICN `GET /v1/models` #34 + 本地投影）；每模型默认值存 ACN，Settings→Chat 编辑；单 chat 只选模型+思考等级，采样走默认值｜`model-picker.test.tsx`、`settings.test.tsx` 存在，未执行｜servable 只列 Ready 且 fit 的模型（承 M1-03 #33），未下载/不 fit 的模型在 picker 不可见也无解释入口（去 Models 页）；temperature 未设用服务默认（settings.tsx:87 注释）｜无可用模型时 picker 空态+引导去 Models；设置非法（Schema 校验）阻止发送（chat.tsx settingsValid）｜1ca0ab58d｜高

**B13 Markdown/代码渲染与复制**｜Web/聊天｜已实现｜`chat/response.tsx`、`chat/code-block.tsx`、`code-highlight.tsx`（highlight.js/lowlight）、`chat/markdown.test.tsx`、react-markdown+remark-gfm（web/package.json）、`lib/clipboard.ts`、`components/copy-command.tsx`｜流式增量渲染 markdown/表格/代码高亮；复制按钮走 clipboard API 失败有提示（harness-setup 同款）｜`markdown.test.tsx` 存在，未执行｜CSP `img-src 'self' data: https:` 允许外链图片（模型输出的远程图片会加载，隐私面见 B34）；无 KaTeX/图表渲染（未发现）｜渲染异常由 ErrorBoundary 兜底整段，不白屏｜1ca0ab58d｜中

### 4. Connections（一键 Connect）

**B14 桌面一键 Connect/Disconnect/Repair**｜Web/连接｜已实现（仅桌面窗口）｜`app.tsx:DesktopHarnessConnections`（WatchHarnessConnections/ConnectHarness/DisconnectHarness，installSkill:true）、`components/harness-connections.tsx`（Installed/Not installed 分组、Connected/Repair/Refresh/Disconnect、配置后给启动命令+模型选择+configurationFiles 清单）｜点击→ACN RPC→packages/harness-connections service（真写各 harness 配置文件、transaction/lock/inspection，M1-05 已审 8 连接器真接线）→watch 重检回显状态；8 个 harness：pi/opencode/hermes/openclaw/codex/claude-code/oh-my-pi/cline（harness-setup.tsx harnessNames）｜`harness-connections.test.tsx`、`harness-command.test.ts`、harness-connections service.test.ts 存在，未执行｜**浏览器无此能力**（app.tsx:186 注释：浏览器不知 viewer 的 agent 在哪，桌面同机才就地配置）；canConnect 需服务 Ready 且至少一可连接模型（不需已加载）；SyncHarnessConnections 操作已定义 Web 无调用方（watch 自动重检替代）｜连接失败 ErrorNotice「Some changes may not have completed」+ 提示查配置；状态 Unavailable 单独文案；needsAttention（managed 但 Disconnected）显 Repair connection｜1ca0ab58d｜高

**B15 浏览器 Connect：setup prompt 复制**｜Web/连接｜已实现（非一键，设计如此）｜`components/harness-setup.tsx:HarnessSetupList/SetupCard`（DescribeHarnessSetup RPC 生成 prompt、Show/Copy、剪贴板失败提示）、acn harness-connections setup.ts:219 describeHarnessSetup｜浏览器逐 harness 生成「粘贴给本机 agent 执行」的 setup prompt（含 origin/remote/platform/模型，远程时含 key 说明）；无模型时按钮禁用占位卡｜setup.test.ts（harness-connections）存在，未执行；Web 侧无 harness-setup 专用测试｜执行靠用户把 prompt 粘给 agent，Web 无法验证是否真配好、无状态回检（与 B14 的 inspection 闭环形成落差）；prompt 含 origin 与模型 id，远程场景涉及 key 传递方式待核实细节（未深挖 prompt 全文）｜生成失败 ErrorNotice；复制失败单独提示；prompt 可展开人工核对｜1ca0ab58d｜高

**B16 Other apps：OpenAI/Anthropic API 入口展示**｜Web/连接｜已实现｜`components/other-apps.tsx`（base URL `{origin}/inference/v1`、Anthropic `/inference/anthropic`、example-request.ts curl/PowerShell 示例、远程时 key 占位符）、app.tsx Connections 组装（apiOrigin 桌面 loopback/浏览器同源）｜展示的 endpoint 真实存在：ACN inference-gateway 把 `/inference/v1/*` 转 ICN `/v1/*`（chat/completions #36、responses #37-38、models #34）、`/inference/anthropic/*` 转 `/anthropic/v1/*`（#39-40），gateway 实查有 /v1/models、/v1/responses、count_tokens 转发与 codex/hermes/claude-code 代理前缀｜`other-apps.test.tsx` 存在，未执行｜示例里模型缺省 `MODEL_ID` 占位需用户替换；「Any API key works」仅本机 loopback 成立，远程需 Network key（文案已区分）；docs 外链未验活（B35）｜无模型时示例仍可复制（占位符）；network 未开时引导去 Settings｜1ca0ab58d｜高

### 5. 硬件与设置

**B17 硬件展示（MachineCard/Strip/详情）**｜Web/硬件｜部分实现｜`app.tsx:ThisMachine`、`components/models/parts.tsx:MachineCard/MachineStrip`、`machine-summary.tsx`、`hardware-details.ts:51 hardwareDetails`、`hardware-photos.ts`、静态目录 `assets/hardware/facts.json`｜useLocalInferenceHardware→GetLocalEnvironment（ACN local-inference-hardware→ICN `GET /api/v1/hardware` #2）展示机型/内存/核数/GPU/显存/角色（In use/Available）/不可用原因；规格文案（带宽等）按名称匹配 facts.json 静态目录补齐，照片同理｜`hardware-details.test.ts`、`hardware-photos.test.ts`、`machine-summary.test.tsx` 存在，未执行｜**静态规格≠实测**：名称匹配不上则无规格行，匹配上展示的是厂商规格（含 source 字段但 UI 是否标注来源未核实）；无温度/功耗/利用率/时钟（数据源不存在，承 M1-07 A20-A24，Web 无此面）；current_free 无 resident 时为 None 的口径问题在 UI 的呈现未深挖｜hardware 查询失败→骨架/Models 页降级（MachineStrip 缺席不阻断列表）；gpuUnusedReason 透传展示｜1ca0ab58d｜高

**B18 GPU 设备选择（gpu-picker）**｜Web/硬件｜部分实现｜`components/models/gpu-picker.ts:30 SetGpuDevices`、app.tsx ThisMachine 注入 gpuPicker、operations/configuration.ts Get/SetGpuDevices｜选择→ACN server-settings→ICN `PUT /api/v1/hardware/devices`（#4，acn server-settings.ts:217 实查，先 GET #3 读当前再 PUT）；变更后 invalidate 环境/目录/推荐三查询｜`gpu-picker.test.tsx` 存在，未执行｜**GetGpuDevices 操作 Web 无调用方**：当前选择态从 GetLocalEnvironment 投影推导而非直读 #3，两源不一致时以投影为准（风险低但非直读）；多 GPU 选择粒度/生效时机（是否需重启/重载）UI 文案未核实｜设置失败的错误面在 picker 内（未深挖文案）；选择后推荐/目录自动刷新｜1ca0ab58d｜中

**B19 Settings General：主题/开机启动/服务状态**｜Web/设置｜已实现｜`app.tsx:ThemeRow/LaunchAtLoginRow`、`components/settings-status.tsx`、`stores/appearance-store.ts`、`entry/browser.tsx` appearance localStorage（`magnitude:appearance`）｜主题 system/light/dark：浏览器存 localStorage、桌面存 host；开机启动经 Application RPC（owner 不支持则整行隐藏，supports 门）；服务状态行展示 observation + 可停模型（useLocalModelMutations）｜`host-notices.test.tsx`、`restart-notice.test.tsx` 相邻存在，未执行｜开机启动/更新等 owner 能力在浏览器/容器构建按 supports 隐藏而非禁用（界面存在性随宿主变化）；主题保存失败保留旧值并提示｜读主题失败→system+提示；开机启动状态 Unavailable 显示 message 且开关禁用；RequiresApproval 给系统设置引导｜1ca0ab58d｜高

**B20 Hugging Face 账号登录**｜Web/设置｜已实现｜`components/hugging-face.tsx`（GetHuggingFaceAccount/StartHuggingFaceSignIn/StartHuggingFaceDeviceSignIn/Cancel/SignOut 全接线）、operations/hugging-face.ts｜登录流程在 ACN（hugging-face-account + credential-delivery→ICN `PUT /api/v1/sources/hugging-face/credential` #33，write-only 凭据承 M1-06）；Web 只发起/取消/登出并回显账号态，token 不进浏览器｜`hugging-face.test.tsx`（250 行）存在，未执行｜设备码登录供无浏览器环境；Explore 页也读账号态（explore.tsx:835）决定 gated 模型提示｜登录失败/取消有状态回显；登出后 gated 下载将失败并在 Explore 提示｜1ca0ab58d｜高

**B21 Storage：模型存储目录**｜Web/设置｜已实现｜`app.tsx:ModelStorageRow`（Get/SetModelStorage、FolderPicker/native choosePath、Use default、warning 态）、`components/models/model-storage-picker.tsx`（onboarding 复用）｜设置→ACN server-settings→ICN `PUT /api/v1/model-store`（#6，server-settings.ts:167 实查；GET #5 无 ACN 调用方，当前值由 ACN 自持状态回显）；切换可 live 生效或需重启（RestartRequiredBar 全局条），并给 move 命令（robocopy/mv 复制）迁旧模型｜无专用测试文件（model-locations.test.tsx 相邻），未执行｜已有模型不自动迁移，只给命令；保存目录不可用时回退默认并 warning；远程浏览器改服务端目录权限随 sign-in｜保存失败区分 ServerSettingsFailed 具体 message 与通用提示；重启待办跨页常驻底栏｜1ca0ab58d｜高

**B22 Network access 设置与 API key 管理**｜Web/设置｜已实现｜`app.tsx:NetworkAccessRows`（开关/Address 选择含 Tailscale 标注/Require API key/Regenerate/Reachable at base URL 复制）、operations/configuration.ts Get/SetNetworkAccess/RegenerateNetworkApiKey、remote-access.tsx DisconnectWarning 五类断连确认｜设置存 ACN（server-settings），生效多需重启（pending→RestartRequired）；容器模式 managed 只读展示（env 决定，MAGNITUDE_NETWORK_KEY/ALLOWED_HOSTS 文案）；API key 明文可复制展示（CopyCommand，见 B27）｜`remote-access.test.tsx` 存在，未执行｜改 bind/关 network/换 key 对远程浏览器是自断操作，远程时强制确认弹窗、本机直行；无 TLS 设置面（https 靠反代，cookie Secure 靠 x-forwarded-proto，B25）；地址列表来自服务端 interfaces｜保存失败保留旧设置提示；saved bind 无效 warning 并回退 All interfaces 展示；无网卡时明示 No network interfaces｜1ca0ab58d｜高

**B23 Usage 用量页**｜Web/可观测｜已实现｜`components/serving-usage.tsx`（Today/AllTime、按模型过滤、input/cached/output tokens、requests、tokens/s、TTFT）、`serving-usage-activity.tsx` 日活图、operations/models.ts GetServingUsage（5s 自动刷新）｜数据 ACN serving-usage（sqlite 聚合，承 M1-07 C17 修正：ICN 无聚合、ACN 有）；cache 未上报显「—」并注 not reported 请求数，不冒充 0｜`serving-usage.test.tsx`、`serving-usage-activity.test.tsx` 存在，未执行｜只有 token/请求/速度/TTFT，无错误率/队列/延迟分布（承 M1-07 最大缺口，Web 无 /metrics 面）；统计口径（哪些协议路径计入）归 ACN 分片，Web 只展示｜加载骨架同几何；失败 ErrorNotice 明示「不代表没有活动」；空数据显 0/— 区分｜1ca0ab58d｜高

**B24 About/更新/版本切换**｜Web/设置｜已实现（owner 门控）｜`app.tsx:AboutRow/VersionRow/AutomaticUpdatesRow`、`components/application-update.tsx`（WatchApplicationOwner + Check/Download/Discard/Install/Pin/AutoDownload/Refresh 全接线）、Connection.Health 取运行版本｜更新全流程经 Application RPC 到 owner（桌面/容器）；Docker 形态给 `docker pull` 命令；版本 pin/回退（Revert to previous）带确认；不支持 Updates 的构建整行隐藏｜`application-update.test.tsx` 存在，未执行｜浏览器本身不更新（更新的是服务端/桌面 app）；Health 版本来自 ACN /health 非 ICN（ICN health 硬编码 ready 问题不经此面，承 M1-07 A19）；可用版本列表离线时显 Offline 提示｜检查/下载/安装失败分阶段文案（verify/install/authorization/startup）；失败可 Retry/Discard；quitting 态禁用操作｜1ca0ab58d｜高

### 6. 鉴权与 token

**B25 远程浏览器 sign-in 与 session cookie**｜Web/鉴权｜已实现（仅容器形态）｜`web/src/remote-access.tsx:SignIn/signOut/useDisconnectWarning`、`run.tsx:77-86` 启动检查、`packages/sdk/src/remote-access.ts`（readRemoteAccess/signInRemotely/signOutRemotely）、`packages/acn/src/remote-access.ts`（installRemoteAccessRoutes、SESSION_COOKIE=magnitude_session）｜流程：启动 GET session 路径→SignInRequired 则整页输 Network key→POST 校验（timingSafeEqual）→发 32 字节随机 token，cookie HttpOnly+SameSite=Strict+Secure（https/x-forwarded-proto 时）+30 天 idle，服务端只存 token 的 SHA-256 digest（文件 0o600、绑 key digest，换 key 全失效）；失败节流 5 次免费后指数退避至 1min（429+Retry-After）；同源校验 Origin/Host（CrossOrigin 403）；登出清 cookie 并 reload；断连后自动复查是否需重登（B03）｜`remote-access.test.tsx`、acn remote-access.test.ts 存在，未执行｜**原生安装 allowRemoteApp=false**：远程浏览器连 app 都打不开（403 local-only 文案），网络只暴露 inference；即「浏览器远程用 Web」只在 Docker/容器成立，本机浏览器靠 loopback Local 身份免登录；key 本身即全权凭据，无用户/角色区分｜错 key 401 分 WrongKey/NoKey/NetworkAccessOff/CrossOrigin 四类文案；无 key 配置时 SignIn 页直接明示去设 env；节流显等待秒数｜1ca0ab58d｜高

**B26 本机免鉴权与 /rpc 暴露面**｜Web/鉴权｜部分实现｜`acn/src/server.ts:666/700/708`（非 local 且不 allowRemoteApp 时 app/rpc 拒绝）、`remote-access.ts:isLocalCaller`（loopback 判定，network 未开时无 remoteAddress 视为 local）、vite 代理 /rpc /health /inference /auth→127.0.0.1:11101（仅 dev）｜本机浏览器/桌面窗口对 /rpc 零凭据（loopback 即身份），与 ICN 默认无 token 全开放（M1-03 #8）叠加：本机任意进程可调 ACN RPC 全管理面（下载/删模型/改 network/连 harness 写配置文件）｜acn server.test.ts 存在，未执行｜这是本机信任模型的设计取舍，非 Web 独有缺陷；但 Web 把「改 network access/换 key/连 agent」等高危操作放在同一免鉴权面，CSRF 靠 SameSite=Strict cookie（远程）+ 同源校验（sign-in 路径）与 CSP，/rpc 本身的跨站防护（Origin 校验）本分片未核实，标待核实子项｜非 local 调用 app/rpc 得 403 文案；inference 面远程靠 Network key Bearer（gateway 校验归 ACN 分片）｜1ca0ab58d｜中

**B27 Token/密钥在 Web 的处理**｜Web/鉴权｜部分实现｜grep 实查：web/client-common/sdk 无 Authorization 注入、无 token 存 localStorage/sessionStorage（仅 appearance 与 onboarding 标记两键）；`app.tsx:408-413` API key 明文展示+复制；`example-request.ts` 远程示例 key 占位符；HF token 不进浏览器（B20）｜浏览器凭据只有 HttpOnly session cookie（JS 不可读）；Network API key 在 Settings 明文可见可复制（本机/已登录远程均可见，等于把全权 key 暴露给任一已登录浏览器会话）；ICN auth token（MAGNITUDE_ICN_AUTH_TOKEN）不经 Web，ACN→ICN 内部持有｜无专用测试，未执行｜无 key 掩码/按需揭示（Show/Hide）、无复制后自动清除；key 出现在 DOM 文本中（XSS 即泄漏，靠 CSP 缓解 B34）；Regenerate 后旧 key 重启才失效（文案已明示，窗口期内双 key 有效性归 ACN）｜key 读取随 GetNetworkAccess 失败一并报错，不单独泄漏错误细节｜1ca0ab58d｜高

### 7. API 接线对账（逐页→endpoint）

**B28 接线总账：Web→RPC→ICN 42 路由对账**｜Web/接线｜已实现｜operations 8 组（Chat/Application/Connection/Connections/Models/Changes/Configuration/HuggingFace，client-common/src/operations/）→sdk MagnitudeClient→POST /rpc→acn boundary handlers→icn-protocol 生成客户端（40 操作，manifest.json 实查）→ICN。生成客户端 40 操作 = M1-03 OpenAPI 声明 40 条逐一对应（路径实查：/api/v1/* 管理面 33 + /v1/models + /health + chat/templates/apply + models/properties + anthropic messages/count_tokens + createChatCompletion/createResponse/watchInferenceEvents）；未声明的 2 条（GET /v1/responses WS、GET /openapi.json）Web 不用，WS 经 gateway 代理给外部 agent（B16）｜逐页核对：Models 页→explore/local-models/downloads/candidates/assessments/instances/load-plan/HF search-check-resolve（#7,10-26,30-32 全真实）；Chat→chat/completions（#36）+v1/models（#34）；Connections 桌面→harness-connections（非 ICN，写本机配置）、浏览器→DescribeHarnessSetup（纯生成）+inference gateway（#34,36-40）；Settings→hardware/devices（#2-4）、model-store（#6）、HF credential（#33）、health（#1，ACN 版）；Usage→ACN sqlite（无 ICN endpoint）；events（#28）经 ACN Changes 订阅转失效推送（client-common state/changes.ts:46 StreamChanges 唯一调用方）｜generated.test.ts（icn-protocol）存在，未执行；本轮对账为静态 grep+路径比对（40/40 声明、42 中 40 有生成客户端、Web 实际触达面无死 endpoint）｜Web 触达 ICN 全部经 ACN 中转，ACN 故障则 Web 全瘫（桌面靠 owner 快照报 Failed，浏览器只知 Unreachable）；RPC 协议版本协商/兼容未核实｜endpoint 不存在类错误在生成客户端层即不可能（类型生成），运行时失败以 RPC 错误回 Web 各组件 ErrorNotice｜1ca0ab58d｜高

**B29 已定义未用：死操作与未触达 endpoint**｜Web/接线｜部分实现｜实查（grep 调用方计数，排除测试）：①生成客户端 40 操作中 ACN 零调用 7 个：applyChatTemplate（#41）、countAnthropicMessageTokens（#40）、createAnthropicMessage（#39）、createResponse（#37）、getLocalModelsConfiguration（#8）、getModelInstance（#27）、getModelProperties（#42）——其中 #37/#39/#40 是外部 agent 经 gateway 直达 ICN，不经 ACN 客户端，属正常；#8/#27/#41/#42 为真未触达（配置读靠 ACN 自持、实例详情靠 instances 列表 #25、模板/属性无产品面）。②client-common 操作 Web 零调用：RefreshCatalog、StopLocalModel、GetGpuDevices（B18）、SyncHarnessConnections（B14）、QuitApplication、StreamModelCandidateInspection（B06）——ACN handler 多数存在，属预留/被替代，非死链接但增加维护面｜—（静态证据）｜死操作不影响用户，但 RefreshCatalog 无入口意味着目录刷新只能靠 Changes 推送/重启，推送失效时用户无手动刷新手段（Your models 页无 Refresh 按钮，grep 实查）｜—｜1ca0ab58d｜高

### 8. 错误/空状态/占位

**B30 错误、空状态与骨架体系**｜Web/体验｜已实现｜`components/error-boundary.tsx`（根/模态/Settings tab 三级，resetKey 按 tab）、`error-notice.tsx`（severity/actions）、`page-skeletons.tsx`+`models/skeletons.tsx`+`chat/skeletons.tsx`（几何匹配骨架、LoadingRegion）、`host-notices.tsx`、`restart-notice.tsx`、`failure-details.tsx`｜各页三态齐全：Initial→骨架、Failure→ErrorNotice（带下一步动作：Retry/Open Models/See status/Reconnect）、Success 空→空态文案或引导（无模型去 Explore、无 chat 新建、无连接先下模型）；错误不冒充空（Usage 失败明示、models 失败与 0 模型文案分离）；骨架非交互（inert/aria-hidden）｜`error-boundary.test.tsx`、`page-skeletons.test.tsx`、`chat-loading.test.tsx`、`host-notices.test.tsx` 存在，未执行；web/test/loading 视觉验收（60 截图、5 页×3 宽度×明暗）为手动脚本未跑｜错误文案多为定性（「Check the service in Settings」），原始错误细节仅 failure-details/Settings 状态可见，远程排障信息有限；无全局 toast，错误就地展示｜组件渲染崩溃被 ErrorBoundary 局部兜底可重试，不整页白屏（根边界 reload）｜1ca0ab58d｜高

**B31 Mock/占位/死链接清查**｜Web/真实性｜部分实现｜grep 实查：生产代码无 mock 数据、无 TODO/FIXME/stub（命中全为 input placeholder 属性与骨架注释）；`fake-acn-implementations.ts` 仅被 2 个 client-common 测试引用，不进生产 bundle 路径；web/test/{hardware,models,loading} fixtures 为测试专用（loading README 明示不进 desktop build）；唯一用户可见占位：`explore-view.tsx:117` 模型家族「Coming soon」徽章行（不可点、非死链接）；示例请求 MODEL_ID 占位（B16）；未装 harness 的 Install 外链、Docs 外链（docs.magnitude.dev 三处）、HF 仓库外链、pi.dev 扩展外链、openclaw install 外链均为真实 URL 形态｜`no-native-dialogs.test.ts` 等存在，未执行｜Coming soon 家族是目录数据驱动的预告位，若目录长期不更新即成永久占位；外链可用性本轮未联网验活（B35）｜占位行不可点不报错；外链 target=_blank rel=noreferrer｜1ca0ab58d｜高

**B35 外链与文档链接可用性**｜Web/真实性｜待核实｜`app.tsx:826 docs.magnitude.dev`、`:396 /api/network-access 与 /installation/docker`、`other-apps.tsx /integrations/other-agents`、`harness-connections.tsx pi.dev/packages/@magnitudedev/pi-extension`、harnessInstallationUrl（sdk 生成，8 harness 安装页）、HF 仓库链接（explore/model-error）｜链接形态与 rel/target 正确；本轮未联网逐一验活（只读审计且无浏览器），docs 站点路径是否存在、安装页是否 404 均待核实；若 docs 未上线，Docs/指南类链接即死链接（功能面最显眼的潜在死链）｜无链接检查测试（grep 未发现）｜—｜死链点击为浏览器 404，Web 内无兜底｜1ca0ab58d｜中

### 9. 构建与部署

**B32 构建形态（Vite 静态产物）**｜Web/构建｜已实现（未实测构建）｜`web/package.json`（build=vite build、test=bunx --bun vitest run、typecheck 双 tsconfig）、`web/vite.config.ts`（react+tailwind 插件、sdk 别名指源码、process.* define 垫片、dev 代理 /rpc /health /inference /auth→MAGNITUDE_DEV_SERVICE 或 127.0.0.1:11101、outDir dist、target esnext）、`web/index.html`（单入口 /src/entry/browser.tsx、favicon.svg）｜产物为纯静态 SPA（assets 哈希文件 + index.html），无 SSR；同一份 web 代码经 exports ./run 被 desktop 复用（memory 路由+host 注入），浏览器入口 browser.tsx 只是 host 适配层｜构建未执行：无 node_modules，装依赖不在只读审计范围；dist 当前不存在（web-app Missing 态，B33）｜target esnext 无旧浏览器兼容垫片；sdk/client-common 以源码进 bundle（optimizeDeps exclude），构建耦合 monorepo workspace，单独拷 web/ 不能构建｜构建失败无产物时服务端显 NOT_BUILT 503 文案（B33）而非白屏｜1ca0ab58d｜高

**B33 部署形态：ACN 内嵌静态托管**｜Web/部署｜已实现｜`packages/acn/src/web-app.ts:serveWebApp/resolveWebAppSource`、`web-app-embed.ts`（发布构建重写注入文件表，源码态为空数组）、`acn/src/server.ts:101` 挂载｜三形态：①发布版 web 产物内嵌进 ACN 可执行文件（Embedded map）；②源码运行读 web/dist 目录（MAGNITUDE_WEB_DIST 可覆盖）；③未构建→503 + 构建指引文案。SPA fallback：无扩展名路径回 index.html（前端路由），/inference /rpc /health /auth 前缀永不回 app 页（404）；assets/ 长缓存 immutable、其余 no-cache；路径穿越防护（decode 后拒 \0/反斜杠/..，Directory 态 resolve 前缀校验）｜`web-app.test.ts`、`web-app.windows.test.ts` 存在，未执行｜无独立静态托管/CDN 形态（必须同源于 ACN，CSP connect-src 'self' 锁死）；index.html no-cache 保证更新即时，assets immutable 靠哈希名｜文件缺失 404；服务路径误访 404 不回 SPA；未构建 503 明示命令｜1ca0ab58d｜高

**B34 CSP 与安全头**｜Web/安全｜已实现｜`web-app.ts:WEB_APP_CSP`（default-src 'self'、script-src 'self'、style unsafe-inline、img-src 'self' data: https:、connect-src 'self'、frame-ancestors 'none'、base-uri 'none'、form-action 'self'）、nosniff、html 加 referrer-policy no-referrer｜同源锁死使 Web 只能调自家 ACN（外链图片除外：模型输出/硬件照片 https 图片可加载，是唯一外连面）；无 inline script 需求（Vite 产物外链）｜web-app.test.ts 存在，未执行；CSP 是否覆盖 desktop 壳加载路径归桌面分片｜style unsafe-inline（Tailwind/运行时样式需要）；img https: 允许追踪像素类外连（chat 渲染远程图片，B13）；无 HSTS（本机 http 形态，https 靠反代）｜CSP 违规浏览器拦截并控制台报错，功能降级不崩溃｜1ca0ab58d｜高

### 10. 缺失面与测试

**B36 Web 测试：存在但本轮零执行**｜Web/测试｜待核实｜web/src 47 个测试文件、约 312 个 it/test（grep 计数）；覆盖面：chat 全家、models explore/onboarding/quant/context/gpu-picker、harness-connections、hugging-face、hardware-details/photos、application-update、remote-access、error-boundary、skeletons、app-shell、serving-usage、model-locations、other-apps 等；client-common 另有 operations/router/session/service-client 等测试｜未执行：仓库无 node_modules（根与 web 均无），vitest 需 bun install 装全 workspace 依赖，只读审计不装依赖；故 312 测通过与否、typecheck 是否干净，本轮均无实测证据，不冒充通过｜测试以组件/逻辑单测为主，端到端（真 ACN+ICN+浏览器）未发现（web/test/loading 是视觉几何验收且需手动双终端）；RPC 契约靠类型生成而非契约测试兜底｜—｜1ca0ab58d｜高（计数实测）

**B37 硬件遥测与日志/指标面**｜Web/可观测｜未发现｜全 web grep 无 temperature/utilization/power 展示（machine-summary/parts 零命中）、无日志查看页、无 /metrics 或请求级追踪 UI；Settings 只有 Usage 聚合（B23）与服务状态行（B19）｜承 M1-07：数据源本身不存在（产品无温度/功耗/利用率、ICN 无 /metrics），Web 无从展示；排障靠 Settings 状态首行错误 + failure-details + 桌面日志文件（~/.magnitude/logs，Web 不可达）｜—｜远程/容器用户在 Web 内无日志入口，故障定位需登主机｜服务 Failed 时 Web 只给首行原因（B03）｜1ca0ab58d｜高

**B38 Agent/技能/记忆管理面**｜Web/功能面｜未发现｜Web 五页无 Agent 任务、Skills、长期记忆、工具调用记录的管理/查看 UI；Chat 是纯对话（B11 无工具活动面，activity.tsx 仅请求/思考状态）；Connections 只配 harness 不管其运行｜承 M1-05：Agent 端到端未接线、长期记忆三处断裂，Web 无面与之对应一致，非 Web 独有缺口；harness 侧 agent 活动在各自工具内看，Magnitude Web 不汇总｜—｜用户无法在 Web 看 agent 干了什么/记住了什么；serving usage 是唯一活动汇总（B23）｜—｜1ca0ab58d｜高

## 最大缺口（分片归纳）

1. **浏览器与桌面能力落差**：一键 Connect 只在桌面（B14），浏览器只有 setup prompt 且无回检闭环（B15）；远程浏览器用 Web 只在容器形态成立，原生安装远程 app 直接 403（B25）。「Web 版」实际是本机浏览器 + 容器远程两条窄路。
2. **零实测**：312 个 Web 测试 + typecheck + vite build 本轮一个没跑（无 node_modules），全部结论为源码级；端到端测试面未发现（B36）。
3. **本机免鉴权全管理面**（B26/B27）：loopback 即全权，API key 明文常显；/rpc 跨站防护未核实。
4. **死操作与无手动刷新**（B29/B06）：6 个操作定义了 Web 不用（含流式候选检查、RefreshCatalog），目录推送失效时用户无自救入口。
5. **静态规格冒充实测风险**（B17）：硬件规格文案来自 facts.json 名称匹配，与实测值同屏展示，来源标注未核实。
6. **可观测面薄**（B37/B23）：无遥测、无日志、无错误率/队列，故障只给首行原因。
7. **外链未验活**（B35）：docs.magnitude.dev 三处深链若未上线即显眼死链。

## 实测数字

- 静态计数（grep 实查）：web/src 约 17,303 行（含测试）；测试文件 47 个、it/test 约 312 个；页面 5（主区 3 + Settings 模态 2 入口、6 tab）；harness 8 个。
- 对账：icn-protocol 生成客户端 40 操作 = M1-03 OpenAPI 40 条全对应；42 路由中 Web/ACN 触达管理面无死 endpoint；ACN 零调用生成操作 7 个（3 个为 gateway 直达的协议面）；client-common 操作 Web 零调用 6 个。
- 未执行（如实标注）：Web 全部测试（312）、typecheck、vite build——仓库无 node_modules，只读审计不安装依赖；外链验活未做（无浏览器）；真机/真服务端到端未做。GPU/3090Ti 与本分片无关。
# M1-08 分片 C：Desktop（只读审计分片记录）

- 源码基线：`1ca0ab58d`（分支 `fix/p3-reactor-teardown-lifecycle`；本地另有 docs 提交 `abc6c010b` 仅审计文档，未计入源码证据）
- 范围：`desktop/`（Electron 主进程/preload/renderer 壳）、`packages/release/` 打包与三平台安装器、`packages/daemon-management/` 的 application-update 与 desktop-native 中 Desktop 直接接线的部分、loopback RPC 的 Desktop 入口与护栏（承 M1-04 D21）、Web UI 复用程度。ACN/ICN 内部生命周期沿 M1-04，不重复深挖。
- 口径：文档≠实现，测试存在≠通过；界面存在≠功能接线≠端到端可用；不确定标待核实。路径相对仓库根。
- 本机：Linux VM、无 GPU、无 `node_modules`；三平台打包/签名/托盘均只能源码核实，未实机运行。

## 摘要计数

33 条：**已实现 21、部分实现 9、未发现 3、待核实 0**（子项级待核实另注）。

一句话：Desktop 不是脚手架——是完整的 Electron owner 进程：持 flock 单实例、监督打包内嵌的 ACN（ACN 再拉 ICN）、托盘/自启/更新/三平台安装器全部真接线，renderer 几乎零自有 UI、全量复用 Web 应用。最大缺口不在功能缺失而在信任边界：loopback RPC 的 Local 鉴权只有可从 `/health` 免费取得的 instance id，同机跨账户可 Quit/Restart（为桌面接管端口有意留口，M1-04 D21 本轮在 Desktop 层复核属实且入口明确）；其次 renderer `sandbox:false`、Linux 更新非静默原地、签名在构建配置上可降级为 adhoc/unsigned（生产是否真签待核实）。

## 模块结构

| 模块 | 路径 | 职责 |
|---|---|---|
| 主进程 | `desktop/src/main.ts`（654 行） | owner 准入、ACN 监督组装、托盘、窗口、更新、控制面、退出链，全部接线在此 |
| 壳层小模块 | `desktop/src/{tray-owner,tray-menu,tray-status,login-startup,renderer-recovery,quit-failure,host-actions,application-menu,window-chrome,window-raise,open-dialog,proxy,app-protocol*}.ts` | 各单一职责，均有对应单测 |
| IPC 桥 | `desktop/src/preload.ts`（45 行）、`electron-rpc.ts`（149 行）、`desktop-rpc.ts`（43 行） | contextBridge 暴露 `__magnitudeDesktop`，Effect RPC over ipcMain/ipcRenderer |
| renderer 入口 | `desktop/src/renderer.tsx`（50 行）、`desktop/index.html` | 组装 ApplicationHost 后调 Web 的 `renderApplication`，无自有页面 |
| 原生件 | `desktop/native/tray-status.m`（仅 macOS）、`packages/daemon-management` native `desktop-host.node` | 托盘活状态行（mac）；flock/管道/job 等所有权原生层 |
| 打包 | `packages/release/scripts/build/{desktop,desktop-linux,desktop-windows}.ts`、`scripts/apple/desktop.ts`、`src/targets.ts` | @electron/packager 组装 + dmg/NSIS/deb/rpm/pacman + 签名/公证 |
| 更新 | `packages/daemon-management/src/application-update/`（约 4.5k 行含测试） | 自研 hosted update，非 Electron autoUpdater |

调用链主干：`main.ts` → `acquireApplicationOwner`（flock，Forwarded 则退出）→ `makeApplicationService({admission:"Supervised", takeOverPort:!isolated})` 拉起打包内 ACN → ACN 拉 ICN（M1-04）→ renderer 经 `magnitude://app` 载 Web 应用、连 `http://127.0.0.1:<port>` 的 ACN RPC；Desktop 与 ICN 无直连。

## 能力记录

字段顺序：编号｜名称｜领域｜状态｜源码位置｜调用链｜测试｜约束｜失败行为｜证据 SHA｜可信度。证据 SHA 均为 `1ca0ab58d`。

### 1. 应用形态与窗口

**C01 应用形态：Electron（非 Tauri/原生）**｜Desktop｜已实现｜`desktop/package.json`（electron ^43.7.0、electron-vite ^5、main=`out/main/main.js`）、`desktop/electron.vite.config.ts`（main/preload/renderer 三段构建，workspace 包全 bundle、bundledRuntime 插件拦截未打包依赖）｜`bun run build:native && electron-vite build` → `desktop/out` → release packager 组装（C23）｜构建配置本身无单测；`desktop/src` 21 个测试文件共 58 个用例（grep 实测），本轮未执行（无 node_modules，`bun test` 实测报 Cannot find package 'effect'）｜构建须 Node 在 PATH（config 明示拒绝 Bun 构建 Electron）；renderer 侧 `process.platform` 等被 define 成 browser 桩｜未打包依赖在构建期报错，不进安装包｜1ca0ab58d｜高

**C02 单窗口与关闭语义**｜Desktop｜已实现｜`main.ts:461` BrowserWindow（1120×800、min 800×600、show:false）、`:469` close→hide、`:90` window-all-closed 空处理、`:576` activate→show、`:87` before-quit 拦截转 requestQuit｜关窗只隐藏（服务与托盘继续），真退出只走托盘 Quit/菜单/控制面/信号→退出链（C18）｜window-chrome/window-raise 单测存在，未执行｜只有一个窗口实例（`window` 单变量），无多窗口；窗口尺寸/位置不持久化（C31）｜renderer 崩溃走 C29 恢复，不关服务｜1ca0ab58d｜高

**C03 Web UI 复用**｜Desktop｜已实现（近乎全量复用）｜`desktop/src/renderer.tsx:50` `renderApplication({host, origin, navigation:"memory", canSignIn:false, reconnect:"Automatic"})`，import 自 `@magnitudedev/web/run`；`web/src/run.tsx:55 renderApplication` 为 Web/Desktop 共用入口；electron.vite.config renderer alias `@`→`../web/src`、`@magnitudedev/web/*`→`../web/src/*`｜Desktop 只注入 ApplicationHost（窗口平台/外观/托盘 shell 动作/文件对话框/服务快照流）与 origin（首个 ApplicationSnapshot.endpoint），页面/组件/状态全是 Web 代码；差异仅三处入参：内存导航（无 URL 栏）、不可登录（本机免签）、自动重连（owner 重启服务后自愈）｜web 侧 app-shell/remote-access 单测存在，未执行｜Desktop 专属 UI 只有原生层（托盘/菜单/对话框/错误框），renderer 内无 Desktop 专属页面；Web 改动直接进 Desktop，无双份维护｜origin 取不到（服务快照流失败）→ ApplicationHostFailed，BootShell 骨架屏等待｜1ca0ab58d｜高

**C04 preload IPC 桥与 renderer 隔离**｜安全｜部分实现｜`main.ts:461` webPreferences（contextIsolation:true、nodeIntegration:false、**sandbox:false**、backgroundThrottling:false）；`preload.ts` contextBridge 只暴露 `__magnitudeDesktop`（observe/actions/presentModel/getAppearance/setAppearance/retry/resolveQuitFailure/chooseOpenPath 八项）；`electron-rpc.ts:103` 服务端校验 `event.senderFrame === event.sender.mainFrame`；`desktop-rpc.ts` InferenceHostRpcs 为封闭 RPC 组｜renderer→preload Promise 边界→Effect RPC envelope（session UUID）→ipcMain→main handlers（main.ts:434 起 Observe/Actions/PresentModel/外观/Retry/QuitFailure/ChooseOpenPath）｜electron-rpc.test.ts、desktop-rpc.test.ts 存在，未执行｜桥面窄且类型化、子 frame 被拒；但 **sandbox:false** 使 preload 拥有完整 Node 能力，renderer 若被攻破（Web 内容含模型输出渲染），preload 即跳板——隔离强度低于 Electron 推荐基线，源码未见注释说明为何关 sandbox（待核实原因）｜RPC 失败统一映射 HostError 文案，不泄露内部错误｜1ca0ab58d｜高

**C05 renderer 载入协议与导航护栏**｜安全｜已实现｜`app-protocol.ts` 注册特权 scheme `magnitude://app`（standard/secure/supportFetchAPI/corsEnabled）+ CSP 头；`app-protocol-path.ts resolveAppProtocolPath`（host 必须 app、normalize 后必须在 rendererDir 内，防目录穿越）；`main.ts` will-navigate 全拒、setWindowOpenHandler 只放行 https?/mailto 走 shell.openExternal、webRequest 注入 CSP（connect-src 只许 127.0.0.1/localhost 的 http/ws）｜打包态 loadURL `magnitude://app/index.html`，开发态 ELECTRON_RENDERER_URL｜无 app-protocol 专属单测定位（待核实）；未执行｜CSP img-src 放行 https:（模型/页面图片），script-src 打包态仅 'self'；其他 scheme 链接不打开（防拉起本地程序，注释明示）｜路径越界/文件缺失→404，不回退目录列表｜1ca0ab58d｜高

**C06 外部深链 magnitude://**｜Desktop｜未发现（且注释与实现不一致）｜全仓 grep：`desktop/src` 无 open-url/setAsDefaultProtocolClient 处理；`packages/release/scripts/build/desktop.ts:25` 注释称「macOS registers magnitude:// links in Info.plist」但 desktopPackagerOptions 的 extendInfo 只有 LSMinimumSystemVersion，无 CFBundleURLTypes；Linux `.desktop` 条目无 MimeType 且 desktop-linux.test.ts:54 断言其不存在；desktop-windows.test.ts:60 断言「registers no magnitude:// handler」｜`magnitude://app` 仅为内部 renderer origin（C05），外部点击 magnitude:// 链接无任何入口｜上述两条否定断言测试存在，未执行｜注释（desktop.ts:25、linux-maintainer-scripts.ts:20）为过期/误导性残留，与测试断言的实际行为矛盾——属文档残留，非功能｜—｜1ca0ab58d｜高

### 2. 与 ACN/ICN 的关系：监督与接管

**C07 单实例（owner flock，非 Electron 锁）**｜生命周期｜已实现｜`main.ts:101 acquireApplicationOwner(stateDir,{_tag:"Desktop",intent:background?"EnsureRunning":"ShowWindow"})`，Forwarded→app.quit()；底层 flock 见 M1-04 D02/D03。grep 确认无 requestSingleInstanceLock/second-instance｜第二实例启动→经控制 socket 把 ShowWindow/EnsureRunning 意图转发给现 owner→自身退出；headless owner 在跑时 Desktop 走 Yield 交接（M1-04 D03）｜application-owner.test.ts 等存在（daemon-management），未执行｜单实例粒度是 state 目录（同账户同 profile）；跨账户/异 data 目录靠端口接管（C10）而非锁｜拿不到锁且交接失败→启动失败对话框（C18 失败面）｜1ca0ab58d｜高

**C08 内嵌并监督 ACN**｜生命周期｜已实现｜打包：`packages/release/scripts/build/desktop.ts buildDesktopApplication` 把 ACN 可执行文件、CLI、desktop-host.node、图标、update 信任文件作 extraResource 塞进 resources（Win 另加 magnitude-launcher.exe，mac 另加 magnitude-extract+tray-status.node）；运行：`main.ts:394 makeApplicationService({owner:ownerAgent, admission:"Supervised", takeOverPort:!profile.isolated,...})`，service.changes 驱动托盘/快照，service.retry/shutdown 接线｜Desktop=owner 进程，ACN 为其 owned child（fd3 通道、退避重启，M1-04 D05），非内嵌同进程、非 attach 外部服务（isolated profile 除外）｜fixtures/packaged-lifecycle.mjs、linux-installed-lifecycle 等打包生命周期夹具存在，未执行（需打包产物）｜Desktop 与 ACN 版本锁死同包发布（「exact service」注释）；ACN 崩溃由 owned-service 重启，Desktop 本身不重启｜ACN Failed→托盘「Service needs attention」+ Retry 入口；启动失败记录供更新回滚判定（recordStartupFailure）｜1ca0ab58d｜高

**C09 与 ICN 的关系（间接）**｜生命周期｜已实现（架构事实）｜Desktop 源码无 ICN 直连：renderer origin=ACN endpoint（`http://127.0.0.1:<port>`，application-bootstrap.ts:69），推理经 ACN 代理到 ICN；Desktop 对 ICN 的全部控制经 ownerAgent（main.ts:384 起）与 ACN 的 OwnerRequest 通道（Updates/LaunchAtLogin/RestartService/Quit 四类能力宣告）｜Desktop→ACN（监督+owner 请求）→ICN（M1-04 D07 身份核对）→worker｜—（M1-04 已覆盖）｜Desktop 无法绕过 ACN 直接停/重启 ICN；ICN 挂死 Desktop 无感知（承 M1-04 D28 无心跳）｜ICN 失败以 ACN 服务状态 Failed 呈现｜1ca0ab58d｜高

**C10 端口接管（takeOverPort）**｜生命周期｜部分实现｜`main.ts:395 takeOverPort:!profile.isolated`；`packages/daemon-management/src/desktop-native/service-port.ts:67-78 takeOverServicePort`：端口被另一 Magnitude 占（跨账户/异 data 目录，flock 看不见）→经 loopback RPC 发 QuitApplication（10s 超时）→轮询等端口释放 30s｜Desktop 启动→probe bind→health 辨 Magnitude→QuitApplication→等释放→自起 ACN｜service-port.test.ts(5) 存在，未执行｜接管无确认对话框、无对方同意：同机另一账户正在用的 Magnitude 会被 Desktop 启动直接请退（设计明示「The desktop always serves」）；非 Magnitude 占用则报错不强占（checkServicePort）｜对方不退→30s 后 checkServicePort 报错，Desktop 启动失败｜1ca0ab58d｜高

**C11 loopback RPC 面：跨账户 Quit/Restart（M1-04 D21 复核）**｜安全｜部分实现（护栏存在但不含身份鉴权）｜入口：`packages/acn/src/server.ts:700` POST /rpc，Local 分支只校验 `x-magnitude-acn-id === ACN_INSTANCE_ID`；`identity.ts:13` instance id 为进程随机 id，但 `server.ts` GET /health 对 Local 调用者返回含 id 的全量 health（Anonymous 远程才只给 state）；`remote-access.ts:46 isLocalCaller` 只看 remoteAddress 是否 loopback，不分账户。Desktop 层：ownerAgent.handle（main.ts:388 起）执行 Quit→quit 队列、RestartService→Relaunch、更新/自启类请求；`boundary/acn.ts:155-156` RestartApplication/QuitApplication 直达 ownerRequest｜任意本机账户：GET /health 取 id → POST /rpc 带 id → QuitApplication/RestartApplication/更新下载安装/SetLaunchAtLogin 等 Local 全集（AcnRpcGroup）→Desktop 退出或重启｜acn-protocol boundary/acn.test.ts 断言 Remote 组为严格子集；server.test.ts 覆盖 id 不符 409；均未执行｜护栏实查三层：①Remote（非 loopback）须 allowRemoteApp+登录会话+同源，且 Remote 组排除 Quit（但**含 RestartApplication 与 CheckApplicationUpdate**，acn-protocol boundary/acn.ts:27 起）；②Host 头校验（admitsRequestHost，421）；③instance id 防的是误连旧实例（fencing），不是秘密——Local 任何进程可从 /health 读到。Desktop 自身控制 socket/命名管道有 0600/ACL（C12），跨账户面不在那里而在此 HTTP RPC，与 M1-04 修正结论一致｜id 不符→409；远程未登录→401、非同源→403｜1ca0ab58d｜高

**C12 Desktop 控制面（socket/命名管道）**｜控制面｜已实现｜`main.ts:426-430` control 组装（snapshot/update/login/dispatch 四类）→ Win serveWindowsApplicationControl（命名管道+private pipes layer），其余 serveApplicationControl(owner.socketPath)（Unix socket 0600，M1-04 D04）；dispatch 只认 Quit/ShowWindow/Retry，update 动作 check/download/discard/pin/unpin/install（install 先回包后 RestartUpdate）｜CLI/第二实例→控制面→Desktop 意图队列｜application-control.test.ts(10)、windows-control.test.ts 存在，未执行｜此面有文件权限护栏，与 C11 的 HTTP 面形成对照：同机跨账户连不上 socket，却能走 HTTP RPC 达到 Quit——两条路护栏不一致是 C11 的核心问题｜未知意图静默忽略（Effect.void）｜1ca0ab58d｜高

### 3. 托盘 / 自启 / 后台

**C13 托盘图标与菜单**｜Desktop｜已实现｜`main.ts:249-293` nativeTray（mac template 图标、Win 黑白双图标随系统主题切换+点击开窗、mac 活状态行时 click/right-click 自行 popUp 菜单）；`tray-menu.ts buildTrayMenu`（服务状态行、模型行、Open/Models/Settings、Stop Model 条件项、Restart to Update 条件项、Quit）；`tray-owner.ts TrayOwnerLive` FSM（Checking/Registered/Unavailable/Closed）统一管理注册与菜单更新、失败降级为 Unavailable 状态进快照｜service/model/update 三路 changes→refreshTray→tray.setMenu｜tray-menu.test.ts、tray-owner.test.ts 存在，未执行｜托盘注册失败不阻断应用（状态可见于 ApplicationSnapshot.owner.tray）；Linux 托盘依赖宿主（C15）｜菜单更新失败→销毁句柄、状态 Unavailable，等宿主恢复重注册｜1ca0ab58d｜高

**C14 托盘模型状态与 Stop Model**｜Desktop｜部分实现｜状态来源：renderer 经 PresentModel RPC 上报 ModelTrayPresentation（main.ts:435），main 只存 Ref 并刷托盘；mac 活行由 tray-status.node 原生视图呈现（native/tray-status.m，菜单打开期间实时更新）；Stop Model 点击→hostActions.publish StopModel→renderer 执行（main.ts:353）｜renderer→main（呈现）/托盘→renderer（停止），main 不直连 ACN 停模型｜tray-menu/host-actions 单测存在，未执行｜**依赖 renderer 存活**：窗口隐藏时 renderer 仍在（close 只 hide），但 renderer 崩溃/被回收时模型行降级「Model status unavailable」、Stop Model 入口消失（render-process-gone 时 main 主动重置，main.ts:499）；后台启动未开窗时 renderer 已 load（loadRenderer 无条件执行）故状态可用，属界面接线而非服务直连｜renderer 不上报→托盘只显服务状态，无模型信息｜1ca0ab58d｜高

**C15 Linux 托盘宿主恢复**｜Desktop｜已实现｜`main.ts:362-365` linuxTrayHostLayer 订阅宿主 changes→tray.observeHost；tray-owner observeHost：宿主 Unavailable→托盘 Unavailable，宿主 owner 变更→先关旧句柄再重注册（防重叠）｜StatusNotifier 宿主重启/更换→自动重注册｜tray-owner.test.ts 覆盖 observeHost 路径（源码核实），未执行｜仅 Linux 需要此层；mac/Win 托盘由系统托管｜宿主消失期间无托盘，应用与服务不受影响｜1ca0ab58d｜高

**C16 登录自启（三平台）**｜Desktop｜已实现｜`desktop/src/login-startup.ts makeLoginStartup`：Linux→XDG autostart（daemon-management makeXdgLoginStartup，M1-04 D13）；mac→app.setLoginItemSettings({type:"mainAppService"})，含 requires-approval 状态；Win→setLoginItemSettings({path,args:["--background"]})，读回校验完整命令；set 后回读验证、OS 未应用则报错。`initializeLoginStartup`：mac 打包且在 Applications 文件夹时首跑自动启用一次（marker 文件先占位防重复、用户关掉后永不重开）｜Settings/owner 请求 SetLoginStartup→loginStartup.set；状态以 2s 轮询进 ownerAgent.state 供 ACN 呈现｜login-startup.test.ts（desktop 106 行）+ daemon-management 侧单测，未执行｜开发/isolated 构建自启不可用并明示文案；mac 首跑默认开（opt-out 模式），Win/Linux 无首跑自动启用（平台不一致，源码事实）｜设置失败→LoginStartupFailed 带系统设置指引文案｜1ca0ab58d｜高

**C17 后台启动**｜Desktop｜已实现｜`main.ts:63 background = argv 含 --background 或 mac 登录启动 wasOpenedAtLogin`；background→owner intent EnsureRunning、wantsWindow=false（只起服务+托盘不开窗）；Win 自启命令带 --background，mac 靠系统标记｜登录→后台起服务→托盘/控制面 ShowWindow 再开窗｜login-startup/startup-failure 单测间接覆盖，未执行｜后台态 renderer 仍 load（C14），非纯无头；纯无头是 headless owner（magnitude serve，M1-04）｜后台启动失败不弹对话框（canPresentErrors/background 判断，main.ts:649）｜1ca0ab58d｜高

### 4. 退出 / 重启 / 恢复

**C18 退出链与失败决策**｜生命周期｜已实现｜`main.ts:87` before-quit 拦截、非 Win SIGTERM→requestQuit、powerMonitor shutdown（系统关机不否决）；退出循环 main.ts:583 起：updates.close→service.shutdown→成功按 intent Quit/Relaunch/RestartUpdate/InstallMacUpdate 分流；失败→resolveQuitFailure（quit-failure.ts）：有窗走 renderer 决策、无窗走原生对话框，可重试或 forceQuit app.exit(1)；系统关机时失败只记日志不阻塞｜托盘/菜单/控制面/RPC Quit→quit 队列（sliding 1）→停 ACN（其内含 ICN 硬上限，M1-04 D19）→app.quit｜quit-failure.test.ts 存在，未执行｜Desktop 退出=服务全停（无「关窗留服务」之外的分离模式，关窗只是隐藏 C02）；排空质量受 M1-04 D19 的 500ms 硬上限约束，Desktop 层无额外排空预算｜shutdown 失败且用户选重试→重新入队 Quit；forceQuit 跳过清理靠 native containment 兜底｜1ca0ab58d｜高

**C19 RestartService / Relaunch**｜生命周期｜已实现｜ownerAgent RestartService→quit 队列 Relaunch→停服务后 app.relaunch（保留原 argv、按窗口可见性决定是否带 --background）；Linux 打包态走 relaunchLinuxPackage 经 launcher 重启（注释：Electron relauncher 的 no-new-privileges 会让 Chromium 无 sandbox）；开发态以特殊退出码交 scripts/dev.ts 监督重启 electron-vite｜RPC/Settings Restart→整 Desktop 进程重启（非只重启 ACN；ACN 单独重启是 owned-service 退避或 Retry）｜development-relaunch/linux-relaunch 单测存在，未执行｜重启后窗口恢复到重启前可见性；设置类改动靠重启生效（与 M1-04 D16 一致）｜relaunch 失败无兜底记录（待核实）｜1ca0ab58d｜高

**C20 更新检查与下载**｜更新｜已实现（自研，非 autoUpdater）｜grep 确认无 electron autoUpdater；`main.ts:165-240` 组装：readUpdateConfiguration（内置 origin https://magnitude.dev、keyId magnitude-2026-01、公钥编译期注入 electron.vite.config）→三平台 source（makeLinuxUpdateSource/makeWindowsUpdateSource/hostedUpdateSource）→makeApplicationUpdate + makeUpdateSchedule（服务 settled 后才开始查、powerMonitor resume 触发）；偏好（自动下载/版本 pin）经 UpdatePreferences 持久化，preferenceWrites 信号量串行｜定时/手动 CheckUpdate→下载→prepared store 落盘校验→托盘/Settings 呈现 Ready→用户 Restart 才安装（注释明示 launch never installs）｜application-update 目录 22 个测试文件 111 用例（grep 实测），未执行｜isolated/未打包/mac 非属主安装→更新不可用并给原因（NotInThisBuild）；更新检查等服务 Ready/Failed 后才跑，避免新版未起就报 applied｜配置无效→SetupFailed 降级，应用照常运行；下载失败保留 pending 可重试｜1ca0ab58d｜高

**C21 更新安装（三平台）**｜更新｜部分实现｜mac：InstallMacUpdate 前台安装器（startMacForegroundInstallation+maintenance/installation lease，main.ts:625 起）及启动期 macStartupUpdateOperation 续装；Win：installPreparedUpdate 经 NSIS 安装器+publisher 签名校验（nativeWindowsInstallerVerifier）；Linux：downgradeMode="LinuxTerminal"（main.ts:222），即 Linux 更新走终端/包管理器路径而非应用内静默原地替换（linux-foreground-update/polkit policy 在 release 资源中）｜Restart to Update→停服务→平台安装器→continuation 恢复窗口可见性｜windows-hosted-update/linux-installed-lifecycle/previous-installation-upgrade 等 fixtures 存在，未执行（需打包+真机）｜三平台安装体验不一致：mac/Win 应用内完成，Linux 需终端授权；启动期发现安装进行中→Desktop 直接退出让路（isUpdateInstallationActive）｜安装失败→更新保持 pending、对话框提示重试（main.ts:637）；启动失败 1 小时窗口记录供回滚判定｜1ca0ab58d｜中高（Linux 前台更新细节未逐行审）

**C22 更新信任链**｜安全｜已实现｜编译期注入公钥+keyId（electron.vite.config updateConfiguration，另 emit update-configuration.json/update-trust.json 进包）；hosted-update-source 以 trustedPublishers 验签；Win 额外验 installer publisher 与构建期注入的 windowsPublisher 一致（缺失→UpdateSetupRefused，main.ts:200）；mac 注入 MAGNITUDE_APPLE_TEAM_ID；acceptance 构建用独立配置（MAGNITUDE_UPDATE_ACCEPTANCE_CONFIG）｜下载包→验签/验 publisher→prepared store→才可安装｜update-identity/hosted-update-source/verify-installation-download 单测存在，未执行｜信任根是自有 Ed25519 类公钥（magnitude-2026-01）而非仅 OS 签名；publisher 身份由 release 构建解析注入，Desktop 构建不读签名环境变量（config 注释）｜验签失败不进 prepared 状态（源码路径核实，细节属更新分片）｜1ca0ab58d｜中高

### 5. 打包与平台覆盖

**C23 打包组装**｜打包｜已实现｜`packages/release/scripts/build/desktop.ts desktopPackagerOptions/buildDesktopApplication`：@electron/packager 20.3.0、asar:true、appBundleId dev.magnitude.desktop、extraResource 内嵌 ACN+CLI+desktop-host.node+图标+LICENSE+update 信任文件（C08）；stage 内只放 desktop/out+最小 package.json，无 node_modules 树｜electron-vite build→packager→平台安装器（C24–C26）｜desktop-distribution.test.ts 等存在，未执行｜asar 内为 bundle 后 JS；native addon 与服务二进制在 resources 明文（签名/公证需逐个覆盖，C24）｜组装失败 DesktopBuildFailed 带因退出｜1ca0ab58d｜高

**C24 macOS 打包：dmg/zip+签名公证**｜打包｜部分实现｜`packages/release/scripts/apple/desktop.ts`：dmg 制作（背景图/布局 applescript）、逐文件 codesign（electron/bun/library 三套 entitlements 分流）、hardened runtime、notarizeAppleUnit 公证+stapler validate、消费侧 codesign --verify --deep --strict 带 team requirement；targets.ts desktopInstaller=.dmg、desktopUpdateArchive=.zip，MACOS_DEPLOYMENT_TARGET=15.0｜packager→签名→dmg+zip→公证→发布｜apple/desktop.test.ts、signing.test.ts、verify-receipts.test.ts 共 17 用例，未执行｜**签名模式可降级**：appleSigning 分 developer-id 与 adhoc，adhoc 时跳过公证/identityValidation/hardened runtime——配置层面允许产出未公证包，生产发布是否恒为 developer-id 本轮无法从源码证明（待核实，CI 有 apple-credentials-test/hosted-update-acceptance 工作流存在）｜签名/公证失败构建报错；DMG 内运行被检出并提示（startup-failure runsFromDiskImage）｜1ca0ab58d｜中高

**C25 Windows 打包：NSIS+签名**｜打包｜部分实现｜`packages/release/scripts/build/desktop-windows.ts buildWindowsDesktopInstaller`：自研 NSIS 模板（resources/windows/desktop.nsi）+x86 guard DLL、逐 PE 签名（含第三方 DLL preserveVendorSignature，目标零未签名 DLL）、安装器本体签名、文件清单 inventory；targets.ts windowsDesktopInstaller=.exe｜packager→签全部 PE→makensis→签安装器｜desktop-windows.test.ts 存在，未执行｜**签名模式可降级**：MAGNITUDE_WINDOWS_DISTRIBUTION=unsigned 时允许本地未签名构建（windows-signing.ts），artifact-signing 才真签；生产是否恒签待核实（release-build.yml 有 windows-signing environment 与条件注入）；仅 x64（C27）｜makensis 非零/产物为空→构建失败｜1ca0ab58d｜中高

**C26 Linux 打包：deb/rpm/pacman**｜打包｜已实现｜`packages/release/scripts/build/desktop-linux.ts`：deb/rpm 经 electron-installer-debian/redhat 后再校验/重打（dpkg-deb zstd 重建）、pacman 手工组包（.PKGINFO/.MTREE/.INSTALL+libalpm hook）；三格式均有 payload 权限/系统文件/polkit policy 校验（validateLinuxDesktopInstaller）；.desktop 条目+launch.sh+installation begin/end 脚本｜packager→三格式安装器→校验→发布｜desktop-linux.test.ts、linux-maintainer-scripts.test.ts 等存在，未执行；desktop-native.yml CI 有真实 deb 安装演练步骤（工作流存在，本轮未跑）｜无 AppImage/Flatpak/Snap（grep 无）；glibc 最低版本约束（LINUX_GLIBC_MINIMUM）；更新走包管理器（C21）｜校验不过构建失败，不产出坏包｜1ca0ab58d｜高

**C27 平台覆盖矩阵**｜打包｜已实现（矩阵内）｜`packages/release/src/targets.ts releaseHosts` 五目标：darwin-arm64、darwin-x64（Apple Silicon 交叉编译+Intel consumer runner 验收）、linux-arm64-gnu、linux-x64-gnu、windows-x64-msvc；DesktopTarget schema 同此（Win 仅 x64）；mac 最低系统 15.0（LSMinimumSystemVersion+deployment target）｜release-build.yml 按 matrix 在各平台 runner 构建（工作流源码核实）｜matrix/validate-host 脚本存在，未执行｜**Windows arm64 未发现**（无目标、无 DesktopTarget 分支）；macOS 14 及以下不支持；Linux musl 未发现。CI 覆盖面：desktop-native.yml（mac 签名夹具、Linux deb 真装、Win native）、hosted-update-acceptance、release-build——存在性已核实，本轮未运行、通过状态待核实｜不支持平台 currentHost 直接抛错｜1ca0ab58d｜高

**C28 应用菜单与 CLI 注册**｜Desktop｜部分实现｜`application-menu.ts buildApplicationMenu`（平台分流菜单，Open 页/Quit）；mac 打包且在 Applications 时 makeMacCliRegistration 注册 magnitude 命令（菜单可装/卸，首开窗自动装）；Win/Linux 无对应 CLI 注册接线（靠安装器 PATH，属 release 范围未深核）｜菜单→show(page)/requestQuit/cliLink.install｜application-menu.test.ts 存在，未执行｜CLI 注册仅 mac；注册失败只弹 notice 不阻断｜失败文案指引检查安装位置可写性｜1ca0ab58d｜中高

**C29 renderer 崩溃与无响应恢复**｜Desktop｜已实现｜`renderer-recovery.ts makeRendererRecovery` 状态机（None/Reload/RecreateWindow）；main.ts 接线 render-process-gone（重试 loadRenderer、模型行降级）、did-fail-load、unresponsive/responsive、child-process-gone GPU→gpuGone、did-finish-load 复位；show() 时按恢复动作决定 raise/reload/recreate 且保留当前页（hostActions pendingPage）｜崩溃→自动重载或重建窗口→托盘状态同步｜renderer-recovery.test.ts(84 行) 存在，未执行｜恢复只针对窗口层，服务/ACN 不受影响；反复崩溃的退避上限在 recovery 状态机内（未逐行核数值）｜恢复失败托盘显「Window unavailable · Open Magnitude to retry」｜1ca0ab58d｜高

**C30 代理 / 外观 / 文件对话框**｜Desktop｜已实现｜proxy.ts：登录 shell 环境+OS/Keychain 代理解析（后台 fork，不堵托盘/控制面，main.ts:144 起）、configureElectronProxy+electronNetFetch 供更新下载、代理登录鉴权 handler；外观：makeAppearancePreferences 持久化+nativeTheme 同步（窗口背景/Win titleBarOverlay/托盘图标）；open-dialog.ts：原生目录选择（openDirectory+createDirectory+dontAddToRecent）经 ChooseOpenPath RPC｜启动→后台解析代理→ACN 环境注入+Electron session 代理；Settings 外观→RPC→落盘+即时生效｜proxy.test.ts(99 行)、appearance-preferences/open-dialog 单测存在，未执行｜代理解析失败不阻断启动（forkScoped+ensuring 放行 updateFetch）；文件对话框只选目录不选文件（设计）｜对话框失败 HostError 文案；外观读失败回退 system｜1ca0ab58d｜高

**C31 窗口状态持久化/多窗口/通知/全局快捷键/崩溃上报**｜Desktop｜未发现｜全 desktop/src grep：无 getBounds/setBounds 持久化、无第二 BrowserWindow、无 Notification、无 globalShortcut、无 crashReporter（命中均为 template 变量名等误报）｜—｜—｜每次开窗固定 1120×800 居中默认；无系统通知（更新就绪只靠托盘/界面）；无全局唤起快捷键；崩溃只有本地日志（desktop-log.ts→dataDir）无上报通道｜—｜1ca0ab58d｜高（grep 证据）

**C32 脚手架/模板残留**｜Desktop｜未发现（除 C06 过期注释）｜desktop/ 全量核查：无 electron 模板示例页/TODO/FIXME/placeholder UI；index.html 仅 root+renderer 入口；src/AGENTS.md 是真实的 client-host/agent-host 边界规则且与实现一致（renderer 不碰 agent-host 文件、文件操作走 RPC）；fixtures/ 为打包生命周期验收夹具（packaged-lifecycle、windows-hosted-update、previous-installation-upgrade 等）属测试资产非残留｜—｜—｜唯一残留是 C06 两处 magnitude:// 注册注释与实际行为矛盾；desktop/test/window-chrome 为手工验收资产（README+acceptance.mjs+ps1），非死代码但不在自动测试内（待核实其 CI 接线）｜—｜1ca0ab58d｜高

**C33 Desktop 测试与验收面**｜质量｜部分实现｜单测：desktop/src 21 文件 58 用例（托盘/菜单/自启/恢复/退出/代理/RPC/窗口等纯逻辑为主）；打包验收 fixtures 6 个（linux/windows/mac 生命周期与更新）；CI：desktop-native.yml、hosted-update-acceptance.yml、windows-update-consumer.yml、release-build.yml 含 consumer 验收步骤｜vitest（desktop/vitest.config.ts）+ CI 打包真装演练｜**本轮全部未执行**：无 node_modules，`bun test desktop/src/tray-menu.test.ts` 实测 0 pass/1 fail（Cannot find package 'effect'），属环境缺依赖非用例失败；三平台真机（托盘/自启/签名/安装器）本机 Linux VM 无法验｜单测偏纯逻辑，main.ts 654 行组装本身无单测（靠 fixtures/CI 验收）；CI 通过状态本轮未查（待核实）｜—｜1ca0ab58d｜高

## 测试证据

- **已执行**：仅环境探针——`bun test desktop/src/tray-menu.test.ts` → 0 pass / 1 fail / 1 error（Cannot find package 'effect'，无 node_modules）。不计为用例失败，Desktop 测试整体记**未执行**。
- **存在量（grep 实测）**：desktop/src 21 个测试文件 58 用例；application-update 22 文件 111 用例；release build 脚本 20 文件 138 用例；apple 脚本 3 文件 17 用例。存在≠通过。
- **未执行原因**：仓库无 node_modules 且只读审计不装依赖（与 M1-04 口径一致）；打包/签名/托盘/自启需三平台真机与签名凭据，本机不具备。CI 工作流（desktop-native/hosted-update-acceptance/release-build）存在性已核实，通过状态未查。

## 缺口清单

1. **loopback RPC 跨账户面（C11，承 M1-04 D21）**：Local 鉴权=loopback 来源+可公开取得的 instance id，同机任意账户可 Quit/Restart/触发更新/改自启；且 Desktop 启动会主动用此面请退另一账户的 Magnitude（C10）。控制 socket 有 0600 护栏而 HTTP 面没有，两条路不一致。单用户机器无碍，多账户/共享机器是真实停服面。
2. **renderer sandbox:false（C04）**：contextIsolation+窄桥面做得对，但关 sandbox 使 preload 成为完整 Node 跳板，源码无注释说明原因。
3. **Linux 更新非原地静默（C21）**：LinuxTerminal 模式需终端/包管理器授权，与 mac/Win 应用内更新体验不一致。
4. **签名可降级（C24/C25）**：mac adhoc、Win unsigned 均为合法构建模式，生产发布是否恒为 developer-id/artifact-signing 从源码无法证明，待查 CI/发布产物。
5. **托盘模型状态依赖 renderer（C14）**：main 不直连服务取模型状态，renderer 崩溃即托盘失明、Stop Model 消失。
6. **平台矩阵外空白（C27）**：Windows arm64、macOS ≤14、Linux musl/AppImage 均未发现。
7. **桌面体验件缺失（C31）**：窗口状态不记忆、无通知、无全局快捷键、无崩溃上报。
8. **过期注释（C06/C32）**：magnitude:// 注册注释与测试断言的实际行为矛盾，易误导后续开发。
