import { defineStore } from 'pinia'
import { ref } from 'vue'
import { fetchFeatures } from '@/api/agent'
import type { AgentFeatureContext } from '@/types/agent'

/** App 消费的功能开关 key（管理端同名配置，见 docs/spec/agent-runtime-api.md 6.12） */
export const FEATURE_MEMORY_ENTRY = 'app.memory_entry'

/** 把浏览器语言规整为后端选择器允许的字符集（小写、最长 32、首字符必须是字母或数字） */
export function sanitizeFeatureRegion(value: string): string {
  const normalized = value
    .trim()
    .toLowerCase()
    .replace(/_/g, '-')
    .replace(/[^a-z0-9_.:-]/g, '')
    .slice(0, 32)
  return /^[a-z0-9]/.test(normalized) ? normalized : ''
}

/** 纯函数：由语言与指针类型构造求值上下文，便于测试与口径统一 */
export function buildFeatureContext(language: string, coarsePointer: boolean): AgentFeatureContext {
  return {
    channel: 'app',
    region: sanitizeFeatureRegion(language),
    device: coarsePointer ? 'mobile' : 'desktop',
  }
}

/** 当前运行环境的求值上下文：channel=app，region=浏览器语言小写，device=粗指针 mobile / 细指针 desktop */
export function resolveFeatureContext(): AgentFeatureContext {
  const language = typeof navigator !== 'undefined' ? navigator.language || '' : ''
  const coarsePointer =
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(pointer: coarse)').matches
      : false
  return buildFeatureContext(language, coarsePointer)
}

export const useFeatureFlagsStore = defineStore('features', () => {
  const flags = ref<Record<string, boolean>>({})
  const source = ref('unknown')
  const loaded = ref(false)
  const loading = ref(false)
  let pending: Promise<void> | null = null
  let generation = 0

  function isEnabled(key: string): boolean {
    return flags.value[key] === true
  }

  /**
   * 拉取当前用户的功能开关，只加载一次。
   *
   * 失败关闭：网络/服务错误、响应异常都把 flags 置空并标记 loaded，绝不向调用方抛错，
   * 避免开关服务故障拖垮登录初始化或把功能误放量。
   */
  function load(): Promise<void> {
    if (loaded.value) return Promise.resolve()
    if (pending) return pending
    const current = generation
    loading.value = true
    pending = (async () => {
      try {
        const data = await fetchFeatures(resolveFeatureContext())
        if (current !== generation) return
        flags.value = { ...data.flags }
        source.value = data.source
      } catch {
        if (current !== generation) return
        flags.value = {}
        source.value = 'unavailable'
      } finally {
        if (current === generation) {
          loaded.value = true
          loading.value = false
          pending = null
        }
      }
    })()
    return pending
  }

  /** 登出/切换账号时清空；递增代次让在途响应失效，避免上一个账号的开关回填 */
  function reset(): void {
    generation += 1
    flags.value = {}
    source.value = 'unknown'
    loaded.value = false
    loading.value = false
    pending = null
  }

  return { flags, source, loaded, loading, isEnabled, load, reset }
})
