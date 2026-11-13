"""Bounded discovery of local QQ data, QCE raw caches and live bridges.

Only known application locations and explicit search roots are visited. There is
no recursive whole-drive scan, and this module never writes QQ/QCE settings.
"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from itertools import islice
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import httpx

from .qce import Bridge


def documents_dir(home):
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                return Path(os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0]))
        except OSError:
            pass
    return home / "Documents"


def fixed_drives():
    if os.name != "nt":
        return []
    import ctypes

    api = ctypes.windll.kernel32
    mask = api.GetLogicalDrives()
    return [Path(chr(65 + i) + ":/") for i in range(26)
            if mask & (1 << i) and api.GetDriveTypeW(chr(65 + i) + ":\\") == 3]


def process_locations():
    """Executable locations only; never collect process arguments or secrets."""
    try:
        if os.name == "nt":
            # Static command, no user strings interpolated. Hide the helper console.
            result = subprocess.run([
                "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='QQ.exe' OR Name='qce-server.exe' OR Name='napcat.exe'\" | Select-Object -ExpandProperty ExecutablePath"
            ], capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
            paths = result.stdout.decode("utf-8", errors="replace").splitlines()
            # PowerShell's redirected output encoding follows the system codepage.
            if not any(Path(p.strip()).is_file() for p in paths):
                paths = result.stdout.decode("mbcs", errors="replace").splitlines()
        elif sys.platform.startswith("linux"):
            paths = []
            for process in Path("/proc").iterdir():
                if process.name.isdigit():
                    try:
                        exe = (process / "exe").resolve(strict=True)
                        if exe.name.lower() in {"qq", "qce-server", "napcat"}:
                            paths.append(str(exe))
                    except OSError:
                        continue
        else:
            result = subprocess.run(["ps", "-axo", "comm="], capture_output=True, timeout=3)
            paths = [p for p in result.stdout.decode(errors="replace").splitlines()
                     if Path(p).name.lower() in {"qq", "qce-server", "napcat"}]
        return list(dict.fromkeys(Path(p.strip()).parent for p in paths if p.strip()))
    except (OSError, subprocess.SubprocessError):
        return []


def installed_locations():
    """Known Windows app registration, including QQ when it is not running."""
    if os.name != "nt":
        return []
    import winreg

    result = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for flag in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\QQ.exe",
                                    0, winreg.KEY_READ | flag) as key:
                    value = winreg.QueryValueEx(key, "")[0]
                    if isinstance(value, str) and value:
                        result.append(Path(os.path.expandvars(value.strip('"'))).parent)
            except OSError:
                continue
    return list(dict.fromkeys(result))


def _children(path):
    try:
        return sorted(islice(path.iterdir(), 2000), key=lambda p: p.name.casefold())
    except OSError:
        return []


def valid_raw_cache(path):
    try:
        if not path.is_file():
            return False
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.2)) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
            return {"id", "raw"} <= columns
    except (OSError, sqlite3.Error):
        return False


def _read(path, limit=131072):
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - limit))
            return stream.read(limit).decode("utf-8-sig", errors="replace")
    except OSError:
        return ""


def locate(config, *, home=None, documents=None, drives=None, process_dirs=None, probe=True):
    home = Path(home) if home is not None else Path.home()
    documents = Path(documents) if documents is not None else documents_dir(home)
    drives = fixed_drives() if drives is None else drives
    process_dirs = process_locations() + installed_locations() if process_dirs is None else process_dirs
    queue, seen, caches, raw, logs = deque(), set(), {}, {}, []
    issues = []
    deadline = time.monotonic() + 5

    def add(path, reason, depth=0):
        path = Path(path).expanduser()
        token = os.path.normcase(str(path.absolute()))
        if token not in seen:
            seen.add(token)
            queue.append((path, reason, depth))

    def found(path, reason, label):
        if not path.is_dir():
            return
        token = os.path.normcase(str(path.resolve()))
        parts = path.parts
        account = next((p for p in reversed(parts) if re.fullmatch(r"[1-9]\d{4,12}", p)), "")
        caches[token] = dict(path=str(path.resolve()), reason=reason, label=label, account=account)

    for name in config["cacheRoots"]:
        path = Path(name).expanduser()
        if path.is_dir():
            found(path, "已配置", "自选图片目录")
            # Discover sibling QCE metadata without walking arbitrary ancestors.
            add(path, "已配置目录附近")
        else:
            issues.append(dict(path=name, message="已配置的图片目录不存在或不可访问"))
    if config["rawCache"]:
        path = Path(config["rawCache"]).expanduser()
        if valid_raw_cache(path):
            raw[str(path.resolve())] = dict(path=str(path.resolve()), reason="已配置")
            add(path.parent, "已配置原始消息缓存附近")
        else:
            issues.append(dict(path=str(path), message="原始消息缓存不可用或不含QCE消息结构"))
    for root in config.get("searchRoots", []):
        path = Path(root).expanduser()
        if path.is_dir():
            add(path, "自选查找位置")
        else:
            issues.append(dict(path=str(path), message="自选查找位置不存在或不可访问"))
    for root in [documents / "Tencent Files", documents / "QQChatExporter",
                 home / ".qq-chat-exporter", home / ".config" / "QQ",
                 home / "Library" / "Containers" / "com.tencent.qq" / "Data" / "Library" / "Application Support" / "QQ"]:
        add(root, "系统用户目录")
    if os.name == "nt":
        for variable in ("APPDATA", "LOCALAPPDATA"):
            if os.environ.get(variable):
                add(Path(os.environ[variable]) / "Tencent" / "QQ", "系统应用数据目录")
        for variable in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(variable):
                add(Path(os.environ[variable]) / "Tencent" / "QQ", "常见QQ安装位置")
    for drive in drives:
        for name in ("Tencent Files", "QQ", "QQNT", "NapCat", "QQChatExporter"):
            add(Path(drive) / name, "磁盘根目录的常见位置")
    for directory in process_dirs:
        path = Path(directory)
        for root in (path, path.parent, path.parent.parent):
            add(root, "正在运行的QQ/QCE所在位置")

    visited = 0
    while queue and visited < 1500 and time.monotonic() < deadline:
        path, reason, depth = queue.popleft()
        if not path.is_dir() or path.is_symlink():
            continue
        visited += 1
        lower = path.name.casefold()
        if lower in {"nt_data", "emoji", "pic", "emoji-recv", "image", "images", "original", "ori"}:
            found(path, reason, "QQ/QCE图片目录")
            # The selected-key index handles contents later; don't enumerate pictures now.
            continue
        if lower == "resources":
            for name in ("image", "images"):
                found(path / name, reason, "QCE已下载图片")
        for name in ("config.json", "user-config.json"):
            candidate = path / name
            # Only interpret QCE configuration, never arbitrary app JSON.
            if ".qq-chat-exporter" in str(path) or "qq-chat-exporter" == lower:
                try:
                    value = json.loads(_read(candidate))
                    for field in ("outputRootDir", "customOutputDir"):
                        if isinstance(value.get(field), str) and value[field]:
                            add(value[field], "QCE配置的导出目录")
                except (ValueError, AttributeError):
                    pass
        for candidate in (path / "GlobalPath.ini", path / "UserDataSavePath.ini"):
            text = _read(candidate)
            for match in re.finditer(r"(?im)^\s*(?:UserDataSavePath|UserDataPath|DataPath)\s*=\s*(.+)$", text):
                add(os.path.expandvars(match[1].strip().strip('"')), "QQ配置的数据目录")
        for child in _children(path):
            if child.is_file():
                if child.name == "download-cache.sqlite3" and valid_raw_cache(child):
                    raw[str(child.resolve())] = dict(path=str(child.resolve()), reason=reason)
                elif child.name == "qce-runtime.log":
                    logs.append(child)
                continue
            name = child.name.casefold()
            app_folder = (name in {"tencent files", "qq", "qqnt", "nt_qq", "nt_data", "napcat",
                                  "plugins", "qq-chat-exporter", ".qq-chat-exporter", "resources",
                                  "image", "images", "exports", "scheduled-exports", "logs",
                                  "all users", "global", "data", "database", "accounts", "qqchatexporter",
                                  "app", "liteloader", "liteloaderqqnt"}
                          or bool(re.fullmatch(r"\d{5,13}", name)))
            # Export sets contain group-named folders and their sidecar databases.
            export_folder = lower in {"exports", "scheduled-exports", "qqchatexporter"} or name.startswith("group_")
            if depth < 9 and (app_folder or export_folder):
                add(child, reason, depth + 1)
    # Keep specific roots for suffix relocation; the image index deduplicates traversal.
    roots = sorted(caches.values(), key=lambda r: r["path"])
    endpoints = dict.fromkeys([config["bridgeUrl"], "http://127.0.0.1:40654"])
    for log in logs[:12]:
        ports = re.findall(r"bridge ready on port (\d+)", _read(log))
        for port in ports[-2:]:
            if 0 < int(port) < 65536:
                endpoints[f"http://127.0.0.1:{port}"] = None

    def check(url):
        bridge = None
        try:
            bridge = Bridge(url, timeout=1)
            return dict(url=url, **bridge.health())
        except (OSError, ValueError, TypeError, httpx.HTTPError):
            # Errors from local HTTP and malformed/non-QCE services are not user data.
            return dict(url=url, connected=False)
        finally:
            if bridge is not None:
                bridge.close()

    bridges = []
    if probe:
        with ThreadPoolExecutor(max_workers=4) as pool:
            bridges = list(pool.map(check, list(endpoints)[:8]))
    return dict(cacheRoots=roots, rawCaches=list(raw.values()), bridges=bridges,
                issues=issues, limited=bool(queue), visited=visited,
                message="仅检查应用常见位置、运行位置和自选位置；自定义路径或其他用户的数据可手动补充。")
