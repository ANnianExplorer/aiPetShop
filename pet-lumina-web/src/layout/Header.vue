<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAdminStore } from '@/stores/admin'

const router = useRouter()
const route = useRoute()
const adminStore = useAdminStore()

// 每页唯一的 h1：用当前路由标题，侧栏品牌不再占 h1。
const pageTitle = computed(() => (typeof route.meta.title === 'string' ? route.meta.title : '管理后台'))

const handleLogout = () => {
  adminStore.logout()
  router.push('/login')
}
</script>

<template>
  <header class="sticky top-4 z-40 flex justify-between items-center px-8 py-3 h-16 ml-[286px] mr-4 bg-white/70 backdrop-blur-2xl rounded-[20px] shadow-[0_4px_20px_rgba(75,100,85,0.06),0_0_0_1px_rgba(255,255,255,0.5)]">
    <div class="flex items-center gap-6">
      <h1 class="font-[Plus_Jakarta_Sans] text-2xl font-semibold text-on-surface">{{ pageTitle }}</h1>
    </div>
    <div class="flex items-center gap-8">
      <RouterLink to="/notification" aria-label="通知管理" class="relative inline-flex items-center rounded-full focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary-container">
        <span class="material-symbols-outlined text-slate-600 hover:opacity-80 transition-opacity" aria-hidden="true">notifications</span>
        <span class="absolute -top-1 -right-1 w-2 h-2 bg-error rounded-full" aria-hidden="true"></span>
      </RouterLink>
      <button type="button" class="flex items-center gap-3 cursor-pointer rounded-full focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary-container" aria-label="退出登录" @click="handleLogout">
        <span class="w-8 h-8 rounded-full bg-primary-container/20 flex items-center justify-center text-white text-xs font-bold" aria-hidden="true">A</span>
        <span class="text-sm text-on-surface-variant">退出</span>
      </button>
    </div>
  </header>
</template>
