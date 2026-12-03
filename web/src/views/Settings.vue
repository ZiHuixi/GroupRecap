<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { aiProfileLabel, newAiProfile, settings, saveLocalSettings, type Settings } from '../store'
import { IMAGE_TIERS, IMAGE_TIER_DESCRIPTIONS, IMAGE_TIER_NOTE } from '../api/ai'
import { fetchStorage } from '../api/settings'
import { fetchAiModels, testAiConnection } from '../api/ai'
import { fetchAnalyses, fetchAnalysisStorage } from '../api/analysis'
import { fetchHistory, fetchHistoryStorage, historyDate } from '../api/napcat'
import TaskStorage from '../components/TaskStorage.vue'
import StorageCleanup from '../components/StorageCleanup.vue'
import { bytes } from '../lib/format'
import AiCostSettings from '../components/edit/AiCostSettings.vue'
import AiUsage from '../components/edit/AiUsage.vue'
import AnalysisExecution from '../components/edit/AnalysisExecution.vue'
import ExportLimitSettings from '../components/ExportLimitSettings.vue'
import VersionSettings from '../components/edit/VersionSettings.vue'

const draft = ref<Settings>(JSON.parse(JSON.stringify(settings)))
const execution = ref<InstanceType<typeof AnalysisExecution>>()
const exportLimits = ref<InstanceType<typeof ExportLimitSettings>>()
const saving = ref(false)
const saveError = ref('')
const savedSection = ref('')
const reveal = ref(false)
const editedProfileId = ref(draft.value.defaultAiProfileId)
const editedProfile = computed(() => draft.value.aiProfiles.find(profile => profile.id === editedProfileId.value))
watch(editedProfileId, () => { reveal.value = false })

const providerFields = [editedProfileId, () => editedProfile.value?.aiBaseUrl, () => editedProfile.value?.apiKey] as const
const modelList = shallowRef<{ state: 'pending' } | { state: 'ready'; models: string[] } | { state: 'error'; message: string }>()
watch(providerFields, () => { modelList.value = undefined }, { flush: 'sync' })

async function loadModels() {
  const profile = editedProfile.value
  if (!profile?.apiKey.trim() || modelList.value?.state === 'pending') return
  const pending = { state: 'pending' } as const
  modelList.value = pending
  try {
    const { models } = await fetchAiModels(profile)
    if (modelList.value === pending) modelList.value = { state: 'ready', models }
  } catch (error) {
    if (modelList.value === pending) modelList.value = { state: 'error', message: (error as Error).message }
  }
}

function selectModel(event: Event) {
  const model = (event.target as HTMLSelectElement).value
  if (model && editedProfile.value) editedProfile.value.aiModel = model
}

const connectionTest = shallowRef<{ state: 'pending' | 'success' } | { state: 'error'; message: string }>()
watch([...providerFields, () => editedProfile.value?.aiModel], () => { connectionTest.value = undefined }, { flush: 'sync' })

async function testConnection() {
  const profile = editedProfile.value
  if (!profile?.apiKey.trim() || connectionTest.value?.state === 'pending') return
  const pending = { state: 'pending' } as const
  connectionTest.value = pending
  try {
    await testAiConnection(profile)
    if (connectionTest.value === pending) connectionTest.value = { state: 'success' }
  } catch (error) {
    if (connectionTest.value === pending) connectionTest.value = { state: 'error', message: (error as Error).message }
  }
}

function addProfile() {
  const profile = newAiProfile(crypto.randomUUID())
  draft.value.aiProfiles.push(profile)
  if (!draft.value.defaultAiProfileId) draft.value.defaultAiProfileId = profile.id
  editedProfileId.value = profile.id
}

function removeProfile() {
  const profiles = draft.value.aiProfiles.filter(profile => profile.id !== editedProfileId.value)
  draft.value.aiProfiles = profiles
  if (draft.value.defaultAiProfileId === editedProfileId.value) draft.value.defaultAiProfileId = profiles[0]?.id ?? ''
  editedProfileId.value = draft.value.defaultAiProfileId
}
const storage = ref<Awaited<ReturnType<typeof fetchStorage>>>()
const storageLoading = ref(false)
const storageCleaning = ref(false)
const storageError = ref('')
const taskStorageError = ref('')
const captureTasks = ref<Awaited<ReturnType<typeof fetchHistory>>>([])
const analysisTasks = ref<Awaited<ReturnType<typeof fetchAnalyses>>['analyses']>([])
const sections = [
  { id: 'storage', name: '本机存储', icon: 'history' },
  { id: 'analysis', name: '分析性能', icon: 'progress' },
  { id: 'exports', name: '导出', icon: 'publish' },
  { id: 'copy', name: 'AI 文案', icon: 'copy' },
  { id: 'about', name: '关于与更新', icon: 'info' },
] as const
const sectionQuery = useRoute().query.section
const current = ref<(typeof sections)[number]['id']>(sectionQuery === 'copy' || sectionQuery === 'exports' || sectionQuery === 'about' ? sectionQuery : 'analysis')

const dirty = computed(() => {
  if (current.value === 'analysis') return !!execution.value?.dirty
  if (current.value === 'exports') return !!exportLimits.value?.dirty
  if (current.value === 'storage' || current.value === 'about') return false
  return JSON.stringify(draft.value) !== JSON.stringify(settings)
})

function selectSection(section: typeof current.value) {
  current.value = section
  saveError.value = ''
  savedSection.value = ''
  if (section === 'storage') void loadStorage()
}

async function loadAnalysisTasks() {
  const tasks: typeof analysisTasks.value = []
  const limit = 500
  while (true) {
    const { analyses } = await fetchAnalyses(limit, tasks.length)
    tasks.push(...analyses)
    if (analyses.length < limit) return tasks
  }
}

async function loadStorage() {
  if (storageLoading.value) return
  storageLoading.value = true
  storageError.value = ''
  taskStorageError.value = ''
  const [data, captures, analyses] = await Promise.allSettled([fetchStorage(), fetchHistory(), loadAnalysisTasks()])
  if (data.status === 'fulfilled') storage.value = data.value
  else storageError.value = (data.reason as Error).message
  captureTasks.value = captures.status === 'fulfilled' ? captures.value : []
  analysisTasks.value = analyses.status === 'fulfilled' ? analyses.value : []
  if (captures.status === 'rejected' || analyses.status === 'rejected') taskStorageError.value = '部分任务明细暂不可用。'
  storageLoading.value = false
}

async function save() {
  if (!dirty.value || saving.value) return
  saving.value = true
  saveError.value = ''
  savedSection.value = ''
  const section = current.value
  try {
    if (section === 'analysis') await execution.value?.save()
    else if (section === 'exports') await exportLimits.value?.save()
    else saveLocalSettings(JSON.parse(JSON.stringify(draft.value)))
    savedSection.value = section
  } catch (error) { saveError.value = (error as Error).message }
  finally { saving.value = false }
}

</script>

<template>
  <div class="desk-page settings-page">
    <header class="desk-heading"><div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="settings" :size="22" /></span><h1>设置</h1></div></header>
    <div class="settings-columns">
      <nav class="settings-nav" aria-label="设置分类">
        <button v-for="section in sections" :key="section.id" type="button" :aria-pressed="current === section.id" :disabled="saving" @click="selectSection(section.id)"><WorkspaceIcon :name="section.icon" :size="17" />{{ section.name }}</button>
      </nav>
      <div class="card settings-panel">
        <fieldset class="settings-fields" :disabled="saving">
          <div class="settings-body" v-show="current === 'copy'">
            <article class="desk-section block">
              <div class="section-title">
                <h2>AI 文案</h2>
              </div>
              <label class="switch-row">
                <input v-model="draft.aiEnabled" type="checkbox" />
                <span class="switch-track" aria-hidden="true"><i></i></span>
                <span>
                  <b>启用 AI 文案</b>
                  <em class="tiny muted">仅在主动点击生成时请求；关闭不会删除已采用的文案</em>
                </span>
              </label>
            </article>

            <article class="desk-section block">
              <div class="section-title"><h2>模型配置</h2></div>
              <div class="profile-actions">
                <div v-if="draft.aiProfiles.length" class="field profile-picker">
                  <label for="edit-ai-profile">编辑配置</label>
                  <select id="edit-ai-profile" v-model="editedProfileId" class="input">
                    <option v-for="profile in draft.aiProfiles" :key="profile.id" :value="profile.id">
                      {{ aiProfileLabel(profile) }}{{ profile.id === draft.defaultAiProfileId ? '（默认）' : '' }}
                    </option>
                  </select>
                </div>
                <button class="btn btn-sm" type="button" @click="addProfile">新增配置</button>
              </div>
              <p v-if="!editedProfile" class="muted">添加模型配置后，即可在报告中选择它来生成文案。</p>
              <template v-else>
                <div class="field">
                  <label for="ai-profile-name">配置名称</label>
                  <input id="ai-profile-name" v-model.trim="editedProfile.name" class="input" maxlength="80" placeholder="例如：工作账号 · 日常文案" />
                </div>
                <div class="field">
                  <label for="ai-base-url">OpenAI 兼容接口地址</label>
                  <input id="ai-base-url" v-model.trim="editedProfile.aiBaseUrl" class="input" maxlength="500" placeholder="https://api.openai.com/v1（留空使用此地址）" />
                  <p class="tiny muted ai-endpoint-help">Gemini 官方兼容地址为 <code>https://generativelanguage.googleapis.com/v1beta/openai/</code>。使用中转站时，填写它提供的 Base URL。</p>
                </div>
                <div class="field">
                  <label for="api-key">API Key</label>
                  <div class="key-row">
                    <input id="api-key" v-model.trim="editedProfile.apiKey" class="input" :type="reveal ? 'text' : 'password'" autocomplete="off" spellcheck="false" />
                    <button class="btn btn-sm" type="button" @click="reveal = !reveal">{{ reveal ? '隐藏' : '显示' }}</button>
                    <button class="btn btn-sm btn-ghost" type="button" :disabled="!editedProfile.apiKey" @click="editedProfile.apiKey = ''">清除</button>
                  </div>
                  <p class="desk-note"><WorkspaceIcon name="info" :size="16" />密钥以明文保存在当前浏览器。请勿在公用电脑填写。</p>
                  <p class="tiny muted">测试使用当前表单发送一条简短请求，可能消耗服务额度。</p>
                </div>
                <div class="field">
                  <label for="ai-model">模型名称</label>
                  <div class="model-row">
                    <input id="ai-model" v-model.trim="editedProfile.aiModel" class="input" maxlength="120" placeholder="填写服务商支持的模型名称" />
                    <button class="btn btn-sm" type="button" :disabled="!editedProfile.apiKey.trim() || modelList?.state === 'pending'" @click="loadModels">
                      {{ modelList?.state === 'pending' ? '正在获取…' : '获取模型' }}
                    </button>
                  </div>
                  <div v-if="modelList?.state === 'error'" class="desk-alert connection-result" role="alert">
                    {{ modelList.message }}<br />也可以手动填写模型名称。
                  </div>
                  <template v-else-if="modelList?.state === 'ready'">
                    <p v-if="!modelList.models.length" class="tiny muted" role="status">服务商返回了空列表，可以手动填写模型名称。</p>
                    <template v-else>
                      <label for="ai-model-choice">从列表选择模型（{{ modelList.models.length }} 个）</label>
                      <select id="ai-model-choice" class="input" :value="modelList.models.includes(editedProfile.aiModel) ? editedProfile.aiModel : ''" @change="selectModel">
                        <option value="" disabled>选择模型</option>
                        <option v-for="model in modelList.models" :key="model" :value="model">{{ model }}</option>
                      </select>
                    </template>
                  </template>
                </div>
                <div class="field">
                  <label class="row"><input v-model="editedProfile.streamCopy" type="checkbox"> 流式接收文案</label>
                  <p class="tiny muted">兼容接口支持流式时，批量工作台会显示已收到的响应片段和最近回传时间。</p>
                </div>
                <div class="field">
                  <label for="ai-copy-timeout">文案读取超时（秒）</label>
                  <input id="ai-copy-timeout" v-model.number="editedProfile.copyReadTimeout" type="number" min="30" max="600" step="1" class="input" />
                  <p class="tiny muted">默认 180 秒。流式请求按连续没有收到数据的时间计算，单批最长等候 15 分钟。</p>
                </div>
                <div class="profile-actions">
                  <button class="btn btn-sm" type="button" :disabled="editedProfile.id === draft.defaultAiProfileId" @click="draft.defaultAiProfileId = editedProfile.id">设为生成默认</button>
                  <button class="btn btn-sm btn-ghost" type="button" @click="removeProfile">删除此配置</button>
                </div>
              </template>
            </article>

            <article class="desk-card">
              <div class="field">
                <label for="ai-image-tier">默认识图档位</label>
                <select id="ai-image-tier" v-model="draft.aiImageTier" class="input" aria-describedby="ai-image-tier-description">
                  <option v-for="(label,tier) in IMAGE_TIERS" :key="tier" :value="tier">{{ label }}</option>
                </select>
                <p id="ai-image-tier-description" class="tiny muted">{{ IMAGE_TIER_DESCRIPTIONS[draft.aiImageTier] }} {{ IMAGE_TIER_NOTE }}</p>
              </div>
            </article>
            <AiCostSettings v-if="editedProfile" :cost-options="editedProfile.costOptions" />
            <AiUsage />
          </div>
          <div class="settings-body" v-show="current === 'analysis'"><AnalysisExecution ref="execution" /></div>
          <div class="settings-body" v-show="current === 'exports'"><ExportLimitSettings ref="exportLimits" /></div>
          <section v-if="current === 'storage'" class="settings-body desk-section" aria-labelledby="storage-heading">
            <div class="row storage-heading">
              <h2 id="storage-heading">本机存储</h2>
              <button class="btn btn-sm" type="button" :disabled="storageLoading || storageCleaning" @click="loadStorage">刷新</button>
            </div>
            <p v-if="storageLoading" class="muted" role="status">正在统计数据目录…</p>
            <p v-if="storageError" class="desk-alert" role="alert">{{ storageError }}<template v-if="storage">，当前显示上次统计。</template></p>
            <template v-if="storage">
              <dl class="desk-overview"><div><dt>数据目录总大小</dt><dd>{{ bytes(storage.bytes) }}</dd></div></dl>
              <div class="field">数据目录 <code class="storage-path muted">{{ storage.root }}</code></div>
              <StorageCleanup :items="storage.cleanup" :loading="storageLoading || !!storageError"
                @busy="storageCleaning = $event" @cleaned="loadStorage" />
              <table v-if="storage.rows.length" class="desk-table storage-table" aria-label="磁盘占用明细">
                <thead><tr><th scope="col">类别</th><th scope="col">大小</th></tr></thead>
                <tbody>
                  <tr v-for="row in storage.rows" :key="row.key">
                    <th scope="row">{{ row.label }}</th><td class="num">{{ bytes(row.bytes) }}</td>
                  </tr>
                </tbody>
              </table>
              <section aria-labelledby="task-storage-heading" class="storage-tasks">
                <h3 id="task-storage-heading">按任务查看</h3>
                <p v-if="taskStorageError" class="muted" role="status">{{ taskStorageError }}</p>
                <p v-if="!captureTasks.length && !analysisTasks.length && !taskStorageError" class="muted">暂无聊天获取或分析任务。</p>
                <template v-if="captureTasks.length">
                  <h4>聊天获取</h4>
                  <TaskStorage v-for="task in captureTasks" :key="task.id"
                    :label="`${task.spec.name || task.spec.group} · ${historyDate(task.spec.start)} 至 ${historyDate(task.spec.end)}`"
                    :load="() => fetchHistoryStorage(task.id)" />
                </template>
                <template v-if="analysisTasks.length">
                  <h4>分析</h4>
                  <TaskStorage v-for="task in analysisTasks" :key="task.analysisId"
                    :label="`${task.group.name || '群聊报告'} · ${task.createdAt.replace('T', ' ').slice(0, 19)} · ${task.analysisId.slice(-6)}`"
                    :load="() => fetchAnalysisStorage(task.analysisId)" />
                </template>
              </section>
            </template>
          </section>
          <VersionSettings v-if="current === 'about'" class="settings-body" />
        </fieldset>
        <footer v-if="current !== 'storage' && current !== 'about'" class="panel-actions settings-actions">
          <template v-if="current === 'copy'">
            <p v-if="connectionTest?.state === 'error'" class="desk-alert connection-result" role="alert">{{ connectionTest.message }}</p>
            <p v-else-if="connectionTest?.state === 'success'" class="connection-result" role="status">连接成功，模型已返回文本。</p>
          </template>
          <div class="settings-action-row">
            <p v-if="saveError" class="settings-save-error" role="alert">{{ saveError }}</p>
            <p v-else class="muted" role="status">{{ dirty ? '有未保存的更改' : savedSection === 'analysis' ? '已保存，下次分析时生效' : savedSection ? '已保存' : '' }}</p>
            <div class="desk-actions">
              <button v-if="current === 'copy' && editedProfile" class="btn" type="button"
                :disabled="!editedProfile.apiKey.trim() || connectionTest?.state === 'pending' || saving" @click="testConnection">
                {{ connectionTest?.state === 'pending' ? '正在测试…' : '测试连接' }}
              </button>
              <button class="btn btn-primary" :disabled="!dirty || saving" @click="save">{{ saving ? '正在保存…' : '保存更改' }}</button>
            </div>
          </div>
        </footer>
      </div>
    </div>
  </div>
</template>

<style scoped>
.settings-columns { display: grid; grid-template-columns: 176px minmax(0, 1fr); gap: 28px; align-items: start; }
.settings-nav { position: sticky; top: 16px; display: grid; gap: 4px; padding-right: 12px; border-right: 1px solid var(--border); }
.settings-nav button { display: flex; align-items: center; gap: 8px; border: 1px solid transparent; border-radius: var(--radius-sm); background: transparent; min-height: var(--control); padding: 8px 10px; text-align: left; }
.settings-nav button:hover { background: var(--panel-2); }
.settings-nav button[aria-pressed=true] { color: var(--accent); background: var(--accent-soft); }
.settings-body { display: grid; align-content: start; gap: 16px; min-width: 0; }
.settings-body > :deep(.card) { padding: 0 0 14px; border: 0; border-bottom: 1px solid var(--border); border-radius: 0; }
.block .section-title { margin: 0; }
.switch-row input:focus-visible + .switch-track { outline: 2px solid var(--accent); outline-offset: 2px; }

.switch-row {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
}

.switch-row input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.switch-row > span:last-child {
  display: flex;
  flex-direction: column;
  line-height: 1.35;
}

.switch-row em {
  font-style: normal;
}

.switch-track {
  position: relative;
  width: 42px;
  height: 23px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--fg) 14%, transparent);
  border: 1px solid var(--border);
  flex: none;
  transition: background 0.18s var(--ease);
}

.switch-track i {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 17px;
  height: 17px;
  border-radius: 50%;
  background: var(--fg);
  transition: transform 0.18s var(--ease), background 0.18s var(--ease);
}

.switch-row input:checked + .switch-track {
  background: var(--accent);
}

.switch-row input:checked + .switch-track i {
  transform: translateX(19px);
  background: var(--bg);
}

.key-row, .model-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.model-row .input { flex: 1; min-width: 0; }
.model-row .btn { flex: none; }
#ai-model-choice { width: 100%; min-width: 0; }

.key-row .input {
  flex: 1;
  font-family: ui-monospace, monospace;
  letter-spacing: 0.02em;
}

.profile-actions { display: flex; align-items: end; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.profile-picker { flex: 1 1 260px; min-width: 0; margin: 0; }
.profile-picker .input { width: 100%; }

.settings-panel { min-width: 0; }
.settings-fields { min-width: 0; margin: 0; padding: 18px 20px; border: 0; }
.settings-actions { position: sticky; bottom: 0; z-index: 1; display: grid; gap: 8px; }
.settings-action-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.settings-action-row .desk-actions { margin-inline-start: auto; }
.settings-actions .btn { flex: none; }
.settings-save-error { color: var(--danger); overflow-wrap: anywhere; }
.connection-result { margin: 0; white-space: pre-wrap; }
.connection-result.desk-alert { max-height: 30vh; overflow: auto; }
.ai-endpoint-help { overflow-wrap: anywhere; }
.storage-heading { justify-content: space-between; }
.storage-path { overflow-wrap: anywhere; }
.storage-table { margin-top: 12px; }
.storage-tasks { display: grid; gap: 8px; }
.storage-tasks h3, .storage-tasks h4 { margin: 8px 0 0; }
.storage-tasks :deep(.task-storage) { padding: 8px 0; border-bottom: 1px solid var(--border); }
.storage-table tbody th { font-weight: normal; }
.storage-table tr > :last-child { text-align: right; white-space: nowrap; }
</style>
