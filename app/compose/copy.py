"""Theme-owned copy slots and deterministic invalidation, without model calls."""
from copy import deepcopy
import hashlib
import json
import re

from .manifest import LayoutError

SLOT_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,47}$")
REPORT_FIELDS = {"scopeMessages", "analyzedMessages", "selectedDays", "participantCount"}
STORAGE_KEY = "_aiCopy"


def slots_for(manifest, module):
    slots = module.get("aiSlots", manifest.get("aiSlots", {}).get(module.get("renderer"), {}))
    return deepcopy(slots or {})


def validate_slots(slots):
    if not isinstance(slots, dict) or len(slots) > 6:
        raise LayoutError("AI 文案槽位必须是对象，每个模块最多六个")
    for key, spec in slots.items():
        if not isinstance(key, str) or not SLOT_KEY.fullmatch(key) or not isinstance(spec, dict):
            raise LayoutError("AI 槽位名称或定义无效")
        if set(spec) - {"label", "purpose", "position", "minChars", "maxChars", "targetChars", "inputs", "reportFields", "maxRows", "allowEmpty"}:
            raise LayoutError("AI 槽位包含未知字段")
        if 'allowEmpty' in spec and type(spec['allowEmpty']) is not bool:
            raise LayoutError('AI allowEmpty 必须为布尔值')
        for field in ("label", "purpose", "position"):
            if not isinstance(spec.get(field), str) or not spec[field].strip() or len(spec[field]) > 600:
                raise LayoutError("AI 槽位必须声明 label / purpose / position")
        low, high = spec.get("minChars", 1), spec.get("maxChars")
        if type(low) is not int or type(high) is not int or not 1 <= low <= high <= 600:
            raise LayoutError("AI 槽位字数范围必须在 1–600 之间")
        if 'targetChars' in spec and (type(spec['targetChars']) is not int or not low <= spec['targetChars'] <= high):
            raise LayoutError('AI targetChars 必须在 minChars 与 maxChars 之间')
        if type(spec.get("maxRows", 12)) is not int or not 1 <= spec.get("maxRows", 12) <= 24:
            raise LayoutError("AI 摘要每组最多取 1–24 行")
        inputs = spec.get("inputs", [])
        if not isinstance(inputs, list) or len(inputs) > 24 or any(not isinstance(x, str) or not x or len(x) > 120 for x in inputs):
            raise LayoutError("AI inputs 必须列出 source 或模块输入别名")
        fields = spec.get("reportFields", [])
        if not isinstance(fields, list) or any(not isinstance(x, str) or x not in REPORT_FIELDS for x in fields):
            raise LayoutError("AI reportFields 只能选用公开的报告规模字段")


def validate_storage(value):
    if not isinstance(value, dict) or len(value) > 5000:
        raise LayoutError("AI 文案存储必须是按成员索引的对象")
    for member, slots in value.items():
        if not isinstance(member, str) or len(member) > 160 or not isinstance(slots, dict) or len(slots) > 6:
            raise LayoutError("AI 文案成员或槽位无效")
        for key, entry in slots.items():
            if not isinstance(key, str) or not SLOT_KEY.fullmatch(key) or not isinstance(entry, dict) or set(entry) != {"text", "fingerprint"}:
                raise LayoutError("AI 文案记录无效")
            if not isinstance(entry["text"], str) or len(entry["text"]) > 600 or not isinstance(entry["fingerprint"], str) or not re.fullmatch(r"[a-f0-9]{64}", entry["fingerprint"]):
                raise LayoutError("AI 文案长度或数据指纹无效")


def validate_style(style):
    if not isinstance(style, dict) or set(style) - {'tone', 'examples', 'avoid'}:
        raise LayoutError('aiStyle 只能声明 tone / examples / avoid')
    if 'tone' in style and (not isinstance(style['tone'], str) or not 1 <= len(style['tone']) <= 600):
        raise LayoutError('AI tone 需要 1–600 字符')
    for key in ('examples', 'avoid'):
        if key in style and (not isinstance(style[key], list) or len(style[key]) > 8 or any(not isinstance(s, str) or not 1 <= len(s) <= 160 for s in style[key])):
            raise LayoutError('AI 风格示例和禁用示例最多各八条，每条 1–160 字符')


def fingerprint(analysis, instance, slot, *, member="", style=None):
    refs = {}
    if member:
        for payload in [instance.get("payload", {}), *instance.get("inputs", {}).values()]:
            ref = payload.get("personalSource")
            if ref:
                item, output = ref.split("::")
                refs[ref] = {"cell": analysis.get("measures", {}).get(item, {}).get(output, {}).get("rows", {}).get(member),
                             "state": analysis.get("results", {}).get(item)}
    value = {"copyRevision": 3, "style": style or {}, "analysis": analysis.get("analysisId"), "member": member, "module": instance["module"],
             "source": instance.get("source"), "slot": slot, "group": analysis.get("group"),
             "options": {k: v for k, v in instance["options"].items() if k != STORAGE_KEY},
             "payload": instance.get("payload"), "inputs": instance.get("inputs"), "personal": refs}
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def attach_copy(manifest, analysis, module, instance, *, scope="group", member=None):
    slots = slots_for(manifest, module)
    if not slots:
        return
    saved = instance["options"].get(STORAGE_KEY, {})
    people = {row["pid"] for row in analysis.get("roster", [])}
    owners = [""] if scope == "group" else list({pid for pid in saved if pid in people} | ({member} if member else set()))
    entries, fingerprints = {}, {}
    for owner in owners:
        valid = {}
        for key, spec in slots.items():
            digest = fingerprint(analysis, instance, spec, member=owner, style=manifest.get('aiStyle'))
            if owner == (member or ""):
                fingerprints[key] = digest
            entry = saved.get(owner, {}).get(key, {})
            text = entry.get("text", "").strip()
            if entry.get("fingerprint") == digest and spec.get("minChars", 1) <= len(text) <= spec["maxChars"]:
                valid[key] = text
        if valid:
            entries[owner] = valid
    instance["copy"] = {"slots": slots, "texts": entries, "fingerprints": fingerprints}
