// templates: HTTP resource functions and their response readers.
import type { LayoutInstance, LayoutResult, LayoutScene, MotionSpec, Plan, PlanOps, PrimCapability, ThemeCatalog, ThemeGroup, ThemeModule, ThemeOption, ThemeSlotModule } from '../types'
import { API_BASE, ApiError, asList, asMap, readError, requestJSON, requestText } from './http'
import type { PlanExportResult } from './plans'
import type { Privacy } from '../types/analysis'
import type { Plan as NativePlan, Layout } from '../types/plan'

export function fetchAnalysisScene(id: string, options: { template?: string; plan?: NativePlan; privacy?: Privacy } = {}): Promise<Layout> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/scene', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options)
  })
}

export function previewAnalysisHTML(id: string, options: { template?: string; plan?: NativePlan; privacy?: Privacy } = {}): Promise<string> {
  return requestText('/analysis/' + encodeURIComponent(id) + '/html', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options)
  })
}

/* ------------------------------------------------------- 主题（单文件 HTML 报告） */
// 一个主题就是 templates/<id>/ 下的四件文件（manifest.json / index.html / style.css /
// app.js），由后端拼成单文件 HTML（app/render/templates.py）：样式、共享层、数据、
// 解析好的版式全部内联，可以拷走后 file:// 直开。
//
// 「主题说了算」的落点是 app/render/layout.py：它把 manifest 的默认版式与用户的 plan
// 合成一棵扁平的屏树，主题只认这棵树，不自己理解嵌套组。

/** 一个可用的主题（GET /api/templates 的 templates 数组里的一项）。 */
export interface TemplateInfo {
  id: string
  name: string
  tagline?: string
  version?: string
  /** 模板包格式版本，只可能是 1 */
  standard?: string
  /** 默认版式一共几屏（只看结构，不看数据） */
  scenes?: number
  /** 声明了几个内容模块 */
  modules?: number
  /** 声明了几个整页槽位模块 */
  slotModules?: number
  /** 声明了几个模块组 */
  groups?: number
  accent?: string
  accent2?: string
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

function readFacade(x: Record<string, unknown>): TemplateInfo {
  return {
    id: String(x.id ?? ''),
    name: String(x.name ?? x.id ?? '未命名主题'),
    tagline: String(x.tagline ?? ''),
    version: String(x.version ?? ''),
    standard: String(x.standard ?? ''),
    scenes: Number(x.scenes) || 0,
    modules: Number(x.modules) || 0,
    slotModules: Number(x.slotModules) || 0,
    groups: Number(x.groups) || 0,
    accent: String(x.accent ?? ''),
    accent2: String(x.accent2 ?? '')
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
        kind: m.kind === 'template' ? 'template' : 'compatible',
        tier: tier as ThemeModule['tier'],
        label: String(m.label ?? ''),
        renderer: String(m.renderer ?? ''),
        inputs: m.inputs && typeof m.inputs === 'object' ? Object.fromEntries(
          Object.entries(m.inputs as Record<string, unknown>).map(([key, value]) => [key, String(value)])
        ) : {},
        accepts: readStrings(m.accepts),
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
        motion: readMotion(g.motion),
        items: Array.isArray(g.items) ? g.items as Record<string, unknown>[] : []
      })
    }
  }
  return {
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
  //: 后端返回体是 {"template": {...}}（app/api/reports.py 的 template_detail）。
  const row = (
    data.template && typeof data.template === 'object' ? data.template : data
  ) as Record<string, unknown>
  return { ...readFacade(row), catalog: readCatalog(row.catalog) }
}

/** 单文件 HTML 的导出结果：在 PlanExportResult 之上多给主题名与落盘路径。 */
export interface TemplateExportResult extends PlanExportResult {
  template: string
  /** 写进 data/exports/ 的文件名（已做非法字符清洗）。 */
  name: string
  htmlPath: string
  htmlDir: string
  htmlBytes: number
}

/**
 * 按当前取舍渲染出一份**单文件 HTML**，由后端写到 data/exports/。
 *
 * 这条路由同时会重写 reports/<id>.json（与 exportPlan 同源同逻辑），所以调用它的
 * 效果是「导出成品 + 顺带把正式报告定稿」。模板名留空则用后端默认模板。
 */
export async function exportTemplateHtml(
  id: string,
  template = '',
  name = ''
): Promise<TemplateExportResult> {
  const query: string[] = []
  if (template) query.push('template=' + encodeURIComponent(template))
  if (name) query.push('name=' + encodeURIComponent(name))
  const url = API_BASE + '/export/' + encodeURIComponent(id) + '/html' + (query.length ? '?' + query.join('&') : '')
  let res: Response
  try {
    res = await fetch(url, { method: 'POST' })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return {
    reportId: String(data.report_id ?? id),
    path: String(data.path ?? ''),
    bytes: Number(data.bytes) || 0,
    topN: Number(data.topN) || 0,
    items: Number(data.items) || 0,
    template: String(data.template ?? template),
    name: String(data.name ?? ''),
    htmlPath: String(data.htmlPath ?? ''),
    htmlDir: String(data.htmlDir ?? ''),
    htmlBytes: Number(data.htmlBytes) || 0
  }
}

/**
 * 按**当前界面上的**取舍渲染一份 HTML，只为预览（POST /preview/{id}/html）。
 *
 * 与 exportTemplateHtml 的区别（这三条是预览存在的理由）：
 * - 不落盘：不写 data/exports/，也不改写 reports/<id>.json。看一眼不等于定稿。
 * - plan 从请求体走：用户改完还没保存时，预览必须反映屏幕上那一份，
 *   哪怕取舍还没保存到后端。plan 传 null 表示「不做任何取舍」。
 * - 返回 HTML 本体，不是文件路径 —— 直接塞 iframe 的 srcdoc。
 *
 * 渲染实测 ~10ms，但仍然建议调用方防抖：每敲一下就打一次后端没有意义。
 */
export async function previewHtml(
  id: string,
  plan: Plan | NativePlan | null | undefined,
  template = '',
  signal?: AbortSignal
): Promise<string> {
  const body: Record<string, unknown> = {}
  //: 只有调用方**明确**传了 plan 才带上这个键 —— 缺键 = 「读盘上那份」，
  //: null = 「不要取舍」。两者在后端是不同分支（app/api/reports.py 的预览路由）。
  if (plan !== undefined) body.plan = plan
  if (template) body.template = template
  let res: Response
  try {
    res = await fetch(API_BASE + '/preview/' + encodeURIComponent(id) + '/html', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal
    })
  } catch (err) {
    //: AbortError 要原样抛出去，让调用方能区分「用户又改了一次」与「真的连不上」
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return res.text()
}

/**
 * 取报告解出来的屏树（POST /api/layout/{id}）。
 *
 * 与 previewHtml 同一套 plan 语义：缺键 = 用盘上那份，null = 不套任何改动。
 * 与它的区别是**返回结构而不是 HTML** —— 左栏屏卡、齿轮面板、拖拽落点判定都靠它，
 * 前端因此不需要再解析一遍主题清单（解析只有 app/render/layout.py 一份）。
 *
 * 每次拖拽都会调，所以后端刻意不内联头像（avatars=False）：那是两百多次读文件。
 */
export async function fetchLayout(
  id: string,
  plan: Plan | NativePlan | null | undefined,
  template = '',
  signal?: AbortSignal
): Promise<LayoutResult> {
  const body: Record<string, unknown> = {}
  if (plan !== undefined) body.plan = plan
  if (template) body.template = template
  let res: Response
  try {
    res = await fetch(API_BASE + '/layout/' + encodeURIComponent(id), {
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
    report_id: String(o.report_id ?? ''),
    theme: String(o.theme ?? ''),
    mode: o.mode === 'custom' ? 'custom' : 'default',
    standard: Number(o.standard) || 1,
    motion: readMotion(o.motion),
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
    module: String(m.module ?? ''),
    tier: m.tier === 'full' || m.tier === 'third' ? m.tier : 'half',
    source: String(m.source ?? ''),
    prim: String(m.prim ?? ''),
    ops: asMap(m.ops) as PlanOps,
    options: asMap(m.options),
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
