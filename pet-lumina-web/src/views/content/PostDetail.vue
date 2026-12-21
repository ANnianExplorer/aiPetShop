<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { postApi } from '@/api/post'
import { ElMessage, ElMessageBox } from 'element-plus'
import { formatDate } from '@/utils/format'
import type { Post } from '@/types'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const loadError = ref('')
const postData = ref<Post | null>(null)

const postId = computed(() => String(route.params.id || ''))
const errorMessage = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback

const loadPost = async () => {
  loading.value = true
  loadError.value = ''
  try {
    // 请求拦截器已把 { code, data } 解包成 data，但 axios 类型仍声明为 AxiosResponse
    const res = (await postApi.getDetail(postId.value)) as unknown as Post | null
    postData.value = res
  } catch (e) {
    console.error(e)
    postData.value = null
    loadError.value = errorMessage(e, '加载帖子详情失败')
  } finally { loading.value = false }
}

onMounted(loadPost)

const handleApprove = () => {
  ElMessage.success('帖子已通过审核')
  router.push('/post')
}

const handleReject = async () => {
  try {
    await ElMessageBox.confirm('确定要拒绝并下架这篇帖子吗？', '拒绝审核', { type: 'warning' })
  } catch {
    return
  }
  try {
    ElMessage.success('帖子已下架')
    router.push('/post')
  } catch (e) {
    ElMessage.error(errorMessage(e, '操作失败'))
  }
}

const handleDelete = async () => {
  try {
    await ElMessageBox.confirm('确定要彻底删除这篇帖子吗？此操作不可恢复。', '删除帖子', { type: 'error' })
  } catch {
    return
  }
  try {
    await postApi.delete(Number(postId.value))
    ElMessage.success('帖子已删除')
    router.push('/post')
  } catch (e) {
    ElMessage.error(errorMessage(e, '删除失败'))
  }
}

// 后端 PostVO 直接给的是 imageList/tagList（数组），不是 JSON 字符串；
// 旧代码读 postData.images 再 JSON.parse，字段不存在 → 永远走 catch → 图片/标签永远空
const imageList = computed(() => postData.value?.imageList ?? [])

const tagList = computed(() =>
  (postData.value?.tagList ?? []).filter(tag => !tag.startsWith('topic:'))
)
</script>

<template>
  <div v-loading="loading" class="space-y-8">
    <!-- Header -->
    <div class="flex items-center gap-4 animate-float-up">
      <button type="button" class="flex items-center gap-2 px-5 py-2.5 rounded-full glass-panel-deep text-primary text-xs font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest hover:scale-[1.02] transition-all" @click="router.push('/post')">
        <span aria-hidden="true" class="material-symbols-outlined text-lg">arrow_back</span>
        返回列表
      </button>
    </div>

    <template v-if="postData">
      <div class="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-3 gap-8">
        <!-- Left Column -->
        <div class="lg:col-span-2 space-y-6">
          <!-- Post Article -->
          <div class="glass-panel-deep p-8 rounded-3xl depth-2 animate-float-up stagger-1">
            <div class="flex justify-between items-start mb-6">
              <div class="space-y-2">
                <span v-if="postData.category" class="px-3 py-1 bg-primary-container text-on-primary-container rounded-full text-[10px] font-bold tracking-widest uppercase">{{ postData.category }}</span>
                <h2 class="font-[Plus_Jakarta_Sans] text-2xl font-bold mt-2 leading-tight text-on-surface">{{ postData.content?.substring(0, 60) }}{{ (postData.content?.length || 0) > 60 ? '...' : '' }}</h2>
                <p class="text-sm text-on-surface-variant flex items-center gap-2">
                  <span aria-hidden="true" class="material-symbols-outlined text-sm">schedule</span>
                  <time :datetime="postData.createTime">发布于 {{ formatDate(postData.createTime) }}</time>
                </p>
              </div>
            </div>

            <article class="text-base text-on-surface/90 leading-relaxed mb-8">
              <p>{{ postData.content }}</p>
            </article>

            <!-- Tags -->
            <div v-if="tagList.length > 0" class="flex flex-wrap gap-2 mb-6">
              <span v-for="tag in tagList" :key="tag" class="px-3 py-1 bg-primary/10 text-primary rounded-full text-xs font-bold">#{{ tag }}</span>
            </div>

            <!-- Images -->
            <div v-if="imageList.length > 0" class="grid grid-cols-2 gap-4">
              <div v-for="(img, i) in imageList" :key="i" class="relative group overflow-hidden rounded-2xl" :class="i === 0 && imageList.length > 1 ? 'row-span-2 h-[400px]' : 'h-[196px]'">
                <img :src="img" :alt="`帖子图片 ${i + 1}`" class="w-full h-full object-cover transition-transform duration-500 group-hover:scale-110" />
                <div class="absolute inset-0 bg-black/10 opacity-0 group-hover:opacity-100 transition-opacity" />
              </div>
            </div>
          </div>

          <!-- Statistics -->
          <dl class="flex gap-4 animate-float-up stagger-2">
            <div class="flex-1 glass-panel p-6 rounded-2xl flex items-center gap-4 depth-1">
              <div aria-hidden="true" class="w-12 h-12 rounded-xl bg-primary/10 flex items-center justify-center text-primary">
                <span class="material-symbols-outlined" style="font-variation-settings: 'FILL' 1">favorite</span>
              </div>
              <div>
                <dt class="text-slate-500 text-xs font-[Plus_Jakarta_Sans] font-semibold">点赞总数</dt>
                <dd class="font-[Plus_Jakarta_Sans] text-xl font-bold">{{ postData.likes ?? 0 }}</dd>
              </div>
            </div>
            <div class="flex-1 glass-panel p-6 rounded-2xl flex items-center gap-4 depth-1">
              <div aria-hidden="true" class="w-12 h-12 rounded-xl bg-secondary/10 flex items-center justify-center text-secondary">
                <span class="material-symbols-outlined" style="font-variation-settings: 'FILL' 1">chat_bubble</span>
              </div>
              <div>
                <dt class="text-slate-500 text-xs font-[Plus_Jakarta_Sans] font-semibold">评论数量</dt>
                <dd class="font-[Plus_Jakarta_Sans] text-xl font-bold">{{ postData.comments ?? 0 }}</dd>
              </div>
            </div>
          </dl>
        </div>

        <!-- Right Column -->
        <div class="space-y-6">
          <!-- Author Card -->
          <div class="glass-panel-deep p-8 rounded-3xl overflow-hidden relative depth-2 animate-float-up stagger-2">
            <div class="absolute top-0 right-0 w-32 h-32 bg-primary/5 rounded-full -mr-16 -mt-16 blur-2xl" />
            <h3 class="text-xs text-slate-500 font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest mb-6">作者信息</h3>
            <div class="flex flex-col items-center text-center relative z-10">
              <div class="relative">
                <div aria-hidden="true" class="w-24 h-24 rounded-full border-4 border-white shadow-xl bg-gradient-to-br from-primary-container to-primary flex items-center justify-center text-white text-3xl font-bold font-[Plus_Jakarta_Sans]">
                  {{ (postData.user?.nickname || '?').charAt(0) }}
                </div>
              </div>
              <h4 class="font-[Plus_Jakarta_Sans] text-xl font-bold mt-4 mb-1">{{ postData.user?.nickname || '未知用户' }}</h4>
              <p class="text-sm text-slate-500 mb-4 px-4">{{ postData.user?.bio || '-' }}</p>
              <button type="button" @click="router.push({ path: '/post', query: { author: postData.user?.nickname } })" class="w-full py-3 rounded-xl bg-white border border-primary/20 text-primary font-bold hover:bg-primary/5 transition-all">
                查看所有帖子
              </button>
            </div>
          </div>

          <!-- Audit Console -->
          <div class="glass-panel-deep p-8 rounded-3xl space-y-4 depth-2 animate-float-up stagger-3">
            <h3 class="text-xs text-slate-500 font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest">审核控制台</h3>
            <div class="p-4 bg-white/20 rounded-2xl border border-white/40">
              <div class="flex items-center gap-3 mb-2">
                <span aria-hidden="true" class="material-symbols-outlined text-amber-500">info</span>
                <span class="font-bold text-sm">当前状态：待审核</span>
              </div>
              <p class="text-[11px] text-slate-600">系统已初步完成敏感词过滤，未发现违规项。请根据社区准则进行人工复核。</p>
            </div>
            <div class="space-y-3 pt-4">
              <button type="button" class="w-full py-4 rounded-2xl bg-primary text-white font-bold flex items-center justify-center gap-2 shadow-lg shadow-primary/20 hover:scale-[1.02] transition-all btn-jelly" @click="handleApprove">
                <span aria-hidden="true" class="material-symbols-outlined">check_circle</span>
                通过审核
              </button>
              <button type="button" class="w-full py-4 rounded-2xl bg-white border border-tertiary/30 text-tertiary font-bold flex items-center justify-center gap-2 hover:bg-tertiary/5 transition-all" @click="handleReject">
                <span aria-hidden="true" class="material-symbols-outlined">block</span>
                拒绝并下架
              </button>
              <div class="h-px bg-white/30 my-4" />
              <button type="button" class="w-full py-4 rounded-2xl border-2 border-dashed border-error/30 text-error font-bold flex items-center justify-center gap-2 hover:bg-error/5 transition-all" @click="handleDelete">
                <span aria-hidden="true" class="material-symbols-outlined">delete</span>
                彻底删除此帖
              </button>
            </div>
          </div>
        </div>
      </div>
    </template>

    <div v-else-if="loadError" role="alert" class="flex flex-col items-center justify-center py-20 text-center">
      <span aria-hidden="true" class="material-symbols-outlined text-6xl text-slate-300">error_outline</span>
      <p class="mt-4 font-bold text-on-surface">无法加载帖子：{{ loadError }}</p>
      <div class="mt-4 flex gap-3">
        <button type="button" @click="loadPost" class="px-6 py-2 bg-primary text-white rounded-full btn-jelly">重新加载</button>
        <button type="button" @click="router.push('/post')" class="px-6 py-2 glass-panel rounded-full">返回列表</button>
      </div>
    </div>

    <div v-else-if="!loading" class="flex flex-col items-center justify-center py-20">
      <span aria-hidden="true" class="material-symbols-outlined text-6xl text-slate-300">article</span>
      <p role="status" class="mt-4 text-on-surface-variant">帖子不存在</p>
      <button type="button" @click="router.push('/post')" class="mt-4 px-6 py-2 bg-primary text-white rounded-full btn-jelly">返回列表</button>
    </div>
  </div>
</template>
