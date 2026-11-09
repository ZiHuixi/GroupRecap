<script setup lang="ts">
// 词云：纯 SVG，字号按 freq 映射（布局见 lib/wordcloud.ts）
import { computed } from 'vue'
import type { TopWord } from '../../types'
import { layoutCloud } from '../../lib/wordcloud'
import { num } from '../../lib/format'

const props = withDefaults(
  defineProps<{
    words: TopWord[]
    width?: number
    height?: number
    maxWords?: number
  }>(),
  { width: 940, height: 420, maxWords: 60 }
)

const layout = computed(() =>
  layoutCloud(props.words, { width: props.width, height: props.height, maxWords: props.maxWords })
)

const viewBox = computed(() => `${-layout.value.width / 2} ${-layout.value.height / 2} ${layout.value.width} ${layout.value.height}`)

function colorOf(weight: number): string {
  // 权重越高越靠 accent，越低越靠 accent-2 / muted
  return weight > 0.62 ? 'var(--accent)' : weight > 0.3 ? 'var(--fg)' : 'var(--accent-2)'
}
</script>

<template>
  <div class="cloud">
    <svg :viewBox="viewBox" role="img" aria-label="热词词云" preserveAspectRatio="xMidYMid meet">
      <text
        v-for="item in layout.items"
        :key="item.word"
        :x="item.x"
        :y="item.y"
        :font-size="item.size"
        :fill="colorOf(item.weight)"
        :opacity="0.55 + item.weight * 0.45"
        text-anchor="middle"
        dominant-baseline="middle"
        class="cloud-word"
      >
        {{ item.word }}
        <title>{{ item.word }} · {{ num(item.freq) }} 次</title>
      </text>
    </svg>
    <p v-if="!layout.items.length" class="cloud-empty">本群没有这类数据</p>
  </div>
</template>

<style scoped>
.cloud {
  width: 100%;
  min-height: 220px;
  display: grid;
  place-items: center;
  padding: 6px 2px;
}

.cloud svg {
  width: 100%;
  height: auto;
  max-height: 440px;
  display: block;
  overflow: visible;
}

.cloud-word {
  font-family: var(--font);
  font-weight: 650;
  letter-spacing: 0.01em;
  cursor: default;
  transition: opacity 0.16s var(--ease);
}

.cloud-word:hover {
  opacity: 1 !important;
}

.cloud-empty {
  color: var(--muted);
  font-size: 14px;
  padding: 40px 0;
}
</style>
