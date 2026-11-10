// analysis: HTTP resource functions and their response readers.
import type { BlockCatalog, BlockItem, BlockSpec, PersonCell, PersonDetail, PersonGroup, PersonList, PersonRow, PersonShape, PersonSpec, Report, Sender, TopWord, WordPair } from '../types'
import { API_BASE, ApiError, asRecord, readError, requestJSON } from './http'
import { fetchReport, looksLikeReport, streamProgress } from './reports'
import type { ProgressEvent } from './reports'
import { fetchAddressing } from './settings'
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
  return streamProgress(id, onEvent, onError, 'analysis')
}

export function fetchAnalyses(limit = 50): Promise<{ analyses: AnalysisSummary[] }> {
  return requestJSON('/analysis?limit=' + encodeURIComponent(String(limit)))
}

export function deleteAnalysis(id: string): Promise<{ analysisId: string; removed: boolean; inputRetained: boolean }> {
  return requestJSON('/analysis/' + encodeURIComponent(id), { method: 'DELETE' })
}

function readAnalysis(value: Analysis, expectedId?: string): Analysis {
  if (!value || value.version !== 2 || !value.analysisId || expectedId && value.analysisId !== expectedId || !Array.isArray(value.roster) || !value.measures || !value.results) {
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

/** Assemble the existing report screen model from native v2 facts and read views. */
export async function fetchNativeReport(id: string): Promise<Report | null> {
  let analysis: Analysis
  try {
    analysis = await fetchAnalysis(id)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
  const [view, catalog, memberView] = await Promise.all([
    fetchAnalysisBlocks(id, { output: '*', top: 5000 }),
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
  const blocks = { version: 3, order: Object.keys(items), items }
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
    if (member.avatarRef) avatars[member.pid] = member.avatarRef + '.webp'
  }
  const rawWords = asWords(wordPayload.words)
  const dedupWords = asWords(objectValue(view.blocks['word.cloud']?.dedup).words)
  const report: Report = {
    analysis_id: id,
    meta: {
      group_name: name,
      native_analysis: true,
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
        dropped,
        bots: []
      },
      identity: { senders: memberView.roster.length },
      warnings: Object.entries(analysis.results)
        .filter(([, state]) => state.status !== 'ok')
        .map(([itemId, state]) => (declared.get(itemId)?.name || itemId)
          + (state.status === 'failed' ? '：分析失败' : '：已跳过'))
    },
    blocks,
    topWords: rawWords,
    topWordsNoRepeat: dedupWords,
    hourDistribution: distribution('time.hour', 24, (index) => String(index)),
    weekdayDistribution: distribution('time.weekday', 7, (index) => String(index)),
    monthDistribution: distribution('time.month', 12, (index) => String(index + 1).padStart(2, '0') + ' 月'),
    avatars
  }
  return report
}

/** Prefer the native Analysis v2 view while preserving historical report reads. */
export async function fetchAnalysisReport(id: string): Promise<Report> {
  return await fetchNativeReport(id) ?? await fetchReport(id)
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

/** Native member table input; bot labels come from the bot-human personal output. */
export async function fetchAnalysisMembers(id: string): Promise<AnalysisMemberView> {
  const analysis = await fetchAnalysis(id)
  const botRows = analysis.measures['cross.botHuman']?.personal?.rows ?? {}
  const avatars: Record<string, string> = {}
  const senders = analysis.roster.map((member) => {
    const address = String(member.address || member.pid || '')
    const uin = analysis.addressing === 'uin' && /^[0-9]{5,12}$/.test(address) ? address : ''
    if (member.avatarRef) avatars[String(member.pid)] = member.avatarRef + '.webp'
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

export function fetchAnalysisPerson(id: string, pid: string): Promise<AnalysisPerson> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/person/' + encodeURIComponent(pid))
}

export interface ReportWords {
  words: TopWord[]
  pairs: WordPair[]
}

/** 热词 + 拼词建议（拼词微调面板的数据源）。pairs 只在本进程分析过该报告时才有。 */
export async function fetchReportWords(id: string): Promise<ReportWords> {
  try {
    const native = await fetchAnalysisBlocks(id, { items: ['word.cloud', 'word.pairs'], output: '*', top: 5000 })
    const names = new Map((await fetchAnalysisRoster(id)).roster.map((member) => [member.pid, member.name]))
    const cloud = objectValue(native.blocks['word.cloud']?.main)
    const pairs = objectValue(native.blocks['word.pairs']?.main)
    return {
      words: asWordsForApi(cloud.words, names),
      pairs: arrayValue(pairs.pairs).map((row) => ({
        a: String(row.a ?? ''), b: String(row.b ?? ''), ab: String(row.ab ?? ''),
        freq: Number(row.value) || 0, pmi: Number(row.pmi) || 0, score: Number(row.score) || 0
      }))
    }
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) throw error
  }
  const res = await fetch(API_BASE + '/report/' + encodeURIComponent(id) + '/words')
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const words = Array.isArray(data.words) ? (data.words as TopWord[]) : []
  const pairs = Array.isArray(data.pairs) ? (data.pairs as WordPair[]) : []
  return { words, pairs }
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
  const res = await fetch(API_BASE + '/report/' + encodeURIComponent(id) + '/words/merge', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ word: payload.word, group_id: payload.groupId ?? '', weight: payload.weight })
  })
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return { ok: Boolean(data.ok), id: Number(data.id) || 0, word: String(data.word ?? payload.word) }
}

/* --------------------------------------------------------------- 取舍（plan） */
// 三段流水线：POST /report 分析 → GET /candidates/{id} 浏览候选（top_n=200、头像外置）
// → POST /plan/{id} 存取舍 → POST /export/{id} 落盘成正式报告。
// plan 只存覆写字段，原始值永远在候选包里；值级只有 name 与 display。

/** 取候选包：与正式报告同形，差别只有 top_n=200 和 avatars 是文件名（走 avatarUrl）。 */
export async function fetchCandidates(id: string): Promise<Report> {
  const res = await fetch(API_BASE + '/candidates/' + encodeURIComponent(id))
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    //: 静态托管会把 404 兜成 index.html，JSON.parse 在这里就炸了 —— 报同一句话。
    throw new ApiError('候选包不存在（可能已经删除，或者分析还没跑完）')
  }
  if (looksLikeReport(data)) return data as Report
  throw new ApiError('候选包不存在（可能已经删除，或者分析还没跑完）')
}

/**
 * 分析项目录（207 项 / 23 域）。取舍页的项级开关全靠这一份渲染，
 * 前端不硬编码任何分析项 —— 加一项只改 Python 清单（app/core/insights/meta.py）。
 *
 * 坏数据一律按空处理而不是抛：这项能力缺了，取舍页只把「分析项」区藏起来，
 * 榜级取舍照常工作。
 */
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
      attach: Boolean(x.attach),
      layer: String(x.layer ?? ''),
      cost: String(x.cost ?? ''),
      designUnit: String(x.designUnit ?? ''),
      trial: x.trial === true,
      ...(x.outputs && typeof x.outputs === 'object' && !Array.isArray(x.outputs)
        ? { outputs: x.outputs as BlockSpec['outputs'] }
        : {})
    }))
    .filter((x) => x.key)
  //: 设计单元目录：老后端没有这一段时给空数组（取舍页据此判断「能不能判兼容」）。
  const unitRows = Array.isArray(data.units) ? data.units : []
  const units = unitRows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      id: String(x.id ?? ''),
      prim: String(x.prim ?? ''),
      name: String(x.name ?? x.id ?? ''),
      form: String(x.form ?? ''),
      why: String(x.why ?? '')
    }))
    .filter((x) => x.id)
  return {
    version: Number(data.version) || 1,
    domains,
    units,
    items
  }
}

/** 候选包里的头像地址。name 是候选包 avatars 里的文件名（形如 a0001.webp）。 */
export function avatarUrl(id: string, name: string): string {
  return API_BASE + '/avatar/' + encodeURIComponent(id) + '/' + encodeURIComponent(name)
}

/* ------------------------------------------------------------ 个人页读取 */
// Native reports read Analysis v2 roster/person views directly. This adapter keeps
// the established page model while legacy reports and configured key/hmac
// addressing continue through the compatibility projection.

function numOrNull(value: unknown): number | null {
  if (value === null || value === undefined) return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

function numArray(value: unknown, length: number): number[] {
  const list = Array.isArray(value) ? value : []
  const out: number[] = []
  for (let i = 0; i < length; i += 1) {
    const n = Number(list[i])
    out.push(Number.isFinite(n) && n > 0 ? n : 0)
  }
  return out
}

function readPersonSpecs(value: unknown): PersonSpec[] {
  const rows = Array.isArray(value) ? value : []
  return rows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      id: String(x.id ?? ''),
      name: String(x.name ?? ''),
      unit: String(x.unit ?? ''),
      prim: String(x.prim ?? ''),
      scope: String(x.scope ?? ''),
      domain: String(x.domain ?? ''),
      domain_name: String(x.domain_name ?? x.domain ?? ''),
      tier: String(x.tier ?? ''),
      sort: String(x.sort ?? 'desc'),
      minN: Number(x.minN) || 0,
      desc: String(x.desc ?? ''),
      design_unit: String(x.design_unit ?? ''),
      note: String(x.note ?? '')
    }))
    .filter((x) => x.id)
}

function readPersonCells(value: unknown): PersonCell[] {
  const rows = Array.isArray(value) ? value : []
  return rows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => {
      const cell: PersonCell = { id: String(x.id ?? ''), v: numOrNull(x.v) }
      if (x.rank !== null && x.rank !== undefined) cell.rank = Number(x.rank) || 0
      if (x.of !== null && x.of !== undefined) cell.of = Number(x.of) || 0
      if (x.avg !== null && x.avg !== undefined) cell.avg = Number(x.avg)
      if (x.n !== null && x.n !== undefined) cell.n = numOrNull(x.n)
      if (x.d !== null && x.d !== undefined) cell.d = String(x.d)
      if (x.x && typeof x.x === 'object') cell.x = x.x as Record<string, unknown>
      return cell
    })
    .filter((x) => x.id)
}

function readPersonShape(value: unknown): PersonShape | null {
  const raw = (value && typeof value === 'object' ? value : null) as Record<string, unknown> | null
  if (!raw) return null
  const hour = numArray(raw.hour, 24)
  const week = numArray(raw.week, 7)
  if (!hour.some(Boolean) && !week.some(Boolean)) return null
  return { hour, week }
}

function readPersonRow(value: unknown): PersonRow {
  const raw = (value && typeof value === 'object' ? value : {}) as Record<string, unknown>
  const volume = (raw.volume_rank && typeof raw.volume_rank === 'object' ? raw.volume_rank : null) as
    | Record<string, unknown>
    | null
  return {
    address: String(raw.address ?? ''),
    key: String(raw.key ?? ''),
    uin: String(raw.uin ?? ''),
    name: String(raw.name ?? raw.uin ?? '未知'),
    aliases: Array.isArray(raw.aliases) ? raw.aliases.map(String) : [],
    messages: Number(raw.messages) || 0,
    share: Number(raw.share) || 0,
    volume_rank: volume
      ? {
          rank: Number(volume.rank) || 0,
          of: Number(volume.of) || 0,
          value: Number(volume.value) || 0,
          display: String(volume.display ?? '')
        }
      : null
  }
}

function nativeAddressing(value: string): string {
  return value === 'alias' ? 'key' : 'uin'
}

function readNativeGroup(value: AnalysisPersonGroup | undefined, people: number): PersonGroup {
  const group = value ?? {
    name: '', id: '', range: [], selectedRange: [], days: 0, selectedDays: 0,
    totalMessages: 0, scopeMessages: 0, analyzedMessages: 0, people
  }
  const selected = group.selectedRange.length ? group.selectedRange : group.range
  return {
    name: group.name,
    id: group.id,
    title: (group.name || '本群') + ' · 年度报告',
    range: {
      start: selected[0] ?? '',
      end: selected[selected.length - 1] ?? '',
      days: group.selectedDays || group.days
    },
    total_messages: group.scopeMessages,
    input_messages: group.totalMessages,
    analyzed_messages: group.analyzedMessages,
    people,
    days: group.selectedDays || group.days
  }
}

function readNativePerson(member: Member, total: number): PersonRow {
  const address = String(member.address || member.pid || '')
  const uin = /^[0-9]{5,12}$/.test(address) ? address : ''
  return {
    address,
    key: String(member.pid || address),
    uin,
    name: String(member.name || uin || '未知'),
    aliases: Array.isArray(member.aliases) ? member.aliases.map(String) : [],
    messages: Number(member.messages) || 0,
    share: total ? Number(((Number(member.messages) || 0) / total).toFixed(4)) : 0,
    volume_rank: member.volumeRank
      ? {
          rank: Number(member.volumeRank) || 0,
          of: 0,
          value: Number(member.messages) || 0,
          display: Number(member.messages || 0).toLocaleString('zh-CN') + ' 条'
        }
      : null
  }
}

async function nativeRoster(id: string): Promise<Awaited<ReturnType<typeof fetchAnalysisRoster>> | null> {
  try {
    const [roster, addressing] = await Promise.all([fetchAnalysisRoster(id), fetchAddressing()])
    // The existing key/hmac modes are still projected by the compatibility
    // reader. Native mode must not silently replace a user's chosen addressing.
    return addressing.addressing === 'uin' ? roster : null
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

async function nativePersonList(id: string): Promise<PersonList | null> {
  const raw = await nativeRoster(id)
  if (!raw) return null
  const roster = Array.isArray(raw.roster) ? raw.roster : []
  return {
    report_id: id,
    addressing: nativeAddressing(raw.addressing),
    count: roster.length,
    group: readNativeGroup(raw.group, roster.length),
    persons: roster.map((member, index) => {
      const address = String(member.address || member.pid || '')
      const uin = /^[0-9]{5,12}$/.test(address) ? address : ''
      return {
        pid: index,
        address,
        name: String(member.name || uin || '未知'),
        uin,
        count: Number(member.messages) || 0
      }
    }).filter((row) => row.address)
  }
}

function nativeCell(
  itemId: string,
  value: Record<string, unknown>,
  ranking: { rank?: number | null; of?: number; avg?: number } | undefined,
  spec: PersonSpec
): PersonCell {
  const cell: PersonCell = { id: itemId, v: numOrNull(value.v) }
  if (ranking && ranking.rank !== null && ranking.rank !== undefined) {
    cell.rank = Number(ranking.rank) || 0
    cell.of = Number(ranking.of) || 0
    cell.avg = Number(ranking.avg)
  }
  if (value.n !== undefined) cell.n = numOrNull(value.n)
  if (value.d !== undefined) cell.d = String(value.d)
  if (value.x && typeof value.x === 'object' && !Array.isArray(value.x)) {
    cell.x = value.x as Record<string, unknown>
  }
  if (!cell.d) {
    const state = String(value.state || '')
    if (state === 'insufficient') cell.d = '需要 ' + spec.minN + ' 个样本，目前 ' + (cell.n ?? 0) + ' 个'
    else if (state === 'not_applicable') cell.d = '不适用'
    else if (state === 'not_computed') cell.d = '这一项还没有计算'
    else if (state === 'skipped') cell.d = '这一项已跳过'
    else if (state === 'failed') cell.d = '这一项分析失败'
  }
  return cell
}

async function nativePersonDetail(id: string, address: string): Promise<PersonDetail | null> {
  let raw: AnalysisPerson
  try {
    const [hit, addressing] = await Promise.all([fetchAnalysisPerson(id, address), fetchAddressing()])
    if (addressing.addressing !== 'uin') return null
    raw = hit
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
  const specs: PersonSpec[] = raw.items.map((item) => ({
    id: item.itemId,
    name: item.name,
    unit: item.unit,
    prim: item.prim,
    scope: 'person',
    domain: item.domain,
    domain_name: item.domainName,
    tier: item.tier,
    sort: item.sort,
    minN: item.minN,
    desc: item.desc,
    design_unit: item.designUnit,
    note: item.note
  }))
  const cells = raw.items.map((item, index) => nativeCell(
    item.itemId,
    (raw.cells[item.itemId]?.[item.outputId] ?? { state: 'not_computed' }) as Record<string, unknown>,
    raw.rankings[item.itemId]?.[item.outputId],
    specs[index]
  ))
  const person = readNativePerson(raw.person, raw.group.analyzedMessages)
  if (person.volume_rank) person.volume_rank.of = raw.group.people
  return {
    report_id: id,
    addressing: nativeAddressing(raw.addressing),
    group: readNativeGroup(raw.group, raw.group.people),
    person,
    items: specs,
    cells,
    group_items: raw.groupItems as Record<string, Record<string, unknown>>,
    shape: readPersonShape(raw.shape),
    address: person.address
  }
}

/**
 * 这份报告有哪些人。
 *
 * 只回「pid + 地址 + 名字 + 条数」：2000 人的完整切片太大，而名单只需要可点的入口。
 */
export async function fetchPersons(id: string): Promise<PersonList> {
  const native = await nativePersonList(id)
  if (native) return native
  let res: Response
  try {
    res = await fetch(API_BASE + '/persons/' + encodeURIComponent(id))
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    //: 静态托管会把 404 兜成 index.html，JSON.parse 在这里就炸 —— 报同一句话。
    throw new ApiError('个人页切片读不出来（可能已删除，或者分析还没跑完）')
  }
  const raw = (data ?? {}) as Record<string, unknown>
  const rows = Array.isArray(raw.persons) ? raw.persons : []
  return {
    report_id: String(raw.report_id ?? id),
    addressing: String(raw.addressing ?? ''),
    count: Number(raw.count) || 0,
    group: asRecord(raw.group) as PersonList['group'],
    persons: rows
      .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
      .map((x) => ({
        pid: Number(x.pid) || 0,
        address: String(x.address ?? ''),
        name: String(x.name ?? x.uin ?? '未知'),
        uin: String(x.uin ?? ''),
        count: Number(x.count) || 0
      }))
      .filter((x) => x.address)
  }
}

function readPersonDetail(data: unknown, id: string): PersonDetail {
  const raw = (data ?? {}) as Record<string, unknown>
  const groupItems = (raw.group_items && typeof raw.group_items === 'object' ? raw.group_items : {}) as
    Record<string, Record<string, unknown>>
  const detail: PersonDetail = {
    report_id: String(raw.report_id ?? id),
    addressing: String(raw.addressing ?? ''),
    group: asRecord(raw.group) as PersonDetail['group'],
    person: readPersonRow(raw.person),
    items: readPersonSpecs(raw.items),
    cells: readPersonCells(raw.cells),
    group_items: groupItems,
    shape: readPersonShape(raw.shape)
  }
  const address = String(raw.address ?? '')
  if (address) detail.address = address
  return detail
}

/**
 * 一个人的完整台账。
 *
 * @@address@@ 三档都认（明文 QQ 号 / 假名 / 摘要）：后端 find_person 会挨个比，
 * 所以用户直接把 QQ 号填进地址栏也能查到 —— 不必先知道这份报告用哪种寻址。
 */
export async function fetchPerson(id: string, address: string): Promise<PersonDetail> {
  const native = await nativePersonDetail(id, address)
  if (native) return native
  let res: Response
  try {
    res = await fetch(
      API_BASE + '/persons/' + encodeURIComponent(id) + '/' + encodeURIComponent(address)
    )
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    throw new ApiError('这张个人卡读不出来')
  }
  return readPersonDetail(data, id)
}

/**
 * 用 QQ 号查个人卡。
 *
 * 为什么不直接拼 /persons/<id>/<号码>：hmac 档下地址是服务端算的摘要，密钥
 * 不在浏览器里。所以前端只提交「用户敲的号码」，换算交给后端 —— 这样同一套
 * 界面在三种寻址档下都能用。
 */
export async function lookupPerson(id: string, uin: string): Promise<PersonDetail> {
  const native = await nativeRoster(id)
  if (native) {
    const token = uin.trim()
    const hit = native.roster.find((member) =>
      member.address === token || member.pid === token || member.aliases.includes(token)
    )
    if (!hit) throw new ApiError('这份报告的范围内没有这个人', 404)
    const detail = await nativePersonDetail(id, hit.pid)
    if (!detail) throw new ApiError('这份报告的范围内没有这个人', 404)
    return detail
  }
  let res: Response
  try {
    res = await fetch(API_BASE + '/persons/' + encodeURIComponent(id) + '/lookup', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ uin })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    throw new ApiError('这张个人卡读不出来')
  }
  return readPersonDetail(data, id)
}
