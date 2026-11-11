<script setup lang="ts">
// 设置页：AI 文案开关 + API Key（只存 localStorage，请求时带给后端）+ 头像来源。
// 曾经这里还有一张「主题」卡（四套页面配色），按 §1.11 整体下架了：
// 「主题」一词从此只指报告模板（templates/<id>/），设置页不再管它。
import { computed, onMounted, ref } from 'vue'
import { settings, type AvatarSource } from '../store'
import { fetchAddressing, saveAddressing } from '../api/settings'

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
//: 个人页寻址档存在**服务端**（本机 SQLite），不是浏览器偏好：
//: hmac 档的密钥要跟报告一起用，换个浏览器也得是同一套地址。
const addressing = ref<'uin' | 'key' | 'hmac'>('uin')
const hasHmacKey = ref(false)
const addressingError = ref('')
const addressingSaving = ref(false)
const addressingModes: { id: 'uin' | 'key' | 'hmac'; name: string; desc: string }[] = [
  { id: 'uin', name: '明文 QQ 号', desc: '默认。谁都能按号码查，导出包里带号码' },
  { id: 'key', name: '匿名假名', desc: '报告里不出现号码，只能按昵称查' },
  { id: 'hmac', name: '服务端摘要', desc: '号码不进导出包，密钥只留本机' }
]

async function loadAddressing() {
  try {
    const state = await fetchAddressing()
    addressing.value = state.addressing
    hasHmacKey.value = state.has_key
    addressingError.value = ''
  } catch (err) {
    addressingError.value = err instanceof Error ? err.message : '寻址档读不出来'
  }
}

async function pickAddressing(next: 'uin' | 'key' | 'hmac') {
  if (addressingSaving.value || addressing.value === next) return
  addressingSaving.value = true
  try {
    const state = await saveAddressing(next)
    addressing.value = state.addressing
    hasHmacKey.value = state.has_key
    addressingError.value = ''
    save()
  } catch (err) {
    addressingError.value = err instanceof Error ? err.message : '寻址档改不动'
  } finally {
    addressingSaving.value = false
  }
}

onMounted(loadAddressing)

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
      <p class="page-sub muted">这些选项只保存在这台电脑的浏览器里，不会上传到任何服务器。</p>
    </header>

    <article class="card card-lg block">
      <div class="section-title">
        <span class="dot"></span>
        <h2>AI 文案</h2>
      </div>
      <p class="block-desc muted">
        打开后，报告里的开场文案与榜单点评会交给后端配置的模型生成；关闭时全部使用内置的规则文案，功能不受影响。
      </p>
      <label class="switch-row">
        <input v-model="settings.aiEnabled" type="checkbox" @change="save" />
        <span class="switch-track" aria-hidden="true"><i></i></span>
        <span>
          <b>启用 AI 文案</b>
          <em class="tiny muted">需要后端支持；失败会自动回退到规则文案</em>
        </span>
      </label>
    </article>

    <article class="card card-lg block">
      <div class="section-title">
        <span class="dot"></span>
        <h2>API Key</h2>
      </div>
      <p class="block-desc muted">
        仅用于请求后端时放在 <code>X-API-Key</code> 头里。只存 <code>localStorage</code>，不上传、不同步。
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
    </article>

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

    <article class="card card-lg block">
      <div class="section-title">
        <span class="dot"></span>
        <h2>个人页寻址</h2>
      </div>
      <p class="block-desc muted">
        个人页（<code>/p/&lt;报告号&gt;</code>）按什么地址找人。<strong>这一档存在后端本机</strong>，
        不是浏览器偏好 —— 导出的报告包与它必须对得上。
      </p>
      <div class="avatar-src">
        <button
          v-for="item in addressingModes"
          :key="item.id"
          class="avatar-src-card"
          :class="{ active: addressing === item.id }"
          type="button"
          :disabled="addressingSaving"
          @click="pickAddressing(item.id)"
        >
          <span class="avatar-src-name">{{ item.name }}</span>
          <span class="avatar-src-desc tiny muted">{{ item.desc }}</span>
        </button>
      </div>
      <p v-if="addressing === 'hmac'" class="tiny muted">
        密钥{{ hasHmacKey ? '已在本机生成并保留' : '还没生成，第一次切换时会自动生成' }}。
        <strong>导出的报告包里不会带号码，也不会带密钥</strong>：别人拿到包，离线也算不出是谁。
      </p>
      <p v-else-if="addressing === 'key'" class="tiny muted">
        匿名档：报告里所有人都是假名，只能按昵称查。
      </p>
      <p v-else class="tiny muted">
        明文档：导出包里带 QQ 号，谁拿到包都能按号码查人。
      </p>
      <p v-if="addressingError" class="tiny err">{{ addressingError }}</p>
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
