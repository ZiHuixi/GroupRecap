"""Startup and update feedback when the workbench cannot be opened."""
from __future__ import annotations

from pathlib import Path
import os
import sys
import tempfile

from .diagnostics import Store, error_evidence, merge_evidence, record


def save_failure(root, code, component, stage, *, recovery='unknown', error=None, operation=None,
                 evidence=None):
    value = record(None, code, component, stage, recovery=recovery,
                   evidence=merge_evidence(evidence, error_evidence(error)), operation=operation)
    directories = [Path(root) / 'diagnostics'] if root is not None else []
    directories.append(Path(tempfile.gettempdir()) / 'grouprecap-diagnostics')
    for directory in directories:
        if Store(directory).write(value):
            return value, directory / (value['id'] + '.json')
    return value, None


def show(value, path, *, dialog=False):
    lines = [value['message'] + '。' + value['nextAction'] + '。',
             f"诊断编号 {value['id']}", f"错误码 {value['code']}"]
    facts = value.get('evidence') or {}
    detail_keys = [k for k in ('subReason', 'failureStage', 'osError', 'sqliteCode', 'exitCode', 'httpStatus')
                   if k in facts]
    if detail_keys:
        lines.append('详情 ' + ' '.join(f'{k}={facts[k]}' for k in detail_keys))
    message = '\n'.join(lines)
    if sys.stderr is not None:
        try:
            print(message, file=sys.stderr)
            if path is not None:
                print(f'诊断文件 {path}', file=sys.stderr)
        except OSError:
            pass
    if dialog and os.name == 'nt':
        import ctypes
        hint = '\n\n按 Ctrl+C 可复制窗口内容。'
        if path is not None:
            hint += '选择“是”可打开本机诊断目录。'
        result = ctypes.windll.user32.MessageBoxW(None, message + hint, 'GroupRecap 诊断',
                                                 0x10 | 0x10000 | (4 if path is not None else 0))
        if result == 6 and path is not None:
            try:
                os.startfile(path.parent)
            except OSError:
                pass


def startup_failed(root, stage, *, error=None, dialog=False, evidence=None):
    value, path = save_failure(root, 'desktop.start.failed', 'desktop', stage,
                               error=error, evidence=evidence)
    show(value, path, dialog=dialog)
    return 1
