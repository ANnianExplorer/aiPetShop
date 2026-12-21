/**
 * 管理端弹窗 / 抽屉的无障碍补充（S1.65）。
 *
 * Element Plus 的 ElFocusTrap 已经负责 Tab 圈闭、Esc 关闭和关闭后回焦，
 * 这里不重复实现 focus trap，只补两件它没有做的事：
 *
 * 1. 背景隔离：Element Plus 只用遮罩挡住鼠标，屏幕阅读器的虚拟光标仍能读到背景，
 *    DOM 上也没有 inert / aria-hidden。弹窗和抽屉都 teleport 到 body（不在 #app 内），
 *    所以打开时把 #app 设为 inert + aria-hidden="true"，关闭或组件卸载时恢复原值。
 *    模块级计数支持多个弹窗同时打开。
 * 2. 关闭后回焦兜底：Element Plus 的 FocusTrap 在开始圈闭时记录的
 *    lastFocusBeforeTrapped 已经是 body（因为 #app 刚被设为 inert，焦点被浏览器
 *    移出了应用根），所以它 stopTrap 时的 tryFocus(body) 并不会把焦点还给触发元素；
 *    关闭后焦点会残留在已隐藏的弹窗 / 抽屉里（teleport 到 body）或掉到 body。
 *    这里在解除 inert 后的下一个宏任务检查一次：只要焦点不在可见的 #app 内，
 *    就把焦点还给打开前的元素。
 *
 * ElMessageBox.confirm 不在 visible ref 生命周期内，另用 lockModalBackgroundFor()
 * 包一层做同样的背景隔离与回焦；ElMessage 轻提示不处理（见报告「已知限制」）。
 */
import { onBeforeUnmount, watch, type Ref } from 'vue'

interface BackgroundLock {
  element: HTMLElement
  hadInert: boolean
  ariaHidden: string | null
}

let lockCount = 0
let backgroundLock: BackgroundLock | null = null

function lockBackground(): void {
  lockCount += 1
  if (lockCount > 1 || backgroundLock) return
  const app = document.getElementById('app')
  if (!app) {
    lockCount -= 1
    return
  }
  backgroundLock = {
    element: app,
    hadInert: app.hasAttribute('inert'),
    ariaHidden: app.getAttribute('aria-hidden'),
  }
  // 先 inert（会同步把焦点移出被隔离区域），再 aria-hidden，避免 Chrome 的
  // 「aria-hidden 元素内仍有焦点」警告。
  app.setAttribute('inert', '')
  app.setAttribute('aria-hidden', 'true')
}

function unlockBackground(): void {
  if (lockCount === 0) return
  lockCount -= 1
  if (lockCount > 0 || !backgroundLock) return
  const { element, hadInert, ariaHidden } = backgroundLock
  backgroundLock = null
  if (!hadInert) element.removeAttribute('inert')
  if (ariaHidden === null) element.removeAttribute('aria-hidden')
  else element.setAttribute('aria-hidden', ariaHidden)
}

/**
 * 焦点是否已经落在应用根内一个可见的元素上（说明页面自己接管了焦点，不需要兜底）。
 * 弹窗 / 抽屉 / MessageBox 都 teleport 到 body，关闭后残留的焦点在 #app 之外
 * （或落在已隐藏节点上），都视为「焦点丢了」。
 */
function hasUsableFocus(): boolean {
  const current = document.activeElement
  if (!(current instanceof HTMLElement)) return false
  const app = document.getElementById('app')
  if (!app || !app.contains(current)) return false
  return current.getClientRects().length > 0
}

/**
 * 监听弹窗 / 抽屉的 visible 状态：打开时隔离背景，关闭后兜底回焦到打开前的元素。
 * 用法：`const showDialog = ref(false); useModalA11y(showDialog)`。
 */
export function useModalA11y(visible: Ref<boolean>): void {
  let locked = false
  let opener: HTMLElement | null = null
  let restoreTimer: number | null = null

  const clearRestoreTimer = (): void => {
    if (restoreTimer !== null) {
      window.clearTimeout(restoreTimer)
      restoreTimer = null
    }
  }

  watch(
    visible,
    (open) => {
      if (open) {
        clearRestoreTimer()
        const active = document.activeElement
        opener = active instanceof HTMLElement && active !== document.body ? active : null
        if (!locked) {
          lockBackground()
          locked = true
        }
        return
      }
      if (!locked) return
      locked = false
      const target = opener
      unlockBackground()
      if (!target || !target.isConnected) return
      // 等 Element Plus 自己的回焦（同步 / 微任务）跑完；只有焦点确实丢了才兜底。
      restoreTimer = window.setTimeout(() => {
        restoreTimer = null
        if (document.activeElement === target) return
        if (!hasUsableFocus()) target.focus({ preventScroll: true })
      }, 0)
    },
    { immediate: true },
  )

  onBeforeUnmount(() => {
    clearRestoreTimer()
    if (locked) {
      locked = false
      unlockBackground()
    }
  })
}

export interface ModalBackgroundHandle {
  /** 解除背景隔离，并在焦点丢失时还给触发元素。 */
  release: () => void
}

/**
 * 命令式弹窗（ElMessageBox.confirm）同样需要背景隔离：
 * 在调用 confirm 之前包一层，Promise 结束后恢复背景并兜底回焦。
 * 非异常路径和取消 / Esc（reject）都会走 finally。
 */
export function lockModalBackgroundFor(): ModalBackgroundHandle {
  const active = document.activeElement
  const opener = active instanceof HTMLElement && active !== document.body ? active : null
  lockBackground()
  let released = false
  return {
    release: () => {
      if (released) return
      released = true
      unlockBackground()
      if (!opener || !opener.isConnected) return
      window.setTimeout(() => {
        const current = document.activeElement
        if (current === opener) return
        if (!hasUsableFocus()) opener.focus({ preventScroll: true })
      }, 0)
    },
  }
}

/**
 * el-select 的键盘处理在冒泡阶段对 Esc 调用了 preventDefault + stopPropagation
 * （element-plus 的 useSelect 始终如此），弹窗自己的 close-on-press-escape 收不到
 * 这次按键。在弹窗内容容器上以捕获阶段调用本函数补一刀：
 * - 下拉已展开（aria-expanded="true"）：放行，让 el-select 自己收起下拉（第一次 Esc 只收下拉）；
 * - 否则调用 close()，等价于按 Esc 关闭弹窗。
 * 用法：`<div @keydown.esc.capture="onFormEscape">`。
 */
export function closeDialogOnSelectEscape(event: KeyboardEvent, close: () => void): void {
  if (event.key !== 'Escape') return
  const target = event.target
  if (!(target instanceof Element)) return
  const select = target.closest('.el-select')
  if (!select) return
  const combobox = select.querySelector('[aria-expanded]')
  if (combobox?.getAttribute('aria-expanded') === 'true') return
  close()
}
