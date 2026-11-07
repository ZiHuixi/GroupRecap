"""版式解析：把主题清单（manifest）与用户版式（plan）合成一棵可直接渲染的屏树。

分工（见 docs/THEME-CONTRACT.md）：

- 主题声明有哪些模块、哪些背景、默认版式长什么样、模块有哪些可调项。
- 用户通过 plan 记录改动（default 模式只存 overrides，custom 模式存整棵树）。
- 本模块把两者合起来，解析成一条扁平的屏列表，并把每个内容模块实例要用哪一项
  （source）、那一项的数据（payload）、值级操作（ops）、外观选项（options）全部算好。

主题拿到结果只管画，不再做任何解析。这也正是这里不再有第二份 JS 实现的原因。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import values

STANDARD = 1
LAYOUT_VERSION = 3
MODE_DEFAULT = "default"
MODE_CUSTOM = "custom"
MODES = (MODE_DEFAULT, MODE_CUSTOM)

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


def backgrounds_of(manifest: Any) -> Dict[str, Dict[str, Any]]:
    raw = manifest.get("backgrounds") if _is_map(manifest) else None
    return raw if _is_map(raw) else {}


def groups_of(manifest: Any) -> Dict[str, Dict[str, Any]]:
    raw = manifest.get("groups") if _is_map(manifest) else None
    return raw if _is_map(raw) else {}


def transitions_of(manifest: Any) -> Dict[str, str]:
    raw = manifest.get("transitions") if _is_map(manifest) else None
    if not _is_map(raw):
        return {}
    return {str(key): str(value) for key, value in raw.items()}


def default_transition(manifest: Any) -> str:
    names = transitions_of(manifest)
    name = _text(manifest.get("defaultTransition") if _is_map(manifest) else "")
    if name and name in names:
        return name
    return next(iter(names), "")


def uses_of(module: Any) -> List[str]:
    """模块能承接的分析项白名单。空数组 = 装饰模块（不吃数据）。"""
    if not _is_map(module):
        return []
    out: List[str] = []
    for entry in _seq(module.get("uses")):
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

    规则（THEME-CONTRACT §3.4）：

    - 实例给了 source：必须在本模块的 uses 里且数据存在；
    - 没给：按 uses 顺序取第一个有数据的；
    - uses 里写的是 prim:<原语>：取数据层 order 里第一个该原语且有数据的项；
    - uses 为空：装饰模块，source 为空串，这是合法的。
    """
    uses = uses_of(module)
    if not uses:
        if wanted:
            return "", "这是装饰模块，不接受数据源"
        return "", ""

    if wanted:
        if wanted not in uses:
            return "", "「%s」不在这个模块能承接的清单里" % wanted
        if has_payload(items, wanted):
            return wanted, ""
        return "", "数据里没有「%s」这一项" % wanted

    for candidate in uses:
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
    if not uses_of(module):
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
    backgrounds = backgrounds_of(manifest)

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
    background = backgrounds.get(background_id)
    if not _is_map(background):
        issues.add(
            where, "background",
            "%s 屏必须指定一个背景模块，现在是「%s」" % (tier, background_id or "空"),
        )
        return None
    if tier_of(background) != tier:
        issues.add(
            where, "tier",
            "「%s」是 %s 档背景，装不了 %s 屏" % (background_id, tier_of(background) or "未声明", tier),
        )
        return None

    # 槽里可以写模块 id（"half-dist"），也可以写完整一条
    # {"module": "half-dist", "source": "time.hour"} —— 两个槽要放同一族的
    # 两项时后者是唯一办法，不然两槽都按 uses 顺序解析出同一项。
    slot_entries: List[Dict[str, Any]] = []
    for raw in _seq(entry.get("modules")):
        if _is_map(raw):
            slot_entry = dict(raw)
            module_id = _text(slot_entry.get("module"))
        else:
            slot_entry = {}
            module_id = _text(raw)
        if not module_id:
            issues.add(where, "module", "槽位里有一项没有写模块 id")
            return None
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
            "options": _merge_options(background, entry),
        },
        "modules": instances,
    }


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
    inherited: str = "",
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

    entries: List[Dict[str, Any]] = []
    for index, entry in enumerate(raw_items):
        here = "%s.%d" % (where, index)
        if not _is_map(entry):
            issues.add(here, "item", "模块组里有一项不是对象")
            continue
        nested = _text(entry.get("group"))
        if nested:
            child = _default_tree(
                manifest, nested, items, order, issues, depth + 1, here,
                _text(group.get("transition")) or inherited,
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
    #: 组没写过渡就沿用父组的 —— 嵌套组通常是「大章套小节」，读者不该在
    #: 章与节之间看到动画风格突然换掉。只有最外层的根组才回退到全局默认。
    return {
        "kind": "group",
        "id": group_id,
        "transition": _text(group.get("transition")) or inherited or default_transition(manifest),
        "transitionOptions": bool(group.get("transitionOptions")),
        "items": entries,
    }


# --------------------------------------------------------------------------
# 过渡解析
# --------------------------------------------------------------------------

def _flatten(node: Dict[str, Any], out: List[Dict[str, Any]], inherited: str) -> None:
    """把树压成屏列表，同时记下每屏的归属组与归属组的过渡。"""
    transition = _text(node.get("transition")) or inherited
    for entry in node.get("items") or ():
        if entry.get("kind") == "group":
            _flatten(entry.get("node") or {}, out, transition)
            continue
        screen = dict(entry.get("node") or {})
        screen["_owner"] = _text(node.get("id"))
        screen["_ownerTransition"] = transition
        out.append(screen)


def _assign_transitions(scenes: List[Dict[str, Any]], fallback: str) -> None:
    """唯一规则：相邻两屏归属同一组就用该组过渡；不同组就用默认过渡。"""
    owners = [scene.get("_owner") for scene in scenes]
    for index, scene in enumerate(scenes):
        own = scene.pop("_ownerTransition", fallback) or fallback
        owner = scene.pop("_owner", None)
        #: 组 id 与组自己的过渡一并带出去：编辑器把自定义版式物化（插屏/删屏）
        #: 时要靠它们精确还原分组。压平之后就再也拿不回来了（屏级等价但分组不等价）。
        scene["group"] = owner or ""
        scene["groupTransition"] = own
        if index == 0:
            scene["transition"] = own
            continue
        scene["transition"] = own if owners[index - 1] == owners[index] else fallback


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
            #  「用哪一项」下拉都落在这一条上）。能不能接由布局引擎按模块 uses 校验，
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
    """递归裁一条 plan 节点：要么是组，要么是一屏。"""
    nested = _text(raw.get("group"))
    if nested:
        children = [
            _clean_plan_item(item) for item in _seq(raw.get("items")) if _is_map(item)
        ]
        out: Dict[str, Any] = {"group": nested, "items": children[:MAX_SCENES]}
        transition = _text(raw.get("transition"))
        if transition:
            out["transition"] = transition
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
                if slot["module"]:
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

    def walk(nodes: List[Dict[str, Any]], depth: int, path: str, inherited: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for index, raw in enumerate(nodes):
            here = "%s.%d" % (path, index) if path else "%d" % index
            nested = _text(raw.get("group"))
            if nested:
                if depth >= MAX_DEPTH:
                    issues.add(here, "depth", "模块组嵌套超过 %d 层" % MAX_DEPTH)
                    continue
                children = [item for item in _seq(raw.get("items")) if _is_map(item)]
                declared = groups_of(manifest).get(nested) or {}
                #: 与 _default_tree 同一条规则：没写就沿用父组，根组才回退默认。
                owner = (
                    _text(raw.get("transition"))
                    or _text(declared.get("transition"))
                    or inherited
                    or default_transition(manifest)
                )
                inner = walk(children, depth + 1, here, owner)
                if not inner:
                    issues.add(here, "group", "模块组「%s」是空的，已跳过" % nested)
                    continue
                out.append({
                    "kind": "group",
                    "node": {
                        "kind": "group",
                        "id": nested,
                        "transition": owner,
                        "transitionOptions": bool(
                            raw.get("transitionOptions") or declared.get("transitionOptions")
                        ),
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

    entries = walk(raw_items, 0, "", "")
    if not entries:
        return None
    return {
        "kind": "group",
        "id": "custom",
        "transition": default_transition(manifest),
        "transitionOptions": False,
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
    """default 模式：按实例 id 把 overrides 合进树。合不上的丢弃并记账（§8）。"""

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
                #  能不能接由这一层按模块 uses 判：装饰模块不接受数据源、
                #  不在 uses 里的项接不了、没数据的项也接不了 —— 三种都由 resolve_source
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
) -> Dict[str, Any]:
    """把清单与 plan 合成可渲染的屏树。

    返回 {theme, mode, standard, transition, scenes, issues}。
    scenes 是扁平列表，每屏的 transition 已算好，主题不需要再理解嵌套。
    """
    if not _is_map(manifest):
        raise LayoutError("主题清单不是一个对象")

    standard = manifest.get("standard")
    if standard not in (STANDARD, "1", 1):
        raise LayoutError(
            "主题清单要求的标准版本是 %s，本程序只支持 %d" % (standard, STANDARD)
        )

    item_map: Dict[str, Any] = items if _is_map(items) else {}
    item_order = [name for name in (_text(entry) for entry in _seq(order)) if name]
    if not item_order:
        item_order = list(item_map.keys())

    theme_id = _text(manifest.get("id"))
    issues = Issues()
    fallback = default_transition(manifest)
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
        layout_id = _text(manifest.get("layout"))
        if not layout_id:
            raise LayoutError("主题清单没有 layout")
        node = _default_tree(manifest, layout_id, item_map, item_order, issues)
        if node is None:
            detail = "；".join(issue["message"] for issue in issues[:3]) or "没有可用的屏"
            raise LayoutError("主题的默认版式无法解析：%s" % detail)
        if normalized["overrides"]:
            _apply_overrides(
                node, manifest, normalized["overrides"], item_map, item_order, issues
            )

    scenes: List[Dict[str, Any]] = []
    _flatten(node, scenes, fallback)
    _assign_transitions(scenes, fallback)

    for index, scene in enumerate(scenes):
        scene["index"] = index
        scene["no"] = "%02d" % (index + 1)

    return {
        "theme": theme_id,
        "mode": mode,
        "standard": STANDARD,
        "transition": fallback,
        "scenes": scenes,
        "issues": list(issues),
    }
