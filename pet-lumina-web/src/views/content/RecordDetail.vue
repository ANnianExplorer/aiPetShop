<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { logApi } from '@/api/log'
import { formatDate } from '@/utils/format'
import type { LogEntry } from '@/types'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const loadError = ref('')
const record = ref<LogEntry | null>(null)

const typeConfig: Record<string, { label: string; icon: string; bg: string; color: string }> = {
  feeding: { label: '饮食记录', icon: 'restaurant', bg: 'bg-orange-50', color: 'text-orange-600' },
  walking: { label: '运动记录', icon: 'directions_run', bg: 'bg-blue-50', color: 'text-blue-600' },
  grooming: { label: '美容记录', icon: 'content_cut', bg: 'bg-pink-50', color: 'text-pink-600' },
  medical: { label: '医疗记录', icon: 'medical_services', bg: 'bg-red-50', color: 'text-red-600' },
  daily: { label: '日常记录', icon: 'event_note', bg: 'bg-green-50', color: 'text-green-600' },
  vaccine: { label: '疫苗记录', icon: 'vaccines', bg: 'bg-emerald-50', color: 'text-emerald-600' },
  other: { label: '其他', icon: 'note', bg: 'bg-gray-50', color: 'text-gray-600' },
}

const getType = (type: string) => typeConfig[type] || typeConfig.other
const errorMessage = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback

const loadRecord = async () => {
  loading.value = true
  loadError.value = ''
  try {
    const id = String(route.params.id || '')
    // 请求拦截器已把 { code, data } 解包成 data，但 axios 类型仍声明为 AxiosResponse
    record.value = (await logApi.getById(id)) as unknown as LogEntry | null
  } catch (e) {
    console.error(e)
    record.value = null
    loadError.value = errorMessage(e, '加载记录详情失败')
    ElMessage.error(loadError.value)
  } finally {
    loading.value = false
  }
}

onMounted(loadRecord)

const handleDelete = async () => {
  if (!record.value) return
  try {
    await ElMessageBox.confirm('确定要删除这条记录吗？', '确认删除', { type: 'warning' })
  } catch {
    return
  }
  try {
    await logApi.delete(record.value.id)
    ElMessage.success('删除成功')
    router.push('/log')
  } catch (e) {
    ElMessage.error(errorMessage(e, '删除失败'))
  }
}
</script>

<template>
  <div v-loading="loading" class="space-y-6">
    <!-- Header -->
    <div class="flex items-center gap-6 animate-float-up">
      <button
        type="button"
        aria-label="返回生活记录列表"
        class="flex items-center justify-center w-10 h-10 rounded-full glass-panel text-primary transition-all duration-300 active:scale-95"
        @click="router.push('/log')"
      >
        <span aria-hidden="true" class="material-symbols-outlined">arrow_back</span>
      </button>
      <div>
        <h2 class="font-[Plus_Jakarta_Sans] text-2xl font-bold text-on-surface">记录详情</h2>
        <p class="text-xs text-slate-500 font-[Plus_Jakarta_Sans]">Record ID: #{{ record?.id }}</p>
      </div>
    </div>

    <!-- Breadcrumbs -->
    <nav aria-label="面包屑" class="animate-float-up" style="animation-delay: 0.05s">
      <ol class="flex items-center gap-2 text-sm text-slate-500">
        <li>宠物动态</li>
        <li aria-hidden="true" class="flex items-center"><span class="material-symbols-outlined text-xs">chevron_right</span></li>
        <li><RouterLink to="/log" class="hover:text-primary hover:underline">生活记录</RouterLink></li>
        <li aria-hidden="true" class="flex items-center"><span class="material-symbols-outlined text-xs">chevron_right</span></li>
        <li aria-current="location" class="text-primary font-bold">{{ record?.title || '记录详情' }}</li>
      </ol>
    </nav>

    <!-- Content -->
    <div v-if="record" class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <!-- Left: Article -->
      <div class="lg:col-span-8 space-y-6">
        <article aria-labelledby="record-title" class="glass-panel-deep rounded-[32px] p-8 depth-2 animate-float-up stagger-1">
          <!-- Title & Meta -->
          <div class="flex justify-between items-start mb-8">
            <div>
              <h2 id="record-title" class="font-[Plus_Jakarta_Sans] text-3xl font-bold text-on-surface mb-3">{{ record.title }}</h2>
              <div class="flex items-center gap-4">
                <div class="flex items-center gap-2 px-3 py-1 bg-primary/10 text-primary rounded-full border border-primary/20">
                  <span aria-hidden="true" class="material-symbols-outlined text-sm">schedule</span>
                  <time :datetime="record.createTime" class="text-xs font-bold">{{ formatDate(record.createTime) }}</time>
                </div>
                <span class="px-3 py-1 rounded-full text-xs font-bold" :class="[getType(record.type).bg, getType(record.type).color]">
                  <span aria-hidden="true" class="material-symbols-outlined text-[14px] align-middle mr-1">{{ getType(record.type).icon }}</span>
                  {{ getType(record.type).label }}
                </span>
              </div>
            </div>
            <div class="flex gap-2">
              <button type="button" aria-label="删除记录" class="p-2 rounded-xl glass-panel text-slate-500 hover:text-error transition-colors" @click="handleDelete">
                <span aria-hidden="true" class="material-symbols-outlined">delete</span>
              </button>
            </div>
          </div>

          <!-- Images -->
          <div v-if="record.imageList && record.imageList.length > 0" class="mb-8">
            <div class="grid grid-cols-2 gap-4">
              <div v-for="(img, i) in record.imageList" :key="i" class="rounded-2xl overflow-hidden aspect-[4/3]">
                <img :src="img" :alt="`记录图片 ${i + 1}`" class="w-full h-full object-cover transition-transform duration-700 hover:scale-105" />
              </div>
            </div>
          </div>

          <!-- Content -->
          <div class="mb-10">
            <p class="text-base text-on-surface/80 leading-relaxed whitespace-pre-wrap">{{ record.content }}</p>
          </div>

          <!-- Tags -->
          <div v-if="record.tagList && record.tagList.length > 0" class="border-t border-white/20 pt-8">
            <h3 class="text-xs text-slate-500 font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest mb-4 flex items-center gap-2">
              <span aria-hidden="true" class="material-symbols-outlined text-lg">sell</span>
              分类标签
            </h3>
            <div class="flex flex-wrap gap-2">
              <span v-for="tag in record.tagList" :key="tag" class="px-4 py-2 glass-panel rounded-xl text-primary font-bold text-sm"># {{ tag }}</span>
            </div>
          </div>
        </article>
      </div>

      <!-- Right: Sidebar -->
      <div class="lg:col-span-4 space-y-6">
        <!-- Author Info -->
        <div v-if="record.user" class="glass-panel-deep rounded-[32px] p-6 text-center depth-2 animate-float-up stagger-2">
          <div class="relative w-20 h-20 mx-auto mb-4">
              <img v-if="record.user.avatar" :src="record.user.avatar" :alt="record.user.nickname ? `${record.user.nickname}的头像` : '用户头像'" class="w-full h-full rounded-full object-cover" />
            <div v-else class="w-full h-full rounded-full bg-gradient-to-br from-primary-container to-primary flex items-center justify-center text-white text-2xl font-bold">
              {{ record.user.nickname?.charAt(0) || '?' }}
            </div>
          </div>
          <h3 class="font-bold text-on-surface mb-1">{{ record.user.nickname }}</h3>
          <p class="text-xs text-slate-500">{{ record.user.phone }}</p>
        </div>

        <!-- Stats -->
        <div class="glass-panel-deep rounded-[32px] p-6 depth-2 animate-float-up stagger-3">
          <h3 class="text-xs text-slate-500 font-semibold uppercase tracking-widest mb-4 flex items-center gap-2">
            <span aria-hidden="true" class="material-symbols-outlined text-lg">analytics</span>
            记录统计
          </h3>
          <dl class="space-y-4">
            <div class="flex items-center justify-between p-4 rounded-2xl bg-white/10">
              <dt class="text-sm font-bold">点赞数</dt>
              <dd class="font-bold text-primary">{{ record.likes }}</dd>
            </div>
            <div class="flex items-center justify-between p-4 rounded-2xl bg-white/10">
              <dt class="text-sm font-bold">图片数</dt>
              <dd class="font-bold text-primary">{{ record.imageList?.length || 0 }}</dd>
            </div>
            <div class="flex items-center justify-between p-4 rounded-2xl bg-white/10">
              <dt class="text-sm font-bold">标签数</dt>
              <dd class="font-bold text-primary">{{ record.tagList?.length || 0 }}</dd>
            </div>
          </dl>
        </div>
      </div>
    </div>

    <!-- Error state -->
    <div v-if="loadError && !loading && !record" role="alert" class="flex flex-col items-center py-20 text-center">
      <span aria-hidden="true" class="material-symbols-outlined text-6xl text-rose-300 mb-4">error_outline</span>
      <p class="text-on-surface font-bold">无法加载记录：{{ loadError }}</p>
      <div class="mt-4 flex gap-3">
        <button type="button" class="px-6 py-2 bg-primary text-white rounded-full" @click="loadRecord">重新加载</button>
        <button type="button" class="px-6 py-2 glass-panel rounded-full" @click="router.push('/log')">返回列表</button>
      </div>
    </div>

    <!-- Empty state -->
    <div v-else-if="!loading && !record" class="flex flex-col items-center py-20">
      <span aria-hidden="true" class="material-symbols-outlined text-6xl text-slate-300 mb-4">error_outline</span>
      <p role="status" class="text-slate-500 text-lg">记录不存在</p>
      <button type="button" class="mt-4 px-6 py-2 bg-primary text-white rounded-full" @click="router.push('/log')">返回列表</button>
    </div>
  </div>
</template>
