// analysis: HTTP resource functions and their response readers.
import type { BlockCatalog, BlockItem, BlockSpec, PersonCell, PersonDetail, PersonList, Report, Sender, TopWord, WordPair } from '../types'
import { API_BASE, ApiError, readError, requestJSON } from './http'
import { streamProgress } from './progress'
import type { ProgressEvent } from './progress'
import type { Analysis, AnalysisBlocks, AnalysisCatalog, AnalysisPerson, AnalysisPersonGroup, AnalysisSummary, AnalysisTask, InputSettings, ItemParams, Member, Privacy } from '../types/analysis'

type AnalysisOptions = { params?: ItemParams; inputSettings?: InputSettings; privacy?: Privacy; avatarZip?: File | null; avatarSource?: string }

function analysisForm(file: File, options: AnalysisOptions): FormData {
  const form = new FormData()
  form.append('file', file, file.name)
  if (options.params) form.append('params', JSON.stringify(options.params))
  if (options.inputSettings) form.append('input_settings', JSON.stringify(options.inputSettings))
  if (options.privacy) form.append('privacy', JSON.stringify(options.privacy))
  if (options.avatarZip) form.append('avatars', options.avatarZip, options.avatarZip.name)
  if (options.avatarSource) form.append('avatar_source', options.avatarSource)
  return form
}

export function startAnalysis(file: File, options: AnalysisOptions = {}): Promise<{ analysisId: string; stage: string }> {
  return requestJSON('/analysis', { method: 'POST', body: analysisForm(file, options) })
}

export function fetchAnalysisStatus(id: string): Promise<AnalysisTask> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/status')
}

export function cancelAnalysis(id: string): Promise<AnalysisTask> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/cancel', { method: 'POST' })
}

export function streamAnalysisProgress(id: string, onEvent: (event: ProgressEvent) => void, onError: (error: Error) => void): () => void {
  return streamProgress(id, onEvent, onError)
}

export function fetchAnalyses(limit = 50): Promise<{ analyses: AnalysisSummary[] }> {
  return requestJSON('/analysis?limit=' + encodeURIComponent(String(limit)))
}

export function deleteAnalysis(id: string): Promise<{ analysisId: string; removed: boolean; inputRetained: boolean }> {
  return requestJSON('/analysis/' + encodeURIComponent(id), { method: 'DELETE' })
}

function readAnalysis(value: Analysis, expectedId?: string): Analysis {
  if (!value || !value.analysisId || expectedId && value.analysisId !== expectedId || !Array.isArray(value.roster) || !value.measures || !value.results) {
    throw new ApiError('分析数据版本或标识不匹配')
  }
  return value
}

export function fetchAnalysisCatalog(): Promise<AnalysisCatalog> {
  return requestJSON('/analysis/catalog')
}

export async function fetchAnalysis(id: string): Promise<Analysis> {
  return readAnalysis(await requestJSON<Analysis>('/analysis/' + encodeURIComponent(id)), id)
}

export async function uploadAnalysis(file: File, options: AnalysisOptions = {}): Promise<Analysis> {
  return readAnalysis(await requestJSON<Analysis>('/analysis/sync', { method: 'POST', body: analysisForm(file, options) }))
}

export function fetchAnalysisBlocks(id: string, options: { items?: string[]; output?: string; top?: number } = {}): Promise<AnalysisBlocks> {
  const query = new URLSearchParams()
  if (options.items) query.set('items', options.items.join(','))
  if (options.output) query.set('output', options.output)
  if (options.top !== undefined) query.set('top', String(options.top))
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/blocks?' + query)
}

function objectValue(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {}
}

function arrayValue(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((row): row is Record<string, unknown> => !!row && typeof row === 'object')
    : []
}

/** Assemble the existing report screen model from analysis facts and read views. */
export async function fetchReportView(id: string, top = 50): Promise<Report | null> {
  let analysis: Analysis
  try {
    analysis = await fetchAnalysis(id)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
  const [view, catalog, memberView] = await Promise.all([
    fetchAnalysisBlocks(id, { output: '*', top }),
    fetchAnalysisCatalog(),
    fetchAnalysisRoster(id)
  ])
  const declared = new Map(catalog.items.map((item) => [item.id, item]))
  const items: Record<string, BlockItem> = {}
  for (const [itemId, outputs] of Object.entries(view.blocks)) {
    const payload = outputs.main
    if (!payload) continue
    const spec = declared.get(itemId)
    items[itemId] = {
      id: itemId,
      name: spec?.name || itemId,
      desc: spec?.desc || '',
      prim: String(payload.prim ?? spec?.outputs.main?.prim ?? ''),
      scope: spec?.outputs.main?.subject || '',
      tier: spec?.grade || '',
      payload: payload as Record<string, unknown>
    }
  }
  const blocks = { order: Object.keys(items), items }
  const memberNames = new Map(memberView.roster.map((member) => [member.pid, member.name]))
  const wordPayload = objectValue(items['word.cloud']?.payload)
  const asWords = (value: unknown): TopWord[] => arrayValue(value).map((word, index) => {
    const sender = String(word.topSenderPid ?? '')
    return {
      rank: Number(word.rank) || index + 1,
      word: String(word.word ?? word.key ?? word.label ?? ''),
      freq: Number(word.value) || 0,
      length: Array.from(String(word.word ?? word.key ?? '')).length,
      topSender: sender,
      topSenderName: memberNames.get(sender) || '',
      sample: String(word.sample ?? '')
    }
  })
  const measures = analysis.measures
  const distribution = (itemId: string, count: number, key: (index: number) => string) => {
    const rows = measures[itemId]?.main?.rows ?? {}
    return Array.from({ length: count }, (_, index) => Number(rows[key(index)]?.v) || 0)
  }
  const checks = arrayValue(objectValue(items['group.filter']?.payload).checks)
  const named = (label: string) => checks.find((row) => row.label === label || row.name === label)
  const checkValue = (label: string) => Number(named(label)?.value) || 0
  const dropLabels: Record<string, string> = {
    '系统消息': 'system', '撤回': 'recalled', '机器人': 'bot', '卡片': 'card',
    '合并转发': 'forward', '纯表情包': 'sticker', '手动排除': 'excluded',
    '不在白名单': 'not_only', '过短': 'short', '空消息': 'empty'
  }
  const dropped: Record<string, number> = {}
  for (const [label, key] of Object.entries(dropLabels)) {
    const value = checkValue(label)
    if (value) dropped[key] = value
  }
  const group = analysis.group
  const selectedRange = group.selectedRange?.length ? group.selectedRange : group.range
  const name = group.name || '本群'
  const avatars: Record<string, string> = {}
  for (const member of memberView.roster) {
    if (member.avatarUrl || member.avatarRef) avatars[member.pid] = member.avatarUrl || member.avatarRef!
  }
  const rawWords = asWords(wordPayload.words)
  const dedupWords = asWords(objectValue(view.blocks['word.cloud']?.dedup).words)
  const report: Report = {
    analysis_id: id,
    meta: {
      group_name: name,

      group_id: group.id,
      title: name + ' · 年度报告',
      days: group.selectedDays ?? group.days,
      total_messages: group.scopeMessages ?? group.totalMessages,
      analyzed_messages: group.analyzedMessages,
      input_messages: group.totalMessages,
      time_range: { start: selectedRange[0], end: selectedRange[selectedRange.length - 1], days: group.selectedDays ?? group.days },
      generated_at: analysis.createdAt,
      privacy: { mode: analysis.privacy.mode, hidden: analysis.privacy.hide },
      filter: {
        totalInput: checkValue('原始条数') || group.totalMessages,
        kept: checkValue('保留条数') || group.analyzedMessages,
        droppedTotal: checkValue('剔除条数'),
        dropped
      },
      identity: { senders: memberView.roster.length },
      warnings: Object.entries(analysis.results)
        .filter(([, state]) => state.status !== 'ok')
        .map(([itemId, state]) => (declared.get(itemId)?.name || itemId)
          + (state.status === 'failed' ? '：分析失败' : '：已跳过'))
    },
    blocks,
    senders: memberView.roster.map(member => ({
      key: member.pid, uin: analysis.addressing === 'uin' ? member.address : '', name: member.name,
      aliases: member.aliases, message_count: member.messages, analyzed_messages: member.messages,
      is_bot: analysis.measures['cross.botHuman']?.personal?.rows[member.pid]?.reasonCode === 'bot_account'
    })),
    topWords: rawWords,
    topWordsNoRepeat: dedupWords,
    hourDistribution: distribution('time.hour', 24, (index) => String(index)),
    weekdayDistribution: distribution('time.weekday', 7, (index) => String(index)),
    monthDistribution: distribution('time.month', 12, (index) => String(index + 1).padStart(2, '0') + ' 月'),
    avatars
  }
  return report
}

/** Assemble the existing report screen model from the authoritative Analysis snapshot. */
export async function fetchAnalysisReport(id: string, top = 50): Promise<Report> {
  const report = await fetchReportView(id, top)
  if (!report) throw new ApiError('没有这份 Analysis 分析')
  return report
}

export function fetchAnalysisRoster(id: string): Promise<{
  analysisId: string
  addressing: Analysis['addressing']
  group: AnalysisPersonGroup
  roster: Member[]
}> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/roster')
}

export interface AnalysisMemberView {
  reportId: string
  addressing: Analysis['addressing']
  group: AnalysisPersonGroup
  senders: Sender[]
  avatars: Record<string, string>
}

/** Member table input; bot labels come from the bot-human personal output. */
export async function fetchAnalysisMembers(id: string): Promise<AnalysisMemberView> {
  const analysis = await fetchAnalysis(id)
  const botRows = analysis.measures['cross.botHuman']?.personal?.rows ?? {}
  const avatars: Record<string, string> = {}
  const senders = analysis.roster.map((member) => {
    const address = String(member.address || member.pid || '')
    const uin = analysis.addressing === 'uin' && /^[0-9]{5,12}$/.test(address) ? address : ''
    if (member.avatarUrl || member.avatarRef) avatars[String(member.pid)] = member.avatarUrl || member.avatarRef!
    return {
      key: String(member.pid),
      uin,
      name: String(member.name || uin || '未知'),
      aliases: Array.isArray(member.aliases) ? member.aliases.map(String) : [],
      message_count: Number(member.messages) || 0,
      analyzed_messages: Number(member.messages) || 0,
      is_bot: botRows[String(member.pid)]?.reasonCode === 'bot_account'
    }
  })
  return {
    reportId: id,
    addressing: analysis.addressing,
    group: {
      ...analysis.group,
      selectedRange: analysis.group.selectedRange ?? analysis.group.range,
      selectedDays: analysis.group.selectedDays ?? analysis.group.days,
      scopeMessages: analysis.group.scopeMessages ?? analysis.group.analyzedMessages,
      people: analysis.roster.length
    },
    senders,
    avatars
  }
}

export interface ReportWords {
  words: TopWord[]
  pairs: WordPair[]
}

/** 热词 + 拼词建议（拼词微调面板的数据源）。pairs 只在本进程分析过该报告时才有。 */
export async function fetchReportWords(id: string): Promise<ReportWords> {
  const result = await fetchAnalysisBlocks(id, { items: ['word.cloud', 'word.pairs'], output: '*', top: 5000 })
  const names = new Map((await fetchAnalysisRoster(id)).roster.map((member) => [member.pid, member.name]))
  const cloud = objectValue(result.blocks['word.cloud']?.main)
  const pairs = objectValue(result.blocks['word.pairs']?.main)
  return {
    words: asWordsForApi(cloud.words, names),
    pairs: arrayValue(pairs.pairs).map((row) => ({
      a: String(row.a ?? ''), b: String(row.b ?? ''), ab: String(row.ab ?? ''),
      freq: Number(row.value) || 0, pmi: Number(row.pmi) || 0, score: Number(row.score) || 0
    }))
  }
}

function asWordsForApi(value: unknown, names: Map<string, string>): TopWord[] {
  return arrayValue(value).map((row, index) => {
    const sender = String(row.topSenderPid ?? '')
    return {
      rank: Number(row.rank) || index + 1,
      word: String(row.word ?? row.key ?? row.label ?? ''),
      freq: Number(row.value) || 0,
      length: Array.from(String(row.word ?? row.key ?? '')).length,
      topSender: sender,
      topSenderName: names.get(sender) || '',
      sample: String(row.sample ?? '')
    }
  })
}

/** 把两个词合成一个写进本机词表（下次分析生效，不改旧报告）。 */
export async function mergeWords(
  id: string,
  payload: { word: string; groupId?: string; weight?: number }
): Promise<{ ok: boolean; id: number; word: string }> {
  const res = await fetch(API_BASE + '/analysis/' + encodeURIComponent(id) + '/words/merge', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ word: payload.word, group_id: payload.groupId ?? '', weight: payload.weight })
  })
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return { ok: Boolean(data.ok), id: Number(data.id) || 0, word: String(data.word ?? payload.word) }
}

/* --------------------------------------------------------------- 取舍（plan） */
// 分析项目录由当前声明提供。
export async function fetchBlocks(): Promise<BlockCatalog> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/blocks')
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    //: 静态托管把 /api/blocks 兜成 index.html 时 JSON.parse 在这里就炸
    throw new ApiError('分析项目录接口不可用')
  }
  return normalizeBlocks(data)
}

function normalizeBlocks(raw: unknown): BlockCatalog {
  const data = (raw ?? {}) as Record<string, unknown>
  const domainRows = Array.isArray(data.domains) ? data.domains : []
  const itemRows = Array.isArray(data.items) ? data.items : []
  const domains = domainRows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      key: String(x.key ?? ''),
      name: String(x.name ?? x.key ?? ''),
      trial: x.trial === true,
      count: Number(x.count) || 0
    }))
    .filter((x) => x.key)
  const items = itemRows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      key: String(x.key ?? ''),
      domain: String(x.domain ?? ''),
      domainName: String(x.domainName ?? x.domain ?? ''),
      name: String(x.name ?? x.key ?? ''),
      prim: String(x.prim ?? ''),
      desc: String(x.desc ?? ''),
      tier: String(x.tier ?? ''),
      order: Number(x.order) || 0,
      scope: String(x.scope ?? ''),
      trial: x.trial === true,
      outputs: x.outputs as BlockSpec['outputs']
    }))
    .filter((x) => x.key)
  return {
    domains,
    items
  }
}

/** 头像可以是平台提供的 QQ 远程图片地址，或分析结果中的本地资源标识。 */
export function avatarUrl(id: string, name: string): string {
  if (/^https:\/\/q1\.qlogo\.cn\/g\?b=qq&nk=[0-9]{5,12}&s=140$/.test(name)) return name
  return API_BASE + '/analysis/' + encodeURIComponent(id) + '/assets/' + encodeURIComponent(name)
}

/* ------------------------------------------------------------ 个人页展示 */
// 将唯一的个人视图映射为页面卡片；不接受其他文件或字段格式。
function personGroup(group: AnalysisPersonGroup): PersonList['group'] {
  return { name: group.name, id: group.id, total_messages: group.scopeMessages,
    input_messages: group.totalMessages, analyzed_messages: group.analyzedMessages,
    people: group.people, days: group.selectedDays,
    range: { start: group.selectedRange[0], end: group.selectedRange[1] } }
}

export async function fetchPersons(id: string): Promise<PersonList> {
  const view = await requestJSON<{analysisId: string; addressing: string; group: AnalysisPersonGroup; members: Member[]}>(
    '/analysis/' + encodeURIComponent(id) + '/members')
  return { report_id: view.analysisId, addressing: view.addressing, group: personGroup(view.group),
    count: view.members.length, persons: view.members.map(member => ({
      pid: member.pid, address: member.address, name: member.name, avatarUrl: member.avatarUrl, avatarRef: member.avatarRef,
      uin: view.addressing === 'uin' ? member.address : '', count: member.messages
    })) }
}

function personDetail(view: AnalysisPerson): PersonDetail {
  const member = view.person
  const cells: PersonCell[] = view.items.map(item => {
    const raw = view.cells[item.itemId][item.outputId]
    const cell = raw as Record<string, unknown>
    const rank = view.rankings[item.itemId]?.[item.outputId]
    const reasons: Record<string, string> = { not_computed: '未计算', skipped: '已跳过', failed: '分析失败', no_result: '没有这项结果' }
    return { id: item.itemId, v: typeof cell.v === 'number' ? cell.v : null,
      n: typeof cell.n === 'number' ? cell.n : null,
      d: String(cell.d || reasons[String(cell.state)] || ''), x: cell.x as Record<string, unknown> | undefined,
      ...(rank?.rank != null ? { rank: rank.rank, of: rank.of, avg: rank.avg } : {}) }
  })
  return { report_id: view.analysisId, addressing: view.addressing, group: personGroup(view.group),
    person: { address: member.address, key: member.pid, uin: view.addressing === 'uin' ? member.address : '',
      name: member.name, aliases: member.aliases, avatarUrl: member.avatarUrl, avatarRef: member.avatarRef, messages: member.messages,
      share: view.group.analyzedMessages ? member.messages / view.group.analyzedMessages : 0,
      volume_rank: { rank: member.volumeRank || 0, of: view.group.people, value: member.messages, display: member.messages + ' 条' } },
    items: view.items.map(item => ({ id: item.itemId, name: item.name, unit: item.unit, prim: item.prim,
      scope: 'person', domain: item.domain, domain_name: item.domainName, tier: item.tier, sort: item.sort,
      minN: item.minN, desc: item.desc, note: item.note })),
    cells, shape: view.shape.hour || view.shape.week ? { hour: view.shape.hour || [], week: view.shape.week || [] } : null,
    group_items: view.groupItems }
}

export async function fetchPerson(id: string, address: string): Promise<PersonDetail> {
  return personDetail(await requestJSON<AnalysisPerson>('/analysis/' + encodeURIComponent(id) + '/members/' + encodeURIComponent(address)))
}

export async function lookupPerson(id: string, uin: string): Promise<PersonDetail> {
  return personDetail(await requestJSON<AnalysisPerson>('/analysis/' + encodeURIComponent(id) + '/members/lookup', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ uin })
  }))
}
