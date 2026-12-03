<script setup lang="ts">
import { onBeforeUnmount, ref, useId } from 'vue'
import WorkspaceIcon from './WorkspaceIcon.vue'

const props = defineProps<{
  item: string
  label: string
  description: string
  remove: () => Promise<void>
  disabled?: boolean
  disabledReason?: string
  direct?: boolean
  pendingLabel?: string
}>()

const trigger = ref<HTMLButtonElement>()
const popover = ref<HTMLElement>()
const dialog = ref<HTMLDialogElement>()
const cancellingButton = ref<HTMLButtonElement>()
const expanded = ref(false)
const pending = ref(false)
const error = ref('')
const id = useId()

function dismissActions() {
  if (popover.value?.matches(':popover-open')) popover.value.hidePopover()
}

function removePositionListeners() {
  window.removeEventListener('scroll', dismissActions, true)
  window.removeEventListener('resize', dismissActions)
}

function positionActions() {
  const anchor = trigger.value
  const panel = popover.value
  if (!anchor || !panel) return
  expanded.value = panel.matches(':popover-open')
  if (!expanded.value) { removePositionListeners(); return }

  const rect = anchor.getBoundingClientRect()
  const left = Math.max(8, Math.min(rect.right - panel.offsetWidth, window.innerWidth - panel.offsetWidth - 8))
  const below = rect.bottom + 6
  const top = below + panel.offsetHeight <= window.innerHeight - 8
    ? below
    : Math.max(8, rect.top - panel.offsetHeight - 6)
  Object.assign(panel.style, { left: `${left}px`, top: `${top}px` })
  panel.querySelector('button')?.focus()
  window.addEventListener('scroll', dismissActions, true)
  window.addEventListener('resize', dismissActions)
}

function openConfirmation() {
  dismissActions()
  trigger.value?.focus()
  error.value = ''
  dialog.value?.showModal()
  cancellingButton.value?.focus()
}

function closeConfirmation() {
  if (pending.value) return
  dialog.value?.close()
  trigger.value?.focus()
}

async function confirmDeletion() {
  if (pending.value) return
  pending.value = true
  error.value = ''
  try {
    await props.remove()
    dialog.value?.close()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    pending.value = false
  }
}

onBeforeUnmount(removePositionListeners)
</script>

<template>
  <div class="delete-list-action">
    <button v-if="direct" ref="trigger" type="button" class="btn btn-sm"
      :aria-label="`${label} · ${item}`" :disabled="disabled" :title="disabled ? disabledReason : undefined"
      @click="openConfirmation">{{ label }}</button>
    <button v-else ref="trigger" type="button" class="btn btn-sm btn-icon btn-ghost more-trigger"
      :aria-label="`更多操作 · ${item}`" :aria-controls="`${id}-actions`" :aria-expanded="expanded"
      :popovertarget="`${id}-actions`" :title="disabled && disabledReason ? disabledReason : '更多操作'" :disabled="disabled">
      <WorkspaceIcon name="more" :size="18" />
    </button>
    <div v-if="!direct" :id="`${id}-actions`" ref="popover" popover="auto" class="list-actions" @toggle="positionActions">
      <button type="button" class="delete-action" @click="openConfirmation"><WorkspaceIcon name="trash" :size="16" />{{ label }}</button>
    </div>
    <Teleport to="body">
      <dialog ref="dialog" class="delete-dialog" :aria-labelledby="`${id}-title`" :aria-describedby="`${id}-description`"
        @cancel.prevent="closeConfirmation">
        <form class="confirm-form" @submit.prevent="confirmDeletion">
          <span class="delete-symbol"><WorkspaceIcon name="trash" :size="20" /></span>
          <h2 :id="`${id}-title`">{{ label }}？</h2>
          <p class="selected-item">{{ item }}</p>
          <p :id="`${id}-description`" class="muted">{{ description }}</p>
          <p v-if="error" class="desk-alert" role="alert">{{ error }}</p>
          <div class="confirm-actions">
            <button ref="cancellingButton" type="button" class="btn" :disabled="pending" @click="closeConfirmation">取消</button>
            <button type="submit" class="btn confirm-delete" :disabled="pending">{{ pending ? pendingLabel || '正在删除…' : label }}</button>
          </div>
        </form>
      </dialog>
    </Teleport>
  </div>
</template>

<style scoped>
.delete-list-action { flex: none; display: inline-flex; }
.more-trigger { color: var(--muted); }
.more-trigger :deep(svg) { stroke-width: 2.8; }
.more-trigger[aria-expanded=true] { background: var(--bg-soft); color: var(--fg); }
.list-actions {
  position: fixed; inset: auto; margin: 0; padding: 4px; min-width: 148px;
  background: var(--panel); color: var(--fg); border: 1px solid var(--border);
  border-radius: var(--radius-sm); box-shadow: 0 8px 22px #19191d25;
}
.delete-action {
  display: flex; align-items: center; gap: 8px; width: 100%; padding: 7px 10px;
  border: 0; border-radius: 4px; background: transparent; color: var(--danger);
  font-size: var(--text-sm); text-align: left; white-space: nowrap;
}
.delete-action:hover, .delete-action:focus-visible { background: var(--danger-bg); }
.delete-dialog {
  width: min(420px, calc(100vw - 32px)); max-height: calc(100dvh - 32px); padding: 0;
  background: var(--panel); color: var(--fg); border: 1px solid var(--border);
  border-radius: var(--radius); box-shadow: var(--shadow); text-align: left;
}
.delete-dialog::backdrop { background: var(--veil); }
.confirm-form { display: grid; gap: 10px; padding: 24px; overflow-wrap: anywhere; text-align: left; }
.delete-symbol { display: grid; width: 36px; height: 36px; place-items: center; border-radius: var(--radius-sm); color: var(--danger); background: var(--danger-bg); }
.selected-item { font-weight: 650; }
.confirm-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; text-align: left; }
.confirm-delete { background: var(--danger); border-color: var(--danger); color: #fff; }
.confirm-delete:hover:not(:disabled) { background: color-mix(in srgb, var(--danger) 88%, #000); }
</style>
