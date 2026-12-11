"""External NapCat bridge configuration, plugin export, and container media path mapping."""
from __future__ import annotations

import ipaddress
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import secrets
import shutil
import sys

MODES = ('managed', 'external')
DEFAULT_EXTERNAL_HOST = '127.0.0.1'
DEFAULT_EXTERNAL_PORT = 18980
DEFAULT_LISTEN_HOST = '0.0.0.0'
DEFAULT_CONTAINER_MEDIA = '/app/.config/QQ'
BRIDGE_FILE = 'bridge.json'
EXTERNAL_PLUGIN_DIR = Path('external-plugin') / 'napcat-plugin-groupreport'
MAX_MEDIA_MAPPINGS = 16

_TOKEN_RE = re.compile(r'^[a-f0-9]{64}\Z')
_LABEL_RE = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z')
_WIN_DRIVE_RE = re.compile(r'^[a-zA-Z]:[\\/]')


def managed_supported() -> bool:
    return sys.platform == 'win32'


def default_mode() -> str:
    return 'managed' if managed_supported() else 'external'


def _strip_brackets(host: str) -> str:
    if host.startswith('[') and host.endswith(']'):
        return host[1:-1]
    return host


def validate_host(value) -> tuple[str, bool]:
    """Validate an external bridge target host.

    Allows loopback, RFC1918/private/link-local IPs, and local/internal
    hostnames (such as Docker service names or host.docker.internal), while
    blocking public internet hosts or malformed URLs.
    """
    if not isinstance(value, str):
        raise ValueError('外部 NapCat 地址格式无效')
    raw = value.strip()
    if not raw or len(raw) > 253 or any(c.isspace() for c in raw) or any(c in raw for c in ('/', '\\', '@', '?', '#', '\0')):
        raise ValueError('外部 NapCat 地址只能填写主机名或 IP，不能包含协议或路径')
    if '://' in raw:
        raise ValueError('外部 NapCat 地址请直接填写主机名或 IP，不要包含 http://')
    candidate = _strip_brackets(raw).lower()
    if not candidate:
        raise ValueError('外部 NapCat 地址不能为空')
    if candidate == 'localhost':
        return 'localhost', True
    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        ip = None
    if ip is not None:
        if ip.is_loopback:
            return str(ip), True
        if ip.is_unspecified or ip.is_multicast or ip.is_reserved:
            raise ValueError('外部 NapCat 连接地址不能使用 0.0.0.0、组播或保留地址')
        if ip.is_private or ip.is_link_local:
            return str(ip), False
        raise ValueError('外部 NapCat 仅支持本机回环或局域网私有地址，请勿暴露到公网')
    labels = candidate.split('.')
    if any(not _LABEL_RE.fullmatch(label) for label in labels):
        raise ValueError('外部 NapCat 主机名格式无效')
    if len(labels) == 1 or labels[-1] in {'local', 'lan', 'internal', 'arpa', 'home'}:
        return candidate, False
    raise ValueError('外部 NapCat 仅支持本机回环、局域网 IP 或本地域名（如 localhost、*.local、*.internal）')


def validate_listen_host(value) -> str:
    if value is None or str(value).strip() == '':
        return DEFAULT_LISTEN_HOST
    if not isinstance(value, str):
        raise ValueError('插件监听地址格式无效')
    raw = _strip_brackets(value.strip()).lower()
    if not raw or len(raw) > 253 or any(c.isspace() for c in raw) or any(c in raw for c in ('/', '\\', '@', '\0')):
        raise ValueError('插件监听地址格式无效')
    if raw in {'0.0.0.0', '::', '127.0.0.1', '::1', 'localhost'}:
        return raw
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        raise ValueError('插件监听地址请填写 0.0.0.0、127.0.0.1、:: 或局域网 IP') from None
    if ip.is_loopback or ip.is_unspecified:
        return str(ip)
    if ip.is_multicast or ip.is_reserved or not (ip.is_private or ip.is_link_local):
        raise ValueError('插件监听地址仅支持 0.0.0.0、回环或局域网 IP')
    return str(ip)


def validate_port(value) -> int:
    if isinstance(value, bool):
        raise ValueError('端口必须是 1 到 65535 之间的整数')
    if isinstance(value, str):
        text = value.strip()
        if not text.isascii() or not text.isdigit():
            raise ValueError('端口必须是 1 到 65535 之间的整数')
        port = int(text)
    elif isinstance(value, int):
        port = value
    else:
        raise ValueError('端口必须是 1 到 65535 之间的整数')
    if not 1 <= port <= 65535:
        raise ValueError('端口必须是 1 到 65535 之间的整数')
    return port


def validate_token(value, *, allow_empty: bool = False) -> str:
    if value is None:
        if allow_empty:
            return ''
        raise ValueError('访问令牌必须是 64 位小写十六进制字符')
    if not isinstance(value, str):
        raise ValueError('访问令牌必须是 64 位小写十六进制字符')
    text = value.strip().lower()
    if not text and allow_empty:
        return ''
    if not _TOKEN_RE.fullmatch(text):
        raise ValueError('访问令牌必须是 64 位十六进制字符（0-9、a-f）')
    return text


def _normalize_container_prefix(value) -> str:
    if not isinstance(value, str):
        raise ValueError('容器内路径必须是字符串')
    raw = value.strip().strip('"').strip("'")
    if not raw or '\0' in raw or raw.startswith(('\\\\', '//')):
        raise ValueError('容器内路径必须是非网络共享的绝对路径')
    if raw.startswith('/'):
        pure = PurePosixPath(raw)
        if '..' in pure.parts:
            raise ValueError('容器内路径不能包含上级目录引用（..）')
        normalized = pure.as_posix().rstrip('/')
        if not normalized:
            raise ValueError('容器内路径不能直接映射根目录 /，请指定具体目录（如 /app/.config/QQ）')
        return normalized
    if _WIN_DRIVE_RE.match(raw):
        pure = PureWindowsPath(raw)
        if '..' in pure.parts:
            raise ValueError('容器内路径不能包含上级目录引用（..）')
        if len(pure.parts) <= 1:
            raise ValueError('容器内路径不能直接映射磁盘根目录，请指定具体目录')
        return str(pure).rstrip('\\/')
    raise ValueError('容器内路径必须是绝对路径（例如 /app/.config/QQ）')


def _normalize_host_prefix(value) -> str:
    if not isinstance(value, str):
        raise ValueError('宿主机路径必须是字符串')
    raw = value.strip().strip('"').strip("'")
    if not raw or '\0' in raw or raw.startswith(('\\\\', '//')):
        raise ValueError('宿主机路径必须是非网络共享的本机绝对路径')
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ValueError('宿主机路径必须是本机绝对路径')
    if '..' in path.parts:
        raise ValueError('宿主机路径不能包含上级目录引用（..）')
    return str(path)


def validate_media_mappings(items) -> list[dict[str, str]]:
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError('媒体目录映射必须是列表')
    if len(items) > MAX_MEDIA_MAPPINGS:
        raise ValueError(f'最多配置 {MAX_MEDIA_MAPPINGS} 条媒体目录映射')
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in items:
        if not isinstance(row, dict):
            raise ValueError('媒体目录映射项格式无效')
        raw_container = str(row.get('container') or '').strip()
        raw_host = str(row.get('host') or '').strip()
        if not raw_container and not raw_host:
            continue
        if not raw_container or not raw_host:
            raise ValueError('每条媒体目录映射需同时填写容器内路径与宿主机路径')
        container = _normalize_container_prefix(raw_container)
        host = _normalize_host_prefix(raw_host)
        key = container.casefold() if not container.startswith('/') else container
        if key in seen:
            raise ValueError(f'容器内路径映射重复：{container}')
        seen.add(key)
        result.append({'container': container, 'host': host})
    return result


def load_config(root: Path) -> dict:
    defaults = {
        'version': 1,
        'mode': default_mode(),
        'host': DEFAULT_EXTERNAL_HOST,
        'port': DEFAULT_EXTERNAL_PORT,
        'listenHost': DEFAULT_LISTEN_HOST,
        'token': '',
        'mediaMappings': [],
    }
    path = Path(root) / BRIDGE_FILE
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return defaults
    if not isinstance(saved, dict):
        return defaults
    mode = saved.get('mode')
    if mode not in MODES or (mode == 'managed' and not managed_supported()):
        mode = defaults['mode']
    try:
        host, _ = validate_host(saved.get('host', defaults['host']))
    except ValueError:
        host = defaults['host']
    try:
        port = validate_port(saved.get('port', defaults['port']))
    except ValueError:
        port = defaults['port']
    try:
        listen_host = validate_listen_host(saved.get('listenHost', defaults['listenHost']))
    except ValueError:
        listen_host = defaults['listenHost']
    try:
        token = validate_token(saved.get('token', ''), allow_empty=True)
    except ValueError:
        token = ''
    try:
        mappings = validate_media_mappings(saved.get('mediaMappings', []))
    except ValueError:
        mappings = []
    return {
        'version': 1,
        'mode': mode,
        'host': host,
        'port': port,
        'listenHost': listen_host,
        'token': token,
        'mediaMappings': mappings,
    }


def external_configured(root: Path) -> bool:
    cfg = load_config(root)
    return cfg['mode'] == 'external' and bool(_TOKEN_RE.fullmatch(cfg['token']))


def export_plugin_bundle(root: Path, cfg: dict | None = None) -> Path:
    from .runtime import atomic_json

    cfg = cfg if cfg is not None else load_config(root)
    if not _TOKEN_RE.fullmatch(cfg.get('token', '')):
        raise ValueError('请先生成或配置外部 NapCat 访问令牌')
    plugin_dir = Path(root) / EXTERNAL_PLUGIN_DIR
    plugin_dir.mkdir(parents=True, exist_ok=True)
    source_dir = Path(__file__).parent / 'plugin'
    for name in ('package.json', 'index.mjs'):
        source, target = source_dir / name, plugin_dir / name
        if not target.is_file() or source.read_bytes() != target.read_bytes():
            shutil.copy2(source, target)
    atomic_json(plugin_dir / 'bridge.json', {
        'token': cfg['token'],
        'host': cfg['listenHost'],
        'port': cfg['port'],
    })
    return plugin_dir


def save_config(root: Path, payload: dict) -> dict:
    from .runtime import atomic_json

    if not isinstance(payload, dict):
        raise ValueError('配置内容无效')
    current = load_config(root)
    mode = payload.get('mode', current['mode'])
    if mode not in MODES:
        raise ValueError('连接模式只能是 managed 或 external')
    if mode == 'managed' and not managed_supported():
        raise ValueError('托管启动仅支持 Windows，请使用外部 NapCat 桥接模式')

    host = current['host']
    port = current['port']
    listen_host = current['listenHost']
    token = current['token']
    mappings = current['mediaMappings']

    if mode == 'external':
        if 'host' in payload:
            host, _ = validate_host(payload.get('host'))
        else:
            host, _ = validate_host(host)
        if 'port' in payload:
            port = validate_port(payload.get('port'))
        else:
            port = validate_port(port)
        if 'listenHost' in payload:
            listen_host = validate_listen_host(payload.get('listenHost'))
        else:
            listen_host = validate_listen_host(listen_host)
        if 'mediaMappings' in payload:
            mappings = validate_media_mappings(payload.get('mediaMappings'))
        if payload.get('regenerateToken') is True:
            token = secrets.token_hex(32)
        elif 'token' in payload and str(payload.get('token') or '').strip():
            token = validate_token(payload.get('token'))
        elif not _TOKEN_RE.fullmatch(token):
            token = secrets.token_hex(32)

    saved = {
        'version': 1,
        'mode': mode,
        'host': host,
        'port': port,
        'listenHost': listen_host,
        'token': token,
        'mediaMappings': mappings,
    }
    atomic_json(Path(root) / BRIDGE_FILE, saved)
    if mode == 'external':
        export_plugin_bundle(Path(root), saved)
    return saved


def _format_base_url(host: str, port: int) -> str:
    if ':' in host and not host.startswith('['):
        return f'http://[{host}]:{port}'
    return f'http://{host}:{port}'


def client_target(root: Path) -> tuple[str, str]:
    """Return `(base_url, bearer_token)` for the active bridge mode."""
    root = Path(root)
    cfg = load_config(root)
    if cfg['mode'] == 'external':
        if not _TOKEN_RE.fullmatch(cfg['token']):
            raise ValueError('外部 NapCat 尚未配置访问令牌')
        return _format_base_url(cfg['host'], cfg['port']), cfg['token']
    connection = json.loads((root / 'connection.json').read_text(encoding='utf-8'))
    endpoint = json.loads((root / 'endpoint.json').read_text(encoding='utf-8'))
    port = endpoint['port']
    if type(port) is not int or not 1 <= port <= 65535 or endpoint.get('service') != 'groupreport-napcat':
        raise ValueError()
    return f'http://127.0.0.1:{port}', connection['token']


def media_mappings(root: Path) -> list[dict[str, str]]:
    cfg = load_config(root)
    if cfg['mode'] != 'external':
        return []
    return list(cfg['mediaMappings'])


def map_media_path(value, mappings) -> Path | None:
    """Translate a container/remote QQ media path to a bounded local host path."""
    if not mappings or not isinstance(value, str) or not value or '\0' in value or value.startswith(('\\\\', '//')):
        return None
    ordered = sorted(mappings, key=lambda row: len(row['container']), reverse=True)
    for row in ordered:
        container = row['container']
        host_dir = row['host']
        rel_parts = None
        if container.startswith('/'):
            if not value.startswith('/'):
                continue
            pure_value = PurePosixPath(value)
            if '..' in pure_value.parts:
                raise ValueError('图片路径包含非法目录跳转')
            pure_prefix = PurePosixPath(container)
            try:
                rel = pure_value.relative_to(pure_prefix)
            except ValueError:
                continue
            rel_parts = rel.parts
        else:
            if not _WIN_DRIVE_RE.match(value):
                continue
            pure_value = PureWindowsPath(value)
            if '..' in pure_value.parts:
                raise ValueError('图片路径包含非法目录跳转')
            pure_prefix = PureWindowsPath(container)
            val_parts = pure_value.parts
            pre_parts = pure_prefix.parts
            if (len(val_parts) < len(pre_parts)
                    or any(a.casefold() != b.casefold() for a, b in zip(val_parts, pre_parts))):
                continue
            rel_parts = val_parts[len(pre_parts):]
        if rel_parts is None:
            continue
        host_root = Path(host_dir).expanduser().resolve()
        candidate = host_root.joinpath(*rel_parts)
        if candidate.is_symlink():
            raise ValueError('拒绝读取指向映射目录外的符号链接图片')
        resolved = candidate.resolve()
        if resolved != host_root and host_root not in resolved.parents:
            raise ValueError('映射后的图片路径超出了允许的宿主机目录')
        return resolved
    return None


def _token_preview(token: str) -> str:
    if not token:
        return ''
    return f'{token[:6]}…{token[-4:]}'


def public_config(root: Path) -> dict:
    root = Path(root)
    cfg = load_config(root)
    _, is_loopback = validate_host(cfg['host'])
    plugin_dir = root / EXTERNAL_PLUGIN_DIR
    exported = all((plugin_dir / name).is_file() for name in ('package.json', 'index.mjs', 'bridge.json'))
    return {
        'mode': cfg['mode'],
        'managedSupported': managed_supported(),
        'host': cfg['host'],
        'port': cfg['port'],
        'listenHost': cfg['listenHost'],
        'isLoopback': is_loopback,
        'tokenConfigured': bool(_TOKEN_RE.fullmatch(cfg['token'])),
        'tokenPreview': _token_preview(cfg['token']),
        'mediaMappings': cfg['mediaMappings'],
        'pluginDir': str(plugin_dir),
        'pluginExported': exported,
    }


def plugin_setup_details(root: Path) -> dict:
    root = Path(root)
    cfg = load_config(root)
    if not _TOKEN_RE.fullmatch(cfg['token']):
        raise ValueError('请先保存外部 NapCat 配置以生成访问令牌')
    plugin_dir = export_plugin_bundle(root, cfg)
    media_mount = (
        ''.join(f'      - {row["host"]}:{row["container"]}\n' for row in cfg['mediaMappings'])
        if cfg['mediaMappings']
        else f'      # 可选：挂载容器 QQ 数据目录以直接读取本机原图缓存\n      # - ./qq-data:{DEFAULT_CONTAINER_MEDIA}\n'
    )
    compose = (
        'services:\n'
        '  napcat:\n'
        '    image: mlikiowa/napcat-docker:latest\n'
        '    ports:\n'
        f'      - "127.0.0.1:{cfg["port"]}:{cfg["port"]}"\n'
        '      - "127.0.0.1:6099:6099"\n'
        '    volumes:\n'
        f'      - {plugin_dir}:/app/napcat/plugins/napcat-plugin-groupreport:ro\n'
        f'{media_mount}'
    )
    return {
        'pluginDir': str(plugin_dir),
        'bridgeJson': {
            'token': cfg['token'],
            'host': cfg['listenHost'],
            'port': cfg['port'],
        },
        'envVars': {
            'GROUPRECAP_NAPCAT_HOST': cfg['listenHost'],
            'GROUPRECAP_NAPCAT_PORT': str(cfg['port']),
            'GROUPRECAP_NAPCAT_TOKEN': cfg['token'],
        },
        'dockerComposeExample': compose,
    }
