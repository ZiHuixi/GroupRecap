<script setup lang="ts">
// 成员表：可搜索（名字 / 别名 / 头衔 / QQ 号），支持排序与只看 bot。
import { computed, ref, watch } from 'vue'
import type { Sender } from '../../types'
import { avatarFor, reportId, senders } from '../../store'
import { avatarUrl, fetchPersons } from '../../api/analysis'
import { num } from '../../lib/format'
import Avatar from '../ui/Avatar.vue'
import EmptyState from '../ui/EmptyState.vue'

const props = withDefaults(defineProps<{
  compact?: boolean
  members?: Sender[]
  pageId?: string
  avatars?: Record<string, string>
}>(), { compact: false, members: undefined, pageId: '', avatars: undefined })

const rows = computed(() => props.members ?? senders.value)
const activeReportId = computed(() => props.pageId || reportId.value)

const query = ref('')
const onlyBots = ref(false)
const sortKey = ref<'message_count' | 'name' | 'analyzed_messages'>('message_count')

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  let list = [...rows.value]
  if (onlyBots.value) list = list.filter((s) => s.is_bot)
  if (q) {
    list = list.filter((s) => {
      const hay = [s.name, s.uin, s.key, s.title, ...(s.aliases ?? []), ...(s.nicknames ?? []), ...(s.remarks ?? []), ...(s.group_cards ?? [])]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      return hay.includes(q)
    })
  }
  const key = sortKey.value
  list.sort((a, b) => {
    if (key === 'name') return String(a.name).localeCompare(String(b.name), 'zh-CN')
    return (Number(b[key]) || 0) - (Number(a[key]) || 0)
  })
  return list
})

const total = computed(() => filtered.value.length)
const botCount = computed(() => rows.value.filter((s) => s.is_bot).length)

//: 个人页的地址不等于 uin：报告可以按 uin / 主键 / 摘要三档寻址，成员表手里
//: 只有 sender 行（有 uin 和 key，但没有地址）。所以拿一次名单接口把
//: 「uin / 名字 -> 地址」对上，对不上再按 uin、key 兜底 —— 宁可链接点进去是
//: 「没这个人」，也不要给一份猜出来的地址。
const addresses = ref<Record<string, string>>({})

async function loadAddresses(): Promise<void> {
  const id = String(activeReportId.value || '').trim()
  if (!id) return
  try {
    const data = await fetchPersons(id)
    const map: Record<string, string> = {}
    for (const row of data.persons) {
      const address = String(row.address || '').trim()
      if (!address) continue
      const uin = String(row.uin || '').trim()
      if (uin && !map['u:' + uin]) map['u:' + uin] = address
      const name = String(row.name || '').trim()
      if (name && !map['n:' + name]) map['n:' + name] = address
    }
    addresses.value = map
  } catch {
    //: 名单接口不可用（报告还在算）就先按 uin / key 拼，下回打开就好了。
  }
}

watch(activeReportId, () => { void loadAddresses() }, { immediate: true })

function personAddress(s: Sender): string {
  const uin = String(s.uin ?? '').trim()
  const name = String(s.name ?? '').trim()
  const hit = (uin ? addresses.value['u:' + uin] : '') || (name ? addresses.value['n:' + name] : '') || ''
  if (hit) return hit
  if (/^[0-9]{5,12}$/.test(uin)) return uin
  return String(s.key ?? '').trim()
}

function personHref(s: Sender): string {
  const id = String(activeReportId.value || '').trim()
  if (!id) return ''
  const address = personAddress(s)
  if (!address) return ''
  return '/p/' + encodeURIComponent(id) + '/' + encodeURIComponent(address)
}

function memberAvatar(s: Sender): string {
  const map = props.avatars
  const raw = map
    ? map[String(s.key || '')] || map[String(s.uin || '')] || map[String(s.name || '')] || ''
    : ''
  if (raw) return avatarUrl(activeReportId.value, raw)
  return avatarFor(s)
}

function aliasText(s: Sender): string {
  const aliases = (s.aliases ?? []).filter(Boolean)
  if (!aliases.length) return ''
  return aliases.slice(0, 3).join(' / ') + (aliases.length > 3 ? ` 等 ${aliases.length} 个` : '')
}

function extraNames(s: Sender): string[] {
  return [...(s.nicknames ?? []), ...(s.remarks ?? []), ...(s.group_cards ?? [])].filter(Boolean).slice(0, 4)
}
</script>

<template>
  <div class="members">
    <div class="members-bar">
      <div class="search">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" aria-hidden="true">
          <circle cx="11" cy="11" r="6.4" stroke="currentColor" stroke-width="1.7" />
          <path d="m16 16 4 4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
        </svg>
        <input v-model="query" class="search-input" type="search" placeholder="搜索名字 / 别名 / 头衔 / QQ 号" />
      </div>
      <div class="row">
        <label class="check">
          <input v-model="onlyBots" type="checkbox" />
          <span>只看 bot</span>
        </label>
        <select v-model="sortKey" class="select sort-select" aria-label="排序方式">
          <option value="message_count">按消息数</option>
          <option value="analyzed_messages">按纳入分析数</option>
          <option value="name">按名字</option>
        </select>
      </div>
    </div>

    <div class="members-meta tiny muted">
      共 {{ num(rows.length) }} 位成员<template v-if="botCount">（其中 {{ num(botCount) }} 位被识别为 bot）</template>
      <template v-if="query || onlyBots"> · 当前筛选 {{ num(total) }} 位</template>
    </div>

    <EmptyState v-if="!filtered.length" :text="query || onlyBots ? '没有匹配的成员' : '本群没有这类数据'" compact />

    <div v-else class="table-wrap">
      <table class="member-table">
        <thead>
          <tr>
            <th class="col-name">成员</th>
            <th class="col-title">头衔</th>
            <th class="col-count">消息数</th>
            <th class="col-bot">身份</th>
            <th v-if="activeReportId" class="col-page">台账</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in filtered" :key="s.key || s.uin || s.name">
            <td class="col-name">
              <div class="member-cell">
                <Avatar :src="memberAvatar(s)" :name="s.name" :size="30" />
                <div class="member-text">
                  <span class="member-name" :title="s.name">{{ s.name }}</span>
                  <span v-if="aliasText(s)" class="member-alias" :title="(s.aliases ?? []).join(' / ')">{{ aliasText(s) }}</span>
                  <span v-else-if="s.uin" class="member-alias">QQ {{ s.uin }}</span>
                </div>
              </div>
              <div v-if="extraNames(s).length" class="member-extra tiny muted">
                {{ extraNames(s).join(' · ') }}
              </div>
            </td>
            <td class="col-title">
              <span v-if="s.title" class="title-chip" :title="s.title">{{ s.title }}</span>
              <span v-else class="muted tiny">—</span>
            </td>
            <td class="col-count num">{{ num(s.message_count) }}</td>
            <td class="col-bot">
              <span v-if="s.is_bot" class="pill bot">bot</span>
              <span v-else class="pill human">成员</span>
            </td>
            <td v-if="activeReportId" class="col-page">
              <RouterLink v-if="personHref(s)" class="page-link" :to="personHref(s)">看台账 →</RouterLink>
              <span v-else class="muted tiny">—</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<style scoped>
.members {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.members-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.search {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 220px;
  max-width: 380px;
  padding: 8px 13px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-soft);
  color: var(--muted);
  transition: border-color 0.16s var(--ease), box-shadow 0.16s var(--ease);
}

.search:focus-within {
  border-color: color-mix(in srgb, var(--accent) 55%, var(--border));
  box-shadow: 0 0 0 3px var(--ring);
}

.search-input {
  border: 0;
  outline: none;
  background: transparent;
  color: var(--fg);
  font-size: 13px;
  width: 100%;
}

.search-input::placeholder {
  color: var(--muted);
}

.search-input::-webkit-search-cancel-button {
  filter: grayscale(1);
  opacity: 0.5;
}

.check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--muted);
  cursor: pointer;
  white-space: nowrap;
}

.check input {
  accent-color: var(--accent);
  width: 14px;
  height: 14px;
}

.sort-select {
  width: auto;
  min-width: 132px;
  padding: 6px 30px 6px 11px;
  font-size: 12.5px;
}

.table-wrap {
  overflow-x: auto;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
}

.member-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.member-table thead th {
  text-align: left;
  font-size: 11.5px;
  font-weight: 650;
  letter-spacing: 0.06em;
  color: var(--muted);
  padding: 9px 12px;
  background: var(--bg-soft);
  border-bottom: 1px solid var(--border);
  white-space: nowrap;
  position: sticky;
  top: 0;
  z-index: 1;
}

.member-table tbody tr {
  border-bottom: 1px solid color-mix(in srgb, var(--border) 60%, transparent);
}

.member-table tbody tr:last-child {
  border-bottom: 0;
}

.member-table tbody tr:hover {
  background: color-mix(in srgb, var(--accent) 5%, transparent);
}

.member-table td {
  padding: 8px 12px;
  vertical-align: middle;
}

.col-name {
  min-width: 200px;
}

.member-cell {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.member-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.35;
}

.member-name {
  font-weight: 650;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 240px;
}

.member-alias {
  font-size: 11px;
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 240px;
}

.member-extra {
  margin-top: 3px;
  padding-left: 39px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 320px;
}

.title-chip {
  display: inline-block;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 1px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  color: var(--accent);
  border: 1px solid color-mix(in srgb, var(--accent) 32%, transparent);
  background: var(--accent-soft);
  vertical-align: middle;
}

.col-count {
  text-align: right;
  font-weight: 700;
  white-space: nowrap;
}

.col-bot {
  white-space: nowrap;
  width: 72px;
}

.pill.bot {
  color: #e2707d;
  border-color: color-mix(in srgb, #e2707d 40%, transparent);
  background: color-mix(in srgb, #e2707d 12%, transparent);
}

.pill.human {
  color: var(--accent-2);
  border-color: color-mix(in srgb, var(--accent-2) 30%, transparent);
  background: var(--accent2-soft);
}

.col-page {
  width: 82px;
  white-space: nowrap;
}

.page-link {
  font-size: 12px;
  color: var(--accent);
  text-decoration: none;
  white-space: nowrap;
}

.page-link:hover {
  text-decoration: underline;
}

@media (max-width: 640px) {
  .col-title,
  .member-extra {
    display: none;
  }
}
</style>
