# 规格：Agent Runtime HTTP/SSE 契约 v1.38

- 状态：Frozen（实现已按此验收；破坏性变更需升 v2）
- 日期：2027-01-01（v1.38 夜间维护：身份 `user_id` 统一规范——`header` 的 `X-User-Id` 与 `backend` 的 `/auth/current.id` 只接受规范正 BIGINT（JSON 整数或规范字符串），非法一律 401 且不写身份缓存（4.1.4 / I78）；情景相对时间越界钳位——`N 天前` / `N 周前` / `N 个月前` / 固定词 / 中文数字统一安全换算，结果早于 MySQL `DATETIME` 下界 `1000-01-01 00:00:00` 时钳到下界、`time_word` 保留原词，超长数字不再触发 `int()` 位数限制或 `OverflowError`（6.1.1 / I79）；v1.37 夜间维护：主键/事实键边界收口——运行与情景路径 id 仅接受规范正 BIGINT，非规范一律 404 且不下传仓储；事实键规范为 `[a-z][a-z0-9_.-]{0,63}`，两端写路径非法键抛 `ValueError`、读删列精确匹配并隐藏历史非规范行、列表排序统一到 `sort_memory_facts`；v1.36 夜间维护：管理端会话 `q` 统一 NFC + casefold 字面子串（两仓储共用 `session_title_matches`，不再用 MySQL `LIKE`/排序规则）/ 回放 `Last-Event-ID` 仅接受 1–19 位 ASCII 十进制且 ≤BIGINT 的游标 / 文档路径 id 仅接受规范 ASCII 正整数，非规范一律按查无此文档 404；v1.35 夜间维护：幂等并发占位原子化 / 回放先行扩展到显式会话 / 失败回收新建空会话 / 非规范 `session_id` 两端统一新建规范 id；v1.34 夜间维护：管理端 `user_id` / `q` / 非规范会话路径入参边界收口、`AdminRunOut.error_code` 透出、`list_messages` limit 边界与文档漂移纠偏；v1.33 夜间维护：`pet_id` 入参统一归一 / 身份下游故障与未处理异常错误语义 / usage 窗口 / v2.25 迁移可重放；v1.32 夜间维护：导出全量 / 管理端 limit 对齐 / 队列 Infinity 坏 payload 收口；v1.31 夜间维护：回放真相 / 流式重试不重复 / 队列坏消息收口；v1.30 夜间维护：agent-ci 真依赖 / 幂等回放归属 / 情景抽取边界；v1.29 情景 `source_index` / 四元幂等键 / 迁移 v2.24；v1.28 记忆全范围聚合 / 同消息多情景 / 最小 OpenTelemetry trace；v1.27 功能开关服务端消费约定；v1.26 功能开关消费端约定；v1.25 通用功能开关；v1.24 done 暴露提示词版本；v1.23 管理端消息 meta；v1.22 跨副本熔断；v1.21 管理端热改提示词灰度；v1.20 提示词灰度；v1.19 死信告警；v1.18 管理端按模型分账；v1.17 情景往事/错误码三语化；v1.16 提示词版本化；v1.15 记忆评测；v1.14 引用回跳；v1.13 断线续传；v1.12 退避重试；v1.11 宠物画像与 I33–I36；v1.10 管理端队列/记忆/图谱与 I30–I32；v1.9 记忆删除导出与 `/metrics`；v1.8 文档问答与 I23–I26；v1.7 App 会话列表与 I22；v1.6 队列运维接口；v1.5 记忆最终一致；v1.4 幂等与熔断；v1.3 管理端）
- 实现：`backend-agent/app/api/`
- 关联：[SDD](../sdd/pet-agent-sdd.md) · [ADR-0003](../adr/0003-sse-event-contract.md)

## 1. 范围

| 包含 | 不包含 |
| --- | --- |
| 健康检查、对话、运行事件续传、会话消息回读 | 管理端接口、知识库上传、写入类工具的执行 |

Base URL：dev `http://localhost:8099`；路径前缀 `/`（不带 `/api/v1`，网关层再补）。

## 2. 鉴权

| 项 | 规则 |
| --- | --- |
| 凭证 | 请求头 `satoken: <token>`，或 `Authorization: Bearer <token>` |
| 解析 | `auth_mode=backend` 时 Runtime 调 Java `GET /api/v1/auth/current` 换 `user_id`；`header` 模式仅 dev，读 `x-user-id` |
| 缺失/失效 | `401`，code `unauthorized` |
| 下游故障（v1.33） | `auth_mode=backend` 调 `/api/v1/auth/current` 遇 5xx / 超时 / 不可达 → `502 backend_error`（`retryable=true`）；熔断 → `503 circuit_open`；不再吞成 `400 invalid_request`；失败结果不写身份缓存 |
| 用户身份 | **只能来自凭证**；请求体里带 `user_id` 会被 `extra=forbid` 拒（422） |
| 身份规范（v1.38） | 两种模式解析出的 `user_id` 必须是规范正 BIGINT 字符串（1–19 位 ASCII 十进制、无前导零/符号/空白/非 ASCII 数字、`1..9223372036854775807`，复用 `canonical_primary_id`）。`header` 模式：`X-User-Id` 缺失/空 → 401「header 认证模式需要 X-User-Id 请求头」；非法值 → 401「X-User-Id 必须是规范的正整数用户 id」。`backend` 模式：`/auth/current` 返回的 `id` 只接受 JSON 正整数（非 `bool`、≤ 64 位有符号）或规范字符串，`01001` / `+1001` / ` 1001` / `0` / `true` / `1.0` / `[]` / `{}` / 缺失 / 超 BIGINT / 非对象响应一律 401「无法从登录态解析用户身份」；合法整数 `1001` 与字符串 `"1001"` 等价为 `"1001"`。非法身份在进入路由/仓储/限流/审计前拦下，且**不写身份缓存**（后端修复后同一 token 下次请求可恢复）；详见 4.1.4 与 I78 |

## 3. `GET /healthz`

200：

```json
{
  "status": "ok",
  "repo": "memory",
  "model": "deepseek-chat",
  "model_configured": true,
  "model_source": "env",
  "tools": ["get_health_summary", "get_pet_profile", "search_logs"],
  "graph_ready": true,
  "auth_mode": "backend"
}
```

`model_source` 取值 `db`（管理端保存的运行时模型配置生效）/ `env`（环境变量 `PET_AGENT_LLM_API_KEY` 生效）/ `none`（都未配置）；`model_configured` 与 `/readyz` 的 `checks.model` 同口径：`model_name` 非空，且 `model_source == "db"` 或环境变量密钥生效。`model_configured=false` 或 `graph_ready=false` 时服务仍存活，但 `/agent/chat` 会立刻回 `model_not_configured`。

## 3.1 `GET /readyz`

区分「进程活着」（`/healthz`）与「能接流量」（本接口）。不带鉴权，供编排系统探活。

200（就绪）：

```json
{"status": "ready", "checks": {"repo": "ok", "model": "ok", "circuit:llm": "ok", "circuit:backend": "ok"}}
```

503（未就绪）：`checks` 里对应项给出原因，且**不返回堆栈**：

```json
{"status": "degraded", "checks": {"repo": "ConnectionError", "model": "ok", "circuit:llm": "ok", "circuit:backend": "open"}}
```

| 检查项 | 通过条件 | 失败取值 |
| --- | --- | --- |
| `repo` | 存储真正可用：内存版恒 ok；MySQL 版执行 `SELECT 1` | 异常类名（如 `ConnectionError`） |
| `model` | 运行时模型就绪：`model_name` 非空，且 `model_source == "db"`（管理端保存的模型配置生效）或环境变量 `PET_AGENT_LLM_API_KEY` 非空 | `not_configured` |
| `circuit:llm` / `circuit:backend` | 熔断器未打开（`closed` / `half_open`；`half_open` 允许探活）；Redis 共享模式读不到状态时显示 `unknown`，**不摘流量**（fail-open） | `open` |

## 3.2 通用响应头与日志字段

| 项 | 规则 |
| --- | --- |
| `x-request-id` | 调用方可自带（≤64 字符）；缺失时服务端生成 `uuid4().hex` 并回写 |
| 日志 | 每行一条 JSON，必含 `ts/level/logger/msg`，并自动附加 `request_id`；有会话上下文时附加 `user_id` / `run_id` |
| 敏感数据 | 日志**不记录**消息原文，只记 `msg_chars`、`answer_chars`、`args_digest`(16 位摘要) |
| 未预期异常（v1.33） | 非 `AgentError` 的未处理异常兜底为 JSON `500 {"code":"internal_error","message":"服务内部错误","retryable":false}`，响应仍带 `x-request-id`，不泄露异常文案/堆栈；按 500 记访问日志与指标。流式响应开始后发生的异常不在兜底范围 |

## 4. `POST /agent/chat`

### 4.1 请求

```json
{ "message": "上次打疫苗是什么时候？", "session_id": "1794024057356000000", "pet_id": "5001", "channel": "app" }
```

| 字段 | 类型 | 必填 | 约束 |
| --- | --- | --- | --- |
| `message` | string | 是 | 1–4000 字符；服务端再 `strip()`，全空白 → 400 `invalid_request` |
| `session_id` | string? | 否 | ≤32；为空则新建会话 |
| `pet_id` | string? | 否 | ≤32 字符；按 4.1.1 归一（空/空白/`0` → 未指定，去前导零，非法 422）；随工具上下文下发 |
| `channel` | enum | 否 | `app` / `web` / `internal`，默认 `app`；不在 `allowed_channels` → 403 `forbidden` |
| `client_message_id` | string? | 否 | ≤64，`^[A-Za-z0-9_-]{1,64}$`；**幂等键**，见 4.2 |

未知字段 → **422**（`extra=forbid`，防止前端偷偷传 `user_id`）。`client_message_id` 不合法（空格、中文、超长）同样 422。

### 4.1.1 `pet_id` 入参统一规范（v1.33）

适用于 6.1 / 6.1.1 / 6.3 / 6.6 / 6.7 / 6.8 / 6.9 里所有 `pet_id` 入参（`ChatRequest` body、`GET`/`DELETE` query、`POST /agent/documents` 的 multipart form）；表中「≤32」只限制原始字符串长度。唯一实现在 `backend-agent/app/api/params.py` 的 `normalize_pet_id`：

1. 省略、null、空串、纯空白、`0`（含 `"000"` 等前导零写法）→ 视为**未指定宠物**（通用范围 `null`）。
2. 其余必须匹配 ASCII 十进制 `[0-9]+`，且数值在 `1..9223372036854775807`（MySQL `BIGINT` 上限）；规范成 `str(int)`（去前导零，如 `"012"` → `"12"`）。
3. 非法值（负数、小数、非 ASCII 数字、字母、超 BIGINT、超长）→ `422`，在进入仓储前拦下（不再 500）。
4. 响应回显 `pet_id`：空/空白/`0` → `null`；前导零 → 规范十进制；库里历史的 `""`/`"0"` 读出一并归一为 `null`，历史非数字脏值原样回显、不因此 500。`GET /agent/documents` 的 `pet_id` 未指定表示不过滤（原语义不变）。

### 4.1.2 管理端 `user_id` / `q` 入参统一规范（v1.34）

适用于 6.3 / 6.8 / 6.9 里全部管理端 `user_id` query 与 6.3 管理端会话搜索的 `q`。唯一实现在 `backend-agent/app/api/params.py` 的 `normalize_user_id` / `normalize_filter_user_id`，以及两仓储的 `list_sessions` / `_session_pk`：

1. **必填 `user_id`**（`routes.py` 中 `AdminUserIdQuery` 的全部 5 处：`GET /agent/admin/profile`、`GET /agent/admin/profile/versions`、`GET /agent/admin/memory`、`DELETE /agent/admin/memory`、`GET /agent/admin/graph`；管理端 `user_id` query 共 6 处，余下一处是下条 `admin/sessions` 的可选过滤 `AdminFilterUserIdQuery`）：原始串 1–32 字符；`strip()` 后必须是 `1..9223372036854775807`（MySQL `BIGINT` 上限）的 ASCII 十进制整数，规范成 `str(int)`（去前导零，如 `"001001"` → `"1001"`）。缺失、空/纯空白、`0`、负数、小数、`+1`、非 ASCII 数字、字母、超 BIGINT → `422`，在进入仓储前拦下（不再 500，也不再被 memory 仓储静默当成无结果）。
2. **可选过滤 `user_id`**（`GET /agent/admin/sessions`）：省略或纯空白（≤32 字符）→ 不按用户过滤；只要有非空白内容就按上一条严格校验并归一，`0` / 负数 / 非数字 / 超 BIGINT → `422`（不会被静默当成「不筛用户」）。
3. **`user_id` 只作过滤条件**：管理端身份仍只来自 token（`role == "admin"`），不接受 body/header 自报身份（见 §2、6.8 约定 1）。
4. **`q` 标题搜索**（`GET /agent/admin/sessions`，v1.36 起跨仓储唯一口径）：原始串 ≤64 字符；两端仓储统一 `strip()`，空/纯空白 → 不筛；有值时按**字面子串、忽略大小写**匹配 `title`，唯一实现在 `backend-agent/app/storage/base.py` 的 `session_title_matches`：`q` 与 `title` 都先 Unicode NFC 归一，再 `casefold()` 后做子串判断。因此 `%`、`_`、`!`、`\` 都是普通字符（不再使用 MySQL `LIKE`/`ESCAPE`）；`ß`/`ẞ` 与 `ss` 等价、`ς` 与 `σ` 等价、`ﬁ` 与 `fi` 等价、`café` 的 NFC/NFD 写法等价；不做 NFKC、不去音调（`é` ≠ `e`）、不忽略零宽字符；`q` 自身也不做 NFKC。MySQL 仓储在 `is_delete=0`（及可选 `user_id`）过滤后取回候选，在 Python 侧按同一 helper 过滤，`total = len(filtered)` 后再按 `limit`/`offset` 分页，不再依赖 `title` 列排序规则；`q=%` 不再命中全部、`q=_` 不再命中任意单字、`q= 猫 ` 去空白后命中含「猫」的标题。
5. **非规范会话路径 id**：`GET /agent/sessions/{id}/messages` 与 `GET /agent/admin/sessions/{id}` 的 `{id}` 不是规范 ASCII 十进制正整数（`0`、前导零、空白、正负号、非 ASCII 数字、超 BIGINT、字母）时，两仓储一律按「会话不存在」处理：MySQL 仓储 `get_session` / `get_session_any` 返回 `None`、`list_messages` / `list_runs` 返回 `[]`（不再 `int()` 抛 `ValueError` → 500）；HTTP 两端都回 `404`（`code="not_found"`）。`POST /agent/chat` 的 `session_id` 字段共用同一判定（`canonical_session_id`，v1.35 起 memory 与 MySQL 同语义）：非规范值视为「未带会话」，两端都新建由 `new_id()` 生成的规范数字 id 会话（不再沿用客户端原始字符串，也不 500）；规范但尚不存在的 id 两端按该 id 新建会话。客户端只应回传服务端下发的规范 `session_id`。（`DELETE /agent/memory/me/episodes/{id}` 的非规范 `episode_id` 同样 `404`，v1.37 起按 4.1.3 的规范正 BIGINT 判定，含前导零/正号/空白/全角数字，不再仅限「非数字」。）

### 4.1.3 主键与长期事实键统一规范（v1.37）

1. **规范正 BIGINT 主键**：`backend-agent/app/storage/base.py` 的 `canonical_primary_id` 只接受 1–19 位 ASCII 十进制、无前导零、数值 `1..9223372036854775807`（`str(int(raw)) == raw`）；`canonical_session_id` 是它的薄委托。`GET /agent/runs/{run_id}/events`（含 `follow=1`、`after`、`Last-Event-ID`）与 `DELETE /agent/memory/me/episodes/{episode_id}` 的路径 id 必须规范：`0`、前导零（`0123`）、首尾空白、`+123`、`-1`、全角/阿拉伯-印度数字、上标数字、小数、科学计数、字母、超长或超 BIGINT 一律按「不存在」→ `404 not_found`，在路由入口（`replay_run` / `delete_memory_episode`）先拦下、不下传仓储；memory 与 MySQL 都不返回 200 空流、不 500、不误删。
2. **长期事实键**：`canonical_fact_key` 只接受 `^[a-z][a-z0-9_.-]{0,63}$`（1–64 位小写 ASCII 标识符，允许数字/下划线/连字符/点号，首字符必须小写字母；故意不允许大写、重音、空白、全角、斜杠等）。写路径 `upsert_memory_fact` 经 `require_fact_key`，不合规直接抛 `ValueError("非法事实键 …")`，不静默小写化或改名；读/删/列路径经 `canonical_fact_key`，非规范键一律视作不存在（`get` → `None`、`delete` → `False`、HTTP 删除 `404 not_found`）。
3. **精确匹配与排序**：MySQL 事实查询/删除用 `CAST(fact_key AS BINARY) = CAST(%s AS BINARY)`，避开 `utf8mb4_unicode_ci` 的大小写/重音/PAD SPACE 折叠；`Allergy`、`ALLERGY`、`allergy `、`ällergy` 不会再命中或删掉 `allergy`。列表排序统一到 `sort_memory_facts`：`confidence DESC` → `update_time DESC`（空值最后）→ `key` Unicode 码点序 ASC → `pet_id` ASC，memory 与 MySQL 同序（不再依赖 SQL 排序规则），`limit` 在排序后截断。`DELETE /agent/memory/me?key=` 与 `DELETE /agent/admin/memory` 共用同一规范键判定；非规范键均 `404` 且不影响任何规范行（`/agent/admin/memory` 仍先校验管理员与 `user_id`）。
4. **兼容历史遗留**：库中已存在的非规范键行（如手工 SQL 写入的 `Allergy`）读/删/列表均不可见；规范键写入命中 MySQL 大小写不敏感唯一键时会自愈为规范 `fact_key`（`ON DUPLICATE KEY UPDATE fact_key=new.fact_key`），memory 端按精确键独立存放不冲突；不做数据迁移。

### 4.1.4 身份 `user_id` 统一规范（v1.38）

适用于 `auth_mode=header` 的 `X-User-Id` 与 `auth_mode=backend` 的 `/api/v1/auth/current` 响应 `id`，唯一实现在 `backend-agent/app/api/deps.py` 的 `_canonical_user_id`（字符串复用 `canonical_primary_id`，JSON 整数另行校验）：

1. **只认规范正 BIGINT 字符串**：`user_id` 必须是 1–19 位 ASCII 十进制、无前导零/正负号/首尾空白/全角或阿拉伯-印度数字/下划线/小数点/科学计数，数值 `1..9223372036854775807`。不采用 strip、去前导零、全角转半角等宽松归一——`01001`、`+1001`、` 1001` 与 `1001` 不是同一个身份别名。
2. **`header` 模式**：`X-User-Id` 缺失或空串 → 401「header 认证模式需要 X-User-Id 请求头」；非规范值 → 401「X-User-Id 必须是规范的正整数用户 id」。合法值角色仍只取 `x-user-role`（仅该 dev/test 模式生效）；`x-user-role: admin` 搭配非法 `X-User-Id` 仍是 401，不能进管理端。
3. **`backend` 模式**：`/auth/current` 响应必须是 JSON 对象且 `id` 为规范字符串或 JSON 正整数（非 `bool`、`>0`、`bit_length() <= 63`）；`id` 为 `01001` / `+1001` / ` 1001` / `0` / 负数 / `true` / `1.0` / 数组 / 对象 / 缺失 / 超 BIGINT，或响应为 `null` / 数组等非对象 → 401「无法从登录态解析用户身份」。JSON 整数 `1001` 与字符串 `"1001"` 归一为同一 `"1001"`。非法结果不写身份缓存；成功后按 token 哈希缓存（TTL 不变）。
4. **隔离与下游**：非法身份的请求在 `IdentityResolver.resolve` 即抛 `Unauthorized`，不进入路由、仓储、限流、审计或灰度分桶；规范身份 `1001` 的事件/记忆/会话与所有别名变体隔离（变体请求 401，不读不写）。

### 4.2 响应

`200 text/event-stream`，头：`Cache-Control: no-cache`、`Connection: keep-alive`、`X-Accel-Buffering: no`，
以及配额头（`rate_limit_enabled=true` 时）：`X-RateLimit-Limit`（窗口上限）、`X-RateLimit-Remaining`（本窗口剩余）。

超配额时**不建立 SSE**，直接 `429`：

```json
{ "code": "rate_limited", "message": "请求太频繁，请稍后再试", "retryable": true,
  "detail": { "retry_after_s": 37, "scope": "chat", "limit": 20 } }
```

响应头必须带 `Retry-After`（秒，≥1）。

上游连续失败触发熔断时同样**不建立 SSE**，直接 `503`：

```json
{ "code": "circuit_open", "message": "模型服务暂时不可用，请稍后再试", "retryable": true,
  "detail": { "retry_after_s": 30, "breaker": "llm" } }
```

#### 幂等（`client_message_id`）

| 场景 | 行为 |
| --- | --- |
| 首次请求带 `client_message_id` | 正常执行；`done` 事件里**没有** `replayed` 字段 |
| 同用户、同 key 再次请求 | 不取会话、不新建会话、不新建消息、不调模型、不计费；回放已有 run 的事件流，`done.replayed=true`，`run_id` 与首次相同，`done.session_id` 为原 run 的会话。重试**无论是否带 `session_id`、带的会话是否属于本人/存在/规范**都先按 key 回放（v1.35） |
| 并发两个同 key 请求 | 库层唯一键 `(user_id, idempotency_key)` 兜底：先到者把 run、首条 user message 与 `message_count` 在同一事务落库；败者事务整体回滚（不写消息、不递增计数），回收本次新建的 0 消息空会话后回放赢家，双方 `done.run_id` 相同、败者 `replayed=true`（v1.35；memory 在单事件循环内等价原子） |
| 事件日志已过期（TTL/进程重启） | 按库内终态重建最小事件流（`replay_mode="from_db"`，**不报错**；v1.31）：`succeeded` 重建 `route` + `done`（`replayed=true`；版本字段只在能确认消息属于本 run 时回填，否则为 `null`；`answer` 也只在 assistant 属于本 run 时取，否则为空串 `""`，不借用同会话后一轮的回答）；`failed` / `cancelled` 重建 `route` + `error`（`code = agent_run.error_code`，旧行缺失回退 `internal_error`；`message` 取库内 `error`，未预期异常固定「服务内部错误」；`retryable` 按 4.3.1 表，取消类一律 `true`），**不再以 `done` 冒充成功**。日志还有部分事件时先原样回放，再补一条 `seq = 最后已回放 id + 1` 的合成终止事件（不写事件日志）；库仍 `running` 时先回放已有事件再 `follow` 到终态 |

去重维度是**用户**不是会话：首次请求可能失败在「会话还没建出来」之前，此时客户端只有 key、没有 `session_id`；这种重试必须先按 key 回放、**不得先新建会话**（v1.30）。v1.35 起该规则同样覆盖显式带 `session_id` 的重试：查 key 先于取会话，命中只回放**当前用户自己的**旧 run（不会回放他人 run，也不做归属校验）；只有未命中才进入取会话流程，显式他人规范会话仍 `403`。
首次请求的「占幂等键 + 写首条 user message + 会话 `message_count` 递增 + 建 run」原子落库（v1.35）：唯一键冲突的败者不留下多余消息或计数；首条消息/run 写入前失败时，回收仅本次新建的 0 消息空会话（仅本人、`message_count==0`，不误删已有对话）。
不同用户用同一个 key 互不影响。
`agent_run.error_code`（`v2.25`）记录已结束 run 的错误码，供事件日志丢失后的回放保真；取消类（客户端断开导致进程退出 / 巡检超时）也写码（巡检 `run_timeout`，其它取消 `internal_error`）。

每条事件：

```
id: 3
event: delta
data: {"text":"9月1日打过疫苗，"}

```

`id` 是该 run 内**从 1 单调递增**的序号，跨事件类型共用一个序列。

### 4.3 事件类型

| event | 载荷 | 出现次数 | 语义 |
| --- | --- | --- | --- |
| `route` | `{session_id, run_id, route, intent, reason}` | 恰好 1 次，且第一 | `route∈{L1,L2,L3}`；`reason` 形如 `greeting` / `keyword:vaccine` / `default` |
| `tool` | `{name, status, latency_ms}` | 0..N | 每个执行的工具一条；`status∈{ok,error}` |
| `delta` | `{text}` | 0..N | 增量文本，可能为空串以外的任意片段 |
| `done` | `{run_id, session_id, message_id, route, intent, answer, citations[], steps[], usage{prompt_tokens,completion_tokens}, prompt_version, prompt_canary, latency_ms}` | 恰好 1 次，终止 | `answer` 是完整答案（前端以它为准）；`prompt_version`/`prompt_canary` 是本次 run 实际使用的版本与命中标记 |
| `error` | `{code, message, retryable, detail?}` | 0 或 1 次，终止 | 出现即 run 失败 |

`citations[]` 元素：`{kind, id, label, locator}`。

- `kind` 目前为 `pet` / `health` / `log` / `post` / `doc`；
- **`locator` 是 App 内路由**（`/` 开头，见 v1.14）：`/pet-detail/{id}`、`/log/{id}`、`/post/{id}`、
  `/weekly-health-detail?petId=…&date=…`；`doc` 的 `locator` 是文档内的定位串，不是 App 路由。
- 前端只按「能否跳转」判断，不再按 `kind` 硬编码；没有路由形态 `locator` 的历史数据由前端按 `kind` 兜底。
`steps[]` 元素：`{seq, kind, name, status, latency_ms, error}`。

`prompt_version` / `prompt_canary`（v1.24）：本次 run 实际注入 system 的提示词版本与是否命中金丝雀。
事件日志回放原样保留这两个字段，不重新分桶；`replay_mode="from_db"` 时只从能确认属于本 run 的 assistant `meta` 回填，
无法确认（例如同会话之后又跑了别的 run）时两者为 `null`，`message_id` 也为 `null`，不猜测、不借用后一轮的版本。
**`answer` 同归属（v1.30 / S1.69）**：只在能确认属于本 run 的 assistant 存在时取它的正文，否则为空串 `""`，不借用同会话后一轮的回答。

#### 4.3.1 错误码与客户端展示（v1.17 / S1.36）

`error.code` 是稳定契约：客户端**按 code 映射文案**，不得解析 `message` 做分支。

| code | 常见来源 | App 文案 key | 可重试 |
| --- | --- | --- | --- |
| `invalid_request` / `invalid_arguments` | 请求体、工具参数不合法 | `agentError.invalidRequest` / `agentError.invalidArguments` | 否 |
| `unauthorized` / `forbidden` / `not_found` | 鉴权、越权、资源不存在 | `agentError.unauthorized` / `agentError.forbidden` / `agentError.notFound` | 否 |
| `tool_not_allowed` / `tool_failed` | 工具白名单、工具执行失败 | `agentError.toolNotAllowed` / `agentError.toolFailed` | `tool_failed` 是 |
| `backend_error` / `model_error` / `model_not_configured` | 后端、模型、模型未配置 | `agentError.backendError` / `agentError.modelError` / `agentError.modelNotConfigured` | 前两者是 |
| `run_timeout` / `budget_exceeded` | 运行超时、预算/配额耗尽 | `agentError.runTimeout` / `agentError.budgetExceeded` | `run_timeout` 是 |
| `internal_error` | 未预期异常兜底（实时 `retryable=false`）；取消类 run 的回放（`retryable=true`，服务端中断） | App 无专用 key → 按未知 code 展示服务端 `message`（实时固定「服务内部错误」；取消类为库内取消原因） | 否（未预期异常）/ 是（取消类回放） |
| `rate_limited` | 限流；`detail={retry_after_s,scope,limit}` | 有秒数用 `agentError.rateLimitedWithRetry`，否则 `agentError.rateLimited` | 是 |
| `circuit_open` | 熔断；`detail={retry_after_s,breaker}` | 有秒数用 `agentError.circuitOpenWithRetry`，否则 `agentError.circuitOpen` | 是 |

- HTTP `401`/`403`/`404`/`408`/`429`/`5xx` 走同一套映射（客户端以 `http_<status>` 伪 code 复用）。
- `detail.retry_after_s` 是秒数（可能为小数），展示前**向上取整**；缺失、非数字或 `<= 0` 时退回「稍后再试」。
- 客户端不认识的 code 展示服务端 `message`；`message` 为空时展示 `agentError.unknown`，避免空白错误条。
- `message` 仍是中文兜底、不承诺多语言；三语文案由 App 的 `agentError.*` 命名空间维护，新增 code 必须同时补三种语言。
- （v1.33）`auth_mode=backend` 下身份解析对 Java `/api/v1/auth/current` 的下游故障不再吞成 `400 invalid_request`：下游 5xx / 超时 / 不可达 → `502 backend_error`（`retryable=true`）；熔断 → `503 circuit_open`（带 `Retry-After`）；401/403 仍 → `401 unauthorized`；admin 角色不足仍 `403 forbidden`；失败不写身份缓存。
- （v1.33）未预期异常（非 `AgentError`）由 `RequestContextMiddleware` 兜底为 JSON `500`：`{"code":"internal_error","message":"服务内部错误","retryable":false}`，回写 `x-request-id`，不泄露异常文案/堆栈；流式响应开始后发生的异常不在兜底范围（见 3.2）。

### 4.4 事件顺序保证

1. `route` 一定先于任何 `delta`；
2. `tool` 一定落在它所属轮次之后、`done` 之前；
3. 终止事件只有一个（`done` 或 `error`）；
4. **客户端断开不取消运行**（v1.13 起，S1.23）：连接的关闭只结束"这一次观读"，run 由进程内的 supervisor 继续跑完并写好 `done`，事件仍按 `id` 落进日志；只有进程退出才会把它收成 `cancelled`。客户端据此可以用 `?after=N` 接回同一轮，而不必重发消息。
5. **回放的终止事件必须与库内终态一致**（v1.31）：只有 `succeeded` 才出现 `done`，`failed` / `cancelled` 只出现 `error`；日志缺终止事件时补发的合成事件 `id = 最后已回放 id + 1`，不写事件日志、不产生新事实。`follow=1` 遇到「库已终态但日志无新事件」同样按此规则收口，不得静默返回。

## 5. `GET /agent/runs/{run_id}/events`

断线续传，只回放**事件缓冲**（默认 `capacity=512`、`ttl=900s`；Redis 后端同理，见 ADR-0003）里的事件。

| 参数 | 位置 | 说明 |
| --- | --- | --- |
| `after` | query | 返回 `id > after` 的事件 |
| `Last-Event-ID` | header | `after` 缺省时使用（v1.36 起）：仅 1–19 位 ASCII 十进制数字（允许前导零，如 `03` → 3）且转 `int` 后 ≤ BIGINT 上限才作为游标；`²`/`¹`、阿拉伯-印度数字、全角数字、空白、正负号、小数、字母、超长或越界一律按 0 处理（不再 500、也不再误读非 ASCII 数字）。`after` 存在时（包括 `after=0`）永远优先于 header；非规范 header 等价于未带 header |
| `follow` | query | `1` = 挂到本轮终止（v1.13）；缺省/`0` = 只读一次的快照，行为与 v1.12 一致 |

- 运行不存在 **或不属于当前用户** → `404 not_found`（不区分两者，避免探测）；
- （v1.37）路径 `{run_id}` 仅接受规范正 BIGINT（见 4.1.3）：非规范值（`0`、前导零、首尾空白、正负号、全角/阿拉伯-印度/上标数字、小数、字母、超长或超 BIGINT）两仓储一律 `404 not_found`，在路由入口先拦下、不下传仓储，不返回 200 空流也不 500；`follow=1` 同样先校验。
- 三种续传方式必须等价：全量 / `?after=N` / `Last-Event-ID: N`；
- `follow=1` 的结束条件只有三个：读到 `done`/`error`、库里 run 已非 `running` 且日志无新事件（v1.31 起此时按库内终态补发一条 `error` 或 `done`，`id = 当前游标 + 1`，不写日志，并在 `done` 上带 `replayed=true`）、超过 `run_follow_timeout_s`（默认 90s，客户端应重连）。轮询间隔 `run_follow_poll_s`（默认 0.05s）。

## 6. `GET /agent/sessions/{session_id}/messages`

| 参数 | 默认 | 约束 |
| --- | --- | --- |
| `limit` | 50 | 1–200，取最新 N 条后按时间正序返回 |

200：

```json
{ "session_id": "1794024057356000000", "messages": [
  { "id": "1794024057356000001", "role": "user", "content": "上次打疫苗是什么时候？", "run_id": null, "citations": [], "create_time": "2026-11-07 12:00:00" },
  { "id": "1794024057356000009", "role": "assistant", "content": "9月1日打过疫苗……", "run_id": "1794024057356000002", "citations": [{"kind":"log","id":"7001","label":"疫苗记录","locator":"2026-09-01 10:20:00"}], "create_time": "2026-11-07 12:00:01" }
] }
```

只返回 `user` / `assistant`（不含 system、tool）；他人会话 → `404`。

## 6.1 `GET /agent/memory/me`

我这个账号（可限定某只宠物）的长期事实记忆。用于"它到底记住了什么"、抽取质量核对与排障。

| 参数 | 默认 | 约束 |
| --- | --- | --- |
| `pet_id` | 空 | 见 4.1.1（≤32 字符；空/空白/`0` = 通用范围）；为空表示不带宠物维度的事实 |
| `limit` | 20 | 1–50，按 `confidence DESC, update_time DESC, key 码点序 ASC, pet_id ASC`（v1.37 两仓储统一） |

200：

```json
{ "pet_id": null, "facts": [
  { "id": "1794025553768000002", "key": "allergy", "label": "过敏", "value": "牛奶",
    "confidence": 0.95, "update_time": "2026-11-07 12:25:53" }
] }
```

> **一致性**：`PET_AGENT_TASK_BACKEND=memory|redis` 时，记忆写入走旁路任务队列，本接口是**最终一致**（通常亚秒级，崩溃重试时更久）。`off` 时写入在响应前完成。客户端不要"写完立刻断言可见"，验收脚本要轮询（见 `scripts/p1_smoke.py` 的 `wait_for_facts`）。

### 6.1.1 情景往事（v1.17 / BACKLOG C1）

用户说过的「已经发生的事」单独存成情景，用于回答「上次洗澡是什么时候」这类问题。与 6.1 的事实记忆互补：事实是「它是什么样」，情景是「发生过什么」。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/agent/memory/me/episodes?pet_id=&limit=` | 本人（可限定宠物）的往事，按 `occurred_at DESC, create_time DESC`；`limit` 1–50，默认 20 |
| DELETE | `/agent/memory/me/episodes/{episode_id}?pet_id=` | 删除本人一条往事；不存在/不属于本人/`episode_id` 非规范正 BIGINT（非数字、前导零、正号、空白、全角数字等，见 4.1.3）→ `404 not_found`（不得 500、不得误删） |

200（列表）：

```json
{ "pet_id": null, "episodes": [
  { "id": "1794025553768000003", "kind": "bath", "label": "洗澡",
    "summary": "上周给豆豆洗澡了", "occurred_at": "2026-11-12 00:00:00",
    "source_message_id": "1794025553768000001", "source_index": 0, "session_id": "1794025553768000000",
    "create_time": "2026-11-19 22:05:00" }
] }
```

约定：

1. **一条用户消息可产出多个情景（v1.28 / v1.29）**：按标点/并列连词切片逐片段识别，单条消息最多 5 条（`MAX_EPISODES_PER_MESSAGE`，按总候选计数、重复 kind 占名额）。`source_message_id` 是写入它的那条用户消息；`source_index` 是同消息内**同 kind** 的出现序号（从 0 起，不同 kind 各自从 0 起），同一条消息里同 kind 的多次发生各记一行（如「昨天吐了，今天又吐了」→ 两条 `vomit`，`source_index` 0/1，时间各自按片段锚点）。幂等键为 `(user_id, source_message_id, kind, source_index)`（v2.24；v2.23 曾升至三元键；迁移前旧行 `source_index=0`）：队列重复投递不会重复写；同消息不同 kind、同 kind 不同 index 各一行；无 `source_message_id` 的手工情景不参与去重。同 kind 多条都参与召回候选，排序仍按 `occurred_at DESC`。**v1.30 边界**：无标点连词切分时前段末尾的时间词归后一段（「昨天吐了今天又吐了」→ 11-18 / 11-19）；`N 天前` 支持多位数字（`100天前`）；周/月词含 `上上上周`、`上上上个月`、`这周`、`本周`。
2. **只记已发生的事**：整句问句不记；否定只跳过所在片段（「今天没洗澡，只剪了指甲」只记剪指甲）；习惯句不记；没有时间词时必须有「了/过/刚/已经」等完成标记。相对时间（上周/上个月/N 天前）按自然日近似，`occurred_at` 只精确到日；后一片段没有自己的时间词时继承前面最近一次识别到的时间（「昨天体检了，顺便打了疫苗」→ 都是昨天）。**v1.38 越界钳位**：相对时间（固定词、`N 天前` / `N 周前` / `N 个月前`、中文数字）换算结果早于 MySQL `DATETIME` 下界 `1000-01-01 00:00:00` 时统一钳到 `1000-01-01 00:00:00`（`MIN_OCCURRED_DATE`），`time_word` 保留用户原词、`summary` 保留原话；有效位数 >9 的纯数字串不调用 `int()`（按上限哨兵 `10**9` 处理），不再抛 `OverflowError` / `ValueError` 或产出年份 <1000 的日期；未越界的相对时间语义不变。**v1.30 问句判定**：先抹除 `没什么` / `没怎么` / `哪里都` 等非疑问搭配，再看是否含疑问词、疑问结构（`是不是`、`有没有`、`能不能`、`要不要`、`会不会`、`可不可以`、`该不该`、`行不行`、`用不用`）或句尾 `几次` / `几天`；「吐了几次了」是陈述。
3. **召回是确定性规则**：事件类型命中 + 中文字符重叠 + 90 天新鲜度，阈值 0.50（类型必须命中），最多注入 3 条；没有向量库，语义改写召回不了。
4. **注入位置是 system prompt**：在事实块之后追加「与这次问题相关的往事」，每行带日期、类型、原话与来源消息 id；召回失败降级为不注入。
5. **导出升 v2 且全量（v1.32）**：`GET /agent/memory/me/export` 返回 `{version:2, ..., facts:[...], episodes:[...]}`；v1 消费方可忽略新字段；返回该范围**全部**事实与情景，不套用列表接口的 1–200 条上限（仓储 `limit=None` 不截断），见 6.7。

### 6.1.2 全范围记忆事实（v1.28 / BACKLOG B7）

`GET /agent/memory/me/facts?limit=`：一次返回当前用户**全部范围**（通用 + 所有宠物）的长期事实，供「我的记忆」页聚合展示使用（导出走 `/agent/memory/me/export`，全量不分页），消除按宠物逐范围请求的 N+1（S1.67）。

| 参数 | 默认 | 约束 |
| --- | --- | --- |
| `limit` | 50 | 1–200；**每个范围**最多保留 `limit` 条 |

200：

```json
{ "facts": [
  { "id": "1794025553768000002", "key": "allergy", "label": "过敏", "value": "鸡肉", "confidence": 0.95, "update_time": "2026-12-22 22:39:00", "pet_id": "5002" },
  { "id": "1794025553768000003", "key": "allergy", "label": "过敏", "value": "百合花", "confidence": 0.95, "update_time": "2026-12-22 22:37:00", "pet_id": null }
] }
```

- 只查 `_identity(request).user_id` 的行；`pet_id` 为 `null` 表示通用事实。**不做跨范围去重**（不同范围同名 key 是两件不同事实）。
- 返回顺序沿用 `confidence DESC, update_time DESC, key 码点序 ASC, pet_id ASC`（v1.37 起由 `sort_memory_facts` 统一，memory 与 MySQL 同序），每范围截断到 `limit` 条；客户端可按同一规则重排后再合并。
- 一致性语义同 6.1；不改 6.1 单范围接口的默认值/上限（仍 20 / 1–50）。

## 6.2 `GET /agent/usage/me`

| 参数 | 默认 | 约束 |
| --- | --- | --- |
| `days` | 7 | 1–90，按 `agent_run.create_time` 过滤 |

200：`{days, runs, prompt_tokens, completion_tokens, total_tokens, avg_latency_ms}`，只统计 `status='succeeded'` 的 run。

- （v1.33）`since` 窗口在 memory 与 MySQL 两种仓储下同口径：只统计 `agent_run.create_time >= 当前时间 − days`；此前 memory 仓储忽略 `days` 统计全时段，已修复。

## 6.3 管理端只读接口（S1.7）

前缀 `/agent/admin/`，**全部要求 token 解析出的 `role == "admin"`**；非管理员 `403 forbidden`（`{"code":"forbidden","message":"需要管理员权限"}`），无 token `401`。角色只来自 `GET /api/v1/auth/current` 的 `role` 字段——**请求头里的 `x-user-role` 在 backend 模式下被忽略**（header 模式仅 dev 可用，见 `config.auth_mode`）。

| 接口 | 参数 | 200 返回 |
| --- | --- | --- |
| `GET /agent/admin/sessions` | `page`(1) / `page_size`(10, ≤50) / `user_id?`（可选过滤，规则见 4.1.2）/ `q?`（标题字面子串、忽略大小写，规则见 4.1.2） | `{total, page, page_size, items:[{id,user_id,pet_id,channel,title,message_count,create_time}]}`，按最后活跃时间倒序 |
| `GET /agent/admin/sessions/{id}` | — | `{session, messages:[{id,role,content,run_id,citations,create_time,meta}], runs:[{id,route,intent,status,prompt_tokens,completion_tokens,total_tokens,latency_ms,error,error_code,steps:[{seq,kind,name,status,latency_ms,error}]}]}`；`meta` 是 assistant 落库的内部调试信息（`route`/`intent`/`reason`/`model`/`prompt_version`/`prompt_canary`/`memory_facts`/`memory_episodes`，缺省或历史消息为 `{}`）；`messages` 取最近 200 条（旧→新，超出部分不返回）；未知会话 `404`（非规范/非数字路径 id 同样 `404`，见 4.1.2） |
| `GET /agent/admin/memory` | `user_id`（必填）/ `pet_id?` / `limit`(20, 1–50) | `{pet_id, facts:[{id,key,label,value,confidence,update_time}]}`，最多 `limit` 条 |
| `GET /agent/admin/usage` | `days`(7, 1–90) | `{days, runs, users, prompt_tokens, completion_tokens, total_tokens, avg_latency_ms, by_day:[{day,runs,tokens}], by_model:[{model,runs,prompt_tokens,completion_tokens,total_tokens,cost_usd}]}` |

（v1.34）`runs[].error_code` 是失败 / 取消终态的机器可读错误码，取库内 `agent_run.error_code`：失败 run 为错误码（如 `model_error`、`tool_failed`、`run_timeout`、`internal_error`），取消 run 目前记为 `internal_error`（被巡检判超时的 run 为 `run_timeout`）；`succeeded`、历史无码行或未记录错误码时为 `null`（键始终存在，不回退成 `internal_error`）。`runs[].error` 文案与 `steps[].error` 保持不变；App 的消息/回放接口不返回 `error_code`。管理端前端在 `error_code` 非空时于运行轨迹标题行展示危险色 `el-tag`（`data-testid="admin-run-error-code"`，文案含错误码），展开区原有 `error` 文案与步骤错误保留。

`by_model` 只统计 `succeeded` 的 run，模型取 `agent_run.model`，空值归为 `unknown`；同一 `days` 口径下各行 runs/token 之和等于顶层总量。`cost_usd` 是按 `PET_AGENT_MODEL_PRICES`（JSON，USD / 1M tokens，如 `{"deepseek-chat":{"input_per_mtok":0.27,"output_per_mtok":1.10}}`）估算的展示值，四舍五入到 6 位小数；未配置该模型单价时为 `null`，不是 0。价格是部署配置快照，历史成本会随配置重算。

审计：每次读取**他人**会话或记忆都写一条 `admin.access` 日志，字段 `admin_id`、`target_user`、`session_id`（记忆为 `scope=memory`），**不记录消息正文与记忆值**。

## 6.4 管理端队列运维接口（S1.9）

旁路任务队列的现场与死信重放。同样要求 `role == "admin"`。

| 接口 | 参数 | 返回 |
| --- | --- | --- |
| `GET /agent/admin/tasks` | — | `{enabled, backend, processed, failed, topics:[{topic, depth, dead_letters}]}`；`TASK_BACKEND=off` 时 `enabled=false`、计数为 0（不是故障） |
| `POST /agent/admin/tasks/dead-letters/replay` | body `{topic, limit}`（`limit` 1–100，默认 10） | `{topic, replayed}`；未知 topic `400`，队列未启用 `404` |

约定：

- 重放把死信搬回待消费队列，**`attempt` 重置为 1**（否则消费失败一次就又进死信）；
- 重放本身写 `admin.access`，`scope=tasks.replay:<topic>`；
- 死信列表只留最近 `TASK_MAX_ATTEMPTS` 轮之后的条目，不做无限堆积（超过 `limit` 的留在死信里，可多次重放）。

## 6.5 我的会话列表（S1.10 / BACKLOG A2）

App 的历史入口。只返回 **token 解析出的本人**会话，不接受 `user_id` 参数（传了也没用）。

| 接口 | 参数 | 返回 |
| --- | --- | --- |
| `GET /agent/sessions` | `page`（≥1，默认 1）、`page_size`（1–50，默认 20） | `{total, page, page_size, items:[{id, pet_id, channel, title, message_count, create_time}]}` |

约定：

- 排序按会话**最后一条消息**时间倒序；同一秒内建立的两个会话按 id 倒序（雪花号），与 MySQL 的 `ORDER BY last_message_time DESC, id DESC` 同语义；
- 摘要里**不含 `user_id`**：本来就是自己的数据，前端不需要，也避免把别人 id 带出去；
- `total` 是全量条数，不是当前页条数（前端分页要用它）；
- 没有 token → `401`；分页参数越界 → `422`。

## 6.6 文档问答（S1.15 / BACKLOG A3）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/agent/documents/capabilities` | 能力矩阵：`text/pdf/image/video` 各自 `supported` + `suffixes` + `reason`，另有 `embedder` 与 `max_bytes` |
| POST | `/agent/documents` | `multipart/form-data`：`file`（必填）、`pet_id`（可选，见 4.1.1）；`202` 返回文档记录（`status=0` 排队） |
| GET | `/agent/documents` | 本人文档列表（`limit` 1–100，默认 50；可选 `pet_id` 过滤，见 4.1.1，未指定=全部），按创建时间倒序 |
| GET | `/agent/documents/{id}` | 单条详情；他人的 id 返回 `404 not_found`；非规范 id（v1.36，见约定 5）同样返回 `404 not_found` |
| DELETE | `/agent/documents/{id}` | 软删除文档并物理删除其切片；返回 `{"deleted": true}`；非规范 id 返回 `404 not_found`，不会误删规范 id 对应的文档 |

约定：

1. **状态语义**：`0` 排队 / `1` 解析中 / `2` 就绪 / `3` 失败 / `4` 不支持；`3`、`4` 必带人类可读的 `error`（例如"本机未安装 OCR（tesseract）"）。
2. **异步解析**：`TASK_BACKEND != off` 时上传只入队（`agent.doc.ingest`），由 worker 解析；`off` 时同步解析后返回——两种模式的对外语义一致，客户端都以 `status == 2` 为可检索标志。
3. **检索入口只有工具**：`search_docs(query, top_k)` 由模型在对话中调用，命中结果以 `citation.kind == "doc"` 回传（`locator` 为 `offset=N` / `page=N` / `t=12s`）；不提供公开的"检索"HTTP 接口，避免绕过工具网关。
4. **能力探测失败要给原因**：缺 `tesseract`/`ffmpeg` 时图片/视频标记不支持，前端据此禁用入口并显示原因，而不是上传后才报错。
5. **（v1.36）文档路径 id 规范化**：`GET/DELETE /agent/documents/{id}` 的 `{id}` 仅接受规范 ASCII 正整数（`[1-9][0-9]*`、1–19 位且 ≤ BIGINT 上限、`str(int(id)) == id`，即无前导零）；归一化唯一实现在 `backend-agent/app/rag/service.py` 的 `normalize_document_id`，在 `DocumentService.get/delete` 入口先于仓储执行。非规范值（`0`、`00123`、`abc`、全角/上标/阿拉伯-印度数字、`+123`、`-1`、首尾空白、小数、科学计数、超长或超 BIGINT）两仓储一律按「查无此文档」处理：GET `404 not_found`、DELETE `404 not_found`，且**不会下传仓储**（MySQL 不再 `int()` 抛 500，`00123` 不再命中 `123` 号文档；memory 与 MySQL 同语义）。历史非数字 id 文档仍可在列表中展示，但按 id 读取/删除统一 404。空路径 `/agent/documents/` 由路由既有行为处理（307 重定向到列表，不 500）。

## 6.7 记忆自主与运行指标（S1.16 / BACKLOG B3·B5·B7）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| DELETE | `/agent/memory/me?key=&pet_id=` | 删除本人一条事实（物理删除）；`key` 须符合 4.1.3 规范事实键且逐字节精确匹配，非规范键或不存在返回 `404 not_found`（不误删、不 500） |
| GET | `/agent/memory/me/export?pet_id=` | 导出本人全部事实与往事（**全量，不套用 200 条上限**）：`{version:2, exported_at, pet_id, facts:[...], episodes:[...]}` |
| GET | `/metrics` | Prometheus 文本（`text/plain; version=0.0.4`），**不加鉴权**，不含任何用户内容 |

约定：

1. **只作用于本人**：`user_id` 只从 token 解析，不接受参数；他人数据既不出现也删不动。
2. **删除是物理删除**：用户行使删除权，不留影子行；需要留底请先调导出接口。
3. **指标标签只放低基数字段**：`method` / 路由模板 `path` / `status` / `route` / `tool` / `direction`；绝不放 `session_id`、`user_id`、消息正文。
4. **在途消息可见性超时**：消费者取走消息后登记 `claimed`（score = 取用时刻），超过 `TASK_VISIBLE_TIMEOUT_S` 未 ack 的消息由巡检搬回主队列且 `attempt + 1`；这是 at-least-once 语义，消费端必须幂等。
5. **（v1.33）** 本节与 6.8 / 6.9 的 `pet_id` 入参同样遵循 4.1.1（空/空白/`0` 视为未指定，非法 422，回显 null 或规范十进制）。
6. **（v1.37）事实键边界（4.1.3）**：`DELETE /agent/memory/me?key=` 的 `key` 只认规范事实键；非规范键（大写、重音、首尾空格、全角、以数字/符号开头等）与不存在同样 `404 not_found`，memory 与 MySQL 都不会命中、不会误删规范行；规范键按大小写敏感、逐字节精确匹配（MySQL `CAST(... AS BINARY)`）；`GET /agent/memory/me` / `/me/facts` / `/me/export` 的事实排序统一为 `confidence DESC, update_time DESC, key 码点序 ASC, pet_id ASC`（`sort_memory_facts`，`limit` 在排序后截断）。

## 6.8 管理端运维与图谱（S1.17 / BACKLOG B6）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/agent/admin/tasks` | 队列现场：`{enabled, backend, processed, failed, topics:[{topic, depth, dead_letters}]}` |
| POST | `/agent/admin/tasks/dead-letters/replay` | 死信放回：body `{topic: 1–64 字符, limit: 1–100 默认 10}` → `{topic, replayed}`；`attempt` 重置为 1；队列未启用 `404 not_found`、未知 topic `400 invalid_request`；重放写 `admin.access`（`scope="tasks.replay:<topic>"`） |
| DELETE | `/agent/admin/memory?user_id=&key=&pet_id=` | 管理员物理删除某用户的某条事实：`{deleted, key}`；`key` 遵循 4.1.3 规范事实键（非规范或不存在 `404`，不误删），成功写 `admin.access` |
| GET | `/agent/admin/graph?user_id=&pet_id=&sessions=&runs_per_session=` | 三层视图：宠物节点 + 记忆事实节点 + 最近运行节点及边 |

约定：

1. **全部需要 `role == "admin"`**：`/agent/admin/**` 统一走 `_admin_identity`；backend 模式下 `role` 只来自 Java `/auth/current`，请求头一律忽略。
2. **图谱只画 Agent 自己库里的数据**（`memory_fact` / `agent_run`），不反查 Java 业务库——业务真源在 Java，跨服务拼图容易把权限边界拼漏。
3. **图谱规模有上限**：`sessions` / `runs_per_session` 默认 3、取值 1–10；事实最多 50 条，会话最多 10 个、每会话最多 10 轮；超出部分不画（避免前端力导向图卡死）。
4. **管理端写操作必须审计**：删记忆记 `admin.access` 且 `scope="memory.delete"`，看图记 `scope="graph"`，只记关系不记正文。

## 6.9 宠物画像（S1.18 / BACKLOG C2）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/agent/profile/me?pet_id=` | 本人当前画像：`{id, user_id, pet_id, version, fact_count, confidence, create_time, stale, data}`，其中 `user_id` 恒为 `null`（键保留，见约定 6）；从未生成过 `404` |
| POST | `/agent/profile/me/refresh?pet_id=` | 强制重算并返回新版本（版本号单调 +1）；响应形状同 `/agent/profile/me`（`user_id` 恒为 `null`） |
| GET | `/agent/admin/profile?user_id=&pet_id=` | 管理员查看他人画像；`user_id` 按 4.1.2 归一；`ProfileOut.user_id` 为真实目标用户；不存在 `404`；读操作必留审计 |
| GET | `/agent/admin/profile/versions?user_id=&pet_id=&limit=` | 版本历史（新→旧），返回 `ProfileListOut = {total, items:[ProfileOut]}`；`limit` 默认 10、1–20；`items[].user_id` 为真实目标用户；`total` 是**截断后**条数（`len(items)`，见约定 7） |

画像 `data` 的固定结构（**字段要么有值、要么整组不出现**，不做占位）：

```
basics      { name?, age?, weightKg?, weightRaw? }
traits      { appetite? }
preferences { likes?: string[], avoids?: string[] }
riskFlags   [{ text, severity, evidence }]
careGaps    [{ text, reason? }]
evidence    [{ factId, key, label, value, confidence }]
meta        { factWatermark, builtAt }
```

约定：

1. **只由已确认事实生成**：输入是 `memory_fact` 中 `confidence >= 0.7` 的事实，同一 key 取置信度最高的一条；没有事实的字段不输出，不拿模型"编"。
2. **确定性**：同一批事实重复构建必须产出同一份 `data`（除 `meta.builtAt`）；因此 builder 是纯函数，不调模型。
3. **可追溯**：`evidence` 每条都带 `factId`，管理端可点回事实；删掉事实后重建，结论随之消失。
4. **过期标记而非静默旧值**：`stale=true` 表示「事实比画像新」，前端必须显式提示；判定用 `meta.factWatermark` 与 `memory_fact` 的最大 `update_time` 比较。
5. **因果顺序**：重算挂在记忆消费之后（同一个 consumer），不允许与记忆写入并发——否则会产出 `fact_count=0` 的空画像。
6. **`user_id` 回显边界（v1.34）**：`ProfileOut` 始终带 `user_id` 键。App 的 `GET /agent/profile/me` 与 `POST /agent/profile/me/refresh` 恒返回 `"user_id": null`（不向 App 暴露内部用户标识；`pet_id` 仍按 4.1.1 回显）；管理端 `GET /agent/admin/profile` 与 `GET /agent/admin/profile/versions` 的 `items[]` 返回真实 `user_id`（规范十进制字符串）。响应中其余字段不变。
7. **版本历史 `total` 是截断后条数（v1.34）**：`GET /agent/admin/profile/versions` 先按「新→旧」取最近 `limit` 条（默认 10，1–20），`total = len(items)`，**不是**该账号该宠物的全量历史版本数；当前没有 offset/游标参数，超过 `limit` 的更旧版本不返回。该接口无版本时 `404`（`该账号还没有画像版本`），`GET /agent/admin/profile` 无画像时 `404`（`该账号还没有画像`）。

## 6.10 任务重试、死信告警与多副本语义（S1.19 / S1.43 / S1.48 / BACKLOG B4·B2）

**重试（B4）**：`nack` 后消息先进**退避队列**（Redis `{prefix}:{topic}:retry` ZSET，score = 到期时刻），
`backoff = min(base * 2^(attempt-1), cap)`（默认 `base=5s`、`cap=600s`），巡检到期后搬回主队列并 `attempt+1`；
超过 `max_attempts` 进死信。**`depth(topic)` 只统计主队列**，不含退避与死信——看积压不要漏看这两个数。

**死信告警（S1.43）**：`dead_letter_count(topic)` 返回原始死信条数（Redis `LLEN`，含无法解析的坏 payload；管理端 `dead_letters` 字段同源）。worker 每轮巡检按 topic 比较 `task_dlq_alert_threshold`，边沿触发：

1. 首次 `count >= threshold`：打 `WARNING task dlq threshold exceeded`（字段 `topic`/`dead_letters`/`threshold`），并给 `pet_agent_dlq_alerts_total{topic}` 加 1；
2. 回落到 `count < threshold`：打 `INFO task dlq below threshold` 并复位，下一次再越线会重新告警；
3. `/metrics` 同时暴露 `pet_agent_dlq_depth{topic}` gauge（每轮巡检刷新）。

阈值默认 1（有死信就告警），设为 0 关闭；告警依赖巡检，`task_sweep_interval_s=0` 时不会产生告警。多副本各自维护边沿状态，Prometheus 侧用 `max by (topic)` 聚合即可（同值重复告警由 Alertmanager 去重/抑制）。

| 配置 | 默认 | 语义 |
| --- | --- | --- |
| `TASK_RETRY_BASE_S` | 5 | 首次退避秒数 |
| `TASK_RETRY_CAP_S` | 600 | 退避上限 |
| `TASK_DLQ_REDRIVE_INTERVAL_S` | 0 | 死信自动重投周期；**0 = 关闭** |
| `TASK_DLQ_MAX_REDRIVES` | 3 | 同一条消息最多被自动重投几次（`redrives` 字段） |
| `TASK_DLQ_REDRIVE_LIMIT` | 5 | 每轮每 topic 最多重投几条 |
| `TASK_DLQ_ALERT_THRESHOLD` | 1 | 死信数达到该值时告警；**0 = 关闭**（依赖巡检） |

约定：

1. **重投也有上限**：`redrives` 达到上限的留在死信等人处理，不做"无限自动重试"；
2. **自动重投默认关闭**：打开是显式运维决策，必须在变更单里写清下游修好了什么；
3. **at-least-once**：重复投递由消费端幂等兜底（审计按事件 id `INSERT IGNORE`、记忆按唯一键 upsert）；
4. **告警是信号不是清理**：坏 payload 无法被 admin replay 解析，计数会一直保留到人工清理；这正是需要告警的原因。

**多副本（B2）**：两个副本共享 MySQL + Redis 时

| 能力 | 是否共享 | 依据 |
| --- | --- | --- |
| 任务消费（不重复） | ✅ | 队列在 Redis，`BRPOPLPUSH` 抢占 |
| 事件回放 | ✅ | `RedisEventStore` 跨副本可读 |
| 限流窗口 | ✅ | `RedisRateLimiter` 按用户计数 |
| 幂等键 | ✅ | `agent_run` 唯一键 `(user_id, idempotency_key)` |
| 熔断状态 | ✅（`CIRCUIT_BACKEND=redis`） | `RedisCircuitBreaker` 共享 `fail`/`open`/`tripped`/`probe` 键；默认 `memory` 仅适用于单副本 |

**熔断共享（S1.48）**：`CIRCUIT_BACKEND=redis` 时两个 breaker 的状态落在 Redis 键
`{CIRCUIT_KEY_PREFIX}:{name}:{fail|open|tripped|probe|trips}`。任一副本达阈值即打开，
其他副本在下一次 `ensure_allowed` 立即快速失败；冷却到期后通过 `SET probe NX PX` 只放
一个探测，成功则全体关闭，失败则重新打开。Redis 不可读时熔断**放行**（与限流器同口径），
`/readyz` 显示 `circuit:* = unknown` 但不返回 503；`trips` 仅统计实际跳闸次数。

| 配置 | 默认 | 语义 |
| --- | --- | --- |
| `CIRCUIT_BACKEND` | `memory` | `memory` 进程内；`redis` 跨副本共享（需 `REDIS_URL`） |
| `CIRCUIT_KEY_PREFIX` | `agent:cb` | 多环境共用 Redis 时按前缀隔离 |
| `CIRCUIT_THRESHOLD` / `CIRCUIT_COOLDOWN_S` | 5 / 30 | 与内存实现同义；冷却期即 `open` 键 TTL |

验收：`python -m scripts.multi_replica_smoke`（两个副本 8 项全过）；跨副本熔断另见
`tests/test_circuit_shared.py`（真 Redis 变体需 `PET_AGENT_TEST_REDIS_URL`）。

## 6.11 管理端提示词灰度热配置（S1.46 / BACKLOG D5 第二刀）

在 S1.45 的稳定分桶基础上，管理员可在管理端**运行时调整**金丝雀版本与比例，无需重启。同样要求 `role == "admin"`。

| 接口 | 参数 | 200 返回 |
| --- | --- | --- |
| `GET /agent/admin/prompt-canary` | — | `{source, canary_version, percent, stable_version, versions, updated_by, update_time, warning, cache_ttl_s, error}` |
| `PUT /agent/admin/prompt-canary` | body `{canary_version, percent}`（`extra=forbid`） | 同 GET；保存后本副本立即生效 |

字段语义：

- `source`：`db` = 存储里有配置行（**即使 `percent=0` 也算**，用于显式关闭）；`env` = 无配置行，回退 `PET_AGENT_PROMPT_CANARY_VERSION/PERCENT`（兼容 S1.45 部署）。
- `versions`：代码里已登记的全部提示词版本（升序）；`stable_version` 是当前稳定版。
- `warning`：与启动告警同源的配置问题描述；正常为 `null`。
- `error`：最近一次存储读取失败的 `类型: 消息`；成功读取后清空。它只影响可观测性，不阻断对话。
- `cache_ttl_s`：其他副本的收敛窗口，来自 `PET_AGENT_PROMPT_CANARY_CACHE_TTL_S`（默认 5 秒；0 = 每次请求前都读存储）。

写入校验（失败返回 `400`，消息为中文；`percent` 超出 0–100 由 schema 返回 `422`）：

1. `canary_version` 非空时必须是 `PROMPT_VERSIONS` 里已登记的版本，否则 `提示词版本未登记：<版本>`；
2. `percent > 0` 时必须给版本，否则 `启用灰度必须选择提示词版本`；
3. `percent > 0` 时版本不能等于当前稳定版，否则 `<稳定版> 已是稳定版，不能作为金丝雀版本`；
4. `percent=0` 允许带任意已登记版本（保留选择），也允许空版本；写入 0 会覆盖环境变量，防止旧配置复活。

生效与一致性：

- 保存先在存储落一行（MySQL 表 `agent_prompt_canary` 单行 `id=1`；memory 模式写 `data/prompt-canary.json`，原子替换），成功后更新本副本缓存；**保存失败不更新内存**，返回 400。
- 本副本的下一次 run 立即使用新配置；其他副本最迟在 TTL 后读到。run 内仍按 S1.45 的 `sha256(user_id) % 100` 分桶，不在版本间抖动。
- 存储读取失败时保留上一次好值（从未读到过则回退 env），打 WARNING `prompt canary store unavailable; serving cached or env config`，对话继续。
- 审计：GET 写 `admin.access`（`scope=prompt_canary.read`，附 `source`）；PUT 写 `admin.prompt_canary.update`（`admin_id`、`canary_version`、`percent`、`source`）。

迁移：`backend/sql/v2.20-agent-prompt-canary.sql`。

## 6.12 通用功能开关（S1.56 / BACKLOG D5 第四刀）

面向产品放量的轻量开关：每个 key 一条配置，含总开关、稳定百分比、渠道/地域/设备允许清单。开关只用于功能放量/体验降级，**不是权限或安全边界**；定向上下文由调用方提供，服务端不据此鉴权。

### 6.12.1 接口

| 接口 | 鉴权 | 参数 | 200 返回 |
| --- | --- | --- | --- |
| `GET /agent/features` | 登录用户 | query `channel`/`region`/`device`，各 ≤32 字符，可空 | `{flags: {<key>: bool}, source}` |
| `GET /agent/admin/feature-flags` | 管理员 | — | `{flags: [<flag>...], source, cache_ttl_s, error}` |
| `PUT /agent/admin/feature-flags/{flag_key}` | 管理员 | body 见 6.12.3（`extra=forbid`） | `<flag>` |
| `DELETE /agent/admin/feature-flags/{flag_key}` | 管理员 | — | `{key, deleted: true}`；不存在 404 |

`<flag>` 字段：`key`、`enabled`、`percent`、`channels`、`regions`、`devices`、`description`、`updated_by`、`update_time`。客户端接口只返回求值结果与 `source`，不返回 `description`/`updated_by`/`update_time`，避免把运营备注暴露给 App。

### 6.12.2 求值语义

1. `enabled=false` → false；未定义的 key 同样 false，且不出现在 `flags` 里。
2. 允许清单非空时，调用方对应上下文必须命中（大小写不敏感，写入时已归一化为小写）；上下文缺失或为空 → false。清单为空 = 不限制。
3. `percent`：0 → false；100 → true；否则 `sha256("{key}:{user_id}")` 前 4 字节按大端取模 100，`bucket < percent` 为 true。同一用户在同一 key 上跨请求、跨副本、重启都稳定。
4. 求值顺序固定 `enabled → channels → regions → devices → percent`，任一步失败即 false。

### 6.12.3 配置与校验

- key：`^[a-z][a-z0-9_.-]{0,63}$`，路径参数同规则；非法返回 400。
- `channels`/`regions`/`devices`：每项 `^[a-z0-9][a-z0-9_.:-]{0,31}$`，大小写不敏感、去重、最多 16 项，列表总长 ≤255；非法字符/超限返回 400 或 422（schema 层）。
- `description` ≤200；`percent` 0–100（越界 422）。
- PUT 对不存在的 key 创建、对已有 key 整体覆盖（不是部分更新）；`updated_by` 取管理员 `user_id`，`update_time` 由存储写入。

### 6.12.4 存储、生效与失败模式

- 存储后端跟随 `PET_AGENT_REPO_BACKEND`：`memory`（默认）写 `data/feature-flags.json`（`{"flags":[...]}`，临时文件 + 原子替换）；`mysql` 写表 `agent_feature_flag`（迁移 `backend/sql/v2.22-agent-feature-flag.sql`）。
- 保存成功立即更新本副本缓存；其他副本最迟 `PET_AGENT_FEATURE_FLAG_CACHE_TTL_S`（默认 5 秒；0 = 每次读存储）后收敛。
- 存储读取失败：保留上一次好值并打 WARNING；进程启动后从未读到过 → 全部 key 视为 false、`source="unavailable"`，不阻断对话。坏配置文件不阻断启动。
- 保存失败返回 400 且不更新内存；DELETE 不存在的 key 返回 404。
- 审计：管理端 GET `admin.access`（`scope=feature_flags.read`）；PUT `admin.feature_flag.update`；DELETE `admin.feature_flag.delete`。

### 6.12.5 客户端消费约定（S1.57）

1. **App 请求上下文**：`GET /agent/features` 固定 `channel=app`；`region` 取 `navigator.language` 小写、`_` 转 `-`、剔除选择器字符集外字符、最长 32 且首字符必须是 `[a-z0-9]`，不合规则传空串；`device` 按 `(pointer: coarse)` 取 `mobile` / `desktop`。请求带 `satoken` 与 `Accept: application/json`。
2. **响应校验**：响应不是对象或 `flags` 不是对象 → 视为 `invalid_response`；`flags` 内非布尔值丢弃，只保留布尔值。
3. **失败关闭**：App 在登录初始化（`init`）或进入带 `meta.featureKey` 的路由时拉取；网络错误、HTTP 错误、响应异常一律按空 flags 处理且不阻塞登录初始化，未知 key、`false`、拉取失败均视为关闭。登出时清空开关并让在途响应失效。App 不轮询，管理端改开关后需重新登录或刷新页面生效。
4. **`app.memory_entry`**：App 个人中心「我的记忆」入口仅在求值为 `true` 时显示；`/my-memory` 路由声明 `meta.featureKey='app.memory_entry'`，关闭时重定向 `/profile`（直达 URL 同样拦截）。
5. **非权限边界**：开关只控制入口与页面可见性，不保护数据；`/agent/memory/me` 仍按登录用户鉴权。
6. **管理端页面**：`/agent/feature-flags` 通过 6.12.1 的三个管理接口做列表/新建/编辑/删除，前端校验与 6.12.3 一致；保存即生效（本副本立即，其他副本按 TTL 收敛）。

### 6.12.6 服务端消费约定（S1.58）

服务端业务在 run 内直接消费开关，不经过 `GET /agent/features`（那是给客户端的，未知 key 一律 false）。规则：

1. **消费点与默认值**：服务端消费的 key 登记在 `app/feature_flags/consumption.py` 的 `SERVER_FLAGS`（`ServerFlag(key, default, description)`），只做声明，不自动落库、不创建配置。初始三项都是记忆能力且默认 `true`（存量能力默认开；将来新增服务端消费点默认 `false`）：
   - `agent.memory.facts`（默认 `true`）：长期事实召回、写入，以及事实写入后触发画像重建；
   - `agent.memory.episodes`（默认 `true`）：情景往事召回与写入；
   - `agent.memory.profile`（默认 `true`）：画像（风险/待办）上下文注入。
2. **求值**：每次 run 在分类/读历史前用 `FeatureFlagService.decide(flag_key, *, user_id, channel, region="", device="", default=...)` 把全部 `SERVER_FLAGS` 求值一次得到快照。`user_id` 为登录用户，`channel` 取 `ChatRequest.channel`（`app|web|internal`，默认 `app`），`region`/`device` 传空（服务端无这两个上下文；若配置了对应允许清单，按 6.12.2 未命中关闭）。`decide` 返回 `FlagDecision(key, enabled, default, configured, source)`：key 不在快照中 → `enabled=default`、`configured=false`；在快照中 → 严格按 6.12.2 求值，`configured=true`，`default` 不参与（例如配置了 `enabled=false`、`percent=0` 或渠道不匹配，即使默认 `true` 也关闭）。
3. **何时生效**：快照在 run 开始时求值一次并随 run 固定；在途 run 不受管理端热改影响，下一次新 run 看到最新配置（其他副本按 6.12.4 的 TTL 收敛）。DELETE 配置后该 key 回到未配置状态，重新走消费点默认值。
4. **失败模式**：`FeatureFlagService` 未注入或 `decide` 抛异常 → 该 key 回落到消费点默认值并打 WARNING `feature flag decision failed`（`flag_key`、`error`），不阻断对话；存储读失败沿用 6.12.4（保留最后好值；冷启动未读到过按未配置 → 默认值）。
5. **开关关闭时的行为**：
   - `agent.memory.facts=false`：本轮不召回长期事实（`memory_lines=[]`）、不写入新事实、旁路消费者也不重算画像；不删除存量事实与画像快照。
   - `agent.memory.episodes=false`：本轮不召回情景往事（`episode_lines=[]`）、不写入新情景。
   - `agent.memory.profile=false`：本轮不注入画像上下文（`profile_lines=[]`）；只关注入，不关画像生成本身（事实写入后的画像重建仍由 `agent.memory.facts` 控制）。
   - 三者都关：对话照常完成（路由、历史、提示词、模型调用、消息落库不受影响），只是不读不写任何记忆。
6. **旁路任务载荷**：`agent.memory.observe` 任务 payload 在原有字段外带 `facts`/`episodes` 布尔快照。消费者缺字段按 `true` 处理（旧载荷/旧生产者向后兼容），再按值分别执行 `observe`、`record_episode`；`facts=false` 时不触发 `profiles.rebuild`，`episodes=false` 时不写情景。inline 回退路径同样按这两个值分别执行；两者都关时不入队、不写入。
7. **观测**：`run started` 日志带 `flags`（`{key: bool}`，本轮三项的最终结果）；任务日志 `task memory observed` 带 `facts_enabled`/`episodes_enabled`。
8. **非权限边界**：开关只控制记忆的读取与写入路径，不是鉴权/数据访问边界；`/agent/memory/me` 等接口的登录用户隔离与管理员审计不变。管理端功能开关页无需新增字段。

## 6.13 最小 OpenTelemetry trace（S1.67 / BACKLOG B5）

一次 run 一条根 span，LLM 调用与工具调用是子 span；配置 OTLP/HTTP 地址后批量导出（Jaeger / Tempo / Collector 都收 OTLP HTTP）；**不配置时默认不导出**，但 span 仍创建、JSON 日志仍带 `trace_id`/`span_id`。不引入外部平台即可按 `trace_id` 串起「一次 run 干了什么」。

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `PET_AGENT_OTEL_ENDPOINT` | 空 | OTLP/HTTP traces 地址，如 `http://localhost:4318/v1/traces`；**空 = 不导出（默认）** |
| `PET_AGENT_OTEL_SERVICE_NAME` | `pet-agent` | span 的 `service.name` 资源属性 |
| `PET_AGENT_OTEL_HEADERS` | 空 | 额外 OTLP 请求头，`k=v,k2=v2`（如 `Authorization=Bearer ...`）；`repr=False`，不进日志 |
| `PET_AGENT_OTEL_SAMPLE_RATIO` | `1.0` | 0–1；根 span 按比例抽，抽中的 run 整条链路（LLM/工具子 span）都记录 |

Span 树（span 名为稳定契约）：

| span | 父 | 关键属性 | 约定 |
| --- | --- | --- | --- |
| `agent.run` | 无 | `run_id`、`user_id`、`pet_id`、`route`、`session_id`、`channel`、`intent`、`model`、`prompt_version`；结束时 `outcome`（succeeded/failed/cancelled）、`error_code`、`latency_ms`、`steps`、`citations`、`prompt_tokens`、`completion_tokens` | succeeded→状态 OK；failed→ERROR（description 为 `error_code`）；cancelled 只用 `outcome` 区分 |
| `agent.llm.call` | 当前 `agent.run` | `model`、`phase`（complete/stream）、`route`、`attempt`（≥1，重试计数） | 每次 LLM 调用一个 span，不是每个增量 chunk 一个 |
| `agent.tool.call` | 当前 `agent.run` | `tool`、`run_id`、`channel`；结束时 `ok`、`error_code`、`args_digest`、`latency_ms` | 失败（含策略拒绝/参数不合法/预算用尽）时 status=ERROR，description 只放错误码；不记参数原文 |

约定：

1. **不记正文**：span 只记 id、路由、模型、耗时、token 数、参数摘要（`args_digest`）等元数据，绝不写 prompt / 回复 / 工具参数原文。
2. **不设全局 provider**：`app/core/tracing.py` 自持可替换的 provider/tracer；测试用 `setup_tracing(settings, exporter=InMemorySpanExporter())` 注入（`SimpleSpanProcessor`，span 结束即可断言），`shutdown_tracing()` 复位。`setup_tracing` 幂等（已初始化且未显式注入时返回 False）。
3. **启动/关闭**：`app/api/app.py` 的 lifespan 启动时 `setup_tracing(settings)`（失败只告警，不阻断启动与对话），关闭时 `shutdown_tracing()` 先 flush 再关。
4. **日志关联**：活跃 span 内 `logging` 自动附 `trace_id`（32 位 hex）与 `span_id`（16 位 hex）；`run started` / `run finished` / 同 run 的工具日志共享同一个 `trace_id`；无活跃 span 时这两个字段不出现（与旧日志兼容）。
5. **失败模式**：endpoint 为空时只建 `TracerProvider`（无 exporter），span 仍记录在内存但不外发；tracing 的初始化/标注/结束失败只告警，不影响 run；真实导出用 `BatchSpanProcessor` 异步批量。
6. **本地看 trace 的最小方式**：把 `PET_AGENT_OTEL_ENDPOINT` 指向任意 OTLP/HTTP 接收端（如 Jaeger 的 `:4318/v1/traces` 或 OTel Collector）；本轮**不部署** collector，也不做管理端 trace 查询页。

## 7. 不变量（必须永远成立）

| 编号 | 断言 | 验证 |
| --- | --- | --- |
| I1 | 会话/运行/消息都归属于 token 解析出的 `user_id` | `test_api.py::test_other_user_session_404` |
| I2 | 单个 run 的工具执行次数 ≤ `max_tool_calls_per_run`，超了回 `budget_exceeded` | `test_gateway.py` |
| I3 | 工具参数里出现 `user_id` 一律拒绝（422/`invalid_arguments`） | `test_gateway.py::test_schema_has_no_user_id` |
| I4 | 副作用工具默认不出现在 schema 里；需确认时只回 `proposal` | `test_gateway.py::test_side_effect_tool_hidden_by_default` |
| I5 | 每个 run 最终状态 ∈ {succeeded, failed, cancelled} | `test_repository_contract.py` |
| I6 | `steps.seq` 连续（1,2,3…），`agent_message` 只含 user/assistant | `test_repository_contract.py` |
| I7 | 审计只存参数摘要（sha256 前 16 位），不存原文 | `test_gateway.py::test_audit_stores_digest_only` |
| I8 | `done.usage` = 图内累计 + 流式 usage（不重不漏） | `test_api.py::test_l1_event_sequence` |
| I9 | 每个响应都带 `x-request-id`（自带则原样回传，超 64 字符截断） | `test_observability.py::test_request_id_propagated_from_caller` |
| I10 | 存储不可用或模型未配置时 `/readyz` 返回 503，且不回堆栈 | `test_observability.py::test_readyz_*` |
| I11 | 超配额返回 `429 rate_limited` + `Retry-After`，且**不产生** run/消息（不落库、不计费） | `test_api.py::test_rate_limit_returns_429_with_retry_after` |
| I12 | 记忆只从**本人**对话抽取，只能被本人召回；同一 `(user, pet, key)` 只有一条 | `test_memory.py::test_memory_is_isolated_by_pet_and_user`、`test_memory_fact_upsert_dedupes_by_key` |
| I13 | 记忆写入/召回失败不影响本轮回答（降级为无记忆） | `app/runtime/runner.py` 的 `_recall`/`_observe` 兜底；`test_api.py::test_recalled_memory_is_injected_into_system_prompt` |
| I14 | `/agent/admin/**` 只有 `role == "admin"` 可访问；伪造 `x-user-role` 在 backend 模式无效 | `test_admin.py::test_forged_role_header_is_ignored` |
| I15 | 管理端读取他人数据必留 `admin.access` 审计，且不落正文 | `test_admin.py::test_admin_detail_audit_log` |
| I16 | 同用户同 `client_message_id` 重试只执行一次：不重复调模型、不重复落消息、不重复计费 | `test_idempotency.py::test_same_key_does_not_execute_twice`、`scripts.idempotency_smoke` |
| I17 | 熔断打开后新请求快速失败 `503 circuit_open` + `Retry-After`，**不再打下游**；401/422 不计入失败 | `test_circuit.py::test_opens_after_threshold_and_fails_fast`、`test_client_errors_do_not_trip_breaker` |
| I18 | 熔断打开时 `/readyz` 返回 503 且 `checks["circuit:*"] == "open"`，`/healthz` 仍 200 | `test_circuit.py::test_readyz_reports_open_circuit` |
| I19 | 进程启动时先把「在途」消息搬回队列再开消费，崩溃不丢任务 | `test_task_queue.py::test_recover_returns_inflight_messages`；真机日志 `task inflight recovered on startup` |
| I20 | 死信重放后 `attempt` 重置为 1，否则一次失败又立刻进死信 | `test_task_queue.py::test_replay_dead_letter_resets_attempt` |
| I21 | 队列现场与死信重放只有 `role == "admin"` 可访问 | `test_admin.py::test_admin_replays_dead_letters` |
| I22 | `GET /agent/sessions` 只返回本人会话；他人会话不出现在列表里，`user_id` 不出现在载荷里 | `test_sessions_api.py::test_sessions_are_isolated_by_user` |
| I23 | 文档上传/查询/删除都只作用于本人文档；他人 `document_id` 一律 404（不泄露存在性） | `test_rag.py::test_document_is_isolated_by_user` |
| I24 | 检索只召回本人切片（`user_id` 隔离），且只召回 `is_delete=0` 的文档 | `test_rag.py::test_search_isolated_by_user`、`test_deleted_document_is_not_searchable` |
| I25 | 上传状态语义固定：0 排队 / 1 解析中 / 2 就绪 / 3 失败（带原因）/ 4 不支持（带原因） | `test_rag.py::test_unsupported_video_reports_reason` |
| I26 | 超过 `doc_max_bytes` 的上传直接拒绝；同一文件重复上传复用同一条记录（删除后重传亦复活） | `test_rag.py::test_oversized_upload_rejected`、`scripts.rag_smoke`（第二次运行命中同一 id） |
| I27 | 记忆删除/导出只作用于本人；他人既查不到也删不动（返回 404，不泄露存在性） | `test_memory_api.py::test_memory_is_isolated_between_users` |
| I28 | `/metrics` 的路由标签用模板而非原始 URL，且输出中不含用户内容 | `test_metrics.py::test_http_metrics_use_route_template`、`test_metrics_endpoint_renders_prometheus_text` |
| I29 | 取走超过可见性超时仍未 ack 的消息必须被巡检搬回（`attempt + 1`），ack 过的不得被误搬 | `test_task_queue.py::test_sweep_reclaims_stale_inflight`、`test_sweep_ignores_acked_messages` |
| I30 | 管理员删除记忆同样只删指定用户指定 key 的一条，且必留 `admin.access`（`scope="memory.delete"`） | `test_admin.py::test_admin_deletes_user_memory_with_audit` |
| I31 | 管理端图谱三层齐全：1 个宠物节点 + N 个事实节点 + M 个运行节点，所有边都从宠物节点出发 | `test_admin.py::test_admin_graph_has_three_layers` |
| I32 | 图谱只读 Agent 侧数据，不因 Java 侧字段缺失而 500；规模受 `sessions`/`runs_per_session` 上限约束 | 同上（上限参数在 6.8 约定 3） |

| I33 | 画像只由 `confidence >= 0.7` 的事实生成；无事实的字段不出现（不臆造） | `test_profile.py::test_builder_omits_unknown_sections`、`test_builder_ignores_low_confidence` |
| I34 | 同一批事实重复构建结果一致（除 `meta.builtAt`） | `test_profile.py::test_builder_is_deterministic` |
| I35 | 事实更新后画像标 `stale=true`，重建后清除 | `test_profile.py::test_profile_marks_stale_when_new_fact_arrives` |
| I36 | 画像只有本人可读；管理端读取他人画像需 admin 且留 `admin.access`（`scope="profile"`） | `test_profile.py::test_profile_isolated_between_users`、`test_admin_reads_other_users_profile_with_audit` |
| I37 | 任务失败先进退避队列（不在主队列），到期才搬回；退避时间随次数指数增长并封顶 | `test_task_queue.py::test_retry_not_promoted_before_due`、`test_backoff_grows_and_caps` |
| I38 | 死信自动重投默认关闭，且同一条消息最多重投 `max_redrives` 次（按 `redrives` 字段计） | `test_task_queue.py::test_redrive_dead_letters_respects_max_redrives` |
| I39 | 多副本共享 MySQL/Redis 时：同一任务只被消费一次、事件跨副本可回放、幂等与限流跨副本一致 | `scripts.multi_replica_smoke`（8/8） |
| I40 | 关闭 SSE 消费端**不取消**运行：run 仍跑到 `succeeded`，事件日志恰好一条 `done` 且在末尾 | `test_reconnect.py::test_closing_consumer_does_not_cancel_run` |
| I41 | `?follow=1` 从任意 `after` 续传时事件 id 严格递增、不重不漏，末尾必是终止事件 | `test_reconnect.py::test_follow_returns_events_after_cursor`、`test_follow_waits_for_running_run` |
| I42 | 不带 `follow` 的 `/events` 仍是快照语义；幂等回放路径原样转发、不接管成跟随 | `test_reconnect.py::test_snapshot_stays_snapshot_without_follow`、`test_idempotent_replay_still_forwards` |
| I43 | `citations[].locator` 是 App 内路由（`/` 开头），前端据此跳转；`doc` 例外（文档内定位串） | `test_citations.py::test_every_locator_is_an_app_route`、`citationRoute.spec.ts` |
| I44 | 情景按 `(user_id, source_message_id, kind, source_index)` 幂等；同一消息重复投递不重复写、同消息不同 kind 或同 kind 不同 index 各一行、同 kind 多次发生按出现顺序编号；不同用户/宠物互不可见 | `test_memory_episodes.py::test_record_episodes_saves_all_kinds_and_is_idempotent`、`test_memory_episodes.py::test_record_episodes_same_kind_occurrences_get_distinct_rows`、`test_memory_episodes.py::test_record_episode_is_idempotent_by_source_message`、`test_repository_contract.py::test_memory_episode_dedupes_by_source_message_and_kind` |
| I45 | 回忆往事必须带发生日期与来源消息 id，且只注入类型命中的情景；问句/否定/习惯不写入；陈述里的「没什么/没怎么/哪里都」等非疑问搭配不误杀（v1.30） | `test_api.py::test_conversation_recalls_episode_with_source_message_id`、`test_memory_episodes.py::test_episode_lines_recall_matching_event_only`、`test_question_words_inside_statements_do_not_drop_episodes`、`test_question_structures_are_still_questions` |
| I46 | `error.code` 是稳定契约：App 对已知 code 用 `agentError.*` 本地化，未知 code 才展示服务端 message；`retry_after_s` 向上取整 | `agentError.spec.ts`、`ChatView.error.spec.ts` |
| I47 | `by_model` 与顶层用量同口径：各行 runs/token 之和等于总量，空模型归 `unknown`；未配置单价时 `cost_usd=null`（不按 0 计） | `test_admin.py::test_admin_usage_overview`、`test_admin.py::test_admin_usage_by_model_cost` |
| I48 | 死信计数含无法解析的坏 payload；跨阈值只告警一次、回落后再越线重新告警；`/metrics` 暴露每 topic 死信深度 | `test_task_queue.py::test_redis_dead_letter_count_includes_corrupt_payload`、`test_worker_alerts_once_when_dlq_threshold_crossed`、`test_metrics.py::test_metrics_include_dlq_depth_gauge` |
| I49 | 同一 run 内工具循环与最终生成使用同一提示词版本；`meta.prompt_version`/`prompt_canary` 与实际 system 正文一致；未登记的金丝雀版本失败关闭回稳定版，且不阻止服务启动 | `test_prompt_rollout.py`、`test_prompts.py::test_canary_rollout_reaches_model_meta_and_log`、`test_prompts.py::test_bad_canary_config_warns_on_app_start` |
| I50 | 管理端保存的灰度配置优先于环境变量（`percent=0` 也是显式关闭）；本副本保存后下一次 run 生效，其他副本在 `cache_ttl_s` 内收敛；存储读取失败保留上一次好值，不阻断 run | `test_prompt_canary.py::test_save_applies_to_next_run_without_restart`、`test_ttl_zero_sees_another_instance_change`、`test_percent_zero_overrides_env_canary`、`test_store_failure_keeps_last_good` |
| I51 | `CIRCUIT_BACKEND=redis` 时熔断状态跨副本共享：A 跳闸后 B 立即快速失败；冷却后全集群只放一个探测；Redis 不可读时 fail-open 且 `/readyz` 显示 `unknown` 不摘流量 | `test_circuit_shared.py::test_shared_state_trips_across_replicas`、`test_readyz_sees_other_replicas_open_circuit`（真 Redis 变体） |
| I52 | 管理端会话详情的消息带 `meta`：assistant 的 `prompt_version`/`prompt_canary` 与实际 system 一致，用户/历史消息为 `{}`；App 消息回读仍不返回 `meta` | `test_admin.py::test_admin_detail_has_messages_and_steps`、`test_repository_contract.py::test_message_meta_roundtrip`、`test_api.py::test_session_messages_roundtrip` |
| I53 | `done.prompt_version`/`prompt_canary` 与本次 run 实际 system 一致；事件日志回放原样保留；from_db 只从本 run 的 assistant `meta` 回填，无法确认归属时为 `null` 且不重新分桶；`answer` 同归属——拿不到属于本 run 的 assistant 时为 `""`，不借同会话后一轮正文（v1.30） | `test_api.py::test_l1_stream_order`、`test_prompt_canary.py::test_done_reports_stable_prompt_version`、`test_done_reports_canary_prompt_version`、`test_done_replay_preserves_prompt_version`、`test_done_from_db_replay_reads_prompt_version`、`test_done_from_db_replay_does_not_borrow_later_run_prompt` |
| I54 | 功能开关求值确定且失败关闭：同一 `(key,user_id,channel,region,device)` 恒定；未知 key/未启用/`percent=0` 为 false；清单非空而上下文缺失为 false；存储从未读到过时全 false，配置错误不阻断启动与对话 | `test_feature_flags.py`（`stable_bucket` 确定性、`evaluate_*` 顺序、冷启动 `unavailable`） |
| I55 | 服务端开关消费：未配置的 key 用消费点默认值（`agent.memory.facts`/`agent.memory.episodes`/`agent.memory.profile` 默认 true），配置后严格按 6.12.2 求值且默认值不参与；每个 run 只求值一次、在途 run 用启动快照、下一次 run 见热改；`decide` 异常/服务未注入回默认值不阻断对话；关 facts/episodes/profile 各自只跳对应召回与写入（facts 关时不重算画像）；旁路任务载荷带 `facts`/`episodes`，旧载荷缺字段按 true 兼容 | `test_server_flag_consumption.py`（`test_decide_*`、`test_facts_flag_off_*`、`test_episodes_flag_off_*`、`test_profile_flag_off_*`、`test_all_memory_flags_off_*`、`test_channel_targeting_*`、`test_hot_change_*`、`test_inflight_run_*`、`test_consumer_*`、`test_task_payload_*`） |
| I56 | 全范围事实聚合 `GET /agent/memory/me/facts` 一次返回本人（通用 + 所有宠物）的事实且各带 `pet_id`；每范围最多 `limit` 条（1–200，默认 50）、排序同 6.1、只查本人；不改 6.1 单范围接口 | `test_memory_api.py::test_aggregate_facts_returns_general_and_all_pets_in_one_call`、`test_aggregate_facts_limit_applies_per_scope`、`test_aggregate_facts_empty_and_isolated_between_users`、`test_repository_contract.py::test_list_all_memory_facts_covers_all_scopes_sorted` |
| I57 | 同一条消息可抽多个情景（≤5 条按总候选计数、同 kind 多次各一条并由 `source_index` 按出现顺序编号、时间锚点可继承、否定只跳过所在片段、整句问句不记；陈述里的非疑问搭配不误杀，`是不是` 等疑问结构仍算问句；无标点切分时前段末尾时间词归后段；`N 天前` 支持多位数，`上上上周`/`上上上个月`/`这周`/`本周` 可识别（v1.30））| `test_memory_episodes.py::test_extract_episodes_returns_each_distinct_kind`、`test_extract_episodes_keeps_same_kind_occurrences_with_source_index`、`test_extract_episodes_source_index_is_per_kind_in_appearance_order`、`test_extract_episodes_inherits_latest_time_anchor`、`test_extract_episodes_skips_negated_fragment_only`、`test_extract_episodes_caps_at_max_per_message`、`test_extract_episodes_cap_counts_repeated_kinds`、`test_question_words_inside_statements_do_not_drop_episodes`、`test_question_structures_are_still_questions`、`test_extract_episodes_moves_trailing_time_word_without_punctuation`、`test_extract_episodes_supports_multi_digit_days_ago`、`test_extract_episodes_understands_this_week_and_three_weeks_ago` |
| I58 | 最小 OTel trace：一次 run 恰好一条根 span `agent.run`，LLM/工具调用为其子 span（`agent.llm.call` / `agent.tool.call`，父子正确）；未配 endpoint 不导出也不崩；span 只记元数据不记正文；活跃 span 内日志带 `trace_id`/`span_id` | `test_tracing.py::test_real_run_emits_root_llm_and_tool_spans`、`test_setup_tracing_default_off_is_idempotent`、`test_exporter_failure_does_not_break_chat`、`test_json_formatter_adds_trace_context_only_with_active_span` |
| I59 | 同用户、同 key 的顺序幂等重试（无论是否带 `session_id`、带的会话是否属于本人/存在/规范）回放已有 run：不取会话、不新建会话/消息、不调模型；`done.session_id` 与 `run_id` 同首次，`GET /agent/sessions` 仍只 1 条且 `message_count=2`；唯一键竞态败者按 `winning run.session_id` 回放（v1.35） | `test_idempotency.py::test_same_key_does_not_execute_twice`、`test_reconnect.py::test_idempotent_replay_still_forwards`、`test_s174_idempotency_slice.py::test_retry_with_explicit_other_session_leaves_no_empty_session` |
| I60 | 事件日志过期或缺少终止事件时，回放与 `follow=1` 的结尾必须与库内终态一致：`succeeded` 才补 `done`，`failed` / `cancelled` 只补 `error`，绝不把失败/取消回放成 `done`；`error.code` 取 `agent_run.error_code`（缺失回退 `internal_error`），`retryable` 与首次一致（取消类一律 `true`）；合成事件 `id = 最后已回放 id + 1` 且不写事件日志（v1.31） | `test_replay_truth.py::test_failed_run_from_db_replays_as_error_not_done`、`test_cancelled_run_replays_as_retryable_error`、`test_janitor_swept_run_replays_as_run_timeout_error`、`test_failed_run_with_intact_log_replays_once_without_duplicate_error`、`test_follow_synthesizes_error_when_event_log_lost`、`test_partial_log_is_completed_with_synthesized_terminal` |
| I61 | 流式 LLM 已向下游 yield 过任意 `delta` 后，超时 / 断流 / `stream_options` 降级不得重试，直接抛 `ModelError`；未吐字前的重试次数与退避不变；已输出的增量只出现一次（v1.31） | `test_llm_stream_retry.py::test_interrupted_stream_after_delta_is_not_retried`、`test_downgrade_is_skipped_once_any_chunk_was_yielded`、`test_transport_error_before_first_chunk_retries_and_succeeds` |
| I62 | Redis 队列收到无法解析的坏 payload：原样 `LPUSH :dlq` 后从 `:processing` 移除，不登记 `:claimed`；`recover_inflight` / `sweep` 不再捞回，正常消息与死信计数不受影响（v1.31） | `test_task_queue.py::test_bad_payload_dead_lettered_and_removed_from_processing`、`test_bad_payload_does_not_disturb_valid_messages` |
| I63 | 记忆导出为全量：`GET /agent/memory/me/export` 的 facts / episodes 不再各截断 200 条（仓储 `limit=None` 不拼 `LIMIT`，`limit<=0` 仍 `[]`）；App「导出」按 scopes 顺序逐范围调 `/export`（通用 → 各宠物），不再调 `facts?limit=200`，单个 scope >200 条全部进文件，任一范围失败不下载并提示导出失败（v1.32） | `test_memory_api.py::test_export_returns_all_facts_and_episodes_beyond_200`、`test_repository_contract.py::test_memory_fact_limit_none_returns_all_and_non_positive_empty`、`test_memory_episode_limit_none_returns_all_and_non_positive_empty`、`MyMemory.spec.ts`（3 例导出）、`e2e/app-memory-s1.67.spec.ts` |
| I64 | 管理端 limit 与 6.3 / 6.8 / 6.9 一致：`admin/sessions.page_size` 默认 10（1–50）；`admin/profile/versions.limit` 默认 10（1–20）；`admin/memory.limit` 默认 20（1–50）；`admin/graph.sessions` / `runs_per_session` 默认 3（1–10）；超界 422，分页形状与 `total` 不变（v1.32） | `test_admin.py::test_admin_sessions_default_page_size_is_10`、`test_admin_profile_versions_limit_bounds`、`test_admin_memory_limit_default_and_bounds`、`test_admin_graph_limit_bounds_and_defaults` |
| I65 | 非有限数计数器（`attempt` / `redrives` 为 `Infinity` 或 `1e400`）的坏 payload 在六个解析入口一律按坏 payload 收口：`receive` 原样进 DLQ 并清 `:processing`、不登记 `:claimed`；`dead_letters` 跳过；`replay_dead_letter` 把坏信放回 DLQ 后继续；`redrive_dead_letters` 把坏信放回 DLQ 并 `break` 终止该 topic 本轮；`retry_due` 进死信；`sweep` 清在途后进死信；均不抛 `OverflowError`（v1.32） | `test_task_queue.py::test_non_finite_counter_literals_overflow_int`、`test_bad_payload_dead_lettered_and_removed_from_processing`、`test_dead_letters_skips_infinity_payload`、`test_replay_dead_letter_keeps_infinity_payload_in_dlq`、`test_retry_due_dead_letters_infinity_payload`、`test_redrive_dead_letters_skips_infinity_payload`、`test_sweep_dead_letters_infinity_payload` |
| I66 | 所有 `pet_id` 入参（body / query / multipart form）统一归一：空/空白/`0` → 未指定；仅 1–9223372036854775807 的 ASCII 十进制并规范为 `str(int)`；非法 422 且在进入仓储前拦下；回显对空/`0` 归一为 `null`、前导零规范（历史非数字脏值原样回显不 500）；MySQL 不再因非数字 `pet_id` 500（v1.33） | `test_pet_id_boundary.py::test_normalize_pet_id_accepts`、`test_normalize_pet_id_rejects`、`test_echo_pet_id_hides_empty_and_normalizes_legacy_forms`、`test_memory_empty_whitespace_zero_equal_unspecified`、`test_memory_pet_id_is_normalized`、`test_invalid_pet_id_is_422_before_repo`、`test_invalid_pet_id_is_422_for_all_pet_id_query_endpoints`、`test_chat_body_pet_id_invalid_is_422`、`test_chat_body_pet_id_is_normalized`、`test_profile_refresh_with_empty_pet_id_does_not_pollute_general_slot`、`test_admin_memory_and_graph_echo_null_for_empty_pet_id`、`test_legacy_blank_or_zero_slots_echo_as_null_for_sessions_and_documents`、`test_pet_id_boundary_mysql_http` |
| I67 | `/agent/usage/me` 的 `days` 窗口在 memory 与 MySQL 仓储同口径：只统计 `status='succeeded'` 且 `agent_run.create_time >= 当前时间 − days` 的 run；memory 不再统计全时段（v1.33） | `test_usage_window.py::test_usage_days_excludes_old_runs_in_memory_repo`、`test_usage_days_boundaries_and_failed_runs`、`test_usage_summary_repo_honours_since` |
| I68 | `auth_mode=backend` 身份解析下游故障 → `502 backend_error`（`retryable=true`，不写缓存）、熔断 → `503 circuit_open`、401/403 仍 `401`、admin 角色不足仍 `403`；未处理异常兜底为 JSON 500 `internal_error`（`retryable=false`）且回写 `x-request-id`、不泄露异常文案，流式开始后除外（v1.33） | `test_error_semantics.py::test_backend_auth_downstream_failure_is_502_backend_error`、`test_backend_auth_401_stays_401`、`test_backend_auth_failure_is_not_cached_and_recovers`、`test_backend_auth_healthy_still_works`、`test_no_token_in_backend_mode_is_still_401`、`test_unhandled_exception_returns_json_500_with_request_id`、`test_unhandled_exception_generates_request_id` |
| I69 | 管理端入参边界（v1.34；v1.35 统一非规范会话语义）：5 个必填 `user_id` 入口（`admin/profile`、`admin/profile/versions`、`admin/memory` GET/DELETE、`admin/graph`）缺失/空/纯空白/`0`/负数/小数/科学计数/`+` 号/字母/非 ASCII 数字/夹空格/超 32 字符/超 BIGINT → `422`（JSON `detail`）且在进仓储前拦下；合法值先 `strip()` 再规范为 `str(int)`（`001001`→`1001`，带首尾空白亦接受）；`admin/sessions` 的可选 `user_id` 缺省/空/纯空白 → 不筛，非空白按同一规则严格校验（`0`/非数字/超界 → `422`）；`q` 先 `strip()`、空白串不筛、有值时按字面子串匹配 `title`（v1.36 起两端统一走 `session_title_matches`：NFC + `casefold()` 后子串，`%`/`_`/`!`/`\` 均为普通字符，不再用 MySQL `LIKE`/`ESCAPE` 与排序规则，详见 4.1.2 第 4 条与 I75）；非规范会话路径 id（`0`/前导零/空白/正负号/非 ASCII 数字/超 BIGINT/字母）两仓储按「会话不存在」返回 `None`/`[]`，`GET /agent/sessions/{id}/messages` 与 `GET /agent/admin/sessions/{id}` 均 `404 not_found`（不再 500）；`/agent/chat` 回传非规范 `session_id` 两端统一按「未指定」新建规范数字 id 会话（v1.35，`canonical_session_id` 共用；规范但不存在则按该 id 新建），不再 500、不再沿用原字符串（见 4.1.2） | `test_s173_boundary.py::test_admin_required_user_id_rejects_invalid_values`、`test_admin_sessions_user_id_optional_and_literal_q`、`test_admin_user_id_canonical_forms_work_on_all_endpoints`、`test_non_numeric_session_path_ids_return_404`、`test_non_numeric_episode_delete_returns_404`、`test_chat_with_non_canonical_session_id_does_not_500`、`test_s174_idempotency_slice.py::test_legacy_session_id_creates_canonical_session_and_replays`、`test_repository_contract.py::test_list_sessions_query_is_literal_substring`、`test_list_sessions_user_filter_and_optional_query`、`test_non_numeric_session_ids_are_treated_as_missing`、`test_acquire_session_reports_created_and_rejects_noncanonical` |
| I70 | 管理端会话详情 `runs[]` 每项形状（v1.34）：`{id, route, intent, status, prompt_tokens, completion_tokens, total_tokens, latency_ms, error, error_code, steps}`——新增 `error_code` 取库内 `agent_run.error_code`：`failed` / `cancelled` 带码行为该码（如 `model_error`、`run_timeout`），`succeeded`、仍在 `running`、历史/无码行、滚动发布旧 Agent 未下发字段均为 `null`（键始终在，不回退 `internal_error`）；`error` 文案、`steps` 轨迹、tokens、latency 等旧字段与 App 消息接口均不变（App 不返回 `error_code`）；管理端 `SessionDetail.vue` 仅在 `error_code` 为真值时于运行轨迹标题行显示危险色标签（`data-testid="admin-run-error-code"`，文案含错误码） | `test_s173_boundary.py::test_admin_session_detail_exposes_run_error_code`、`test_app_messages_http_limit_guard_unchanged_and_no_error_code`、`test_repository_contract.py::test_list_runs_exposes_error_code_for_terminal_states`；v1.36 起真栈 e2e 自动化回归：`stub_llm` 识别消息内 `[stub:fail]` 注入 401（`model_error` / `模型接口 401`），`e2e/admin-run-error-code.spec.ts` 断言失败 run 标签、展开后的错误提示，以及成功 run 无标签的负向对照（`e2e-stack.ps1 -Grep "admin-run-error-code"`） |
| I71 | 仓储 `list_messages(session_id, limit)` 的 `limit` 边界（v1.34）：`limit <= 0`（0 / 负数）时 memory 与 MySQL 均返回 `[]`（与 `history` 既有语义一致），正数仍取最近 `limit` 条（旧→新，默认 50）；不存在或非规范的 `session_id` 返回 `[]` 不抛错；HTTP `GET /agent/sessions/{id}/messages` 的 `limit` 仍 `ge=1 le=200`（`0` / `-1` / `201` → `422`），非规范路径 id → `404 not_found` | `test_repository_contract.py::test_list_messages_limit_zero_negative_and_tail`、`test_non_numeric_session_ids_are_treated_as_missing`、`test_s173_boundary.py::test_app_messages_http_limit_guard_unchanged_and_no_error_code`、`test_non_numeric_session_path_ids_return_404` |
| I72 | `/healthz` 响应含 `model_source`（`db` 管理端运行时模型生效 / `env` 环境变量密钥生效 / `none` 都未配置）；`/healthz` 的 `model_configured` 与 `/readyz` 的 `checks["model"]` 共用 `_runtime_model_ready` 口径：`model_name` 非空，且 `model_source == "db"` 或环境变量 `PET_AGENT_LLM_API_KEY` 生效；仅 DB 模型生效（无 env 密钥）时 `model_configured=true`、`checks["model"]=="ok"`；DB 模型关闭且无 env 密钥 → `model_configured=false`、`/readyz` 503 且 `checks["model"]=="not_configured"`（文档纠偏，v1.34） | `test_model_config.py::test_save_masks_key_and_applies`、`test_disable_falls_back_to_env`、`test_disabled_without_env_is_not_ready`、`test_observability.py::test_readyz_ok`、`test_readyz_degrades_without_model_key` |
| I73 | `ProfileOut` 始终带 `user_id` 键：`GET /agent/profile/me` 与 `POST /agent/profile/me/refresh` 恒为 `null`（不向 App 暴露内部用户标识），`GET /agent/admin/profile` 与 `GET /agent/admin/profile/versions` 的 `items[]` 为真实目标用户；`GET /agent/admin/profile/versions` 返回 `ProfileListOut = {total, items}`，`total = len(items)` 是应用 `limit`（默认 10，1–20）截断后的条数而非全量历史（15 条历史默认 `total=10`、`limit=20` 时 `total=15`）；`items` 新→旧（文档纠偏，v1.34） | `test_admin.py::test_admin_profile_versions_limit_bounds`、`test_profile.py::test_admin_can_read_others_profile`、`test_pet_id_boundary.py::test_profile_refresh_with_empty_pet_id_does_not_pollute_general_slot`；`/profile/me` 的 `user_id` 恒 `null` 由 `routes.py::_profile_out`（`with_user=False`）保证 |
| I74 | 幂等首请求原子性（v1.35）：并发两个同用户同 key 首次请求只落 1 个 run、1 条 user message、`message_count=1`；败者不写消息、不递增计数，事务回滚并回放赢家（`done.run_id` 相同、`replayed=true`）；本次新建且无消息的空会话在败者/失败路径被回收，不残留 0 消息会话；带显式他人会话的同 key 重试仍回放本人旧 run；`start_run_with_message` 单事务内完成会话行锁/计数、user message、run 写入，唯一键冲突只回查幂等键后的已有 run | `test_s174_idempotency_slice.py::test_concurrent_first_requests_same_key_write_one_user_message`、`test_retry_with_explicit_other_session_leaves_no_empty_session`、`test_failure_after_session_acquire_cleans_empty_session`、`test_repository_contract.py::test_start_run_with_message_is_atomic_under_idempotency`、`test_start_run_with_message_concurrent_same_session_one_winner`、`test_start_run_with_message_concurrent_cross_session_rolls_back_loser`、`test_discard_session_if_empty_respects_owner_and_messages` |
| I75 | `q` 极端 Unicode 跨仓储一致（v1.36）：`session_title_matches(title, query)` 为唯一实现（NFC + `casefold()` 字面子串，空/纯空白 `q` 由调用方判为不筛）；memory 与 MySQL `list_sessions` 同结果：`ß`/`ẞ` ↔ `ss`、`ς`/`σ`、`ﬁ` ↔ `fi`、`café` NFC/NFD 等价；不做 NFKC（全角/兼容字符不折叠）、不去音调、不忽略零宽字符；`%`/`_`/`!`/`\` 字面；中文/emoji 不受影响；MySQL 按 `is_delete=0`（+可选 `user_id`）取候选后 Python 过滤，`total=len(filtered)` 再分页，`offset`/`limit` 与过滤后集合一致 | `test_repository_contract.py::test_list_sessions_query_unicode_casefold_is_deterministic`、`test_s173_boundary.py::test_admin_sessions_q_unicode_casefold_matches_across_repositories`；`test_s173_boundary.py::test_admin_sessions_user_id_optional_and_literal_q`、`test_repository_contract.py::test_list_sessions_query_is_literal_substring`（回归） |
| I76 | 非规范回放游标与文档路径 id（v1.36）：`_parse_last_event_id` 仅接受 1–19 位 ASCII 十进制且 ≤BIGINT（允许前导零）；`²`/`¹`（latin-1 字节 `b"\xb2"`/`b"\xb9"`）、阿拉伯-印度数字、全角、空白、正负号、小数、字母、超长/越界一律按 0；`?after=` 存在时永远优先且与 header 无关；`normalize_document_id` 仅接受规范 ASCII 正整数（无前导零、≤BIGINT），`DocumentService.get/delete` 对非规范值直接返回 `None`/`False` 且不下传仓储；HTTP `/agent/documents/{id}` 的 GET/DELETE 非规范 id 在 memory 与 MySQL 两端均 `404 not_found`，`00123` 不命中/不误删 `123`；规范 id 的读取/软删除行为不变 | `test_s175_boundaries.py::test_parse_last_event_id_only_accepts_ascii_decimal`、`test_normalize_document_id_only_accepts_canonical_ascii`、`test_document_service_blocks_non_canonical_id_before_repository`、`test_replay_non_canonical_last_event_id_equals_no_header`、`test_replay_valid_last_event_id_and_after_precedence`、`test_document_non_canonical_ids_404_on_both_repositories`、`test_document_empty_path_segment_is_not_500` |

| I77 | 主键/事实键边界统一（v1.37）：`canonical_primary_id` 仅接受规范正 BIGINT，`GET /agent/runs/{run_id}/events` 与 `DELETE /agent/memory/me/episodes/{episode_id}` 非规范值在 memory 与 MySQL 两端均 `404 not_found`，路由先拦下不到仓储、不误删、不返回 200 空流、不 500；事实键规范 `^[a-z][a-z0-9_.-]{0,63}$`，`upsert_memory_fact` 非法键两端抛 `ValueError`，读/删/列非规范键视作不存在（HTTP `404`），MySQL `CAST(... AS BINARY)` 精确匹配不再被 `utf8mb4_unicode_ci` 折叠，历史非规范键隐藏且规范 upsert 自愈；列表统一 `confidence DESC → update_time DESC → key 码点序 ASC → pet_id ASC`（`limit` 排序后截断） | `test_s176_id_boundaries.py::test_canonical_primary_id_only_accepts_canonical_bigint`、`test_canonical_fact_key_only_accepts_lowercase_ascii_identifier`、`test_delete_fact_non_canonical_keys_404_and_canonical_untouched`、`test_replay_non_canonical_run_ids_404_on_both_repositories`、`test_delete_episode_non_canonical_ids_never_delete`、`test_repository_fact_key_contract`、`test_repository_facts_sort_by_codepoint_and_hide_legacy_keys`、`test_routes_reject_non_canonical_ids_before_repository` |
| I78 | 身份 `user_id` 统一规范（v1.38）：`header` 的 `X-User-Id` 与 `backend` 的 `/auth/current.id` 共用 `_canonical_user_id`——只接受规范正 BIGINT 字符串（复用 `canonical_primary_id`：1–19 位 ASCII 十进制、无前导零/符号/空白/非 ASCII 数字、`1..9223372036854775807`）；JSON 整数仅非 `bool`、正、≤ 64 位有符号，`1001` 与 `"1001"` 等价为 `"1001"`；`header` 缺失/空与非法值、`backend` 的 `01001` / `+1001` / ` 1001` / `0` / 负数 / `true` / `1.0` / `[]` / `{}` / 缺少 `id` / 超 BIGINT / 非对象响应一律 `401 unauthorized`，不进入路由/仓储/限流/审计，不写身份缓存；`x-user-role: admin` + 非法 `X-User-Id` 仍 401；规范身份的数据对别名变体不可见 | `test_s177_audit.py::test_canonical_user_id_only_accepts_canonical_positive_bigint`、`test_canonical_user_id_rejects_huge_python_int_without_string_conversion`、`test_header_resolver_rejects_non_canonical_ids_and_preserves_role`、`test_header_mode_rejects_non_canonical_user_id_before_any_business_route`、`test_header_identity_variants_cannot_touch_canonical_user_data`、`test_backend_auth_rejects_non_canonical_identity`、`test_backend_admin_route_rejects_invalid_identity_with_401_not_403`、`test_backend_identity_accepts_canonical_string_and_json_integer_as_same_user`、`test_backend_invalid_identity_is_not_cached_and_recovers_parametrized`、`test_header_app_healthz_still_public` |
| I79 | 情景相对时间越界钳位（v1.38）：`extract_episodes` / `extract_episode` 对固定词、`N 天前` / `N 周前` / `N 个月前`、中文数字统一安全换算；结果早于 `MIN_OCCURRED_DATE = 1000-01-01` 时钳到 `1000-01-01 00:00:00`（MySQL `DATETIME` 下界），`time_word` 保留用户原词、`summary` 保留原话；有效位数 >9 的纯数字串不调用 `int()`，按上限哨兵 `10**9` 处理；任何输入不抛 `OverflowError` / `ValueError`，不再产出年份 <1000 的 `occurred_at`；未越界日期（如 `300000天前`、去前导零的 `0000000001天前`）保持精确；越界情景可在 memory 与 MySQL 写入、列出、导出，`score_episode` / `select_episodes` / `format_episode_line` 不抛异常 | `test_s177_audit.py::test_min_occurred_date_matches_mysql_datetime_floor`、`test_relative_time_beyond_mysql_floor_is_clamped`、`test_relative_time_in_range_is_exact_and_leading_zeros_only_affect_parsing`、`test_relative_time_never_produces_date_before_floor`、`test_absurd_relative_time_in_multi_event_and_trailing_time_word_never_raises`、`test_clamped_episode_scores_and_formats_without_error`、`test_record_episodes_and_http_roundtrip_clamped_episode`、`test_chat_with_absurd_relative_time_persists_clamped_episode` |

## 8. 验收用例（可执行）

```powershell
cd backend-agent
# 含真机仓储契约测试（需要 DSN，否则跳过 mysql 变体）
$env:PET_AGENT_TEST_MYSQL_DSN = "mysql://root:<本机口令>@127.0.0.1:3306/petlumina"
$env:PET_AGENT_TEST_REDIS_URL = "redis://127.0.0.1:6379/15"   # 跨副本熔断契约用例
.\.venv\Scripts\python -m pytest              # S1.77 实测（2027-01-01）：未开 DSN/Redis 846 passed + 4 skipped（收集 850；skip = 2×Redis 跨副本熔断 + 1×DSN 画像契约 + 1×MySQL pet_id HTTP 变体）；开真 MySQL 8.0.29 临时库 DSN、未开 Redis 900 passed + 2 skipped（收集 902；skip = 2×Redis 跨副本熔断，本轮实测）；S1.76 历史 752 passed + 4 skipped / 803 passed + 2 skipped；S1.75 历史 684 passed + 4 skipped / 731 passed, 0 skipped
.\.venv\Scripts\python -m evals.run           # routing 15/15, safety 6/6, memory 48/48（S1.73 实测 69 条全 PASS）
.\.venv\Scripts\python -m scripts.e2e_smoke       # 10/10
.\.venv\Scripts\python -m scripts.p1_smoke        # 9/9（配额/用量/记忆）
.\.venv\Scripts\python -m scripts.admin_smoke     # 6/6（管理端权限与列表/详情/用量）
.\.venv\Scripts\python -m scripts.idempotency_smoke  # 8/8（幂等键）
.\.venv\Scripts\python -m scripts.tasks_smoke        # 8/8（队列现场/死信重放）
.\.venv\Scripts\python -m scripts.rag_smoke          # 10/10（上传→解析→检索→引用→删除）
.\.venv\Scripts\python -m scripts.ops_smoke          # 11/11（指标/记忆导出删除/在途巡检）
.\.venv\Scripts\python -m scripts.multi_replica_smoke # 8/8（两个副本：事件/幂等/消费/限流）
.\.venv\Scripts\ruff.exe check .              # All checks passed（S1.75 实测）
```

> S1.77 本轮重跑了 `mvn test`（36 例，Java 未改回归）；未重跑冒烟脚本、evals、App、管理端与 e2e（均未改，无 UI 改动）；上列冒烟通过数（10/9/6/8/8/10/11/8）、evals 69/69、App 278 tests 与 e2e 32 passed 为 S1.73/S1.71/S1.75 的实测基线。

## 9. 变更记录

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| v1.0 | 2026-11-07 | 初版：从 S1.5 实现反推并冻结，含 I1–I8 不变量 |
| v1.1 | 2026-11-07 | 增 `/readyz`、`x-request-id`、日志字段约定与 I9–I10（S1.6 P0） |
| v1.2 | 2026-11-08 | 增 `/agent/memory/me`、`/agent/usage/me`、429 与配额头、I11–I13（S1.6 P1） |
| v1.3 | 2026-11-08 | 增 6.3 管理端只读接口、`admin.access` 审计、I14–I15（S1.7） |
| v1.4 | 2026-11-08 | 增 `client_message_id` 幂等语义、`503 circuit_open`、`/readyz` 熔断检查、I16–I18（S1.8 P2） |
| v1.5 | 2026-11-08 | `/agent/memory/me` 补一致性说明：`TASK_BACKEND=memory\|redis` 时写入最终一致（S1.9-a）；验收命令 122 passed、补 `idempotency_smoke` |
| v1.6 | 2026-11-08 | 增 6.4 队列运维接口（查看现场 + 死信重放）、I19–I21（启动补偿/重放归零/仅管理员）；验收命令 142 passed、补 `tasks_smoke`（S1.9-b） |
| v1.7 | 2026-11-08 | 增 6.5 我的会话列表 `GET /agent/sessions`（本人隔离/排序/分页语义）与 I22；验收命令 146 passed（BACKLOG A2） |
| v1.8 | 2026-11-08 | 增 6.6 文档问答接口（能力矩阵/上传/列表/详情/删除）、状态语义与 I23–I26；验收命令 169 passed、补 `rag_smoke`（BACKLOG A3 / S1.15） |
| v1.9 | 2026-11-08 | 增 6.7 记忆删除/导出与 `/metrics`、在途消息可见性超时语义、I27–I29；验收命令 181 passed、补 `ops_smoke`（BACKLOG B3·B5·B7 / S1.16） |
| v1.10 | 2026-11-08 | 增 6.8 管理端队列现场/死信重放/管理员删记忆/三层图谱、I30–I32；验收命令 183 passed（BACKLOG B6 / S1.17） |
| v1.11 | 2026-11-08 | 增 6.9 宠物画像（四个接口 + data 结构 + 五条约定）、I33–I36；验收命令 203 passed（BACKLOG C2 / S1.18） |
| v1.12 | 2026-11-08 | 增 6.10 任务退避重试（backoff/重投上限/默认关闭）与多副本语义（共享 vs 熔断单实例）；验收命令 208 passed、补 `multi_replica_smoke`（BACKLOG B4·B2 / S1.19） |
| v1.13 | 2026-11-14 | 4.4 第 4 条改为「断开不取消运行」；§5 增 `follow` 参数（挂到终止）与三个结束条件、`run_follow_timeout_s`/`run_follow_poll_s`；增 I40–I42；验收命令 202 passed + 1 skipped（MySQL 变体未开 DSN）、前端 `resilientChat.spec.ts` 8 例（BACKLOG B8 / S1.23） |
| v1.14 | 2026-11-14 | `citations[].locator` 明确为 App 内路由（`/pet-detail`、`/log`、`/post`、`/weekly-health-detail?petId=&date=`），新增只读工具 `search_posts` 提供帖子引用来源；增 I43；验收 216 passed + 1 skipped、App 141 tests、`e2e_smoke` 10/10（BACKLOG C4 / S1.25） |
| v1.15 | 2026-11-15 | memory 评测 2→48 条（`text`/`observe`/`turns` 三种用例形状），阈值 1.0→0.9，失败 note 区分 `wrong`/`extra`/`forbid_leaked`；抽取规则修 5 类缺陷；验收 221 passed + 1 skipped、`memory 48/48`（BACKLOG C3 / S1.27） |
| v1.16 | 2026-11-15 | **无接口变更**（本轮不动任何 HTTP/SSE 形状）：系统提示词改为版本登记表 + 冻结哈希，`prompt_version` 只进 `agent_message.meta` 与 `run finished` 日志；验收 228 passed + 1 skipped、`evals` 69 条全绿（BACKLOG D6 / S1.28） |
| v1.17 | 2026-11-19 / 2026-11-21 | 增 6.1.1 情景往事（`GET/DELETE /agent/memory/me/episodes`）、导出升 v2 并含 `episodes`、I44–I45；验收 283 passed + 1 skipped（未开 DSN）（BACKLOG C1 / S1.34）。同版号第二项（S1.36，2026-11-21）：**无接口变更**：把 4.3 已有字段固化为客户端展示契约（4.3.1 错误码→三语文案、未知 code 回退、`retry_after_s` 向上取整）并增 I46；验收 283 passed + 1 skipped、App 176 tests（BACKLOG D8 / S1.36）。（S1.62 合并同号两行，两段原文保留） |
| v1.18 | 2026-11-21 | 6.3 `/agent/admin/usage` 增 `by_model`（模型、runs、prompt/completion/total、`cost_usd`）；单价由 `PET_AGENT_MODEL_PRICES` 配置，未配置为 `null`；增 I47；验收 290 passed + 1 skipped、管理端 `vue-tsc` 0 + build 0（BACKLOG D4 / S1.37） |
| v1.19 | 2026-11-27 | 6.10 增死信告警：`dead_letter_count` 含坏 payload、`TASK_DLQ_ALERT_THRESHOLD`（默认 1，0 关闭）、边沿 WARNING/INFO、`pet_agent_dlq_depth` gauge 与 `pet_agent_dlq_alerts_total`；增 I48；验收 334 passed + 1 skipped（未开 DSN）、ruff 全绿（BACKLOG B4 收尾 / S1.43） |
| v1.20 | 2026-11-29 | **无接口形状变更**：`PET_AGENT_PROMPT_CANARY_VERSION`/`PET_AGENT_PROMPT_CANARY_PERCENT` 按 `sha256(user_id)` 稳定分桶选择系统提示词，assistant `meta.prompt_version`/`prompt_canary` 与 `run started`/`run finished` 日志记录实际版本；未登记版本失败关闭回稳定版并启动告警；增 I49；验收 351 passed + 1 skipped（未开 DSN）、ruff 全绿（BACKLOG D5 第一刀 / S1.45） |
| v1.21 | 2026-11-30 | 增 6.11：`GET/PUT /agent/admin/prompt-canary` 运行时调整金丝雀版本/比例，DB 行优先于 env、`percent=0` 显式关闭、多副本 TTL 收敛、读失败保留上一次好值；新增表 `agent_prompt_canary`（`v2.20`）；增 I50；验收 364 passed + 1 skipped（未开 DSN）、ruff 全绿、管理端 `vue-tsc -b` + build 0（BACKLOG D5 第二刀 / S1.46） |
| v1.22 | 2026-12-02 | 6.10 多副本表熔断状态 ❌ → ✅：新增 `RedisCircuitBreaker`（`CIRCUIT_BACKEND=redis`，默认 `memory`），`fail/open/tripped/probe/trips` 键共享、冷却期由 `open` TTL 驱动、跨副本唯一探测、Redis 不可读 fail-open；熔断器接口统一 async；增 6.10 配置表与 I51；验收 372 passed + 3 skipped（未开 DSN/Redis）、开 Redis 374 + 1、ruff 全绿（BACKLOG B2 收尾 / S1.48） |
| v1.23 | 2026-12-04 | **管理端新增响应字段**：6.3 会话详情的 message 增 `meta`（assistant 的 route/intent/reason/model/prompt_version/prompt_canary/memory_facts/memory_episodes；用户/历史消息为 `{}`）；App 消息接口仍不返回 meta；MySQL `list_messages` 补读 `meta`，NULL/坏 JSON/非对象降级 `{}`；增 I52；验收 373 passed + 3 skipped（未开 DSN/Redis）、只开 Redis 375 + 1、只开 DSN 389 + 2、全开 391 passed、ruff 全绿（BACKLOG D6 收尾 / S1.50） |
| v1.24 | 2026-12-06 | **done 新增字段**：`prompt_version`/`prompt_canary` 暴露本次 run 实际 system 版本与金丝雀命中；事件日志回放原样保留；from_db 回放改用 run 自身 session，只在 assistant `run_id` 匹配时回填 `message_id`/版本，否则为 `null`，不重新分桶；App `DoneEvent` 只同步可选类型、不做展示；增 I53；验收 378 passed + 3 skipped（未开 DSN/Redis，本轮实测）、ruff 全绿、App 37 files / 260 tests + build 0（BACKLOG D5 第三刀 / S1.52） |
| v1.25 | 2026-12-10 | 增 6.12 通用功能开关：`GET /agent/features` 与管理员 `GET/PUT/DELETE /agent/admin/feature-flags`；按 key 的总开关、稳定百分比、渠道/地域/设备允许清单；文件/MySQL 双存储、保存即生效、TTL 收敛、读失败保留最后好值/冷启动失败关闭；新增表 `agent_feature_flag`（`v2.22`）；增 I54；验收 392 passed + 3 skipped（未开 DSN/Redis，本轮实测）、`mvn test` 33 例、ruff 全绿（BACKLOG D5 第四刀 / S1.56） |
| v1.26 | 2026-12-17 | **无接口形状变更**：增 6.12.5 客户端消费约定——App 上下文口径、响应校验、失败关闭、`app.memory_entry` 入口与路由门控、非权限边界、管理端配置页；验收 App 40 files / 272 tests + `vue-tsc -b` 0 + build 0、管理端 `vue-tsc -b` 0 + build 0、backend 392 passed + 3 skipped（未开 DSN/Redis）、`mvn test` 33 例、e2e 7 passed（BACKLOG D5 第五刀 / S1.57） |
| v1.27 | 2026-12-17 | **无接口形状变更**：增 6.12.6 服务端消费约定——`FeatureFlagService.decide()`（未配置走消费点默认、配置后严格 6.12.2）、`SERVER_FLAGS` 登记记忆三开关（`agent.memory.facts`/`agent.memory.episodes`/`agent.memory.profile`，存量默认 true）、每 run 一次快照、异常回默认、召回/写入/画像注入与旁路任务载荷按开关分流（旧载荷缺字段按 true）、`run started` 日志带 `flags`；增 I55；真机 `petlumina` 完成 v2.18→v2.22 迁移（27→30 表、0 混用 collation、备份+校验）；验收 backend-agent 410 passed + 3 skipped（未开 DSN/Redis，本轮实测）、只开 MySQL DSN（临时库）426 passed + 2 skipped、共 413 项、`mvn test` 33 例、`ruff` 全绿（BACKLOG D5 第六刀 / S1.58） |
| v1.28 | 2026-12-22 | 增 6.1.2 全范围事实聚合 `GET /agent/memory/me/facts`（默认 50、1–200、每范围上限、带 `pet_id`、只查本人）；6.1.1 情景改为同消息可多事件（切片逐段、同 kind 只留首条、≤5 条、时间锚点继承、否定只跳所在片段、幂等键 `(user_id, source_message_id, kind)`、迁移 v2.23）；增 6.13 最小 OTel trace（4 个 `PET_AGENT_OTEL_*` 配置、`agent.run`/`agent.llm.call`/`agent.tool.call`、日志 `trace_id`/`span_id`、默认不导出、不记正文）；增 I56–I58；验收 494 passed + 3 skipped（未开 DSN/Redis，本轮实测）、`mvn test` 34 例、`ruff` 全绿、App 40 files / 277 tests + `vue-tsc -b` 0 + build 0（BACKLOG B7 · C1 · B5 / S1.67） |
| v1.29 | 2026-12-23 | 6.1.1 情景新增 `source_index`（同消息内同 kind 从 0 起的出现序号）：同消息同 kind 多次发生各记一条、≤5 上限按总候选计数、四元幂等键 `(user_id, source_message_id, kind, source_index)`、迁移 `v2.24`（旧行默认 0）；示例 / I44 / I57 同步；验收 498 passed + 3 skipped（DSN 516 passed + 2 skipped）、`ruff` 全绿、`mvn test` 34 例、App 40 files / 277 tests + `vue-tsc -b` 0 + build 0、真实 MySQL 临时库 v2.23→v2.24 迁移演练 + DSN 定向 34 passed、e2e 32 passed；见 `docs/reports/2026-12-23-s1.68.md`（BACKLOG C1 残留 / S1.68） |
| v1.30 | 2026-12-24 | 夜间维护三刀（不关闭 BACKLOG 条目）：A `agent-ci` 起 `redis:7-alpine` + `mysql:8.0` service，`init.sql` 建库，注入 `PET_AGENT_TEST_REDIS_URL` / `PET_AGENT_TEST_MYSQL_DSN`，pytest 后 `grep skipped` 守卫（0 skip；MySQL 8 默认 `caching_sha2_password`，`requirements.txt` 新增 `cryptography==51.0.1`）；B 幂等顺序重试不再先建 0 消息空会话、`from_db` 的 `answer` 只在 assistant 属于本 run 时取否则 `""`、竞态败者回放 `run.session_id`；C 问句判定先抹除非疑问搭配（补 `是不是` 等结构与句尾 `几次` / `几天`）、无标点时间词归后段、`N 天前` 多位数与 `上上上周` / `上上上个月` / `这周` / `本周`、非数字 `episode_id` 404；增 I59 并更新 I45 / I53 / I57；验收 503 passed + 3 skipped（未开 DSN/Redis，本轮实测）/ 开 Redis DB 15 + 临时 MySQL 库 523 passed, 0 skipped / caching_sha2 临时用户未开 Redis 521 passed, 2 skipped、`ruff` 全绿、文档守卫 7 组、`mvn` 与 App 未改未跑；agent-ci run 59 因 service `options` 传 `--default-authentication-plugin` 被 `docker create` 判未知 flag（exit 125）而 failed，改默认认证 + cryptography 后 run 60 success（`51608758847`；check 13 步全 success 含 `Unit tests (real Redis + MySQL)` 0 skip 守卫）；见 `docs/reports/2026-12-24-s1.69-ci-replay-memory.md`（S1.69） |
| v1.31 | 2026-12-25 | 回放与终止事件补真相（B2b）：`agent_run.error_code`（迁移 `v2.25`）落库并在仓储读出（管理端 `AdminRunOut` 未新增字段）；`_replay` 日志缺终止事件时按库内终态合成唯一终止事件——`failed`/`cancelled` → `error`（code 取 `error_code`，缺失回退 `internal_error`；取消一律 `retryable=true`，其余与实时可重试表一致），`succeeded` → `done`（只认本 run 的 assistant），`running` → 挂 `follow` 不重跑；`follow_events` 在库已终态而日志无终止事件时同样补发；`run_timeout.retryable` 改为 `true`；合成事件不写事件日志；流式已 yield 过 delta 后不重试直接 `ModelError`（B3）；Redis 坏 payload `LPUSH :dlq` 后 `LREM :processing`（B5）；增 I60–I62；验收 534 passed + 3 skipped（未开 DSN/Redis，本轮实测）、`ruff` 全绿、文档守卫 7 组、`mvn test` 35 例、App 未改未跑、无 UI 不涉及真机测试；见 `docs/reports/2026-12-25-s1.70-replay-retry-truth.md`（S1.70） |
| v1.32 | 2026-12-26 | 夜间维护三刀（不关闭 BACKLOG 条目）：A 记忆导出全量（B6）——`GET /agent/memory/me/export` 的 facts / episodes 不再截断 200 条（仓储两方法 `limit=None` 不拼 `LIMIT`、`<=0` 仍 `[]`），App「导出」按 scopes 顺序逐范围调 `/export`（通用 → 各宠物），不再调 `facts?limit=200`，单 scope >200 条全部进文件，任一失败不下载；加载仍单次 `facts?limit=50`；B 管理端 limit 对齐（B7）——`admin/sessions.page_size` 默认 20→10、`admin/profile/versions.limit` 上限 50→20，6.3 补 `admin/memory.limit`（20，1–50）与会话详情消息最多 200 条、6.8 补 graph 默认 3/3（1–10）、6.9 写全 versions（1–20，默认 10）；C 队列 `Infinity` / `1e400` 计数器——`_PARSE_ERRORS` 增 `OverflowError`，`receive` / `dead_letters` / `replay_dead_letter` / `retry_due` / `redrive_dead_letters` / `sweep` 六入口统一按坏 payload 收口；增 I63–I65；验收 575 passed, 0 skipped（开 Redis DB 15 + 临时 MySQL 库，本轮实测）/ 553 passed + 3 skipped（未开 DSN/Redis，本轮实测）、`ruff check .` 全绿、文档守卫 7 组、`mvn test` 35 例（本轮复跑）、App `vue-tsc -b` 0 + 40 files / 278 tests + build 0、e2e 32 passed、真机 3 图；见 `docs/reports/2026-12-26-s1.71-export-limit-align.md`（S1.71） |
| v1.33 | 2026-12-27 | 夜间维护三刀（不关闭 BACKLOG 条目）：A `pet_id` 入参统一归一（`app/api/params.py`；13 query + Form + Chat body；空/空白/`0`→未指定，≤32 位 ASCII 十进制且 ≤BIGINT 上限规范为 `str(int)`，非法 422 且在进仓储前拦下；回显 `""`/`"0"`→`null`、前导零规范、历史脏值原样回显不 500；4.1.1 / I66）；B `v2.25` 迁移可重放（`information_schema.COLUMNS` + `PREPARE/EXECUTE` 动态 DDL；`SqlSchemaConsistencyTest` 增可重放守卫与负控；真 MySQL 8.0.29 临时库 pre-v2.25 首跑加列保数据 / 二跑 no-op / init 全量库两次 no-op；`init.sql` 注释同步）；C 审计 P1 错误语义 —— `/agent/usage/me` 的 `days` 窗口 memory 同口径（`agent_run.create_time >= since`，I67）；`auth_mode=backend` 的 `/auth/current` 下游故障 → `502 backend_error`（`retryable=true`，不写缓存）、熔断 → `503 circuit_open`、401/403 仍 `401`；未处理异常 → JSON 500 `internal_error` + `x-request-id`、不泄露异常文案（I68）；验收 630 passed, 0 skipped（开 Redis DB 15 + 临时 MySQL 库，本轮实测）/ 607 passed + 4 skipped（未开 DSN/Redis，本轮实测；skip = 2×Redis + 1×DSN + 1×新增 MySQL 变体）、`ruff check .` 全绿、文档守卫 7 组、`mvn test` 36 例（新增 v2.25 可重放守卫，`SqlSchemaConsistencyTest` 8→9 例）、App 未改未跑、无 UI 改动（不涉及真机测试）；见 `docs/reports/2026-12-27-s1.72-boundary-sql-p1.md`（S1.72） |
| v1.34 | 2026-12-28 | 夜间维护三刀（不关闭 BACKLOG 条目）：A 管理端入参边界——`app/api/params.py` 增 `normalize_user_id` / `normalize_filter_user_id`：5 个必填 `user_id` 入口（`admin/profile`、`admin/profile/versions`、`admin/memory` GET/DELETE、`admin/graph`）缺失/空/纯空白/`0`/符号/小数/非数字/超 32 字符/超 BIGINT → 422，合法值 strip 后规范为 `str(int)`；`admin/sessions` 的可选 `user_id` 缺省/纯空白不筛、非空白按同规则严格校验；`admin/sessions` 的 `q` 先 strip、空白不筛、字面子串忽略大小写（`%`/`_`/`!`/`\` 均普通字符；MySQL `LIKE %s ESCAPE '!'` 转义 `!`→`!!`、`%`→`!%`、`_`→`!_`，memory `q.lower() in title.lower()` 同语义）；MySQL `_session_pk` 只认规范 ASCII 十进制正整数（`1..BIGINT` 且 `str(int)==raw`），非规范 path `session_id` 两仓储按不存在 → `/agent/sessions/{id}/messages` 与 `/agent/admin/sessions/{id}` 均 `404 not_found`（不再 500）；`/agent/chat` 回传非规范 `session_id` 不再 500（MySQL 新建规范 id 会话、memory 沿用原字符串，实现语义差异记为残余项）；4.1.2 + I69；B `AdminRunOut` 增 `error_code: string\|null`（`RunDetail.error_code` + memory/MySQL `list_runs` 读出，admin 详情路由传入；取 `agent_run.error_code` v2.25：`failed`/`cancelled` 带码行为该码，`succeeded`/无码旧行/滚动发布旧 Agent 未下发为 `null`；`error` 文案、`steps` 等旧字段不变；App 接口不暴露；管理端 `SessionDetail.vue` 仅真值时显示危险色标签 `data-testid="admin-run-error-code"`）+ I70；C 仓储 `list_messages(limit<=0)` 两仓储返回 `[]`（与 `history` 一致），HTTP `limit` 仍 `ge=1 le=200` + I71；文档漂移纠偏：`/healthz` 补 `model_source`、`/readyz` 的 `model` 就绪口径写实（共用 `_runtime_model_ready`，I72）；`ProfileOut.user_id` 键恒在与 `/profile/me` 恒 `null`、管理端为真实 `user_id`、`versions.total=len(items)` 截断口径（I73）；死信重放 `attempt` 统一为「重置为 1」；`admin/tasks` 返回 `{enabled, backend, processed, failed, topics:[{topic, depth, dead_letters}]}` 与 replay 入参 1–64 / 1–100（默认 10）、404/400 语义写实；`backend-agent/README.md` 健康/就绪字段、接口表、管理端只读段、SSE 字段与过时测试数字同步；新增 `tests/test_s173_boundary.py`（HTTP 层 8 用例，开 DSN 时同批追加 `[mysql]` 变体）并扩展 `tests/test_repository_contract.py`（5 个契约用例，memory + MySQL 同套断言）；验收 656 passed, 0 skipped, 0 failed in 51.96s（开 Redis DB 15 + 临时 MySQL 库，收集 656，本轮实测）/ 620 passed + 4 skipped, 0 failed in 31.97s（未开 DSN/Redis，收集 624，本轮实测；skip = 2×Redis 跨副本熔断 + 1×DSN 画像契约 + 1×MySQL `pet_id` HTTP 变体）、定向新用例真依赖 64 passed（21.82s）/ 无依赖 32 passed（1.08s）、`ruff check .` 全绿、文档守卫 7 组（`test_docs_consistency.py` 39 passed）、evals 69 条全 PASS（memory 48/48、routing 15/15、safety 6/6）、`mvn test` 36 例 0 fail/0 error（Java 未改）、管理端 `vue-tsc -b` 0 + `npm run build` 0（无单测运行器，未新增单测）、App 未改未跑、真机 Edge 手动验收 5 张截图（见报告）；见 `docs/reports/2026-12-28-s1.73-boundary-errorcode.md`（S1.73） |
| v1.35 | 2026-12-29 | 夜间维护切片（不关闭 BACKLOG `[S1.74]` 条目）：幂等并发占位原子化 / 回放先行扩展到显式会话 / 失败回收新建空会话 / 非规范 `session_id` 两端统一按规范新建。仓储新增 `RunStart`、`canonical_session_id`、`acquire_session`、`discard_session_if_empty`、`start_run_with_message`；memory 与 MySQL 同语义（MySQL 单事务，唯一键冲突败者回滚且不写首条消息/计数）；runner 先按 key 回放再取会话，首次请求原子落库，未命中/失败时回收本次新建 0 消息空会话；新增 `test_s174_idempotency_slice.py` 4 例（开 DSN 加 MySQL 变体）与 `test_repository_contract.py` 5 例契约。验证：backend-agent 全量 pytest 629 passed + 4 skipped（未开 DSN/Redis，收集 633）/ 670 passed, 0 skipped（开 Redis DB 15 + 临时 MySQL 库，收集 670）；ruff 全绿；文档一致性测试通过；无 UI 改动（不涉及真机测试）；见 `docs/reports/2026-12-29-s1.74-idempotency.md`（S1.74） |
| v1.36 | 2026-12-30 | 夜间维护三切片（不关闭 BACKLOG 条目）：A 管理端 failed run 错误码标签真栈自动化回归——`stub_llm` 对消息内 `[stub:fail]` 注入 401（`model_error` / `模型接口 401`），新增 `e2e/admin-run-error-code.spec.ts` 2 例（失败 run 标题危险色标签 + 展开后错误提示、成功 run 无标签负向对照），真栈连续两次 2 passed + 真机 Edge 5 图；B `q` 极端 Unicode 跨仓储一致——新增 `session_title_matches`（NFC + `casefold()` 字面子串），memory 与 MySQL `list_sessions` 同口径，MySQL 移除 `LIKE`/`ESCAPE` 改取候选后 Python 过滤、`total=len(filtered)` 再分页（I75）；C 非规范 `Last-Event-ID` 按 0（仅 1–19 位 ASCII 十进制且 ≤BIGINT，`after` 始终优先）与文档路径 id 规范化（仅规范 ASCII 正整数，GET/DELETE 非规范 404，不再 500/前导零命中，I76），`test_s175_boundaries.py` 7 函数 53 节点 + 契约/HTTP 补充；验收 backend-agent 全量真依赖 731 passed, 0 skipped / 未开依赖 684 passed + 4 skipped（收集 688）、`ruff check .` 全绿、文档守卫 7 组 + `test_docs_consistency.py` 39 passed、`mvn test` 36 例、App `vue-tsc -b` 0 + 278 tests + build 0、e2e 定向 2 passed、真机 Edge 5 图；见 `docs/reports/2026-12-30-s1.75-q-unicode-boundary.md`（S1.75） |
| v1.37 | 2026-12-31 | 夜间维护三切片（不关闭 BACKLOG 条目）：A 运行事件路径 `run_id` 仅规范正 BIGINT（1–19 位 ASCII 十进制、无前导零、>0 且 ≤BIGINT），`GET /agent/runs/{run_id}/events`（含 `follow=1`、`after`、`Last-Event-ID`）非规范一律 404 `not_found`（不再 200 空流 / MySQL 500），路由与 memory/MySQL 仓储双重守卫；B `DELETE /agent/memory/me/episodes/{episode_id}` 同口径仅规范正 BIGINT 可删，非规范 404 且不删（不再 `int()` 折叠误删）；C 长期事实键统一规范 `[a-z][a-z0-9_.-]{0,63}`（首字符小写字母，点号沿用既有聚合键），写路径非规范抛 `ValueError`、读/删非规范视作不存在（404 / None / False）；MySQL 用 `CAST(fact_key AS BINARY) = CAST(%s AS BINARY)` 精确匹配，列表两端共用 `sort_memory_facts`（confidence DESC → update_time DESC → key 码点序 ASC → pet_id ASC）并过滤历史非规范键，规范 upsert 命中旧行时自愈为规范键；新增 4.1.3、I77 并同步 §5 / 6.1 / 6.1.1 / 6.1.2 / 6.7 / 6.8 / 4.1.2；验收 backend-agent 全量 752 passed + 4 skipped（未开 DSN/Redis，收集 756）/ 803 passed + 2 skipped（开真 MySQL DSN、未开 Redis，收集 805；skip = 2×Redis）、定向 90 passed、`ruff check .` 全绿、文档守卫 7 组 + `test_docs_consistency.py` 39 passed、`mvn test` 36 例、App 未改未跑、无 UI 改动（不涉及真机测试）；见 `docs/reports/2026-12-31-s1.76-id-boundary.md`（S1.76） |
| v1.38 | 2027-01-01 | 夜间维护两切片（不关闭 BACKLOG 条目）：A 情景相对时间越界钳位——`extract_episodes` / `extract_episode` 对固定词、`N 天前` / `N 周前` / `N 个月前`、中文数字统一安全换算，早于 `MIN_OCCURRED_DATE = 1000-01-01`（MySQL `DATETIME` 下界）时钳到 `1000-01-01 00:00:00`，`time_word` 保留原词、`summary` 保留原话；有效位数 >9 的纯数字串不调用 `int()`（上限哨兵 `10**9`）；不再抛 `OverflowError` / `ValueError` 或产出年份 <1000 的日期，未越界日期保持精确，越界情景可写 memory / MySQL、列出、导出与评分/格式化；B 身份 `user_id` 统一规范——`auth_mode=header` 的 `X-User-Id` 与 `auth_mode=backend` 的 `/auth/current` 的 `data.id` 共用 `_canonical_user_id`：只认规范正 BIGINT（复用 `canonical_primary_id`：1–19 位 ASCII 十进制、无前导零/符号/空白/非 ASCII 数字、1..BIGINT），JSON 整数仅非 `bool`、正、64 位有符号并归一为十进制串（`1001` 与 `"1001"` 等价 `"1001"`）；非法/缺失/非对象响应一律 `401 unauthorized`（`x-user-role: admin` + 非法 `X-User-Id` 仍 401），在路由/仓储/限流/审计前拦下且不写身份缓存，身份别名变体不可见规范用户数据；新增 4.1.4、I78、I79，同步 §2 鉴权表、6.1.1 第 2 条与 §8/§9；验收 backend-agent 全量 846 passed + 4 skipped（未开 DSN/Redis，收集 850）/ 900 passed + 2 skipped（开真 MySQL 8.0.29 临时库 DSN、未开 Redis，收集 902；skip = 2×Redis）、定向 94 / 97 passed、`ruff check .` 全绿、文档守卫 7 组 + `test_docs_consistency.py` 39 passed、`mvn test` 36 例 BUILD SUCCESS、App / 管理端未改未跑、无 UI 改动（不涉及真机测试）；顺手订正根 README 的 SQL 迁移范围至 `v2.25`；见 `docs/reports/2027-01-01-s1.77-night-audit.md`（S1.77） |
