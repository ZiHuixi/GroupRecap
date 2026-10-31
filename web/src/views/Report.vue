<script setup lang="ts">
// 报告页：总览 / 榜单 / 热词 / 成员 四个 tab + 顶部工具条（主题 / PNG / HTML / 打印）
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  analyzedMessages,
  bots,
  boards,
  dataSource,
  dedupWords,
  groupName,
  hasHourData,
  hasMonthData,
  hasWeekdayData,
  hours,
  meta,
  months,
  report,
  reportId,
  senderCount,
  senders,
  setReport,
  settings,
  totalMessages,
  weekdays,
  words
} from '../store'
import {
  exportReportHtml,
  exportReportPng,
  exportTemplateHtml,
  fetchReport,
  fetchReports,
  fetchReportWords,
  generateCopy,
  mergeWords,
  revealExport
} from '../api'
import type { ExportResult } from '../api'
import type { MemeItem, WordPair } from '../types'
import { daysBetween, num, pct, dateRange, bytes, WEEKDAYS, MONTHS } from '../lib/format'
import { dataUrlToBlob, domToPngDataUrl, exportNodeToPng, safeFilename } from '../lib/png'
import BarChart from '../components/BarChart.vue'
import StatTile from '../components/StatTile.vue'
import Avatar from '../components/Avatar.vue'
import EmptyState from '../components/EmptyState.vue'
import TabBar from '../components/TabBar.vue'
import Toolbar from '../components/Toolbar.vue'
import BoardCard from '../components/BoardCard.vue'
import WordCloud from '../components/WordCloud.vue'
import MembersTable from '../components/MembersTable.vue'

const route = useRoute()
const router = useRouter()

const TABS = [
  { id: 'overview', label: '总览' },
  { id: 'boards', label: '榜单' },
  { id: 'words', label: '热词' },
  { id: 'members', label: '成员' }
]

const tab = ref<string>('overview')
//: 初值就是 true：onMounted 里的取数发生在首帧之后，若初始为 false，
//: 刷新 /report 时先闪一下「还没有载入报告」再变报告，观感像出错。
const loading = ref(true)
const loadError = ref('')
const busyPng = ref(false)
const busyHtml = ref(false)
//: 导出单文件（报告模板）与「导出 HTML」（Vue 报告页的壳）是两条独立的路，
//: 各自一个 busy 位：两条都慢（后端要拼一两 MB 的字符串），不能共用。
const busyTemplate = ref(false)
const pngError = ref('')
const pngOk = ref('')
const pageRef = ref<HTMLElement | null>(null)
//: 最近一次成功导出的绝对路径。有它就在提示条上多给一个「打开所在文件夹」——
//: 这是「后端写盘」相对「浏览器下载」唯一少掉的东西（没有下载栏气泡）。
const lastExport = ref<{ path: string; name: string } | null>(null)

/* ---------------------------------------------------- 远程报告（/report/:id） */

//: URL 里的报告 id。注意：`/report` 命中 `/report/:id?` 时 route.params.id 是空字符串
//: 而不是 undefined，所以这里不能再拿 reportId.value 兜底 —— 兜底会把「地址里没有 id」
//: 变成「有 id」，下面的三级降级就判断不出来了。
const routeId = computed(() => String(route.params.id ?? '').trim())

//: 已经加载的报告 id。不能只看「report 有没有值」：从 /report/A 跳到
//: /report/B 时 store 里仍有 A 的报告，`if (report.value) return` 会把这次切换吃掉，
//: 页面继续显示 A 且没有任何提示。见 docs/audit/frontend-api-check.md 4.3。
const loadedId = ref('')

//: 三级降级全失败时要说的那句人话。replace('/') 会把本页的 DOM 一起换掉，光写进
//: loadError 用户根本看不见，所以顺手放一份到 sessionStorage 交给上传页接手显示。
const NOTICE_KEY = 'qqreport.notice.v1'

/** 后端最近一份「文件还在」的报告 id；读不出来就返回空串。 */
async function latestSavedId(): Promise<string> {
  const list = await fetchReports(20)
  //: 索引与磁盘会漂移（app/api/reports.py:list_reports 逐行给 exists），
  //: 挑第一份文件真的还在的，否则会 404 到一个只剩索引的空壳。
  return list.reports.find((item) => item.exists)?.id ?? ''
}

/**
 * 报告页取数。四条路，按「地址里有没有 id」分成两组：
 *
 * **地址里有 id** —— 用户指名要这一份（点历史、或刷新时地址里带着）：
 *   ① 内存里正好是这一份（刚分析完从上传页跳过来）→ 直接渲染，不打接口；
 *   ② 否则按 id 取；取不到就**停在原页显示原因**。
 * 刻意不从 ②继续降级到别的报告：用户点的是「上周的群」，给他看另一份等于
 * 骗人。想看别的，页面上有回上传页的入口。
 *
 * **地址里没有 id** —— 只能是两种来路：拖进来的本地 report.json（数据在内存
 * 里、后端从没参与），或者刷新/直接访问（内存是空的）：
 *   ③ 内存里有 → 渲染，并把地址补成带 id 的形式（后端来的一份才有 id）；
 *   ④ 内存也没有 → 取后端最近一份已落盘的，补上地址；
 *   ⑤ 都没有 → 回上传页，并把原因带过去（sessionStorage，因为 replace 会把
 *      本页 DOM 一起换掉，光写进 loadError 用户看不见）。
 */
async function ensureReport() {
  const id = routeId.value
  loadError.value = ''

  //: 同一次挂载里已经落到这份就不重复拉（loadedId 非空才算「落过」，否则刚挂载
  //: 时它是空串，会和「地址里没有 id」误判成同一件事）
  if (loadedId.value && report.value && loadedId.value === id) {
    //: loading 初值是 true，任何短路分支都必须把它落回 false，否则停在转圈上
    loading.value = false
    return
  }

  loading.value = true
  try {
    if (id) {
      // ① 内存里就是这一份（刚分析完跳过来）：省掉一次 90 KB 的重复请求
      if (report.value && dataSource.value === 'api' && reportId.value === id) {
        loadedId.value = id
        void loadExtras()
        return
      }
      // ② 按 id 取。失败就留在本页报错，不换一份来糊弄
      const data = await fetchReport(id)
      setReport(data, 'api', id)
      loadedId.value = id
      void loadExtras()
      return
    }

    // ③ 没有 id 但内存里有：本地 report.json，地址保持不带 id（它没有后端 id）
    if (report.value && dataSource.value !== 'none') {
      loadedId.value = reportId.value || loadedId.value
      if (reportId.value) {
        void router.replace('/report/' + encodeURIComponent(reportId.value))
      }
      void loadExtras()
      return
    }

    // ④ 刷新 / 直接访问：落到后端最近一份
    const latest = await latestSavedId()
    if (latest) {
      const data = await fetchReport(latest)
      //: 先落 store 再改地址：地址一变会再触发一次 ensureReport，那时 loadedId
      //: 已等于 latest，走最上面的短路分支，不会再拉第二遍
      setReport(data, 'api', latest)
      loadedId.value = latest
      void router.replace('/report/' + encodeURIComponent(latest))
      void loadExtras()
      return
    }

    // ⑤ 真的什么都没有
    throw new Error('后端还没有保存过任何报告')
  } catch (err) {
    const reason = err instanceof Error ? err.message : String(err)
    loading.value = false
    if (id) {
      //: 有明确目标却打不开：留在本页，把原因写在错误卡上（模板里已有这个分支）
      loadError.value = '这份报告打不开：' + reason
      return
    }
    loadError.value = '报告没能打开：' + reason + '，已回到上传页'
    try {
      sessionStorage.setItem(NOTICE_KEY, loadError.value)
    } catch {
      /* 隐私模式禁用了存储：提示送不过去，但不能因为送提示把跳转也搞挂 */
    }
    void router.replace('/')
    return
  } finally {
    loading.value = false
  }
}

onMounted(ensureReport)
watch(() => route.params.id, ensureReport)

/* ---------------------------------------------------- 派生数据 */

const timeRange = computed(() => meta.value.time_range ?? {})
const rangeText = computed(() => {
  const text = dateRange(timeRange.value.start, timeRange.value.end)
  return text || '时间范围未知'
})
const daysText = computed(() => {
  const d = timeRange.value.days ?? meta.value.days
  return d ? `跨度 ${Number(d).toFixed(0)} 天` : daysBetween(timeRange.value.start, timeRange.value.end)
})

const filter = computed(() => meta.value.filter ?? {})
const keptRatio = computed(() => pct(filter.value.kept, filter.value.totalInput, 1))
const botList = computed(() => bots.value)
const botMessages = computed(() => {
  const explicit = Number(filter.value.dropped?.bot)
  if (Number.isFinite(explicit) && explicit > 0) return explicit
  return botList.value.reduce((a, b) => a + (Number(b.message_count) || 0), 0)
})
const systemDropped = computed(() => Number(filter.value.dropped?.system ?? 0) || 0)

const hourLabels = computed(() => hours.value.map((_, i) => String(i)))
const hourPeak = computed(() => {
  if (!hasHourData.value) return null
  let idx = 0
  hours.value.forEach((v, i) => {
    if (v > hours.value[idx]) idx = i
  })
  return { index: idx, value: hours.value[idx], label: `${idx}:00 – ${idx}:59` }
})

const monthLabels = MONTHS
const weekdayLabels = WEEKDAYS

const topBoardPreview = computed(() => boards.value.find((b) => b.key === 'talkative'))
const topTalker = computed(() => topBoardPreview.value?.entries?.[0])

const wordsForCloud = ref<'raw' | 'dedup'>('raw')
const includeEmoji = ref(true)

const canToggleDedup = computed(() => !!dedupWords.value && dedupWords.value.length > 0)
watch(canToggleDedup, (ok) => {
  if (!ok) wordsForCloud.value = 'raw'
})

const baseWords = computed(() => (wordsForCloud.value === 'dedup' && dedupWords.value ? dedupWords.value : words.value))

const visibleWords = computed(() => {
  const list = baseWords.value.map((w) => ({
    ...w,
    isEmoji: w.isEmoji === undefined ? false : Boolean(w.isEmoji)
  }))
  return includeEmoji.value ? list : list.filter((w) => !w.isEmoji)
})

const emojiWordCount = computed(() => baseWords.value.filter((w) => w.isEmoji).length)

/* ------------------------------------------- 梗 ↔ 热词的双份归属 */

//: 热词表（**原始 topWords**，不受 raw/dedup 与 emoji 开关影响）：
//: 一个词在不在热词表里是分析结果，不该跟着展示开关变。
const hotWords = computed(() => new Set(words.value.map((w) => String(w.word ?? '')).filter(Boolean)))

//: 反向：每个热词分别出现在几条梗的左右搭配里。
//: 只数 topWords 里的词，别的搭配词不进表 —— 否则明细表会长出一堆长尾。
const wordMemeHits = computed(() => {
  const hot = hotWords.value
  const hits = new Map<string, number>()
  for (const board of boards.value) {
    if (board.kind !== 'meme') continue
    for (const raw of board.items) {
      const item = raw as MemeItem
      const seen = new Set<string>()
      const slots = item.slots
      for (const word of [...(slots?.left ?? []), ...(slots?.right ?? [])]) {
        const text = String(word ?? '')
        //: 一条梗里同一个词出现两次只算一次
        if (!text || seen.has(text)) continue
        seen.add(text)
        if (hot.has(text)) hits.set(text, (hits.get(text) ?? 0) + 1)
      }
    }
  }
  return hits
})

const wordRows = computed(() => {
  const nameOf = (uin?: string, fallbackName?: string) => {
    if (fallbackName) return fallbackName
    if (!uin) return '—'
    const sender = senders.value.find((s) => s.uin === uin || s.key === uin)
    return sender?.name || uin
  }
  return visibleWords.value.map((w, i) => ({
    rank: Number(w.rank) || i + 1,
    word: w.word || '',
    freq: Number(w.freq) || 0,
    length: Number(w.length) || Array.from(String(w.word ?? '')).length,
    isEmoji: Boolean(w.isEmoji),
    user: nameOf(w.topSender, w.topSenderName),
    sample: w.sample || '',
    memeHits: wordMemeHits.value.get(String(w.word ?? '')) ?? 0
  }))
})

const wordsEmpty = computed(() => !visibleWords.value.length)

/* ---------------------------------------------------- 拼词微调 */

// 后端 /report/{id}/words 的 pairs 来自内存里的 job.word_pairs，
// JobRegistry 只留最近 32 个任务：进程重启、或这条任务被挤掉以后，
// 对已经落盘的报告就恒为空。所以这里要区分「确实没有建议」和「建议随进程丢了」。
const wordPairs = ref<WordPair[]>([])
const pairsState = ref<'idle' | 'loading' | 'ready' | 'error'>('idle')
const pairsError = ref('')
const applyingPair = ref('')
const appliedPairs = ref<string[]>([])
const pairMessage = ref('')

const pairKey = (p: WordPair) => String(p.ab ?? `${p.a ?? ''}${p.b ?? ''}`)
const pairWords = (p: WordPair) => `${p.a ?? ''}+${p.b ?? ''}` + (p.ab ? ' → ' + p.ab : '')
const joinPair = (p: WordPair) => String(p.ab ?? `${p.a ?? ''}${p.b ?? ''}`)

async function loadWordPairs() {
  if (dataSource.value !== 'api' || !reportId.value) {
    pairsState.value = 'idle'
    return
  }
  pairsState.value = 'loading'
  pairsError.value = ''
  try {
    const data = await fetchReportWords(reportId.value)
    wordPairs.value = data.pairs
    pairsState.value = 'ready'
  } catch (err) {
    pairsError.value = err instanceof Error ? err.message : String(err)
    pairsState.value = 'error'
  }
}

async function applyPair(pair: WordPair) {
  const key = pairKey(pair)
  if (applyingPair.value || appliedPairs.value.includes(key)) return
  if (!reportId.value) return
  applyingPair.value = key
  pairMessage.value = ''
  try {
    const word = joinPair(pair)
    await mergeWords(reportId.value, { word, groupId: String(meta.value.group_id ?? '') })
    appliedPairs.value = [...appliedPairs.value, key]
    pairMessage.value = `已把「${word}」写进本机词表，下次分析生效（当前报告不变）`
  } catch (err) {
    pairMessage.value = err instanceof Error ? err.message : String(err)
  } finally {
    applyingPair.value = ''
  }
}

/* ---------------------------------------------------- AI 文案 */

const aiCopy = ref('')
const aiState = ref<'idle' | 'loading' | 'ready' | 'error' | 'off'>('idle')
const aiError = ref('')

const canUseAi = computed(
  () => dataSource.value === 'api' && !!reportId.value && settings.aiEnabled && !!settings.apiKey
)

async function loadAiCopy() {
  if (!canUseAi.value) {
    aiState.value = 'off'
    aiCopy.value = ''
    return
  }
  aiState.value = 'loading'
  aiError.value = ''
  try {
    aiCopy.value = await generateCopy({ report_id: reportId.value, scope: 'overview', apiKey: settings.apiKey })
    aiState.value = 'ready'
  } catch (err) {
    aiError.value = err instanceof Error ? err.message : String(err)
    aiState.value = 'error'
  }
}

async function loadExtras() {
  appliedPairs.value = []
  pairMessage.value = ''
  wordPairs.value = []
  aiCopy.value = ''
  await Promise.all([loadWordPairs(), loadAiCopy()])
}

/* ---------------------------------------------------- 工具条动作 */

/** 统一处理「导出成功」：记住路径、给一句带位置的话、几秒后自己清掉。 */
function markExported(result: ExportResult, seconds = 8000) {
  lastExport.value = { path: result.path, name: result.name }
  pngOk.value = `已保存到 ${result.dir}`
  setTimeout(() => (pngOk.value = ''), seconds)
}

/**
 * 导出 PNG。
 *
 * 两条路，按「有没有后端 id」分：
 *
 *   * 有 id（后端报告）→ 浏览器画图，**字节交给后端写盘**。这条路是用户报的
 *     「没有权限在此位置保存文件」的正解：落盘在服务端，浏览器全程不碰磁盘。
 *   * 没有 id（本地拖进来的 report.json）→ 只能走浏览器下载，没有后端可用；
 *     那条路失败时浏览器自己弹窗，我们拦不住，所以提示语里写一句。
 */
async function exportPng() {
  if (!pageRef.value || busyPng.value) return
  busyPng.value = true
  pngError.value = ''
  pngOk.value = ''
  lastExport.value = null
  const prevTab = tab.value
  try {
    const node = pageRef.value
    const name = safeFilename(`${groupName.value}-年度报告-${prevTab}`)
    if (dataSource.value === 'api' && reportId.value) {
      const dataUrl = await domToPngDataUrl(node, { scale: 2, padding: 0 })
      const blob = dataUrlToBlob(dataUrl)
      markExported(await exportReportPng(reportId.value, blob, name))
    } else {
      await exportNodeToPng(node, { filename: name, scale: 2, padding: 0 })
      pngOk.value = '长图已交给浏览器下载（本地文件模式没有后端，存到哪由浏览器决定）'
      setTimeout(() => (pngOk.value = ''), 8000)
    }
  } catch (err) {
    pngError.value = err instanceof Error ? err.message : String(err)
  } finally {
    busyPng.value = false
  }
}

/** 导出 HTML。后端拼好的 standalone 页面由后端自己写盘，前端只拿路径。 */
async function exportHtml() {
  if (busyHtml.value) return
  if (dataSource.value === 'local' || !reportId.value) {
    // 本地文件模式没有后端，给出明确解释而不是静默失败
    pngError.value = '本地打开的报告没有后端 id，导出 HTML 需要先通过上传页让后端分析一次。'
    setTimeout(() => (pngError.value = ''), 6000)
    return
  }
  busyHtml.value = true
  pngError.value = ''
  pngOk.value = ''
  lastExport.value = null
  try {
    markExported(await exportReportHtml(reportId.value, safeFilename(groupName.value + '-年度报告', '年度报告')))
  } catch (err) {
    pngError.value = err instanceof Error ? err.message : String(err)
  } finally {
    busyHtml.value = false
  }
}

/**
 * 导出「报告模板」单文件 HTML（design/templates/<id>/ 那套 30 屏页面）。
 *
 * 与 exportHtml 的区别：那条导的是**本页这个 Vue 报告**的壳（standalone.html），
 * 长图和它一个内容；这条导的是完全另一套设计好的页面，它只吃报告 JSON + 取舍，
 * 不吃本页的主题与 DOM。两条都写 data/exports/，返回体里都有 path 与 dir。
 *
 * 后端这条路由同时会重写 reports/<id>.json（与取舍页的「导出成正式报告」同源），
 * 所以导完顺手刷新一次内存态，免得本页还显示定稿前的内容。
 */
async function exportTemplate(templateId: string) {
  if (busyTemplate.value) return
  if (dataSource.value === 'local' || !reportId.value) {
    pngError.value = '本地打开的报告没有后端 id，导出单文件需要先通过上传页让后端分析一次。'
    setTimeout(() => (pngError.value = ''), 6000)
    return
  }
  busyTemplate.value = true
  pngError.value = ''
  pngOk.value = ''
  lastExport.value = null
  try {
    const result = await exportTemplateHtml(
      reportId.value,
      templateId,
      safeFilename(groupName.value + '-年度报告', '年度报告')
    )
    lastExport.value = { path: result.htmlPath, name: result.name }
    const size = result.htmlBytes >= 1024 * 1024
      ? (result.htmlBytes / 1024 / 1024).toFixed(1) + ' MB'
      : Math.round(result.htmlBytes / 1024) + ' KB'
    pngOk.value = `已保存到 ${result.htmlDir}（${result.name}，${size}，可离线打开）`
    setTimeout(() => (pngOk.value = ''), 8000)
    //: 后端已把取舍后的版本写回 reports/<id>.json，本页拿的还是定稿前的内存态
    try {
      const fresh = await fetchReport(reportId.value)
      setReport(fresh, 'api', reportId.value)
    } catch {
      /* 刷新失败不影响「文件已经导出去了」这个事实，不覆盖成功提示 */
    }
  } catch (err) {
    pngError.value = err instanceof Error ? err.message : String(err)
  } finally {
    busyTemplate.value = false
  }
}

/** 在资源管理器里定位刚导出的文件。 */
async function revealLastExport() {
  if (!lastExport.value) return
  try {
    await revealExport(lastExport.value.path)
  } catch (err) {
    pngOk.value = ''
    pngError.value = err instanceof Error ? err.message : String(err)
  }
}

function printPage() {
  window.print()
}

const htmlEnabled = computed(() => dataSource.value === 'api' && !!reportId.value)
</script>

<template>
  <div class="wrap report-page">
    <div v-if="loading" class="loading card">
      <span class="spinner" aria-hidden="true"></span>
      <p>正在取回报告…</p>
    </div>

    <div v-else-if="loadError" class="loading card">
      <p class="err-title">报告打不开</p>
      <p class="muted">{{ loadError }}</p>
      <div class="row">
        <button class="btn" type="button" @click="ensureReport">重试</button>
        <RouterLink class="btn btn-ghost" to="/">回到上传页</RouterLink>
      </div>
    </div>

    <template v-else-if="report">
      <!-- 工具条 -->
      <div class="report-bar">
        <Toolbar
          :busy-png="busyPng"
          :busy-html="busyHtml"
          :busy-template="busyTemplate"
          :html-enabled="htmlEnabled"
          @png="exportPng"
          @html="exportHtml"
          @template="exportTemplate"
          @print="printPage"
        />
        <p v-if="pngError" class="bar-msg err">{{ pngError }}</p>
        <p v-else-if="pngOk" class="bar-msg ok">
          {{ pngOk }}
          <button v-if="lastExport" class="bar-link" type="button" @click="revealLastExport">打开所在文件夹</button>
        </p>
      </div>

      <!-- 报告主体（PNG 导出目标） -->
      <div ref="pageRef" class="report-body">
        <header class="cover card">
          <div class="cover-glow" aria-hidden="true"></div>
          <div class="cover-inner">
            <div class="cover-left">
              <p class="eyebrow">ANNUAL REPORT · {{ new Date().getFullYear() }}</p>
              <h1 class="hero-title cover-title">{{ meta.title || groupName + ' · 年度报告' }}</h1>
              <p class="cover-range">{{ rangeText }}<span v-if="daysText"> · {{ daysText }}</span></p>
              <div class="cover-badges">
                <span class="pill pill-accent">{{ num(totalMessages) }} 条消息</span>
                <span class="pill">{{ num(senderCount) }} 位成员</span>
                <span v-if="meta.exporter" class="pill">导出自 {{ meta.exporter }}</span>
              </div>
            </div>
            <div class="cover-avatar">
              <Avatar :src="meta.group_avatar || ''" :name="groupName" :size="86" :radius="24" ring />
            </div>
          </div>

          <dl class="cover-stats">
            <div>
              <dt>总消息</dt>
              <dd class="num">{{ num(totalMessages) }}</dd>
            </div>
            <div>
              <dt>纳入分析</dt>
              <dd class="num">{{ num(analyzedMessages) }}</dd>
            </div>
            <div>
              <dt>参与人数</dt>
              <dd class="num">{{ num(senderCount) }}</dd>
            </div>
            <div>
              <dt>最活跃</dt>
              <dd class="cover-top">
                <span v-if="topTalker" class="cover-top-name" :title="String(topTalker.name ?? '')">{{ topTalker.name }}</span>
                <span v-else class="muted">—</span>
              </dd>
            </div>
          </dl>
        </header>

        <!-- AI 文案：只有「设置里开了 AI 文案 + 填了 key + 报告来自后端」才会去请求 -->
        <article v-if="dataSource === 'api' && reportId" class="card card-lg ai-card">
          <div class="section-title">
            <span class="dot"></span>
            <h2>AI 说两句</h2>
            <span v-if="aiState === 'ready'" class="pill pill-accent">模型生成</span>
            <span v-else-if="aiState === 'off'" class="pill">未开启</span>
          </div>

          <p v-if="aiState === 'off'" class="tiny muted">
            设置页里打开「启用 AI 文案」并填好 API Key 后，这里会显示一段由模型写的开场。关掉时报告其余部分完全不受影响。
          </p>
          <p v-else-if="aiState === 'loading'" class="tiny muted">正在请模型写一段…（失败会自动降级，不影响报告）</p>
          <p v-else-if="aiState === 'error'" class="tiny muted">
            模型没有返回可用的文案：{{ aiError }}
            <button class="btn btn-sm btn-ghost" type="button" @click="loadAiCopy">重试</button>
          </p>
          <blockquote v-else class="ai-copy">{{ aiCopy }}</blockquote>
        </article>

        <TabBar v-model="tab" :tabs="TABS" class="report-tabs" />

        <!-- ============================================ 总览 -->
        <section v-if="tab === 'overview'" class="tab-body tab-overview">
          <div class="stat-grid">
            <StatTile label="消息总量" :value="num(totalMessages)" :hint="filter.totalInput ? '原始 ' + num(filter.totalInput) + ' 条' : '导出内全部消息'" accent />
            <StatTile label="纳入分析" :value="num(analyzedMessages)" :hint="filter.kept ? '保留率 ' + keptRatio : '可用于统计的消息'" />
            <StatTile label="发言成员" :value="num(senderCount)" :hint="meta.identity?.multi_card_count ? '多开小号 ' + num(meta.identity.multi_card_count) + ' 个' : '按 QQ 号去重'" />
            <StatTile label="日均消息" :value="num(Math.round(totalMessages / Math.max(1, Number(timeRange.days ?? meta.days ?? 1))))" hint="按统计跨度平均" />
          </div>

          <!-- 小时分布 -->
          <article class="card card-lg chart-card">
            <div class="section-title">
              <span class="dot"></span>
              <h2>一天里的 24 小时</h2>
              <span v-if="hourPeak" class="pill pill-accent2">最热闹 {{ hourPeak.label }}</span>
            </div>
            <BarChart
              v-if="hasHourData"
              :data="hours"
              :labels="hourLabels"
              :height="200"
              aria-label="24 小时消息分布"
            />
            <EmptyState v-else text="本群没有这类数据（缺少小时分布）" compact />
            <p v-if="hourPeak" class="chart-note">
              高峰出现在 <b>{{ hourPeak.label }}</b>，一共 {{ num(hourPeak.value) }} 条，占全天的 {{ pct(hourPeak.value, totalMessages, 1) }}。
            </p>
          </article>

          <div class="chart-row">
            <!-- 月分布 -->
            <article class="card card-lg chart-card">
              <div class="section-title">
                <span class="dot"></span>
                <h2>月度节奏</h2>
              </div>
              <BarChart v-if="hasMonthData" :data="months" :labels="monthLabels" :height="170" aria-label="月度消息分布" />
              <EmptyState v-else text="后端没有提供月度分布" compact />
            </article>

            <!-- 周分布 -->
            <article class="card card-lg chart-card">
              <div class="section-title">
                <span class="dot"></span>
                <h2>一周里的哪几天</h2>
              </div>
              <BarChart v-if="hasWeekdayData" :data="weekdays" :labels="weekdayLabels" :height="170" aria-label="星期分布" />
              <EmptyState v-else text="后端没有提供星期分布" compact />
            </article>
          </div>

          <!-- 过滤明细 -->
          <article class="card card-lg">
            <div class="section-title">
              <span class="dot"></span>
              <h2>哪些内容被过滤了</h2>
            </div>
            <div class="filter-grid">
              <div class="filter-item">
                <span class="fi-label">原始输入</span>
                <b class="num">{{ num(filter.totalInput ?? totalMessages) }}</b>
              </div>
              <div class="filter-item good">
                <span class="fi-label">保留</span>
                <b class="num">{{ num(filter.kept ?? analyzedMessages) }}</b>
              </div>
              <div class="filter-item">
                <span class="fi-label">系统消息</span>
                <b class="num">{{ num(systemDropped) }}</b>
              </div>
              <div class="filter-item warn">
                <span class="fi-label">判定为 bot</span>
                <b class="num">{{ num(botMessages) }}</b>
              </div>
              <div class="filter-item">
                <span class="fi-label">纯文本</span>
                <b class="num">{{ num(filter.textMessages ?? 0) }}</b>
              </div>
              <div class="filter-item">
                <span class="fi-label">无文字但保留</span>
                <b class="num">{{ num(filter.textlessKept ?? 0) }}</b>
              </div>
            </div>

            <div class="bot-block">
              <div class="bot-head">
                <h3>被当成 bot 过滤掉的账号</h3>
                <span class="pill">{{ num(botList.length) }} 个</span>
              </div>
              <p class="bot-tip tiny muted">
                这些账号的消息不参与榜单与热词统计。判定依据来自发送频率、内容重复度等启发式规则。
              </p>

              <EmptyState v-if="!botList.length" text="本群没有账号被判定为 bot" glyph="✓" compact />
              <ul v-else class="bot-list">
                <li v-for="(bot, i) in botList" :key="bot.key || bot.uin || i" class="bot-item">
                  <Avatar :src="report.avatars?.[bot.uin || ''] || ''" :name="bot.name || bot.uin" :size="26" />
                  <div class="bot-main">
                    <span class="bot-name">{{ bot.name || bot.uin || '未知账号' }}</span>
                    <span v-if="bot.reasons?.length" class="bot-reasons tiny muted">{{ bot.reasons.join(' · ') }}</span>
                  </div>
                  <span class="bot-count num">{{ num(bot.message_count) }} 条</span>
                </li>
              </ul>
            </div>
          </article>

          <!-- 元信息 -->
          <article class="card card-lg meta-card">
            <div class="section-title">
              <span class="dot"></span>
              <h2>这份报告是怎么来的</h2>
            </div>
            <dl class="meta-list">
              <div><dt>群号</dt><dd>{{ meta.group_id || '—' }}</dd></div>
              <div><dt>导出工具</dt><dd>{{ meta.exporter || '—' }}<template v-if="meta.qce_version"> {{ meta.qce_version }}</template></dd></div>
              <div><dt>源文件</dt><dd class="ellipsis" :title="meta.source_file">{{ meta.source_file || '—' }}</dd></div>
              <div><dt>文件大小</dt><dd>{{ meta.source_bytes ? bytes(meta.source_bytes) : '—' }}</dd></div>
              <div><dt>生成时间</dt><dd>{{ meta.generated_at || '—' }}</dd></div>
              <div v-if="meta.timings?.total"><dt>解析耗时</dt><dd class="num">{{ Number(meta.timings.total).toFixed(1) }} 秒</dd></div>
            </dl>
            <p v-if="meta.streamed" class="tiny muted">流式解析：大文件边读边算，未整体载入内存。</p>
            <ul v-if="meta.warnings?.length" class="warn-list">
              <li v-for="(w, i) in meta.warnings" :key="i">{{ w }}</li>
            </ul>
          </article>
        </section>

        <!-- ============================================ 榜单 -->
        <section v-else-if="tab === 'boards'" class="tab-body">
          <div class="tab-head">
            <h2 class="tab-title">{{ boards.length }} 个榜单</h2>
            <p class="tiny muted">点击卡片标题可收起；空榜会明确告诉你「本群没有这类数据」。</p>
          </div>
          <EmptyState v-if="!boards.length" text="后端没有返回任何榜单" />
          <div v-else class="board-grid">
            <BoardCard v-for="board in boards" :key="board.key" :board="board" :hot-words="hotWords" />
          </div>
        </section>

        <!-- ============================================ 热词 -->
        <section v-else-if="tab === 'words'" class="tab-body">
          <div class="words-head">
            <div class="tab-head">
              <h2 class="tab-title">大家都在说什么</h2>
              <p class="tiny muted">词频统计来自纳入分析的文本消息，已按停用词过滤。</p>
            </div>
            <div class="words-switches">
              <label class="switch" :title="'数据里已有 isEmoji 标记，这里按标记过滤'">
                <input v-model="includeEmoji" type="checkbox" />
                <span class="switch-track" aria-hidden="true"><i></i></span>
                <span class="switch-label">表情也计入<template v-if="emojiWordCount">（{{ num(emojiWordCount) }} 个）</template></span>
              </label>
              <label v-if="canToggleDedup" class="switch">
                <input v-model="wordsForCloud" type="checkbox" true-value="dedup" false-value="raw" />
                <span class="switch-track" aria-hidden="true"><i></i></span>
                <span class="switch-label">剔除复读内容</span>
              </label>
            </div>
          </div>

          <EmptyState v-if="wordsEmpty" text="本群没有这类数据（没有可统计的热词）" />

          <template v-else>
            <article class="card card-lg cloud-card">
              <WordCloud :words="visibleWords" :width="960" :height="420" :max-words="60" />
            </article>

            <!-- 拼词微调：后端 /words 的 pairs，选中就写进本机词表（下次分析生效） -->
            <article class="card card-lg pairs-card">
              <div class="section-title">
                <span class="dot"></span>
                <h2>拼词建议</h2>
                <span v-if="pairsState === 'ready'" class="pill">{{ num(wordPairs.length) }} 条</span>
                <button class="btn btn-sm btn-ghost" type="button" :disabled="pairsState === 'loading'" @click="loadWordPairs">
                  {{ pairsState === 'loading' ? '读取中…' : '重新读取' }}
                </button>
              </div>
              <p class="tiny muted">
                这些是「两个词总黏在一起」的候选，可能该合成一个词。点一下写进本机词表，<b>下次分析</b>才会生效，当前这份报告不会被改动。
              </p>
              <p v-if="pairsState === 'idle'" class="tiny muted">
                本地打开的报告没有后端 id，拼词微调只对「上传分析」出来的报告可用。
              </p>
              <p v-else-if="pairsState === 'error'" class="tiny muted">读取失败：{{ pairsError }}</p>
              <p v-else-if="pairsState === 'ready' && !wordPairs.length" class="tiny muted">
                没有拼词建议（也可能是这份报告的分析任务已不在内存里，后端重启后会这样）。
              </p>
              <ul v-else-if="wordPairs.length" class="pair-list">
                <li v-for="pair in wordPairs" :key="pairKey(pair)" class="pair-item">
                  <span class="pair-words">{{ pairWords(pair) }}</span>
                  <span class="tiny muted">
                    共现 {{ num(pair.freq) }} 次 · PMI {{ Number(pair.pmi ?? 0).toFixed(2) }} · 得分 {{ Number(pair.score ?? 0).toFixed(2) }}
                  </span>
                  <button
                    class="btn btn-sm"
                    type="button"
                    :disabled="applyingPair === pairKey(pair) || appliedPairs.includes(pairKey(pair))"
                    @click="applyPair(pair)"
                  >
                    {{ appliedPairs.includes(pairKey(pair)) ? '已加入' : applyingPair === pairKey(pair) ? '写入中…' : '合并成一个词' }}
                  </button>
                </li>
              </ul>
              <p v-if="pairMessage" class="tiny muted">{{ pairMessage }}</p>
            </article>

            <article class="card card-lg words-table-card">
              <div class="section-title">
                <span class="dot"></span>
                <h2>热词明细</h2>
                <span class="pill">{{ num(wordRows.length) }} 个词</span>
              </div>
              <div class="table-wrap">
                <table class="word-table">
                  <thead>
                    <tr>
                      <th class="c-rank">#</th>
                      <th class="c-word">词</th>
                      <th class="c-freq">次数</th>
                      <th class="c-user">最长使用者</th>
                      <th class="c-meme">出现在梗里</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in wordRows" :key="row.rank + row.word">
                      <td class="c-rank num">{{ row.rank }}</td>
                      <td class="c-word">
                        <span class="word-chip" :class="{ emoji: row.isEmoji }">{{ row.word }}</span>
                        <span v-if="row.isEmoji" class="tiny muted">表情</span>
                      </td>
                      <td class="c-freq num">{{ num(row.freq) }}</td>
                      <td class="c-user" :title="row.sample">{{ row.user }}</td>
                      <td class="c-meme">
                        <span v-if="row.memeHits" class="pill tiny">{{ row.memeHits }} 条</span>
                        <span v-else class="muted tiny">—</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </article>
          </template>
        </section>

        <!-- ============================================ 成员 -->
        <section v-else-if="tab === 'members'" class="tab-body">
          <MembersTable />
        </section>

        <footer class="report-foot">
          <span>由 QQ 群聊年度报告生成器渲染</span>
          <span v-if="meta.generated_at">· {{ meta.generated_at }}</span>
        </footer>
      </div>
    </template>

    <div v-else class="loading card">
      <p class="muted">还没有载入报告。</p>
      <RouterLink class="btn" to="/">去上传</RouterLink>
    </div>
  </div>
</template>

<style scoped>
.report-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 60px 20px;
  text-align: center;
}

.err-title {
  font-size: 17px;
  font-weight: 700;
}

.spinner {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  border: 2.5px solid color-mix(in srgb, var(--fg) 15%, transparent);
  border-top-color: var(--accent);
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.report-bar {
  display: flex;
  flex-direction: column;
  gap: 6px;
  position: sticky;
  top: 74px;
  z-index: 20;
}

.bar-msg {
  font-size: 12.5px;
  padding: 6px 12px;
  border-radius: 999px;
  background: var(--panel);
  border: 1px solid var(--border);
}

.bar-msg.err {
  color: #ff9aa2;
  border-color: color-mix(in srgb, #f0616d 40%, transparent);
}

.bar-msg.ok {
  color: var(--accent);
}

.bar-link {
  margin-left: 10px;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;
  opacity: 0.85;
}

.bar-link:hover {
  opacity: 1;
}

.report-body {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 4px 0 8px;
  /* 导出 PNG 时给一点内边距，避免内容贴边 */
  background: transparent;
}

/* ---------------------------------------------------- 封面 */

.cover {
  position: relative;
  overflow: hidden;
  padding: 30px 30px 22px;
}

.cover-glow {
  position: absolute;
  inset: -40% -10% auto auto;
  width: 460px;
  height: 460px;
  pointer-events: none;
  background: radial-gradient(circle, color-mix(in srgb, var(--accent) 26%, transparent), transparent 62%);
  filter: blur(6px);
}

.cover-inner {
  position: relative;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
}

.cover-left {
  min-width: 0;
}

.cover-title {
  font-size: clamp(26px, 4vw, 40px);
  font-weight: 800;
  letter-spacing: -0.03em;
  line-height: 1.16;
  margin: 10px 0 10px;
  word-break: break-word;
}

.cover-range {
  color: var(--muted);
  font-size: 13.5px;
  font-variant-numeric: tabular-nums;
}

.cover-badges {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
  margin-top: 14px;
}

.cover-avatar {
  flex: none;
}

.cover-stats {
  position: relative;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin: 24px 0 0;
  padding-top: 18px;
  border-top: 1px solid var(--border);
}

.cover-stats dt {
  font-size: 11.5px;
  color: var(--muted);
  letter-spacing: 0.06em;
}

.cover-stats dd {
  margin: 3px 0 0;
  font-size: clamp(17px, 2.2vw, 24px);
  font-weight: 750;
  letter-spacing: -0.03em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cover-top-name {
  font-size: clamp(15px, 1.8vw, 20px);
}

.report-tabs {
  align-self: flex-start;
}

/* ---------------------------------------------------- AI 文案 */

.ai-card {
  margin-bottom: 14px;
}

.ai-copy {
  margin: 0;
  padding: 14px 16px;
  border-left: 3px solid var(--accent);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  background: var(--accent-soft);
  font-size: 14.5px;
  line-height: 1.85;
  white-space: pre-wrap;
}

/* ---------------------------------------------------- 拼词建议 */

.pairs-card .section-title {
  align-items: center;
  flex-wrap: wrap;
}

.pairs-card .section-title .btn {
  margin-left: auto;
}

.pair-list {
  list-style: none;
  margin: 12px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 360px;
  overflow-y: auto;
}

.pair-item {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-2);
}

.pair-words {
  font-weight: 650;
  letter-spacing: 0.01em;
}

.pair-item .btn {
  margin-left: auto;
}

.tab-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
}

.chart-card {
  display: flex;
  flex-direction: column;
}

.chart-note {
  margin-top: 10px;
  font-size: 12.5px;
  color: var(--muted);
}

.chart-note b {
  color: var(--fg);
}

.chart-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
}

/* ---------------------------------------------------- 过滤 */

.filter-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 10px;
}

.filter-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 11px 13px;
  border-radius: var(--radius-sm);
  background: var(--bg-soft);
  border: 1px solid var(--border);
}

.filter-item b {
  font-size: 18px;
  font-weight: 750;
  letter-spacing: -0.02em;
}

.filter-item .fi-label {
  font-size: 11.5px;
  color: var(--muted);
}

.filter-item.good b {
  color: var(--accent-2);
}

.filter-item.warn b {
  color: #e2707d;
}

.bot-block {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
}

.bot-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.bot-head h3 {
  font-size: 14.5px;
  font-weight: 700;
}

.bot-tip {
  margin: 4px 0 12px;
  line-height: 1.6;
}

.bot-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 320px;
  overflow-y: auto;
}

.bot-item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 7px 11px;
  border-radius: var(--radius-sm);
  background: var(--bg-soft);
  border: 1px solid var(--border);
}

.bot-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
  line-height: 1.35;
}

.bot-name {
  font-size: 13px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bot-reasons {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bot-count {
  flex: none;
  font-size: 12px;
  color: var(--muted);
}

/* ---------------------------------------------------- 元信息 */

.meta-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 10px 22px;
  margin: 0;
}

.meta-list dt {
  font-size: 11.5px;
  color: var(--muted);
}

.meta-list dd {
  margin: 1px 0 0;
  font-size: 13px;
}

.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.warn-list {
  margin: 12px 0 0;
  padding-left: 18px;
  font-size: 12.5px;
  color: var(--muted);
  line-height: 1.7;
}

/* ---------------------------------------------------- 榜单 */

.tab-head h2 {
  font-size: 20px;
  font-weight: 750;
  letter-spacing: -0.02em;
}

.tab-head p {
  margin-top: 2px;
}

.board-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 14px;
  align-items: start;
}

/* ---------------------------------------------------- 热词 */

.words-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.words-switches {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
}

.switch {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-size: 13px;
  color: var(--muted);
  user-select: none;
}

.switch input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.switch-track {
  position: relative;
  display: inline-block;
  width: 36px;
  height: 20px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--fg) 14%, transparent);
  border: 1px solid var(--border);
  transition: background 0.18s var(--ease);
  flex: none;
}

.switch-track i {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--fg);
  transition: transform 0.18s var(--ease), background 0.18s var(--ease);
}

.switch input:checked + .switch-track {
  background: var(--accent);
}

.switch input:checked + .switch-track i {
  transform: translateX(16px);
  background: var(--bg);
}

.switch input:focus-visible + .switch-track {
  box-shadow: 0 0 0 3px var(--ring);
}

.switch-label {
  font-weight: 600;
}

.cloud-card {
  padding: 12px 16px;
}

.table-wrap {
  overflow-x: auto;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
}

.word-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.word-table thead th {
  text-align: left;
  font-size: 11.5px;
  letter-spacing: 0.06em;
  color: var(--muted);
  font-weight: 650;
  padding: 8px 12px;
  background: var(--bg-soft);
  border-bottom: 1px solid var(--border);
  position: sticky;
  top: 0;
}

.word-table td {
  padding: 7px 12px;
  border-bottom: 1px solid color-mix(in srgb, var(--border) 55%, transparent);
}

.word-table tbody tr:last-child td {
  border-bottom: 0;
}

.word-table tbody tr:hover {
  background: color-mix(in srgb, var(--accent) 5%, transparent);
}

.c-rank {
  width: 50px;
  color: var(--muted);
}

.c-word {
  font-weight: 650;
}

.c-freq {
  text-align: right;
  width: 90px;
  font-weight: 700;
}

.c-user {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.c-meme {
  width: 108px;
  text-align: right;
}

.word-chip {
  padding: 1px 7px;
  border-radius: 6px;
  background: var(--panel-2);
  border: 1px solid var(--border);
}

.word-chip.emoji {
  font-size: 15px;
}

.report-foot {
  display: flex;
  gap: 6px;
  justify-content: center;
  padding: 20px 0 4px;
  font-size: 11.5px;
  color: var(--muted);
}

@media (max-width: 760px) {
  .report-bar {
    position: static;
  }

  .cover {
    padding: 22px 18px 18px;
  }

  .cover-inner {
    flex-direction: column-reverse;
    align-items: flex-start;
  }

  .cover-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .board-grid {
    grid-template-columns: 1fr;
  }
}

@media print {
  .report-bar,
  .report-tabs {
    display: none !important;
  }

  .report-page {
    width: 100%;
  }
}
</style>
