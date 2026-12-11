"""Shareable failure records. All text and evidence originate in this module."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
import re
import tempfile
import time
from uuid import uuid4

from .. import __version__
from ..napcat.locking import Lease

MAX_BYTES = 16 * 1024 * 1024
RECORD_BYTES = 512 * 1024
RETENTION_SECONDS = 14 * 86400
IDENT = re.compile(r'[a-f0-9]{32}')
VERSION = re.compile(r'[0-9]{1,5}(?:\.[0-9]{1,5}){1,4}(?:[a-zA-Z0-9.+-]{0,20})')

COMPONENTS = frozenset(('api', 'acquire', 'archive', 'analysis', 'review', 'editor', 'template',
                        'media', 'ai', 'export', 'storage', 'desktop', 'update', 'client'))
STAGES = frozenset(('request', 'discover', 'connect', 'prepare', 'inspect', 'preview',
                    'read', 'page', 'boundary', 'edge', 'coverage', 'project', 'verify',
                    'archive', 'list', 'freeze', 'queued', 'start', 'bootstrap', 'limit', 'load',
                    'measure', 'review', 'evidence', 'privacy', 'review_index', 'publish',
                    'save', 'cancel', 'cleanup', 'fetch', 'render', 'index', 'install',
                    'rollback', 'ready', 'validate', 'open', 'write', 'recovery', 'deliver'))
RECOVERY = frozenset(('unknown', 'checkpoint_preserved', 'archive_available', 'partial_results',
                      'not_published', 'cleanup_pending', 'rolled_back', 'retained'))

CATALOG = {
    'client.runtime': ('工作台页面发生运行错误', '查看诊断中的组件和代码位置后重试'),
    'request.rejected': ('请求未通过当前操作校验', '检查当前操作要求并刷新页面后重试'),
    'request.invalid': ('请求参数校验失败', '检查表单输入后重试'),
    'operation.failed': ('该步骤未完成', '重试该步骤，若再次失败请复制诊断'),
    'acquire.source.unavailable': ('消息来源暂时不可读取', '检查客户端状态、本地数据和访问权限后重试'),
    'acquire.source.not_ready': ('本地消息来源尚未就绪', '启动并登录对应客户端，确认连接后重试'),
    'acquire.source.unsupported': ('本地来源版本暂不支持', '核对接入页面要求的客户端版本'),
    'acquire.snapshot.expired': ('本次快照预览已失效', '重新读取来源并预览所选范围'),
    'acquire.snapshot.changed': ('源文件或快照与上次读取时不一致', '重新读取并预览所选范围后再归档'),
    'acquire.page.peer_mismatch': ('响应中的会话与任务不符，已保留断点', '核对登录和所选会话后续传'),
    'acquire.page.invalid_field': ('响应中的消息字段格式不符合要求，已保留断点', '确认客户端和连接组件兼容后续传'),
    'acquire.page.time_out_of_range': ('响应中的消息时间超出查询范围，已保留断点', '核对所选日期和客户端状态后续传'),
    'acquire.page.cursor_out_of_range': ('响应中的消息序号超出查询游标，已保留断点', '重新连接来源后从断点续传'),
    'acquire.account.changed': ('连接的账号已变化，已保留断点', '连接原账号后续传'),
    'acquire.transport.interrupted': ('消息查询中断，已保留断点', '确认客户端在线后续传'),
    'acquire.capture.incomplete': ('部分日期区间查询未完成，已保留断点', '待来源恢复后从断点续传'),
    'archive.write.failed': ('无法完成归档写入或核验', '检查本地文件及磁盘空间后重新归档'),
    'archive.list.partial_failure': ('部分归档记录无法读取', '保留当前列表并复制诊断，以便核对失败来源'),
    'archive.freeze.unavailable': ('无法打开或启动所选归档的分析', '刷新归档列表后重试'),
    'archive.cleanup.failed': ('临时明文清理未完成', '关闭占用临时副本的程序后在来源设置中再次清理'),
    'archive.cleanup.busy': ('临时副本正在被使用', '等待任务结束后再次清理'),
    'analysis.worker.start_failed': ('无法启动或配置分析进程', '重新打开程序后从原归档发起分析'),
    'analysis.worker.failed': ('分析在此步骤出错', '从原归档重试并在再次失败时复制诊断'),
    'analysis.worker.exit_unconfirmed': ('分析进程提前退出，原因待确认', '从原归档重试并在再次失败时复制诊断'),
    'analysis.worker.memory_allocation': ('分析进程报告内存分配失败', '系统有内存余量时可上调一档工作内存后重试，保持范围和进程数一致'),
    'analysis.worker.cleanup_pending': ('分析进程树尚未确认退出', '关闭并重新启动程序，再从原归档分析'),
    'media.fetch.partial_failure': ('部分报告素材未成功获取', '查看素材清单并重试缺失项'),
    'ai.request.failed': ('AI 文案请求失败', '检查模型配置与连接后重新运行失败项'),
    'ai.request.interrupted': ('程序在等待模型响应时退出，费用待确认', '核对服务商账单后再继续任务'),
    'export.budget.exceeded': ('导出超出容量限制', '根据导出面板的容量明细调整素材后重试'),
    'export.write.failed': ('导出步骤未完成', '检查导出设置和本机空间后重试'),
    'desktop.start.failed': ('应用未能完成启动', '重新打开应用，若再次失败请提供诊断编号或文件'),
    'desktop.cleanup.failed': ('退出时有任务尚未完成清理', '重新打开程序后检查该任务和本机存储'),
    'update.install.failed': ('应用更新未完成', '重新打开程序并检查更新状态'),
}
NUMBERS = {
    'httpStatus': (100, 599), 'pageSize': (0, 100_000), 'entryIndex': (1, 100_000),
    'sequenceDelta': (0, 1_000_000), 'timeDeltaSeconds': (0, 10_000_000_000),
    'timeDigits': (0, 32), 'invalidCount': (0, 100_000), 'validCount': (0, 100_000),
    'msgType': (-1000, 100_000), 'subMsgType': (-1000, 100_000),
    'sendStatus': (-1000, 100_000), 'chatType': (-1000, 100_000),
    'maxWorkers': (1, 8), 'maxMemoryGiB': (1, 64), 'initialMaxWorkers': (1, 8),
    'peakProcessCommitBytes': (0, 2**52), 'totalProcesses': (0, 100_000),
    'peakJobCommitBytes': (0, 2**52), 'jobMemoryLimitBytes': (0, 2**52),
    'exitCode': (-2**31, 2**32 - 1), 'failedCount': (0, 100_000_000),
    'providerHttpStatus': (100, 599),
    'completedCount': (0, 100_000_000), 'requestedCount': (0, 100_000_000),
    'sqliteCode': (0, 65535), 'osError': (0, 65535), 'sourceLine': (1, 10_000_000),
    'sourceColumn': (1, 10_000_000),
    'processCount': (0, 10_000), 'openedCount': (0, 10_000),
    'needleCount': (0, 1_000_000), 'blobCount': (0, 1_000_000),
    'candidateCount': (0, 10_000_000), 'saltCount': (0, 10_000),
    'shardCount': (0, 10_000), 'absentShardCount': (0, 10_000),
    'groupCount': (0, 100_000), 'retryCount': (0, 10_000),
    'debugPrivilegeError': (0, 65535),
}
ENUMS = {
    'field': frozenset(('peerUid', 'chatType', 'msgId', 'msgSeq', 'msgTime', 'record')),
    'valueType': frozenset(('missing', 'str', 'int', 'float', 'dict', 'list', 'NoneType', 'bool', 'other')),
    'valueShape': frozenset(('missing', 'wrong_type', 'empty', 'zero', 'negative',
                             'non_numeric', 'too_long', 'overflow', 'mismatch')),
    'direction': frozenset(('before', 'after')),
    'memoryLimitHit': frozenset(('job', 'process', 'none')),
    'fallbackAttempted': frozenset(('serial',)),
    'queryMode': frozenset(('initial', 'paged', 'after_boundary', 'edge_asc', 'edge_desc',
                            'history_by_id', 'gap_same_sec', 'gap_window')),
    'method': frozenset(('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD')),
    'requestKind': frozenset(('image', 'copy', 'models', 'connection')),
    'exceptionType': frozenset((
        'Error', 'TypeError', 'ReferenceError', 'RangeError', 'SyntaxError',
        'URIError', 'EvalError', 'AggregateError', 'DOMException',
        'QuotaExceededError', 'SecurityError', 'AbortError',
        'ValueError', 'KeyError', 'RuntimeError', 'OSError', 'PermissionError',
        'FileNotFoundError', 'TimeoutError', 'MemoryError', 'ConnectionError',
        'OperationalError', 'DatabaseError', 'IntegrityError', 'JSONDecodeError',
        'BadZipFile', 'HTTPStatusError', 'RequestError', 'TimeoutException',
        'DiagnosticError', 'SnapshotError', 'ConnectError', 'DiscoveryError',
        'KeyRecoveryError', 'DecryptError', 'KeystoreError', 'UpdateCheckError',
        'GenerationError', 'ExportFailure', 'LayoutError', 'TemplateError',
    )),
    'errorKind': frozenset(('cannot_read_property', 'not_callable', 'undefined_variable',
                            'failed_fetch', 'other')),
    'vueInfo': frozenset(('render', 'component_update', 'lifecycle', 'watcher', 'event_handler',
                          'scheduler', 'setup', 'unknown')),
    'elevationState': frozenset(('none', 'attempted', 'granted', 'denied')),
    'failureStage': frozenset((
        'discover', 'resolve', 'version_check', 'salt_scan', 'keystore_load',
        'key_recovery', 'process_scan', 'process_open', 'memory_scan', 'key_verify',
        'decrypt', 'integrity_check', 'session_read', 'scope', 'manifest_load',
        'shard_read', 'attachment_verify', 'reconcile', 'archive_write', 'freeze',
        'cleanup', 'worker_bootstrap', 'worker_load', 'worker_measure', 'worker_publish',
        'worker_cleanup', 'bridge_request', 'runtime_start', 'ai_request', 'media_fetch',
        'export_render', 'export_save', 'update_check', 'update_download', 'update_verify',
        'update_unpack', 'update_trial', 'update_rollback', 'desktop_prepare',
        'desktop_bootstrap', 'desktop_ready', 'desktop_shutdown',
    )),
    'subReason': frozenset((
        'data_root_not_found', 'path_not_absolute', 'path_not_found', 'path_is_file',
        'install_dir_selected', 'legacy_wechat_v3', 'db_storage_missing',
        'unsupported_platform', 'unsupported_version', 'no_encrypted_databases',
        'no_salts', 'client_not_running', 'process_open_failed', 'config_not_found',
        'key_not_verified', 'db_read_failed', 'key_missing_for_db', 'decrypt_failed',
        'db_too_small', 'key_mismatch', 'wal_header_invalid', 'wal_incomplete',
        'decrypt_io_failed', 'integrity_check_failed', 'session_read_failed',
        'no_groups_found', 'keystore_protect_failed', 'keystore_unprotect_failed',
        'keystore_io_failed',
        'no_message_shards', 'group_not_in_session', 'not_connected', 'snapshot_expired',
        'snapshot_path_invalid', 'snapshot_manifest_too_large', 'snapshot_manifest_invalid',
        'snapshot_manifest_io_failed', 'snapshot_wal_present', 'snapshot_changed',
        'snapshot_scope_exceeded', 'snapshot_group_missing', 'snapshot_table_invalid',
        'snapshot_shard_read_failed', 'no_readable_shards', 'archive_busy',
        'reconciliation_failed', 'disk_space_low', 'attachment_io_failed',
        'cleanup_busy', 'cleanup_io_failed',
        'bridge_token_rejected', 'bridge_http_error', 'bridge_timeout', 'bridge_busy',
        'bridge_unreachable', 'bridge_invalid_response', 'login_required',
        'native_query_failed', 'account_changed', 'process_job_failed',
        'runtime_prepare_failed', 'bridge_config_failed', 'plugin_export_failed',
        'runtime_start_failed', 'groups_fetch_failed', 'history_save_failed',
        'history_run_failed',
        'archive_members_failed', 'archive_freeze_failed', 'archive_list_failed',
        'archive_delete_failed', 'storage_inspect_failed', 'analysis_delete_failed',
        'analysis_corrupt', 'plan_read_failed', 'media_source_unavailable',
        'media_asset_missing', 'media_cdn_refused', 'media_partial_missing',
        'text_review_unavailable', 'manual_package_failed', 'ai_http_error',
        'ai_timeout', 'ai_connection_error', 'ai_invalid_response', 'ai_unexpected_error',
        'worker_bootstrap_failed', 'worker_ipc_dropped', 'worker_parallel_branch_failed',
        'worker_parallel_ipc_failed', 'worker_parallel_exit', 'worker_pair_shard_failed',
        'worker_cleanup_failed', 'export_budget_exceeded', 'export_validation_failed',
        'export_write_failed', 'update_http_error', 'update_network_error',
        'update_manifest_invalid', 'update_hash_mismatch', 'update_unpack_failed',
        'update_trial_failed', 'update_trial_timeout', 'update_restart_failed',
        'update_rollback_recovered', 'update_recovery_failed', 'port_exhausted',
        'server_init_failed', 'health_timeout', 'server_thread_died',
        'update_confirm_failed', 'shutdown_timeout', 'lock_busy', 'shutdown_step_failed',
        'validation_failed', 'client_timeout', 'client_network_error',
        'client_invalid_json', 'client_http_error', 'client_stream_eof',
    )),
}
SAFE_EVIDENCE_TEXT = {
    'componentName': re.compile(r'[A-Za-z][A-Za-z0-9_.-]{0,79}'),
    'sourceFile': re.compile(r'[A-Za-z0-9_.-]{1,120}'),
}
_SUB_REASON_ACTIONS = {
    'client_not_running': '请先启动并登录 Windows 微信客户端后重试',
    'process_open_failed': '请确认微信不是以管理员身份运行，并暂时关闭拦截内存读取的安全软件后重试',
    'config_not_found': '请确认微信已登录并打开过聊天窗口后重试',
    'key_not_verified': '请重新登录微信并打开聊天窗口后重试',
    'install_dir_selected': '请选择微信数据目录（xwechat_files 或其中的账号文件夹），不要选择程序安装目录',
    'legacy_wechat_v3': '当前仅支持 Windows 微信 4.x 数据目录',
    'path_not_found': '请在微信「设置 → 文件管理」确认数据位置后重新选择',
    'path_is_file': '请选择微信数据目录，而不是单个文件',
    'db_storage_missing': '请选择包含 db_storage 的微信账号目录或 xwechat_files 目录',
    'data_root_not_found': '请在微信「设置 → 文件管理」查看数据位置后手动填写目录',
    'disk_space_low': '请清理磁盘空间后重试',
    'bridge_token_rejected': '请核对外部 NapCat 连接密钥后重试',
    'bridge_timeout': '请确认 QQ 与 NapCat 运行正常，稍后重试',
}
_APP_ROOT = Path(__file__).resolve().parents[1]
_WRAPPER_TYPES = frozenset(('HTTPException', 'DiagnosticHTTPError', 'DiagnosticError'))


def operation_id():
    return uuid4().hex


def _ident(value):
    return isinstance(value, str) and IDENT.fullmatch(value) is not None


def _allowed(value, choices, fallback):
    return value if isinstance(value, str) and value in choices else fallback


def sanitize(value):
    """Reconstruct a record for display/export, even when read from local disk."""
    if not isinstance(value, dict) or not _ident(value.get('id')):
        return None
    code = _allowed(value.get('code'), CATALOG, 'operation.failed')
    message, action = CATALOG[code]
    evidence = value.get('evidence')
    evidence = evidence if isinstance(evidence, dict) else {}
    facts = {key: evidence[key] for key, (low, high) in NUMBERS.items()
             if type(evidence.get(key)) is int and low <= evidence[key] <= high}
    for key, allowed in ENUMS.items():
        if item := _allowed(evidence.get(key), allowed, None):
            facts[key] = item
    for key, pattern in SAFE_EVIDENCE_TEXT.items():
        item = evidence.get(key)
        if isinstance(item, str) and pattern.fullmatch(item):
            facts[key] = item
    item_id = evidence.get('itemId')
    if isinstance(item_id, str):
        from ..declare.registry import ITEMS_BY_ID
        if item_id in ITEMS_BY_ID:
            facts['itemId'] = item_id
    if code == 'analysis.worker.memory_allocation' and facts.get('fallbackAttempted') == 'serial':
        action = ('已自动降为单进程重试仍超出工作内存。已使用最高工作内存设置，请缩小分析日期范围后重试'
                  if facts.get('maxMemoryGiB') == 6 else
                  '已自动降为单进程重试仍超出工作内存。请上调工作内存上限，或缩小分析日期范围后重试')
    elif code == 'analysis.worker.memory_allocation' and facts.get('maxMemoryGiB') == 3:
        action = '系统有内存余量时可尝试将工作内存从 3 GiB 调到 4 GiB，保持范围和进程数一致'
    elif code == 'analysis.worker.memory_allocation' and facts.get('maxMemoryGiB') == 6:
        action = '已使用最高工作内存设置。可减少计算进程数或缩小分析范围后重试'
    elif (sub := facts.get('subReason')) in _SUB_REASON_ACTIONS:
        action = _SUB_REASON_ACTIONS[sub]
    record = dict(schema=1, id=value['id'], code=code, message=message, nextAction=action,
                  component=_allowed(value.get('component'), COMPONENTS, 'api'),
                  stage=_allowed(value.get('stage'), STAGES, 'request'),
                  recoveryState=_allowed(value.get('recoveryState'), RECOVERY, 'unknown'),
                  evidence=facts)
    version = value.get('appVersion')
    if isinstance(version, str) and VERSION.fullmatch(version):
        record['appVersion'] = version
    for key in ('operationId', 'previousDiagnosticId'):
        if _ident(value.get(key)):
            record[key] = value[key]
    stamp = value.get('createdAt')
    if type(stamp) is int and 0 < stamp <= 4102444800:
        record['createdAt'] = stamp
    provider = value.get('providerId')
    if isinstance(provider, str) and re.fullmatch(r'[a-z][a-z0-9_-]{0,39}', provider):
        from ..providers import all_providers
        if any(spec.id == provider for spec in all_providers()):
            record['providerId'] = provider
    return record


def merge_evidence(*dicts, **defaults):
    """Combine evidence dicts, ignoring None values; earlier dicts take precedence."""
    merged = {}
    for source in (*dicts, defaults):
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            if value is not None and key not in merged:
                merged[key] = value
    return merged


def _iter_error_chain(error, limit=8):
    chain, current = [], error
    while current is not None and len(chain) < limit and all(current is not item for item in chain):
        chain.append(current)
        current = getattr(current, '__cause__', None) or getattr(current, '__context__', None)
    return chain


def _safe_origin(chain):
    origin = (None, None)
    for exc in reversed(chain):
        tb = getattr(exc, '__traceback__', None)
        while tb is not None:
            filename = tb.tb_frame.f_code.co_filename
            if filename:
                try:
                    resolved = Path(filename).resolve()
                except OSError:
                    resolved = None
                if resolved is not None and (resolved == _APP_ROOT or _APP_ROOT in resolved.parents):
                    name = resolved.name
                    if SAFE_EVIDENCE_TEXT['sourceFile'].fullmatch(name) and 1 <= tb.tb_lineno <= 10_000_000:
                        origin = (name, tb.tb_lineno)
            tb = tb.tb_next
        if origin[0] is not None:
            return origin
    return origin


def error_evidence(error):
    """Extract allowlisted error codes, safe source origin, and attached evidence across the cause chain."""
    if error is None:
        return {}
    chain = _iter_error_chain(error)
    facts = {}
    for exc in chain:
        for attr in ('evidence', '_diagnostic_evidence'):
            attached = getattr(exc, attr, None)
            if isinstance(attached, dict):
                for key, value in attached.items():
                    if value is not None and key not in facts:
                        facts[key] = value
        sqlite_code = getattr(exc, 'sqlite_errorcode', None)
        if type(sqlite_code) is int and 0 <= sqlite_code <= 65535 and 'sqliteCode' not in facts:
            facts['sqliteCode'] = sqlite_code
        os_err = getattr(exc, 'winerror', None) or getattr(exc, 'errno', None) or getattr(exc, 'os_error', None)
        if type(os_err) is int and 0 < os_err <= 65535 and 'osError' not in facts:
            facts['osError'] = os_err
        status = getattr(exc, 'provider_status', None)
        if status is None:
            response = getattr(exc, 'response', None)
            status = getattr(response, 'status_code', None)
        if type(status) is int and 100 <= status <= 599 and 'providerHttpStatus' not in facts:
            facts['providerHttpStatus'] = status
        exit_code = getattr(exc, 'exit_code', None)
        if exit_code is None:
            exit_code = getattr(exc, 'returncode', None)
        if type(exit_code) is int and -2**31 <= exit_code <= 2**32 - 1 and 'exitCode' not in facts:
            facts['exitCode'] = exit_code
    if 'exceptionType' not in facts:
        for exc in chain:
            name = type(exc).__name__
            if name not in _WRAPPER_TYPES and name in ENUMS['exceptionType']:
                facts['exceptionType'] = name
                break
        else:
            for exc in chain:
                name = type(exc).__name__
                if name in ENUMS['exceptionType']:
                    facts['exceptionType'] = name
                    break
    if 'sourceFile' not in facts or 'sourceLine' not in facts:
        source_file, source_line = _safe_origin(chain)
        if source_file is not None and 'sourceFile' not in facts:
            facts['sourceFile'] = source_file
        if source_line is not None and 'sourceLine' not in facts:
            facts['sourceLine'] = source_line
    return facts


def allocation_failed(error):
    return any(
        isinstance(exc, MemoryError) or (
            isinstance(exc, OSError) and getattr(exc, 'winerror', None) in (8, 14, 1455)
        )
        for exc in _iter_error_chain(error)
    )


def format_summary(diagnostic):
    """Format a sanitized diagnostic record into a single-line, secret-free log summary."""
    if not isinstance(diagnostic, dict):
        return 'diagnostic=none'
    parts = [
        f"id={diagnostic.get('id', '-')}",
        f"code={diagnostic.get('code', '-')}",
        f"component={diagnostic.get('component', '-')}",
        f"stage={diagnostic.get('stage', '-')}",
        f"recovery={diagnostic.get('recoveryState', '-')}",
    ]
    if provider := diagnostic.get('providerId'):
        parts.append(f"provider={provider}")
    evidence = diagnostic.get('evidence') or {}
    if evidence:
        items = ', '.join(f'{key}={evidence[key]}' for key in sorted(evidence))
        parts.append('evidence={' + items + '}')
    else:
        parts.append('evidence={}')
    return ' '.join(parts)


class DiagnosticError(Exception):
    """A classified failure at the boundary that knows its recovery semantics."""

    def __init__(self, code, component, stage, *, recovery='unknown', provider=None, evidence=None, message=None):
        self.code, self.component, self.stage = code, component, stage
        self.recovery, self.provider, self.evidence = recovery, provider, evidence
        super().__init__(message or CATALOG[code][0])


def record(root, code, component, stage, *, recovery='unknown', provider=None, evidence=None,
           operation=None, previous=None):
    value = sanitize(dict(id=operation_id(), code=code, component=component, stage=stage,
                          recoveryState=recovery, providerId=provider, evidence=evidence,
                          operationId=operation or operation_id(), previousDiagnosticId=previous,
                          createdAt=int(time.time()), appVersion=__version__))
    if root is not None:
        Store(Path(root) / 'diagnostics').write(value)
    return value


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)

    @contextmanager
    def _locked(self):
        lease = Lease(self.directory / '.lock')
        deadline = time.monotonic() + .5
        while not lease.acquire():
            if time.monotonic() >= deadline:
                raise TimeoutError('Diagnostic storage is busy')
            time.sleep(.02)
        try:
            yield
        finally:
            lease.release()

    def _files(self):
        files = []
        for path in self.directory.glob('*.json'):
            if _ident(path.stem) and not path.is_symlink():
                try:
                    files.append((path.stat(), path))
                except FileNotFoundError:
                    continue
        return sorted(files, key=lambda row: row[0].st_mtime, reverse=True)

    def _prune(self):
        cutoff, size = time.time() - RETENTION_SECONDS, 0
        for path in self.directory.glob('pending-*.tmp'):
            try:
                if path.stat().st_mtime < time.time() - 3600:
                    path.unlink(missing_ok=True)
            except FileNotFoundError:
                continue
        for stats, path in self._files():
            if stats.st_mtime < cutoff or stats.st_size > RECORD_BYTES or size + stats.st_size > MAX_BYTES:
                path.unlink(missing_ok=True)
            else:
                size += stats.st_size

    def write(self, value):
        temp = None
        try:
            with self._locked():
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.tmp',
                                                 prefix='pending-', dir=self.directory, delete=False) as stream:
                    temp = Path(stream.name)
                    json.dump(value, stream, ensure_ascii=False, indent=2)
                os.replace(temp, self.directory / (value['id'] + '.json'))
                self._prune()
                return True
        except (OSError, ValueError):
            # The in-band record remains shareable when storage is unavailable.
            return False
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass

    def get(self, ident):
        if not _ident(ident):
            return None
        path = self.directory / (ident + '.json')
        try:
            if path.is_symlink() or path.stat().st_mtime < time.time() - RETENTION_SECONDS:
                return None
            with path.open('rb') as stream:
                encoded = stream.read(RECORD_BYTES + 1)
            if len(encoded) > RECORD_BYTES:
                return None
            value = sanitize(json.loads(encoded))
            return value if value and value['id'] == ident else None
        except (OSError, UnicodeError, ValueError, RecursionError):
            return None

    def recent(self, limit=100):
        if not self.directory.is_dir():
            return []
        try:
            with self._locked():
                self._prune()
                return [value for _, path in self._files()[:limit] if (value := self.get(path.stem))]
        except OSError:
            return []
