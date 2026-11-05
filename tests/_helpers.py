# -*- coding: utf-8 -*-
"""测试共享夹具与 QCE 导出文件构造器。

所有测试一律使用合成数据：`exports/` 下的 63.7 MiB 真实导出在 .gitignore 里，
测试套件绝不允许依赖它（需要真数据的用例用 GROUPREPORT_REAL_EXPORT 环境变量跳过）。

这里放的构造器**刻意与 _archive/old-trees/proto/tests/test_ingest.py 保持一致**——那套夹具
已经在真实导出上验证过字段名（uin / uid / groupCard / subType / peerUid 等），
换一套写法就等于放弃那轮验证的成果。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

#: 项目根（含 app/ 的那一层）。pytest 从 groupreport 目录跑时它已经在 sys.path 里，
#: 但直接 `pytest tests/test_x.py` 或从别的 cwd 跑时需要这一句。
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

#: 2026-10-27T06:00:00Z == 14:00 Asia/Shanghai
TS_2026_10_27_0600Z = 1793080800000


# --------------------------------------------------------------- 元素构造器

def text_element(text: str) -> Dict[str, Any]:
    return {"type": "text", "data": {"text": text}}


def image_element(subtype: str = "photo") -> Dict[str, Any]:
    return {
        "type": "image",
        "data": {
            "filename": "a.jpg",
            "size": 1234,
            "width": 640,
            "height": 480,
            "md5": "d41d8cd98f00b204e9800998ecf8427e",
            "url": "",
            "subType": subtype,
        },
    }


def at_element(uin: str, name: str, at_type: int = 2) -> Dict[str, Any]:
    return {
        "type": "at",
        "data": {"uid": "u_" + uin, "uin": uin, "name": name, "atType": at_type},
    }


def reply_element(message_id: str, sender_uin: str, sender_name: str) -> Dict[str, Any]:
    return {
        "type": "reply",
        "data": {
            "messageId": message_id,
            "senderUin": sender_uin,
            "senderName": sender_name,
            "content": "被引用的内容",
            "timestamp": TS_2026_10_27_0600Z - 60_000,
        },
    }


def system_element(subtype: int, text: str) -> Dict[str, Any]:
    return {"type": "system", "data": {"subType": subtype, "text": text}}


def forward_element(title: str = "聊天记录", message_count: int = 3) -> Dict[str, Any]:
    return {"type": "forward", "data": {"title": title, "messageCount": message_count}}


def face_element(face_id: str = "1", name: str = "[微笑]") -> Dict[str, Any]:
    """QQ 自带表情（face 元素）。"""

    return {"type": "face", "data": {"id": face_id, "name": name}}


def market_face_element(name: str = "[聪明]", pack: str = "小黄脸") -> Dict[str, Any]:
    """QQ 表情商城表情（market_face 元素）。与 face 是两种元素。"""

    return {
        "type": "market_face",
        "data": {
            "name": name,
            "packName": pack,
            "url": "https://gxh.vip.qq.com/club/item/parcel/item/%s.png" % name,
        },
    }


# ------------------------------------------------------------- 消息构造器

def msg(
    *,
    msg_id: str,
    seq: int,
    ts: int,
    sender: Dict[str, Any],
    elements: List[Dict[str, Any]],
    declared_type: str = "text",
    system: bool = False,
    recalled: bool = False,
    text: str = "",
) -> Dict[str, Any]:
    """一条原始 QCE 消息字典（形状照抄真实导出）。"""

    return {
        "id": msg_id,
        "seq": str(seq),
        "timestamp": ts,
        "time": "2026-10-27T06:00:00Z",
        "sender": sender,
        "type": declared_type,
        "content": {
            "text": text,
            "html": "",
            "elements": elements,
            "resources": [],
            "mentions": [],
        },
        "recalled": recalled,
        "system": system,
    }


def user(
    uin: str,
    name: str,
    *,
    uid: str = "",
    nickname: str = "",
    group_card: str = "",
    remark: str = "",
    title: str = "",
) -> Dict[str, Any]:
    """一个发送者。uin 传 "0" / 空串即模拟缺失场景。"""

    payload: Dict[str, Any] = {"uin": uin, "uid": uid or ("u_" + uin), "name": name}
    if nickname:
        payload["nickname"] = nickname
    if group_card:
        payload["groupCard"] = group_card
    if remark:
        payload["remark"] = remark
    if title:
        payload["title"] = title
    return payload


def write_export(tmp_path: Path, messages: List[Dict[str, Any]], name: str = "测试群") -> Path:
    """把消息列表写成一份最小的 QCE 导出文件，返回路径。"""

    payload = {
        "metadata": {"name": "QQChatExporter", "version": "0.1.0", "exportedAt": "2026-10-27T06:00:00Z"},
        "chatInfo": {"name": name, "peerUid": "926399373", "type": "group"},
        "statistics": {"senders": [], "messageCount": len(messages)},
        "messages": messages,
        "exportOptions": {"version": "6", "preferGroupMemberName": True},
    }
    path = tmp_path / "export.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def build(messages: List[Dict[str, Any]]):
    """原始消息字典 -> (归一化消息, 身份索引)。"""

    from app.ingest.identity import build_identity_index
    from app.ingest.qce import normalize_message

    normalized = [normalize_message(raw, i) for i, raw in enumerate(messages)]
    return normalized, build_identity_index(normalized)


def leaderboard_fixture() -> List[Dict[str, Any]]:
    """一份能让 14 个榜全部有数据的最小消息集（合成）。"""

    base = TS_2026_10_27_0600Z
    messages = [
        # 深夜档（00:30 +8 = 前一天 16:30Z）
        msg(msg_id="n1", seq=1, ts=base - 13.5 * 3_600_000, sender=user("10001", "夜猫"), elements=[text_element("还没睡")]),
        # 早起档（07:00 +8 = 前一天 23:00Z）
        msg(msg_id="e1", seq=2, ts=base - 7 * 3_600_000, sender=user("10002", "早起"), elements=[text_element("早")]),
        msg(
            msg_id="t1",
            seq=3,
            ts=base,
            sender=user("10003", "话痨"),
            elements=[text_element("今天天气不错"), image_element(), at_element("10004", "被艾特")],
        ),
        msg(
            msg_id="t2",
            seq=4,
            ts=base + 1000,
            sender=user("10004", "被艾特"),
            elements=[reply_element("t1", "10003", "话痨"), text_element("是啊是啊")],
        ),
        msg(msg_id="t3", seq=5, ts=base + 2000, sender=user("10003", "话痨"), elements=[forward_element()]),
        msg(
            msg_id="t4",
            seq=6,
            ts=base + 3000,
            sender=user("10005", "表情帝"),
            elements=[face_element(), image_element("sticker")],
        ),
        msg(
            msg_id="t5",
            seq=7,
            ts=base + 4000,
            sender=user("10006", "链接党"),
            elements=[text_element("看这个 https://example.com/x")],
        ),
        msg(msg_id="t6", seq=8, ts=base + 5000, sender=user("10006", "链接党"), elements=[text_element("确实")]),
        msg(msg_id="t7", seq=9, ts=base + 6000, sender=user("10005", "表情帝"), elements=[text_element("确实")]),
    ]
    # 长文王要求每人 >= 10 条，补足样本量
    messages.extend(
        msg(
            msg_id="lw%d" % i,
            seq=100 + i,
            ts=base + 10_000 + i * 1000,
            sender=user("10007", "长文王"),
            elements=[text_element("这是一段足够长的正文内容，用来抬高平均字数。")],
        )
        for i in range(12)
    )
    return messages
