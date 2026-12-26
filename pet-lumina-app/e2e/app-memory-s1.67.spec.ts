import { expect, test, type Page } from '@playwright/test'

/**
 * S1.68 回归：补 S1.67 留下的两条 e2e 缺口（仅测试，不改产品代码）。
 *
 * 1. 「我的记忆」加载只发一次聚合 facts 请求（limit=50），不再按范围打旧接口；
 *    S1.71 起导出改为按 scopes（通用 → 宠物）逐范围调 /export 全量导出，
 *    不再发 limit=200 的聚合请求；仍提示导出了 1 条。
 * 2. 同一条消息里的两个情景（洗澡 + 剪指甲）在真实聊天链路写入后，
 *    通过 episodes 接口可见两条：同 source_message_id、source_index 均为 0；
 *    同时抽出的 allergy=鸡肉 事实归属宠物 5001。
 *
 * 文件名以 app- 开头，排在 flows.spec.ts 之前：flows 末尾会删除 app.memory_entry
 * 开关，之后 /my-memory 会被重定向到 /profile。两个用例分别使用新用户 1006、1005，
 * 避开 flows（1001–1003）与 a11y-keyboard（1004），也避开同用户 1 次/分钟的聊天限流。
 * 运行：pet-lumina-app/scripts/e2e-stack.ps1 -Grep app-memory-s1.67
 */

const APP_URL = process.env.E2E_APP_URL ?? 'http://127.0.0.1:5174'
const AGENT_URL = 'http://127.0.0.1:8099'

interface EpisodeItem {
  id: string
  kind: string
  label: string
  summary: string
  occurred_at: string
  source_message_id: string | null
  source_index: number
}

interface EpisodesPayload {
  episodes: EpisodeItem[]
}

interface ScopedFact {
  id: string
  key: string
  label: string
  value: string
  confidence: number
  update_time: string | null
  pet_id: string | null
}

interface FactsPayload {
  facts: ScopedFact[]
}

interface FactsCall {
  limit: string | null
}

interface ExportCall {
  method: string
  /** 导出请求的 pet_id 查询参数；通用范围不传该参数，记为 null。 */
  petId: string | null
}

test.beforeEach(async ({ page }) => {
  // 登录页有外部背景图；只放行本机地址，避免离线环境被外网拖住。
  await page.route('**/*', (route) => {
    const url = route.request().url()
    if (
      url.startsWith(APP_URL) ||
      url.startsWith('http://localhost') ||
      url.startsWith('http://127.0.0.1') ||
      url.startsWith('data:')
    ) {
      return route.continue()
    }
    return route.abort()
  })
})

async function loginApp(page: Page, phone: string): Promise<void> {
  await page.goto(`${APP_URL}/#/login`, { waitUntil: 'domcontentloaded' })
  await page.getByTestId('login-phone').fill(phone)
  await page.getByTestId('login-password').fill('secret123')
  await page.getByTestId('login-submit').click()
  await expect(page).toHaveURL(/#\/home/, { timeout: 30_000 })
}

async function sendChat(page: Page, text: string): Promise<void> {
  await page.getByTestId('chat-input').fill(text)
  await page.getByTestId('chat-send').click()
}

function localDate(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

function isMemoryApi(pathname: string): boolean {
  return (
    pathname === '/agent/memory/me/facts' ||
    pathname === '/agent/memory/me' ||
    pathname === '/agent/memory/me/export'
  )
}

test('我的记忆：加载只发一次聚合 facts 请求（limit=50），导出按 scopes 逐范围调 /export', async ({
  page,
}) => {
  const factsCalls: FactsCall[] = []
  const exportCalls: ExportCall[] = []
  const legacyCalls: string[] = []
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (!isMemoryApi(url.pathname)) return
    if (url.pathname === '/agent/memory/me/facts') {
      factsCalls.push({ limit: url.searchParams.get('limit') })
    } else if (url.pathname === '/agent/memory/me/export') {
      exportCalls.push({ method: request.method(), petId: url.searchParams.get('pet_id') })
    } else {
      legacyCalls.push(`${request.method()} ${url.pathname}`)
    }
  })

  // 用没有历史记忆的新用户 1006；先经真实聊天写入 1 条鸡肉过敏事实。
  await loginApp(page, '13800001006')
  await page.goto(`${APP_URL}/#/chat`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByTestId('chat-input')).toBeVisible()
  await sendChat(page, '我家豆豆对鸡肉过敏')
  await expect(page.getByTestId('chat-assistant').last()).toContainText('我在呢', {
    timeout: 45_000,
  })

  // 只统计进入「我的记忆」之后的请求：聊天链路不参与这里的聚合接口断言。
  factsCalls.length = 0
  exportCalls.length = 0
  legacyCalls.length = 0

  await page.goto(`${APP_URL}/#/my-memory`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByText('我的记忆', { exact: true })).toBeVisible()
  await expect(page.getByText('1 条记忆')).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('article').filter({ hasText: '鸡肉' })).toHaveCount(1)

  // 首屏仅一次聚合请求（每范围 limit=50）；导出接口不预热，旧单范围列表也不调用。
  expect(factsCalls).toEqual([{ limit: '50' }])
  expect(exportCalls).toEqual([])
  expect(legacyCalls).toEqual([])

  await page.getByRole('button', { name: '导出', exact: true }).click()
  await expect(page.getByText('已导出 1 条记忆')).toBeVisible({ timeout: 15_000 })

  // S1.71：导出按 scopes 顺序逐范围调 /export——通用（不带 pet_id）在前，随后是宠物。
  // 用户 1006 的宠物来自 stub /pet/list，只有 5001（Lumina），所以仅这两个范围；
  // facts 保持加载时那一次 limit=50，不再出现 limit=200，也不退回旧单范围列表接口。
  expect(exportCalls).toEqual([
    { method: 'GET', petId: null },
    { method: 'GET', petId: '5001' },
  ])
  expect(factsCalls).toEqual([{ limit: '50' }])
  expect(legacyCalls).toEqual([])
})

test('同消息多情景：洗澡 + 剪指甲各一条且同源，allergy 事实归属宠物 5001', async ({
  page,
  request,
}) => {
  test.setTimeout(120_000)
  await loginApp(page, '13800001005')
  const token = await page.evaluate(() => localStorage.getItem('satoken'))
  expect(token, 'App 登录后应写入 satoken').toBeTruthy()
  const authHeaders = { satoken: String(token) }

  await page.goto(`${APP_URL}/#/chat`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByTestId('chat-input')).toBeVisible()
  const chatResponsePromise = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' && new URL(response.url()).pathname === '/agent/chat',
    { timeout: 60_000 },
  )
  // 含「洗澡」：桩模型会先调 search_logs，最终答「9月1日打过疫苗…」，不是「我在呢」。
  await sendChat(page, '今天给 Lumina 洗了澡，还剪了指甲，Lumina 对鸡肉过敏')
  const chatResponse = await chatResponsePromise
  expect(chatResponse.ok(), `聊天接口返回 ${chatResponse.status()}`).toBeTruthy()
  await chatResponse.finished()

  let episodesPayload: EpisodesPayload | null = null
  let factsPayload: FactsPayload | null = null
  await expect
    .poll(
      async () => {
        const episodesRes = await request.get(
          `${AGENT_URL}/agent/memory/me/episodes?pet_id=5001&limit=20`,
          { headers: authHeaders },
        )
        if (!episodesRes.ok()) return `episodes-http-${episodesRes.status()}`
        episodesPayload = (await episodesRes.json()) as EpisodesPayload

        const factsRes = await request.get(`${AGENT_URL}/agent/memory/me/facts?limit=50`, {
          headers: authHeaders,
        })
        if (!factsRes.ok()) return `facts-http-${factsRes.status()}`
        factsPayload = (await factsRes.json()) as FactsPayload
        return `${episodesPayload.episodes.length}/${factsPayload.facts.length}`
      },
      { timeout: 45_000, intervals: [500, 1000, 1500, 2000] },
    )
    .toBe('2/1')

  const episodes = episodesPayload?.episodes ?? []
  expect(episodes).toHaveLength(2)
  expect(new Set(episodes.map((item) => item.kind))).toEqual(new Set(['bath', 'nails']))

  const bath = episodes.find((item) => item.kind === 'bath')
  const nails = episodes.find((item) => item.kind === 'nails')
  const occurredAt = `${localDate()} 00:00:00`
  expect(bath).toMatchObject({
    label: '洗澡',
    summary: '今天给 Lumina 洗了澡',
    occurred_at: occurredAt,
    source_index: 0,
  })
  expect(nails).toMatchObject({
    label: '剪指甲',
    summary: '还剪了指甲',
    occurred_at: occurredAt,
    source_index: 0,
  })

  // 同一消息的两个情景共享 source_message_id；各自的 source_index 都从 0 起。
  expect(bath?.source_message_id, 'bath 应有来源消息 id').toBeTruthy()
  expect(nails?.source_message_id).toBe(bath?.source_message_id)
  expect(bath?.id).not.toBe(nails?.id)

  const facts = factsPayload?.facts ?? []
  expect(facts).toHaveLength(1)
  expect(facts[0]).toMatchObject({
    key: 'allergy',
    label: '过敏',
    value: '鸡肉',
    pet_id: '5001',
  })
})
