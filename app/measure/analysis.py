"""Produce a complete Analysis v2 from an already parsed export."""
from datetime import datetime, timezone, timedelta

from ..declare.analysis import ANALYSIS_VERSION, validate_analysis, fingerprint
from .engine import Engine
from .preprocess import Preprocessing
from .runtime import computations


class AnalysisSession:
    def __init__(self, export, identity, input_fingerprint, *, resources=None, input_settings=None):
        self.export = export
        self.identity = identity
        self.input_fingerprint = input_fingerprint
        self.preprocessing = Preprocessing(export, identity, resources=resources, input_settings=input_settings)
        calculators = computations(self.preprocessing.context)
        self.engine = Engine(self.preprocessing.graph, calculators)

    def roster(self):
        from collections import Counter
        messages = self.preprocessing.messages({}, {}).kept
        identity, _, _ = self.preprocessing.member_scope()
        counts = Counter(self.identity.key_of(m.sender) for m in messages)
        return [{"pid": key, "address": sender.uin or key, "name": sender.display_name,
                   "aliases": list(sender.aliases), "messages": counts.get(key, 0)}
                  for key, sender in identity.senders.items()]

    def run(self, analysis_id, *, previous=None, changes=None, item_ids=None, progress=None, should_stop=None):
        messages = self.preprocessing.messages({}, {}).kept
        roster = self.roster()
        calculation_input = fingerprint({"export": self.input_fingerprint, "settings": self.preprocessing.input_settings})
        result = self.engine.run(input_fingerprint=calculation_input, roster=roster,
                                 previous=previous, changes=changes, item_ids=item_ids,
                                 progress=progress, should_stop=should_stop)
        dates = [datetime.fromtimestamp(m.timestamp_ms / 1000, timezone(timedelta(hours=8))).date()
                 for m in self.export.messages]
        low = self.preprocessing.input_settings["startMs"] or min((m.timestamp_ms for m in self.export.messages), default=0)
        high = self.preprocessing.input_settings["endMs"] or max((m.timestamp_ms for m in self.export.messages), default=0)
        selected_dates = [str(datetime.fromtimestamp(value/1000, timezone(timedelta(hours=8))).date()) for value in (low, high)] if low and high >= low else []
        selected_days = (datetime.fromtimestamp(high/1000, timezone(timedelta(hours=8))).date()-datetime.fromtimestamp(low/1000, timezone(timedelta(hours=8))).date()).days+1 if selected_dates else 0
        chat = self.export.chat_info
        group = {"name": getattr(chat, "name", ""), "id": str(getattr(chat, "group_id", "")),
                 "totalMessages": len(self.export.messages),
                 "analyzedMessages": len(messages),
                 "scopeMessages": len(self.preprocessing.scoped), "selectedRange": selected_dates, "selectedDays": selected_days,
                 "range": [str(min(dates)), str(max(dates))] if dates else [],
                 "days": (max(dates) - min(dates)).days + 1 if dates else 0}
        snapshot = {"version": ANALYSIS_VERSION, "analysisId": analysis_id,
            "createdAt": datetime.now(timezone(timedelta(hours=8))).isoformat(),
            "addressing": "uin", "privacy": {"mode": "private", "hide": []},
            "provenance": {"inputFingerprint": self.input_fingerprint, "engineRevision": "measure-2",
                           "inputSettings": self.preprocessing.input_settings, "rosterScope": "selected-participants-1"},
            "params": result["params"], "group": group, "roster": roster,
            "results": result["results"], "measures": result["measures"]}
        if previous:
            snapshot["provenance"]["parentAnalysisId"] = previous["analysisId"]
        validate_analysis(snapshot)
        return snapshot
