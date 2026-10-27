<script setup lang="ts">
export interface TabItem {
  id: string
  label: string
  badge?: string
}

defineProps<{ tabs: TabItem[]; modelValue: string }>()
const emit = defineEmits<{ (e: 'update:modelValue', value: string): void }>()

function onKeydown(e: KeyboardEvent, index: number, tabs: TabItem[]) {
  const dir = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
  if (!dir) return
  e.preventDefault()
  const next = tabs[(index + dir + tabs.length) % tabs.length]
  emit('update:modelValue', next.id)
}
</script>

<template>
  <div class="tabs" role="tablist">
    <button
      v-for="(tab, i) in tabs"
      :key="tab.id"
      class="tab"
      role="tab"
      type="button"
      :aria-selected="modelValue === tab.id"
      :class="{ active: modelValue === tab.id }"
      @click="emit('update:modelValue', tab.id)"
      @keydown="onKeydown($event, i, tabs)"
    >
      <span>{{ tab.label }}</span>
      <span v-if="tab.badge" class="tab-badge num">{{ tab.badge }}</span>
    </button>
  </div>
</template>

<style scoped>
.tabs {
  display: flex;
  gap: 3px;
  padding: 4px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--panel);
  width: fit-content;
  max-width: 100%;
  overflow-x: auto;
  scrollbar-width: none;
}

.tabs::-webkit-scrollbar {
  display: none;
}

.tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 0;
  background: transparent;
  padding: 7px 18px;
  border-radius: 999px;
  font-size: 13.5px;
  font-weight: 650;
  color: var(--muted);
  cursor: pointer;
  white-space: nowrap;
  transition: color 0.16s var(--ease), background 0.16s var(--ease);
}

.tab:hover {
  color: var(--fg);
}

.tab.active {
  color: var(--bg);
  background: var(--accent);
}

.tab-badge {
  font-size: 10.5px;
  padding: 0 5px;
  border-radius: 99px;
  background: color-mix(in srgb, var(--fg) 12%, transparent);
  color: inherit;
}

.tab.active .tab-badge {
  background: color-mix(in srgb, var(--bg) 22%, transparent);
}

@media (max-width: 560px) {
  .tab {
    padding: 7px 13px;
    font-size: 13px;
  }
}
</style>
