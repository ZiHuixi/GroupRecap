"""Per-item computation with signature-isolated sources and atomic item results."""
from __future__ import annotations

from copy import deepcopy
from collections import OrderedDict
from dataclasses import asdict, dataclass
from typing import Callable, Mapping

from ..declare.analysis import fingerprint, validate_cell
from ..declare.params import effective_values
from ..declare.registry import ITEMS_BY_ID
from ..declare.sources import SOURCES, effective_keys, source_order
from ..declare.schemas import validate_measure
from ..declare.recipes import RECIPES
from ..declare.metrics import METRICS
from .emit import Emit
from ..infra.performance import span, timed


@dataclass(frozen=True)
class Context:
    item_id: str
    params: Mapping
    sources: Mapping
    signatures: Mapping = None

    def param(self, key):
        return self.params[key]

    def source(self, key):
        return self.sources[key]


class SourceGraph:
    """Memoize source instances by content/configuration, never by source name alone."""

    def __init__(self, builders: Mapping[str, Callable], *, resources=None):
        self.builders = dict(builders)
        self.resources = dict(resources or {})
        self.resource_resolver = None
        # Optional per-source input projection. Parent signatures still carry
        # every transitive dependency, so shared baselines remain independent
        # of corrections read only by a later branch.
        self.input_resolver = None
        self.cache = OrderedDict()
        self.artifacts = None
        self.building_signature = None
        self.should_stop = None
        self.cache_bytes = 0
        self.cache_budget = 256 * 1024 * 1024
        self._charges = {}

    def signatures(self, names, params, input_fingerprint):
        signatures = {}
        for name in source_order(names):
            decl = SOURCES[name]
            source_params = {key: params[key] for key in decl.params}
            resources = self.resource_resolver(source_params) if self.resource_resolver else self.resources
            signature = fingerprint({
                "source": name, "revision": decl.computeRevision,
                "input": self.input_resolver(name, input_fingerprint) if self.input_resolver else input_fingerprint,
                "parents": {key: signatures[key] for key in decl.sources},
                "params": source_params,
                "resources": resources,
            })
            signatures[name] = signature
        return signatures

    def materialize(self, names, params, signatures):
        values = {}
        for name in source_order(names):
            if self.should_stop and self.should_stop():
                raise InterruptedError('Analysis cancelled')
            with span('source', name) as measurement:
                self._materialize_one(name, params, signatures, values, measurement)
        return values

    def _materialize_one(self, name, params, signatures, values, measurement):
        decl, signature = SOURCES[name], signatures[name]
        measurement['cache'] = 'memory'
        if signature not in self.cache:
            if name not in self.builders:
                raise ValueError("Missing source builder: " + name)
            stored = self.artifacts.load(signature) if self.artifacts else None
            if stored is not None:
                value,charge = stored
                measurement['cache'] = 'disk'
            else:
                measurement['cache'] = 'build'
                self.building_signature = signature
                from .artifacts import CURRENT_BUILD
                token = CURRENT_BUILD.set((self.artifacts,signature) if self.artifacts else None)
                if self.artifacts:
                    self.artifacts.freeze_counter = 0
                try:
                    value = self.builders[name](
                        {key: values[key] for key in decl.sources},
                        {key: params[key] for key in decl.params},
                    )
                finally:
                    CURRENT_BUILD.reset(token)
                    self.building_signature = None
                charge = self.artifacts.save(signature,value) if self.artifacts else 0
            self.cache[signature] = value
            self._charges[signature] = charge
            self.cache_bytes += charge
        self.cache.move_to_end(signature)
        values[name] = self.cache[signature]
        if self.artifacts:
            while self.cache_bytes > self.cache_budget and self.cache:
                expired,_ = self.cache.popitem(last=False)
                self.cache_bytes -= self._charges.pop(expired)

    def resolve(self, names, params, input_fingerprint):
        signatures = self.signatures(names, params, input_fingerprint)
        return self.materialize(names, params, signatures), signatures


class Engine:
    def __init__(self, graph: SourceGraph, computations: Mapping[str, Callable], *, catalog=None):
        self.graph = graph
        self.computations = dict(computations)
        self.catalog = ITEMS_BY_ID if catalog is None else catalog
        self.errors = {}

    @timed('pipeline', 'engine.run')
    def run(self, *, input_fingerprint, roster, previous=None, changes=None, item_ids=None, progress=None, should_stop=None):
        previous, changes = previous or {}, changes or {}
        self.graph.should_stop = should_stop
        if self.graph.artifacts:
            self.graph.artifacts.should_stop = should_stop or (lambda:False)
        self.errors = {}
        unknown = set(changes) - set(self.catalog)
        if unknown:
            raise ValueError("Unknown items: " + ", ".join(sorted(unknown)))
        wanted = tuple(self.catalog if item_ids is None else item_ids)
        if set(wanted) - set(self.catalog):
            raise ValueError("Unknown item selection")
        if set(changes) - set(wanted):
            raise ValueError("Parameter changes must belong to selected items")
        # Validate the whole request before building any source or publishing anything.
        params = {key: effective_values(effective_keys(self.catalog[key]),
                  previous.get("params", {}).get(key), changes.get(key)) for key in wanted}
        measures, results, reused = {}, {}, []
        for index, key in enumerate(wanted):
            if should_stop and should_stop():
                raise InterruptedError("Analysis cancelled")
            if progress:
                progress(key, index, len(wanted))
            item = self.catalog[key]
            revisions = {name: output.schemaRevision for name, output in item.outputs.items()}
            result = {"computeRevision": item.computeRevision, "outputRevisions": revisions}
            try:
                signatures = self.graph.signatures(item.sources, params[key], input_fingerprint)
                recipe = RECIPES.get(key)
                signature = fingerprint({"item": key, "revision": item.computeRevision,
                    "recipe": asdict(recipe) if recipe else None,
                    "metric": asdict(METRICS[recipe.metric]) if recipe else None,
                    "outputs": revisions, "input": input_fingerprint, "params": params[key],
                    "sources": {name: signatures[name] for name in item.sources},
                    "roster": roster})
                result["signature"] = signature
                old = previous.get("results", {}).get(key, {})
                if old.get("status") == "ok" and old.get("signature") == signature and self._complete(item, previous, key, roster):
                    measures[key] = deepcopy(previous["measures"][key])
                    results[key] = deepcopy(old)
                    reused.append(key)
                    continue
                if key not in self.computations:
                    results[key] = dict(result, status="skipped", reasonCode="implementation_unavailable")
                    continue
                from .progress import DETAIL
                detail = getattr(progress, 'detail', None)
                token = DETAIL.set((lambda message: detail(key, index, len(wanted), message)) if detail else None)
                try:
                    sources = self.graph.materialize(item.sources, params[key], signatures)
                finally:
                    DETAIL.reset(token)
                writer = Emit(item, roster)
                for output_id, output in item.outputs.items():
                    if output.enabledWhen and not params[key].get(output.enabledWhen, False):
                        writer.skip(output_id, "disabled_by_parameter")
                with span('item', key):
                    self.computations[key](Context(key, params[key], sources,signatures), writer)
                    item_measures, skipped = writer.commit()
                measures[key] = item_measures
                if skipped:
                    result["outputStates"] = skipped
                results[key] = dict(result, status="ok")
            except (InterruptedError,MemoryError):
                raise
            except Exception as error:
                # Never store arbitrary exception strings: they may include user text or paths.
                self.errors[key] = error.with_traceback(None)
                results[key] = dict(result, status="failed", reasonCode="computation_failed")
        if should_stop and should_stop():
            raise InterruptedError("Analysis cancelled")
        if progress:
            progress("", len(wanted), len(wanted))
        return {"params": params, "measures": measures, "results": results, "reused": reused}

    @staticmethod
    def _complete(item, previous, key, roster):
        old_result = previous.get("results", {}).get(key, {})
        outputs = previous.get("measures", {}).get(key)
        if not isinstance(outputs, dict):
            return False
        for name, decl in item.outputs.items():
            skipped = old_result.get("outputStates", {}).get(name, {}).get("status") == "skipped"
            if skipped and decl.enabledWhen:
                continue
            if name not in outputs or outputs[name].get("subject") != decl.subject:
                return False
            try:
                for cell in outputs[name].get("rows", {}).values():
                    validate_cell(cell)
                validate_measure(decl, outputs[name], {row["pid"] if isinstance(row, dict) else row for row in roster})
            except (ValueError, TypeError, AttributeError):
                return False
        return True
