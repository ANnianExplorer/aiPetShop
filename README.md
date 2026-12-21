<div align="center">

# PetLumina - 宠物生活管理平台

<p align="center">
  <img src="https://img.shields.io/badge/Vue-3.5-4FC08D.svg" alt="Vue 3" />
  <img src="https://img.shields.io/badge/Spring_Boot-2.7-6DB33F.svg" alt="Spring Boot" />
  <img src="https://img.shields.io/badge/Vite-6.0-646CFF.svg" alt="Vite" />
  <img src="https://img.shields.io/badge/TypeScript-5.7-blue.svg" alt="TypeScript" />
  <img src="https://img.shields.io/badge/Tailwind_CSS-4.3-38B2AC.svg" alt="Tailwind CSS" />
  <img src="https://img.shields.io/badge/Element_Plus-2.8-409EFF.svg" alt="Element Plus" />
  <img src="https://img.shields.io/badge/Vant-4.9-07C160.svg" alt="Vant" />
  <img src="https://img.shields.io/badge/MyBatis--Plus-3.5-red.svg" alt="MyBatis-Plus" />
  <img src="https://img.shields.io/badge/Sa--Token-1.39-orange.svg" alt="Sa-Token" />
  <img src="https://img.shields.io/badge/ECharts-5.5-AA344D.svg" alt="ECharts" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB.svg" alt="Python" />
  <img src="https://img.shields.io/badge/FastAPI-0.162-009688.svg" alt="FastAPI" />
  <img src="https://img.shields.io/badge/LangGraph-1.2-1C3C3C.svg" alt="LangGraph" />
  <a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/agent-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/agent-ci.yml/badge.svg" alt="agent-ci" /></a>
  <a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/app-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/app-ci.yml/badge.svg" alt="app-ci" /></a>
  <a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/web-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/web-ci.yml/badge.svg" alt="web-ci" /></a>
  <a href="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/backend-ci.yml"><img src="https://github.com/ANnianExplorer/aiPetShop/actions/workflows/backend-ci.yml/badge.svg" alt="backend-ci" /></a>
</p>

**四端架构：移动端 App + Web 管理后台 + 后端服务 + AI Agent 运行时**

</div>

## 项目概述

PetLumina 是一个面向宠物主人的智能生活管理与社区互动平台，采用四端分离架构：

| 端 | 路径 | 技术栈 | 说明 |
|---|---|---|---|
| **移动端 App** | `pet-lumina-app/` | Vue 3.5 + Vant 4 + Tailwind CSS 3 + Pinia | 宠物主人使用的移动 Web App |
| **Web 管理后台** | `pet-lumina-web/` | Vue 3.5 + Element Plus 2.8 + ECharts 5 + Tailwind CSS 4 | 管理员使用的 Web 后台 |
| **后端服务** | `backend/` | Spring Boot 2.7 + MyBatis-Plus 3.5 + Sa-Token 1.39 + Redis | 业务真源：RESTful API + 数据库 |
| **AI Agent 运行时** | `backend-agent/` | Python 3.12 + FastAPI + LangGraph 1.2 | 对话编排、工具调用、长期记忆、旁路任务 |

> Agent 不直接读业务表：它带着用户的 `satoken` 调 `backend/` 的 `/api/v1`，权限模型只有一份。
> 设计与决策记录见 [`docs/`](./docs/README.md)（ADR / SPEC / SDD / REPORT 四类文档）。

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

### 移动端 App (pet-lumina-app)

| 模块 | 能力说明 |
|---|---|
| **首页仪表盘** | 宠物状态 Bento 卡片、今日提醒、社区动态流、未读通知红点 |
| **宠物管理** | 宠物档案详情、头像上传、健康评分、喂食记录、健康记录列表 |
| **生活记录** | 图文记录宠物日常、标签分类、图片轮播、分享功能 |
| **宠物社区** | 话题浏览与发布、帖子详情、评论互动、点赞收藏、用户关注 |
| **健康管理** | 健康数据录入、周度指标追踪、健康计划制定、趋势可视化 |
| **日程提醒** | 提醒创建与管理、通知中心、通知详情查看、已读/未读状态 |
| **个人中心** | 用户资料编辑、头像 COS 上传、宠物档案管理、账号安全设置 |
| **认证系统** | 登录、注册、密码重置、验证码校验 |
| **UI 交互** | 果冻动画、玻璃态面板、胶囊导航栏、卡片悬浮/呼吸/脉动常驻动效 |
| **AI 对话** | 首页「问 Lumina」入口 → 全屏对话页：SSE 流式输出、工具调用提示、引用可点回原记录、断线按游标续传 |

### Web 管理后台 (pet-lumina-web)

| 模块 | 能力说明 |
|---|---|
| **数据概览** | 用户/宠物/帖子统计、活跃趋势折线图、宠物类型分布饼图、热门帖子/话题 |
| **用户管理** | 搜索筛选、角色/状态过滤、查看详情(宠物+帖子)、禁用/启用、新增/编辑用户 |
| **宠物管理** | 全局宠物列表、搜索筛选、添加/编辑宠物、宠物详情(健康记录+主人信息)、删除 |
| **帖子管理** | 帖子列表、作者筛选、帖子详情(真实数据)、审核控制台、删除 |
| **评论管理** | 评论列表、评论者信息、搜索、删除 |
| **生活记录** | 记录列表、类型筛选、搜索、删除 |
| **话题管理** | 话题 CRUD、类别筛选、新建/编辑对话框 |
| **健康数据** | 健康记录列表、宠物ID/心情筛选、详情抽屉(趋势图+历史表) |
| **通知管理** | 通知列表、发布/编辑/取消发布/删除、状态切换 |
| **违规管理** | 敏感词库管理、违规记录审核、添加/删除敏感词 |
| **系统设置** | 版本信息、功能开关、系统配置 |
| **个人中心** | 管理员资料、安全设置、登录历史 |
| **UI 交互** | 果冻动画、毛玻璃面板、胶囊侧边栏/导航栏、卡片悬浮效果、Element Plus 中文 |
| **会话工作台** | 全部 Agent 会话：意图/路由、每轮运行轨迹（步骤/耗时/token）、引用、账号长期记忆、全局用量趋势 |

### 后端 API (backend)

| 模块 | 接口数 | 说明 |
|---|---|---|
| **认证** | 6 | 登录/注册/验证码/密码重置/登出/当前用户 |
| **用户** | 6 | 资料查询/更新/头像COS上传/密码/分页列表 |
| **宠物** | 6 | CRUD + 用户宠物列表 |
| **帖子** | 7 | CRUD + 点赞/收藏 + 作者筛选 |
| **评论** | 3 | 添加/删除/分页列表 |
| **话题** | 7 | CRUD + 关注/帖子列表 |
| **关注** | 3 | 关注/粉丝/关注列表 |
| **健康** | 8 | 数据录入/计划/周报/Dashboard |
| **提醒** | 6 | CRUD + 完成状态切换 |
| **通知** | 5 | 列表/详情/未读数/标记已读/广播机制 |
| **生活记录** | 5 | CRUD + 分页列表 |
| **文件上传** | 2 | 通用上传/图片上传(含魔数校验) |
| **管理端** | 16 | 用户/宠物/帖子/评论/话题/记录/健康/通知管理 + Dashboard + 违规管理 |

### AI Agent 运行时 (backend-agent)

| 能力 | 落地方式 | 说明 |
|---|---|---|
| **三层调度** | 规则路由 → L1 直答 / L2 ReAct（≤6 步工具）/ L3 规划 | 寒暄不花 token，查数据才走工具 |
| **工具调用** | 工具网关六道防线：白名单、通道、每轮预算、参数校验、副作用隐藏、审计摘要 | 参数里出现 `user_id` 一律拒绝，身份只从 token 来 |
| **长期记忆** | `memory_fact`（事实，带置信度）+ 规则抽取 + 三态算子（ADD/UPDATE/NOOP） | 记"名字/过敏/体重"这类低风险事实，不猜 |
| **旁路任务** | `TaskQueue`（内存 / Redis 两实现）+ 死信重放 + 启动补偿 | 记忆抽取与审计写库移出响应路径，崩溃不丢 |
| **韧性** | 用户级配额（429 + `Retry-After`）、用户维度幂等键、LLM/后端双熔断 | 重试不重复执行、不重复计费 |
| **可观测** | 单行 JSON 日志 + `x-request-id` + `/readyz` 四检 + `/metrics`（HTTP/run/工具/token/队列深度/死信深度 8 组指标） | 一条请求从 `run started` 到 `run finished` 能串起来；死信越阈值可直接在 `/metrics` 告警 |
| **契约** | SSE 五事件（route/tool/delta/done/error）+ `id:` 游标续传 | 断网重连不重放已计费内容 |
| **文档问答（RAG）** | `doc_file`/`doc_chunk` + 解析（文本/PDF/OCR/视频抽帧）+ 切分/嵌入 + `search_docs` 工具 | 上传疫苗本/体检报告后，回答带 `citation.kind=doc` 可回跳；缺 OCR/ffmpeg 时明确降级并给原因 |
| **功能开关** | 按 key 的总开关 + 稳定百分比 + 渠道/地域/设备清单（文件/MySQL 双存储，管理端配置页；App 消费端门控「我的记忆」入口与路由；服务端 `decide()` 按开关分流记忆召回/写入/画像） | 运营可按渠道/地域/设备定向放量；未配置的服务端 key 用消费点默认值（记忆三开关默认开），配置后严格求值；App 未知 key、缺上下文、存储读不到、拉取失败一律关闭，客户端只读布尔 map |
| **宠物画像** | `profile_snapshot` 版本化快照 + 确定性 builder（只读 `confidence≥0.7` 的事实） | 每次事实更新后重算新版本，可 diff；`stale` 显式提示，不静默展示旧值 |
| **桌宠（H5）** | `derivePetMood` 纯函数（健康分/步数/喂食进度/未读提醒）+ 内联 SVG | 首页右下常驻，可关闭、尊重 `prefers-reduced-motion`；不编造亲密度 |
| **多副本** | 队列/事件/限流/幂等/熔断共享 MySQL+Redis（熔断需 `CIRCUIT_BACKEND=redis`） | 双副本 `multi_replica_smoke` 8/8；跨副本熔断另见 `test_circuit_shared.py`（真 Redis） |

## 技术架构

### 后端

| 技术 | 版本 | 用途 |
|---|---|---|
| Spring Boot | 2.7.18 | 核心框架 |
| MyBatis-Plus | 3.5.9 | ORM (BaseMapper + IService + 逻辑删除) |
| Sa-Token | 1.39.0 | 认证授权 (角色权限 + 路由拦截) |
| Redis + Redisson | - | 缓存 (验证码/限流/Session) |
| Jackson | 2.13.5 | JSON 序列化 (Long→String 防精度丢失 + Date 格式化) |
| 腾讯云 COS | - | 文件存储 (用户头像/宠物图片/帖子图片) |
| MySQL | 8.0+ | 数据库 |
| 雪花算法 | - | ID 生成 (Long 类型，前端需处理精度) |

### 移动端 App

| 技术 | 版本 | 用途 |
|---|---|---|
| Vue 3 | 3.5 | 核心框架 (Composition API + `<script setup>`) |
| Vite | 6.0 | 构建工具 |
| TypeScript | 5.7 | 类型系统 |
| Vant | 4.9 | 移动端 UI 组件库 |
| Tailwind CSS | 3.4 | 样式方案 (Material Design 3 色彩令牌) |
| Pinia | 2.3 | 状态管理 |
| Vue Router | 4.5 | 路由 (Hash 模式) |
| Axios | - | HTTP 请求 |
| Material Symbols | - | 图标库 |

### Web 管理后台

| 技术 | 版本 | 用途 |
|---|---|---|
| Vue 3 | 3.5 | 核心框架 |
| Vite | 6.0 | 构建工具 |
| TypeScript | 5.7 | 类型系统 |
| Element Plus | 2.8 | UI 组件库 (表格/分页/标签/弹窗) |
| Tailwind CSS | 4.3 | 样式方案 (毛玻璃效果 + 果冻动画) |
| ECharts | 5.5 | 图表 (折线图/饼图/柱状图) |
| vue-echarts | 7.0 | ECharts Vue 封装 |
| Pinia | 2.3 | 状态管理 |
| Vue Router | 4.5 | 路由 (Hash 模式) |
| Material Symbols | - | 图标库 |
| Plus Jakarta Sans + Noto Sans SC | - | 字体 |

### 通用组件库 (pet-lumina-web/src/components/)

| 组件 | 说明 |
|---|---|
| `charts/TrendLineChart` | 折线趋势图 (统一 echarts 注册 + PetLumina 主题) |
| `charts/DonutChart` | 环形饼图 |
| `charts/BarChart` | 柱状图 |
| `common/PageHeader` | 标准页面标题 |
| `common/StatCard` | 统计卡片 |
| `common/SearchBar` | 搜索栏 |

### Agent 运行时 (backend-agent)

| 技术 | 版本 | 用途 |
|---|---|---|
| Python | 3.12 | 运行时 |
| FastAPI + Uvicorn | 0.162 / 0.54 | HTTP + SSE |
| LangGraph + checkpoint | 1.2 / 4.3 | 图编排与检查点（`thread_id = run_id`） |
| httpx | 0.28 | 调用 LLM 与业务后端（共享连接池） |
| Pydantic v2 | 2.14 | 工具参数校验（`extra=forbid`） |
| aiomysql | 0.3 | 会话 / 消息 / 运行 / 记忆落库 |
| redis-py | 8.1（RESP2） | 事件存储、限流、旁路任务队列 |
| ruff | 0.17 | lint 门禁 |
| pytest + pytest-asyncio | 9.2 / 1.4 | 452 项契约测试（含真机 MySQL / Redis 契约；不带 DSN/Redis 为 449 通过 + 3 跳过，S1.62 实测；只开 MySQL DSN 为 426 通过 + 2 跳过，S1.58 历史实测、本轮未复跑） |

## 快速开始

### 环境要求

- Node.js 18+
- Java 8+
- MySQL 8.0+
- Redis 6.0+（Agent 用 Redis 5 亦可，客户端已固定 RESP2）
- Python 3.12+（仅 AI Agent 运行时需要）

### 后端启动

```bash
cd backend

# 1. 创建数据库并执行初始化脚本（全量 schema，已含 v2.10–v2.22 的表/列/索引，30 表；v2.21 仅统一排序规则）
mysql -u root -p < sql/init.sql

# 2. (可选) 导入开发种子数据
mysql -u root -p petlumina < sql/seed.sql

# 3. 配置环境变量 (COS 密钥等)
export COS_SECRET_ID=your_id
export COS_SECRET_KEY=your_key
export COS_BUCKET=your_bucket
export COS_REGION=ap-shanghai
export COS_HOST=https://your-cdn.com

# 4. 配置数据库口令（二选一，仓库里不放明文口令）
#    方式 A：环境变量
export PETLUMINA_DB_USERNAME=root
export PETLUMINA_DB_PASSWORD=your_password
#    方式 B：本地私有文件（已被 .gitignore 忽略）
cp application-local.yml.example application-local.yml   # 然后改成你的口令

# 5. 启动（工作目录必须是 backend/，否则读不到 application-local.yml）
mvn spring-boot:run
```

> 已有库升级：不要重跑 `init.sql`（`CREATE TABLE IF NOT EXISTS` 不会补列），按版本顺序执行 `sql/v2.10-agent.sql` … `sql/v2.22-agent-feature-flag.sql`；迁移脚本保留用于升级与历史追溯。全新库不需要再跑迁移。`v2.21` 会把五张历史表 `CONVERT` 到 `utf8mb4_unicode_ci`（会重建表，执行前先备份）。真机 `petlumina` 已于 2026-12-17（S1.58）完成 v2.18→v2.22 迁移：27→30 表、0 混用 collation（备份与校验见 `docs/reports/2026-12-17-s1.58-server-flag-consumption.md`）。

**种子数据账号：**

| 角色 | 手机号 | 密码 |
|---|---|---|
| 管理员 | 13800000001 | 123456 |
| 普通用户 | 13800000002 ~ 13800000007 | 123456 |

### 移动端启动

```bash
cd pet-lumina-app
npm install
npm run dev        # http://localhost:5173
```

### 管理后台启动

```bash
cd pet-lumina-web
npm install
npm run dev        # http://localhost:3000
```

### AI Agent 服务启动

```bash
cd backend-agent

# 1. 建虚拟环境并装依赖（Python 3.12）
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt      # Linux/macOS: .venv/bin/python

# 2. Agent 表已包含在 ../backend/sql/init.sql（全新库跑一次即可；已有库按根 README 的迁移顺序补）

# 3. 配置（复制后改 LLM key 与后端地址；不配 key 则只有 /healthz 可用）
cp .env.example .env

# 4. 启动（默认 :8099）
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8099
```

关键环境变量（全部带 `PET_AGENT_` 前缀，完整清单见 `backend-agent/README.md`）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `PET_AGENT_ENV` | `dev` | 生产会强制校验密钥、禁用 header 鉴权 |
| `PET_AGENT_LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` | — / — / `deepseek-chat` | OpenAI 兼容接口 |
| `PET_AGENT_BACKEND_BASE_URL` | `http://localhost:8080/api/v1` | 业务真源（透传用户 `satoken`） |
| `PET_AGENT_REPO_BACKEND` | `memory` | `memory`（重启即空）/ `mysql` |
| `PET_AGENT_EVENT_BACKEND` / `RATE_LIMIT_BACKEND` / `TASK_BACKEND` | `memory` / `memory` / `off` | 生产切 `redis` |

健康检查：`GET http://127.0.0.1:8099/healthz`（存活）与 `/readyz`（依赖就绪，含两项熔断状态）。

## 项目结构

三端业务概览：

```text
ai-PetShop/
├── backend/                         # Spring Boot 后端
│   ├── sql/                         # 数据库脚本 (init.sql 全量 schema + seed.sql + v2.10–v2.22 增量迁移)
│   └── src/main/java/com/petlumina/backend/
│       ├── annotation/              # 自定义注解 (@AuthCheck, @RateLimiter)
│       ├── aop/                     # AOP 切面 (权限校验, 限流)
│       ├── common/                  # 通用类 (BaseResponse, PageRequest, DeleteRequest)
│       ├── config/                  # 配置 (CORS, JsonConfig, MyBatis-Plus, Redis)
│       ├── constant/                # 常量 (UserConstant, CosConstant)
│       ├── controller/
│       │   ├── user/                # 用户端 API (Auth/User/Pet/Post/Comment/Topic/
│       │   │                        #   Follow/Health/Reminder/Notification/Log/File)
│       │   └── admin/               # 管理端 API (User/Pet/Post/Comment/Log/Health/
│       │                            #   Notification/Dashboard)
│       ├── service/
│       │   ├── user/                # 用户端 Service + Impl
│       │   └── admin/               # 管理端 Service + Impl
│       ├── model/
│       │   ├── entity/              # 数据库实体 (16个)
│       │   ├── dto/                 # 请求 DTO
│       │   └── vo/                  # 响应 VO
│       ├── mapper/                  # MyBatis-Plus Mapper
│       ├── manager/
│       │   ├── cos/                 # 腾讯云 COS 管理 (CosManager)
│       │   └── auth/                # Sa-Token 权限实现
│       ├── exception/               # 异常处理 (BusinessException, GlobalExceptionHandler)
│       └── utils/                   # 工具类 (ThrowUtils)
│
├── pet-lumina-app/                  # 移动端 Vue App
│   └── src/
│       ├── api/                     # 接口请求层 (12个模块)
│       ├── components/              # 业务组件 (home/community/wellness/lifelog/profile)
│       ├── composables/             # 组合函数 (useToast)
│       ├── layout/                  # 布局 (MainLayout 胶囊导航栏)
│       ├── stores/                  # Pinia 状态 (user store)
│       ├── router/                  # 路由配置 (25+ 路由)
│       ├── types/                   # TypeScript 类型定义
│       ├── utils/                   # 工具函数 (format 日期格式化)
│       └── views/                   # 页面组件 (auth/home/community/wellness/
│                                    #   lifelog/pet/profile/schedule)
│
├── pet-lumina-web/                  # 管理后台 Vue App
│   └── src/
│       ├── api/                     # 接口请求层 (12个模块)
│       ├── assets/styles/           # 全局样式 (glass-panel, jelly 动画, depth 系统)
│       ├── components/
│       │   ├── charts/              # 图表组件 (TrendLineChart, DonutChart, BarChart)
│       │   └── common/              # 通用组件 (PageHeader, StatCard, SearchBar)
│       ├── layout/                  # 布局 (Sidebar 胶囊侧边栏, Header 胶囊导航)
│       ├── stores/                  # Pinia 状态 (admin store)
│       ├── router/                  # 路由配置 (20+ 路由)
│       ├── types/                   # TypeScript 类型定义
│       ├── utils/                   # 工具函数 (format 日期格式化)
│       ├── composables/             # 组合函数 (usePagination)
│       └── views/                   # 页面组件 (dashboard/user/pet/content/
│                                    #   health/notification/topic/settings/profile/violation)
│
└── image/                           # 项目截图
    ├── app/                         # 移动端截图 (11张)
    └── web端/                       # 管理后台截图 (9张)
```

完整结构（含 Agent 运行时与文档体系）：

```text
ai-PetShop/
├── backend/                         # Spring Boot 业务真源（13 个用户端 Controller + 8 个管理端）
│   └── sql/                         # init.sql 全量 schema / seed.sql / v2.10–v2.22 增量迁移
│
├── backend-agent/                   # Python Agent 运行时
│   ├── app/
│   │   ├── api/                     # 路由 / 依赖注入 / 可观测中间件 / 应用装配
│   │   ├── graph/                   # LangGraph 图：route → prepare → agent ↔ tools
│   │   ├── runtime/                 # Runner（SSE 事件）+ 事件存储（内存 / Redis Stream）
│   │   ├── tools/                   # 工具规格 / 注册表 / 网关六道防线 / 业务客户端
│   │   ├── storage/                 # 仓储协议 + 内存实现 + MySQL 实现（同一套契约测试）
│   │   ├── memory/                  # 事实抽取规则 / 三态算子 / 记忆服务
│   │   ├── tasks/                   # 旁路任务队列（内存 / Redis）+ 消费者 + worker
│   │   ├── llm/                     # ChatModel 协议 / OpenAI 兼容实现 / 脚本化桩
│   │   ├── core/                    # 错误模型 / ID 生成 / 日志 / 熔断 / 限流 / Redis 客户端
│   │   └── domain/                  # 领域模型 / 事件 / 意图路由
│   ├── tests/                       # 452 项契约级测试 + 本地桩（Java / LLM）
│   ├── evals/                       # 69 条评测用例（routing 15 / safety 6 / memory 48）+ 三套阈值门禁
│   ├── scripts/                     # 9 个真进程冒烟脚本（含多副本）
│   ├── Dockerfile                   # 多阶段构建 + 非 root
│   └── requirements.txt             # 精确锁定（意图见 requirements.in）
│
├── docs/                            # 文档地图：ADR / SPEC / SDD / PLAN / REPORT
│   ├── adr/                         # 10 条架构决策（为什么这么选）
│   ├── spec/                        # 对外契约（HTTP/SSE 与前端 UI）
│   ├── sdd/                         # 分层与依赖规则、部署、质量属性
│   ├── plans/                       # 每一步的计划与完成情况
│   └── reports/                     # 每次交付的测试报告（贴真实输出）
│
├── .github/workflows/
│   ├── deploy.yml                   # App 构建 → GitHub Pages
│   ├── agent-ci.yml                 # Agent：ruff + pytest + evals + 镜像构建
│   ├── app-ci.yml                   # App：vue-tsc + vitest（272 例）+ build
│   ├── web-ci.yml                   # 管理端：vue-tsc + build
│   ├── backend-ci.yml               # Java：mvn test（33 例）
│   └── e2e-ci.yml                   # e2e：windows-latest + msedge（Playwright，S1.62 首跑 #1 通过）
│
├── pet-lumina-app/                  # 移动端（27 路由）
├── pet-lumina-web/                  # 管理后台（19 路由）
└── image/                           # 项目截图
```

## 质量门禁与文档

Agent 侧的验收是"可复现命令"，不是口头结论：

```powershell
cd backend-agent
# 可选：设置 DSN 后 tests/test_repository_contract.py 会额外跑一组 MySQL 契约变体
$env:PET_AGENT_TEST_MYSQL_DSN = "mysql://root:yourpwd@127.0.0.1:3306/petlumina"
# 可选：设置 Redis 后 tests/test_circuit_shared.py 会额外跑跨副本熔断真机用例（用 DB 15）
$env:PET_AGENT_TEST_REDIS_URL = "redis://127.0.0.1:6379/15"
.venv\Scripts\python -m pytest            # 两者都不设：449 passed + 3 skipped（S1.62 实测）；只开 MySQL DSN（临时库）：426 passed + 2 skipped（S1.58 历史，未复跑）；Redis 变体未复跑
.venv\Scripts\python -m evals.run         # routing 15/15、safety 6/6、memory 48/48
.venv\Scripts\python -m scripts.e2e_smoke          # 10/10（SSE / 续传 / 越权）
.venv\Scripts\python -m scripts.reconnect_smoke    # 5/5（掐线后 run 仍跑完、follow 续上不重不漏）
.venv\Scripts\python -m scripts.p1_smoke           # 9/9（配额 / 记忆 / 用量）
.venv\Scripts\python -m scripts.admin_smoke        # 6/6（管理端权限与查询）
.venv\Scripts\python -m scripts.idempotency_smoke  # 8/8（同 key 不重复执行）
.venv\Scripts\python -m scripts.tasks_smoke        # 8/8（死信重放 / 队列现场）
.venv\Scripts\python -m scripts.real_model_smoke   # 13/13（需真 key：L1 首 token / L2 工具 / usage 一致）
.venv\Scripts\ruff.exe check .            # All checks passed
```

前端：

```bash
cd pet-lumina-app && npm run build && npm test    # vue-tsc + vitest（272 例：SSE / 聊天流 / 断线重连 / 引用回跳 / 对话页无障碍 / 错误码三语 / 我的记忆 / 功能开关与入口门控 / 分类 / 提醒日期 / 桌宠引擎（编排·物理·渲染·外壳）/ 图像生成管线 / 导航·Toast·设置页无障碍 / 路由标题·卡片键盘语义 / 桌宠形象·右键动作菜单 / 表单错误播报·热点卡片键盘化 / 全站亮色与暗色对比度审计）
cd pet-lumina-web && npm run typecheck && npm run build   # 管理端 vue-tsc -b（真检查，不是空转）
cd pet-lumina-app && powershell -NoProfile -ExecutionPolicy Bypass -File scripts/e2e-stack.ps1 -RatePerMinute 1   # Playwright + 系统 Edge，30 条 e2e（S1.63 起 13 条 + S1.64–S1.66 新增 17 条；全量 30 passed / 2.8m，需 -RatePerMinute 1）

cd backend && mvn test                            # 后端单测 33 例（仪表盘/排序/验证码/用户管理/发帖话题/schema 一致性守卫 6 例）
```

以上命令现在也按目录跑在 CI 里：`agent-ci`（Agent 侧，含镜像构建）、`app-ci`（App 类型 + 单测 + 构建）、`web-ci`（管理端类型 + 构建）、`backend-ci`（Java 单测）、`e2e-ci`（Playwright + msedge，S1.60 接入；S1.62 确认 Actions 首跑 #1 success，总耗时 3m14s，匿名看不到 step 日志）；e2e 接入对应 `docs/BACKLOG.md` C9。

文档入口：[`docs/README.md`](./docs/README.md)（四类文档职责 + 索引），
面向决策的背景见 [`docs/pet-agent-architecture.md`](./docs/pet-agent-architecture.md)，
**还差什么**见 [`docs/BACKLOG.md`](./docs/BACKLOG.md)（原 42 条 + 新增 C10、D10、D11，剩 7 条：B1、C5、D1、D2、D3、D10、D11；卫生债 E1–E13 已清零；D5 已于 S1.58 收尾；D10 第六刀见 S1.59；D11 已交付第一刀（S1.63）与第二批次（S1.64–S1.66，见 `docs/reports/2026-12-21-admin-a11y-batch.md`））。

## 更新日志

### v2.10 (2026-11-08)

**AI Agent 运行时 + 管理端会话工作台**

- 新增 `backend-agent/`：Python 3.12 + FastAPI + LangGraph，独立进程（:8099），业务权限仍由 `backend/` 判定
- 对话链路：SSE 五事件（route/tool/delta/done/error）+ `id:` 游标续传；L1 直答 / L2 ReAct 分层，寒暄不花 token
- 工具网关六道防线：白名单、通道限制、每轮预算、参数校验（拒绝伪造 `user_id`）、副作用默认隐藏、审计只存摘要
- 长期记忆：规则抽取事实（名字/过敏/体重等）+ 三态算子（ADD/UPDATE/NOOP），管理端可查"这个账号记住了什么"
- 工程基线：单行 JSON 日志 + `x-request-id`、`/readyz` 四检、依赖精确锁定、多阶段非 root 镜像、CI（ruff + pytest + evals + build）
- 韧性：用户级配额（429 + `Retry-After`）、用户维度幂等键（重试只执行一次）、LLM/后端双熔断
- 旁路任务：`TaskQueue`（内存 / Redis）+ 启动补偿 + 死信重放 + 队列现场接口
- App：首页「问 Lumina」入口 + 全屏对话页（流式、工具提示、引用回跳、历史会话恢复）+ **历史会话面板**（`GET /agent/sessions`，列表切换与刷新恢复）
- 断线自动重连（S1.23）：run 的生命周期与 HTTP 连接解耦（`RunSupervisor` 托管执行 + `GET /agent/runs/{id}/events?follow=1` 挂到终态），App 断网后按 `[3s,3s,6s]` 用「run_id + 已收最大 id」续传，不重发、不重复、界面显示「正在重连（第 N 次）」
- 管理端：会话工作台（会话列表 / 详情：对话流 + 运行轨迹 + 长期记忆 / 全局用量）
- 僵尸 run 收敛（S1.24）：进程被 `kill -9` 后 `agent_run` 不会永远停在 `running`——启动先收尸 + 每 60s 巡检，判据是「开始时间 > 15 分钟」，条件更新保证多副本只收敛一次，`error` 写明原因（管理端可见）
- CI 真正跑通（S1.26）：GitHub 提交列表上那一串红叉不是代码问题——`docker build` 的构建上下文写重了（`defaults.run.working-directory: backend-agent` 之后又写 `docker build … backend-agent`），从 S1.6 起 34 次运行 34 次红；改成 `.` 后运行 #35 两个 job 全绿（53 秒），顺带去掉推标签的重复触发
- 引用回跳（S1.25）：`citation.locator` 改成 App 内路由（`/log/{id}`、`/post/{id}`、`/pet-detail/{id}`、`/weekly-health-detail?petId=…&date=…`），新增只读工具 `search_posts` 补上帖子引用；健康引用跳到对应日期并高亮定位
- 记忆抽取评测（S1.27）：`evals` 的 memory 套件从 2 条做到 48 条（否定句 / 多宠物 / 粤川渝方言），阈值 0.9；先量出 5 类真实缺陷（问句被当名字、过敏值吞副词、食物偏好值带动词、裸「喜欢」误抽、否定句全漏），修规则后 48/48
- 提示词版本化（S1.28）：`SYSTEM_PROMPT` 从 `nodes.py` 的字面量搬到 `app/graph/prompts.py` 的版本登记表（当前 `2026-11-15.1`，270 字）+ 手写冻结 sha256——原地改正文会让单测红；每轮 run 的 assistant `meta` 与 `run finished` 日志都带 `prompt_version`，回答风格变了能对上是哪一版
- 记忆入口（S1.30）：App 个人中心 →「我的记忆」（`/my-memory`），把「通用 + 每只宠物」的事实并发拉取后合并展示，支持范围筛选、单条删除（二次确认）与聚合导出 JSON——B7 的后端能力终于有了用户入口
- 容量上限（S1.31）：单实例 30–150 并发分级压测（每档 300 请求），140 并发首 token P95 2994ms 达标、150 并发两次 3100/3202ms 超限（错误率 0%）；顺带修掉 `--requests < 最大档位` 时并发被封顶的压测协议缺陷
- 浏览器 e2e（S1.32）：Playwright + 系统 Edge + 固定桩，`scripts/e2e-stack.ps1` 一条命令起停五个进程；五条真实链路（App 登录→对话→引用回跳、我的记忆写入/删除、管理员会话详情、管理员模型配置测试/保存/禁用回退、429 提示+重试）5/5 通过，24.9s；S1.51 修掉本机模型配置污染，S1.55 补两条页面链路并把 e2e 模型配置改到仓库 `.tmp-` 文件（Python 子进程在沙箱下写 `%TEMP%` 被拒）；S1.57 再补管理端功能开关 CRUD 与 App 开关隐藏/路由重定向，7/7 通过（1.3m）
- 情景记忆（S1.34）：`memory_episode` 从「只建表」变为可用——对话规则抽取 10 类事件（洗澡/驱虫/疫苗/体检/就医/绝育/美容/剪指甲/呕吐/腹泻），按 `(user_id, source_message_id)` 幂等；召回用类型命中 + 字符重叠 + 新鲜度（阈值 0.50，最多 3 条）注入 system；新增往事列表/删除接口，导出升 v2；「上周给豆豆洗澡了」→「上次洗澡是什么时候」有集成用例
- 对话页无障碍（S1.35）：回复开始/完成走独立 `role="status"` 播报（不逐片念 delta）、消息区带名称与 `aria-busy`、错误条 `role="alert"`、标题改 `h1`、输入框由免责说明描述；历史面板 `aria-modal` + `Tab` 圈定 + `Esc` 关闭 + 焦点归还触发按钮；新增 6 条 DOM 层验收用例
- 错误码三语化（S1.36）：Agent 的稳定 `error.code` 不再被丢弃——`rate_limited`/`circuit_open` 等 14 个 code 与 HTTP 401/403/404/408/429/5xx 统一映射到 `agentError.*`，`retry_after_s` 显示「N 秒后再试」（向上取整）；未知 code 才回退服务端 message，空 message 有兜底；对话页上传/发送/SSE 与「我的记忆」删除共用同一套文案
- 成本按模型分账（S1.37）：`GET /agent/admin/usage` 在总量与按日之外增加 `by_model`（模型、runs、prompt/completion/total tokens、`cost_usd`）；单价由 `PET_AGENT_MODEL_PRICES`（USD / 1M tokens）配置，未配置时成本为 `null` 而不是 0；模型为空归 `unknown`，分账合计可对回顶层总量；管理端会话工作台新增「按模型分账」表
- 备份与恢复演练（S1.38）：`backend-agent/scripts/backup_restore.py` 一条命令完成 `backup`（`mysqldump --single-transaction` + Redis `BGSAVE` 拷 RDB + sha256 清单、口令脱敏）/ `verify`（离线文件与哈希校验，篡改退出 1）/ `drill`（MySQL 临时库逐表比对 + Redis 临时实例比对，结束清理）；本机真机 MySQL 27/27 表、Redis 1/1 DB/4 键一致，37 例新单测
- 导航 / 提示 / 设置页无障碍（S1.39，D10 第一刀）：底部导航 5 个 `div` 改为原生按钮并带导航名称与 `aria-current="page"`；Toast 增加 `role="status"` / `aria-live`，错误升级 `alert`，关闭按钮有名称；通用设置页补 `h1`、返回名称、热点推送/深色模式的 `switch` 语义，语言弹窗具备 `dialog` + 打开聚焦 + `Tab` 圈定 + `Esc` 关闭 + 焦点归还；全局统一 `:focus-visible` 焦点环，`prefers-reduced-motion` 下关闭动画/过渡/平滑滚动；新增 15 例 DOM 契约测试
- 路由标题与卡片键盘语义（S1.40，D10 第二刀）：31 个具名路由统一设置 `document.title`（`页面名 · PetLumina`），切中/英/日语言时按当前路由即时重算；社区帖子与生活记录卡片由 `div @click` 改为真正的 `RouterLink`，可 Tab 聚焦、Enter 进入，链接名称含作者与摘要；列表/详情图片补 `alt`（头像装饰性置空），纯图标按钮补 `aria-label`（点赞/评论带数量），装饰图标 `aria-hidden`；新增 16 例 DOM 与路由标题测试
- 桌宠动物形象与右键动作菜单（S1.41）：默认形象从绿发人形换成按宠物类型选择的橘猫 / 柴犬 / 奶油兔（200×240 透明 SVG，PetStudio 自定义精灵图仍优先）；右键或长按在宠物上方打开 8 项动作菜单（吃白饭/跳舞/转圈/伸懒腰/摸摸头/睡觉或叫醒/聊天/收起），睡眠时禁用动作，支持 Enter/ContextMenu/Shift+F10 打开、Escape 与点外部关闭，菜单固定定位并夹在视口内；新增 8 例测试
- 表单错误播报与热点卡片键盘化（S1.42，D10 第三刀）：Login/SignUp/AddPet/AddReminder/EditProfile/AccountSecurity 六个表单校验失败改为表单内 `role="alert"` 错误区，输入补 `aria-invalid` / `aria-describedby`，焦点落到首个缺失字段，同一条错误重复提交会重新播报；`TrendingSlider` 标题与区域用 `aria-labelledby` 关联，「查看全部」与话题卡片改 `RouterLink`，自动播放在 hover/focus 暂停、`prefers-reduced-motion` 下不自动播放，左右按钮补名称与 `disabled`；`PostDetail` 作者头像/昵称改 `RouterLink` 进入主页；新增 9 个三语 key 与 27 例测试
- 死信告警（S1.43，B4 收尾）：死信计数改用 `LLEN`/内存长度并包含无法解析的坏 payload；worker 每轮巡检按 `TASK_DLQ_ALERT_THRESHOLD`（默认 1，0 关闭）边沿告警，越线打 WARNING `task dlq threshold exceeded`，回落后 INFO 并复位；`/metrics` 新增 `pet_agent_dlq_depth{topic}` gauge 与 `pet_agent_dlq_alerts_total{topic}`；新增 7 例测试
- 全站对比度审计（S1.44，D10 第四刀）：新增 `src/a11y/` 静态审计——从 `tailwind.config.js` 读 Material 3 色板、按模板标签栈继承背景、`placeholder:` 变体单独配对，正文阈值 4.5、图标与大字号 3.0；53 个 `.vue` / 617 对前后景首跑 50 条违规（如 `placeholder:text-outline/50` 1.87、`text-primary` on `bg-primary-container` 2.37、`text-outline` 小字 4.25），全部修复后 `violations=0` 并作为全量 vitest 断言；暗色主题与真实读屏仍待验收
- 暗色主题对比度审计（S1.49，D10 第五刀）：`src/a11y` 增加 `mode: 'dark'`——解析 `style.css` 的 `.dark` 色板、按 `!important` 与构建顺序复刻真实层叠，输入控件/占位符/玻璃/透明度背景特判；`data-contrast-ignore` 显式豁免图片与渐变叠层；53 个 `.vue`、亮色 632 对 / 暗色 689 对均 `violations=0`；全站 19 处 `bg-primary text-white` 改 `text-on-primary`、5 处状态色补暗色档；App 260 tests + `vue-tsc -b` 0 + build 0；真实读屏仍待验收
- 管理端消息 meta（S1.50，D6 收尾）：`GET /agent/admin/sessions/{id}` 的 message 新增 `meta`（assistant 的 `prompt_version`/`prompt_canary`/`model`/`route`/记忆注入量），会话详情页展示实际版本与金丝雀标记；修复 MySQL `list_messages` 只读六列导致真库永远读不到 `meta` 的缺陷，NULL/坏 JSON 降级 `{}`；App 消息接口仍不返回 `meta`；backend 默认 373 passed + 3 skipped、全开 391、管理端 build 0
- 提示词灰度（S1.45，D5 第一刀）：新增 `PET_AGENT_PROMPT_CANARY_VERSION` / `PET_AGENT_PROMPT_CANARY_PERCENT`，按 `sha256(user_id) % 100` 稳定分桶——同一用户恒定看到同一版，0/100 与阈值边界明确；`prompt_version`/`prompt_canary` 进 assistant `meta` 与 `run started`/`run finished` 日志；未登记版本失败关闭回稳定版并在启动时告警，改 `PET_AGENT_PROMPT_CANARY_PERCENT=0` 即回滚；本轮不改提示词正文
- 提示词灰度热配置（S1.46，D5 第二刀）：管理端新增「提示词灰度」页与 `GET/PUT /agent/admin/prompt-canary`——管理员可在运行时改金丝雀版本与比例，保存后本副本下一次 run 生效、多副本在 TTL（默认 5s）内收敛，无需重启；DB 行优先于 env，`percent=0` 是显式关闭，未知版本/等于稳定版/越界分别 400/400/422；存储故障保留上一次好值，不阻断对话；新增单行表 `agent_prompt_canary`（`v2.20`）
- DONE 暴露提示词版本（S1.52，D5 第三刀）：`done` 增 `prompt_version`/`prompt_canary`；事件日志回放原样保留，`replay_mode="from_db"` 只在 assistant `run_id` 匹配本 run 时回填，否则为 `null`，不重新分桶；App `DoneEvent` 只同步可选类型，不做 A/B 展示；SPEC v1.24 + I53
- 排序规则统一（S1.54）：v2.13–v2.16 建的五张表（`notification_read`/`sensitive_word`/`violation_record`/`doc_file`/`doc_chunk`）在默认 0900 的库上会继承 `utf8mb4_0900_ai_ci`，与基础表的 `utf8mb4_unicode_ci` 混用；新增 `v2.21` 逐表 `CONVERT`（可重复执行）+ 建表显式 `COLLATE` + 3 例静态守卫（全 SQL 目录禁 0900）。本机 MySQL 临时库演练：0900 默认库 + 旧 init + HEAD 迁移复现 5 表混用（15 个非 unicode 列），跑两遍 v2.21 后 0 表/0 列、敏感词 6 条不变；新 init 在 0900 库上 29 表全部显式 unicode；`mvn test` 33 例全绿
- 功能开关消费端（S1.57，D5 第五刀）：管理端新增功能开关配置页（列表/新建/编辑/删除 + 前端校验）；App 读取 `/agent/features` 并缓存到 Pinia（上下文 `channel=app`、region=浏览器语言小写、device 粗指针 mobile/desktop；失败关闭、并发去重、登出 reset + 代次防在途回填）；`app.memory_entry` 控制个人中心「我的记忆」入口与 `/my-memory` 路由，关闭/失败时直达 URL 重定向 `/profile`；SPEC v1.26
- 功能开关服务端消费与真机库迁移（S1.58，D5 第六刀/收尾）：新增 `FeatureFlagService.decide()`（未配置走消费点默认值、配置后严格按 6.12.2 求值）与 `SERVER_FLAGS` 记忆三开关（`agent.memory.facts`/`agent.memory.episodes`/`agent.memory.profile` 默认 true）；run 开始求值一次并固定（在途 run 用启动快照、下一次 run 见热改、DELETE 回默认、异常/未注入回默认不阻断）；关 facts 跳事实召回/写入/画像重算，关 episodes 跳情景召回/写入，关 profile 只跳画像注入；旁路 `agent.memory.observe` 载荷带 `facts`/`episodes`（旧载荷缺字段按 true 兼容），`run started` 日志带 `flags`；SPEC v1.27 + 6.12.6 + I55；真机 `petlumina` 完成 v2.18→v2.22（27→30 表、5 表 collation 统一、备份 sha256 `2C95C69C…C9ED95` + 行数/CHECKSUM 一致 + `s158.smoke` 冒烟）
- 文档体系：10 条 ADR、2 份 SPEC、1 份 SDD、48 份 PLAN、58 份 REPORT（见 `docs/README.md`）
- 验收：410 passed + 3 skipped（未开 DSN/Redis，本轮实测）、只开 MySQL DSN（临时库）426 passed + 2 skipped（共 413 项）、69 条评测与 9 个真进程冒烟/真实模型冒烟为 S1.57 历史数据本轮未重跑、App 40 files / 272 tests 与 管理端 build 与 e2e 7/7 为 S1.57 结果本轮未改未跑、`ruff` 全绿、`mvn test` 33 例、真机库迁移 27→30 表且 0 混用 collation

### v2.7 (2026-06-03)

**日期格式化 + 通知详情**
- 新增 `utils/format.ts` 前端日期格式化工具 (formatDate / formatDateShort)
- App 通知详情弹窗 (点击通知查看完整内容)
- 首页提醒日期格式修复 (yyyy-MM-dd → yyyy-MM-dd HH:mm:ss)
- 通知列表/帖子详情等页面日期显示统一格式化

### v2.6 (2026-06-03)

**通知系统完善 + 搜索筛选修复**
- 管理端: 发布/取消发布/编辑/删除通知，状态标签
- 用户端: 通知列表、未读红点、通知详情、标记已读
- 广播机制: 管理员发布 user_id=0 广播，用户端查询个人+广播
- 用户/宠物/评论/生活记录/帖子搜索筛选修复
- Element Plus 中文语言包

### v2.5 (2026-06-03)

**宠物管理全面升级 + 大数修复**
- Web PetDetail/AddPet/EditPet 去掉假数据，改为 API 真实数据
- App PetDetail/AddPet 新增 hero 卡片、类型选择、分组表单
- JavaScript 大数字精度丢失全局修复 (request.ts JSON 解析)
- PetEditRequest 新增 type 字段

### v2.4 (2026-06-03)

**图片上传全链路 + COS 路径分类**
- 新增 CosConstant 统一管理 COS 路径 (avatar/user, pet/image, post/image 等)
- FileController 新增魔数校验 + category 参数
- CosManager 启用 HTTPS + 自定义域名
- 四个页面 (AddUser/EditUser/AddPet/EditPet) 接入 COS 上传
- App 头像上传改用 userApi.updateAvatar (COS + 存库)

### v2.3 (2026-06-03)

**用户端果冻动画与玻璃态 UI**
- 12 个常驻动画 (呼吸/浮动/光泽/脉动/摇摆)
- 三层玻璃面板系统 + 三层深度阴影
- 果冻按钮 (btn-jelly) + 卡片悬浮 (card-lift)
- 底部导航胶囊样式 + 未高亮透明度优化

### v2.2 (2026-06-03)

**管理后台 UI 全面升级**
- 11 个新页面 (AddUser/EditUser/AddPet/EditPet/PetDetail/PostDetail/RecordDetail/SystemSettings/PersonalCenter/ViolationManage)
- 可复用组件库 (charts/ + common/)
- 侧边栏胶囊样式 + 渐变白背景
- 后端 QueryWrapper SQL 字段名修复 (驼峰→下划线)
- 后端大数字 JSON 精度丢失修复

### v2.1 (2026-06-03)

**后端目录重构 + Web 管理后台**
- controller/service 按 user/ 和 admin/ 子目录重构
- 新建管理端 API (8个 Controller + DashboardService)
- 从零搭建 pet-lumina-web 项目
- 毛玻璃 + Material Design 3 设计风格

### v2.0 (2026-06-02)

**后端开发与前后端联调**
- Spring Boot 后端全部业务模块 (12个 Controller, 55个接口)
- Sa-Token 认证 + 角色权限
- MySQL 建表脚本 + 开发种子数据
- 前端 API 层 + 20+ 页面接入真实 API

### v1.0 (2026-05-01)

**基础工程搭建**
- Vue 3 + Vite + TypeScript 项目初始化
- Tailwind CSS 设计系统 (Material Design 3 色彩)
- 全部移动端页面开发 (7大模块)
- HBuilder APK 打包适配

---

<div align="center">
  <p>内部项目 | 持续迭代中</p>
</div>
