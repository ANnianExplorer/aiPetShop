<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { FEATURE_MEMORY_ENTRY, useFeatureFlagsStore } from '@/stores/features'

const router = useRouter()
const { t } = useI18n()
const featureFlags = useFeatureFlagsStore()

interface MenuItem {
  icon: string
  labelKey: string
  route: string
  featureKey?: string
}

const allMenuItems: MenuItem[] = [
  { icon: 'person_edit', labelKey: 'profile.editProfile', route: 'editProfile' },
  { icon: 'pets', labelKey: 'profile.petStudio', route: 'petStudio' },
  { icon: 'psychology', labelKey: 'profile.myMemory', route: 'myMemory', featureKey: FEATURE_MEMORY_ENTRY },
  { icon: 'shield_lock', labelKey: 'profile.accountSecurity', route: 'accountSecurity' },
  { icon: 'settings', labelKey: 'profile.generalSettings', route: 'generalSettings' },
  { icon: 'help_center', labelKey: 'profile.helpFeedback', route: 'helpFeedback' },
]

// 未配置/拉取失败/关闭时 isEnabled 一律为 false，入口默认隐藏（fail-closed）
const menuItems = computed(() =>
  allMenuItems.filter(item => !item.featureKey || featureFlags.isEnabled(item.featureKey)),
)

const handleNavigation = (route: string) => {
  router.push({ name: route })
}
</script>

<template>
  <section class="mt-12 space-y-2">
    <h2 class="font-headline-md text-[16px] text-on-surface px-1 mb-4">{{ t('profile.systemSettings') }}</h2>
    <button
      v-for="(item, index) in menuItems"
      :key="index"
      @click="handleNavigation(item.route)"
      class="w-full flex items-center justify-between p-4 bg-white rounded-xl shadow-[0_4px_20px_rgba(0,0,0,0.02)] dark:shadow-[0_4px_20px_rgba(0,0,0,0.2)] active:scale-[0.98] transition-all hover:shadow-md"
    >
      <div class="flex items-center gap-3">
        <div class="w-10 h-10 rounded-full bg-surface-container flex items-center justify-center text-primary">
          <span aria-hidden="true" class="material-symbols-outlined">{{ item.icon }}</span>
        </div>
        <span class="font-body-md text-body-md text-on-surface">{{ t(item.labelKey) }}</span>
      </div>
      <span aria-hidden="true" class="material-symbols-outlined text-outline">chevron_right</span>
    </button>
  </section>
</template>
