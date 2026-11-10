"""Atomic mutable plan storage; no calculation or rendering dependencies."""
import json
import os
import tempfile
from pathlib import Path

from .analysis_store import analysis_path


def _invalid_constant(_value):
    raise ValueError("Plan contains a non-finite number")


def read(root, analysis_id):
    path = analysis_path(root, analysis_id)
    try:
        with path.open(encoding="utf-8") as handle:
            plan = json.load(handle, parse_constant=_invalid_constant)
    except FileNotFoundError:
        return None
    if not isinstance(plan, dict):
        raise ValueError("Saved plan must be an object")
    return plan


def write(root, analysis_id, plan):
    path = analysis_path(root, analysis_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(plan, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".plan-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def remove(root, analysis_id):
    path = analysis_path(root, analysis_id)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True
