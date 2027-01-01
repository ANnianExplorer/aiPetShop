# 文档地图（Pet-Agent）

> 这份索引回答一个问题：**每个阶段交付了什么，凭什么说它是对的。**

## 1. 文档类型约定

| 类型 | 目录 | 回答的问题 | 什么时候写 | 谁维护 |
| --- | --- | --- | --- | --- |
| **ADR**（架构决策记录） | `docs/adr/` | 为什么这样选，放弃了什么 | 做出不可逆或代价高的决定时 | 决策人 |
| **SPEC**（规格） | `docs/spec/` | 对外契约是什么，什么算"符合规格" | 动手前，随实现变更同步 | 实现人 |
| **SDD**（软件设计说明） | `docs/sdd/` | 系统怎么分层、模块怎么协作 | 架构成型时，重构时更新 | 架构负责人 |
| **REPORT**（交付/测试报告） | `docs/reports/` | 这一步跑了什么、输出是什么、剩什么风险 | 每个可验收里程碑 | 交付人 |
| **BACKLOG**（未完成清单） | `docs/BACKLOG.md` | 还差什么、卡在哪、什么算做完 | 每次交付后同步 | 交付人 |
| **方案/愿景** | `docs/*.md` | 产品与技术全景、路线图 | 立项时 | 架构负责人 |

规则：

1. **ADR 一旦接受不改内容**，推翻就写新 ADR 并把旧的标记为 `Superseded by ADR-XXXX`——决策史要能追溯，不能"事后修改成我当时就想到"。
2. **SPEC 写"可验证的断言"**（状态码、字段、顺序、上限），不写"应尽量"。
3. **REPORT 必须贴真实命令与真实输出**，不允许"已验证"三个字结案；没跑就说没跑。
4. **文档与代码同一次提交**，不给"下次补文档"留口子。

## 2. 现有文档

### 方案 / 总览

| 文档 | 内容 |
| --- | --- |
| [pet-agent-architecture.md](pet-agent-architecture.md) | Pet-Agent 总体方案：五条原则、分层架构、六大能力、12 张表、开源选型、四阶段路线图、成本与风险、§10 harness 选型、§11 GitHub 调研、§12 S1 落地、§13 Web 接入 |
| [BACKLOG.md](BACKLOG.md) | 未完成事项清单：P0 3 条 / P1 8 条 / P2 10 条 / P3 11 条 / 原项目卫生债 0 条（E1–E13 已修），当前剩 7 条（P1 1 + P2 1 + P3 5；D5 已交付六刀并收尾，S1.45/S1.46/S1.52/S1.56/S1.57/S1.58；D11 管理端无障碍已交付两刀（S1.63、S1.64–S1.66）；B5/B7/C1 已由 S1.67 收尾（最小 trace / 全范围聚合 / 同消息多事件）；S1.68 补 C1 同消息同类型多次发生（`source_index` 四元幂等键、v2.24）并加 S1.67 记忆 e2e 回归；P3 含待真机读屏验收的 D10；S1.69 夜间维护补 agent-ci 真依赖（Redis 7 + MySQL 8.0 service、0 skip 守卫）、幂等回放归属与情景抽取边界；S1.70 夜间维护补回放真相（失败/取消不再回成 done，`agent_run.error_code` v2.25）、流式已吐字不重试与 Redis 坏 payload 清 processing（不关闭 BACKLOG 条目）；S1.71 夜间维护收口审计候选 B6 导出全量（`/export` 不截断 + App 逐范围导出）、B7 管理端 limit 对齐与队列 Infinity 坏 payload（不关闭 BACKLOG 条目）；S1.72 夜间维护收口 `pet_id` 边界统一（13 query + Form + Chat body 归一并回显 `null` / 规范十进制）、`v2.25` 迁移可重放（`information_schema` + 动态 DDL 静态守卫 + 真库两态重放）与审计 P1 错误语义（usage days 窗口、backend 身份下游故障 502、未处理异常 JSON 500 + `x-request-id`）（不关闭 BACKLOG 条目）；S1.73 夜间维护收口管理端 `user_id` / `q` 入参边界（4.1.2）、非规范会话路径 404 与 `list_messages` limit 边界、`AdminRunOut.error_code` 透出与运行轨迹错误码标签，并纠偏偏移的接口/计数文档（不关闭 BACKLOG 条目）；S1.74 夜间维护收口幂等并发占位原子性与失败回收新建空会话、非规范 `session_id` 两端统一新建规范 id，并订正规格/README 残留差异（不关闭 BACKLOG 条目）；S1.75 夜间维护收口审计留存两项（管理端 failed run 错误码标签真栈 e2e + 真机验收、`q` 极端 Unicode 跨仓储对拍）并新收口 `Last-Event-ID` / 文档 id 两个 500 边界（不关闭 BACKLOG 条目）；S1.76 夜间维护收口主键 / 事实键边界：`run_id` 与 `episode_id` 路径仅规范正 BIGINT（非规范 404）、事实键规范 `[a-z][a-z0-9_.-]{0,63}` 两端精确匹配与统一排序、历史非规范键隐藏与写入自愈（不关闭 BACKLOG 条目）；S1.77 夜间维护收口情景相对时间越界钳位（早于 MySQL DATETIME 下界统一钳到 `1000-01-01`，超长数字不调用 `int()`）与身份 `user_id` 统一规范（header/backend 只认规范正 BIGINT，非法 401 且不缓存）（不关闭 BACKLOG 条目）），每条带现状、卡点、验收标准与估算 |

### SDD

| 文档 | 内容 |
| --- | --- |
| [sdd/pet-agent-sdd.md](sdd/pet-agent-sdd.md) | S1.5 运行时 + App 聊天页的软件设计说明：上下文、分层、依赖规则、模块职责、L1/L2 时序、数据模型、错误模型、配置、部署、扩展点 |

### SPEC

| 文档 | 版本 | 内容 |
| --- | --- | --- |
| [spec/agent-runtime-api.md](spec/agent-runtime-api.md) | v1.38 | `/healthz`、`/readyz`、`/metrics`、`POST /agent/chat`、事件续传、消息回读、会话列表、文档问答（上传/能力矩阵/删除）、记忆（含删除/导出）、全范围记忆事实聚合（`/agent/memory/me/facts`）、同消息多情景（`source_index`、I44 四元幂等键、同 kind 多次各一条，迁移 v2.24）、最小 OpenTelemetry trace（6.13）与用量、宠物画像、管理端只读（含消息 meta）与队列运维接口、任务退避重试/死信告警与多副本语义（含跨副本熔断共享）、提示词灰度（按用户稳定分桶 + 管理端热配置）、通用功能开关（求值/管理端热配置/App 消费端上下文与失败关闭/服务端消费 `decide` 与记忆三开关分流）、回放终态真相（失败/取消回放 error、`agent_run.error_code` v2.25）、记忆导出全量与管理端 limit 对齐（I63–I64）、队列 Infinity 收口（I65）、S1.72 `pet_id` 统一归一（4.1.1 / I66）、usage days 窗口（I67）、backend 身份下游故障与未处理异常 JSON 500（I68）、`v2.25` 可重放迁移守卫、S1.73 管理端 `user_id` / `q` 入参规范（4.1.2）、非规范会话路径 404 与 `list_messages` limit 边界、`AdminRunOut.error_code` 透出（6.3）、S1.74 幂等首请求原子性（4.2 / I59 / I74）、显式会话幂等重试先回放、失败回收新建空会话及非规范 `session_id` 两端统一规范新建（I69）、S1.75 `q` NFC+casefold 跨仓库字面匹配（I75）、`Last-Event-ID` 仅 ASCII 十进制与文档路径 id 规范化 404（I76）、`stub_llm [stub:fail]` 真栈 e2e 回归（I70）、S1.76 主键 / 事实键统一规范（4.1.3 / I77：`run_id` / `episode_id` 仅规范正 BIGINT 否则 404、事实键 `[a-z][a-z0-9_.-]{0,63}` 两端精确匹配 / 统一排序 / 历史非规范键隐藏与自愈）、S1.77 情景相对时间越界钳位（6.1.1 / I79：早于 MySQL DATETIME 下界统一钳到 `1000-01-01 00:00:00`，超长数字不调用 `int()`）与身份 `user_id` 统一规范（4.1.4 / I78：header/backend 只认规范正 BIGINT，JSON 整数归一，非法 401 且不缓存）及健康检查/画像/版本/死信重放等契约纠偏的请求/响应/事件/错误码/不变量 |
| [spec/web-chat-ui.md](spec/web-chat-ui.md) | v1.2 | 对话页状态机、交互、持久化键、错误码→三语文案映射、布局约束、i18n 键、非目标 |

### ADR

| 编号 | 决策 | 状态 |
| --- | --- | --- |
| [ADR-0001](adr/0001-python-agent-runtime.md) | Agent 运行时用 Python 独立服务，不塞进 Spring Boot | Accepted |
| [ADR-0002](adr/0002-tools-through-java-api.md) | 工具层走 Java `/api/v1`，不直连业务库 | Accepted |
| [ADR-0003](adr/0003-sse-event-contract.md) | 对外用五种事件 + `id:` 游标的 SSE 契约 | Accepted |
| [ADR-0004](adr/0004-checkpoint-thread-id.md) | LangGraph checkpointer 的 `thread_id` 用 `run_id` | Accepted |
| [ADR-0005](adr/0005-layer-dependency-rules.md) | 单向依赖分层 + 依赖全注入 | Accepted |
| [ADR-0006](adr/0006-web-sse-client.md) | 前端用 `fetch + ReadableStream` 自研 SSE 客户端 | Accepted |
| [ADR-0007](adr/0007-observability-baseline.md) | 可观测基线：JSON 日志 + request_id + `/readyz`，不引入 APM | Accepted |
| [ADR-0008](adr/0008-dependency-lock-and-ci.md) | 依赖精确锁定 + CI 门禁 + 非 root 容器 | Accepted |
| [ADR-0009](adr/0009-event-stream-vs-task-queue.md) | 事件回放用 Redis Stream、旁路任务用 TaskQueue（RocketMQ 可选） | Accepted |
| [ADR-0010](adr/0010-shared-circuit-breaker.md) | 熔断状态跨副本共享：Redis + fail-open，默认仍为内存 | Accepted |

### PLAN

| 文档 | 范围 | 状态 |
| --- | --- | --- |
| [plans/s1.6-production-hardening.md](plans/s1.6-production-hardening.md) | S1.6 生产化加固：P0 工程基线 → P3 记忆扩展，每阶段带可执行验收 | P0、P1 已完成，P2 待启动 |
| [plans/s1.7-admin-workbench.md](plans/s1.7-admin-workbench.md) | S1.7 管理端「会话工作台」：权限模型、4 个只读接口、两个页面 | 已完成 |
| [plans/s1.8-p2-resilience.md](plans/s1.8-p2-resilience.md) | S1.8 P2 韧性与真机联调：真机落库、Redis 兼容、幂等键、熔断 | 已完成 |
| [plans/s1.9-task-queue.md](plans/s1.9-task-queue.md) | S1.9 任务队列：把记忆抽取/审计挪出请求路径，RocketMQ 作为生产实现 | S1.9-a、S1.9-b 已完成；RocketMQ 待启动 |
| [plans/s1.15-doc-rag.md](plans/s1.15-doc-rag.md) | S1.15 文档问答 RAG：上传/解析/切分/嵌入/检索/引用（BACKLOG A3） | 已完成 |
| [plans/s1.16-ops-metrics-memory.md](plans/s1.16-ops-metrics-memory.md) | S1.16 运维与数据自主：在途消息巡检 / `/metrics` / 记忆删除导出（B3·B5·B7） | 已完成 |
| [plans/s1.18-profile.md](plans/s1.18-profile.md) | S1.18 宠物画像：版本化快照 + 确定性 builder + 管理端画像页（C2） | 已完成 |
| [plans/s1.19-b4-b2-deskpet.md](plans/s1.19-b4-b2-deskpet.md) | S1.19 退避重试 / 多副本验证 / 桌宠档 A（B4·B2·C6） | 已完成 |
| [plans/s1.20-deskpet-v2.md](plans/s1.20-deskpet-v2.md) | S1.20 桌宠 v2：分层角色 + 部件动画 + 视线跟随 + 拖拽（C6 重做） | 已完成 |
| [plans/s1.21-image-to-pet.md](plans/s1.21-image-to-pet.md) | S1.21 图片生成桌宠：抠背景 + 卡通化 + 精灵图动效（C6 扩展） | 已完成 |
| [plans/s1.22-pet-engine.md](plans/s1.22-pet-engine.md) | S1.22 桌宠引擎：照 dsh-pet 源码重写编排/物理/状态机（C6 引擎版） | 已完成 |
| [plans/s1.23-auto-reconnect.md](plans/s1.23-auto-reconnect.md) | S1.23 断线自动重连：运行生命周期脱离 HTTP 连接 + `follow=1` 续传（B8） | 已完成 |
| [plans/s1.24-stale-run-reaper.md](plans/s1.24-stale-run-reaper.md) | S1.24 僵尸 run 收敛：启动收尸 + 定时巡检，条件更新防误杀（B3 收尾） | 已完成 |
| [plans/s1.25-citation-jump-links.md](plans/s1.25-citation-jump-links.md) | S1.25 引用回跳：`locator` 改为 App 路由 + 补齐帖子引用来源（C4） | 已完成 |
| [plans/s1.26-ci-docker-context.md](plans/s1.26-ci-docker-context.md) | S1.26 CI 修复：`docker build` 构建上下文写重 + 推标签重复触发（C8） | 已完成 |
| [plans/s1.27-memory-evals.md](plans/s1.27-memory-evals.md) | S1.27 记忆抽取评测：memory 套件 2→48 条、阈值 0.9、按缺陷修抽取规则（C3） | 已完成 |
| [plans/s1.28-prompt-version.md](plans/s1.28-prompt-version.md) | S1.28 提示词版本化：版本登记表 + 冻结哈希闸门 + `prompt_version` 进 meta/日志（D6） | 已完成 |
| [plans/s1.29-capacity-baseline.md](plans/s1.29-capacity-baseline.md) | S1.29 单实例容量基线：SSE 压测脚本 + 1/5/10/20 并发实测首 token/错误率/内存（C7） | 已完成 |
| [plans/s1.30-app-memory-entry.md](plans/s1.30-app-memory-entry.md) | S1.30 App「我的记忆」：按范围拉取合并 / 单条删除 / 聚合导出（B7 收尾） | 已完成 |
| [plans/s1.31-capacity-ceiling.md](plans/s1.31-capacity-ceiling.md) | S1.31 单实例容量上限：修正 requests&lt;level 的并发封顶缺陷，扫 30–150 并发（C7） | 已完成 |
| [plans/s1.32-browser-e2e.md](plans/s1.32-browser-e2e.md) | S1.32 浏览器 e2e：Playwright + 系统 Edge + 固定桩，三条真实链路一键跑（C9） | 已完成 |
| [plans/s1.33-admin-model-config.md](plans/s1.33-admin-model-config.md) | S1.33 管理员统一模型配置：加密存储 + 测试连接 + 热切换 + 管理端页（C10） | 已完成 |
| [plans/s1.34-memory-episodes.md](plans/s1.34-memory-episodes.md) | S1.34 情景记忆：规则抽取 + 按来源消息幂等 + 确定性召回 + API/导出 v2（C1 第一刀） | 已完成 |
| [plans/s1.35-chat-a11y.md](plans/s1.35-chat-a11y.md) | S1.35 对话页无障碍基线：状态播报 + 消息区语义 + 历史面板焦点闭环（D9） | 已完成 |
| [plans/s1.36-agent-error-i18n.md](plans/s1.36-agent-error-i18n.md) | S1.36 Agent 错误码三语化：稳定 code → `agentError.*` + `retry_after_s`（D8） | 已完成 |
| [plans/s1.37-admin-model-cost.md](plans/s1.37-admin-model-cost.md) | S1.37 管理端按模型分账：`by_model` + 可配置单价 + 工作台表格（D4） | 已完成 |
| [plans/s1.38-backup-restore.md](plans/s1.38-backup-restore.md) | S1.38 MySQL/Redis 备份与恢复演练：一条命令备份 + 离线校验 + 临时库/临时实例 drill（D7） | 已完成 |
| [plans/s1.39-a11y-nav-settings.md](plans/s1.39-a11y-nav-settings.md) | S1.39 全站导航 / Toast / 设置页无障碍：原生按钮导航 + live region + switch/dialog 焦点闭环 + 全局焦点环与减少动效（D10 第一刀） | 已完成 |
| [plans/s1.40-a11y-titles-cards.md](plans/s1.40-a11y-titles-cards.md) | S1.40 路由标题与卡片键盘语义：31 路由 `document.title` + 语言联动 + 社区/生活记录卡片 `RouterLink` 与图片 `alt`（D10 第二刀） | 已完成 |
| [plans/s1.41-pet-animal-context-menu.md](plans/s1.41-pet-animal-context-menu.md) | S1.41 桌宠动物形象与右键动作菜单：按宠物类型选猫/狗/兔 + 8 项动作菜单 + 键盘/视口边界 | 已完成 |
| [plans/s1.42-a11y-forms-slider.md](plans/s1.42-a11y-forms-slider.md) | S1.42 表单错误播报与热点卡片键盘化：6 表单内联 `role="alert"` + `aria-invalid`/焦点；TrendingSlider 与详情页作者键盘可达（D10 第三刀） | 已完成 |
| [plans/s1.43-dlq-alert.md](plans/s1.43-dlq-alert.md) | S1.43 死信告警：越阈值打 WARNING + Prometheus gauge/counter，计数含坏 payload（B4 收尾） | 已完成 |
| [plans/s1.44-a11y-contrast-audit.md](plans/s1.44-a11y-contrast-audit.md) | S1.44 对比度审计：静态扫描 53 个 `.vue` 的 617 对前后景，50 条 AA 违规修复并固化为 vitest 断言（D10 第四刀） | 已完成 |
| [plans/s1.45-prompt-canary.md](plans/s1.45-prompt-canary.md) | S1.45 提示词灰度：按 `user_id` 稳定哈希分桶 0–99 + 比例金丝雀 + 配置写错失败关闭回稳定版 + meta/日志记录实际版本（D5 第一刀） | 已完成 |
| [plans/s1.46-prompt-canary-admin.md](plans/s1.46-prompt-canary-admin.md) | S1.46 提示词灰度管理端热配置：单行表 + TTL 缓存 + `GET/PUT /agent/admin/prompt-canary` + 管理端页（D5 第二刀） | 已完成 |
| [plans/s1.47-ci-coverage.md](plans/s1.47-ci-coverage.md) | S1.47 质量门禁进 CI：App 单测 / 管理端类型+构建 / Java 单测按目录触发，不并进 `agent-ci`（C8 收尾） | 已完成 |
| [plans/s1.48-cross-replica-circuit.md](plans/s1.48-cross-replica-circuit.md) | S1.48 跨副本熔断：Redis 共享 `fail/open/tripped/probe` + 冷却 TTL + 唯一探测 + fail-open，`CIRCUIT_BACKEND=redis` 可选（B2 收尾） | 已完成 |
| [plans/s1.49-dark-contrast.md](plans/s1.49-dark-contrast.md) | S1.49 暗色主题对比度审计：解析 `.dark` 色板 + 真实层叠/输入控件/玻璃特判 + `data-contrast-ignore`（D10 第五刀） | 已完成 |
| [plans/s1.50-admin-message-meta.md](plans/s1.50-admin-message-meta.md) | S1.50 管理端消息 meta：会话详情透出 assistant 实际提示词版本/金丝雀/模型/记忆注入量 + MySQL `list_messages` 补读 meta（D6 收尾） | 已完成 |
| [plans/s1.51-e2e-config-isolation.md](plans/s1.51-e2e-config-isolation.md) | S1.51 浏览器 e2e 环境隔离：桩模型不再被本机模型配置顶掉 + 引用断言按文本定位（C9 收尾） | 已完成 |
| [plans/s1.52-done-prompt-version.md](plans/s1.52-done-prompt-version.md) | S1.52 DONE 事件暴露提示词版本：live 增 `prompt_version`/`prompt_canary` + 事件日志回放保真 + from_db 仅在本 run 的 assistant 上回填（D5 第三刀） | 已完成 |
| [plans/s1.53-init-sql-consolidation.md](plans/s1.53-init-sql-consolidation.md) | S1.53 初始化脚本合并到当前 schema：`init.sql` 14→29 表，含 v2.10–v2.20 全部表/列/索引；临时库 A/B/C 对 `information_schema` 做 tables/columns/indexes/checks 零差异验证 + 3 例静态守卫（SQL 卫生债） | 已完成 |
| [plans/s1.54-collation-unify.md](plans/s1.54-collation-unify.md) | S1.54 排序规则统一：五张 0900 表 `CONVERT` 到 `utf8mb4_unicode_ci` + 建表显式 `COLLATE` + 3 例静态守卫（全目录禁 0900、v2.21 覆盖五表）；临时库复现/升级/新 init/幂等四组验证 | 已完成 |
| [plans/s1.55-e2e-memory-model.md](plans/s1.55-e2e-memory-model.md) | S1.55 我的记忆与模型配置浏览器 e2e：补 App 记忆写入/删除/刷新空态 + 管理端模型配置 env→db→禁用回退两条真实链路，并把 e2e 模型配置从 `%TEMP%` 改到仓库 `.tmp-` 文件（沙箱 `PermissionError`） | 已完成 |
| [plans/s1.56-feature-flags.md](plans/s1.56-feature-flags.md) | S1.56 通用功能开关：按 key 的总开关/稳定百分比/渠道·地域·设备清单 + 文件/MySQL 双存储 + 管理端热配置 + 客户端只读求值（D5 第四刀） | 已完成 |
| [plans/s1.57-feature-flag-ui.md](plans/s1.57-feature-flag-ui.md) | S1.57 功能开关消费端：管理端配置页 CRUD + App 读取 `/agent/features` 门控「我的记忆」入口与路由（D5 第五刀） | 已完成 |
| [plans/s1.58-server-flag-consumption.md](plans/s1.58-server-flag-consumption.md) | S1.58 功能开关服务端消费：`decide()`（未配置走消费点默认、配置后严格求值）+ 记忆三开关分流召回/写入/画像 + 旁路任务载荷；真机库 v2.18→v2.22 迁移（D5 第六刀） | 已完成 |
| [plans/2026-12-18-s1.59-a11y-semantics.md](plans/2026-12-18-s1.59-a11y-semantics.md) | S1.59 D10 第六刀：可访问性语义树 e2e 审计（匿名 3 + 已登录 22 + 我的记忆，CDP AX 树）+ 全站语义修复 | 已完成 |
| [plans/2026-12-18-s1.60-e2e-ci.md](plans/2026-12-18-s1.60-e2e-ci.md) | S1.60 e2e 接入 GitHub Actions（C9 收尾）：windows-latest + msedge，复用 e2e-stack.ps1 | 已完成（S1.62 补记：Actions 首跑 #1 通过，3m14s） |
| [plans/s1.61-docs-consistency.md](plans/s1.61-docs-consistency.md) | S1.61 文档一致性 pytest 守卫 + 文档错误清点：links / index / metadata / citations / backlog / readme-summary / root-readme-summary 7 组 | 已完成 |
| [plans/2026-12-19-s1.62-ci-first-run.md](plans/2026-12-19-s1.62-ci-first-run.md) | S1.62 e2e-ci 首跑验收（公开 Actions run #1）+ 文档闭环：BACKLOG 列数归一、SPEC v1.17 合并、守卫补列数与版本唯一递增 + 4 条负控 | 已完成 |
| [plans/2026-12-20-s1.63-admin-a11y.md](plans/2026-12-20-s1.63-admin-a11y.md) | S1.63 管理端无障碍第一刀：文档标题 / Header h1=路由标题 / 可访问名与标题层级 / 图标 aria-hidden / skip link 与侧栏 RouterLink + `aria-current`，新增 admin-a11y e2e（D11 第一刀） | 已完成 |
| [plans/2026-12-21-admin-a11y-batch.md](plans/2026-12-21-admin-a11y-batch.md) | 管理端无障碍第二批次总方案：带参详情 / 弹窗抽屉 / 键盘与图表三刀的目标、取舍、总验收 | 已完成 |
| [plans/2026-12-21-s1.64-admin-a11y-detail.md](plans/2026-12-21-s1.64-admin-a11y-detail.md) | S1.64 管理端无障碍带参详情：6 条带参路由纳入真实 AX 审计 + 编辑页上传/单选键盘化 + 会话详情 | 已完成 |
| [plans/2026-12-21-s1.65-admin-a11y-dialog.md](plans/2026-12-21-s1.65-admin-a11y-dialog.md) | S1.65 管理端无障碍弹窗抽屉：可访问名、初始焦点、Tab 圈闭、Esc 回焦、表单错误播报 + 健康图表摘要 | 已完成 |
| [plans/2026-12-21-s1.66-admin-a11y-keyboard.md](plans/2026-12-21-s1.66-admin-a11y-keyboard.md) | S1.66 管理端无障碍键盘化与图表替代文本：拉伸链接、作者筛选 button、radio 键盘化、Dashboard/Graph 数据摘要 | 已完成 |
| [plans/2026-12-22-s1.67-memory-trace.md](plans/2026-12-22-s1.67-memory-trace.md) | S1.67 夜间维护三刀：B7 记忆全范围聚合接口 + App 单请求加载 / C1 同消息多事件（唯一键升 v2.23） / B5 最小 OpenTelemetry trace | 已完成 |
| [plans/2026-12-23-s1.68-episode-source-index.md](plans/2026-12-23-s1.68-episode-source-index.md) | S1.68 夜间维护三刀：C1 同消息同类型多情景 `source_index`（四元幂等键，v2.24）/ 真机 MySQL 迁移与 DSN 契约 / 上一轮记忆 e2e 回归 | 已完成 |
| [plans/2026-12-24-s1.69-ci-replay-memory.md](plans/2026-12-24-s1.69-ci-replay-memory.md) | S1.69 夜间维护三刀：agent-ci 真 Redis + MySQL service 与 0 skip 守卫 / 幂等回放不建空会话与 answer 归属 / 情景抽取边界加固（问句、时间词、多位数、非数字 id） | 已完成 |
| [plans/2026-12-25-s1.70-replay-retry-truth.md](plans/2026-12-25-s1.70-replay-retry-truth.md) | S1.70 夜间维护三刀：失败/取消回放真相（`agent_run.error_code`、v2.25、follow 合成终止事件）/ 流式 LLM 已吐字不重试 / Redis 坏 payload 清 processing | 已完成 |
| [plans/2026-12-26-s1.71-export-limit-align.md](plans/2026-12-26-s1.71-export-limit-align.md) | S1.71 夜间维护三刀：B6 导出全量（`/export` 不截断 + App 逐范围导出）/ B7 管理端 limit 对齐 / 队列 Infinity 坏 payload 收口，附真依赖全量与 v2.25 迁移演练 | 已完成 |
| [plans/2026-12-27-s1.72-boundary-sql-p1.md](plans/2026-12-27-s1.72-boundary-sql-p1.md) | S1.72 夜间维护三刀：`pet_id` 边界统一（query / Form / Chat body 归一 + 回显）/ `v2.25` 迁移可重放与静态守卫 / P1 错误语义（usage days 窗口、backend 身份下游故障、未处理异常 JSON 500） | 已完成 |
| [plans/2026-12-28-s1.73-boundary-errorcode.md](plans/2026-12-28-s1.73-boundary-errorcode.md) | S1.73 夜间维护三切片：管理端 `user_id` / `q` 入参边界收口（4.1.2）/ 非规范会话路径 404 与 `list_messages` limit 边界 / `AdminRunOut.error_code` 透出与运行轨迹错误码标签 + 文档漂移纠偏 | 已完成 |
| [plans/2026-12-29-s1.74-idempotency-atomic.md](plans/2026-12-29-s1.74-idempotency-atomic.md) | S1.74 夜间维护：幂等回放并发残留（同键原子占位 + 回放先行扩展到显式会话 + 失败/败者回收新建空会话 + 非规范 `session_id` 两端统一新建规范 id） | 已完成 |
| [plans/2026-12-30-s1.75-q-unicode-boundary.md](plans/2026-12-30-s1.75-q-unicode-boundary.md) | S1.75 夜间维护三切片：管理端 failed run 错误码标签真栈 e2e + 真机验收 / `q` 极端 Unicode 跨仓储 NFC+casefold 对拍 / `Last-Event-ID` 与文档路径 id 边界收口 | 已完成 |
| [plans/2026-12-31-s1.76-id-boundary.md](plans/2026-12-31-s1.76-id-boundary.md) | S1.76 夜间维护：主键 / 事实键边界收口（`run_id`、`episode_id` 规范正 BIGINT 404、fact key 跨 memory/MySQL 精确匹配 + 统一排序 + 历史键自愈 + 真 MySQL 契约） | 已完成 |
| [plans/2027-01-01-s1.77-relative-time-identity.md](plans/2027-01-01-s1.77-relative-time-identity.md) | S1.77 夜间维护：情景相对时间越界钳位（早于 MySQL DATETIME 下界钳到 `1000-01-01`）+ 身份 `user_id` 统一规范（header/backend 只认规范正 BIGINT，非法 401 不缓存） | 已完成 |

### REPORT

| 文档 | 里程碑 | 结论 |
| --- | --- | --- |
| [reports/2026-11-07-s1.5-runtime.md](reports/2026-11-07-s1.5-runtime.md) | S1.5 分层运行时 | 45 单测 / 23 评测 / 10 项真进程冒烟 全绿 |
| [reports/2026-11-07-web-chat.md](reports/2026-11-07-web-chat.md) | App 聊天页接入 | build 通过、20 前端单测、浏览器端到端走通 |
| [reports/2026-11-07-s1.6-p0.md](reports/2026-11-07-s1.6-p0.md) | S1.6 P0 工程基线 | ruff/pytest 59/evals/e2e 10-10 全绿；抓到 4 个真实缺陷；docker 未本机验证（无 docker） |
| [reports/2026-11-08-s1.6-p1.md](reports/2026-11-08-s1.6-p1.md) | S1.6 P1 配额/事件总线/记忆/用量 | 92 单测 + 23 评测 + e2e 10/10 + P1 冒烟 9/9 + Edge 浏览器端到端；Redis/MySQL 未真机联调 |
| [reports/2026-11-08-s1.7-admin.md](reports/2026-11-08-s1.7-admin.md) | S1.7 管理端会话工作台 | 101 单测 + 管理端冒烟 6/6 + vue-tsc/build 通过 + Edge 浏览器端到端；MySQL 版查询仅契约测试 |
| [reports/2026-11-08-s1.8-p2.md](reports/2026-11-08-s1.8-p2.md) | S1.8 P2 韧性与真机联调 | 122 单测（含 MySQL 契约）、四个冒烟 10/9/6/8 全绿、真机 MySQL 8.0.29 + Redis 5.0.14；抓到 5 个真实缺陷（RESP3、幂等维度、脚本清空文件等） |
| [reports/2026-11-08-s1.9-task-queue.md](reports/2026-11-08-s1.9-task-queue.md) | S1.9-a 旁路任务队列（TaskQueue） | 134 单测、四个冒烟 10/9/6/8、真机 Redis 队列收发闭环；抓到 3 个真实缺陷（冒烟脚本不自洽、签名不一致、最终一致误判为回归） |
| [reports/2026-11-08-s1.9b-deadletter.md](reports/2026-11-08-s1.9b-deadletter.md) | S1.9-b 启动补偿 + 死信重放 + 队列现场 | 142 单测、五个冒烟 10/9/6/8/8、真机"在途 1 条 → 重启回收 → 落库"闭环；修 3 个问题（import 顺序、未用 Any、不变量编号乱序） |
| [reports/2026-11-08-a2-session-list.md](reports/2026-11-08-a2-session-list.md) | BACKLOG A2 App 历史会话 | 146 单测、build/vitest 通过、真机隔离与排序验证、Edge 浏览器端到端；修 1 个真实缺陷（同秒会话排序） |
| [reports/2026-11-08-a1-real-model-smoke.md](reports/2026-11-08-a1-real-model-smoke.md) | BACKLOG A1 真实模型冒烟 | 真 key 13/13：L1 P50 929 ms / P95 1064 ms、L2 调 `search_logs` 且引用 7001、usage 与库里 `agent_run` 一致；顺带发现"强杀进程留下僵死 running"（登记 B3） |
| [reports/2026-11-08-s1.11-hygiene-debts.md](reports/2026-11-08-s1.11-hygiene-debts.md) | S1.11 卫生债 E1/E3/E4/E5 | 验证码改随机+dev 可配固定码（Java 单测 5 条）、管理端类型门禁改 `vue-tsc -b`（探针证明会报错，顺带修好"帖子图片/标签永远为空"）、社区分类改 code 比对、今日提醒改日期比较（前端单测 37 条） |
| [reports/2026-11-08-s1.12-e2-e6-e7.md](reports/2026-11-08-s1.12-e2-e6-e7.md) | S1.12 卫生债 E2/E6/E7 | 广播已读改独立表（未读 2→1→0，列表不重复）、`sortField` 白名单生效（升/降序与注入回落真机验证）、错误码映射 400/401/404（curl 实测状态码）；Java 10 单测、两端 build 通过 |
| [reports/2026-11-08-s1.13-e8-e13.md](reports/2026-11-08-s1.13-e8-e13.md) | S1.13 卫生债 E8/E13 | 仪表盘趋势/类型分布改聚合、热门帖作者改批量查（SQL 日志 1 次 GROUP BY、0 次逐日查询，数字与库内对账一致）；数据库口令移出仓库（环境变量 / `application-local.yml`，缺口令时首次查库报 `Access denied`，全仓库 grep 明文为 0） |
| [reports/2026-11-08-s1.14-e9-e12.md](reports/2026-11-08-s1.14-e9-e12.md) | S1.14 卫生债 E9/E10/E11/E12（清零） | 违规管理接真实接口（命中即 400 + 落记录）、管理端用户增改真落库、话题归属改 `post.topic_id`、App `as any` 清零与假数据下架；Java 27 单测、App 37 单测、三端构建通过、Edge 三页实点；抓到 `sensitive_word` 缺表导致发帖 500 |
| [reports/2026-11-08-s1.15-doc-rag.md](reports/2026-11-08-s1.15-doc-rag.md) | S1.15 文档问答 RAG（BACKLOG A3） | `doc_file`/`doc_chunk` + 解析/切分/嵌入/检索 + `search_docs` 工具 + App 附件入口；159 单测、`rag_smoke` 10/10、Edge 上传后提问带回引用；D1–D6 六个真缺陷（软删复活、处理器漏装配、迁移注释吞 DDL 等） |
| [reports/2026-11-08-s1.16-ops.md](reports/2026-11-08-s1.16-ops.md) | S1.16 运维与数据自主（B3·B5·B7） | 在途消息巡检回收（`claimed` ZSET + `attempt+1`）、6 个 Prometheus 指标、记忆删除/导出；181 单测、`ops_smoke` 11/11（含"造一条死掉的在途消息 → 巡检搬回 → 落库"真机闭环） |
| [reports/2026-11-08-s1.17-admin-console.md](reports/2026-11-08-s1.17-admin-console.md) | S1.17 管理端运维与图谱（B6） | 队列运维/长期记忆/知识图谱三页 + `DELETE /agent/admin/memory`、`GET /agent/admin/graph`；183 单测、Edge 实点三页；抓到 Java `LoginUserVO` 缺 `role` 与 vue-echarts `symbolSize` 回调失效两个真缺陷 |
| [reports/2026-11-08-s1.18-profile.md](reports/2026-11-08-s1.18-profile.md) | S1.18 宠物画像（C2） | 版本化 `profile_snapshot` + 确定性 builder + 记忆消费后重算 + 四接口 + 管理端画像页；203 单测、真机 `v2 facts=3`、Edge 实点；抓到画像与记忆并发导致空画像的顺序缺陷 |
| [reports/2026-11-08-s1.19-b4-b2-pet.md](reports/2026-11-08-s1.19-b4-b2-pet.md) | S1.19 退避重试 / 多副本 / 桌宠（B4·B2·C6） | 失败进 `:retry` ZSET 指数退避（5s→600s 封顶）+ `redrives` 有界重投（默认关）；双副本 `multi_replica_smoke` 8/8；桌宠档 A（纯函数状态机 + H5 组件）；208 单测、App 50 tests |
| [reports/2026-11-08-s1.20-deskpet-v2.md](reports/2026-11-08-s1.20-deskpet-v2.md) | S1.20 桌宠 v2（C6 重做） | 分层 SVG 角色（7 部件独立动画：呼吸/眨眼/耳抖/发丝/尾巴/手臂）+ 视线跟随 + 拖拽换位 + 单击跳跃与爱心 + 双击收起；App 59 tests（新增 petMotion 7 例、DeskPet 重写 5 例）、build 通过、真机 Edge 实点；D1–D4（trigger 坐标只读、jsdom 无 animate、首版 pointer-events、asar 提取失败） |
| [reports/2026-11-08-s1.22-pet-engine.md](reports/2026-11-08-s1.22-pet-engine.md) | S1.22 桌宠引擎（C6 引擎版） | canvas 2D + 29 段程序化动画；同构复刻 dsh-pet 的权重分档/播完回链/工作六态/睡觉三段/弹簧拖拽/落地挤压；全局挂件 + 登录页守卫；App 128 tests（引擎 45 / 外壳 10）、tsc 0、build 0、真机三态 + 帧差 4879；D1–D5（没读源码、C:\Users\XiaoNian 只读、CRLF 静默不命中、只挂首页、测试与契约打架） |
| [reports/2026-11-08-s1.21-image-pet.md](reports/2026-11-08-s1.21-image-pet.md) | S1.21 图片生成桌宠（C6 扩展） | 四角取色 + 边缘洪泛抠背景 → alpha 裁边 → 色阶量化 + 描边 → 512px 精灵图；存储可注入、localStorage 单键；App 85 tests（petImage 16 / petSpriteStore 10）、build 通过、真机上传→保存→首页生效；D1–D4（as const 字面量类型、vi.spyOn 拦不住 localStorage、i18n 脚本路径、dev 冷启动白屏） |
| [reports/2026-11-14-s1.23-auto-reconnect.md](reports/2026-11-14-s1.23-auto-reconnect.md) | S1.23 断线自动重连（B8） | 后端把 run 从 HTTP 连接里拆出来（`RunSupervisor` 托管 + `?follow=1` 挂到终态），前端 `[3s,3s,6s]` 续传、`after` 恒为已收最大 id；backend 202 passed + 1 skipped（MySQL 变体未开 DSN）、`reconnect_smoke` 5/5（真 uvicorn + 真 socket 掐线，续传等了 656 ms）、App 136 tests + tsc 0 + build 0；抓到内存仓储 `finish_run` 状态永停 `running` 的真缺陷 |
| [reports/2026-11-14-s1.24-stale-run-reaper.md](reports/2026-11-14-s1.24-stale-run-reaper.md) | S1.24 僵尸 run 收敛（B3 收尾） | 启动收尸 + 60s 定时巡检，判据是「开始时间 > 900s」；条件更新保证多副本下只收敛一次；backend 209 passed + 1 skipped、ruff 全绿；4 条不误杀/幂等/上线即收尸/配置护栏用例 |
| [reports/2026-11-14-s1.25-citation-jump-links.md](reports/2026-11-14-s1.25-citation-jump-links.md) | S1.25 引用回跳（C4） | `citation.locator` 变成 App 路由 + 新增 `search_posts` 工具；健康引用带周记录最大日期并高亮定位；backend 216 passed + 1 skipped、App 141 tests + tsc 0 + build 0、`e2e_smoke` 10/10（citation 已是 `/log/7001`） |
| [reports/2026-11-14-s1.26-ci-docker-context.md](reports/2026-11-14-s1.26-ci-docker-context.md) | S1.26 CI 真正跑通（C8） | 从 S1.6 起 34 次运行全红，唯一挂的是 `docker build`（上下文 `backend-agent/backend-agent` 不存在）；改成 `.` 后运行 #35 两个 job 全绿（53s） |
| [reports/2026-11-15-s1.27-memory-evals.md](reports/2026-11-15-s1.27-memory-evals.md) | S1.27 记忆抽取评测（C3） | memory 套件 2→48 条、阈值 1.0→0.9：加完用例先红 **35/47 = 74%**，量出 5 类真实缺陷（问句当名字 / 过敏值吞副词 / 偏好值带动词 / 裸「喜欢」误抽 / 否定句全漏），修规则后 **48/48 = 100%**；`pytest` 222 例 0 失败 1 跳过（MySQL 变体未开 DSN）、`ruff` 全绿 |
| [reports/2026-11-15-s1.28-prompt-version.md](reports/2026-11-15-s1.28-prompt-version.md) | S1.28 提示词版本化（D6） | `SYSTEM_PROMPT` 搬进 `app/graph/prompts.py` 版本登记表（当前 `2026-11-15.1`，270 字）+ 手写冻结 sha256；变异实验证明「原地改正文」会让 2 条单测红、还原即绿；run 的 meta 与日志带 `prompt_version`；`pytest` 229 例 0 失败 1 跳过、`evals` 69 条全绿、`ruff` 全绿 |
| [reports/2026-11-16-s1.29-capacity-baseline.md](reports/2026-11-16-s1.29-capacity-baseline.md) | S1.29 单实例容量基线（C7） | 新增 `scripts/load_baseline.py`（无新依赖、逐档重启、SSE 首 delta 计时）；20 并发 × 40 请求 **40/40 成功**、首 token P50 1151 / P95 1201ms（桩 900ms → 服务侧开销 301ms）、峰值工作集 97MB；**上限未触到**（20 并发是下界）；`pytest` 244 通过 + 1 跳过（不带 DSN）/ 256 通过（带真机 DSN）、`e2e_smoke` 10/10、`ruff` 全绿；抓到桩 `time.sleep` 阻塞事件循环与 venv 瘦启动器量错内存两个真问题 |
| [reports/2026-11-17-s1.30-app-memory.md](reports/2026-11-17-s1.30-app-memory.md) | S1.30 App「我的记忆」入口（B7 收尾） | 个人中心新增 `/my-memory`：通用+每宠并发拉取合并、范围筛选、二次确认删除、聚合导出 JSON；App 14 条新测试 → 全量 **155 tests**、`vue-tsc` 0、build 0、后端 `pytest` 244 passed + 1 skipped（未开 DSN）；**未做真机浏览器点击**（无浏览器环境），真机验收归入 C9 |
| [reports/2026-11-17-s1.31-capacity-ceiling.md](reports/2026-11-17-s1.31-capacity-ceiling.md) | S1.31 单实例容量上限（C7 收尾） | 每档 300 请求扫 30–150 并发：140 并发首 token P95 2994ms 达标、150 两次 3100/3202ms 超限（错误率 0%）；修复 `--requests` < 最大档位导致并发被封顶的协议缺陷（新增 4 条单测），`pytest` **248 passed + 1 skipped** |
| [reports/2026-11-18-s1.32-browser-e2e.md](reports/2026-11-18-s1.32-browser-e2e.md) | S1.32 浏览器 e2e（C9） | Playwright + 系统 Edge + 固定桩，一条命令起停五进程；三条真实链路 **3 passed (22.2s)**：App 登录→对话→引用回跳、管理员会话详情、429 提示+重试；App 155 tests + `vue-tsc` 0 + build 0，后端 `pytest` 249 例（248 通过 + 1 跳过，未开 DSN） |
| [reports/2026-11-18-s1.33-admin-model-config.md](reports/2026-11-18-s1.33-admin-model-config.md) | S1.33 管理员统一模型配置（C10） | 管理端可测试/保存/热切换；Key 加密且只回显末 4 位；`pytest` **258 例（257 通过 + 1 跳过）**、新增 9 例模型配置测试、`ruff` 全绿；管理端 `vue-tsc` 0 + build 0（2303 modules，18.21s）；MySQL DDL/页面点击未执行 |
| [reports/2026-11-19-s1.34-memory-episodes.md](reports/2026-11-19-s1.34-memory-episodes.md) | S1.34 情景记忆（C1 第一刀） | 写入 `memory_episode` 并带来源消息 id、按 `(user, source_message_id)` 幂等、确定性召回注入 system、列表/删除/导出 v2；`pytest` **283 passed + 1 skipped**（未开 DSN）、`ruff` 全绿；MySQL 变体与浏览器点击未执行 |
| [reports/2026-11-20-s1.35-chat-a11y.md](reports/2026-11-20-s1.35-chat-a11y.md) | S1.35 对话页无障碍基线（D9） | 回复生命周期播报、消息区 `aria-busy`、错误 `alert`、输入框名称、历史面板焦点闭环；App **161 tests**（17 文件）+ `vue-tsc -b` 0 + build 0；真实读屏人工验收未执行 |
| [reports/2026-11-21-s1.36-agent-error-i18n.md](reports/2026-11-21-s1.36-agent-error-i18n.md) | S1.36 Agent 错误码三语化（D8） | 14 个服务端 code + HTTP 状态 → `agentError.*`，`retry_after_s` 向上取整，未知 code 回退 message；三语 20 键；App **176 tests**（19 文件）+ `vue-tsc -b` 0 + build 0；后端 283 passed + 1 skipped、`ruff` 全绿（本轮无后端改动） |
| [reports/2026-11-21-s1.37-admin-model-cost.md](reports/2026-11-21-s1.37-admin-model-cost.md) | S1.37 管理端按模型分账（D4） | `/agent/admin/usage` 增 `by_model`，按 `PET_AGENT_MODEL_PRICES` 估算成本、未配置为 null；后端 **290 passed + 1 skipped**、`ruff` 全绿；管理端 `vue-tsc` 0 + build 0；MySQL 变体未开 DSN |
| [reports/2026-11-22-s1.38-backup-restore.md](reports/2026-11-22-s1.38-backup-restore.md) | S1.38 备份与恢复演练（D7） | 真机 MySQL 27/27 表 + Redis 4 键恢复一致、离线校验 12/12；`pytest` **327 passed + 1 skipped**、`ruff` 全绿；备份明文未加密 |
| [reports/2026-11-23-s1.39-a11y-nav-settings.md](reports/2026-11-23-s1.39-a11y-nav-settings.md) | S1.39 导航/提示/设置页无障碍（D10 第一刀） | 导航改 5 个原生按钮 + `aria-current`；Toast `role=status` / 错误 `alert`；设置页 `switch` 与 `dialog` 焦点闭环；全局焦点环 + `prefers-reduced-motion`；App **191 tests**（22 文件）+ `vue-tsc -b` 0 + build 0；真实读屏与对比度未验收 |
| [reports/2026-11-24-s1.40-a11y-titles-cards.md](reports/2026-11-24-s1.40-a11y-titles-cards.md) | S1.40 路由标题与卡片键盘语义（D10 第二刀） | 31 个具名路由 `document.title` + 切语言联动；社区/记录卡片改 `RouterLink` + 可读名称；图片 `alt` 与图标按钮名称补齐；App **207 tests**（25 文件）+ `vue-tsc -b` 0 + build 0；对比度与真实读屏未验收 |
| [reports/2026-11-24-s1.41-pet-animal-context-menu.md](reports/2026-11-24-s1.41-pet-animal-context-menu.md) | S1.41 桌宠动物形象与右键动作菜单 | 三只 200×240 SVG（猫/柴犬/兔）按类型切换，PetStudio 自定义图优先；右键/长按/键盘打开 8 项动作菜单，睡眠禁用动作、视口夹取；App **215 tests**（26 文件）+ `vue-tsc -b` 0 + build 0；真实触屏未验收 |
| [reports/2026-11-26-s1.42-a11y-forms-slider.md](reports/2026-11-26-s1.42-a11y-forms-slider.md) | S1.42 表单错误播报与热点卡片键盘化（D10 第三刀） | 6 表单内联 `role="alert"` + `aria-invalid`/`aria-describedby` + 焦点；TrendingSlider 链接化/暂停/减弱动效/按钮名；PostDetail 作者链接；9 个三语 key；App **242 tests**（36 文件）+ `vue-tsc -b` 0 + build 0；对比度与真实读屏未验收 |
| [reports/2026-11-27-s1.43-dlq-alert.md](reports/2026-11-27-s1.43-dlq-alert.md) | S1.43 死信告警（B4 收尾） | 死信计数含坏 payload、边沿 WARNING、`pet_agent_dlq_depth` gauge 与 `pet_agent_dlq_alerts_total`；backend **334 passed + 1 skipped**、ruff 全绿；坏 payload 仍需人工清理 |
| [reports/2026-11-28-s1.44-a11y-contrast.md](reports/2026-11-28-s1.44-a11y-contrast.md) | S1.44 对比度审计（D10 第四刀） | 新增无依赖静态审计 `src/a11y/*`（53 文件 / 617 对 / skipped 8 / dynamicClass 99），修复 50 条 AA 违规（1.47–4.47 → ≥4.5 或图标 ≥3.0）；`violations=0`、App **251 tests**（37 文件）+ `vue-tsc -b` 0 + build 0；暗色与真实读屏未验收 |
| [reports/2026-11-29-s1.45-prompt-canary.md](reports/2026-11-29-s1.45-prompt-canary.md) | S1.45 提示词灰度（D5 第一刀） | 按 `sha256(user_id)` 分桶 0–99，0/100 边界、50% 分布、未知版本失败关闭；100% 金丝雀时模型实际 system / `meta.prompt_version` / `run finished` 日志三处一致；backend **351 passed + 1 skipped**、ruff 全绿；未改提示词正文（冻结哈希仍绿） |
| [reports/2026-11-30-s1.46-prompt-canary-admin.md](reports/2026-11-30-s1.46-prompt-canary-admin.md) | S1.46 提示词灰度热配置（D5 第二刀） | 管理端运行时改版本/比例、DB 行优先 env、`percent=0` 显式关闭、多副本 TTL 5s 收敛；保存后下一次 run 的 `meta.prompt_version` 即切换；backend **364 passed + 1 skipped**（未开 DSN）、ruff 全绿、管理端 `vue-tsc -b` + build 0；未跑浏览器实点与真库 DSN |
| [reports/2026-12-01-s1.47-ci-coverage.md](reports/2026-12-01-s1.47-ci-coverage.md) | S1.47 质量门禁进 CI（C8 收尾） | 新增 `app-ci` / `web-ci` / `backend-ci` 三个按路径触发的工作流；7 条工作流命令在**干净副本**里全部退出码 0（App **251 tests**、web build 14.03s）、`backend` **27 例 `BUILD SUCCESS`**；唯一失败是已知的 Windows esbuild 临时目录 ACL（Linux 无此问题）；推送后三个工作流 run #1 在真实 runner 上**全 success**（62s / 41s / 40s）；e2e 未接入（C9 剩余） |
| [reports/2026-12-02-s1.48-cross-replica-circuit.md](reports/2026-12-02-s1.48-cross-replica-circuit.md) | S1.48 跨副本熔断（B2 收尾） | 新增 `RedisCircuitBreaker` 与 `CIRCUIT_BACKEND=redis`；A 副本跳闸后 B 的 `/readyz` 返回 503 + `circuit:llm=open`；真 Redis 集成用例 2 例；backend **372 passed + 3 skipped**（未开 DSN/Redis）、开 Redis **374 + 1**、ruff 全绿；未跑双进程 `multi_replica_smoke`（需 Java 8080 + MySQL） |
| [reports/2026-12-03-s1.49-dark-contrast.md](reports/2026-12-03-s1.49-dark-contrast.md) | S1.49 暗色主题对比度审计（D10 第五刀） | 解析 `.dark` 色板并复刻真实层叠；暗色 22 条违规 → 0，亮色补 `white/black` 后暴露的 10 条图片/渐变误报改用显式豁免；53 文件、亮色 632 对 / 暗色 689 对；App **260 tests** + `vue-tsc -b` 0 + build 0；真实读屏仍未验收 |
| [reports/2026-12-04-s1.50-admin-message-meta.md](reports/2026-12-04-s1.50-admin-message-meta.md) | S1.50 管理端消息 meta 透出（D6 收尾） | 管理端详情透出 assistant `meta`，MySQL `list_messages` 补读并用容错解析；backend **373 passed + 3 skipped**（未开 DSN/Redis）、只开 Redis 375+1、只开 DSN 389+2、全开 **391 passed**；App 260 tests + `vue-tsc -b` 0 + build 0；管理端 `vue-tsc -b` 0 + build 0；Java 27 例通过；浏览器 e2e 未验收（既有 App 引用断言失败，管理端用例未执行） |
| [reports/2026-12-05-s1.51-e2e-config-isolation.md](reports/2026-12-05-s1.51-e2e-config-isolation.md) | S1.51 浏览器 e2e 环境隔离（C9 收尾） | e2e `3 passed (15.3s)`，管理端用例真实执行；App 260 tests + `vue-tsc -b` 0 + build 0；backend 373 passed + 3 skipped（未开 DSN/Redis）；Java 27 例通过；Windows PowerShell 5.1 编码坑已记录 |
| [reports/2026-12-06-s1.52-done-prompt-version.md](reports/2026-12-06-s1.52-done-prompt-version.md) | S1.52 DONE 事件暴露提示词版本（D5 第三刀） | `done` 增 `prompt_version`/`prompt_canary`；事件日志回放保真，from_db 仅在 `assistant.run_id` 匹配时回填，否则 `null`；backend **378 passed + 3 skipped**（未开 DSN/Redis）、ruff 全绿、App 260 tests + `vue-tsc -b` 0 + build 0、Java 27 例通过；真机变体与浏览器 e2e 未跑 |
| [reports/2026-12-07-s1.53-init-sql.md](reports/2026-12-07-s1.53-init-sql.md) | S1.53 初始化脚本合并（SQL 卫生债） | 新 init 29 表单跑 = 旧 init + v2.10–v2.20 升级结果（tables/columns/indexes/checks **zero diff**）；旧 init 负控守卫 **3/3 红**；backend `mvn test` **30 例全绿（23.028s）**；真机库仍 27 表缺 2 张（未改业务库），backend-agent/App 未跑（本轮无改动） |
| [reports/2026-12-08-s1.54-collation-unify.md](reports/2026-12-08-s1.54-collation-unify.md) | S1.54 排序规则统一（SQL 卫生债） | 0900 默认库 + 旧 init + HEAD 迁移复现 5 表混用（非 unicode 列 15）；v2.21 跑两次后 0 表/0 列、敏感词 6 条不变；新 init 在 0900 库上 29 表 0 混用；负控 2 例红（10 处缺 COLLATE + 缺 v2.21）；`mvn test` **33 例全绿（21.693s）**；真机库未改（27 表），backend-agent/App 未跑（本轮无改动） |
| [reports/2026-12-09-s1.55-e2e-memory-model.md](reports/2026-12-09-s1.55-e2e-memory-model.md) | S1.55 我的记忆与模型配置浏览器 e2e | e2e **5 passed (24.9s)**；App 260 tests + `vue-tsc -b` 0 + build 0；记忆写入/删除/刷新空态与模型配置 env→db→禁用回退真实走通；修掉模型配置写 `%TEMP%` 的 `PermissionError`；backend 未跑（无改动） |
| [reports/2026-12-10-s1.56-feature-flags.md](reports/2026-12-10-s1.56-feature-flags.md) | S1.56 通用功能开关（D5 第四刀） | 4 个接口 + 文件/MySQL 双存储 + 管理端 CRUD；backend **392 passed + 3 skipped**（未开 DSN/Redis）、`mvn test` **33 例**、ruff 全绿；App 未改未跑；MySQL 真机路径未验证 |
| [reports/2026-12-17-s1.57-feature-flag-ui.md](reports/2026-12-17-s1.57-feature-flag-ui.md) | S1.57 功能开关消费端（D5 第五刀） | App 消费 `/agent/features` 门控「我的记忆」入口与 `/my-memory` 路由 + 管理端开关配置页 CRUD；App **40 files / 272 tests** + `vue-tsc -b` 0 + build 0；管理端 `vue-tsc -b` 0 + build 0；e2e **7 passed (1.3m)**；backend **392 passed + 3 skipped**（未开 DSN/Redis）、`mvn test` **33 例**；真机库 `v2.22` 未执行 |
| [reports/2026-12-17-s1.58-server-flag-consumption.md](reports/2026-12-17-s1.58-server-flag-consumption.md) | S1.58 功能开关服务端消费（D5 第六刀） | `decide()` + 18 例新测试；backend **410 passed + 3 skipped**（未开 DSN/Redis）、只开 MySQL DSN（临时库）**426 passed + 2 skipped**、`ruff` 全绿、`mvn test` **33 例**；真机 `petlumina` 完成 v2.18→v2.22 迁移（27→30 表、0 混用 collation、备份+校验一致）；App/管理端未改未跑 |
| [reports/2026-12-18-s1.59-a11y-semantics.md](reports/2026-12-18-s1.59-a11y-semantics.md) | S1.59 D10 第六刀：可访问性语义树 e2e 审计 + 全站语义修复 | a11y e2e 3 例 + 48 文件修复；全量 e2e 10 passed (4.2m)、App 40 files / 272 tests、vue-tsc 0、build 0；负控 2 次红并还原；真机 7 图；backend 未改未跑 |
| [reports/2026-12-18-s1.60-e2e-ci.md](reports/2026-12-18-s1.60-e2e-ci.md) | S1.60 e2e 接入 GitHub Actions（C9 收尾） | 新增 e2e-ci.yml（windows-latest + msedge + e2e-stack.ps1）；本地 YAML/预检/路径过滤/退出码透传校验通过；**S1.62 首跑补记：run #1 success，总耗时 3m14s（匿名看不到 step 日志）** |
| [reports/2026-12-18-s1.61-docs-consistency.md](reports/2026-12-18-s1.61-docs-consistency.md) | S1.61 文档一致性 pytest 守卫 + 文档错误清点 | 7 组守卫 + 35 例 pytest（真实仓库 8 + 负控 27）；首轮 9 条不一致清点并闭合；最终 0 issue、35 passed、ruff 全绿 |
| [reports/2026-12-19-s1.62-ci-first-run.md](reports/2026-12-19-s1.62-ci-first-run.md) | S1.62 e2e-ci 首跑验收 + 两项文档观察项清零 | 公开 Actions 确认 e2e-ci run #1 success（3m14s，Run e2e step success；匿名看不到 step 日志）；BACKLOG 列数归一 + SPEC v1.17 合并；守卫加列数/版本唯一递增 + 4 负控，39 passed、全量 449 passed + 3 skipped；ruff 全绿 |
| [reports/2026-12-20-s1.63-admin-a11y.md](reports/2026-12-20-s1.63-admin-a11y.md) | S1.63 管理端无障碍第一刀（新增 D11） | 新增 `admin-a11y` e2e 3 例；管理端 35 文件 + 2 个运行时 a11y 观察者；全量 e2e 13 passed (2.8m)、管理端 vue-tsc 0 + build 0、App 回归 272 tests、负控 22 路由红并还原；真机 8 图；带参路由/弹窗/读屏未做 |
| [reports/2026-12-21-admin-a11y-batch.md](reports/2026-12-21-admin-a11y-batch.md) | 管理端无障碍第二批次整合（带参详情 / 弹窗抽屉 / 键盘与图表） | 全量 e2e 30 passed (2.8m)；三切片新增 e2e 17 例全绿；管理端 vue-tsc 0 + build 0；App 272 tests；pytest 449 passed + 3 skipped；mvn 33；真机 10 图 |
| [reports/2026-12-21-s1.64-admin-a11y-detail.md](reports/2026-12-21-s1.64-admin-a11y-detail.md) | S1.64 管理端无障碍 6 个带参详情路由 | `admin-a11y-detail` 4 例 + 原审计 3 例 = 7 passed (1.2m)；6 view 修复 + `UploadTrigger`；vue-tsc 0 + build 0；真机 4 图 |
| [reports/2026-12-21-s1.65-admin-a11y-dialog.md](reports/2026-12-21-s1.65-admin-a11y-dialog.md) | S1.65 管理端无障碍弹窗 / 抽屉与焦点圈闭 | 5 view + `useModalA11y`；`admin-a11y-dialog` 6 passed (47.6s)、原审计 3 passed (42.0s)；vue-tsc 0 + build 0；真机 1 图 |
| [reports/2026-12-21-s1.66-admin-a11y-keyboard.md](reports/2026-12-21-s1.66-admin-a11y-keyboard.md) | S1.66 管理端无障碍键盘化与图表替代文本 | 7 view + `UploadTrigger`；`admin-a11y-keyboard` 7 passed (34.4s)、原审计 3 passed (41.2s)；vue-tsc 0 + build 0；真机 3 图 |
| [reports/2026-12-22-s1.67-memory-trace.md](reports/2026-12-22-s1.67-memory-trace.md) | S1.67 夜间维护三刀：B7 记忆全范围聚合 + App 单请求 / C1 同消息多事件 / B5 最小 OTel trace | pytest 494 passed + 3 skipped · ruff 全绿 · mvn 34 · App 277 tests + vue-tsc 0 + build 0 · 真机 7 图 |
| [reports/2026-12-23-s1.68.md](reports/2026-12-23-s1.68.md) | S1.68 夜间维护：C1 同消息同类型多情景 `source_index` + 真机迁移 v2.24 / DSN 契约 + 上一轮记忆 e2e 回归 | pytest 498 passed + 3 skipped · DSN 516 passed + 2 skipped · ruff 全绿 · mvn 34 · App 277 tests + vue-tsc 0 + build 0 · e2e 32 passed · MySQL 临时库 v2.23→v2.24 演练 |
| [reports/2026-12-24-s1.69-ci-replay-memory.md](reports/2026-12-24-s1.69-ci-replay-memory.md) | S1.69 夜间维护：agent-ci 真依赖（Redis 7 + MySQL 8.0）/ 幂等回放不建空会话与 answer 归属 / 情景抽取边界 | pytest 503 passed + 3 skipped · 全开 523 passed, 0 skipped · ruff 全绿 · 文档守卫 7 组 · agent-ci run 60 success（`51608758847`；run 59 failed → caching_sha2 + cryptography 修复） |
| [reports/2026-12-25-s1.70-replay-retry-truth.md](reports/2026-12-25-s1.70-replay-retry-truth.md) | S1.70 夜间维护：回放真相（失败/取消不再回成 done，`agent_run.error_code` v2.25）/ 流式已吐字不重试 / Redis 坏 payload 清 processing | pytest 534 passed + 3 skipped · ruff 全绿 · 文档守卫 7 组 · mvn 35 · App 未改未跑 · 无 UI 改动（不涉及真机测试） |
| [reports/2026-12-26-s1.71-export-limit-align.md](reports/2026-12-26-s1.71-export-limit-align.md) | S1.71 夜间维护：B6 导出全量（`/export` 不截断 + App 逐范围导出）/ B7 管理端 limit 对齐 / 队列 Infinity 收口 + 真 MySQL 全量与 v2.25 迁移演练 | pytest 575 passed, 0 skipped（真依赖）· 553 passed + 3 skipped（未开）· ruff 全绿 · App 278 tests + build 0 · e2e 32 passed · 真机 3 图 |
| [reports/2026-12-27-s1.72-boundary-sql-p1.md](reports/2026-12-27-s1.72-boundary-sql-p1.md) | S1.72 夜间维护：`pet_id` 边界统一 / `v2.25` 迁移可重放 + 静态守卫 / P1 错误语义（usage days、backend 身份失败 502、未处理异常 JSON 500） | pytest 630 passed, 0 skipped（真依赖）· 607 passed + 4 skipped（未开）· ruff 全绿 · 文档守卫 7 组 · mvn 36 · App 未改未跑 · 无 UI 改动（不涉及真机测试） |
| [reports/2026-12-28-s1.73-boundary-errorcode.md](reports/2026-12-28-s1.73-boundary-errorcode.md) | S1.73 夜间维护：管理端 `user_id` / `q` 入参边界 / 非规范会话路径 404 与 `list_messages` limit / `AdminRunOut.error_code` 透出 + 运行轨迹错误码标签 + 文档纠偏 | pytest 656 passed, 0 skipped（真依赖）· 620 passed + 4 skipped（未开）· ruff 全绿 · evals 69 全 PASS · 文档守卫 7 组 · mvn 36 · 管理端 vue-tsc 0 + build 0 · 真机 Edge 5 图 |
| [reports/2026-12-29-s1.74-idempotency.md](reports/2026-12-29-s1.74-idempotency.md) | S1.74 夜间维护：幂等并发占位原子性 / 回放先行扩展到显式会话 / 失败回收新建空会话 / 非规范 `session_id` 两端统一新建规范 id | pytest 670 passed, 0 skipped（真依赖）· 629 passed + 4 skipped（未开）· ruff 全绿 · 文档守卫 7 组 · 无 UI 改动（不涉及真机测试） |
| [reports/2026-12-30-s1.75-q-unicode-boundary.md](reports/2026-12-30-s1.75-q-unicode-boundary.md) | S1.75 夜间维护：failed run 错误码标签真栈 e2e / `q` 极端 Unicode 跨仓储对拍 / `Last-Event-ID` 与文档路径 id 边界 | pytest 731 passed, 0 skipped（真依赖）· 684 passed + 4 skipped（未开）· ruff 全绿 · 文档守卫 7 组 + 39 测 · mvn 36 · App `vue-tsc -b` 0 + 278 tests + build 0 · e2e 定向 2 passed · 真机 Edge 5 图 |
| [reports/2026-12-31-s1.76-id-boundary.md](reports/2026-12-31-s1.76-id-boundary.md) | S1.76 夜间维护：主键 / 事实键边界收口（`run_id` / `episode_id` 规范正 BIGINT 404、fact key 跨 memory/MySQL 精确匹配与统一排序、历史非规范键隐藏与自愈） | pytest 803 passed + 2 skipped（真 MySQL）· 752 passed + 4 skipped（未开）· ruff 全绿 · 文档守卫 7 组 + 39 测 · mvn 36 · App 未改未跑 · 无 UI 改动（不涉及真机测试） |
| [reports/2027-01-01-s1.77-night-audit.md](reports/2027-01-01-s1.77-night-audit.md) | S1.77 夜间维护：情景相对时间越界钳位（`1000-01-01` 下界、超长数字安全）+ 身份 `user_id` 统一规范（header/backend 规范正 BIGINT） | pytest 900 passed + 2 skipped（真 MySQL）· 846 passed + 4 skipped（未开）· ruff 全绿 · 文档守卫 7 组 + 39 测 · mvn 36 · App 未改未跑 · 无 UI 改动（不涉及真机测试） |

## 3. 新增文档怎么起头

ADR：

```markdown
# ADR-0007 标题（一句话说清决定）

- 状态：Proposed | Accepted | Superseded by ADR-XXXX
- 日期：YYYY-MM-DD
- 决策人：

## 背景（约束是什么，为什么现在必须决）
## 选项（至少两个，各自代价）
## 决定
## 后果（变好的、变差的、需要改的）
## 验证方式（怎么证明这个决定是对的）
```

SPEC：

```markdown
# 规格：<能力名> v1.0
## 范围 / 非目标
## 对外契约（请求、响应、事件、错误码）
## 不变量（必须永远成立的断言）
## 验收用例（可执行）
## 变更记录
```

REPORT：

```markdown
# 交付报告：<里程碑>
## 环境（版本、端口、依赖）
## 做了什么（文件级）
## 验证（命令 + 真实输出）
## 已知缺口与风险
## 结论（可交付 / 有条件交付 / 不可交付）
```
