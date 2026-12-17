import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import { FEATURE_MEMORY_ENTRY, useFeatureFlagsStore } from '@/stores/features'
import SettingsMenu from './SettingsMenu.vue'

const push = vi.fn()

vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
}))

function mountMenu() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })
  const wrapper = mount(SettingsMenu, { global: { plugins: [pinia, i18n] } })
  return { wrapper, store: useFeatureFlagsStore() }
}

beforeEach(() => {
  push.mockClear()
})

describe('SettingsMenu 功能开关入口', () => {
  it('开关缺失或 false 时隐藏「我的记忆」，其余入口不受影响', async () => {
    const { wrapper, store } = mountMenu()

    expect(wrapper.findAll('button')).toHaveLength(5)
    expect(wrapper.text()).not.toContain('我的记忆')

    store.flags = { [FEATURE_MEMORY_ENTRY]: false }
    await nextTick()
    expect(wrapper.findAll('button')).toHaveLength(5)
    expect(wrapper.text()).not.toContain('我的记忆')
    wrapper.unmount()
  })

  it('开关为 true 时显示「我的记忆」并跳转 myMemory', async () => {
    const { wrapper, store } = mountMenu()
    store.flags = { [FEATURE_MEMORY_ENTRY]: true }
    await nextTick()

    const buttons = wrapper.findAll('button')
    expect(buttons).toHaveLength(6)
    const memory = buttons.find(button => button.text().includes('我的记忆'))
    expect(memory).toBeDefined()
    await memory!.trigger('click')
    expect(push).toHaveBeenCalledWith({ name: 'myMemory' })
    wrapper.unmount()
  })
})
