<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter, RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useToast } from '@/composables/useToast'
import { postApi } from '@/api/post'
import { formatDate } from '@/utils/format'
import { commentApi } from '@/api/comment'
import ShareModal from '@/components/common/ShareModal.vue'
import CommentModal from '@/components/common/CommentModal.vue'
import type { Post, Comment } from '@/types'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const { showToast } = useToast()

const postId = computed(() => String(route.params.id))

const post = ref<Post | null>(null)
const comments = ref<Comment[]>([])
const loading = ref(true)

const authorId = computed(() => post.value?.user?.id ?? '')
const authorName = computed(
  () => post.value?.user?.nickname || t('community.anonymousUser')
)

const showShareModal = ref(false)
const showCommentModal = ref(false)
const likeAnimating = ref(false)
const bookmarkAnimating = ref(false)

const displayComments = computed(() =>
  comments.value.map(c => ({
    id: c.id,
    author: c.user?.nickname ?? t('community.anonymousUser'),
    avatar: c.user?.avatar ?? '',
    content: c.content,
    createdAt: c.createTime,
    likes: c.likes,
    isLiked: c.isLiked ?? 0
  }))
)

const fetchPost = async () => {
  try {
    const res = await postApi.getById(postId.value)
    post.value = res
  } catch (e) {
    console.error('Failed to fetch post:', e)
  }
}

const fetchComments = async () => {
  try {
    const res = await commentApi.listPage({ postId: postId.value, pageSize: 50 })
    comments.value = res?.records || []
  } catch (e) {
    console.error('Failed to fetch comments:', e)
  }
}

onMounted(async () => {
  loading.value = true
  await Promise.all([fetchPost(), fetchComments()])
  loading.value = false
})

const toggleLike = async () => {
  if (!post.value) return
  likeAnimating.value = true
  try {
    await postApi.toggleLike(postId.value)
    const wasLiked = post.value.isLiked === 1
    post.value.isLiked = wasLiked ? 0 : 1
    post.value.likes += wasLiked ? -1 : 1
    showToast(wasLiked ? t('community.unliked') : t('community.liked'), 'success')
  } catch (e) {
    console.error('Failed to toggle like:', e)
  } finally {
    setTimeout(() => {
      likeAnimating.value = false
    }, 300)
  }
}

const toggleFavorite = async () => {
  if (!post.value) return
  bookmarkAnimating.value = true
  try {
    await postApi.toggleFavorite(postId.value)
    const wasFavorited = post.value.isFavorited === 1
    post.value.isFavorited = wasFavorited ? 0 : 1
    showToast(wasFavorited ? t('community.unfavorited') : t('community.favorited'), 'success')
  } catch (e) {
    console.error('Failed to toggle favorite:', e)
  } finally {
    setTimeout(() => {
      bookmarkAnimating.value = false
    }, 300)
  }
}

const handleCommentSubmit = async (content: string) => {
  try {
    await commentApi.add({ postId: postId.value, content })
    await fetchComments()
    showToast(t('community.commentSuccess'), 'success')
  } catch (e) {
    console.error('Failed to add comment:', e)
  }
}

const goBack = () => {
  router.back()
}

const openShare = () => {
  showShareModal.value = true
}

const openComment = () => {
  showCommentModal.value = true
}
</script>

<template>
  <div class="pb-32 bg-background min-h-screen">
    <main v-if="post" class="pt-4">
      <div class="p-container-padding space-y-lg max-w-screen-xl mx-auto">
        <div class="flex items-center justify-between py-md mb-md">
          <button type="button" @click="goBack" :aria-label="t('common.back')" class="active:scale-95 transition-transform p-2 rounded-full hover:bg-zinc-100">
            <span class="material-symbols-outlined text-emerald-700" aria-hidden="true">arrow_back</span>
          </button>
          <span class="font-title-sm text-on-surface">{{ t('community.postDetail') }}</span>
          <button type="button" @click="openShare" :aria-label="t('a11y.sharePost')" class="active:scale-95 transition-transform p-2 rounded-full hover:bg-zinc-100">
            <span class="material-symbols-outlined text-emerald-700" aria-hidden="true">share</span>
          </button>
        </div>

        <div class="flex items-center gap-sm">
          <RouterLink
            v-if="authorId"
            :to="{ name: 'userProfile', params: { id: authorId } }"
            :aria-label="t('a11y.viewUserProfile', { name: authorName })"
            class="flex items-center gap-sm rounded-full active:opacity-80 focus:outline-none focus:ring-2 focus:ring-primary"
          >
            <img class="w-10 h-10 rounded-full border-2 border-primary object-cover" :src="post.user?.avatar" alt="" />
            <div>
              <p class="font-label-bold text-label-bold text-on-surface">{{ post.user?.nickname }}</p>
              <p class="text-xs text-on-surface-variant">{{ formatDate(post.createTime) }}</p>
            </div>
          </RouterLink>
          <template v-else>
            <img class="w-10 h-10 rounded-full border-2 border-primary object-cover" :src="post.user?.avatar" alt="" />
            <div>
              <p class="font-label-bold text-label-bold text-on-surface">{{ post.user?.nickname }}</p>
              <p class="text-xs text-on-surface-variant">{{ formatDate(post.createTime) }}</p>
            </div>
          </template>
        </div>

        <div v-if="post.imageList && post.imageList.length > 0" class="rounded-xl overflow-hidden">
          <img class="w-full h-auto object-cover" :src="post.imageList[0]" :alt="t('a11y.postImage', { author: post.user?.nickname || t('community.anonymousUser') })" />
        </div>

        <p class="font-body-md text-body-md text-on-surface leading-relaxed">{{ post.content }}</p>

        <div class="flex gap-sm flex-wrap">
          <span v-for="tag in (post.tagList || []).filter(tag => !tag.startsWith('topic:'))" :key="tag" class="px-3 py-1 bg-primary-container text-on-primary-container rounded-full text-xs font-label-bold">
            #{{ tag }}
          </span>
        </div>

        <div class="flex items-center justify-between py-md border-t border-b border-surface-variant/30">
          <button type="button" @click="toggleLike" :aria-label="post.isLiked === 1 ? t('a11y.unlikePost', { count: post.likes }) : t('a11y.likePost', { count: post.likes })" class="flex items-center gap-2 px-4 py-2 rounded-full transition-all active:scale-90" :class="[(post.isLiked === 1) ? 'text-rose-500' : 'text-on-surface-variant hover:bg-surface-container', likeAnimating ? 'scale-125' : '']">
            <span class="material-symbols-outlined transition-all" :class="[(post.isLiked === 1) ? 'fill-current text-rose-500' : '', likeAnimating ? 'scale-125' : '']" aria-hidden="true">{{ (post.isLiked === 1) ? 'favorite' : 'favorite_border' }}</span>
            <span class="font-label-bold">{{ post.likes }}</span>
          </button>
          <button type="button" @click="openComment" :aria-label="t('a11y.commentPost', { count: comments.length })" class="flex items-center gap-2 px-4 py-2 rounded-full text-on-surface-variant hover:bg-surface-container transition-colors active:scale-90">
            <span class="material-symbols-outlined" aria-hidden="true">mode_comment</span>
            <span class="font-label-bold">{{ comments.length }}</span>
          </button>
          <button type="button" @click="toggleFavorite" :aria-label="post.isFavorited === 1 ? t('a11y.unfavoritePost') : t('a11y.favoritePost')" class="flex items-center gap-2 px-4 py-2 rounded-full transition-all active:scale-90" :class="[(post.isFavorited === 1) ? 'text-amber-500' : 'text-on-surface-variant hover:bg-surface-container', bookmarkAnimating ? 'scale-125' : '']">
            <span class="material-symbols-outlined transition-all" :class="[(post.isFavorited === 1) ? 'fill-current text-amber-500' : '', bookmarkAnimating ? 'scale-125' : '']" aria-hidden="true">{{ (post.isFavorited === 1) ? 'bookmark' : 'bookmark_border' }}</span>
          </button>
        </div>
      </div>
    </main>

    <!-- Loading -->
    <div v-else-if="loading" class="pt-20 flex flex-col items-center justify-center min-h-[60vh]">
      <div class="w-8 h-8 border-2 border-primary border-t-transparent rounded-full animate-spin"></div>
      <p class="mt-4 text-on-surface-variant text-sm">{{ t('common.loading') }}</p>
    </div>

    <!-- Not Found -->
    <div v-else class="pt-20 px-container-padding flex flex-col items-center justify-center min-h-[60vh]">
      <span aria-hidden="true" class="material-symbols-outlined text-6xl text-on-surface-variant opacity-30">error_outline</span>
      <p class="mt-4 font-title-md text-on-surface-variant">{{ t('community.postNotFound') }}</p>
      <button @click="goBack" class="mt-4 px-6 py-2 bg-primary text-on-primary rounded-full font-label-bold">{{ t('common.back') }}</button>
    </div>

    <Teleport to="body">
      <ShareModal
        v-model:visible="showShareModal"
        :post="post ? { title: post.content.slice(0, 30) + '...', image: (post.imageList && post.imageList[0]) || '', author: post.user?.nickname ?? '' } : null"
      />
    </Teleport>

    <CommentModal
      :visible="showCommentModal"
      :comments="displayComments"
      :post-id="postId"
      @close="showCommentModal = false"
      @submit="handleCommentSubmit"
    />
  </div>
</template>
