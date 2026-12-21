import { expect, test, type APIRequestContext } from '@playwright/test'
import {
  ADMIN_URL,
  auditAdminRoute,
  blockExternal,
  loginAdmin,
  type AdminRouteSpec,
} from './support/adminA11y'

test.use({ baseURL: ADMIN_URL, viewport: { width: 1440, height: 900 } })

// 会话详情走真实 agent-backend（:8099，内存事件库）：用 flows.spec 不占用的用户造会话，
// 避开「每用户每分钟 1 次」的限流串扰；首条消息也故意不用 flows 的「帮我看看疫苗记录」，
// 避免管理端会话列表按首条消息筛选时与 flows 的 `toHaveCount(1)` 断言相互影响。
const AGENT_URL = process.env.E2E_AGENT_URL ?? 'http://127.0.0.1:8099'
const CHAT_USER_ID = '1099'
const CHAT_USER_TOKEN = `token-${CHAT_USER_ID}`
const ADMIN_TOKEN = 'token-admin'
const CHAT_MESSAGE = '帮我查一下最近的疫苗记录'

type SessionRow = { id: string; user_id: string; title: string }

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

/**
 * 复用 user 1099 已有会话（同一 e2e 栈第二次跑本 spec 时不再触发每分钟 1 次的限流），
 * 没有才真发一条对话造会话：stub LLM 见到「记录/疫苗」会走 search_logs 工具并产出回答。
 */
async function ensureChatSession(api: APIRequestContext): Promise<string> {
  const existing = await listUserSessions(api, CHAT_USER_ID)
  if (existing.length > 0) return existing[0].id

  const res = await api.post(`${AGENT_URL}/agent/chat`, {
    headers: { satoken: CHAT_USER_TOKEN },
    data: { message: CHAT_MESSAGE, channel: 'app' },
    timeout: 90_000,
  })
  if (!res.ok()) {
    throw new Error(`创建会话失败：HTTP ${res.status()} ${(await res.text()).slice(0, 300)}`)
  }
  // SSE 响应完整收完时 run 已结束、会话已落库；列表可能短暂延迟，重试几次。
  for (let attempt = 0; attempt < 20; attempt += 1) {
    const rows = await listUserSessions(api, CHAT_USER_ID)
    if (rows.length > 0) return rows[0].id
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  throw new Error(`会话没有出现在管理端列表（user_id=${CHAT_USER_ID}）`)
}

// ---- 5 个 stub 后端详情路由：等真实数据到位后再读 AX 树，避免审到 loading / 空壳。 ----
const STUB_DETAIL_ROUTES: AdminRouteSpec[] = [
  {
    path: '/user/edit/1001',
    title: '编辑用户',
    nav: '用户管理',
    navPath: '/user',
    ready: async (page) => {
      await expect(page.locator('#edit-user-nickname')).toHaveValue('Lumina 主人', { timeout: 20_000 })
    },
  },
  {
    path: '/pet/edit/5001',
    title: '编辑宠物',
    nav: '宠物管理',
    navPath: '/pet',
    ready: async (page) => {
      await expect(page.locator('#pet-edit-name')).toHaveValue('Lumina', { timeout: 20_000 })
    },
  },
  {
    path: '/pet/5001',
    title: '宠物详情',
    nav: '宠物管理',
    navPath: '/pet',
    ready: async (page) => {
      await expect(page.getByRole('heading', { name: 'Lumina', level: 2 })).toBeVisible({ timeout: 20_000 })
      await expect(page.getByRole('heading', { name: '健康记录', level: 3 })).toBeVisible()
      await expect(page.getByText('13800001001').first()).toBeVisible()
    },
  },
  {
    path: '/post/6001',
    title: '帖子详情',
    nav: '帖子管理',
    navPath: '/post',
    ready: async (page) => {
      await expect(page.getByRole('heading', { name: '作者信息', level: 3 })).toBeVisible({ timeout: 20_000 })
      await expect(page.getByRole('heading', { name: 'Lumina 主人', level: 4 })).toBeVisible()
    },
  },
  {
    path: '/log/7001',
    title: '记录详情',
    nav: '生活记录',
    navPath: '/log',
    ready: async (page) => {
      await expect(page.locator('#record-title')).toHaveText('疫苗记录', { timeout: 20_000 })
    },
  },
]

test('管理端 a11y 详情：5 个 stub 数据详情路由（唯一 h1 / 标题层级 / 可访问名 / aria-current）', async ({
  page,
}) => {
  test.setTimeout(240_000)
  await blockExternal(page)
  await loginAdmin(page)
  const problems: string[] = []
  for (const spec of STUB_DETAIL_ROUTES) {
    await auditAdminRoute(page, spec, problems)
  }
  expect(problems, problems.join('\n')).toEqual([])
})

test('管理端 a11y 详情：会话详情（真实 agent-backend 会话 → 对话流 / 运行轨迹）', async ({ page, request }) => {
  test.setTimeout(240_000)
  await blockExternal(page)
  const sessionId = await ensureChatSession(request)
  await loginAdmin(page)

  const problems: string[] = []
  await auditAdminRoute(
    page,
    {
      path: `/agent/sessions/${sessionId}`,
      title: '会话详情',
      nav: '会话工作台',
      navPath: '/agent/sessions',
      ready: async (target) => {
        await expect(target.getByTestId('admin-message').first()).toBeVisible({ timeout: 25_000 })
        await expect(target.getByTestId('admin-message').filter({ hasText: '9月1日打过疫苗' }).first()).toBeVisible()
        await expect(target.getByRole('heading', { name: '运行轨迹', level: 3 })).toBeVisible()
      },
    },
    problems,
  )
  expect(problems, problems.join('\n')).toEqual([])

  // 确认审的是真实会话详情（非空态/错误态），并保留 flows.spec 依赖的语义锚点。
  await expect(page).toHaveURL(new RegExp(`#/agent/sessions/${sessionId}$`))
  const detail = page.getByTestId('admin-session-detail')
  await expect(detail).toBeVisible()
  await expect(detail.getByText('对话流')).toBeVisible()
  await expect(detail.getByText('运行轨迹')).toBeVisible()
  await expect(detail.getByText(CHAT_MESSAGE)).toBeVisible()
  await expect(detail.getByText(/9月1日打过疫苗/)).toBeVisible()
  await expect(detail.getByRole('button', { name: '返回会话列表' })).toBeVisible()
})

test('管理端 a11y 详情：EditPet 上传区改为可聚焦 button，Enter 可触发文件选择', async ({ page }) => {
  test.setTimeout(120_000)
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/pet/edit/5001`, { waitUntil: 'domcontentloaded' })
  await expect(page.locator('#pet-edit-name')).toHaveValue('Lumina', { timeout: 20_000 })

  const trigger = page.getByRole('button', { name: '更换宠物照片' })
  await expect(trigger).toBeVisible()
  await trigger.focus()
  await expect(trigger).toBeFocused()
  const chooserPromise = page.waitForEvent('filechooser', { timeout: 10_000 })
  await page.keyboard.press('Enter')
  const chooser = await chooserPromise
  expect(chooser.isMultiple()).toBe(false)
})

test('管理端 a11y 详情：负控——故意破坏 h1 / aria-current / 图标 / 按钮名后审计能抓到回归', async ({ page }) => {
  test.setTimeout(120_000)
  await blockExternal(page)
  await loginAdmin(page)
  const base = STUB_DETAIL_ROUTES.find((route) => route.path === '/pet/5001')
  expect(base).toBeTruthy()

  const problems: string[] = []
  await auditAdminRoute(
    page,
    {
      ...(base as AdminRouteSpec),
      afterLoad: async (target) => {
        await target.evaluate(() => {
          const h1 = document.querySelector('h1')
          if (h1) h1.textContent = '被破坏的标题'
          document.querySelectorAll('a[aria-current="page"]').forEach((link) => link.removeAttribute('aria-current'))
          const icon = document.createElement('span')
          icon.className = 'material-symbols-outlined'
          icon.textContent = 'pets'
          document.body.appendChild(icon)
          const unnamed = document.createElement('button')
          unnamed.type = 'button'
          unnamed.style.cssText = 'display:block;width:20px;height:20px'
          document.body.appendChild(unnamed)
        })
      },
    },
    problems,
  )

  const text = problems.join('\n')
  expect(text).toContain('h1 可访问名应为「宠物详情」')
  expect(text).toContain('缺 aria-current="page"')
  expect(text).toContain('未 aria-hidden')
  expect(text).toContain('无可访问名称')
})
