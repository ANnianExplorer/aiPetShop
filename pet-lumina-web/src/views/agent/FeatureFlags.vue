<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  deleteAdminFeatureFlag,
  getAdminFeatureFlags,
  saveAdminFeatureFlag,
  type AdminFeatureFlag,
  type AdminFeatureFlagList,
  type AdminFeatureFlagPayload,
} from '@/api/agent'

type TagType = 'primary' | 'success' | 'warning' | 'info' | 'danger'

interface FlagForm {
  key: string
  enabled: boolean
  percent: number
  channels: string
  regions: string
  devices: string
  description: string
}

interface ValidatedFlag {
  key: string
  payload: AdminFeatureFlagPayload
}

const KEY_PATTERN = /^[a-z][a-z0-9_.-]{0,63}$/
const SELECTOR_PATTERN = /^[a-z0-9][a-z0-9_.:-]{0,31}$/
const MAX_SELECTORS = 16
const MAX_DESCRIPTION = 200

function emptyForm(): FlagForm {
  return {
    key: '',
    enabled: false,
    percent: 10,
    channels: '',
    regions: '',
    devices: '',
    description: '',
  }
}

const list = ref<AdminFeatureFlagList | null>(null)
const loading = ref(false)
const saving = ref(false)
const deletingKey = ref<string | null>(null)
const loadError = ref('')
const editingKey = ref<string | null>(null)
const form = reactive<FlagForm>(emptyForm())

const flags = computed(() => list.value?.flags ?? [])
const editing = computed(() => editingKey.value !== null)

const sourceLabel = computed(() => {
  if (!list.value) return '未加载'
  switch (list.value.source) {
    case 'db':
      return '数据库配置'
    case 'file':
      return '文件存储'
    case 'unavailable':
      return '不可用（失败关闭）'
    default:
      return list.value.source || '未知来源'
  }
})

const sourceTag = computed<TagType>(() => {
  if (!list.value) return 'info'
  return list.value.source === 'db' || list.value.source === 'file' ? 'success' : 'warning'
})

function parseSelectors(raw: string, label: string): string[] | string {
  const tokens = raw
    .split(/[\s,，]+/)
    .map(item => item.trim().toLowerCase())
    .filter(Boolean)
  const unique: string[] = []
  for (const token of tokens) {
    if (!SELECTOR_PATTERN.test(token)) {
      return `${label}选择器「${token}」不合法：仅允许 a-z、0-9 和 _ . : -，且以字母或数字开头（最长 32）`
    }
    if (!unique.includes(token)) unique.push(token)
  }
  if (unique.length > MAX_SELECTORS) {
    return `${label}最多配置 ${MAX_SELECTORS} 个选择器`
  }
  return unique
}

function formatSelectors(items: string[]): string {
  return items.length > 0 ? items.join(', ') : '不限'
}

function formatTime(value: string | null): string {
  return value || '—'
}

function validateAndNormalize(): ValidatedFlag | string {
  const key = (editingKey.value ?? form.key).trim().toLowerCase()
  if (!KEY_PATTERN.test(key)) {
    return '开关 key 必须以小写字母开头，仅允许 a-z、0-9、_、.、-，最长 64 个字符'
  }
  const percent = Number(form.percent)
  if (!Number.isInteger(percent) || percent < 0 || percent > 100) {
    return '放量比例必须为 0–100 的整数'
  }
  const description = form.description.trim()
  if (description.length > MAX_DESCRIPTION) {
    return `说明不能超过 ${MAX_DESCRIPTION} 个字符`
  }
  const channels = parseSelectors(form.channels, '渠道')
  if (typeof channels === 'string') return channels
  const regions = parseSelectors(form.regions, '地域')
  if (typeof regions === 'string') return regions
  const devices = parseSelectors(form.devices, '设备')
  if (typeof devices === 'string') return devices
  return {
    key,
    payload: {
      enabled: form.enabled,
      percent,
      channels,
      regions,
      devices,
      description,
    },
  }
}

async function load(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    list.value = await getAdminFeatureFlags()
  } catch (error) {
    list.value = null
    loadError.value = (error as Error).message
  } finally {
    loading.value = false
  }
}

function resetForm(): void {
  editingKey.value = null
  Object.assign(form, emptyForm())
}

function startEdit(flag: AdminFeatureFlag): void {
  editingKey.value = flag.key
  Object.assign(form, {
    key: flag.key,
    enabled: flag.enabled,
    percent: flag.percent,
    channels: flag.channels.join(', '),
    regions: flag.regions.join(', '),
    devices: flag.devices.join(', '),
    description: flag.description,
  })
}

async function save(): Promise<void> {
  const validated = validateAndNormalize()
  if (typeof validated === 'string') {
    ElMessage.warning(validated)
    return
  }
  saving.value = true
  try {
    const saved = await saveAdminFeatureFlag(validated.key, validated.payload)
    ElMessage.success(editing.value ? `已更新功能开关「${saved.key}」` : `已创建功能开关「${saved.key}」`)
    resetForm()
    await load()
  } catch (error) {
    ElMessage.error((error as Error).message)
  } finally {
    saving.value = false
  }
}

async function remove(flag: AdminFeatureFlag): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `确认删除功能开关「${flag.key}」？删除后 App 端下一次拉取立即按关闭处理，受控入口会被隐藏。`,
      '删除功能开关',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  deletingKey.value = flag.key
  try {
    await deleteAdminFeatureFlag(flag.key)
    ElMessage.success(`已删除功能开关「${flag.key}」`)
    if (editingKey.value === flag.key) resetForm()
    await load()
  } catch (error) {
    ElMessage.error((error as Error).message)
  } finally {
    deletingKey.value = null
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-6 animate-float-up" data-testid="feature-flags-page">
    <div class="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
      <div>
        <div class="flex items-center gap-3">
          <h2 class="font-[Plus_Jakarta_Sans] text-2xl font-bold text-on-surface">功能开关</h2>
          <el-tag :type="sourceTag" effect="light">{{ sourceLabel }}</el-tag>
        </div>
        <p class="mt-2 max-w-3xl text-sm text-on-surface-variant">
          按渠道 / 地域 / 设备定向 + 用户稳定分桶放量。未知开关、拉取失败或关闭时 App
          一律按关闭处理（fail-closed）。当前 App 消费 key：
          <span class="font-mono">app.memory_entry</span>（控制「我的记忆」入口与路由）。
        </p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" />
    <el-alert
      v-if="list?.error"
      :title="`开关存储异常：${list.error}`"
      type="warning"
      show-icon
      :closable="false"
    />

    <div class="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,370px)_minmax(0,1fr)]">
      <section class="glass-panel rounded-3xl p-6 depth-1">
        <div class="mb-5 flex items-center gap-2">
          <span class="h-5 w-1.5 rounded-full bg-primary" />
          <h3 class="font-[Plus_Jakarta_Sans] text-lg font-bold text-on-surface">
            {{ editing ? `编辑开关 · ${editingKey}` : '新建开关' }}
          </h3>
        </div>

        <el-form label-position="top" @submit.prevent="save">
          <el-form-item label="开关 key">
            <el-input
              v-model="form.key"
              data-testid="feature-flag-key"
              :disabled="editing"
              placeholder="例如 app.memory_entry"
            />
            <p class="mt-1 text-xs text-on-surface-variant">
              小写字母开头，仅允许 a-z、0-9、_、.、-，最长 64；编辑时不可改名。
            </p>
          </el-form-item>

          <el-form-item label="启用总开关">
            <div class="flex items-center gap-3">
              <el-switch
                v-model="form.enabled"
                data-testid="feature-flag-enabled"
                active-color="#6daf92"
              />
              <span class="text-sm text-on-surface-variant">
                {{ form.enabled ? '启用；仍受下方比例与定向清单约束' : '关闭；所有用户求值恒为 false' }}
              </span>
            </div>
          </el-form-item>

          <el-form-item label="放量比例（%）">
            <div class="flex w-full flex-col gap-3 sm:flex-row sm:items-center">
              <el-input-number
                v-model="form.percent"
                data-testid="feature-flag-percent"
                :min="0"
                :max="100"
                :step="10"
                :precision="0"
                controls-position="right"
                class="w-full sm:w-40"
              />
              <span class="text-xs text-on-surface-variant">
                按 sha256("key:user_id") % 100 &lt; 比例稳定分桶；0 关闭，100 全量。
              </span>
            </div>
          </el-form-item>

          <el-form-item label="渠道清单（channels）">
            <el-input
              v-model="form.channels"
              data-testid="feature-flag-channels"
              placeholder="留空不限；例如 app, web"
            />
          </el-form-item>

          <el-form-item label="地域清单（regions）">
            <el-input
              v-model="form.regions"
              data-testid="feature-flag-regions"
              placeholder="留空不限；例如 zh-cn"
            />
          </el-form-item>

          <el-form-item label="设备清单（devices）">
            <el-input
              v-model="form.devices"
              data-testid="feature-flag-devices"
              placeholder="留空不限；例如 mobile, desktop"
            />
          </el-form-item>

          <el-form-item label="说明">
            <el-input
              v-model="form.description"
              data-testid="feature-flag-description"
              type="textarea"
              :rows="2"
              maxlength="200"
              show-word-limit
              placeholder="这条开关控制什么、上线/回滚注意事项"
            />
          </el-form-item>

          <div class="mb-5 rounded-2xl bg-surface-container/60 p-4 text-xs leading-relaxed text-on-surface-variant">
            App 上报上下文口径：channel=<span class="font-mono">app</span>；region=
            <span class="font-mono">navigator.language</span> 小写（如
            <span class="font-mono">zh-cn</span>）；device=粗指针
            <span class="font-mono">mobile</span> / 其余
            <span class="font-mono">desktop</span>。清单留空 = 不限；非空时上下文必须命中。
            新增或修改后新的请求立即生效，其他副本在缓存 TTL 内收敛。
          </div>

          <div class="mt-6 flex flex-wrap gap-3">
            <el-button
              data-testid="feature-flag-save"
              type="primary"
              :loading="saving"
              @click="save"
            >
              {{ editing ? '保存修改' : '创建开关' }}
            </el-button>
            <el-button
              data-testid="feature-flag-reset"
              :disabled="saving"
              @click="resetForm"
            >
              {{ editing ? '取消编辑' : '重置表单' }}
            </el-button>
          </div>
        </el-form>
      </section>

      <section class="glass-panel rounded-3xl p-6 depth-1">
        <div class="mb-4 flex items-center justify-between gap-3">
          <div class="flex items-center gap-2">
            <span class="h-5 w-1.5 rounded-full bg-secondary" />
            <h3 class="font-[Plus_Jakarta_Sans] text-lg font-bold text-on-surface">已配置开关</h3>
          </div>
          <span class="text-xs text-on-surface-variant">共 {{ flags.length }} 条</span>
        </div>

        <el-table
          v-loading="loading"
          :data="flags"
          data-testid="feature-flag-table"
          row-key="key"
          row-class-name="feature-flag-row"
          empty-text="暂无功能开关，左侧创建第一条后 App 可按 key 消费"
        >
          <el-table-column label="开关" min-width="170">
            <template #default="{ row }">
              <div class="font-mono text-sm font-semibold text-on-surface">{{ row.key }}</div>
              <div class="mt-1 text-xs text-on-surface-variant">{{ row.description || '—' }}</div>
            </template>
          </el-table-column>

          <el-table-column label="状态" min-width="110">
            <template #default="{ row }">
              <div class="flex flex-col items-start gap-1">
                <el-tag :type="row.enabled ? 'success' : 'info'" effect="light">
                  {{ row.enabled ? '启用' : '停用' }}
                </el-tag>
                <span class="font-mono text-xs text-on-surface-variant">
                  {{ row.enabled ? row.percent : 0 }}%
                </span>
              </div>
            </template>
          </el-table-column>

          <el-table-column label="定向（空 = 不限）" min-width="170">
            <template #default="{ row }">
              <div class="space-y-1 text-xs leading-relaxed text-on-surface-variant">
                <div><span class="font-medium text-on-surface">渠道：</span>{{ formatSelectors(row.channels) }}</div>
                <div><span class="font-medium text-on-surface">地域：</span>{{ formatSelectors(row.regions) }}</div>
                <div><span class="font-medium text-on-surface">设备：</span>{{ formatSelectors(row.devices) }}</div>
              </div>
            </template>
          </el-table-column>

          <el-table-column label="更新" min-width="130">
            <template #default="{ row }">
              <div class="text-xs text-on-surface-variant">
                <div>{{ row.updated_by || '—' }}</div>
                <div class="mt-1 font-mono">{{ formatTime(row.update_time) }}</div>
              </div>
            </template>
          </el-table-column>

          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <div class="flex items-center gap-2">
                <el-button link type="primary" data-testid="feature-flag-edit" @click="startEdit(row)">
                  编辑
                </el-button>
                <el-button
                  link
                  type="danger"
                  data-testid="feature-flag-delete"
                  :loading="deletingKey === row.key"
                  @click="remove(row)"
                >
                  删除
                </el-button>
              </div>
            </template>
          </el-table-column>
        </el-table>
      </section>
    </div>
  </div>
</template>
