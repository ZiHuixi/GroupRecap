<script setup lang="ts">
// 设置页：AI 文案开关 + API Key（只存 localStorage，请求时带给后端）+ 头像来源。
// 曾经这里还有一张「主题」卡（四套页面配色），按 §1.11 整体下架了：
// 「主题」一词从此只指报告模板（templates/<id>/），设置页不再管它。
import { computed, ref } from 'vue'
import { settings, type AvatarSource } from '../store'
import AiCostSettings from '../components/edit/AiCostSettings.vue'
import QceSettings from '../components/edit/QceSettings.vue'
import AnalysisExecution from '../components/edit/AnalysisExecution.vue'

const saved = ref(false)
const reveal = ref(false)

//: 头像来源三档。这里不放进参数面板：它是「这台机器上的用户偏好」，
//: 不是这份报告的统计口径；放参数里会跟着报告一起被保存、被重新分析继承。
const avatarSources: { id: AvatarSource; name: string; desc: string }[] = [
  { id: "api", name: "接口现取", desc: "默认。报告直接引用 QQ 头像，生成和导出时不下载；查看需联网，地址包含 QQ 号，隐藏号码时不使用" },
  { id: "zip", name: "头像包", desc: "用 QCE 导出的 avatars.zip，可离线、可分享" },
  { id: "auto", name: "自动", desc: "有头像包就用包，没有就走接口" },
  { id: "none", name: "不取头像", desc: "一律显示昵称首字，不发任何请求" }
]
function save() {
  // settings 是 reactive 且已 watch → 自动写 localStorage，这里只给个反馈
  saved.value = true
  window.setTimeout(() => (saved.value = false), 2200)
}

function clearKey() {
  settings.apiKey = ''
  save()
}

const masked = computed(() => {
  const k = settings.apiKey
  if (!k) return ''
  if (reveal.value) return k
  return k.slice(0, 4) + '•'.repeat(Math.max(4, Math.min(24, k.length - 8))) + k.slice(-4)
})
</script>

<template>
  <div class="wrap settings-page">
    <header class="page-head">
      <p class="eyebrow">SETTINGS</p>
      <h1 class="page-title">设置</h1>
      <p class="page-sub muted">分析性能与运行设置保存在本机程序中；AI 密钥等个人偏好保存在这台电脑的浏览器里。</p>
    </header>
    <QceSettings />
    <AnalysisExecution />

    <article class="card card-lg block">
      <div class="section-title">
        <span class="dot"></span>
        <h2>AI 文案</h2>
      </div>
      <p class="block-desc muted">
        启用后可在编辑器点击“AI 文案”，一键为已放置模块生成旁白。位置、长度和写作要求由主题声明；生成后可以编辑、采用或恢复主题文案。
      </p>
      <label class="switch-row">
        <input v-model="settings.aiEnabled" type="checkbox" @change="save" />
        <span class="switch-track" aria-hidden="true"><i></i></span>
        <span>
          <b>启用 AI 文案</b>
          <em class="tiny muted">仅在主动点击生成时请求；关闭不会删除已采用的文案</em>
        </span>
      </label>
    </article>

    <article class="card card-lg block">
      <div class="section-title">
        <span class="dot"></span>
        <h2>API Key</h2>
      </div>
      <p class="block-desc muted">
        密钥通过 <code>X-API-Key</code> 传给本机后端，由后端请求你指定的模型服务。不会写入报告、导出文件或项目配置。
      </p>
      <div class="field">
        <label for="api-key">密钥</label>
        <div class="key-row">
          <input
            id="api-key"
            v-model="settings.apiKey"
            class="input"
            :type="reveal ? 'text' : 'password'"
            autocomplete="off"
            spellcheck="false"
            placeholder="sk-...（留空表示不携带）"
            @change="save"
          />
          <button class="btn btn-sm" type="button" @click="reveal = !reveal">{{ reveal ? '隐藏' : '显示' }}</button>
          <button class="btn btn-sm btn-ghost" type="button" :disabled="!settings.apiKey" @click="clearKey">清除</button>
        </div>
        <p v-if="settings.apiKey" class="tiny muted mono">{{ masked }}</p>
        <p class="tiny muted">
          注意：密钥以明文形式保存在浏览器 localStorage 中，公用电脑上请勿填写。
        </p>
      </div>
      <div class="field">
        <label for="ai-base-url">OpenAI 兼容接口地址</label>
        <input id="ai-base-url" v-model.trim="settings.aiBaseUrl" class="input" placeholder="https://api.openai.com/v1（留空使用此地址）" @change="save" />
        <p class="tiny muted">填写服务商提供的 API 根地址，包含 /v1（若服务商要求）。本机兼容服务可使用 http://localhost 地址。</p>
      </div>
      <div class="field">
        <label for="ai-model">模型名称</label>
        <input id="ai-model" v-model.trim="settings.aiModel" list="ai-provider-models" class="input" placeholder="填写服务商支持的模型名称" @change="save" />
        <p class="tiny muted">模型需支持聊天接口并能返回 JSON 文本。请按所用服务填写，不自动切换模型或重复请求。</p>
      </div>
    </article>

    <AiCostSettings />

    <article class="card card-lg block">
      <div class="section-title">
        <span class="dot"></span>
        <h2>头像来源</h2>
      </div>
      <p class="block-desc muted">
        默认从腾讯的头像接口按 QQ 号现取 —— 分析期一个字节都不下载，报告体积也小。
        <strong>接口会把 QQ 号明文发给腾讯</strong>；介意的话就关掉，报告里用昵称首字占位。
      </p>
      <div class="avatar-src">
        <button
          v-for="item in avatarSources"
          :key="item.id"
          class="avatar-src-card"
          :class="{ active: settings.avatarSource === item.id }"
          type="button"
          @click="settings.avatarSource = item.id; save()"
        >
          <span class="avatar-src-name">{{ item.name }}</span>
          <span class="avatar-src-desc tiny muted">{{ item.desc }}</span>
        </button>
      </div>
      <p class="tiny muted">
        选「头像包」或「自动」时，上传页会多出一个「头像包（可选）」的选择框；
        选「不取头像」时报告里所有头像位置都显示昵称首字。
      </p>
    </article>

    <p v-if="saved" class="saved-tip">已保存</p>
  </div>
</template>

<style scoped>
.settings-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 860px;
}

.page-head {
  padding: 10px 2px 2px;
}

.page-title {
  font-size: clamp(24px, 3.4vw, 32px);
  font-weight: 800;
  letter-spacing: -0.03em;
  margin: 8px 0 6px;
}

.page-sub {
  font-size: 13.5px;
}

.block {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.block-desc {
  font-size: 13px;
  line-height: 1.7;
}

.block code {
  font-size: 12px;
  padding: 1px 5px;
  border-radius: 5px;
  background: var(--panel-2);
  border: 1px solid var(--border);
}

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

.avatar-src-card.active {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--ring);
}

.avatar-src-name {
  font-size: 13.5px;
  font-weight: 700;
}

.avatar-src-desc {
  line-height: 1.4;
}

.err {
  color: #e5484d;
}

.saved-tip {
  position: fixed;
  bottom: 26px;
  left: 50%;
  transform: translateX(-50%);
  padding: 8px 18px;
  border-radius: 999px;
  background: var(--accent);
  color: var(--bg);
  font-size: 13px;
  font-weight: 700;
  box-shadow: var(--shadow);
}
</style>
