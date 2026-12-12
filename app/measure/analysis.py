"""Produce a complete Analysis from an already parsed export."""
from datetime import datetime, timezone, timedelta

from ..declare.analysis import validate_analysis, fingerprint
from .engine import Engine
from .preprocess import Preprocessing
from .runtime import computations
from ..infra.performance import timed


# Every source that directly reads a correction must declare it here. Other
# nodes inherit corrections through their parent signatures. New, unclassified
# input settings stay in the common scope fingerprint (fail closed).
SOURCE_INPUT_SETTINGS = {
    "texts": ("mergedWords",),
    "known_words": ("excludedWords", "mergedWords", "joinedWords", "splitWords"),
    "word_freq": ("excludedWords", "joinedWords", "splitWords"),
    "word_pairs": ("excludedWords", "splitWords"),
    "memes": ("excludedMemes",),
    "short_memes": ("excludedMemes",),
    "numerics": ("excludedMemes",),
    "meme_facts": ("mergedMemes", "splitMemes", "addedMemes", "excludedMemes"),
}
CORRECTION_SETTINGS = frozenset(key for keys in SOURCE_INPUT_SETTINGS.values() for key in keys)
INPUT_SEMANTICS_REVISION = 4


class AnalysisSession:
    def __init__(self, export, identity, input_fingerprint, *, resources=None, input_settings=None):
        from .. import providers
        self.export = export
        self.provider = providers.for_export(export)
        self.capabilities = self.provider.capabilities_for(export)
        self.identity = identity
        self.input_fingerprint = input_fingerprint
        self.preprocessing = Preprocessing(export, identity, resources=resources, input_settings=input_settings)
        self.preprocessing.graph.input_resolver = self._source_input
        calculators = computations(self.preprocessing.context)
        self.engine = Engine(self.preprocessing.graph, calculators)
        if self.preprocessing.artifacts and len(self.export.messages) >= 20000:
            self.preprocessing.graph.prebuild = self._prebuild

    def _prebuild(self, wanted, params, input_fingerprint, should_stop, progress, roster, item_signatures):
        from ..infra.analysis_execution import counting_workers
        if counting_workers() > 1:
            from .parallel_sources import prebuild
            prebuild(self.preprocessing, self.engine.catalog, wanted, params,
                     input_fingerprint, roster, should_stop=should_stop, progress=progress,
                     item_signatures=item_signatures)

    def _source_input(self, name, base):
        if name == "report_quality":
            # The frozen export covers all observations, even if the report
            # selects a smaller window, different members or another filter.
            return self.input_fingerprint
        settings = self.preprocessing.input_settings
        projected = {key: settings[key] for key in SOURCE_INPUT_SETTINGS.get(name, ()) if key in settings}
        if name in {'memes', 'short_memes'} and 'excludedMemes' in projected:
            excluded = self.preprocessing.mining_expression_exclusions()
            if excluded:
                projected['excludedMemes'] = sorted(excluded)
            else:
                projected.pop('excludedMemes')
        return fingerprint({"base": base, "settings": projected})

    def _calculation_input(self):
        chat = self.export.chat_info
        return fingerprint({"semantics": INPUT_SEMANTICS_REVISION,
                            "export": self.input_fingerprint,
                            "group": {"id": str(getattr(chat, "group_id", "")),
                                      "name": getattr(chat, "name", "")},
                            "scope": {key: value for key, value in self.preprocessing.input_settings.items()
                                      if key not in CORRECTION_SETTINGS}})

    def expression_review_evidence(self, snapshot):
        evidence = {}
        for item in ('meme.hot', 'meme.stats'):
            output = snapshot['measures'].get(item, {}).get('main', {})
            if item == 'meme.hot':
                rows = (cell.get('x', {}) for cell in output.get('rows', {}).values())
            else:
                rows = output.get('facts', {}).get('allCandidates', ())
            names = {row['text'] for row in rows if row.get('supportScope') == 'review_positions'}
            if names <= evidence.keys():
                continue
            sources, _ = self.preprocessing.graph.resolve(
                ('meme_facts',), snapshot['params'][item], self._calculation_input())
            available = sources['meme_facts'].review_evidence
            for name in sorted(names - evidence.keys()):
                if name in available:
                    evidence[name] = available[name]
        return evidence

    @timed('pipeline', 'roster')
    def roster(self):
        from collections import Counter
        messages = self.preprocessing.messages({}, {}).kept
        identity, _, _ = self.preprocessing.member_scope()
        if hasattr(messages, 'sender_counts'):
            counts = Counter()
            # Different historical sender records may resolve to one person.
            cached = None
            frozen = getattr(self, 'export', None)
            scope = getattr(self.preprocessing, 'scoped', None)
            if (scope is not None and frozen is not None and scope is frozen.messages
                    and len(scope) == len(messages) and hasattr(scope, 'cached_sender_counts')):
                cached = scope.cached_sender_counts()
            for sender, count in (messages.sender_counts() if cached is None else cached):
                counts[self.identity.key_of(sender)] += count
        else:
            counts = Counter(self.identity.key_of(m.sender) for m in messages)
        return [{"pid": key, "address": sender.uin or key, "name": sender.display_name,
                   "aliases": list(sender.aliases), "messages": counts.get(key, 0)}
                  for key, sender in identity.senders.items()]

    @timed('pipeline', 'analysis')
    def run(self, analysis_id, *, previous=None, changes=None, item_ids=None, progress=None, should_stop=None):
        messages = self.preprocessing.messages({}, {}).kept
        roster = self.roster()
        calculation_input = self._calculation_input()
        result = self.engine.run(input_fingerprint=calculation_input, roster=roster,
                                 previous=previous, changes=changes, item_ids=item_ids,
                                 capabilities=self.capabilities,
                                 progress=progress, should_stop=should_stop)
        from .context import date_label
        coverage = self.preprocessing.coverage_days
        dates = [date_label(day) for day in coverage] if self.export.messages else []
        from ..corpus.snapshot import MessageSequence
        if isinstance(self.export.messages,MessageSequence):
            bounds = (self.export.messages[0].timestamp_ms,self.export.messages[-1].timestamp_ms) if self.export.messages else (0,0)
        else:
            bounds = (min((m.timestamp_ms for m in self.export.messages),default=0),max((m.timestamp_ms for m in self.export.messages),default=0))
        low = self.preprocessing.input_settings['startMs'] or bounds[0]
        high = self.preprocessing.input_settings['endMs'] or bounds[1]
        selected_dates = [str(datetime.fromtimestamp(value/1000, timezone(timedelta(hours=8))).date()) for value in (low, high)] if low and high >= low else []
        selected_days = (datetime.fromtimestamp(high/1000, timezone(timedelta(hours=8))).date()-datetime.fromtimestamp(low/1000, timezone(timedelta(hours=8))).date()).days+1 if selected_dates else 0
        chat = self.export.chat_info
        group = {"name": getattr(chat, "name", ""), "id": str(getattr(chat, "group_id", "")),
                 "totalMessages": len(self.export.messages),
                 "analyzedMessages": len(messages),
                 "scopeMessages": len(self.preprocessing.scoped), "selectedRange": selected_dates, "selectedDays": selected_days,
                 "range": [str(min(dates)), str(max(dates))] if dates else [],
                 "days": coverage[1]-coverage[0]+1 if dates else 0}
        snapshot = {"analysisId": analysis_id,
            "createdAt": datetime.now(timezone(timedelta(hours=8))).isoformat(),
            "addressing": "uin" if self.provider.avatar.exposes_account else "uid",
            "privacy": {"mode": "private", "hide": []},
            "provenance": {"inputFingerprint": self.input_fingerprint,
                           "inputSettings": self.preprocessing.input_settings},
            "params": result["params"], "group": group, "roster": roster,
            "results": result["results"], "measures": result["measures"]}
        if previous:
            snapshot["provenance"]["parentAnalysisId"] = previous["analysisId"]
        snapshot["provenance"]["provider"] = self.provider.id
        snapshot["provenance"]["providerName"] = self.provider.display_name
        snapshot["provenance"]["capabilities"] = sorted(self.capabilities)
        validate_analysis(snapshot)
        return snapshot
