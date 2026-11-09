<script setup lang="ts">
// 接龙榜定制卡：文本 / 次数 / 人数 / 时长 / 发起人
import type { ChainItem } from '../../../types'
import { dateTime, duration, num } from '../../../lib/format'
import EmptyState from '../../ui/EmptyState.vue'

defineProps<{ items: ChainItem[] }>()
</script>

<template>
  <EmptyState v-if="!items.length" compact />
  <ul v-else class="chain-list">
    <li v-for="(item, i) in items" :key="i" class="chain-item">
      <div class="chain-head">
        <span class="chain-rank num">#{{ i + 1 }}</span>
        <p class="chain-text" :title="String(item.text ?? '')">「{{ item.text || '（空）' }}」</p>
      </div>
      <dl class="chain-stats">
        <div>
          <dt>接了几次</dt>
          <dd class="num">{{ num(item.count) }}</dd>
        </div>
        <div>
          <dt>多少人</dt>
          <dd class="num">{{ num(item.senders) }}</dd>
        </div>
        <div>
          <dt>持续</dt>
          <dd class="num">{{ duration(item.duration_s) }}</dd>
        </div>
        <div>
          <dt>发起人</dt>
          <dd class="chain-init" :title="String(item.initiator ?? '')">{{ item.initiator || '未知' }}</dd>
        </div>
      </dl>
      <p v-if="item.start" class="chain-foot">开始于 {{ dateTime(item.start) }}</p>
    </li>
  </ul>
</template>

<style scoped>
.chain-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.chain-item {
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  background: var(--bg-soft);
  border: 1px solid var(--border);
}

.chain-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.chain-rank {
  font-size: 11px;
  color: var(--muted);
  flex: none;
}

.chain-text {
  font-size: 14.5px;
  font-weight: 650;
  line-height: 1.4;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  word-break: break-word;
}

.chain-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
  margin: 10px 0 0;
}

.chain-stats dt {
  font-size: 10.5px;
  color: var(--muted);
  letter-spacing: 0.04em;
}

.chain-stats dd {
  margin: 1px 0 0;
  font-size: 13px;
  font-weight: 700;
}

.chain-init {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px !important;
}

.chain-foot {
  margin-top: 8px;
  font-size: 11.5px;
  color: var(--muted);
}

@media (max-width: 520px) {
  .chain-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
