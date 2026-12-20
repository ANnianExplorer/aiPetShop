import { expect, test, type Page } from '@playwright/test'

const ADMIN_URL = process.env.E2E_ADMIN_URL ?? 'http://127.0.0.1:3000'
const TITLE_SUFFIX = ' · PetLumina 管理后台'

// 读屏语义审计（管理端）：用 Chromium Accessibility.getFullAXTree 读真实可访问性树，
// 再核对 DOM 侧的 aria-hidden / alt / id / aria-current 接线，不依赖源码扫描。
type AxValue = { value?: unknown }
type AxNode = {
  nodeId?: string
  parentId?: string
  childIds?: string[]
  ignored?: boolean
  role?: AxValue
  name?: AxValue
  properties?: Array<{ name: string; value?: AxValue }>
}

type AdminRouteSpec = {
  path: string
  /** 路由 meta.title；页面唯一 h1 与 document.title 都来自它。 */
  title: string
  /** 预期 aria-current="page" 的侧栏项名称；null = 该路由不属于侧栏导航（仅 /profile 与 /login）。 */
  nav: string | null
  /** 侧栏高亮项的链接目标（子路由如 /user/add 高亮 /user）；默认等于 path。 */
  navPath?: string
  /** h1 文本；登录页的品牌 h1 与路由标题不同，其余默认等于 title。 */
  h1?: string
}

const ADMIN_ROUTES: AdminRouteSpec[] = [
  { path: '/dashboard', title: '数据概览', nav: '数据概览' },
  { path: '/user', title: '用户管理', nav: '用户管理' },
  { path: '/user/add', title: '新增用户', nav: '用户管理', navPath: '/user' },
  { path: '/pet', title: '宠物管理', nav: '宠物管理' },
  { path: '/pet/add', title: '添加宠物', nav: '宠物管理', navPath: '/pet' },
  { path: '/post', title: '帖子管理', nav: '帖子管理' },
  { path: '/comment', title: '评论管理', nav: '评论管理' },
  { path: '/log', title: '生活记录', nav: '生活记录' },
  { path: '/topic', title: '话题管理', nav: '话题管理' },
  { path: '/health', title: '健康数据', nav: '健康数据' },
  { path: '/notification', title: '通知管理', nav: '通知管理' },
  { path: '/violation', title: '违规管理', nav: '违规管理' },
  { path: '/agent/sessions', title: '会话工作台', nav: '会话工作台' },
  { path: '/agent/queue', title: '队列运维', nav: '队列运维' },
  { path: '/agent/model', title: '模型配置', nav: '模型配置' },
  { path: '/agent/prompt-canary', title: '提示词灰度', nav: '提示词灰度' },
  { path: '/agent/feature-flags', title: '功能开关', nav: '功能开关' },
  { path: '/agent/memory', title: '长期记忆', nav: '长期记忆' },
  { path: '/agent/graph', title: '知识图谱', nav: '知识图谱' },
  { path: '/agent/profile', title: '宠物画像', nav: '宠物画像' },
  { path: '/settings', title: '系统设置', nav: '系统设置' },
  { path: '/profile', title: '个人中心', nav: null },
]

const LOGIN_ROUTE: AdminRouteSpec = {
  path: '/login',
  title: '管理员登录',
  h1: 'PetLumina',
  nav: null,
}

const INTERACTIVE_ROLES = new Set([
  'button', 'link', 'textbox', 'searchbox', 'combobox', 'checkbox', 'radio', 'switch',
  'slider', 'spinbutton', 'tab', 'menuitem', 'option', 'menuitemcheckbox', 'menuitemradio',
])

// 管理端 material-symbols-outlined 的连字文本（含侧栏菜单 icon 字段）。
// 这些字符串绝不能出现在交互元素的可访问名称里。
const ICON_LIGATURES = [
  'add', 'add_a_photo', 'add_circle', 'analytics', 'arrow_back', 'arrow_forward', 'article',
  'block', 'call', 'chat', 'chat_bubble', 'check_circle', 'chevron_right', 'close', 'cloud_sync',
  'dashboard', 'delete', 'description', 'donut_large', 'download_done', 'edit', 'edit_note',
  'error_outline', 'expand_more', 'favorite', 'filter_list', 'flag', 'forum', 'gpp_maybe', 'group',
  'history', 'history_edu', 'hub', 'info', 'location_on', 'lock', 'logout', 'mail',
  'medical_information', 'medical_services', 'monitor_heart', 'monitor_weight', 'more_horiz',
  'more_vert', 'notifications', 'notifications_off', 'pending_actions', 'person', 'person_add',
  'person_search', 'pets', 'phone', 'phonelink_lock', 'photo_camera', 'post_add', 'psychology',
  'queue', 'refresh', 'restaurant', 'rocket_launch', 'route', 'save', 'schedule', 'science',
  'search', 'sell', 'settings', 'shield', 'show_chart', 'smart_toy', 'smartphone', 'topic',
  'trending_up', 'tune', 'verified_user', 'visibility', 'visibility_off', 'warning',
]

const SKIP_LINK_SELECTOR = 'a[href="#main-content"]'

function blockExternal(page: Page) {
  return page.route('**/*', (route) => {
    const url = route.request().url()
    if (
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

async function loginAdmin(page: Page): Promise<void> {
  await page.goto(`${ADMIN_URL}/#/login`, { waitUntil: 'domcontentloaded' })
  await page.getByTestId('admin-login-phone').fill('13900000000')
  await page.getByTestId('admin-login-password').fill('admin123')
  await page.getByTestId('admin-login-submit').click()
  await expect(page).toHaveURL(/\/dashboard/, { timeout: 30_000 })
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

/** hash 路由的链接目标（#...），用于比对 aria-current 是否指向当前路由。 */
function hashTarget(href: string): string {
  const index = href.indexOf('#')
  return index >= 0 ? href.slice(index) : href
}

/**
 * Accessibility.getFullAXTree 返回的 nodes 数组不保证是文档顺序（实测 /settings、/profile 的
 * heading 在数组里乱序），所以按 nodeId/childIds 从 RootWebArea 做 DFS 还原树序后再判标题顺序。
 */
function flattenAxInTreeOrder(nodes: AxNode[]): AxNode[] {
  const byId = new Map<string, AxNode>()
  for (const node of nodes) {
    if (node.nodeId !== undefined) byId.set(String(node.nodeId), node)
  }
  const root =
    nodes.find((node) => String(node.role?.value ?? '') === 'RootWebArea') ??
    nodes.find((node) => node.parentId === undefined)
  if (!root) return nodes.filter((node) => !node.ignored)

  const ordered: AxNode[] = []
  const seen = new Set<AxNode>()
  const walk = (node: AxNode): void => {
    if (seen.has(node)) return
    seen.add(node)
    if (!node.ignored) ordered.push(node)
    for (const childId of node.childIds ?? []) {
      const child = byId.get(String(childId))
      if (child) walk(child)
    }
  }
  walk(root)

  // 兜底：不在 RootWebArea 子树里的 live 节点按原序补到末尾，保证不漏检。
  for (const node of nodes) {
    if (!node.ignored && !seen.has(node)) ordered.push(node)
  }
  return ordered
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

async function auditAdminRoute(page: Page, spec: AdminRouteSpec, problems: string[]): Promise<void> {
  const tag = `[${spec.path}]`
  const expectedTitle = `${spec.title}${TITLE_SUFFIX}`
  const expectedH1 = spec.h1 ?? spec.title

  try {
    await page.goto(`${ADMIN_URL}/#${spec.path}`, { waitUntil: 'domcontentloaded' })
    await expect(page).toHaveTitle(expectedTitle, { timeout: 20_000 })
    await expect(page.locator('h1')).toHaveText(expectedH1, { timeout: 20_000 })
  } catch (error) {
    problems.push(`${tag} 未到达预期页面（title 应为「${expectedTitle}」、h1 应为「${expectedH1}」）：${describeError(error)}`)
    return
  }

  // 等数据填充完再读树：SPA 路由切换没有 load 事件，只能等网络静默 + 短暂安定。
  await page.waitForLoadState('networkidle', { timeout: 5_000 }).catch(() => {})
  await page.waitForTimeout(500)

  const axNodes = await readAxNodes(page)
  const live = flattenAxInTreeOrder(axNodes)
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
  } else if (h1Headings[0].name !== expectedH1) {
    problems.push(`${tag} h1 可访问名应为「${expectedH1}」，实际「${h1Headings[0].name}」`)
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
    const readableText = (el: Element): string => {
      const aria = el.getAttribute('aria-label')
      if (aria && aria.trim()) return aria.trim()
      const clone = el.cloneNode(true) as Element
      clone.querySelectorAll('[aria-hidden="true"]').forEach((node) => node.remove())
      return (clone.textContent ?? '').replace(/\s+/g, ' ').trim()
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
    const hiddenContainers = Array.from(document.querySelectorAll('[aria-hidden="true"]')).filter(isVisible)
    const focusableSelector = 'a[href], button, input:not([type="hidden"]), select, textarea, [tabindex]:not([tabindex="-1"])'
    let focusableInAriaHidden = 0
    for (const container of hiddenContainers) {
      focusableInAriaHidden += Array.from(container.querySelectorAll(focusableSelector)).filter(isVisible).length
    }
    const ariaCurrent = Array.from(document.querySelectorAll('[aria-current="page"]'))
      .filter(isVisible)
      .map((el) => ({
        name: readableText(el),
        href: (el.getAttribute('href') ?? '').trim(),
      }))
    const skipLink = document.querySelector('a[href="#main-content"]')
    const mainEl = document.querySelector('main')
    return {
      htmlLang: document.documentElement.lang,
      exposedIcons,
      imgsMissingAlt,
      duplicateIds,
      focusableInAriaHidden,
      ariaCurrent,
      skipLinkText: (skipLink?.textContent ?? '').replace(/\s+/g, ' ').trim(),
      mainId: mainEl?.id ?? '',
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

  if (spec.path !== '/login') {
    if (dom.mainId !== 'main-content') {
      problems.push(`${tag} main 应有 id="main-content"，实际「${dom.mainId}」`)
    }
    if (dom.skipLinkText !== '跳到主内容') {
      problems.push(`${tag} 缺少 skip link（应为 a[href="#main-content"]「跳到主内容」），实际「${dom.skipLinkText}」`)
    }
  }

  // Vue Router 会自动给所有 exact-active 的 RouterLink 加 aria-current（例如 /dashboard 的品牌链接、
  // /notification 的 Header 铃铛链接），这些也是合法指向当前页；所以这里不数「恰好 1 个」，
  // 而是要求：侧栏期望项确实带 aria-current，且所有 aria-current 的 href 都指向当前路由/其侧栏父级。
  if (spec.nav === null) {
    if (dom.ariaCurrent.length > 0) {
      problems.push(`${tag} 该路由不应有 aria-current="page"，实际 ${dom.ariaCurrent.length} 个：${dom.ariaCurrent.map((item) => item.name).join('、')}`)
    }
  } else {
    const expectedNavHref = `#${spec.navPath ?? spec.path}`
    const allowedHrefs = new Set([`#${spec.path}`, expectedNavHref])
    const current = dom.ariaCurrent.map((item) => ({ name: item.name, href: hashTarget(item.href) }))
    const stray = current.filter((item) => !allowedHrefs.has(item.href))
    if (stray.length > 0) {
      problems.push(`${tag} aria-current="page" 指向非当前项：${stray.map((item) => `「${item.name}」→ ${item.href || '无 href'}`).join('；')}`)
    }
    const hasNavCurrent = current.some((item) => item.name === spec.nav && item.href === expectedNavHref)
    if (!hasNavCurrent) {
      problems.push(
        `${tag} 侧栏当前项「${spec.nav}」缺 aria-current="page"（期望 href ${expectedNavHref}）；实际：${
          current.map((item) => `「${item.name}」→ ${item.href || '无 href'}`).join('；') || '无'
        }`,
      )
    }
  }
}

test.use({ baseURL: ADMIN_URL, viewport: { width: 1440, height: 900 } })

test('管理端 a11y：登录页（标签可定位 / 唯一 h1 / main / 无未命名控件）', async ({ page }) => {
  test.setTimeout(120_000)
  await blockExternal(page)
  const problems: string[] = []
  await auditAdminRoute(page, LOGIN_ROUTE, problems)
  expect(problems, problems.join('\n')).toEqual([])

  await expect(page.getByLabel('手机号')).toBeVisible()
  await expect(page.getByLabel('密码')).toBeVisible()
  await expect(page.getByRole('button', { name: '登录', exact: true })).toBeEnabled()
  await expect(page.getByRole('button', { name: '忘记密码?' })).toBeVisible()
})

test('管理端 a11y：22 个无参路由（唯一 h1 / 标题不跳级 / 可访问名 / aria-current）', async ({ page }) => {
  test.setTimeout(300_000)
  await blockExternal(page)
  await loginAdmin(page)
  const problems: string[] = []
  for (const spec of ADMIN_ROUTES) {
    await auditAdminRoute(page, spec, problems)
  }
  expect(problems, problems.join('\n')).toEqual([])
})

test('管理端 a11y：键盘 skip link 与侧栏导航 Enter 跳转（/user → /pet）', async ({ page }) => {
  test.setTimeout(120_000)
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/dashboard`, { waitUntil: 'domcontentloaded' })
  await expect(page.locator('h1')).toHaveText('数据概览', { timeout: 20_000 })

  // 模拟刚加载完页面：焦点回到 body，按 Tab 应首先落到 skip link。
  await page.evaluate(() => {
    const active = document.activeElement
    if (active instanceof HTMLElement) active.blur()
  })
  const skipLink = page.locator('.skip-link')
  await expect(skipLink).not.toBeInViewport()
  await page.keyboard.press('Tab')
  await expect(skipLink).toBeFocused()
  await expect(skipLink).toHaveText('跳到主内容')
  await expect(skipLink).toBeInViewport()
  await page.keyboard.press('Enter')
  await expect(page.locator('#main-content')).toBeFocused()
  // skip link 用 @click.prevent 接管，hash 路由不能因为 href="#main-content" 被改掉。
  await expect(page).toHaveURL(/#\/dashboard$/)

  // 侧栏导航是真实 <a href>，聚焦后按 Enter 可以原生跳转。
  const nav = page.getByRole('navigation', { name: '主导航' })
  const userLink = nav.getByRole('link', { name: '用户管理', exact: true })
  await userLink.focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/user$/)
  await expect(page.locator('h1')).toHaveText('用户管理')
  await expect(userLink).toHaveAttribute('aria-current', 'page')

  const petLink = nav.getByRole('link', { name: '宠物管理', exact: true })
  await petLink.focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/pet$/)
  await expect(page.locator('h1')).toHaveText('宠物管理')
  await expect(petLink).toHaveAttribute('aria-current', 'page')
  await expect(nav.locator('[aria-current="page"]')).toHaveCount(1)
})
