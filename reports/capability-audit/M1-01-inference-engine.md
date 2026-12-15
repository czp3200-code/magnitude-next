# M1-01 Inference Engine 能力审计记录

- 审计日期：2026-12-13
- 审计性质：只读源码审计 + 窄范围实测。未改生产源码、未建/删/切分支、未推 GitHub。
- 证据标准：源码存在 ≠ 功能完整；测试存在 ≠ 通过；接口存在 ≠ 端到端可用；文档声称 ≠ 实现。不确定标待核实。

## 0. 基线核实（2026-12-13 实查，非历史快照）

| 项 | 结果 |
|---|---|
| 仓库 | czp3200-code/magnitude-next |
| 云端分支 fix/p3-reactor-teardown-lifecycle HEAD | `9113db68602e9532b4134aded655bb80335718ea`（GitHub API 实查） |
| 本地克隆 HEAD / 分支 | 同上 `9113db686`，工作区干净 |
| 云端 main HEAD | `9f213694aca81dc14a5ed0c1ae740ff87e032c74` |
| CI | Phase A-2 production Rust validation 在 `9113db686` 上 completed / success |
| CI 覆盖范围（重要） | 该 workflow 只跑 `cargo check/test -p seismic-cuda -p seismic-runtime`，**不覆盖 magnitude-engine 及 engine 子 crate 的测试**。CI 绿不能作为 Engine 测试通过的证据 |
| 证据提交 SHA | 本记录全部结论对应 `9113db68602e9532b4134aded655bb80335718ea` |
| 审计机 | Linux VM，无 GPU，约 7.8 GB RAM；3090Ti 未到货。物理 GPU 路径未验证 |

## 1. 实际模块结构

Engine 位于 `inference/engine/`，主 crate `magnitude-engine`（`engine/Cargo.toml`），
`engine/src/lib.rs` 自述为绑定层：host resolution、只读 load preview、numerical worker
及其协议；artifacts / families / execution / generation / scheduling / chat / templates
由子 crate 拥有。子 crate 与规模（.rs 文件数 / 行数，2026-12-13 实测）：

| 子目录 | 职责（据源码） | .rs / 行 |
|---|---|---|
| `src/`（magnitude-engine 本体） | host、composition、execution、worker 协议、chat/generation/inputs 绑定、assessment、telemetry | 29 / 36,511 |
| `executor/` | 设备执行域、图密封、权重导入、operation 提交 | 327 / 452,453 |
| `kernels/` + `kernels-bundle/` + `kernels-contracts/` + `kernels-cpu/` + `line-kernels/` | 内核与契约 | 240 / 约 117,000 |
| `families/` | 11 个 target family + contracts/common/registry + qwen 共享库 + dflash | 93 / 38,292 |
| `generation/` | 请求级生成状态机、sampling shaping、约束 | 17 / 22,899 |
| `cost-model/` | 规划定价（本轮未深审） | 16 / 19,121 |
| `state/` | KV/history/bank 状态、checkpoint/fork | 8 / 15,626 |
| `scheduler/` | Owner、policy、prefix cache、publication | 13 / 14,080 |
| `serving/` | Chat/Responses/Anthropic 协议面、SSE | 12 / 10,754 |
| `chat/` | tokenizer 适配、template bundle、preparation | 26 / 10,138 |
| `artifacts/` | GGUF 解析、package、identity | 20 / 9,476 |
| `grammar/` | GBNF→约束解码 | 13 / 5,936 |
| `templates/` | vendored llama.cpp C++ Jinja + 解析器 | 8 / 3,766（另 native/ C++） |
| `batching/` | batch 打包与 launch class | 8 / 3,051 |
| `cli/`、`source-identity/` | CLI 入口、构建身份 | 2 / 1,071 |

Engine 直接依赖的 Seismic crate：`seismic`（api）、`seismic-collectives`、
`seismic-io`、`seismic-threads`（`engine/Cargo.toml:34-37`）。
文档 `inference/docs/engine/` 共 7 篇（overview/models/chat/generation/inputs/
scheduling/state），本审计仅作线索；已发现至少一处与源码不符（见 A02）。

## 2. 核心调用链（端到端）

```
service/server residency（lease/进程管理）
  → worker 子进程 serve_worker（stdio framed + postcard；或进程内 channel 双形态）
    → Load：Package::open（GGUF）→ families::recognize → family.inspect → ModelDefinition
            → tokenizer（GGUF payload→BPE profile）+ template bundle inspect
            → execution::load_native_domain → 设备选择（Seismic）→ 规划/封图/权重导入
            → ExecutorDomain::new
    → Admit：serving 协议层 → chat preparation（模板渲染→tokenize→grammar 编译）
            → Generation::from_seed → scheduler Owner::admit（逻辑准入）
    → 每轮：policy select（phase 二选一）→ Generation::start_round
            → scheduler group 合并 launch → ExecutorDomain::reserve/submit_*
            → flight completion → reconcile → commit/abandon/fail
            → PublicationQueue（credit 背压）→ worker session → SSE/聚合响应
    → 终止：stop/cancel（四路）→ retire → domain.close 释放状态
    → Shutdown：drain → settle → Unloaded；换模型 = 停旧 worker、起新进程
```

## 3. 能力清单总览

共 **57** 条独立记录（A01–A16 模型发现/结构/tokenizer/template；
B01–B23 executor/generation/sampling/scheduler/batching/cancel；
C01–C18 state/worker 生命周期/异常释放/边界/可观测性）：

| 实现状态 | 条数 |
|---|---|
| 已实现 | 49 |
| 部分实现 | 6（A08、A09、B17、B18、C10、C18） |
| 未发现 | 2（A02 非 GGUF 格式、B23 请求超时） |
| 待核实（整条） | 0；但多条含待核实子项，见各条与第 6 节 |

另有子项级「未发现」：checkpoint/KV/prefix-cache 落盘、worker 内热切换模型、
崩溃自动重启/请求重放、用户 priority、logprobs/logit_bias、n>1、lazy grammar、
SentencePiece unigram/WordPiece/tokenizer.json、OTel metrics、
`BankComponent::PositionRing` 实现、service api/contracts 直连 Engine。

测试状态口径：除第 5 节实测的 scheduler/templates 外，其余记录的测试状态均为
**未执行**（仅确认存在）。结论可信度：已验证 = 本轮实测通过；源码支持 = 静态
调用链证据；文档描述 = 仅文档声称；待核实 = 证据不足。

---

## 4. 能力记录

路径相对仓库根（`inference/engine/` 开头者省略重复时已注明）；行号为基线 SHA 下约数。
每条字段：领域｜状态｜源码｜调用链｜测试（位置；状态）｜约束/失败｜可信度。证据提交均为基线 SHA。

### A. 模型发现与解析、模型结构与 Tokenizer、Prompt 与 Chat Template

**A01 GGUF 容器解析**｜模型管理｜已实现｜`artifacts/src/gguf/walk.rs:236 walk()`（magic、版本仅 2|3）、`gguf.rs:987 Directory/:1036 read_directory/:1107 inspect_header`｜service/models `read_local`→`inspect_header`→`walk`→`Directory`｜`artifacts/tests/artifacts.rs:104,157,233` + walk 内 14 单测；未执行｜header 上限 256 MiB；大端可解析但执行拒绝；非 GGUF/坏版本/截断均类型化报错，未知 tensor type 保留其余 directory｜源码支持

**A02 非 GGUF 格式（safetensors/MLX/ONNX/PyTorch）**｜模型管理｜**未发现**｜engine 内无解析代码与依赖；safetensors 仅出现在 service 拒绝路径（`service/models/src/local_roots.rs:583`、`preview.rs:2116`）；conversion 的 safetensors 是 Python 转换工具依赖｜本地发现标记 unsupported 并给原因，不静默跳过｜`local_roots.rs:1355` 拒绝用例；未执行｜**与 `docs/engine/models.md:21,38` 声称的 "GGUF and MLX/Safetensors adapters" 不符——文档超前于源码**｜源码支持（全仓 grep）

**A03 Split GGUF 分片合并**｜模型管理｜已实现｜`gguf.rs:1278 resolve_shard_paths/:1330 merge/:1585 GgufArtifact::open_shards`，`error.rs:5 SplitError` 9 变体｜`Package::open_target_shards`→`open_shards`→单一 Directory｜`artifacts/tests/artifacts.rs` split 两用例 + gguf 内 4 单测；未执行｜首分片命名规则、各分片 version/byte_order/alignment 一致、tensor 名不重复、计数校验，失败逐项命名｜源码支持

**A04 Package 组装（target+projector+draft）**｜模型管理｜已实现｜`artifacts/src/package.rs:289 Package/:303 open`（自动发现唯一 `mmproj-*.gguf`）`/:385 open_manifest/:428 with_draft`｜host `interpret`←resolve；open 时抽 Tokenizer/Template payload｜package 内单测 + `artifacts.rs:173`；未执行｜三组件须不同底层文件（dev+ino 比对）；多 mmproj→Ambiguous；projector/draft 绑不上降级纯文本/无 draft 并保留原因，不拖垮 target｜源码支持

**A05 Family 注册表与架构识别**｜模型｜已实现｜`families/registry/src/lib.rs:22 FAMILIES`（11 family）、`src/families.rs:54 recognize()`｜host/worker/assessment→`recognize`→按 `general.architecture` 恰好一命中｜`src/families.rs:111,120,146`；未执行｜注册：qwen35(+moe)、qwen4exp、llama、nemotron_h_moe、lfm2(+moe)/lfm3、gemma4、muse-glimmer、deepseek41、glm5-next、inkling2(+loop)、ergo，共 15 target 架构；`families/qwen` 是共享库非 family，`dflash` 是 draft 专用；零命中命名该架构（如 qwen3 不识别）；withheld 机制存在但无 family 启用，service 测试夹具声称 deepseek41 withheld 与生产不一致（待核实是否过期）｜源码支持

**A06 Family 契约与 ModelDefinition**｜模型｜已实现｜`families/contracts/src/family.rs:84 trait ModelFamily`、`contracts/src/lib.rs:1388 ModelDefinition`、`decoder.rs:1885 Decoder`｜recognize→`family.inspect`（11 family 均有 inspect_components）→纯数据 definition（serde 跨 worker wire）｜`families/common/tests/catalog_definitions.rs` + 各 family `tests/interpretation.rs`；未执行｜vision 宽度须等于 decoder hidden；失败 `FamilyError{reasons}` 非空｜源码支持

**A07 严格 header 解释**｜模型｜已实现｜`families/common/src/metadata.rs:69 Metadata`（finish 拒绝未读 `<arch>.*` 键）、`tensors.rs:21 Tensors`（finish 要求每 tensor 被绑定）｜family inspect 内调用｜`common/tests/header_errors.rs` 三用例；未执行｜未知 arch 键/未绑定 tensor 全部列出报错；8 family 支持 vision、llama/ergo 无 projector、deepseek41 projector 未解释降级纯文本｜源码支持

**A08 量化/权重编码**｜模型｜**部分实现**（解析层已实现，执行层待核实）｜`inference/ggml/src/lib.rs:11 Encoding` 36 种 ggml type，pinned llama.cpp `cd959bae`｜family 绑定只验名字/shape（NVFP4/F8E4M3 companion scale 例外严格校验）；可执行集由 executor/planning 以 `UnsupportedReason::WeightTypes` 拒绝，本轮未逐项核实 kernel 可执行集｜`artifacts/tests/artifacts.rs` encoding 审计用例；未执行｜源码注释明示「能解析目录 ≠ 后端能解码」；未知 type id 保留 directory 供分类｜源码支持（解析）/待核实（执行）

**A09 模型元数据与来源/版本追踪**｜模型管理｜**部分实现**｜engine 内 `ArtifactIdentity` 仅进程内计数器（注释明示不证明内容、不得作持久缓存键）；service 层 header SHA-256 + 内容采样 digest + base_models；catalog 锁定 repository+revision+lock digest｜service inspection / catalog headers｜`service/models/src/gguf.rs:1485`；未执行｜本地任意 GGUF 无签名/来源验证，自述字段照单全收；engine 加载不做全文件 hash｜源码支持

**A10 本地模型发现**｜模型管理/服务｜已实现｜`service/models/src/local_roots.rs`（HF cache/LM Studio/llama.cpp cache/Ollama 四布局）、`candidate_files.rs:178` 角色由 header 决定｜扫描→header-only inspect→classify→与 engine 注入的架构集比对（service 不自持架构表）｜candidate_files/local_roots 多用例；未执行｜只认 `.gguf` 扩展名入候选；未知架构列为 unsupported 不隐藏｜源码支持

**A11 Tokenizer 适配（GGUF→BPE profile）**｜模型｜已实现（仅 BPE 系）｜`chat/src/artifacts.rs:442 gguf_byte_bpe()/:124 Profile::select`｜payload 抽取→(model,pre) 精确匹配 profile（qwen35/qwen4、lfm2/llama-bpe、glm4/glm5、minicpm5、joyai-llm、llama4/inkling2/gpt-4o、pixtral/tekken、gemma4/ergo metaspace）｜artifacts 内 6 单测 + `chat/tests/real_tokenizer.rs` 与原 tokenizer.json token-exact 对照；未执行｜SentencePiece unigram/WordPiece/独立 tokenizer.json 未发现；未知 tokenizer 键一律拒绝；EOS 必填｜源码支持

**A12 Tokenizer 运行时 encode/decode**｜模型｜已实现｜外部 crate `tokenizers =0.22.2`（BPE 内核）+ 自研外壳 `chat/src/tokenizer.rs`（双 encoder、256 字节全覆盖校验、增量 UTF-8 解码、identity=SHA-256）｜host 构造并校验词表与 decoder 一致→preparation encode｜`chat/tests/preparation.rs` 等；未执行｜无 unk 兜底；词表不自洽拒绝构造｜源码支持

**A13 Chat template 来源与选择**｜服务｜已实现（engine 暴露面窄于 chat crate）｜`artifacts/src/payload.rs:50 TemplatePayload`、`chat/src/templates.rs:124 TemplateBundle`（必须有声明 default，不发明兜底）｜GGUF `tokenizer.chat_template[.name]`→bundle→prepare｜templates 内单测；未执行｜无模板即拒绝加载；variant/override 仅 chat crate 内部，engine 公共路径恒用 default selection｜源码支持

**A14 Chat template 引擎**｜服务｜已实现｜vendored llama.cpp C++ Jinja（revision `930e2fa`，41 个本地补丁），`templates/src/native.rs` 唯一 unsafe 层，build.rs cc 静态编译｜`TemplateBundle::prepare`→native prepare→prompt+grammar(GBNF)+parser 一体产出｜`templates/tests/{jinja 15,families 8,native 13,...}` 含 25 个真实模型模板；**本轮实测 templates 全 crate 50 通过（见第 5 节）**｜grammar 须 GBNF 非 lazy；schema 不可精确表达处放宽并记录 Relaxation｜**已验证（templates crate 测试）**+源码支持

**A15 Prompt 组装**｜服务/模型｜已实现｜`chat/src/request.rs:192 ChatInput`、`chat/src/preparation.rs:65 PreparedChat::prepare`、`src/chat/operations.rs:57 prepare/:121 count_tokens/:140 apply_template`｜render→encode→grammar 编译→family input_adapter→PreparedModelInput｜`chat/tests/preparation.rs` 14 用例；未执行｜0 token 拒绝；raw grammar 与 tools/JSON 互斥；计数与生成共用渲染路径｜源码支持

**A16 Template 检查与指纹**｜可观测性/服务｜已实现｜`chat/src/templates.rs:582 TemplateInspection/:614 inspect_cached`（单飞 LRU）、fingerprint v4｜host 加载即 inspect，失败拒绝；model_properties 对外报能力｜并发 inspect 单测；未执行｜等指纹承诺渲染/解析等价（注释承诺，未独立验证）｜源码支持

### B. Executor 初始化、Generation、Sampling、Scheduler、Batching、Cancellation

**B01 设备选择**｜计算｜已实现｜`executor/src/platform/selection.rs:27 DeviceRequest/:150 select`、`qualification.rs:153 select_device/:269 open_selected`｜composition→execution `load_native_domain`→`open_selected`→`seismic::Devices::open_in`（Seismic 拥有发现/执行，executor 只做模型侧策略）｜selection 内 8 + qualification 内 2 单测；未执行｜自动顺序 Metal>CUDA>Vulkan>CPU，离散 GPU 优先，排除软件 Vulkan；精确 selector 不替代；无设备报错带逐台原因；Planned 路径被 phase-one 门拒绝｜源码支持

**B02 ExecutorDomain 构造（单设备）**｜计算/资源管理｜已实现｜`executor/src/domain/mod.rs:916 ExecutorDomain/:2074 new`、`src/execution.rs:3465 assemble_domain`｜prepare（选/开设备、规划、attest）→seal_graphs→import_target→assemble→new｜executor/tests + domain 单测；未执行｜构造前完成规划/封图/权重驻留；不一致不变量 panic；容量短缺类型化报错；多设备 mesh 路径待核实（未深审）｜源码支持

**B03 操作模型**｜计算｜已实现｜`executor/src/operation.rs:152 WorkKind{Prefill,Replay,Decode,Verify}/:625 Operation{Forward,Head,Encode}`，提交 `domain/mod.rs:3619 reserve`｜scheduler 选轮→group 按 shares_launch 合并→submit_group→reserve→flight wake→reconcile｜scheduler domain 单测 + `executor/tests/submission.rs`；未执行｜reserve 拒绝退回 bindings 可重试；容量消失升级 Invariant｜源码支持

**B04 请求级生成状态机**｜计算｜已实现｜`generation/src/lib.rs:337 Generation/:667 start_round/:213 FinishReason`｜serving→chat session→seed→`Generation::from_seed`（组合 grammar/stop/suppressed/reasoning budget）→Owner::admit→每轮 start_round→executor→reconcile commit/abandon/fail｜`generation/tests/generation.rs` 56 测试；未执行｜输入校验齐全；drafter 绑不上降级 Plain 保留历史；Interrupted abandon 重跑输出确定｜源码支持

**B05 Prefill 分块**｜计算｜已实现｜`generation/src/lib.rs plan_round`、`scheduler/src/owner.rs:3072 select`｜未驻留/未到 prompt 末尾→Prefill phase；预算在选中请求间均分；chunk 收尾行选首 token｜generation 测试 3 用例；未执行｜prefill 与 decode 同轮不混；长 prompt chain 独占续跑；内存不足等待或抢占后 Replay｜源码支持

**B06 Decode/Verify/Front/Forced**｜计算｜已实现｜`generation/src/round.rs:231 pass`、`method.rs:8 MethodChoice{Plain,Mtp,DFlash}`、acceptance 前缀接受｜plan 给 Propose→method 提议（MTP/DFlash 草稿）→Forward verify；grammar forced 走 Forced run；front 行永不接受｜generation 测试多用例；未执行｜decode 默认 32 token/轮（上限 256）；发布受 credit/max_tokens/context 三重界；非有限 draft 选择使请求 Failed｜源码支持

**B07 流式生成与背压**｜服务｜已实现｜`serving/src/source.rs:109 generate`（drop stream 即取消）、`serving/src/chat.rs:1847 stream_chat` SSE、`scheduler/src/publication.rs PublicationQueue` 有界有序｜round commit→output 队列→credit 门控→SSE chunk；非流式 collect 聚合｜`serving/src/tests.rs` 80 测试 + publication 单测；未执行｜消费者慢停在 AwaitingCredit 不阻塞同轮他人；恰一终局事件；Responses/Anthropic 流式细节仅确认 SSE 存在（可信度中）｜源码支持

**B08 终止条件**｜计算/服务｜已实现｜`generation/src/controls.rs Controlled`、`serving/src/chat.rs:1661 stops()`、ignore_eos→Suppress｜stop 字符串去重校验；**Responses 不支持 stop 字符串**；n!=1 拒绝；logprobs/logit_bias/best_of 未发现｜generation 测试多用例；未执行｜源码支持

**B09 temperature**｜计算｜已实现｜serving 校验 [0,2] 默认 1.0，=0→Greedy；经 SelectSpec→batching 打包→设备 shape_rows kernel｜未执行（设备 kernel 内部语义未逐行审，参数链可信度高、数值语义中）｜源码支持
**B10 top_k**｜计算｜已实现｜默认 20（serving 层），0=不截断，上限 1<<24｜未执行｜源码支持
**B11 top_p**｜计算｜已实现｜默认 0.95，校验 (0,1]；qualification glue 有截断用例｜未执行｜源码支持
**B12 min_p**｜计算｜已实现（仅 Chat 可设）｜默认 0，校验 [0,1]｜未执行｜源码支持
**B13 三种惩罚**｜计算｜已实现｜repetition 默认 1.0、presence/frequency 默认 0（serving 校验 [-2,2]）；**惩罚历史只取最近 64 token**（`generation/src/shaping.rs:5 HISTORY_WIDTH=64`），更早不计｜shaping 单测；未执行｜源码支持
**B14 seed 与 Greedy/Categorical**｜计算｜已实现｜seed u64 随行带 position+domain 入 Draw，同 seed+position 确定；未给/负 seed 随机生成｜worker execution 单测；未执行｜源码支持

**B15 Grammar/约束解码**｜计算｜已实现｜`grammar/src/lib.rs:103 compile`（GBNF→llguidance Lark）、`constraint.rs:12 GrammarConstraint`｜serving response_format{grammar|json_schema}→编译缓存→bind→每行 mask/forced/stage 校验｜`grammar/src/tests.rs` 15 测试；未执行｜自定义 grammar 不与工具/JSON 约束叠加；lazy grammar 未发现（恒 false）；JSON Schema best-effort 近似｜源码支持

**B16 调度策略**｜资源管理｜已实现｜`scheduler/src/policy.rs:110 Scheduler/:132 select`｜每轮单 phase；prefill/decode 按 decode_share（默认 0.5）时间份额公平记债；同 phase 优先级=等待时长+locality 项，平局确定性、无饥饿｜`scheduler/tests/policy.rs` 5 测试；未执行（policy 集成测试本轮未跑，scheduler lib 实测见第 5 节）｜**用户可设 priority 未发现**｜源码支持

**B17 Continuous batching**｜计算/资源管理｜**部分实现**｜每轮从全部 ready 请求重选组批、新请求下轮可加入、完成即退出、多请求共享 launch——迭代级组批已实现；但 prefill/decode 不在同一 launch 混批、同一时刻仅一个物理 batch 在飞（Pipeline Idle/InFlight 二态）｜policy/owner 测试；未执行｜与 vLLM 式 chunked-prefill 混批不同，源码无 "continuous batching" 一词｜源码支持

**B18 并发上限**｜资源管理｜**部分实现**（无请求数上限，靠资源界）｜select 无数量截断、admit 无计数拒绝；实际界：decode/prefill token 预算、selection_bound、launch rows≤4096 类阶梯、驻留内存界、mailbox/publication 有界｜`selection_has_no_request_count_limit`（300 请求全选）；未执行｜超界排队等待不报错；单请求 context 超内存才失败｜源码支持

**B19 抢占**｜资源管理｜已实现（仅内存驱动）｜`scheduler/src/owner.rs:4745 evict/:4900 preempt`｜内存 relief 时 cache 先让、再按价值抢占可驱逐请求；保留已接受历史，preemption_debt 补偿优先级，恢复靠 prefix cache 或 Replay｜owner/generation 测试；未执行｜无时间片/优先级抢占｜源码支持

**B20 Batching 打包校验**｜计算｜已实现｜`batching/src/target.rs:9 ValidatedTargetBatch`、`classes.rs LaunchClass`（行类阶梯）｜slot 按 scheduler 序打包、行序不变；超界构造不出 batch｜batching 内 27 测试；未执行｜源码支持

**B21 取消触发**｜服务｜已实现｜四路汇一：HTTP 断开 drop stream、PublicationReceiver drop 预留 wake、admission Call drop、host 显式 Cancel 协议消息｜serving/publication/worker 测试；未执行｜cancel（无终局送达）与 stop（有序终局）双入口；worker 关闭等在飞 flight｜源码支持

**B22 取消状态清理**｜资源管理｜已实现｜`scheduler/src/owner.rs:1715 cancel/:4710 retire`、`generation/src/lib.rs:1904 cancel`｜在飞轮作废不提交不发布（不中断设备已提交 kernel）；retire 释放 executor 状态、失效失败 prefix、唤醒等内存者；重复 cancel 不双结算｜generation/owner 测试；未执行｜未知 id cancel 为 no-op｜源码支持

**B23 请求超时**｜服务｜**未发现**｜serving/scheduler/generation/chat/worker 内无 per-request deadline；长生成只能靠 max_tokens/context、客户端断开、worker 关闭；排队等内存无超时淘汰｜scoped grep 证据｜源码支持

### C. State/Checkpoint/Fork、Worker 生命周期、异常与释放、边界、可观测性

**C01 KV/history 结构**｜资源管理｜已实现｜`engine/state/src/domain.rs:17 HistoryDomainKind{Token,Window,Block,Shared}`、`state/src/lib.rs:1459 StateStore`（分页 slab+Arena 引用计数）、`codec.rs` KV codec 三种（dense/affine-k8v4/rotated-k4v4）｜StateStore::new→create→advance begin/commit/abort｜domain_tests 24 + codec 6 + `engine/tests/state.rs` 10；未执行｜单线程 confined；`BankComponent::PositionRing` 仅 interface、显式报错（实现未发现）｜源码支持

**C02 Checkpoint**｜资源管理｜已实现（内存内）；**持久化落盘未发现**｜`state/src/lib.rs:3057 SequenceState::checkpoint()` 零拷贝克隆引用计数 snapshot｜state crate 全无 fs/serde/postcard；worker 协议无 checkpoint 消息——进程死即丢｜domain_tests checkpoint 用例；未执行｜源码支持

**C03 Fork/分支会话**｜资源管理｜已实现｜`state/src/lib.rs:3172 fork()/:3188 fork_at`（interior fork）、mesh 版 + 事务式分支 commit/abort｜interior fork 限纯 causal KV/Window、无 recurrent bank/tape；sibling 尾页冲突须搬页｜domain_tests/mesh 测试；未执行｜源码支持

**C04 Prefix cache 复用**｜资源管理｜已实现（缓存本体在 scheduler，本轮确认接线）｜serving 定 partition（cache_salt）→session PrefixRetention→协议 Admission.retention→worker admit；sharded 走 lookup→fork_at、miss 驱逐重试｜`engine/tests/prefix_cache.rs` 12 测试 + execution/serving 用例；未执行｜最小命中 64 token；partition 隔离；内存缓存不落盘；scheduler 驱逐策略细节待核实（可信度中）｜源码支持

**C05 Tentative advance/投机回滚**｜计算｜已实现｜`state/src/advance.rs:50 OwnedStateAdvance` 三段（committed/acceptable/front）、部分接受 commit、abort 恢复；mesh 多 rank 原子 unwind｜advance 9 + mesh 10 测试；未执行｜begin 失败返回原状态；容量错误可重试｜源码支持

**C06 State 资源增减**｜资源管理｜已实现｜`state/src/lib.rs:1521 StoreBindings::provision/shrink`（唯一绑定权不可克隆）｜provision 拒绝不发布 tentative backing；shrink 字节归 OS｜lib 内 51 测试；未执行｜源码支持

**C07 Worker 进程模型与协议**｜服务｜已实现｜`src/worker/mod.rs:120 serve_worker`（Hello build 校验→Load/Prepare/Measure）、`transport.rs` u32 帧+postcard（上限 1 GiB）、`protocol.rs` Host/Worker 消息集｜service `run_inference_worker`→serve_worker→load→Session 三线程；进程内 channel 与子进程 stdio 双形态｜transport/protocol 单测 + `engine/tests/worker_parity.rs`（harness=false）；未执行｜一 worker 一模型；输出 credit 流控；build 不一致拒绝｜源码支持

**C08 模型加载分工**｜模型管理｜已实现｜`src/worker/preparation.rs:237 load_prepared`（试载→缺 tuning record 则独立 Prepare 进程搜索→正式载入）、`composition.rs:334 load_in_process`｜Prepare 未完降级 canonical defaults 不 fail；Prepare 进程无法证明结束则 fail（防共享设备）｜preparation 9 测试；未执行｜源码支持

**C09 模型卸载/切换**｜模型管理｜已实现（切换在 service residency 层；**worker 内热切换未发现**）｜Shutdown→drain（上限 1500ms）→settle→Unloaded；service residency lease/FIFO replacement/idle release/退休证明、优雅关停超时强杀｜controller/supervisor/residency 测试 + `residency_lifecycle.rs`；未执行｜换模型=停旧进程起新进程｜源码支持

**C10 崩溃恢复**｜服务｜**部分实现**（检测+隔离+退休证明已实现；自动重启/请求重放/状态恢复未发现）｜client 发现流结束终结全部请求；service 持 device hold 至证明 retired；supervisor 明示 "Nothing reloads"，下次 acquire 才重载；在飞请求 terminal Failed 不重放；cache/checkpoint 随进程丢｜client/residency 测试；未执行｜源码支持

**C11 Executor 所有权与隔离**｜资源管理｜已实现｜`src/worker/execution.rs:106 ExecutionOwner/:1367 quarantine_unload`（全部 active 以 DeviceLost 终结、evict cache、drop executor、拒新 admission）；无法证明 GPU quiescence 时 `mem::forget` 防回收｜execution 15 测试；未执行｜executor 内部 quarantine 触发条件待核实（可信度中）｜源码支持

**C12 错误类型与传播**｜服务｜已实现｜`src/error.rs` 全可序列化跨 worker 保义（LoadError/RequestError 含 retryable 分类）；下层错误分类映射（Capacity→InsufficientMemory、Device→DeviceLost、Invariant→Internal）｜每请求恰一 terminal；协议违规直接 exit｜error 内 4 + client 测试；未执行｜源码支持

**C13 资源释放**｜资源管理｜已实现｜引用计数 Drop（Claims/BankClaim）、StateStore Drop 归 pool（panic 中只 log 不二次 panic）、请求句柄 Drop=Cancel、lease 持至 retirement、已载模型进程靠进程结束释放跳过 CUDA teardown、`settle()` 先于 Stopped｜state/transport 测试；未执行｜源码支持

**C14 Engine↔Seismic 边界**｜计算/资源管理｜已实现｜`seismic` 设备/pool/program 全面使用；`seismic-collectives` 仅 execution.rs 测互联曲线；`seismic-io` 仅 execution.rs 权重卷接入；`seismic-threads` 统一 spawn+panic 终进程策略（4 处）｜state 只依赖 seismic+tracing；serving 无 Seismic 依赖｜源码支持

**C15 Serving↔Engine 边界**｜服务｜已实现｜`serving/src/source.rs:96 ServedModels` trait 为协议 handler 唯一入口；host-only 操作（count/template/properties）不 lease 不 load；router 含 Chat/Responses/Anthropic｜`serving/tests.rs` 大量用例；未执行｜源码支持

**C16 Service↔Engine 边界**｜服务｜已实现；api/contracts 直连 Engine **未发现**｜server 是唯一直接消费者（residency/configurations/assessment/serving 组装）；api 只依赖 serving、contracts 纯 DTO｜serving 映射测试、api stub 测试；未执行｜源码支持

**C17 engine/src/bin**｜模型管理｜已实现（评估工具）｜`src/bin/magnitude-assess.rs:445 main` metadata-only 评估+JSON；worker 入口在 engine/cli 与 service/server main｜源码支持

**C18 可观测性**｜可观测性｜**部分实现**｜`src/telemetry.rs` OTLP-HTTP tracer（默认本地 27686，无 provider 时 no-op）；4 个 span 函数中 `span_import` 无调用方未接线；tracing 事件 engine 约 60 处、serving 7 处、state 1 处；**OTel metrics 未发现**；运行态靠协议 Observe/Census/Status 通道｜telemetry 无专测；census/observe 有测试，未执行｜源码支持

## 5. 测试证据（本轮实测，2026-12-13，审计机无 GPU）

命令均在 `inference/` 下、`--locked`、CARGO_BUILD_JOBS=2：

| 命令 | 结果 |
|---|---|
| `cargo test -p magnitude-templates` | **50 passed / 0 failed / 0 ignored**（8+15+13+11+3，另 2 个空 target） |
| `cargo test -p magnitude-scheduler --lib`（第 1 次，与 templates 合跑） | 118 passed / **2 failed** / 120 |
| 同上第 2 次单跑 | 119 passed / **1 failed** / 120 |
| 单测复现 `prefix_relief_never_leaks_shed_and_shrinks_whole_bank_for_growing_context` | **FAILED**（75.5s）：panic 于 `engine/executor/src/domain/fixtures.rs:1457`「the fixture's ledger holds its bank: AllocationCapacity { required: 67108864, available: 24547328 }」 |

判读（如实，不夸大）：
- templates crate 测试本轮实测全过，A14 记已验证。
- scheduler lib 存在**可复现失败** 1 个（fixture ledger 容量：需 64 MiB、可用约 23.4 MiB）。
  是 fixture 按宿主内存定容、在本机 7.8 GB RAM 下不足，还是真实容量记账缺陷，
  本轮未深挖，标**待核实**；不得记为通过，也不得直接断言生产缺陷。
- 两次全量失败数不一致（2→1），第二个失败未捕获名称，提示可能存在不稳定/资源
  相关失败，同样待核实。
- 其余 engine 子 crate（generation 56、serving 80、chat 98、artifacts 55、
  families 254、state、grammar 15、batching 27、engine tests 519 个 test 属性等，
  grep 计数）本轮**未执行**；CI 亦不覆盖（见第 0 节）。通过状态一律待核实。
- 编译警告：实测中见多条 unused import/variable 警告（generation 等），
  未统计全量；clippy 本轮未跑。

## 6. 已知限制与未解决问题

1. **文档与源码不符**：docs 声称 MLX/Safetensors adapter，源码只有 GGUF（A02）。
2. **量化可执行集未核实**：解析认 36 种 encoding，哪些能在各后端真正解码执行，
   需 executor/kernels 逐项核对 + 硬件验证（A08）。
3. **scheduler 测试失败待定性**：见第 5 节；且 engine 测试无 CI 覆盖，
   通过状态整体待核实。
4. **无请求超时、无用户 priority、无 logprobs、n>1 不支持**（B08/B16/B23）；
   Responses 协议面窄于 Chat（stop 字符串/min_p/惩罚不支持，B08）。
5. **状态不落盘**：checkpoint/prefix cache 纯内存，崩溃即丢且不自动恢复（C02/C10）。
6. **并发无请求数上限**，靠资源界排队；排队无超时淘汰（B18/B23）。
7. **惩罚历史窗 64 token**（B13）；continuous batching 非混批形态（B17）。
8. **可观测性缺 metrics**，`span_import` 未接线（C18）。
9. 待核实子项：mesh 多设备执行路径（B02）、设备 sampling kernel 数值语义（B09–B14）、
   scheduler prefix cache 驱逐细节（C04）、executor quarantine 触发条件（C11）、
   withheld 夹具与生产不一致（A05）、cost-model/planning 定价正确性（未深审）、
   kernels 正确性与性能（未审，属 M1-02 及硬件验证）。
10. 物理 GPU 路径（CUDA/Metal/Vulkan 真实执行、Qwen4-35B-A3B 在 3090Ti 加载）
    全部未验证，等硬件到货。

## 7. 后续工程任务建议（仅建议，路线与优先级由志鹏定）

1. 给 engine 子 crate 建 CI 测试覆盖（至少 scheduler/generation/templates/chat/
   artifacts/state 的 lib+集成测试），先定性第 5 节的 scheduler 失败。
2. 修正 docs/engine/models.md 的格式声称，或明确标注为目标而非现状。
3. 量化可执行集清单：逐 encoding × 后端标注可执行/拒绝，与解析集分开记账。
4. 评估请求超时与排队淘汰是否需要（产品决策，非审计结论）。
5. 3090Ti 到货后：物理 CUDA 验证 + Qwen4-35B-A3B 经 Magnitude 加载实测。

## 8. 进度账本

| 任务 | 状态 | 证据 |
|---|---|---|
| M1-01 Inference Engine 审计 | **完成**（本文件） | 57 条记录；templates 50 实测通过；scheduler 119/120（1 可复现失败待定性） |
| M1-02 Seismic 与设备执行 | 未开始 | 下一轮唯一接续任务 |
| M1-03 Service/API | 未开始 | — |
| M1-04 Daemon/Worker 生命周期 | 未开始（C07–C10 已有接线级证据，M1-04 做完整审计） | — |
| M1-05 Agent/Skills/Memory | 未开始 | — |
| M1-06 模型目录/下载/Evaluation | 未开始（A09/A10 为部分前置证据） | — |
| M1-07 硬件监控与资源管理 | 未开始 | — |
| M1-08 CLI/Web/Desktop | 未开始 | — |
| M1-09 自我优化与受控进化 | 未开始 | — |
| 四份长期资产文件 | 未开始（待 M1-01..09 逐步完成后形成） | — |

**下一轮唯一接续任务：M1-02 Seismic 与设备执行能力审计**（含 A08 量化可执行集、
B02 mesh 路径、C11 quarantine 触发条件的待核实子项回填）。
