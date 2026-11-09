<script setup lang="ts">
// 梗榜定制卡：文本 / 次数 / 人数 / 跨度 / 判定徽章
import type { MemeItem } from '../../../types'
import { num } from '../../../lib/format'
import EmptyState from '../../ui/EmptyState.vue'

const props = withDefaults(defineProps<{ items: MemeItem[]; hotWords?: Set<string> }>(), {
  hotWords: () => new Set<string>()
})

//: 梗里嵌着的词里，哪些本身也在热词表里 —— 按热度打标记，让人一眼看出这不是
//: 孤立的搭配，而是群里真正常用的词。判据只看词面，不看位置。
function isHot(word: unknown): boolean {
  return props.hotWords.has(String(word ?? ''))
}

function verdictClass(verdict?: string): string {
  const v = String(verdict ?? '')
  if (v.includes('梗')) return 'is-meme'
  if (v.includes('口头禅') || v.includes('习惯')) return 'is-habit'
  return ''
}

function spanText(item: MemeItem): string {
  if (item.days) return num(item.days) + ' 天'
  const h = Number(item.span_h)
  if (!h) return '—'
  if (h < 48) return num(Math.round(h)) + ' 小时'
  return num(Math.round(h / 24)) + ' 天'
}
</script>

<template>
  <EmptyState v-if="!items.length" compact />
  <ul v-else class="meme-list">
    <li v-for="(item, i) in items" :key="i">
      <div class="meme-top">
        <p class="meme-text">「{{ item.text || '（空）' }}」</p>
        <span class="meme-verdict" :class="verdictClass(String(item.verdict ?? ''))">
          {{ item.verdict || '待定' }}
        </span>
      </div>
      <div class="meme-meta">
        <span><b class="num">{{ num(item.count) }}</b> 次</span>
        <span><b class="num">{{ num(item.senders) }}</b> 人参与</span>
        <span>跨度 <b class="num">{{ spanText(item) }}</b></span>
        <span v-if="item.score">热度 <b class="num">{{ num(Math.round(Number(item.score))) }}</b></span>
      </div>
      <p v-if="item.first || item.last" class="meme-dates">
        {{ item.first || '?' }} → {{ item.last || '?' }}
      </p>
      <div v-if="item.slots && (item.slots.left?.length || item.slots.right?.length)" class="meme-slots">
        <span
          v-for="(s, k) in (item.slots.left ?? []).slice(0, 3)"
          :key="'l' + k"
          class="slot"
          :class="{ 'is-hot': isHot(s) }"
        >{{ s }}</span>
        <span class="slot-dot" aria-hidden="true">·</span>
        <span
          v-for="(s, k) in (item.slots.right ?? []).slice(0, 3)"
          :key="'r' + k"
          class="slot"
          :class="{ 'is-hot': isHot(s) }"
        >{{ s }}</span>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.meme-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.meme-list > li {
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  background: var(--bg-soft);
  border: 1px solid var(--border);
}

.meme-top {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  justify-content: space-between;
}

.meme-text {
  font-size: 14.5px;
  font-weight: 650;
  line-height: 1.4;
  word-break: break-word;
}

.meme-verdict {
  flex: none;
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--border);
  color: var(--muted);
  background: var(--panel-2);
}

.meme-verdict.is-meme {
  color: var(--accent);
  border-color: color-mix(in srgb, var(--accent) 40%, transparent);
  background: var(--accent-soft);
}

.meme-verdict.is-habit {
  color: var(--accent-2);
  border-color: color-mix(in srgb, var(--accent-2) 40%, transparent);
  background: var(--accent2-soft);
}

.meme-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin-top: 8px;
  font-size: 12px;
  color: var(--muted);
}

.meme-meta b {
  color: var(--fg);
  font-weight: 700;
}

.meme-dates {
  margin-top: 6px;
  font-size: 11px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.meme-slots {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  margin-top: 8px;
}

.slot {
  font-size: 11.5px;
  padding: 1px 7px;
  border-radius: 6px;
  background: var(--panel-2);
  border: 1px solid var(--border);
  color: var(--muted);
}

.slot.is-hot {
  color: var(--accent);
  border-color: color-mix(in srgb, var(--accent) 45%, transparent);
  background: var(--accent-soft);
  font-weight: 650;
}

.slot-dot {
  color: var(--muted);
}
</style>
