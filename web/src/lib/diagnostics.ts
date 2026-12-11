import { shallowRef } from 'vue'

export interface Diagnostic {
  id: string
  code: string
  component: string
  stage: string
  message: string
  nextAction: string
  recoveryState: string
  appVersion?: string
  createdAt?: number
  operationId?: string
  previousDiagnosticId?: string
  providerId?: string
  evidence?: Record<string, string | number>
}

const identifier = /^[a-f0-9]{32}$/
const token = /^[a-z][a-zA-Z0-9_.-]{0,79}$/
const version = /^[0-9]{1,5}(\.[0-9]{1,5}){1,4}[a-zA-Z0-9.+-]{0,20}$/
const evidenceKeys = [
  'httpStatus', 'pageSize', 'entryIndex', 'sequenceDelta', 'timeDeltaSeconds', 'timeDigits',
  'invalidCount', 'validCount', 'msgType', 'subMsgType', 'sendStatus', 'chatType',
  'maxWorkers', 'maxMemoryGiB', 'initialMaxWorkers', 'peakProcessCommitBytes', 'totalProcesses', 'memoryLimitHit',
  'fallbackAttempted',
  'peakJobCommitBytes', 'jobMemoryLimitBytes', 'exitCode', 'failedCount', 'completedCount',
  'requestedCount', 'sqliteCode', 'osError', 'sourceLine', 'field', 'valueType', 'valueShape',
  'direction', 'queryMode', 'method',
  'providerHttpStatus', 'requestKind', 'exceptionType', 'errorKind', 'vueInfo',
]
const evidenceLabels = new Set([
  'peerUid', 'chatType', 'msgId', 'msgSeq', 'msgTime', 'record',
  'missing', 'str', 'int', 'float', 'dict', 'list', 'NoneType', 'bool', 'other',
  'wrong_type', 'empty', 'zero', 'negative', 'non_numeric', 'too_long', 'overflow', 'mismatch',
  'before', 'after',
  'initial', 'paged', 'after_boundary', 'edge_asc', 'edge_desc', 'history_by_id', 'gap_same_sec', 'gap_window',
  'GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'image', 'copy', 'models', 'connection',
  'Error', 'TypeError', 'ReferenceError', 'RangeError', 'SyntaxError', 'URIError', 'EvalError',
  'AggregateError', 'DOMException', 'cannot_read_property', 'not_callable', 'undefined_variable',
  'failed_fetch', 'other', 'render', 'component_update', 'lifecycle', 'watcher', 'event_handler',
  'scheduler', 'setup', 'unknown', 'job', 'process', 'none', 'serial',
])
const safeEvidenceText: Record<string, RegExp> = {
  componentName: /^[A-Za-z][A-Za-z0-9_.-]{0,79}$/,
  sourceFile: /^[A-Za-z0-9_.-]{1,120}$/,
}

// The local server builds diagnostic text from a fixed catalog. Never copy its
// separate HTTP message/detail, or extend this object with the original payload.
export function readDiagnostic(value: unknown): Diagnostic | undefined {
  if (!value || typeof value !== 'object') return
  const row = value as Record<string, unknown>
  if (typeof row.id !== 'string' || !identifier.test(row.id)) return
  const text = (key: string, fallback: string, safe = token) => {
    const candidate = row[key]
    return typeof candidate === 'string' && safe.test(candidate) ? candidate : fallback
  }
  const record: Diagnostic = {
    id: row.id, code: text('code', 'operation.failed'), component: text('component', 'api'),
    stage: text('stage', 'request'), recoveryState: text('recoveryState', 'unknown'),
    message: typeof row.message === 'string' ? row.message.slice(0, 200) : '操作未完成',
    nextAction: typeof row.nextAction === 'string' ? row.nextAction.slice(0, 200) : '可重试该操作',
  }
  if (typeof row.createdAt === 'number' && Number.isInteger(row.createdAt) && row.createdAt > 0 && row.createdAt <= 4102444800) {
    record.createdAt = row.createdAt
  }
  const provider = text('providerId', '')
  const appVersion = text('appVersion', '', version)
  if (provider) record.providerId = provider
  if (appVersion) record.appVersion = appVersion
  for (const key of ['operationId', 'previousDiagnosticId'] as const) {
    const id = text(key, '', identifier)
    if (id) record[key] = id
  }
  const evidence = row.evidence as Record<string, unknown> | undefined
  record.evidence = {}
  for (const key of evidenceKeys) {
    const value = evidence?.[key]
    if (typeof value === 'number' && Number.isSafeInteger(value)) record.evidence[key] = value
    if (typeof value === 'string' && evidenceLabels.has(value)) record.evidence[key] = value
  }
  for (const [key, pattern] of Object.entries(safeEvidenceText)) {
    const value = evidence?.[key]
    if (typeof value === 'string' && pattern.test(value)) record.evidence[key] = value
  }
  // The local service admits item identifiers only from the analysis registry.
  if (typeof evidence?.itemId === 'string' && token.test(evidence.itemId)) record.evidence.itemId = evidence.itemId
  return record
}

const fallback = {
  'client.network': ['暂时连不上本地服务', '确认程序仍在运行后重新连接'],
  'client.invalid_response': ['本地服务返回的数据无法读取', '刷新页面后重试'],
  'client.http': ['本地服务无法完成这次请求', '按页面提示调整输入或重新加载'],
  'client.progress_unreachable': ['任务状态暂不可读', '任务可能仍在运行，请稍后重新查询进度'],
  'client.runtime': ['工作台页面发生运行错误', '刷新页面后重新打开当前操作'],
} as const
type FallbackCode = keyof typeof fallback
export const latestDiagnostic = shallowRef<Diagnostic>()
export const sessionDiagnostics = shallowRef<Diagnostic[]>([])
const maxAge = 14 * 86400
const now = () => Math.floor(Date.now() / 1000)

export function surfaceDiagnostic(diagnostic?: Diagnostic) {
  if (!diagnostic) return
  latestDiagnostic.value = diagnostic
  sessionDiagnostics.value = [diagnostic, ...sessionDiagnostics.value.filter(row =>
    row.id !== diagnostic.id && (row.createdAt || 0) >= now() - maxAge)].slice(0, 50)
}

export function localDiagnostic(code: FallbackCode, status?: number, operation?: string,
  evidence: Record<string, string | number> = {}): Diagnostic {
  const [message, nextAction] = fallback[code]
  return {
    id: Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join(''),
    code, message, nextAction, component: 'client', stage: code === 'client.runtime' ? 'render' : 'request',
    recoveryState: 'unknown', createdAt: now(),
    ...(operation && identifier.test(operation) ? { operationId: operation } : {}),
    evidence: { ...evidence, ...(status && status >= 100 && status <= 599 ? { httpStatus: status } : {}) },
  }
}

export const stages: Record<string, string> = {
  request: '接口请求', discover: '发现消息来源', connect: '连接消息来源', prepare: '准备消息范围',
  inspect: '读取快照清单', preview: '预览消息范围', page: '读取消息页', edge: '核对首尾记录',
  boundary: '校验分页边界', coverage: '补查并核验消息', project: '归一化消息', archive: '写入归档',
  freeze: '冻结消息范围', list: '读取归档列表', cleanup: '清理临时文件', queued: '等待执行', start: '启动任务',
  limit: '配置进程资源', bootstrap: '初始化分析进程', load: '打开消息数据集', measure: '计算分析项',
  review: '准备文字审核', evidence: '扫描审核证据', privacy: '处理隐私设置',
  review_index: '保存审核索引', save: '保存', publish: '发布报告', recovery: '恢复任务',
  render: '渲染', read: '读取', write: '写入', index: '建立索引', fetch: '获取数据',
  ready: '等待应用就绪', install: '安装更新', rollback: '回滚更新',
}

export const recoveryLabels: Record<string, string> = {
  checkpoint_preserved: '已保存断点，可以续传', archive_available: '原归档可重新分析',
  partial_results: '其他已完成的结果可用', not_published: '本次结果尚未发布',
  cleanup_pending: '清理待完成', rolled_back: '已恢复到上一版本',
  retained: '已有输入或结果已保留', unknown: '请以任务或文件的实际状态为准',
}

export function serializeDiagnostic(value: Diagnostic) {
  return JSON.stringify({ schema: 1, ...readDiagnostic(value) }, null, 2)
}
