"""Own a pinned Framework runtime without touching another QQ/NapCat install."""
from __future__ import annotations

import hashlib
import errno
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from . import bridge
from .client import Client, ConnectionError
from .locking import Lease
from ..infra.paths import program_dir

CORE_FILES = ('napcat.mjs', 'napimain.exe', 'napiloader.dll', 'nativeLoader.cjs')
COPY_DIRS = ('native', 'node_modules', 'worker', 'static')
COPY_FILES = CORE_FILES + ('napcat.cjs', 'package.json')
INTEGRATION_REVISION = '2026-11-14.5'


def error_message(error):
    if isinstance(error, ValueError):
        return str(error)
    if isinstance(error, PermissionError):
        path = f'：{error.filename}' if error.filename else ''
        return f'无法访问 NapCat 运行文件或目录{path}。请将完整程序文件夹放在可写目录后重试'
    if error.errno == errno.ENOSPC:
        return '磁盘空间不足，请释放本项目所在磁盘的空间后重试'
    return 'NapCat 准备或启动失败，请查看本项目日志中的具体错误'


def qq_executable(value):
    path = Path(str(value).strip().strip('"')).expanduser()
    if path.is_dir():
        path = path / 'QQ.exe'
    if path.name.lower() == 'qq.exe' and path.is_file():
        return path.resolve()
    return None


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if json.loads(path.read_text(encoding='utf-8')) == value:
            return
    except (OSError, ValueError):
        pass
    temp = path.with_suffix(path.suffix + '.' + secrets.token_hex(6) + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        temp.chmod(0o600)
    except OSError:
        pass
    try:
        for attempt in range(8):
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                # A concurrent Windows reader or antivirus can briefly hold
                # the destination without delete sharing. Keep the previous
                # complete state and retry only this transient replacement.
                if attempt==7:
                    raise
                time.sleep(.01*(attempt+1))
    finally:
        temp.unlink(missing_ok=True)


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for block in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def find_qq():
    candidates = []
    if sys.platform == 'win32':
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for key in (r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\QQ.exe',
                        r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\QQ.exe'):
                try:
                    with winreg.OpenKey(hive, key) as handle:
                        candidates.append(Path(winreg.QueryValue(handle, None).strip('"')))
                except OSError:
                    pass
        for env in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
            base = os.environ.get(env)
            if base:
                candidates.extend([Path(base) / 'Tencent/QQNT/QQ.exe', Path(base) / 'Programs/Tencent/QQNT/QQ.exe'])
    return next((p for value in candidates if (p := qq_executable(value)) is not None), None)


AUTO_PREPARE_SETTING = 'napcat_auto_prepare'


class Runtime:
    def __init__(self, paths):
        self.root = paths.root / 'napcat'
        self.home = self.root / 'runtime'
        self.bundled = program_dir() / 'napcat-runtime'
        self.process = None
        self.owner = None
        self.lock = threading.RLock()
        self.error = ''
        self.client = Client(self.root)
        self.lease = Lease(self.root / 'runtime.lock')

    def mode(self):
        return bridge.load_config(self.root)['mode']

    def managed_configured(self):
        return (self.root / 'runtime-manifest.json').is_file() and all((self.home / p).is_file() for p in CORE_FILES)

    def configured(self):
        if self.mode() == 'external':
            return bridge.external_configured(self.root)
        return self.managed_configured()

    def configure_bridge(self, payload):
        with self.lock:
            if self.owner is not None and self.owner.running() and payload.get('mode') == 'external':
                raise ValueError('请先停止由本项目启动的 NapCat，再切换到外部桥接模式')
            saved = bridge.save_config(self.root, payload)
            self.error = ''
            result = self.status()
            if saved['mode'] == 'external':
                result['externalSetup'] = bridge.plugin_setup_details(self.root)
            return result

    def external_plugin_setup(self):
        with self.lock:
            return bridge.plugin_setup_details(self.root)

    def prepare(self, source, qq=''):
        with self.lock:
            if self.owner is not None and self.owner.running():
                raise ValueError('请先停止由本项目启动的 NapCat，再准备运行环境')
            if not self.lease.acquire():
                raise ValueError('另一个项目实例正在使用此运行环境，请先在原窗口停止连接')
            try:
                return self._prepare(source or self.bundled, qq)
            finally:
                self.lease.release()

    def _prepare(self, source, qq):
        with self.lock:
            source = Path(str(source).strip().strip('"')).expanduser().resolve()
            if not source.is_dir() or any(not (source / name).is_file() for name in CORE_FILES):
                raise ValueError('请选择包含 napcat.mjs、napimain.exe、napiloader.dll 的 NapCat Framework 目录')
            if source == self.home.resolve() or self.home.resolve() in source.parents or source in self.home.resolve().parents:
                raise ValueError('来源目录必须独立于托管运行目录')
            distribution = source / 'distribution.json'
            if distribution.is_file():
                pinned = json.loads(distribution.read_text(encoding='utf-8'))
                for name, digest in pinned['files'].items():
                    file = (source / name).resolve()
                    if source not in file.parents or sha256(file) != digest:
                        raise ValueError('部署包中的 NapCat 文件校验失败，请重新部署')
            if str(qq).strip():
                qq_path = qq_executable(qq)
            else:
                qq_path = self.saved_qq() or find_qq()
            if qq_path is None:
                raise ValueError('未找到有效的 QQ.exe。可留空自动查找，或填写 QQ.exe 完整路径（也支持其所在文件夹）')
            self.root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.root, prefix='prepare-') as tmp:
                stage = Path(tmp) / 'runtime'
                stage.mkdir()
                return self._install_runtime(source, qq_path, stage)

    def _install_runtime(self, source, qq_path, stage):
        # Never copy QCE, user plugins, credentials, login configs, or cached messages.
        for name in COPY_FILES:
            if (source / name).is_file():
                shutil.copy2(source / name, stage / name)
        for name in COPY_DIRS:
            if (source / name).is_dir():
                shutil.copytree(source / name, stage / name, symlinks=False)
        for p in source.glob('conout-*.js'):
            shutil.copy2(p, stage / p.name)
        manifest = { 'source': str(source), 'upstream': 'https://github.com/ZiHuixi/NapCatQQ',
                     'files': {p.relative_to(stage).as_posix(): sha256(p) for p in stage.rglob('*') if p.is_file()},
                     'license': 'Limited Redistribution License for NapCat', 'qq': str(qq_path),
                     'runtimeHome': 'runtime' }
        license_file = source / 'LICENSE'
        if license_file.is_file():
            shutil.copy2(license_file, stage / 'NAPCAT-LICENSE')
        else:
            notice = Path(__file__).parent / 'NAPCAT-LICENSE'
            shutil.copy2(notice, stage / 'NAPCAT-LICENSE')
        for name in ('config', 'cache', 'logs'):
            (stage / name).mkdir(exist_ok=True)
        atomic_json(stage / 'config' / 'napcat.json', dict(fileLog=True, consoleLog=False,
            fileLogLevel='error', consoleLogLevel='error', packetBackend='auto', packetServer='', o3HookMode=1))
        self._install_plugin(home=stage, manifest=manifest)
        # Prepare everything before replacing the old runtime. Restore it if
        # either directory replacement or manifest publication fails.
        backup = self.home.parent / ('previous-' + secrets.token_hex(6))
        previous_manifest = self.root / 'runtime-manifest.json'
        old_manifest = previous_manifest.read_bytes() if previous_manifest.is_file() else None
        if self.home.exists():
            self.home.rename(backup)
        try:
            stage.rename(self.home)
            atomic_json(previous_manifest, manifest)
        except Exception:
            if self.home.exists():
                self.home.rename(stage)
            if backup.exists():
                backup.rename(self.home)
            if old_manifest is not None:
                previous_manifest.write_bytes(old_manifest)
            else:
                previous_manifest.unlink(missing_ok=True)
            raise
        if backup.exists():
            shutil.rmtree(backup)
        self.error = ''
        return self.status()

    def _install_plugin(self, home=None, manifest=None):
        home = home or self.home
        persist = manifest is None
        manifest_path = self.root / 'runtime-manifest.json'
        manifest = manifest if manifest is not None else json.loads(manifest_path.read_text(encoding='utf-8'))
        plugin = home / 'plugins' / 'napcat-plugin-groupreport'
        plugin.mkdir(parents=True, exist_ok=True)
        for name in ('package.json', 'index.mjs'):
            source, target = Path(__file__).parent / 'plugin' / name, plugin / name
            if not target.is_file() or source.read_bytes() != target.read_bytes():
                shutil.copy2(source, target)
        try:
            connection = json.loads((self.root / 'connection.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            connection = {'token': secrets.token_hex(32)}
        atomic_json(self.root / 'connection.json', connection)
        atomic_json(plugin / 'bridge.json', dict(token=connection['token'], endpoint=str(self.root / 'endpoint.json')))
        atomic_json(home / 'config' / 'plugins.json', {'napcat-plugin-groupreport': True})
        # Some Framework bundles restrict loading to a fixed plugin list. Add
        # exactly our adapter on the user's machine, preserving every other rule.
        # Never redistribute this locally extended NapCat source in the package.
        module = home / 'napcat.mjs'
        source = module.read_bytes()
        marker = b'const OFFICIAL_PLUGIN_IDS = /* @__PURE__ */ new Set(['
        if marker in source:
            opening = source.index(marker) + len(marker)
            closing = source.index(b']);', opening)
            if b'"napcat-plugin-groupreport"' not in source[opening:closing]:
                source = source[:opening] + b'\n  "napcat-plugin-groupreport",' + source[opening:]
                module.write_bytes(source)
            manifest.setdefault('originalFiles', dict(manifest['files']))
            manifest['files']['napcat.mjs'] = sha256(module)
            manifest['localExtension'] = 'Allow only the GroupRecap adapter in this private runtime'
            if persist:
                atomic_json(manifest_path, manifest)

    def start(self):
        with self.lock:
            if self.mode() == 'external':
                raise ValueError('外部 NapCat 模式不由本程序启动，请在外部环境或 Docker 中启动 NapCat')
            if self.owner is not None and not self.owner.running():
                self.owner.close()
                self.owner = None
                self.process = None
                self.lease.release()
            try:
                status = self.client.status()
                if status.get('service') == 'groupreport-napcat':
                    return self.status()  # reuse an already running managed instance
            except (ValueError, ConnectionError):
                pass
            if self.owner is not None and self.owner.running():
                return self.status()
            if not self.configured():
                self.error = '首次使用请在聊天获取页面准备 NapCat 环境'
                return self.status()
            if sys.platform != 'win32':
                raise ValueError('当前托管启动支持 Windows Framework 环境')
            if not self.lease.acquire():
                raise ValueError('另一个项目实例正在启动 NapCat，请稍候或回到原窗口')
            try:
                return self._start_owned()
            except (ValueError, OSError) as error:
                self.error = error_message(error)
                self.lease.release()
                raise

    def _start_owned(self):
        with self.lock:
            manifest = json.loads((self.root / 'runtime-manifest.json').read_text(encoding='utf-8'))
            if any(sha256(self.home / name) != digest for name, digest in manifest['files'].items()):
                raise ValueError('NapCat 运行文件已变化，请重新准备以核对版本')
            self._install_plugin()
            (self.root / 'endpoint.json').unlink(missing_ok=True)
            env = os.environ.copy()
            env.update(NAPCAT_INJECT_PATH=str(self.home / 'napiloader.dll'),
                       NAPCAT_LAUNCHER_PATH=str(self.home / 'napimain.exe'),
                       NAPCAT_MAIN_PATH=(self.home / 'nativeLoader.cjs').as_posix(),
                       NAPCAT_WORKDIR=str(self.home))
            # Spawn the exact launcher directly; no shell interpolation or batch window.
            from .process import OwnedProcess
            self.owner = OwnedProcess([str(self.home / 'napimain.exe'), manifest['qq'],
                str(self.home / 'napiloader.dll'), (self.home / 'nativeLoader.cjs').as_posix()], self.home, env)
            self.process = self.owner.process
            from ..infra.log import get
            get('napcat').info('QQ 连接已手动启动，等待登录或账号验证')
            self.error = ''
            return self.status()

    def stop(self):
        with self.lock:
            if self.owner is not None:
                self.owner.close()
                self.owner = None
                from ..infra.log import get
                get('napcat').info('QQ 连接已停止')
            self.process = None
            self.lease.release()

    def saved_qq(self):
        try:
            manifest = json.loads((self.root / 'runtime-manifest.json').read_text(encoding='utf-8'))
            return qq_executable(manifest.get('qq', ''))
        except (OSError, ValueError):
            return None

    def status(self):
        external = bridge.public_config(self.root)
        mode = external['mode']
        managed_running = self.owner is not None and self.owner.running()
        result = dict(mode=mode, managedSupported=external['managedSupported'], external=external,
                      prepared=self.configured(), running=False if mode == 'external' else managed_running,
                      connected=False, account=None, message=self.error,
                      runtimeHome=str(self.home), integrationVersion=INTEGRATION_REVISION,
                      frameworkSource=str(self.bundled) if all((self.bundled / name).is_file() for name in CORE_FILES) else '',
                      qqPath=str(self.saved_qq() or find_qq() or ''))
        try:
            status = self.client.status()
            result.update(connected=True, account=status.get('account'), busy=status.get('busy'),
                          capabilities=status.get('capabilities'),
                          message='已连接外部 NapCat' if mode == 'external' else '已连接 NapCat')
            if not (status.get('account') or {}).get('uin') or (status.get('account') or {}).get('online') is False:
                result['message'] = (
                    '已连接外部 NapCat，请在外部 NapCat / QQ 中完成登录或验证'
                    if mode == 'external'
                    else 'NapCat 已启动，请在 QQ 窗口登录或完成账号验证'
                )
        except (ValueError, ConnectionError):
            if not result['message']:
                if mode == 'external':
                    if not result['prepared']:
                        result['message'] = '请先配置外部 NapCat 连接并加载 GroupRecap 插件'
                    else:
                        result['message'] = '未连接到外部 NapCat，请确认容器或服务已启动且端口可达'
                elif self.owner is not None and not result['running']:
                    result['message'] = 'QQ/NapCat 已退出。请先正常退出其他 QQ，再点击“启动连接”；仍失败时查看本项目日志'
                else:
                    result['message'] = '正在启动或等待 QQ 登录' if result['running'] else 'NapCat 未连接'
        return result

    def close(self):
        self.stop()
        self.client.close()
