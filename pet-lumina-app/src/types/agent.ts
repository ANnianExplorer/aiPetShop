/**
 * Pet-Agent 前后端契约（与 `backend-agent/app/runtime/runner.py` 的事件结构一一对应）。
 *
 * 注意：所有 id 都是**字符串**。后端 `core/ids.py` 生成 19 位雪花号，
 * 直接当 number 用会丢精度（项目里已有 BigInt 兜底的先例）。
 */

export type AgentRoute = 'L1' | 'L2' | 'L3'

export interface AgentCitation {
  kind: string
  id: string
  label: string
  locator?: string
}

export interface AgentUsage {
  prompt_tokens: number
  completion_tokens: number
}

export interface AgentStep {
  seq: number
  kind: string
  name?: string | null
  status: string
  latency_ms?: number
  error?: string | null
}

export interface RouteEvent {
  session_id: string
  run_id: string
  route: AgentRoute
  intent: string
  reason?: string
}

export interface ToolEvent {
  name: string
  status: string
  latency_ms?: number
}

export interface DeltaEvent {
  text: string
}

export interface DoneEvent {
  run_id: string
  session_id: string
  message_id: string
  route: AgentRoute
  intent: string
  answer: string
  citations: AgentCitation[]
  steps: AgentStep[]
  usage: AgentUsage
  latency_ms: number
  /** 本次 run 实际使用的 system 提示词版本；from_db 降级回放无法确认 run 归属时为 null/缺失 */
  prompt_version?: string | null
  /** 本次 run 是否命中提示词金丝雀；from_db 降级回放无法确认 run 归属时为 null/缺失 */
  prompt_canary?: boolean | null
}

export interface ErrorEvent {
  code: string
  message: string
  retryable: boolean
  /** 限流 / 熔断时带建议重试等待秒数 */
  detail?: {
    retry_after_s?: number
  }
}

/** 会话消息（GET /agent/sessions/{id}/messages） */
export interface AgentMessage {
  id: string
  role: 'user' | 'assistant' | 'system' | 'tool'
  content: string
  run_id?: string | null
  citations: AgentCitation[]
  create_time?: string | null
}

/** 会话摘要（GET /agent/sessions）：不含 user_id，本来就是自己的 */
export interface AgentSessionItem {
  id: string
  pet_id?: string | null
  channel: string
  title: string
  message_count: number
  create_time?: string | null
}

export interface AgentSessionPage {
  total: number
  items: AgentSessionItem[]
}

/** 上传到知识库的文档（status: 0 排队 / 1 解析中 / 2 就绪 / 3 失败 / 4 不支持） */
export interface AgentDocument {
  id: string
  name: string
  mime: string
  size_bytes: number
  status: number
  status_label: string
  chunk_count: number
  error?: string | null
}

/** 长期记忆事实（GET /agent/memory/me；`update_time` 可能为空，表示只有写入时间） */
export interface AgentMemoryFact {
  id: string
  key: string
  label: string
  value: string
  confidence: number
  update_time: string | null
}

/**
 * 聚合接口的一条记忆事实（GET /agent/memory/me/facts）：
 * 在原字段之外带上所属范围，`pet_id` 为 null 表示通用（不带宠物维度）。
 */
export interface AgentScopedMemoryFact extends AgentMemoryFact {
  pet_id: string | null
}

/**
 * 单个范围的记忆导出（GET /agent/memory/me/export）。
 *
 * 注意：`pet_id` 为空表示「不带宠物维度」的事实，**不是**该用户全部事实；
 * 历史接口按范围各拉一次再合并，见 `utils/memoryScope.ts`。
 * 新聚合接口 `GET /agent/memory/me/facts` 一次返回全部范围，App 的「我的记忆」页已改用它。
 */
export interface AgentMemoryExport {
  version: number
  exported_at: string
  pet_id: string | null
  facts: AgentMemoryFact[]
}

/** 功能开关求值上下文（GET /agent/features 的查询参数，均不超过 32 字符） */
export interface AgentFeatureContext {
  channel?: string
  region?: string
  device?: string
}

/** 当前用户的功能开关求值结果；未定义的 key 不会出现，客户端按关闭处理 */
export interface AgentFeatures {
  flags: Record<string, boolean>
  source: string
}

/** 聊天面板里的一条气泡（比后端 Message 多了流式状态） */
export interface ChatBubble {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: AgentCitation[]
  /** 正在流式生成 */
  streaming?: boolean
  /** 本条消息走过的工具（用于展示"正在查健康数据"） */
  tools: ToolEvent[]
  error?: string
}
