import { expect, test, type Locator, type Page } from '@playwright/test'
import { ADMIN_URL, blockExternal, loginAdmin } from './support/adminA11y'

test.use({ baseURL: ADMIN_URL, viewport: { width: 1440, height: 900 } })

/**
 * 管理端弹窗 / 抽屉表单的无障碍回归（S1.65）。
 *
 * 全部用真实键盘事件（page.keyboard.press）验证：
 * - 打开后焦点进入 dialog / drawer
 * - 多次 Tab 不离开对话框（Element Plus FocusTrap 圈闭 + 背景 inert）
 * - Esc 关闭后焦点回到触发按钮
 * - 可访问名（role=dialog 的 aria-label、表单 label、ECharts role=img + 数值摘要）
 * - ElMessageBox.confirm 的 role / name / 初始焦点 / Tab / Esc 回焦 / 确认后生效
 */

/** 轮询断言：当前焦点位于容器内（打开后初始焦点、每次 Tab 之后）。 */
async function expectFocusInside(container: Locator, message: string): Promise<void> {
  await expect
    .poll(() => container.evaluate((el) => el.contains(document.activeElement)), {
      message,
      timeout: 5000,
    })
    .toBe(true)
}

/** 打开弹窗时 #app 必须同时 inert + aria-hidden（useModalA11y 的隔离）。 */
async function expectBackgroundIsolated(page: Page): Promise<void> {
  const app = page.locator('#app')
  await expect(app).toHaveAttribute('inert', '')
  await expect(app).toHaveAttribute('aria-hidden', 'true')
}

/** 关闭后 #app 的 inert / aria-hidden 必须全部移除（恢复原值）。 */
async function expectBackgroundRestored(page: Page): Promise<void> {
  await expect
    .poll(() => page.locator('#app').evaluate((el) => el.hasAttribute('inert') || el.hasAttribute('aria-hidden')))
    .toBe(false)
}

/** 连续按真实 Tab；每一次之后焦点都必须在容器内（首尾回绕、不跑到背景）。 */
async function expectTabStaysInside(page: Page, container: Locator, presses: number): Promise<void> {
  for (let i = 0; i < presses; i += 1) {
    await page.keyboard.press('Tab')
    await expect
      .poll(() => container.evaluate((el) => el.contains(document.activeElement)), {
        message: `第 ${i + 1} 次 Tab 后焦点应仍在对话框内`,
        timeout: 3000,
      })
      .toBe(true)
  }
}

test('管理端 a11y：话题新建/编辑 el-dialog — 可访问名、初始焦点、Tab 圈闭、Esc 回焦、校验错误', async ({ page }) => {
  test.setTimeout(150_000)
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/topic`, { waitUntil: 'domcontentloaded' })

  const newButton = page.getByRole('button', { name: '新建话题' })
  await expect(newButton).toBeVisible({ timeout: 20_000 })
  const topicRow = page.locator('.el-table__row').filter({ hasText: '新手养猫' }).first()
  await expect(topicRow).toBeVisible()

  // ---- 新建 ----
  await newButton.click()
  const dialog = page.getByRole('dialog', { name: '新建话题', exact: true })
  await expect(dialog).toBeVisible()
  await expect(dialog).toHaveAttribute('aria-modal', 'true')
  await expectFocusInside(dialog, '打开新建话题后焦点应进入对话框')
  await expectBackgroundIsolated(page)

  const titleInput = dialog.locator('#topic-title')
  const descriptionInput = dialog.locator('#topic-description')
  const imageInput = dialog.locator('#topic-image')
  await expect(titleInput).toHaveAccessibleName(/标题/)
  await expect(descriptionInput).toHaveAccessibleName(/描述/)
  await expect(imageInput).toHaveAccessibleName(/图片/)
  await expect(dialog.getByRole('combobox', { name: '类别', exact: true })).toBeVisible()

  // 空标题提交：role=alert + aria-invalid + aria-describedby + 焦点回到出错字段
  await dialog.getByRole('button', { name: '确定', exact: true }).click()
  const topicAlert = dialog.getByRole('alert')
  await expect(topicAlert).toHaveText('请输入话题标题')
  await expect(topicAlert).toHaveAttribute('id', 'topic-title-error')
  await expect(titleInput).toHaveAttribute('aria-invalid', 'true')
  await expect(titleInput).toHaveAttribute('aria-describedby', 'topic-title-error')
  await expect(titleInput).toBeFocused()

  // 从出错字段开始 Tab 圈闭（包含校验错误提示显示期间）
  await expectTabStaysInside(page, dialog, 16)

  // 输入后错误清除，再按 Esc 关闭
  await titleInput.fill('a11y 测试话题')
  await expect(topicAlert).toHaveCount(0)
  await expect(titleInput).not.toHaveAttribute('aria-invalid', 'true')
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(newButton).toBeFocused()
  await expectBackgroundRestored(page)

  // ---- 编辑 ----
  const editButton = topicRow.getByRole('button', { name: '编辑', exact: true })
  await editButton.click()
  const editDialog = page.getByRole('dialog', { name: '编辑话题', exact: true })
  await expect(editDialog).toBeVisible()
  await expect(editDialog.locator('#topic-title')).toHaveValue('新手养猫')
  await expectFocusInside(editDialog, '打开编辑话题后焦点应进入对话框')
  await expectBackgroundIsolated(page)
  await expectTabStaysInside(page, editDialog, 12)
  await page.keyboard.press('Escape')
  await expect(editDialog).toBeHidden()
  await expect(editButton).toBeFocused()
  await expectBackgroundRestored(page)
})

test('管理端 a11y：违规管理敏感词 el-dialog — 新增校验、编辑回填与回焦', async ({ page }) => {
  test.setTimeout(150_000)
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/violation`, { waitUntil: 'domcontentloaded' })

  const addButton = page.getByRole('button', { name: '添加敏感词' })
  await expect(addButton).toBeVisible({ timeout: 20_000 })
  const wordRow = page.locator('.el-table__row').filter({ hasText: '加微信' }).first()
  await expect(wordRow).toBeVisible()

  // ---- 新增 ----
  await addButton.click()
  const dialog = page.getByRole('dialog', { name: '添加敏感词', exact: true })
  await expect(dialog).toBeVisible()
  await expect(dialog).toHaveAttribute('aria-modal', 'true')
  await expectFocusInside(dialog, '打开添加敏感词后焦点应进入对话框')
  await expectBackgroundIsolated(page)

  const wordInput = dialog.locator('#violation-word')
  await expect(wordInput).toHaveAccessibleName(/敏感词/)
  await expect(dialog.getByRole('combobox', { name: '分类', exact: true })).toBeVisible()
  await expect(dialog.getByRole('combobox', { name: '风险等级', exact: true })).toBeVisible()

  await dialog.getByRole('button', { name: '确认添加', exact: true }).click()
  await expect(dialog.getByRole('alert')).toHaveText('请输入敏感词')
  await expect(dialog.getByRole('alert')).toHaveAttribute('id', 'violation-word-error')
  await expect(wordInput).toHaveAttribute('aria-invalid', 'true')
  await expect(wordInput).toHaveAttribute('aria-describedby', 'violation-word-error')
  await expect(wordInput).toBeFocused()

  await expectTabStaysInside(page, dialog, 18)

  await wordInput.fill('a11y 测试敏感词')
  await expect(dialog.getByRole('alert')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(addButton).toBeFocused()
  await expectBackgroundRestored(page)

  // ---- 编辑（回填 + 状态字段） ----
  const editButton = wordRow.getByRole('button', { name: '编辑敏感词' })
  await editButton.click()
  const editDialog = page.getByRole('dialog', { name: '编辑敏感词', exact: true })
  await expect(editDialog).toBeVisible()
  await expect(editDialog.locator('#violation-word')).toHaveValue('加微信')
  for (const name of ['分类', '风险等级', '状态']) {
    await expect(editDialog.getByRole('combobox', { name, exact: true })).toBeVisible()
  }
  await expectFocusInside(editDialog, '打开编辑敏感词后焦点应进入对话框')
  await expectBackgroundIsolated(page)
  await expectTabStaysInside(page, editDialog, 20)
  await page.keyboard.press('Escape')
  await expect(editDialog).toBeHidden()
  await expect(editButton).toBeFocused()
  await expectBackgroundRestored(page)
})

test('管理端 a11y：违规记录 ElMessageBox — role/name、初始焦点、Tab、Esc 回焦、确认后生效', async ({ page }) => {
  test.setTimeout(150_000)
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/violation`, { waitUntil: 'domcontentloaded' })

  await expect(page.locator('.el-table__row').filter({ hasText: '加微信' }).first()).toBeVisible({ timeout: 20_000 })
  await page.getByRole('button', { name: '违规记录', exact: true }).click()

  const recordRow = page.locator('.el-table__row').filter({ hasText: '加微信送猫粮' }).first()
  await expect(recordRow).toBeVisible()
  await expect(recordRow).toContainText('待处理')
  const handleButton = recordRow.getByRole('button', { name: '标记已处理', exact: true })
  await expect(handleButton).toBeVisible()

  // ---- Esc 取消：msgbox 可访问名 / 描述 / 初始焦点 / Tab 圈闭 / 回焦 ----
  await handleButton.click()
  const msgbox = page.getByRole('dialog', { name: '确认处理', exact: true })
  await expect(msgbox).toBeVisible()
  await expect(msgbox).toHaveAttribute('aria-modal', 'true')
  const describedBy = await msgbox.getAttribute('aria-describedby')
  expect(describedBy).toBeTruthy()
  await expect(page.locator(`#${describedBy}`)).toHaveText('确定将这条违规记录标记为已处理？')
  await expect(msgbox.getByRole('button', { name: '确定', exact: true })).toBeFocused()
  await expectBackgroundIsolated(page)
  await expectTabStaysInside(page, msgbox, 8)

  await page.keyboard.press('Escape')
  await expect(msgbox).toBeHidden()
  await expect(handleButton).toBeFocused()
  await expectBackgroundRestored(page)
  // Esc 是取消：状态不变、没有成功提示
  await expect(recordRow).toContainText('待处理')
  await expect(page.getByText('已标记为已处理', { exact: true })).toHaveCount(0)

  // ---- 确认：请求成功、toast、行状态变为已处理 ----
  await handleButton.click()
  const msgbox2 = page.getByRole('dialog', { name: '确认处理', exact: true })
  await expect(msgbox2).toBeVisible()
  const confirmResp = page.waitForResponse(
    (res) => res.url().includes('/admin/violation/record/handle') && res.request().method() === 'POST',
  )
  await msgbox2.getByRole('button', { name: '确定', exact: true }).click()
  const resp = await confirmResp
  expect(resp.ok()).toBe(true)
  await expect(msgbox2).toBeHidden()
  await expect(page.getByText('已标记为已处理', { exact: true })).toBeVisible()
  await expect(page.locator('.el-table__row').filter({ hasText: '加微信送猫粮' }).first()).toContainText('已处理')
  await expect(page.locator('.el-table__row').filter({ hasText: '加微信送猫粮' }).first()).not.toContainText('待处理')
  await expectBackgroundRestored(page)
})

test('管理端 a11y：通知发布/编辑 el-dialog — 双字段校验、可访问名、Tab 圈闭、创建与删除确认', async ({ page }) => {
  test.setTimeout(150_000)
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/notification`, { waitUntil: 'domcontentloaded' })

  const publishButton = page.getByRole('button', { name: '发布新通知' })
  await expect(publishButton).toBeVisible({ timeout: 20_000 })
  const existingCard = page.locator('div.glass-card.p-6').filter({ hasText: '欢迎使用 PetLumina 管理后台' }).first()
  await expect(existingCard).toBeVisible()

  // ---- 新建：两个必填字段都有可访问名与 role=alert ----
  await publishButton.click()
  const dialog = page.getByRole('dialog', { name: '发布新通知', exact: true })
  await expect(dialog).toBeVisible()
  await expect(dialog).toHaveAttribute('aria-modal', 'true')
  await expectFocusInside(dialog, '打开发布新通知后焦点应进入对话框')
  await expectBackgroundIsolated(page)

  const titleInput = dialog.locator('#notification-title')
  const contentInput = dialog.locator('#notification-content')
  await expect(titleInput).toHaveAccessibleName(/通知标题/)
  await expect(contentInput).toHaveAccessibleName(/通知内容/)
  await expect(dialog.getByRole('combobox', { name: '通知类型', exact: true })).toBeVisible()

  await dialog.getByRole('button', { name: '确认发布', exact: true }).click()
  await expect(dialog.getByRole('alert')).toHaveCount(2)
  await expect(dialog.getByRole('alert').filter({ hasText: '请输入通知标题' })).toHaveAttribute('id', 'notification-title-error')
  await expect(dialog.getByRole('alert').filter({ hasText: '请输入通知内容' })).toHaveAttribute('id', 'notification-content-error')
  await expect(titleInput).toHaveAttribute('aria-invalid', 'true')
  await expect(contentInput).toHaveAttribute('aria-invalid', 'true')
  await expect(titleInput).toHaveAttribute('aria-describedby', 'notification-title-error')
  await expect(contentInput).toHaveAttribute('aria-describedby', 'notification-content-error')
  await expect(titleInput).toBeFocused()

  await expectTabStaysInside(page, dialog, 18)

  // 只填标题再提交：焦点应回到仍缺失的内容字段
  await titleInput.fill('a11y 标题')
  await dialog.getByRole('button', { name: '确认发布', exact: true }).click()
  await expect(dialog.getByRole('alert')).toHaveCount(1)
  await expect(contentInput).toBeFocused()
  await expect(contentInput).toHaveAttribute('aria-invalid', 'true')

  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(publishButton).toBeFocused()
  await expectBackgroundRestored(page)

  // ---- 编辑：回填标题，Esc 回焦到该卡片的编辑按钮 ----
  const editButton = existingCard.getByRole('button', { name: '编辑', exact: true })
  await editButton.click()
  const editDialog = page.getByRole('dialog', { name: '编辑通知', exact: true })
  await expect(editDialog).toBeVisible()
  await expect(editDialog.locator('#notification-title')).toHaveValue('欢迎使用 PetLumina 管理后台')
  await expectFocusInside(editDialog, '打开编辑通知后焦点应进入对话框')
  await expectTabStaysInside(page, editDialog, 14)
  await page.keyboard.press('Escape')
  await expect(editDialog).toBeHidden()
  await expect(editButton).toBeFocused()
  await expectBackgroundRestored(page)

  // ---- 新建成功 + 删除确认（自建数据，避免污染 seed） ----
  const uniqueTitle = `a11y 新建通知 ${Date.now()}`
  await publishButton.click()
  const createDialog = page.getByRole('dialog', { name: '发布新通知', exact: true })
  await expect(createDialog).toBeVisible()
  await createDialog.locator('#notification-title').fill(uniqueTitle)
  await createDialog.locator('#notification-content').fill('这是一条由 admin-a11y-dialog 规格创建的测试通知，用于验证弹窗无障碍与确认框。')
  await expect(createDialog.getByRole('alert')).toHaveCount(0)
  await createDialog.getByRole('button', { name: '确认发布', exact: true }).click()
  await expect(createDialog).toBeHidden()
  await expect(page.getByText('通知已发布', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: uniqueTitle, level: 3 })).toBeVisible()

  const newCard = page.locator('div.glass-card.p-6').filter({ hasText: uniqueTitle }).first()
  const deleteButton = newCard.getByRole('button', { name: '删除', exact: true })
  await deleteButton.click()
  const deleteBox = page.getByRole('dialog', { name: '确认删除', exact: true })
  await expect(deleteBox).toBeVisible()
  // MessageBox 默认把焦点放在确认按钮，不一定是「取消」；这里只要求焦点在框内。
  await expectFocusInside(deleteBox, '打开删除确认框后焦点应进入 MessageBox')
  await deleteBox.getByRole('button', { name: '取消', exact: true }).click()
  await expect(deleteBox).toBeHidden()
  await expect(deleteButton).toBeFocused()
  await expect(page.getByRole('heading', { name: uniqueTitle, level: 3 })).toBeVisible()

  await deleteButton.click()
  const deleteBox2 = page.getByRole('dialog', { name: '确认删除', exact: true })
  await expect(deleteBox2).toBeVisible()
  await deleteBox2.getByRole('button', { name: '确定', exact: true }).click()
  await expect(deleteBox2).toBeHidden()
  await expect(page.getByText('删除成功', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: uniqueTitle, level: 3 })).toHaveCount(0)
})

test('管理端 a11y：用户详情 el-drawer — 可访问名、初始焦点、Tab 圈闭、Esc 回焦', async ({ page }) => {
  test.setTimeout(150_000)
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/user`, { waitUntil: 'domcontentloaded' })

  const row = page.locator('.el-table__row').filter({ hasText: 'Lumina 主人' }).first()
  await expect(row).toBeVisible({ timeout: 20_000 })
  const detailButton = row.getByRole('button', { name: '详情', exact: true })
  await detailButton.click()

  const drawer = page.getByRole('dialog', { name: '用户详情', exact: true })
  await expect(drawer).toBeVisible()
  await expect(drawer).toHaveAttribute('aria-modal', 'true')
  await expect(drawer).toContainText('Lumina 主人')
  await expect(drawer).toContainText('宠物列表')
  await expect(drawer).toContainText('最近帖子')
  await expectFocusInside(drawer, '打开用户详情抽屉后焦点应进入抽屉')
  await expectBackgroundIsolated(page)

  await expectTabStaysInside(page, drawer, 14)

  await page.keyboard.press('Escape')
  await expect(drawer).toBeHidden()
  await expect(detailButton).toBeFocused()
  await expectBackgroundRestored(page)
})

test('管理端 a11y：健康详情 el-drawer — ECharts 折线图有 role=img 与实际数值摘要、Tab 圈闭、Esc 回焦', async ({ page }) => {
  test.setTimeout(150_000)
  await blockExternal(page)
  await loginAdmin(page)
  await page.goto(`${ADMIN_URL}/#/health`, { waitUntil: 'domcontentloaded' })

  const row = page.locator('.el-table__row').filter({ hasText: '2026-09-05' }).first()
  await expect(row).toBeVisible({ timeout: 20_000 })
  const detailButton = row.getByRole('button', { name: '详情', exact: true })

  const detailResponse = page.waitForResponse(
    (res) => res.url().includes('/admin/health/record/detail') && res.request().method() === 'GET',
  )
  await detailButton.click()
  const response = await detailResponse
  expect(response.ok()).toBe(true)

  const drawer = page.getByRole('dialog', { name: '健康数据详情', exact: true })
  await expect(drawer).toBeVisible()
  await expect(drawer).toHaveAttribute('aria-modal', 'true')
  await expect(drawer).toContainText('基本信息')
  await expect(drawer).toContainText('趋势图')

  // 图表是 canvas，读屏只能靠 role=img + aria-label；文本按时间正序包含每条记录和首尾趋势。
  const chartImage = drawer.getByRole('img', { name: /健康趋势图/ })
  await expect(chartImage).toBeVisible()
  const label = (await chartImage.getAttribute('aria-label')) ?? ''
  expect(label).toContain('2026-09-01 至 2026-09-05，共 5 次记录，按时间先后')
  expect(label).toContain('2026-09-01 心率 88 bpm、步数 4200')
  expect(label).toContain('2026-09-03 心率 90 bpm、步数 5100')
  expect(label).toContain('2026-09-05 心率 89 bpm、步数 4800')
  expect(label).toContain('心率 88 → 89 bpm（上升 1）')
  expect(label).toContain('步数 4200 → 4800（上升 600）')
  // 同一份摘要还要在图下方可见，方便视力用户/低视力用户对照。
  await expect(drawer.getByText(/健康趋势图（2026-09-01 至 2026-09-05，共 5 次记录/)).toBeVisible()

  await expectFocusInside(drawer, '打开健康详情抽屉后焦点应进入抽屉')
  await expectBackgroundIsolated(page)

  await expectTabStaysInside(page, drawer, 16)

  await page.keyboard.press('Escape')
  await expect(drawer).toBeHidden()
  await expect(detailButton).toBeFocused()
  await expectBackgroundRestored(page)
})
