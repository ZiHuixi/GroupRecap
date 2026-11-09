<script setup lang="ts">
// 单文件最大：文件名 / 大小 / 发送者
import type { BiggestFileItem } from '../../../types'
import { dateTime, mbToSize, num } from '../../../lib/format'
import EmptyState from '../../ui/EmptyState.vue'

defineProps<{ items: BiggestFileItem[] }>()
</script>

<template>
  <EmptyState v-if="!items.length" compact />
  <ul v-else class="file-list">
    <li v-for="(item, i) in items" :key="i" class="file-item">
      <span class="file-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="17" height="17" fill="none">
          <path d="M6 3.5h7.5L19 9v11.5H6z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
          <path d="M13.2 3.6V9H19" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
        </svg>
      </span>
      <div class="file-main">
        <p class="file-name" :title="String(item.filename ?? '')">{{ item.filename || '未命名文件' }}</p>
        <p class="file-sub">
          {{ item.name || item.uin || '未知' }}
          <template v-if="item.ts"> · {{ dateTime(item.ts) }}</template>
        </p>
      </div>
      <span class="file-size num">{{ mbToSize(item.mb) }}</span>
    </li>
  </ul>
  <p v-if="items.length === 1" class="file-note">
    仅统计导出中带体积信息的文件（{{ num(1) }} 份），不含图片与视频内容本身。
  </p>
</template>

<style scoped>
.file-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.file-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: var(--radius-sm);
  background: var(--bg-soft);
  border: 1px solid var(--border);
}

.file-icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  flex: none;
  border-radius: 9px;
  background: var(--accent-soft);
  color: var(--accent);
}

.file-main {
  min-width: 0;
  flex: 1;
}

.file-name {
  font-size: 13.5px;
  font-weight: 650;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-sub {
  font-size: 11.5px;
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-size {
  flex: none;
  font-size: 13px;
  font-weight: 700;
  color: var(--accent);
}

.file-note {
  margin-top: 10px;
  font-size: 11.5px;
  color: var(--muted);
  line-height: 1.5;
}
</style>
