"""Read public application releases after a user requests an update check."""

from __future__ import annotations

import httpx

from .. import __version__
from ..versioning import parse_release_version

_REPOSITORY = "ZiHuixi/GroupRecap"
_RELEASES_API = f"https://api.github.com/repos/{_REPOSITORY}/releases"
RELEASES_PAGE = f"https://github.com/{_REPOSITORY}/releases"
_HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "GroupRecap"}


class UpdateCheckError(RuntimeError):
    pass


def check_for_update(current: str = __version__, *, transport: httpx.BaseTransport | None = None) -> dict:
    installed = parse_release_version(current)
    if installed is None:
        raise UpdateCheckError("无法识别当前应用版本")

    latest = None
    release = None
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
                        release = {
                            "version": version_text,
                            "url": f"{RELEASES_PAGE}/tag/{tag}",
                            "prerelease": prerelease,
                        }
                if "next" not in response.links:
                    break
                page += 1
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 429 or error.response.headers.get("x-ratelimit-remaining") == "0":
            raise UpdateCheckError("GitHub 更新查询已达频率上限，请稍后重试") from error
        if error.response.status_code == 403:
            raise UpdateCheckError("GitHub 暂时拒绝了更新请求，请稍后重试") from error
        raise UpdateCheckError("GitHub 发布列表暂时不可用，请稍后重试") from error
    except httpx.RequestError as error:
        raise UpdateCheckError("无法连接 GitHub，请检查网络后重试") from error
    except ValueError as error:
        raise UpdateCheckError("无法读取 GitHub 发布列表，请稍后重试") from error

    return {"available": latest is not None and latest > installed, "latest": release}
