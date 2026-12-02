// templates: HTTP resource functions and their response readers.
import type { LayoutInstance, LayoutResult, LayoutScene, MotionSpec, Plan, PlanOps, PrimCapability, ThemeCatalog, ThemeGroup, ThemeModule, ThemeOption, ThemeSlotModule } from '../types'
import type { Privacy } from '../types/analysis'
import { API_BASE, ApiError, asList, asMap, readError } from './http'

/* ------------------------------------------------------- 模板与报告预览 */
// 一个主题就是 templates/<id>/ 下的四件文件（manifest.json / index.html / style.css /
// app.js），由后端生成预览文档（app/deliver/html.py）：样式、共享层、数据、
// 解析好的版式全部内联，可以拷走后 file:// 直开。
//
// 「主题说了算」的落点是 app/compose/expand.py：它把 manifest 的默认版式与用户的 plan
// 合成一棵扁平的屏树，主题只认这棵树，不自己理解嵌套组。

/** 一个可用的主题（GET /api/templates 的 templates 数组里的一项）。 */
export interface TemplateInfo {
  id: string
  name: string
  version: string
  tagline?: string
  description?: string
  author: string
  authorUrl?: string
  updatedAt?: string
  coverage?: { total: number; covered: number; extra: number | null }
  /** 默认版式一共几屏（只看结构，不看数据） */
  scenes?: number
  personalScenes?: number
  contentExamples: string[]
  posterScopes: string[]
  /** 声明了几个内容模块 */
  modules?: number
  /** 声明了几个整页槽位模块 */
  slotModules?: number
  /** 声明了几个模块组 */
  groups?: number
  accent?: string
  accent2?: string
  previewUrl?: string
}

export interface TemplateListResult {
  templates: TemplateInfo[]
  /** 后端建议的默认主题 id；一个主题都没有时是空串。 */
  fallback: string
}

/** 读一串字符串：非数组给空、空串丢掉、去重。 */
function readStrings(raw: unknown): string[] {
  if (!Array.isArray(raw)) return []
  const out: string[] = []
  for (const item of raw) {
    const text = String(item ?? '').trim()
    if (text && !out.includes(text)) out.push(text)
  }
  return out
}

export function requireTemplateVersion(id: string, version: unknown): string {
  if (typeof version !== 'string' || !version.trim()) throw new ApiError(`模板 ${id} 缺少版本号`)
  return version
}

function readFacade(x: Record<string, unknown>): TemplateInfo {
  const id = String(x.id ?? '')
  const coverage = asMap(x.coverage)
  return {
    id,
    name: String(x.name ?? x.id ?? '未命名主题'),
    version: requireTemplateVersion(id, x.version),
    tagline: String(x.tagline ?? ''),
    description: String(x.description ?? ''),
    author: String(x.author ?? 'GroupRecap'),
    authorUrl: typeof x.authorUrl === 'string' ? x.authorUrl : undefined,
    updatedAt: String(x.updatedAt ?? ''),
    coverage: coverage.total > 0 ? { total: coverage.total, covered: coverage.covered, extra: coverage.extra ?? null } : undefined,
    scenes: Number(x.scenes) || 0,
    personalScenes: Number(x.personalScenes) || 0,
    contentExamples: readStrings(x.contentExamples),
    posterScopes: readStrings(x.posterScopes),
    modules: Number(x.modules) || 0,
    slotModules: Number(x.slotModules) || 0,
    groups: Number(x.groups) || 0,
    accent: String(x.accent ?? ''),
    accent2: String(x.accent2 ?? ''),
    previewUrl: x.hasPreview === true ? `${API_BASE}/templates/${encodeURIComponent(id)}/preview` : undefined
  }
}

/** 列出可用主题。读不出 manifest 的主题后端已经跳过了，这里不会再撞上白屏目录。 */
export async function fetchTemplates(): Promise<TemplateListResult> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/templates')
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const rows = Array.isArray(data.templates) ? data.templates : []
  const templates = rows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map(readFacade)
    .filter((t) => t.id)
  const fallback = String(data.default ?? '') || (templates[0]?.id ?? '')
  return { templates, fallback }
}

/** 主题的素材库（GET /api/templates/{id}）：编辑器左栏「能拖什么」的唯一来源。 */
export interface TemplateDetail extends TemplateInfo {
  catalog: ThemeCatalog
}

function readOptions(raw: unknown): Record<string, ThemeOption> {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {}
  const out: Record<string, ThemeOption> = {}
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (!value || typeof value !== 'object') continue
    const row = value as Record<string, unknown>
    const type = String(row.type ?? '')
    if (!['text', 'longtext', 'number', 'range', 'bool', 'select', 'color'].includes(type)) continue
    const option: ThemeOption = {
      type: type as ThemeOption['type'],
      label: String(row.label ?? key)
    }
    if (row.section === 'content') option.section = 'content'
    if ('default' in row) option.default = row.default
    if (row.hint) option.hint = String(row.hint)
    if (typeof row.min === 'number') option.min = row.min
    if (typeof row.max === 'number') option.max = row.max
    if (typeof row.step === 'number') option.step = row.step
    if (Array.isArray(row.choices)) {
      option.choices = row.choices
        .filter((c): c is Record<string, unknown> => !!c && typeof c === 'object')
        .map((c) => ({ value: String(c.value ?? ''), label: String(c.label ?? c.value ?? '') }))
        .filter((c) => c.value)
    }
    out[key] = option
  }
  return out
}

function readCatalog(raw: unknown): ThemeCatalog {
  const empty: ThemeCatalog = {
    modules: [], slotModules: [], groups: [], motions: [], defaultMotion: '', defaultPlan: [], page: { width: 390, height: 844 },
  }
  if (!raw || typeof raw !== 'object') return empty
  const row = raw as Record<string, unknown>
  const modules: ThemeModule[] = []
  if (Array.isArray(row.modules)) {
    for (const item of row.modules) {
      if (!item || typeof item !== 'object') continue
      const m = item as Record<string, unknown>
      const id = String(m.id ?? '').trim()
      const tier = String(m.tier ?? '')
      if (!id || !['full', 'half', 'third'].includes(tier)) continue
      modules.push({
        id,
        review: m.review === 'reference' ? 'reference' : 'primary',
        scope: m.scope === 'person' ? 'person' : 'group',
        tier: tier as ThemeModule['tier'],
        label: String(m.label ?? ''),
        renderer: String(m.renderer ?? ''),
        inputs: m.inputs && typeof m.inputs === 'object' ? Object.fromEntries(
          Object.entries(m.inputs as Record<string, unknown>).map(([key, value]) => [key, String(value)])
        ) : {},
        accepts: readStrings(m.accepts),
        dataControls: readStrings(m.dataControls).filter((key): key is NonNullable<ThemeModule['dataControls']>[number] =>
          ['unit', 'note', 'limit', 'drop', 'rename'].includes(key)),
        options: readOptions(m.options),
        data: (m.data && typeof m.data === 'object' ? m.data : undefined) as ThemeModule['data']
      })
    }
  }
  const slotModules: ThemeSlotModule[] = []
  if (Array.isArray(row.slotModules)) {
    for (const item of row.slotModules) {
      if (!item || typeof item !== 'object') continue
      const b = item as Record<string, unknown>
      const id = String(b.id ?? '').trim()
      const tier = String(b.tier ?? '')
      if (!id || !['half', 'third'].includes(tier)) continue
      slotModules.push({ id, tier: tier as ThemeSlotModule['tier'], label: String(b.label ?? ''), renderer: String(b.renderer ?? ''), slots: readStrings(b.slots) })
    }
  }
  const groups: ThemeGroup[] = []
  if (Array.isArray(row.groups)) {
    for (const item of row.groups) {
      if (!item || typeof item !== 'object') continue
      const g = item as Record<string, unknown>
      const id = String(g.id ?? '').trim()
      if (!id) continue
      groups.push({
        id,
        name: String(g.name ?? id),
        scope: g.scope === 'person' ? 'person' : 'group',
        motion: readMotion(g.motion),
        items: Array.isArray(g.items) ? g.items as Record<string, unknown>[] : []
      })
    }
  }
  return {
    personalPlan: Array.isArray(row.personalPlan) ? row.personalPlan as Record<string, unknown>[] : [],
    modules,
    slotModules,
    groups,
    motions: readStrings(row.motions),
    defaultMotion: String(row.defaultMotion ?? ''),
    defaultPlan: Array.isArray(row.defaultPlan) ? row.defaultPlan as Record<string, unknown>[] : [],
    page: row.page && typeof row.page === 'object'
      ? { width: Number((row.page as Record<string, unknown>).width) || 390, height: Number((row.page as Record<string, unknown>).height) || 844 }
      : { width: 390, height: 844 }
  }
}

/** 读一个主题的素材库。主题不存在 / manifest 坏了 → 404，这里抛 ApiError。 */
export async function fetchTemplateDetail(id: string): Promise<TemplateDetail> {
  const wanted = String(id || '').trim()
  if (!wanted) throw new ApiError('没有指定主题')
  let res: Response
  try {
    res = await fetch(API_BASE + '/templates/' + encodeURIComponent(wanted))
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  //: 后端返回体是 {"template": {...}}（app/api/system.py 的 template_detail）。
  const row = (
    data.template && typeof data.template === 'object' ? data.template : data
  ) as Record<string, unknown>
  return { ...readFacade(row), catalog: readCatalog(row.catalog) }
}

export interface ReportPreviewUsage {
  copy: boolean
  media: number
  mediaSelected: number
}

/** Render the share preview and read the usage counts for this version. */
export async function renderReportHtml(id: string, template: string, plan: Plan, privacy?: Privacy, signal?: AbortSignal) {
  let response: Response
  try {
    response = await fetch(`${API_BASE}/analysis/${encodeURIComponent(id)}/html`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, signal,
      body: JSON.stringify({ template, plan, privacy }),
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!response.ok) throw new ApiError(await readError(response), response.status)
  const copy = response.headers.get('X-Report-Copy')
  const media = response.headers.get('X-Report-Media')
  const mediaSelected = response.headers.get('X-Report-Media-Selected')
  const usage: ReportPreviewUsage | null = copy === null || media === null || mediaSelected === null
    ? null : { copy: copy === '1', media: Number(media), mediaSelected: Number(mediaSelected) }
  return { html: await response.text(), usage }
}

// The theme document includes the media selected by this plan.
// Ordinary layout edits can still reuse the live theme runtime in PageEditor.
const previewDocuments = new Map<string, Promise<string>>()
export function clearPreviewDocuments() { previewDocuments.clear() }
export async function previewHtml(
  id: string, plan: Plan | null | undefined, template = '', signal?: AbortSignal,
  context: { scope?: 'group' | 'person'; member?: string } = {}, resolved?: LayoutResult
): Promise<string> {
  const key = JSON.stringify([id, template, context.member || '', plan === undefined ? 'saved' : plan])
  let document = previewDocuments.get(key)
  if (!document) {
    document = fetch(API_BASE + '/analysis/' + encodeURIComponent(id) + '/html', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ editor: true, template, member: context.member, plan })
    }).then(async res => { if (!res.ok) throw new ApiError(await readError(res),res.status); return res.text() })
    previewDocuments.set(key, document)
    document.catch(()=>{if(previewDocuments.get(key)===document)previewDocuments.delete(key)})
    if(previewDocuments.size>4)previewDocuments.delete(previewDocuments.keys().next().value!)
  }
  const [html, layout, personal] = await Promise.all([document,
    resolved || fetchLayout(id,plan,template,signal,context),
    context.scope==='person' ? Promise.resolve(null) : fetchLayout(id,plan,template,signal,{scope:'person',member:context.member})])
  if(signal?.aborted)throw new DOMException('Preview cancelled','AbortError')
  const embed=(value:unknown)=>JSON.stringify(value).replace(/</g,'\\u003c').replace(/\u2028/g,'\\u2028').replace(/\u2029/g,'\\u2029')
  return html.replace(/<script>\s*window\.__REPORT_LAYOUT__ = [\s\S]*?<\/script>/,
    ()=>'<script>window.__REPORT_LAYOUT__ = '+embed(layout)+';window.__REPORT_DATA__.personalLayout='+embed(personal || layout)+';</script>')
}

/**
 * 取报告解出来的屏树（POST /api/analysis/{id}/scene）。
 *
 * 与 previewHtml 同一套 plan 语义：缺键 = 用盘上那份，null = 不套任何改动。
 * 与它的区别是**返回结构而不是 HTML** —— 左栏屏卡、齿轮面板、拖拽落点判定都靠它，
 * 前端因此不需要再解析一遍主题清单（解析只有 app/compose/expand.py 一份）。
 *
 * 每次拖拽都会调，所以后端刻意不内联头像（avatars=False）：那是两百多次读文件。
 */
export async function fetchLayout(
  id: string,
  plan: Plan | null | undefined,
  template = '',
  signal?: AbortSignal,
  context: { scope?: 'group' | 'person'; member?: string } = {}
): Promise<LayoutResult> {
  const body: Record<string, unknown> = { ...context }
  if (plan !== undefined) body.plan = plan
  if (template) body.template = template
  let res: Response
  try {
    res = await fetch(API_BASE + '/analysis/' + encodeURIComponent(id) + '/scene', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return readLayout(await res.json())
}

/** 把后端返回的屏树过一遍，认不出的字段给安全默认值 —— 后端换版时前端不该白屏。 */
function readLayout(raw: any): LayoutResult {
  const o = asMap(raw)
  return {
    ...o,
    scope: o.scope === 'person' ? 'person' : 'group',
    member: typeof o.member==='string' ? o.member : null,
    theme: String(o.theme ?? ''),
    mode: o.mode === 'custom' ? 'custom' : 'default',
    //: 后端给 deck / flat 两个读数；认不出来按 deck 走（成品那条路更保守：
    //: 主题接管滚动是它自己的事，编辑器那条接口会明确给 flat）。
    viewport: o.viewport === 'flat' ? 'flat' : 'deck',
    scenes: asList(o.scenes).map(readScene),
    issues: asList(o.issues).map((x: any) => {
      const it = asMap(x)
      return {
        where: String(it.where ?? ''),
        code: String(it.code ?? ''),
        message: String(it.message ?? '')
      }
    }),
    capabilities: readCapabilities(o.capabilities),
    plan: o.plan && typeof o.plan === 'object' ? (o.plan as Plan) : null
  }
}

function readScene(raw: any): LayoutScene {
  const s = asMap(raw)
  const bg = asMap(s.background)
  const boundary = String(s.groupBoundary ?? '')
  const spec = readMotion(s.motion)
  return {
    ...s,
    id: String(s.id ?? ''),
    no: String(s.no ?? ''),
    index: Number(s.index) || 0,
    tier: s.tier === 'full' || s.tier === 'third' ? s.tier : 'half',
    motion: {
      name: spec.name,
      css: String(asMap(s.motion).css ?? ''),
      params: spec.params ?? {}
    },
    group: String(s.group ?? ''),
    sectionIndex: Number(s.sectionIndex) || 0,
    groupBoundary: boundary === 'start' || boundary === 'inside' || boundary === 'end' ? boundary : 'cut',
    background: s.background && typeof s.background === 'object'
      ? {
          module: String(bg.module ?? ''),
          tier: bg.tier === 'third' ? 'third' : 'half',
          options: asMap(bg.options)
        }
      : null,
    modules: asList(s.modules).map(readInstance)
  }
}

/** 动效规格：字符串简写等价于 `{ name }`，认不出就退成空名（后端会按 fallback 处理）。 */
function readMotion(raw: unknown): MotionSpec {
  if (typeof raw === 'string') return { name: raw.trim(), sequence: [], params: {} }
  const m = asMap(raw)
  return {
    name: String(m.name ?? ''),
    sequence: readStrings(m.sequence),
    params: asMap(m.params)
  }
}

function readInstance(raw: any): LayoutInstance {
  const m = asMap(raw)
  const ol = asMap(m.outline)
  return {
    ...m,
    module: String(m.module ?? ''),
    tier: m.tier === 'full' || m.tier === 'third' ? m.tier : 'half',
    source: String(m.source ?? ''),
    prim: String(m.prim ?? ''),
    ops: asMap(m.ops) as PlanOps,
    options: asMap(m.options),
    optionDefaults: asMap(m.optionDefaults),
    dataDefaults: asMap(m.dataDefaults) as PlanOps,
    sourceChoices: readStrings(m.sourceChoices),
    outline: {
      slot: String(ol.slot ?? ''),
      count: Number(ol.count) || 0,
      rows: asList(ol.rows).map((r: any) => {
        const row = asMap(r)
        return { key: String(row.key ?? ''), label: String(row.label ?? '') }
      })
    }
  }
}

function readCapabilities(raw: unknown): Record<string, PrimCapability> {
  const out: Record<string, PrimCapability> = {}
  const all = asMap(raw)
  for (const key of Object.keys(all)) {
    const c = asMap(all[key])
    const lim = asMap(c.limit)
    out[key] = {
      ops: readStrings(c.ops),
      slot: typeof c.slot === 'string' ? c.slot : null,
      rename: readStrings(c.rename),
      limit: c.limit && typeof c.limit === 'object'
        ? { min: Number(lim.min) || 0, max: Number(lim.max) || 0 }
        : null
    }
  }
  return out
}
