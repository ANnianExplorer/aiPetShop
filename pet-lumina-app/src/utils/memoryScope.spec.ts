import { describe, expect, it } from 'vitest'
import type { AgentMemoryFact, AgentScopedMemoryFact } from '@/types/agent'
import {
  buildMemoryExport,
  buildMemoryExportFromAggregated,
  buildMemoryRowsFromAggregated,
  confidenceLevel,
  filterMemoryRows,
  groupAggregatedFacts,
  memoryExportFilename,
  mergeMemoryFacts,
} from './memoryScope'

function fact(overrides: Partial<AgentMemoryFact> = {}): AgentMemoryFact {
  return {
    id: '1',
    key: 'pet.name',
    label: '宠物名字',
    value: '豆豆',
    confidence: 0.9,
    update_time: '2026-11-17T08:00:00',
    ...overrides,
  }
}

describe('mergeMemoryFacts', () => {
  it('通用 + 两只宠物的事实合并后按置信度倒序', () => {
    const rows = mergeMemoryFacts([
      {
        scope: { petId: null, petName: '通用' },
        facts: [
          fact({
            id: '1',
            key: 'user.city',
            label: '城市',
            value: '杭州',
            confidence: 0.72,
            update_time: '2026-11-16T08:00:00',
          }),
        ],
      },
      {
        scope: { petId: '5001', petName: '豆豆' },
        facts: [
          fact({ id: '2', key: 'pet.name', confidence: 0.95 }),
          fact({
            id: '3',
            key: 'pet.allergy',
            label: '过敏',
            value: '牛奶',
            confidence: 0.8,
            update_time: '2026-11-17T09:00:00',
          }),
        ],
      },
      {
        scope: { petId: '5002', petName: '花花' },
        facts: [fact({ id: '4', key: 'pet.name', value: '花花', confidence: 0.88 })],
      },
    ])

    expect(rows.map(row => `${row.petName}:${row.key}`)).toEqual([
      '豆豆:pet.name',
      '花花:pet.name',
      '豆豆:pet.allergy',
      '通用:user.city',
    ])
    // 范围信息必须带在行上，删除时原样回传 pet_id
    expect(rows[0].petId).toBe('5001')
    expect(rows[3].petId).toBeNull()
  })

  it('同一范围同一 key 只留置信度更高的一条', () => {
    const rows = mergeMemoryFacts([
      {
        scope: { petId: '5001', petName: '豆豆' },
        facts: [fact({ value: '旧值', confidence: 0.6 }), fact({ value: '新值', confidence: 0.9 })],
      },
    ])

    expect(rows).toHaveLength(1)
    expect(rows[0].value).toBe('新值')
  })

  it('置信度相同按更新时间倒序，空时间排最后', () => {
    const rows = mergeMemoryFacts([
      {
        scope: { petId: null, petName: '通用' },
        facts: [
          fact({ key: 'a', confidence: 0.8, update_time: null }),
          fact({ key: 'b', confidence: 0.8, update_time: '2026-11-10T00:00:00' }),
          fact({ key: 'c', confidence: 0.8, update_time: '2026-11-17T00:00:00' }),
        ],
      },
    ])

    expect(rows.map(row => row.key)).toEqual(['c', 'b', 'a'])
  })
})

describe('filterMemoryRows', () => {
  const rows = mergeMemoryFacts([
    { scope: { petId: null, petName: '通用' }, facts: [fact({ key: 'user.city' })] },
    { scope: { petId: '5001', petName: '豆豆' }, facts: [fact({ key: 'pet.name' })] },
  ])

  it('all 返回全部，null 只返回通用，字符串只返回该宠物', () => {
    expect(filterMemoryRows(rows, 'all')).toHaveLength(2)
    expect(filterMemoryRows(rows, null).map(row => row.key)).toEqual(['user.city'])
    expect(filterMemoryRows(rows, '5001').map(row => row.key)).toEqual(['pet.name'])
    expect(filterMemoryRows(rows, '9999')).toEqual([])
  })
})

describe('confidenceLevel', () => {
  it('0.85 起算高，0.70 起算中，边界值不越档', () => {
    expect(confidenceLevel(0.85)).toBe('high')
    expect(confidenceLevel(0.849)).toBe('medium')
    expect(confidenceLevel(0.7)).toBe('medium')
    expect(confidenceLevel(0.699)).toBe('low')
  })
})

describe('buildMemoryExport / memoryExportFilename', () => {
  it('文件名带本机时间戳到分钟', () => {
    expect(memoryExportFilename(new Date(2026, 10, 17, 22, 5))).toBe(
      'petlumina-memory-20261117-2205.json',
    )
  })

  it('各范围的服务端导出原样装进 scopes，不改事实内容', () => {
    const now = new Date('2026-11-17T14:05:00.000Z')
    const file = buildMemoryExport(
      [
        {
          scope: { petId: null, petName: '通用' },
          payload: { version: 1, exported_at: '2026-11-17T14:00:00Z', pet_id: null, facts: [fact()] },
        },
        {
          scope: { petId: '5001', petName: '豆豆' },
          payload: {
            version: 1,
            exported_at: '2026-11-17T14:00:00Z',
            pet_id: '5001',
            facts: [],
          },
        },
      ],
      now,
    )

    expect(file).toEqual({
      version: 1,
      exported_at: '2026-11-17T14:05:00.000Z',
      scopes: [
        { pet_id: null, pet_name: '通用', facts: [fact()] },
        { pet_id: '5001', pet_name: '豆豆', facts: [] },
      ],
    })
  })
})

const scopes = [
  { petId: null, petName: '通用' },
  { petId: '5001', petName: '豆豆' },
  { petId: '5002', petName: '花花' },
]

function scopedFact(
  petId: string | null,
  overrides: Partial<AgentMemoryFact> = {},
): AgentScopedMemoryFact {
  return { ...fact(overrides), pet_id: petId }
}

describe('groupAggregatedFacts', () => {
  it('按当前 scopes 归组：null 归通用，保持 scopes 顺序，未知 pet_id 忽略，空范围补空数组', () => {
    const grouped = groupAggregatedFacts(
      [
        scopedFact('5002', { key: 'pet_name', value: '花花', confidence: 0.9 }),
        scopedFact('9999', { key: 'pet_name', value: '别人家', confidence: 0.99 }),
        scopedFact(null, { key: 'user.city', value: '杭州', confidence: 0.72 }),
        scopedFact('5001', { key: 'allergy', value: '牛奶', confidence: 0.95 }),
      ],
      scopes,
    )

    expect(grouped.map(item => item.scope.petId)).toEqual([null, '5001', '5002'])
    expect(grouped.map(item => item.facts.map(f => f.value))).toEqual([['杭州'], ['牛奶'], ['花花']])
    // 归组后的事实不再带 pet_id
    expect(grouped[1].facts[0]).toEqual(fact({ key: 'allergy', value: '牛奶', confidence: 0.95 }))
    expect('pet_id' in grouped[1].facts[0]).toBe(false)

    const withEmpty = groupAggregatedFacts(
      [scopedFact('5001', { key: 'allergy' })],
      [...scopes, { petId: '5003', petName: '团子' }],
    )
    expect(withEmpty.map(item => item.facts.length)).toEqual([0, 1, 0, 0])
  })
})

describe('buildMemoryRowsFromAggregated', () => {
  it('复用 mergeMemoryFacts：全局置信度降序、行带范围、同范围重复取高置信度、跨范围同 key 都保留', () => {
    const rows = buildMemoryRowsFromAggregated(
      [
        scopedFact(null, { id: 'g1', key: 'user.city', value: '杭州', confidence: 0.72 }),
        scopedFact('5001', { id: 'p1', key: 'pet_name', value: '豆豆', confidence: 0.9 }),
        scopedFact('5002', { id: 'p2', key: 'pet_name', value: '花花', confidence: 0.9 }),
        scopedFact('5001', { id: 'p1-low', key: 'pet_name', value: '旧名字', confidence: 0.5 }),
        scopedFact('9999', { id: 'x', key: 'pet_name', value: '别人家', confidence: 0.99 }),
      ],
      scopes,
    )

    expect(rows.map(row => `${row.petId ?? 'general'}:${row.value}`)).toEqual([
      '5001:豆豆',
      '5002:花花',
      'general:杭州',
    ])
    expect(rows[0].petName).toBe('豆豆')
    expect(rows[2].petName).toBe('通用')
    expect('pet_id' in rows[0]).toBe(false)
  })

  it('同一范围同 key 只留置信度更高的一条（与 mergeMemoryFacts 一致），平局按 update_time DESC → key ASC', () => {
    const rows = buildMemoryRowsFromAggregated(
      [
        scopedFact('5001', {
          id: 'a',
          key: 'beta',
          value: '旧',
          confidence: 0.8,
          update_time: '2026-11-10T00:00:00',
        }),
        scopedFact('5001', {
          id: 'a2',
          key: 'beta',
          value: '更高',
          confidence: 0.95,
          update_time: '2026-11-09T00:00:00',
        }),
        scopedFact('5001', {
          id: 'b',
          key: 'gamma',
          value: '新',
          confidence: 0.8,
          update_time: '2026-11-17T00:00:00',
        }),
        scopedFact('5001', {
          id: 'c',
          key: 'alpha',
          value: '同',
          confidence: 0.8,
          update_time: '2026-11-17T00:00:00',
        }),
      ],
      scopes,
    )

    expect(rows.map(row => `${row.key}:${row.value}`)).toEqual(['beta:更高', 'alpha:同', 'gamma:新'])
  })
})

describe('buildMemoryExportFromAggregated', () => {
  it('用聚合事实拼 version 1 导出：scopes 顺序为 通用→宠物，未知宠物忽略，事实与列表同源（去重/排序/去 pet_id）', () => {
    const now = new Date('2026-11-17T14:05:00.000Z')
    const file = buildMemoryExportFromAggregated(
      [
        scopedFact('5002', { id: 'p2', key: 'pet_name', value: '花花', confidence: 0.9 }),
        scopedFact(null, { id: 'g1', key: 'user.city', value: '杭州', confidence: 0.72 }),
        scopedFact('5001', { id: 'p1', key: 'allergy', value: '牛奶', confidence: 0.95 }),
        scopedFact('5001', { id: 'p1b', key: 'pet_name', value: '豆豆', confidence: 0.8 }),
        scopedFact('5001', { id: 'p1-dup', key: 'allergy', value: '鸡蛋', confidence: 0.4 }),
        scopedFact('9999', { id: 'x', key: 'pet_name', value: '别人家', confidence: 0.99 }),
      ],
      scopes,
      now,
    )

    expect(file.version).toBe(1)
    expect(file.exported_at).toBe('2026-11-17T14:05:00.000Z')
    expect(file.scopes.map(scope => [scope.pet_id, scope.pet_name])).toEqual([
      [null, '通用'],
      ['5001', '豆豆'],
      ['5002', '花花'],
    ])
    expect(file.scopes.map(scope => scope.facts.map(item => item.value))).toEqual([
      ['杭州'],
      ['牛奶', '豆豆'],
      ['花花'],
    ])
    // 文件事实只含原标题字段，不带聚合接口的 pet_id
    expect(Object.keys(file.scopes[1].facts[0]).sort()).toEqual([
      'confidence',
      'id',
      'key',
      'label',
      'update_time',
      'value',
    ])
  })
})
