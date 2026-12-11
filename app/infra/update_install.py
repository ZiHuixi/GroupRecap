"""Restart through the original desktop executable and commit only a healthy version."""

from contextlib import closing, suppress
import ctypes
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

from .. import __version__
from ..corpus.schema import SCHEMA_VERSION
from ..napcat.locking import Lease
from ..napcat.runtime import atomic_json
from ..versioning import parse_release_version
from .db import DATABASE_FORMAT
from .desktop_update import BUNDLED_TEMPLATES, EXE, STATE_DIR, work_folder
from .desktop_diagnostics import save_failure, show
from .update_package import UPDATE_KEY_NAME, verify_package


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def spawn(executable, args, *, hidden=False):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1')
    dll_directory = getattr(sys, '_MEIPASS', None)
    windows = os.name == 'nt'
    if windows and dll_directory:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        flags = (subprocess.CREATE_NO_WINDOW if hidden else subprocess.CREATE_NEW_CONSOLE) if windows else 0
        return subprocess.Popen([str(executable), *args], cwd=executable.parent, env=env, creationflags=flags)
    finally:
        if windows and dll_directory:
            ctypes.windll.kernel32.SetDllDirectoryW(dll_directory)


def install_home(program):
    # A managed installation lives at <home>/<state>/versions/<id>/app.
    if (program.name == 'app' and program.parent.parent.name == 'versions'
            and program.parent.parent.parent.name == STATE_DIR):
        home = program.parent.parent.parent.parent
        if work_folder(home, program.parent.name) / 'app' == program:
            return home
    return program


def active_installation(home):
    path = home / STATE_DIR / 'active.json'
    if not path.exists():
        return home, None
    state = read_json(path)
    return work_folder(home, state['token']) / 'app', state


def data_lease(data):
    return Lease(Path(data) / 'jobs' / 'desktop.lock')


def wait_for_lease(lease, seconds):
    end = time.monotonic() + seconds
    while not lease.acquire():
        if time.monotonic() >= end:
            return False
        time.sleep(.15)
    return True


def wait_for_exit(pid, seconds):
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        if ctypes.get_last_error() == 87:  # Already exited.
            return True
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return kernel.WaitForSingleObject(handle, seconds * 1000) == 0
    finally:
        kernel.CloseHandle(handle)


def copy_database(source, destination):
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)


def backup_path(home, data, token):
    folder = work_folder(home, token)
    path = data / 'jobs' / f'update-{folder.name}.sqlite3'
    if path.resolve() != path:
        raise ValueError('更新备份路径无效')
    return path


def recover_pending(home, *, held_data=None):
    folder = home / STATE_DIR
    pending = folder / 'pending.json'
    if not pending.exists():
        return
    state = read_json(pending)
    _, active = active_installation(home)
    if (active or {}).get('token') != state['token']:
        data = Path(state['data'])
        lease = data_lease(data)
        if data != held_data and not lease.acquire():
            raise ValueError('正在结束上次更新，请稍后再启动')
        try:
            source = backup_path(home, data, state['token'])
            copy_database(source, data / 'groupreport.db')
            record_outcome(home, '新版未能启动，已恢复旧版和升级前的报告索引。',
                           data=data, stage='rollback', recovery='rolled_back',
                           operation=state.get('token'),
                           evidence={'subReason': 'update_rollback_recovered', 'failureStage': 'update_rollback'})
        finally:
            lease.release()
    pending.unlink()
    backup_path(home, Path(state['data']), state['token']).unlink(missing_ok=True)


def preserve_templates(previous, candidate):
    index = previous / BUNDLED_TEMPLATES
    built_in = set(read_json(index)) if index.is_file() else set()
    from ..deliver import html

    for row in html.list_templates(previous / 'templates'):
        ident = row['id']
        source = previous / 'templates' / ident
        target = candidate / 'templates' / ident
        if ident in built_in or target.exists():
            continue
        manifest = html.installed_manifest(source)
        files = [source / html.MANIFEST_NAME, *html._runtime_files(source, manifest)]
        if preview := html.template_preview(source):
            files.append(preview)
        for path in files:
            output = target / path.relative_to(source)
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, output)


def log_failure(home, error):
    import traceback

    directory = home / STATE_DIR
    with suppress(OSError):
        directory.mkdir(exist_ok=True)
        with (directory / 'update.log').open('a', encoding='utf-8') as log:
            traceback.print_exception(type(error), error, error.__traceback__, file=log)


def record_outcome(home, message, *, data=None, stage='install', recovery='unknown',
                   error=None, operation=None, announce=False, evidence=None):
    value, path = save_failure(data or home / STATE_DIR, 'update.install.failed', 'update', stage,
                               recovery=recovery, error=error, operation=operation, evidence=evidence)
    with suppress(OSError):
        atomic_json(home / STATE_DIR / 'outcome.json', {'message': message, 'diagnostic': value})
    if announce:
        show(value, path, dialog=bool(getattr(sys, 'frozen', False)))


def apply_update(home, token):
    state_dir = home / STATE_DIR
    updater = Lease(state_dir / 'apply.lock')
    if not updater.acquire():
        return 1
    child = None
    committed = False
    should_restart = False
    lease = None
    archive_db = None
    data = None
    stage = 'validate'
    try:
        folder = work_folder(home, token)
        request = read_json(folder / 'request.json')
        old, previous_state = active_installation(home)
        if (install_home(old) != home or old != Path(request['program']) or not (old / EXE).is_file()
                or parse_release_version(request['version']) <= parse_release_version(request['original'])):
            raise ValueError('当前版本已改变，请重新检查更新')
        verify_package(request['version'], request['package'], home / UPDATE_KEY_NAME)
        data = Path(request['data'])
        stage = 'install'
        args = ['--data-dir', str(data), *request['args']]
        if request.get('parent') and not wait_for_exit(request['parent'], 45):
            raise ValueError('旧版程序尚未退出，稍后可重试更新')
        lease = data_lease(data)
        if not wait_for_lease(lease, 45):
            raise ValueError('旧版程序尚未退出，稍后可重试更新')
        should_restart = True
        recover_pending(home, held_data=data)
        archive_db = backup_path(home, data, token)
        copy_database(data / 'groupreport.db', archive_db)
        candidate = folder / 'app'
        preserve_templates(old, candidate)
        atomic_json(state_dir / 'pending.json', dict(token=token, data=str(data)))
        lease.release()
        child = spawn(candidate / EXE, [*args, '--desktop-update-trial', token])
        stage = 'ready'
        deadline = time.monotonic() + 45
        while child.poll() is None and time.monotonic() < deadline:
            if (folder / 'ready.json').is_file():
                ready = read_json(folder / 'ready.json')
                if ready == {'version': request['version'], 'pid': child.pid}:
                    atomic_json(state_dir / 'active.json', dict(token=token, data=str(data),
                        portable=data == home / 'data', version=request['version']))
                    committed = True
                    should_restart = False
                    break
            time.sleep(.15)
        if not committed:
            rc = child.poll() if child else None
            err = ValueError('新版本启动检查未通过')
            err.evidence = {'subReason': 'update_trial_timeout' if rc is None else 'update_trial_failed',
                            'failureStage': 'update_trial'}
            if rc is not None:
                err.exit_code = rc
            raise err
        recover_pending(home)
        (state_dir / 'outcome.json').unlink(missing_ok=True)
        retained = {token, (previous_state or {}).get('token')}
        for path in (state_dir / 'versions').iterdir():
            if path.name not in retained:
                try:
                    folder_to_remove = work_folder(home, path.name)
                except ValueError:
                    continue
                shutil.rmtree(folder_to_remove, ignore_errors=True)
        return 0
    except Exception as error:
        log_failure(home, error)
        if not committed:
            try:
                if child and child.poll() is None:
                    child.terminate()
                    child.wait(timeout=15)
                if lease:
                    lease.release()
                recover_pending(home)
            except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired) as recovery_error:
                log_failure(home, recovery_error)
                record_outcome(home, '更新恢复尚未完成。请保留数据目录和更新备份，检查磁盘空间或文件锁定。',
                               data=data, stage='rollback', error=recovery_error, operation=token, announce=True)
                return 1
            if archive_db is not None:
                with suppress(OSError):
                    archive_db.unlink(missing_ok=True)
            if should_restart:
                record_outcome(home, '更新未完成，已恢复原版本。详情见更新日志。', data=data,
                               stage=stage, recovery='rolled_back', error=error, operation=token)
                try:
                    spawn(old / EXE, args)
                except OSError as restart_error:
                    log_failure(home, restart_error)
                    record_outcome(home, '原版本已恢复，请重新启动。', data=data, stage='start',
                                   recovery='rolled_back', error=restart_error, operation=token, announce=True,
                                   evidence={'subReason': 'update_restart_failed', 'failureStage': 'update_rollback'})
            else:
                record_outcome(home, '未能安装更新。请关闭程序后重试，详情见更新日志。', data=data,
                               stage=stage, error=error, operation=token, announce=True)
        else:
            record_outcome(home, '新版本已切换，更新后的清理步骤未完成。', data=data,
                           stage='cleanup', recovery='cleanup_pending', error=error, operation=token)
        return 1
    finally:
        if lease:
            lease.release()
        updater.release()


def verify_trial(program, token):
    from ..deliver.html import list_templates

    home = install_home(program)
    folder = work_folder(home, token)
    request = read_json(folder / 'request.json')
    pending = read_json(home / STATE_DIR / 'pending.json')
    if (pending['token'] != token or program != folder / 'app' or request['version'] != __version__
            or request['package']['databaseFormat'] != DATABASE_FORMAT
            or request['package']['corpusFormat'] != SCHEMA_VERSION
            or not (program / 'web/dist/index.html').is_file() or not list_templates(program / 'templates')):
        raise ValueError('新版本的程序、资源或数据格式与发布清单不符')
    return home, folder


def confirm_trial(home, folder):
    atomic_json(folder / 'ready.json', {'version': __version__, 'pid': os.getpid()})
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline:
        _, state = active_installation(home)
        if state and state['token'] == folder.name:
            return True
        time.sleep(.15)
    return False
