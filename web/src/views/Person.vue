<script setup lang="ts">
// 个人页（Phase I-2）：/p/:id 看名单，/p/:id/:address 看单卡。
//
// 三条设计约束（来自 PLAN-207 §1.9 / §1.10）：
// ① 切片不重算 —— 卡里的每一行都是主报告里已经算好的那一行，只是按人筛出来；
//    所以这里的数字与报告页逐字节一致，不会出现「个人页说 100 条、报告说 99 条」。
// ② 个人页**不进报告顶层键** —— 它是旁挂产物（candidates/<rid>/persons.json），
//    报告 8+2 键契约一个都不动。
// ③ 寻址随隐私档变：private 用 QQ 号、匿名档用假名。用户直接填 QQ 号也能查，
//    后端三档都认，前端不做判断。
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Avatar from '../components/Avatar.vue'
import EmptyState from '../components/EmptyState.vue'
import { avatarUrl, fetchPerson, fetchPersons, lookupPerson } from '../api'
import { num } from '../lib/format'
import type { PersonCard, PersonDetail, PersonEntry, PersonList } from '../types'

const route = useRoute()
const router = useRouter()

const reportId = computed(() => String(route.params.id ?? '').trim())
//: 地址可以带斜杠以外的一切字符（uin 是纯数字、假名是中文、摘要是小写 hex），
//: 但路由参数已经做过一次解码，这里原样用。
const address = computed(() => String(route.params.address ?? '').trim())

const loading = ref(true)
const error = ref('')
const listing = ref<PersonList | null>(null)
const detail = ref<PersonDetail | null>(null)
const query = ref('')
//: 直接按 QQ 号查：hmac 档下地址是服务端算的摘要，浏览器算不出来，所以号码
//: 必须交给后端换算（见 api.lookupPerson）。三档下这个入口都能用。
const lookupInput = ref('')
const lookupBusy = ref(false)
const lookupError = ref('')

const groupName = computed(() => String(listing.value?.group?.name || detail.value?.group?.name || '本群'))
const groupLabel = computed(() => {
  const g = listing.value?.group ?? detail.value?.group ?? {}
  const total = Number(g.totalMessages ?? 0) || 0
  const people = Number(g.people ?? 0) || 0
  if (!total) return groupName.value
  return groupName.value + ' · ' + num(total) + ' 条 · ' + num(people) + ' 人'
})

const card = computed<PersonCard | null>(() => detail.value?.person ?? null)

/** 名单过滤：名字 / QQ 号 / 地址都能搜。 */
const filtered = computed<PersonEntry[]>(() => {
  const list = listing.value?.persons ?? []
  const q = query.value.trim().toLowerCase()
  if (!q) return list
  return list.filter((item) =>
    [item.name, item.uin, item.address].some((field) => String(field || '').toLowerCase().includes(q))
  )
})

/**
 * 头像。
 *
 * 个人卡里不带头像文件名（切片只管统计），所以这里只有一条路：uin 是纯数字时
 * 走 /api/avatar/<rid>/<uin> 让后端代理腾讯接口（四个 qlogo 域名都没有 CORS，
 * 浏览器不能直连）。匿名档 uin 被抹空 → 返回空串，Avatar 退成昵称首字。
 */
function avatarSrc(uin?: string): string {
  const value = String(uin || '')
  if (!value || !/^[0-9]{5,12}$/.test(value)) return ''
  return avatarUrl(reportId.value, value)
}

const shareText = computed(() => String(card.value?.share || ''))
/** 全群发言名次：任何发过言的人都有，所以它是「这个人在群里什么位置」的兜底。 */
const volumeText = computed(() => String(card.value?.volume?.display || ''))
const bests = computed(() => card.value?.bests ?? [])
const items = computed(() => card.value?.items ?? [])
const records = computed(() => card.value?.records ?? [])

/** 最高的那个名次（没有进过前三时返回空串）。 */
const bestRank = computed(() => {
  const ranks = bests.value.map((row) => Number(row.rank)).filter((n) => Number.isFinite(n) && n > 0)
  return ranks.length ? Math.min(...ranks) : 0
})

/** 卡里一条行数据的显示名。行形状来自后端 person_row / rank_rows，字段可能叫 name / label / key。 */
function rowName(row: Record<string, unknown>): string {
  for (const field of ['name', 'label', 'word', 'key']) {
    const value = row[field]
    if (typeof value === 'string' && value.trim()) return value.trim()
  }
  return '—'
}

function rowValue(row: Record<string, unknown>): string {
  const display = row.display
  if (typeof display === 'string' && display.trim()) return display.trim()
  const value = Number(row.value)
  return Number.isFinite(value) ? num(value) : ''
}

/** 一行数据是否指向卡主人自己（pairs 型两边都要标）。 */
function rowIsSelf(row: Record<string, unknown>): boolean {
  const uin = String(card.value?.uin || '')
  const key = String(card.value?.key || '')
  const fields = ['key', 'uin', 'sender_key', 'from', 'to']
  for (const field of fields) {
    const value = String(row[field] ?? '')
    if (!value) continue
    if ((uin && value === uin) || (key && value === key)) return true
  }
  return false
}

/** 用 QQ 号直接跳过去。查不到就把后端的原话显示出来（它会说清是没这人还是档不对）。 */
async function lookupByUin() {
  const uin = lookupInput.value.trim()
  if (!uin || lookupBusy.value) return
  lookupBusy.value = true
  lookupError.value = ''
  try {
    const hit = await lookupPerson(reportId.value, uin)
    const addr = String(hit.address || hit.person.key || '')
    if (!addr) throw new Error('后端没给出这个人的地址')
    lookupInput.value = ''
    void router.push('/p/' + encodeURIComponent(reportId.value) + '/' + encodeURIComponent(addr))
  } catch (err) {
    lookupError.value = err instanceof Error ? err.message : String(err)
  } finally {
    lookupBusy.value = false
  }
}

function openPerson(entry: PersonEntry) {
  void router.push('/p/' + encodeURIComponent(reportId.value) + '/' + encodeURIComponent(entry.address))
}

function backToList() {
  void router.push('/p/' + encodeURIComponent(reportId.value))
}

function goReport() {
  void router.push('/report/' + encodeURIComponent(reportId.value))
}

async function load() {
  const id = reportId.value
  error.value = ''
  loading.value = true
  detail.value = null
  listing.value = null
  try {
    if (!id) throw new Error('地址里没有报告 id')
    //: 单卡也要拉名单：页脚要显示「第几 / 共几人」，还要有「看别人」的入口。
    listing.value = await fetchPersons(id)
    if (address.value) {
      detail.value = await fetchPerson(id, address.value)
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => [reportId.value, address.value], load)
</script>

<template>
  <div class="wrap person-page">
    <section class="head rise">
      <p class="eyebrow">PERSON · 个人页</p>
      <h1 class="head-title">{{ card ? card.name : '谁在这场群聊里' }}</h1>
      <p class="head-sub muted">
        <span>{{ groupLabel }}</span>
        <span v-if="card" class="sep">·</span>
        <span v-if="card">{{ num(card.messageCount) }} 条<template v-if="shareText">（{{ shareText }}）</template></span>
      </p>
      <div class="head-actions">
        <button class="btn tiny" type="button" @click="goReport">看整份报告</button>
        <button v-if="card" class="btn tiny" type="button" @click="backToList">看别人的</button>
      </div>
    </section>

    <EmptyState v-if="loading" text="正在读个人切片…" compact />
    <EmptyState v-else-if="error" :text="error" glyph="!" compact />

    <template v-else-if="card">
      <div class="stat-grid">
        <div class="tile">
          <span class="tile-label">发言条数</span>
          <strong class="tile-value num">{{ num(card.messageCount) }}</strong>
          <span v-if="volumeText" class="tile-hint">{{ volumeText }}</span>
          <span v-else-if="shareText" class="tile-hint">{{ shareText }}</span>
        </div>
        <div class="tile">
          <span class="tile-label">进过前三</span>
          <strong class="tile-value num">{{ num(bests.length) }}</strong>
          <span class="tile-hint">{{ bestRank ? '最高第 ' + num(bestRank) + ' 名' : '个项目里有名次' }}</span>
        </div>
        <div class="tile">
          <span class="tile-label">分析项</span>
          <strong class="tile-value num">{{ num(items.length) }}</strong>
          <span class="tile-hint">项有你的一行</span>
        </div>
        <div class="tile">
          <span class="tile-label">纪录</span>
          <strong class="tile-value num">{{ num(records.length) }}</strong>
          <span class="tile-hint">条全群纪录</span>
        </div>
      </div>

      <article v-if="bests.length" class="card card-lg rise">
        <div class="section-title">
          <span class="dot"></span>
          <h2>进过前三的项目</h2>
        </div>
        <ul class="person-rows">
          <li v-for="row in bests" :key="row.id" class="person-row">
            <span class="row-rank num">{{ row.rank }}</span>
            <span class="row-name">{{ row.name }}</span>
            <span class="row-value num">{{ row.display }}</span>
          </li>
        </ul>
      </article>

      <article v-if="items.length" class="card card-lg rise">
        <div class="section-title">
          <span class="dot"></span>
          <h2>分析项里的你</h2>
        </div>
        <div v-for="item in items" :key="item.id" class="item-block">
          <div class="item-head">
            <h3 class="item-name">{{ item.name }}</h3>
            <span v-if="item.unit" class="item-unit muted">{{ item.unit }}</span>
          </div>
          <p v-if="item.desc" class="item-desc muted">{{ item.desc }}</p>
          <ul v-if="item.rows?.length" class="person-rows">
            <li
              v-for="(row, index) in item.rows"
              :key="index"
              class="person-row"
              :class="{ self: rowIsSelf(row) }"
            >
              <span class="row-rank num">{{ row.rank ?? index + 1 }}</span>
              <span class="row-name">{{ rowName(row) }}</span>
              <span class="row-value num">{{ rowValue(row) }}</span>
            </li>
          </ul>
          <ul v-if="item.pairs?.length" class="person-rows">
            <li
              v-for="(pair, index) in item.pairs"
              :key="'p' + index"
              class="person-row"
              :class="{ self: rowIsSelf(pair) }"
            >
              <span class="row-rank num">{{ pair.rank ?? index + 1 }}</span>
              <span class="row-name">
                {{ pair.fromName ?? pair.from ?? '—' }} → {{ pair.toName ?? pair.to ?? '—' }}
              </span>
              <span class="row-value num">{{ rowValue(pair) }}</span>
            </li>
          </ul>
          <p v-if="item.note" class="item-note muted">{{ item.note }}</p>
        </div>
      </article>

      <article v-if="records.length" class="card card-lg rise">
        <div class="section-title">
          <span class="dot"></span>
          <h2>全群纪录</h2>
        </div>
        <ul class="record-list">
          <li v-for="(record, index) in records" :key="record.id + '-' + index" class="record-row">
            <h3 class="record-name">{{ record.name }}</h3>
            <p class="record-value num">{{ record.display ?? num(record.value) }}<template v-if="record.unit"> {{ record.unit }}</template></p>
            <p v-if="record.time" class="record-meta muted">{{ record.time }}</p>
            <p v-if="record.text" class="record-text">{{ record.text }}</p>
          </li>
        </ul>
      </article>

      <EmptyState
        v-if="!bests.length && !items.length && !records.length"
        text="说得不多，还没进过任何榜单 —— 上面那条名次就是他在群里的位置"
        compact
      />
    </template>

    <template v-else-if="listing">
      <article class="card card-lg rise">
        <div class="section-title">
          <span class="dot"></span>
          <h2>选一个人</h2>
          <span class="muted tiny">共 {{ num(listing.count) }} 人</span>
        </div>
        <div class="search-row">
          <input v-model="query" class="input" type="search" placeholder="搜昵称、QQ 号，或直接粘地址" />
          <span class="muted tiny">{{ num(filtered.length) }} 个匹配</span>
        </div>
        <div class="search-row lookup-row">
          <input
            v-model="lookupInput"
            class="input"
            type="search"
            placeholder="知道 QQ 号？直接输入查他"
            @keyup.enter="lookupByUin"
          />
          <button class="btn btn-sm" type="button" :disabled="lookupBusy || !lookupInput.trim()" @click="lookupByUin">
            {{ lookupBusy ? '查…' : '查这个人' }}
          </button>
        </div>
        <p v-if="lookupError" class="tiny err">{{ lookupError }}</p>
        <ul v-if="filtered.length" class="person-list">
          <li v-for="entry in filtered" :key="entry.address">
            <button class="person-entry" type="button" @click="openPerson(entry)">
              <Avatar :src="avatarSrc(entry.uin)" :name="entry.name" :size="30" />
              <span class="entry-name">{{ entry.name }}</span>
              <span class="entry-count num">{{ num(entry.count) }} 条</span>
            </button>
          </li>
        </ul>
        <EmptyState v-else text="没有匹配的人" compact />
      </article>
    </template>
  </div>
</template>

<style scoped>
.person-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.head-actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.tile {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 16px 18px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: linear-gradient(160deg, var(--panel-2), var(--panel));
  min-width: 0;
}

.tile-label {
  font-size: 12px;
  color: var(--muted);
  letter-spacing: 0.06em;
}

.tile-value {
  font-size: clamp(20px, 2.4vw, 27px);
  font-weight: 750;
  letter-spacing: -0.03em;
  line-height: 1.15;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tile-hint {
  font-size: 12px;
  color: var(--muted);
}

.person-rows {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.person-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 7px 8px;
  border-radius: 8px;
  min-width: 0;
}

.person-row.self {
  background: color-mix(in srgb, var(--accent) 12%, transparent);
}

.row-rank {
  flex: none;
  width: 2.2em;
  text-align: right;
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.row-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-value {
  flex: none;
  color: var(--accent);
  font-variant-numeric: tabular-nums;
}

.item-block {
  padding: 12px 0;
  border-top: 1px solid var(--border);
}

.item-block:first-of-type {
  border-top: 0;
  padding-top: 0;
}

.item-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.item-name {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
}

.item-unit {
  font-size: 12px;
}

.item-desc,
.item-note {
  margin: 4px 0 6px;
  font-size: 13px;
  line-height: 1.5;
}

.record-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.record-name {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.record-value {
  margin: 2px 0;
  color: var(--accent);
  font-size: 15px;
}

.record-meta,
.record-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
  word-break: break-word;
}

.lookup-row {
  margin-top: 8px;
}

.lookup-row .input {
  flex: 1;
}

.err {
  color: #e5484d;
}

.search-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.search-row .input {
  flex: 1 1 auto;
  min-width: 0;
}

.person-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 6px;
}

.person-entry {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel);
  color: inherit;
  cursor: pointer;
  text-align: left;
}

.person-entry:hover {
  border-color: var(--accent);
}

.entry-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.entry-count {
  flex: none;
  font-size: 12px;
  color: var(--muted);
}

@media (max-width: 640px) {
  .person-list {
    grid-template-columns: 1fr;
  }
  .head-actions {
    flex-wrap: wrap;
  }
}
</style>
