<script setup lang="ts">
// 普通榜（entries）：名次 + 头像 + 名字 + 数值条。
// 视觉：前三名有奖牌色，其余用序号；数值条宽度按榜首归一。
import { computed } from 'vue'
import type { BoardEntry } from '../../../types'
import { num } from '../../../lib/format'
import Avatar from '../../ui/Avatar.vue'
import EmptyState from '../../ui/EmptyState.vue'

const props = withDefaults(
  defineProps<{
    entries: BoardEntry[]
    unit?: string
    /** 最多显示几条；0 = 全部 */
    limit?: number
    /** 数值单位换算（如 MB → GB），默认原样 */
    format?: (value: number) => string
    /**
     * 头像地址。默认不传 = 用名字首字占位。
     * 取舍页 / 候选页要传：那里的头像在候选包里是文件名，得走 /api/avatar。
     */
    avatar?: (row: BoardEntry) => string
  }>(),
  { unit: '', limit: 8, format: undefined, avatar: undefined }
)

const rows = computed(() => {
  const list = props.entries.slice(0, props.limit > 0 ? props.limit : props.entries.length)
  const max = Math.max(1, ...list.map((e) => Number(e.value) || 0))
  return list.map((entry, i) => {
    const value = Number(entry.value) || 0
    return {
      key: String(entry.sender_key ?? entry.uin ?? entry.name ?? i),
      rank: Number(entry.rank) || i + 1,
      name: String(entry.name ?? entry.uin ?? '未知'),
      uin: String(entry.uin ?? ''),
      display: withFilename(
        entry.display || (props.format ? props.format(value) : num(value) + (props.unit ? ' ' + props.unit : '')),
        entry
      ),
      avatarSrc: props.avatar ? props.avatar(entry) : '',
      value,
      ratio: value / max
    }
  })
})

/** 文件名是独立键（给隐私裁剪留的），展示时再拼回去。 */
function withFilename(display: string, entry: BoardEntry): string {
  const name = String(entry.filename ?? '').trim()
  return name ? display + ' · ' + name : display
}

const restCount = computed(() => Math.max(0, props.entries.length - rows.value.length))

function medal(rank: number): string {
  return rank === 1 ? 'gold' : rank === 2 ? 'silver' : rank === 3 ? 'bronze' : ''
}
</script>

<template>
  <EmptyState v-if="!entries.length" compact />
  <ol v-else class="rank-list">
    <li v-for="row in rows" :key="row.key" class="rank-row" :class="medal(row.rank)">
      <span class="rank-no num">{{ row.rank }}</span>
      <Avatar :src="row.avatarSrc" :name="row.name" :size="26" />
      <div class="rank-main">
        <div class="rank-line">
          <span class="rank-name" :title="row.name">{{ row.name }}</span>
          <span class="rank-value num">{{ row.display }}</span>
        </div>
        <div class="rank-bar" aria-hidden="true">
          <i :style="{ width: Math.max(2, row.ratio * 100) + '%' }"></i>
        </div>
      </div>
    </li>
  </ol>
  <p v-if="restCount > 0" class="rank-rest">还有 {{ restCount }} 位未展示</p>
</template>

<style scoped>
.rank-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.rank-row {
  display: grid;
  grid-template-columns: 24px 26px 1fr;
  align-items: center;
  gap: 9px;
}

.rank-no {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--muted);
  text-align: center;
}

.rank-row.gold .rank-no {
  color: #d9a441;
}
.rank-row.silver .rank-no {
  color: #9aa4b2;
}
.rank-row.bronze .rank-no {
  color: #b97a4a;
}

.rank-main {
  min-width: 0;
}

.rank-line {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.rank-name {
  font-size: 13.5px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rank-value {
  font-size: 12.5px;
  color: var(--muted);
  flex: none;
}

.rank-row.gold .rank-value {
  color: var(--accent);
  font-weight: 700;
}

.rank-bar {
  margin-top: 4px;
  height: 3px;
  border-radius: 99px;
  background: color-mix(in srgb, var(--fg) 8%, transparent);
  overflow: hidden;
}

.rank-bar i {
  display: block;
  height: 100%;
  border-radius: 99px;
  background: linear-gradient(90deg, var(--accent), color-mix(in srgb, var(--accent-2) 70%, var(--accent)));
  opacity: 0.85;
}

.rank-row.gold .rank-bar i {
  opacity: 1;
}

.rank-rest {
  margin-top: 10px;
  font-size: 12px;
  color: var(--muted);
  text-align: right;
}
</style>
