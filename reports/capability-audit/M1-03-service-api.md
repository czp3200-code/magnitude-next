# M1-03 Service 与完整 API 能力审计记录

- 审计日期：2026-12-13（Asia/Shanghai）
- 性质：只读源码审计 + 窄范围实测。未改生产源码、未建/删/切分支、未推 GitHub。
- 证据标准：沿用 M1-01/M1-02——接口存在 ≠ 端到端可用；文档声称 ≠ 实现；
  测试存在 ≠ 通过；不确定标待核实；需 GPU/真模型端到端的写未执行/待硬件验证。

## 0. 基线（开审时实查）

| 项 | 实查结果 |
|---|---|
| 仓库 | czp3200-code/magnitude-next |
| 云端分支 fix/p3-reactor-teardown-lifecycle HEAD | `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`（与本地一致） |
| main HEAD | `9f213694aca81dc14a5ed0c1ae740ff87e032c74` |
| CI（1ca0ab58d） | 开审时 in_progress；且 CI 只跑 seismic-cuda/runtime（见 §C.2），不覆盖 Service 测试 |
| 审计机 | Linux VM，无 GPU；3090Ti 未到货 |

## 0.1 结论摘要

能力条目共 91 条（A 路由/协议 48 + B 生命周期/鉴权/并发/可观测 43，两节
在鉴权上有少量交叉计数）：**已实现 43、部分实现 25、未发现 21、待核实 2**。

- 路由：实际注册 42 条方法-路径（36 distinct 路径）；OpenAPI 声明 40 条，
  声明未实现 0、方法/路径差异 0、实现未声明 2（GET /v1/responses WebSocket、
  GET /openapi.json）。server/ 本身不注册路由，只是组装根。
- 三协议（Chat/Responses/Anthropic）真实实现、无 501 stub；Chat 最全，
  Responses 相对 Chat 缺约 11 类控制（采样/stop/reasoning budget/grammar 等），
  独有 compaction 与 WebSocket 续接。M1-01「Responses 面窄」属实并已量化。
- 最大缺口：①全链无请求级超时、无排空超时（M1-01 缺口 Service 层未补齐）；
  ②鉴权全有全无（默认无 token 全开放，管理端点与推理同权，改绑 0.0.0.0 无护栏）；
  ③Service 层零背压（队列/lease/inbox 全无界，无 429）；④无 /metrics 聚合指标、
  health 恒 ready:true；⑤OpenAPI additionalProperties:false 与运行时静默忽略
  未知字段方向相反；⑥Service 测试不在 CI 内，且本机首次编译数小时量级。
- 实测：contracts 24/24、utils 2/2（Linux 可跑面）、models 371/372
  （唯一失败为 /tmp 写满环境问题，复跑通过，有效 372/372）、catalog-tool 12/12；
  serving（101 测试）/api（31）/server（275）/kernel-formation（7）未执行
  （engine 依赖链 opt-level=3 大 crate 编译超时，原因见 §C.3）。

---

# A. 路由对账与协议能力

# Magnitude M1-03 子任务 A：路由对账与协议能力（重做）

- 基线：`~/workspace/magnitude-next` HEAD `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`（2026-12-13 实查，工作树干净）
- 范围：只读源码审计，未改源码、未运行服务/GPU。路径下文相对 `inference/`。
- 证据标准：注册表、handler、请求结构体、适配/投影函数与 OpenAPI 路径表逐项对账；“未注册→预期 404”是 axum 默认行为推断，未实测，列待核实。测试文件存在不计为通过证据（本轮未跑测试）。
- 与前次结论的复核修正：① Chat 顶层字段实数 **30**（非约 28），Responses **21**；② Responses SSE 缺 `response.reasoning_summary_part.added/done`，不称“全事件集”，记部分实现；③ 管理面 `app()` 含 `/health` 共 35 条方法-路径，其中 protected 34 条。

## 1. 路由对账表（42 条方法-路径 / 36 distinct 路径）

组装关系：`service/server/src/main.rs:247-272` 仅在传 `auth_token` 时 `with_authorization`，构造 `Serving` 后 `app(state, serving)` 并加 TraceLayer——server 不注册路由，是组装根。`service/api/src/lib.rs:301-395` 的 `app()` 注册 protected 34 条 + `/health` 1 条，并在 `:384` merge `magnitude_serving::router(serving)`；`engine/serving/src/lib.rs:67-81` 的 `router()` 注册协议面 7 条。合计 42 条、36 个 distinct 路径（`/v1/responses`、`/api/v1/downloads`、`/api/v1/instances` 及三个 get/put 路径各含 2 方法）。

鉴权：除 `/health` 外全在 protected 内，但仅当 `state.authorization` 为 Some 时才挂 Bearer 中间件（`service/api/src/lib.rs:385-387`）；`authorize`（`:398-416`）做等长常量时间比较，失败返回 `401` 空 body。未传 token 时全部裸奔（含协议面与 `/openapi.json`）。

OpenAPI：`service/api/src/lib.rs:1768-1811` 的 `paths(...)` 共 **40** 条。逐条对账：声明未实现 **0**、方法/路径差异 **0**、实现未声明 **2**（#38 `GET /v1/responses` WebSocket、#34 `GET /openapi.json`）。

| # | 方法 | 路径 | handler | OpenAPI 声明 | 注册位置 |
|---|---|---|---|---|---|
| 1 | GET | /health | health | 是 | api/lib.rs:389 |
| 2 | GET | /api/v1/hardware | hardware | 是 | api/lib.rs:303 |
| 3 | GET | /api/v1/hardware/devices | get_hardware_devices | 是 | api/lib.rs:304-307 |
| 4 | PUT | /api/v1/hardware/devices | set_hardware_devices | 是 | api/lib.rs:304-307 |
| 5 | GET | /api/v1/model-store | get_model_store | 是 | api/lib.rs:308-311 |
| 6 | PUT | /api/v1/model-store | set_model_store | 是 | api/lib.rs:308-311 |
| 7 | GET | /api/v1/explore | get_explore | 是 | api/lib.rs:312 |
| 8 | GET | /api/v1/local-models/configuration | local_models_configuration | 是 | api/lib.rs:313-316 |
| 9 | PUT | /api/v1/local-models/configuration | configure_local_models | 是 | api/lib.rs:313-316 |
| 10 | GET | /api/v1/local-models | local_models | 是 | api/lib.rs:317 |
| 11 | POST | /api/v1/local-models/refresh | refresh_local_models | 是 | api/lib.rs:318 |
| 12 | DELETE | /api/v1/local-models/{model_id}/files | remove_local_model_files | 是 | api/lib.rs:319-322 |
| 13 | POST | /api/v1/local-models/drafters/prune | prune_local_drafters | 是 | api/lib.rs:323-326 |
| 14 | POST | /api/v1/candidates/inspect | inspect_model_candidate | 是 | api/lib.rs:327 |
| 15 | POST | /api/v1/candidates/inspect/stream | stream_model_candidate_inspection | 是 | api/lib.rs:328-331 |
| 16 | POST | /api/v1/candidates/drafters | drafter_candidates | 是 | api/lib.rs:332 |
| 17 | POST | /api/v1/candidates/contexts | context_candidates | 是 | api/lib.rs:333 |
| 18 | GET | /api/v1/model-assessments | model_assessments | 是（仅 200，见 §2#46） | api/lib.rs:334 |
| 19 | POST | /api/v1/model-assessments/candidates | assess_model_candidate | 是 | api/lib.rs:335-338 |
| 20 | GET | /api/v1/downloads | model_downloads | 是 | api/lib.rs:339-342 |
| 21 | POST | /api/v1/downloads | start_model_download | 是 | api/lib.rs:339-342 |
| 22 | POST | /api/v1/downloads/{download_id}/cancel | cancel_model_download | 是 | api/lib.rs:343-346 |
| 23 | POST | /api/v1/downloads/{download_id}/acknowledge-failure | acknowledge_model_download_failure | 是 | api/lib.rs:347-350 |
| 24 | POST | /api/v1/models/{model_id}/load-plan | preview_model_load | 是 | api/lib.rs:351-354 |
| 25 | GET | /api/v1/instances | model_instances | 是 | api/lib.rs:355-358 |
| 26 | POST | /api/v1/instances | ensure_model_instance | 是 | api/lib.rs:355-358 |
| 27 | GET | /api/v1/instances/{instance_id} | model_instance | 是 | api/lib.rs:359 |
| 28 | GET | /api/v1/events | watch_inference_events | 是 | api/lib.rs:360 |
| 29 | POST | /api/v1/instances/{instance_id}/stop | stop_model_instance | 是 | api/lib.rs:361-364 |
| 30 | POST | /api/v1/sources/hugging-face/search | search_hugging_face_models | 是 | api/lib.rs:365-368 |
| 31 | POST | /api/v1/sources/hugging-face/check | check_hugging_face_repository | 是 | api/lib.rs:369-372 |
| 32 | POST | /api/v1/sources/hugging-face/resolve | resolve_hugging_face_repository | 是 | api/lib.rs:373-376 |
| 33 | PUT | /api/v1/sources/hugging-face/credential | configure_hugging_face_credential | 是 | api/lib.rs:377-380 |
| 34 | GET | /v1/models | standard_models | 是 | api/lib.rs:381 |
| 35 | GET | /openapi.json | serve_openapi | **否** | api/lib.rs:382 |
| 36 | POST | /v1/chat/completions | chat::chat_completions | 是 | serving/lib.rs:68 |
| 37 | POST | /v1/responses | responses::responses | 是 | serving/lib.rs:69-72 |
| 38 | GET | /v1/responses | responses::responses_websocket | **否**（WebSocket 升级） | serving/lib.rs:69-72 |
| 39 | POST | /anthropic/v1/messages | anthropic::anthropic_messages | 是（流式未声明，见 §2#45） | serving/lib.rs:73 |
| 40 | POST | /anthropic/v1/messages/count_tokens | anthropic::anthropic_count_tokens | 是 | serving/lib.rs:74-77 |
| 41 | POST | /api/v1/chat/templates/apply | chat::apply_template | 是 | serving/lib.rs:78 |
| 42 | POST | /api/v1/models/{model_id}/properties | properties::props | 是 | serving/lib.rs:79 |

声明完整性问题（均源码可证）：

- Anthropic 流式未声明：`anthropic.rs:1282-1296` 的 200 只有 `body = MessageResponse`，无 `text/event-stream` content；Chat（`chat.rs:1718-1736`）与 Responses（`responses.rs:1842-1859`）则声明了双 content，且 `api/lib.rs:2102-2125` 只给 Chat/Responses/events/candidate-inspection 四个 operation 挂 `x-magnitude-stream` 扩展，Anthropic 不在内。
- 鉴权无声明：OpenAPI 构建（`api/lib.rs:1768-1811,2099-2127`）无 security scheme、无全局 security、各 operation 无 401 响应；运行时却可能 401 空 body（`api/lib.rs:398-416`）。
- `additionalProperties:false` 与运行时相反：`api/lib.rs:2130-2162` 给 26 个 typed request schema 强制 `AdditionalProperties::FreeForm(false)`，但 `ChatCompletionRequest`（`chat.rs:123-124`）、`ResponseCreateRequest`（`responses.rs:98-99`）、`MessagesRequest`/`CountTokensRequest`（`anthropic.rs:52-53,85-86`）均无 `deny_unknown_fields`，未知顶层字段被 serde 静默忽略（logprobs 等即如此被吞，见 §2#37）。注：部分嵌套类型有 deny（如 ApplyTemplateRequest `chat.rs:75`），矛盾主要在顶层协议请求。
- `GET /api/v1/model-assessments` 只声明 200（`api/lib.rs:1546-1548`），handler 可因未配置/快照失败返回 500（`:1550-1560`，`ApiError::server`/`from_inventory`）。

三协议无 501：`engine/serving/src/*.rs` 全文无 `501`/`NOT_IMPLEMENTED`/`unimplemented!`/`todo!`（grep 实查）；不支持项一律显式 400（`error.rs:161-162` `ApiError::invalid`）或未注册。

## 2. 协议能力条目表

调用链缩写：server/main → api::app → serving::router → handler → adapt/validate → `ServedModels::invoke/host`（`engine/serving/src/source.rs`）→ `GenerationStream` → 投影（collect/SSE/WS）。

| # | 名称 | 状态 | 源码位置 | 调用链 | 约束/失败行为 | 可信度 |
|---|---|---|---|---|---|---|
| 1 | 路由组装（server 组装根） | 已实现 | server/main.rs:247-272；api/lib.rs:301-395；serving/lib.rs:67-81 | main→app(state,serving)→merge(router) | server 自身不注册路由 | 高 |
| 2 | Bearer 鉴权 | 部分实现 | api/lib.rs:385-387,398-416；server/main.rs:61,247-249 | app→route_layer(authorize) | 仅传 auth_token 时挂载；401 空 body；/health 豁免；无 token 全裸 | 高 |
| 3 | /health | 已实现 | api/lib.rs:638-650 | app→health | 恒 ready:true，不查模型/运行时健康 | 高 |
| 4 | /openapi.json 自服务 | 部分实现 | api/lib.rs:382,419-440 | app→serve_openapi→openapi() 缓存 | 本身未声明；受 protected 约束（有 token 时需鉴权） | 高 |
| 5 | OpenAPI 路由对账 | 部分实现 | api/lib.rs:1768-1811 | paths(40) vs 注册(42) | 声明未实现 0、差异 0、实现未声明 2（WS、openapi.json） | 高 |
| 6 | additionalProperties 契约 | 部分实现 | api/lib.rs:2130-2162；chat.rs:124；responses.rs:99；anthropic.rs:53 | build_openapi→preserve_typed_request_client_contract | 声明 false，运行时顶层未知字段静默忽略，方向相反 | 高 |
| 7 | Chat 非流式 | 已实现 | chat.rs:1742-1836,750-790 | chat_completions→adapt_request→invoke→collect→chat_completion_response | 单 choice；usage+timings 必带 | 高 |
| 8 | Chat SSE 流式 | 已实现 | chat.rs:1847-1950,892-911 | stream_chat→emit_chunk/emit_error | 成功以 `[DONE]` 收尾（:1935）；提交后失败发 `event: error` 且无 [DONE]（:1938-1945） | 高 |
| 9 | Chat 提交语义（admission） | 已实现 | chat.rs:1760-1835,732-748 | 普通流先 admitted() 才建 SSE；progress 流先提交 | 普通流 admission 前失败保留 HTTP 状态；progress 流失败进流内 error | 高 |
| 10 | Chat 工具与 allowed_tools | 已实现 | chat.rs:272-358,1478-1545 | validate→tools()/tool_choice()→Tools::new | none/auto/required/具名/allowed_tools(auto/required)；未知/重复工具 400；tool 结果须紧随调用 | 高 |
| 11 | Chat 结构化输出+grammar | 已实现 | chat.rs:371-390,1638-1660 | response_format()→OutputFormat | text/json_object/json_schema/grammar；strict 不生效见 #39 | 高 |
| 12 | Chat reasoning/budget/enabled | 已实现 | chat.rs:160-170,359-370,1555-1636 | reasoning_intent→ReasoningIntent+budget | effort/reasoning{effort,enabled,max_tokens}/enable_thinking/thinking_budget_tokens 互斥校验；与 template kwargs 原始控制冲突 400 | 高 |
| 13 | Chat 扩展采样 | 已实现 | chat.rs:130-158,1073-1084；sampling.rs:26-73 | validate→sampling() | temperature/top_p/top_k/min_p/三 penalty/seed 全接；范围校验 400；默认值 temp1.0/top_p0.95/top_k20 | 高 |
| 14 | Chat stop/cache/template 控制 | 已实现 | chat.rs:172-194,1086-1148,1662-1716 | validate/finalize→GenerationControls | stop 单/多、cache_prompt、cache_salt(≤1024 字符)、ignore_eos、chat_template_kwargs | 高 |
| 15 | Chat timings/progress 扩展 | 已实现 | chat.rs:401-430,549-588,1853-1934；serving/lib.rs:88-94 | Magnitude-Include-Progress 头→progress chunk；timings_per_token | 非标准扩展字段 progress/timings；include_usage 控制末尾 usage chunk | 高 |
| 16 | Responses 非流式 | 已实现 | responses.rs:1860-1904,565-658 | responses→adapt→invoke→collect→from_result | status completed/incomplete(max_output_tokens)；usage 含 cached/reasoning 明细 | 高 |
| 17 | Responses SSE 事件集 | 部分实现 | responses.rs:782-1165 | start_response_stream→project→StreamProjector | 有 created/in_progress/output_item.added/done、content_part.added/done、output_text.delta/done、reasoning_summary_text.delta/done、function_call_arguments.delta/done、completed/incomplete/failed 及扩展 magnitude_progress；**缺 reasoning_summary_part.added/done** | 高 |
| 18 | Responses sequence_number | 已实现 | responses.rs:1906-1943 | ResponseEvents::stamp 于发射时盖戳 | 单调无间隙（自 0 起）；WS 错误事件另盖 0（:2084-2099） | 高 |
| 19 | Responses WebSocket | 已实现 | responses.rs:2065-2071,2226-2370 | responses_websocket→serve_responses_websocket→websocket_turn | 仅 `response.create`；逐 turn 串行、排队字节上限=32MiB body 上限、超限 close SIZE | 高 |
| 20 | WS previous_response_id 续接 | 已实现 | responses.rs:2100-2200 | WebsocketHistory::resolve/record/evict | 仅连接内最近一条已结响应可续；其他 id→400 previous_response_not_found；续接失败驱逐前任；不落盘 | 高 |
| 21 | WS generate:false warmup | 已实现 | responses.rs:2133,2199-2224,2331-2348 | resolve→adapt 校验→warmup_events | 不生成，只发 created+completed(usage 0) 并记历史；校验失败同生成请求被拒 | 高 |
| 22 | Responses compaction | 已实现 | responses.rs:63-90,553-560,1373-1445,1579-1750 | context() 识别 compaction_trigger/compaction 项→摘要生成 | 触发时弃工具、纯文本摘要、输出单个 compaction item（本地 base64 前缀，非真加密）；回放可闭环；WS 历史重置为 compaction 输出 | 高 |
| 23 | Responses hosted 工具 | 部分实现 | responses.rs:1304-1344,1390-1413 | adapt 中 ResponseTool::Other 分支 | web_search/namespace 等不透明保留、仅回显进 response.tools，**不执行**；畸形 function 声明 400、无 type 400 | 高 |
| 24 | Responses function 工具 | 已实现 | responses.rs:427-465,1375-1425 | adapt→ToolDefinition/ToolChoice | none/auto/required/具名；无 allowed_tools（见 §3） | 高 |
| 25 | Responses 结构化输出 | 已实现 | responses.rs:467-494,1427-1445 | text.format→OutputFormat | text/json_object/json_schema；无 grammar（见 §3）；strict 不生效见 #39 | 高 |
| 26 | Anthropic Messages 非流式 | 已实现 | anthropic.rs:1297-1357,337-383 | anthropic_messages→adapt→invoke→collect→message() | system/tools/tool_choice/thinking/output_config/stop_sequences/cache_salt/seed/top_k；metadata 须为 object；网关别名头 Magnitude-Gateway-Model 仅回显 | 高 |
| 27 | Anthropic SSE 流式 | 部分实现 | anthropic.rs:900-1203,1338-1357 | admitted 后建流→StreamProjector | message_start/content_block_start/delta/stop/message_delta/message_stop/error 齐全，thinking 带本地签名；**无 ping 事件**（仅 axum KeepAlive）、无 progress（见 #43） | 高 |
| 28 | Anthropic count_tokens | 已实现 | anthropic.rs:1-3,1236-1280 | adapt_input→models.host→host.count | host-only，不绑定/不加载模型；与生成同渲染 | 高 |
| 29 | Anthropic thinking/effort | 已实现 | anthropic.rs:256-262,419-448（adapt_input 内） | thinking{enabled+budget/adaptive/disabled}+output_config.effort | budget 须正数；disabled 与 effort 冲突 400；effort=none 400 | 高 |
| 30 | Anthropic 工具 | 已实现 | anthropic.rs:226-249,385-418（adapt_input 内） | tools/tool_choice{auto/any/tool,disable_parallel}→Tools | tool_use/tool_result 须配对紧随；cache_control/is_error/signature 解析后忽略 | 高 |
| 31 | Chat 模板应用 | 已实现 | chat.rs:1953-2050（apply_template 在 :1988） | apply_template→host.apply_template | host-only；返回 prompt/grammar/preserved_tokens/模板指纹；grammar_lazy 恒 false、triggers 恒空（chat.rs:955-970） | 高 |
| 32 | 模型 properties | 已实现 | properties.rs:1-156 | props→host.properties→props_response | host-only 不加载；audio/video 恒 false、sliding_window 恒 0（:122-133） | 高 |
| 33 | GET /v1/models | 部分实现 | api/lib.rs:1562-1755 | standard_models→explore+local+assessments | 仅列表、无 /v1/models/{id}；created=0（:1738）；只列 Ready 且评估 Fits 的模型；扩展字段 name/context_length/architecture/supported_parameters/top_provider | 高 |
| 34 | GET /api/v1/events | 已实现 | api/lib.rs:145-180,782-878 | watch_inference_events→四路 watch 合流 | 仅 {topic,revision} 失效通知，5 topic，详见 §4 | 高 |
| 35 | n>1 多 choice | 未发现 | chat.rs:155-158,1046-1048 | validate_request | n≠1 直接 400 "only one choice (n = 1) is supported" | 高 |
| 36 | store / HTTP previous_response_id | 未发现 | chat.rs:1041-1045；responses.rs:1355-1364 | validate/adapt | store=true 两协议均 400；HTTP previous_response_id 400（仅 WS 内可用，#20）；无响应持久化/检索端点 | 高 |
| 37 | logprobs | 未发现 | chat.rs:124-195；responses.rs:99-124（字段表无此项） | — | 三协议均无 logprobs/top_logprobs 字段；传入被静默忽略（#6），不报错也不返回 | 高 |
| 38 | 多模态输入 | 部分实现 | media.rs:1-40；chat.rs:241-256,1455-1476；responses.rs:390-430,1770-1815；anthropic.rs:185-200,775-790 | user_content/context→media::image | 仅 base64 data URL 图片（Anthropic base64 source 同路）；网络 URL 拒绝 400；解码上限 8MiB、body 上限 32MiB；无音频/视频/文件输入 | 高 |
| 39 | strict 模式 | 部分实现 | chat.rs:286,384,1651；responses.rs:436,488,1439 | response_format/text.format | strict 字段解析并回显，但注释明示 best-effort 约束、与 strict 无关；工具 strict 字段 dead_code 忽略（chat.rs:285-287） | 高 |
| 40 | Responses include/client_metadata/prompt_cache_key | 部分实现 | responses.rs:117-120（仅结构体出现，全文无其他引用） | ResponseCreateRequest 反序列化 | 解析后未生效：不校验、不回显、不影响缓存；metadata 则回显（:1552）、truncation 仅接受 disabled（:1365-1371） | 高 |
| 41 | 其他 OpenAI 端点 | 未发现 | 注册表 api/lib.rs:302-391+serving/lib.rs:67-80 全量 | — | embeddings/legacy completions/moderations/files/fine-tuning/batches/assistants/audio/images 均未注册，预期 404（未实测） | 高（未注册）/中（404 行为） |
| 42 | Chat count_tokens | 部分实现 | chat.rs:1951-1970 | count_chat_tokens handler 存在（host-only） | service 路由未注册该 handler（serving/lib.rs:67-80 无此路），不可达 | 高 |
| 43 | Anthropic progress 头/ping | 未发现 | anthropic.rs:1297-1357（headers 仅读网关别名）；serving/lib.rs:88-94 | messages() | 不读 Magnitude-Include-Progress、不发 progress、不发 ping 事件；与 Chat/Responses 不对称 | 高 |
| 44 | OpenAPI security/401 声明 | 未发现 | api/lib.rs:1768-1811,2099-2127 | build_openapi | 无 security scheme、无 401 响应声明，与运行时 Bearer 行为脱节 | 高 |
| 45 | Anthropic 流式 OpenAPI 声明 | 部分实现 | anthropic.rs:1282-1296；api/lib.rs:2102-2125 | utoipa path + stream 扩展挂载名单 | 路径已声明但 200 仅 MessageResponse JSON，无 SSE content、无 x-magnitude-stream | 高 |
| 46 | model-assessments 错误声明 | 部分实现 | api/lib.rs:1546-1560 | model_assessments handler | 只声明 200，实际可 500（未配置/快照失败） | 高 |
| 47 | 未注册路径/方法不匹配的实际状态码 | 待核实 | 注册表同 #41 | axum Router 默认 fallback | 预期 404（路径不存在）/405（方法不匹配），本轮未起服务实测 | 中 |
| 48 | 三协议端到端生成（真模型/GPU） | 待核实 | serving 全量为协议投影层 | invoke→GenerationStream 为外部注入 | 本轮只审协议面；引擎生成正确性、3090Ti 物理路径未验，不以 skip/测试存在冒充 | 中 |

计数：共 **48** 条——已实现 **26**、部分实现 **14**、未发现 **6**、待核实 **2**。

## 3. Responses vs Chat 差距表

字段实数：Chat `ChatCompletionRequest` 顶层 **30** 字段（`chat.rs:124-195`）；Responses `ResponseCreateRequest` **21** 字段（`responses.rs:99-124`），其中 3 个解析未生效（include/client_metadata/prompt_cache_key，#40）。Responses 适配层把多项控制写死：`stops: Vec::new()`、`reasoning_budget: None`、`template_arguments: Map::new()`、`end_of_generation: Stop`、采样只传 temperature/top_p/seed 其余走默认（`responses.rs:1455-1485`）。

| 能力 | Chat | Responses | 证据 |
|---|---|---|---|
| top_k / min_p | 有 | 缺（走默认 top_k=20/min_p=0） | chat.rs:141-146；responses.rs:1462-1467；sampling.rs:5-7 |
| repetition/presence/frequency penalty | 有 | 缺（走默认） | chat.rs:147-152；responses.rs:1462-1467 |
| stop 序列 | 有（单/多） | 缺（写死空） | chat.rs:175,1662-1685；responses.rs:1478 |
| reasoning budget | 有（thinking_budget_tokens/reasoning.max_tokens） | 缺（写死 None） | chat.rs:168-170；responses.rs:1480 |
| reasoning enabled 开关 | 有（enable_thinking/reasoning.enabled） | 缺（仅 effort/summary） | chat.rs:359-370；responses.rs:461-465,1427-1434 |
| grammar 输出 | 有（response_format type=grammar） | 缺（text.format 无 grammar） | chat.rs:376-390；responses.rs:478-494 |
| allowed_tools | 有 | 缺（tool_choice 仅 mode/具名） | chat.rs:318-358；responses.rs:438-459 |
| chat_template_kwargs | 有 | 缺（template_arguments 写死空） | chat.rs:173-174；responses.rs:1473 |
| cache_prompt 开关 | 有（默认 true） | 缺（恒 Allowed，仅 cache_salt 分区） | chat.rs:186-194,1090-1095；responses.rs:1481 |
| ignore_eos | 有 | 缺（恒 Stop） | chat.rs:192-193,1140-1144；responses.rs:1479 |
| timings 扩展 | 有（非流必带/流式可选逐 token） | 缺（usage 明细代替） | chat.rs:549-588；responses.rs:638-656 |
| compaction | 无 | **独有**（trigger/回放/WS 历史重置） | responses.rs:1373-1445,2170-2190 |
| WS 续接/warmup | 无 | **独有**（previous_response_id 连接内、generate:false） | responses.rs:2100-2200,2331-2348 |
| hosted 工具回显 | 无（工具类型仅 function） | 有（不透明回显不执行） | chat.rs:288-292；responses.rs:1304-1344 |
| instructions 顶层字段 | 无（靠 system/developer 消息） | 有 | responses.rs:102；chat.rs:1180-1200 |
| metadata 回显 | 无此字段 | 有（client_metadata 则未生效） | responses.rs:116-118,1552 |
| progress 扩展 | chunk.progress 字段 | response.magnitude_progress 事件 | chat.rs:414-430；responses.rs:807-814,1185-1195 |

即 Responses 缺 Chat 已有项约 11 类（top_k、min_p、三 penalty 合并计 1 类或分开计 3、stop、reasoning budget、reasoning enabled、grammar、allowed_tools、chat_template_kwargs、cache_prompt、ignore_eos、timings），独有 compaction 与 WS 续接/warmup。共同受限：n>1（Chat 400、Responses 无 n 字段）、store=true 拒绝、HTTP previous_response_id 拒绝、logprobs 全无、多模态仅 base64 图片、strict 不生效（§2#35-39）。

## 4. 事件接口 GET /api/v1/events

- 位置：`api/lib.rs:360` 注册，handler `watch_inference_events`（`:782-878`），声明含 `x-magnitude-stream` 扩展（`:2113-2117`）。
- 语义：纯失效通知流。SSE 事件名恒 `invalidation`，data 仅 `{"topic":..., "revision":...}`（`InferenceResourceInvalidation`，`:175-180`；framing `:866-871`），不含资源本体，客户端收到后须自行重拉对应 GET。
- 5 个 topic（`InferenceResourceTopic`，`:148-173`）：`hardware`、`local-models`、`model-assessments`、`downloads`、`instances`。来源四路 watch 合流（`:826-857`）：instances 事件同时扇出 instances+hardware 两条（同 revision），local-models/downloads/model-assessments 各一路。
- 过滤：`?topics=a,b` 逗号分隔，空集或未知 topic → 400（`:792-813`）；不传则全收。
- 生命周期：长连接，`until_shutdown` 随服务关停结束，axum KeepAlive 保活（`:872`）；无重连/补发语义（stream 扩展声明 reconnect: none，`:2055-2072`），断线期间的 revision 变化只能靠重拉对账。
- 前置条件：model_controller/local_models/downloads/assessments 任一未配置 → 500（`:814-825`），声明中已含 400/500（`:785-789`），此点声明与实现一致。

## 5. 待核实项

1. 未注册 OpenAI 路径与方法不匹配的实际状态码/body（预期 404/405，axum 默认行为推断，未起服务实测）——§2#47。
2. 三协议端到端真模型生成、流式时序与断开取消的运行时行为（本轮纯源码；GPU/3090Ti 未验）——§2#48。
3. `KeepAlive::default()` 在 Anthropic/Chat/Responses SSE 上实际发出的保活帧形式（注释行 vs 空事件）及间隔，未实测；“无 ping 事件”指无 Anthropic 语义 ping，保活帧不等于 ping。
4. Responses 缺 `reasoning_summary_part.added/done` 对目标客户端（如 Codex 类 harness）的实际兼容影响，未实测。
5. OpenAPI 文档经 export-openapi bin 导出后与 `/openapi.json` 在线版是否逐字一致（同源 `openapi()` 函数，`api/lib.rs:2090-2097`，未实际导出比对）。
6. 管理面各 handler 的领域语义（下载/评估/实例生命周期）不在子任务 A 范围，仅对账路由与声明；其能力结论待 M1-03 其他子任务。


---

# B. 生命周期、鉴权、并发、可观测性

# Magnitude M1-03 子任务 B：超时 / 鉴权 / 并发背压 / 可观测性 / 关闭重启（只读审计）

- 基线：`~/workspace/magnitude-next` HEAD `1ca0ab58d`（`git rev-parse --short HEAD` 实测）。未改源码，未跑测试；结论为源码静态复核。
- 路径缩写：`api/`=`inference/service/api/src/`，`server/`=`inference/service/server/src/`，`serving/`=`inference/engine/serving/src/`，`models/`=`inference/service/models/src/`。
- 状态语义：已实现＝能力存在且调用链闭合；部分实现＝存在但有明确缺口/例外；未发现＝在审计范围内无此能力（多为缺口）；待核实＝源码不足以定论，见文末。
- 计数：43 条＝已实现 17、部分实现 11、未发现 15、待核实（条目内）0；另有 5 项待核实单列。

## 能力条目表

| # | 名称 | 状态 | 源码位置 | 调用链 | 约束/失败行为 | 可信度 |
|---|---|---|---|---|---|---|
| 1 | 请求级超时（HTTP 全链） | 未发现 | `inference/Cargo.toml:199`（tower-http 只开 `trace`）；`server/main.rs:273` 仅 `TraceLayer`；全仓 service/serving 无 `TimeoutLayer` | axum serve→router→handler，无超时中间件 | 慢请求/挂死生成可无限占用连接与 lease，无服务端截止 | 高 |
| 2 | 请求 body 上限 | 已实现 | `serving/media.rs:12`（32MiB）；`api/lib.rs:392`；`serving/lib.rs:80` | Router layer `DefaultBodyLimit::max`（管理+协议路由同限） | 超限由 axum 拒绝；这是唯一请求级硬上限 | 高 |
| 3 | 排队/加载/生成阶段超时 | 未发现 | `server/residency/mod.rs:794,1018`（队列等待无 deadline）；`server/serving.rs:52` acquire 无 timeout 包裹 | handler→`acquire_for_inference`→residency 排队→加载→生成，全程无界等待 | 异模型排队、冷加载、长生成均可无限拖住请求；仅靠客户端断开（#5） | 高 |
| 4 | 评估等待超时 600s | 已实现 | `server/residency/controller.rs:227,529`（`ASSESSMENT_WAIT=600s`） | 冷加载前等 assessment verdict，deadline 到期走无 verdict 路径 | 全链唯一例外；只覆盖评估等待，不覆盖排队/加载/生成 | 高 |
| 5 | 客户端断开 drop 取消链 | 已实现 | `serving/chat.rs:1779,1861`、`responses.rs:1990,2034`、`anthropic.rs:1173`、`engine.rs:62`（`sender.closed()`）；`server/residency/mod.rs:456-470`（`PendingAcquisition::drop` 关 reply+发 `AcquisitionCancelled`） | SSE/WS sender 关闭→投影任务退出；排队 future drop→actor 收取消→`reconcile_loading:1076` 清理 waiter | 取消靠 drop 传播，无显式 cancel API；非流式请求断开后 handler future 被 axum drop 同理 | 高 |
| 6 | warm 加载断开不取消 | 部分实现 | `server/residency/mod.rs:1076-1095`（注释明示：warm 无竞争需求时继续） | warm acquire→加载中 caller 断开→`loading.warm` 保持→加载完成驻留 | 明示设计（detached caller 不 abort 显式加载）；代价是无人等待的加载仍占满单例 residency | 高 |
| 7 | 默认绑定 loopback | 已实现 | `server/main.rs:51`（默认 `127.0.0.1:8080`）、`:251` bind | CLI `--bind`→`TcpListener::bind` | 默认仅本机可达；但见 #8/#14 | 高 |
| 8 | 默认鉴权 | 未发现 | `server/main.rs:60-61,247-248`（token 为 `Option`，有才 `with_authorization`）；`api/lib.rs:385-387`（有 capability 才挂中间件） | 无 token 启动→protected 路由裸奔 | 默认 127.0.0.1 无 token 全开放，含管理端点；本机任意进程/用户可调用 | 高 |
| 9 | Bearer token 鉴权 | 已实现 | `server/main.rs:60`（`--auth-token`/`MAGNITUDE_ICN_AUTH_TOKEN`，`hide_env_values`）；`api/lib.rs:397-415` `authorize` | 全部 protected 路由（含 serving 协议路由，`api/lib.rs:302-386` merge 后统一 `route_layer`） | 单一共享 token；无过期/轮换/多 token；错/缺 token→401 | 高 |
| 10 | Token 常数时间比较 | 已实现 | `api/lib.rs:404-412`（等长后逐字节 XOR fold） | `authorize` 内联比较 | 内容比较常数时间；长度不等先短路，泄漏期望长度（`Bearer `+token 长） | 高 |
| 11 | 权限分级（管理 vs 推理） | 未发现 | `api/lib.rs:302-386`：删模型文件 `:320`、写 HF 凭据 `:378`、改存储根 `:310`、改设备 `:306` 与 `/v1/*` 同一 protected 层同一 token | 单 capability 全权 | 拿到推理 token 即拿到删文件/写凭据/改存储根权限；无只读/推理专用角色 | 高 |
| 12 | CORS / Origin / Host 校验 | 未发现 | `api/lib.rs:301-395` router 无 CorsLayer、无 Origin/Host 检查；tower-http 只开 trace（`inference/Cargo.toml:199`） | 浏览器跨源请求不被 CORS 预检拦截（无 CORS 头，浏览器读不到响应，但简单请求可达） | 无 token 时本机网页可向 127.0.0.1 发简单请求触发管理动作（DNS rebinding/Host 亦不防）；有 token 时靠 token 挡 | 中高 |
| 13 | 401 错误格式 | 部分实现 | `api/lib.rs:415`（`StatusCode::UNAUTHORIZED.into_response()` 裸状态码） | `authorize` 拒绝路径 | 无 OpenAI 风格 error body、无 `WWW-Authenticate`、无 request-id，与 #36 格式不一致 | 高 |
| 14 | 非 loopback 绑定护栏 | 未发现 | `server/main.rs:51,251`（`--bind` 任意 `SocketAddr`，无校验/警告） | `--bind 0.0.0.0:8080` 无 token 亦可启动 | 改绑公网且忘设 token＝管理端点全网开放；无 TLS（main/api 无 rustls/tls 引用），token 明文传输 | 高 |
| 15 | /health 免鉴权 | 已实现 | `api/lib.rs:389`（health 在 protected 外）、`:641-650`；测试 `:2854` | `GET /health` 无 token 200 | 唯一免鉴权端点；泄漏 version/instance_id/native_build（见 #33） | 高 |
| 16 | parent_control 父进程通道 | 部分实现 | `server/parent_control.rs:15-35`（EOF/非法帧/超 256B 帧→Err）、`:27`（shutdown 帧→watch 置 true）、`:50-65`（Err 后 SIGKILL 进程组/`TerminateProcess(91)`）；`server/main.rs:279-288` | `--exit-on-stdin-eof`→stdin JSON 行帧→优雅关闭；EOF/非法帧→watchdog 线程杀进程组 | watchdog 在优雅排空期间仍 armed（注释明示）：shutdown 帧后父进程关 stdin→EOF→SIGKILL，与排空竞态，排空可被硬杀截断 | 高 |
| 17 | 同模型并发 lease 上限 | 未发现 | `server/residency/mod.rs:259`（`leases: BTreeSet<u64>`）、`:1261-1295`（`grant_ready/make_lease` 无上限检查） | Ready 且同模型→直接 grant lease | 单例 residency 同模型 lease 无界，背压全靠 Engine（#24）；Service 层不拒 | 高 |
| 18 | 异模型排队上限 | 未发现 | `server/residency/mod.rs:794`（`queue: VecDeque`）、`:1144-1160` 入队无容量检查 | 异模型/Loading/Releasing→入队等待替换 | 队列无界、无等待超时（#3）、无 429；内存随 waiter 线性涨 | 高 |
| 19 | Actor inbox 有界性 | 未发现 | `server/residency/mod.rs:473`（`unbounded_channel`）；`server/residency/supervisor.rs:281` 同为 unbounded | 所有 residency 命令经 unbounded mpsc | 命令洪泛无背压，actor 落后时内存无界积压 | 高 |
| 20 | 429 / 限流 | 未发现 | service/serving 无 429/RateLimit（429 仅出现在出站 HF 客户端 `models/download.rs:2603`、`models/preview.rs:136`） | 入站请求无限速 | 单客户端可打满排队与 Engine；过载只表现为 503（#24）或无限排队 | 高 |
| 21 | 配额 / 租户隔离 | 未发现 | 无 tenant/quota 概念（grep 仅 CPU quota `server/machine_budget.rs:41`）；单一 token（#9） | 全部调用方共享单例 residency 与队列 | 无 per-client 公平性；一调用方 warm/排队可饿死他人（#23） | 高 |
| 22 | cache_salt 提示缓存分区 | 已实现 | `serving/chat.rs:183-186,1692-1708`（≤1024 字符校验）；`anthropic.rs:80,348`；`responses.rs:126,1372` | 三协议→partition→Engine 提示缓存分区 | 唯一隔离维度，仅缓存分区，不构成租户隔离/配额 | 高 |
| 23 | warm 优先级与防饿死 | 部分实现 | `server/residency/mod.rs:1144-1160`（warm `push_front` 插队首，注释明示优先于排队 inference）；`:1104-1120`（新 acquire supersede 异目标排队 warm）；`:1052` warm 可抢占进行中加载 | warm 入队→队首；连续 warm 可反复插队 | inference 可被 warm 流饿死，无 aging/公平；supersede 只淘汰旧 warm，不保护 inference | 高 |
| 24 | Engine 背压→503+Retry-After | 已实现 | `inference/engine/src/worker/session.rs:828`（`DispatchError::Full→Overloaded`）；`serving/error.rs:302`（Overloaded→503 retryable）、`:134-135,259-266`（`Retry-After: 1`） | Service 无背压（#17-19），Engine 请求容量满→Overloaded→503+Retry-After:1 | 背压下沉 Engine；但排队在 residency 的请求到不了 Engine，无此信号、只无限等 | 高 |
| 25 | machine_budget/allocator/memory_domains 定位 | 部分实现 | `server/machine_budget.rs:41-65`（CPU quota 分 Serving/Background 线程份额）；`server/allocator.rs:1-10`（glibc arena/trim 堆策略）；`server/memory_domains.rs:1,42`（内存域命名/分配投影） | 启动设线程份额、堆策略；分配信息投影给实例状态 | 均非请求级预算/准入：不限并发、不限 token、不限单请求资源 | 高 |
| 26 | 准入评估 verdict→422 | 已实现 | `server/residency/controller.rs:579-590`（DoesNotFit→`InventoryError::DoesNotFit`）；`api/lib.rs:579-583`→422 `model_does_not_fit`；`serving/error.rs:373-379` 同映射 | 冷加载前 assessment→DoesNotFit 拒绝加载 | 真准入之一；评估等待上限 600s（#4）；verdict 基于静态 fit，非运行时负载 | 高 |
| 27 | Engine 资源计划不足→503 | 已实现 | `serving/error.rs:330`（`InsufficientMemory`→503 retryable）、`:333` 内存观测不可用 503；load 侧 `:340-343` | Engine 计划/加载内存不足→503+Retry-After:1 | 真准入之二；与 #24 同为 retryable 503，客户端靠 code 区分 | 高 |
| 28 | 会话状态 | 部分实现 | `serving/responses.rs:1-3,2112-2115`（WS per-connection 历史，只存最近一条，`store:false` 不持久）；`:1360-1362`（HTTP `previous_response_id` 不支持）；`:2236` history 为连接内变量 | HTTP 无状态（全量 input）；Responses WS 连接内最近一条续接 | 无服务端会话存储/过期/跨连接恢复；断线即丢历史 | 高 |
| 29 | OTLP traces+logs（opt-in） | 已实现 | `server/telemetry.rs:62-70`（无 endpoint 只 stderr）、`:82-120`（Span/Log exporter，HttpJson，1s batch）、`:219-224`（`MAGNITUDE_OTEL*`/`OTEL_EXPORTER_OTLP_*`） | env 配置→OTLP 导出；未配置零导出 | opt-in；无 metrics 信号（#32）；worker 进程只 stderr（`:192` init_worker） | 高 |
| 30 | 日志/导出凭据脱敏 | 已实现 | `server/telemetry.rs:260-312`（`hf_***`、`Bearer ***`）、`:349-376`（RedactingHttpClient 导出前脱敏）、stderr Redacted writer | tracing 事件→stderr/OTLP 前脱敏 | 覆盖 HF token 与 Bearer；其他密钥形态不在规则内 | 高 |
| 31 | traceparent 提取 | 已实现 | `server/telemetry.rs:171-188`（`http_request_span`+propagator extract+set_parent）；`:61` TraceContextPropagator | 入站 W3C trace context→http.request span 父级 | 仅入站提取；出站 HF 请求是否注入未核（待核实） | 高 |
| 32 | /metrics 与聚合指标 | 未发现 | 无 `/metrics` 路由（`api/lib.rs:301-395` 全路由表）；无 MeterProvider/prometheus/counter（grep 空） | — | 无请求数/延迟/队列深度/lease 数等聚合指标；观测靠日志+trace+实例状态接口 | 高 |
| 33 | health 深度检查 | 未发现 | `api/lib.rs:641-650`（`ready: true` 硬编码，只回 identity） | 不查 residency/worker/下载/磁盘 | 进程活着即 ready；worker 全挂、模型不可用时 health 仍 200 ready:true | 高 |
| 34 | 请求 ID 贯穿 | 部分实现 | 三套计数器：`api/lib.rs:83`、`serving/error.rs:13`、`serving/lib.rs:49-61`（`next_id` 前缀计数）；`api/lib.rs:629` 错误响应 `x-request-id` | 管理错误、协议错误、协议对象 id 各自计数 | 同一请求在不同层 id 不一致、成功响应多无 x-request-id；日志 span 不带 request id，跨层追踪靠 trace（#31） | 高 |
| 35 | Token 用量聚合统计 | 未发现 | per-request usage：`serving/chat.rs:541`、`responses.rs:159`、`anthropic.rs:306`；无聚合存储/接口 | 每响应带 usage；服务端不累计 | 无总量/按模型/按调用方统计，重启更无（#43）；计费/配额无数据基础 | 高 |
| 36 | 错误格式与状态映射 | 已实现 | `serving/error.rs:1-3`（OpenAI 风格 `{error:{message,type,param,code}}`）、`:271-390`（400/404/409/422/500/503 分类表）；`api/lib.rs:528-618` 管理侧同风格映射 | Engine/Load/Model/Inventory 错误→统一分类→HTTP | 映射完整、retryable 标记+503 Retry-After；例外 401（#13）与 in-stream（#37） | 高 |
| 37 | In-stream error 格式 | 部分实现 | `serving/chat.rs:893-899`（SSE `event: error`）、`:1757`（首帧后失败皆 in-stream）；`responses.rs:2084-2088` WS error 事件；`anthropic.rs:1145,1221` | 流已打开（200）后失败→流内 error 事件 | HTTP 状态恒 200，客户端须解析流内错误；与 #36 的状态码语义不一致（协议惯例，但需客户端适配） | 高 |
| 38 | 优雅关闭信号链 | 已实现 | `server/main.rs:324-340`（SIGINT+SIGTERM，unix）；`:279-291`（axum `with_graceful_shutdown`→watch 置 true→`runtime.shutdown()`） | 信号/parent shutdown（#16）→停接新连接→排空→分层 runtime shutdown | Windows 只有 ctrl_c；见 #39 无排空上限 | 高 |
| 39 | 排空超时 | 未发现 | `server/main.rs:279-291` graceful 无 deadline 包裹 | axum 等全部连接结束才返回，之后才 runtime.shutdown | 长 SSE/WS/挂死生成可无限拖住退出；最终靠 parent watchdog SIGKILL（#16）或外部 kill | 高 |
| 40 | 分层 runtime shutdown 与下载保全 | 已实现 | `server/store_runtime.rs:443-470`（shutdown_compute→downloads shutdown，注释：保 partial+持久请求）、`:700-704` SwappableRuntime::shutdown；`models/download.rs:723`（停下载不丢 partial）；启动 resume `store_runtime.rs:286-288` | 进程关闭→停评估/候选/residency/测量→停下载保 checkpoint；重启 resume 请求下载 | 下载可恢复；其余运行时状态不恢复（#43） | 高 |
| 41 | ModelInstances::shutdown 等待 | 部分实现 | `server/residency/controller.rs:198-202`（只 `task.abort()` 不 await）；`server/residency/mod.rs:1968-2000` actor 内 shutdown 分状态 `worker.end/abort` | shutdown_compute→instances.shutdown→abort actor | abort 后不等待 actor/worker 收尾完成即继续；收尾靠 drop 与 watchdog（#42），无完成证明 | 高 |
| 42 | Worker 优雅释放分级 | 部分实现 | `server/residency/controller.rs:66-71`（`GRACEFUL_EXIT=2s`、`INTERRUPTED_ANSWER=500ms`）、`:1000-1075` `release_worker_process`（shutdown→等答→超时 terminate）；`server/worker_process.rs:303-390` parent watchdog（父死自杀） | 正常替换/停止走分级释放；进程关闭走 #41 abort，不走此路径 | 优雅释放只在 residency 正常释放时；进程退出靠 worker drop-reaper+parent watchdog 硬回收 | 高 |
| 43 | 重启恢复范围 | 部分实现 | `server/store_runtime.rs:245-288`（启动重建 inventory/instances 空驻留+resume 下载）；`serving/responses.rs:2112` 会话不持久；#34/#35 计数与统计为内存态 | 重启→恢复库存扫描与下载请求；驻留模型、WS 会话、请求计数、token 统计、运行时改动全丢 | 冷启动后首请求付全额加载；运行时配置（设备/存储根/HF 凭据）是否由 owner 重注入见待核实 | 高 |

## 最大缺口（按风险排序）

1. **无请求级超时 + 无排空超时（#1/#3/#39）**：排队/加载/生成/关闭排空全无界，唯一兜底是客户端断开与 parent watchdog SIGKILL。
2. **鉴权全有全无（#8/#11/#14）**：默认无 token 全开放；设了 token 也是管理与推理同权；改绑 0.0.0.0 无护栏、无 TLS。
3. **Service 层零背压（#17/#18/#19/#20）**：lease、异模型队列、actor inbox 全无界，无 429/限流/配额；背压只在 Engine 入口（503），排队者连拒绝信号都拿不到，warm 还可插队饿死 inference（#23）。
4. **可观测性缺聚合面（#32/#33/#35）**：无 /metrics、无 token 聚合、health 恒 ready；过载与故障只能从日志/trace 事后看。
5. **关闭收尾无完成证明（#16/#41/#42）**：abort 不等待、优雅 worker 释放不走进程关闭路径、watchdog 与排空竞态。

## 待核实项

1. hyper/axum 底层默认（header 读超时、keep-alive、连接数上限）是否构成隐含界限：源码未显式配置，未查依赖默认值与实测。
2. 出站请求（HF 下载/预览）是否注入 traceparent、是否有独立超时：本轮只核入站与 telemetry，未追 `models/` 出站客户端配置。
3. 运行时改动持久化：`PUT /api/v1/model-store`、设备选择、HF 凭据写入后是否落盘、重启是否自动恢复，还是靠 owner 进程重注入——源码显示启动参数注入（`server/main.rs:63-84`），运行时写路径未追到底。
4. 非流式请求客户端断开时，Engine 侧生成是否真被取消（drop 链在 serving 投影层已证，Engine session 层取消语义属 M1-01 范围）。
5. Windows 路径：parent_control `TerminateProcess` 与 worker watchdog 仅静态阅读，未实测；SIGTERM 等价物缺失的影响未验。


---

# C. 模块结构与测试实测

# M1-03 子任务 C：Service/API 模块结构与测试实测

- 仓库：`~/workspace/magnitude-next`，HEAD `1ca0ab58d50ad288ce94f0fa35b9d6ef5902be0d`（实测 `git rev-parse HEAD`，工作区干净）。
- 只读审计：未改生产源码/分支，未推 GitHub；仅 `cargo test` 产生 `inference/target/` 构建产物。
- 环境：本机无 GPU，内存约 8GB，共享 CPU 约 1.5 核；工具链 rust-toolchain.toml 锁定 1.91.1。先按任务要求 `CARGO_BUILD_JOBS=2`，后因双 rustc 抢内存（单个 RSS 2.4–3.5GB）改 `CARGO_BUILD_JOBS=1`（更省内存）。
- 口径：测试存在 ≠ 通过；下表数字均为本机实测。跑不了的标未执行及原因。注：审计中途 runtime 重启一次，/tmp 日志丢失，target 缓存保留；重启前已确认的数字（contracts/utils/api 与 serving 的编译超时）据当时终端输出记录。

## 1. 模块结构

规模为实测（`find -name '*.rs'` 计数 + `cat | wc -l`，含测试代码；server 含 `tests/` 5 文件）。

| crate | 路径 | .rs 文件 | 行数 | bin 目标 | 角色 |
|---|---|---:|---:|---|---|
| magnitude-service-api | inference/service/api | 2 | 4,078 | `export-openapi`（src/bin/export-openapi.rs）+ lib | 管理 API 路由/handler/OpenAPI 导出；单文件 lib.rs 4,067 行（含 31 个测试） |
| magnitude-service-server | inference/service/server | 38（src 30 + tests 5 + 其余） | 39,516 | `magnitude-inference`（src/main.rs，含 `inference-worker` 子命令）+ lib | 服务进程装配：residency/assessment/hardware/store_runtime/worker_process/telemetry 等 |
| magnitude-service-contracts | inference/service/contracts | 4 | 5,038 | 无（纯 lib） | 线协议类型（models.rs/inventory.rs/bootstrap_protocol.rs），可选 `openapi` feature（utoipa） |
| magnitude-service-models | inference/service/models | 31 | 46,066 | 无（纯 lib） | 模型目录/下载/HF/库存/本地模型（见 M1-06 边界） |
| magnitude-service-catalog-tool | inference/service/catalog-tool | 5 | 2,019 | bin（src/main.rs，包名即 bin 名） | 发布目录构建/审计工具（clap 子命令） |
| magnitude-kernel-formation | inference/service/kernel-formation | 4 | 682 | bin（src/main.rs） | 用各 GPU 后端真实工具链形成 native kernel；非 default-member（`seismic/coverage` feature 不进默认构建） |
| magnitude-service-utils | inference/service/utils | 7 | 812 | 无（纯 lib） | blocking/file_cache/owner/process/sparse_file/windows_process |
| magnitude-serving | inference/engine/serving | 12 | 10,754 | 无（纯 lib） | 推理协议唯一实现：OpenAI Chat/Responses（HTTP+SSE+WebSocket）、Anthropic Messages+count_tokens；tests.rs 3,158 行/80 个测试 |

workspace 成员：以上 8 个均为 `inference/Cargo.toml` members；除 kernel-formation 外均为 default-members。

### 依赖图（文字，`→` = 依赖；只列 workspace 内依赖）

```
magnitude-service-server (bin magnitude-inference)
  → magnitude-service-api → magnitude-service-contracts[openapi], magnitude-serving
  → magnitude-service-contracts, magnitude-service-models, magnitude-service-utils
  → magnitude-serving → magnitude-engine, magnitude-chat, magnitude-service-utils
  → magnitude-engine, magnitude-executor, magnitude-artifacts
  → seismic, seismic-threads, seismic-threads-tokio
magnitude-service-models → magnitude-service-contracts, magnitude-service-utils,
  magnitude-artifacts, seismic-io, seismic-lang, seismic-threads (+ hf-hub/reqwest)
magnitude-service-catalog-tool → magnitude-service-models, magnitude-service-contracts,
  magnitude-artifacts, seismic-io, seismic-threads, seismic-threads-tokio
magnitude-kernel-formation → magnitude-service-server, magnitude-kernels,
  seismic[coverage], seismic-io (+ build-dep magnitude-source-identity)
magnitude-service-contracts → （无 workspace 内依赖；serde/thiserror/futures-util/unicode-normalization，可选 utoipa）
magnitude-service-utils → seismic-threads
magnitude-serving → magnitude-engine, magnitude-chat, magnitude-service-utils（注释明示：Engine core only: no Seismic, no service types）
反向引用：magnitude-engine → magnitude-service-utils；engine/cli → magnitude-serving；evaluation/harness → magnitude-serving
```

依赖方向结论：

- Service 层整体在 Engine/Seismic 之上：server 是唯一同时直连 engine+executor+seismic 的装配点；api 只经 serving+contracts，不直连 engine/seismic；contracts 零内部依赖，是最底层线协议。
- serving 位于 engine/ 内、被 service/api 与 engine/cli 共同挂载（同一协议实现两处复用）；serving 不依赖 seismic、不依赖 service 类型（其 Cargo.toml 注释与实际依赖一致），但依赖 `magnitude-service-utils`——engine 侧 crate 反向依赖 service/utils，且 magnitude-engine 本身也依赖 magnitude-service-utils，是依赖图里唯一的方向倒置点（utils 实为共享基础库，挂在 service/ 名下）。
- kernel-formation 反向依赖 server（用其 assessment 枚举目录模型请求），且被排除出 default-members，属发布流水线工具而非运行时路径。
- 编译代价实测：serving/api 因经 engine 拉入 seismic-native-cpu、magnitude-kernels-cpu（profile.dev 中 opt-level=3）、magnitude-kernels-contracts（生成代码）等大 crate，本机单 crate 编译以十分钟计（见 §3），这是 Service 层测试在本机/CI 难以常跑的直接原因之一。

### 与 M1-06（模型目录/下载）的边界

- M1-06 主体：`magnitude-service-models`（catalog/download/download_service/hugging_face/inventory/custom_models/header_cache 等 31 文件 46k 行，是本组最大 crate）+ `magnitude-service-catalog-tool`（发布目录构建）。
- 本子任务只报其结构与测试实测，不审目录/下载逻辑正确性。
- 交界处：contracts 的 models.rs 线类型（两边共用）；api 的 `/api/v1/downloads*`、`/api/v1/sources/hugging-face/*`、`/api/v1/local-models*` 路由面；server 的 model_store/store_runtime 装配。审 M1-06 时这三处是入口。

## 2. CI 覆盖核实

实读 `.github/workflows/` 全部 19 个 yml，`cargo test`/`cargo nextest` 只出现在两个文件：

| workflow | 触发 | cargo test 内容 |
|---|---|---|
| phase-a2-production.yml | push/PR 到 `production/phase-a2-dual-guard`、`audit/phase-a2-1-panic-matrix-daa0be`、`fix/p3-reactor-teardown-lifecycle` 三个分支 | `cargo test --manifest-path inference/Cargo.toml -p seismic-cuda -p seismic-runtime --locked --no-fail-fast`（另有同范围 cargo check） |
| desktop-native.yml | PR 改动指定路径（packages/daemon-management、desktop、cli、inference/service/utils/**、server 三个文件等）/手动/被调用 | Windows job 内一条：`cargo test --locked -p magnitude-service-utils windows_process::tests -- --test-threads=1`（仅 utils 的 windows_process 子集） |

结论：与 M1-01/M1-02 的确认一致且仍如此——Service/api/serving 的测试基本不在 CI 内。唯一例外是 desktop-native 在 Windows 上跑 utils 的 windows_process 测试子集。api、serving、server、contracts、models、catalog-tool、kernel-formation 的测试在任何 workflow 中都不执行（release-build.yml 只构建/打包、跑 kernels:form 与验收脚本，不跑这些 crate 的 cargo test；grep 全 workflows 无其包名出现在 test 命令中）。phase-a2 也只挂三个特性分支，不覆盖 main 的常规 push/PR。

## 3. 测试实测（逐 crate）

命令：`cargo test --locked -p <crate> --no-fail-fast`（inference/ 下）。实测结果：

| crate | 结果 | pass | fail | ignored | 备注 |
|---|---|---:|---:|---:|---|
| magnitude-service-contracts | ✅ 已执行 | 24 | 0 | 0 | doc-tests 0；编译约 79s |
| magnitude-service-utils | ✅ 已执行 | 2 | 0 | 0 | Linux 上仅 2 个可跑（file_cache/sparse_file）；7 个 windows_process 测试 cfg(windows) 不编译。CI 的 desktop-native 在 Windows 跑那 7 个子集 |
| magnitude-service-models | ✅ 已执行 | 371 | 1 | 0 | 见下：唯一失败为环境问题，复跑通过，有效 372/372。doc-tests 0。测试执行 83.85s |
| magnitude-service-catalog-tool | ✅ 已执行 | 12 | 0 | 0 | 测试执行 10.21s |
| magnitude-serving | ❌ 未执行（编译超时） | — | — | — | 三次尝试均未进入测试执行，见下。静态测试数 101 |
| magnitude-service-api | ❌ 未执行（编译超时） | — | — | — | 两次尝试均未进入测试执行，见下。静态测试数 31 |
| magnitude-service-server | ❌ 未执行 | — | — | — | 依赖链含 serving/api 全部大 crate + executor/opentelemetry，未单独尝试完整编译（同瓶颈必然超时）；静态测试数 275，另 residency_lifecycle 无 harness 需设备主机。按任务口径列测试数 |
| magnitude-kernel-formation | ❌ 未执行 | — | — | — | 依赖 server + seismic[coverage] 变体，同瓶颈；静态测试数 7 |

### models 唯一失败定性：环境，非缺陷（已验证）

- 失败：`weight_lineage::tests::a_file_is_sampled_where_its_header_locates_the_tensors`，panic 于 weight_lineage.rs:516：`header-only file: Os { code: 28, kind: StorageFull, message: "No space left on device" }`。
- 原因：本机 `/tmp` 为 512MB tmpfs，测试写大临时文件写满（实测 `df` 确认；工作盘 150G 仅用 10%）。
- 验证：`TMPDIR` 指向工作盘后单测复跑 `--exact` 通过（1 passed，18.92s）。故 models 有效结果 372/372 通过；原始全量跑记 371/372，失败归环境。

### serving/api 编译超时证据（未执行原因）

瓶颈不在被测 crate 本身，而在其 engine 依赖链的三个大 crate（profile.dev 对其设 opt-level=3）：`seismic-native-cpu`、`magnitude-kernels-cpu`（注释自述 29K 行 CPU SIMD launchers）、`magnitude-kernels-contracts`（生成代码）。本机共享 CPU 约 1.5 核、内存 8GB：

1. api，CARGO_BUILD_JOBS=2，timeout 1500s → exit 124，卡在 magnitude-kernels 编译，未进入测试。
2. serving，CARGO_BUILD_JOBS=2，timeout 1500s → exit 124，卡在 magnitude-kernels-contracts（单个 rustc RSS 约 3.4GB）。
3. serving，CARGO_BUILD_JOBS=1，timeout 3600s → exit 124；seismic-native-cpu 单 crate 编译约 50 分钟后完成并缓存，随后卡在 magnitude-kernels-cpu。
4. 其后 api leg（jobs=1）编译 magnitude-kernels-cpu 26 分钟未完时 runtime 重启中断；重启后 serving 再试（jobs=1），magnitude-kernels-cpu 单 crate 45 分钟仍未完成，主动终止转跑 models/catalog-tool。

结论：serving/api/server/kernel-formation 的测试在本机当前资源下无法在合理窗口内完成首次编译，标未执行；这本身是审计发现——Service 层测试的首次编译成本（经 engine 拉入 opt-level=3 的 kernel 大 crate）高到本机数小时量级，与 §2 中 CI 不跑这些测试互为因果。target 缓存已保留（约 38GB），后续在更强机器或缓存续编下可继续。未做任何降低 opt-level/改 profile 的尝试（那会改变被测构建口径）。

## 4. 测试覆盖面抽查

测试分布（`#[test]`/`#[tokio::test]` 静态计数，全组 825 个；含 cfg(windows) 等本机不编译的）：serving 101（tests.rs 80 + responses.rs 13 + error.rs 4 + media.rs 3 + chat.rs 1）、api 31、contracts 24、utils 9（其中 windows_process 7）、catalog-tool 12、kernel-formation 7、models 366、server 275（含 tests/ 集成 12 + residency_lifecycle 无 harness）。

### 路由/handler

- api：`app()` 共 29 条受保护路由（含 `/v1/models`、`/openapi.json`）+ `/health` + merge serving 路由（实测 `.route(` 计数 30）。代表性测试（api/src/lib.rs 内联）：`hardware_endpoint_returns_the_provider_snapshot`、`local_models_list_and_refresh_return_custom_and_unsupported_models`、`candidate_routes_inspect_list_drafters_and_assess`、`download_routes_list_start_cancel_and_acknowledge`、`exposes_the_authoritative_model_instances_snapshot`、`hugging_face_endpoints_expose_live_search_and_immutable_resolution`、`standard_models_list_the_served_context`。未配置域的错误路径有 `local_model_routes_report_an_unconfigured_domain`、`candidate_routes_report_an_unconfigured_domain`。
- serving：6 条协议路由（/v1/chat/completions、/v1/responses GET+POST、/anthropic/v1/messages、count_tokens、templates/apply、properties）。tests.rs 以 fake model 走真实 router：`fake_model_serves_openai_compatible_sse`、`template_application_and_properties_are_host_only`、`anthropic_count_tokens_is_host_only`、`unknown_models_are_not_found_on_every_protocol`。

### SSE / 流式

- serving 覆盖较密：`streams_reasoning_content_tool_calls_finish_usage_and_timings`、`failure_after_commit_is_an_explicit_stream_error_without_success_sentinel`、`streaming_context_overflow_uses_protocol_native_http_errors`、`responses_stream_uses_the_same_model_pipeline`、`anthropic_stream_follows_message_and_content_block_lifecycle`、`dropping_a_committed_stream_cancels_the_generation`、`progress_stream_opens_before_pending_model_binding_finishes` 等。
- api 事件流：`invalid_inference_event_topics_are_rejected_before_opening_a_stream`、`inspection_stream_reports_progress_in_order_then_the_inspection`、OpenAPI 契约类 `exported_invalidation_stream_requires_snapshot_refresh_after_reconnect`。

### 鉴权

- 有且仅有一条直接测试：`private_routes_require_the_owner_capability_but_health_does_not`（api lib.rs:2854，断言无/错 capability 时 401、/health 放行、协议路由同样受保护）。authorize 为手写常数时间 Bearer 比较（lib.rs:397-417）。
- HF credential：`the_hugging_face_credential_is_write_only_and_absent_means_anonymous`、`an_empty_hugging_face_token_is_rejected`；server 集成 `hub_credentials::the_hub_client_never_presents_a_token_from_the_environment_or_the_token_file`。

### 错误路径

- serving：`invalid_chat_is_rejected_before_model_binding`、`engine_admission_refusals_map_to_integration_error_codes`、`rejects_network_image_urls_before_the_executor`、`responses_rejects_malformed_function_tools_instead_of_demoting_them`、`a_failed_response_concludes_nothing`。
- api：错误状态映射（400/404/409/422/500，lib.rs:501-603）有 OpenAPI 声明完整性测试 `exported_candidate_operations_declare_every_inventory_error_status`、`exported_model_admission_operations_declare_every_inventory_error_status`，及个别 400/409 断言；但逐 handler 的错误体形状覆盖不均（抽查所见，非全量核对）。

### 关键路径无测试 / 弱覆盖（抽查结论，待核实项已标注）

1. **Responses WebSocket 覆盖薄**：仅 responses.rs 内联 2 条（`websocket_disconnect_drops_the_turn_even_with_queued_requests`、`websocket_queued_frames_share_the_request_byte_limit`）；tests.rs 无 WS 测试，正常多轮 WS 会话/历史回放/错误事件形状无专门测试名（抽查范围内）。
2. **鉴权只有 1 条测试**：capability 未设置时全开放（`if let Some(capability)` 才挂中间件）这一分支、畸形 Authorization 头（非 UTF-8/无 Bearer 前缀）无专门测试名（抽查）。
3. **server 进程级路径靠无 harness 集成测试**：`tests/residency_lifecycle.rs`（harness=false）无 `--bundle` 时直接跳过（自述需设备主机+两个模型），本机与 CI 均不真正执行其 residency 全生命周期；`header_skeleton` 为 #[ignore]（需 rig 主机）；另有 2 个 #[ignore] 在 server src（catalog bundle、DSpark GGUF 环境变量）。
4. **utils 本机可跑面极小**：9 个测试中 7 个在 windows_process（cfg windows），Linux 上仅 file_cache/sparse_file 各 1 个；process/owner/blocking 无测试文件命中（抽查）。
5. **kernel-formation** 7 个测试全在 ledger/forming 逻辑层，真实工具链形成路径无测试（需 GPU 后端工具链，本机不可跑，属环境限制）。
6. **shutdown/优雅停机**：api 的 `until_shutdown`/shutdown watch 无对应测试名（抽查）；models download_service 与 server assessment 有各自 shutdown 测试。


---

## 9. 进度账本

| 任务 | 状态 | 证据 |
|---|---|---|
| M1-01 Inference Engine 审计 | 完成 | 57 条记录；templates 50 实测；scheduler 119/120 待定性 |
| M1-02 Seismic 与设备执行 | 完成 | 34 条记录；cuda 138/topology 47/memory 40 实测；量化 29/36 |
| replay quarantine 缺口修复 | 完成并推送 | 1ca0ab58d；144 全过（本地）；CI 开审时运行中 |
| M1-03 Service/API | **完成**（本文件） | 91 条记录；42 路由对账；contracts 24/utils 2/models 372/catalog-tool 12 实测；serving/api/server 未执行（编译超时） |
| M1-04 Daemon/Worker 生命周期 | 未开始 | 下一轮唯一接续任务 |
| M1-05 Agent/Skills/Memory | 未开始 | — |
| M1-06 模型目录/下载/Evaluation | 未开始（边界已在 §C.1 定界） | — |
| M1-07 硬件监控与资源管理 | 未开始 | — |
| M1-08 CLI/Web/Desktop | 未开始 | — |
| M1-09 自我优化与受控进化 | 未开始 | — |
| 四份长期资产文件 | 未开始 | — |

相邻风险记账（不在本轮扩大修复）：peer graph OutcomeUnknown 处置、
wait_word 出错处置（源自 replay 修复报告）。

**下一轮唯一接续任务：M1-04 Daemon、Worker 与生命周期管理审计。**
