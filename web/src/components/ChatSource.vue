<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ provider?: string; label?: string }>()
const normalized = computed(() => props.provider || 'napcat')
const text = computed(() => {
  if (props.label) return props.label
  if (normalized.value === 'wechat') return '微信'
  if (normalized.value === 'napcat') return 'QQ'
  return normalized.value
})
</script>

<template>
  <span class="chat-source" :data-provider="normalized">
    <i aria-hidden="true"></i>
    <span>{{ text }}</span>
  </span>
</template>

<style scoped>
.chat-source {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  width: fit-content;
  padding: 2px 7px;
  border: 1px solid color-mix(in srgb, currentColor 24%, transparent);
  border-radius: 6px;
  background: color-mix(in srgb, currentColor 8%, transparent);
  font-size: var(--text-xs, 12px);
  font-weight: 650;
  line-height: 1.25;
  color: var(--accent);
  white-space: nowrap;
}
.chat-source i {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
  background: currentColor;
}
.chat-source[data-provider='wechat'] {
  color: var(--wechat-color, #16734b);
}
</style>
