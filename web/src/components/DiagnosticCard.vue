<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { readDiagnostic, recoveryLabels, serializeDiagnostic, stages, type Diagnostic } from '../lib/diagnostics'

const props = defineProps<{ diagnostic: Diagnostic; preview?: boolean }>()
const safeDiagnostic = computed(() => readDiagnostic(props.diagnostic) || props.diagnostic)
const text = computed(() => serializeDiagnostic(safeDiagnostic.value))
const manual = ref(false)
const copied = ref(false)
const field = ref<HTMLTextAreaElement>()
const subReasons: Record<string, string> = {
  data_root_not_found: '未自动定位到微信数据目录',
  path_not_absolute: '所选路径不是绝对路径',
  path_not_found: '所选目录不存在或无法访问',
  path_is_file: '选择的是文件而非目录',
  install_dir_selected: '误选了微信程序安装目录',
  legacy_wechat_v3: '检测到旧版微信 3.x 数据',
  db_storage_missing: '目录中缺少 db_storage 或核心数据库',
  unsupported_platform: '当前系统不支持微信自动密钥读取',
  unsupported_version: '微信版本不是 4.x',
  no_encrypted_databases: '未找到加密的微信数据库',
  no_salts: '缺少待解密数据库盐值',
  client_not_running: '未检测到正在运行的微信进程',
  process_open_failed: '无法打开微信进程（权限或安全软件拦截）',
  config_not_found: '未在微信进程中找到数据库配置',
  key_not_verified: '提取到候选密钥但未通过数据库校验',
  db_read_failed: '无法读取微信数据库文件',
  key_missing_for_db: '缺少该数据库分片的匹配密钥',
  decrypt_failed: '数据库解密失败',
  db_too_small: '数据库文件不完整',
  key_mismatch: '数据库密钥校验不匹配',
  wal_header_invalid: 'WAL 日志头无效',
  wal_incomplete: 'WAL 事务日志不完整',
  decrypt_io_failed: '解密写入过程发生 I/O 错误',
  integrity_check_failed: '解密结果未通过 SQLite 完整性校验',
  session_read_failed: '无法读取微信会话表',
  no_groups_found: '微信会话中未找到群聊',
  keystore_protect_failed: 'Windows DPAPI 加密保护失败',
  keystore_unprotect_failed: 'Windows DPAPI 解密失败',
  keystore_io_failed: '密钥缓存文件写入失败',
  no_message_shards: '未找到消息分片文件',
  group_not_in_session: '所选群聊不在当前会话中',
  not_connected: '尚未连接微信并读取群列表',
  snapshot_expired: '快照预览已过期',
  snapshot_path_invalid: '快照路径无效或不在本地固定磁盘',
  snapshot_manifest_too_large: '快照清单超过大小限制',
  snapshot_manifest_invalid: '快照清单格式无效',
  snapshot_manifest_io_failed: '快照清单读取失败',
  snapshot_wal_present: '消息分片带有未合并的 SQLite 日志',
  snapshot_changed: '源文件或快照在读取后发生变化',
  snapshot_scope_exceeded: '查询范围超出明文副本覆盖区间',
  snapshot_group_missing: '所选群聊不在快照清单内',
  snapshot_table_invalid: '群消息表结构不匹配',
  snapshot_shard_read_failed: '只读打开或查询分片失败',
  no_readable_shards: '所有分片中均未找到该群的消息表',
  archive_busy: '该群归档正在写入',
  reconciliation_failed: '归档数量对账不一致',
  disk_space_low: '磁盘可用空间不足',
  attachment_io_failed: '归档附件读写失败',
  cleanup_busy: '临时明文正在被其他任务使用',
  cleanup_io_failed: '临时明文清理发生文件错误',
  bridge_token_rejected: 'NapCat 连接密钥校验未通过',
  bridge_http_error: 'NapCat 接口返回异常状态码',
  bridge_timeout: 'NapCat 本机连接超时',
  bridge_busy: 'NapCat 正在处理上一次查询',
  bridge_unreachable: '无法连接到 NapCat 服务',
  bridge_invalid_response: 'NapCat 返回了无法解析的响应',
  login_required: 'QQ 尚未登录或需要验证',
  native_query_failed: 'QQ 原生历史查询失败',
  account_changed: '登录的 QQ 账号发生变化',
  process_job_failed: 'NapCat 子进程或 Windows 作业对象配置失败',
  runtime_prepare_failed: 'NapCat 运行环境准备失败',
  bridge_config_failed: 'NapCat 桥接配置失败',
  plugin_export_failed: 'NapCat 外部插件配置读取失败',
  runtime_start_failed: 'NapCat 启动失败',
  groups_fetch_failed: '读取 QQ 群列表失败',
  history_save_failed: '保存聊天记录失败',
  history_run_failed: '聊天获取任务异常中断',
  archive_members_failed: '读取归档成员列表失败',
  archive_freeze_failed: '启动归档分析失败',
  archive_list_failed: '部分归档目录无法读取',
  archive_delete_failed: '删除归档文件失败',
  storage_inspect_failed: '统计本地存储占用失败',
  analysis_delete_failed: '删除分析结果失败',
  analysis_corrupt: '分析结果结构不兼容或损坏',
  plan_read_failed: '保存的报告版面无法读取',
  media_source_unavailable: '报告关联的消息库无法打开',
  media_asset_missing: '报告素材或头像文件缺失',
  media_cdn_refused: '表情包下载被服务端限流或拒绝',
  media_partial_missing: '部分报告素材获取失败',
  text_review_unavailable: '文字审计索引不可用',
  manual_package_failed: '外部 AI 提示词包导出失败',
  ai_http_error: 'AI 服务商返回 HTTP 错误',
  ai_timeout: 'AI 请求超时',
  ai_connection_error: '无法连接到 AI 服务商',
  ai_invalid_response: 'AI 返回结果格式无效',
  ai_unexpected_error: 'AI 任务发生未预期异常',
  worker_bootstrap_failed: '分析子进程启动初始化失败',
  worker_ipc_dropped: '分析子进程错误回传失败',
  worker_parallel_branch_failed: '并行分析分支计算失败',
  worker_parallel_ipc_failed: '并行分析进程通信中断',
  worker_parallel_exit: '并行分析子进程提前退出',
  worker_pair_shard_failed: '共现并行分片计算失败',
  worker_cleanup_failed: '分析进程树清理未确认',
  export_budget_exceeded: '导出超出体积或文件数限制',
  export_validation_failed: '导出前模板或参数校验失败',
  export_write_failed: '导出 ZIP 写入或保存失败',
  update_http_error: '检查或下载更新返回 HTTP 错误',
  update_network_error: '更新检查或下载网络连接失败',
  update_manifest_invalid: '更新发布清单格式无效',
  update_hash_mismatch: '更新包校验和不一致',
  update_unpack_failed: '更新包解压失败',
  update_trial_failed: '新版本启动自检退出异常',
  update_trial_timeout: '新版本启动自检超时',
  update_restart_failed: '回滚后重启原版本失败',
  update_rollback_recovered: '新版本未就绪，已自动回滚旧版',
  update_recovery_failed: '更新后任务恢复失败',
  port_exhausted: '本地服务可用端口均被占用',
  server_init_failed: '本地服务初始化失败',
  health_timeout: '等待本地服务健康检查超时',
  server_thread_died: '本地服务线程提前退出',
  update_confirm_failed: '更新自检确认失败',
  shutdown_timeout: '退出时服务线程未在宽限期内结束',
  lock_busy: '本地锁被占用',
  shutdown_step_failed: '退出清理步骤发生异常',
  validation_failed: '请求参数校验未通过',
  client_timeout: '前端请求本地服务超时',
  client_network_error: '前端无法连接本地服务',
  client_invalid_json: '本地服务返回非法的 JSON 数据',
  client_http_error: '本地服务返回错误状态码',
  client_stream_eof: '流式查询响应意外中断',
}
const osHints: Record<number, string> = {
  2: '文件或路径不存在',
  3: '系统找不到指定路径',
  5: '拒绝访问（权限不足或被安全软件拦截）',
  13: '权限不足或数据无效',
  28: '磁盘空间不足',
  32: '文件正被另一进程占用',
  112: '磁盘空间不足',
  1300: '当前账户未持有对应系统特权',
}
const runtimeDetails = computed(() => {
  const evidence = safeDiagnostic.value.evidence || {}
  const kinds: Record<string, string> = {
    cannot_read_property: '读取属性失败', not_callable: '调用了不可调用的值',
    undefined_variable: '引用了未定义变量', failed_fetch: '网络请求失败', other: '未分类异常',
  }
  const phases: Record<string, string> = {
    render: '渲染组件', component_update: '更新组件', lifecycle: '组件生命周期', watcher: '侦听器',
    event_handler: '事件处理', scheduler: '渲染调度', setup: '组件初始化', unknown: '未知阶段',
  }
  const details: string[] = []
  if (typeof evidence.subReason === 'string') details.push(`原因 ${subReasons[evidence.subReason] || evidence.subReason}`)
  if (typeof evidence.failureStage === 'string') details.push(`子阶段 ${evidence.failureStage}`)
  if (typeof evidence.exceptionType === 'string') details.push(evidence.exceptionType)
  if (typeof evidence.errorKind === 'string') details.push(kinds[evidence.errorKind] || evidence.errorKind)
  if (typeof evidence.vueInfo === 'string') details.push(phases[evidence.vueInfo] || evidence.vueInfo)
  if (typeof evidence.componentName === 'string') details.push(`组件 ${evidence.componentName}`)
  if (typeof evidence.sourceFile === 'string') {
    const line = typeof evidence.sourceLine === 'number' ? `:${evidence.sourceLine}` : ''
    const col = typeof evidence.sourceColumn === 'number' ? `:${evidence.sourceColumn}` : ''
    details.push(`代码位置 ${evidence.sourceFile}${line}${col}`)
  }
  if (typeof evidence.osError === 'number') {
    const hint = osHints[evidence.osError]
    details.push(hint ? `系统错误码 ${evidence.osError}（${hint}）` : `系统错误码 ${evidence.osError}`)
  }
  if (typeof evidence.debugPrivilegeError === 'number') details.push(`提权错误码 ${evidence.debugPrivilegeError}`)
  if (typeof evidence.sqliteCode === 'number') details.push(`SQLite 错误码 ${evidence.sqliteCode}`)
  if (typeof evidence.providerHttpStatus === 'number') details.push(`上游 HTTP ${evidence.providerHttpStatus}`)
  else if (typeof evidence.httpStatus === 'number') details.push(`HTTP ${evidence.httpStatus}`)
  if (typeof evidence.processCount === 'number') {
    const opened = typeof evidence.openedCount === 'number' ? ` / 可打开 ${evidence.openedCount}` : ''
    details.push(`微信进程 ${evidence.processCount}${opened}`)
  }
  if (typeof evidence.needleCount === 'number') {
    const cand = typeof evidence.candidateCount === 'number' ? ` / 候选密钥 ${evidence.candidateCount}` : ''
    details.push(`配置节点 ${evidence.needleCount}${cand}`)
  }
  if (typeof evidence.elevationState === 'string' && evidence.elevationState !== 'none') {
    const label = { attempted: '已尝试提权', granted: '已提权', denied: '提权被拒' }[evidence.elevationState] || evidence.elevationState
    details.push(label)
  }
  if (typeof evidence.retryCount === 'number') details.push(`重试 ${evidence.retryCount} 次`)
  if (typeof evidence.failedCount === 'number' && typeof evidence.requestedCount === 'number') {
    const done = typeof evidence.completedCount === 'number' ? ` / 成功 ${evidence.completedCount}` : ''
    details.push(`失败 ${evidence.failedCount}${done} / 共 ${evidence.requestedCount}`)
  }
  if (typeof evidence.field === 'string') {
    const shape = typeof evidence.valueShape === 'string' ? `/${evidence.valueShape}` : ''
    const kind = typeof evidence.valueType === 'string' ? ` (${evidence.valueType}${shape})` : ''
    details.push(`字段 ${evidence.field}${kind}`)
  }
  if (typeof evidence.entryIndex === 'number' && typeof evidence.pageSize === 'number') {
    details.push(`第 ${evidence.entryIndex}/${evidence.pageSize} 条`)
  }
  if (typeof evidence.invalidCount === 'number' && typeof evidence.validCount === 'number') {
    details.push(`异常 ${evidence.invalidCount} / 有效 ${evidence.validCount}`)
  }
  if (typeof evidence.sequenceDelta === 'number') details.push(`序号差 +${evidence.sequenceDelta}`)
  if (typeof evidence.timeDeltaSeconds === 'number') {
    const dir = evidence.direction === 'before' ? '早于' : evidence.direction === 'after' ? '晚于' : '偏离'
    details.push(`时间${dir} ${evidence.timeDeltaSeconds}s`)
  }
  if (typeof evidence.queryMode === 'string') details.push(`查询 ${evidence.queryMode}`)
  const peak = evidence.peakJobCommitBytes, limit = evidence.jobMemoryLimitBytes
  if (typeof peak === 'number' && typeof limit === 'number' && limit > 0) {
    const gib = (value: number) => (value / 1024 ** 3).toFixed(2)
    details.push(`峰值内存 ${gib(peak)} / ${gib(limit)} GiB (${Math.round(peak / limit * 100)}%)`)
  }
  if (typeof evidence.maxWorkers === 'number') {
    details.push(typeof evidence.initialMaxWorkers === 'number' && evidence.initialMaxWorkers !== evidence.maxWorkers
      ? `进程数 ${evidence.initialMaxWorkers}→${evidence.maxWorkers}（已降级重试）` : `进程数 ${evidence.maxWorkers}`)
  }
  if (evidence.memoryLimitHit === 'job' || evidence.memoryLimitHit === 'process') {
    details.push('系统已拒绝超出内存上限的分配')
  }
  if (typeof evidence.itemId === 'string') details.push(`计算项 ${evidence.itemId}`)
  if (typeof evidence.exitCode === 'number' && evidence.exitCode !== 0) {
    details.push(`退出码 0x${(evidence.exitCode >>> 0).toString(16)}`)
  }
  return details
})
watch(() => safeDiagnostic.value.id, () => { manual.value = false; copied.value = false })

async function copy() {
  try {
    await navigator.clipboard.writeText(text.value)
    copied.value = true
  } catch {
    manual.value = true
    await nextTick()
    field.value?.focus()
    field.value?.select()
  }
}
</script>

<template>
  <section class="desk-alert diagnostic" aria-label="操作诊断">
    <strong>{{ stages[safeDiagnostic.stage] || safeDiagnostic.stage }} · {{ safeDiagnostic.message }}</strong>
    <p>{{ recoveryLabels[safeDiagnostic.recoveryState] || recoveryLabels.unknown }}。{{ safeDiagnostic.nextAction }}。</p>
    <p v-if="runtimeDetails.length" class="tiny">{{ runtimeDetails.join(' · ') }}</p>
    <p class="tiny muted">{{ safeDiagnostic.code }} · <code>{{ safeDiagnostic.id }}</code></p>
    <div class="desk-actions">
      <button class="btn btn-sm" type="button" @click="copy">{{ copied ? '已复制诊断' : '复制诊断' }}</button>
      <slot />
    </div>
    <textarea v-if="manual || preview" ref="field" class="input diagnostic-text" aria-label="脱敏诊断内容"
      :value="text" rows="8" readonly spellcheck="false" />
  </section>
</template>

<style scoped>
.diagnostic { display: grid; gap: 5px; overflow-wrap: anywhere; }
.diagnostic p { margin: 0; }
.diagnostic-text { width: 100%; font-family: monospace; }
</style>
