import { expect, test, type APIRequestContext } from '@playwright/test'
import {
  ADMIN_URL,
  auditAdminRoute,
  blockExternal,
  loginAdmin,
} from './support/adminA11y'

test.use({ baseURL: ADMIN_URL, viewport: { width: 1440, height: 900 } })

// 真栈回归：stub LLM 收到 `[stub:fail]` 会返回 HTTP 401 → Agent 落一条 failed run
// （error_code=model_error / error=模型接口 401）→ 管理端会话详情折叠标题显示错误码标签。
// 管理端接口不 mock，所有断言读真实 Agent 后端（:8099，内存事件库）。
const AGENT_URL = process.env.E2E_AGENT_URL ?? 'http://127.0.0.1:8099'
const ADMIN_TOKEN = 'token-admin'

// 专用失败注入用户（e2e-stack 每用户每分钟限流 1 次 chat，重跑时复用已有会话，不再发消息）。
const FAIL_USER_ID = '1098'
const FAIL_USER_TOKEN = `token-${FAIL_USER_ID}`
const FAIL_MESSAGE = 'E2E 失败注入 [stub:fail]'
const EXPECTED_ERROR_CODE = 'model_error'
const EXPECTED_ERROR_TEXT = '模型接口 401'

// 负向对照用户 1099：与 admin-a11y-detail.spec 共用真实的成功会话；已有则只读复用，没有才发一条。
const SUCCESS_USER_ID = '1099'
const SUCCESS_USER_TOKEN = `token-${SUCCESS_USER_ID}`
const SUCCESS_MESSAGE = '帮我查一下最近的疫苗记录'

type SessionRow = { id: string; user_id: string; title: string }
type RunRow = {
  id: string
  route: string
  status: string
  error?: string | null
  error_code?: string | null
}
type SessionDetail = {
  session: SessionRow
  runs: RunRow[]
  messages: Array<{ id: string; role: string; content: string }>
}
type FoundRun = { sessionId: string; detail: SessionDetail; run: RunRow }

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

async function listUserSessions(api: APIRequestContext, userId: string): Promise<SessionRow[]> {
  const res = await api.get(
    `${AGENT_URL}/agent/admin/sessions?user_id=${encodeURIComponent(userId)}&page_size=50`,
    { headers: { satoken: ADMIN_TOKEN } },
  )
  if (!res.ok()) {
    throw new Error(`查询会话列表失败：HTTP ${res.status()} ${(await res.text()).slice(0, 300)}`)
  }
  const body = (await res.json()) as { items?: SessionRow[] }
  return body.items ?? []
}

async function getSessionDetail(api: APIRequestContext, sessionId: string): Promise<SessionDetail> {
  const res = await api.get(
    `${AGENT_URL}/agent/admin/sessions/${encodeURIComponent(sessionId)}`,
    { headers: { satoken: ADMIN_TOKEN } },
  )
  if (!res.ok()) {
    throw new Error(`查询会话详情失败：HTTP ${res.status()} ${(await res.text()).slice(0, 300)}`)
  }
  return (await res.json()) as SessionDetail
}

/** 逐个 GET 用户已有会话详情，找回满足条件的那条 run（重跑/全量跑只读复用，不重复消耗限流配额）。 */
async function findRunSession(
  api: APIRequestContext,
  userId: string,
  predicate: (run: RunRow) => boolean,
): Promise<FoundRun | null> {
  const rows = await listUserSessions(api, userId)
  for (const row of rows) {
    const detail = await getSessionDetail(api, row.id)
    const run = detail.runs.find(predicate)
    if (run) return { sessionId: row.id, detail, run }
  }
  return null
}

/**
 * 发一条真实对话（SSE 完整收完时 run 已落终态）。
 * 失败 run 仍返回 HTTP 200 SSE（流内带 error 事件），因此非 2xx 不直接判失败，由调用方轮询详情判真相。
 * 若撞上「每用户每分钟 1 次」限流（429），按 Retry-After 等待后重试一次。
 */
async function sendChat(api: APIRequestContext, token: string, message: string): Promise<void> {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const res = await api.post(`${AGENT_URL}/agent/chat`, {
      headers: { satoken: token },
      data: { message, channel: 'app' },
      timeout: 90_000,
    })
    const body = await res.text()
    if (res.status() !== 429) return
    if (attempt === 1) {
      throw new Error(`发送对话仍被限流（HTTP 429）：${body.slice(0, 200)}`)
    }
    const retryAfter = Number(res.headers()['retry-after'] ?? '')
    const waitMs =
      Number.isFinite(retryAfter) && retryAfter > 0 ? Math.min(retryAfter * 1000 + 500, 65_000) : 61_000
    await sleep(waitMs)
  }
}

function isFailedInjectionRun(run: RunRow): boolean {
  return run.status === 'failed' && run.error_code === EXPECTED_ERROR_CODE
}

/** 复用 user 1098 已有的失败注入会话；没有才发带 `[stub:fail]` 的消息造一条。 */
async function ensureFailedSession(api: APIRequestContext): Promise<FoundRun> {
  const existing = await findRunSession(api, FAIL_USER_ID, isFailedInjectionRun)
  if (existing) return existing

  await sendChat(api, FAIL_USER_TOKEN, FAIL_MESSAGE)
  for (let attempt = 0; attempt < 20; attempt += 1) {
    const found = await findRunSession(api, FAIL_USER_ID, isFailedInjectionRun)
    if (found) return found
    await sleep(500)
  }
  throw new Error(
    `失败注入后未在管理端详情里找到 status=failed 且 error_code=${EXPECTED_ERROR_CODE} 的 run（user_id=${FAIL_USER_ID}）`,
  )
}

/** 负向对照：找 user 1099 的成功 run 会话；已有就只读复用，没有才发普通消息（不带失败标记）。 */
async function ensureSuccessSession(api: APIRequestContext): Promise<FoundRun> {
  const existing = await findRunSession(api, SUCCESS_USER_ID, (run) => run.status === 'succeeded')
  if (existing) return existing

  await sendChat(api, SUCCESS_USER_TOKEN, SUCCESS_MESSAGE)
  for (let attempt = 0; attempt < 20; attempt += 1) {
    const found = await findRunSession(api, SUCCESS_USER_ID, (run) => run.status === 'succeeded')
    if (found) return found
    await sleep(500)
  }
  throw new Error(`普通对话后未找到 succeeded 的 run（user_id=${SUCCESS_USER_ID}）`)
}

/** 失败 run 的折叠项：头部包含错误码标签。 */
function failedRunItems(page: import('@playwright/test').Page) {
  return page.locator('.el-collapse-item').filter({ has: page.getByTestId('admin-run-error-code') })
}

test('管理端会话详情：stub LLM 注入 401 → 失败 run 显示错误码标签与错误提示', async ({
  page,
  request,
}) => {
  test.setTimeout(240_000)
  await blockExternal(page)
  const failed = await ensureFailedSession(request)

  // 1) API 真相：管理端详情接口真的返回 failed + model_error + 模型接口 401。
  const detailRes = await getSessionDetail(request, failed.sessionId)
  const targetRun = detailRes.runs.find((run) => run.id === failed.run.id)
  expect(targetRun, `详情里应包含 run ${failed.run.id}`).toBeTruthy()
  expect(targetRun?.status).toBe('failed')
  expect(targetRun?.error_code).toBe(EXPECTED_ERROR_CODE)
  expect(targetRun?.error ?? '').toContain(EXPECTED_ERROR_TEXT)

  // 2) 管理端真实渲染（真实登录 + 真实接口，无 mock）。
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/agent/sessions/${failed.sessionId}`, {
    waitUntil: 'domcontentloaded',
  })
  const detail = page.getByTestId('admin-session-detail')
  await expect(detail).toBeVisible({ timeout: 25_000 })
  await expect(detail.getByText('运行轨迹').first()).toBeVisible()
  // 失败 run 的用户消息仍在对话流里，证明是真实会话详情而非空态。
  await expect(page.getByTestId('admin-message').filter({ hasText: FAIL_MESSAGE }).first()).toBeVisible({
    timeout: 25_000,
  })

  // 错误码标签：仅 error_code 真值显示，文本与接口一致（与会话 run 数无关，≥1 均可）。
  const tags = page.getByTestId('admin-run-error-code')
  await expect(tags.first()).toBeVisible({ timeout: 25_000 })
  const tagCount = await tags.count()
  expect(tagCount, '失败会话至少应显示 1 个错误码标签').toBeGreaterThanOrEqual(1)
  for (const tag of await tags.all()) {
    await expect(tag).toHaveText(`错误码 ${EXPECTED_ERROR_CODE}`)
  }

  // 3) 标签必须落在失败 run 的折叠项内；展开后 body 里的错误提示可见。
  const errorItems = failedRunItems(page)
  const errorItemCount = await errorItems.count()
  expect(errorItemCount, '含错误码标签的折叠项应至少 1 个').toBeGreaterThanOrEqual(1)
  const errorItem = errorItems.first()
  const header = errorItem.locator('.el-collapse-item__header')
  await expect(header).toBeVisible({ timeout: 25_000 })
  await expect(header).toContainText('failed')
  await expect(header).toContainText('错误码 ' + EXPECTED_ERROR_CODE)

  const alert = errorItem.locator('.el-alert')
  if (!(await alert.isVisible().catch(() => false))) {
    await header.click()
  }
  await expect(alert).toBeVisible({ timeout: 10_000 })
  await expect(alert).toContainText(EXPECTED_ERROR_TEXT)
  // 展开的折叠项就是 API 里那条 failed run（body 顶部展示 run id）。
  await expect(errorItem).toContainText(`run ${failed.run.id}`)

  // 4) 可选：把失败会话详情路由纳入既有读屏语义审计（核心断言已在上面完成，审计问题单独汇报）。
  const problems: string[] = []
  await auditAdminRoute(
    page,
    {
      path: `/agent/sessions/${failed.sessionId}`,
      title: '会话详情',
      nav: '会话工作台',
      navPath: '/agent/sessions',
      ready: async (target) => {
        await expect(target.getByTestId('admin-session-detail')).toBeVisible({ timeout: 25_000 })
        const tag = target.getByTestId('admin-run-error-code')
        await expect(tag.first()).toBeVisible({ timeout: 25_000 })
        await expect(tag.first()).toHaveText(`错误码 ${EXPECTED_ERROR_CODE}`)
        const item = failedRunItems(target).first()
        const runAlert = item.locator('.el-alert')
        if (!(await runAlert.isVisible().catch(() => false))) {
          await item.locator('.el-collapse-item__header').click()
        }
        await expect(runAlert).toBeVisible({ timeout: 10_000 })
        await expect(runAlert).toContainText(EXPECTED_ERROR_TEXT)
      },
    },
    problems,
  )
  expect(problems, problems.join('\n')).toEqual([])
})

test('负向对照：成功 run 不显示错误码标签，失败会话仍显示（真值/空值对照）', async ({
  page,
  request,
}) => {
  test.setTimeout(240_000)
  await blockExternal(page)

  // 先打开 1098 失败会话（从登录页 /dashboard 进入详情页是全新挂载），确认错误码标签存在；
  // 注意 SessionDetail 只在 onMounted 加载，同路由换 id 不会重新挂载，因此下面会先切回列表页。
  const failed = await ensureFailedSession(request)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/agent/sessions/${failed.sessionId}`, {
    waitUntil: 'domcontentloaded',
  })
  await expect(page.getByTestId('admin-session-detail')).toBeVisible({ timeout: 25_000 })
  const failedTags = page.getByTestId('admin-run-error-code')
  await expect(failedTags.first()).toBeVisible({ timeout: 25_000 })
  expect(await failedTags.count()).toBeGreaterThanOrEqual(1)
  await expect(failedTags.first()).toHaveText(`错误码 ${EXPECTED_ERROR_CODE}`)

  // 再打开 1099 成功会话（真实接口数据，只读复用；无历史才发一条普通对话）。
  const success = await ensureSuccessSession(request)
  const successDetail = await getSessionDetail(request, success.sessionId)
  const succeededRun = successDetail.runs.find((run) => run.id === success.run.id)
  expect(succeededRun, `详情里应包含 run ${success.run.id}`).toBeTruthy()
  expect(succeededRun?.status).toBe('succeeded')
  expect(succeededRun?.error_code ?? '').toBe('')
  expect(succeededRun?.error ?? '').toBe('')

  // 切到会话列表再进详情：确保 SessionDetail 重新挂载并加载 1099 的数据。
  await page.goto(`${ADMIN_URL}/#/agent/sessions`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByRole('heading', { name: '会话工作台', level: 1 })).toBeVisible({
    timeout: 25_000,
  })
  await page.goto(`${ADMIN_URL}/#/agent/sessions/${success.sessionId}`, {
    waitUntil: 'domcontentloaded',
  })
  const successPage = page.getByTestId('admin-session-detail')
  await expect(successPage).toBeVisible({ timeout: 25_000 })
  await expect(successPage.getByText('运行轨迹').first()).toBeVisible()
  await expect(successPage.getByRole('heading', { name: '运行轨迹', level: 3 })).toBeVisible()
  await expect(successPage.getByText(success.sessionId, { exact: true })).toBeVisible()

  // 至少渲染了一条运行轨迹，且成功 run 不显示任何错误码标签。
  const successItems = page.locator('.el-collapse-item')
  await expect(successItems.first()).toBeVisible({ timeout: 25_000 })
  expect(await successItems.count()).toBeGreaterThanOrEqual(1)
  await expect(page.getByTestId('admin-run-error-code')).toHaveCount(0)

  // 展开成功 run：body 里也不存在错误提示 el-alert。
  const successHeader = successItems.first().locator('.el-collapse-item__header')
  await expect(successHeader).toContainText('succeeded')
  await successHeader.click()
  await expect(successHeader).toHaveAttribute('aria-expanded', 'true')
  await expect(successItems.first().locator('.el-alert')).toHaveCount(0)
})
