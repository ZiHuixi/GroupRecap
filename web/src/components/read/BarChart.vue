<script setup lang="ts">
// 纯 SVG 柱状图：不引任何图表库。
// 交互只有 hover 高亮 + <title> 原生 tooltip，保证导出 PNG 时不会带上浮层。
import { computed } from 'vue'
import { compactNum, num } from '../../lib/format'

const props = withDefaults(
  defineProps<{
    data: number[]
    labels?: string[]
    height?: number
    /** 高亮最大值 */
    highlightMax?: boolean
    color?: string
    color2?: string
    ariaLabel?: string
  }>(),
  { labels: () => [], height: 190, highlightMax: true, color: '', color2: '', ariaLabel: '柱状图' }
)

const PAD_X = 10
const PAD_TOP = 22
const PAD_BOTTOM = 26

const max = computed(() => Math.max(1, ...props.data.map((n) => Number(n) || 0)))
const maxIndex = computed(() => props.data.findIndex((n) => n === max.value))
const total = computed(() => props.data.reduce((a, b) => a + (Number(b) || 0), 0))

const barStep = computed(() => {
  const n = Math.max(1, props.data.length)
  // 24 根柱子给 34px 步距，7 根给 76px
  return n > 16 ? 34 : n > 8 ? 62 : 76
})

const width = computed(() => props.data.length * barStep.value + PAD_X * 2)
const vHeight = computed(() => props.height)
const plotH = computed(() => vHeight.value - PAD_TOP - PAD_BOTTOM)

interface Bar {
  x: number
  y: number
  w: number
  h: number
  label: string
  value: number
  isMax: boolean
  ratio: number
}

const bars = computed<Bar[]>(() => {
  const bw = Math.min(barStep.value * 0.62, 26)
  return props.data.map((raw, i) => {
    const value = Number(raw) || 0
    const h = max.value > 0 ? (value / max.value) * plotH.value : 0
    return {
      x: PAD_X + i * barStep.value + (barStep.value - bw) / 2,
      y: PAD_TOP + plotH.value - h,
      w: bw,
      h: Math.max(value > 0 ? 2.5 : 0, h),
      label: props.labels[i] ?? String(i),
      value,
      isMax: props.highlightMax && i === maxIndex.value && value > 0,
      ratio: value / Math.max(1, total.value)
    }
  })
})

function fillFor(bar: Bar): string {
  if (props.color) return bar.isMax ? props.color : `color-mix(in srgb, ${props.color} 45%, transparent)`
  return bar.isMax ? 'var(--accent)' : 'var(--accent-2)'
}

const showLabels = computed(() => props.data.length <= 14)
</script>

<template>
  <div class="chart-wrap">
    <svg
      class="chart"
      :viewBox="`0 0 ${width} ${vHeight}`"
      :style="{ height: vHeight + 'px' }"
      role="img"
      :aria-label="ariaLabel"
      preserveAspectRatio="xMidYMid meet"
    >
      <!-- 基线 -->
      <line
        :x1="PAD_X"
        :x2="width - PAD_X"
        :y1="PAD_TOP + plotH"
        :y2="PAD_TOP + plotH"
        stroke="var(--border)"
        stroke-width="1"
      />
      <g v-for="bar in bars" :key="bar.label + bar.x" class="bar-group">
        <rect
          :x="bar.x"
          :y="bar.y"
          :width="bar.w"
          :height="bar.h"
          :fill="fillFor(bar)"
          :opacity="bar.value > 0 ? 1 : 0.25"
          rx="4"
          ry="4"
        >
          <title>{{ bar.label }} · {{ num(bar.value) }}（{{ (bar.ratio * 100).toFixed(1) }}%）</title>
        </rect>
        <!-- 最大值标注 -->
        <text
          v-if="bar.isMax"
          :x="bar.x + bar.w / 2"
          :y="bar.y - 7"
          text-anchor="middle"
          class="peak"
        >
          {{ compactNum(bar.value) }}
        </text>
        <text
          v-if="showLabels"
          :x="bar.x + bar.w / 2"
          :y="PAD_TOP + plotH + 17"
          text-anchor="middle"
          class="axis"
        >
          {{ bar.label }}
        </text>
      </g>
    </svg>
  </div>
</template>

<style scoped>
.chart-wrap {
  width: 100%;
  overflow: hidden;
}

.chart {
  width: 100%;
  display: block;
  overflow: visible;
}

.bar-group rect {
  transition: opacity 0.16s var(--ease);
}

.bar-group:hover rect {
  opacity: 0.82;
}

.peak {
  font-size: 11px;
  font-weight: 700;
  fill: var(--fg);
  opacity: 0.85;
}

.axis {
  font-size: 10.5px;
  fill: var(--muted);
}
</style>
