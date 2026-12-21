# 管理端无障碍第二批次（带参详情 / 弹窗抽屉 / 键盘与图表）方案

- 日期：2026-12-21
- 前置自检：权限=danger-full-access / PUA=未注入
- 批次：S1.64（6 个带参详情路由）· S1.65（弹窗/抽屉焦点圈闭与可访问名）· S1.66（页面级 div@click 键盘化 + 图表替代文本）
- 状态：已交付（逐刀方案见三份切片 plan；逐刀证据见对应 report，本文件只定批次目标、取舍与总验收）

## 1. 为什么是这三刀

D11「管理端无障碍」第一刀（S1.63，见 `docs/reports/2026-12-20-s1.63-admin-a11y.md`）只覆盖了 22 个无参路由 + 登录页的 AX 树审计。BACKLOG 的 D11 行把剩余项列得很清楚：

1. 6 个带参详情路由（`/user/edit/:id`、`/pet/edit/:id`、`/pet/:id`、`/post/:id`、`/log/:id`、`/agent/sessions/:id`）；
2. 弹窗 / 抽屉表单与焦点圈闭（话题、敏感词、违规记录确认、通知、用户详情、健康详情）；
3. 页面内 `div @click`（宠物列表卡、生活记录卡、帖子作者筛选、添加宠物类型卡、个人中心安全项）与图表/画布替代文本（Dashboard、Graph、健康详情折线图）；
4. 真实读屏（NVDA / VoiceOver）人工验收。

前三项可以在本机用真实浏览器 + 真实 AX 树自动化验收，本轮三刀全部做完；第 4 项需要人工设备与会话，**本轮不做**，继续留在 D11 的剩余项里，不把 D11 标成完成。

## 2. 批次目标与切片边界

| 切片 | 目标 | 方案 / 报告 |
| --- | --- | --- |
| S1.64 带参详情 | 6 个带参路由纳入同一套 `auditAdminRoute`（真实 CDP AX 树 + DOM 侧接线），详情页有可访问名的返回/操作控件；编辑页的上传区改成可键盘聚焦、Enter 可打开文件选择的真实触发控件（与 App 共用 `UploadTrigger`）；会话详情走真实 `/agent/chat` + 停止/失败状态可用 | `docs/plans/2026-12-21-s1.64-admin-a11y-detail.md` |
| S1.65 弹窗/抽屉 | 5 个 el-dialog / el-drawer + 违规记录 ElMessageBox：可访问名、初始焦点、Tab 圈闭、Esc 关闭并把焦点还给触发按钮、关闭按钮名称、表单校验错误 `role=alert` 可播报；健康详情 ECharts 折线图有 `role=img` + 含真实数值的摘要 | `docs/plans/2026-12-21-s1.65-admin-a11y-dialog.md` |
| S1.66 键盘与图表 | 宠物/生活记录卡片标题改拉伸链接、移除整卡 `@click`；帖子作者筛选改真 button；添加宠物类型卡改原生 radio + 可见焦点环；Dashboard 两图 + Graph 画布 `role=img` + 动态 aria-label + sr-only 数据表/节点边列表；Graph 空态有说明 | `docs/plans/2026-12-21-s1.66-admin-a11y-keyboard.md` |

## 3. 取舍

- **不改 Java / backend-agent 产品代码**：带参详情、弹窗、图表的数据全部走现有 `/api/v1`；e2e 的缺失种子补在 `backend-agent/tests/stub_java.py`（测试桩不是产品实现）。这样本批次不扩大后端回归面，`pytest` / `mvn test` 只做全量确认。
- **共享 `UploadTrigger.vue` 而不是各页复制**：AddPet / AddUser（S1.66）与 EditPet（S1.64）三处上传区用同一个 `<label>` + 隐藏 `<input type=file>` 可见触发控件；视觉不变，Tab 可到、Enter/Space 触发文件选择。
- **弹窗必须 `append-to-body`**：Element Plus 2.14 的 dialog/drawer 默认不 teleport 到 body；`useModalA11y` 给 `#app` 加 `inert` 时会把弹窗自己也 inert 掉。五个弹窗/抽屉统一加 `append-to-body`，焦点圈闭/回焦由 `useModalA11y` 统一收口；Esc 被 `el-select` 吞掉的地方用捕获阶段补（下拉展开时先收下拉）。
- **不削弱既有审计**：S1.63 的 `admin-a11y.spec.ts` 断言不变，只是 helper 抽到 `e2e/support/adminA11y.ts` 供 S1.64 复用；对「壳层缺失」类**瞬时**信号（未到达预期页面 / h1=0 / main=0，Vite 冷启动 reload 空窗）做一 次 load+1s 后的整路由重审，语义回归（h1 名错、aria-current、图标连字、无名控件）不重试，负控仍能红。
- **e2e 串行**：整套栈固定占 8080/8098/8099/5174/3000，三个切片用 `.tmp-e2e.lock` 原子目录互斥；补 `stub_java.py` 种子时改成无状态初始数据，dialog 的「确认处理」会改违规记录 4101 的状态（该 spec 自己按初始态断言）。
- **真实读屏不做**：本机没有 NVDA / VoiceOver 人工会话，不伪造结论；D11 维持未完成，剩余项只留「真实读屏人工验收」。
- **文档**：三份切片 plan/report 之外，加这一份批次 plan 与一份批次整合 report（含全量 e2e、各栈构建/单测真实输出和真机 computer-use 截图）。批次文件名不带 S1 号（避免和切片编号混淆），索引描述同样不写 `S1.xx` 字样；切片行按 `_s1_numbers` 规则各写各的号。

## 4. 验收标准

1. 新增 e2e：`admin-a11y-detail.spec.ts` 4 例、`admin-a11y-dialog.spec.ts` 6 例、`admin-a11y-keyboard.spec.ts` 7 例；原有 13 例不回归 → **全量 30 passed**。
2. 管理端：`npx vue-tsc -b` exit 0、`npm run build` exit 0（构建后 dist 入库）；App：`npx vue-tsc -b` 0、`npx vitest run` 272/272、`npm run build` 0（本轮 App 源码未改，只做回归）；`backend-agent`：`pytest` 与 `ruff` 全绿；`backend`：`mvn test` 33 例全绿；`scripts/check_docs_consistency.py` 0 issue。
3. 真机（computer-use 真实 Edge，独立 profile，1440×900）：登录管理端，实际点击/键盘走查 6 个带参详情之一、弹窗 Esc 回焦、宠物/生活记录卡 Enter 进详情、Dashboard/Graph 图表摘要 → 截图存入 `docs/assets/2026-12-21-s1.6x-*.png` 并在批次 report 的「真机测试」小节用相对路径嵌入。
4. 文档同步：`docs/README.md` 的 PLAN/REPORT 表、`docs/BACKLOG.md` 统计行与 D11 行、根 `README.md` 的过时数字（e2e 条数、pytest 数）更新；grep 守卫 0 issue。
5. 提交：`git add -A`、`git reset -- .vscode`，中文提交信息带证据；附注标签 `v2.10-agent-s1.64-66-a11y`；`git push origin main --follow-tags` 成功（失败重试一次，仍失败如实写「本地已提交、未推送」）；`git status --porcelain` 只剩 `?? .vscode/`。

## 5. 风险与边界

- **stub 状态共享**：dialog spec 的确认路径会把违规记录 4101 从「待处理」改成「已处理」；同一次栈内后跑的 spec 不能假设 4101 仍是待处理。整栈重启会重置内存态。
- **Vite 冷启动时序**：修改 view 后第一次访问某路由可能触发依赖优化/reload，S1.63 的 22 路由审计一度在 `/dashboard` 读到空壳；已用「壳层缺失才重审一次」缓解，不重试语义错误。
- **ECharts 尺寸**：无头/小视口下图表可能 `display:none` 或宽 0；断言以 `role=img` 的可访问名文本 + sr-only 数据表为准，不依赖像素。
- **真实读屏未验收**、**真机只做一次有头 Edge 走查（单视口 1440×900，非读屏）**，不能替代 NVDA/VoiceOver。
- **时间盒**：本轮预算约两小时；如某切片 e2e 尾段不稳，优先保「代码 + 已有通过证据 + 诚实风险」的最小完整切片，把未过项写回 BACKLOG。

## 6. 执行结果（完成后填结论）

见 `docs/reports/2026-12-21-admin-a11y-batch.md`。
