<script setup lang="ts">
import { computed, ref } from 'vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { settings, saveLocalSettings, type Settings, type AvatarSource } from '../store'
import { defaultCostOptions } from '../api/ai'
import AiCostSettings from '../components/edit/AiCostSettings.vue'
import QceSettings from '../components/edit/QceSettings.vue'
import AnalysisExecution from '../components/edit/AnalysisExecution.vue'

const draft = ref<Settings>(JSON.parse(JSON.stringify(settings)))
const qce = ref<InstanceType<typeof QceSettings>>()
const execution = ref<InstanceType<typeof AnalysisExecution>>()
const saving = ref(false)
const saveError = ref('')
const savedSection = ref('')
const reveal = ref(false)
const sections = [
  { id: 'sources', name: '数据与头像', icon: 'media' },
  { id: 'analysis', name: '分析性能', icon: 'progress' },
  { id: 'copy', name: 'AI 文案', icon: 'copy' },
] as const
const current = ref<(typeof sections)[number]['id']>('sources')

//: 头像来源三档。这里不放进参数面板：它是「这台机器上的用户偏好」，
//: 不是这份报告的统计口径；放参数里会跟着报告一起被保存、被重新分析继承。
const avatarSources: { id: AvatarSource; name: string; desc: string }[] = [
  { id: "api", name: "接口现取", desc: "默认。报告直接引用 QQ 头像，生成和导出时不下载；查看需联网，地址包含 QQ 号，隐藏号码时不使用" },
  { id: "zip", name: "头像包", desc: "用 QCE 导出的 avatars.zip，可离线、可分享" },
  { id: "auto", name: "自动", desc: "有头像包就用包，没有就走接口" },
  { id: "none", name: "不取头像", desc: "一律显示昵称首字，不发任何请求" }
]
function copyPreferences(options: Settings) {
  const { aiEnabled, apiKey, aiBaseUrl, aiModel, aiCostProfiles } = options
  const defaultCost = JSON.stringify(defaultCostOptions())
  const profiles = Object.fromEntries(Object.entries(aiCostProfiles).filter(([, value]) => JSON.stringify(value) !== defaultCost))
  return { aiEnabled, apiKey, aiBaseUrl, aiModel, aiCostProfiles: profiles }
}

const dirty = computed(() => {
  if (current.value === 'analysis') return !!execution.value?.dirty
  if (current.value === 'sources') return !!qce.value?.dirty || draft.value.avatarSource !== settings.avatarSource
  return JSON.stringify(copyPreferences(draft.value)) !== JSON.stringify(copyPreferences(settings))
})

function selectSection(section: typeof current.value) {
  current.value = section
  saveError.value = ''
  savedSection.value = ''
}

async function save() {
  if (!dirty.value || saving.value) return
  saving.value = true
  saveError.value = ''
  savedSection.value = ''
  const section = current.value
  try {
    if (section === 'analysis') await execution.value?.save()
    else if (section === 'sources') {
      await qce.value?.save()
      if (draft.value.avatarSource !== settings.avatarSource) saveLocalSettings({ avatarSource: draft.value.avatarSource })
    } else saveLocalSettings(JSON.parse(JSON.stringify(copyPreferences(draft.value))))
    savedSection.value = section
  } catch (error) { saveError.value = (error as Error).message }
  finally { saving.value = false }
}

const masked = computed(() => {
  const k = draft.value.apiKey
  if (!k) return ''
  if (reveal.value) return k
  return k.slice(0, 4) + '•'.repeat(Math.max(4, Math.min(24, k.length - 8))) + k.slice(-4)
})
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
              <div class="section-title">
                <h2>API Key</h2>
              </div>
              <div class="field">
                <label for="api-key">密钥</label>
                <div class="key-row">
                  <input
                    id="api-key"
                    v-model="draft.apiKey"
                    class="input"
                    :type="reveal ? 'text' : 'password'"
                    autocomplete="off"
                    spellcheck="false"
                    placeholder="sk-...（留空表示不携带）"
                  />
                  <button class="btn btn-sm" type="button" @click="reveal = !reveal">{{ reveal ? '隐藏' : '显示' }}</button>
                  <button class="btn btn-sm btn-ghost" type="button" :disabled="!draft.apiKey" @click="draft.apiKey = ''">清除</button>
                </div>
                <p v-if="draft.apiKey" class="tiny muted mono">{{ masked }}</p>
                <p class="desk-note"><WorkspaceIcon name="info" :size="16" />密钥以明文保存在本机浏览器，不写入报告。请勿在公用电脑填写。</p>
              </div>
              <div class="field">
                <label for="ai-base-url">OpenAI 兼容接口地址</label>
                <input id="ai-base-url" v-model.trim="draft.aiBaseUrl" class="input" placeholder="https://api.openai.com/v1（留空使用此地址）" />
              </div>
              <div class="field">
                <label for="ai-model">模型名称</label>
                <input id="ai-model" v-model.trim="draft.aiModel" list="ai-provider-models" class="input" placeholder="填写服务商支持的模型名称" />
              </div>
              <details class="desk-details">
                <summary>接口和模型填写说明</summary>
                <p class="tiny muted">使用服务商提供的接口根地址，按要求填写 /v1。本机服务可填写 localhost。模型需支持聊天接口和 JSON 返回。</p>
              </details>
            </article>

            <AiCostSettings :draft="draft" />
          </div>
          <div class="settings-body" v-show="current === 'analysis'"><AnalysisExecution ref="execution" /></div>
          <div class="settings-body" v-show="current === 'sources'">
            <QceSettings ref="qce" />
            <article class="desk-section block">
              <div class="section-title">
                <h2>头像来源</h2>
              </div>
              <p class="desk-note"><WorkspaceIcon name="info" :size="16" />使用腾讯头像接口时，QQ 号会发送给腾讯。</p>
              <div class="avatar-src">
                <button
                  v-for="item in avatarSources"
                  :key="item.id"
                  class="avatar-src-card"
                  :class="{ active: draft.avatarSource === item.id }"
                  :aria-pressed="draft.avatarSource === item.id"
                  type="button"
                  @click="draft.avatarSource = item.id"
                >
                  <span class="avatar-src-name">{{ item.name }}</span>
                  <span class="avatar-src-desc tiny muted">{{ item.desc }}</span>
                </button>
              </div>
            </article>

          </div>
        </fieldset>
        <footer class="panel-actions settings-actions">
          <p v-if="saveError" class="settings-save-error" role="alert">{{ saveError }}</p>
          <p v-else class="muted" role="status">{{ dirty ? '有未保存的更改' : savedSection === 'analysis' ? '已保存，下次分析时生效' : savedSection ? '已保存' : '' }}</p>
          <button class="btn btn-primary" :disabled="!dirty || saving || (current === 'sources' && qce?.busy)" @click="save">{{ saving ? '正在保存…' : '保存更改' }}</button>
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

.key-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.key-row .input {
  flex: 1;
  font-family: ui-monospace, monospace;
  letter-spacing: 0.02em;
}

.mono {
  font-family: ui-monospace, monospace;
}

.avatar-src {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 8px;
  margin-bottom: 10px;
}

.avatar-src-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--bg-soft);
  text-align: left;
  cursor: pointer;
  transition: border-color 0.16s var(--ease);
}

.avatar-src-card[aria-pressed=true] {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--ring);
}

.avatar-src-name {
  font-size: var(--text-body);
  font-weight: 700;
}

.avatar-src-desc {
  line-height: 1.4;
}

.settings-panel { min-width: 0; }
.settings-fields { min-width: 0; margin: 0; padding: 18px 20px; border: 0; }
.settings-actions { position: sticky; bottom: 0; z-index: 1; }
.settings-actions .btn { flex: none; }
.settings-save-error { color: var(--danger); overflow-wrap: anywhere; }
</style>
