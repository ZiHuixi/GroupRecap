<script setup lang="ts">
// 独立的「成员」页（路由 /members）。报告页里也有一个成员 tab，
// 这个页面给需要专注翻名单的场景，额外展示 bot 汇总与统计。
import { computed } from 'vue'
import { bots, groupName, report, senderCount, senders, totalMessages } from '../store'
import { num } from '../lib/format'
import MembersTable from '../components/MembersTable.vue'
import StatTile from '../components/StatTile.vue'
import EmptyState from '../components/EmptyState.vue'
import Avatar from '../components/Avatar.vue'

const botCount = computed(() => senders.value.filter((s) => s.is_bot).length)
const humanCount = computed(() => senders.value.length - botCount.value)
const avg = computed(() => Math.round(totalMessages.value / Math.max(1, senders.value.length)))
const top = computed(() => [...senders.value].sort((a, b) => (b.message_count ?? 0) - (a.message_count ?? 0)).slice(0, 5))
</script>

<template>
  <div class="wrap members-page">
    <header class="page-head">
      <div>
        <p class="eyebrow">MEMBERS</p>
        <h1 class="page-title">{{ groupName }} 的成员</h1>
        <p class="page-sub muted">共 {{ num(senderCount) }} 位发言者，按 QQ 号合并多开小号后的结果。</p>
      </div>
    </header>

    <EmptyState v-if="!senders.length" text="本群没有这类数据（没有成员信息）" />

    <template v-else>
      <div class="stat-grid">
        <StatTile label="发言成员" :value="num(senders.length)" accent />
        <StatTile label="人类成员" :value="num(humanCount)" />
        <StatTile label="识别为 bot" :value="num(botCount)" :hint="botCount ? '已从榜单统计中剔除' : '没有 bot'" />
        <StatTile label="人均消息" :value="num(avg)" hint="按全部消息计" />
      </div>

      <div class="split">
        <article class="card card-lg">
          <div class="section-title">
            <span class="dot"></span>
            <h2>成员名单</h2>
          </div>
          <MembersTable />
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
                <Avatar :src="report?.avatars?.[s.uin || ''] || ''" :name="s.name" :size="26" />
                <span class="top-name">{{ s.name }}</span>
                <span class="top-count num">{{ num(s.message_count) }}</span>
              </li>
            </ol>
            <EmptyState v-if="!top.length" compact />
          </article>

          <article class="card card-lg">
            <div class="section-title">
              <span class="dot"></span>
              <h2>被过滤的 bot</h2>
            </div>
            <ul v-if="bots.length" class="bot-mini">
              <li v-for="(b, i) in bots" :key="b.key || b.uin || i">
                <span class="bot-mini-name">{{ b.name || b.uin }}</span>
                <span class="bot-mini-count num">{{ num(b.message_count) }}</span>
              </li>
            </ul>
            <EmptyState v-else text="本群没有账号被判定为 bot" glyph="✓" compact />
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
