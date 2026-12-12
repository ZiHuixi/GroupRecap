"""Per-item computation with signature-isolated sources and atomic item results."""
from __future__ import annotations

from copy import deepcopy
from collections import OrderedDict
from dataclasses import asdict, dataclass
import hashlib
from typing import Callable, Mapping

from ..declare.analysis import canonical_json, fingerprint, validate_cell
from ..declare.params import effective_values
from ..declare.registry import ITEMS_BY_ID
from ..declare.sources import SOURCES, WORD_ASSIGNMENT_PARAMS, effective_keys, shares_word_assignment, source_order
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
        self.prebuild = None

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


class ItemSignatures:
    """One run's fixed settings and roster. Source digests may change during prebuild."""

    def __init__(self, catalog, params, input_fingerprint, roster, capabilities):
        self.catalog = catalog
        self.params = params
        self.input_fingerprint = input_fingerprint
        self.capabilities = capabilities
        self._roster = roster
        self._roster_json = None
        self._cache = {}

    def get(self, key, signatures):
        item = self.catalog[key]
        sources = {name: signatures[name] for name in item.sources}
        cached = self._cache.get(key)
        if cached is not None and cached[0] == sources:
            return cached[1]
        if self._roster_json is None:
            self._roster_json = canonical_json(self._roster).encode("utf-8")
        recipe = RECIPES.get(key)
        payload = {'item': key, 'revision': item.computeRevision,
            'recipe': asdict(recipe) if recipe else None,
            'metric': asdict(METRICS[recipe.metric]) if recipe else None,
            'outputs': {name: output.schemaRevision for name, output in item.outputs.items()},
            'input': self.input_fingerprint, 'params': self.params[key], 'sources': sources,
            'roster': self._roster}
        if self.capabilities is not None and (item.requires or item.optional):
            relevant = set(item.requires) | set(item.optional)
            payload['capabilities'] = sorted(self.capabilities & relevant)
        # Stream the same sorted JSON object as fingerprint(payload), inserting the
        # already encoded array verbatim. Hashing a roster digest would break old keys.
        digest = hashlib.sha256(b'{')
        for index, name in enumerate(sorted(payload)):
            if index:
                digest.update(b',')
            digest.update(canonical_json(name).encode('utf-8'))
            digest.update(b':')
            digest.update(self._roster_json if name == 'roster' else canonical_json(payload[name]).encode('utf-8'))
        digest.update(b'}')
        signature = 'sha256:' + digest.hexdigest()
        self._cache[key] = sources, signature
        return signature


class Engine:
    def __init__(self, graph: SourceGraph, computations: Mapping[str, Callable], *, catalog=None):
        self.graph = graph
        self.computations = dict(computations)
        self.catalog = ITEMS_BY_ID if catalog is None else catalog
        self.errors = {}

    def _share_word_assignment_params(self, params, previous, changes):
        # Word-report metrics use one segmentation configuration. Expression
        # mining still owns its baseline dictionary and independent settings.
        consumers = [item for item in params if shares_word_assignment(self.catalog[item])]
        if not consumers:
            return
        inherited = previous.get('word.cloud') or next((previous[item] for item in consumers if item in previous), {})
        shared = effective_values(WORD_ASSIGNMENT_PARAMS, inherited)
        explicit = {}
        for item in consumers:
            for key in changes.get(item, {}).keys() & shared.keys():
                value = params[item][key]
                if key in explicit and explicit[key] != value:
                    raise ValueError(f'词语统计共用分词参数，同一份报告不能为 {key} 设置不同的值')
                explicit[key] = value
        shared.update(explicit)
        for item in consumers:
            params[item].update(shared)

    @timed('pipeline', 'engine.run')
    def run(self, *, input_fingerprint, roster, previous=None, changes=None, item_ids=None,
            capabilities=None, progress=None, should_stop=None):
        previous, changes = previous or {}, changes or {}
        caps = frozenset(capabilities) if capabilities is not None else None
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
        self._share_word_assignment_params(params, previous.get('params', {}), changes)
        item_signatures = ItemSignatures(self.catalog, params, input_fingerprint, roster, caps)
        reusable = {}
        if self.graph.prebuild:
            # A complete prior item needs no sources at all. In particular,
            # cache eviction must never turn a no-op reanalysis into a rebuild.
            build_wanted = []
            for key in wanted:
                if should_stop and should_stop():
                    raise InterruptedError("Analysis cancelled")
                if key not in self.computations:
                    continue
                item = self.catalog[key]
                if caps is not None and not set(item.requires) <= caps:
                    continue
                try:
                    signatures = self.graph.signatures(item.sources, params[key], input_fingerprint)
                    signature = item_signatures.get(key, signatures)
                    old = previous.get('results', {}).get(key, {})
                    if (old.get('status') == 'ok' and old.get('signature') == signature
                            and self._complete(item, previous, key, roster)):
                        reusable[key] = signature
                        continue
                except (InterruptedError, MemoryError):
                    raise
                except Exception:
                    # The ordinary per-item path owns error classification.
                    continue
                build_wanted.append(key)
            self.graph.prebuild(tuple(build_wanted), params, input_fingerprint, should_stop, progress,
                                roster, item_signatures)
        measures, results, reused = {}, {}, []
        for index, key in enumerate(wanted):
            if should_stop and should_stop():
                raise InterruptedError("Analysis cancelled")
            if progress:
                progress(key, index, len(wanted))
            item = self.catalog[key]
            revisions = {name: output.schemaRevision for name, output in item.outputs.items()}
            result = {"computeRevision": item.computeRevision, "outputRevisions": revisions}
            if caps is not None and not set(item.requires) <= caps:
                results[key] = dict(result, status="skipped", reasonCode="unsupported_capability")
                continue
            try:
                signatures = self.graph.signatures(item.sources, params[key], input_fingerprint)
                signature = item_signatures.get(key, signatures)
                result["signature"] = signature
                old = previous.get("results", {}).get(key, {})
                if reusable.get(key) == signature or (old.get("status") == "ok" and old.get("signature") == signature and self._complete(item, previous, key, roster)):
                    measures[key] = deepcopy(previous["measures"][key])
                    results[key] = deepcopy(old)
                    reused.append(key)
                    continue
                if key not in self.computations:
                    results[key] = dict(result, status="skipped", reasonCode="implementation_unavailable")
                    continue
                stored = self.graph.artifacts.load(self.item_key(signature)) if self.graph.artifacts else None
                if stored is not None:
                    with span('item', key) as measurement:
                        measurement['cache'] = 'disk'
                        item_measures, skipped = stored[0]
                else:
                    from .progress import DETAIL
                    detail = getattr(progress, 'detail', None)
                    token = DETAIL.set((lambda message, measurement: detail(key, index, len(wanted), message, measurement)) if detail else None)
                    try:
                        sources = self.graph.materialize(item.sources, params[key], signatures)
                    finally:
                        DETAIL.reset(token)
                    item_measures, skipped = self.compute_item(key, params[key], sources, signatures, roster)
                measures[key] = item_measures
                if skipped:
                    result["outputStates"] = skipped
                results[key] = dict(result, status="ok")
            except (InterruptedError, MemoryError):
                raise
            except Exception as error:
                from ..infra.diagnostics import allocation_failed, error_evidence
                if allocation_failed(error):
                    raise
                # Never store arbitrary exception strings: they may include user text or paths.
                ev = error_evidence(error)
                stripped = error.with_traceback(None)
                try:
                    stripped._diagnostic_evidence = ev
                except Exception:
                    pass
                self.errors[key] = stripped
                results[key] = dict(result, status="failed", reasonCode="computation_failed")
        if should_stop and should_stop():
            raise InterruptedError("Analysis cancelled")
        if progress:
            progress("", len(wanted), len(wanted))
        return {"params": params, "measures": measures, "results": results, "reused": reused}

    @staticmethod
    def item_key(signature):
        return fingerprint(['item-build-v1', signature])

    def compute_item(self, key, params, sources, signatures, roster):
        item = self.catalog[key]
        writer = Emit(item, roster)
        for output_id, output in item.outputs.items():
            if output.enabledWhen and not params.get(output.enabledWhen, False):
                writer.skip(output_id, 'disabled_by_parameter')
        with span('item', key):
            self.computations[key](Context(key, params, sources, signatures), writer)
            return writer.commit(detach=True)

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
