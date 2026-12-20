/**
 * Element Plus 2.14 的 el-pagination 会给页码按钮生成 aria-label，但内置的「每页条数」
 * el-select 没有可访问名（其内部 input.el-select__input 在 AX 树里是未命名 combobox）。
 * el-pagination 没有透传 aria-label 的 prop，所以这里在分页渲染后给该 input 补上中文名。
 * 只补缺失的 aria-label，不覆盖任何已有命名；后续若封装了带名分页组件可删掉本文件。
 */
const PAGINATION_SELECTOR = '.el-pagination'
const PAGE_SIZE_INPUT_SELECTOR = '.el-select__input'
const PAGE_SIZE_LABEL = '每页条数'

function labelPageSizeSelect(pagination: Element): void {
  pagination.querySelectorAll<HTMLInputElement>(PAGE_SIZE_INPUT_SELECTOR).forEach((input) => {
    if (!input.hasAttribute('aria-label')) input.setAttribute('aria-label', PAGE_SIZE_LABEL)
  })
}

export function labelPageSizeSelects(root: ParentNode = document): void {
  root.querySelectorAll(PAGINATION_SELECTOR).forEach(labelPageSizeSelect)
}

/** 监听分页的异步渲染（列表数据回来后才挂载），返回停止函数。 */
export function observePageSizeSelects(): () => void {
  labelPageSizeSelects()
  let scheduled = false
  const schedule = (): void => {
    if (scheduled) return
    scheduled = true
    requestAnimationFrame(() => {
      scheduled = false
      labelPageSizeSelects()
    })
  }
  const observer = new MutationObserver(schedule)
  observer.observe(document.body, { childList: true, subtree: true })
  return () => observer.disconnect()
}
