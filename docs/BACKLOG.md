# 未完成事项清单（Backlog）

- 状态：活文档（每次交付后更新；做完的条目移到对应 REPORT，并从本表删除）
- 更新：2026-12-17
- 基线：`main` @ S1.57 提交（2026-12-17，见 `docs/reports/2026-12-17-s1.57-feature-flag-ui.md`）

## 0. 怎么读这份文档

1. **只写"没做完"的**。做了的事在 `docs/reports/` 里，不在这里重复。
2. 每条都有**验收标准**：能写成命令或可观察现象，否则不算条目，是愿望。
3. 优先级按"卡不卡产品可用"分：P0 阻断、P1 该做、P2 值得做、P3 以后。
4. 估算是"一个人、熟悉代码"的量级，不是承诺。

统计：**P0 3 条（A1、A2、A3 已交付）· P1 8 条（B2/B3/B4/B5/B6/B7/B8 已交付，剩 1 条 B1）· P2 10 条（C1、C2、C3、C4、C6、C7、C8、C9、C10 已交付，剩 1 条 C5）· P3 9 条（D4、D6（S1.28+S1.50）、D7、D8 已交付；D5 已交付五刀（S1.45/S1.46/S1.52/S1.56/S1.57）；D10 已交付五刀（S1.39/S1.40/S1.42/S1.44/S1.49，另追加 S1.41 桌宠改造，不计入原 42 条），剩 5 条（D1、D2、D3、D5、D10））· 原项目卫生债 0 条**，原计划 42 条 + 新增 C10，剩余 7 条（P1 1 + P2 1 + P3 5）。各批证据：E1/E3/E4/E5 见 `docs/reports/2026-11-08-s1.11-hygiene-debts.md`；E2/E6/E7 见 `docs/reports/2026-11-08-s1.12-e2-e6-e7.md`；E8/E13 见 `docs/reports/2026-11-08-s1.13-e8-e13.md`；E9/E10/E11/E12 见 `docs/reports/2026-11-08-s1.14-e9-e12.md`；A3 见 `docs/reports/2026-11-08-s1.15-doc-rag.md`；B5/B7 见 `docs/reports/2026-11-08-s1.16-ops.md`；B6 见 `docs/reports/2026-11-08-s1.17-admin-console.md`；C2 见 `docs/reports/2026-11-08-s1.18-profile.md`；B2/B4/C6 见 `docs/reports/2026-11-08-s1.19-b4-b2-pet.md`；B8 见 `docs/reports/2026-11-14-s1.23-auto-reconnect.md`；B3 收尾见 `docs/reports/2026-11-14-s1.24-stale-run-reaper.md`；C4 见 `docs/reports/2026-11-14-s1.25-citation-jump-links.md`；C8 见 `docs/reports/2026-11-14-s1.26-ci-docker-context.md`；C3 见 `docs/reports/2026-11-15-s1.27-memory-evals.md`；D6 见 `docs/reports/2026-11-15-s1.28-prompt-version.md`；D6 管理端透出见 `docs/reports/2026-12-04-s1.50-admin-message-meta.md`；C7 见 `docs/reports/2026-11-16-s1.29-capacity-baseline.md`；C7 上限见 `docs/reports/2026-11-17-s1.31-capacity-ceiling.md`；B7 App 入口见 `docs/reports/2026-11-17-s1.30-app-memory.md`；C9 见 `docs/reports/2026-11-18-s1.32-browser-e2e.md`；C9 配置隔离见 `docs/reports/2026-12-05-s1.51-e2e-config-isolation.md`；C10 见 `docs/reports/2026-11-18-s1.33-admin-model-config.md`；C10 浏览器 e2e 见 `docs/reports/2026-12-09-s1.55-e2e-memory-model.md`；C1 见 `docs/reports/2026-11-19-s1.34-memory-episodes.md`；D8 见 `docs/reports/2026-11-21-s1.36-agent-error-i18n.md`；D4 见 `docs/reports/2026-11-21-s1.37-admin-model-cost.md`；D7 见 `docs/reports/2026-11-22-s1.38-backup-restore.md`；D10 第一刀见 `docs/reports/2026-11-23-s1.39-a11y-nav-settings.md`；D10 第二刀见 `docs/reports/2026-11-24-s1.40-a11y-titles-cards.md`；S1.41 桌宠改造（用户追加）见 `docs/reports/2026-11-24-s1.41-pet-animal-context-menu.md`；D10 第三刀见 `docs/reports/2026-11-26-s1.42-a11y-forms-slider.md`；B4 告警收尾见 `docs/reports/2026-11-27-s1.43-dlq-alert.md`；D10 第四刀见 `docs/reports/2026-11-28-s1.44-a11y-contrast.md`；D5 第一刀见 `docs/reports/2026-11-29-s1.45-prompt-canary.md`；D5 第二刀见 `docs/reports/2026-11-30-s1.46-prompt-canary-admin.md`；S1.53 见 `docs/reports/2026-12-07-s1.53-init-sql.md`；S1.56 见 `docs/reports/2026-12-10-s1.56-feature-flags.md`；D5 第五刀见 `docs/reports/2026-12-17-s1.57-feature-flag-ui.md`。

---

## 1. P0：不做就没法叫"能用"

| # | 缺口 | 现状 | 依赖 / 卡点 | 验收标准 | 估算 |
|---|---|---|---|---|---|
| A1 | ~~**真实模型没跑过**~~ ✅ 已交付（2026-11-08） | 原状：全部验证基于 `tests/stub_llm.py`。现已有 `scripts/real_model_smoke.py` 用真 key 跑通 L1×3 + L2，见 `docs/reports/2026-11-08-a1-real-model-smoke.md` | — | 已验收：L1 P50 首 token 929 ms / P95 1064 ms、L2 调 `search_logs` 且引用 7001、`done.usage` 与 `agent_run` 一致（182/15、2286/108） | ✅ |
| A2 | ~~**App 没有会话列表**~~ ✅ 已交付（2026-11-08） | 原状：`ChatView.vue` 只用 `localStorage['petlumina-agent-session']` 记住最后一个会话；后端没有 `GET /agent/sessions`。现已有接口（分页 + 按最后消息时间倒序 + 本人隔离）与「历史会话」面板，见 `docs/reports/2026-11-08-a2-session-list.md` | — | 已验收：建 3 个会话、面板切换、刷新后仍在 | ✅ |
| A3 | ~~**文件 / 图片 / 视频分析（RAG）**~~ ✅ 已交付（2026-11-08） | `doc_file`/`doc_chunk` + 解析管道 + hash 嵌入检索 + `search_docs` 工具 + App 附件入口；图片/视频因本机缺 `tesseract`/`ffmpeg` 降级为"不支持并给原因" | 见 `docs/reports/2026-11-08-s1.15-doc-rag.md`；`rag_smoke` 10/10 | 已完成 |

---

## 2. P1：该做，缺了用户会觉得"半成品"

| # | 缺口 | 现状 | 依赖 / 卡点 | 验收标准 | 估算 |
|---|---|---|---|---|---|
| B1 | **RocketMQ 生产实现（S1.9-c）** | 只有 `TaskQueue` 抽象 + 内存/Redis 实现；ADR-0009 定的是"MQ 在 Java 侧" | 本机无 broker、无 Docker；Java 需引 `rocketmq-spring-boot-starter` | 起一个 broker，Python 侧通过 `TaskQueue` 适配器收发；`tasks_smoke` 在 MQ 后端下 8/8 | 2–3 天 |
| B2 | ✅ **多副本韧性**（2026-11-08 / 2026-12-02，S1.19 / S1.48） | 已交付：8099/8100 双副本，`scripts.multi_replica_smoke` 8/8（跨副本事件回放、同幂等键同 run、任务不重复消费、记忆共享、限流共享）；**熔断跨副本共享**：`CIRCUIT_BACKEND=redis` 时 `RedisCircuitBreaker` 用 `fail/open/tripped/probe/trips` 键共享，冷却 TTL 驱动、跨副本唯一探测、Redis 不可读 fail-open（`/readyz` 显示 `unknown` 不摘流量，见 ADR-0010） | 无剩余（默认 `memory` 仅单副本；Redis 故障时熔断退化为不生效，由监控兜底） | 已达成：两个实例同时在线 8 项全过；跨副本熔断用例 `test_circuit_shared.py` 8 例（假 Redis）+ 2 例（真 Redis：A 跳闸后 B 的 `/readyz` 503）；全量 372 passed + 3 skipped、开 Redis 374 + 1、ruff 全绿 | 已完成 |
| B3 | ✅ **`processing` 泄漏扫描 + 僵死 run 收敛** | 已全部交付：`claimed` ZSET + 巡检搬回（`attempt+1`，2026-11-08 S1.16）；僵尸 run 由 `app/runtime/janitor.py` 收敛（启动收尸 + 60s 定时巡检，2026-11-14 S1.24） | 无剩余 | 已达成：消费者卡住 60s 后消息被另一 worker 接手、`processing` 不长期堆积（`scripts.ops_smoke` 第 10–11 项）；`running` 超 15 分钟被标记 `cancelled` 且 `error` 写明原因（管理端 `AdminRunOut.error` 可见）；不误杀/幂等/上线即收尸/配置护栏 4 条用例 | 0.5 天 |
| B4 | ✅ **死信自动重试与告警**（2026-11-08 / 2026-11-27，S1.19 / S1.43） | 已交付：失败进 `:retry` ZSET 指数退避（`5s→600s` 封顶）、到期提升、`redrives` 有界自动重投（默认关闭）；死信数 ≥ `TASK_DLQ_ALERT_THRESHOLD` 打 WARNING，`pet_agent_dlq_depth{topic}` + `pet_agent_dlq_alerts_total{topic}` 进 `/metrics`，计数含坏 payload | 无剩余（坏 payload 仍需人工清理，告警会持续） | 已达成：退避/到期/上限三条用例 + 真机退避链；S1.43 新增计数含坏 payload、越线只告警一次、回落后重报、0 关闭、按 topic 隔离 5 条用例；`pytest` 334 passed + 1 skipped、ruff 全绿 | 已完成 |
| B5 | ✅ **可观测缺指标**（2026-11-08，S1.16） | 已交付 `/metrics`（6 个指标）；**trace 未做**（Langfuse 仍是可选项） | 剩余部分需选型 Langfuse / OpenTelemetry | 已达成：`pet_agent_runs_total{route,status}`、`tokens_total{direction}`、`tool_calls_total{tool,ok}`、`queue_depth{topic}`、HTTP 两项；**待办**：一次 run 在 trace 里能看到对应 span | 2 天 |
| B6 | ✅ **管理端缺"队列页 / 记忆页 / 知识图谱"**（2026-11-08，S1.17） | 已交付三页：队列运维（现场 + 死信重放）、长期记忆（按用户查/删）、知识图谱（宠物—事实—事件三层力导向图）；后端补 `DELETE /agent/admin/memory` 与 `GET /agent/admin/graph` | 前端工作量 | 已达成：Edge 实点三页 + `test_admin.py` 两例（删记忆审计、三层图谱） | 已完成 |
| B7 | ✅ **记忆不可删、不可导出**（2026-11-08，S1.16） | 已交付：后端 `DELETE /agent/memory/me` 与 `GET /agent/memory/me/export`（S1.16）、管理端记忆页（B6，S1.17）、App「我的记忆」页（S1.30：通用+每宠合并展示 / 范围筛选 / 二次确认删除 / 聚合导出） | 隐私合规要求 | 已达成：删除后导出为空、下一轮不再注入（`test_memory_api.py` 5 例 + `scripts.ops_smoke`）；App 端证据见 `docs/reports/2026-11-17-s1.30-app-memory.md`（155 tests + tsc 0 + build 0）；**待办**：宠物多时的后端聚合接口（当前 N+1 请求，≤3 只可接受）；真机浏览器 e2e 已由 S1.55 覆盖（对话写入→我的记忆删除→刷新空态），见 `docs/reports/2026-12-09-s1.55-e2e-memory-model.md` | 已完成 |
| B8 | ✅ **前端断线自动重连**（2026-11-14，S1.23） | 已交付：后端把 run 生命周期从 HTTP 连接里拆出来（`RunSupervisor` 托管执行 + `?follow=1` 挂到终态），前端 `resilientChat.ts` 按 `[3s,3s,6s]` 重连、`after` 恒为已收最大 id、界面显示「正在重连（第 N 次）」；顺带修掉内存仓储 `get_run` 状态永停 `running` 的缺陷 | 剩余：跨副本依赖 Redis 事件日志（已支持，见 B2）；无取消接口（另立需求） | 已达成：`test_reconnect.py` 5 例（关消费端不取消运行 / 游标续传不重不漏 / 跟随等到 done / 快照语义不变 / 幂等不二次执行）、`resilientChat.spec.ts` 8 例、全量 backend 202 passed + 1 skipped、App 136 tests + tsc 0 + build 0 | ✅ |

---

## 3. P2：值得做，做之前要先定方案

| # | 缺口 | 现状 | 依赖 / 卡点 | 验收标准 | 估算 |
|---|---|---|---|---|---|
| C1 | ✅ **情景记忆 `memory_episode`**（2026-11-19，S1.34） | 已交付第一刀：对话规则抽取 10 类事件（洗澡/驱虫/疫苗/体检/就医/绝育/美容/剪指甲/呕吐/腹泻）+ 相对时间归一到日、问句/否定/习惯不写；`source_message_id` 指回原消息，`(user_id, source_message_id)` 唯一保证队列重复投递幂等；召回用事件类型命中 + 字符重叠 + 90 天新鲜度（阈值 0.50，最多 3 条）注入 system；新增 `GET/DELETE /agent/memory/me/episodes`，导出升 v2 含 `episodes`。**未做**：向量语义召回、结构化日志/健康行回填、同一条消息多事件 | 向量库选型（pgvector）只剩语义召回这一层；结构化回填依赖日志/健康写路径接入 | 已达成：两轮对话「上周给豆豆洗澡了」→「上次洗澡是什么时候」能召回情景并带日期与来源消息 id（`test_api.py` 集成用例）；`pytest` 283 passed + 1 skipped、`ruff` 全绿；证据 `docs/reports/2026-11-19-s1.34-memory-episodes.md` | 已完成（首刀 0.5 天） |
| C2 | ✅ **用户画像 `profile_snapshot`**（2026-11-08，S1.18） | 已交付：版本化快照 + 确定性 builder + 记忆消费后重算 + 四接口 + 管理端画像页 | `routine`/行为趋势、人工修正、版本 diff、画像导出仍未做 | 已达成：`test_profile.py` 20 例、真机 `v2 facts=3`、Edge 实点画像页；**待办**：从日志聚合作息 | 已完成 |
| C3 | ✅ **记忆抽取质量评测**（2026-11-15，S1.27） | 已交付：`memory` 套件 2→48 条（`mem-ext-*` 28 / `mem-neg-*` 8 / `mem-dialect-*` 5 / `mem-multi-*` 4 / `turns` 3），`run_memory` 拆成 `extract`（事实集合全等 + `forbid`）/ `observe`（真跑 `MemoryService`，校验 `pets` 与 `ops`）/ `turns` 三种形状，阈值 1.0→0.9；先红后绿量出 5 类真实缺陷并修 `app/memory/extract.py`（问句当名字、过敏值吞副词、偏好值带动词、裸「喜欢」误抽、否定句全漏） | 剩余：真机日志抽样回填用例、阈值提到 0.95、同义值改成候选列表；方言只有粤/川渝/东北各 1–2 条且是手写标注 | 已达成：`memory 48/48 = 100%`、`routing 15/15`、`safety 6/6`、`pytest` 222 例（221 通过 + 1 跳过，MySQL 变体未开 DSN）、`ruff` 全绿；统计口径见 `docs/reports/2026-11-15-s1.27-memory-evals.md` | 已完成 |
| C4 | ✅ **引用回跳 locator 化**（2026-11-14，S1.25） | 已交付：`citation.locator` 改为 App 内路由（`/log/{id}`、`/post/{id}`、`/pet-detail/{id}`、`/weekly-health-detail?petId=…&date=…`）；新增只读工具 `search_posts` 补上帖子引用来源；前端 `citationRoute()` 不再按 kind 硬编码，老会话按 kind 兜底 | 未做：真机人工点一次（本机 Java 8080 未起） | 已达成：健康引用带周记录最大日期并高亮定位、帖子引用跳 `/post/{id}`；`test_citations.py` 7 例 + `e2e_smoke` 10/10 里 citation 已是 `/log/7001` | |
| C5 | **语音链路** | 无 | 参考 Open-LLM-VTuber（本地 ASR/TTS + 打断） | 浏览器录音 → 转写 → 走同一 `POST /agent/chat`；TTS 可关 | 5 天 |
| C6 | ✅ **桌宠（引擎版：canvas + 程序化动画）**（2026-11-08，S1.19 档 A → S1.20 分层 SVG → S1.21 图片生成 → S1.22 照 dsh-pet 重写引擎） | 已交付：①照 `dsh-pet` 源码同构的引擎——权重分档/播完回链/工作六态/睡觉三段/弹簧拖拽+甩出封顶+落地挤压/命中区保底；②29 段程序化动画 + 13 种道具 + 气泡 + 长按菜单（吃白饭/打盹/叫醒/去聊天/收起）；③全局挂件（换页面不丢）+ 登录页不渲染 + 位置归一化持久化；④图片生成形象沿用 S1.21 管线。**未做**：视频素材档、Live2D/VRM、音频 | 剩余：引入 dsh-pet 视频素材（需署名/非商用确认）、手动涂抹修正、音效与语音、余额/工作时长事件刷新 | 已达成：App 128 tests（引擎 45 + 外壳 10）、tsc 0、build 0、真机首页/对话页/登录页三态 + 帧差 4879 | 9 天 |
| C7 | ✅ **压测与容量基线**（2026-11-16，S1.29） | 已交付：`scripts/load_baseline.py`（无新依赖、逐档重启 app、SSE 首个 `delta` 计时、进程树峰值工作集、`/metrics` 对账）+ 16 条纯函数单测；桩 `tests/stub_llm.py` 的 `time.sleep` 改 `asyncio.sleep` 并把首 token 延迟/帧间隔/每帧字数参数化 | 剩余：L2（工具链最多 6 跳）与真模型长尾分布未量；单实例上限已扫（S1.31：首 token P95 口径 140 并发达标 / 150 超限） | 已达成：20 并发 × 40 请求 40/40 成功、错误率 0%、首 token P50 1151ms / P95 1201ms（桩固定 900ms → 服务侧开销 301ms）、峰值工作集 97MB；证据 `docs/reports/2026-11-16-s1.29-capacity-baseline.md`；S1.31 每档 300 请求扫到 150 并发：140 达标（首 token P95 2994ms）、150 两次 3100/3202ms，错误率 0%，证据 `docs/reports/2026-11-17-s1.31-capacity-ceiling.md` | 2 天 |
| C8 | ✅ **CI 真正跑通**（2026-11-14，S1.26） | 已交付：`docker build` 的构建上下文写重（`defaults.run.working-directory: backend-agent` + `docker build ... backend-agent` → 上下文变成 `backend-agent/backend-agent`）从 S1.6 起 34 次运行 34 次红，已改成 `.`；`on.push` 加 `branches: [main]` 避免推标签重复触发。CI 运行 #35 两个 job 全绿（53 秒）。**S1.47 收尾**：新增 `app-ci.yml`（App `vue-tsc` + 251 例 vitest + build）、`web-ci.yml`（管理端 `vue-tsc` + build）、`backend-ci.yml`（Java 27 例 `mvn test`），各自按目录路径触发，不并进 `agent-ci.yml`（`paths` 过滤是工作流级粒度） | 无剩余（e2e 接入归 C9） | 已达成：Actions 上 `lint + test + evals` 与 `docker build` 两个 job 绿（run #35，`conclusion=success`）；三套新工作流 7 条命令在干净副本全部退出码 0，且首跑 `app-ci #1` / `web-ci #1` / `backend-ci #1` 在 Actions 上全 success，证据 `docs/reports/2026-12-01-s1.47-ci-coverage.md` | 0.5 天 |
| C9 | ✅ **前端 e2e 自动化**（2026-11-18，S1.32） | 已交付：Playwright + 系统 Edge（`channel: msedge`）+ 固定桩；`scripts/e2e-stack.ps1` 一条命令起停 stub_java/stub_llm/Agent/App/管理端；五条用例真实跑通（S1.32 三条：App 登录→对话→引用回跳、管理员会话详情、429 提示+重试；S1.55 两条：我的记忆写入/删除/刷新空态、管理员模型配置测试/保存/禁用回退） | 剩余：接入 CI；管理端 `npm run build` 在本机需把 `TEMP/TMP/ESBUILD_TMPDIR` 指向仓库内目录（环境问题，已记录） | 已达成：e2e `3 passed (22.2s)`、runner exit 0；**S1.51（2026-12-05）修掉本机 `data/model-config.json` 顶掉桩模型的污染，三条用例 `3 passed (15.3s)`、管理端用例真实执行**；**S1.55（2026-12-09）补两条页面链路，`5 passed (24.9s)`**；App 155 tests + `vue-tsc` 0 + build 0；`pytest` 249 例（248 通过 + 1 跳过，未开 DSN） | 2 天 |
| C10 | ✅ **管理员统一模型配置**（2026-11-18，S1.33） | 已交付：管理端「模型配置」页 + `GET/PUT/POST /agent/admin/model-config*`；单行表 `agent_model_config` / memory JSON；Key 加密且只回显末 4 位；测试连接、保存前构建、热切换、env 回退 | 剩余：真机 MySQL DSN 验证、KMS/私网地址白名单；浏览器点击已由 S1.55 覆盖（环境变量兜底→测试连接→保存热应用→禁用回退），见 `docs/reports/2026-12-09-s1.55-e2e-memory-model.md` | 已达成：`pytest` **258 例（257 通过 + 1 跳过）**、新增 9 例模型配置测试、`ruff` 全绿；管理端 `vue-tsc` 0 + build 0（2303 modules，18.21s）；证据 `docs/reports/2026-11-18-s1.33-admin-model-config.md` | 已完成 |

---

## 4. P3：以后再说（先记着，别忘）

| # | 缺口 | 说明 |
|---|---|---|
| D1 | 多模态生成 | 桌宠形象由"部件库拼装"起步，生成式形象（单图→可动）属远期 |
| D2 | 规划层 L3（Plan-Execute） | 现在只有 L1/L2；L3 需要子任务编排与中断恢复，等真实需求出现再做 |
| D3 | 多租户 / 团队账号 | 现在一圈一人；多宠共享账号下的记忆归属需要重新设计 |
| D4 | ✅ **数据看板：成本按模型分账**（2026-11-21，S1.37） | 已交付：`GET /agent/admin/usage` 增 `by_model`（模型、runs、prompt/completion/total tokens、`cost_usd`）；memory 与 MySQL 同口径，空模型归 `unknown`，分账合计可对回顶层总量；单价由 `PET_AGENT_MODEL_PRICES`（USD / 1M tokens）配置，未配置 `cost_usd=null`；管理端会话工作台新增「按模型分账」表。**剩余**：MySQL 查询未开 DSN 真库验证；价格是当前配置快照，不是财务结算账 | 无外部依赖，已本地完成 | 已达成：`pytest` **290 passed + 1 skipped**（未开 DSN）、`ruff` 全绿；管理端 `vue-tsc -b` 0 + `npm run build` 0；证据 `docs/reports/2026-11-21-s1.37-admin-model-cost.md` | 已完成（0.5 天） |
| D5 | 灰度与回滚（五刀已交付，2026-11-29 / 11-30 / 12-06 / 12-10 / 12-17） | 已交付：①按用户稳定分流的提示词灰度——`PET_AGENT_PROMPT_CANARY_VERSION` + `PET_AGENT_PROMPT_CANARY_PERCENT`（0–100），按 `sha256(user_id) % 100` 分桶，同一用户恒定；assistant `meta.prompt_version`/`prompt_canary` 与 `run started`/`run finished` 日志记录实际版本；未登记版本/比例 0 失败关闭回稳定版，启动告警一次。②管理端热配置——新增单行表 `agent_prompt_canary`（`v2.20`）与 `GET/PUT /agent/admin/prompt-canary`，管理员运行时改版本/比例，保存后本副本下一次 run 生效、多副本按 TTL（默认 5s）收敛；DB 行优先 env，`percent=0` 显式关闭，未知版本/等于稳定版 400、越界 422，存储故障保留上次好值；管理端「提示词灰度」页。③`DONE` 事件暴露版本（S1.52）——`done` 增 `prompt_version`/`prompt_canary`，事件日志回放原样保留；`replay_mode="from_db"` 只用能确认属于本 run 的 assistant `meta` 回填，无法确认时版本/金丝雀/`message_id` 均为 `null`，不重新分桶；App `DoneEvent` 只同步可选类型，不做 A/B 展示。④通用 feature flag（S1.56）——`GET /agent/features` 客户端只读求值，管理员 `GET/PUT/DELETE /agent/admin/feature-flags`；每 key 总开关 + 稳定百分比 + 渠道/地域/设备清单（空=不限，缺上下文失败关闭）；文件/MySQL 双存储、保存即生效、TTL 收敛、读失败保留最后好值；新增表 `agent_feature_flag`（`v2.22`）与 I54。⑤消费端（S1.57）——管理端新增 `/agent/feature-flags` 页面（列表/新建/编辑/删除 + 前端校验）；App 新增 `fetchFeatures` 与 Pinia feature flags store（登录初始化并发拉取、失败关闭、登出 reset + 代次防止在途回填），`app.memory_entry` 控制个人中心「我的记忆」入口与 `/my-memory` 路由门控（直达重定向 `/profile`）。**剩余**：服务端业务按开关分流（如新功能/模型降级，开关不是权限边界）、真机库执行 `v2.22`。证据：`pytest` **364 passed + 1 skipped**（第一、二刀）、`ruff` 全绿、管理端 `vue-tsc -b` + build 0、`docs/reports/2026-11-29-s1.45-prompt-canary.md`、`docs/reports/2026-11-30-s1.46-prompt-canary-admin.md`、`docs/reports/2026-12-06-s1.52-done-prompt-version.md`（第三刀：backend 378 passed + 3 skipped，未开 DSN/Redis；App 260 tests + `vue-tsc -b` 0 + build 0；Java 27 例）、`docs/reports/2026-12-10-s1.56-feature-flags.md`（第四刀：backend 392 passed + 3 skipped、`mvn test` 33 例、ruff 全绿；App 未改未跑）、`docs/reports/2026-12-17-s1.57-feature-flag-ui.md`（第五刀：App 40 files / 272 tests + build 0、管理端 build 0、e2e 7 passed、backend 392 passed + 3 skipped、`mvn test` 33 例） |
| D6 | ✅ **Prompt 版本管理**（2026-11-15 / 2026-12-04，S1.28 / S1.50） | 已交付：`SYSTEM_PROMPT` 从 `app/graph/nodes.py` 搬到 `app/graph/prompts.py` 的版本登记表（`PROMPT_VERSIONS` 只增不改 + `FROZEN_SHA256` 手写冻结哈希；当前 `2026-11-15.1`，270 字，sha256 `a04df4e3…6806c9`），`nodes.SYSTEM_PROMPT` 名字不变；改正文不升版本 → 单测红（变异实验：改成「4 句以内」后 2 条红、还原即绿）；run 的 assistant `meta` 与 `run finished` 日志都带 `prompt_version`。S1.50 收尾：管理端 `GET /agent/admin/sessions/{id}` 的消息新增 `meta`，会话详情页展示 assistant 实际 `prompt_version`/金丝雀/模型/注入记忆量；MySQL `list_messages` 同步补读 `meta`（旧实现只 SELECT 六列，真库读不到）；App 消息接口仍不返回 `meta`。剩余限制：版本号靠人手写日期；拦不住「同时改正文+哈希且故意不升版本」；管理端浏览器实点已由 S1.51 e2e 覆盖（三条 3 passed，管理端用例真实执行；前置失败根因见 S1.51 报告）。证据 `docs/reports/2026-11-15-s1.28-prompt-version.md`（`pytest` 229 例 0 失败 1 跳过、`evals` 69 条全绿、`ruff` 全绿）、`docs/reports/2026-12-04-s1.50-admin-message-meta.md`（backend 默认 373 passed + 3 skipped、Redis 375+1、DSN 389+2、全开 391；管理端 build 0） |
| D7 | ✅ **备份与恢复演练**（2026-11-22，S1.38） | 已交付：`backend-agent/scripts/backup_restore.py` 三命令——`backup`（`mysqldump --single-transaction` + Redis `BGSAVE` 拷 RDB + sha256 清单，口令脱敏）、`verify`（离线校验文件/哈希/gzip/表数/RDB 魔数，篡改退出 1）、`drill`（MySQL 恢复进 `petlumina_drill_*` 临时库逐表比对、Redis 临时端口/目录比对，结束强制清理）；37 例单测。**剩余**：未做定时调度/保留轮转/异地存储/加密；Windows `redis-cli --rdb` 文本模式损坏，默认走 BGSAVE 拷贝 | 已达成：真机 MySQL 8.0.29 27/27 表一致（28419 ms）、Redis 5.0.14.1 1/1 DB/4 键一致（1774 ms），临时库/实例已清理；`pytest` 327 passed + 1 skipped（未开 DSN）、`ruff` 全绿；证据 `docs/reports/2026-11-22-s1.38-backup-restore.md` | 已完成（0.5 天） |
| D8 | ✅ **Agent 错误码三语化**（2026-11-21，S1.36） | 已交付：新增 `src/utils/agentError.ts`——14 个服务端 code + `http_<status>` → `agentError.*`，`rate_limited`/`circuit_open` 带 `retry_after_s` 时用 `*WithRetry`（向上取整）；`chatStream` 透出 `errorCode`/`retryAfterS`；`AgentRequestError.detail` 解析 `detail.retry_after_s` 与 `Retry-After`；对话页上传/发送/SSE 错误与「我的记忆」统一走 `translateAgentError`；`agentError` 20 键三语同步；SPEC 增 4.3.1 与 I46。剩余：管理端/Java 错误未纳入（当前范围只到 App Agent 链路）；服务端 `message` 仍中文兜底 | 未覆盖 `pet-lumina-web`、Java `/api/v1` 错误；翻译为手写，未做真机语言切换人工验收 | 已达成：`agentError.spec.ts` 8 例、`chatStream.spec.ts` 12 例、`ChatView.error.spec.ts` 4 例、`ChatView.a11y.spec.ts` 6 例、`MyMemory.spec.ts` 8 例；全量 `vitest` 176/176（19 文件）、`vue-tsc -b` 0、`npm run build` 0；后端 283 passed + 1 skipped、`ruff` 全绿（本轮无后端改动）；证据 `docs/reports/2026-11-21-s1.36-agent-error-i18n.md` | 已完成（0.5 天） |
| D9 | ✅ **对话页无障碍基线**（2026-11-20，S1.35） | 已交付：消息区 `role=region` + 名称 + `aria-busy` + 可聚焦；独立 `role=status` 播报区只报「开始回复 / 回复完成」，避免流式 delta 刷屏；错误条 `role=alert`；标题改 `h1`；输入框 `aria-label` + `aria-describedby` 指向免责说明；历史面板 `aria-modal`、打开聚焦、`Tab` 圈定、`Esc` 关闭、关闭还焦点；`chat.a11y.*` 三语。剩余：真实读屏人工验收；全站其余页面未覆盖（见 D10） | 读屏软件人工体验（NVDA/VoiceOver）需真机；`inert` 背景禁用、动效降级未做 | 已达成：`ChatView.a11y.spec.ts` 6/6；全量 `vitest` 161/161（17 文件）、`vue-tsc -b` 0、`npm run build` 0；证据 `docs/reports/2026-11-20-s1.35-chat-a11y.md` | 已完成（0.5 天） |
| D10 | 全站无障碍审计（五刀已交付，2026-12-03） | 已交付第一刀（S1.39）：底部导航 5 个原生按钮 + 导航名称 + `aria-current`；Toast `role=status` / 错误 `alert` / 关闭按钮名称；通用设置页 `h1`、返回名称、两个 `switch`、语言弹窗 `dialog` + 打开聚焦 + `Tab` 循环 + `Esc` 还焦点；全局 `:focus-visible` 与 `prefers-reduced-motion`。已交付第二刀（S1.40）：31 个具名路由 `document.title`（切语言同步刷新）、社区帖子/生活记录卡片改 `RouterLink` + 可读名称、头像 `alt=""`、内容图 `alt`、纯图标按钮 `aria-label`、装饰图标 `aria-hidden`；详情页正文图与返回/分享按钮同步补齐。已交付第三刀（S1.42）：Login/SignUp/AddPet/AddReminder/EditProfile/AccountSecurity 六表单内联 `role=alert` + `aria-invalid`/`aria-describedby` + 校验失败焦点；`TrendingSlider` 区域名称/真实链接/自动播放暂停与减弱动效/按钮名称与 `disabled`；`PostDetail` 作者头像与昵称改 `RouterLink`；9 个三语 key。已交付第四刀（S1.44）：新增 `src/a11y` 静态对比度审计（tailwind 色板单一来源、标签栈继承背景、占位符与图标分档），53 文件 617 对全绿；修复 50 条违规（placeholder 1.87、primary/primary-container 2.37、outline 小字 4.25、amber/emerald/red 及透明度偏低等）。已交付第五刀（S1.49）：`src/a11y` 增加暗色模式——解析 `style.css` 的 `.dark` 色板并复刻 `!important`/构建顺序的真实层叠，输入控件、占位符、玻璃与透明度背景特判；`data-contrast-ignore` 用于图片/渐变叠层显式豁免；暗色首跑 22 条违规、亮色补 `white/black` 后暴露 10 条叠层误报，修复后亮/暗均 0；App 260 tests + `vue-tsc -b` 0 + build 0。**剩余**：NVDA/VoiceOver 人工验收 | 真实读屏需真机 | 关键页面键盘可走通、读屏可读、对比度达 WCAG AA；动效降级可关（第一至五刀已达成导航/Toast/设置页/路由标题/主列表卡片/表单错误/热点与作者链接/全站亮色与暗色对比度；真实读屏尚未验收） | 剩余约 0.5 天（需真机） |

---

## 5. 原项目卫生债（S0）——**已清零（2026-11-08）**

E1–E13 全部完成，本表不再列条目。证据分布：

| 批次 | 覆盖 | 报告 |
|---|---|---|
| S1.11 | E1 验证码、E3 管理端类型门禁、E4 社区分类、E5 今日提醒 | `docs/reports/2026-11-08-s1.11-hygiene-debts.md` |
| S1.12 | E2 广播已读、E6 `sortField`、E7 真实 HTTP 状态码 | `docs/reports/2026-11-08-s1.12-e2-e6-e7.md` |
| S1.13 | E8 仪表盘聚合、E13 数据库口令出仓库 | `docs/reports/2026-11-08-s1.13-e8-e13.md` |
| S1.14 | E9 违规管理、E10 管理端用户增改、E11 前端类型/假数据、E12 话题归属 | `docs/reports/2026-11-08-s1.14-e9-e12.md` |

遗留观察（不构成卫生债，随对应里程碑处理）：S1.53（2026-12-07）已把 v2.10–v2.20 合并进 `backend/sql/init.sql`（29 表），新库单跑 init 与旧 init+全部迁移的 `information_schema`（tables/columns/indexes/checks）零差异；旧 init 负控让守卫测试 3/3 红。S1.54（2026-12-08）已消除 collation 混用：v2.13–v2.16 新建的五张表（`notification_read`/`sensitive_word`/`violation_record`/`doc_file`/`doc_chunk`）在默认 0900 的库上会继承 `utf8mb4_0900_ai_ci`，新增 `v2.21-collation-unify.sql` 逐表 `CONVERT` 到 `utf8mb4_unicode_ci`（可重复执行），init 与三个迁移的建表改为显式 `COLLATE`，并加 3 例静态守卫（全 SQL 目录禁 0900）；临时库从 5 表混用复现到 0 表/0 列。**剩余**：真机 `petlumina` 仍缺 v2.18/v2.20 两张表，已有库按迁移顺序补；真机五表 collation 仍未执行 v2.21（需单独维护窗口，本轮只演练不改业务库）。见 `docs/reports/2026-12-07-s1.53-init-sql.md` 与 `docs/reports/2026-12-08-s1.54-collation-unify.md`。

---

## 6. 里程碑映射

| 里程碑 | 覆盖本条目的 |
|---|---|
| S1.9-c | B1（RocketMQ） |
| S1.43 | B4（死信告警收尾） |
| S2 记忆扩展 | ~~B6（记忆页/图谱页）~~ ✅ S1.17、B7 ✅、C1、C2、C3 |
| S2.5 韧性 | B2、B3、B5、C7、C8 |
| S3 多模态 | A3、C4、C5 |
| S4 桌宠 | C6、D1 |
| S0 卫生债 | E1–E13（可随时插入，不占里程碑） |

## 7. 建议的下一步

1. ~~A2 会话列表~~ ✅ 2026-11-08 已交付（`GET /agent/sessions` + App「历史会话」面板）。
2. ~~A1 真实模型冒烟~~ ✅ 2026-11-08 已交付（真 key 跑通 L1×3 + L2，并抓到"僵死 run"问题，见 B3）。
3. ~~**E1 / E3 / E4 / E5 四个小修**~~ ✅ 已完成（2026-11-08）。
4. ~~**E2 / E6 / E7 三个小修**~~ ✅ 已完成（2026-11-08）：广播已读改用 `notification_read` 表、`sortField` 白名单生效、错误码映射真实 HTTP 状态；下一批建议 E8 / E13（仪表盘 N+1、明文密码）。
5. ~~**E8 / E13**~~ ✅ 已完成（2026-11-08）：仪表盘趋势改一次 `GROUP BY`、宠物分布改聚合、热门帖作者改批量查；数据库口令移出仓库（环境变量 / `application-local.yml`，且在全仓库清掉了明文）。见 `docs/reports/2026-11-08-s1.13-e8-e13.md`。
6. ~~**E9 / E10 / E11 / E12**~~ ✅ 已完成（2026-11-08）：违规管理接真实接口、管理端新增/编辑用户真落库、话题归属改 `post.topic_id`、App `as any` 清零 + 假数据下架。见 `docs/reports/2026-11-08-s1.14-e9-e12.md`。**卫生债至此清零**，下一批建议 A3（文件/图片/视频 RAG）或 B1（RocketMQ）。
7. ~~**A3 文档问答 RAG**~~ ✅ 已完成（2026-11-08）：`doc_file`/`doc_chunk` + 解析/切分/嵌入/检索 + `search_docs` 工具 + App 附件入口，`rag_smoke` 10/10。见 `docs/reports/2026-11-08-s1.15-doc-rag.md`。
8. ~~**B3 / B5 / B7 运维三件套**~~ ✅ 已完成（2026-11-08）：在途消息巡检回收（`claimed` ZSET + `attempt+1`）、`/metrics` 六个指标、记忆删除/导出；`ops_smoke` 11/11。见 `docs/reports/2026-11-08-s1.16-ops.md`。
9. ~~**B6 管理端三页**~~ ✅ 已完成（2026-11-08）：队列运维（现场 + 死信重放）、长期记忆（查/删）、知识图谱（宠物—事实—事件）；Edge 实点三页，`pytest` 183 passed。见 `docs/reports/2026-11-08-s1.17-admin-console.md`。
10. ~~**C2 用户画像**~~ ✅ 已完成（2026-11-08）：`profile_snapshot` 版本化快照 + 确定性 builder + 记忆消费后重算 + 四接口 + 管理端画像页；`pytest` 203 passed、真机 `v2 facts=3`、Edge 实点。见 `docs/reports/2026-11-08-s1.18-profile.md`。
11. ~~**B4 死信自动重试 / B2 多副本 / C6 桌宠**~~ ✅ 已完成（2026-11-08，S1.19）：退避 `5s→600s` 封顶 + `redrives` 有界重投（默认关）；双副本 `multi_replica_smoke` 8/8；桌宠档 A（纯函数状态机 + H5 组件）。`pytest` 208 passed、App 50 tests。见 `docs/reports/2026-11-08-s1.19-b4-b2-pet.md`。下一批建议 **B3 僵死 run 收敛**、**C1 `memory_episode` 情景记忆** 或 **B1 RocketMQ**。
12. ~~**C1 情景记忆（第一刀）**~~ ✅ 已完成（2026-11-19，S1.34）：写入 `memory_episode` 并带来源消息 id、按来源消息幂等、确定性召回注入 system、列表/删除/导出 v2；`pytest` 283 passed + 1 skipped、`ruff` 全绿。见 `docs/reports/2026-11-19-s1.34-memory-episodes.md`。**剩余**：向量语义召回（S2）、结构化日志/健康行回填。
13. ~~**D4 成本按模型分账**~~ ✅ 已完成（2026-11-21，S1.37）：`by_model` + `PET_AGENT_MODEL_PRICES` + 管理端表格；`pytest` 290 passed + 1 skipped、管理端 `vue-tsc` 0 + build 0。见 `docs/reports/2026-11-21-s1.37-admin-model-cost.md`。下一批建议 **B1 RocketMQ**（需先有 broker）或 **C5 语音链路**（均需外部依赖/多日预算）；无外部依赖的小切片只剩 **D10 全站 a11y 审计**。
14. ~~**D10 全站无障碍审计（第一刀）**~~ ✅ 已完成（2026-11-23，S1.39）：底部导航原生按钮 + `aria-current`、Toast live region、设置页 `switch`/`dialog` 焦点闭环、全局焦点环与 `prefers-reduced-motion`；App 191 tests（22 文件）+ `vue-tsc -b` 0 + build 0。见 `docs/reports/2026-11-23-s1.39-a11y-nav-settings.md`。**剩余**：社区/日志卡片、图片 `alt`、表单错误播报、路由标题、对比度与真实读屏人工验收（约 2.5 天）。
15. ~~**D10 全站无障碍审计（第二刀）**~~ ✅ 已完成（2026-11-24，S1.40）：31 个具名路由 `document.title` + 语言切换联动；`PostFeed`/`LogCard` 改 `RouterLink` + 可读名称；头像/内容图 `alt`、图标按钮名称、装饰图标 `aria-hidden`；详情页同步补齐。App 207 tests（25 文件）+ `vue-tsc -b` 0 + build 0。见 `docs/reports/2026-11-24-s1.40-a11y-titles-cards.md`。**剩余**：表单错误播报、对比度扫描、真实读屏人工验收、`TrendingSlider` 卡片与详情页作者头像键盘化（约 2 天）。无外部依赖的小切片仍只剩 D10。

16. ~~**S1.41 桌宠动物形象与右键动作菜单（用户追加）**~~ ✅ 已完成（2026-11-24）：按 `Pet.type` 切换橘猫/柴犬/奶油兔三只 200×240 SVG（PetStudio 自定义精灵仍优先）；右键/长按/键盘在宠物上方打开 8 项动作菜单，睡眠时禁用动作，支持 Escape/点外部关闭、视口夹取；App 215 tests（26 文件）+ `vue-tsc -b` 0 + build 0。真实触屏与离线图标字体未验收。见 `docs/reports/2026-11-24-s1.41-pet-animal-context-menu.md`。

17. ~~**D10 全站无障碍审计（第三刀）**~~ ✅ 已完成（2026-11-26，S1.42）：六个表单校验失败改表单内 `role="alert"` + `aria-invalid`/`aria-describedby` + 焦点首字段；`TrendingSlider` 改真实链接、hover/focus 暂停、`prefers-reduced-motion` 不自动播放、按钮名称与 `disabled`；`PostDetail` 作者头像/昵称改 `RouterLink`；9 个三语 key。四个表单补 11 例独立 spec（空提交/焦点/清除/密码不一致）。App 242 tests（36 文件）+ `vue-tsc -b` 0 + build 0。见 `docs/reports/2026-11-26-s1.42-a11y-forms-slider.md`。

18. ~~**D10 全站无障碍审计（第四刀：对比度）**~~ ✅ 已完成（2026-11-28，S1.44）：新增 `src/a11y/{contrast,palette,contrast-audit}.ts` 静态审计——tailwind 配置作单一色板来源、标签栈继承背景、`placeholder:` 变体单独配对、图标/大字号 3:1、正文 4.5:1；首跑 `files=53 elements=1768 pairs=617 skipped=8 dynamicClass=99 violations=50`，修复 50 条（24 个模板文件）后 `violations=0` 并固化为全量 vitest 断言；App 251 tests（37 文件）+ `vue-tsc -b` 0 + build 0。**剩余**：暗色主题与 NVDA/VoiceOver 真机验收。见 `docs/reports/2026-11-28-s1.44-a11y-contrast.md`。

19. ~~**D10 全站无障碍审计（第五刀：暗色对比度）**~~ ✅ 已完成（2026-12-03，S1.49）：解析 `style.css` 的 `.dark` 色板，按 `!important` 与构建顺序复刻真实层叠；输入控件、占位符、玻璃与透明度背景特判；修复 22 条暗色违规，亮色 10 条图片/渐变叠层改用 `data-contrast-ignore` 显式豁免（不伪造图片对比度）；暗色 689 对、亮色 632 对均 `violations=0`；App 260 tests（37 文件）+ `vue-tsc -b` 0 + build 0。**剩余**：NVDA/VoiceOver 真机验收。见 `docs/reports/2026-12-03-s1.49-dark-contrast.md`。

20. ~~**S1.50 管理端消息 meta 透出（D6 收尾）**~~ ✅ 已完成（2026-12-04）：管理端 `GET /agent/admin/sessions/{id}` 的消息新增 `meta`，会话详情页展示 assistant 实际 `prompt_version`/金丝雀/模型/注入记忆量；修复 MySQL `list_messages` 只 SELECT 六列、真库读不到 `meta` 的缺陷（NULL/坏 JSON/非对象降级 `{}`）；App 消息接口仍不返回 `meta`。backend 默认 373 passed + 3 skipped、只开 Redis 375+1、只开 DSN 389+2、全开 391 passed；App 260 tests + build 0；管理端 `vue-tsc -b` 0 + build 0；Java 27 例通过。**当时未覆盖**：管理端浏览器实点未验收（e2e 前置 App 用例失败，串行导致管理端用例未执行）；2026-12-05 S1.51 已修复配置隔离并补跑通过，见 `docs/reports/2026-12-05-s1.51-e2e-config-isolation.md`；S1.50 报告见 `docs/reports/2026-12-04-s1.50-admin-message-meta.md`。

21. ~~**S1.53 初始化脚本合并（SQL 卫生债）**~~ ✅ 已完成（2026-12-07）：`backend/sql/init.sql` 14→29 表，合并 v2.10–v2.20 全部表/列/索引；临时库 A/B/C 对 `information_schema` 的 tables/columns/indexes/checks 零差异；新增 3 例静态守卫（旧 init 负控 3/3 红）；backend `mvn test` 30 例全绿（23.028s）。**剩余**：真机旧库补 v2.18/v2.20；collation 混用已由 S1.54 处理。见 `docs/reports/2026-12-07-s1.53-init-sql.md`。

22. ~~**S1.54 排序规则统一（SQL 卫生债）**~~ ✅ 已完成（2026-12-08）：新增 `backend/sql/v2.21-collation-unify.sql`，把 `notification_read`/`sensitive_word`/`violation_record`/`doc_file`/`doc_chunk` 五表 `CONVERT` 到 `utf8mb4_unicode_ci`（可重复执行）；`init.sql` 与 v2.13/v2.15/v2.16 建表改为显式 `COLLATE=utf8mb4_unicode_ci`；`SqlSchemaConsistencyTest` 加 3 例守卫（建表必须显式 COLLATE、全目录禁 `utf8mb4_0900_ai_ci`、v2.21 恰好覆盖五表），负控 2 例红。临时库演练：0900 默认库 + 旧 init + HEAD 迁移复现 5 表混用（15 个非 unicode 列），跑两遍 v2.21 后 0 表/0 列、敏感词 6 条不变；新 init 在 0900 库上 29 表全部显式 unicode。backend `mvn test` 33 例全绿（21.693s）。**剩余**：真机五表尚未执行 v2.21（需维护窗口与备份），本轮未改业务库。见 `docs/reports/2026-12-08-s1.54-collation-unify.md`。

23. ~~**S1.55 我的记忆与模型配置浏览器 e2e**~~ ✅ 已完成（2026-12-09）：新增 2 条串行用例——App 对话写入「鸡肉」过敏事实 → 我的记忆 1 条 → 删除确认 → 空态 → 刷新仍空；管理端模型配置 env 环境变量兜底 → 填 Key 测试连接 → 保存热应用为数据库配置 → 关闭开关再保存 → 回退环境变量。e2e `5 passed (24.9s)`、playwright exit 0；App 260 tests + `vue-tsc -b` 0 + build 0。顺手修掉 e2e 模型配置写 `%TEMP%` 被沙箱拒绝的 `PermissionError`（改仓库 `.tmp-` 文件并在 `finally` 清理），以及 PowerShell 5.1 非 ASCII 注释吞下一行的问题。backend/Java 无改动未跑。见 `docs/reports/2026-12-09-s1.55-e2e-memory-model.md`。

24. ~~**S1.56 通用功能开关（D5 第四刀）**~~ ✅ 已完成（2026-12-10）：新增 `backend-agent/app/feature_flags/`（求值内核 + 文件/MySQL 双存储 + TTL 服务）与四个接口——`GET /agent/features`、管理员 `GET/PUT/DELETE /agent/admin/feature-flags`；按 key 的总开关、稳定百分比、渠道/地域/设备允许清单，未知/缺上下文/存储冷启动一律失败关闭；新增 `agent_feature_flag`（`v2.22`）并合并进 `init.sql`（30 表），守卫测试同步。backend **392 passed + 3 skipped**（未开 DSN/Redis）、`mvn test` **33 例**、ruff 全绿；App 未改未跑。**下一刀**：App 读取 `/agent/features` 做页面/入口灰度和管理端配置页；真机库执行 `v2.22` 需维护窗口。见 `docs/reports/2026-12-10-s1.56-feature-flags.md`。

25. ~~**S1.57 功能开关消费端（D5 第五刀）**~~ ✅ 已完成（2026-12-17）：管理端新增「功能开关」配置页（列表/新建/编辑/删除 + 前端校验，走管理员接口）；App 新增 `fetchFeatures` 与 Pinia feature flags store（上下文 `channel=app`、region=浏览器语言小写、device 粗指针 mobile/desktop；失败关闭、并发去重、登出 reset + 代次防在途回填）；`app.memory_entry` 控制个人中心「我的记忆」入口与 `/my-memory` 路由门控，直达 URL 在开关关闭时重定向 `/profile`。App **40 files / 272 tests** + `vue-tsc -b` 0 + build 0；管理端 `vue-tsc -b` 0 + build 0；e2e **7 passed (1.3m)**（新增管理端开关 CRUD 与 App 隐藏/重定向两条）；backend **392 passed + 3 skipped**（未开 DSN/Redis）、`mvn test` **33 例**、ruff 全绿。**剩余**：服务端业务按开关分流；真机库执行 `v2.22` 需维护窗口。见 `docs/reports/2026-12-17-s1.57-feature-flag-ui.md`。
