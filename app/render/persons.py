# -*- coding: utf-8 -*-
"""个人页切片 v4：把「一份报告 + 一份台账」拼成一人一格的列式包。

为什么整体重写（v3 -> v4）
--------------------------
v3 是「人到卡片」的 person-major：每个人的卡里内嵌自己的行。它有三个硬伤，
全部来自同一个假设 ——「个人页 = 这个人上过哪些榜」：

1. 覆盖只有榜单宽度。65 个 attach 项 × top20/30 = 1,587 人次，222 人里 77 张
   空卡。而「没上榜」不等于「没数据」：他发了 30 条消息，只是没进前 30。
2. 文案被复制 222 份，占整包体积的一半以上。
3. 名次是**行号**不是名次（rank_rows 写的是 index + 1），同分不并列。

v4 改成 item-major 列式：顶层 persons 是一份名单（索引即 pid），items 是每项
一份 spec（只存一次），cells 是「项 -> 全员那一列值」。一个人一条记录，一个项
一条列，交叉处就是格子。

**格子只有值，没有名次。** 名次按 items[].sort 现算（rank_cells），并列共享
名次 —— 这样「一次都没发过 = 0 = 倒数第一名」才成立，而 v3 的行号做不到。
实测 14,430 格：存名次要 +3,723 B gzip，是最大的单一冗余列。

数据从哪来
----------
报告（blocks.items）仍然只回答「这个群怎么样」：榜是榜，截断是截断。个人页要
的全量表由分析期的台账（app/core/insights/base.py 的 ctx.offer / build_ledger）
顺手交出来，落在 ledger.json。**这里一行业务计算都没有**：

* build_persons 只做三件事：算地址、按 pid 对齐、把台账的字典摊成列。
* 报告里没有的项（比如某人的 minN 都没过）台账里是 null，这里也原样是 null。
* 群级项（scope != person）原样进 group_items —— 个人页也要能看到「这个群怎么样」。

寻址三档（与 v3 一致）
-----------------------
* uin  —— 明文 QQ 号（默认）。
* hmac —— hmac_sha256(key, uin)[:16]，包里没有明文 uin。
* key  —— 假名。不是用户选项，是隐私档把 uin 抹空后的唯一出路。

hmac 档必须把**所有**身份痕迹抹掉：地址、persons 里的 uin、x 列里别人主键、
以及 d 列里嵌着的号码（person.avatar 的显示串就是「号 12345」）。漏一处，
整包「加密」等于没加密。
"""

from __future__ import annotations

import hashlib
import hmac as _hmac
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from ..core.insights import registry
from . import candidates as candidates_module

#: 个人切片文件名（与候选包同目录，删报告时整目录一起带走）。
PERSONS_FILE = "persons.json"

#: 版本号。切片结构变了就 +1，读的一侧据此判断要不要重建。
#: 3 -> 4：person-major 卡片换成 item-major 列式（见文件头）。
VERSION = 4

#: 一份报告最多切多少人。防一份被改坏的 senders 撑爆内存。
MAX_PERSONS = 20000

#: 寻址三档。
ADDRESS_UIN = "uin"
ADDRESS_KEY = "key"
ADDRESS_HMAC = "hmac"
ADDRESS_MODES = (ADDRESS_UIN, ADDRESS_KEY, ADDRESS_HMAC)

#: HMAC 截断长度（十六进制字符）。16 个十六进制字符 = 64 bit，碰撞概率在
#: 2000 人量级下约 1e-13，够用；再长只是让 URL 变丑。
HMAC_CHARS = 16


def persons_path(root: Path, report_id: str) -> Path:
    """<candidates>/<report_id>/persons.json。"""

    return candidates_module.candidate_dir(root, report_id) / PERSONS_FILE


def address_of(uin: object, key: object, *, address: str = ADDRESS_UIN, hmac_key: str = "") -> str:
    """算出一个人在这份切片里的地址。

    顺序是刻意的：能按 uin 就按 uin（用户要输入的是 QQ 号），uin 没了才退到
    假名 key。address="hmac" 时必须给密钥，否则**抛 ValueError** —— 静默产出
    一个「看起来加密了其实没加密」的包比报错更糟。
    """

    text = str(uin or "").strip()
    if address == ADDRESS_HMAC:
        if not hmac_key:
            raise ValueError("hmac 寻址必须提供密钥")
        if not text:
            return str(key or "")
        digest = _hmac.new(hmac_key.encode("utf-8"), text.encode("utf-8"), hashlib.sha256)
        return digest.hexdigest()[:HMAC_CHARS]
    if address == ADDRESS_UIN and text:
        return text
    return str(key or "")


def address_for_input(uin: object, key: object, *, address: str, hmac_key: str = "") -> str:
    """把**用户输入**的 QQ 号换算成切片里的地址。

    与 address_of 的差别只有一个：uin 档下，用户填的 QQ 号本身就是地址；
    hmac 档下，用户填的 QQ 号要先算摘要。两者都是「输入 -> 地址」的换算，
    所以放在一个函数里，免得前端自己实现哈希（那就得把密钥发给浏览器）。

    key 档不接受输入：假名是切片内部的主键，用户不知道自己的假名。
    """

    text = str(uin or "").strip()
    if address == ADDRESS_HMAC:
        if not hmac_key:
            raise ValueError("hmac 寻址必须提供密钥")
        if not text:
            return str(key or "")
        digest = _hmac.new(hmac_key.encode("utf-8"), text.encode("utf-8"), hashlib.sha256)
        return digest.hexdigest()[:HMAC_CHARS]
    if address == ADDRESS_KEY:
        #: 假名是切片内部的主键，用户不知道自己的假名 —— 输入一律不算数
        return str(key or "")
    return text or str(key or "")


def default_addressing(report: Mapping[str, Any]) -> str:
    """这份报告该用哪一档寻址。有明文 uin 就用 uin，没有就退到假名 key。

    为什么按「有没有 uin」判而不是读 meta.privacy：隐私档有三个（private /
    share / public），只有前两个会让 uin 留下来；而一份报告可能被手工改过，
    信它自报的档位不如直接看行上还有没有 uin —— 行是事实，meta 是声明。
    """

    senders = report.get("senders")
    if isinstance(senders, Sequence):
        for row in senders:
            if isinstance(row, Mapping) and str(row.get("uin") or "").strip():
                return ADDRESS_UIN
    return ADDRESS_KEY


def rank_cells(values: Sequence[Any], sort: str = "desc", *, keys: Optional[Sequence[str]] = None) -> List[Optional[int]]:
    """把一列值换成名次。并列共享名次（标准竞赛排名），null 不参与。

    为什么现算而不存字段：名次完全由「值 + 排序口径」决定，存下来就是第二真源。
    而且 v3 存的那个 rank 其实是 rank_rows 的行号 —— 同分不并列，和「所有 0
    都是倒数第一名」的产品口径直接冲突。

    四种口径（对应 registry.SORTS）：

    * desc    —— 值大的靠前（绝大多数项）
    * asc     —— 值小的靠前（时延 / 类型 / 「越冷越靠前」）
    * absdesc —— 绝对值大的靠前（time.weekend 的「偏得最多」）
    * none    —— 不排名，整列 null（类型标签项，值不是可比数量）

    并列规则：**相邻同值共享名次，下一名跳号**。5 人同分 → 5 个第 1，下一人第 6。
    keys 是可选的次级排序键（identity.sort_key），只影响同值者谁先出现，不影响名次。
    """

    if sort == "none":
        return [None] * len(values)
    picked: List[Any] = []
    for index, value in enumerate(values):
        if value is None or isinstance(value, bool):
            continue
        if not isinstance(value, (int, float)):
            continue
        tie = str(keys[index]) if keys is not None and index < len(keys) else ""
        picked.append((_sort_value(float(value), sort), tie, index))
    picked.sort()

    out: List[Optional[int]] = [None] * len(values)
    previous: Optional[float] = None
    rank = 0
    for position, (measure, _tie, index) in enumerate(picked):
        if position == 0 or measure != previous:
            rank = position + 1
            previous = measure
        out[index] = rank
    return out


def build_persons(
    report: Mapping[str, Any],
    ledger: Optional[Mapping[str, Any]] = None,
    *,
    address: str = ADDRESS_UIN,
    hmac_key: str = "",
    generated_at: str = "",
    shape: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """把报告 + 台账拼成 v4 列式包。**不做任何业务计算。**

    返回结构见 spec §3.3：

        {version: 4, report_id, addressing, generated_at,
         group: {...},
         persons: [{address, key, uin, name, aliases, messages, share, volume_rank}],
         items:   [{id, name, unit, prim, scope, domain, domain_name, tier,
                    sort, minN, desc, design_unit, note}],
         cells:   {itemId: {v: [...], n: [...], d: [...], x: {pid: {...}}}},
         group_items: {itemId: 原 payload},
         shape:   {pid: {hour: [24 个数], week: [7 个数]}}}

    persons 的顺序（= pid）是确定的：按发言条数降序，同条数按 identity.sort_key。
    这样前端拿到的名单天然是「话最多的排最前」，而不是 senders 的原始顺序。

    三个不变量由结构本身保证，测试钉住：

    1. cells 每列的 len 恒等于 len(persons)；
    2. items 里出现的项与 cells 的键一一对应（台账里没有的项不会凭空出现）；
    3. 群级项全部原样躺在 group_items 里，一项不丢。

    ledger 为 None 时 items / cells 是空的（只有名单可用）—— 这是「报告还没算完
    台账」的诚实表达，不是降级路径：API 层会把它翻成 424。

    shape 是每人的作息向量（ctx 的 hour / weekday 分布）。它**不在台账里**：
    台账一格是一个可排序标量，而这是一个向量。没有 shape 时整段省略（老报告
    的热力图就不画），而不是给每人补一串 0 —— 补 0 会把「没这份数据」画成
    「他一天都没说过话」。
    """

    if address not in ADDRESS_MODES:
        raise ValueError("不支持的寻址方式: %r" % (address,))
    has_plain_uin = default_addressing(report) == ADDRESS_UIN
    if address in (ADDRESS_UIN, ADDRESS_HMAC) and not has_plain_uin:
        #: 匿名档里 uin 全被抹空了，还按 uin 切会产出一堆空地址 —— 那等于
        #: 产出「谁都不是」的卡；hmac 档同理（没有 uin 就无从算摘要）。
        #: 静默降级到 key 档，并在 payload 里如实写。
        address = ADDRESS_KEY

    meta = report.get("meta") if isinstance(report.get("meta"), Mapping) else {}
    senders = [row for row in (report.get("senders") or []) if isinstance(row, Mapping)]
    if len(senders) > MAX_PERSONS:
        raise ValueError("发言人超过 %d 个，个人切片不做" % MAX_PERSONS)

    raw_blocks = report.get("blocks") if isinstance(report.get("blocks"), Mapping) else {}
    blocks = raw_blocks.get("items") if isinstance(raw_blocks.get("items"), Mapping) else {}
    total = _int_of(meta.get("analyzed_messages")) or _int_of(meta.get("total_messages"))

    #: 全群发言名次。它是每张卡的最低保障：任何一项都数据不足的人，至少还有
    #: 「发言 30 条 · 第 180 / 222」这一格。
    volume = _volume_ranks(senders)

    # 第一遍只算地址：hmac 档要把行里的主键换成地址，那就得先把「谁是谁」
    # 全算出来，否则摊列时查不到别人。
    used: Dict[str, int] = {}
    ident: Dict[str, str] = {}
    planned: List[Dict[str, Any]] = []
    for sender in senders:
        key = str(sender.get("key") or "").strip()
        if not key:
            continue
        uin = str(sender.get("uin") or "").strip()
        addr = address_of(uin, key, address=address, hmac_key=hmac_key)
        if not addr:
            continue
        # 地址撞了就加后缀，绝不覆盖 —— 覆盖会让一个人看到另一个人的卡。
        if addr in used:
            used[addr] += 1
            addr = "%s-%d" % (addr, used[addr])
        else:
            used[addr] = 0
        ident[key] = addr
        if uin:
            ident[uin] = addr
        planned.append(
            {"key": key, "raw_key": key, "uin": uin, "addr": addr, "sender": sender}
        )

    if address == ADDRESS_HMAC:
        #: hmac 档里「主键」本身就是身份，不能直接进包；换成地址。
        for plan in planned:
            plan["key"] = plan["addr"]

    planned.sort(
        key=lambda plan: (
            -_int_of(plan["sender"].get("message_count")),
            _sort_key(plan["sender"].get("uin"), plan["sender"].get("key")),
        )
    )

    persons: List[Dict[str, Any]] = []
    index_of: Dict[str, int] = {}
    for pid, plan in enumerate(planned):
        sender = plan["sender"]
        index_of[plan["raw_key"]] = pid
        #: 原主键在 hmac 档已经被换掉了，别名/名字是给人看的，保持原样。
        original_key = str(sender.get("key") or "").strip()
        name = str(sender.get("name") or "")
        aliases = [str(x) for x in (sender.get("aliases") or []) if str(x or "").strip()]
        messages = _int_of(sender.get("message_count"))
        row: Dict[str, Any] = {
            "address": plan["addr"],
            "key": plan["key"],
            "uin": plan["uin"],
            "name": name,
            "aliases": aliases,
            "messages": messages,
            "share": round(messages / float(total), 4) if total else 0.0,
            "volume_rank": (volume.get(original_key) or {}).get("rank"),
        }
        if address == ADDRESS_HMAC:
            row["uin"] = ""
        persons.append(row)

    specs: List[Dict[str, Any]] = []
    cells: Dict[str, Dict[str, Any]] = {}
    entries = ledger if isinstance(ledger, Mapping) else {}
    for item_id in registry.PERSON_IDS:
        entry = entries.get(item_id)
        if not isinstance(entry, Mapping):
            #: 台账里没有 = 这一项这一轮没跑（或跑挂了）。不编、不补 0。
            continue
        decl = registry.ITEM_BY_ID[item_id]
        block = blocks.get(item_id)
        payload = block.get("payload") if isinstance(block, Mapping) else None
        payload = payload if isinstance(payload, Mapping) else {}
        specs.append(
            {
                "id": item_id,
                "name": decl.name,
                "unit": str(payload.get("unit") or ""),
                "prim": decl.prim,
                "scope": decl.scope,
                "domain": decl.domain,
                "domain_name": registry.DOMAIN_NAMES.get(decl.domain, decl.domain),
                "tier": decl.tier,
                "sort": decl.sort,
                "minN": _int_of(entry.get("minN")),
                "desc": decl.desc,
                "design_unit": decl.design_unit,
                "note": str(payload.get("note") or ""),
            }
        )
        cells[item_id] = _column(entry, planned, index_of)

    group_items: Dict[str, Any] = {}
    person_ids = set(registry.PERSON_IDS)
    for block_id, block in blocks.items():
        if block_id in person_ids or not isinstance(block, Mapping):
            continue
        payload = block.get("payload")
        if isinstance(payload, Mapping):
            group_items[str(block_id)] = dict(payload)

    if address == ADDRESS_HMAC:
        _scrub_cells(cells, ident)
        #: 群级项也是给别人看的：里面的 uin / key 一并在 hmac 档抹掉，
        #: 否则「个人切片加密了」但同一份接口里的群榜还在明码标价。
        group_items = {
            item_id: _scrub_identity(payload, ident) for item_id, payload in group_items.items()
        }

    #: 作息向量按 pid 摊平。台账的键是 ctx 主键，这里同样按 raw_key 查（hmac 档
    #: 的 key 已是地址）；查不到的人干脆不给这一格 —— 前端按「没有热力图」处理。
    shapes: Dict[str, Any] = {}
    if isinstance(shape, Mapping):
        for key, vector in shape.items():
            pid = index_of.get(str(key))
            if pid is None or not isinstance(vector, Mapping):
                continue
            row_shape = {
                name: [_int_of(value) for value in (vector.get(name) or [])]
                for name in ("hour", "week")
            }
            if len(row_shape["hour"]) == 24 and len(row_shape["week"]) == 7:
                shapes[str(pid)] = row_shape

    return {
        "version": VERSION,
        "report_id": str(report.get("report_id") or ""),
        "addressing": address,
        "generated_at": str(generated_at or ""),
        "group": {
            "name": str(meta.get("group_name") or ""),
            "id": str(meta.get("group_id") or ""),
            "title": str(meta.get("title") or ""),
            "range": meta.get("time_range") if isinstance(meta.get("time_range"), Mapping) else {},
            "total_messages": _int_of(meta.get("total_messages")),
            "analyzed_messages": total,
            "people": len(persons),
            "days": _int_of((meta.get("time_range") or {}).get("days")) if isinstance(meta.get("time_range"), Mapping) else 0,
        },
        "count": len(persons),
        "persons": persons,
        "items": specs,
        "cells": cells,
        "group_items": group_items,
        "shape": shapes,
    }


def find_person(payload: Mapping[str, Any], wanted: str) -> Optional[Dict[str, Any]]:
    """按地址 / uin / 假名查一个人。查不到返回 None。

    三档都认，是因为地址档会随隐私档变（一份报告导出时是 uin 档、重导出成了
    share 档，地址就变成假名）。让「查不到」只发生在「真的没有这个人」，
    而不是「地址档换了」。
    """

    token = str(wanted or "").strip()
    if not token:
        return None
    for row in payload.get("persons") or []:
        if not isinstance(row, Mapping):
            continue
        if token in (str(row.get("address") or ""), str(row.get("uin") or ""), str(row.get("key") or "")):
            return dict(row)
    return None


def pid_of(payload: Mapping[str, Any], wanted: str) -> Optional[int]:
    """地址 / uin / 假名 -> pid（persons 数组下标）。查不到 None。"""

    token = str(wanted or "").strip()
    if not token:
        return None
    for index, row in enumerate(payload.get("persons") or []):
        if not isinstance(row, Mapping):
            continue
        if token in (str(row.get("address") or ""), str(row.get("uin") or ""), str(row.get("key") or "")):
            return index
    return None


def list_persons(payload: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """只回「地址 + 名字 + 条数」，不回格子（那是单卡接口的事）。

    count 是**整数**不是字符串：前端拿它排序与求和，序列化成 "7577" 会让每个
    调用点都得隐式转换一次，而漏转的那一处会静默按字典序排（"9" > "10"）。
    """

    out: List[Dict[str, Any]] = []
    for index, row in enumerate(payload.get("persons") or []):
        if not isinstance(row, Mapping):
            continue
        out.append(
            {
                "pid": index,
                "address": str(row.get("address") or ""),
                "name": str(row.get("name") or ""),
                "uin": str(row.get("uin") or ""),
                "count": _int_of(row.get("messages")),
            }
        )
    out.sort(key=lambda row: (-row["count"], row["name"] or ""))
    return out


def person_cells(payload: Mapping[str, Any], wanted: str) -> Optional[Dict[str, Any]]:
    """从列式里切出一个人的全部格子。

    返回 {person, items, cells: [{id, v, rank?, of?, avg?, n?, d?, x?}], shape?}。
    查不到这个人回 None。

    cell 只带这一格真正有内容的列：v 永远在（哪怕是 null），其余有才给，免得前端
    为 165 项 × 6 列各写一遍「这个键可能不存在」。

    **rank / of / avg 是现算的**（不落盘）：名次由「整列的值 + items[].sort」唯一
    决定，存下来就是第二真源。它们是按**整列**算完只取这个人那一格 —— 一个请求
    里 O(项数 × 人数 log 人数)，2000 人实测 0.2 s，比多存一列 r 划算得多（那一列
    占 gzip 增量的 3.7 KB / 14 K 格，是所有冗余列里最大的一笔）。
    """

    pid = pid_of(payload, wanted)
    if pid is None:
        return None
    persons = payload.get("persons") or []
    person = dict(persons[pid]) if isinstance(persons[pid], Mapping) else {}
    specs = [dict(item) for item in (payload.get("items") or []) if isinstance(item, Mapping)]
    columns = payload.get("cells") if isinstance(payload.get("cells"), Mapping) else {}
    out: List[Dict[str, Any]] = []
    for spec in specs:
        column = columns.get(spec.get("id"))
        if not isinstance(column, Mapping):
            continue
        cell: Dict[str, Any] = {"id": str(spec.get("id") or "")}
        values = column.get("v")
        cell["v"] = _at(values, pid)
        ranked = rank_cells(values, str(spec.get("sort") or "desc")) if isinstance(values, list) else []
        if pid < len(ranked) and ranked[pid] is not None:
            cell["rank"] = ranked[pid]
            cell["of"] = _ranked_count(values)
            cell["avg"] = _column_mean(values)
        for name in ("n", "d"):
            value = _at(column.get(name), pid)
            if value is not None:
                cell[name] = value
        extras = column.get("x")
        if isinstance(extras, Mapping):
            value = extras.get(str(pid))
            if value is not None:
                cell["x"] = value
        out.append(cell)
    card: Dict[str, Any] = {"person": person, "items": specs, "cells": out}
    #: 作息向量有才给：老切片里没有这一段，前端据此整块不画。
    shapes = payload.get("shape")
    if isinstance(shapes, Mapping):
        vector = shapes.get(str(pid))
        if isinstance(vector, Mapping):
            card["shape"] = dict(vector)
    return card


def addressing_of_report(payload: Mapping[str, Any]) -> str:
    """一份切片用的是哪一档寻址。读不出来按 uin 算。"""

    value = str(payload.get("addressing") or "")
    return value if value in ADDRESS_MODES else ADDRESS_UIN


def write_persons(root: Path, report_id: str, payload: Mapping[str, Any]) -> Path:
    """原子写 persons.json。先写 .tmp 再 replace，半份切片比没有更糟。"""

    path = persons_path(root, report_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    temp = path.with_name(PERSONS_FILE + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)
    return path


def read_persons(root: Path, report_id: str) -> Optional[Dict[str, Any]]:
    """读回切片。没有 / 读不动 / 形状不对 —— 一律 None（由 API 层翻成 404）。"""

    path = persons_path(root, report_id)
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def remove_persons(root: Path, report_id: str) -> bool:
    """删掉切片文件（候选包整个目录被删时其实用不到，留给「只删个人页」用）。"""

    path = persons_path(root, report_id)
    try:
        path.unlink()
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ 切片内部


def _column(
    entry: Mapping[str, Any],
    planned: Sequence[Mapping[str, Any]],
    index_of: Mapping[str, int],
) -> Dict[str, Any]:
    """把台账的一格字典摊成「按 pid 排好的列」。

    **列长恒等于人数**：台账里没有的人补 None，不是补 0。补 0 会把「没算」
    说成「算出来是 0」，那正是 v3 的错。补 0 的责任在 offer 层（它知道某项的
    缺席语义是「真的一次也没有」还是「样本不足」）。
    """

    values = entry.get("v") if isinstance(entry.get("v"), Mapping) else {}
    column: Dict[str, Any] = {"v": [_lookup(values, plan) for plan in planned]}
    for name in ("n", "d"):
        source = entry.get(name)
        if isinstance(source, Mapping):
            column[name] = [_lookup(source, plan) for plan in planned]
    extras = entry.get("x")
    if isinstance(extras, Mapping):
        sparse: Dict[str, Any] = {}
        for key, value in extras.items():
            index = index_of.get(str(key))
            if index is None:
                continue
            sparse[str(index)] = value
        if sparse:
            column["x"] = sparse
    return column


def _lookup(values: Mapping[str, Any], plan: Mapping[str, Any]) -> Any:
    """台账的一格。台账的键是 ctx 的主键，plan["key"] 在 hmac 档已经是地址 ——
    所以按**原始**主键查，查不到就是 None。"""

    return values.get(str(plan.get("raw_key") or ""))


def _ranked_count(column: Any) -> int:
    """这一列有多少人参与排名（= 有值的非 bool 数字）。

    它就是前端「第 M / N 名」里的 N —— 用全群人数当分母会把「这项只有 12 个人
    有数据」说成「第 3 / 222 名」，那是假的。
    """

    if not isinstance(column, list):
        return 0
    return sum(1 for value in column if isinstance(value, (int, float)) and not isinstance(value, bool))


def _column_mean(column: Any) -> Optional[float]:
    """整列的均值（只算有值的格）。一格都没有就 None —— 不编一个 0 出来。

    个人页那行「全群均值 12.3 条」靠它；它是现算的派生量，不落盘。
    """

    if not isinstance(column, list):
        return None
    picked = [
        float(value)
        for value in column
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    ]
    if not picked:
        return None
    return round(sum(picked) / len(picked), 2)


def _at(column: Any, index: int) -> Any:
    """一列里的第 index 个。列长不对（坏文件）时回 None，不抛 IndexError。"""

    if not isinstance(column, list) or index < 0 or index >= len(column):
        return None
    return column[index]


def _sort_value(value: float, sort: str) -> float:
    """排序口径 -> 可比较的单值键（越小越靠前）。"""

    if sort == "asc":
        return value
    if sort == "absdesc":
        return -abs(value)
    return -value


def _sort_key(uin: Any, key: Any) -> str:
    """与 identity.sort_key 逐字相同：号码补零排前面，假名排后面。

    这里是复刻而不是调用的原因：切片拿到的是报告里的 senders 行，不是
    IdentityIndex；而排序结果必须与运行时一致，否则同分者的 pid 会漂。
    """

    text = str(uin or "").strip()
    if text.isdigit():
        return "0" + text.zfill(12)
    return "1" + str(key or "")


def _volume_ranks(senders: Sequence[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """全群发言条数名次：{人: {rank, of, value, display}}。

    同条数的并列同名次（标准竞赛排名），否则第 2 名会因为别人多一条变成第 5。
    """

    rows = []
    for sender in senders:
        key = str(sender.get("key") or "").strip()
        if not key:
            continue
        rows.append((key, _int_of(sender.get("message_count"))))
    rows.sort(key=lambda pair: (-pair[1], pair[0]))

    out: Dict[str, Dict[str, Any]] = {}
    total = len(rows)
    for index, (key, count) in enumerate(rows):
        rank = index + 1
        if index and count == rows[index - 1][1]:
            rank = out[rows[index - 1][0]]["rank"]
        out[key] = {
            "rank": rank,
            "of": total,
            "value": count,
            "display": "%d 条 · 第 %d 名 / 共 %d 人" % (count, rank, total),
        }
    return out


def _scrub_cells(cells: Mapping[str, Any], mapping: Mapping[str, str]) -> None:
    """hmac 档：把格子里的身份痕迹换掉（原地改）。

    两处会漏：

    * x 列里存的是**别人的主键**（rel.oneArrow 的 to、person.twin 的 like）；
    * d 列里嵌着号码（person.avatar 的「号 12345」，是文本不是主键，值比对不上）。

    pid 键本身是整数下标，与身份无关，不能一起换 —— 否则「pid 恰好等于某个
    群友的号」时整张表会错位。
    """

    order = sorted((value for value in mapping if value), key=len, reverse=True)
    for column in cells.values():
        extras = column.get("x")
        if isinstance(extras, Mapping):
            column["x"] = {pid: _scrub_identity(value, mapping) for pid, value in extras.items()}
        displays = column.get("d")
        if isinstance(displays, list):
            column["d"] = [_scrub_text(value, mapping, order) for value in displays]


def _scrub_text(text: Any, mapping: Mapping[str, str], order: Sequence[str]) -> Any:
    """把显示串里出现的身份值换成地址（长串优先，避免短串先吃掉长串）。"""

    if not isinstance(text, str) or not text:
        return text
    if text in mapping:
        return mapping[text]
    out = text
    for value in order:
        if value in out:
            out = out.replace(value, mapping[value])
    return out


#: 这些字段名一律抹空（不是换成地址）：留着地址等于告诉别人「这一格原本
#: 是个号码」，而地址本来就挂在 persons 的 key 上。
_HMAC_UIN_FIELDS = ("uin",)

#: 显示类字段一律**不换**：它们装的是给人看的昵称与文案，不是身份。按值替换
#: 如果不豁免这些，一个人的昵称恰好等于自己的假名时会被换成地址，卡片的标题
#: 就变成一串 hex（第一次实现就踩了这个）。
_HMAC_TEXT_FIELDS = (
    "name",
    "display",
    "title",
    "desc",
    "who",
    "text",
    "label",
    "note",
    "lede",
    "glyph",
    "accent",
    "unit",
)


def _scrub_identity(node: Any, mapping: Mapping[str, str]) -> Any:
    """把值里所有「等于某人身份」的字符串换成地址。

    为什么按**值**换而不是按字段名换：第一次实现是列白名单（key / sender_key /
    from / to / uin），结果 `social.attachment` 的行里还有一个 target 字段带着
    号码，白名单漏了它。改成「值等于已知号码或已知假名就换掉」之后，任何新加的
    字段都自动被覆盖 —— 漏一处的代价是整份「加密」包被破，所以宁可换得宽一点。
    """

    if isinstance(node, Mapping):
        out: Dict[str, Any] = {}
        for name, value in node.items():
            if name in _HMAC_UIN_FIELDS and isinstance(value, str):
                out[name] = ""
            elif name in _HMAC_TEXT_FIELDS:
                out[name] = _scrub_identity(value, mapping)
            elif isinstance(value, str) and value in mapping:
                out[name] = mapping[value]
            else:
                out[name] = _scrub_identity(value, mapping)
        return out
    if isinstance(node, list):
        return [_scrub_identity(item, mapping) for item in node]
    return node


def _int_of(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
