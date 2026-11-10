<script setup lang="ts">
// 个人页：/p/:id 是名单，/p/:id/:address 是某个人的完整台账。
//
// 三条设计约束（来自 spec §8）：
// ① 切片不重算 —— 卡里的每个数字都是主报告里已经算好的那一格，只是按人切出来；
//    所以个人页与报告页逐字节一致。名次由后端按整列现算（cells[].rank），前端不再排。
// ② 每人 165 项一格不空：有值 / 零值 / 数据不足 三态都要如实画出来，
//    零值也照给名次（他说了 0 条，就是第 N 名），数据不足只写门槛、不给名次。
// ③ 默认读取 Analysis v2 的 roster/person 原生视图；历史报告和用户选择的 key/hmac
//    寻址仍由兼容读取层投影。页面只消费统一后的 PersonList / PersonDetail。
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Avatar from '../components/ui/Avatar.vue'
import BarChart from '../components/read/BarChart.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import StatTile from '../components/ui/StatTile.vue'
import { avatarUrl, fetchBlocks, fetchPerson, fetchPersons, lookupPerson } from '../api/analysis'
import { WEEKDAYS, num } from '../lib/format'
import { blockTitle } from '../lib/blockNames'
import type { PersonCell, PersonDetail, PersonEntry, PersonList, PersonSpec } from '../types'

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
/** 折叠状态：键是域名。默认全展开 —— 这是一份台账，不是摘要。 */
const folded = ref<Record<string, boolean>>({})
const groupOpen = ref(false)
/** 群级项的显示名：兼容视图只带 payload 时，再回目录补名字。 */
const catalog = ref<Record<string, string>>({})

const groupName = computed(
  () => String(listing.value?.group?.name || detail.value?.group?.name || '本群')
)
const groupLabel = computed(() => {
  const g = listing.value?.group ?? detail.value?.group ?? {}
  const total = Number(g.analyzed_messages ?? g.total_messages ?? 0) || 0
  const people = Number(g.people ?? 0) || 0
  if (!total) return groupName.value
  return groupName.value + ' · ' + num(total) + ' 条 · ' + num(people) + ' 人'
})

const person = computed(() => detail.value?.person ?? null)

/** 「在这个群里 · 7577 条 · 第 1 / 222 名」——头衔那一行。 */
const volumeLine = computed(() => {
  const row = person.value
  if (!row) return ''
  const parts = ['在这个群里', num(row.messages) + ' 条']
  const rank = row.volume_rank
  if (rank && rank.rank > 0 && rank.of > 0) parts.push('第 ' + num(rank.rank) + ' / ' + num(rank.of) + ' 名')
  else if (rank && rank.display) parts.push(rank.display)
  return parts.join(' · ')
})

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
 * 切片里不带头像文件名（它只管统计），所以只有一条路：uin 是纯数字时走
 * /api/avatar/<rid>/<uin> 让后端代理腾讯接口（四个 qlogo 域名都没有 CORS，
 * 浏览器不能直连）。匿名档 uin 被抹空 → 返回空串，Avatar 退成昵称首字。
 */
function avatarSrc(uin?: string): string {
  const value = String(uin || '')
  if (!value || !/^[0-9]{5,12}$/.test(value)) return ''
  return avatarUrl(reportId.value, value)
}

// ------------------------------------------------------------------ 格子 → 卡片

const pad2 = (value: number) => String(value).padStart(2, '0')

function fmtValue(value: number, unit: string): string {
  const text = Number.isInteger(value)
    ? num(value)
    : Math.abs(value) >= 100
      ? value.toFixed(0)
      : value.toFixed(2).replace(/0$/, '')
  return unit ? text + ' ' + unit : text
}

interface ItemView {
  spec: PersonSpec
  cell?: PersonCell
  /** 大字那块：数值，或者后端给的那句展示文案 */
  main: string
  /** 值下面那行小字 */
  hint: string
  state: 'value' | 'zero' | 'missing' | 'label'
  rankText: string
  /** 名次条宽度（%）：第一名满格，末位贴底 */
  rankWidth: number
  avgText: string
  chips: string[]
}

/** x 列那些英文键的中文名（认不出的原样显示，不硬猜）。 */
const CHIP_LABELS: Record<string, string> = {
  hour: '时',
  weekday: '周',
  month: '月',
  day: '日',
  dayOfMonth: '日',
  cat: '类',
  mood: '情绪',
  glyph: '字形',
  label: '标签',
  md5: '图',
  package: '包',
  packages: '包数',
  distinct: '种',
  kinds: '种',
  type: '类型',
  partner: '伙伴',
  partnerName: '伙伴',
  target: '对象',
  targetName: '对象',
  verb: '动作',
  verbCount: '动作数',
  from: '从',
  to: '到',
  months: '月数',
  bucket: '时段',
  nights: '夜',
  after: '后',
  before: '前',
  ref: '回应',
  times: '次',
  second: '秒',
  people: '人',
  span: '天',
  first: '首',
  last: '末',
  end: '末',
  mine: '我',
  cohort: '同批',
  pairs: '对',
  best: '最常用',
  spread: '带动',
  median: '中位',
  secondPeople: '同秒人数',
  hourCount: '小时数'
}

function chipText(key: string, value: unknown): string {
  //: 认不出的键不展示。x 列里混着 count / score / messages 这类内部量，
  //: 把它们按英文键名糊到卡上只会让读者困惑 —— 少一个 chip 不算丢信息。
  const label = CHIP_LABELS[key]
  if (!label) return ''
  let text = String(value)
  if (key === 'weekday') {
    const index = Number(value)
    if (Number.isInteger(index) && index >= 0 && index < 7) text = WEEKDAYS[index]
  } else if (key === 'month' || key === 'from' || key === 'to') {
    const index = Number(value)
    if (Number.isInteger(index) && index >= 1 && index <= 12) text = index + ' 月'
  } else if (key === 'hour') {
    const index = Number(value)
    if (Number.isInteger(index) && index >= 0 && index < 24) text = pad2(index) + ' 点'
  } else if (typeof value === 'number' && !Number.isInteger(value)) {
    text = value.toFixed(2)
  }
  return label + ' ' + text
}

/** x 列最多三个短标识。total 是样本量，已经在别处给过了，不再占位置。 */
function chipList(cell?: PersonCell): string[] {
  const extra = cell?.x
  if (!extra) return []
  const shown = String(cell?.d ?? '').trim()
  const out: string[] = []
  for (const [key, value] of Object.entries(extra)) {
    if (key === 'total' || key === 'months' || key === 'count') continue
    if (value === null || value === undefined || value === '') continue
    const text = chipText(key, value)
    if (!text) continue
    //: d 已经把那句话讲完了（「双峰 · 相似度 0.24」里就有 label），别再说一遍。
    const bare = text.includes(' ') ? text.slice(text.indexOf(' ') + 1) : text
    if (shown && (shown === bare || shown.includes(bare))) continue
    if (out.indexOf(text) >= 0) continue
    out.push(text)
    if (out.length >= 3) break
  }
  return out
}

function rankWidthOf(cell?: PersonCell): number {
  if (!cell || !cell.rank || !cell.of || cell.of <= 1) return 0
  return Math.max(4, Math.round(((cell.of - cell.rank) / (cell.of - 1)) * 100))
}

/** 一格 → 一张小卡。三态 + 「不排名」态，全在这里分叉。 */
function viewOf(spec: PersonSpec, cell?: PersonCell): ItemView {
  const base: ItemView = {
    spec,
    cell,
    main: '—',
    hint: '',
    state: 'missing',
    rankText: '',
    rankWidth: 0,
    avgText: '',
    chips: chipList(cell)
  }
  if (!cell) {
    return { ...base, main: '—', hint: '这一项还没有格子', state: 'missing' }
  }
  // 不参与排名的项（AB 型人格、头像、说话习惯…）：v 恒为 null，真值在 d 那列。
  if (spec.sort === 'none') {
    return { ...base, main: cell.d || '—', hint: '不参与排名', state: 'label' }
  }
  if (cell.v === null) {
    const need = spec.minN || 0
    const have = cell.n ?? 0
    const hint = need
      ? '这项要 ' + num(need) + ' 条样本，他只有 ' + num(have) + ' 条'
      : '样本不够，这项算不出来'
    return { ...base, main: '数据不足', hint, state: 'missing' }
  }
  const value = cell.v
  // 相对量（单位为空）后端已经把展示文案算好了（「28.6%」「对等 33%」），直接用。
  const main = spec.unit ? fmtValue(value, spec.unit) : cell.d || fmtValue(value, '')
  let hint = cell.d && cell.d !== main ? cell.d : ''
  if (hint && main && hint.includes(main)) {
    //: d 是「一句完整的话」，main 只是那句话里的数字。把数字抠掉之后常常剩下
    //: 「14 点 · 共」这种半截子，所以再清一遍两头的连接词；清完没内容就不显示。
    hint = hint
      .split(main)
      .join('')
      .replace(/[\s·:：,，、]+$/g, '')
      .replace(/^[\s·:：,，、]+/g, '')
      .replace(/(共|计|总共|合计)$/g, '')
      .replace(/[\s·:：,，、]+$/g, '')
      .trim()
  }
  const zero = value === 0 && !spec.unit
  const state: ItemView['state'] = value === 0 && spec.unit ? 'zero' : zero ? 'zero' : 'value'
  //: 全群只有一个人有值（of === 1）时「第 1 / 1 名」是句废话，不显示条。
  const ranked = !!cell.rank && !!cell.of && cell.of > 1
  const rankText = ranked ? '第 ' + num(cell.rank as number) + ' / ' + num(cell.of as number) + ' 名' : ''
  const avgText = typeof cell.avg === 'number' ? '同项平均 ' + fmtValue(cell.avg, spec.unit) : ''
  return {
    ...base,
    main,
    hint: hint || (state === 'zero' ? '在这群里还没出现过' : ''),
    state,
    rankText,
    rankWidth: rankWidthOf(cell),
    avgText
  }
}

/** 165 个格子，按清单顺序（后端 items 的顺序就是清单顺序）。 */
const itemViews = computed<ItemView[]>(() => {
  const data = detail.value
  if (!data) return []
  const cells = new Map<string, PersonCell>()
  for (const cell of data.cells ?? []) cells.set(cell.id, cell)
  return (data.items ?? []).map((spec) => viewOf(spec, cells.get(spec.id)))
})

interface DomainGroup {
  key: string
  name: string
  items: ItemView[]
}

/** 21 个域分区。域的先后顺序跟清单走，不在这里硬编码。 */
const domains = computed<DomainGroup[]>(() => {
  const out: DomainGroup[] = []
  const index = new Map<string, DomainGroup>()
  for (const view of itemViews.value) {
    const key = view.spec.domain || 'other'
    let group = index.get(key)
    if (!group) {
      group = { key, name: view.spec.domain_name || key, items: [] }
      index.set(key, group)
      out.push(group)
    }
    group.items.push(view)
  }
  return out
})

const valued = computed(() => itemViews.value.filter((view) => view.state === 'value'))
const zeroed = computed(() => itemViews.value.filter((view) => view.state === 'zero'))
const missing = computed(() => itemViews.value.filter((view) => view.state === 'missing'))
const ranked = computed(() => itemViews.value.filter((view) => view.rankText))

/** 最好的那个名次（没名次时 0）。 */
const bestRank = computed(() => {
  let best = 0
  for (const view of itemViews.value) {
    const rank = view.cell?.rank
    if (typeof rank === 'number' && rank > 0 && (best === 0 || rank < best)) best = rank
  }
  return best
})

function toggleDomain(key: string) {
  folded.value = { ...folded.value, [key]: !folded.value[key] }
}

const allFolded = computed(() => domains.value.length > 0 && domains.value.every((group) => folded.value[group.key]))

function toggleAll() {
  const next: Record<string, boolean> = {}
  const want = !allFolded.value
  for (const group of domains.value) next[group.key] = want
  folded.value = next
}

// ------------------------------------------------------------------ 作息向量

const shape = computed(() => detail.value?.shape ?? null)

interface HourBar {
  index: number
  value: number
  x: number
  y: number
  w: number
  h: number
  label: string
}

/** 手写 SVG 的 24 根柱：项目没有图表库，热力图只能自己算坐标。 */
const heatBars = computed<HourBar[]>(() => {
  const hour = shape.value?.hour ?? []
  if (!hour.length) return []
  const max = Math.max(1, ...hour)
  const W = 720
  const PAD = 6
  const step = (W - PAD * 2) / 24
  const barW = step - 4
  const H = 120
  return hour.map((value, index) => {
    const height = Math.round((value / max) * H)
    return {
      index,
      value,
      x: Math.round((PAD + index * step) * 10) / 10,
      y: H - height,
      w: Math.round(barW * 10) / 10,
      h: Math.max(value > 0 ? 2 : 0, height),
      label: pad2(index)
    }
  })
})
const heatMax = computed(() => heatBars.value.reduce((best, bar) => (bar.value > best ? bar.value : best), 0))
const heatPeak = computed(() => {
  const hour = shape.value?.hour ?? []
  let peak = -1
  let best = 0
  hour.forEach((value, index) => {
    if (value > best) {
      best = value
      peak = index
    }
  })
  return peak
})

const weekData = computed(() => shape.value?.week ?? [])
const hasWeek = computed(() => weekData.value.some((value) => value > 0))
const hasHour = computed(() => heatBars.value.some((bar) => bar.value > 0))

// ------------------------------------------------------------------ 群级视角

function asObj(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {}
}

function asList(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    : []
}

function asText(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function asNumText(value: unknown): string {
  const n = Number(value)
  return Number.isFinite(n) ? num(n) : String(value ?? '')
}

interface GroupView {
  id: string
  name: string
  note: string
  rows: { label: string; value: string }[]
}

/** 群级项：把 12 种 payload 原语压成「最多六行」。压不动就只给注。 */
function groupViewOf(id: string, payload: Record<string, unknown>): GroupView {
  const prim = asText(payload.prim)
  const rows: { label: string; value: string }[] = []
  const push = (label: string, value: string) => {
    if (rows.length < 6) rows.push({ label: label || '—', value: value || '—' })
  }
  if (prim === 'rank' || prim === 'person') {
    for (const row of asList(payload.rows)) {
      push(asText(row.name) || asText(row.label) || asText(row.key), asText(row.display) || asNumText(row.value))
    }
  } else if (prim === 'dist') {
    for (const bin of asList(payload.bins)) push(asText(bin.label), asText(bin.display) || asNumText(bin.value))
  } else if (prim === 'series') {
    for (const point of asList(payload.points)) push(asText(point.x), asText(point.display) || asNumText(point.value))
  } else if (prim === 'pairs') {
    for (const pair of asList(payload.pairs)) {
      const left = asText(pair.fromName) || asText(pair.from) || asText(pair.a) || asText(pair.a_name)
      const right = asText(pair.toName) || asText(pair.to) || asText(pair.b) || asText(pair.b_name)
      push(left && right ? left + ' → ' + right : left || right, asText(pair.display) || asNumText(pair.value))
    }
  } else if (prim === 'compare') {
    const left = asObj(payload.left)
    const right = asObj(payload.right)
    push(asText(left.label), asText(left.display) || asNumText(left.value))
    push(asText(right.label), asText(right.display) || asNumText(right.value))
  } else if (prim === 'record') {
    push(asText(payload.who) || '纪录', asText(payload.display) || asNumText(payload.value))
  } else if (prim === 'stat') {
    push('数值', asText(payload.display) || asNumText(payload.value))
  } else if (prim === 'graph') {
    push('规模', asList(payload.nodes).length + ' 个节点 · ' + asList(payload.edges).length + ' 条边')
    for (const node of asList(payload.nodes)) push(asText(node.name) || asText(node.id), asNumText(node.value))
  } else if (prim === 'cloud') {
    for (const word of asList(payload.words)) push(asText(word.word) || asText(word.name), asNumText(word.value))
  } else if (prim === 'calendar') {
    for (const cell of asList(payload.cells)) push(asText(cell.label) || asText(cell.day), asNumText(cell.value))
  } else if (prim === 'meta') {
    for (const check of asList(payload.checks)) {
      const ok = check.ok === undefined ? null : Boolean(check.ok)
      push(asText(check.name) || asText(check.label) || asText(check.id), ok === null ? asText(check.display) : ok ? '通过' : '有问题')
    }
  }
  return {
    id,
    name: catalog.value[id] || blockTitle(id) || id,
    note: asText(payload.note),
    rows
  }
}

const groupViews = computed<GroupView[]>(() => {
  const raw = detail.value?.group_items ?? {}
  return Object.keys(raw).map((id) => groupViewOf(id, asObj(raw[id])))
})

/** 群级项的名字要靠 207 项目录（切片里只有 payload，没有名字）。 */
async function loadCatalog() {
  if (Object.keys(catalog.value).length) return
  try {
    const data = await fetchBlocks()
    const map: Record<string, string> = {}
    for (const item of data.items ?? []) map[item.key] = item.name
    catalog.value = map
  } catch {
    //: 目录拿不到不影响台账本体 —— 群级项退成 id 显示。
  }
}

// ------------------------------------------------------------------ 导航 / 加载

/** 用 QQ 号直接跳过去。查不到就把后端的原话显示出来。 */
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
  const wanted = address.value
  error.value = ''
  loading.value = true
  detail.value = null
  listing.value = null
  folded.value = {}
  try {
    if (!id) throw new Error('地址里没有报告 id')
    //: 名单与单卡互不依赖，一起发（旧实现是串行的，白等一个来回）。
    if (wanted) void loadCatalog()
    const [list, hit] = await Promise.all([
      fetchPersons(id),
      wanted ? fetchPerson(id, wanted) : Promise.resolve<PersonDetail | null>(null)
    ])
    listing.value = list
    detail.value = hit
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
      <h1 class="head-title">{{ person ? person.name : '谁在这场群聊里' }}</h1>
      <p class="head-sub muted">
        <span>{{ groupLabel }}</span>
        <span v-if="person" class="sep">·</span>
        <span v-if="person">{{ volumeLine }}</span>
      </p>
      <p v-if="person && person.aliases.length" class="head-alias muted tiny">
        也叫 {{ person.aliases.join(' / ') }}
      </p>
      <div class="head-actions">
        <button class="btn tiny" type="button" @click="goReport">看整份报告</button>
        <button v-if="person" class="btn tiny" type="button" @click="backToList">看别人的</button>
      </div>
    </section>

    <EmptyState v-if="loading" text="正在读个人台账…" compact />
    <EmptyState v-else-if="error" :text="error" glyph="!" compact />

    <template v-else-if="person">
      <div class="who-row rise">
        <Avatar :src="avatarSrc(person.uin)" :name="person.name" :size="56" />
        <div class="who-text">
          <strong class="who-name">{{ person.name }}</strong>
          <span class="who-meta muted tiny">
            {{ num(person.messages) }} 条 · 占全群 {{ (person.share * 100).toFixed(1) }}% ·
            {{ num(itemViews.length) }} 项台账
          </span>
        </div>
      </div>

      <div class="stat-grid">
        <StatTile
          label="有值项"
          :value="num(valued.length)"
          :hint="'共 ' + num(itemViews.length) + ' 项，' + num(ranked.length) + ' 项有名次'"
          accent
        />
        <StatTile label="零值项" :value="num(zeroed.length)" hint="发过 0 次，名次照样算" />
        <StatTile label="数据不足" :value="num(missing.length)" hint="样本没到门槛，不给值" />
        <StatTile
          label="最好名次"
          :value="bestRank ? '第 ' + num(bestRank) + ' 名' : '—'"
          :hint="ranked.length ? '在 ' + num(ranked.length) + ' 项里排得上' : '还没有进入过任何名次'"
        />
      </div>

      <div class="charts">
        <article v-if="hasHour" class="card card-lg rise">
          <div class="section-title">
            <span class="dot"></span>
            <h2>作息热力图</h2>
            <span v-if="heatPeak >= 0" class="muted tiny">最吵 {{ pad2(heatPeak) }} 点</span>
          </div>
          <svg class="heat" viewBox="0 0 720 150" role="img" aria-label="24 小时发言分布">
            <rect
              v-for="bar in heatBars"
              :key="bar.index"
              :x="bar.x"
              :y="bar.y"
              :width="bar.w"
              :height="bar.h"
              rx="2"
              :class="{ hot: bar.value === heatMax && bar.value > 0 }"
            />
            <text
              v-for="bar in heatBars"
              v-show="bar.index % 3 === 0"
              :key="'t' + bar.index"
              :x="bar.x + bar.w / 2"
              y="145"
              text-anchor="middle"
              class="heat-axis"
            >
              {{ bar.label }}
            </text>
          </svg>
        </article>
        <article v-if="hasWeek" class="card card-lg rise">
          <div class="section-title">
            <span class="dot"></span>
            <h2>一周分布</h2>
          </div>
          <BarChart :data="weekData" :labels="WEEKDAYS" :height="150" aria-label="星期分布" />
        </article>
      </div>
      <EmptyState
        v-if="!hasHour && !hasWeek"
        text="这份切片还没有作息向量（重新分析一次就会有）"
        compact
      />

      <article class="card card-lg rise ledger">
        <div class="section-title">
          <span class="dot"></span>
          <h2>分项台账</h2>
          <span class="muted tiny">
            {{ num(domains.length) }} 个域 · {{ num(itemViews.length) }} 项
          </span>
          <button class="btn tiny fold-all" type="button" @click="toggleAll">
            {{ allFolded ? '全部展开' : '全部收起' }}
          </button>
        </div>

        <section v-for="domain in domains" :key="domain.key" class="domain">
          <header class="domain-head" @click="toggleDomain(domain.key)">
            <h3 class="domain-name">{{ domain.name }}</h3>
            <span class="muted tiny">{{ num(domain.items.length) }} 项</span>
            <button class="domain-toggle" type="button" :aria-expanded="!folded[domain.key]" @click.stop="toggleDomain(domain.key)">
              <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" :style="{ transform: folded[domain.key] ? 'none' : 'rotate(180deg)' }">
                <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          </header>
          <div v-show="!folded[domain.key]" class="domain-body">
            <div v-for="item in domain.items" :key="item.spec.id" class="item" :class="item.state">
              <div class="item-top">
                <h4 class="item-name">{{ item.spec.name }}</h4>
                <span class="item-value num">{{ item.main }}</span>
              </div>
              <div v-if="item.rankText" class="item-rank">
                <span class="rank-text">{{ item.rankText }}</span>
                <span class="rank-bar"><i :style="{ width: item.rankWidth + '%' }"></i></span>
              </div>
              <p v-if="item.hint" class="item-hint">{{ item.hint }}</p>
              <p v-if="item.avgText" class="item-avg">
                {{ item.avgText }}
                <template v-if="item.cell && item.cell.n !== null && item.cell.n !== undefined">
                  · 样本 {{ num(item.cell.n) }} 条
                </template>
              </p>
              <div v-if="item.chips.length" class="item-chips">
                <span v-for="chip in item.chips" :key="chip" class="chip">{{ chip }}</span>
              </div>
            </div>
          </div>
        </section>
      </article>

      <article v-if="groupViews.length" class="card card-lg rise">
        <header class="domain-head" @click="groupOpen = !groupOpen">
          <h2 class="domain-name">群级视角</h2>
          <span class="muted tiny">{{ num(groupViews.length) }} 项不按人算</span>
          <button class="domain-toggle" type="button" :aria-expanded="groupOpen" @click.stop="groupOpen = !groupOpen">
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" :style="{ transform: groupOpen ? 'rotate(180deg)' : 'none' }">
              <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
        </header>
        <div v-show="groupOpen" class="domain-body">
          <p class="muted tiny group-note">
            这 {{ num(groupViews.length) }} 项按全群算，没有个人版：个人页照原样把全群的结论放在这里。
          </p>
          <div v-for="view in groupViews" :key="view.id" class="item">
            <div class="item-top">
              <h4 class="item-name">{{ view.name }}</h4>
            </div>
            <p v-if="view.note" class="item-hint">{{ view.note }}</p>
            <ul class="group-rows">
              <li v-for="(row, index) in view.rows" :key="index" class="group-row">
                <span class="row-label">{{ row.label }}</span>
                <span class="row-value num">{{ row.value }}</span>
              </li>
            </ul>
            <p v-if="!view.rows.length && !view.note" class="item-hint">这一项没有可展示的行</p>
          </div>
        </div>
      </article>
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

    <EmptyState v-else text="这份报告还没有个人切片 —— 重新分析一次就会生成" compact />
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

.head-alias {
  margin: 4px 0 0;
}

.who-row {
  display: flex;
  align-items: center;
  gap: 14px;
}

.who-text {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.who-name {
  font-size: clamp(18px, 2.1vw, 22px);
  font-weight: 700;
  letter-spacing: -0.02em;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.charts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
}

.heat {
  display: block;
  width: 100%;
  height: auto;
}

.heat rect {
  fill: var(--accent-2);
  opacity: 0.55;
}

.heat rect.hot {
  fill: var(--accent);
  opacity: 0.95;
}

.heat-axis {
  font-size: 9px;
  fill: var(--muted);
}

.ledger {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.fold-all {
  margin-left: auto;
}

.domain {
  border-top: 1px solid var(--border);
  padding-top: 6px;
}

.domain:first-of-type {
  border-top: 0;
}

.domain-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 8px 0;
  cursor: pointer;
  user-select: none;
}

.domain-name {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
}

.domain-toggle {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
}

.domain-body {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 8px;
  padding: 0 0 12px;
}

.item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: linear-gradient(160deg, var(--panel-2), var(--panel));
  min-width: 0;
}

.item.missing {
  background: transparent;
  border-style: dashed;
}

.item-top {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.item-name {
  margin: 0;
  flex: 1 1 auto;
  min-width: 0;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--muted);
  letter-spacing: 0.02em;
}

.item-value {
  flex: none;
  font-size: 17px;
  font-weight: 720;
  letter-spacing: -0.02em;
  color: var(--fg);
}

.item.missing .item-value {
  font-size: 13px;
  font-weight: 600;
  color: var(--muted);
}

.item.label .item-value {
  font-size: 15px;
  font-weight: 650;
}

.item-rank {
  display: flex;
  align-items: center;
  gap: 8px;
}

.rank-text {
  flex: none;
  font-size: 11.5px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.rank-bar {
  flex: 1 1 auto;
  height: 3px;
  border-radius: 999px;
  background: var(--border);
  overflow: hidden;
}

.rank-bar i {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--accent), var(--accent-2));
}

.item-hint {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--muted);
  word-break: break-word;
}

.item-avg {
  margin: 0;
  font-size: 11px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.item-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 2px;
}

.chip {
  padding: 2px 7px;
  border-radius: 999px;
  border: 1px solid var(--border);
  font-size: 10.5px;
  color: var(--muted);
  white-space: nowrap;
}

.group-note {
  grid-column: 1 / -1;
  margin: 0 0 6px;
}

.group-rows {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.group-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-size: 12px;
}

.row-label {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--muted);
}

.row-value {
  flex: none;
  color: var(--accent);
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
  .domain-body {
    grid-template-columns: 1fr;
  }
}
</style>
