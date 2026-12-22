import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import {
  AgentRequestError,
  deleteMemoryFact,
  exportMemory,
  fetchAllMemoryFacts,
  fetchMemoryFacts,
} from '@/api/agent'
import { useToast } from '@/composables/useToast'
import { downloadTextFile } from '@/utils/download'
import { useUserStore } from '@/stores/user'
import type { AgentMemoryFact, AgentScopedMemoryFact } from '@/types/agent'
import type { Pet } from '@/types'
import MyMemory from './MyMemory.vue'

vi.mock('@/api/agent', async importOriginal => {
  const actual = await importOriginal<typeof import('@/api/agent')>()
  return {
    ...actual,
    // 新聚合接口；旧的两个按范围接口一并 mock 成 spy，断言页面不再调用它们。
    fetchAllMemoryFacts: vi.fn(),
    fetchMemoryFacts: vi.fn(),
    deleteMemoryFact: vi.fn(),
    exportMemory: vi.fn(),
  }
})

vi.mock('@/utils/download', () => ({ downloadTextFile: vi.fn() }))

const back = vi.fn()
vi.mock('vue-router', () => ({
  useRouter: () => ({ back }),
}))

function pet(id: string, name: string): Pet {
  return {
    id,
    userId: 'u1',
    name,
    avatar: '',
    type: 'cat',
    breed: '狸花',
    age: '2',
    healthScore: 90,
    todaySteps: 0,
    feedingCount: 0,
    feedingTotal: 3,
  }
}

function scopedFact(
  petId: string | null,
  overrides: Partial<AgentMemoryFact> = {},
): AgentScopedMemoryFact {
  return {
    id: '1',
    key: 'pet.name',
    label: '宠物名字',
    value: '豆豆',
    confidence: 0.9,
    update_time: '2026-11-17T08:00:00',
    ...overrides,
    pet_id: petId,
  }
}

/**
 * 聚合接口一次返回的全部范围事实（故意乱序）。
 * 另带：一条未知 pet_id（应忽略）、两条同范围同 key 的重复项（置信度低的应被去重）。
 */
const aggregatedFacts: AgentScopedMemoryFact[] = [
  scopedFact(null, {
    id: 'g1',
    key: 'user.city',
    label: '城市',
    value: '杭州',
    confidence: 0.72,
    update_time: '2026-11-16T08:00:00',
  }),
  scopedFact('5002', {
    id: 'p2',
    key: 'pet.name',
    label: '宠物名字',
    value: '花花',
    confidence: 0.9,
    update_time: '2026-11-17T08:30:00',
  }),
  scopedFact(null, {
    id: 'g-dup',
    key: 'user.city',
    label: '城市',
    value: '上海',
    confidence: 0.5,
    update_time: '2026-11-16T09:00:00',
  }),
  scopedFact('5001', {
    id: 'p1',
    key: 'pet.allergy',
    label: '过敏',
    value: '牛奶',
    confidence: 0.95,
    update_time: '2026-11-17T09:00:00',
  }),
  scopedFact('9999', {
    id: 'x1',
    key: 'pet.name',
    label: '宠物名字',
    value: '别人家',
    confidence: 0.99,
    update_time: '2026-11-18T09:00:00',
  }),
  scopedFact('5001', {
    id: 'p1-dup',
    key: 'pet.allergy',
    label: '过敏',
    value: '鸡蛋',
    confidence: 0.4,
    update_time: '2026-11-15T09:00:00',
  }),
]

function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useUserStore()
  store.pets = [pet('5001', '豆豆'), pet('5002', '花花')]
  const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })
  return mount(MyMemory, {
    global: { plugins: [pinia, i18n], stubs: { teleport: true } },
  })
}

function buttonByText(wrapper: ReturnType<typeof mountView>, text: string) {
  return wrapper.findAll('button').find(button => button.text() === text)
}

/** 范围筛选 chip 的文本形如「豆豆 1」；按标签前缀找，忽略模板换行空白。 */
function chip(wrapper: ReturnType<typeof mountView>, label: string) {
  return wrapper
    .findAll('button')
    .find(button => button.text().replace(/\s+/g, ' ').startsWith(`${label} `))
}

beforeEach(() => {
  vi.clearAllMocks()
  // useToast 的 toasts 是模块级共享状态，测试间清空，避免上一个用例的 toast 串入断言
  useToast().toasts.value.splice(0)
  vi.mocked(fetchAllMemoryFacts).mockResolvedValue(aggregatedFacts)
  vi.mocked(deleteMemoryFact).mockResolvedValue(undefined)
})

describe('MyMemory', () => {
  it('一次聚合请求加载全部范围：单请求 limit=50，按范围归组并全局排序，未知宠物与重复项被忽略', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(vi.mocked(fetchAllMemoryFacts)).toHaveBeenCalledTimes(1)
    expect(vi.mocked(fetchAllMemoryFacts)).toHaveBeenCalledWith(50)
    expect(vi.mocked(fetchMemoryFacts)).not.toHaveBeenCalled()
    expect(vi.mocked(exportMemory)).not.toHaveBeenCalled()

    expect(wrapper.text()).toContain('3 条记忆')
    expect(wrapper.text()).not.toContain('分组没加载出来')

    const articles = wrapper.findAll('article')
    expect(articles).toHaveLength(3)
    expect(articles[0].text()).toContain('牛奶')
    expect(articles[0].text()).toContain('豆豆')
    expect(articles[0].text()).toContain('置信度 95%')
    expect(articles[1].text()).toContain('花花')
    expect(articles[2].text()).toContain('杭州')

    // 未知 pet_id 不显示；同范围同 key 的重复项只留置信度更高的那条
    expect(wrapper.text()).not.toContain('别人家')
    expect(wrapper.text()).not.toContain('鸡蛋')
    expect(wrapper.text()).not.toContain('上海')

    // 分组计数：全部 3 / 通用 1 / 豆豆 1 / 花花 1
    expect(chip(wrapper, '全部')?.text()).toMatch(/全部\s*3/)
    expect(chip(wrapper, '通用')?.text()).toMatch(/通用\s*1/)
    expect(chip(wrapper, '豆豆')?.text()).toMatch(/豆豆\s*1/)
    expect(chip(wrapper, '花花')?.text()).toMatch(/花花\s*1/)
  })

  it('切到某只宠物或通用的分组后只显示该分组，计数仍是全量', async () => {
    const wrapper = mountView()
    await flushPromises()

    await chip(wrapper, '豆豆')?.trigger('click')
    expect(wrapper.findAll('article')).toHaveLength(1)
    expect(wrapper.findAll('article')[0].text()).toContain('牛奶')
    expect(chip(wrapper, '全部')?.text()).toMatch(/全部\s*3/)

    await chip(wrapper, '通用')?.trigger('click')
    expect(wrapper.findAll('article')).toHaveLength(1)
    expect(wrapper.findAll('article')[0].text()).toContain('杭州')

    await chip(wrapper, '花花')?.trigger('click')
    expect(wrapper.findAll('article')).toHaveLength(1)
    expect(wrapper.findAll('article')[0].text()).toContain('花花')

    await chip(wrapper, '全部')?.trigger('click')
    expect(wrapper.findAll('article')).toHaveLength(3)
  })

  it('删除要先确认，确认后按 key + pet_id 调接口并从列表移除（不重新拉聚合接口）', async () => {
    const wrapper = mountView()
    await flushPromises()

    await wrapper.findAll('article')[0].find('button').trigger('click')
    expect(wrapper.text()).toContain('删除记忆')

    const confirm = buttonByText(wrapper, '删除')
    expect(confirm).toBeTruthy()
    await confirm?.trigger('click')
    await flushPromises()

    expect(vi.mocked(deleteMemoryFact)).toHaveBeenCalledWith('pet.allergy', '5001')
    expect(wrapper.findAll('article')).toHaveLength(2)
    expect(wrapper.text()).not.toContain('牛奶')
    expect(vi.mocked(fetchAllMemoryFacts)).toHaveBeenCalledTimes(1)
    expect(chip(wrapper, '全部')?.text()).toMatch(/全部\s*2/)
    expect(chip(wrapper, '豆豆')?.text()).toMatch(/豆豆\s*0/)
  })

  it('删除失败时保留该条并提示，不静默吞掉', async () => {
    vi.mocked(deleteMemoryFact).mockRejectedValue(new Error('not_found'))
    const wrapper = mountView()
    await flushPromises()

    await wrapper.findAll('article')[0].find('button').trigger('click')
    await buttonByText(wrapper, '删除')?.trigger('click')
    await flushPromises()

    expect(vi.mocked(deleteMemoryFact)).toHaveBeenCalledTimes(1)
    expect(wrapper.findAll('article')).toHaveLength(3)
    expect(wrapper.text()).toContain('牛奶')
    const messages = useToast().toasts.value.map(toast => toast.message)
    expect(messages.some(message => message.includes('删除失败'))).toBe(true)
  })

  it('删除失败时按错误码本地化，不把服务端中文 message 拼进 toast', async () => {
    vi.mocked(deleteMemoryFact).mockRejectedValue(
      new AgentRequestError('没有这条记忆：pet.allergy', 'not_found'),
    )
    const wrapper = mountView()
    await flushPromises()

    await wrapper.findAll('article')[0].find('button').trigger('click')
    await buttonByText(wrapper, '删除')?.trigger('click')
    await flushPromises()

    const messages = useToast().toasts.value.map(toast => toast.message)
    expect(messages.some(message => message.includes('请求的内容不存在'))).toBe(true)
    expect(messages.some(message => message.includes('没有这条记忆'))).toBe(false)

    wrapper.unmount()
  })

  it('整页失败显示错误态（按错误码本地化），重试后一次请求恢复', async () => {
    vi.mocked(fetchAllMemoryFacts).mockRejectedValueOnce(
      new AgentRequestError('服务端说：太频繁', 'rate_limited', true, { retry_after_s: 3 }),
    )
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('记忆加载失败')
    expect(wrapper.text()).toContain('请求太频繁，请 3 秒后再试')
    expect(wrapper.text()).not.toContain('服务端说')
    expect(wrapper.findAll('article')).toHaveLength(0)
    expect(vi.mocked(fetchAllMemoryFacts)).toHaveBeenCalledTimes(1)

    vi.mocked(fetchAllMemoryFacts).mockResolvedValue(aggregatedFacts)
    await buttonByText(wrapper, '重试')?.trigger('click')
    await flushPromises()

    expect(vi.mocked(fetchAllMemoryFacts)).toHaveBeenCalledTimes(2)
    expect(vi.mocked(fetchAllMemoryFacts).mock.calls.map(call => call[0])).toEqual([50, 50])
    expect(wrapper.text()).not.toContain('记忆加载失败')
    expect(wrapper.findAll('article')).toHaveLength(3)
  })

  it('聚合接口返回空数组时展示空态，不显示错误', async () => {
    vi.mocked(fetchAllMemoryFacts).mockResolvedValueOnce([])
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('这里还没有记忆')
    expect(wrapper.text()).not.toContain('记忆加载失败')
    expect(wrapper.text()).toContain('0 条记忆')
    expect(wrapper.findAll('article')).toHaveLength(0)
    expect(chip(wrapper, '全部')?.text()).toMatch(/全部\s*0/)
  })

  it('导出用同一聚合接口 limit=200 的单请求，文件含 3 个 scope（通用 + 两宠）', async () => {
    const wrapper = mountView()
    await flushPromises()

    const exportButton = wrapper.findAll('button').find(button => button.text().includes('导出'))
    expect(exportButton).toBeTruthy()
    await exportButton?.trigger('click')
    await flushPromises()

    // 加载 1 次（limit=50）+ 导出 1 次（limit=200）；旧的按范围导出接口不再调用
    expect(vi.mocked(fetchAllMemoryFacts).mock.calls.map(call => call[0])).toEqual([50, 200])
    expect(vi.mocked(exportMemory)).not.toHaveBeenCalled()
    expect(vi.mocked(fetchMemoryFacts)).not.toHaveBeenCalled()
    expect(vi.mocked(downloadTextFile)).toHaveBeenCalledTimes(1)

    const [filename, content] = vi.mocked(downloadTextFile).mock.calls[0]
    expect(filename).toMatch(/^petlumina-memory-\d{8}-\d{4}\.json$/)
    const parsed = JSON.parse(content) as {
      version: number
      exported_at: string
      scopes: { pet_id: string | null; pet_name: string; facts: AgentMemoryFact[] }[]
    }
    expect(parsed.version).toBe(1)
    expect(Number.isNaN(Date.parse(parsed.exported_at))).toBe(false)
    expect(parsed.scopes.map(scope => scope.pet_id)).toEqual([null, '5001', '5002'])
    expect(parsed.scopes.map(scope => scope.pet_name)).toEqual(['通用', '豆豆', '花花'])
    // 每个 scope 的事实与列表同源：去重、按置信度排序、未知宠物丢弃
    expect(parsed.scopes[0].facts.map(item => item.value)).toEqual(['杭州'])
    expect(parsed.scopes[1].facts.map(item => item.value)).toEqual(['牛奶'])
    expect(parsed.scopes[2].facts.map(item => item.value)).toEqual(['花花'])
    expect(parsed.scopes.flatMap(scope => scope.facts)).toHaveLength(3)
    // 导出事实只带原字段，不带聚合接口的 pet_id / 行上的 petName
    expect(Object.keys(parsed.scopes[1].facts[0]).sort()).toEqual([
      'confidence',
      'id',
      'key',
      'label',
      'update_time',
      'value',
    ])
    const messages = useToast().toasts.value.map(toast => toast.message)
    expect(messages.some(message => message.includes('已导出 3 条记忆'))).toBe(true)
  })

  it('导出整次失败时提示且不下载文件，已加载的列表不受影响', async () => {
    const wrapper = mountView()
    await flushPromises()

    vi.mocked(fetchAllMemoryFacts).mockRejectedValueOnce(new Error('boom'))
    const exportButton = wrapper.findAll('button').find(button => button.text().includes('导出'))
    await exportButton?.trigger('click')
    await flushPromises()

    expect(vi.mocked(downloadTextFile)).not.toHaveBeenCalled()
    expect(wrapper.findAll('article')).toHaveLength(3)
    const messages = useToast().toasts.value.map(toast => toast.message)
    expect(messages.some(message => message.includes('导出失败'))).toBe(true)
    expect(messages.some(message => message.includes('已导出'))).toBe(false)
  })
})
