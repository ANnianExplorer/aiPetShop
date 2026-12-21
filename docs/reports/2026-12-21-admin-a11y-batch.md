# 交付报告：管理端无障碍第二批次（S1.64–S1.66：带参详情 / 弹窗抽屉 / 键盘与图表）

- 日期：2026-12-21
- 批次：S1.64 · S1.65 · S1.66（夜间维护整合；Lead 汇总）
- 方案：`docs/plans/2026-12-21-admin-a11y-batch.md`（逐刀方案 `docs/plans/2026-12-21-s1.64-admin-a11y-detail.md`、`…s1.65-admin-a11y-dialog.md`、`…s1.66-admin-a11y-keyboard.md`）
- 切片报告：`docs/reports/2026-12-21-s1.64-admin-a11y-detail.md`、`docs/reports/2026-12-21-s1.65-admin-a11y-dialog.md`、`docs/reports/2026-12-21-s1.66-admin-a11y-keyboard.md`
- 关联 BACKLOG：D11「管理端无障碍」第二批次（**D11 不收尾**：NVDA / VoiceOver 真实读屏人工验收仍留在剩余项）
- 结论：**可交付** —— 三刀自动化可做部分全部落地；全量 e2e **30 passed (2.8m)**、管理端 `vue-tsc -b` 0 + build 0、App 回归 `vitest` 272 passed + build 0、`pytest` 449 passed + 3 skipped、`mvn test` 33、`ruff` 全过、docs 守卫 0 issue；真机 computer-use 10 图。

> 前置自检：权限=danger-full-access / PUA=未注入

## 0. 一句话

D11 上一轮（S1.63）把管理端 22 条无参路由 + 登录页接进了真实 AX 树审计，本轮把自动化还能做的三块补齐：**S1.64** 6 条带参详情路由（5 条 stub 数据 + 1 条真实 agent-backend 会话）入真实 AX 审计，并修掉返回按钮无名、主人信息壳层未解包、`vaccine` 类型缺失、错误态不可重试等；**S1.65** 5 个 view 的弹窗/抽屉 + 违规确认框接入 `useModalA11y`（可访问名、初始焦点、Tab 圈闭、Esc 回焦、表单错误 `role=alert`），健康折线图补 `role=img` 摘要；**S1.66** 7 个 view 页面级 `div @click` 键盘化（拉伸链接 / 作者筛选 button / radio / 上传触发）与 Dashboard、Graph 图表数据摘要。全量 e2e 从 S1.63 的 13 例扩到 **30 例**，并在全量过程中定位并修掉了一个 `vite.config.js` 遮蔽 `vite.config.ts` 导致 e2e 偶发 reload 的根因。**D11 仍未收尾**：真实读屏人工验收未做。

## 1. 交付内容

### 1.1 三切片（细节见各自报告）

| 切片 | 交付（view / 组件 / 测试） | 新增 e2e | 切片自测数字 |
| --- | --- | --- | --- |
| S1.64 带参详情 | 6 view：`user/EditUser.vue`、`pet/EditPet.vue`、`pet/PetDetail.vue`、`content/PostDetail.vue`、`content/RecordDetail.vue`、`agent/SessionDetail.vue`；抽出 `e2e/support/adminA11y.ts`（旧 `admin-a11y.spec.ts` 415→76 行，仅改 import）；复用 `components/a11y/UploadTrigger.vue` | `admin-a11y-detail.spec.ts` 4 例 | `admin-a11y-detail` 4 + `admin-a11y` 3 = **7 passed (1.2m)**；`vue-tsc -b` 0；build 0（14.43s） |
| S1.65 弹窗抽屉 | 5 view：`content/TopicList.vue`、`content/ViolationManage.vue`、`notification/NotificationList.vue`、`user/UserDetail.vue`、`health/HealthDetail.vue`；新增 `composables/useModalA11y.ts`；`append-to-body` 避免 `#app.inert` 把弹窗自身也 inert 掉 | `admin-a11y-dialog.spec.ts` 6 例 | `admin-a11y-dialog` **6 passed (47.6s)**、原审计 3 passed (42.0s)；`vue-tsc -b` 0；build 0 |
| S1.66 键盘与图表 | 7 view：`pet/PetList.vue`、`content/LogList.vue`、`content/PostList.vue`、`pet/AddPet.vue`、`agent/Graph.vue`、`dashboard/Dashboard.vue`、`user/AddUser.vue`；新增 `components/a11y/UploadTrigger.vue`；修 `Dashboard` 图表时序竞态（`watch(stats)`，统计接口慢于 100ms 时不再空白） | `admin-a11y-keyboard.spec.ts` 7 例 | `admin-a11y-keyboard` **7 passed (34.4s)**、原审计 3 passed (41.2s)；`vue-tsc -b` 0；build 0；e2e 里另有负控 9999 单节点图 |

- 30 例 = `admin-a11y.spec.ts` 3 + `admin-a11y-detail.spec.ts` 4 + `admin-a11y-dialog.spec.ts` 6 + `admin-a11y-keyboard.spec.ts` 7 + `flows.spec.ts` 7 + `a11y-semantics.spec.ts` 3。
- 三份切片报告里原来留给 Lead 的 `<!-- LEAD:REALDEVICE -->` 占位已由 Lead 用本轮真机结果填上（见 §4 与各切片报告「真机测试」小节）。
- 新增代码无 `any`、0 新增依赖；未改 App `src/`；未改 Java 生产代码。

### 1.2 Lead 做的公共改动

- **`backend-agent/tests/stub_java.py`**：为整批 e2e 补齐管理端 stub 契约与 seed —— 管理员登录（`13900000000 / admin123`、`token-admin`）与用户 1001/1002/1003/9001、宠物 5001/5001 主人 Lumina 主人（13800001001 / lumina@example.com）/5002、帖子 6001 等、记录 7001（`vaccine` 疫苗记录）、话题、通知、敏感词与违规记录、健康记录 5 条、仪表盘统计、图片/文件上传占位等；覆盖新增的 `/api/v1/admin/*` 列表 / 详情 / 新增 / 编辑 / 删除 / 处理接口及 `/pet/get/vo`、`/post/get/vo`、`/log/get/vo` 等（桩文件内 `@app.*` 路由共 48 条）。同时修了 ruff 两处：`stub_java.py:47` 多余 `noqa`、`:1181` `zip(..., strict=True)`。
- **`pet-lumina-app/vite.config.ts` + `pet-lumina-app/vite.config.js`**：`server.watch.ignored` 加 `**/.tmp-playwright/**`、`**/.tmp-*/**`、`**/test-results/**`（e2e 偶发 reload 根因，见 §3）。**两个文件都要改**：Vite 解析到的是旧编译产物 `vite.config.js`，只改 `.ts` 不生效。
- **文档**：新增本批 4 份 plan（含批次总方案）+ 4 份 report；`docs/README.md` 的 plans/reports 表补 4+4 行并更新统计句；`docs/BACKLOG.md` 更新日期、统计行（D11 两刀）、D11 行、新增第 28 条建议；根 `README.md` 更新 e2e 条数（13→30）、pytest 复跑数字、D11 说明。
- **`pet-lumina-web/dist`** 全量重建（20.37s）并随提交；`docs/assets/2026-12-21-admin-a11y-batch-01..10-*.png` 10 张真机截图入库。

### 1.3 改动文件规模（提交前 `git status`）

- 已跟踪 26 文件修改（`README.md`、`docs/BACKLOG.md`、`docs/README.md`、`backend-agent/tests/stub_java.py`、`pet-lumina-app/vite.config.{js,ts}`、`pet-lumina-app/e2e/admin-a11y.spec.ts`、`pet-lumina-web/dist/index.html`、18 个 `pet-lumina-web/src/views/**` view）、43 项 `dist/assets` 旧哈希删除、69 项新增（10 图、8 文档、4 个新 e2e/support/组件/composable 路径、`dist` 新资产、`.vscode/` 被 reset 排除）。
- 提交时 `git reset -- .vscode`；临时文件（`.tmp-s164-stack.*`、`.tmp-lead-e2e.ps1`、`.tmp-e2e.lock`、`.tmp-s164-feature-flags.json`）已清理；日志留在 `%TEMP%`。

## 2. 验证（真实命令与输出）

全部用 `Start-Process cmd /c` 取得真实退出码（避免 pwsh 的 `NativeCommandError` 误判）；日志在 `%TEMP%\lead-batch-*.log`。

| 项 | 命令（目录） | 结果 |
| --- | --- | --- |
| ruff | `backend-agent\.venv\Scripts\ruff.exe check .` | **exit 0** `All checks passed!`（首跑 2 处已修：`stub_java.py:47` RUF100、`:1181` B905） |
| pytest（不带 MySQL DSN） | `backend-agent\.venv\Scripts\python.exe -m pytest` | **exit 0**：`449 passed, 3 skipped in 22.11s`（`lead-batch-pytest4.log`；`pytest.ini` 的 `addopts=-q` 已带 `-q`，再加 `-q` 会隐去汇总行） |
| 后端单测 | `backend\mvn test` | **exit 0**：`Tests run: 33, Failures: 0, Errors: 0, Skipped: 0` · `BUILD SUCCESS` |
| App 类型 | `pet-lumina-app\npx vue-tsc -b` | **exit 0** |
| App 单测 | `pet-lumina-app\npx vitest run` | **exit 0**：`Tests  272 passed (272)` · Duration 68.47s |
| App 构建 | `pet-lumina-app\npm run build` | **exit 0**：`✓ built in 6.84s` |
| 管理端类型 | `pet-lumina-web\npx vue-tsc -b` | **exit 0** |
| 管理端构建 | `pet-lumina-web\npm run build` | **exit 0**：`✓ built in 20.37s`（首跑因沙箱拒写 `%TEMP%\esbuild-*` 报 `Access is denied`；按队友经验把 `TEMP/TMP/ESBUILD_TMPDIR` 指到仓库内 `.tmp-esbuild` 重跑通过，跑完已删） |
| 全量 e2e | `scripts/e2e-stack.ps1 -RatePerMinute 1`（不传 `-Grep`） | **exit 0**：`30 passed (2.8m)`（`lead-e2e-full4.log`，22:55:34–22:58:27） |
| 文档一致性守卫 | `backend-agent\.venv\Scripts\python.exe scripts\check_docs_consistency.py` | **exit 0**，0 issue（index / links / metadata / backlog / citations 全组干净，`test_docs_consistency.py` 全绿） |

> pytest 是**不带 `PET_AGENT_TEST_MYSQL_DSN`** 的变体：MySQL 真机契约 3 条 skipped，不是真机库验证；Redis 变体同样未跑。`pytest` 终跑前的两次运行只失败在 docs 守卫（待写 batch report 的 citation / link），文档同步后清零。

e2e 其它日志：`lead-e2e-full1.log`（23 passed / 1 failed / 6 did not run，3.5m，exit 1）、`lead-e2e-flows-rerun.log`（7 passed，37.1s）、`lead-e2e-full2.log` / `lead-e2e-full3.log`（同 full1 失败）、`lead-e2e-full4.log`（30 passed，2.8m）。`lead-trace-1` / `lead-trace-2` 是失败 trace 的分析副本。

## 3. 全量 e2e：三次失败 → 定位根因 → 修掉 → 30 passed

第一次全量（22:39:00–22:42:41，`lead-e2e-full1.log`）：**23 passed / 1 failed / 6 did not run**，唯一失败 `flows.spec.ts:39`「App：登录 → 对话 → 引用 → 回跳记录」：点引用后 `expect(page).toHaveURL(/#\/log\/7001/)` 15s 超时，URL 仍是 `http://127.0.0.1:5174/#/chat`（与 2026-12-20 S1.63 报告 §2.2 记过的同一条既有 flake 同因）。单独复跑 flows：**7 passed (37.1s)**。

不把它当偶发略过：读 trace 网络流水，点引用后 `http://127.0.0.1:5174/src/views/lifelog/LifeLogDetail.vue` 的请求 14:42:20.993Z 发起但 **`time=-1 status=-1` 一直未完成**（动态 import 被卡住，路由没切完），同时段 Vite 请求很慢（同窗口有 16.2s 的图片请求）；`petlumina-e2e\app.out.log` 在 22:39:11、22:39:57、22:42:40 有 `page reload` 行。**根因**：dev server 的 Vite 监视着 `pet-lumina-app/.tmp-playwright/`（Playwright 跑测试写产物 → 触发 HMR full reload），reload 打断动态 import → 超时。第一次修给 `vite.config.ts` 加 `server.watch.ignored`，全量 #2/#3 仍同样失败，且 `app.out.log` 仍有 reload 行。用 Vite `resolveConfig` 实测发现：`pet-lumina-app` 下有一份被跟踪的旧编译产物 **`vite.config.js`**，Vite 优先加载它、`server.watch` 为 `undefined`，改 `.ts` 根本没生效。于是给 `vite.config.js` 也加上同一段 `watch.ignored`（带注释说明），用临时 Vite + 触发 `.tmp-playwright` 文件写入的探针验证不再 reload 后，跑全量 #4：**30 passed (2.8m)**，exit 0，`app.out.log` reload 0 行。**如实说明**：双改后只完成了一轮全量绿（#4），未再连续多轮压测；`vite.config.d.ts` 由 `vue-tsc -b` 生成、未手改。

## 4. 真机测试

- **环境**：Windows 桌面、Microsoft Edge 有头窗口（`msedge.exe --app=http://127.0.0.1:3000/#/...`，独立 `--user-data-dir=%TEMP%\petlumina-batch-edge`，`--window-size=1440,900`；`printwindow` 实拍 **1426×893**，非 headless、非 Playwright）；服务为 Lead 的 `.tmp-s164-stack.ps1` 拉起的真实前端（`127.0.0.1:3000` → Vite 5174；stub 8080 / stub-llm 8098 / agent 8099），管理员 `13900000000 / admin123`。
- **操作方式**：`windows-computer-use` 的 UIA 树 + 窗口级真实键盘（Tab / Enter / ArrowRight / Esc）+ UIA invoke；`cua.getCapabilities()` 显示 `systemInput:false`、`keyboard:['window']`。桌面处于锁屏（桌面截图是锁屏壁纸），前台锁住 → `activate_window` 不可用（"could not be brought to the foreground"），全部走窗口级 `cuaWin.pressKey` / `invoke` 与 `printwindow` 截图，不动用户其它窗口。
- **结果汇总**（步骤、预期、实际）：

| # | URL | 操作 | 预期 | 实际 | 截图 |
| --- | --- | --- | --- | --- | --- |
| 1 | `/#/dashboard` | 登录后看概览 | 真实数据统计卡 + 两图非空（`watch(stats)` 修复后） | 用户总数 4 / 活跃宠物 2 / 今日动态 3 / 新增记录 3；折线 2026-09-01→09-07 有值；饼图 cat/dog/other | `01-dashboard.png` |
| 2 | `/#/pet` | 从「筛选宠物」旁连续 Tab | 首卡标题为可聚焦拉伸链接、焦点环可见 | AX `Hyperlink "Lumina"` focused，绿色焦点环 | `02-pet-stretched-link-focus.png` |
| 3 | `/#/pet/5001` | 上一步按 Enter | h1「宠物详情」、主人区完整、侧栏父项高亮 | h1 宠物详情；Lumina 主人 / 13800001001 / lumina@example.com；页面标题「宠物详情 · PetLumina 管理后台」 | `03-pet-detail.png` |
| 4 | `/#/pet/edit/5001` | 详情页点「编辑信息」 | 进编辑页、表单预填 | h1「编辑宠物」；Lumina / 英短 / 3岁 / 类型 猫咪选中 | `04-pet-edit.png` |
| 5 | `/#/pet/edit/5001` | Tab 到「宠物类型」→ 按 ArrowRight | 键盘可切换选中且焦点环可见、预览同步 | 焦点/选中从「猫咪」切到「其他；左侧预览「英短 · 其他」 | `05-pet-type-radio-keyboard.png` |
| 6 | `/#/user/edit/1001` | 同 profile 新开 `--app` 窗口直达 | 预填齐全 | 昵称 Lumina 主人 / 手机 13800001001 / 邮箱 lumina@example.com / 角色 普通用户 / 账户状态 正常 | `06-user-edit.png` |
| 7 | `/#/post/6001` | 直达 | 标题、作者、点赞/评论、审核控制台 | 作者 Lumina 主人，点赞 12 / 评论 3，「当前状态：待审核」+ 通过审核 / 拒绝并下架 | `07-post-detail.png` |
| 8 | `/#/log/7001` | 直达 | 面包屑、类型 chip 疫苗记录、统计语义 | 面包屑 宠物动态 › 生活记录 › 疫苗记录；chip 疫苗记录；点赞数 5 / 图片数 0 / 标签数 2 | `08-log-detail.png` |
| 9 | `/#/topic` | 打开「新建话题」→ 看初始焦点 → 按 Esc | 初始焦点在弹窗内；Esc 关闭后回焦触发按钮 | AX `Group focused "标题 描述 图片 类别 选择类别 取消 确定"`；Esc 后 `Button focused "新建话题"` | `09-topic-dialog.png` |
| 10 | `/#/post` | 点「作者」列 `Lumina 主人` 按钮 | 出现作者筛选横幅并缩小列表 | 横幅「正在查看作者「Lumina 主人」的所有帖子」+ 列表 2 行（12 赞、5 赞），焦点仍在按钮 | `10-post-author-filter.png` |

- **截图（随提交入库，`docs/assets/`）**：

  ![数据概览（真实数据 + 图表）](../assets/2026-12-21-admin-a11y-batch-01-dashboard.png)

  ![宠物列表：拉伸链接聚焦](../assets/2026-12-21-admin-a11y-batch-02-pet-stretched-link-focus.png)

  ![宠物详情](../assets/2026-12-21-admin-a11y-batch-03-pet-detail.png)

  ![编辑宠物](../assets/2026-12-21-admin-a11y-batch-04-pet-edit.png)

  ![宠物类型 radio 键盘切到「其他」](../assets/2026-12-21-admin-a11y-batch-05-pet-type-radio-keyboard.png)

  ![编辑用户预填](../assets/2026-12-21-admin-a11y-batch-06-user-edit.png)

  ![帖子详情](../assets/2026-12-21-admin-a11y-batch-07-post-detail.png)

  ![记录详情](../assets/2026-12-21-admin-a11y-batch-08-log-detail.png)

  ![话题管理：新建话题弹窗（初始焦点在弹窗内）](../assets/2026-12-21-admin-a11y-batch-09-topic-dialog.png)

  ![帖子管理：作者筛选按钮触发后](../assets/2026-12-21-admin-a11y-batch-10-post-author-filter.png)

- **真机过程中遇到的小故障（如实记录）**：① 窗口刚打开时 `printwindow` 先拍到空白/纯色，等首帧渲染后重拍才有内容（`/#/post/6001` 窗口空白时按 F5 刷新后渲染）；② 新窗口字体未加载完时图标显示为连字文字（`dashboard`、`group`…），等字体加载后重拍；③ `cuaWin.pressKey('l', ['ctrl'])` 没打开地址栏（焦点曾在侧栏链接上，回车进了 `/#/pet`），之后用同 profile 开 `--app=<URL>` 窗口直达深链；④ `/#/user` 列表与用户详情没有到编辑页的 UI 入口，`/#/user/edit/1001` 是直达 URL。
- **未真机覆盖（有 e2e 断言，但本节不声称真机通过）**：5 个 `999999` 错误态 / 重试 / 返回；`/#/agent/sessions/<id>`；删除确认框（宠物详情「删除宠物」、通知、违规处理确认框、用户详情抽屉、健康详情抽屉 + 折线图 `role=img` 摘要）；编辑页「更换宠物照片」filechooser、清空名字点保存的必填提示；通知/违规/健康等弹窗的空提交 `role=alert` 与 Tab 圈闭逐项；空态；axe / 对比度 / **NVDA / VoiceOver 真实读屏**。

## 5. 已知缺口与风险

- **D11 不收尾**：真实读屏人工验收（NVDA / VoiceOver）需人工设备，未做 → `docs/BACKLOG.md` D11 仍是未完成项（剩余 5 条名单不变：D1、D2、D3、D10、D11）。
- 真机覆盖是 10 张实拍对应的 10 个场景（6 条带参路由各至少 1 个 + 弹窗 Esc 回焦 + 作者筛选 + Dashboard），**不是**穷举；错误态、上传 filechooser、其余弹窗/抽屉未真机点，只由 e2e 覆盖。
- e2e reload 根因修复依赖 `vite.config.js` 与 `vite.config.ts` 两份配置同时生效；以后若重新生成 `vite.config.js`（如 `vue-tsc -b`）需确认 `watch.ignored` 仍在。修后只跑了一轮全量绿（30 passed）。
- 管理端 `dist` 随提交重建；`admin-a11y*` e2e 依赖 stub seed（`backend-agent/tests/stub_java.py`，测试桩，非生产后端）。`pytest` 未带 MySQL DSN（449 passed + 3 skipped，MySQL 3 条 skipped）；`mvn test` 为 33 例回归。
- 未做 axe / 对比度；S1.66 没有单做「删 aria-label 应红」的独立负控（其内置负控见切片报告 §2.3）。

## 6. 结论

三切片 + Lead 公共改动可作为**一个可合并批次**交付：D11 的自动化可做项（带参详情、弹窗抽屉焦点圈闭、页面级键盘化与图表替代文本）已全部落地并有 e2e / 真机证据；D11 的最后一项真实读屏人工验收继续留在 BACKLOG，未美化。证据文件：`%TEMP%\lead-batch-*.log`、`%TEMP%\lead-e2e-full{1,2,3,4}.log`、`%TEMP%\lead-e2e-flows-rerun.log`、`.tmp-s164-stack.ps1`（临时，已清理）。
