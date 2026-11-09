<script setup lang="ts">
import { computed } from 'vue'
import { VueDraggable } from 'vue-draggable-plus'
import type { LibraryDragPayload } from './LibraryPane.vue'

const props = defineProps<{ payload: LibraryDragPayload }>()
const emit = defineEmits<{
  (e: 'start', payload: LibraryDragPayload): void
  (e: 'end'): void
}>()

const items = computed(() => [props.payload])
const group = { name: 'report-editor', pull: 'clone' as const, put: false }

function onStart() {
  emit('start', props.payload)
}
</script>

<template>
  <VueDraggable
    :model-value="items"
    class="library-drag-source"
    :group="group"
    :sort="false"
    :force-fallback="true"
    :fallback-on-body="true"
    :fallback-tolerance="4"
    :animation="120"
    @start="onStart"
    @end="emit('end')"
  >
    <slot />
  </VueDraggable>
</template>

<style scoped>
.library-drag-source {
  display: contents;
}
</style>
