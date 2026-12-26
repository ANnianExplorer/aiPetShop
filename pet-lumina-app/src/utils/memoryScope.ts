/**
 * 「我的记忆」的纯函数：合并多范围事实、过滤、置信度分档、导出文件拼装。
 *
 * 背景：旧接口 `GET /agent/memory/me` 的 `pet_id` 为空表示「不带宠物维度」的事实，
 * **不是**该用户全部事实，App 只能按范围各拉一次再合并（`mergeMemoryFacts` /
 * `buildMemoryExport` 仍保留以兼容旧调用与旧测试）。B7 聚合接口
 * `GET /agent/memory/me/facts` 一次返回带 `pet_id` 的全部范围事实，这里新增
 * `groupAggregatedFacts` / `buildMemoryRowsFromAggregated` /
 * `buildMemoryExportFromAggregated`，归组后复用同一套去重、排序规则。
 * S1.71 起：列表仍用聚合接口（每范围最多 limit=50 条）；导出改为按 scopes 逐范围调
 * 全量 `GET /agent/memory/me/export`，再用 `buildMemoryExport` 拼文件；
 * `buildMemoryExportFromAggregated` 仅保留兼容旧调用与单测，页面不再调用。
 */

import type { AgentMemoryExport, AgentMemoryFact, AgentScopedMemoryFact } from '@/types/agent'

/** 一个查询范围；`petId=null` 表示通用（无宠物维度） */
export interface MemoryScope {
  petId: string | null
  petName: string
}

export interface MemoryScopeFacts {
  scope: MemoryScope
  facts: AgentMemoryFact[]
}

/** 列表行：事实 + 它所属的范围，删除时要用 petId */
export interface MemoryRow extends AgentMemoryFact {
  petId: string | null
  petName: string
}

export type MemoryConfidence = 'high' | 'medium' | 'low'

/** 范围筛选：'all' 表示全部，null 表示通用，其余是宠物 id */
export type MemoryScopeFilter = string | null

export interface MemoryExportScope {
  pet_id: string | null
  pet_name: string
  facts: AgentMemoryFact[]
}

/** 下载文件形状：服务端单范围导出原样放进 scopes，App 端只做聚合 */
export interface MemoryExportFile {
  version: 1
  exported_at: string
  scopes: MemoryExportScope[]
}

const HIGH_CONFIDENCE = 0.85
const MEDIUM_CONFIDENCE = 0.7

export function confidenceLevel(confidence: number): MemoryConfidence {
  if (confidence >= HIGH_CONFIDENCE) return 'high'
  if (confidence >= MEDIUM_CONFIDENCE) return 'medium'
  return 'low'
}

/** 稳定排序：置信度 DESC → 更新时间 DESC（空值最后）→ key ASC */
function compareRows(a: MemoryRow, b: MemoryRow): number {
  if (a.confidence !== b.confidence) return b.confidence - a.confidence
  const aTime = a.update_time ?? ''
  const bTime = b.update_time ?? ''
  if (aTime !== bTime) return aTime < bTime ? 1 : -1
  if (a.key === b.key) return 0
  return a.key < b.key ? -1 : 1
}

/**
 * 合并多个范围的事实。
 *
 * 去重键是 `(petId, key)`：服务端同一范围理论上不会重复，客户端兜底只留置信度更高的一条；
 * 不同范围同 key（例如都叫 `pet.name`）是两件不同的事，都要保留。
 */
export function mergeMemoryFacts(results: MemoryScopeFacts[]): MemoryRow[] {
  const merged = new Map<string, MemoryRow>()
  for (const { scope, facts } of results) {
    for (const fact of facts) {
      const row: MemoryRow = { ...fact, petId: scope.petId, petName: scope.petName }
      const dedupeKey = `${scope.petId ?? 'general'}\u0000${fact.key}`
      const existing = merged.get(dedupeKey)
      if (!existing || row.confidence > existing.confidence) {
        merged.set(dedupeKey, row)
      }
    }
  }
  return [...merged.values()].sort(compareRows)
}

/** 聚合接口的事实（或列表行）→ 单范围事实（去掉范围字段，行/导出都只保留原字段） */
function toPlainFact(fact: AgentMemoryFact): AgentMemoryFact {
  return {
    id: fact.id,
    key: fact.key,
    label: fact.label,
    value: fact.value,
    confidence: fact.confidence,
    update_time: fact.update_time,
  }
}

/**
 * 把聚合接口的 facts 按当前 scopes 归组（输出顺序与 scopes 一致，通用 → 宠物）。
 *
 * - `pet_id` 为 null 的归通用范围；
 * - `pet_id` 不在当前 scopes 里（例如已删宠物、别的范围）的事实直接忽略，与旧行为一致；
 * - 同范围同 key 的异常重复留给下游 `mergeMemoryFacts` 兜底去重。
 */
export function groupAggregatedFacts(
  facts: AgentScopedMemoryFact[],
  scopes: MemoryScope[],
): MemoryScopeFacts[] {
  const buckets = new Map<string | null, AgentMemoryFact[]>()
  for (const scope of scopes) buckets.set(scope.petId, [])
  for (const fact of facts) {
    const bucket = buckets.get(fact.pet_id)
    if (!bucket) continue
    bucket.push(toPlainFact(fact))
  }
  return scopes.map(scope => ({ scope, facts: buckets.get(scope.petId) ?? [] }))
}

/** 聚合接口 → 列表行：按 scopes 归组后复用 `mergeMemoryFacts` 的置信度去重 + 排序。 */
export function buildMemoryRowsFromAggregated(
  facts: AgentScopedMemoryFact[],
  scopes: MemoryScope[],
): MemoryRow[] {
  return mergeMemoryFacts(groupAggregatedFacts(facts, scopes))
}

export function filterMemoryRows(rows: MemoryRow[], filter: MemoryScopeFilter): MemoryRow[] {
  if (filter === 'all') return rows
  return rows.filter(row => row.petId === filter)
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

/** `petlumina-memory-20261117-2220.json`（本机时区，便于用户对时间） */
export function memoryExportFilename(now: Date): string {
  const date = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}`
  const time = `${pad(now.getHours())}${pad(now.getMinutes())}`
  return `petlumina-memory-${date}-${time}.json`
}

/**
 * 把各范围的服务端导出拼成一个文件。
 *
 * 已知偏差：这不是服务端单一文件的逐字节结果，是客户端按范围聚合；
 * 每个 scope 的 facts 来自 `GET /agent/memory/me/export` 的该范围全量导出
 * （服务端不截断 200 条），`pet_name` 只为可读性。
 */
export function buildMemoryExport(
  results: { scope: MemoryScope; payload: AgentMemoryExport }[],
  now: Date,
): MemoryExportFile {
  return {
    version: 1,
    exported_at: now.toISOString(),
    scopes: results.map(({ scope, payload }) => ({
      pet_id: scope.petId,
      pet_name: scope.petName,
      facts: payload.facts ?? [],
    })),
  }
}

/**
 * 用聚合接口数据（`/agent/memory/me/facts`，每范围最多 limit 条）拼导出文件。
 *
 * 仅保留兼容旧调用与单测：S1.71 起「我的记忆」导出改为逐范围调 `/export` 再
 * `buildMemoryExport`，不再经过本函数（聚合接口有 limit 上限，会截断）。
 * 文件形状与 `buildMemoryExport` 一致（version 1，scopes 顺序 = 传入 scopes：
 * 通用 → 各宠物），未知 pet_id 忽略；`pet_name` 只为可读性。
 * 每个 scope 的 facts 与页面列表同源（`buildMemoryRowsFromAggregated`），因此
 * 置信度去重、排序口径与列表完全一致。
 */
export function buildMemoryExportFromAggregated(
  facts: AgentScopedMemoryFact[],
  scopes: MemoryScope[],
  now: Date,
): MemoryExportFile {
  const rows = buildMemoryRowsFromAggregated(facts, scopes)
  return {
    version: 1,
    exported_at: now.toISOString(),
    scopes: scopes.map(scope => ({
      pet_id: scope.petId,
      pet_name: scope.petName,
      facts: rows.filter(row => row.petId === scope.petId).map(toPlainFact),
    })),
  }
}
