<script setup lang="ts">
// 候选页：分析完之后先看这一轮到底算出了什么。
// 与报告页的区别：这里读的是候选包（每个榜最多 200 行），只读、不做取舍。
// 取舍在 /select/<id>，报告在 /report/<id>。
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import BoardCard from '../components/read/BoardCard.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import RankList from '../components/read/boards/RankList.vue'
import { avatarUrl, fetchAnalysisReport } from '../api/analysis'
import { boardHint, buildBoards } from '../store'
import { dateRange, num } from '../lib/format'
import type { BoardEntry, Report } from '../types'

const props = defineProps<{ id: string }>()
const router = useRouter()

const reportId = computed(() => String(props.id || ''))
const loading = ref(true)
const error = ref('')
const candidates = ref<Report | null>(null)
const opened = ref<Record<string, boolean>>({})
const limits = ref<Record<string, number>>({})

const ROW_PAGE = 20

const boards = computed(() => buildBoards(candidates.value))
const meta = computed(() => candidates.value?.meta ?? {})
const groupLabel = computed(() => String(meta.value.group_name || '本群'))
const rangeText = computed(() => dateRange(meta.value.time_range?.start, meta.value.time_range?.end) || '时间范围未知')
const totalMessages = computed(() => Number(meta.value.analyzed_messages ?? meta.value.total_messages ?? 0) || 0)
const senderCount = computed(() => (candidates.value?.senders ?? []).length)
const rowCount = computed(() => {
  let total = 0
  for (const board of boards.value) total += board.entries.length + board.items.length
  return total
})
const warnings = computed(() => {
  const list = meta.value.warnings
  return Array.isArray(list) ? list.filter((item): item is string => typeof item === 'string') : []
})

function isOpen(key: string): boolean {
  return opened.value[key] === true
}
function toggle(key: string) {
  opened.value = { ...opened.value, [key]: !isOpen(key) }
}
function limitOf(key: string): number {
  return limits.value[key] ?? ROW_PAGE
}
function restCount(key: string): number {
  const board = boards.value.find((item) => item.key === key)
  return Math.max(0, (board?.entries.length ?? 0) - limitOf(key))
}
function showMore(key: string) {
  limits.value = { ...limits.value, [key]: limitOf(key) + ROW_PAGE * 2 }
}
//: 候选包里的 avatars 是 {uin: "a0001.webp"} 文件名，不是 data URI —— 走 /api/avatar。
const avatarMap = computed(() => {
  const map = new Map<string, string>()
  const raw = (candidates.value?.avatars ?? {}) as Record<string, string>
  for (const [key, name] of Object.entries(raw)) {
    if (key && name) map.set(key, avatarUrl(reportId.value, String(name)))
  }
  return map
})

function avatarSrc(row: BoardEntry): string {
  const map = avatarMap.value
  if (!map.size) return ''
  for (const key of [row.uin, row.sender_key, row.name]) {
    if (typeof key === 'string' && key) {
      const hit = map.get(key)
      if (hit) return hit
    }
  }
  return ''
}

function countLabel(key: string): string {
  const board = boards.value.find((item) => item.key === key)
  if (!board) return ''
  if (board.kind === 'entries' || board.entries.length) return num(board.entries.length) + ' 行'
  return num(board.items.length) + ' 条'
}

async function load() {
  const id = reportId.value
  error.value = ''
  loading.value = true
  candidates.value = null
  opened.value = {}
  limits.value = {}
  try {
    if (!id) throw new Error('地址里没有报告 id')
    candidates.value = await fetchAnalysisReport(id, 200)
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => props.id, load)

function goSelect() {
  void router.push('/select/' + encodeURIComponent(reportId.value))
}
function goReport() {
  void router.push('/report/' + encodeURIComponent(reportId.value))
}
</script>

<template>
  <div class="wrap analyze-page">
    <section class="head rise">
      <p class="eyebrow">ANALYZE · 候选</p>
      <h1 class="head-title">这一轮都算出来了什么</h1>
      <p v-if="candidates?.analysis_id" class="head-sub">
        这一轮的分析已经保存。先浏览结果，再去取舍页选内容、调整显示规则与模板；导出时生成可离线打开的 HTML。
      </p>
      <p v-else class="head-sub">
        候选包是<strong>全量</strong>：每个榜都留着最前面那些行，不只是报告里那 10 行。
        先翻一遍，再去取舍页决定谁进报告（关掉哪项、删掉哪行、改成什么名字都在那儿）。
      </p>
    </section>

    <p v-if="error" class="ana-alert" role="alert">
      {{ error }}
      <button class="btn btn-sm btn-ghost" type="button" @click="router.push('/')">回到上传页</button>
    </p>

    <p v-else-if="loading" class="tiny muted">正在读候选包…（大群的有一两兆，稍等一下）</p>

    <template v-else-if="candidates">
      <section class="stats rise">
        <div class="stat">
          <span class="stat-v num">{{ num(totalMessages) }}</span>
          <span class="stat-k">条消息</span>
        </div>
        <div class="stat">
          <span class="stat-v num">{{ num(senderCount) }}</span>
          <span class="stat-k">个成员</span>
        </div>
        <div class="stat">
          <span class="stat-v num">{{ boards.length }}</span>
          <span class="stat-k">个榜</span>
        </div>
        <div class="stat">
          <span class="stat-v num">{{ num(rowCount) }}</span>
          <span class="stat-k">行候选</span>
        </div>
      </section>

      <div class="head-meta">
        <span class="pill pill-accent">{{ groupLabel }}</span>
        <span class="pill">{{ rangeText }}</span>
        <span class="tiny muted">{{ candidates.analysis_id ? '选择版面和导出不会改动这次分析；算法参数可在取舍页逐项调整。' : '候选包不是最终报告：去取舍页挑完，导出时才写正式文件。' }}</span>
      </div>

      <div class="head-actions">
        <button class="btn btn-primary" type="button" @click="goSelect">去取舍 →</button>
        <button class="btn btn-sm btn-ghost" type="button" @click="goReport">先看现在的报告</button>
      </div>

      <ul v-if="warnings.length" class="ana-warn">
        <li v-for="(item, i) in warnings" :key="i">{{ item }}</li>
      </ul>

      <section v-for="(board, index) in boards" :key="board.key" class="card ana-board">
        <header class="ab-head" @click="toggle(board.key)">
          <span class="ab-no num">{{ index + 1 }}</span>
          <span class="ab-main">
            <span class="ab-title">{{ board.title }}</span>
            <span class="tiny muted">{{ boardHint(board.key) }}</span>
          </span>
          <span class="pill">{{ countLabel(board.key) }}</span>
          <button class="btn btn-sm btn-ghost" type="button">
            {{ isOpen(board.key) ? '收起' : '展开' }}
          </button>
        </header>
        <div v-if="isOpen(board.key)" class="ab-body">
          <RankList
            v-if="board.kind === 'entries' || board.entries.length"
            :entries="board.entries"
            :unit="board.unit"
            :limit="limitOf(board.key)"
            :avatar="avatarSrc"
          />
          <BoardCard v-else :board="board" />
          <button
            v-if="restCount(board.key)"
            class="btn btn-sm btn-ghost more"
            type="button"
            @click="showMore(board.key)"
          >
            还有 {{ num(restCount(board.key)) }} 行没画出来，展开
          </button>
        </div>
      </section>

      <EmptyState v-if="!boards.length" text="候选包里没有可展示的榜单：可能分析项还没算过" glyph="∅" />

      <div class="ana-tail">
        <button class="btn btn-primary" type="button" @click="goSelect">去取舍 →</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.analyze-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-bottom: 40px;
}

.head-title {
  font-size: clamp(26px, 3.4vw, 38px);
  font-weight: 800;
  letter-spacing: -0.02em;
  margin: 6px 0 10px;
}

.head-sub {
  max-width: 62ch;
  color: var(--muted);
  line-height: 1.75;
  font-size: 15px;
}

.head-meta,
.head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.ana-alert {
  padding: 12px 16px;
  border-radius: var(--radius-sm);
  border: 1px solid color-mix(in srgb, #ff6b6b 45%, var(--border));
  background: color-mix(in srgb, #ff6b6b 12%, var(--panel));
  font-size: 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.ana-warn {
  margin: 0;
  padding-left: 20px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
}

.stats {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 14px 16px;
  border-radius: var(--radius);
  border: 1px solid var(--border);
  background: var(--panel);
}

.stat-v {
  font-size: 22px;
  font-weight: 800;
  letter-spacing: -0.01em;
}

.stat-k {
  font-size: 12px;
  color: var(--muted);
}

.ana-board {
  padding: 12px 16px;
}

.ab-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  cursor: pointer;
}

.ab-no {
  min-width: 24px;
  color: var(--muted);
  font-size: 13px;
}

.ab-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
  min-width: 140px;
}

.ab-title {
  font-size: 15px;
  font-weight: 700;
}

.ab-body {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}

.more {
  margin-top: 10px;
}

.ana-tail {
  display: flex;
  justify-content: center;
  padding: 8px 0 12px;
}
</style>
