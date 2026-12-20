<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import Sidebar from './Sidebar.vue'
import Header from './Header.vue'
import { observePageSizeSelects } from '@/utils/paginationA11y'
import { observeDecorativeElementPlusGraphics } from '@/utils/elementPlusA11y'

const mainRef = ref<HTMLElement | null>(null)
const stopObservers: Array<() => void> = []

onMounted(() => {
  stopObservers.push(observePageSizeSelects(), observeDecorativeElementPlusGraphics())
})

onBeforeUnmount(() => {
  stopObservers.forEach((stop) => stop())
  stopObservers.length = 0
})

// hash 路由下 href="#main-content" 会被当成路由跳转，所以阻止默认行为、直接把焦点交给主内容区。
const skipToMain = () => {
  mainRef.value?.focus()
}
</script>

<template>
  <div class="min-h-screen relative">
    <a
      href="#main-content"
      class="skip-link bg-primary-container text-white px-5 py-3 rounded-xl font-bold shadow-lg"
      @click.prevent="skipToMain"
    >
      跳到主内容
    </a>

    <!-- Ambient decorative glows -->
    <div class="fixed top-[-10%] left-[-5%] w-[40%] h-[40%] bg-primary-fixed-dim/30 blur-[120px] rounded-full pointer-events-none animate-ambient z-[-1]" />
    <div class="fixed bottom-[5%] right-[-5%] w-[35%] h-[35%] bg-secondary-container/20 blur-[100px] rounded-full pointer-events-none animate-ambient z-[-1]" style="animation-delay: -4s" />

    <Sidebar />
    <Header />
    <main id="main-content" ref="mainRef" tabindex="-1" class="ml-[264px] mr-4 mt-4 p-6 outline-none">
      <router-view v-slot="{ Component }">
        <transition name="page" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>
  </div>
</template>

<style scoped>
.skip-link {
  position: fixed;
  top: -100px;
  left: 16px;
  z-index: 100;
  transition: top 0.2s ease;
}

.skip-link:focus {
  top: 16px;
}
</style>
