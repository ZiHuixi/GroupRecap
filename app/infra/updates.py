"""Check public GroupRecap releases and cache the result locally."""

from __future__ import annotations

import json
import re
import threading
import time

import httpx

from .. import __version__
from ..versioning import parse_release_version

_REPOSITORY = "ZiHuixi/GroupRecap"
_RELEASES_API = f"https://api.github.com/repos/{_REPOSITORY}/releases"
RELEASES_PAGE = f"https://github.com/{_REPOSITORY}/releases"
_HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "GroupRecap"}
RELEASE_INDEX_NAME = "grouprecap-versions.json"
AUTO_CHECK_INTERVAL = 24 * 60 * 60
_MAX_INDEX_BYTES = 64 * 1024
_TEMPLATE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


class UpdateCheckError(RuntimeError):
    def __init__(self, message, *, evidence=None):
        super().__init__(message)
        self.evidence = dict(evidence) if evidence else {}


def check_for_update(current: str = __version__, *, transport: httpx.BaseTransport | None = None) -> dict:
    installed = parse_release_version(current)
    if installed is None:
        raise UpdateCheckError("无法识别当前应用版本")

    latest = None
    release = None
    index_tag = None
    release_index = None
    try:
        with httpx.Client(headers=_HEADERS, timeout=5, transport=transport) as client:
            page = 1
            while True:
                response = client.get(_RELEASES_API, params={"per_page": 100, "page": page})
                response.raise_for_status()
                rows = response.json()
                if not isinstance(rows, list):
                    raise ValueError("unexpected releases response")
                for row in rows:
                    if not isinstance(row, dict) or row.get("draft") is not False:
                        continue
                    tag = row.get("tag_name")
                    if not isinstance(tag, str):
                        continue
                    version_text = tag.removeprefix("v")
                    version = parse_release_version(version_text)
                    if version is None:
                        continue
                    prerelease = version.is_prerelease or row.get("prerelease") is True
                    if prerelease and not installed.is_prerelease:
                        continue
                    if latest is None or version > latest:
                        latest = version
                        assets = row.get("assets", [])
                        index_tag = tag if isinstance(assets, list) and any(
                            isinstance(asset, dict) and asset.get("name") == RELEASE_INDEX_NAME for asset in assets
                        ) else None
                        release = {
                            "version": version_text,
                            "url": f"{RELEASES_PAGE}/tag/{tag}",
                            "prerelease": prerelease,
                        }
                if "next" not in response.links:
                    break
                page += 1
            if index_tag and release:
                release_index = _read_index(client, index_tag, release["version"])
    except httpx.HTTPStatusError as error:
        ev = {'subReason': 'update_http_error', 'failureStage': 'update_check',
              'providerHttpStatus': error.response.status_code}
        if error.response.status_code == 429 or error.response.headers.get("x-ratelimit-remaining") == "0":
            raise UpdateCheckError("GitHub 更新查询已达频率上限，请稍后重试", evidence=ev) from error
        if error.response.status_code == 403:
            raise UpdateCheckError("GitHub 暂时拒绝了更新请求，请稍后重试", evidence=ev) from error
        raise UpdateCheckError("GitHub 发布列表暂时不可用，请稍后重试", evidence=ev) from error
    except httpx.RequestError as error:
        from .diagnostics import error_evidence, merge_evidence
        raise UpdateCheckError(
            "无法连接 GitHub，请检查网络后重试",
            evidence=merge_evidence({'subReason': 'update_network_error', 'failureStage': 'update_check'},
                                    error_evidence(error)),
        ) from error
    except ValueError as error:
        from .diagnostics import error_evidence, merge_evidence
        raise UpdateCheckError(
            "无法读取 GitHub 发布列表，请稍后重试",
            evidence=merge_evidence({'subReason': 'update_manifest_invalid', 'failureStage': 'update_check'},
                                    error_evidence(error)),
        ) from error

    result = {"available": latest is not None and latest > installed, "latest": release}
    if release_index is not None:
        result["templateVersions"] = release_index['templates']
        package = release_index.get('windows')
        if package is not None:
            result['windows'] = package
    return result


def _read_index(client, tag, version):
    url = f"{RELEASES_PAGE}/download/{tag}/{RELEASE_INDEX_NAME}"
    data = bytearray()
    with client.stream("GET", url, follow_redirects=True) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes(chunk_size=4096):
            data.extend(chunk)
            if len(data) > _MAX_INDEX_BYTES:
                raise UpdateCheckError("发布版本清单超出大小限制")
    try:
        doc = json.loads(data)
        if (not isinstance(doc, dict) or type(doc.get("schema")) is not int or doc["schema"] != 1
                or doc.get("appVersion") != version or not isinstance(doc.get("templates"), dict)):
            raise ValueError
        templates = doc["templates"]
        if any(not _TEMPLATE_ID.fullmatch(key) or parse_release_version(value) is None
               for key, value in templates.items()):
            raise ValueError
    except (ValueError, UnicodeError) as error:
        from .diagnostics import error_evidence, merge_evidence
        raise UpdateCheckError(
            "无法读取发布版本清单",
            evidence=merge_evidence({'subReason': 'update_manifest_invalid', 'failureStage': 'update_check'},
                                    error_evidence(error)),
        ) from None
    return doc


class UpdateStatus:
    def __init__(self, database, *, current=__version__):
        self.database = database
        self.version = current
        self.current = parse_release_version(current)
        self.cache_key = "updates.preview" if self.current.is_prerelease else "updates.stable"
        self._lock = threading.Lock()
        self._timer = None

    def _cached(self):
        return self.database.get_setting(self.cache_key, {})

    def _due(self, cache):
        attempted = cache.get("attemptedAt")
        return attempted is None or not 0 <= time.time() - attempted < AUTO_CHECK_INTERVAL

    def schedule(self, delay=3):
        if not self._due(self._cached()):
            return
        self._timer = threading.Timer(delay, self._automatic)
        self._timer.daemon = True
        self._timer.start()

    def close(self):
        if self._timer is not None:
            self._timer.cancel()

    def _automatic(self):
        try:
            self.refresh(automatic=True)
        except UpdateCheckError:
            pass

    def refresh(self, *, automatic=False):
        before = self._cached().get("attemptedAt")
        with self._lock:
            cache = self._cached()
            if (automatic and not self._due(cache)) or cache.get("attemptedAt") != before:
                return
            try:
                result = check_for_update(self.version)
            except UpdateCheckError as error:
                self.database.set_setting(self.cache_key, {**cache, "attemptedAt": time.time(), "error": str(error)})
                raise
            now = time.time()
            self.database.set_setting(self.cache_key, {"attemptedAt": now, "checkedAt": now, "result": result})

    def available_package(self):
        result = self._cached().get('result', {})
        latest = result.get('latest')
        if latest and parse_release_version(latest['version']) > self.current:
            package = result.get('windows')
            if package is not None:
                return latest, package
        return None

    def snapshot(self, installed_templates):
        checking = self._lock.locked() or bool(self._timer and self._timer.is_alive())
        cache = self._cached()
        result = cache.get("result", {})
        latest = result.get("latest")
        template_updates = {}
        published = result.get("templateVersions")
        if latest and published:
            for row in installed_templates():
                candidate = published.get(row["id"])
                if candidate and parse_release_version(candidate) > parse_release_version(row["version"]):
                    template_updates[row["id"]] = {"version": candidate, "url": latest["url"]}
        return {
            "available": bool(latest and parse_release_version(latest["version"]) > self.current),
            "latest": latest,
            "templates": template_updates,
            "templateIndexAvailable": published is not None,
            "attemptedAt": cache.get("attemptedAt"),
            "checkedAt": cache.get("checkedAt"),
            "error": cache.get("error", ""),
            "checking": checking,
        }
