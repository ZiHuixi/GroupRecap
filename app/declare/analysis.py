"""Analysis data contract and deterministic value validation."""
from __future__ import annotations

import hashlib
import json
import math
import re
from .schemas import supports, validate_measure
from .avatars import REMOTE_AVATAR
from typing import Any, Literal, TypedDict



class Cell(TypedDict, total=False):
    v: float
    n: int
    minN: int
    state: Literal["ok", "insufficient", "not_applicable"]
    reasonCode: str
    d: str
    x: dict[str, Any]


class Measure(TypedDict, total=False):
    subject: str
    rows: dict[str, Cell]
    facts: dict[str, Any]
    edges: list[dict[str, Any]]
    detail: list[dict[str, Any]]


class ItemResult(TypedDict, total=False):
    status: Literal["ok", "skipped", "failed"]
    computeRevision: int
    outputRevisions: dict[str, int]
    outputStates: dict[str, dict[str, str]]
    signature: str
    reasonCode: str


class Analysis(TypedDict, total=False):
    analysisId: str
    createdAt: str
    addressing: str
    privacy: dict
    provenance: dict
    params: dict[str, dict]
    group: dict
    roster: list[dict]
    results: dict[str, ItemResult]
    measures: dict[str, dict[str, Measure]]


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def validate_json(value: Any, *, depth: int = 0) -> None:
    if depth > 24:
        raise ValueError("Fact nesting exceeds 24 levels")
    kind = type(value)
    if kind in (str, int, bool, type(None)) or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Facts must contain finite numbers")
        return
    if isinstance(value, list):
        if len(value) > 100000:
            raise ValueError("Fact list exceeds schema storage limit")
        for item in value:
            validate_json(item, depth=depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("Fact object keys must be strings")
            validate_json(item, depth=depth + 1)
    else:
        raise ValueError("Fact is not JSON serializable")


_CELL_FIELDS = frozenset({"v", "n", "minN", "state", "reasonCode", "d", "x"})


def validate_cell(cell: dict) -> None:
    _validate_cell_fields(cell)
    validate_json(cell)


def _validate_cell_fields(cell: dict) -> None:
    if not isinstance(cell, dict) or not cell or not cell.keys() <= _CELL_FIELDS:
        raise ValueError("Invalid cell fields")
    if "v" in cell and (isinstance(cell["v"], bool) or not isinstance(cell["v"], (int, float)) or not math.isfinite(cell["v"])):
        raise ValueError("v must be a finite number")
    for key in ("n", "minN"):
        if key in cell and (type(cell[key]) is not int or cell[key] < 0):
            raise ValueError(key + " must be a nonnegative integer")
    if "d" in cell and not isinstance(cell["d"], str):
        raise ValueError("d must be text")
    if "x" in cell and not isinstance(cell["x"], dict):
        raise ValueError("x must be an object")
    if cell.get("state", "ok") not in ("ok", "insufficient", "not_applicable"):
        raise ValueError("Unknown cell state")
    if cell.get("state") == "insufficient" and ("v" in cell or "n" not in cell or "minN" not in cell or cell["n"] >= cell["minN"]):
        raise ValueError("Insufficient cells require n < minN and no v")


def validate_analysis(analysis: dict, *, catalog=None) -> None:
    from .registry import ITEMS_BY_ID
    catalog = ITEMS_BY_ID if catalog is None else catalog
    if not isinstance(analysis, dict) or "version" in analysis:
        raise ValueError("Invalid analysis contract")
    if not isinstance(analysis.get("analysisId"), str) or not analysis["analysisId"]:
        raise ValueError("Analysis identity is required")
    roster = analysis.get("roster")
    if not isinstance(roster, list):
        raise ValueError("Analysis requires a roster")
    if any(not isinstance(row, dict) or not isinstance(row.get("pid"), str) or not row["pid"] for row in roster):
        raise ValueError("Invalid roster identity")
    people = {row["pid"] for row in roster}
    if len(people) != len(roster):
        raise ValueError("Duplicate roster identity")
    for row in roster:
        if "avatarUrl" in row:
            if (not isinstance(row["avatarUrl"], str) or not REMOTE_AVATAR.fullmatch(row["avatarUrl"])
                    or row.get("avatarRef") or analysis.get("addressing") != "uin"
                    or "uin" in analysis.get("privacy", {}).get("hide", [])):
                raise ValueError("Invalid remote avatar address")
        if "avatarRef" in row and (not isinstance(row["avatarRef"], str) or not re.fullmatch(r"[a-f0-9]{64}", row["avatarRef"])):
            raise ValueError("Invalid avatar resource identity")
    group = analysis.get("group")
    if isinstance(group, dict) and "avatarRef" in group:
        if not isinstance(group["avatarRef"], str) or not re.fullmatch(r"[a-f0-9]{64}", group["avatarRef"]):
            raise ValueError("Invalid group avatar resource identity")
        if "avatar" in analysis.get("privacy", {}).get("hide", []):
            raise ValueError("Hidden avatars must not contain resource references")
    if "avatar" in analysis.get("privacy", {}).get("hide", []) and any("avatarRef" in row or "avatarUrl" in row for row in roster):
        raise ValueError("Hidden avatars must not contain resource references")
    for field in ("measures", "results", "params"):
        if not isinstance(analysis.get(field, {}), dict):
            raise ValueError("Analysis requires object fields")
    for item_id, result in analysis.get("results", {}).items():
        if item_id not in catalog or not isinstance(result, dict) or result.get("status") not in ("ok", "skipped", "failed"):
            raise ValueError("Invalid item result state")
        if not isinstance(result.get("outputRevisions", {}), dict) or not isinstance(result.get("outputStates", {}), dict):
            raise ValueError("Invalid item output state")
        for state in result.get("outputStates", {}).values():
            if not isinstance(state, dict) or state.get("status") != "skipped" or not isinstance(state.get("reasonCode"), str):
                raise ValueError("Invalid conditional output state")
    for item_id, outputs in analysis.get("measures", {}).items():
        result = analysis.get("results", {}).get(item_id)
        if not result or result.get("status") != "ok":
            raise ValueError("Facts require a successful item result")
        item = catalog.get(item_id)
        if item is None:
            raise ValueError("Unknown stored item")
        declarations = item.outputs
        if not isinstance(outputs, dict) or set(outputs) - set(declarations):
            raise ValueError("Unknown stored output")
        if set(result.get("outputStates", {})) - set(declarations):
            raise ValueError("Unknown output state")
        if set(result.get("outputRevisions", {})) != set(declarations):
            raise ValueError("Missing or unknown output revision")
        for output_id, output in declarations.items():
            skipped = result.get("outputStates", {}).get(output_id, {}).get("status") == "skipped"
            if skipped and output.enabledWhen:
                if output_id in outputs:
                    raise ValueError("Skipped output must not contain facts")
                continue
            if skipped:
                raise ValueError("Required output cannot be skipped")
            measure = outputs.get(output_id)
            if not isinstance(measure, dict) or measure.get("subject") != output.subject:
                raise ValueError("Missing or mismatched output")
            if set(measure) - {"subject", "rows", "facts", "edges", "detail"} or not isinstance(measure.get("rows"), dict) or not isinstance(measure.get("facts", {}), dict):
                raise ValueError("Invalid measurement fields")
            if not isinstance(measure.get("edges", []), list) or not isinstance(measure.get("detail", []), list):
                raise ValueError("Invalid measurement collections")
            revision = result.get("outputRevisions", {}).get(output_id)
            if not supports(output, revision):
                raise ValueError("Unsupported output schema revision")
            for key, cell in measure.get("rows", {}).items():
                if not isinstance(key, str) or not key or output.subject == "person" and key not in people:
                    raise ValueError("Invalid output row identity")
                _validate_cell_fields(cell)
            for edge in measure.get("edges", []):
                if not isinstance(edge, dict) or set(edge) - {"key", "source", "target", "v", "x"} or not all(isinstance(edge.get(key), str) and edge[key] for key in ("key", "source", "target")):
                    raise ValueError("Invalid graph edge")
                if output.prim != "graph":
                    raise ValueError("Non-graph output cannot have edges")
                if edge.get("source") not in measure["rows"] or edge.get("target") not in measure["rows"]:
                    raise ValueError("Missing graph endpoint")
                if "v" in edge:
                    _validate_cell_fields({"v": edge["v"]})
                if "x" in edge and not isinstance(edge["x"], dict):
                    raise ValueError("Invalid graph edge extras")
            if len({edge["key"] for edge in measure.get("edges", [])}) != len(measure.get("edges", [])):
                raise ValueError("Duplicate graph edge key")
            for detail in measure.get("detail", []):
                if not isinstance(detail, dict) or set(detail) != {"key", "cell"} or not isinstance(detail["key"], str) or not detail["key"]:
                    raise ValueError("Invalid detail row")
                _validate_cell_fields(detail["cell"])
            if len({row["key"] for row in measure.get("detail", [])}) != len(measure.get("detail", [])):
                raise ValueError("Duplicate detail key")
            validate_measure(output, measure, people, revision=revision)
    for item_id, result in analysis.get("results", {}).items():
        if result.get("status") == "ok" and item_id not in analysis.get("measures", {}):
            raise ValueError("Successful item has no outputs")
    validate_json(analysis)
