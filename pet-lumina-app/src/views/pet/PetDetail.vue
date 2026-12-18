<script setup lang="ts">
import { ref, computed, watch, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { storeToRefs } from 'pinia'
import { useI18n } from 'vue-i18n'
import { useUserStore } from '@/stores/user'
import { useToast } from '@/composables/useToast'
import { petApi } from '@/api/pet'
import { healthApi } from '@/api/health'
import type { Pet, PetHealthData } from '@/types'

const { t } = useI18n()
const router = useRouter()
const route = useRoute()
const { showToast } = useToast()
const userStore = useUserStore()
const { getPetById } = storeToRefs(userStore)

const petId = computed(() => route.params.id as string)
const pet = ref<Pet | null>(null)
const loading = ref(true)
const errorMsg = ref('')
const healthRecords = ref<PetHealthData[]>([])

const loadPet = async () => {
  loading.value = true
  errorMsg.value = ''
  const id = petId.value
  if (!id) { pet.value = null; errorMsg.value = t('pet.invalidPetId'); loading.value = false; return }

  const storePet = getPetById.value(id)
  if (storePet) { pet.value = storePet; loading.value = false }

  try {
    const res = await petApi.getById(id)
    if (res) pet.value = res
    else if (!storePet) errorMsg.value = t('pet.petNotFound')
  } catch (error) {
    if (!storePet) {
      pet.value = null
      errorMsg.value = error instanceof Error ? error.message : t('pet.fetchFailed')
    }
  } finally { loading.value = false }

  try {
    const hRes = await healthApi.recordListPage({ petId: id, pageSize: 5 })
    healthRecords.value = hRes?.records || []
  } catch {}
}

onMounted(loadPet)
watch(() => route.params.id, loadPet)

const isEditing = ref(false)
const editForm = ref<{ name: string; breed: string; type: 'dog' | 'cat' | 'other' | ''; age: string; notes: string; avatar: string }>({ name: '', breed: '', type: '', age: '', notes: '', avatar: '' })
const avatarInput = ref<HTMLInputElement | null>(null)
const avatarUploading = ref(false)

const goBack = () => router.push('/profile')

const startEdit = () => {
  if (!pet.value) return
  editForm.value = {
    name: pet.value.name,
    breed: pet.value.breed,
    type: pet.value.type,
    age: pet.value.age,
    notes: pet.value.notes || '',
    avatar: pet.value.avatar
  }
  isEditing.value = true
}

const cancelEdit = () => { isEditing.value = false }
const handleAvatarClick = () => { avatarInput.value?.click() }

const handleFileChange = async (event: Event) => {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (file.size > 5 * 1024 * 1024) { showToast(t('pet.imageTooLarge'), 'error'); input.value = ''; return }
  avatarUploading.value = true
  try {
    const { fileApi } = await import('@/api/file')
    editForm.value.avatar = await fileApi.uploadImage(file, 'avatar/pet')
    showToast(t('pet.avatarUploadSuccess'), 'success')
  } catch { showToast(t('pet.avatarUploadFailed'), 'error') } finally { avatarUploading.value = false; input.value = '' }
}

const saveEdit = async () => {
  if (!editForm.value.name || !editForm.value.breed) { showToast(t('pet.fillRequired'), 'error'); return }
  try {
    const { type, ...rest } = editForm.value
    await userStore.updatePet(petId.value, { ...rest, type: type || undefined })
    await loadPet()
    showToast(t('pet.saveSuccess'), 'success')
    isEditing.value = false
  } catch { showToast(t('pet.saveFailed'), 'error') }
}

const getHealthLevel = (score: number) => {
  if (score >= 90) return { text: t('pet.excellent'), color: 'text-emerald-500', bg: 'bg-emerald-50' }
  if (score >= 70) return { text: t('pet.good'), color: 'text-blue-500', bg: 'bg-blue-50' }
  if (score >= 50) return { text: t('pet.fair'), color: 'text-amber-500', bg: 'bg-amber-50' }
  return { text: t('pet.needsAttention'), color: 'text-rose-500', bg: 'bg-rose-50' }
}

const healthLevel = computed(() => {
  if (!pet.value) return { text: '', color: '', bg: '' }
  return getHealthLevel(pet.value.healthScore)
})

const typeLabel = (type: string) => {
  const labels: Record<string, string> = { dog: t('pet.dog'), cat: t('pet.cat'), other: t('pet.other') }
  return labels[type] || type
}

const editTypeOptions = computed(() => [
  { id: 'dog' as const, name: t('pet.dog') },
  { id: 'cat' as const, name: t('pet.cat') },
  { id: 'other' as const, name: t('pet.other') }
])
</script>

<template>
  <div class="pb-32 bg-background min-h-screen">
    <main class="pt-4 px-container-padding max-w-screen-xl mx-auto">
      <!-- Header -->
      <div class="flex items-center justify-between py-md mb-lg animate-float-up">
        <button :aria-label="t('common.back')" @click="goBack" class="icon-btn p-2 rounded-full">
          <span aria-hidden="true" class="material-symbols-outlined text-primary">arrow_back</span>
        </button>
        <span class="font-title-sm text-on-surface">{{ t('pet.petDetail') }}</span>
        <button v-if="pet" @click="startEdit" class="text-primary font-label-bold text-label-bold active:opacity-50">{{ t('common.edit') }}</button>
        <div v-else class="w-10"></div>
      </div>

      <!-- Loading -->
      <div v-if="loading" class="flex flex-col items-center justify-center py-20">
        <div class="w-8 h-8 border-2 border-primary border-t-transparent rounded-full animate-spin"></div>
        <p class="mt-4 text-on-surface-variant text-sm">{{ t('common.loading') }}</p>
      </div>

      <!-- Error -->
      <div v-else-if="errorMsg" class="flex flex-col items-center justify-center py-20 animate-fade-in">
        <span aria-hidden="true" class="material-symbols-outlined text-6xl text-on-surface-variant opacity-30">error_outline</span>
        <p class="mt-4 text-on-surface-variant">{{ errorMsg }}</p>
        <button @click="loadPet" class="mt-4 px-6 py-2 bg-primary text-on-primary rounded-full text-sm btn-jelly">{{ t('common.confirm') }}</button>
      </div>

      <!-- Pet Content -->
      <template v-else-if="pet">
        <!-- Hero Card -->
        <div class="glass-card rounded-2xl overflow-hidden mb-lg animate-float-up stagger-1">
          <div class="h-48 relative overflow-hidden" data-contrast-ignore>
            <img v-if="pet.avatar" :src="pet.avatar" class="w-full h-full object-cover" alt="" />
            <div v-else class="w-full h-full bg-gradient-to-br from-primary-container/30 to-primary/10 flex items-center justify-center">
              <span aria-hidden="true" class="material-symbols-outlined text-white/30" style="font-size: 80px">pets</span>
            </div>
            <div class="absolute inset-0 bg-gradient-to-t from-black/40 to-transparent" />
            <div class="absolute bottom-4 left-4 text-white">
              <h1 class="font-display-lg text-display-lg drop-shadow-lg">{{ pet.name }}</h1>
              <p class="text-white/80 text-sm">{{ pet.breed }} · {{ typeLabel(pet.type) }}</p>
            </div>
            <span class="absolute top-4 right-4 px-3 py-1 rounded-full text-xs font-label-bold" :class="[healthLevel.color, healthLevel.bg]">
              {{ healthLevel.text }}
            </span>
          </div>
        </div>

        <!-- Stats Grid -->
        <section class="grid grid-cols-4 gap-3 mb-lg animate-float-up stagger-2">
          <div class="glass-card rounded-xl p-3 text-center ripple-card">
            <p class="text-xl font-display-lg text-on-surface">{{ pet.todaySteps ?? 0 }}</p>
            <p class="text-xs text-tertiary mt-1">{{ t('pet.todaySteps') }}</p>
          </div>
          <div class="glass-card rounded-xl p-3 text-center ripple-card">
            <p class="text-xl font-display-lg text-on-surface">{{ pet.feedingCount ?? 0 }}/{{ pet.feedingTotal ?? 0 }}</p>
            <p class="text-xs text-tertiary mt-1">{{ t('pet.todayFeeding') }}</p>
          </div>
          <div class="glass-card rounded-xl p-3 text-center ripple-card">
            <p class="text-xl font-display-lg text-on-surface">{{ pet.healthScore ?? '-' }}</p>
            <p class="text-xs text-tertiary mt-1">{{ t('pet.healthScore') }}</p>
          </div>
          <div class="glass-card rounded-xl p-3 text-center ripple-card">
            <p class="text-xl font-display-lg text-on-surface">{{ pet.age ?? '-' }}</p>
            <p class="text-xs text-tertiary mt-1">{{ t('pet.age') }}</p>
          </div>
        </section>

        <!-- Basic Info -->
        <section class="mb-lg animate-float-up stagger-3">
          <h2 class="font-label-bold text-label-bold text-on-surface mb-3">{{ t('pet.basicInfo') }}</h2>
          <div class="glass-card rounded-xl p-4 space-y-3">
            <div class="flex justify-between"><span class="text-sm text-on-surface-variant">{{ t('pet.petType') }}</span><span class="text-sm font-label-bold text-on-surface">{{ typeLabel(pet.type) }}</span></div>
            <div class="flex justify-between"><span class="text-sm text-on-surface-variant">{{ t('pet.breed') }}</span><span class="text-sm font-label-bold text-on-surface">{{ pet.breed }}</span></div>
            <div class="flex justify-between"><span class="text-sm text-on-surface-variant">{{ t('pet.age') }}</span><span class="text-sm font-label-bold text-on-surface">{{ pet.age ?? '-' }}</span></div>
            <div class="flex justify-between"><span class="text-sm text-on-surface-variant">{{ t('pet.notes') }}</span><span class="text-sm font-label-bold text-on-surface">{{ pet.notes || '-' }}</span></div>
          </div>
        </section>

        <!-- Feeding Record -->
        <section class="mb-lg animate-float-up stagger-4">
          <h2 class="font-label-bold text-label-bold text-on-surface mb-3">{{ t('pet.feedingRecord') }}</h2>
          <div class="glass-card rounded-xl p-4 flex justify-between items-center">
            <div>
              <p class="text-sm font-label-bold text-on-surface">{{ t('pet.fedToday', { count: pet.feedingCount ?? 0 }) }}</p>
              <p class="text-xs text-tertiary">{{ t('pet.plannedTimes', { count: pet.feedingTotal ?? 0 }) }}</p>
            </div>
            <span class="text-sm font-label-bold text-primary">{{ (pet.feedingTotal ?? 0) > 0 ? Math.round((pet.feedingCount ?? 0) / pet.feedingTotal * 100) : 0 }}%</span>
          </div>
        </section>

        <!-- Health Records -->
        <section class="mb-lg animate-float-up stagger-5">
          <div class="flex justify-between items-center mb-3">
            <h2 class="font-label-bold text-label-bold text-on-surface">{{ t('pet.healthRecord') }}</h2>
            <span @click="router.push({ path: '/wellness' })" class="text-primary text-xs font-label-bold active:opacity-50">{{ t('pet.viewAll') }}</span>
          </div>
          <div v-if="healthRecords.length > 0" class="space-y-2">
            <div v-for="record in healthRecords" :key="record.id" class="glass-card rounded-xl p-4 flex items-center gap-3">
              <div class="w-10 h-10 rounded-full bg-primary-fixed flex items-center justify-center shrink-0">
                <span aria-hidden="true" class="material-symbols-outlined text-primary text-lg">monitor_heart</span>
              </div>
              <div class="flex-1 min-w-0">
                <p class="text-sm font-label-bold text-on-surface">{{ record.date || '-' }}</p>
                <p class="text-xs text-tertiary">{{ t('health.heartRate') }} {{ record.heartRate ?? '-' }} · {{ t('health.steps') }} {{ record.steps ?? '-' }} · {{ t('health.sleepHours') }} {{ record.sleepHours ?? '-' }}h</p>
              </div>
              <span class="text-xs font-label-bold text-primary shrink-0">{{ record.mood || t('pet.normal') }}</span>
            </div>
          </div>
          <div v-else class="glass-card rounded-xl p-6 text-center">
            <span aria-hidden="true" class="material-symbols-outlined text-3xl text-on-surface-variant opacity-30">medical_services</span>
            <p class="text-xs text-tertiary mt-2">{{ t('pet.noHealthRecords') }}</p>
          </div>
        </section>
      </template>

      <!-- Edit Modal -->
      <Teleport to="body">
        <Transition name="modal">
          <div v-if="isEditing" class="fixed inset-0 z-50 flex items-end justify-center">
            <div class="absolute inset-0 bg-black/30" @click="cancelEdit"></div>
            <div class="relative w-full max-w-lg bg-surface-container-low rounded-t-3xl overflow-hidden animate-slide-up max-h-[85vh] overflow-y-auto">
              <div class="p-5 pb-8">
                <!-- Drag Handle -->
                <div class="flex justify-center mb-3">
                  <div class="w-10 h-1 rounded-full bg-surface-variant"></div>
                </div>

                <div class="flex justify-between items-center mb-6">
                  <h2 class="font-title-sm text-title-sm text-on-surface">{{ t('pet.editPetInfo') }}</h2>
                  <button :aria-label="t('common.close')" @click="cancelEdit" class="p-2 rounded-full active:bg-surface-container-high transition-colors">
                    <span aria-hidden="true" class="material-symbols-outlined text-on-surface-variant">close</span>
                  </button>
                </div>

                <div class="flex justify-center mb-6">
                  <input ref="avatarInput" type="file" accept="image/jpeg,image/png,image/gif,image/webp" class="hidden" @change="handleFileChange" />
                  <div class="relative cursor-pointer" @click="handleAvatarClick">
                    <div class="w-24 h-24 rounded-full border-4 border-white shadow-xl overflow-hidden">
                      <img class="w-full h-full object-cover" :src="editForm.avatar || pet?.avatar" alt="" />
                    </div>
                    <div class="absolute bottom-0 right-0 bg-primary p-1.5 rounded-full text-on-primary shadow-md">
                      <span aria-hidden="true" class="material-symbols-outlined text-[16px]">{{ avatarUploading ? 'hourglass_top' : 'edit' }}</span>
                    </div>
                  </div>
                </div>

                <div class="space-y-3">
                  <div>
                    <label class="font-label-bold text-label-bold text-on-surface mb-2 block">{{ t('pet.petName') }}</label>
                    <input v-model="editForm.name" class="w-full bg-surface-container rounded-xl px-4 py-3 font-body-sm text-on-surface focus:outline-none focus:ring-2 focus:ring-primary" />
                  </div>
                  <div>
                    <label class="font-label-bold text-label-bold text-on-surface mb-2 block">{{ t('pet.breed') }}</label>
                    <input v-model="editForm.breed" class="w-full bg-surface-container rounded-xl px-4 py-3 font-body-sm text-on-surface focus:outline-none focus:ring-2 focus:ring-primary" />
                  </div>
                  <div>
                    <label class="font-label-bold text-label-bold text-on-surface mb-2 block">{{ t('pet.petType') }}</label>
                    <div class="grid grid-cols-3 gap-2">
                      <button v-for="t2 in editTypeOptions" :key="t2.id" type="button"
                        @click="editForm.type = t2.id"
                        class="py-2 rounded-xl text-xs font-label-bold transition-all"
                        :class="editForm.type === t2.id ? 'bg-primary text-on-primary' : 'bg-surface-container text-on-surface-variant'">
                        {{ t2.name }}
                      </button>
                    </div>
                  </div>
                  <div>
                    <label class="font-label-bold text-label-bold text-on-surface mb-2 block">{{ t('pet.age') }}</label>
                    <input v-model="editForm.age" class="w-full bg-surface-container rounded-xl px-4 py-3 font-body-sm text-on-surface focus:outline-none focus:ring-2 focus:ring-primary" />
                  </div>
                  <div>
                    <label class="font-label-bold text-label-bold text-on-surface mb-2 block">{{ t('pet.notes') }}</label>
                    <textarea v-model="editForm.notes" rows="2" class="w-full bg-surface-container rounded-xl px-4 py-3 font-body-sm text-on-surface focus:outline-none focus:ring-2 focus:ring-primary resize-none"></textarea>
                  </div>
                </div>

                <div class="flex gap-3 mt-8">
                  <button @click="cancelEdit" class="flex-1 py-3.5 bg-surface-container text-on-surface rounded-xl font-label-bold text-label-bold active:scale-95 transition-transform">{{ t('common.cancel') }}</button>
                  <button @click="saveEdit" class="flex-1 py-3.5 bg-primary text-on-primary rounded-xl font-label-bold text-label-bold btn-jelly shadow-md">{{ t('common.save') }}</button>
                </div>
              </div>
            </div>
          </div>
        </Transition>
      </Teleport>
    </main>
  </div>
</template>

<style scoped>
.modal-enter-active, .modal-leave-active { transition: all 0.3s ease; }
.modal-enter-from, .modal-leave-to { opacity: 0; }
</style>
