<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fileApi } from '@/api/file'
import { userApi } from '@/api/user'
import type { Pet, Post, User } from '@/types'

type UserDetail = User & { user?: User; pets?: Pet[]; posts?: Post[] }

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const submitting = ref(false)
const loadError = ref('')

const errorMessage = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback

const form = ref({
  id: '' as string,
  nickname: '',
  phone: '',
  email: '',
  role: 'user' as 'user' | 'admin',
  status: true,
})

const avatarUrl = ref('')
const avatarPreview = ref('')
const avatarInputRef = ref<HTMLInputElement | null>(null)
const avatarUploading = ref(false)

const triggerAvatarUpload = () => { avatarInputRef.value?.click() }

const onAvatarChange = async (e: Event) => {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (file.size > 5 * 1024 * 1024) { ElMessage.warning('图片大小不能超过5MB'); return }
  avatarPreview.value = URL.createObjectURL(file)
  avatarUploading.value = true
  try { avatarUrl.value = await fileApi.uploadImage(file); ElMessage.success('头像上传成功') } catch { avatarPreview.value = '' } finally { avatarUploading.value = false; input.value = '' }
}

const loadUser = async () => {
  const id = String(route.params.id || '')
  if (!id) {
    ElMessage.error('缺少用户 ID')
    router.replace('/user')
    return
  }
  loading.value = true
  loadError.value = ''
  try {
    // 请求拦截器已把 { code, data } 解包成 data，但 axios 类型仍声明为 AxiosResponse
    const detail = (await userApi.getDetail(id)) as unknown as UserDetail | null
    // /admin/user/get/vo 返回 { user, pets, posts }，这里只取用户主体
    const user = (detail?.user ?? detail ?? {}) as User
    form.value = {
      id: String(user.id ?? id),
      nickname: user.nickname || '',
      phone: user.phone || '',
      email: user.email || '',
      role: user.role === 'admin' ? 'admin' : 'user',
      status: user.status !== 0,
    }
    avatarUrl.value = user.avatar || ''
  } catch (e) {
    console.error(e)
    loadError.value = errorMessage(e, '加载用户失败')
    ElMessage.error(loadError.value)
  } finally {
    loading.value = false
  }
}

onMounted(loadUser)

const handleSubmit = async () => {
  if (!form.value.nickname.trim() || !form.value.phone.trim()) {
    ElMessage.warning('昵称和手机号不能为空')
    return
  }
  if (!/^1\d{10}$/.test(form.value.phone.trim())) {
    ElMessage.warning('手机号格式不正确')
    return
  }
  submitting.value = true
  try {
    await userApi.update({
      id: form.value.id,
      nickname: form.value.nickname.trim(),
      phone: form.value.phone.trim(),
      email: form.value.email.trim(),
      role: form.value.role,
      status: form.value.status ? 1 : 0,
      avatar: avatarUrl.value || undefined,
    })
    ElMessage.success('用户信息已更新')
    router.push('/user')
  } catch (e) {
    ElMessage.error(errorMessage(e, '更新失败'))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="space-y-8 animate-float-up">
    <!-- Back Button -->
    <div class="flex items-center justify-between">
      <button
        class="flex items-center gap-2 px-5 py-2.5 rounded-full glass-panel text-primary text-xs font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest hover:scale-105 transition-transform duration-300 group"
        @click="router.push('/user')"
      >
        <span aria-hidden="true" class="material-symbols-outlined text-xl group-hover:-translate-x-1 transition-transform">arrow_back</span>
        返回列表
      </button>
    </div>

    <!-- Edit Form -->
    <div class="flex items-start justify-center pt-8">
      <section class="glass-panel-deep w-full max-w-2xl rounded-3xl p-10 depth-3 relative overflow-hidden">
        <!-- Decorative Background -->
        <div class="absolute -top-24 -right-24 w-64 h-64 bg-primary-container/10 rounded-full blur-3xl" />

        <div class="relative z-10">
          <!-- Title -->
          <div class="mb-10 text-center">
            <h2 class="font-[Plus_Jakarta_Sans] text-2xl font-bold text-primary mb-2">编辑用户信息</h2>
            <p class="text-sm text-on-surface-variant">管理用户权限、个人资料及账户状态</p>
          </div>

          <div v-if="loadError" role="alert" class="flex flex-col items-center gap-4 py-10 text-center">
            <span aria-hidden="true" class="material-symbols-outlined text-5xl text-error">error_outline</span>
            <p class="font-bold text-on-surface">无法加载用户信息：{{ loadError }}</p>
            <div class="flex gap-3">
              <button type="button" class="px-6 py-2.5 rounded-xl bg-primary text-white text-xs font-semibold" @click="loadUser">重新加载</button>
              <button type="button" class="px-6 py-2.5 rounded-xl glass-panel text-xs font-semibold" @click="router.push('/user')">返回用户列表</button>
            </div>
          </div>

          <form v-else class="space-y-8" @submit.prevent="handleSubmit">
            <!-- Avatar Section -->
            <div class="flex flex-col items-center gap-4 mb-10">
              <input ref="avatarInputRef" type="file" accept="image/jpeg,image/png,image/gif,image/webp" class="hidden" @change="onAvatarChange" />
              <div class="relative group">
                <div class="w-32 h-32 rounded-full border-4 border-white/50 shadow-xl overflow-hidden glass-panel">
                  <div v-if="!avatarPreview && !avatarUrl" class="w-full h-full bg-gradient-to-br from-primary-container to-primary flex items-center justify-center text-white text-4xl font-bold font-[Plus_Jakarta_Sans]">
                    {{ (form.nickname || '?').charAt(0) }}
                  </div>
                  <img v-else :src="avatarPreview || avatarUrl" :alt="form.nickname ? `${form.nickname}的头像` : '用户头像'" class="w-full h-full object-cover" />
                </div>
                <button type="button" aria-label="更换头像" :aria-busy="avatarUploading" @click="triggerAvatarUpload" class="absolute bottom-0 right-0 w-10 h-10 bg-primary text-white rounded-full flex items-center justify-center cursor-pointer shadow-lg hover:scale-110 transition-transform">
                  <span aria-hidden="true" class="material-symbols-outlined text-xl">photo_camera</span>
                </button>
              </div>
              <span role="status" class="text-xs font-[Plus_Jakarta_Sans] font-semibold text-primary">
                {{ avatarUploading ? '上传中...' : '点击图标修改头像' }}
              </span>
            </div>

            <!-- Input Grid -->
            <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div class="space-y-2">
                <label for="edit-user-nickname" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest ml-1">昵称</label>
                <div class="relative">
                  <span aria-hidden="true" class="absolute left-4 top-1/2 -translate-y-1/2 material-symbols-outlined text-slate-400">person</span>
                  <input id="edit-user-nickname" v-model="form.nickname" class="glass-input w-full pl-12 pr-4 py-3 rounded-xl text-sm" type="text" />
                </div>
              </div>
              <div class="space-y-2">
                <label for="edit-user-phone" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest ml-1">手机号</label>
                <div class="relative">
                  <span aria-hidden="true" class="absolute left-4 top-1/2 -translate-y-1/2 material-symbols-outlined text-slate-400">smartphone</span>
                  <input id="edit-user-phone" v-model="form.phone" class="glass-input w-full pl-12 pr-4 py-3 rounded-xl text-sm" type="tel" />
                </div>
              </div>
              <div class="space-y-2">
                <label for="edit-user-email" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest ml-1">电子邮箱</label>
                <div class="relative">
                  <span aria-hidden="true" class="absolute left-4 top-1/2 -translate-y-1/2 material-symbols-outlined text-slate-400">mail</span>
                  <input id="edit-user-email" v-model="form.email" class="glass-input w-full pl-12 pr-4 py-3 rounded-xl text-sm" type="email" />
                </div>
              </div>
              <div class="space-y-2">
                <label for="edit-user-role" class="text-xs text-on-surface-variant font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest ml-1">系统角色</label>
                <el-select id="edit-user-role" v-model="form.role" aria-label="系统角色" style="width: 100%">
                  <el-option label="普通用户" value="user" />
                  <el-option label="系统管理员" value="admin" />
                </el-select>
              </div>
            </div>

            <!-- Status Toggle -->
            <div class="glass-panel p-6 rounded-2xl flex items-center justify-between border-white/10 bg-white/10">
              <div class="flex items-center gap-4">
                <div class="w-12 h-12 rounded-full bg-secondary-container/30 flex items-center justify-center">
                  <span aria-hidden="true" class="material-symbols-outlined text-secondary glow-icon">verified_user</span>
                </div>
                <div>
                  <p class="font-bold text-on-surface">账户状态</p>
                  <p class="text-xs text-on-surface-variant">切换用户访问系统的权限</p>
                </div>
              </div>
              <div class="flex items-center gap-3">
                <span class="text-xs font-[Plus_Jakarta_Sans] font-semibold text-slate-500">禁用</span>
                <el-switch v-model="form.status" aria-label="账户状态" active-color="#6daf92" />
                <span class="text-xs font-[Plus_Jakarta_Sans] font-semibold text-primary font-bold">正常</span>
              </div>
            </div>

            <!-- Form Actions -->
            <div class="flex items-center justify-end gap-4 pt-6">
              <button
                class="px-8 py-3 rounded-xl text-xs font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest text-on-surface-variant hover:bg-white/30 transition-all"
                type="button"
                @click="router.push('/user')"
              >
                取消
              </button>
              <button
                class="px-10 py-3 bg-primary text-white rounded-xl text-xs font-[Plus_Jakarta_Sans] font-semibold uppercase tracking-widest shadow-[0_10px_20px_-5px_rgba(38,106,81,0.4)] hover:scale-105 active:scale-95 transition-all duration-300 flex items-center gap-2 btn-jelly disabled:opacity-60 disabled:cursor-not-allowed"
                type="submit"
                :disabled="submitting || loading"
              >
                <span aria-hidden="true" class="material-symbols-outlined text-lg">save</span>
                {{ submitting ? '保存中…' : '保存修改' }}
              </button>
            </div>
          </form>
        </div>
      </section>
    </div>
  </div>
</template>
