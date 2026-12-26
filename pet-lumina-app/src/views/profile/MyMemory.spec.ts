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
import type { AgentMemoryExport, AgentMemoryFact, AgentScopedMemoryFact } from '@/types/agent'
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

/**
 * 导出接口（GET /agent/memory/me/export）按范围返回的服务端全量事实。
 * 故意让 5001 导出有 2 条不同 key（allergy + pet.name；列表侧 mock 只有 allergy 1 条），
 * 且总数 4 与列表 3 条不同，用来说明导出文件直接采用各范围 /export 的事实、
 * toast 计数来自导出文件本身。
 */
const exportFacts: Record<string, AgentMemoryFact[]> = {
  general: [
    {
      id: 'g1',
      key: 'user.city',
      label: '城市',
      value: '杭州',
      confidence: 0.72,
      update_time: '2026-11-16T08:00:00',
    },
  ],
  '5001': [
    {
      id: 'p1',
      key: 'pet.allergy',
      label: '过敏',
      value: '牛奶',
      confidence: 0.95,
      update_time: '2026-11-17T09:00:00',
    },
    {
      id: 'p1-name',
      key: 'pet.name',
      label: '宠物名字',
      value: '豆豆',
      confidence: 0.9,
      update_time: '2026-11-17T08:00:00',
    },
  ],
  '5002': [
    {
      id: 'p2',
      key: 'pet.name',
      label: '宠物名字',
      value: '花花',
      confidence: 0.9,
      update_time: '2026-11-17T08:30:00',
    },
  ],
}

function exportPayload(petId: string | null, facts: AgentMemoryFact[]): AgentMemoryExport {
  return { version: 2, exported_at: '2026-11-17T08:00:00', pet_id: petId, facts }
}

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
  // 导出按 scopes 逐范围调 /export：默认每个范围返回该范围的服务端全量事实。
  vi.mocked(exportMemory).mockImplementation(async (petId: string | null = null) =>
    exportPayload(petId, exportFacts[petId ?? 'general'] ?? []),
  )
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

  it('导出按 scopes 逐范围调 exportMemory（通用 → 宠物），文件沿用 v1 形状，事实来自各范围 /export', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(vi.mocked(exportMemory)).not.toHaveBeenCalled()
    const exportButton = wrapper.findAll('button').find(button => button.text().includes('导出'))
    expect(exportButton).toBeTruthy()
    await exportButton?.trigger('click')
    await flushPromises()

    // 导出逐范围调 /export，顺序 = scopes（通用 null 在前，然后 5001、5002）；
    // 加载仍只有那一次聚合 facts?limit=50，不再有 limit=200，旧单范围接口不调用。
    expect(vi.mocked(exportMemory).mock.calls).toEqual([[null], ['5001'], ['5002']])
    expect(vi.mocked(fetchAllMemoryFacts).mock.calls.map(call => call[0])).toEqual([50])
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
    // 各 scope 的 facts 原样来自对应范围的 /export 响应（不再经列表式去重/截断）
    expect(parsed.scopes.map(scope => scope.facts.map(item => item.value))).toEqual([
      ['杭州'],
      ['牛奶', '豆豆'],
      ['花花'],
    ])
    expect(parsed.scopes.flatMap(scope => scope.facts)).toHaveLength(4)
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
    expect(messages.some(message => message.includes('已导出 4 条记忆'))).toBe(true)
  })

  it('单个 scope 的 /export 返回 205 条事实时全部写进文件，不被 200 截断', async () => {
    const bulkFacts: AgentMemoryFact[] = Array.from({ length: 205 }, (_, index) => ({
      id: `bulk-${index}`,
      key: `bulk_${String(index).padStart(3, '0')}`,
      label: '批量事实',
      value: `第 ${index + 1} 条`,
      confidence: 0.9,
      update_time: '2026-11-17T08:00:00',
    }))
    vi.mocked(exportMemory).mockImplementation(async (petId: string | null = null) =>
      exportPayload(petId, petId === '5001' ? bulkFacts : []),
    )
    const wrapper = mountView()
    await flushPromises()

    const exportButton = wrapper.findAll('button').find(button => button.text().includes('导出'))
    await exportButton?.trigger('click')
    await flushPromises()

    expect(vi.mocked(exportMemory).mock.calls).toEqual([[null], ['5001'], ['5002']])
    expect(vi.mocked(downloadTextFile)).toHaveBeenCalledTimes(1)
    const [, content] = vi.mocked(downloadTextFile).mock.calls[0]
    const parsed = JSON.parse(content) as {
      version: number
      scopes: { pet_id: string | null; facts: AgentMemoryFact[] }[]
    }
    expect(parsed.version).toBe(1)
    expect(parsed.scopes.map(scope => scope.pet_id)).toEqual([null, '5001', '5002'])
    expect(parsed.scopes[1].facts).toHaveLength(205)
    expect(parsed.scopes[1].facts.map(item => item.key)).toEqual(bulkFacts.map(item => item.key))
    expect(parsed.scopes[1].facts[204].value).toBe('第 205 条')
    expect(parsed.scopes.flatMap(scope => scope.facts)).toHaveLength(205)
    // 列表仍来自聚合接口的 3 条；导出条数不受它影响
    expect(wrapper.text()).toContain('3 条记忆')
    const messages = useToast().toasts.value.map(toast => toast.message)
    expect(messages.some(message => message.includes('已导出 205 条记忆'))).toBe(true)
  })

  it('任一范围的 exportMemory 失败时提示且不下载文件，已加载的列表不受影响', async () => {
    vi.mocked(exportMemory).mockImplementation(async (petId: string | null = null) => {
      if (petId === '5001') {
        throw new AgentRequestError('服务端说：太频繁', 'rate_limited', true, { retry_after_s: 3 })
      }
      return exportPayload(petId, exportFacts[petId ?? 'general'] ?? [])
    })
    const wrapper = mountView()
    await flushPromises()

    const exportButton = wrapper.findAll('button').find(button => button.text().includes('导出'))
    await exportButton?.trigger('click')
    await flushPromises()

    // Promise.all 仍会为每个范围发起请求；任一失败 → 整次导出失败。
    expect(vi.mocked(exportMemory).mock.calls).toEqual([[null], ['5001'], ['5002']])
    expect(vi.mocked(downloadTextFile)).not.toHaveBeenCalled()
    expect(wrapper.findAll('article')).toHaveLength(3)
    expect(wrapper.text()).toContain('牛奶')
    expect(wrapper.text()).toContain('3 条记忆')
    const messages = useToast().toasts.value.map(toast => toast.message)
    expect(messages.some(message => message.includes('导出失败'))).toBe(true)
    expect(messages.some(message => message.includes('请求太频繁，请 3 秒后再试'))).toBe(true)
    expect(messages.some(message => message.includes('服务端说'))).toBe(false)
    expect(messages.some(message => message.includes('已导出'))).toBe(false)
    // 导出态复位：按钮恢复可点，可再次重试
    const retryButton = wrapper.findAll('button').find(button => button.text().includes('导出'))
    expect(retryButton?.attributes('disabled')).toBeUndefined()
  })
})
