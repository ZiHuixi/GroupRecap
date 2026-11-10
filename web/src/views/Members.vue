<script setup lang="ts">
// 独立的「成员」页（路由 /members）。报告页里也有一个成员 tab，
// 这个页面给需要专注翻名单的场景，额外展示 bot 汇总与统计。
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { avatarFor, bots, groupName, senders, analyzedMessages, report, reportId, setReport } from '../store'
import { fetchReport, fetchReports } from '../api/reports'
import { avatarUrl, fetchAnalyses, fetchAnalysisMembers } from '../api/analysis'
import { ApiError } from '../api/http'
import type { Sender } from '../types'
import { num } from '../lib/format'
import MembersTable from '../components/read/MembersTable.vue'
import StatTile from '../components/ui/StatTile.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import Avatar from '../components/ui/Avatar.vue'

const route = useRoute()
const loading = ref(false)
const error = ref('')
const activeId = ref('')
const nativeLoaded = ref(false)
const nativeSenders = ref<Sender[]>([])
const nativeAvatars = ref<Record<string, string> | undefined>()
const nativeName = ref('本群')
const nativeAnalyzed = ref(0)
let request = 0

const rows = computed(() => nativeLoaded.value ? nativeSenders.value : senders.value)
const displayName = computed(() => nativeLoaded.value ? nativeName.value : groupName.value)
const displayAnalyzed = computed(() => nativeLoaded.value ? nativeAnalyzed.value : analyzedMessages.value)
const displayAvatars = computed(() => nativeLoaded.value ? nativeAvatars.value : undefined)
const displayBots = computed(() => nativeLoaded.value ? rows.value.filter((s) => s.is_bot) : bots.value)
const botCount = computed(() => rows.value.filter((s) => s.is_bot).length)
const humanCount = computed(() => rows.value.length - botCount.value)
const avg = computed(() => Math.round(displayAnalyzed.value / Math.max(1, rows.value.length)))
const top = computed(() => [...rows.value].sort((a, b) => (b.message_count ?? 0) - (a.message_count ?? 0)).slice(0, 5))

function topAvatar(sender: Sender): string {
  const raw = displayAvatars.value?.[String(sender.key || '')]
    || displayAvatars.value?.[String(sender.uin || '')]
  return raw && activeId.value ? avatarUrl(activeId.value, raw) : avatarFor(sender)
}

watch(() => route.params.id, async value => {
  const ticket = ++request
  const id = String(value || reportId.value || '')
  if (!nativeLoaded.value && report.value && (!id || id === reportId.value)) {
    activeId.value = id
    return
  }
  loading.value = true
  error.value = ''
  try {
    const selected = id || (await fetchAnalyses(20)).analyses.find(row => row.exists)?.analysisId
      || (await fetchReports(20)).reports.find(row => row.exists)?.id
    if (selected) {
      activeId.value = selected
      try {
        const native = await fetchAnalysisMembers(selected)
        if (ticket === request) {
          nativeLoaded.value = true
          nativeSenders.value = native.senders
          nativeAvatars.value = native.avatars
          nativeName.value = native.group.name || '本群'
          nativeAnalyzed.value = native.group.analyzedMessages
        }
        return
      } catch (cause) {
        if (!(cause instanceof ApiError) || cause.status !== 404) throw cause
      }
      const data = await fetchReport(selected)
      if (ticket === request) {
        nativeLoaded.value = false
        nativeAvatars.value = undefined
        setReport(data, 'api', selected)
      }
    }
  } catch (cause) {
    if (ticket === request) error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    if (ticket === request) loading.value = false
  }
}, { immediate: true })
</script>

<template>
  <div class="wrap members-page">
    <header class="page-head">
      <div>
        <p class="eyebrow">MEMBERS</p>
        <h1 class="page-title">{{ displayName }} 的成员</h1>
        <p class="page-sub muted">共 {{ num(rows.length) }} 位参与者，名单与当前报告的消息范围、成员筛选一致。</p>
      </div>
    </header>

    <p v-if="loading" class="muted">正在读取成员名单…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <EmptyState v-else-if="!rows.length" text="报告范围内没有参与成员" />

    <template v-else>
      <div class="stat-grid">
        <StatTile label="参与成员" :value="num(rows.length)" accent />
        <StatTile label="人类成员" :value="num(humanCount)" />
        <StatTile label="识别为 bot" :value="num(botCount)" :hint="botCount ? '已从榜单统计中剔除' : '没有 bot'" />
        <StatTile label="人均消息" :value="num(avg)" hint="按纳入分析的消息计" />
      </div>

      <div class="split">
        <article class="card card-lg">
          <div class="section-title">
            <span class="dot"></span>
            <h2>成员名单</h2>
          </div>
          <MembersTable :members="rows" :page-id="activeId" :avatars="displayAvatars" />
        </article>

        <aside class="side">
          <article class="card card-lg">
            <div class="section-title">
              <span class="dot"></span>
              <h2>发言前五</h2>
            </div>
            <ol class="top-list">
              <li v-for="(s, i) in top" :key="s.key || s.uin || s.name">
                <span class="top-no num">{{ i + 1 }}</span>
                <Avatar :src="topAvatar(s)" :name="s.name" :size="26" />
                <span class="top-name">{{ s.name }}</span>
                <span class="top-count num">{{ num(s.message_count) }}</span>
              </li>
            </ol>
            <EmptyState v-if="!top.length" compact />
          </article>

          <article class="card card-lg">
            <div class="section-title">
              <span class="dot"></span>
              <h2>{{ nativeLoaded ? '纳入名单的 bot' : '被过滤的 bot' }}</h2>
            </div>
            <ul v-if="displayBots.length" class="bot-mini">
              <li v-for="(b, i) in displayBots" :key="b.key || b.uin || i">
                <span class="bot-mini-name">{{ b.name || b.uin }}</span>
                <span class="bot-mini-count num">{{ num(b.message_count) }}</span>
              </li>
            </ul>
            <EmptyState
              v-else
              :text="nativeLoaded ? '当前名单没有纳入 bot；被排除账号不在名单中' : '本群没有账号被判定为 bot'"
              glyph="✓"
              compact
            />
          </article>
        </aside>
      </div>
    </template>
  </div>
</template>

<style scoped>
.members-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-head {
  padding: 10px 2px 2px;
}

.page-title {
  font-size: clamp(24px, 3.4vw, 34px);
  font-weight: 800;
  letter-spacing: -0.03em;
  margin: 8px 0 6px;
}

.page-sub {
  font-size: 13.5px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px;
}

.split {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 290px;
  gap: 16px;
  align-items: start;
}

.side {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.top-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.top-list li {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.top-no {
  width: 16px;
  font-size: 11.5px;
  color: var(--muted);
  text-align: center;
  flex: none;
}

.top-name {
  flex: 1;
  font-size: 13px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.top-count {
  font-size: 12px;
  color: var(--muted);
  flex: none;
}

.bot-mini {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.bot-mini li {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  padding-bottom: 5px;
  border-bottom: 1px dashed color-mix(in srgb, var(--border) 80%, transparent);
}

.bot-mini li:last-child {
  border-bottom: 0;
}

.bot-mini-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bot-mini-count {
  color: var(--muted);
  flex: none;
}

@media (max-width: 900px) {
  .split {
    grid-template-columns: 1fr;
  }
}
</style>
