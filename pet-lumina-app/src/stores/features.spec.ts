import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { AgentFeatures } from '@/types/agent'
import { fetchFeatures } from '@/api/agent'
import {
  FEATURE_MEMORY_ENTRY,
  buildFeatureContext,
  sanitizeFeatureRegion,
  useFeatureFlagsStore,
} from './features'

vi.mock('@/api/agent', () => ({ fetchFeatures: vi.fn() }))

beforeEach(() => {
  setActivePinia(createPinia())
  vi.mocked(fetchFeatures).mockReset()
})

describe('功能开关上下文', () => {
  it('channel 固定 app；语言小写规整；粗指针映射 mobile', () => {
    expect(buildFeatureContext('zh-CN', true)).toEqual({
      channel: 'app',
      region: 'zh-cn',
      device: 'mobile',
    })
    expect(buildFeatureContext('EN_us', false)).toEqual({
      channel: 'app',
      region: 'en-us',
      device: 'desktop',
    })
  })

  it('region 只保留后端允许字符集、最长 32、非法开头回退空串', () => {
    expect(sanitizeFeatureRegion('  ZH_CN ')).toBe('zh-cn')
    expect(sanitizeFeatureRegion('zh-CN@!!')).toBe('zh-cn')
    expect(sanitizeFeatureRegion('a'.repeat(40))).toHaveLength(32)
    expect(sanitizeFeatureRegion('@@@')).toBe('')
    expect(sanitizeFeatureRegion('-cn')).toBe('')
  })
})

describe('useFeatureFlagsStore', () => {
  it('加载成功：只对值为 true 的 key 返回启用，且只加载一次', async () => {
    vi.mocked(fetchFeatures).mockResolvedValue({
      flags: { [FEATURE_MEMORY_ENTRY]: true, 'other.flag': false },
      source: 'file',
    })
    const store = useFeatureFlagsStore()

    await store.load()

    expect(fetchFeatures).toHaveBeenCalledTimes(1)
    expect(vi.mocked(fetchFeatures).mock.calls[0][0]).toMatchObject({ channel: 'app' })
    expect(store.loaded).toBe(true)
    expect(store.loading).toBe(false)
    expect(store.source).toBe('file')
    expect(store.isEnabled(FEATURE_MEMORY_ENTRY)).toBe(true)
    expect(store.isEnabled('other.flag')).toBe(false)
    expect(store.isEnabled('missing.flag')).toBe(false)

    await store.load()
    expect(fetchFeatures).toHaveBeenCalledTimes(1)
  })

  it('加载失败：失败关闭为空集合、source=unavailable，不抛错且不重复请求', async () => {
    vi.mocked(fetchFeatures).mockRejectedValue(new Error('network down'))
    const store = useFeatureFlagsStore()

    await expect(store.load()).resolves.toBeUndefined()

    expect(store.loaded).toBe(true)
    expect(store.loading).toBe(false)
    expect(store.source).toBe('unavailable')
    expect(store.flags).toEqual({})
    expect(store.isEnabled(FEATURE_MEMORY_ENTRY)).toBe(false)

    await store.load()
    expect(fetchFeatures).toHaveBeenCalledTimes(1)
  })

  it('并发 load 只发一次请求', async () => {
    let resolveFetch!: (value: AgentFeatures) => void
    vi.mocked(fetchFeatures).mockImplementation(
      () => new Promise<AgentFeatures>(resolve => { resolveFetch = resolve }),
    )
    const store = useFeatureFlagsStore()

    const first = store.load()
    const second = store.load()
    expect(fetchFeatures).toHaveBeenCalledTimes(1)

    resolveFetch({ flags: { [FEATURE_MEMORY_ENTRY]: true }, source: 'db' })
    await Promise.all([first, second])

    expect(store.isEnabled(FEATURE_MEMORY_ENTRY)).toBe(true)
    expect(store.source).toBe('db')
    expect(store.loading).toBe(false)
  })

  it('reset 清空并让在途响应失效，下一次 load 重新拉取', async () => {
    let resolveFetch!: (value: AgentFeatures) => void
    vi.mocked(fetchFeatures).mockImplementationOnce(
      () => new Promise<AgentFeatures>(resolve => { resolveFetch = resolve }),
    )
    const store = useFeatureFlagsStore()

    const inFlight = store.load()
    store.reset()
    resolveFetch({ flags: { [FEATURE_MEMORY_ENTRY]: true }, source: 'file' })
    await inFlight

    expect(store.loaded).toBe(false)
    expect(store.loading).toBe(false)
    expect(store.source).toBe('unknown')
    expect(store.isEnabled(FEATURE_MEMORY_ENTRY)).toBe(false)

    vi.mocked(fetchFeatures).mockResolvedValueOnce({ flags: {}, source: 'file' })
    await store.load()
    expect(fetchFeatures).toHaveBeenCalledTimes(2)
    expect(store.loaded).toBe(true)
    expect(store.isEnabled(FEATURE_MEMORY_ENTRY)).toBe(false)
  })
})
