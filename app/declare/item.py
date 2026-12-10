"""Immutable catalog types, independent of computation and application startup."""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from ..providers.capabilities import validate_capabilities

PRIMITIVES = ("rank", "pairs", "dist", "person", "stat", "record", "series", "compare", "meta", "graph", "cloud", "calendar")
SUBJECTS = ("person", "group")
GRADES = ("一档", "二档", "三档")


@dataclass(frozen=True, slots=True)
class OutputDecl:
    subject: str
    prim: str
    schema: str
    schemaRevision: int = 1
    format: Mapping[str, Any] = field(default_factory=dict)
    rule: Mapping[str, Any] = field(default_factory=dict)
    enabledWhen: str = ""

    def __post_init__(self):
        if self.subject not in SUBJECTS or self.prim not in PRIMITIVES:
            raise ValueError("Invalid output subject or primitive")
        if not self.schema or self.schemaRevision < 1:
            raise ValueError("An output requires a schema and a positive revision")
        object.__setattr__(self, "format", MappingProxyType(dict(self.format)))
        object.__setattr__(self, "rule", MappingProxyType(dict(self.rule)))


@dataclass(frozen=True, slots=True)
class ItemDecl:
    id: str
    name: str
    desc: str
    domain: str
    grade: str
    cost: str
    outputs: Mapping[str, OutputDecl]
    layer: str = "stats"
    sources: tuple[str, ...] = ()
    params: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    computeRevision: int = 1

    def __post_init__(self):
        if not self.id.startswith(self.domain + ".") or self.grade not in GRADES:
            raise ValueError("Invalid insight identity or grade")
        if "main" not in self.outputs or self.computeRevision < 1:
            raise ValueError("An insight requires main and a positive compute revision")
        validate_capabilities(self.requires)
        validate_capabilities(self.optional)
        object.__setattr__(self, "outputs", MappingProxyType(dict(self.outputs)))


@dataclass(frozen=True, slots=True)
class SourceRef:
    itemId: str
    outputId: str = "main"

    def as_dict(self) -> dict[str, str]:
        return {"itemId": self.itemId, "outputId": self.outputId}
