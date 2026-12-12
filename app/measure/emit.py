"""Validated, transactional writer for an insight's named outputs."""
from __future__ import annotations

from copy import deepcopy

from ..declare.analysis import validate_cell, validate_json
from ..declare.schemas import validate_measure


class Emit:
    def __init__(self, item, roster):
        self.item = item
        self.roster = frozenset(row["pid"] if isinstance(row, dict) else row for row in roster)
        self._measures = {key: {"subject": out.subject, "rows": {}} for key, out in item.outputs.items()}
        self._skipped = {}
        self._edge_keys = {key:set() for key in item.outputs}
        self._detail_keys = {key:set() for key in item.outputs}

    def _output(self, output_id):
        if output_id not in self._measures or output_id in self._skipped:
            raise ValueError("Unknown or skipped output: " + output_id)
        return self._measures[output_id]

    def _row(self, subject, output_id, key, cell):
        measure = self._output(output_id)
        if measure["subject"] != subject:
            raise ValueError("Output subject does not match declaration")
        if not isinstance(key, str) or not key or (subject == "person" and key not in self.roster):
            raise ValueError("Invalid output row key")
        if key in measure["rows"]:
            raise ValueError("Duplicate output row: " + key)
        validate_cell(cell)
        measure["rows"][key] = deepcopy(cell)

    def person(self, output_id, pid, **cell):
        self._row("person", output_id, pid, cell)

    def group(self, output_id, key, **cell):
        self._row("group", output_id, key, cell)

    def facts(self, output_id, **facts):
        measure = self._output(output_id)
        duplicate = set(facts) & set(measure.get("facts", {}))
        if duplicate:
            raise ValueError("Duplicate fact fields")
        validate_json(facts)
        measure.setdefault("facts", {}).update(deepcopy(facts))

    def edge(self, output_id, key, source, target, *, v=None, x=None):
        if self.item.outputs[output_id].prim != "graph":
            raise ValueError("Edges require a graph output")
        edge = {"key": key, "source": source, "target": target}
        if not all(isinstance(value, str) and value for value in edge.values()):
            raise ValueError("Edges require stable keys and endpoints")
        if v is not None:
            validate_cell({"v": v})
            edge["v"] = v
        if x is not None:
            validate_json(x)
            edge["x"] = deepcopy(x)
        edges = self._output(output_id).setdefault("edges", [])
        if key in self._edge_keys[output_id]:
            raise ValueError("Duplicate edge key")
        self._edge_keys[output_id].add(key)
        edges.append(edge)

    def detail(self, output_id, key, **cell):
        if not isinstance(key, str) or not key:
            raise ValueError("Detail requires a stable key")
        validate_cell(cell)
        rows = self._output(output_id).setdefault("detail", [])
        if key in self._detail_keys[output_id]:
            raise ValueError("Duplicate detail key")
        self._detail_keys[output_id].add(key)
        rows.append({"key": key, "cell": deepcopy(cell)})

    def skip(self, output_id, reason_code):
        if not self.item.outputs[output_id].enabledWhen:
            raise ValueError("Only conditional outputs can be skipped")
        self._output(output_id)
        self._skipped[output_id] = {"status": "skipped", "reasonCode": reason_code}

    def commit(self, *, detach=False):
        """Validate the batch. A single-use engine writer can transfer ownership."""
        for key, measure in self._measures.items():
            if key in self._skipped:
                continue
            validate_measure(self.item.outputs[key], measure, self.roster)
            for edge in measure.get("edges", []):
                if edge["source"] not in measure["rows"] or edge["target"] not in measure["rows"]:
                    raise ValueError("Graph edge endpoint is missing")
        outputs = {key: value for key, value in self._measures.items() if key not in self._skipped}
        if not detach:
            return deepcopy(outputs), deepcopy(self._skipped)
        # Inserts already detached nested facts from the calculator.
        skipped = self._skipped
        self._measures, self._skipped = {}, {}
        return outputs, skipped
