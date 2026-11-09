# -*- coding: utf-8 -*-
"""值级操作：一个已选定的分析项，它内部的数据怎么调。

这是**数据层**的职责，不是主题的职责。分工见
docs/REPORT-TEMPLATE-EDITOR-STANDARD.md §3.2 与 §3.6：

    选哪一项      → 主题（模块的 accepts / inputs、实例的 source）
    这一项怎么画  → 主题（模块的 CSS/JS）
    这一项内部的数据怎么调 → 本文件

四种操作，各有严格的适用面。宁可禁止，也不让用户做出一张「看起来正常但事实
错误」的图 —— 折线少一个点就不是那条折线，所以 series 只许截断长度，不许删点。

    操作      含义                        适用面
    drop      按 key 划掉一行，名次重排      有行可寻址的原语（rank/person/pairs/cloud）
    rename    改这一行的显示文字，不动数值  同上，但只能改白名单里的文本字段
    limit     只取前 N 条                  有序列的原语（另有连续型的区间限制）
    caption   改 unit 与 note              全部原语

三条铁律（§2.4.3）：

    R4 名次重排 —— drop 之后从 1 重新编号，画面上不留空号
    R5 只影响这一处 —— 同一个分析项的两个实例各有各的操作集
    R6 只改显示不改事实 —— value 永远不被碰到，也不许手动调顺序

R6 由实现保证：本文件里没有任何一处写 row["value"]。
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Tuple

#: 各原语里「承载序列」的键。没有条目的原语（stat / record / compare / meta）
#: 没有可寻址的单条，只能改标题与附注。
ROW_SLOTS: Dict[str, str] = {
    "rank": "rows",
    "person": "rows",
    "pairs": "pairs",
    "cloud": "words",
    "dist": "bins",
    "series": "points",
    "calendar": "cells",
    "graph": "nodes",
}

#: 一行的「地址」字段，按优先级从高到低。前四个是人物行（私密档用 uin、
#: 匿名档用假名、词云用 word），后两个是非人物行。
ROW_KEY_FIELDS: Tuple[str, ...] = ("key", "sender_key", "uin", "name", "label", "word", "x")

#: 可以按行改写的文本字段。顺序即编辑器表单里的顺序。
RENAME_FIELDS: Dict[str, Tuple[str, ...]] = {
    "rank": ("name", "label"),
    "person": ("name", "label"),
    "pairs": ("name", "label"),
    "cloud": ("label", "word"),
    "record": ("who", "text"),
}

#: limit 的合法区间（下界, 上界）。不在表里的原语不许 limit。
LIMIT_RANGE: Dict[str, Tuple[int, int]] = {
    "rank": (1, 50),
    "person": (1, 50),
    "pairs": (1, 50),
    "cloud": (1, 200),
    "dist": (1, 20),
    "series": (2, 60),
    "graph": (2, 20),
}

#: 每种原语开放哪些操作。编辑器据此生成面板，**不需要认识任何具体字段**。
OPS: Dict[str, Tuple[str, ...]] = {
    "rank": ("drop", "rename", "limit", "caption"),
    "person": ("drop", "rename", "limit", "caption"),
    "pairs": ("drop", "rename", "limit", "caption"),
    "cloud": ("drop", "rename", "limit", "caption"),
    "record": ("rename", "caption"),
    "stat": ("caption",),
    "compare": ("caption",),
    "meta": ("caption",),
    "dist": ("limit", "caption"),
    "series": ("limit", "caption"),
    "calendar": ("caption",),
    "graph": ("limit", "caption"),
}

#: 用户手打进来的文字上限。
MAX_TEXT = 120


def capabilities() -> Dict[str, Dict[str, Any]]:
    """给编辑器用的能力表。前端照着它渲染表单，不写死任何一项。"""

    out: Dict[str, Dict[str, Any]] = {}
    for prim, ops in OPS.items():
        span = LIMIT_RANGE.get(prim)
        out[prim] = {
            "ops": list(ops),
            "slot": ROW_SLOTS.get(prim),
            "rename": list(RENAME_FIELDS.get(prim, ())),
            "limit": {"min": span[0], "max": span[1]} if span else None,
        }
    return out


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    """裁一段用户手打的文字。非字符串一律当没写。"""

    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _row_key(row: Mapping[str, Any]) -> str:
    """一行的地址。编辑器、drop、rename 用同一套退化链。"""

    for field in ROW_KEY_FIELDS:
        value = row.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _seq_slot(payload: Mapping[str, Any], prim: str) -> Optional[str]:
    slot = ROW_SLOTS.get(prim)
    if not slot:
        return None
    return slot if isinstance(payload.get(slot), list) else None


def apply(payload: Any, prim: str, ops: Any) -> Any:
    """把一个模块实例的值级操作套到 payload 上，返回**新的** payload。

    纯函数：入参一个字节都不动。没有实际操作时原样返回入参本身，让调用方
    能用 is 判断「没变」。
    """

    if not isinstance(payload, dict) or not isinstance(ops, dict) or not ops:
        return payload
    allowed = OPS.get(prim, ())
    if not allowed:
        return payload

    changed = False
    out = payload

    # ---- caption：改 unit / note
    if "caption" in allowed:
        patch: Dict[str, Any] = {}
        raw_unit = _text(ops.get("unit"), 24)
        if raw_unit and raw_unit != payload.get("unit"):
            patch["unit"] = raw_unit
        raw_note = _text(ops.get("note"))
        if raw_note and raw_note != payload.get("note"):
            patch["note"] = raw_note
        if patch:
            out = dict(out, **patch)
            changed = True

    slot = _seq_slot(payload, prim)
    if slot is None:
        return out

    rows: List[Any] = out[slot]
    new_rows: List[Any] = list(rows)
    dropped = False

    # ---- drop：按 key 划掉
    if "drop" in allowed:
        raw = ops.get("drop")
        if isinstance(raw, list) and raw:
            drop_set = {str(x) for x in raw if isinstance(x, (str, int)) and not isinstance(x, bool)}
            if drop_set:
                kept = [
                    row
                    for row in new_rows
                    if not (isinstance(row, dict) and _row_key(row) in drop_set)
                ]
                if len(kept) != len(new_rows):
                    new_rows = kept
                    dropped = True
                    changed = True

    # ---- rename：改这一行的显示文字
    if "rename" in allowed:
        raw = ops.get("rename")
        fields = RENAME_FIELDS.get(prim, ())
        if isinstance(raw, dict) and raw and fields:
            rewritten: List[Any] = []
            for row in new_rows:
                if not isinstance(row, dict):
                    rewritten.append(row)
                    continue
                patch = raw.get(_row_key(row))
                if not isinstance(patch, dict):
                    rewritten.append(row)
                    continue
                merged = dict(row)
                touched = False
                for field in fields:
                    text = _text(patch.get(field))
                    if text and text != row.get(field):
                        merged[field] = text
                        touched = True
                if touched:
                    rewritten.append(merged)
                    changed = True
                else:
                    rewritten.append(row)
            new_rows = rewritten

    # ---- limit：截断长度。放在最后，前面两种操作先做完再数条数。
    if "limit" in allowed:
        span = LIMIT_RANGE.get(prim)
        raw_limit = ops.get("limit")
        if span and isinstance(raw_limit, int) and not isinstance(raw_limit, bool):
            capped = max(span[0], min(span[1], raw_limit))
            if capped < len(new_rows):
                new_rows = new_rows[:capped]
                changed = True

    # ---- R4 名次重排：只有真的删过行才重排，避免无谓地改写每个对象
    if dropped:
        ranked: List[Any] = []
        for index, row in enumerate(new_rows):
            if isinstance(row, dict) and "rank" in row:
                row = dict(row, rank=index + 1)
            ranked.append(row)
        new_rows = ranked

    if changed:
        out = dict(out)
        out[slot] = new_rows
    return out


def merge_ops(base: Any, patch: Any) -> Dict[str, Any]:
    """把两层操作合并（主题给的默认值 + 用户改的）。

    用户在编辑器里取消一条 drop，传的是完整的 drop 列表，所以这里是**覆盖**
    不是追加；只有 dict 型的 rename 做浅合并，让用户不必重打整张表。
    """

    merged = dict(base) if isinstance(base, dict) else {}
    if not isinstance(patch, dict):
        return merged
    for key, value in patch.items():
        if key == "rename" and isinstance(value, dict) and isinstance(merged.get(key), dict):
            table = dict(merged[key])
            table.update(value)
            merged[key] = table
        else:
            merged[key] = value
    return merged


def sanitize(value: Any) -> Dict[str, Any]:
    """把 plan 里读到的操作收成规范形状（只留认得的键，全部裁长）。

    认不出来的键一律丢掉并**不报错** —— plan 是用户可手改的文件，多一个拼错的
    键不该让整份报告导不出来。
    """

    if not isinstance(value, dict):
        return {}
    out: Dict[str, Any] = {}
    unit = _text(value.get("unit"), 24)
    if unit:
        out["unit"] = unit
    note = _text(value.get("note"))
    if note:
        out["note"] = note
    limit = value.get("limit")
    if isinstance(limit, int) and not isinstance(limit, bool):
        out["limit"] = limit
    drop = value.get("drop")
    if isinstance(drop, list):
        keys = [str(x) for x in drop if isinstance(x, (str, int)) and not isinstance(x, bool)]
        keys = [k for k in keys if k][:200]
        if keys:
            out["drop"] = keys
    rename = value.get("rename")
    if isinstance(rename, dict):
        table: Dict[str, Dict[str, str]] = {}
        for key, patch in list(rename.items())[:200]:
            if not isinstance(key, str) or not key or not isinstance(patch, dict):
                continue
            fields: Dict[str, str] = {}
            for field in ROW_KEY_FIELDS:
                text = _text(patch.get(field))
                if text:
                    fields[field] = text
            for field in ("text", "who"):
                text = _text(patch.get(field))
                if text:
                    fields[field] = text
            if fields:
                table[key] = fields
        if table:
            out["rename"] = table
    return out


def outline(payload: Any, prim: str, limit: int = 60) -> Dict[str, Any]:
    """给编辑器用的行清单：只回「有哪几行、每行显示什么」，**不回数值**。

    齿轮面板的「数据」页要列出这个实例画了哪些行，让用户勾掉某一行。行数可能
    上百（词云上限 200），所以按 limit 截断，同时如实报总数 —— 前端要显示
    「显示前 60 条，共 137 条」。

    这里刻意只读不写：本文件不许碰 row["value"]（R6），outline 也不例外。
    """

    slot = ROW_SLOTS.get(prim, "")
    if not slot or not isinstance(payload, dict):
        return {"slot": "", "count": 0, "rows": []}
    rows = payload.get(slot)
    if not isinstance(rows, list):
        return {"slot": slot, "count": 0, "rows": []}
    shown: List[Dict[str, str]] = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        key = _row_key(row)
        if not key:
            continue
        label = ""
        for field in ("label", "name", "word", "text", "title"):
            text = row.get(field)
            if isinstance(text, str) and text:
                label = text
                break
        shown.append({"key": key, "label": label})
    return {"slot": slot, "count": len(rows), "rows": shown}
