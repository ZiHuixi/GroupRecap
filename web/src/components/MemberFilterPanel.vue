<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { MemberFilterCandidate, MemberShieldMode } from '../types/analysis'

const props = withDefaults(defineProps<{
  members: MemberFilterCandidate[]
  excludeSelf: string[]
  excludeAll: string[]
  addressing?: 'uin' | 'uid' | 'alias'
  dropBots?: boolean
  loading?: boolean
  error?: string
  disabled?: boolean
  privacyRedacted?: boolean
  redactedExcludedCount?: number
  focusPid?: string
  compact?: boolean
}>(), {
  addressing: 'uin',
  dropBots: true,
  loading: false,
  error: '',
  disabled: false,
  privacyRedacted: false,
  redactedExcludedCount: 0,
  focusPid: '',
  compact: false,
})

const emit = defineEmits<{
  'update:excludeSelf': [value: string[]]
  'update:excludeAll': [value: string[]]
  retry: []
}>()

const search = ref('')
const tab = ref<'all' | 'shielded' | 'bots'>('all')
const listRef = ref<HTMLElement | null>(null)

const selfSet = computed(() => new Set(props.excludeSelf))
const allSet = computed(() => new Set(props.excludeAll))
const bots = computed(() => props.members.filter(member => member.isBot))
const shieldedCount = computed(() => {
  const combined = new Set([...props.excludeSelf, ...props.excludeAll])
  return combined.size
})
const hasUnshieldedBot = computed(() => bots.value.some(bot => !allSet.value.has(bot.pid)))

const filteredMembers = computed(() => {
  const query = search.value.trim().toLocaleLowerCase()
  return props.members.filter(member => {
    if (tab.value === 'shielded' && !selfSet.value.has(member.pid) && !allSet.value.has(member.pid)) return false
    if (tab.value === 'bots' && !member.isBot) return false
    if (!query) return true
    return [member.name, member.address, member.pid, ...member.aliases].some(
      text => text && text.toLocaleLowerCase().includes(query),
    )
  })
})

function modeOf(pid: string): MemberShieldMode {
  if (allSet.value.has(pid)) return 'all'
  if (selfSet.value.has(pid)) return 'self'
  return 'normal'
}

function setMode(pid: string, mode: MemberShieldMode) {
  if (props.disabled) return
  const nextSelf = props.excludeSelf.filter(key => key !== pid)
  const nextAll = props.excludeAll.filter(key => key !== pid)
  if (mode === 'self') nextSelf.push(pid)
  else if (mode === 'all') nextAll.push(pid)
  emit('update:excludeSelf', nextSelf)
  emit('update:excludeAll', nextAll)
}

function shieldAllBots() {
  if (props.disabled || !bots.value.length) return
  const botPids = new Set(bots.value.map(bot => bot.pid))
  const nextSelf = props.excludeSelf.filter(key => !botPids.has(key))
  const nextAll = [...new Set([...props.excludeAll, ...botPids])]
  emit('update:excludeSelf', nextSelf)
  emit('update:excludeAll', nextAll)
}

function clearAll() {
  if (props.disabled) return
  emit('update:excludeSelf', [])
  emit('update:excludeAll', [])
}

function aliasSummary(member: MemberFilterCandidate) {
  const extra = member.aliases.filter(alias => alias && alias !== member.name)
  return extra.slice(0, 3).join(' / ')
}

async function scrollToFocus() {
  if (!props.focusPid) return
  await nextTick()
  const rows = listRef.value?.querySelectorAll<HTMLElement>('[data-pid]')
  const target = rows ? Array.from(rows).find(el => el.dataset.pid === props.focusPid) : undefined
  target?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
}

watch(() => [props.focusPid, props.members.length, props.loading], () => {
  if (!props.loading && props.focusPid) void scrollToFocus()
}, { immediate: true })
</script>

<template>
  <div class="member-filter" :class="{ compact }">
    <p class="tiny muted member-explain">
      <strong>仅屏蔽本人</strong>：只移除 TA 自己发的消息，保留群友正常提及/回复；
      <strong>屏蔽含互动</strong>：适合功能性机器人，一并过滤其他人 @TA、回复 TA、拍一拍 TA 的消息。
    </p>
    <p v-if="privacyRedacted && redactedExcludedCount" class="desk-note tiny">
      已生效的 {{ redactedExcludedCount }} 位隐藏成员屏蔽将继续保留；以下仅展示当前可见成员。
    </p>

    <div class="member-toolbar">
      <input
        v-model="search"
        class="input"
        type="search"
        placeholder="搜索昵称、群名片或账号"
        aria-label="搜索成员"
        :disabled="disabled"
      />
      <div class="member-tabs" role="tablist" aria-label="成员筛选">
        <button type="button" role="tab" :aria-selected="tab === 'all'" @click="tab = 'all'">
          全部 <span class="num">{{ members.length }}</span>
        </button>
        <button type="button" role="tab" :aria-selected="tab === 'shielded'" @click="tab = 'shielded'">
          已屏蔽 <span class="num">{{ shieldedCount }}</span>
        </button>
        <button v-if="bots.length" type="button" role="tab" :aria-selected="tab === 'bots'" @click="tab = 'bots'">
          自动识别机器人 <span class="num">{{ bots.length }}</span>
        </button>
      </div>
    </div>

    <div v-if="hasUnshieldedBot || shieldedCount" class="member-quick-actions">
      <button
        v-if="hasUnshieldedBot"
        type="button"
        class="btn btn-sm"
        :disabled="disabled"
        @click="shieldAllBots"
      >
        将自动识别机器人全部设为含互动屏蔽
      </button>
      <button
        v-if="shieldedCount"
        type="button"
        class="btn btn-sm btn-ghost"
        :disabled="disabled"
        @click="clearAll"
      >
        清空全部屏蔽
      </button>
    </div>

    <p v-if="error" class="desk-alert" role="alert">
      {{ error }}
      <button type="button" class="btn btn-sm" @click="emit('retry')">重试</button>
    </p>
    <p v-else-if="loading" class="muted tiny" role="status">正在读取成员列表…</p>
    <p v-else-if="!filteredMembers.length" class="muted tiny empty-hint">
      {{ search.trim() ? '没有找到匹配的成员。' : tab === 'shielded' ? '尚未屏蔽任何成员。' : '当前范围内暂无成员记录。' }}
    </p>
    <div v-else ref="listRef" class="member-list">
      <article
        v-for="member in filteredMembers"
        :key="member.pid"
        :data-pid="member.pid"
        class="member-row"
        :class="{
          'is-focused': member.pid === focusPid,
          'is-shielded': modeOf(member.pid) !== 'normal',
        }"
      >
        <div class="member-info">
          <div class="member-title">
            <strong>{{ member.name }}</strong>
            <span
              v-if="member.isBot"
              class="pill pill-bot"
              :title="dropBots ? '系统已自动识别为机器人（默认仅剔除本人；设为「屏蔽含互动」可一并过滤他人 @/回复）' : '系统识别为疑似机器人'"
            >
              自动识别机器人
            </span>
          </div>
          <small class="muted num member-meta">
            <span>{{ member.messages.toLocaleString('zh-CN') }} 条</span>
            <span v-if="addressing === 'uin' && !privacyRedacted && member.address !== member.name">
              · {{ member.address }}
            </span>
            <span v-if="aliasSummary(member)"> · 曾用 {{ aliasSummary(member) }}</span>
          </small>
        </div>
        <div class="member-modes" role="group" :aria-label="`${member.name} 屏蔽模式`">
          <button
            type="button"
            :aria-pressed="modeOf(member.pid) === 'normal'"
            :disabled="disabled"
            @click="setMode(member.pid, 'normal')"
          >
            正常
          </button>
          <button
            type="button"
            :aria-pressed="modeOf(member.pid) === 'self'"
            :disabled="disabled"
            @click="setMode(member.pid, 'self')"
          >
            仅屏蔽本人
          </button>
          <button
            type="button"
            class="mode-all"
            :aria-pressed="modeOf(member.pid) === 'all'"
            :disabled="disabled"
            @click="setMode(member.pid, 'all')"
          >
            屏蔽含互动
          </button>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.member-filter { display: grid; gap: 10px; min-height: 0; }
.member-explain { line-height: 1.6; }
.member-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.member-toolbar .input { flex: 1 1 200px; min-height: var(--control-compact); padding: 5px 10px; font-size: var(--text-sm); }
.member-tabs { display: flex; flex-wrap: wrap; gap: 4px; }
.member-tabs button {
  padding: 5px 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--panel);
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 550;
}
.member-tabs button[aria-selected='true'] {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}
.member-quick-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.member-list {
  display: grid;
  gap: 6px;
  max-height: 46vh;
  overflow: auto;
  padding-right: 2px;
  scrollbar-width: thin;
}
.member-filter.compact .member-list { max-height: 280px; }
.member-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel);
}
.member-row.is-shielded {
  background: var(--panel-2);
  border-color: color-mix(in srgb, var(--accent) 30%, var(--border));
}
.member-row.is-focused {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--ring);
}
.member-info { min-width: 0; flex: 1 1 180px; display: grid; gap: 2px; }
.member-title { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-width: 0; }
.member-title strong { font-size: var(--text-sm); overflow-wrap: anywhere; }
.member-meta { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pill-bot { background: #fff2d7; color: #805619; border-color: #f0d7a0; }
.member-modes {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  flex-shrink: 0;
}
.member-modes button {
  padding: 4px 8px;
  border: 1px solid transparent;
  border-radius: 5px;
  background: transparent;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}
.member-modes button[aria-pressed='true'] {
  background: var(--panel);
  color: var(--fg);
  border-color: var(--border);
  font-weight: 600;
}
.member-modes button.mode-all[aria-pressed='true'] {
  background: var(--accent-soft);
  color: var(--accent);
  border-color: color-mix(in srgb, var(--accent) 35%, var(--border));
}
.empty-hint { padding: 14px 4px; text-align: center; }
</style>
