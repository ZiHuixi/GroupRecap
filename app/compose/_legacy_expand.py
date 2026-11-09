"""版式解析：把主题清单（manifest）与用户版式（plan）合成一棵可直接渲染的屏树。

分工（见 docs/REPORT-TEMPLATE-EDITOR-STANDARD.md）：

- 主题声明有哪些模块、哪些槽位模块、默认版式长什么样、模块有哪些可调项。
- 用户通过 plan 记录改动（default 模式只存 overrides，custom 模式存整棵树）。
- 本模块把两者合起来，解析成一条扁平的屏列表，并把每个内容模块实例要用哪一项
  （source）、那一项的数据（payload）、值级操作（ops）、外观选项（options）全部算好，
  以及每屏的动效（motion）与它所在分段的边界位置（groupBoundary）。

主题拿到结果只管画，不再做任何解析。这也正是这里不再有第二份 JS 实现的原因。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..view import ops as values

STANDARD = 1
LAYOUT_VERSION = 4
MODE_DEFAULT = "default"
MODE_CUSTOM = "custom"
MODES = (MODE_DEFAULT, MODE_CUSTOM)

#: 舞台读数。`deck` 是成品的整屏翻页，`flat` 是编辑器里的长条预览。
#: 主题据此决定要不要接管滚动：`flat` 下必须让出滚动条，否则用户在编辑器里
#: 滚不动、跳不到第 87 屏，落点也就无处可放。
VIEWPORT_DECK = "deck"
VIEWPORT_FLAT = "flat"
VIEWPORTS = (VIEWPORT_DECK, VIEWPORT_FLAT)

TIERS = ("full", "half", "third")
SLOTS = {"full": 1, "half": 2, "third": 3}
MAX_DEPTH = 3
MAX_SCENES = 120
MAX_ID_CHARS = 64
MAX_SLOT_MODULES = 4

PRIM_PREFIX = "prim:"

OPTION_TYPES = ("text", "longtext", "number", "range", "bool", "select", "color")


class LayoutError(Exception):
    """清单本身缺关键结构，无法出报告。逐屏的问题走 issues，不抛。"""


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------

def _text(value: Any, limit: int = MAX_ID_CHARS) -> str:
    if isinstance(value, str):
        return value.strip()[:limit]
    return ""


def _is_map(value: Any) -> bool:
    return isinstance(value, dict)


def _seq(value: Any) -> Sequence[Any]:
    if isinstance(value, (list, tuple)):
        return value
    return ()


class Issues(list):
    """收集逐屏问题，不打断解析。每条 {where, code, message}，编辑器可直接显示。"""

    def add(self, where: str, code: str, message: str) -> None:
        self.append({"where": where, "code": code, "message": message})


# --------------------------------------------------------------------------
# 清单读取
# --------------------------------------------------------------------------

def modules_of(manifest: Any) -> Dict[str, Dict[str, Any]]:
    raw = manifest.get("modules") if _is_map(manifest) else None
    return raw if _is_map(raw) else {}


def slot_modules_of(manifest: Any) -> Dict[str, Dict[str, Any]]:
    raw = manifest.get("slotModules") if _is_map(manifest) else None
    return raw if _is_map(raw) else {}


def groups_of(manifest: Any) -> Dict[str, Dict[str, Any]]:
    raw = manifest.get("groups") if _is_map(manifest) else None
    return raw if _is_map(raw) else {}


def motions_of(manifest: Any) -> Dict[str, str]:
    """主题声明的「语义名 → 动效名」映射。

    必须是对象。写成数组是错的 —— 旧实现静默返回空字典，于是主题照抄标准里的
    数组示例时动画全部消失且没有任何提示，改成抛错让作者立刻知道。
    """
    if not _is_map(manifest):
        return {}
    if "motions" not in manifest:
        raise LayoutError("主题清单缺少 motions")
    raw = manifest.get("motions")
    if not _is_map(raw):
        raise LayoutError(
            "主题清单的 motions 必须是对象（形如 {\"rise\": \"fade-up\"}），拿到的是 %s"
            % type(raw).__name__
        )
    out: Dict[str, str] = {}
    for key, value in raw.items():
        name = _text(key)
        motion = _text(value)
        if name and motion:
            out[name] = motion
    return out


def default_motion(manifest: Any) -> str:
    """根分段的兜底动效名。没声明 defaultMotion 时取 motions 的第一个键。"""
    names = motions_of(manifest)
    name = _text(manifest.get("defaultMotion")) if _is_map(manifest) else ""
    if name and name in names:
        return name
    return next(iter(names), "")


def motion_spec(raw: Any) -> Dict[str, Any]:
    """把清单/plan 里的一处 motion 声明收成规范形状。

    接受字符串简写 "rise"，或 {name, sequence, params}。认不出的键丢掉，
    但要保证返回的 name 一定是字符串（"没有动效"用空字符串表示，不返回 None）——
    下游只判断真假，不需要区分"没写"和"写空了"。
    """
    if isinstance(raw, str):
        return {"name": _text(raw), "sequence": [], "params": {}}
    if not _is_map(raw):
        return {"name": "", "sequence": [], "params": {}}
    sequence: List[str] = []
    for entry in _seq(raw.get("sequence")):
        name = _text(entry)
        if name:
            sequence.append(name)
    params = raw.get("params")
    return {
        "name": _text(raw.get("name")),
        "sequence": sequence,
        "params": dict(params) if _is_map(params) else {},
    }


def _motion_at(spec: Dict[str, Any], offset: int, fallback: str) -> str:
    """取分段内第 offset 屏（0 起）的动效名；越界回退 name，再回退 fallback。"""
    sequence = spec.get("sequence") or []
    if 0 <= offset < len(sequence):
        return sequence[offset]
    return _text(spec.get("name")) or fallback


def motion_css(manifest: Any, name: str) -> str:
    """把语义名翻成主题 CSS 认的动效名；主题没声明这一项时落到 "none"。

    写错的语义名不报错 —— 主题是声明方，漏写一个名字不该让整份报告画不出来；
    但 check_theme 会把它当规则错误拦住，作者在开发期就知道。
    """
    return motions_of(manifest).get(_text(name), "none")


def accepts_of(module: Any) -> List[str]:
    """返回兼容模块的匹配规则；模板模块的固定 inputs 不参与候选选择。"""
    if not _is_map(module):
        return []
    out: List[str] = []
    for entry in _seq(module.get("accepts")):
        name = _text(entry)
        if name:
            out.append(name)
    return out


def tier_of(definition: Any) -> str:
    tier = _text(definition.get("tier") if _is_map(definition) else "")
    return tier if tier in TIERS else ""


def options_schema(definition: Any) -> Dict[str, Dict[str, Any]]:
    """把 options 声明收成规范形状（编辑器据此渲染表单，不认识任何具体字段）。"""
    raw = definition.get("options") if _is_map(definition) else None
    if not _is_map(raw):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for key, spec in raw.items():
        name = _text(key, 40)
        if not name or not _is_map(spec):
            continue
        kind = _text(spec.get("type"), 20)
        if kind not in OPTION_TYPES:
            continue
        entry: Dict[str, Any] = {
            "type": kind,
            "default": spec.get("default"),
            "label": _text(spec.get("label"), 40) or name,
        }
        hint = _text(spec.get("hint"), 120)
        if hint:
            entry["hint"] = hint
        if kind in ("number", "range"):
            for bound in ("min", "max", "step"):
                if isinstance(spec.get(bound), (int, float)):
                    entry[bound] = spec[bound]
        if kind == "select":
            entry["choices"] = [
                {"value": choice.get("value"), "label": _text(choice.get("label"), 40)}
                for choice in _seq(spec.get("choices"))
                if _is_map(choice)
            ]
        out[name] = entry
    return out


def default_options(definition: Any) -> Dict[str, Any]:
    return {key: spec["default"] for key, spec in options_schema(definition).items()}


def default_data(definition: Any) -> Dict[str, Any]:
    raw = definition.get("data") if _is_map(definition) else None
    return values.sanitize(raw) if _is_map(raw) else {}


# --------------------------------------------------------------------------
# source 解析
# --------------------------------------------------------------------------

def prim_of(items: Dict[str, Any], item_id: str) -> str:
    item = items.get(item_id)
    return _text(item.get("prim"), 20) if _is_map(item) else ""


def has_payload(items: Dict[str, Any], item_id: str) -> bool:
    item = items.get(item_id)
    return _is_map(item) and _is_map(item.get("payload"))


def resolve_source(
    module: Dict[str, Any],
    wanted: str,
    items: Dict[str, Any],
    order: Iterable[Any],
) -> Tuple[str, str]:
    """定下这一块画哪一项。返回 (source, 失败原因)，成功时原因为空串。

    规则（REPORT-TEMPLATE-EDITOR-STANDARD §3.2 两种数据关系）：

    - 实例给了 source：必须命中本模块的 accepts 规则且数据存在；
    - 没给：按 accepts 顺序取第一个有数据的；
    - accepts 写 prim:<原语> 时，取数据层 order 里第一个匹配且有数据的项；
    - 模板模块使用固定 inputs，不允许通过 source 换数据。
    """
    if module.get("kind") == "template":
        return "", "模板模块使用固定 inputs，不能替换数据源"
    rules = accepts_of(module)
    if not rules:
        if wanted:
            return "", "这是装饰模块，不接受数据源"
        return "", ""

    if wanted:
        prim = prim_of(items, wanted)
        allowed = wanted in rules or any(
            rule.startswith(PRIM_PREFIX) and rule[len(PRIM_PREFIX):] == prim
            for rule in rules
        )
        if not allowed:
            return "", "「%s」不在这个模块能承接的清单里" % wanted
        if has_payload(items, wanted):
            return wanted, ""
        return "", "数据里没有「%s」这一项" % wanted

    for candidate in rules:
        if candidate.startswith(PRIM_PREFIX):
            prim = candidate[len(PRIM_PREFIX):]
            for item_id in order:
                name = _text(item_id)
                if prim_of(items, name) == prim and has_payload(items, name):
                    return name, ""
            continue
        if has_payload(items, candidate):
            return candidate, ""
    return "", "这个模块能承接的分析项都没有数据"


# --------------------------------------------------------------------------
# 实例构造
# --------------------------------------------------------------------------

def _merge_ops(module: Dict[str, Any], entry: Dict[str, Any]) -> Dict[str, Any]:
    merged = default_data(module)
    raw = entry.get("data")
    if _is_map(raw):
        merged = values.merge_ops(merged, values.sanitize(raw))
    return merged


def _merge_options(definition: Dict[str, Any], entry: Dict[str, Any]) -> Dict[str, Any]:
    merged = default_options(definition)
    raw = entry.get("options")
    if _is_map(raw):
        for key, value in raw.items():
            name = _text(key, 40)
            if name in merged:
                merged[name] = value
    return merged


def _repaint(instance: Dict[str, Any], items: Dict[str, Any]) -> None:
    """按当前的 source 与 ops 重算这一块的 payload。

    payload 是「建实例那一刻算好的快照」。换数据源、改 limit / drop / rename / unit
    之后不重算，就会出现「账改了、画面一格没动」—— 实测踩过：改 limit=2 存盘成功，
    榜还是 7 行。所以改 source 与改 ops 之后都必须调它一次。
    """
    source = _text(instance.get("source"))
    if not source or not has_payload(items, source):
        #  装饰模块、或者换到了没数据的项：没有数字可画。
        instance["payload"] = None
        return
    instance["payload"] = values.apply(
        items[source].get("payload"), prim_of(items, source), instance.get("ops") or {}
    )


def _content_instance(
    module_id: str,
    module: Dict[str, Any],
    tier: str,
    wanted: str,
    entry: Dict[str, Any],
    items: Dict[str, Any],
    order: List[str],
    where: str,
    issues: Issues,
) -> Optional[Dict[str, Any]]:
    ops = _merge_ops(module, entry)
    instance: Dict[str, Any] = {
        "module": module_id,
        "tier": tier,
        "source": "",
        "ops": ops,
        "options": _merge_options(module, entry),
        "payload": None,
    }
    if module.get("kind") == "template":
        resolved: Dict[str, Any] = {}
        raw_inputs = module.get("inputs")
        for alias, item_id in (raw_inputs.items() if _is_map(raw_inputs) else ()):
            name = _text(item_id)
            if not has_payload(items, name):
                issues.add(where, "input", "模板模块「%s」缺少固定输入「%s」" % (module_id, name))
                return None
            resolved[_text(alias)] = values.apply(
                items[name].get("payload"), prim_of(items, name), ops
            )
        instance["inputs"] = resolved
        return instance
    if not accepts_of(module):
        return instance

    source, reason = resolve_source(module, wanted, items, order)
    if reason:
        issues.add(where, "source", reason)
        return None
    instance["source"] = source
    _repaint(instance, items)
    return instance


def _screen_from_decl(
    manifest: Dict[str, Any],
    entry: Dict[str, Any],
    items: Dict[str, Any],
    order: List[str],
    issues: Issues,
    where: str,
    fallback_id: str,
) -> Optional[Dict[str, Any]]:
    """一条版式声明变成一屏（背景 + N 个内容模块）。逐条校验档位。"""
    tier = _text(entry.get("tier"))
    if tier not in TIERS:
        issues.add(where, "tier", "档位只能是 full / half / third，现在是「%s」" % (tier or "空"))
        return None

    screen_id = _text(entry.get("id")) or fallback_id
    modules = modules_of(manifest)
    slot_specs = slot_modules_of(manifest)

    if tier == "full":
        module_id = _text(entry.get("module"))
        module = modules.get(module_id)
        if not _is_map(module):
            issues.add(where, "module", "清单里没有「%s」这个模块" % (module_id or "空"))
            return None
        if tier_of(module) != "full":
            issues.add(
                where, "tier",
                "「%s」是 %s 档模块，放不进 full 屏" % (module_id, tier_of(module) or "未声明"),
            )
            return None
        instance = _content_instance(
            module_id, module, "full", _text(entry.get("source")),
            entry, items, order, where, issues,
        )
        if instance is None:
            return None
        return {"id": screen_id, "tier": "full", "background": None, "modules": [instance]}

    background_id = _text(entry.get("background"))
    slot_module = slot_specs.get(background_id)
    if not _is_map(slot_module):
        issues.add(
            where, "background",
            "%s 屏必须指定一个背景模块，现在是「%s」" % (tier, background_id or "空"),
        )
        return None
    if tier_of(slot_module) != tier:
        issues.add(
            where, "tier",
            "「%s」是 %s 档槽位模块，装不了 %s 页面" % (background_id, tier_of(slot_module) or "未声明", tier),
        )
        return None

    # 每个位置与 slotModules.slots 中的顺序一一对应；空值保留为空槽。
    slot_entries: List[Dict[str, Any]] = []
    for raw in _seq(entry.get("modules")):
        if _is_map(raw):
            slot_entry = dict(raw)
            module_id = _text(slot_entry.get("module"))
        else:
            slot_entry = {}
            module_id = _text(raw)
        if not module_id:
            slot_entries.append({"module": ""})
            continue
        slot_entry["module"] = module_id
        slot_entries.append(slot_entry)
    slot_entries = slot_entries[:MAX_SLOT_MODULES]

    slots = SLOTS[tier]
    if len(slot_entries) > slots:
        issues.add(
            where, "slots",
            "%s 屏最多 %d 个内容模块，现在 %d 个" % (tier, slots, len(slot_entries)),
        )
        return None

    instances: List[Dict[str, Any]] = []
    for slot, slot_entry in enumerate(slot_entries):
        module_id = _text(slot_entry.get("module"))
        if not module_id:
            instances.append({"module": "", "tier": tier, "source": "", "payload": None})
            continue
        module = modules.get(module_id)
        slot_where = "%s.%d" % (where, slot)
        if not _is_map(module):
            issues.add(slot_where, "module", "清单里没有「%s」这个模块" % module_id)
            return None
        if tier_of(module) != tier:
            issues.add(
                slot_where, "tier",
                "「%s」是 %s 档模块，只能放进 %s 背景的槽"
                % (module_id, tier_of(module) or "未声明", tier),
            )
            return None
        instance = _content_instance(
            module_id, module, tier, _text(slot_entry.get("source")),
            slot_entry, items, order, slot_where, issues,
        )
        if instance is None:
            return None
        instances.append(instance)

    return {
        "id": screen_id,
        "tier": tier,
        "background": {
            "module": background_id,
            "tier": tier,
        "options": _merge_options(slot_module, entry),
        },
        "modules": instances,
    }


def _theme_node_to_runtime(raw: Any, slot_modules: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize the public theme tree into the renderer's resolved-plan input."""
    if not _is_map(raw):
        return {}
    kind = _text(raw.get("kind"))
    if kind == "group":
        return {"group": _text(raw.get("group"))}
    if kind == "module":
        return {
            "id": _text(raw.get("id")), "tier": "full",
            "module": _text(raw.get("module")), "source": _text(raw.get("source")),
            "options": raw.get("options") if _is_map(raw.get("options")) else {},
            "data": raw.get("data") if _is_map(raw.get("data")) else {},
        }
    if kind == "slot-page":
        slot_module_id = _text(raw.get("slotModule"))
        slot_module = slot_modules.get(slot_module_id) or {}
        slot_ids = _seq(slot_module.get("slots")) if _is_map(slot_module) else ()
        contents = raw.get("contents") if _is_map(raw.get("contents")) else {}
        slots: List[Any] = []
        for slot_id in slot_ids:
            entry = contents.get(slot_id)
            if not _is_map(entry):
                slots.append({"module": ""})
            else:
                slots.append(dict(entry))
        return {
            "id": _text(raw.get("id")),
            "tier": tier_of(slot_module),
            "background": slot_module_id,
            "modules": slots,
            "options": raw.get("options") if _is_map(raw.get("options")) else {},
        }
    return {}


def _normalize_theme_manifest(manifest: Dict[str, Any]) -> Dict[str, Any]:
    """Prepare a format-1 theme tree for the internal layout evaluator."""
    if not isinstance(manifest.get("formatVersion"), int):
        raise LayoutError("主题清单的 formatVersion 必须是整数")
    groups = groups_of(manifest)
    slot_modules = slot_modules_of(manifest)
    normalized_groups: Dict[str, Dict[str, Any]] = {}
    for group_id, definition in groups.items():
        if not _is_map(definition):
            continue
        normalized_groups[group_id] = {
            "motion": definition.get("motion"),
            "items": [
                _theme_node_to_runtime(node, slot_modules)
                for node in _seq(definition.get("items"))
            ],
        }
    out = dict(manifest)
    out["groups"] = normalized_groups
    out["_defaultItems"] = [
        _theme_node_to_runtime(node, slot_modules)
        for node in _seq(manifest.get("defaultPlan"))
    ]
    return out


# --------------------------------------------------------------------------
# 清单默认版式组装
# --------------------------------------------------------------------------

def _default_tree(
    manifest: Dict[str, Any],
    group_id: str,
    items: Dict[str, Any],
    order: List[str],
    issues: Issues,
    depth: int = 0,
    path: str = "",
    inherited: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    group = groups_of(manifest).get(group_id)
    where = path or group_id
    if not _is_map(group):
        issues.add(where, "group", "清单里没有「%s」这个模块组" % group_id)
        return None
    if depth >= MAX_DEPTH:
        issues.add(where, "depth", "模块组嵌套超过 %d 层" % MAX_DEPTH)
        return None

    raw_items = _seq(group.get("items"))
    if not raw_items:
        issues.add(where, "group", "模块组「%s」是空的" % group_id)
        return None
    own = motion_spec(group.get("motion"))
    spec = own if own["name"] else (inherited or {})

    entries: List[Dict[str, Any]] = []
    for index, entry in enumerate(raw_items):
        here = "%s.%d" % (where, index)
        if not _is_map(entry):
            issues.add(here, "item", "模块组里有一项不是对象")
            continue
        nested = _text(entry.get("group"))
        if nested:
            child = _default_tree(
                manifest, nested, items, order, issues, depth + 1, here, spec,
            )
            if child is not None:
                entries.append({"kind": "group", "node": child})
            continue
        screen = _screen_from_decl(
            manifest, entry, items, order, issues, here,
            fallback_id="%s-%d" % (group_id, index),
        )
        if screen is not None:
            entries.append({"kind": "screen", "node": screen})

    if not entries:
        return None
    #: 组没写动效就沿用父组的 —— 嵌套组通常是「大章套小节」，读者不该在
    #: 章与节之间看到动画风格突然换掉。只有最外层的根组才回退到全局默认。
    return {
        "kind": "group",
        "id": group_id,
        "motion": spec,
        "items": entries,
    }


# --------------------------------------------------------------------------
# 过渡解析
# --------------------------------------------------------------------------

def _flatten(
    node: Dict[str, Any],
    out: List[Dict[str, Any]],
    inherited: Dict[str, Any],
    path: str = "",
) -> None:
    """把树压成屏列表，同时记下每屏的归属分段与分段的动效规格。

    `path` 是**分段节点的树内地址**，用来区分「两个恰好同名的分段」：plan 里可以
    连续出现两个 `chapter-two`，也可以连续出现两个匿名分段，它们是两段而不是一段。
    旧实现拿组 id 当分段身份，这两种情况都会被并成一段（交界处的切口就消失了），
    所以这里用地址而不是 id 来判「相邻两屏是否同段」。
    """
    own = motion_spec(node.get("motion"))
    spec = own if own["name"] else inherited
    here = path or "root"
    for index, entry in enumerate(node.get("items") or ()):
        child = "%s.%d" % (here, index)
        if entry.get("kind") == "group":
            _flatten(entry.get("node") or {}, out, spec, child)
            continue
        screen = dict(entry.get("node") or {})
        screen["_owner"] = here
        screen["_ownerId"] = _text(node.get("id"))
        screen["_motion"] = spec
        out.append(screen)


def _assign_motion(
    scenes: List[Dict[str, Any]],
    manifest: Dict[str, Any],
    fallback: str,
) -> None:
    """给每屏算出它的动效与所在分段的边界位置。

    分段的判定是「相邻两屏归属同一个组」：同一段内按 `sequence[段内序号]` 取动效，
    段的交界处（也就是相邻两屏不属于同一组的位置）用 `defaultMotion` 打一记切口 ——
    读者在这里应该感到「翻了一章」，而不是被继续推着走。

    例外：段自己声明了 `sequence` 时，段序就是作者对每一屏的明确安排，
    此时段首屏也按序列走，不再被默认动效覆盖。
    """
    owners = [scene.get("_owner") for scene in scenes]
    #  先把每一段的首尾算出来：sequence 要按「段内第几屏」取，
    #  而压平之后只剩「相邻是否同段」，看不出段有多长。
    runs: List[Tuple[int, int]] = []
    start = 0
    for index in range(1, len(scenes)):
        if owners[index] != owners[index - 1]:
            runs.append((start, index - 1))
            start = index
    if scenes:
        runs.append((start, len(scenes) - 1))
    span = {}
    for first, last in runs:
        for index in range(first, last + 1):
            span[index] = (first, last)

    for index, scene in enumerate(scenes):
        spec = scene.pop("_motion", None) or {}
        #: `_owner` 是分段节点的树内地址（判身份用），`_ownerId` 是它声明的组名
        #: （给编辑器还原分段用，匿名分段为空串）。
        scene.pop("_owner", None)
        owner = scene.pop("_ownerId", None)
        first, last = span.get(index, (index, index))
        offset = index - first
        sequence = spec.get("sequence") or []
        if sequence:
            name = _motion_at(spec, offset, fallback)
        elif index == 0 or first == index:
            #: 段首屏：全局首屏用本段的动效，其余段首用 fallback（默认动效）——
            #: 「跨进新的一段」用一次硬切，读者能感觉到翻了一章；段内其余屏用段自己的动效。
            #: 想让某段首屏也用别的动效，就写 sequence（sequence[0] 正是段首屏）。
            name = (spec.get("name") or fallback) if index == 0 else fallback
        else:
            name = _motion_at(spec, offset, fallback)
        #: 组 id 与段边界一并带出去：编辑器物化自定义版式时要靠它们精确还原分组，
        #: 主题要靠 groupBoundary 决定「这一屏是接上还是断开」。
        scene["group"] = owner or ""
        if last == first:
            scene["groupBoundary"] = "cut"
        elif index == first:
            scene["groupBoundary"] = "start"
        elif index == last:
            scene["groupBoundary"] = "end"
        else:
            scene["groupBoundary"] = "inside"
        scene["motion"] = {
            "name": name,
            "css": motion_css(manifest, name),
            "params": dict(spec.get("params") or {}),
        }


# --------------------------------------------------------------------------
# plan（用户版式）
# --------------------------------------------------------------------------

def normalize_plan(plan: Any, theme_id: str) -> Dict[str, Any]:
    """把磁盘上的 plan 收成规范形状。认不出的键一律丢，不报错（plan 是用户可手改的文件）。"""
    empty = {
        "version": LAYOUT_VERSION,
        "theme": theme_id,
        "mode": MODE_DEFAULT,
        "overrides": {},
    }
    if not _is_map(plan):
        return empty

    declared = _text(plan.get("mode"))
    has_items = isinstance(plan.get("items"), list) and bool(plan.get("items"))
    if declared in MODES:
        mode = declared
    else:
        mode = MODE_CUSTOM if has_items else MODE_DEFAULT

    out: Dict[str, Any] = {
        "version": LAYOUT_VERSION,
        "theme": _text(plan.get("theme")) or theme_id,
        "mode": mode,
        "overrides": {},
    }

    raw_overrides = plan.get("overrides")
    if _is_map(raw_overrides):
        for key, value in raw_overrides.items():
            name = _text(key)
            if not name or not _is_map(value):
                continue
            entry: Dict[str, Any] = {}
            #  source：这一块改画哪一项（§5.3「换模块不切 custom」与 §5.4.3 的
            #  「用哪一项」下拉都落在这一条上）。能不能接由布局引擎按模块 accepts 校验，
            #  这里只收形状 —— plan 是用户可手改的文件，收形状时不该替他判业务。
            source = _text(value.get("source"))
            if source:
                entry["source"] = source
            if _is_map(value.get("data")):
                entry["data"] = values.sanitize(value.get("data"))
            if _is_map(value.get("options")):
                entry["options"] = dict(value.get("options"))
            if entry:
                out["overrides"][name] = entry

    if mode == MODE_CUSTOM:
        cleaned = [
            _clean_plan_item(item) for item in _seq(plan.get("items")) if _is_map(item)
        ]
        out["items"] = cleaned[:MAX_SCENES]
    return out


def _clean_plan_item(raw: Dict[str, Any]) -> Dict[str, Any]:
    """递归裁一条 plan 节点：要么是分段，要么是一屏。

    判定只看形状：带 `items` 的就是分段。分段可以引用清单里的组（`group`），
    也可以不引用（匿名分段，编辑器把一串原本连着的屏物化出来时就是这种）——
    后者过去靠伪造 `custom-*` 假组名表达，现在直接省掉 group 这一个键。
    """
    nested = _text(raw.get("group"))
    children_raw = _seq(raw.get("items"))
    if nested or children_raw:
        children = [
            _clean_plan_item(item) for item in children_raw if _is_map(item)
        ]
        out: Dict[str, Any] = {"items": children[:MAX_SCENES]}
        if nested:
            out = {"group": nested, "items": children[:MAX_SCENES]}
        motion = motion_spec(raw.get("motion"))
        if motion["name"] or motion["sequence"] or motion["params"]:
            out["motion"] = motion
        return out

    tier = _text(raw.get("tier"))
    out = {"tier": tier if tier in TIERS else ""}
    screen_id = _text(raw.get("id"))
    if screen_id:
        out["id"] = screen_id
    if tier == "full":
        out["module"] = _text(raw.get("module"))
        source = _text(raw.get("source"))
        if source:
            out["source"] = source
    else:
        background = _text(raw.get("background"))
        if background:
            out["background"] = background
        cleaned_slots: List[Any] = []
        for entry in _seq(raw.get("modules")):
            if _is_map(entry):
                slot: Dict[str, Any] = {"module": _text(entry.get("module"))}
                for key in ("source",):
                    value = _text(entry.get(key))
                    if value:
                        slot[key] = value
                if _is_map(entry.get("data")):
                    slot["data"] = values.sanitize(entry.get("data"))
                if _is_map(entry.get("options")):
                    slot["options"] = dict(entry.get("options"))
                cleaned_slots.append(slot)
                continue
            name = _text(entry)
            if name:
                cleaned_slots.append(name)
        out["modules"] = cleaned_slots[:MAX_SLOT_MODULES]
    if _is_map(raw.get("data")):
        out["data"] = values.sanitize(raw.get("data"))
    if _is_map(raw.get("options")):
        out["options"] = dict(raw.get("options"))
    return out


def _plan_tree(
    manifest: Dict[str, Any],
    raw_items: List[Dict[str, Any]],
    items: Dict[str, Any],
    order: List[str],
    issues: Issues,
) -> Optional[Dict[str, Any]]:
    """custom 模式：用户存下来的整棵树，逐屏按清单校验后重建。"""

    def walk(
        nodes: List[Dict[str, Any]],
        depth: int,
        path: str,
        inherited: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for index, raw in enumerate(nodes):
            here = "%s.%d" % (path, index) if path else "%d" % index
            nested = _text(raw.get("group"))
            children = [item for item in _seq(raw.get("items")) if _is_map(item)]
            if nested or children:
                if depth >= MAX_DEPTH:
                    issues.add(here, "depth", "模块组嵌套超过 %d 层" % MAX_DEPTH)
                    continue
                declared = groups_of(manifest).get(nested) or {}
                #: 与 _default_tree 同一条规则：没写就沿用父段，根段才回退默认。
                #: 分段自己的声明优先于清单里同名组的声明 —— 用户在编辑器里
                #: 改过这一段的动效，存下来的就该是这一份。
                own = motion_spec(raw.get("motion"))
                spec = own if own["name"] else motion_spec(declared.get("motion"))
                if not spec["name"]:
                    spec = inherited
                inner = walk(children, depth + 1, here, spec)
                if not inner:
                    issues.add(here, "group", "分段「%s」是空的，已跳过" % (nested or here))
                    continue
                out.append({
                    "kind": "group",
                    "node": {
                        "kind": "group",
                        "id": nested,
                        "motion": spec,
                        "items": inner,
                    },
                })
                continue
            screen = _screen_from_decl(
                manifest, raw, items, order, issues, here,
                fallback_id="c-" + here.replace(".", "-"),
            )
            if screen is not None:
                if raw.get("id"):
                    screen["id"] = raw["id"]
                out.append({"kind": "screen", "node": screen})
        return out

    entries = walk(raw_items, 0, "", motion_spec(None))
    if not entries:
        return None
    return {
        "kind": "group",
        "id": "",
        "motion": motion_spec(None),
        "items": entries,
    }


def _apply_overrides(
    node: Dict[str, Any],
    manifest: Dict[str, Any],
    overrides: Dict[str, Any],
    items: Dict[str, Any],
    order: List[str],
    issues: Issues,
) -> None:
    """default 模式：按实例 id 把 overrides 合进树。合不上的丢弃并记账（§6.6 issues）。"""

    def patch(instance: Dict[str, Any], candidate: str) -> bool:
        raw = overrides.get(candidate)
        if not _is_map(raw):
            return False
        touched = False
        #  先换数据源再合 ops：换源之后 ops 要落到新的那一项上。
        wanted = _text(raw.get("source"))
        if wanted:
            module_id = _text(instance.get("module"))
            module = modules_of(manifest).get(module_id)
            if not _is_map(module):
                issues.add(candidate, "source", "主题里没有「%s」这个模块" % module_id)
            else:
                #  能不能接由这一层按模块 accepts 判：不在规则里的项接不了、
                #  没数据的项也接不了 —— 两种都由 resolve_source
                #  给出人话原因，这里原样记进 issues。
                source, reason = resolve_source(module, wanted, items, order)
                if reason:
                    issues.add(candidate, "source", reason)
                elif source != instance.get("source"):
                    instance["source"] = source
                    touched = True
        if _is_map(raw.get("data")):
            instance["ops"] = values.merge_ops(instance.get("ops") or {}, raw["data"])
            touched = True
        #  改完 source / ops 必须重算 payload。payload 是建实例那一刻
        #  （_content_instance）按 source 与 ops 算出来的，这里只改记录不重算的话，
        #  换 source、改 limit / drop / rename / unit 就都只改了账、画面一格不动 ——
        #  预览明明重画了却看不出任何变化。实测踩过：改 limit=2 存盘成功，榜还是 7 行。
        if touched:
            _repaint(instance, items)
        if _is_map(raw.get("options")):
            merged = dict(instance.get("options") or {})
            for key, value in raw["options"].items():
                if key in merged:
                    merged[key] = value
            instance["options"] = merged
        return True

    used: set = set()

    def walk(group: Dict[str, Any]) -> None:
        for entry in group.get("items") or ():
            if entry.get("kind") == "group":
                walk(entry.get("node") or {})
                continue
            screen = entry.get("node") or {}
            instances = screen.get("modules") or ()
            single = len(instances) == 1
            for slot, instance in enumerate(instances):
                candidates = [
                    "%s.%d" % (screen.get("id"), slot),
                ]
                if single:
                    candidates.insert(0, screen.get("id"))
                for candidate in candidates:
                    if candidate and patch(instance, candidate):
                        used.add(candidate)

    walk(node)
    for key in overrides:
        if key not in used:
            issues.add(
                key, "override",
                "默认版式里没有 id 为「%s」的实例，这条改动已忽略" % key,
            )


# --------------------------------------------------------------------------
# 对外入口
# --------------------------------------------------------------------------

def build(
    manifest: Any,
    plan: Any = None,
    items: Any = None,
    order: Any = None,
    viewport: str = VIEWPORT_DECK,
) -> Dict[str, Any]:
    """把清单与 plan 合成可渲染的屏树。

    返回 {theme, mode, standard, motion, viewport, scenes, issues}。
    scenes 是扁平列表，每屏的 motion 与 groupBoundary 已算好，主题不需要再理解嵌套。
    viewport 是给舞台的读数：`deck` = 成品的整屏翻页，`flat` = 编辑器里的长条预览。
    """
    if not _is_map(manifest):
        raise LayoutError("主题清单不是一个对象")

    standard = manifest.get("formatVersion")
    #: 只认整数 1。字符串 "1" 曾经被放行过，但契约 v4 起「一个概念只有一种写法」，
    #: 而且 `_normalize_theme_manifest` 本来就只认整数——两处判断不一致时，
    #: 作者会拿到一句「缺少 formatVersion」的误导信息（明明写了，只是写成了字符串）。
    if not isinstance(standard, int) or isinstance(standard, bool):
        raise LayoutError(
            "主题清单的 formatVersion 必须是整数 %d，现在是 %s"
            % (STANDARD, type(standard).__name__)
        )
    if standard != STANDARD:
        raise LayoutError(
            "主题清单格式版本是 %s，本程序只支持 %d" % (standard, STANDARD)
        )

    manifest = _normalize_theme_manifest(manifest)
    if "defaultPlan" not in manifest:
        raise LayoutError("主题清单缺少 defaultPlan")
    manifest_groups = groups_of(manifest)
    default_items = manifest.get("_defaultItems") or []
    default_root = "__default__"
    if len(default_items) == 1 and default_items[0].get("group"):
        default_root = _text(default_items[0].get("group"))
    else:
        manifest_groups[default_root] = {
            "motion": motion_spec({"name": default_motion(manifest)}),
            "items": default_items,
        }

    item_map: Dict[str, Any] = items if _is_map(items) else {}
    item_order = [name for name in (_text(entry) for entry in _seq(order)) if name]
    if not item_order:
        item_order = list(item_map.keys())

    theme_id = _text(manifest.get("id"))
    issues = Issues()
    fallback = default_motion(manifest)
    normalized = normalize_plan(plan, theme_id)

    node: Optional[Dict[str, Any]] = None
    mode = MODE_DEFAULT

    if normalized["mode"] == MODE_CUSTOM and normalized.get("items"):
        if normalized["theme"] and normalized["theme"] != theme_id:
            issues.add(
                "theme", "theme",
                "这份版式属于主题「%s」，不是「%s」" % (normalized["theme"], theme_id),
            )
        else:
            tree = _plan_tree(manifest, normalized["items"], item_map, item_order, issues)
            if tree is not None:
                node = tree
                mode = MODE_CUSTOM

    if node is None:
        mode = MODE_DEFAULT
        node = _default_tree(manifest, default_root, item_map, item_order, issues)
        if node is None:
            detail = "；".join(issue["message"] for issue in issues[:3]) or "没有可用的屏"
            raise LayoutError("主题的默认版式无法解析：%s" % detail)
        if normalized["overrides"]:
            _apply_overrides(
                node, manifest, normalized["overrides"], item_map, item_order, issues
            )

    scenes: List[Dict[str, Any]] = []
    _flatten(node, scenes, motion_spec(None))
    _assign_motion(scenes, manifest, fallback)

    for index, scene in enumerate(scenes):
        scene["index"] = index
        scene["no"] = "%02d" % (index + 1)

    return {
        "theme": theme_id,
        "mode": mode,
        "standard": STANDARD,
        "motion": motion_spec({"name": fallback}),
        "viewport": VIEWPORT_FLAT if viewport == VIEWPORT_FLAT else VIEWPORT_DECK,
        "scenes": scenes,
        "issues": list(issues),
    }
