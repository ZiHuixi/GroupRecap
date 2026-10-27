<script setup lang="ts">
defineProps<{
  label: string
  value: string | number
  hint?: string
  accent?: boolean
}>()
</script>

<template>
  <div class="tile" :class="{ accent }">
    <span class="tile-label">{{ label }}</span>
    <strong class="tile-value num">{{ value }}</strong>
    <span v-if="hint" class="tile-hint">{{ hint }}</span>
  </div>
</template>

<style scoped>
.tile {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 16px 18px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: linear-gradient(160deg, var(--panel-2), var(--panel));
  min-width: 0;
}

.tile-label {
  font-size: 12px;
  color: var(--muted);
  letter-spacing: 0.06em;
}

.tile-value {
  font-size: clamp(20px, 2.4vw, 27px);
  font-weight: 750;
  letter-spacing: -0.03em;
  line-height: 1.15;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tile-hint {
  font-size: 12px;
  color: var(--muted);
}

.tile.accent .tile-value {
  color: var(--accent);
}
</style>
