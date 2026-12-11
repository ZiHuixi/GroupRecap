"""Download and validate a signed desktop update before offering to restart."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import threading
import uuid
import zipfile

import httpx

from .update_package import UPDATE_KEY_NAME, verify_package
from .updates import RELEASES_PAGE

STATE_DIR = '.grouprecap-update'
EXE = 'GroupRecap.exe'
BUNDLED_TEMPLATES = 'grouprecap-bundled-templates.json'
MAX_EXPANDED_BYTES = 8 * 1024**3
_TOKEN = re.compile(r'[a-f0-9]{32}')


def work_folder(home, token):
    if not _TOKEN.fullmatch(token):
        raise ValueError('无效的更新任务编号')
    folder = Path(home) / STATE_DIR / 'versions' / token
    if folder.resolve() != folder:
        raise ValueError('更新暂存目录路径无效')
    return folder


def unpack(archive, destination):
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        expanded = sum(member.file_size for member in members)
        if len(members) > 50000 or expanded > MAX_EXPANDED_BYTES:
            raise ValueError('更新包解压大小超出限制')
        if expanded > shutil.disk_usage(destination.parent).free:
            raise ValueError('磁盘空间不足，无法解压更新包')
        seen = set()
        for member in members:
            raw = member.orig_filename.rstrip('/')
            parts = raw.split('/')
            if parts == ['GroupRecap'] and member.is_dir():
                continue
            if (len(parts) < 2 or parts[0] != 'GroupRecap'
                    or any(not part or part in ('.', '..') or part.endswith(('.', ' '))
                           or re.search(r'[<>:"\\|?*\x00-\x1f]', part) or PureWindowsPath(part).is_reserved()
                           for part in parts)
                    or parts[1].casefold() in ('data', STATE_DIR)
                    or stat.S_ISLNK(member.external_attr >> 16)):
                raise ValueError('更新包包含不可安装的路径')
            relative = PurePosixPath(*parts[1:])
            key = relative.as_posix().casefold()
            if key in seen:
                raise ValueError('更新包包含重复文件')
            seen.add(key)
            target = destination.joinpath(*relative.parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(member) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
    if not all((destination / item).exists() for item in (EXE, '_internal', 'templates', 'web/dist/index.html')):
        raise ValueError('更新包缺少运行文件')


def fetch_package(version, package, folder, on_progress, *, transport=None, phase=None):
    url = f'{RELEASES_PAGE}/download/v{version}/{package["file"]}'
    archive = folder / 'package.zip'
    digest = hashlib.sha256()
    received = 0
    if phase is not None:
        phase('fetch', 'update_download')
    with httpx.Client(timeout=30, follow_redirects=True, transport=transport) as client:
        with client.stream('GET', url, headers={'Accept-Encoding': 'identity'}) as response:
            response.raise_for_status()
            with archive.open('xb') as output:
                for chunk in response.iter_bytes(chunk_size=256 * 1024):
                    received += len(chunk)
                    if received > package['bytes']:
                        raise ValueError('更新包大小与发布清单不符')
                    digest.update(chunk)
                    output.write(chunk)
                    on_progress(received)
    if phase is not None:
        phase('verify', 'update_verify')
    if received != package['bytes'] or digest.hexdigest() != package['sha256']:
        raise ValueError('更新包校验失败，请重新下载')
    if phase is not None:
        phase('unpack', 'update_unpack')
    unpack(archive, folder / 'app')
    archive.unlink()


class DesktopUpdate:
    def __init__(self, home, paths, update_status, *, restart_args=()):
        from .diagnostics import sanitize
        self.home, self.paths, self.updates = Path(home), paths, update_status
        self.restart_args = list(restart_args)
        self.lock = threading.RLock()
        self.pending_requests = 0
        self.result = {'phase': 'idle'}
        self.token = None
        self.package = None
        self.outcome_diagnostic = None
        try:
            outcome = json.loads((self.home / STATE_DIR / 'outcome.json').read_text(encoding='utf-8'))
            self.outcome = outcome.get('message')
            self.outcome_diagnostic = sanitize(outcome.get('diagnostic'))
        except (OSError, ValueError, AttributeError):
            self.outcome = None

    def target(self):
        from ..corpus.schema import SCHEMA_VERSION

        key = self.home / UPDATE_KEY_NAME
        release = self.updates.available_package() if key.is_file() else None
        if release:
            latest, package = release
            try:
                verify_package(latest['version'], package, key)
            except ValueError:
                return None
            if package['corpusFormat'] == SCHEMA_VERSION:
                return latest['version'], package
        return None

    def view(self):
        with self.lock:
            target = self.target()
            return dict(self.result, available=bool(target), targetVersion=target[0] if target else None,
                        outcome=self.outcome, outcomeDiagnostic=self.outcome_diagnostic)

    def prepare(self):
        with self.lock:
            target = self.target()
            if target is None:
                raise ValueError('此版本可从发布页手动下载安装')
            if self.result['phase'] in ('downloading', 'installing'):
                return self.view()
            if self.result['phase'] == 'ready' and self.package == target:
                return self.view()
            if self.token:
                shutil.rmtree(work_folder(self.home, self.token), ignore_errors=True)
            version, package = target
            self.token, self.package = uuid.uuid4().hex, target
            folder = work_folder(self.home, self.token)
            self.result = dict(phase='downloading', version=version, bytes=0, total=package['bytes'])
            threading.Thread(target=self._prepare, args=(version, package, folder), daemon=True).start()
            return self.view()

    def _prepare(self, version, package, folder):
        from .diagnostics import error_evidence, merge_evidence, record
        from .log import get

        def progress(received):
            with self.lock:
                self.result['bytes'] = received

        state = {'stage': 'fetch', 'failure_stage': 'update_download'}

        def set_phase(stage, failure_stage):
            state['stage'] = stage
            state['failure_stage'] = failure_stage

        try:
            folder.mkdir(parents=True)
            if package['bytes'] > shutil.disk_usage(folder).free:
                state['failure_stage'] = 'update_download'
                raise ValueError('磁盘空间不足，无法下载更新包')
            fetch_package(version, package, folder, progress, phase=set_phase)
        except (httpx.HTTPError, OSError, ValueError, RuntimeError, zipfile.BadZipFile) as error:
            get('updates').exception('Unable to stage the release')
            shutil.rmtree(folder, ignore_errors=True)
            message = str(error) if isinstance(error, ValueError) else '下载或解压更新包失败，请检查网络及磁盘空间后重试'
            sub = ('update_http_error' if isinstance(error, httpx.HTTPStatusError) else
                   'update_network_error' if isinstance(error, httpx.RequestError) else
                   'update_hash_mismatch' if state['failure_stage'] == 'update_verify' else
                   'update_unpack_failed' if state['failure_stage'] == 'update_unpack' or isinstance(error, zipfile.BadZipFile) else
                   'disk_space_low' if '磁盘空间不足' in message else
                   'update_network_error')
            diag_stage = 'validate' if state['stage'] == 'verify' else 'install' if state['stage'] == 'unpack' else 'fetch'
            diagnostic = record(
                self.paths.root, 'update.install.failed', 'update', diag_stage,
                operation=folder.name,
                evidence=merge_evidence(error_evidence(error),
                                        {'subReason': sub, 'failureStage': state['failure_stage']}),
            )
            with self.lock:
                self.result = dict(phase='error', message=message, diagnostic=diagnostic)
            return
        with self.lock:
            self.result = dict(phase='ready', version=version)

    def install(self, busy):
        from .. import __version__
        from ..napcat.runtime import atomic_json
        from . import lifecycle, paths as app_paths
        from .update_install import spawn

        with self.lock:
            if self.result['phase'] != 'ready' or self.package != self.target():
                raise ValueError('请先下载当前可用的更新包')
            if self.pending_requests or busy():
                raise ValueError('还有任务正在运行，请在任务结束后重试')
            data = self.paths.root.resolve()
            if data.is_relative_to(self.home / STATE_DIR):
                raise ValueError('数据目录位于更新工作区，当前安装需要手动升级')
            folder = work_folder(self.home, self.token)
            version, package = self.package
            atomic_json(folder / 'request.json', dict(version=version, package=package, original=__version__,
                program=str(app_paths.program_dir()), data=str(data), args=self.restart_args, parent=os.getpid()))
            spawn(self.home / EXE, ['--apply-desktop-update', self.token], hidden=True)
            self.result = dict(phase='installing', version=version)
            lifecycle.request_shutdown()
            return self.view()
