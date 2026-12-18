import { expect, test, type Page } from '@playwright/test'

const APP_URL = process.env.E2E_APP_URL ?? 'http://127.0.0.1:5174'
const ADMIN_URL = process.env.E2E_ADMIN_URL ?? 'http://127.0.0.1:3000'

// 读屏语义审计：用 Chromium Accessibility.getFullAXTree 读真实可访问性树，
// 再核对 DOM 侧的 aria-hidden / alt / id 等可访问性接线，不依赖源码扫描。
type AxValue = { value?: unknown }
type AxNode = {
  ignored?: boolean
  role?: AxValue
  name?: AxValue
  properties?: Array<{ name: string; value?: AxValue }>
}
type RouteSpec = { path: string; title: string; h1: string }

const INTERACTIVE_ROLES = new Set([
  'button', 'link', 'textbox', 'searchbox', 'combobox', 'checkbox', 'radio', 'switch',
  'slider', 'spinbutton', 'tab', 'menuitem', 'option', 'menuitemcheckbox', 'menuitemradio',
])

// src/**/*.vue 里 material-symbols-outlined 的连字文本（图标名）。
// 这些字符串绝不能进入可访问名称：图标 span 必须 aria-hidden="true"。
const ICON_LIGATURES = [
  'add', 'add_a_photo', 'add_circle', 'add_photo_alternate', 'alternate_email', 'arrow_back',
  'arrow_downward', 'arrow_forward', 'arrow_upward', 'attach_file', 'bar_chart', 'bookmark',
  'bookmark_border', 'category', 'chat', 'chat_bubble', 'check', 'check_circle', 'chevron_left',
  'chevron_right', 'close', 'dark_mode', 'delete', 'download', 'ecg_heart', 'edit', 'edit_note',
  'edit_square', 'error', 'error_outline', 'event_available', 'expand_more', 'favorite',
  'favorite_border', 'forum', 'group', 'groups', 'history', 'hourglass_top', 'info', 'key',
  'language', 'lightbulb', 'link', 'location_on', 'lock', 'lock_reset', 'logout', 'mail',
  'medical_information', 'medical_services', 'mode_comment', 'monitor_heart', 'monitor_weight',
  'mood', 'more_horiz', 'more_vert', 'notifications', 'notifications_none', 'person', 'pets',
  'phone', 'phone_iphone', 'progress_activity', 'psychology', 'public', 'restaurant', 'search',
  'send', 'share', 'sleep', 'smartphone', 'travel_explore', 'verified_user', 'visibility',
  'visibility_off', 'water_drop',
]

const ANON_ROUTES: RouteSpec[] = [
  { path: '/login', title: '登录 · PetLumina', h1: '^PetLumina$' },
  { path: '/sign-up', title: '注册 · PetLumina', h1: '^PetLumina$' },
  { path: '/reset-password', title: '重置密码 · PetLumina', h1: '设置新密码' },
]

const APP_ROUTES: RouteSpec[] = [
  { path: '/home', title: '首页 · PetLumina', h1: '你好' },
  { path: '/chat', title: '对话 · PetLumina', h1: '^Lumina$' },
  { path: '/community', title: '宠物社区 · PetLumina', h1: '宠物社区' },
  { path: '/wellness', title: '饮食健康 · PetLumina', h1: '健康' },
  { path: '/profile', title: '个人中心 · PetLumina', h1: '测试用户' },
  { path: '/life-log', title: '生活记录 · PetLumina', h1: '生活记录' },
  { path: '/pet-studio', title: '桌宠工坊 · PetLumina', h1: '用图片生成桌宠' },
  { path: '/schedules', title: '日程安排 · PetLumina', h1: '全部日程' },
  { path: '/notifications', title: '通知 · PetLumina', h1: '^通知$' },
  { path: '/general-settings', title: '通用设置 · PetLumina', h1: '通用设置' },
  { path: '/edit-profile', title: '编辑资料 · PetLumina', h1: '编辑个人资料' },
  { path: '/account-security', title: '账号与安全 · PetLumina', h1: '账号与安全' },
  { path: '/help-feedback', title: '帮助与反馈 · PetLumina', h1: '帮助与反馈' },
  { path: '/topics-list', title: '话题列表 · PetLumina', h1: '全部话题' },
  { path: '/new-log', title: '发布记录 · PetLumina', h1: '发布记录' },
  { path: '/new-topic', title: '创建话题 · PetLumina', h1: '创建话题' },
  { path: '/create-post', title: '发布帖子 · PetLumina', h1: '发布帖子' },
  { path: '/add-reminder', title: '新增提醒 · PetLumina', h1: '新增提醒' },
  { path: '/add-plan', title: '新增健康计划 · PetLumina', h1: '新增计划' },
  { path: '/weekly-health-detail', title: '每周健康 · PetLumina', h1: '周健康指标详情' },
  { path: '/record-health-data', title: '记录健康数据 · PetLumina', h1: '录入健康数据' },
  { path: '/add-pet', title: '添加宠物 · PetLumina', h1: '添加宠物' },
]

const MY_MEMORY_ROUTE: RouteSpec = {
  path: '/my-memory',
  title: '我的记忆 · PetLumina',
  h1: '我的记忆',
}

function blockExternal(page: Page) {
  return page.route('**/*', (route) => {
    const url = route.request().url()
    if (
      url.startsWith(APP_URL) ||
      url.startsWith(ADMIN_URL) ||
      url.startsWith('http://localhost') ||
      url.startsWith('http://127.0.0.1') ||
      url.startsWith('data:')
    ) {
      return route.continue()
    }
    return route.abort()
  })
}

async function loginApp(page: Page, phone: string): Promise<void> {
  await page.goto(`${APP_URL}/#/login`, { waitUntil: 'domcontentloaded' })
  await page.getByTestId('login-phone').fill(phone)
  await page.getByTestId('login-password').fill('secret123')
  await page.getByTestId('login-submit').click()
  await expect(page).toHaveURL(/#\/home/, { timeout: 30_000 })
}

async function readAxNodes(page: Page): Promise<AxNode[]> {
  const client = await page.context().newCDPSession(page)
  try {
    const result = (await client.send('Accessibility.getFullAXTree')) as { nodes: AxNode[] }
    return result.nodes
  } finally {
    await client.detach()
  }
}

function hasIconLigature(name: string): boolean {
  const words = name.split(/\s+/)
  return ICON_LIGATURES.some((token) => (token.includes('_') ? name.includes(token) : words.includes(token)))
}

function describeError(error: unknown): string {
  if (error instanceof Error) {
    const first = error.message.split('\n').find((line) => line.trim().length > 0) ?? error.message
    return first.slice(0, 260)
  }
  return String(error)
}

async function auditRoute(page: Page, spec: RouteSpec, problems: string[]): Promise<void> {
  const tag = `[${spec.path}]`
  try {
    await page.goto(`${APP_URL}/#${spec.path}`, { waitUntil: 'domcontentloaded' })
    await expect(page).toHaveTitle(spec.title, { timeout: 20_000 })
    await expect(page.locator('h1')).toHaveText(new RegExp(spec.h1), { timeout: 20_000 })
  } catch (error) {
    problems.push(`${tag} 未到达预期页面（title 应为「${spec.title}」、h1 应匹配 /${spec.h1}/）：${describeError(error)}`)
    return
  }

  // 等数据填充完再读树：SPA 路由切换没有 load 事件，只能等网络静默 + 短暂安定。
  await page.waitForLoadState('networkidle', { timeout: 5_000 }).catch(() => {})
  await page.waitForTimeout(500)

  const axNodes = await readAxNodes(page)
  const live = axNodes.filter((node) => !node.ignored)
  const roleOf = (node: AxNode) => String(node.role?.value ?? '')
  const nameOf = (node: AxNode) => String(node.name?.value ?? '').replace(/\s+/g, ' ').trim()

  const headings = live
    .filter((node) => roleOf(node) === 'heading')
    .map((node) => ({
      level: Number((node.properties ?? []).find((property) => property.name === 'level')?.value?.value ?? 0),
      name: nameOf(node),
    }))
  const h1Headings = headings.filter((heading) => heading.level === 1)
  if (h1Headings.length !== 1) {
    problems.push(`${tag} h1 应恰有 1 个，实际 ${h1Headings.length} 个；标题序列=${JSON.stringify(headings.map((h) => `h${h.level}:${h.name}`))}`)
  }
  if (headings.length === 0) {
    problems.push(`${tag} 页面没有任何 heading`)
  } else {
    if (headings[0].level !== 1) {
      problems.push(`${tag} 首个标题应为 h1，实际 h${headings[0].level}「${headings[0].name}」`)
    }
    for (let i = 0; i < headings.length; i += 1) {
      if (headings[i].name === '') {
        problems.push(`${tag} 第 ${i + 1} 个标题（h${headings[i].level}）可访问名称为空`)
      }
      if (i > 0 && headings[i].level > headings[i - 1].level + 1) {
        problems.push(`${tag} 标题层级跳级：h${headings[i - 1].level}「${headings[i - 1].name}」→ h${headings[i].level}「${headings[i].name}」`)
      }
    }
  }

  const mainCount = live.filter((node) => roleOf(node) === 'main').length
  if (mainCount !== 1) {
    problems.push(`${tag} main 地标应恰有 1 个，实际 ${mainCount} 个`)
  }

  const interactive = live.filter((node) => INTERACTIVE_ROLES.has(roleOf(node)))
  const unnamed = interactive.filter((node) => nameOf(node) === '')
  if (unnamed.length > 0) {
    problems.push(`${tag} ${unnamed.length} 个交互元素无可访问名称，角色：${unnamed.map((node) => roleOf(node)).join('、')}`)
  }
  const polluted = interactive.filter((node) => hasIconLigature(nameOf(node)))
  if (polluted.length > 0) {
    problems.push(
      `${tag} ${polluted.length} 个可访问名称混入图标连字：${polluted
        .slice(0, 6)
        .map((node) => `${roleOf(node)}「${nameOf(node)}」`)
        .join('；')}`,
    )
  }
  const unnamedImages = live.filter((node) => roleOf(node) === 'image' && nameOf(node) === '').length
  if (unnamedImages > 0) {
    problems.push(`${tag} 可访问性树里有 ${unnamedImages} 个 image 节点没有名称（缺 alt 或 alt 未生效）`)
  }

  const dom = await page.evaluate(() => {
    const isVisible = (el: Element): boolean => {
      const rect = el.getBoundingClientRect()
      if (rect.width === 0 || rect.height === 0) return false
      const style = window.getComputedStyle(el)
      return style.display !== 'none' && style.visibility !== 'hidden'
    }
    const icons = Array.from(document.querySelectorAll('span.material-symbols-outlined')).filter(isVisible)
    const exposedIcons = icons
      .filter((el) => el.closest('[aria-hidden="true"]') === null)
      .map((el) => (el.textContent ?? '').trim())
    const imgsMissingAlt = Array.from(document.images)
      .filter(isVisible)
      .filter((img) => !img.hasAttribute('alt'))
      .map((img) => img.getAttribute('src') ?? '')
    const ids = Array.from(document.querySelectorAll('[id]'))
      .map((el) => el.id)
      .filter((id) => id.length > 0)
    const duplicateIds = Array.from(new Set(ids.filter((id, index) => ids.indexOf(id) !== index)))
    const hiddenContainers = Array.from(document.querySelectorAll('[aria-hidden="true"]')).filter((el) => isVisible(el))
    const focusableSelector = 'a[href], button, input:not([type="hidden"]), select, textarea, [tabindex]:not([tabindex="-1"])'
    let focusableInAriaHidden = 0
    for (const container of hiddenContainers) {
      const focusables = Array.from(container.querySelectorAll(focusableSelector)).filter(isVisible)
      focusableInAriaHidden += focusables.length
    }
    return {
      htmlLang: document.documentElement.lang,
      visibleIconCount: icons.length,
      exposedIcons,
      imgsMissingAlt,
      duplicateIds,
      focusableInAriaHidden,
    }
  })

  if (!dom.htmlLang.toLowerCase().startsWith('zh')) {
    problems.push(`${tag} <html lang> 应为 zh*，实际「${dom.htmlLang}」`)
  }
  if (dom.exposedIcons.length > 0) {
    problems.push(`${tag} ${dom.exposedIcons.length} 个可见图标连字未 aria-hidden：${dom.exposedIcons.slice(0, 8).join(',')}`)
  }
  if (dom.imgsMissingAlt.length > 0) {
    problems.push(`${tag} ${dom.imgsMissingAlt.length} 张可见图片缺 alt 属性：${dom.imgsMissingAlt.slice(0, 4).join(' | ')}`)
  }
  if (dom.duplicateIds.length > 0) {
    problems.push(`${tag} 存在重复 id：${dom.duplicateIds.slice(0, 8).join(', ')}`)
  }
  if (dom.focusableInAriaHidden > 0) {
    problems.push(`${tag} aria-hidden 容器内仍有 ${dom.focusableInAriaHidden} 个可聚焦元素（读屏不可见但可 Tab 到）`)
  }
}

test('a11y 语义：匿名 3 个路由（登录 / 注册 / 重置密码）', async ({ page }) => {
  test.setTimeout(120_000)
  await blockExternal(page)
  const problems: string[] = []
  for (const spec of ANON_ROUTES) {
    await auditRoute(page, spec, problems)
  }
  expect(problems, problems.join('\n')).toEqual([])
})

test('a11y 语义：已登录 22 个路由（唯一 h1 / 标题不跳级 / main 地标 / 可访问名称）', async ({ page }) => {
  test.setTimeout(300_000)
  await blockExternal(page)
  await loginApp(page, '13800001001')
  const problems: string[] = []
  for (const spec of APP_ROUTES) {
    await auditRoute(page, spec, problems)
  }
  expect(problems, problems.join('\n')).toEqual([])
})

// /my-memory 受 app.memory_entry 功能开关门控：开关关闭时直达会重定向 /profile。
// 本文件按文件名排在 flows.spec.ts 之前，e2e 栈 seed 开启开关时先于 flows 的关闭步骤执行。
test('a11y 语义：我的记忆（需 app.memory_entry 开启）', async ({ page }) => {
  test.setTimeout(120_000)
  await blockExternal(page)
  await loginApp(page, '13800001001')
  await page.goto(`${APP_URL}/#/my-memory`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1_500)
  if (!page.url().includes('/my-memory')) {
    test.skip(
      true,
      `app.memory_entry 开关未开启（/my-memory 被重定向到 ${page.url()}）；请用开启开关的 e2e 栈重跑，并保证本文件先于 flows.spec.ts 执行`,
    )
  }
  const problems: string[] = []
  await auditRoute(page, MY_MEMORY_ROUTE, problems)
  expect(problems, problems.join('\n')).toEqual([])
})
