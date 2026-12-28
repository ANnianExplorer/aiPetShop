<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  getAdminMemory,
  getAdminSessionDetail,
  type AdminMemory,
  type AdminSessionDetail,
} from '@/api/agent'

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const errorText = ref('')
const detail = ref<AdminSessionDetail | null>(null)
const memory = ref<AdminMemory | null>(null)

const sessionId = computed(() => String(route.params.id || ''))
const isMissing = computed(() => !loading.value && !errorText.value && !detail.value)

const totalTokens = computed(() =>
  (detail.value?.runs || []).reduce((sum, run) => sum + run.total_tokens, 0),
)

function roleLabel(role: string): string {
  if (role === 'user') return '用户'
  if (role === 'assistant') return 'Lumina'
  return role
}

function statusType(status: string): 'success' | 'danger' | 'warning' | 'info' {
  if (status === 'succeeded') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'running') return 'warning'
  return 'info'
}

async function load() {
  loading.value = true
  errorText.value = ''
  detail.value = null
  try {
    detail.value = await getAdminSessionDetail(sessionId.value)
    try {
      memory.value = await getAdminMemory(
        detail.value.session.user_id,
        detail.value.session.pet_id,
      )
    } catch {
      // 记忆是附加信息，取不到不影响看对话
      memory.value = null
    }
  } catch (error) {
    errorText.value = error instanceof Error && error.message ? error.message : '加载会话详情失败'
    ElMessage.error(errorText.value)
  } finally {
    loading.value = false
  }
}

function goBack() {
  router.push('/agent/sessions')
}

onMounted(load)
</script>

<template>
  <div class="space-y-6" data-testid="admin-session-detail">
    <div class="flex items-center gap-4">
      <el-button circle aria-label="返回会话列表" @click="goBack">
        <span aria-hidden="true" class="material-symbols-outlined">arrow_back</span>
      </el-button>
      <div>
        <h2 class="font-[Plus_Jakarta_Sans] text-2xl font-bold text-primary">会话详情</h2>
        <p class="text-sm text-on-surface-variant break-all">{{ sessionId }}</p>
      </div>
    </div>

    <el-alert v-if="errorText" :title="errorText" type="error" :closable="false" show-icon />
    <div
      v-if="errorText && !loading && !detail"
      data-testid="admin-session-error-actions"
      class="glass-panel rounded-2xl p-8 flex flex-col items-center gap-4 text-center"
    >
      <p class="font-bold text-on-surface">无法加载会话 {{ sessionId }}</p>
      <div class="flex gap-3">
        <el-button type="primary" @click="load">重新加载</el-button>
        <el-button @click="goBack">返回会话列表</el-button>
      </div>
    </div>

    <div v-loading="loading" class="space-y-6">
      <template v-if="detail">
        <dl class="glass-panel rounded-2xl p-6 grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <dt class="text-xs text-on-surface-variant mb-1">用户 ID</dt>
            <dd class="font-bold">{{ detail.session.user_id }}</dd>
          </div>
          <div>
            <dt class="text-xs text-on-surface-variant mb-1">宠物 ID</dt>
            <dd class="font-bold">{{ detail.session.pet_id || '未指定' }}</dd>
          </div>
          <div>
            <dt class="text-xs text-on-surface-variant mb-1">消息数</dt>
            <dd class="font-bold">{{ detail.session.message_count }}</dd>
          </div>
          <div>
            <dt class="text-xs text-on-surface-variant mb-1">累计 token</dt>
            <dd class="font-bold">{{ totalTokens.toLocaleString() }}</dd>
          </div>
        </dl>

        <div class="grid grid-cols-1 xl:grid-cols-2 gap-6">
          <!-- 对话流 -->
          <div class="glass-panel rounded-2xl p-6">
            <h3 class="font-bold text-lg mb-4 flex items-center gap-2">
              <span aria-hidden="true" class="material-symbols-outlined text-primary">chat</span>
              对话流
            </h3>
            <el-empty v-if="!detail.messages.length" description="没有消息" />
            <ol v-else class="space-y-4 max-h-[560px] overflow-y-auto pr-1" aria-label="对话消息">
              <li
                v-for="message in detail.messages"
                :key="message.id"
                data-testid="admin-message"
                class="rounded-2xl p-4"
                :class="message.role === 'user' ? 'bg-primary-container/15' : 'bg-white/60'"
              >
                <div class="flex items-center gap-2 mb-2">
                  <el-tag size="small" :type="message.role === 'user' ? 'info' : 'success'">
                    {{ roleLabel(message.role) }}
                  </el-tag>
                  <time :datetime="message.create_time || undefined" class="text-xs text-on-surface-variant">{{ message.create_time }}</time>
                  <span v-if="message.run_id" class="text-xs text-on-surface-variant ml-auto">
                    run {{ message.run_id }}
                  </span>
                </div>
                <p class="text-sm whitespace-pre-wrap break-words">{{ message.content }}</p>
                <div
                  v-if="message.meta?.prompt_version || message.meta?.model"
                  data-testid="admin-message-meta"
                  class="mt-2 flex flex-wrap items-center gap-2"
                >
                  <el-tag
                    v-if="message.meta?.prompt_version"
                    size="small"
                    effect="plain"
                    type="primary"
                  >
                    提示词 {{ message.meta.prompt_version }}
                  </el-tag>
                  <el-tag
                    v-if="message.meta?.prompt_canary"
                    size="small"
                    effect="plain"
                    type="warning"
                  >
                    金丝雀
                  </el-tag>
                  <span v-if="message.meta?.model" class="text-xs text-on-surface-variant">
                    模型 {{ message.meta.model }}
                  </span>
                  <span
                    v-if="message.meta?.memory_facts !== undefined"
                    class="text-xs text-on-surface-variant"
                  >
                    注入记忆 {{ message.meta.memory_facts }} 事实 /
                    {{ message.meta.memory_episodes ?? 0 }} 往事
                  </span>
                </div>
                <div v-if="message.citations.length" class="mt-3 flex flex-wrap gap-2">
                  <el-tag
                    v-for="citation in message.citations"
                    :key="`${citation.kind}-${citation.id}`"
                    size="small"
                    type="warning"
                    effect="plain"
                  >
                    引用 {{ citation.label || citation.kind }} · {{ citation.id }}
                  </el-tag>
                </div>
              </li>
            </ol>
          </div>

          <!-- 运行轨迹 -->
          <div class="glass-panel rounded-2xl p-6">
            <h3 class="font-bold text-lg mb-4 flex items-center gap-2">
              <span aria-hidden="true" class="material-symbols-outlined text-primary">route</span>
              运行轨迹
            </h3>
            <el-empty v-if="!detail.runs.length" description="没有运行记录" />
            <el-collapse v-else>
              <el-collapse-item v-for="(run, index) in detail.runs" :key="run.id" :name="run.id">
                <template #title>
                  <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span class="text-sm font-bold">#{{ index + 1 }} {{ run.route }}</span>
                    <el-tag size="small" :type="statusType(run.status)">{{ run.status }}</el-tag>
                    <el-tag
                      v-if="run.error_code"
                      data-testid="admin-run-error-code"
                      size="small"
                      type="danger"
                      effect="plain"
                    >
                      错误码 {{ run.error_code }}
                    </el-tag>
                    <span class="text-xs text-on-surface-variant">
                      {{ run.total_tokens }} tokens · {{ run.latency_ms }} ms
                    </span>
                  </div>
                </template>
                <p class="text-xs text-on-surface-variant break-all mb-3">run {{ run.id }}</p>
                <el-alert
                  v-if="run.error"
                  :title="run.error"
                  type="error"
                  :closable="false"
                  class="mb-3"
                />
                <el-timeline>
                  <el-timeline-item
                    v-for="step in run.steps"
                    :key="step.seq"
                    :timestamp="`#${step.seq} ${step.latency_ms} ms`"
                    :type="step.status === 'ok' ? 'primary' : 'danger'"
                  >
                    <span class="text-sm font-medium">{{ step.kind }}</span>
                    <span class="text-sm text-on-surface-variant"> · {{ step.name }}</span>
                    <p v-if="step.error" class="text-xs text-red-500 mt-1">{{ step.error }}</p>
                  </el-timeline-item>
                </el-timeline>
                <el-empty v-if="!run.steps.length" description="这次运行没有落步骤" :image-size="60" />
              </el-collapse-item>
            </el-collapse>
          </div>
        </div>

        <!-- 长期记忆 -->
        <div class="glass-panel rounded-2xl p-6">
          <h3 class="font-bold text-lg mb-4 flex items-center gap-2">
            <span aria-hidden="true" class="material-symbols-outlined text-primary">psychology</span>
            这个账号的长期记忆
          </h3>
          <el-empty
            v-if="!memory || !memory.facts.length"
            description="还没有抽取到事实（用户说出名字/过敏/体重等才会记住）"
            :image-size="80"
          />
          <el-table v-else :data="memory.facts">
            <el-table-column prop="label" label="字段" width="120" />
            <el-table-column prop="value" label="值" min-width="180" />
            <el-table-column prop="confidence" label="置信度" width="120" />
            <el-table-column prop="update_time" label="更新时间" width="200" />
          </el-table>
        </div>
      </template>
      <el-empty v-else-if="isMissing" data-testid="admin-session-empty" description="未找到该会话">
        <el-button type="primary" @click="goBack">返回会话列表</el-button>
      </el-empty>
    </div>
  </div>
</template>
