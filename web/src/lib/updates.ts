import { computed, ref } from 'vue'
import { checkForUpdate, fetchUpdateStatus, type UpdateCheck } from '../api/settings'

export const updateStatus = ref<UpdateCheck>()
export const hasUpdates = computed(() => !!updateStatus.value && (
  updateStatus.value.available || Object.keys(updateStatus.value.templates).length > 0
))

let pendingStatus: Promise<void> | undefined
let manualCheck: Promise<void> | undefined
let manualRevision = 0

export function loadUpdateStatus() {
  if (manualCheck) return manualCheck
  const revision = manualRevision
  pendingStatus ??= fetchUpdateStatus()
    .then(result => { if (revision === manualRevision) updateStatus.value = result })
    .catch(() => undefined)
    .finally(() => { pendingStatus = undefined })
  return pendingStatus
}

export function checkUpdates() {
  if (manualCheck) return manualCheck
  manualRevision += 1
  manualCheck = checkForUpdate()
    .then(result => { updateStatus.value = result })
    .catch(async error => {
      try { updateStatus.value = await fetchUpdateStatus() } catch { /* Keep the previous result. */ }
      throw error
    })
    .finally(() => { manualCheck = undefined })
  return manualCheck
}
