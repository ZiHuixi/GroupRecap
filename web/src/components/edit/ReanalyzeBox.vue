<script setup lang="ts">
import { ref, watch } from 'vue'
import ItemParametersBox from './ItemParametersBox.vue'
import { fetchAnalysisParameters } from '../../api/params'
import type { AnalysisParameters } from '../../types/analysis'
const props = defineProps<{ reportId: string; disabled?: boolean }>()
const emit = defineEmits<{ (e: 'dirty', keys: string[]): void; (e: 'created', id: string): void }>()
const box = ref<{ expand: () => void } | null>(null)
const settings = ref<AnalysisParameters | null>(null)
const error = ref('')
watch(() => props.reportId, async id => {
  settings.value = null
  error.value = ''
  try {
    const data = await fetchAnalysisParameters(id)
    if (id === props.reportId) settings.value = data
  } catch (cause) {
    if (id === props.reportId) error.value = cause instanceof Error ? cause.message : String(cause)
  }
}, { immediate: true })
defineExpose({ expand: () => box.value?.expand() })
</script>

<template>
  <p v-if="error" role="alert">{{ error }}</p>
  <ItemParametersBox v-if="settings" ref="box" :settings="settings" :disabled="disabled" @dirty="emit('dirty', $event)" @created="emit('created', $event)" />
</template>
