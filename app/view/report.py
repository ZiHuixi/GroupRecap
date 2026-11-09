"""Read adapter for existing template runtimes; never persisted as another report."""
from copy import deepcopy

from ..declare.registry import ITEMS_BY_ID
from .blocks import blocks


def report(analysis):
    view = blocks(analysis)
    items = {}
    for item_id, outputs in view["blocks"].items():
        item = ITEMS_BY_ID[item_id]
        output = item.outputs["main"]
        items[item_id] = {"id": item_id, "name": item.name, "desc": item.desc,
            "prim": output.prim, "scope": output.subject, "tier": item.grade, "payload": outputs["main"]}
    group = analysis["group"]
    dates = group.get("range", [])
    result = {"report_id": analysis["analysisId"],
        "meta": {"group_name": group.get("name", ""), "group_id": group.get("id", ""),
            "title": group.get("name", "本群") + " · 年度报告", "days": group.get("days", 0),
            "total_messages": group.get("totalMessages", 0), "analyzed_messages": group.get("analyzedMessages", 0),
            "time_range": {"start": dates[0] if dates else "", "end": dates[-1] if dates else "", "days": group.get("days", 0)},
            "generated_at": analysis["createdAt"], "timings": {}, "warnings": [],
            "privacy": deepcopy(analysis.get("privacy", {}))},
        "senders": [{"key": row["pid"], "uin": row.get("address", ""), "name": row["name"],
                     "aliases": deepcopy(row.get("aliases", [])), "message_count": row.get("messages", 0)} for row in analysis["roster"]],
        "avatars": {}, "blocks": {"version": 3, "order": list(items), "items": items}, "topWords": []}
    names = {row["pid"]: row["name"] for row in analysis["roster"]}
    for output_id, key in (("main", "topWords"), ("dedup", "topWordsNoRepeat")):
        words = blocks(analysis, items=["word.cloud"], output=output_id, rule={"top": 5000})
        payload = words["blocks"].get("word.cloud", {}).get(output_id)
        if payload is None:
            continue
        result[key] = [{"word": row["word"], "freq": row.get("value", 0),
                        "topSender": row.get("topSenderPid", ""),
                        "topSenderName": names.get(row.get("topSenderPid"), ""),
                        "sample": row.get("sample", "")} for row in payload["words"]]
    return result
