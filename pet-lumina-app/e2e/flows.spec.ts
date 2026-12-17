import { expect, test, type Page } from '@playwright/test'

const APP_URL = process.env.E2E_APP_URL ?? 'http://127.0.0.1:5174'
const ADMIN_URL = process.env.E2E_ADMIN_URL ?? 'http://127.0.0.1:3000'

// 管理端用例依赖第一条用例创建的会话；429 用例依赖独立用户的配额，故整体串行。
test.describe.configure({ mode: 'serial' })

test.beforeEach(async ({ page }) => {
  // 登录页有外部背景图；只放行本机地址，避免 CI/离线环境被外网拖住。
  await page.route('**/*', (route) => {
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

test('App：登录 → 对话 → 引用 → 回跳记录', async ({ page }) => {
  await loginApp(page, '13800001001')
  await page.goto(`${APP_URL}/#/chat`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByTestId('chat-input')).toBeVisible()

  await sendChat(page, '帮我看看疫苗记录')

  const assistant = page.getByTestId('chat-assistant').last()
  await expect(assistant).toContainText('9月1日打过疫苗', { timeout: 45_000 })

  // 按文本选中记录引用：模型可能先调 get_pet_profile，第一条引用未必是日志。
  const citation = assistant.getByTestId('chat-citation').filter({ hasText: '疫苗记录' })
  await expect(citation).toHaveCount(1)
  await citation.click()
  await expect(page).toHaveURL(/#\/log\/7001/, { timeout: 15_000 })
})

test('App：对话写入记忆 → 我的记忆删除 → 刷新仍为空', async ({ page }) => {
  // 限流按用户计；用新手机号，避免和首条用例抢每分钟 1 次配额。
  await loginApp(page, '13800001003')
  await page.goto(`${APP_URL}/#/chat`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByTestId('chat-input')).toBeVisible()

  await sendChat(page, '我家豆豆对鸡肉过敏')
  await expect(page.getByTestId('chat-assistant').last()).toContainText('我在呢', { timeout: 45_000 })

  // 记忆在 DONE 前由 Runner._observe 内联写入，页面打开时应已可读。
  await page.goto(`${APP_URL}/#/my-memory`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByText('我的记忆', { exact: true })).toBeVisible()
  await expect(page.getByText('1 条记忆')).toBeVisible({ timeout: 15_000 })

  const row = page.locator('article').filter({ hasText: '鸡肉' })
  await expect(row).toHaveCount(1)
  await row.getByRole('button', { name: '删除这条记忆' }).click()
  await expect(page.getByRole('heading', { name: '删除记忆' })).toBeVisible()
  await page.getByRole('button', { name: '删除', exact: true }).click()
  await expect(page.getByText('这里还没有记忆')).toBeVisible({ timeout: 15_000 })

  // 删除必须落到 Agent 记忆存储，而不是只移除当前页面状态。
  await page.reload({ waitUntil: 'domcontentloaded' })
  await expect(page.getByText('这里还没有记忆')).toBeVisible({ timeout: 15_000 })
})

test.describe('管理端', () => {
  test.use({ baseURL: ADMIN_URL, viewport: { width: 1440, height: 900 } })

  test('管理员：登录 → 会话列表 → 会话详情', async ({ page }) => {
    await page.goto('/#/login', { waitUntil: 'domcontentloaded' })
    await page.getByTestId('admin-login-phone').fill('13900000000')
    await page.getByTestId('admin-login-password').fill('admin123')
    await page.getByTestId('admin-login-submit').click()
    await expect(page).toHaveURL(/\/dashboard/, { timeout: 30_000 })

    await page.goto('/#/agent/sessions', { waitUntil: 'domcontentloaded' })
    await expect(page.getByTestId('admin-session-table')).toBeVisible()

    // 前面的记忆用例也会创建会话；按首条用户消息选中疫苗会话，别依赖列表顺序。
    const sessionRow = page
      .getByTestId('admin-session-table')
      .locator('tr')
      .filter({ hasText: '帮我看看疫苗记录' })
    await expect(sessionRow).toHaveCount(1)
    await sessionRow.getByTestId('admin-session-open').click()
    await expect(page).toHaveURL(/#\/agent\/sessions\/\d+/, { timeout: 15_000 })

    const detail = page.getByTestId('admin-session-detail')
    await expect(detail).toBeVisible()
    await expect(detail.getByText('对话流')).toBeVisible()
    await expect(detail.getByText('帮我看看疫苗记录')).toBeVisible()
    await expect(detail.getByText(/9月1日打过疫苗/)).toBeVisible()
    await expect(detail.getByText(/引用.*疫苗记录/).first()).toBeVisible()
    await expect(detail.getByText('运行轨迹')).toBeVisible()
  })

  test('管理员：模型配置 → 测试连接 → 保存 → 禁用回退', async ({ page }) => {
    // 每个 Playwright test 是独立上下文，管理端登录态不跨用例复用。
    await page.goto('/#/login', { waitUntil: 'domcontentloaded' })
    await page.getByTestId('admin-login-phone').fill('13900000000')
    await page.getByTestId('admin-login-password').fill('admin123')
    await page.getByTestId('admin-login-submit').click()
    await expect(page).toHaveURL(/\/dashboard/, { timeout: 30_000 })

    await page.goto('/#/agent/model', { waitUntil: 'domcontentloaded' })
    await expect(page.getByTestId('model-config-page')).toBeVisible()
    await expect(page.getByText('环境变量兜底').first()).toBeVisible()

    // 环境变量兜底时没有已保存的 DB Key；测试/保存都要求先填 Key。
    await page.getByPlaceholder('sk-...（启用时必须填写）').fill('stub-key')
    await page.getByTestId('model-config-test').click()
    await expect(page.getByText(/连接成功：stub，\d+ ms/)).toBeVisible({ timeout: 15_000 })

    await page.getByTestId('model-config-save').click()
    await expect(page.getByText('配置已保存并热应用')).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText('数据库配置', { exact: true }).first()).toBeVisible()
    await expect(page.getByText('stub（数据库）')).toBeVisible()

    // 关闭开关再保存：运行时回退环境变量，页脚出现禁用提示。
    // Element Plus 的 switch 输入框不可见，点击外层可见控件。
    await page.locator('.el-switch').click()
    await page.getByTestId('model-config-save').click()
    await expect(page.getByText('已禁用数据库配置，运行时回退环境变量')).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText('数据库配置已禁用，当前使用环境变量兜底')).toBeVisible()
  })

  test('管理员：功能开关 → 新建 → 编辑 → 删除', async ({ page }) => {
    await page.goto('/#/login', { waitUntil: 'domcontentloaded' })
    await page.getByTestId('admin-login-phone').fill('13900000000')
    await page.getByTestId('admin-login-password').fill('admin123')
    await page.getByTestId('admin-login-submit').click()
    await expect(page).toHaveURL(/\/dashboard/, { timeout: 30_000 })

    await page.goto('/#/agent/feature-flags', { waitUntil: 'domcontentloaded' })
    await expect(page.getByTestId('feature-flags-page')).toBeVisible()
    const table = page.getByTestId('feature-flag-table')
    const rows = table.locator('tr.feature-flag-row')

    // e2e 栈预置 app.memory_entry 打开，供前面的记忆用例使用。
    const preset = rows.filter({ hasText: 'app.memory_entry' })
    await expect(preset).toHaveCount(1)
    await expect(preset).toContainText('启用')
    await expect(preset).toContainText('100%')

    await page.getByRole('textbox', { name: '开关 key' }).fill('e2e.smoke')
    // Element Plus 的 switch 原生 input 不可见，点击外层可见控件。
    await page.locator('.el-switch').click()
    await page.getByRole('spinbutton', { name: '放量比例（%）' }).fill('100')
    await page.getByRole('textbox', { name: '渠道清单（channels）' }).fill('app, web')
    await page.getByRole('textbox', { name: '说明' }).fill('e2e 新建开关')
    await page.getByTestId('feature-flag-save').click()
    await expect(page.getByText('已创建功能开关「e2e.smoke」')).toBeVisible({ timeout: 15_000 })

    const created = rows.filter({ hasText: 'e2e.smoke' })
    await expect(created).toHaveCount(1)
    await expect(created).toContainText('启用')
    await expect(created).toContainText('app, web')
    await expect(created).toContainText('e2e 新建开关')

    await created.getByTestId('feature-flag-edit').click()
    await expect(page.getByText('编辑开关 · e2e.smoke')).toBeVisible()
    await page.locator('.el-switch').click()
    await page.getByRole('textbox', { name: '说明' }).fill('e2e 已停用')
    await page.getByTestId('feature-flag-save').click()
    await expect(page.getByText('已更新功能开关「e2e.smoke」')).toBeVisible({ timeout: 15_000 })

    const edited = rows.filter({ hasText: 'e2e.smoke' })
    await expect(edited).toHaveCount(1)
    await expect(edited).toContainText('停用')
    await expect(edited).toContainText('e2e 已停用')

    await edited.getByTestId('feature-flag-delete').click()
    await page.locator('.el-message-box').getByRole('button', { name: '删除' }).click()
    await expect(page.getByText('已删除功能开关「e2e.smoke」')).toBeVisible({ timeout: 15_000 })
    await expect(rows.filter({ hasText: 'e2e.smoke' })).toHaveCount(0)
  })
})

test('App：功能开关删除后隐藏「我的记忆」入口并拦截直达路由', async ({ page }) => {
  // 先由管理员删除 app.memory_entry，验证 App 端 fail-closed。
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`${ADMIN_URL}/#/login`, { waitUntil: 'domcontentloaded' })
  await page.getByTestId('admin-login-phone').fill('13900000000')
  await page.getByTestId('admin-login-password').fill('admin123')
  await page.getByTestId('admin-login-submit').click()
  await expect(page).toHaveURL(/\/dashboard/, { timeout: 30_000 })
  await page.goto(`${ADMIN_URL}/#/agent/feature-flags`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByTestId('feature-flags-page')).toBeVisible()

  const rows = page.getByTestId('feature-flag-table').locator('tr.feature-flag-row')
  const preset = rows.filter({ hasText: 'app.memory_entry' })
  await expect(preset).toHaveCount(1)
  await preset.getByTestId('feature-flag-delete').click()
  await page.locator('.el-message-box').getByRole('button', { name: '删除' }).click()
  await expect(page.getByText('已删除功能开关「app.memory_entry」')).toBeVisible({ timeout: 15_000 })
  await expect(rows.filter({ hasText: 'app.memory_entry' })).toHaveCount(0)

  await page.setViewportSize({ width: 390, height: 844 })
  await loginApp(page, '13800001003')
  await page.goto(`${APP_URL}/#/profile`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByText('系统设置', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '我的记忆' })).toHaveCount(0)

  // 直达 URL 也由路由守卫重定向回个人中心。
  await page.goto(`${APP_URL}/#/my-memory`, { waitUntil: 'domcontentloaded' })
  await expect(page).toHaveURL(/#\/profile/, { timeout: 15_000 })
  await expect(page.getByRole('button', { name: '我的记忆' })).toHaveCount(0)
})

test('App：429 → 提示「请求太频繁」+ 重试按钮', async ({ page }) => {
  await loginApp(page, '13800001002')
  await page.goto(`${APP_URL}/#/chat`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByTestId('chat-input')).toBeVisible()

  // 该 Agent 进程配置为每分钟 1 次；第一问放行，第二问触发 429。
  await sendChat(page, '你好')
  await expect(page.getByTestId('chat-assistant').last()).toContainText('我在呢', { timeout: 30_000 })

  await sendChat(page, '再说一次')
  const error = page.getByTestId('chat-error')
  await expect(error).toContainText('请求太频繁', { timeout: 15_000 })
  await expect(page.getByTestId('chat-retry')).toBeVisible()

  await page.getByTestId('chat-retry').click()
  await expect(page.getByTestId('chat-error')).toContainText('请求太频繁', { timeout: 15_000 })
})
