<script setup lang="ts">
const start = defineModel<string>('start', { required: true })
const end = defineModel<string>('end', { required: true })
defineProps<{ disabled?: boolean; hint?: string }>()
</script>

<template>
  <fieldset class="date-fields" :disabled="disabled">
    <legend>获取范围（北京时间）</legend>
    <label class="field">开始日期<input v-model="start" class="input" type="date" required /></label>
    <label class="field">结束日期<input v-model="end" class="input" type="date" required /></label>
    <p v-if="hint" class="muted">{{ hint }}</p>
  </fieldset>
</template>

<style scoped>
.date-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 0; }
.date-fields p { margin: 0; grid-column: 1 / -1; }
</style>
