# Magnitude 能力审计 M1-06：模型目录、下载与 Evaluation

审计日期：2026-12-14。只读审计，未改生产源码、未建/删/切分支、未推 GitHub、未实际下载大模型、未使用真实 HF 凭据、未联网调用 HF。

## 基线（接手复核，实查）

- 仓库 `czp3200-code/magnitude-next`，分支 `fix/p3-reactor-teardown-lifecycle`，本地与云端 HEAD 同为 `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`，工作区干净。
- CI 在该 SHA success，但只覆盖 seismic-cuda/runtime，不覆盖本轮 models/api/server/evaluation 测试（与 M1-03 结论一致）。

## 摘要

80 条能力记录（A 目录/发现/HF 29 + B 下载/缓存/完整性/淘汰 30 + C Evaluation 21）：

| 状态 | A | B | C | 合计 |
|---|---|---|---|---|
| 已实现 | 22 | 19 | 17 | **58** |
| 部分实现 | 5 | 8 | 3 | **16** |
| 未发现 | 1 | 3 | 1 | **5** |
| 待核实 | 1 | 0 | 0 | **1** |

一句话：目录与下载是真功夫（lock 精确覆盖、真 Range 续传、全文件 SHA-256、检查点恢复、删除引用保留）；评估分两层且不联动（产品内 fit 是 header 算术、开发侧质量评估真跑推理但不进产品决策）。缺口集中在：本地来源不可追溯、磁盘无界增长、完整性安装后不复验、质量闭环缺失。

## 模块结构与调用链

- `inference/service/models/src/` 30 文件 46,066 行：custom_models 8,294、preview（HF 搜索/check/resolve）5,641、inventory 5,080、catalog 3,794、download 4,755、download_service 2,167、local_roots 1,757、candidate_files 1,755、gguf 1,748、header_cache 1,187、upstream_updates 754、lineage 704、cache 638 等。
- `inference/service/catalog-tool/` 5 文件 2,019 行：离线目录构建（update-lock/build-bundle/headers/acquire/intelligence/audit 等）。
- 目录数据 `inference/catalog/models.json`+`models.lock.json`：实测 15 模型、46 variant、34 仓库、11 lab、9 family；lock 34 条全 40 位 hex、与引用仓库集合精确相等（脚本核对）。
- Evaluation：产品内 engine assessment + server assessment/candidates（8,403 行）+ measurement；开发侧 `inference/evaluation/` 五子包约 59,550 行（bench/fixtures/harness/references/rig）。
- 调用链：api 路由（local-models/downloads/sources/hugging-face/candidates/model-assessments）→ contracts trait → models/server 实现 → HF 远程或本地扫描；下载经 ManagedModelDownloads（bundle 状态机）→ ManagedModelStore（包准入/空间预留）→ Range 流 → 全文件 hash → snapshot 原子发布；fit 评估 header-only，加载等 verdict ≤600s。

## A. 目录、发现注册、搜索与 HF 接口（29 条）

测试口径：M1-03 实测 models 372/372、catalog-tool 12/12，本轮未重跑，引用注明。真实 HF 联网/真实 token/gated 仓库未执行（红线）。

| 编号 | 能力 | 状态 | 源码位置 | 约束/失败行为 | 可信度 |
|---|---|---|---|---|---|
| A01 | 编译期精选目录 models.json | 已实现 | catalog.rs:403；校验 :889 | deny_unknown_fields；非法即 Integrity、目录不可用 | 源码+数据实测 |
| A02 | 目录 lock（repo→commit） | 已实现 | catalog.rs:404,1183,1272 | 精确覆盖+40 hex，实测 34/34 | 已验证（脚本） |
| A03 | 目录/lock digest 身份 | 已实现 | catalog.rs:1174,1179 | SHA-256 标识内容，无签名 | 源码支持 |
| A04 | Release catalog 加载（planner bundle） | 已实现 | catalog.rs:1307,1413 | bundle≤2GiB 非符号链接；每包强制 HF+40 hex commit，否则整体拒绝 | 源码支持 |
| A05 | Explore 目录呈现 | 已实现 | catalog.rs:205；model_domains.rs:55 | 只读 overlay；未配置 500 | 源码支持 |
| A06 | 目录更新机制 | 部分实现 | catalog.rs:1195；catalog-tool main.rs:338 | 运行时零远程更新；离线推进 lock+人工提交+重构建+重打 bundle | 源码支持 |
| A07 | HF 远程搜索 | 已实现 | preview.rs:90,354 | 远程非本地索引；filter=gguf；limit 1–50；429→限流、非 2xx→Upstream | 源码支持 |
| A08 | 搜索缓存与粘贴引用解析 | 已实现 | preview.rs:325,354 | TTL 300s/256 条；凭据变更清缓存；支持 URL/hf: 引用解析 | 源码支持 |
| A09 | 仓库 check（架构/血统/推荐） | 已实现 | preview.rs:193,406 | 读远程 header 定架构不信 tag；推荐 30s 超时省略；并发 6 | 源码支持 |
| A10 | 仓库 resolve 不可变快照 | 已实现 | preview.rs:458,625,770；hugging_face.rs:20 | 结果须 40–64 hex commit；请求 commit 时严格相等；文件 LFS sha256 身份 | 源码支持 |
| A11 | 快照缓存（ETag/pinned） | 已实现 | preview.rs:727,2226 | 不可变 commit 直接服务；缓存键不含凭据作用域（见限制 3） | 源码支持 |
| A12 | HF 凭据配置（写入口） | 已实现 | api:1065；preview.rs:437；inventory.rs:1050 | write-only 无读回；空 token 400；不预检有效性 | 源码支持 |
| A13 | HF 凭据存储 | 部分实现 | inventory.rs:417,1041；server lib.rs:30 | 仅内存不落盘，重启丢失需上层重下发；环境/文件隐式凭据被隔离；日志掩码 | 源码支持 |
| A14 | 凭据权限粒度 | 部分实现 | api:302–396 | 单一 owner capability 无分级，删模型/写凭据/下载同权；未配置 capability 整组无鉴权（M1-03 属实复核） | 源码支持 |
| A15 | 凭据失效回退 | 已实现 | preview.rs:880,2129 | 401 静默降级匿名；5xx 重试 3 次；429 按 Retry-After 暂停 host；407 立即失败 | 源码支持 |
| A16 | 远程 header 预览 | 已实现 | preview.rs:972,1457,1985 | 强制不可变 revision+唯一相对组件；range 读 header 过引擎 parser | 源码支持 |
| A17 | 受限仓库缓存隔离 | 已实现 | inventory.rs:1019 | gated/private 按凭据作用域（token SHA-256）隔离 | 源码支持 |
| A18 | 本地模型配置注册 | 部分实现 | contracts:1333；inventory.rs:828,1423 | 整快照下发幂等回滚；校验弱：仅绝对路径+context>0，added.revision 不校验为 commit | 源码支持 |
| A19 | 本地发现扫描（五种根） | 已实现 | local_roots.rs:62；inventory.rs:1505 | HF cache/LM Studio/llama.cpp/Ollama/Folder；不可读跳过；并发≤8 | 源码支持 |
| A20 | 发现持续更新（watch/refresh） | 已实现 | custom_models.rs:1957,2189 | 文件监听+静默合并；失败降级周期扫描 | 源码支持 |
| A21 | 本地 GGUF 分类校验 | 已实现 | candidate_files.rs:215,263,431 | header 解析/架构/角色/分片完整性；不支持架构 withheld | 源码支持 |
| A22 | 本地 GGUF 来源/签名验证 | 未发现 | 全 models grep 无 | 无签名无来源证明（M1-01 A09 属实）；信任=文件位置+header+digest | 源码支持（缺失已核） |
| A23 | 元数据与版本/来源追踪 | 部分实现 | catalog.rs:643；preview.rs:625；lineage.rs | 目录/HF 强锁定+license/lab/intelligence provenance；血统声明式非验证式；本地无版本/来源 | 源码支持 |
| A24 | 已添加模型上游更新检查 | 已实现 | upstream_updates.rs:54,172 | 每 6h 查 main 移动+内容变化；仅 added 模型 | 源码支持 |
| A25 | 本地模型删除与 drafter 清理 | 已实现 | custom_models.rs:2200,2240 | 只删自有文件，外部永不触碰；prune refusal 检查 | 源码支持 |
| A26 | 候选管理入口 | 已实现（入口）/待核实（实现） | api:327–337；contracts:3263 | inspect/drafters/contexts/assess 齐全；server 实现 8,403 行细节见 C07–C09 | 源码支持 |
| A27 | Header 缓存与种子 bundle | 已实现 | header_cache.rs:41,111,123 | 内容寻址、512MiB、LRU、pin+grace、读校验 hash | 源码支持 |
| A28 | catalog-tool 离线工具链 | 已实现 | catalog-tool main.rs:38 | 子命令齐全；离线工具从环境读 HF_TOKEN（与服务隔离策略不同） | 源码支持 |
| A29 | Ollama pull HF 反查 | 已实现 | preview.rs:2155 | 按 SHA-256 匹配仓库文件并缓存 | 源码支持 |

## B. 下载、缓存、完整性、加载策略与淘汰（30 条）

测试口径：models 内测试引用 M1-03 实测 372/372（本轮未复跑）；api/server 测试本轮未执行。

特别核实：①续传是真 Range（download.rs:1418，测试断言 Range 头），但自有代码不验 206/Content-Range，靠超长检查+最终 hash 兜底，hf-hub 内部行为待核实。②校验是全文件 SHA-256 流式 hash 非采样；例外：已完成 blob 有终态检查点时信任检查点不重读。③检查点每 256MiB 落盘（sync 后原子发布），恢复截断到检查点，最多重下 <256MiB；取消不落最后检查点。④并发信号量默认 2 无配置入口，准入队列无界，占槽等仓库锁可降并发且不可取消。⑤删除三层引用保留+驻留门禁+跨进程 lease，外部文件永不删。⑥路径穿越防护齐全，残余纵深缺口见 B03。

| 编号 | 能力 | 状态 | 源码位置 | 约束/失败行为 | 可信度 |
|---|---|---|---|---|---|
| B01 | 下载 API start/list/cancel/acknowledge | 已实现 | api:340–350；contracts:3336 | 请求仅 model_id+part，不接受任意 URL | 高 |
| B02 | bundle 解析与去重 join | 已实现 | download_service.rs:377；download.rs:561 | 同包 join、取消后换新 operation | 高 |
| B03 | 包校验与路径穿越防护 | 部分实现 | validation.rs:84,268 | 拒 ../绝对/反斜杠；缺口：`.` 组件未拒、重复不归一化、仓库名 `--` 目录碰撞（纵深） | 高 |
| B04 | revision 解析与等价 main 回退 | 已实现 | download.rs:2357,2403 | 钉住 commit 严格相等；缺失回退 main 逐文件 size+sha256 等价 | 高 |
| B05 | Range 断点续传 | 部分实现 | download.rs:1391 | 真 Range；不验 206/Content-Range，hf-hub 内部待核实 | 中 |
| B06 | 重试/停滞超时/退避 | 已实现 | download.rs:36,41,1376 | 5 次、30s 停滞、退避 1/2/4/8s；429 不读 Retry-After；hash 不符不重试 | 高 |
| B07 | 并发上限与背压 | 部分实现 | inventory.rs:369,422；download.rs:1849 | 默认 2；队列无界无拒绝；占槽等锁不可取消 | 高 |
| B08 | 下载限速 | 未发现 | 全文检索无 | 仅并发+停滞超时间接限流 | 高 |
| B09 | 磁盘空间检查与预留 | 已实现 | download.rs:53；volume.rs:102 | batch 原子准入+每 chunk 复查；不足保 partial 可续 | 高 |
| B10 | 本地源复用（拷贝/克隆） | 已实现 | download.rs:750,1524,1643 | 仅 Sha256 身份；拷贝失败改 Hub 但先删 partial 丢续传进度 | 高 |
| B11 | 全文件完整性校验 | 已实现 | download.rs:324,1506 | 流式 SHA-256+size；hash 不符删 partial 不可重试 | 高 |
| B12 | 检查点与崩溃/断电恢复 | 部分实现 | download.rs:37,1782,1887 | 256MiB 检查点；损坏全丢重下；取消不落最后检查点 | 高 |
| B13 | 已完成 blob 恢复 | 部分实现 | download.rs:1816 | 有终态检查点不重 hash，事后篡改/位腐不发现 | 高 |
| B14 | snapshot 原子发布 | 已实现 | download.rs:1281,2020 | 暂存整发布+链接；非 unix 目录 sync 为空操作，Windows 耐久性弱 | 高 |
| B15 | 取消语义三分 | 部分实现 | download.rs:702；download_service.rs:767,1137 | 用户取消丢 partial、兄弟停/shutdown 保 partial；等锁时不即时结算 | 高 |
| B16 | acknowledge-failure | 已实现 | download_service.rs:1271 | 仅 Failed 可确认；不删 partial/记录；无直接单测 | 中 |
| B17 | 持久请求与重启 resume | 部分实现 | requested_downloads.rs；download_service.rs:342 | 只存意图、逐条容错、双进程合并；persist 失败仅告警；resume 单次尝试不重试；未确认失败重启自动重试 | 高 |
| B18 | store_runtime 装配/resume/shutdown | 已实现 | store_runtime.rs:124,443,562,818 | set_devices 下载不断流；set_root 拒绝活跃下载；强杀靠 B12+B17 | 中 |
| B19 | GGUF header 缓存 | 已实现 | header_cache.rs:202,374,494 | 内容寻址去重、seed、单飞；损坏即 miss | 高 |
| B20 | header 缓存淘汰 | 已实现 | header_cache.rs:41,561,574 | 512MiB LRU+pin+grace；pin 超界不淘汰（软界） | 高 |
| B21 | ModelCache 索引缓存 | 部分实现 | cache.rs:91 | evidence 键、64MiB 单文件；indexes 无淘汰/TTL/总量上限，只增不减 | 高 |
| B22 | 删除引用保留 | 已实现 | service.rs:40,282,373 | in_use/共享 blob 保留；外部来源一律 Unsupported | 高 |
| B23 | 驻留删除门禁与 readers lease | 已实现 | residency/mod.rs:1166；store_fs.rs:293 | Keep 拒绝已加载/Stop 先停；他进程 lease Busy 报 pid | 高 |
| B24 | drafter prune 与上游替换清理 | 已实现 | custom_models.rs:540,2249；upstream_updates.rs:354 | 复核后逐个删、Loaded 跳过 | 高 |
| B25 | 删除垃圾提交/清扫/空仓修剪 | 已实现 | store_fs.rs:81,524,614 | durable 垃圾记录、下一持锁者清扫；sweep 保 partial | 高 |
| B26 | 孤儿 partial/blob 周期 GC | 未发现 | 全文无 TTL/扫描 | 失败/遗忘 partial 永久占盘；与 B21 叠加磁盘无界 | 高 |
| B27 | 加载策略接口 | 已实现（接口） | download_service.rs:588；store_runtime.rs:1320 | 下载完成不自动驻留、触发 optimizer；idle 1h；内部正确性不在 B 范围 | 中 |
| B28 | 安装后周期完整性复验 | 未发现 | 无定时/加载前 rehash | 位腐/篡改下载后不发现，直到引擎报错 | 高 |
| B29 | 进度与状态投影 | 已实现 | download_service.rs:642,665,888 | 终态不回退、128 上限；速率全程均值 | 高 |
| B30 | 凭据使用与错误分类 | 已实现 | download.rs:2233,2568 | 401/403/404/429/407 分类；文件流凭据传递待核实 | 中 |

## C. Evaluation（21 条）

核心区分：①产品内准入/fit 评估纯 header 算术，不跑推理、不读权重、不开设备；②开发侧质量/性能评估真跑推理（约 59,550 行），但不进入产品决策链（service/web/cli 无 bench 结果消费方）。候选选择自动推荐、人工确认；下载不被 fit 拦截，加载被 verdict 拦截；结果无 TTL，靠身份键失效。

| 编号 | 能力 | 状态 | 源码位置 | 约束/失败行为 | 可信度 |
|---|---|---|---|---|---|
| C01 | 元数据准入评估 verdict | 已实现 | engine/assessment.rs:2395,833 | 只读 header；拒绝原因合并；部件不绑定只拒部件 | 高 |
| C02 | 上下文阶梯与 tight-fit | 已实现 | assessment.rs:778,901,953 | 原生→4K 阶梯，served floor 32,768；DoesNotFit 报 deficit | 高 |
| C03 | 解码速度估算 | 已实现（静态估算） | executor/assessment/estimate.rs:64 | 机器成本×解析模型，非实测该模型；精度待 3090Ti 对照 | 高（机制）/低（精度） |
| C04 | 机器成本测量 job | 已实现 | server/assessment/measurement.rs；executor_costs.rs:246 | 子进程隔离、hang 杀、退避 40s→1h、可抢占 | 高 |
| C05 | 自动评估池 | 已实现 | assessment/mod.rs:37,40,938 | 单目标 120s 截止、失败 Dropped 不重试、并发 8 | 高 |
| C06 | 评估持久化与失效 | 已实现 | models/cache.rs:20,191；assessor.rs:93 | evidence 键缓存；无 TTL，身份变即失效，孤儿不清理 | 高 |
| C07 | 候选评估路由 | 已实现 | api:1401,1425,1447；candidates.rs:1 | 未下载先评；版本逐个评估并发 6；本地扫描深度 2/512 文件 | 高 |
| C08 | 推荐版本自动规则 | 已实现 | candidates.rs:6769,6882 | 能装→工作上下文 64K→达 10 tok/s 中最大；UI 预选人工可改 | 高 |
| C09 | Drafter 候选与推荐 | 已实现 | candidates.rs:1053,5970 | 被拒/自填永不推荐；enrichment 退避 300s→6h | 高 |
| C10 | 加载准入联动 | 已实现 | residency/controller.rs:227,529 | 等 verdict ≤600s；DoesNotFit 替换前拒绝；Unassessed 放行全上下文 | 高 |
| C11 | 下载联动 | 部分实现 | assessor.rs:4；start 路径无 fit 检查 | 评估只展示/推荐，不拦截下载 | 中 |
| C12 | 目录 intelligence 分 | 已实现（外部数据） | catalog.rs:523,569 | Epoch ECI provenance；只展示不参与推荐规则 | 高 |
| C13 | kernel-formation 目录枚举 | 已实现 | kernel-formation/main.rs:22；catalog_kernels.rs:30 | 受支持模型 unsupported→formation 失败（发布门禁） | 高 |
| C14 | magnitude-assess CLI | 已实现 | engine/src/bin/magnitude-assess.rs | 测机器+header 评估+JSON | 高 |
| C15 | bench 多引擎 serving 基准 | 已实现（开发侧） | evaluation/bench/runner.py:71 | 7 引擎配置真 serving；TTFT/时延/tok/s；超时不进速率进分母 | 高 |
| C16 | fixtures 质量打分 | 部分实现 | fixtures/validation.py；bench/report.py:94 | 仅 retrieve/tools 真打分（非官方分）；code 不执行不判对错 | 高 |
| C17 | harness 进程内评估 | 已实现（开发侧） | evaluation/harness/src/main.rs | render/time/logits/draft/prepare/memory | 高 |
| C18 | references KL 保真度 | 已实现（开发侧） | references/cli.py；checks.py；cache.py | 判引擎算得对不对；需 torch；缓存身份键失效 | 高 |
| C19 | rig 编排/门禁/AB/结果存储 | 已实现（开发侧） | rig/instruments/__init__.py:111；gate.py；ab.py；store.py | 12 仪器；结果存 evaluation/results/ 不入库 | 高 |
| C20 | 产品内质量评估驱动选择 | 未发现 | 全仓 grep 无消费方 | 无自动 benchmark 回填、无按实测换 quant/drafter 闭环 | 中高 |
| C21 | 评估过期/复测策略 | 部分实现 | C06 身份失效；ledger.py 仅测试 stale | 机器漂移不改身份则旧估算长期沿用；无周期复测 | 中高 |

## 测试证据（实测与引用分开）

- 本轮实测：目录数据脚本核对（15/46/34/11/9，lock 精确覆盖）；Python smoke 直跑 bench/report.py summarize，合成记录 exact/field accuracy=0.5、eligible=1/2、decode 50 tok/s，与规格一致。
- 引用 M1-03 实测（本轮未复跑）：models 372/372、catalog-tool 12/12。
- 未执行：真实 HF 联网/真实 token/gated 仓库/大模型下载（红线）；Python 测试 542 个（bench 77+fixtures 34+rig 309+references 122）本机无 uv/pydantic/pytest 未跑；Rust assessment 测试两次编译超时（280s+850s）无结果，不冒充通过；api/server 测试本轮未执行。CI 不跑本轮范围测试。

## 限制与未解决问题（最大缺口）

1. **磁盘无界增长**（B21+B26）：indexes 无淘汰、孤儿 partial/blob 无 GC，长跑占用无界，靠用户删模型/手动清。
2. **完整性盲区**（B13+B28+A22）：终态检查点信任+安装后不复验+本地无签名，篡改/位腐不被发现；检查点无签名与 partial 同目录，属本地信任模型。
3. **质量闭环缺失**（C20+C16）：开发侧评估约 6 万行与产品决策零联动；code fixture 不判对错不能当代码质量信号。
4. **权限与配置校验**（A14+A18）：单一 capability 同权/可无鉴权；added.revision 配置层不校验 commit，扫描根任意绝对路径。
5. **恢复尽力而为**（B12+B17）：取消不落检查点（最多重下 256MiB）、resume 单次尝试、persist 失败静默、未确认失败重启自动重试是否符合预期待确认。
6. **速度估算精度待核实**（C03/C08）：推荐质量全押解析估算，需 3090Ti bench 实测对照；评估失败放行加载（C10）与下载不拦截（C11）为可用性取舍，待确认是否预期。
7. 待核实：hf-hub Range 206 校验与文件流凭据传递；A11 快照缓存键无凭据作用域；Windows 目录 sync 缺失耐久性；A26 server 候选实现细节（C07–C09 已部分覆盖）。

## 建议（审计建议，非已批准工程）

- 给 indexes 与孤儿 partial/blob 加有界 GC（TTL/总量上限/引用扫描），先出只读盘点报告再删。
- 安装后完整性：加载前抽样或全文件 rehash 可选档，至少终态检查点加签名或与 blob 分离存储。
- validate_local_models 补 revision commit 格式与引用存在性；快照缓存键纳入凭据作用域与 A17 对齐。
- 3090Ti 到货后用 bench 实测对照 C03 估算，校准 C08 推荐阈值；评估是否把实测速度回填产品（C20 闭环）由志鹏定路线。

## 进度账本

| 轮次 | 状态 | 备注 |
|---|---|---|
| M1-01 Inference Engine | 完成 | 57 条 |
| M1-02 Seismic | 完成 | 34 条 |
| M1-03 Service/API | 完成 | 91 条 |
| M1-04 Daemon/Worker | 完成 | 80 条 |
| M1-05 Agent/Skills/Memory | 完成 | 70 条 |
| M1-06 模型目录/下载/Evaluation | **完成（本文件）** | 80 条：已实现 58、部分 16、未发现 5、待核实 1 |
| M1-07 硬件监控与资源管理 | 未开始 | 下一轮唯一接续任务 |
| M1-08 CLI/Web/Desktop | 未开始 | — |
| M1-09 自我优化与受控进化 | 未开始 | C17/C19 仅记证据，结论留该轮 |

累计（M1-01 至 M1-06，按修正口径）：412 条，已实现 266、部分 96、未发现 47、待核实 3。

下一轮唯一接续任务：**M1-07 硬件监控与资源管理审计**（GPU 发现、显存/CPU/内存统计、设备拓扑、资源预算、Instance/Worker 生命周期交界、资源竞争、调度优先级、设备健康状态；M1-02 已记无温度/功耗/利用率监控、拓扑启发式推断，本轮逐项核实）。


## 统计勘误（2026-12-15）

A26 的能力定义为“候选管理入口”。inspect/drafters/contexts/assess 入口已存在，但该条原文同时将底层实现标为待核实，因此 A26 整条仍计为待核实，不得仅凭入口存在将整条改判为已实现。A 节逐条表状态计数为已实现 22、部分实现 5、未发现 1、待核实 1；原摘要 21/6/1/1 的已实现与部分实现各差 1。原记录没有指出具体哪一条造成这项差异，因此不擅自修改其他条目状态。按逐条表复算，本轮总计为 **80 条：已实现 58、部分实现 16、未发现 5、待核实 1**。C07–C09 的限定和缺口继续有效。累计勘误见 `M1-COUNT-RECONCILIATION.md`。
