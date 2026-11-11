<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    src?: string
    name?: string
    size?: number
    /** 圆角；'circle' 表示正圆 */
    radius?: number | 'circle'
    ring?: boolean
  }>(),
  { src: '', name: '', size: 32, radius: 'circle', ring: false }
)

const failed = ref(false)
watch(
  () => props.src,
  () => {
    failed.value = false
  }
)

const showImg = computed(() => !!props.src && !failed.value)
const initial = computed(() => {
  const n = (props.name || '?').trim()
  return Array.from(n)[0] ?? '?'
})

// 无头像时用名字首字生成稳定色相，避免一片灰
const hue = computed(() => {
  let h = 0
  for (const ch of Array.from(props.name || '?')) h = (h * 31 + (ch.codePointAt(0) ?? 0)) % 360
  return h
})

const style = computed(() => ({
  width: props.size + 'px',
  height: props.size + 'px',
  borderRadius: props.radius === 'circle' ? '50%' : (props.radius as number) + 'px',
  fontSize: Math.max(10, Math.round(props.size * 0.42)) + 'px'
}))
</script>

<template>
  <span class="avatar" :class="{ ring }" :style="style">
    <img v-if="showImg" :src="src" :alt="name" loading="lazy" decoding="async" referrerpolicy="no-referrer" @error="failed = true" />
    <span v-else class="initial" :style="{ background: `hsl(${hue} 46% 42%)` }">{{ initial }}</span>
  </span>
</template>

<style scoped>
.avatar {
  position: relative;
  display: inline-grid;
  place-items: center;
  overflow: hidden;
  flex: none;
  background: var(--panel-2);
  color: #fff;
  line-height: 1;
}

.avatar.ring {
  box-shadow: 0 0 0 2px var(--bg), 0 0 0 3px color-mix(in srgb, var(--accent) 55%, transparent);
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.initial {
  width: 100%;
  height: 100%;
  display: grid;
  place-items: center;
  font-weight: 700;
  letter-spacing: 0;
}
</style>
