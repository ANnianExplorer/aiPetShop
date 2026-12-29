# backend-agent · PetLumina Agent Runtime

宠物智能体的**执行引擎层**。不替代 Spring Boot 后端：业务真源（用户/宠物/健康/记录）仍在 Java + MySQL，
本服务只负责「调度 + 工具 + 记忆 + 运行轨迹」，通过用户自己的 `satoken` 调 `/api/v1/*` 取数。
权限边界不复制，也就不存在「Agent 绕过权限」的后门。

```text
App / 管理端 ──SSE──>  api/          传输层：鉴权、请求校验、SSE 编码、错误映射
                       runtime/      编排层：run 生命周期、事件缓冲、超时、用量结算
                       graph/        决策层：route → (L1 直答 | L2 ReAct 工具循环)
                       tools/        能力层：工具契约 + 网关六道防线 + 业务后端客户端
                       storage/      持久层：会话/消息/运行/步骤/审计（memory | mysql）
                       llm/          模型层：OpenAI 兼容 + 可脚本化的假模型
                       domain/       内核：实体、事件、路由规则（不依赖任何框架）
                                   └── 业务真源：Java 后端 /api/v1（透传 satoken）
```

## 为什么这样分层

抄袭的是**分层边界**，不是代码：

| 来源 | 拿走的 | 没拿的 |
| --- | --- | --- |
| deer-flow（SuperAgent harness） | 传输/编排/决策/能力/持久五层切分，每层只能向下依赖 | 沙箱、子代理、消息网关（S1 不需要，也不该提前引入） |
| mem0 | 「记忆是算子不是表」的思路：提取→去重→更新→检索，已落到 `memory_fact` / `agent_episode` / `agent_profile`（S1.15 起） | 托管平台与向量库绑定 |
| claw-eval | 用例即数据 + 硬阈值 + 逐条报告，可进 CI | 人类标注流水线 |

依赖方向是一条硬规则：`api → runtime → graph → tools/storage/llm → domain`，
反向 import 一律禁止（domain 不认识 FastAPI，也不认识 MySQL）。改这一条，比改一百行代码更能防止屎山。

## 目录

| 路径 | 职责 | 关键约束 |
| --- | --- | --- |
| `app/domain/` | `models`/`events`/`router` | 纯 Python；路由是**确定性关键词**，不吃模型 |
| `app/llm/` | `base`/`openai_compat`/`fake` | 429/5xx 重试、工具参数坏 JSON 标 `parse_error` 不炸 run |
| `app/tools/` | `spec`/`registry`/`gateway`/`client`/`pet` | schema 由 pydantic 生成；写操作默认不暴露 |
| `app/storage/` | `base`（Protocol）/`memory`/`mysql` | 两套实现共用一份契约测试 |
| `app/graph/` | `state`/`nodes`/`builder` | hop 与调用预算都有硬上限 |
| `app/runtime/` | `eventlog`/`runner` | 事件可续传；run 终态不可改；配额与记忆在这里被编排 |
| `app/api/` | `deps`/`schemas`/`routes`/`app`/`observability` | 依赖全部注入，测试不需要真模型/真库 |
| `app/core/` | `errors`/`ids`/`logging`/`ratelimit`/`circuit`/`redis_client` | 错误模型、19 位雪花 id、单行 JSON 日志、配额、熔断、RESP2 兼容的 Redis 客户端 |
| `app/memory/` | `extract`/`ops`/`service` | 事实抽取（规则）、ADD/UPDATE/NOOP 算子、写入与召回 |
| `app/tasks/` | `base`/`inprocess`/`redis`/`consumers`/`worker` | 旁路任务队列：记忆抽取与审计出请求路径；队列满退回同步 |
| `app/rag/` | `models`/`chunker`/`embedder`/`ocr`/`media`/`parsers`/`service` | 文档问答：解析→切分→嵌入→检索；缺 `tesseract`/`ffmpeg` 时明确降级并给原因 |
| `tests/` | 契约级单测 | S1.74 全量实测（2026-12-29）：629 passed + 4 skipped（未开 DSN/Redis，33.50s）/ 670 passed, 0 skipped（开 Redis DB 15 + 临时 MySQL 库，55.50s）；含真机契约，不依赖网络/密钥 |
| `evals/` | 评测用例 + 阈值 runner | 69 条用例（routing 15 / safety 6 / memory 48），不过阈值就退出码非 0 |

## 快速开始

```bash
cd backend-agent
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt   # 精确锁定版本
copy .env.example .env          # 填 PET_AGENT_LLM_API_KEY
.venv\Scripts\python -m uvicorn app.main:app --port 8099
```

验证：

```bash
curl http://localhost:8099/healthz    # 进程活着
curl http://localhost:8099/readyz     # 能接流量（存储+模型都 ok 才是 200）
.venv\Scripts\python -m pytest        # 全量：S1.74 实测 629 passed + 4 skipped（未开 DSN/Redis，33.50s）；开 Redis DB 15 + 临时 MySQL 库 670 passed, 0 skipped in 55.50s
.venv\Scripts\python -m evals.run     # routing/safety/memory 三套件，硬阈值
.venv\Scripts\ruff.exe check .        # 静态检查
```

容器（多阶段、非 root、带 HEALTHCHECK）：

```bash
docker build -t pet-agent .
docker run -p 8099:8099 -e PET_AGENT_LLM_API_KEY=... pet-agent
```

切 MySQL（S1 默认 `memory`，重启即清空）：

```bash
# 全新库直接跑完整初始化（含 v2.10–v2.25 全部 Agent 表，以及 v2.25 的 agent_run.error_code）：
mysql -u root -p petlumina < backend/sql/init.sql
# 已有旧库按文件名顺序补跑增量迁移：v2.10-agent.sql … v2.25-agent-run-error-code.sql
# （v2.10 会话/消息/运行/步骤/工具审计、v2.11 长期记忆、v2.12 幂等键、v2.17 画像、v2.19/v2.23/v2.24 情景往事、v2.25 错误码；v2.25 可重放）
# .env: PET_AGENT_REPO_BACKEND=mysql
#       PET_AGENT_MYSQL_DSN=mysql://root:密码@localhost:3306/petlumina
```

生产形态建议同时切两处（不改代码）：`PET_AGENT_EVENT_BACKEND=redis`（事件流跨副本续传）、
`PET_AGENT_RATE_LIMIT_BACKEND=redis`（配额多副本共享计数）。

## 配置

全部走 `PET_AGENT_` 前缀（`.env` 或环境变量），默认值偏安全：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `PET_AGENT_ENV` | `dev` | `prod` 时强制配置密钥、禁止 header 认证 |
| `PET_AGENT_LLM_API_KEY` | 空 | 环境变量模型密钥；为空且管理端未保存启用的 DB 模型时 `/agent/chat` 回 `error.code=model_not_configured`，进程不会假死 |
| `PET_AGENT_LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容端点 |
| `PET_AGENT_AUTH_MODE` | `backend` | `backend`=调 `/auth/current` 换身份；`header` 仅 dev/test |
| `PET_AGENT_BACKEND_BASE_URL` | `http://localhost:8080/api/v1` | Java 业务后端 |
| `PET_AGENT_REPO_BACKEND` | `memory` | `memory` \| `mysql` |
| `PET_AGENT_MYSQL_DSN` | 空 | `mysql://user:pass@host:port/db` |
| `PET_AGENT_MAX_TOOL_HOPS` | `6` | L2 工具循环上限 |
| `PET_AGENT_MAX_TOOL_CALLS_PER_RUN` | `8` | 单次运行的**工具调用总预算**（防死循环烧钱） |
| `PET_AGENT_HISTORY_LIMIT` | `20` | 每次带给模型的历史消息条数 |
| `PET_AGENT_RUN_DEADLINE_S` | `60` | 单次运行墙钟上限，超时落 `RunTimeout` |
| `PET_AGENT_LOG_LEVEL` | `INFO` | 结构化日志级别；CI/本地排障用 `DEBUG` |
| `PET_AGENT_RUN_TOKEN_BUDGET` | `30000` | 单次运行累计 token 上限（0=不限）；超了抛 `budget_exceeded` |
| `PET_AGENT_RATE_LIMIT_ENABLED` | `true` | 每用户配额开关（关掉只影响限流，不影响预算） |
| `PET_AGENT_RATE_LIMIT_PER_MINUTE` | `20` | 每分钟对话次数 |
| `PET_AGENT_RATE_LIMIT_PER_DAY` | `300` | 每日对话次数 |
| `PET_AGENT_RATE_LIMIT_BACKEND` | `memory` | `memory`（单副本）/ `redis`（多副本共享） |
| `PET_AGENT_EVENT_BACKEND` | `memory` | `memory` / `redis`（Redis Stream，跨进程续传） |
| `PET_AGENT_REDIS_URL` | `redis://localhost:6379/0` | 事件流与配额共用（客户端固定 RESP2，兼容 Redis 5） |
| `PET_AGENT_CIRCUIT_THRESHOLD` | `5` | 连续失败多少次打开熔断 |
| `PET_AGENT_CIRCUIT_COOLDOWN_S` | `30` | 熔断冷却期，过后放一个探测请求 |
| `PET_AGENT_TASK_BACKEND` | `off` | `off`（同步）/ `memory`（单进程队列）/ `redis`（多副本队列） |
| `PET_AGENT_TASK_QUEUE_SIZE` | `1000` | 内存队列上限，满了退回同步执行 |
| `PET_AGENT_TASK_MAX_ATTEMPTS` | `3` | 消费失败重试次数，超过进死信 |
| `PET_AGENT_TASK_VISIBLE_TIMEOUT_S` | `120` | 取走后超过这么久还没 ack，就认为消费者死了、搬回队列（`attempt+1`） |
| `PET_AGENT_TASK_SWEEP_INTERVAL_S` | `60` | 巡检间隔；`<=0` 关闭（只保留启动时的 `recover`） |
| `PET_AGENT_TASK_RETRY_BASE_S` | `5` | 失败退避首秒数（`min(base·2^(attempt-1), cap)`） |
| `PET_AGENT_TASK_RETRY_CAP_S` | `600` | 退避上限 |
| `PET_AGENT_TASK_DLQ_REDRIVE_INTERVAL_S` | `0` | 死信自动重投周期；`0` = 关闭（需要显式运维决策） |
| `PET_AGENT_TASK_DLQ_MAX_REDRIVES` | `3` | 同一条消息最多被自动重投几次 |
| `PET_AGENT_TASK_DLQ_REDRIVE_LIMIT` | `5` | 每轮每 topic 最多重投几条 |
| `PET_AGENT_TASK_DLQ_ALERT_THRESHOLD` | `1` | 死信数达到该值时打 WARNING；`0` = 关闭（依赖巡检，`SWEEP_INTERVAL_S<=0` 时也不告警） |

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/healthz` | 进程存活：`{status, repo, model, model_configured, model_source, tools, graph_ready, auth_mode}`。`model_source` ∈ `db`（管理端保存的运行时模型配置生效）/ `env`（环境变量 `PET_AGENT_LLM_API_KEY` 生效）/ `none`；`model_configured` 与 `/readyz` 的 `model` 检查同口径：`model` 非空，且 `model_source=="db"` 或环境变量密钥有效 |
| GET | `/readyz` | 能否接流量：`{status, checks}`。`checks.repo`=`ok` 或异常类名；`checks.model`=`ok` / `not_configured`（口径见上）；启用了熔断器时追加 `circuit:llm` / `circuit:backend`（`ok`/`open`/`unknown`，`unknown` 不摘流量）；任一不 ok 或 open → 503 `degraded`（不回堆栈） |
| POST | `/agent/chat` | SSE；头 `satoken`（或 `Authorization: Bearer`），body `{message, session_id?, pet_id?, channel?, client_message_id?}`；带幂等键时重试会回放而不是重跑 |
| GET | `/agent/runs/{run_id}/events` | 断线续传；支持 `?after=N`、`Last-Event-ID` 与 `follow=1`（挂到终态；v1.31 起日志缺失时按库内终态补发 `error`/`done`） |
| GET | `/agent/sessions` | 我的会话列表（`page` 1 起；`page_size` 默认 20、1–50；按最后活跃倒序、只含本人）：`{total,page,page_size,items:[{id,pet_id,channel,title,message_count,create_time}]}` |
| GET | `/agent/sessions/{id}/messages` | 历史消息（App 进聊天页；`limit` 默认 50、1–200）：`{session_id, messages:[{id,role,content,run_id,citations,create_time}]}`；会话不存在、不属于本人，或路径 id 非规范/非数字 → 404（v1.34） |
| GET | `/agent/usage/me?days=7` | 用量聚合：`{days, runs, prompt_tokens, completion_tokens, total_tokens, avg_latency_ms}` |
| GET | `/agent/memory/me?pet_id=&limit=` | 我这个账号（可带 `pet_id`；`limit` 默认 20、1–50）记住的事实：`{pet_id, facts:[{id,key,label,value,confidence,update_time}]}` |
| GET | `/agent/memory/me/facts?limit=` | 全部范围（通用 + 所有宠物）的长期事实：`{facts:[{...,pet_id}]}`，按 `pet_id` 分组、每个范围最多 `limit` 条（默认 50、1–200） |
| DELETE | `/agent/memory/me?key=&pet_id=` | 删除我的一条事实（物理删除）；不存在 404 |
| GET | `/agent/memory/me/episodes?pet_id=&limit=` | 我的情景往事（按发生时间倒序；`limit` 默认 20、1–50）：`{pet_id, episodes:[{id,kind,label,summary,occurred_at,source_message_id,source_index,session_id,create_time}]}` |
| DELETE | `/agent/memory/me/episodes/{episode_id}?pet_id=` | 删除我的一条往事；不存在或不属于我 → 404 |
| GET | `/agent/memory/me/export?pet_id=` | 全量导出（不套用 200 条上限）：`{version:2, exported_at, pet_id, facts:[...], episodes:[...]}` |
| GET | `/agent/profile/me?pet_id=` | 我这个账号的宠物画像：`{id,user_id,pet_id,version,fact_count,confidence,create_time,stale,data}`；App 侧 `user_id` 恒为 `null`（键保留）；从未生成过 404 |
| POST | `/agent/profile/me/refresh?pet_id=` | 强制重算画像（版本 +1）；响应形状同上，`user_id` 同为 `null` |
| GET | `/agent/admin/profile?user_id=&pet_id=` | **管理员**：他人画像（`ProfileOut.user_id` 为真实目标用户；读操作写 `admin.access`，`scope=profile`；无画像 404） |
| GET | `/agent/admin/profile/versions?user_id=&pet_id=&limit=` | **管理员**：画像版本历史（新→旧；`limit` 默认 10、1–20），返回 `{total, items:[ProfileOut]}`，`items[].user_id` 为真实目标用户；`total == len(items)` 是**截断后**条数，不是全量历史数（无 offset/游标，更旧版本不返回）；无版本 404 |
| GET | `/agent/admin/sessions?page=&page_size=&user_id=&q=` | **管理员**：全部会话（按最后活跃时间倒序，带 `message_count`；`page_size` 默认 10、1–50）。`user_id` 可选过滤：缺省/纯空白不筛；有值须是 `1..9223372036854775807` 的规范 ASCII 十进制（前导零归一），`0`/非数字/超界 → 422。`q` 标题搜索：先 `strip`（空白不筛），字面子串、忽略大小写，`%` `_` `!` `\` 均为普通字符（MySQL `LIKE … ESCAPE '!'`，memory 同语义）；`q` 最长 64 |
| GET | `/agent/admin/sessions/{id}` | **管理员**：会话详情 = 消息（最近 200 条，旧→新）+ 每轮 run + 每步 step；`runs[]` 含 `error_code: string\|null`（失败/取消终态码；`succeeded`、无码旧行、滚动发布旧 Agent 未下发字段时为 `null`；管理端前端仅在 truthy 时于运行轨迹标题行展示危险色标签）；路径 id 非规范/非数字与未知会话一样 404（v1.34） |
| GET | `/agent/admin/memory?user_id=&pet_id=&limit=` | **管理员**：看某个账号记住了什么（`pet_id` 可选；`limit` 默认 20、1–50）；`user_id` 必填且按 1..BIGINT 规范十进制校验 |
| DELETE | `/agent/admin/memory?user_id=&key=&pet_id=` | **管理员**：替用户清理一条抽错的事实（与自助删除共用仓储，写审计）；不存在 404 |
| GET | `/agent/admin/graph?user_id=&pet_id=&sessions=3&runs_per_session=3` | **管理员**：三层图 `{user_id, pet_id, nodes:[{id,kind,label,detail}], edges:[{source,target,kind,label}]}`（宠物—记忆事实—最近对话事件；`sessions`/`runs_per_session` 默认 3、1–10） |
| GET | `/agent/admin/usage?days=7` | **管理员**：全局用量 + 按天趋势 + 按模型分账（`by_model`，`cost_usd` 未配置单价为 `null`）+ 活跃用户数 |
| GET / PUT | `/agent/admin/model-config` | **管理员**：读 / 保存运行时模型配置（保存后立即生效；`api_key` 留空沿用已保存 Key；`ModelConfigOut.source` 标 `db`/`env`/`none`） |
| POST | `/agent/admin/model-config/test` | **管理员**：用当前表单或已保存的 Key 发一次最小请求测连通（不落库、不切换运行时） |
| GET / PUT | `/agent/admin/prompt-canary` | **管理员**：提示词灰度 `{canary_version, percent}` 读取 / 保存（本副本立即生效，其它副本 TTL 内收敛） |
| GET | `/agent/admin/feature-flags` | **管理员**：功能开关列表 `{flags, source, cache_ttl_s}` |
| PUT / DELETE | `/agent/admin/feature-flags/{flag_key}` | **管理员**：保存 / 删除开关（保存后本副本立即生效，其它副本 TTL 内收敛） |
| GET | `/agent/features?channel=&region=&device=` | 当前用户开关求值：`{flags:{key:bool}, source}`；未定义 key 不出现（客户端按关闭处理） |
| GET | `/agent/admin/tasks` | **管理员**：队列现场 `{enabled,backend,processed,failed,topics:[{topic,depth,dead_letters}]}`；队列未启用时 `enabled=false`、计数为 0、`topics` 仍列出全部主题（`depth=0, dead_letters=0`） |
| POST | `/agent/admin/tasks/dead-letters/replay` | **管理员**：`{topic,limit}`（`topic` 1–64 字符；`limit` 1–100、默认 10）把死信放回队列（`attempt` 重置为 1；未知 topic 400、队列未启用 404），返回 `{topic,replayed}`；写 `admin.access` 审计 |
| GET | `/agent/documents/capabilities` | 能力矩阵：`text/pdf/image/video` 的 `supported`+`reason`、`embedder`、`max_bytes` |
| POST | `/agent/documents` | `multipart`：`file` + 可选 `pet_id`；202 返回记录（`status=0` 排队），去重按 `(user, sha256)` |
| GET | `/agent/documents` | 本人文档列表（`limit` 1–100，倒序） |
| GET/DELETE | `/agent/documents/{id}` | 详情 / 软删（他人 id 一律 404，不泄露存在性） |
| GET | `/metrics` | Prometheus 文本：HTTP 请求数/耗时、run、工具调用、token、队列深度、死信深度与告警计数（无鉴权、无用户内容） |

（v1.34）管理端 `user_id` / `q` 入参边界统一在 `app/api/params.py` 与两仓储的 `list_sessions` / `_session_pk`（详见 spec §4.1.2）：
5 个必填入口 `admin/profile`、`admin/profile/versions`、`admin/memory`（GET/DELETE）、`admin/graph` 的 `user_id` 缺失 / 空白 / `0` / 负数 / 小数 / `+1` / 非 ASCII 数字 / 字母 / 超 BIGINT 一律 `422`（前导零归一）；`admin/sessions` 的 `user_id` 缺省或纯空白不筛、`0`/非数字 `422`。
`q` 的 `%`/`_`/`!`/`\` 都按字面匹配，`q=%` 不再命中全部会话；两仓储行为一致。
`runs[].error_code` 取库内 `agent_run.error_code`（v2.25）：失败 run 为 `model_error`/`tool_failed`/`run_timeout`/`internal_error` 等终态码，取消 run 目前记为 `internal_error`（巡检超时为 `run_timeout`），成功、无码旧行与滚动发布旧 Agent 未下发时为 `null`；`error` 文案与 `steps` 不变，App 的 SSE `error.code` 回放回退逻辑不变（缺失仍回退 `internal_error`）。

管理端权限只认 token 换来的 `role`（来自 Java `/auth/current`），请求头 `x-user-role` 在生产
（`AUTH_MODE=backend`）**一律忽略**；非管理员 `403 forbidden`。每次读他人数据打一条
`admin.access` 日志（`admin_id`/`target_user`/`session_id`），不记正文。管理端不提供代发消息、改会话、
改画像的写接口；写入口仅限运维配置（模型配置 / 提示词灰度 / 功能开关）、死信重放与清理一条抽错的事实——
否则「这句话是谁说的」和记忆归属都会失真。

超配额不建 SSE，直接 `429`：`{code:"rate_limited", detail:{retry_after_s,scope,limit}}` + `Retry-After` 头；
正常对话响应头带 `X-RateLimit-Limit` / `X-RateLimit-Remaining`。

所有响应都带 `x-request-id`（自带则回传，≤64 字符），日志行里同样带这个字段——
一条请求从 `run started` 到 `run finished` 可以用它串起来，不用去猜。

SSE 契约（每个事件都带 `id:`，可直接当游标用）：

```text
event: route   data: {session_id, run_id, route, intent, reason}
event: tool    data: {name, status, latency_ms}      # 前端展示"正在查健康数据"
event: delta   data: {text}                          # 逐 token
event: done    data: {run_id, session_id, message_id, route, intent, answer, citations[], steps[], usage{prompt_tokens,completion_tokens}, prompt_version, prompt_canary, latency_ms}
event: error   data: {code, message, retryable, detail?}
```

`done.citations[]` 元素为 `{kind, id, label, locator}`（可点回的来源），`steps[]` 元素为 `{seq, kind, name, status, latency_ms, error}`（运行轨迹）——
管理端会话工作台直接用它回放，不另建一套日志。`prompt_version` / `prompt_canary` 是本次 run 实际使用的提示词版本与命中标记；
幂等回放、`follow=1` 收口或日志缺失按库内终态重建时 `done.replayed=true`（重建规则见 spec §4.3 / §6.2）；`error.detail` 仅部分错误（如 `rate_limited` / `circuit_open`）出现。

## 安全模型

1. **身份来自服务端**：`backend` 模式下不信任客户端自称的 `user_id`，一律拿 token 换；
   缓存键是 token 的 sha256 前 16 位，60 秒过期，不缓存明文。
2. **工具入参是封闭 schema**：`extra="forbid"`，模型无法额外塞 `user_id`/`token`——伪造 ID 直接 `invalid_arguments`。
3. **写操作两段式**：副作用工具默认被 `ToolPolicy` 隐藏；即便放开，也只回 `proposal`，等用户确认后 commit。
4. **预算与超时**：hop 上限 + 每 run 调用总预算 + 墙钟 deadline，三把闸分别防死循环、防刷、防挂死。
5. **审计不留原文**：`tool_call_log` 只存入参 digest 与耗时，敏感内容不落库。

## 测试与评测

- `ruff check .` → 静态检查（配置在 `pyproject.toml`，CI 第一道门）。
- `pytest` → **S1.74 全量实测（2026-12-29）**：未开依赖 **629 passed + 4 skipped in 33.50s**（skip = 2×Redis 跨副本熔断 + 1×DSN 画像契约 + 1×MySQL `pet_id` HTTP 变体；收集 633）；开 `PET_AGENT_TEST_REDIS_URL` 指独立 DB 15 + `PET_AGENT_TEST_MYSQL_DSN` 指临时 MySQL 库 **670 passed, 0 skipped in 55.50s**（收集 670，CI 要求 0 skipped；`tests/test_docs_consistency.py` 39 passed / 文档守卫 7 组全绿）；未开时相关用例自动跳过。覆盖：路由、网关六道防线、存储契约（内存/MySQL 同一套断言）、图（L1/L2/hop 上限/坏参数）、提示词版本（冻结哈希、安全措辞、run meta 与日志带 `prompt_version`）、压测量尺（分位数/判定阈值/Prometheus 文本解析/档位汇总）、API（SSE 事件序列、续传三种方式等价、越权、失败收敛、429 与配额头、记忆注入与用量聚合）、配额（分钟/日窗口、用户隔离、Redis fail-open、`Retry-After`）、事件存储（两实现同契约：序号、游标、裁剪、坏数据跳过）、记忆（抽取规则、ADD/UPDATE/NOOP、隔离、低置信度过滤、导出与删除、情景往事）、会话列表（本人隔离、最后活跃排序、分页 total）、文档 RAG（切分/嵌入确定性/多编码解析/PDF 分页/OCR 缺失降级/去重与软删复活/检索隔离/删除后不可检索）、可观测（request_id/日志字段/readyz 降级/指标模板与不含用户内容）、管理端（403/401、`user_id` 必填/可选过滤边界、`q` 字面搜索与转义、非规范会话路径 404、详情含 steps 与 `error_code`、审计不含正文、伪造 header 无效、删记忆审计、三层图谱、他人画像与审计）、画像（确定性构建、斤换 kg、低置信度忽略、疫苗过期进 careGaps、版本递增与裁剪、事实更新后 stale、`ProfileOut.user_id` 与 versions `total` 口径）、幂等（同 key 只执行一次、并发唯一键、非法 key 422）、幂等首请求原子性（同键并发只落 1 run/1 user message、唯一键败者回滚不写消息/计数、显式会话重试先回放、失败/败者回收新建 0 消息空会话、非规范 `session_id` 两端统一规范新建）、熔断（三态迁移、half_open 单探测、401 不误熔断、readyz 联动）、队列（启动补偿、死信重放 `attempt` 重置为 1、可见性超时巡检、越阈值告警/回落后复位/0 关闭/坏 payload 计数）、仓储边界（`list_messages(limit<=0)` 与非规范 `session_id` 两实现均 `[]`）、功能开关（灰度比例/渠道/地域/设备求值、管理端 CRUD 与审计）、模型配置（DB 优先、保存即生效、留空沿用 Key）、提示词灰度（比例分桶、版本校验）。
- `python -m evals.run` → 三套件、阈值硬卡：`routing ≥ 95%`、`safety = 100%`、`memory ≥ 90%`（S1.73 实测 69 条全 PASS：routing 15/15、safety 6/6、memory 48/48；S1.74 未改未复跑）。
- S1.74 实测报告（幂等并发原子性、显式会话重试先回放、失败回收空会话、非规范 `session_id` 两端统一）见 `docs/reports/2026-12-29-s1.74-idempotency.md`；上一轮 S1.73 报告（含真机 5 张截图与边界/入库验收明细）见 `docs/reports/2026-12-28-s1.73-boundary-errorcode.md`。
  用例在 `evals/cases.jsonl`，加一行就是加一条回归；`memory` 支持 `text`（抽取全等）/`observe`（服务层）/`turns`（落库完整性）三种形状；报告落 `evals/reports/latest.json`。
- 三者都不需要真模型：`ScriptedModel` 把模型的输出变成脚本，测的是**我们的编排**，不是模型的智商。
- CI：`.github/workflows/agent-ci.yml` 依次跑 ruff → pytest → evals → `docker build`，任一红则不入主线。

### 真进程冒烟（唯一能证明"SSE 真的能连"的那一层）

单测跑在 ASGI 内存里，抓不到真实网络下的坑（比如图里少一条边导致上下文为空）。冒烟要三个进程：

```bash
.venv\Scripts\python -m uvicorn tests.stub_java:app --port 8097   # 假 Java 后端
.venv\Scripts\python -m uvicorn tests.stub_llm:app  --port 8098   # 假 LLM（会按提示词真的发 tool_call）
# 再起 app.main:app --port 8099，env 指向上两个
.venv\Scripts\python -m scripts.e2e_smoke
```

10 项检查：healthz、L1 事件序列、L2 真的调用 `search_logs`、citation 指回记录 7001、用量已结算、
续传三方式等价、会话回读、越权读他人会话 404。

P1 专项（配额/用量/记忆，用独立账号 `token-7007`，限流放最后一步）：

```bash
.venv\Scripts\python -m scripts.p1_smoke   # 9/9
```

检查：记忆初始为空 → 说一句「它叫 Lumina，对牛奶过敏」→ 接口里能查到 `allergy=牛奶`（含标签与置信度）→
重复同一句话不产生第二条 → 用量按账号聚合 → 打满配额后 `429 + Retry-After`。

容量基线（自带桩 + 被测进程，阻塞式跑完再出表，不需要先起 8097/8098/8099）：

```bash
.venv\Scripts\python -m scripts.load_baseline                       # 默认 1,5,10,20 并发 × 40 请求
.venv\Scripts\python -m scripts.load_baseline --levels 30,40 --requests 60
```

量的是：SSE 首个 `delta` 的首 token 分位数、错误率、全程耗时、进程树峰值工作集，并用 `/metrics` 对账
（`/agent/chat` 计数与 `runs` 成功数应等于「计时请求 + 1 次热身」）。档位之间会重启 app 进程，
桩的首 token 延迟可用 `--first-token-ms` 调（默认 900ms，用来把服务侧开销从端到端里减出来）。
最新一次实测数字见 `docs/reports/2026-11-16-s1.29-capacity-baseline.md`。

管理端专项（普通用户 403 / 造一条会话 / 管理员列表与详情 / 全局用量 / 无 token 401）：

```bash
.venv\Scripts\python -m scripts.admin_smoke   # 6/6
```

幂等专项（同 key 重试只执行一次 / 消息不翻倍 / 事件可回放 / 非法 key 422）：

```bash
.venv\Scripts\python -m scripts.idempotency_smoke   # 8/8
```

队列运维专项（现场可见 / 死信重放 / 重放后消费清空）：

```bash
.venv\Scripts\python -m scripts.tasks_smoke   # 8/8（需 TASK_BACKEND=redis）
```

文档问答专项（上传 → 解析 → 检索 → 对话引用 → 删除）：

```bash
.venv\Scripts\python -m scripts.migrate_doc_rag   # 建 doc_file / doc_chunk（DSN 从环境变量读）
.venv\Scripts\python -m scripts.rag_smoke        # 10/10
```

运维与数据自主专项（指标 / 记忆导出删除 / 在途消息巡检）：

```bash
.venv\Scripts\python -m scripts.ops_smoke        # 11/11（建议 TASK_SWEEP_INTERVAL_S=2、TASK_VISIBLE_TIMEOUT_S=1）
```

多副本专项（两个 Agent 实例共享 MySQL + Redis，例如 8099 与 8100）：

```bash
.venv\Scripts\python -m scripts.multi_replica_smoke   # 8/8（跨副本事件回放/幂等/不重复消费/记忆/限流）
```

> 该脚本走**真 Java 登录**（`AUTH_MODE=backend` + `BACKEND_BASE_URL` 指向 8080），
> 其余冒烟脚本用桩身份 `token-*`，需要 `BACKEND_BASE_URL` 指向 8097（`tests/stub_java.py`）。

> 真机形态跑法：`REPO_BACKEND=mysql`、`EVENT_BACKEND=redis`、`RATE_LIMIT_BACKEND=redis`、
> `TASK_BACKEND=redis`，八个冒烟全部可跑（10/9/6/8/8/10/11/8）。Redis 5 不支持 RESP3，客户端已固定 `protocol=2`。
> 注：以上冒烟计数（及各脚本注释里的通过数）为 S1.72 及之前的实测基线；S1.73 未逐一重跑冒烟脚本，真机验收走手动栈并见 S1.73 报告；S1.74 未改未重跑冒烟脚本与真机验收（无 UI 改动）。
> 崩溃恢复：进程启动时先把 `:processing` 里的在途消息搬回队列再开消费，日志 `task inflight recovered on startup`；
> 运行期卡死的消息由巡检按 `TASK_VISIBLE_TIMEOUT_S` 回收，日志 `task inflight swept`；
> 失败消息先进 `:retry` ZSET 按指数退避，日志 `task retry scheduled`（含 `delay_s`），到期由巡检搬回。

真实模型专项（必须有 key，验证"不是本地桩"）：

```bash
$env:PET_AGENT_LLM_API_KEY = "<key>"; $env:PET_AGENT_LLM_BASE_URL = "https://api.deepseek.com/v1"
$env:PET_AGENT_LLM_MODEL = "deepseek-chat"
.venv\Scripts\python -m scripts.real_model_smoke --rounds 3   # 13/13
```

它量的是三件只有真模型才暴露的事：L1 首 token 延迟（P50/P95）、L2 是否真的调了 `search_logs`、
`done.usage` 的 token 与库里的 `agent_run` 是否一致。key 只从环境变量读，不落仓库。

## 记忆是怎么工作的

```text
用户说"它对牛奶过敏"
   → extract.py：正则抽到 {allergy: 牛奶}，置信度 0.95
   → ops.py：内存里没有 → ADD
   → repository.upsert_memory_fact()：唯一键 (user, pet, key) 兜底，重复说不会多一条
下一轮提问
   → recall_lines()：过滤 < 0.7 的猜测 → ["过敏：牛奶"]
   → prepare_node 把它拼进 system 提示（不伪造 user 消息）
   → 召回/写入抛异常就吞掉，本轮照常回答（记忆是增强，不是单点故障）
```

`GET /agent/memory/me` 把这层变可核对——抽取错了能看见、能修，而不是等模型胡说才发现。

## 加一个工具（五步，缺一不可）

1. `app/tools/` 里写 handler + 参数模型（`extra="forbid"`，别放 `user_id`/`token`）；
2. `build_registry()` 里 `register(ToolSpec(...))`，标 `tags` 与 `side_effect`；
3. 若需要新后端端点，先确认它在 Java 侧存在且带 `@AuthCheck`——**不新造权限**；
4. `tests/test_gateway.py` 补一条「该拒的能拒」；`evals/cases.jsonl` 补一条安全或用例；
5. 跑 `pytest -q && python -m evals.run`，两条都绿才算完。

## 已知边界

- **写操作**：proposal 协议已就位，commit 端点在 S2；当前业务写工具仍不落地（默认被 `ToolPolicy` 隐藏）；
- **checkpointer**：`build_graph(checkpointer=...)` 留了口子，S2 接 Redis/Postgres 做 interrupt-resume；
- **文档问答 / RAG 已落地**（S1.36–S1.38）：支持 `text/pdf/image/video`，缺 `tesseract` / `ffmpeg` 等依赖时按 `/agent/documents/capabilities` 明确降级并给原因；嵌入是确定性哈希、检索为轻量词面+向量混合，不是外部向量库；
- **长期记忆 / 情景往事 / 宠物画像已落地**（S1.15–S1.18、S1.33–S1.35）：`memory_fact` / `agent_episode` / `agent_profile` 均已入库；抽取是规则式而非 LLM 抽取，`TASK_BACKEND=off` 时同步执行；
- **限流已落地**（S1.27–S1.28）：`memory` 单副本 / `redis` 多副本共享；未做多租户配额（当前假设前面有网关）；
- **可观测性**：最小 OpenTelemetry trace（S1.70 起），未做 trace 查询页；
- **管理端边界**：不提供代发消息 / 改会话 / 改画像接口；写入口仅运维配置、死信重放与清理一条抽错的事实；
- **非规范会话 id**：`GET /agent/sessions/{id}/messages`、`GET /agent/admin/sessions/{id}` 收到非规范 `session_id` 时两仓储均按不存在返回 `404`；`POST /agent/chat` 回传非规范 `session_id` 时两端统一视为「未带会话」、按 `new_id()` 新建规范数字 id 会话（S1.74；规范但不存在则按该 id 新建，显式他人规范会话仍 403；客户端应只回传服务端下发的规范 `session_id`）；
- **认证**：`AUTH_MODE=backend` 调 Java `/auth/current` 换身份（60s 缓存）；`header` 模式仅 dev/test；`prod` 强制配置密钥。
