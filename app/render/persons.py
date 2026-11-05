# -*- coding: utf-8 -*-
"""个人页切片：把一份报告按「人」切开，产出一份独立的 persons.json。

为什么单独一个文件
------------------
主报告是「这个群怎么样」，个人卡是「我」在这个群里什么样。两者形状不同：
主报告按分析项组织（一个块一屏），个人卡按人组织（一个人一张卡）。把 222 人的
卡片塞进主报告，等于把 454 KB 的重复结构塞给每一个只想看群年报的人。

所以走 §1.9 的形态 ②：主报告不变，个人切片旁挂在
data/candidates/<rid>/persons.json，页面按需拉一个人。

为什么不重新计算
----------------
切片不是「再跑一遍分析」，而是从已经算好的结果里筛。每个分析项的载荷都在
blocks.items[key].payload 里，带 attach 的那些项每行都有人的主键 —— 按人
筛一遍就行。服务端零分析（§1.10 第一条）由此天然成立：这里没有任何算法。

寻址两档（§1.9 三方案的 A / C）
--------------------------------
* uin  —— 明文 QQ 号（默认）。谁都能查谁，体积 0。
* hmac —— hmac_sha256(key, uin)[:16]。包里没有明文 uin，也没有盐，
  所以离线枚举不出来（方案 B 的固定盐 1e9 个号 0.2 小时就能暴力出来）。

**hmac 档必须把卡片里的 uin 也抹掉**（否则这个档只是把地址换个名字：
卡片还带着 uin，用户输入 QQ 号照样能查、离线也照样能枚举，等于没加密）。
抹掉之后，前端让用户输入 QQ 号，服务端用同一把密钥算地址再去查 ——
见 address_for_input()。密钥只存在本机 SQLite，不进导出包。

key 档不是用户选项，是隐私档的结果：share / public 会把 uin 抹空
（app/ingest/privacy.py 的 apply_privacy），那时只能按假名查。
"""

from __future__ import annotations

import hashlib
import hmac as _hmac
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from . import candidates as candidates_module

#: 个人切片文件名（与候选包同目录，删报告时整目录一起带走）。
PERSONS_FILE = "persons.json"

#: 版本号。切片结构变了就 +1，读的一侧据此判断要不要重建。
VERSION = 3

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

#: 能切出个人行的原语。其余原语要么是群级聚合（stat / meta / compare /
#: series / calendar / cloud / dist），要么一行是两个人（pairs 单独处理），
#: 要么是图（nodes 的 key 是词不是人）。
PERSON_PRIMS = ("rank", "person", "pairs", "record")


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


def build_persons(
    report: Mapping[str, Any],
    *,
    address: str = ADDRESS_UIN,
    hmac_key: str = "",
    generated_at: str = "",
) -> Dict[str, Any]:
    """把报告切成「人 -> 卡片」。纯筛，不计算。

    返回结构：

        {
          "version": 3,
          "report_id": "...",
          "addressing": "uin" | "key" | "hmac",
          "count": 222,
          "group": {名字 / 时间范围 / 总条数 ...},
          "persons": {"<地址>": {key, uin, name, aliases, messageCount, share,
                                 volume: {rank, of, value, display},
                                 items: [...], bests: [...], records: [...]}}
        }

    items / bests / records 用数组不用字典：个人卡按固定顺序画，顺序信息一旦
    落到字典键里就会丢（JSON 对象无序，前端要靠猜）。

    bests 是「这个人进过前三的分析项」，由 _bests_for 从 items 的行里挑出来。
    旧体系那 24 个 leaderboards 已随 PLAN-207 并进分析项，报告里不再有这一段，
    所以这里也不该再去读它（读不到会静默产出 boards: []，让「上榜」恒为 0）。
    数组顺序按 (名次, 项 id)，前端照抄即可。

    volume 是「全群发言条数第几名」。它是这张卡的最低保障 —— attach 项只覆盖
    一半人，没有它的话「发过言但从没进过任何榜单」的人会拿到一张全空的卡。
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
    items = raw_blocks.get("items") if isinstance(raw_blocks.get("items"), Mapping) else {}

    total = _int_of(meta.get("analyzed_messages")) or _int_of(meta.get("total_messages"))

    # 每个分析项先摊成「人 -> 行」的索引，避免为 222 个人把 105 个块各扫一遍
    # （那会变成 222 x 105 次遍历；一次摊平是 105 次）。
    indexed = _index_items(items)

    #: 全群发言名次。attach 项只覆盖一半人 —— 光靠它会让 77 个「没上榜但确实
    #: 在说话」的人变成空卡。名次是这张卡的最低保障：只要发过言就有名次。
    volume_rank = _volume_ranks(senders)

    # 第一遍只算地址：hmac 档要把行里的 key 换成地址，那就得先把「谁是谁」
    # 全算出来，否则第二遍切卡片时查不到别人的地址。
    used: Dict[str, int] = {}
    planned: List[Dict[str, Any]] = []
    #: 身份值 -> 地址。键同时收 key 与 uin：行里的身份字段有的写假名、有的写
    #: 号码，按**值**换（见 _scrub_identity）就得两种都认。
    ident: Dict[str, str] = {}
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
        planned.append({"key": key, "uin": uin, "addr": addr, "sender": sender})

    persons: Dict[str, Dict[str, Any]] = {}
    for plan in planned:
        sender, key, uin, addr = plan["sender"], plan["key"], plan["uin"], plan["addr"]
        name = str(sender.get("name") or "")
        aliases = [str(x) for x in (sender.get("aliases") or []) if str(x or "").strip()]
        message_count = _int_of(sender.get("message_count"))
        card: Dict[str, Any] = {
            "key": key,
            "uin": uin,
            "name": name,
            "aliases": aliases,
            "messageCount": message_count,
            "share": _share_text(message_count, total),
            "volume": volume_rank.get(key, {}),
            "items": _items_for(indexed, key),
            "bests": _bests_for(_items_for(indexed, key)),
            "records": _records_for(indexed, name, aliases),
        }
        if address == ADDRESS_HMAC:
            #: 卡片自己是 hmac 档的地址，行里的身份字段也一起换 —— 只换地址
            #: 不换行，等于把 QQ 号换个位置继续写在「加密」包里。
            card = _scrub_identity(card, ident)
            card["key"] = addr
        persons[addr] = card

    return {
        "version": VERSION,
        "report_id": str(report.get("report_id") or ""),
        "addressing": address,
        "count": len(persons),
        "group": {
            "name": str(meta.get("group_name") or ""),
            "id": str(meta.get("group_id") or ""),
            "title": str(meta.get("title") or ""),
            "range": meta.get("time_range") if isinstance(meta.get("time_range"), Mapping) else {},
            "totalMessages": total,
            "people": len(senders),
        },
        "generatedAt": str(generated_at or ""),
        "persons": persons,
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
    persons = payload.get("persons")
    if not isinstance(persons, Mapping):
        return None
    hit = persons.get(token)
    if isinstance(hit, Mapping):
        return dict(hit)
    for entry in persons.values():
        if not isinstance(entry, Mapping):
            continue
        if token in (str(entry.get("uin") or ""), str(entry.get("key") or "")):
            return dict(entry)
    return None


def list_persons(payload: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """只回「地址 + 名字 + 条数」，不回全量卡片（那是按需拉的东西）。

    count 是**整数**不是字符串：前端拿它排序与求和，序列化成 "7577" 会让每个
    调用点都得隐式转换一次，而漏转的那一处会静默按字典序排（"9" > "10"）。
    """

    persons = payload.get("persons")
    if not isinstance(persons, Mapping):
        return []
    out: List[Dict[str, Any]] = []
    for addr, entry in persons.items():
        if not isinstance(entry, Mapping):
            continue
        out.append(
            {
                "address": str(addr),
                "name": str(entry.get("name") or ""),
                "uin": str(entry.get("uin") or ""),
                "count": _int_of(entry.get("messageCount")),
            }
        )
    out.sort(key=lambda row: (-row["count"], row["name"] or ""))
    return out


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


#: 这些字段名一律抹空（不是换成地址）：留着地址等于告诉别人「这一格原本
#: 是个号码」，而地址本来就挂在卡片的 key 上。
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
    """把卡片里所有「等于某人身份」的字符串换成地址。

    为什么按**值**换而不是按字段名换：第一次实现是列白名单（key / sender_key /
    from / to / uin），结果 `social.attachment` 的行里还有一个 target 字段带着
    号码，白名单漏了它。改成「值等于已知号码或已知假名就换掉」之后，任何新加的
    字段都自动被覆盖 —— 漏一处的代价是整份「加密」包被破，所以宁可换得宽一点。

    名字、显示文本、标题一概不动：它们在报告里本来就公开，而且 display 里写的
    是昵称不是号码。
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


def _index_items(items: Mapping[str, Any]) -> Dict[str, Any]:
    """把 attach 项摊成 {分析项 id: {人: [行...]}}，一次遍历。

    只收 attach 为真的项：不 attach 的项（群级聚合）本来就没有个人行，
    摊平它们只是白花时间。
    """

    rows_by_person: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    pairs_by_person: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    records: List[Dict[str, Any]] = []
    specs: Dict[str, Dict[str, Any]] = {}

    for block_id, block in items.items():
        if not isinstance(block, Mapping):
            continue
        if not block.get("attach"):
            continue
        payload = block.get("payload")
        if not isinstance(payload, Mapping):
            continue
        prim = str(payload.get("prim") or "")
        if prim not in PERSON_PRIMS:
            continue
        spec = {
            "id": str(block_id),
            "name": str(block.get("name") or ""),
            "desc": str(block.get("desc") or ""),
            "prim": prim,
            "designUnit": str(block.get("designUnit") or ""),
            "unit": str(payload.get("unit") or ""),
            "note": str(payload.get("note") or ""),
        }
        specs[str(block_id)] = spec

        if prim in ("rank", "person"):
            for row in payload.get("rows") or []:
                if not isinstance(row, Mapping):
                    continue
                key = str(row.get("key") or "")
                if not key:
                    continue
                rows_by_person.setdefault(key, {}).setdefault(str(block_id), []).append(dict(row))
        elif prim == "pairs":
            for row in payload.get("pairs") or []:
                if not isinstance(row, Mapping):
                    continue
                for side in ("from", "to"):
                    key = str(row.get(side) or "")
                    if not key:
                        continue
                    pairs_by_person.setdefault(key, {}).setdefault(str(block_id), []).append(dict(row))
        elif prim == "record":
            records.append(
                dict(payload, id=str(block_id), name=spec["name"], designUnit=spec["designUnit"])
            )

    return {
        "specs": specs,
        "rows": rows_by_person,
        "pairs": pairs_by_person,
        "records": records,
    }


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


def _bests_for(items: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """这个人进过前三的分析项。旧「榜」已经并进 207 个分析项，这里只是
    把已有行按名次挑一遍 —— 不重新算任何东西。"""

    out: List[Dict[str, Any]] = []
    for item in items:
        for row in item.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            rank = row.get("rank")
            if not isinstance(rank, int) or rank > 3:
                continue
            out.append(
                {
                    "id": str(item.get("id") or ""),
                    "name": str(item.get("name") or ""),
                    "unit": str(item.get("unit") or ""),
                    "rank": rank,
                    "value": row.get("value"),
                    "display": str(row.get("display") or ""),
                }
            )
    out.sort(key=lambda row: (row["rank"], row["id"]))
    return out


def _items_for(indexed: Mapping[str, Any], key: str) -> List[Dict[str, Any]]:
    """这个人的分析项行，按报告里的块序。"""

    specs = indexed.get("specs") or {}
    rows_map = indexed.get("rows") or {}
    pairs_map = indexed.get("pairs") or {}

    out: List[Dict[str, Any]] = []
    for block_id, spec in specs.items():
        if spec.get("prim") == "record":
            continue
        rows = list((rows_map.get(key) or {}).get(block_id) or [])
        pairs = list((pairs_map.get(key) or {}).get(block_id) or [])
        if not rows and not pairs:
            continue
        entry = dict(spec)
        if rows:
            entry["rows"] = rows
        if pairs:
            entry["pairs"] = pairs
        out.append(entry)
    return out


def _records_for(indexed: Mapping[str, Any], name: str, aliases: Sequence[str]) -> List[Dict[str, Any]]:
    """纪录类项：载荷里只有 who（显示名），所以按名字匹配。

    名字可能撞（两个人同名），但纪录项本身是全群唯一的「谁做到了什么」，
    撞名时两边都会看到 —— 这是可接受的，因为另一条路（不展示）会让真作者
    拿不到自己的纪录。
    """

    names = {str(name or "")} | {str(x) for x in aliases if str(x or "").strip()}
    names.discard("")
    out: List[Dict[str, Any]] = []
    for record in indexed.get("records") or []:
        who = str(record.get("who") or "")
        if not who or who not in names:
            continue
        row = dict(record)
        row.pop("prim", None)
        out.append(row)
    return out


def _int_of(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _share_text(value: int, total: int) -> str:
    """这个人占全群消息的百分比。总数为 0 时给空串（不编 0.0%）。"""

    if not total or value <= 0:
        return ""
    return "%.1f%%" % (100.0 * float(value) / float(total))
