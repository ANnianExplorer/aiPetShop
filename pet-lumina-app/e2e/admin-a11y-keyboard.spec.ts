import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { ADMIN_URL, blockExternal, loginAdmin } from './support/adminA11y'

/**
 * S1.66 管理端无障碍：页面级整卡点击键盘化 + 图表替代文本。
 * 与 admin-a11y.spec.ts 的 22 路由审计互补：这里验证键盘/鼠标等价路径与真实数据摘要。
 * 运行：pet-lumina-app/scripts/e2e-stack.ps1 -Grep "admin-a11y-keyboard"
 */

const JAVA_URL = 'http://127.0.0.1:8080'
const AGENT_URL = 'http://127.0.0.1:8099'
/** 图谱 seed 用独立用户 1004（flows 只用 1001/1002/1003）；限流按用户计，不会互相影响。 */
const GRAPH_USER_ID = '1004'
const GRAPH_USER_PHONE = '13800001004'
const PNG_1X1 = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64',
)

test.use({ baseURL: ADMIN_URL, viewport: { width: 1440, height: 900 } })

async function openAdmin(page: Page, hashPath: string): Promise<void> {
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#${hashPath}`, { waitUntil: 'domcontentloaded' })
}

type GraphNode = { id: string; kind: string; label: string; detail?: string | null }
type GraphEdge = { source: string; target: string; kind: string; label?: string | null }
type GraphPayload = { user_id: string; pet_id: string | null; nodes: GraphNode[]; edges: GraphEdge[] }

test('宠物管理：卡片标题为拉伸链接，Tab/Enter 与鼠标点卡空白均进入 /pet/5001', async ({ page }) => {
  await openAdmin(page, '/pet')
  await expect(page.locator('h1')).toHaveText('宠物管理')

  const luminaLink = page.getByRole('link', { name: 'Lumina', exact: true })
  await expect(luminaLink).toBeVisible()
  await expect(luminaLink).toHaveAttribute('href', /#\/pet\/5001$/)

  // 键盘：焦点在「筛选宠物」按钮上，Tab 的下一站就是第一张卡的标题链接（不再是外层 div@click）
  await page.getByRole('button', { name: '筛选宠物', exact: true }).focus()
  await page.keyboard.press('Tab')
  await expect(luminaLink).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/pet\/5001$/)
  await expect(page.locator('h1')).toHaveText('宠物详情')
  await expect(page.getByRole('heading', { name: 'Lumina', exact: true })).toBeVisible()

  // 鼠标：回到列表，点卡片封面空白处（不是标题链接的可见文字，也不是「更多操作」按钮）
  await page.goto(`${ADMIN_URL}/#/pet`, { waitUntil: 'domcontentloaded' })
  await expect(page.locator('h1')).toHaveText('宠物管理')
  // 等新页内容出现 + out-in 路由过渡结束（过渡期间旧页离场、新页入场，DOM 会重挂）
  await expect(page.getByRole('button', { name: '筛选宠物', exact: true })).toBeVisible()
  await expect(page.locator('.page-leave-active, .page-enter-active')).toHaveCount(0)
  const card = page.locator('article').filter({ has: page.getByRole('link', { name: 'Lumina', exact: true }) })
  await expect(card).toBeVisible()
  // 等卡片自己的 float-up 动画结束；用 JS 滚动代替 scrollIntoViewIfNeeded（后者要等 stability，会撞上入场动画/节点重挂）
  await card.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished.catch(() => undefined))))
  await card.evaluate((el) => el.scrollIntoView({ block: 'center' }))
  const box = await card.boundingBox()
  expect(box).not.toBeNull()
  if (!box) return
  const blank = { x: Math.round(box.x + 24), y: Math.round(box.y + 24) }
  // 命中的应是标题链接的拉伸 ::after（返回 <a>），证明整卡点击由链接覆盖层承担
  const hit = await page.evaluate(({ x, y }) => {
    const el = document.elementFromPoint(x, y)
    return el ? { tag: el.tagName, text: (el.textContent ?? '').trim() } : null
  }, blank)
  expect(hit?.tag).toBe('A')
  expect(hit?.text).toBe('Lumina')
  await page.mouse.click(blank.x, blank.y)
  await expect(page).toHaveURL(/#\/pet\/5001$/)
  await expect(page.locator('h1')).toHaveText('宠物详情')
  await expect(page.getByRole('heading', { name: 'Lumina', exact: true })).toBeVisible()
})

test('生活记录：键盘聚焦标题链接 Enter 进入 /log/7001；鼠标点卡空白同样可进详情', async ({ page }) => {
  await openAdmin(page, '/log')
  await expect(page.locator('h1')).toHaveText('生活记录')

  const titleLink = page.getByRole('link', { name: '疫苗记录', exact: true })
  const detailLink = page.getByRole('link', { name: '查看详情', exact: true }).first()
  await expect(titleLink).toBeVisible()
  await expect(titleLink).toHaveAttribute('href', /#\/log\/7001$/)
  await expect(detailLink).toHaveAttribute('href', /#\/log\/7001$/)
  // 同卡「更多操作」仍是独立 button，且压在拉伸链接之上（z-10）
  const firstCard = page.locator('article').filter({ has: titleLink })
  await expect(firstCard.getByRole('button', { name: '更多操作', exact: true })).toBeAttached()

  // 键盘：从筛选区最后一个按钮「重置」Tab 到第一张卡的标题链接
  await page.getByRole('button', { name: '重置', exact: true }).focus()
  await page.keyboard.press('Tab')
  await expect(titleLink).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/log\/7001$/)
  await expect(page.locator('h1')).toHaveText('记录详情')
  await expect(page.getByRole('heading', { name: '疫苗记录', exact: true })).toBeVisible()
  await expect(page.getByText('猫三联，第二针')).toBeVisible()

  // 鼠标：点卡片左下角日期徽章区域的空白（不是链接文字/按钮）也能进详情
  await page.goto(`${ADMIN_URL}/#/log`, { waitUntil: 'domcontentloaded' })
  await expect(page.locator('h1')).toHaveText('生活记录')
  // 等新页筛选区（仅 LogList 有「搜索」按钮）+ out-in 路由过渡结束，再等卡片自身浮入动画结束
  await expect(page.getByRole('button', { name: '搜索', exact: true })).toBeVisible()
  await expect(page.locator('.page-leave-active, .page-enter-active')).toHaveCount(0)
  const logCard = page.locator('article').filter({ has: page.getByRole('link', { name: '疫苗记录', exact: true }) })
  await expect(logCard).toBeVisible()
  await logCard.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished.catch(() => undefined))))
  await logCard.evaluate((el) => el.scrollIntoView({ block: 'center' }))
  const box = await logCard.boundingBox()
  expect(box).not.toBeNull()
  if (!box) return
  const blank = { x: Math.round(box.x + 40), y: Math.round(box.y + box.height - 24) }
  const hit = await page.evaluate(({ x, y }) => {
    const el = document.elementFromPoint(x, y)
    return el ? { tag: el.tagName, text: (el.textContent ?? '').trim() } : null
  }, blank)
  expect(hit?.tag).toBe('A')
  await page.mouse.click(blank.x, blank.y)
  await expect(page).toHaveURL(/#\/log\/7001$/)
  await expect(page.locator('h1')).toHaveText('记录详情')
  await expect(page.getByRole('heading', { name: '疫苗记录', exact: true })).toBeVisible()
})

test('帖子管理：作者筛选是真实 button，Enter/Space 触发过滤且只剩该作者的帖子', async ({ page }) => {
  await openAdmin(page, '/post')
  await expect(page.locator('h1')).toHaveText('帖子管理')

  const table = page.getByTestId('post-table')
  const rows = table.locator('tr.el-table__row')
  await expect(rows).toHaveCount(3)

  const luminaBtn = page.getByRole('button', { name: '筛选作者 Lumina 主人', exact: true }).first()
  await expect(luminaBtn).toBeVisible()
  expect(await luminaBtn.evaluate((el) => el.tagName)).toBe('BUTTON')
  expect(await luminaBtn.evaluate((el) => (el as HTMLButtonElement).type)).toBe('button')

  // Enter：筛选作者 Lumina 主人 → 2 行，且豆豆妈的筛选按钮消失
  await luminaBtn.focus()
  await expect(luminaBtn).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByText('正在查看作者「Lumina 主人」的所有帖子', { exact: true })).toBeVisible()
  await expect(rows).toHaveCount(2)
  await expect(page.getByRole('button', { name: '筛选作者 Lumina 主人', exact: true })).toHaveCount(2)
  await expect(page.getByRole('button', { name: '筛选作者 豆豆妈', exact: true })).toHaveCount(0)

  // 清除筛选 → 恢复 3 行；Space 触发另一种作者筛选 → 1 行
  await page.getByRole('button', { name: '清除筛选', exact: true }).click()
  await expect(rows).toHaveCount(3)
  const doudouBtn = page.getByRole('button', { name: '筛选作者 豆豆妈', exact: true }).first()
  await doudouBtn.focus()
  await page.keyboard.press('Space')
  await expect(page.getByText('正在查看作者「豆豆妈」的所有帖子', { exact: true })).toBeVisible()
  await expect(rows).toHaveCount(1)
  await expect(page.getByRole('button', { name: '筛选作者 豆豆妈', exact: true })).toHaveCount(1)
  await expect(page.getByTestId('post-table')).toContainText('豆豆妈')
  await expect(page.getByTestId('post-table')).not.toContainText('Lumina 主人')
})

test('添加宠物：类型 radio 可 Tab/方向键/空格切换；上传按钮 Enter 触发文件选择', async ({ page }) => {
  await openAdmin(page, '/pet/add')
  await expect(page.locator('h1')).toHaveText('添加宠物')

  const dog = page.getByRole('radio', { name: '狗狗', exact: true })
  const cat = page.getByRole('radio', { name: '猫咪', exact: true })
  const other = page.getByRole('radio', { name: '其他', exact: true })
  await expect(dog).toBeChecked()
  await expect(cat).not.toBeChecked()

  // Tab：从「年龄」输入框出发，下一站是选中的类型 radio（hidden 已换成 sr-only + peer）
  await page.locator('#pet-add-age').focus()
  await page.keyboard.press('Tab')
  await expect(dog).toBeFocused()
  // 焦点可见：peer-focus-visible:ring-2 给相邻视觉块加 ring（box-shadow 非 none）
  const focusRing = await dog.evaluate((el) => {
    const visual = el.nextElementSibling
    return visual instanceof HTMLElement ? getComputedStyle(visual).boxShadow : ''
  })
  expect(focusRing).not.toBe('none')
  expect(focusRing.length).toBeGreaterThan(0)

  // 方向键：dog → cat → other → cat，选中态与预览联动
  await page.keyboard.press('ArrowRight')
  await expect(cat).toBeChecked()
  await expect(dog).not.toBeChecked()
  await expect(page.locator('.sticky').getByText('品种 · 猫咪', { exact: true })).toBeVisible()

  await page.keyboard.press('ArrowRight')
  await expect(other).toBeChecked()
  await expect(page.locator('.sticky').getByText('品种 · 其他', { exact: true })).toBeVisible()

  await page.keyboard.press('ArrowLeft')
  await expect(cat).toBeChecked()

  // 空格：聚焦未选中的 radio 后按 Space 选中
  await other.focus()
  await page.keyboard.press('Space')
  await expect(other).toBeChecked()
  await expect(page.locator('.sticky').getByText('其他', { exact: true })).toBeVisible()

  // 上传：真按钮可聚焦，Enter 打开文件选择（不真正提交表单）
  const uploadBtn = page.getByRole('button', { name: '上传宠物照片', exact: true })
  await expect(uploadBtn).toBeVisible()
  await uploadBtn.focus()
  await expect(uploadBtn).toBeFocused()
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser', { timeout: 10_000 }),
    page.keyboard.press('Enter'),
  ])
  expect(chooser.isMultiple()).toBe(false)
  await chooser.setFiles({ name: 'lumina.png', mimeType: 'image/png', buffer: PNG_1X1 })
  await expect(page.getByText('照片上传成功', { exact: true })).toBeVisible()
  await expect(page.locator('.sticky img')).toBeVisible()
  await expect(page.locator('.sticky img')).toHaveAttribute('alt', '宠物照片预览')
})

test('新增用户：头像上传为可聚焦按钮，Tab 可达、Enter 触发文件选择，表单键盘输入不变', async ({ page }) => {
  await openAdmin(page, '/user/add')
  await expect(page.locator('h1')).toHaveText('新增用户')

  const uploadBtn = page.getByRole('button', { name: '上传头像', exact: true })
  await expect(uploadBtn).toBeVisible()
  // 键盘：从「返回用户列表」Tab 的下一站是上传按钮（hidden file input 不参与 Tab）
  await page.getByRole('button', { name: '返回用户列表', exact: true }).focus()
  await page.keyboard.press('Tab')
  await expect(uploadBtn).toBeFocused()
  const outline = await uploadBtn.evaluate((el) => getComputedStyle(el).outlineWidth)
  expect(outline).not.toBe('0px')

  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser', { timeout: 10_000 }),
    page.keyboard.press('Enter'),
  ])
  await chooser.setFiles({ name: 'avatar.png', mimeType: 'image/png', buffer: PNG_1X1 })
  await expect(page.getByText('头像上传成功', { exact: true })).toBeVisible()
  await expect(page.getByAltText('用户头像', { exact: true })).toBeVisible()
  await expect(page.locator('input[type="file"]')).toBeHidden() // 文件输入仍隐藏，只由按钮代理

  // 其余表单：标签关联 + 键盘输入仍正常
  const nickname = page.getByLabel('昵称', { exact: true })
  await nickname.focus()
  await page.keyboard.type('键盘可达')
  await expect(nickname).toHaveValue('键盘可达')
  await page.locator('#add-user-phone').focus()
  await page.keyboard.type('13800009999')
  await expect(page.locator('#add-user-phone')).toHaveValue('13800009999')
})

test('数据概览：图表 role=img 的可访问名随异步数据从「加载中」变为真实摘要，并有 sr-only 数据表', async ({ page }) => {
  test.setTimeout(120_000)
  await blockExternal(page)

  // 门控 stats 响应：先验证数据未到时的「加载中」替代文本，再放行验证真实数据摘要
  let releaseStats: () => void = () => {}
  const statsGate = new Promise<void>((resolve) => {
    releaseStats = resolve
  })
  let gated = 0
  await page.route('**/admin/dashboard/stats', async (route) => {
    if (route.request().method() !== 'GET') {
      await route.continue()
      return
    }
    gated += 1
    await statsGate
    await route.continue()
  })

  try {
    await loginAdmin(page)
    await expect(page.getByTestId('trend-chart')).toHaveAttribute('role', 'img')
    await expect(page.getByTestId('trend-chart')).toHaveAttribute('aria-label', '每周活跃趋势图：图表加载中')
    await expect(page.getByTestId('pet-type-chart')).toHaveAttribute('aria-label', '宠物种类占比图：图表加载中')
    await expect.poll(() => gated, { timeout: 10_000 }).toBeGreaterThanOrEqual(1)
  } finally {
    releaseStats()
  }

  const TREND =
    '每周活跃趋势图：2026-09-01 12 人、2026-09-02 18 人、2026-09-03 15 人、2026-09-04 22 人、2026-09-05 26 人、2026-09-06 31 人、2026-09-07 28 人'
  const PIE = '宠物种类占比图：猫 1 只（33%）、狗 1 只（33%）、其他 1 只（33%）'

  // 数据到达后 aria-label 更新为真实摘要；role=img 可按名字被辅助技术/角色查询命中
  await expect(page.getByRole('img', { name: TREND, exact: true })).toBeVisible()
  await expect(page.getByRole('img', { name: PIE, exact: true })).toBeVisible()
  await expect(page.getByTestId('trend-chart')).toHaveAttribute('aria-label', TREND)
  await expect(page.getByTestId('pet-type-chart')).toHaveAttribute('aria-label', PIE)

  // 图表真的渲染出 canvas；内层图容器 aria-hidden，避免读屏重复读
  await expect(page.getByTestId('trend-chart').locator('canvas').first()).toBeVisible()
  await expect(page.getByTestId('pet-type-chart').locator('canvas').first()).toBeVisible()
  await expect(page.getByTestId('trend-chart').locator('[aria-hidden="true"]').first()).toBeAttached()

  // sr-only fallback 数据表：真实 7 天数据、三种宠物类型与占比
  const trendTable = page.getByTestId('trend-table')
  await expect(trendTable).toBeAttached()
  await expect(trendTable.locator('tbody tr')).toHaveCount(7)
  await expect(trendTable).toContainText('2026-09-01')
  await expect(trendTable).toContainText('12 人')
  await expect(trendTable).toContainText('2026-09-07')
  await expect(trendTable).toContainText('28 人')

  const petTable = page.getByTestId('pet-type-table')
  await expect(petTable.locator('tbody tr')).toHaveCount(3)
  await expect(petTable).toContainText('猫')
  await expect(petTable).toContainText('33%')
  await expect(petTable).toContainText('其他')
})

test('知识图谱：空态有可读说明；真实对话数据渲染后 role=img 摘要 + sr-only 节点/关系列表与接口一致', async ({
  page,
  request,
}) => {
  test.setTimeout(180_000)
  await blockExternal(page)
  await loginAdmin(page)
  const adminToken = await page.evaluate(() => localStorage.getItem('satoken'))
  expect(adminToken, '管理员登录后应写入 satoken').toBeTruthy()

  // 独立用户 1004：发一轮真实对话，产生 1 条记忆事实 + 对话事件（限流按用户计，不碰 flows 的 1001/1002/1003）
  const loginRes = await request.post(`${JAVA_URL}/api/v1/auth/login`, {
    data: { phone: GRAPH_USER_PHONE, password: 'secret123' },
  })
  const loginBody = (await loginRes.json()) as { code: number; data?: { token?: string } }
  expect(loginBody.code).toBe(0)
  const userToken = loginBody.data?.token
  expect(userToken).toBeTruthy()
  const chatRes = await request.post(`${AGENT_URL}/agent/chat`, {
    headers: { satoken: String(userToken) },
    data: { message: '我家豆豆对鸡肉过敏' },
    timeout: 60_000,
  })
  const chatText = await chatRes.text()
  expect(chatRes.ok(), chatText.slice(0, 300)).toBeTruthy()

  let graphPayload: GraphPayload | null = null
  await expect
    .poll(
      async () => {
        const res = await request.get(
          `${AGENT_URL}/agent/admin/graph?user_id=${GRAPH_USER_ID}&sessions=3&runs_per_session=3`,
          { headers: { satoken: String(adminToken) } },
        )
        if (!res.ok()) return `http-${res.status()}`
        const body = (await res.json()) as GraphPayload
        graphPayload = body
        const facts = body.nodes.filter((n) => n.kind === 'fact').length
        const events = body.nodes.filter((n) => n.kind === 'event').length
        return facts >= 1 && events >= 1 ? 'ready' : `waiting nodes=${body.nodes.length} facts=${facts} events=${events}`
      },
      { timeout: 45_000, intervals: [500, 1000, 1500, 2000] },
    )
    .toBe('ready')

  const payload = graphPayload
  if (!payload) throw new Error('图谱接口未返回数据')

  const kindCount = { pet: 0, fact: 0, event: 0 }
  for (const node of payload.nodes) {
    if (node.kind === 'pet' || node.kind === 'fact' || node.kind === 'event') kindCount[node.kind] += 1
  }
  const rootId = payload.nodes[0]?.id
  expect(kindCount.pet).toBe(1)
  expect(kindCount.fact).toBeGreaterThanOrEqual(1)
  expect(kindCount.event).toBeGreaterThanOrEqual(1)
  expect(payload.edges.length).toBe(payload.nodes.length - 1) // 星形：只有 宠物→事实 / 宠物→事件
  expect(payload.nodes.some((n) => n.label === '全部宠物')).toBe(true)
  expect(payload.nodes.some((n) => n.kind === 'fact' && n.label.includes('鸡肉'))).toBe(true)
  expect(payload.edges.every((e) => e.source === rootId)).toBe(true)
  expect(payload.edges.some((e) => e.label === '记得')).toBe(true)
  expect(payload.edges.some((e) => e.label === '对话')).toBe(true)

  await page.goto(`${ADMIN_URL}/#/agent/graph`, { waitUntil: 'domcontentloaded' })
  await expect(page.locator('h1')).toHaveText('知识图谱')

  // 未生成时：空态有说明 + sr-only 说明，无 role=img 图表
  await expect(page.getByText('填用户 ID 后生成图谱')).toBeVisible()
  await expect(page.getByTestId('graph-empty-summary')).toHaveText('知识图谱尚未生成：填写用户 ID 后点击「生成图谱」')
  await expect(page.getByTestId('graph-chart')).toHaveCount(0)

  await page.getByRole('textbox', { name: '用户 ID（必填）', exact: true }).fill(GRAPH_USER_ID)
  await page.getByRole('button', { name: '生成图谱', exact: true }).click()

  const chart = page.getByTestId('graph-chart')
  await expect(chart).toBeVisible({ timeout: 30_000 })
  await expect(chart.locator('canvas').first()).toBeVisible()
  await expect(chart).toHaveAttribute('role', 'img')

  // 替代名 = 用接口返回的真实节点/边拼出的摘要
  const labels = payload.nodes
    .slice(0, 8)
    .map((n) => n.label)
    .join('；')
  const expectedLabel = `知识图谱：共 ${payload.nodes.length} 个节点（宠物 ${kindCount.pet}、记忆事实 ${kindCount.fact}、对话事件 ${kindCount.event}）、${payload.edges.length} 条关系。节点包括：${labels}${payload.nodes.length > 8 ? `；等共 ${payload.nodes.length} 个节点` : ''}。`
  await expect(chart).toHaveAttribute('aria-label', expectedLabel)
  await expect(page.getByRole('img', { name: expectedLabel, exact: true })).toBeVisible()

  // sr-only fallback：节点/关系逐条可读
  const nodeList = page.getByTestId('graph-node-list')
  await expect(nodeList.locator('li')).toHaveCount(Math.min(12, payload.nodes.length))
  await expect(nodeList).toContainText('宠物：全部宠物')
  await expect(nodeList).toContainText('记忆事实：')
  await expect(nodeList).toContainText('鸡肉')
  await expect(nodeList).toContainText('对话事件：')
  const edgeList = page.getByTestId('graph-edge-list')
  await expect(edgeList.locator('li')).toHaveCount(payload.edges.length)
  await expect(edgeList).toContainText('全部宠物 → ')
  await expect(edgeList).toContainText('（记得）')
  await expect(edgeList).toContainText('（对话）')
  await expect(page.getByTestId('graph-text-summary')).toContainText(
    `节点列表（前 ${Math.min(12, payload.nodes.length)} 个，共 ${payload.nodes.length} 个）：`,
  )

  // 无记忆/无对话事件的用户 9999：只有一个宠物节点，替代文本如实说明「0 条关系」
  await page.getByRole('button', { name: '清空', exact: true }).click()
  await expect(chart).toHaveCount(0)
  await expect(page.getByTestId('graph-empty-summary')).toHaveText('知识图谱尚未生成：填写用户 ID 后点击「生成图谱」')
  await page.getByRole('textbox', { name: '用户 ID（必填）', exact: true }).fill('9999')
  await page.getByRole('button', { name: '生成图谱', exact: true }).click()
  await expect(chart).toHaveAttribute(
    'aria-label',
    '知识图谱：共 1 个节点（宠物 1、记忆事实 0、对话事件 0）、0 条关系。节点包括：全部宠物。',
  )
  await expect(page.getByTestId('graph-node-list').locator('li')).toHaveCount(1)
  await expect(page.getByTestId('graph-text-summary')).toContainText('暂无关系边。')
  await expect(page.getByTestId('graph-edge-list')).toHaveCount(0)
})
