<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { shutdownApp } from './api/settings'
import { hasUpdates, loadUpdateStatus, updateStatus } from './lib/updates'
import WorkspaceIcon from './components/WorkspaceIcon.vue'
import DiagnosticCard from './components/DiagnosticCard.vue'
import { latestDiagnostic } from './lib/diagnostics'
import groupRecapRailLogo from './assets/grouprecap-rail.svg?url'

const route = useRoute()
const router = useRouter()
const id = computed(() => String(route.params.id || ''))
const steps = [
  { name: 'candidates', label: '文字审核' },
  { name: 'theme', label: '选模板' },
  { name: 'editor', label: '编辑报告' },
]
const exiting = ref(false)
const exited = ref(false)
const exitError = ref('')
let updatePoll: number | undefined
let active = true

async function readUpdateStatus() {
  try { await loadUpdateStatus() } catch { /* The settings page handles manual check errors. */ }
  if (active && !exited.value && updateStatus.value?.checking) {
    updatePoll = window.setTimeout(readUpdateStatus, 1500)
  }
}

onMounted(readUpdateStatus)
onUnmounted(() => { active = false; window.clearTimeout(updatePoll) })

async function quit() {
  if (!window.confirm('退出后，本地服务将关闭。已保存的报告和导出文件会保留。')) return
  exiting.value = true
  exitError.value = ''
  try {
    if (route.name !== 'reports' && await router.push({ name: 'reports' })) return
    await shutdownApp()
    exited.value = true
  } catch (err) {
    exitError.value = err instanceof Error ? err.message : '退出失败'
  } finally {
    exiting.value = false
  }
}
</script>

<template>
  <div class="app-shell">
    <nav class="app-rail" aria-label="工作台导航" :inert="exited">
      <RouterLink class="rail-brand" :to="{ name: 'reports' }" aria-label="GroupRecap 首页" data-label="GroupRecap">
        <img :src="groupRecapRailLogo" width="28" height="28" alt="" />
      </RouterLink>
      <div class="rail-group">
        <RouterLink class="rail-item" active-class="" exact-active-class="" :class="{ 'rail-current': route.name === 'reports' }" :to="{ name: 'reports' }" aria-label="报告列表" data-label="报告列表">
          <WorkspaceIcon name="reports" />
        </RouterLink>
        <RouterLink class="rail-item" :class="{ 'rail-current': route.meta.source }" :to="{ name: 'history' }" aria-label="聊天记录" data-label="聊天记录">
          <WorkspaceIcon name="history" />
        </RouterLink>
      </div>
      <div v-if="id && route.name !== 'unavailable'" class="rail-group rail-steps" aria-label="当前报告">
        <RouterLink v-for="step in steps" :key="step.name" class="rail-item" :to="{ name: step.name, params: { id } }" :aria-label="step.label" :data-label="step.label">
          <WorkspaceIcon :name="step.name" />
        </RouterLink>
      </div>
      <div class="rail-bottom">
        <div class="rail-group">
          <RouterLink class="rail-item" :to="{ name: 'exports' }" aria-label="导出中心" data-label="导出中心">
            <WorkspaceIcon name="publish" />
          </RouterLink>
        </div>
        <div class="rail-group rail-system">
          <RouterLink class="rail-item" :to="hasUpdates ? { name: 'settings', query: { section: 'about' } } : { name: 'settings' }" :aria-label="hasUpdates ? '设置，有可用更新' : '设置'" :data-label="hasUpdates ? '有可用更新' : '设置'">
            <WorkspaceIcon name="settings" /><span v-if="hasUpdates" class="rail-update-dot" aria-hidden="true"></span>
          </RouterLink>
          <button class="rail-item" :disabled="exiting" aria-label="退出程序" data-label="退出程序" @click="quit">
            <WorkspaceIcon name="exit" />
          </button>
        </div>
      </div>
    </nav>
    <main class="app-main" :class="{ 'editor-main': route.name === 'editor' }">
      <p v-if="exitError" class="desk-alert app-alert" role="alert">{{ exitError }} <button class="btn btn-sm" @click="exitError = ''">关闭</button></p>
      <div v-if="exited" class="desk-page"><h1>GroupRecap 已退出</h1><p class="muted">现在可以关闭此页面。</p></div>
      <RouterView v-else v-slot="{ Component, route: current }">
        <component :is="Component" :key="current.path" />
      </RouterView>
      <aside v-if="latestDiagnostic && route.query.section !== 'diagnostics'" class="app-diagnostic">
        <DiagnosticCard :diagnostic="latestDiagnostic">
          <RouterLink class="btn btn-sm" :to="{ name: 'settings', query: { section: 'diagnostics', diagnostic: latestDiagnostic.id } }">诊断与反馈</RouterLink>
          <button class="btn btn-sm btn-ghost" type="button" @click="latestDiagnostic = undefined">关闭</button>
        </DiagnosticCard>
      </aside>
    </main>
  </div>
</template>

<style scoped>
.app-diagnostic { position: fixed; right: 16px; bottom: 16px; z-index: 30; width: min(420px, calc(100vw - 80px)); }
.app-diagnostic > section { background: var(--panel); box-shadow: 0 4px 18px #0003; }
</style>
