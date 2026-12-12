# -*- coding: utf-8 -*-
"""Explicit static file MIME mapping independent of the OS registry."""

from __future__ import annotations

import mimetypes
from pathlib import Path

#: Explicit suffix -> MIME table covering all web UI and report template assets.
#: Windows Python's mimetypes module reads HKCR from the registry, where third-party
#: developer tools may override ".js" to "text/plain" and break ES modules.
EXPLICIT_MEDIA_TYPES: dict[str, str] = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".cjs": "text/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".htm": "text/html",
    ".json": "application/json",
    ".map": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".avif": "image/avif",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".wasm": "application/wasm",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".xml": "application/xml",
}


def media_type_for_path(path: Path | str, *, default: str = "application/octet-stream") -> str:
    """Return an explicit MIME type for known extensions, falling back to mimetypes."""
    target = Path(path)
    explicit = EXPLICIT_MEDIA_TYPES.get(target.suffix.lower())
    if explicit is not None:
        return explicit
    return mimetypes.guess_type(target.name, strict=False)[0] or default
