<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getAdminPromptCanary,
  saveAdminPromptCanary,
  type AdminPromptCanary,
} from '@/api/agent'

type TagType = 'primary' | 'success' | 'warning' | 'info' | 'danger'

interface CanaryForm {
  enabled: boolean
  canary_version: string
  percent: number
}

const config = ref<AdminPromptCanary | null>(null)
const loading = ref(false)
const saving = ref(false)
const loadError = ref('')
const form = reactive<CanaryForm>({
  enabled: false,
  canary_version: '',
  percent: 10,
})

const canaryVersions = computed(() =>
  (config.value?.versions ?? []).filter((item) => item !== config.value?.stable_version),
)

const sourceLabel = computed(() => {
  if (!config.value) return '未加载'
  return config.value.source === 'db' ? '数据库配置' : '环境变量兜底'
})

const sourceTag = computed<TagType>(() => {
  if (!config.value) return 'info'
  return config.value.source === 'db' ? 'success' : 'warning'
})

const rawLabel = computed(() => {
  if (!config.value) return '—'
  if (config.value.percent <= 0) return '未启用灰度（全量稳定版）'
  return `${config.value.canary_version} · ${config.value.percent}%`
})

const effectiveLabel = computed(() => {
  if (!config.value) return '—'
  return config.value.percent > 0 ? config.value.canary_version : config.value.stable_version
})

function fillForm(data: AdminPromptCanary): void {
  config.value = data
  form.enabled = data.percent > 0
  form.canary_version = data.canary_version || canaryVersions.value[0] || ''
  form.percent = data.percent > 0 ? data.percent : 10
}

async function load(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    fillForm(await getAdminPromptCanary())
  } catch (error) {
    loadError.value = (error as Error).message
  } finally {
    loading.value = false
  }
}

function validate(): string | null {
  if (!form.enabled) return null
  if (!form.canary_version) return '请选择灰度提示词版本'
  if (form.canary_version === config.value?.stable_version) return '灰度版本不能等于当前稳定版本'
  if (form.percent < 1 || form.percent > 100) return '灰度比例必须在 1–100 之间'
  return null
}

async function save(): Promise<void> {
  const problem = validate()
  if (problem) {
    ElMessage.warning(problem)
    return
  }
  saving.value = true
  try {
    const data = await saveAdminPromptCanary({
      canary_version: form.canary_version,
      percent: form.enabled ? form.percent : 0,
    })
    fillForm(data)
    ElMessage.success(
      data.percent > 0 ? '灰度配置已保存，新请求按新比例分桶' : '已关闭灰度，全部请求使用稳定版',
    )
  } catch (error) {
    ElMessage.error((error as Error).message)
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-6 animate-float-up" data-testid="prompt-canary-page">
    <div class="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
      <div>
        <div class="flex items-center gap-3">
          <h2 class="font-[Plus_Jakarta_Sans] text-2xl font-bold text-on-surface">提示词灰度</h2>
          <el-tag :type="sourceTag" effect="light">{{ sourceLabel }}</el-tag>
        </div>
        <p class="mt-2 max-w-3xl text-sm text-on-surface-variant">
          管理员动态调整提示词金丝雀版本与比例。保存后本实例立即生效，多副本在缓存 TTL
          内自动收敛，无需重启；同一用户的桶位稳定，不会在版本之间来回跳。
        </p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" />

    <div class="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(320px,1fr)]">
      <section class="glass-panel rounded-3xl p-6 depth-1">
        <div class="mb-5 flex items-center gap-2">
          <span class="h-5 w-1.5 rounded-full bg-primary" />
          <h3 class="font-[Plus_Jakarta_Sans] text-lg font-bold text-on-surface">灰度策略</h3>
        </div>

        <el-form label-position="top" @submit.prevent>
          <el-form-item label="启用灰度">
            <div class="flex items-center gap-3">
              <el-switch
                v-model="form.enabled"
                data-testid="prompt-canary-enabled"
                active-color="#6daf92"
              />
              <span class="text-sm text-on-surface-variant">
                {{ form.enabled ? '按比例把用户分到灰度版本' : '关闭灰度，全部用户使用稳定版' }}
              </span>
            </div>
          </el-form-item>

          <el-form-item label="灰度版本">
            <el-select
              v-model="form.canary_version"
              :disabled="!form.enabled || canaryVersions.length === 0"
              placeholder="选择已登记的提示词版本"
              class="w-full"
              data-testid="prompt-canary-version"
            >
              <el-option v-for="item in canaryVersions" :key="item" :label="item" :value="item" />
            </el-select>
            <p class="mt-1 text-xs text-on-surface-variant">
              只允许选择已登记且非当前稳定版的版本；稳定版
              <span class="font-mono">{{ config?.stable_version || '—' }}</span>
              始终承接剩余流量。
            </p>
          </el-form-item>

          <el-form-item label="灰度比例">
            <div class="flex w-full flex-col gap-3 sm:flex-row sm:items-center">
              <el-input-number
                v-model="form.percent"
                data-testid="prompt-canary-percent"
                :min="1"
                :max="100"
                :step="10"
                :disabled="!form.enabled"
                controls-position="right"
                class="w-full sm:w-40"
              />
              <span class="text-xs text-on-surface-variant">
                按用户 ID 哈希稳定分桶，不是随机抽样；预计约 {{ form.enabled ? form.percent : 0 }}%
                的用户命中灰度。
              </span>
            </div>
          </el-form-item>

          <div class="mt-6 flex flex-wrap gap-3">
            <el-button
              data-testid="prompt-canary-save"
              type="primary"
              :loading="saving"
              @click="save"
            >
              保存并生效
            </el-button>
          </div>
        </el-form>

        <el-alert
          v-if="canaryVersions.length === 0"
          class="mt-4"
          title="当前只有稳定版本，暂无可用于灰度的已登记版本"
          type="info"
          show-icon
          :closable="false"
        />
      </section>

      <section class="space-y-6">
        <div class="glass-panel rounded-3xl p-6 depth-1">
          <div class="mb-4 flex items-center gap-2">
            <span class="h-5 w-1.5 rounded-full bg-secondary" />
            <h3 class="font-[Plus_Jakarta_Sans] text-lg font-bold text-on-surface">当前生效</h3>
          </div>
          <dl class="space-y-3 text-sm">
            <div class="flex items-start justify-between gap-4">
              <dt class="text-on-surface-variant">生效版本</dt>
              <dd class="text-right font-mono font-medium text-on-surface">{{ effectiveLabel }}</dd>
            </div>
            <div class="flex items-start justify-between gap-4">
              <dt class="text-on-surface-variant">灰度配置</dt>
              <dd class="text-right font-medium text-on-surface">{{ rawLabel }}</dd>
            </div>
            <div class="flex items-start justify-between gap-4">
              <dt class="text-on-surface-variant">稳定版本</dt>
              <dd class="text-right font-mono font-medium text-on-surface">
                {{ config?.stable_version || '—' }}
              </dd>
            </div>
            <div class="flex items-start justify-between gap-4">
              <dt class="text-on-surface-variant">配置来源</dt>
              <dd class="text-right font-medium text-on-surface">{{ sourceLabel }}</dd>
            </div>
            <div class="flex items-start justify-between gap-4">
              <dt class="text-on-surface-variant">最近更新</dt>
              <dd class="text-right font-medium text-on-surface">{{ config?.update_time || '—' }}</dd>
            </div>
            <div class="flex items-start justify-between gap-4">
              <dt class="text-on-surface-variant">更新人</dt>
              <dd class="text-right font-medium text-on-surface">{{ config?.updated_by || '—' }}</dd>
            </div>
            <div class="flex items-start justify-between gap-4">
              <dt class="text-on-surface-variant">多副本 TTL</dt>
              <dd class="text-right font-medium text-on-surface">{{ config?.cache_ttl_s ?? '—' }} 秒</dd>
            </div>
          </dl>
        </div>

        <el-alert
          v-if="config?.error"
          :title="config.error"
          type="error"
          show-icon
          :closable="false"
        />
        <el-alert
          v-else-if="config?.warning"
          :title="config.warning"
          type="warning"
          show-icon
          :closable="false"
        />

        <div
          class="glass-panel rounded-3xl border border-white/40 p-5 text-xs leading-relaxed text-on-surface-variant depth-1"
        >
          <p class="mb-2 font-bold text-on-surface">安全与生效说明</p>
          <p>· 灰度版本必须在代码中登记且冻结哈希匹配，未知版本会失败关闭回稳定版。</p>
          <p>· 配置读取失败时保留上一次好值；从未读到过则回退环境变量。</p>
          <p>· 关闭灰度会写入比例 0，显式覆盖环境变量，避免旧配置复活。</p>
        </div>
      </section>
    </div>
  </div>
</template>
