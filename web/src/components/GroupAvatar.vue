<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = defineProps<{
  name: string
  src?: string
  provider?: string
  eager?: boolean
}>()

const failed = ref(false)
watch(() => props.src, () => { failed.value = false })

const normalized = computed(() => props.provider || 'napcat')
const initial = computed(() => props.name?.trim().match(/^./u)?.[0] || '群')
</script>

<template>
  <span class="group-avatar" role="img" :data-provider="normalized"
    :aria-label="normalized === 'wechat' ? '微信群头像' : 'QQ 群头像'">
    {{ initial }}
    <img v-if="src && !failed" :key="src" :src="src" :loading="eager ? 'eager' : 'lazy'"
      alt="" decoding="async" referrerpolicy="no-referrer" @error="failed = true" />
  </span>
</template>

<style scoped>
.group-avatar {
  --avatar-tint: var(--accent);
  position: relative;
  display: grid;
  place-items: center;
  flex: none;
  width: var(--group-avatar-size, 40px);
  height: var(--group-avatar-size, 40px);
  border-radius: 10px;
  overflow: hidden;
  font-weight: 650;
  color: var(--avatar-tint);
  background: color-mix(in srgb, var(--avatar-tint) 10%, var(--panel));
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--avatar-tint) 28%, transparent);
}
.group-avatar[data-provider='wechat'] {
  --avatar-tint: var(--wechat-color, #16734b);
}
.group-avatar img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
</style>
