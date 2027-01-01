<div align="center">

# PetLumina · 宠物生活管理平台

**四端架构：移动端 App + Web 管理后台 + 后端服务 + AI Agent 运行时**

<img src="https://img.shields.io/badge/Vue-3.5-4FC08D.svg" alt="Vue 3" />
<img src="https://img.shields.io/badge/Spring_Boot-2.7-6DB33F.svg" alt="Spring Boot" />
<img src="https://img.shields.io/badge/TypeScript-5.7-blue.svg" alt="TypeScript" />
<img src="https://img.shields.io/badge/Tailwind_CSS-4.3-38B2AC.svg" alt="Tailwind CSS" />
<img src="https://img.shields.io/badge/Vant-4.9-07C160.svg" alt="Vant" />
<img src="https://img.shields.io/badge/Element_Plus-2.8-409EFF.svg" alt="Element Plus" />
<img src="https://img.shields.io/badge/Python-3.12-3776AB.svg" alt="Python" />
<img src="https://img.shields.io/badge/FastAPI-0.162-009688.svg" alt="FastAPI" />

<a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/agent-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/agent-ci.yml/badge.svg" alt="agent-ci" /></a>
<a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/app-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/app-ci.yml/badge.svg" alt="app-ci" /></a>
<a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/web-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/web-ci.yml/badge.svg" alt="web-ci" /></a>
<a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/backend-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/backend-ci.yml/badge.svg" alt="backend-ci" /></a>
<a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/e2e-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/e2e-ci.yml/badge.svg" alt="e2e-ci" /></a>

</div>

## 项目概览

PetLumina 是面向宠物主人的智能生活管理与社区平台：App 记录宠物日常、健康和社区互动；管理后台负责内容审核与运营；`backend/` 是业务真源；`backend-agent/` 提供能查业务数据、带引用、有长期记忆的 AI 对话。

| 端 | 路径 | 技术栈 | 说明 |
|---|---|---|---|
| **移动端 App** | `pet-lumina-app/` | Vue 3.5 · Vant 4 · Tailwind 3 · Pinia | 宠物主人使用（含 AI 对话与桌宠） |
| **Web 管理后台** | `pet-lumina-web/` | Vue 3.5 · Element Plus 2.8 · ECharts 5 · Tailwind 4 | 内容审核、运营与 Agent 工作台 |
| **后端服务** | `backend/` | Spring Boot 2.7 · MyBatis-Plus 3.5 · Sa-Token 1.39 · MySQL · Redis | 业务真源：RESTful API + 数据库 |
| **AI Agent 运行时** | `backend-agent/` | Python 3.12 · FastAPI · LangGraph 1.2 | 对话编排、工具调用、长期记忆、旁路任务 |

> 原则：Agent 不直接读业务表，带用户 `satoken` 调 `backend/` 的 `/api/v1`——权限模型只有一份。
> 决策与证据见 [`docs/README.md`](./docs/README.md)（ADR / SPEC / SDD / PLAN / REPORT）。

## 页面预览

### 移动端 App

<div align="center">

| 登录页 | 首页 | 宠物详情 |
|:---:|:---:|:---:|
| <img src="./image/app/登录页.png" width="240" /> | <img src="./image/app/首页.png" width="240" /> | <img src="./image/app/宠物详情页面.png" width="240" /> |

| 生活记录 | 宠物社区 | 饮食健康 |
|:---:|:---:|:---:|
| <img src="./image/app/生活记录页面.png" width="240" /> | <img src="./image/app/宠物社区页面.png" width="240" /> | <img src="./image/app/饮食健康页面.png" width="240" /> |

| 个人中心 | 新增提醒 | 话题详情 |
|:---:|:---:|:---:|
| <img src="./image/app/个人中心页面.png" width="240" /> | <img src="./image/app/新增提醒页面.png" width="240" /> | <img src="./image/app/话题详情页面.png" width="240" /> |

</div>

### Web 管理后台

<div align="center">

| 数据概览 | 用户管理 | 宠物管理 |
|:---:|:---:|:---:|
| <img src="./image/web端/数据概览.png" width="400" /> | <img src="./image/web端/用户管理.png" width="400" /> | <img src="./image/web端/宠物管理.png" width="400" /> |

| 帖子详情 | 健康数据 | 话题管理 |
|:---:|:---:|:---:|
| <img src="./image/web端/帖子详情.png" width="400" /> | <img src="./image/web端/健康数据.png" width="400" /> | <img src="./image/web端/话题管理.png" width="400" /> |

| 添加宠物 | 违规管理 | 系统设置 |
|:---:|:---:|:---:|
| <img src="./image/web端/添加宠物.png" width="400" /> | <img src="./image/web端/违规管理.png" width="400" /> | <img src="./image/web端/系统设置.png" width="400" /> |

</div>

## 核心功能

### 移动端 App（`pet-lumina-app/`，27 路由）

- **首页 / 宠物**：Bento 状态卡、今日提醒、社区动态、未读红点；宠物档案、头像上传、健康评分、喂食与健康记录
- **生活记录 / 社区**：图文记录、标签、图片轮播；话题、帖子、评论、点赞收藏、关注
- **健康 / 提醒 / 通知**：健康数据录入、周指标、健康计划、趋势；提醒 CRUD；通知中心与已读状态
- **个人中心 / 认证**：资料与头像（COS）、账号安全；登录、注册、密码重置、验证码
- **AI 对话**：首页「问 Lumina」→ 全屏对话：SSE 流式、工具调用提示、引用回跳、断线续传、历史会话恢复
- **桌宠**：按宠物类型选形象，或上传图片生成；五态心情、动作菜单、拖拽、跟随对话工作状态
- **体验 / 无障碍**：果冻动效与玻璃态、胶囊导航；三语 i18n、深色模式；读屏、键盘、对比度审计（D9、D10）

### Web 管理后台（`pet-lumina-web/`，19 路由）

- **数据概览**：用户 / 宠物 / 帖子统计、活跃趋势、宠物类型分布、热门帖子 / 话题
- **内容管理**：用户、宠物（+ 健康记录 / 主人信息）、帖子（作者筛选、审核控制台）、评论、生活记录、话题、健康数据（趋势抽屉）、通知、违规（敏感词 + 违规记录）
- **Agent 工作台**：会话列表 / 详情（对话流、运行轨迹、长期记忆）、用量与按模型分账、模型配置、提示词灰度、功能开关、队列运维、记忆 / 图谱、宠物画像
- **系统**：系统设置、个人中心、登录历史
- **无障碍**：22 个无参路由 + 6 个带参路由自动 AX 审计；弹窗 / 抽屉可访问名、初始焦点、Tab 圈闭、Esc 回焦；对比度

### 后端 API（`backend/`）

- 13 个用户端 Controller + 8 个管理端 Controller：认证、用户、宠物、帖子、评论、话题、关注、健康、提醒、通知、生活记录、文件上传 + 全部管理端查询 / 审核
- 约定：`BaseResponse` 统一响应、Sa-Token 鉴权、Long→String 防精度丢失、逻辑删除、统一异常处理、验证码 / 限流、COS 上传魔数校验
- 数据：`backend/sql/init.sql` 全量 schema（30 表）+ `seed.sql` + 增量迁移 `v2.10`…`v2.25`

### AI Agent 运行时（`backend-agent/`）

- **三层调度**：规则路由 → L1 直答 / L2 ReAct（≤6 步工具）/ L3 规划；寒暄不花 token，查数据才走工具
- **工具网关**：白名单、通道、每轮预算、参数校验（`extra=forbid`，拒绝伪造 `user_id`）、副作用隐藏、审计摘要
- **长期记忆**：`memory_fact` 事实（三态算子）+ `memory_episode` 情景 + `profile_snapshot` 宠物画像（版本化、可 diff）
- **文档问答**：`doc_file` / `doc_chunk`、解析（文本 / PDF / OCR / 视频抽帧）+ `search_docs`，引用 `citation.kind=doc` 可回跳
- **韧性**：用户级配额（429 + `Retry-After`）、幂等键、LLM / 后端双熔断（可跨副本共享）、旁路 TaskQueue（内存 / Redis）+ 退避重试 / 死信重放 / 启动补偿
- **可观测**：单行 JSON 日志 + `x-request-id`、`/readyz` 四检、`/metrics` 8 组指标 + 可选 OTLP trace（一次 run 一条 `agent.run`，LLM / 工具调用为子 span，日志带 `trace_id` / `span_id`；`PET_AGENT_OTEL_ENDPOINT` 为空默认不导出）
- **契约**：SSE 五事件（route / tool / delta / done / error）+ `id:` 游标续传；`follow=1` 挂到终态，App 断线自动重连
- **配置**：功能开关（key / 百分比 / 渠道 / 地域 / 设备，管理端热配置，App 门控 + 服务端 `decide()`）；提示词版本化 + 灰度 + 热配置；管理端统一模型配置

## 快速开始

环境：Node 18+ · Java 8+ · MySQL 8.0+ · Redis 6+ · Python 3.12+（仅 Agent）

```bash
# 后端（:8080）— 工作目录必须是 backend/
cd backend
mysql -u root -p < sql/init.sql && mysql -u root -p petlumina < sql/seed.sql   # 全新库：#1 schema（30 表） #2 可选种子
export PETLUMINA_DB_USERNAME=root PETLUMINA_DB_PASSWORD=your_password          # 或复制 application-local.yml.example
export COS_SECRET_ID=... COS_SECRET_KEY=... COS_BUCKET=... COS_REGION=ap-shanghai COS_HOST=...
mvn spring-boot:run

# 移动端（:5173）
cd pet-lumina-app && npm install && npm run dev

# 管理后台（:3000）
cd pet-lumina-web && npm install && npm run dev

# Agent（:8099）
cd backend-agent
python -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt
cp .env.example .env      # 填 LLM key 与后端地址；不配 key 则只有 /healthz 可用
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8099
```

- **种子账号**：管理员 `13800000001 / 123456`；普通用户 `13800000002 ~ 13800000007 / 123456`
- **Agent 关键环境变量**（一律 `PET_AGENT_` 前缀，全量见 `backend-agent/README.md`）：`LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`（默认 `deepseek-chat`）、`BACKEND_BASE_URL`（默认 `http://localhost:8080/api/v1`）、`REPO_BACKEND=memory|mysql`、`EVENT_BACKEND` / `RATE_LIMIT_BACKEND` / `TASK_BACKEND`（生产切 `redis`）、`ENV=dev|prod`、`OTEL_ENDPOINT` / `OTEL_SERVICE_NAME` / `OTEL_HEADERS` / `OTEL_SAMPLE_RATIO`（可选 trace，默认不导出）
- **已有库升级**：按版本顺序跑 `sql/v2.10-agent.sql` … `sql/v2.25-agent-run-error-code.sql`（全新库不用）；`v2.21` 会重建 5 张历史表统一 collation，先备份；`v2.23` 把 `memory_episode` 唯一键从 `(user_id, source_message_id)` 升级为 `(user_id, source_message_id, kind)`；`v2.24` 再加 `source_index`（旧行默认 0）并升级为 `(user_id, source_message_id, kind, source_index)`，只执行一次（重复执行会因列/索引已存在而报错）；`v2.25` 给 `agent_run` 加 `error_code`（S1.72 起可重放）
- **探活**：`GET :8099/healthz`（存活）· `GET :8099/readyz`（依赖就绪 + 熔断状态）

## 项目结构

```text
aiPetShop/
├── pet-lumina-app/       # 移动端 App（Vue3 + Vant + Tailwind，27 路由；e2e 在 scripts/）
├── pet-lumina-web/       # 管理后台（Vue3 + Element Plus + ECharts，19 路由）
├── backend/              # Spring Boot 业务真源：controller|service 分 user/ admin/；model/ mapper/ manager/ sql/
├── backend-agent/        # Python Agent：app/{api,graph,runtime,tools,storage,memory,tasks,llm,core,domain}；tests/ scripts/ evals/
├── docs/                 # 文档：adr/ spec/ sdd/ plans/ reports/ + BACKLOG.md + README.md（文档地图）
├── .github/workflows/    # agent-ci / app-ci / web-ci / backend-ci / e2e-ci / deploy
└── image/                # 截图（app/ 11 张、web端/ 9 张）
```

## 质量门禁

| 范围 | 命令 | 最近实测（2027-01-01） |
|---|---|---|
| Agent | `cd backend-agent && .venv\Scripts\python -m pytest` | **846 passed + 4 skipped**（未设 MySQL DSN / Redis，S1.77 本轮实测，收集 850；4 skip = 2×Redis + 1×DSN profile + 1×`test_pet_id_boundary_mysql_http`；开临时 MySQL 8.0.29 库（DSN）、未开 Redis **900 passed + 2 skipped**，收集 902；定向 `test_s177_audit.py` memory 94 passed / 真 MySQL 97 passed；`ruff check .` 全绿） |
| Agent 评测 / 冒烟 | `python -m evals.run`、`scripts.*_smoke` | 69 条评测（routing 15 / safety 6 / memory 48；S1.73 复跑 **69/69 PASS**：48/48、15/15、6/6；S1.74/S1.75/S1.76/S1.77 未改未复跑）+ 9 个真进程冒烟脚本 |
| App | `cd pet-lumina-app && npm run build && npm test` | `vue-tsc -b` 0 · vitest **278 passed** · build 0（S1.75 本轮复跑，App 源码未改；S1.72–S1.74 未改未跑；S1.76/S1.77 未改未跑） |
| 管理端 | `cd pet-lumina-web && npm run typecheck && npm run build` | `vue-tsc -b` 0 · build 0（S1.73 复跑 exit 0：2313 modules，`built in 13.43s`；S1.74/S1.75/S1.76/S1.77 未改未跑；无单测运行器） |
| 浏览器 e2e | `cd pet-lumina-app && powershell -NoProfile -File scripts/e2e-stack.ps1 -RatePerMinute 1` | **32 passed**（2.9m，Playwright + 系统 Edge；S1.71 实测；S1.72–S1.74 未改未跑 e2e；S1.75 新增 `admin-run-error-code.spec.ts` 真栈定向连跑两次 **2 passed**（22.6s / 17.8s），全量 e2e 本轮未跑；另真机 Edge 实点 5 图，S1.73/S1.75 均真机验收；S1.76/S1.77 未改未跑） |
| 后端 | `cd backend && mvn test` | 36 tests，0 failures / 0 errors（S1.77 本轮复跑 exit 0：BUILD SUCCESS，Total time 22.993s，Java 未改回归；S1.73 实测 29.465s；S1.74–S1.76 未跑） |
| 文档 | `cd backend-agent && python scripts/check_docs_consistency.py` | 7 项一致性检查通过（链接 / 索引 / 元信息 / 引用 / BACKLOG / 两份摘要）；`test_docs_consistency.py` 39 passed（S1.77 实测） |

- CI（每次 push 自动跑）：`agent-ci`（ruff + pytest + 真 Redis + MySQL 8.0 service + evals + 镜像构建；pytest 后 `grep skipped` 守卫）、`app-ci`、`web-ci`、`backend-ci`、`e2e-ci`（Playwright + msedge）、`deploy`（GitHub Pages）
- 可选加跑：`PET_AGENT_TEST_MYSQL_DSN` → MySQL 契约变体；`PET_AGENT_TEST_REDIS_URL` → 跨副本熔断真机用例（DB 15）

文档入口：[`docs/README.md`](./docs/README.md)（四类文档职责 + 索引）· 面向决策的背景见 [`docs/pet-agent-architecture.md`](./docs/pet-agent-architecture.md) · **还差什么**见 [`docs/BACKLOG.md`](./docs/BACKLOG.md)（原 42 条 + 新增 C10、D10、D11，剩 7 条：B1、C5、D1、D2、D3、D10、D11；卫生债 E1–E13 已清零；D5 已于 S1.58 收尾；D10 第六刀见 S1.59；D11 已交付第一刀（S1.63）与第二批次（S1.64–S1.66，见 `docs/reports/2026-12-21-admin-a11y-batch.md`）；S1.67 已收尾 B5 / B7 / C1（最小 OTel trace / 全范围记忆聚合 / 同消息多事件）；S1.68 补 C1 同消息同类型多情景（`source_index` 四元幂等键、迁移 v2.24）并新增 S1.67 记忆 e2e 回归）。S1.69 夜间维护把 Redis 7 + MySQL 8.0 service 加进 agent-ci（pytest 0 skip 守卫），并修幂等回放归属与情景抽取边界（不关闭 BACKLOG 条目）。S1.70 夜间维护修回放真相（失败/取消不再回成 done，`agent_run.error_code` + v2.25 迁移）、流式已吐字不重试与 Redis 坏 payload 清 processing（不关闭 BACKLOG 条目）。S1.71 夜间维护收口审计候选 B6 导出全量（`/export` 不截断 + App 逐范围导出）、B7 管理端 limit 对齐与队列 Infinity 坏 payload（不关闭 BACKLOG 条目）。S1.72 夜间维护收口 `pet_id` 统一归一（13 query + Form + Chat body、回显 `null`、非法 422）、`v2.25` 迁移可重放（`information_schema` + 动态 DDL 守卫 + 真库两态重放）与审计 P1 错误语义（usage `days` 窗口、backend 身份下游故障 502、未处理异常 JSON 500 + `x-request-id`）（不关闭 BACKLOG 条目）。S1.73 夜间维护收口管理端 `user_id` / `q` 入参边界（5 必填 + 1 可选入口、`q` 字面 LIKE）、非规范会话路径 404 与 `list_messages` limit 边界、`AdminRunOut.error_code` 透出与管理端运行轨迹错误码标签（真机 Edge 5 图），并纠偏 `/healthz`、`/readyz`、`ProfileOut.user_id`、versions `total`、死信回放 `attempt=1` 等文档漂移（不关闭 BACKLOG 条目）。S1.74 夜间维护收口幂等首请求并发原子性（单事务占位 + 唯一键败者回滚回放不写消息/计数 + 失败回收新建 0 消息空会话）、显式会话同 key 重试先回放，以及 `/agent/chat` 非规范 `session_id` 两端统一规范新建（spec v1.35 / I74，不关闭 BACKLOG 条目）。S1.75 夜间维护收口审计留存两项——管理端 failed run 错误码标签真栈 e2e 回归（`stub_llm [stub:fail]` 注入 401 + `admin-run-error-code.spec.ts` 2 例）与真机 Edge 5 图验收、`q` 极端 Unicode 跨仓储 NFC+casefold 对拍（memory/MySQL 同口径，移除 `LIKE`/`ESCAPE`），并新收口 `Last-Event-ID` 非 ASCII 游标与文档路径 id 规范化两个 500 边界（spec v1.36 / I75 / I76，不关闭 BACKLOG 条目）。S1.76 夜间维护对主键类字符串入参做专项审计并收口三类边界：`run_id` 事件路径与 `episode_id` 删除路径仅规范正 BIGINT（非规范 404，不再空流/500/折叠误删），长期事实键两端精确匹配（MySQL `CAST(... AS BINARY)`）与统一排序、历史非规范键隐藏且被规范 upsert 自愈（spec v1.37 / 4.1.3 / I77，不关闭 BACKLOG 条目）。S1.77 夜间维护收口情景相对时间越界钳位（早于 MySQL `DATETIME` 下界统一钳到 `1000-01-01 00:00:00`，超长数字不调用 `int()`，不再抛异常或产出年份 <1000 的日期）与身份 `user_id` 统一规范（header/backend 只认规范正 BIGINT，JSON 整数归一，非法 401 且不写缓存，别名变体不可见规范数据；spec v1.38 / 4.1.4 / I78 / I79，不关闭 BACKLOG 条目）。

## 更新日志

> 按推送倒序，一条 = 一次推送：**做了什么 → 解决了什么**。`S1.x` 为开发批次；每次推送有 `v2.10-agent-<批次>` 附注标签（`git tag --list "v2.10*"`），完整证据见 `docs/reports/` 与 `docs/plans/`。

### 2027-01

- **01-01 · S1.77 夜间维护：情景相对时间越界钳位 + 身份 `user_id` 统一规范**：A 情景抽取（`extract_episodes` / `extract_episode`）的相对时间统一经 `_days_ago` / `_clamp_date` 换算，早于 MySQL `DATETIME` 下界 `1000-01-01` 时钳到 `1000-01-01 00:00:00`（`time_word` 保留原词、`summary` 保留原话），有效位数 >9 的纯数字串按 `10**9` 上限哨兵处理、不调用 `int()`，固定词 / `N 天前` / `N 周前` / `N 个月前` / 中文数字均不再抛 `OverflowError` / `ValueError` 或产出年份 <1000 的日期，越界情景可写 memory 与 MySQL、列出、导出、评分与格式化；B `IdentityResolver` 的 `auth_mode=header`（`X-User-Id`）与 `auth_mode=backend`（`/auth/current` 的 `data.id`）共用 `_canonical_user_id`，只认规范正 BIGINT（JSON 整数仅非 `bool` 正 64 位有符号，`1001` 与 `"1001"` 等价 `"1001"`），非法/缺失/非对象响应一律 `401 unauthorized`（`x-user-role: admin` 也不放行），在路由/仓储/限流/审计前拦下、不写身份缓存，身份别名变体不可见规范用户数据。→ 收口相对时间越界与身份规范化两处边界（spec v1.38 / 4.1.4 / I78 / I79，不关闭 BACKLOG 条目）；pytest **900 passed + 2 skipped**（开真 MySQL 8.0.29 DSN、未开 Redis，收集 902；skip = 2×Redis）/ **846 passed + 4 skipped**（未开 DSN/Redis，收集 850；skip = 2×Redis + 1×DSN + 1×MySQL `pet_id` 变体）、定向 `test_s177_audit.py` memory 94 passed / 真 MySQL 97 passed、`ruff check .` 全绿、文档守卫 7 组 + `test_docs_consistency.py` 39 passed、`mvn test` 36 例 exit 0（Java 未改回归）、App / 管理端未改未跑、无 UI 改动（不涉及真机测试）；顺手订正根 README 的 SQL 迁移范围至 `v2.25`（`docs/reports/2027-01-01-s1.77-night-audit.md`）。

### 2026-12

- **12-31 · S1.76 夜间维护：主键 / 事实键边界收口（run_id、episode_id、fact key）**：A `GET /agent/runs/{run_id}/events`（含 `follow=1`、`after`、`Last-Event-ID`）只认规范正 BIGINT（1–19 位 ASCII 十进制、无前导零、≤BIGINT），非规范在路由入口 404，不再 memory 空流 / MySQL `int()` 500，仓储 `get_run`/`follow_events` 同守卫；B `DELETE /agent/memory/me/episodes/{episode_id}` 同口径，非规范不再被 `int()` 折叠误删；C 事实键统一 `[a-z][a-z0-9_.-]{0,63}`（点号沿用既有聚合键），写非规范抛 `ValueError`、读/删非规范视作不存在，MySQL 改 `CAST(... AS BINARY)` 精确匹配、`ON DUPLICATE KEY UPDATE fact_key=new.fact_key` 自愈历史键，列表两端共用 `sort_memory_facts`（confidence DESC → update_time DESC → key 码点序 ASC → pet_id ASC）并隐藏非规范键。→ 收口 S1.75 后的主键/事实键专项审计（spec v1.37 4.1.3 / I77）；pytest **803 passed + 2 skipped**（开真 MySQL 8.0.29 DSN、未开 Redis，收集 805）/ **752 passed + 4 skipped**（未开 DSN/Redis，收集 756；skip = 2×Redis + 1×DSN + 1×MySQL `pet_id` 变体）、定向 `test_s176_id_boundaries.py test_memory_api.py` 真 MySQL 90 passed、`ruff check .` 全绿、文档守卫 7 组 + `test_docs_consistency.py` 39 passed、`mvn test` 36 例 exit 0（Java 未改回归）、App 未改未跑、无 UI 改动（不涉及真机测试）。
- **12-30 · S1.75 夜间维护：错误码标签真栈 e2e + `q` 极端 Unicode 跨仓储对拍 + `Last-Event-ID`/文档 id 边界**：A `stub_llm` 识别消息内 `[stub:fail]` 注入 401（`model_error` / `接口 401`），新增真栈 `e2e/admin-run-error-code.spec.ts` 2 例（failed run 标题危险色 `错误码 model_error` 标签 + 展开错误详情、成功 run 无标签负向对照），真栈定向连续两次 `2 passed`（22.6s / 17.8s），并用 computer-use 在真实 Edge 窗口实点 5 图；B 管理端会话 `q` 统一 `session_title_matches`（NFC + `casefold()` 字面子串），MySQL 移除 `LIKE`/`ESCAPE` 改取候选后 Python 过滤、`total=len(filtered)` 再分页，memory/MySQL 极端 Unicode 契约与 HTTP 对拍（I75）；C `Last-Event-ID` 仅接受 1–19 位 ASCII 十进制且 ≤BIGINT（`²`/阿拉伯-印度/全角/空白/符号一律按 0，`?after=` 始终优先），文档 GET/DELETE 非规范路径 id 统一 404（仅规范 ASCII 正整数，不再 500/前导零命中，I76），新增 `test_s175_boundaries.py` 7 函数 53 节点 + 契约/HTTP 补充。→ 收口 S1.73 审计留存两项并新收口两个 500 边界；spec v1.36（I70/I75/I76、4.1.2、6.6、§9）；pytest **731 passed, 0 skipped**（开 Redis DB 15 + 临时 MySQL 库）/ **684 passed + 4 skipped**（未开 DSN/Redis，收集 688）、`ruff check .` 全绿、文档守卫 7 组 + 39 测、`mvn test` 36、App `vue-tsc -b` 0 + 278 tests + build 0、e2e 定向 2 passed + 真机 Edge 5 图（`docs/reports/2026-12-30-s1.75-q-unicode-boundary.md`）。
- **12-29 · S1.74 夜间维护：幂等首请求原子性 + 显式会话重试先回放 + 失败回收空会话 + 非规范 `session_id` 两端统一**：仓储新增 `RunStart`、`canonical_session_id`、`acquire_session`、`discard_session_if_empty`、`start_run_with_message`；MySQL 单事务完成会话行锁/计数、首条 user message 与 run 写入，唯一键冲突败者整体回滚（不写多余消息/计数）后回查赢家回放，memory 单事件循环等价原子；runner 在取会话前无条件按 `(user_id, idempotency_key)` 查重回放（显式带他人/不存在/非规范 `session_id` 的同 key 重试也只回放本人旧 run），首次请求原子落库，失败/未命中时回收仅本次新建的 0 消息空会话；`/agent/chat` 非规范 `session_id` 两端统一视为未带会话、按 `new_id()` 新建规范数字 id（MySQL 原行为，memory 对齐），显式他人规范会话仍 403。→ 收口 audit-replay #1 并发残留与 S1.73 非规范会话语义差异，spec v1.35（4.1.2 / 4.2 / I59 / I69 / I74 / §9）；pytest **670 passed, 0 skipped**（开 Redis DB 15 + 临时 MySQL 库）/ **629 passed + 4 skipped**（未开 DSN/Redis）、ruff 全绿、文档守卫 7 组 + 39 测、仅改 `backend-agent`（`mvn`/App/管理端/evals/冒烟未改未复跑）、无 UI 改动（不涉及真机测试）（`docs/reports/2026-12-29-s1.74-idempotency.md`）。
- **12-28 · S1.73 夜间维护：管理端入参边界 + 非规范会话路径/limit + `AdminRunOut.error_code` 透出 + 文档纠偏**：管理端 `user_id` 5 个必填入口 + `admin/sessions` 可选入口统一归一（新 `AdminUserIdQuery`/`AdminFilterUserIdQuery`：strip、1..BIGINT ASCII 十进制、规范 `str(int)`；非法/`0` → 422；可选缺省/纯空白不筛）；`admin/sessions?q=` 改字面 LIKE 子串（trim、纯空白不筛、MySQL `ESCAPE '!'` 转义 `!` `%` `_`、`\` 字面、memory 同语义）；`AdminRunOut.error_code` 全链路透出（`list_runs` SELECT 9 列、`RunDetail`/`AdminRunOut`、路由映射），管理端 `AdminRun` 增可选 `error_code` 并在会话详情 failed/cancelled 运行标题渲染「错误码 xxx」标签；MySQL 非规范 `session_id` 路径统一 `_session_pk` → 404（App 消息 + admin 详情，不再 500；`/agent/chat` 非规范值最小防御不再 500，两端语义差异记为风险）；`list_messages(limit<=0)` 两端统一 `[]`（App HTTP limit 仍 1..200）；spec v1.34 纠偏 `/healthz` `model_source`/`auth_mode`、`/readyz` 模型口径、`ProfileOut.user_id`、versions `total`、死信回放 `attempt=1` 等并新增 I69–I73。→ 收口审计候选 F3/F4/F5/audit #2/audit-replay #3 与文档漂移；pytest **656 passed, 0 skipped**（开 Redis DB 15 + 临时 MySQL 库）/ **620 passed + 4 skipped**（未开 DSN/Redis）、ruff 全绿、evals 69 全 PASS、文档守卫 7 组 + 39 测、`mvn test` 36、管理端 `vue-tsc -b` 0 + build 0、真机 Edge 5 图、App 未改未跑（`docs/reports/2026-12-28-s1.73-boundary-errorcode.md`）。
- **12-27 · S1.72 夜间维护：`pet_id` 边界统一 + v2.25 可重放 + P1 错误语义**：`pet_id` 全入口统一归一（新 `app/api/params.py`：空/空白/`0`→未指定，≤32 位 ASCII 十进制且 ≤BIGINT 上限规范为 `str(int)`，非法 422 且在进仓储前拦下，13 个 query + 1 个 Form + Chat body 接入；回显空/`0`→`null`、前导零规范、历史脏值原样回显不 500）；`v2.25` 迁移改 `information_schema.COLUMNS` + `PREPARE/EXECUTE` 幂等加列、`SqlSchemaConsistencyTest` 增可重放守卫与负控（旧 8 测保留）、真 MySQL 8.0.29 pre-v2.25 首跑加列保数据 / 二跑 no-op / init 全量库两次 no-op；P1 错误语义：memory `usage_summary` 应用 `days` 的 `since` 窗口、`auth_mode=backend` 的 `/auth/current` 下游故障 502 `backend_error`（不再 400 `invalid_request`）、未处理异常 JSON 500 `internal_error` + `x-request-id`（不再 text/plain）。→ `pet_id` 边界与迁移可重放两处 S1.71 遗留闭合，审计 P1 错误语义收口；pytest 630 passed, 0 skipped（开 Redis DB 15 + 临时 MySQL 库）/ 607 passed + 4 skipped（未开 DSN/Redis）、ruff 全绿、文档守卫 7 组、mvn 36、App 未改未跑、无 UI 改动（不涉及真机测试）（`docs/reports/2026-12-27-s1.72-boundary-sql-p1.md`）。
- **12-26 · S1.71 夜间维护：导出全量 + 管理端 limit 对齐 + 队列 Infinity 收口**：`GET /agent/memory/me/export` 的 facts / episodes 不再截断 200 条（仓储 `limit=None` 不拼 `LIMIT`）；App「导出」按 scopes 逐范围调 `/export`（不再 `facts?limit=200`），加载仍单次 `facts?limit=50`；`admin/sessions.page_size` 默认 20→10、`admin/profile/versions.limit` 上限 50→20，spec 补 admin memory limit、graph 默认 3/3、会话详情 200 条；Redis 队列 `attempt` / `redrives` 非有限数（`Infinity` / `1e400`）的 `OverflowError` 六入口统一按坏 payload 收口（`_PARSE_ERRORS`）。→ 审计候选 B6 / B7 与 Redis 坏 payload 窄口闭合；pytest 575 passed, 0 skipped（开 Redis DB 15 + 临时 MySQL 库）/ 553 passed + 3 skipped（未开 DSN/Redis）、ruff 全绿、文档守卫 7 组、mvn 35、App 40 files / 278 tests + vue-tsc 0 + build 0、e2e 32 passed、真机 3 图（`docs/reports/2026-12-26-s1.71-export-limit-align.md`）。
- **12-25 · S1.70 夜间维护：回放真相 + 流式不重复 + 队列坏消息收口**：`agent_run` 加 `error_code`（迁移 v2.25）——`_finish_failed` / 取消 / janitor 写码，`from_db` 回放与 `follow=1` 收口共用 `terminal.py`，失败/取消回 `error`（`retryable` 与首次一致，取消可重试）、只有成功才 `done`；日志缺终止事件按库内终态补发且不写日志，`RunTimeout.retryable=True`；流式 LLM 一旦已向下游吐过 `delta`，断流/超时/降级不再重试（`ModelError` 如实报错）；Redis 坏 payload 进死信后从 `:processing` 移除。→ S1.69 报告 §4 的 B2b/B3/B4/B5 闭合；pytest 534 passed + 3 skipped（未开 DSN/Redis）、ruff 全绿、文档守卫 7 组、mvn 35、无 UI 改动（不涉及真机测试）。
- **12-24 · S1.69 夜间维护：agent-ci 真依赖 + 幂等回放归属 + 情景抽取边界**：`agent-ci` 起 `redis:7-alpine` / `mysql:8.0` service，用 `init.sql` 建库并注入 `PET_AGENT_TEST_REDIS_URL` / `PET_AGENT_TEST_MYSQL_DSN`，pytest 后 `grep skipped` 守卫；幂等顺序重试不再先建 0 消息空会话，`from_db` 的 `answer` 不再借用后一轮，竞态败者按 `run.session_id` 回放；情景抽取问句误杀 / 无标点时间词 / 多位数 N 天前 / 周月词 / 非数字 `episode_id` 404 边界加固。→ 3 条真依赖 skip + 18 条 MySQL 变体从 CI skip 变真跑；pytest 503 passed + 3 skipped（未开依赖）/ 523 passed, 0 skipped（全开）、ruff 全绿、文档守卫 7 组、无 UI 改动。首轮 agent-ci run 59 因 MySQL service `options` 传入 `--default-authentication-plugin` 被 `docker create` 判未知 flag（exit 125）而 failed；改 MySQL 8 默认 `caching_sha2_password` + `requirements.txt` 增 `cryptography==51.0.1` 后 **run 60 success**（`51608758847`；check 13 步全 success 含 `Unit tests (real Redis + MySQL)` 0 skip 守卫，image `Build image` success）。
- **12-23 · S1.68 情景 `source_index` + 真机迁移契约 + S1.67 e2e 回归**：情景同消息同类型多次发生各记一条（`source_index` 从 0 起、四元幂等键、≤5 按总候选计数，迁移 v2.24）；临时 MySQL 真机演练 v2.23→v2.24 并跑 DSN 契约；新增 `app-memory-s1.67.spec.ts` 两条 Playwright 回归（我的记忆聚合单请求 + 导出 limit=200；同消息多情景）。→ C1 残留「同类型只留首条」闭合，S1.67 的记忆改动有 e2e 守护；pytest 498 passed + 3 skipped（带临时 MySQL DSN 516 passed + 2 skipped）、e2e 32 passed、App 277 tests、mvn 34。
- **12-22 · S1.67 夜间维护三刀（B7 / C1 / B5）**：`GET /agent/memory/me/facts` 全范围聚合 + App「我的记忆」单请求（N+1 消除）；情景记忆同消息多事件（切片 / 时间锚点继承 / 否定只跳片段 / ≤5 条，唯一键升 `(user_id, source_message_id, kind)`，迁移 v2.23）；最小 OpenTelemetry trace（`agent.run` → `agent.llm.call` / `agent.tool.call`，4 个 `PET_AGENT_OTEL_*` 配置，日志带 `trace_id` / `span_id`，默认不导出）。→ B5 / B7 / C1 三处「待办」清零；pytest 494 passed + 3 skipped，App 277 tests，真机 7 图。
- **12-21 · S1.64–S1.66 管理端无障碍第二批次**：6 个带参详情路由入真实 AX 审计；弹窗 / 抽屉可访问名、初始焦点、Tab 圈闭、Esc 回焦、表单错误播报；页面级 `div @click` 键盘化与图表数据摘要；桩补管理端 seed。→ 读屏 / 键盘用户能走完管理端详情与弹窗；修 Vite 配置被 `vite.config.js` 遮蔽导致的 e2e 偶发 reload，全量 e2e 30 passed。
- **12-20 · S1.63 管理端无障碍第一刀**：外壳 / 路由标题 / 可访问名 + 22 条无参路由自动审计。→ 管理端无障碍有了基线和回归断言。
- **12-19 · S1.62 e2e-ci 首跑验收**：Actions 首跑 success（3m14s）+ 文档观察项清零。→ e2e 门禁在 CI 真正落地。
- **12-18 · S1.59–S1.61 语义树 e2e + 文档守卫**：可访问性语义树断言、e2e 接入 CI、`check_docs_consistency.py` 7 项检查。→ 无障碍与文档一致性都有自动门禁。
- **12-17 · S1.57 开关管理端 + App 门控**：管理端功能开关配置页；App 读 `/agent/features`，门控「我的记忆」入口与路由（失败关闭）。→ D5 第五刀。
- **12-17 · S1.58 服务端开关消费**：`decide()` + 记忆三开关分流；真机库 v2.18→v2.22（30 表）。→ D5 收尾，可按渠道 / 地域 / 设备定向放量。
- **12-10 · S1.56 通用功能开关**：求值内核（key / 百分比 / 渠道 / 地域 / 设备）+ 管理端配置 + v2.22 迁移。
- **12-09 · S1.55 补 e2e**：我的记忆 + 模型配置的浏览器 e2e。
- **12-08 · S1.54 collation 统一**：v2.21 逐表 `CONVERT` + 建表显式 `COLLATE` + 静态守卫禁 0900。→ 5 张历史表 collation 混用清零。
- **12-07 · S1.53 init.sql 合并**：v2.10–v2.20 合并进 `init.sql`，清 SQL 卫生债。→ 新库一份初始化脚本就够。
- **12-06 · S1.52 done 暴露提示词版本**：`done` 带 `prompt_version` / `prompt_canary`，回放不重新分桶。→ D5 第三刀。
- **12-05 · S1.51 e2e 环境隔离**：桩模型不再被本机模型配置顶掉。→ e2e 结果可重复。
- **12-04 · S1.50 管理端消息 meta**：会话详情展示 `prompt_version` / `canary` / `model` / `route`；修 MySQL 只读六列。→ D6 收尾，真库能读出 meta。
- **12-03 · S1.49 暗色对比度审计**：暗色 689 对前后景扫描 + 19 处修复；亮 632 / 暗 689 对违例 0。→ D10 第五刀。
- **12-02 · S1.48 跨副本熔断共享**：Redis 共享熔断状态 + fail-open。→ 多副本熔断一致。
- **12-01 · S1.47 质量门禁进 CI**：App 单测 / 管理端构建 / Java 单测按目录触发。

### 2026-11

- **11-30 · S1.46 提示词灰度热配置**：管理端「提示词灰度」页 + GET/PUT，5s 内多副本收敛。→ 不用重启即可调比例。
- **11-29 · S1.45 提示词灰度**：`sha256(user_id) % 100` 稳定分桶 + 失败关闭，`prompt_canary` 进 meta / 日志。→ 可灰度、可回滚。
- **11-28 · S1.44 对比度审计**：静态扫描 53 个 `.vue` / 617 对前后景，50 条违规全修 → 0。→ D10 第四刀。
- **11-27 · S1.43 死信告警**：越阈值 WARN + `/metrics` 的 `dlq_depth` / `dlq_alerts_total`。→ 队列积压能告警。
- **11-26 · S1.42 表单播报与热点卡片**：6 个表单错误 `role=alert` + `aria-invalid` + 焦点落首错；滑动卡改 RouterLink、hover / focus 暂停。→ D10 第三刀。
- **11-24 · S1.41 桌宠形象与右键菜单**：按宠物类型选橘猫 / 柴犬 / 奶油兔 + 8 项动作菜单（右键 / 长按 / 键盘）。→ 桌宠可玩、可键盘操作。
- **11-24 · S1.40 路由标题与卡片键盘**：31 个具名路由 `document.title`；帖子 / 记录卡片改 RouterLink；图片 alt、纯图标 aria-label。→ D10 第二刀。
- **11-23 · S1.39 导航 / 提示 / 设置页无障碍**：底部导航改按钮 + `aria-current`、Toast 播报、switch 语义、弹窗焦点圈闭、focus-visible、reduced-motion。→ D10 第一刀。
- **11-22 · S1.38 备份恢复演练**：backup / verify / drill 一条命令（mysqldump + Redis RDB + sha256 + 临时库逐表比对）。→ 备份可校验、可恢复。
- **11-21 · S1.37 按模型分账**：usage 增 `by_model` 与 `cost_usd`（单价可配，未配为 null）。→ 成本可归因。
- **11-21 · S1.36 错误码三语化**：14 个 `error.code` → 三语映射 + `retry_after_s` 秒数。→ 错误提示可读、可重试。
- **11-20 · S1.35 对话页无障碍**：`role=status` 播报、`aria-busy`、错误 `role=alert`、历史面板 dialog + Tab 圈闭 + Esc + 回焦。→ 读屏可感知回复与错误。
- **11-19 · S1.34 情景记忆**：`memory_episode` 抽取 10 类事件（洗澡 / 驱虫 / 疫苗…）+ 召回 + API + 导出 v2。→「上次洗澡是什么时候」能答。
- **11-18 · S1.33 模型配置**：管理端统一模型配置（HMAC 加密、热切换、Key 只写不读）。→ 管理员不用改 env 就能换模型。
- **11-18 · S1.32 浏览器 e2e**：`e2e-stack.ps1` 一条命令起停 5 个进程，Playwright + Edge 三条真实链路。→ 关键链路有真浏览器回归。
- **11-17 · S1.31 容量上限**：30–150 并发分级压测（每档 300 请求）；140 并发 P95 2994ms 达标。→ 知道单实例能扛多少。
- **11-17 · S1.30 我的记忆**：App 个人中心「我的记忆」：范围筛选、单条删除（二次确认）、导出 JSON。→ 记忆有了用户入口。
- **11-16 · S1.29 容量基线**：SSE 压测脚本 + 1 / 5 / 10 / 20 并发实测。
- **11-15 · S1.28 提示词版本化**：`SYSTEM_PROMPT` 搬进版本登记表 + 冻结 sha256，meta / 日志带 `prompt_version`。→ 原地改正文即测红，风格变化可追溯。
- **11-15 · S1.27 记忆评测**：memory 套件 2→48 条，修 5 类抽取缺陷（问句当名字、过敏值吞副词等）。→ 记忆抽取 48/48。
- **11-14 · S1.26 CI 修复**：docker build 上下文写重（working-directory 后又拼 backend-agent）。→ 34/34 红 → 运行 #35 两个 job 全绿（53s）。
- **11-14 · S1.25 引用回跳**：`citation.locator` 改 App 内路由，新增 `search_posts`；健康引用跳日期并高亮。→ 帖子 / 健康引用可点回原记录。
- **11-14 · S1.24 僵尸 run 收敛**：启动收尸 + 每 60s 巡检（开始 > 15 分钟），条件更新。→ `kill -9` 后 run 不再永远 `running`。
- **11-14 · S1.23 断线自动重连**：run 生命周期与连接解耦（`follow=1` 挂到终态），App 按 `[3s,3s,6s]` 续传。→ 断网不重发、不重复、不丢消息。
- **11-08 · S1.22 桌宠引擎**：照 dsh-pet 源码重写编排 / 物理 / 状态机（29 段动画、13 种道具、弹簧拖拽）。→ 桌宠行为顺滑统一。
- **11-08 · S1.21 图片生成桌宠**：浏览器内抠背景 / 量化 / Sobel 描边，上传自己的图变桌宠。→ 可自定义桌宠形象，图像不出本机。
- **11-08 · S1.20 桌宠 v2**：分层角色 + 部件动画 + 视线跟随。→ 桌宠更生动。
- **11-08 · S1.19 退避重试 / 多副本 / 桌宠 A**：失败消息指数退避重投；双副本冒烟 8/8；`derivePetMood` 五态桌宠。→ 失败可重投、多副本验证、桌宠上线。
- **11-08 · S1.18 宠物画像**：`profile_snapshot` 版本化 + 确定性 builder + 管理端画像页。→ 画像可 diff，`stale` 显式提示。
- **11-08 · S1.17 运维与图谱**：管理端队列 / 记忆 / 图谱三页。
- **11-08 · S1.16 运维与数据自主**：在途巡检、`/metrics`、记忆删除 / 导出。
- **11-07 · 卫生债 E1–E13**：验证码随机化、管理端类型门禁、广播已读独立表、排序白名单、真实 HTTP 状态码、仪表盘聚合、数据库口令移出仓库、违规管理 / 用户增改 / 话题列 / 前端类型。→ 原项目 13 条卫生债清零。
- **11-07 · A3 文档问答 RAG**：`doc_file` / `doc_chunk`、解析 / 切分 / 嵌入、`search_docs`、`citation.kind=doc`。→ 上传疫苗本 / 体检报告后回答带引用可回跳。
- **11-07 · A2 历史会话**：App 历史会话列表与切换面板。
- **11-07 · A1 真实模型冒烟**：L1 首 token / L2 工具 / usage 一致 13 例。→ 真 key 下链路可用。
- **11-07 · S1.9 旁路任务队列**：TaskQueue（内存 / Redis）+ 启动补偿 + 死信重放 + 现场接口。→ 记忆抽取 / 审计移出响应路径，崩溃不丢任务。
- **11-07 · S1.8 韧性**：真机 MySQL / Redis 存储、用户维度幂等键、LLM / 后端双熔断。→ 重试只执行一次，依赖故障有兜底。
- **11-07 · S1.7 会话工作台**：管理端会话列表 / 详情（对话流、运行轨迹、长期记忆、全局用量）。→ 管理员能看「这个账号记住了什么、这轮跑了什么」。
- **11-07 · S1.6 工程基线**：单行 JSON 日志 + `x-request-id`、`/readyz`、依赖锁定、非 root 镜像、CI；配额 / 事件总线 / 长期记忆 / 用量。→ 可观测可复现，滥用与重复计费有闸。
- **11-07 · S1.5 分层 Agent Runtime**：规则路由 → L1 直答 / L2 ReAct / L3 规划；SSE 五事件 + `id:` 续传；工具网关六道防线；App 全屏对话页。→ 对话从 demo 变可演进架构：寒暄不花 token，查数据才走工具，身份只认 token。

### 2026-05 ~ 2026-07（v1.0 → v2.9）

- **07-18 · v2.9**：三语 i18n（16 个页面）+ 深色模式（localStorage 持久化）+ BigInt 精度修复。→ 多语言与暗色可切换。
- **06-28 · v2.8**：前后端联调修复（topic_follow、评论 / 记录点赞接口、BigInt 精度、null 判空；NewLog / NewTopic / CreatePost 拆分）。→ 社区发帖与记录链路可用。
- **06-03 · v2.7**：`utils/format.ts` 全局日期格式化；通知详情弹窗；首页提醒日期修复。→ 日期显示统一。
- **06-03 · v2.6**：通知发布 / 取消 / 编辑 / 删除、用户端未读红点 / 详情 / 已读、广播（user_id=0）、搜索筛选修复、Element Plus 中文。→ 通知闭环、筛选恢复。
- **06-03 · v2.5**：Web 宠物页去假数据接真实 API；App hero 卡片 / 类型选择 / 分组表单；JS 大数精度全局修复。→ 宠物管理可用。
- **06-03 · v2.4**：COS 路径分类、上传魔数校验 + category、4 个页面接 COS 上传、App 头像 updateAvatar。→ 上传全链路可用。
- **06-03 · v2.2-app / v2.3**：果冻动画与玻璃态 UI（12 个常驻动效、三层玻璃、jelly 按钮、胶囊底部导航）。→ App 视觉升级。
- **06-03 · v2.2**：管理端 11 个新页面 + charts / common 组件库 + 胶囊侧边栏；修 QueryWrapper 字段名（驼峰→下划线）、Long→JSON 精度。→ 管理端页面齐、列表与大数正确。
- **06-03 · v2.1**：controller / service 按 user、admin 重构；8 个管理端 Controller + Dashboard；新建 `pet-lumina-web`。→ 管理后台从零到有。
- **06-02 · v2.0**：Spring Boot 后端 12 Controller / 55 接口、Sa-Token 认证、MySQL 建表 + 种子、前端 API 层 + 20+ 页面接真实 API。→ 摆脱 Mock。
- **05-01 · v1.0**：Vue 3 + Vite + TS 初始化、Tailwind MD3 设计系统、7 大模块移动端页面（Mock）、GitHub Pages 部署、HBuilder 适配。→ 可演示的 App 骨架。

---

<div align="center">
  <p>内部项目 | 持续迭代中</p>
</div>
