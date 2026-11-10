"""Pure read projection for existing personal-card clients; never persisted.

The source is always named facts. No ledger, slice or legacy registry is read.
"""
from copy import deepcopy
from .names import extra_names, extra_display
import hashlib
import hmac
import re

from ..declare.registry import ITEMS_BY_ID, PERSON_OUTPUTS, DOMAIN_NAMES
from ..declare.history import personal_source, stored_output, output_notice
from ..declare.privacy import schema_for
from ..declare.rules import default_rule
from .blocks import blocks
from .roster import roster
from .availability import has_payload


def persons(analysis, *, address="uin", hmac_key=""):
    if address not in ("uin", "key", "hmac"):
        raise ValueError("不支持的成员寻址方式")
    if analysis["addressing"] == "alias":
        address = "key"
    if address == "hmac" and not hmac_key:
        raise ValueError("hmac 寻址需要本机密钥")
    members = roster(analysis)
    addresses = {}
    for member in members:
        token = member.get("address") or member["pid"]
        addresses[member["pid"]] = (hmac.new(hmac_key.encode(), token.encode(), hashlib.sha256).hexdigest()[:16]
                                     if address == "hmac" else member["pid"] if address == "key" else token)
    replacements = {raw: addresses[member["pid"]] for member in members
                    for raw in (member["pid"], member.get("address")) if raw and raw != addresses[member["pid"]]}
    pattern = re.compile("|".join(re.escape(key) for key in sorted(replacements, key=len, reverse=True))) if replacements else None
    def display(text):
        return pattern.sub(lambda match: replacements[match.group()], text) if address == "hmac" and pattern else text

    def scrub(value, schema, field=""):
        if address != "hmac":
            return deepcopy(value)
        role = schema.role(field)
        if isinstance(value, str):
            if role == "account":
                return ""
            if field in ("display", "d", "note") or role == "person_name":
                return display(value)
            if role == "person_ref" or schema.graph_person_keys and field in ("source", "target", "id", "key"):
                if field == "key" and not (schema.person_keys or schema.graph_person_keys):
                    return value
                return replacements.get(value, value)
            return value
        if isinstance(value, list):
            return [scrub(child, schema, field) for child in value]
        if isinstance(value, dict):
            return {key: scrub(child, schema, key) for key, child in value.items()}
        return value

    total = analysis["group"].get("analyzedMessages", 0)
    people = [{"address": addresses[row["pid"]], "key": addresses[row["pid"]] if address == "hmac" else row["pid"],
               "uin": row.get("address", "") if address == "uin" else "", "name": display(row["name"]), "aliases": [display(value) for value in row.get("aliases", [])],
               "messages": row["messages"], "share": round(row["messages"] / total, 4) if total else 0,
               "volume_rank": {"rank": row["volumeRank"], "of": len(members), "value": row["messages"],
                               "display": f'{row["messages"]:,} 条'}} for row in members]
    specs, columns, shapes, group_items = [], {}, {}, {}
    member_names = {row["pid"]: row for row in members}
    views = blocks(analysis)
    for item_id, output_id in PERSON_OUTPUTS:
        state = analysis.get("results", {}).get(item_id)
        if not state:
            continue
        item = ITEMS_BY_ID[item_id]
        output, measure = personal_source(analysis, item, output_id)
        output = output or item.outputs[output_id]
        schema = schema_for(item_id, output)
        rows = measure.get("rows", {})
        floor = max((cell.get("minN", 0) for cell in rows.values()), default=0)
        payload = views["blocks"].get(item_id, {}).get("main", {})
        specs.append({"id": item_id, "name": item.name, "unit": output.format.get("unit", ""),
                      "prim": output.prim, "scope": "person", "domain": item.domain,
                      "domain_name": DOMAIN_NAMES[item.domain], "tier": item.grade,
                      "sort": default_rule(output)["rank"], "minN": floor, "desc": item.desc,
                      "design_unit": item.outputs["main"].format.get("unit", ""), "note": output_notice(item_id, state, output_id) or payload.get("note", "")})
        values, counts, labels, extras = [], [], [], {}
        for index, member in enumerate(members):
            cell = rows.get(member["pid"], {})
            values.append(cell.get("v"))
            counts.append(cell.get("n"))
            reason = {"failed": "分析失败", "skipped": "已跳过"}.get(state["status"])
            if cell.get("state") == "insufficient":
                reason = f'需要 {cell["minN"]} 个样本，目前 {cell["n"]} 个'
            elif cell.get("state") == "not_applicable":
                reason = cell.get("d") or "不适用"
            if item_id == "person.avatar" and address == "hmac":
                reason = "号码已隐藏"
            resolved = extra_names(cell.get("x", {}), output, member_names)
            labels.append(reason or display(cell.get("d", "") or extra_display(resolved, output)) or ("没有这项结果" if not cell else None))
            extra = scrub(resolved, schema)
            if item_id in ("time.hour", "time.weekday") and isinstance(extra.get("bins"), list):
                shapes.setdefault(str(index), {})["hour" if item_id == "time.hour" else "week"] = extra.pop("bins")
            if extra:
                extras[str(index)] = extra
        columns[item_id] = {"v": values, "n": counts, "d": labels, "x": extras}
    for item_id, outputs in views["blocks"].items():
        output = stored_output(analysis, ITEMS_BY_ID[item_id], "main")
        if output.subject == "group" and has_payload(outputs["main"], output.prim):
            group_items[item_id] = scrub(outputs["main"], schema_for(item_id, output))
    group = analysis["group"]
    dates = group.get("selectedRange", group.get("range", []))
    return {"version": 4, "report_id": analysis["analysisId"], "addressing": address, "generated_at": analysis["createdAt"],
            "count": len(people), "persons": people, "items": specs, "cells": columns, "shape": shapes, "group_items": group_items,
            "group": {"name": group["name"], "id": group["id"], "title": (group["name"] or "本群") + " · 年度报告",
                      "range": {"start": dates[0] if dates else "", "end": dates[-1] if dates else "", "days": group.get("selectedDays", group.get("days", 0))},
                      "total_messages": group.get("scopeMessages", group.get("totalMessages", 0)), "input_messages": group.get("totalMessages", 0), "analyzed_messages": total,
                      "people": len(people), "days": group.get("selectedDays", group.get("days", 0))}}
