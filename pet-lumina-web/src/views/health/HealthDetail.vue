<script setup lang="ts">
import { ref, watch, computed, toRef } from 'vue'
import { healthApi } from '@/api/health'
import { useModalA11y } from '@/composables/useModalA11y'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'

use([CanvasRenderer, LineChart, GridComponent, TooltipComponent])

const props = defineProps<{ visible: boolean; recordId: number }>()
const emit = defineEmits(['update:visible'])

interface TrendRecord {
  date?: string
  createTime?: string
  heartRate?: number | null
  steps?: number | null
}

interface HealthDetailData {
  pet?: { name?: string; type?: string }
  record?: {
    heartRate?: number | null
    sleepHours?: number | null
    steps?: number | null
    calories?: number | null
    weight?: number | null
    mood?: string
  }
  recentRecords?: TrendRecord[]
}

const detail = ref<HealthDetailData | null>(null)
const loading = ref(false)
useModalA11y(toRef(props, 'visible'))

watch(() => props.visible, async (val) => {
  if (val && props.recordId) {
    loading.value = true
    try {
      const res: unknown = await healthApi.getRecordDetail(props.recordId)
      detail.value = (res as HealthDetailData | null) ?? null
    } catch (e) { console.error(e) } finally { loading.value = false }
  }
})

const handleClose = () => emit('update:visible', false)

const trendRecords = computed<TrendRecord[]>(() => {
  const raw = detail.value?.recentRecords
  return Array.isArray(raw) ? [...raw].reverse() : []
})

function trendDate(record: TrendRecord): string {
  return (record.date || record.createTime || '').slice(0, 10) || '未知日期'
}

function trendDirection(from?: number | null, to?: number | null): string {
  if (typeof from !== 'number' || typeof to !== 'number') return '趋势未知'
  if (to > from) return `上升 ${to - from}`
  if (to < from) return `下降 ${from - to}`
  return '持平'
}

/**
 * 折线图是 canvas，读屏拿不到任何数值。这里按图表实际的时间顺序，把接口返回的
 * 每条记录和首尾趋势拼成文本替代（role="img" + aria-label，并在图下方可见展示）。
 */
const chartSummary = computed(() => {
  const records = trendRecords.value
  if (records.length === 0) return '健康趋势图：暂无健康趋势数据'
  const first = records[0]
  const last = records[records.length - 1]
  const points = records.map(
    (r) => `${trendDate(r)} 心率 ${r.heartRate ?? '-'} bpm、步数 ${r.steps ?? '-'}`,
  )
  return [
    `健康趋势图（${trendDate(first)} 至 ${trendDate(last)}，共 ${records.length} 次记录，按时间先后）：${points.join('；')}。`,
    `心率 ${first.heartRate ?? '-'} → ${last.heartRate ?? '-'} bpm（${trendDirection(first.heartRate, last.heartRate)}），`,
    `步数 ${first.steps ?? '-'} → ${last.steps ?? '-'}（${trendDirection(first.steps, last.steps)}）。`,
  ].join('')
})

const chartOption = computed(() => {
  if (!trendRecords.value.length) return {}
  const records = trendRecords.value
  return {
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: records.map((r) => r.date || r.createTime?.substring(0, 10)) },
    yAxis: [
      { type: 'value', name: '心率', position: 'left' },
      { type: 'value', name: '步数', position: 'right' },
    ],
    series: [
      { name: '心率', type: 'line', data: records.map((r) => r.heartRate), smooth: true, itemStyle: { color: '#ef4444' } },
      { name: '步数', type: 'line', yAxisIndex: 1, data: records.map((r) => r.steps), smooth: true, itemStyle: { color: '#10b981' } },
    ],
    grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
  }
})
</script>

<template>
  <el-drawer :model-value="visible" title="健康数据详情" size="600px" append-to-body @close="handleClose">
    <div v-loading="loading" v-if="detail" class="space-y-5 p-1">
      <!-- Basic Info -->
      <div class="glass-panel rounded-2xl p-5">
        <div class="flex items-center gap-2 mb-4">
          <span aria-hidden="true" class="material-symbols-outlined text-primary-container text-xl">monitor_heart</span>
          <h2 class="font-[Plus_Jakarta_Sans] font-bold text-on-surface text-sm">基本信息</h2>
        </div>
        <el-descriptions :column="2" border>
          <el-descriptions-item label="宠物">{{ detail.pet?.name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="类型">{{ detail.pet?.type || '-' }}</el-descriptions-item>
          <el-descriptions-item label="心率">{{ detail.record?.heartRate }} bpm</el-descriptions-item>
          <el-descriptions-item label="睡眠">{{ detail.record?.sleepHours }} hrs</el-descriptions-item>
          <el-descriptions-item label="步数">{{ detail.record?.steps }}</el-descriptions-item>
          <el-descriptions-item label="消耗">{{ detail.record?.calories }} kcal</el-descriptions-item>
          <el-descriptions-item label="体重">{{ detail.record?.weight }} kg</el-descriptions-item>
          <el-descriptions-item label="心情">{{ detail.record?.mood || '-' }}</el-descriptions-item>
        </el-descriptions>
      </div>

      <!-- History Table -->
      <div class="glass-panel rounded-2xl p-5">
        <div class="flex items-center gap-2 mb-4">
          <span aria-hidden="true" class="material-symbols-outlined text-primary-container text-xl">history</span>
          <h2 class="font-[Plus_Jakarta_Sans] font-bold text-on-surface text-sm">历史记录</h2>
        </div>
        <el-table :data="detail.recentRecords || []" stripe size="small" max-height="200">
          <el-table-column prop="date" label="日期" width="100" />
          <el-table-column prop="heartRate" label="心率" width="60" />
          <el-table-column prop="steps" label="步数" width="60" />
          <el-table-column prop="calories" label="消耗" width="60" />
          <el-table-column prop="weight" label="体重" width="60" />
        </el-table>
      </div>

      <!-- Trend Chart -->
      <div class="glass-panel rounded-2xl p-5">
        <div class="flex items-center gap-2 mb-4">
          <span aria-hidden="true" class="material-symbols-outlined text-primary-container text-xl">show_chart</span>
          <h2 class="font-[Plus_Jakarta_Sans] font-bold text-on-surface text-sm">趋势图</h2>
        </div>
        <v-chart
          :option="chartOption"
          autoresize
          role="img"
          :aria-label="chartSummary"
          style="height: 250px"
        />
        <p class="mt-3 text-xs leading-relaxed text-on-surface-variant">{{ chartSummary }}</p>
      </div>
    </div>
  </el-drawer>
</template>
