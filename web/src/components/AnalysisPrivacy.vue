<script setup lang="ts">
import PrivacySettings from './PrivacySettings.vue'
import type { Privacy } from '../types/analysis'
import type { ProviderPrivacyLabels } from '../api/providers'

const privacy = defineModel<Privacy>({ required: true })
defineProps<{ disabled?: boolean; labels?: ProviderPrivacyLabels }>()
</script>

<template>
  <fieldset class="analysis-privacy" :disabled="disabled">
    <legend>分析快照隐私</legend>
    <p class="muted">选择这份分析快照保留的字段。当前版本会读取原始记录进行统计，再对写出的快照应用这些选项。原始记录仍保存在本机。</p>
    <PrivacySettings v-model="privacy" :disabled="disabled" :labels="labels" context="analysis" />
  </fieldset>
</template>

<style scoped>
.analysis-privacy { display: grid; gap: 10px; min-width: 0; margin: 0; padding: 12px 16px 16px; border: 1px solid var(--border); border-radius: var(--radius-sm); }
legend { padding-inline: 6px; font-size: var(--text-label); font-weight: 650; }
</style>
