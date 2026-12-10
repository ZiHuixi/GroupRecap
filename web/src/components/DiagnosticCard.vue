<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { recoveryLabels, serializeDiagnostic, stages, type Diagnostic } from '../lib/diagnostics'

const props = defineProps<{ diagnostic: Diagnostic; preview?: boolean }>()
const text = computed(() => serializeDiagnostic(props.diagnostic))
const manual = ref(false)
const copied = ref(false)
const field = ref<HTMLTextAreaElement>()
watch(() => props.diagnostic.id, () => { manual.value = false; copied.value = false })

async function copy() {
  try {
    await navigator.clipboard.writeText(text.value)
    copied.value = true
  } catch {
    manual.value = true
    await nextTick()
    field.value?.focus()
    field.value?.select()
  }
}
</script>

<template>
  <section class="desk-alert diagnostic" aria-label="操作诊断">
    <strong>{{ stages[diagnostic.stage] || diagnostic.stage }} · {{ diagnostic.message }}</strong>
    <p>{{ recoveryLabels[diagnostic.recoveryState] || recoveryLabels.unknown }}。{{ diagnostic.nextAction }}。</p>
    <p class="tiny muted">{{ diagnostic.code }} · <code>{{ diagnostic.id }}</code></p>
    <div class="desk-actions">
      <button class="btn btn-sm" type="button" @click="copy">{{ copied ? '已复制诊断' : '复制诊断' }}</button>
      <slot />
    </div>
    <textarea v-if="manual || preview" ref="field" class="input diagnostic-text" aria-label="脱敏诊断内容"
      :value="text" rows="8" readonly spellcheck="false" />
  </section>
</template>

<style scoped>
.diagnostic { display: grid; gap: 5px; overflow-wrap: anywhere; }
.diagnostic p { margin: 0; }
.diagnostic-text { width: 100%; font-family: monospace; }
</style>
