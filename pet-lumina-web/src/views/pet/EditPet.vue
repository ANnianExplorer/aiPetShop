<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { petApi } from '@/api/pet'
import { fileApi } from '@/api/file'
import UploadTrigger from '@/components/a11y/UploadTrigger.vue'
import type { Pet } from '@/types'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const loadError = ref('')
const submitting = ref(false)

const form = ref({ name: '', breed: '', type: 'dog', age: '', notes: '', avatar: '' })
const photoPreview = ref('')
const photoInputRef = ref<HTMLInputElement | null>(null)
const photoUploading = ref(false)
const petId = computed(() => String(route.params.id || ''))
const detailPath = computed(() => `/pet/${petId.value}`)

const errorMessage = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback

const typeLabel = computed(() => ({ dog: '狗狗', cat: '猫咪', other: '其他' }[form.value.type] || '-'))

const triggerPhotoUpload = () => { photoInputRef.value?.click() }

const onPhotoChange = async (e: Event) => {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (file.size > 5 * 1024 * 1024) { ElMessage.warning('图片大小不能超过5MB'); return }
  photoPreview.value = URL.createObjectURL(file)
  photoUploading.value = true
  try {
    form.value.avatar = await fileApi.uploadImage(file, 'pet/image')
    ElMessage.success('照片上传成功')
  } catch { photoPreview.value = '' } finally { photoUploading.value = false; input.value = '' }
}

const loadPet = async () => {
  loading.value = true
  loadError.value = ''
  try {
    // 请求拦截器已把 { code, data } 解包成 data，但 axios 类型仍声明为 AxiosResponse
    const res = (await petApi.getDetail(petId.value)) as unknown as Pet | null
    if (!res) throw new Error('未找到该宠物信息')
    form.value = { name: res.name || '', breed: res.breed || '', type: res.type || 'dog', age: res.age || '', notes: res.notes || '', avatar: res.avatar || '' }
  } catch (e) {
    console.error(e)
    loadError.value = errorMessage(e, '加载宠物信息失败')
  } finally { loading.value = false }
}

onMounted(loadPet)

const handleSubmit = async () => {
  if (!form.value.name || !form.value.breed) { ElMessage.warning('请填写宠物名称和品种'); return }
  if (submitting.value) return
  submitting.value = true
  try {
    await petApi.edit({ id: petId.value, ...form.value })
    ElMessage.success('宠物信息已更新')
    router.push(detailPath.value)
  } catch (e) { ElMessage.error(errorMessage(e, '更新失败')) } finally { submitting.value = false }
}
</script>

<template>
  <div v-loading="loading" class="space-y-6 animate-float-up">
    <!-- Header -->
    <div class="flex items-center justify-between">
      <button type="button" class="flex items-center gap-2 px-5 py-2.5 rounded-full glass-panel text-primary text-xs font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest hover:scale-105 transition-transform group" @click="router.push(detailPath)">
        <span aria-hidden="true" class="material-symbols-outlined text-xl group-hover:-translate-x-1 transition-transform">arrow_back</span>
        返回详情
      </button>
    </div>

    <div v-if="loadError" role="alert" class="glass-panel-deep rounded-[32px] p-10 depth-2 flex flex-col items-center gap-4 text-center">
      <span aria-hidden="true" class="material-symbols-outlined text-5xl text-error">error_outline</span>
      <p class="font-bold text-on-surface">无法加载宠物信息：{{ loadError }}</p>
      <div class="flex gap-3">
        <button type="button" class="px-6 py-2.5 rounded-xl bg-primary text-white text-xs font-semibold" @click="loadPet">重新加载</button>
        <button type="button" class="px-6 py-2.5 rounded-xl glass-panel text-xs font-semibold" @click="router.push('/pet')">返回宠物列表</button>
      </div>
    </div>

    <div v-else class="grid grid-cols-12 gap-8">
      <!-- Left: Preview -->
      <div class="col-span-12 lg:col-span-4">
        <div class="glass-panel-deep rounded-[32px] overflow-hidden depth-3 sticky top-24">
          <div class="h-48 relative overflow-hidden">
            <img v-if="photoPreview || form.avatar" :src="photoPreview || form.avatar" :alt="form.name ? `${form.name}的照片` : '宠物照片预览'" class="w-full h-full object-cover" />
            <div v-else class="w-full h-full bg-gradient-to-br from-primary-container/30 to-primary/10 flex items-center justify-center">
              <span aria-hidden="true" class="material-symbols-outlined text-white/20" style="font-size: 80px">pets</span>
            </div>
            <div class="absolute inset-0 bg-gradient-to-t from-black/40 to-transparent" />
            <div class="absolute bottom-4 left-4 text-white">
              <p class="font-[Plus_Jakarta_Sans] text-xl font-bold drop-shadow-lg">{{ form.name || '宠物名称' }}</p>
              <p class="text-white/80 text-sm">{{ form.breed || '品种' }} · {{ typeLabel }}</p>
            </div>
          </div>
          <div class="p-6 space-y-3">
            <div class="flex justify-between text-sm">
              <span class="text-slate-500">年龄</span>
              <span class="font-bold text-on-surface">{{ form.age || '-' }}</span>
            </div>
            <div class="flex justify-between text-sm">
              <span class="text-slate-500">类型</span>
              <span class="font-bold text-on-surface">{{ typeLabel }}</span>
            </div>
            <div class="pt-3 border-t border-white/20">
              <p class="text-xs text-slate-400">备注</p>
              <p class="text-sm text-on-surface-variant mt-1">{{ form.notes || '暂无备注' }}</p>
            </div>
          </div>
        </div>
      </div>

      <!-- Right: Form -->
      <div class="col-span-12 lg:col-span-8">
        <div class="glass-panel-deep rounded-[32px] p-10 depth-2">
          <h2 class="font-[Plus_Jakarta_Sans] text-2xl font-bold text-primary mb-2">编辑宠物信息</h2>
          <p class="text-sm text-on-surface-variant mb-8">修改宠物的基本资料与健康档案</p>

          <form class="space-y-8" @submit.prevent="handleSubmit">
            <!-- Photo -->
            <div class="flex items-center gap-6">
              <input ref="photoInputRef" type="file" accept="image/jpeg,image/png,image/gif,image/webp" class="hidden" @change="onPhotoChange" />
              <UploadTrigger
                label="更换宠物照片"
                class="relative group cursor-pointer rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2"
                :aria-busy="photoUploading"
                @click="triggerPhotoUpload"
              >
                <span class="block w-24 h-24 rounded-2xl overflow-hidden glass-panel border-2 border-white/40">
                  <img v-if="photoPreview || form.avatar" :src="photoPreview || form.avatar" :alt="form.name ? `${form.name}的照片` : '宠物照片预览'" class="w-full h-full object-cover" />
                  <span v-else class="w-full h-full flex items-center justify-center"><span aria-hidden="true" class="material-symbols-outlined text-3xl text-on-surface-variant/50">add_a_photo</span></span>
                </span>
                <span aria-hidden="true" class="absolute -bottom-1 -right-1 w-7 h-7 bg-primary rounded-full flex items-center justify-center shadow-md">
                  <span class="material-symbols-outlined text-white text-sm">edit</span>
                </span>
              </UploadTrigger>
              <div>
                <p class="text-sm font-bold text-on-surface">更换宠物照片</p>
                <p class="text-xs text-slate-400">支持 JPG, PNG, WebP (最大 5MB)</p>
                <p v-if="photoUploading" role="status" class="text-xs text-primary mt-1">上传中...</p>
              </div>
            </div>

            <!-- Basic Info -->
            <div>
              <div class="flex items-center gap-2 mb-4">
                <span aria-hidden="true" class="material-symbols-outlined text-primary text-lg">pets</span>
                <h3 class="font-[Plus_Jakarta_Sans] font-bold text-on-surface">基本信息</h3>
              </div>
              <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div class="space-y-2">
                  <label for="pet-edit-name" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest">宠物名称 *</label>
                  <div class="relative">
                    <span aria-hidden="true" class="absolute left-4 top-1/2 -translate-y-1/2 material-symbols-outlined text-slate-400">pets</span>
                    <input id="pet-edit-name" v-model="form.name" class="glass-input w-full pl-12 pr-4 py-3 rounded-xl text-sm" />
                  </div>
                </div>
                <div class="space-y-2">
                  <label for="pet-edit-breed" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest">品种 *</label>
                  <input id="pet-edit-breed" v-model="form.breed" class="glass-input w-full rounded-xl px-4 py-3 text-sm" />
                </div>
                <div class="space-y-2">
                  <label for="pet-edit-age" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest">年龄</label>
                  <input id="pet-edit-age" v-model="form.age" class="glass-input w-full rounded-xl px-4 py-3 text-sm" placeholder="例如：3岁" />
                </div>
                <div class="space-y-2">
                  <span id="pet-edit-type-label" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest">宠物类型</span>
                  <div role="radiogroup" aria-labelledby="pet-edit-type-label" class="flex p-1 bg-white/20 rounded-xl border border-white/10">
                    <label class="flex-1 cursor-pointer"><input v-model="form.type" value="dog" class="sr-only peer" type="radio" name="type" /><span class="block text-center py-2.5 rounded-lg cursor-pointer transition-all peer-checked:bg-primary-container peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-primary peer-focus-visible:ring-offset-2 text-xs font-[Plus_Jakarta_Sans] font-semibold text-on-surface-variant">狗狗</span></label>
                    <label class="flex-1 cursor-pointer"><input v-model="form.type" value="cat" class="sr-only peer" type="radio" name="type" /><span class="block text-center py-2.5 rounded-lg cursor-pointer transition-all peer-checked:bg-primary-container peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-primary peer-focus-visible:ring-offset-2 text-xs font-[Plus_Jakarta_Sans] font-semibold text-on-surface-variant">猫咪</span></label>
                    <label class="flex-1 cursor-pointer"><input v-model="form.type" value="other" class="sr-only peer" type="radio" name="type" /><span class="block text-center py-2.5 rounded-lg cursor-pointer transition-all peer-checked:bg-primary-container peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-primary peer-focus-visible:ring-offset-2 text-xs font-[Plus_Jakarta_Sans] font-semibold text-on-surface-variant">其他</span></label>
                  </div>
                </div>
              </div>
            </div>

            <!-- Health Notes -->
            <div>
              <div class="flex items-center gap-2 mb-4">
                <span aria-hidden="true" class="material-symbols-outlined text-primary text-lg">medical_information</span>
                <h3 class="font-[Plus_Jakarta_Sans] font-bold text-on-surface">健康档案</h3>
              </div>
              <div class="space-y-2">
                <label for="pet-edit-notes" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest">健康状况描述</label>
                <textarea id="pet-edit-notes" v-model="form.notes" class="glass-input w-full rounded-xl px-4 py-3 text-sm resize-none" rows="4" placeholder="描述过敏、近期疫苗接种、特殊护理需求等..." />
              </div>
            </div>

            <!-- Actions -->
            <div class="flex items-center justify-end gap-4 pt-4">
              <button class="px-8 py-3 rounded-xl text-xs font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest text-on-surface-variant hover:bg-white/30 transition-all" type="button" @click="router.push(detailPath)">取消</button>
              <button class="px-10 py-3 bg-primary text-white rounded-xl text-xs font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest shadow-[0_10px_20px_-5px_rgba(38,106,81,0.4)] hover:scale-105 active:scale-95 transition-all duration-300 flex items-center gap-2 btn-jelly disabled:opacity-60 disabled:cursor-not-allowed disabled:hover:scale-100" type="submit" :disabled="submitting || loading" :aria-busy="submitting">
                <span aria-hidden="true" class="material-symbols-outlined text-lg">save</span>
                {{ submitting ? '保存中…' : '保存修改' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  </div>
</template>
