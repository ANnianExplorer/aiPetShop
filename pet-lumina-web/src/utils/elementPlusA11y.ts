/**
 * Element Plus 2.14 有几类图形在无障碍树里缺少语义：
 * - 组件内部 i.el-icon 里的 <svg>（下拉箭头、分页、抽屉关闭、输入清除、消息提示、alert 等）
 * - el-empty 的默认空状态插画（.el-empty__image 内的 svg / img）
 * - v-loading 指令的加载转圈 <svg class="circular">（.el-loading-spinner 内，没有文字也没有名字）
 * 前两类是纯装饰，会让 AX 树多出「没有名字的 image」节点（读屏会念 "graphic"）；
 * 加载指示则补成 role="status" + aria-label「加载中」并把转圈本身标为装饰，读屏能听到状态而不是空图标。
 * 这里只补缺失的语义，不覆盖业务已有的命名；后续若封装了带名图标组件可删掉本文件。
 */
const DECORATIVE_GRAPHICS_SELECTOR = '.el-icon, .el-empty__image svg, .el-loading-spinner svg'

export function hideDecorativeElementPlusGraphics(root: ParentNode = document): void {
  root.querySelectorAll(DECORATIVE_GRAPHICS_SELECTOR).forEach((graphic) => {
    if (graphic.getAttribute('aria-hidden') !== 'true') graphic.setAttribute('aria-hidden', 'true')
  })
  root.querySelectorAll('.el-empty__image img').forEach((img) => {
    if (!img.hasAttribute('alt')) img.setAttribute('alt', '')
  })
  root.querySelectorAll('.el-loading-spinner').forEach((spinner) => {
    if (!spinner.hasAttribute('role')) spinner.setAttribute('role', 'status')
    if (!spinner.hasAttribute('aria-label')) spinner.setAttribute('aria-label', '加载中')
  })
}

/** 监听异步出现的图标、空态与加载指示（el-message 会直接挂到 body），返回停止函数。 */
export function observeDecorativeElementPlusGraphics(): () => void {
  hideDecorativeElementPlusGraphics()
  let scheduled = false
  const schedule = (): void => {
    if (scheduled) return
    scheduled = true
    requestAnimationFrame(() => {
      scheduled = false
      hideDecorativeElementPlusGraphics()
    })
  }
  const observer = new MutationObserver(schedule)
  observer.observe(document.body, { childList: true, subtree: true })
  return () => observer.disconnect()
}
