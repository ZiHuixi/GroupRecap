"""Atomic immutable snapshot storage, independent of view and calculation code."""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}\Z")


def analysis_path(root: Path, analysis_id: str) -> Path:
    if not isinstance(analysis_id, str) or not _ID.fullmatch(analysis_id):
        raise ValueError("Invalid analysis identity")
    root = Path(root).resolve()
    path = root / (analysis_id + ".json")
    if path.resolve().parent != root:
        raise ValueError("Analysis path escapes its store")
    return path


def read(root: Path, analysis_id: str):
    with analysis_path(root, analysis_id).open(encoding="utf-8") as handle:
        return json.load(handle)


def publish(root: Path, analysis: dict):
    # Validation belongs to the caller. The storage layer has no business imports.
    path = analysis_path(root, analysis["analysisId"])
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError("An analysis snapshot cannot be overwritten")
    payload = json.dumps(analysis, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".analysis-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        # A hard-link publishes atomically without replacing a concurrently
        # published snapshot. Both paths are in the same filesystem.
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise
        except OSError:
            if os.name != "nt":
                raise
            # Portable Windows installs may live on FAT/exFAT, which do not
            # support hard links. Windows rename is atomic and refuses an
            # existing destination, preserving snapshot immutability.
            os.rename(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path
