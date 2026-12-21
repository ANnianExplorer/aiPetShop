import { expect, test } from '@playwright/test'
import {
  ADMIN_ROUTES,
  ADMIN_URL,
  LOGIN_ROUTE,
  auditAdminRoute,
  blockExternal,
  loginAdmin,
} from './support/adminA11y'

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
