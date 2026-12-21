<script setup lang="ts">
/**
 * 上传区触发器：渲染真 <button type="button">，可访问名由 aria-label 提供。
 *
 * 调用方保留自己的隐藏 `<input type="file">` 与 change handler，只把原来的
 * `div @click` 换成这个组件，并把 `class` / `@click` 照常写上来（Vue 会把它们
 * 透传到根 button）。插槽里的图标继续带 aria-hidden="true"。
 */
defineProps<{
  /** 按钮的可访问名，如「上传头像」「上传宠物照片」 */
  label: string
}>()
</script>

<template>
  <button type="button" :aria-label="label">
    <slot />
  </button>
</template>
