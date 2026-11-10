"""Read adapter for existing template runtimes; never persisted as another report."""
from copy import deepcopy

from ..declare.registry import ITEMS_BY_ID
from ..declare.history import stored_output
from .blocks import blocks
from .availability import has_payload


def report(analysis, *, top=None):
    view = blocks(analysis, rule={"top": top} if top else None)
    items = {}
    for item_id, outputs in view["blocks"].items():
        item = ITEMS_BY_ID[item_id]
        output = stored_output(analysis, item, "main")
        if not has_payload(outputs["main"], output.prim):
            continue
        items[item_id] = {"id": item_id, "name": item.name, "desc": item.desc,
            "prim": output.prim, "scope": output.subject, "tier": item.grade, "payload": outputs["main"]}
    group = analysis["group"]
    dates = group.get("range", [])
    result = {"report_id": analysis["analysisId"], "analysis_id": analysis["analysisId"],
        "meta": {"group_name": group.get("name", ""), "group_id": group.get("id", ""),
            "title": group.get("name", "本群") + " · 年度报告", "days": group.get("days", 0),
            "total_messages": group.get("totalMessages", 0), "analyzed_messages": group.get("analyzedMessages", 0),
            "time_range": {"start": dates[0] if dates else "", "end": dates[-1] if dates else "", "days": group.get("days", 0)},
            "generated_at": analysis["createdAt"], "timings": {},
            "warnings": [ITEMS_BY_ID[key].name + ("：分析失败" if state["status"] == "failed" else "：已跳过")
                         for key, state in analysis["results"].items() if state["status"] != "ok"],
            "privacy": deepcopy(analysis.get("privacy", {}))},
        "senders": [{"key": row["pid"], "uin": row.get("address", "") if analysis["addressing"] == "uin" else "", "name": row["name"],
                     "aliases": deepcopy(row.get("aliases", [])), "message_count": row.get("messages", 0)} for row in analysis["roster"]],
        "avatars": {row["pid"]: row["avatarRef"] + ".webp" for row in analysis["roster"] if row.get("avatarRef")},
        "blocks": {"version": 3, "order": list(items), "items": items}, "topWords": []}
    result["meta"]["warnings"].extend(
        ITEMS_BY_ID[row["itemId"]].name + "：旧快照仅保存个人结果，全群排行需重新分析"
        for row in view["diagnostics"] if row["code"] == "legacy_personal_only")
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
    for item_id, name, length in (("time.hour", "hourDistribution", 24), ("time.weekday", "weekdayDistribution", 7)):
        rows = analysis.get("measures", {}).get(item_id, {}).get("main", {}).get("rows")
        if rows:
            result[name] = [rows.get(str(index), {}).get("v", 0) for index in range(length)]
    months = analysis.get("measures", {}).get("time.month", {}).get("main", {}).get("rows")
    if months:
        result["monthDistribution"] = [months.get(f"{index:02d} 月", {}).get("v", 0) for index in range(1, 13)]
    return result
