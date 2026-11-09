<script setup lang="ts">
withDefaults(
  defineProps<{
    text?: string
    glyph?: string
    compact?: boolean
  }>(),
  { text: '本群没有这类数据', glyph: '∅', compact: false }
)
</script>

<template>
  <div class="empty" :class="{ compact }">
    <span class="glyph" aria-hidden="true">{{ glyph }}</span>
    <span>{{ text }}</span>
    <slot />
  </div>
</template>

<style scoped>
.empty.compact {
  padding: 20px 12px;
  font-size: 13px;
}
</style>
