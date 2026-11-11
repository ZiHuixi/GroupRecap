"""Apply local member addressing to facts before deriving any member view."""
from copy import deepcopy
import hashlib
import hmac
import re

from ..declare.registry import ITEMS_BY_ID
from ..declare.privacy import schema_for
from .roster import roster

ADDRESS_MODES = ("uin", "key", "hmac")


def address_for_input(uin, *, address, hmac_key=""):
    if address == "key":
        raise ValueError("匿名报告只能按名字选择成员")
    if address == "hmac":
        if not hmac_key:
            raise ValueError("摘要寻址需要本机密钥")
        return hmac.new(hmac_key.encode(), str(uin).encode(), hashlib.sha256).hexdigest()[:16]
    return str(uin)


def addressed(analysis, *, address="uin", hmac_key=""):
    if address not in ADDRESS_MODES:
        raise ValueError("不支持的成员寻址方式")
    if analysis["addressing"] == "alias":
        address = "key"
    result = deepcopy(analysis)
    result["addressing"] = address
    if address != "uin":
        for member in result["roster"]:
            member.pop("avatarUrl", None)
    if address != "hmac":
        for member in result["roster"]:
            if address == "key":
                member["address"] = member["pid"]
        return result
    if not hmac_key:
        raise ValueError("摘要寻址需要本机密钥")
    replacements = {}
    for member in analysis["roster"]:
        target = address_for_input(member.get("address") or member["pid"], address=address, hmac_key=hmac_key)
        for source in (member["pid"], member.get("address")):
            if source:
                replacements[source] = target
    pattern = re.compile("|".join(re.escape(key) for key in sorted(replacements, key=len, reverse=True))) if replacements else None
    def display(value):
        return pattern.sub(lambda match: replacements[match.group()], value) if pattern else value
    for member in result["roster"]:
        member["pid"] = replacements[member["pid"]]
        member["address"] = member["pid"]
        member["name"] = display(member["name"])
        member["aliases"] = [display(name) for name in member.get("aliases", [])]

    def scrub(value, schema, field=""):
        role = schema.role(field)
        if isinstance(value, str):
            if role == "account":
                return ""
            if role == "content":
                return value
            if field in ("d", "note") or role == "person_name":
                return display(value)
            if role == "person_ref" or schema.graph_person_keys and field in ("source", "target", "id"):
                if field == "key" and not (schema.person_keys or schema.graph_person_keys):
                    return value
                return replacements.get(value, value)
            return value
        if isinstance(value, list):
            return [scrub(child, schema, field) for child in value]
        if isinstance(value, dict):
            return {replacements.get(key, key) if field == "rows" and (schema.person_keys or schema.graph_person_keys) else key:
                    scrub(child, schema, key) for key, child in value.items()}
        return value
    for item_id, outputs in result["measures"].items():
        for output_id, measure in list(outputs.items()):
            declaration = ITEMS_BY_ID[item_id].outputs[output_id]
            outputs[output_id] = scrub(measure, schema_for(item_id, declaration))
            if item_id == "person.avatar" and declaration.subject == "person":
                outputs[output_id]["rows"] = {pid: {"state": "not_applicable", "reasonCode": "hidden_account", "d": "号码已隐藏"}
                                              for pid in outputs[output_id].get("rows", {})}
    return result


def members(analysis):
    return {"analysisId": analysis["analysisId"], "addressing": analysis["addressing"],
            "members": roster(analysis)}
