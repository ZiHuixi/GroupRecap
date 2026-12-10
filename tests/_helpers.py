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


def assert_supported_results(snapshot):
    from app.declare.registry import ITEMS_BY_ID

    capabilities = set(snapshot['provenance']['capabilities'])
    for key, row in snapshot['results'].items():
        if set(ITEMS_BY_ID[key].requires) <= capabilities:
            assert row['status'] == 'ok', (key, row)
        else:
            assert (row['status'], row.get('reasonCode')) == ('skipped', 'unsupported_capability'), (key, row)

#: 2026-10-27T06:00:00Z == 14:00 Asia/Shanghai
TS_2026_10_27_0600Z = 1793080800000


def confirm_text_review(client, analysis_id):
    """Explicitly complete the required review before testing report delivery."""
    base = "/api/analysis/" + analysis_id + "/text-review"
    review = client.get(base)
    assert review.status_code == 200, review.text
    response = client.post(base + "/confirm", json={"token": review.json()["token"]})
    assert response.status_code == 200, response.text


def publish_review_fixture(paths, snapshot):
    """Give synthetic view fixtures the same review projection as a real report."""
    from contextlib import closing, contextmanager
    from copy import deepcopy
    import sqlite3
    from types import SimpleNamespace

    from app.corpus.report_evidence import publish_projection
    from app.corpus.store import Corpus, corpus_id, corpus_path
    from app.infra import analysis_store

    account, group = 'review-fixture', snapshot['group']['id']
    corpus = corpus_path(paths.root / 'napcat', corpus_id(account, group))
    with Corpus(corpus, account=account, group=group) as store:
        reference = store.freeze(0, 0, snapshot['group']['name']).as_dict()

    @contextmanager
    def connect():
        with closing(sqlite3.connect(corpus.parent / 'evidence.sqlite3')) as db, db:
            yield db

    published = deepcopy(snapshot)
    published['provenance']['dataset'] = reference
    publish_projection(SimpleNamespace(connect=connect), snapshot, published)
    analysis_store.publish(paths.analyses, published)
    return published


# --------------------------------------------------------------- 元素构造器

def text_element(text: str) -> Dict[str, Any]:
    return {"type": "text", "data": {"text": text}}


def image_element(
    subtype: str = "photo",
    *,
    md5: str = "d41d8cd98f00b204e9800998ecf8427e",
    size: int = 1234,
    filename: str = "a.jpg",
    url: str = "",
) -> Dict[str, Any]:
    return {
        "type": "image",
        "data": {
            "filename": filename,
            "size": size,
            "width": 640,
            "height": 480,
            "md5": md5,
            "url": url,
            "subType": subtype,
        },
    }


def file_element(filename: str = "报告.pdf", size: int = 2048) -> Dict[str, Any]:
    return {
        "type": "file",
        "data": {
            "filename": filename,
            "size": size,
            "url": "",
            "md5": "e" + filename,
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


def interact_element(verb: str, from_uin: str, from_name: str, to_uin: str, to_name: str) -> Dict[str, Any]:
    """互动动作（戳一戳 / 拍一拍）。

    真实导出里这些是 ``subType=17`` 的 system 消息，元素列表形如
    ``[qq 发起者, img nudge 图标, nor 动词, qq 受者, nor 尾巴]``；
    ``_parse_interact`` 靠那个 nudge 图标认它，所以这里必须带上 ``nudgeaction``。
    """

    return {
        "type": "system",
        "data": {
            "subType": 17,
            "items": [
                {"type": "qq", "text": from_name, "uid": "u_" + from_uin},
                {"type": "img", "src": "https://gxh.vip.qq.com/club/images/nudgeaction.png"},
                {"type": "nor", "text": verb},
                {"type": "qq", "text": to_name, "uid": "u_" + to_uin},
                {"type": "nor", "text": "一下"},
            ],
        },
    }

def forward_element(title: str = "聊天记录", message_count: int = 3) -> Dict[str, Any]:
    return {"type": "forward", "data": {"title": title, "messageCount": message_count}}


def face_element(face_id: str = "1", name: str = "[微笑]") -> Dict[str, Any]:
    """QQ 自带表情（face 元素）。"""

    return {"type": "face", "data": {"id": face_id, "name": name}}


def market_face_element(
    name: str = "[聪明]",
    pack: str = "小黄脸",
    package_id: int = 236627,
) -> Dict[str, Any]:
    """QQ 表情商城表情（market_face 元素）。与 face 是两种元素。

    ``package_id`` 对应导出里的 ``emojiPackageId``：没有它，market.package 这一项
    的个人投影（用得最多的那个表情包）就永远算不出东西。
    """

    return {
        "type": "market_face",
        "data": {
            "name": name,
            "packName": pack,
            "emojiPackageId": package_id,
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
        "chatInfo": {"name": name, "peerUid": "10090", "type": "group"},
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
    from tests.fixture_messages import normalize_message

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


def ledger_fixture() -> List[Dict[str, Any]]:
    """个人台账（期 2 的 165 项投影）专用夹具：每个人都要有可算的东西。

    ``leaderboard_fixture`` 只有 7 个人、大多是单条消息，够不着「相对量项要样本量」
    的门槛，也压不出图片 / 表情包 / 卡片 / 表情这些分支。这里造 6 个人、每人
    10 条以上，并且刻意让**每个人在不同维度上各有第一** —— 投影实现如果偷懒
    （比如把所有人算成同一个值），断言会立刻失败。

    人物设定：

    * ``10001 夜猫``：3 个夜晚 × 4 条，全部落在 0–5 点；一半回复「话痨」。
    * ``10002 早起``：跨 4 天，每天 3 条落在 7 点；发卡片（github.com）与裸链接。
    * ``10003 话痨``：20 条、正文最长、@ 别人最多，**跨 10 月与 11 月两个月**。
    * ``10004 表情帝``：自带表情与商城表情各半。
    * ``10005 贴图党``：只发表情包，同一张 md5 反复用。
    * ``10006 复读机``：10 条同一句 + 2 条别的。

    时间一律用「相对基准的偏移」写，绕开夏令时与月份天数；只有刻意跨月的地方
    才用 ``+30 天`` 硬挪。
    """

    base = TS_2026_10_27_0600Z
    day = 86_400_000
    messages: List[Dict[str, Any]] = []
    counter = [0]

    def push(ts: int, sender: Dict[str, Any], elements: List[Dict[str, Any]]) -> None:
        counter[0] += 1
        messages.append(msg(msg_id="L%03d" % counter[0], seq=counter[0], ts=ts, sender=sender, elements=elements))

    cat = user("10001", "夜猫")
    bird = user("10002", "早起")
    talk = user("10003", "话痨")
    smile = user("10004", "表情帝")
    sticker = user("10005", "贴图党")
    echo = user("10006", "复读机")

    # 10001 夜猫：3 个夜晚 × 4 条，全在 0–5 点（基准 -13.5 小时 = 本地 00:30）。
    night_first = ""
    for i in range(12):
        push(base - 13.5 * 3_600_000 - (i // 4) * day + (i % 4) * 60_000, cat, [text_element("还没睡，第 %d 条" % i)])
        if not night_first:
            night_first = messages[-1]["id"]

    # 10001 在「最近那个熬夜日的次日」补两条白天消息：熬夜代价（次日 vs 前一天）
    # 才有非零变化率，否则三个夜晚的前后一天条数相同、delta 恒为 0。
    push(base - 5 * 3_600_000, cat, [text_element("白天补一条")])
    push(base - 4.9 * 3_600_000, cat, [text_element("白天再补一条")])

    # 10002 早起：跨 4 天，每天 3 条落在 7 点（基准 -7 小时）；卡片 / 裸链接 / 纯文本轮流。
    for i in range(12):
        ts = base - 7 * 3_600_000 - (i // 3) * day + (i % 3) * 60_000
        if i % 3 == 0:
            card: List[Dict[str, Any]] = [{"type": "json", "data": {"title": "仓库", "url": "https://github.com/x/y"}}]
            if i == 0:
                # 早上回夜里那句 —— 回复边（早起 → 夜猫）与「挖坟」都要有真实样本。
                card.insert(0, reply_element(night_first, "10001", "夜猫"))
            push(ts, bird, card)
        elif i % 3 == 1:
            push(ts, bird, [text_element("看 https://example.com/%d" % i)])
        else:
            push(ts, bird, [text_element("早上好，第 %d 条" % i)])

    # 10003 话痨：20 条、正文最长、@ 别人最多；前 10 条 10 月的 14 点，
    # 后 10 条挪到 11 月的 20 点 —— 两份月份作息不同，time.drift 才有真实的漂移。
    bird_first = next(item["id"] for item in messages if item["sender"]["uin"] == "10002")
    for i in range(20):
        loud = [text_element("这是一段刻意写得很长的正文内容，用来抬高字数，第 %d 条。" % i)]
        if i == 0:
            loud.insert(0, reply_element(bird_first, "10002", "早起"))
        if i % 2 == 0:
            loud.append(at_element("10001", "夜猫"))
        offset = 0 if i < 10 else 30 * day + 6 * 3_600_000
        push(base + (i % 10) * 60_000 + offset, talk, loud)

    # 10004 表情帝：自带表情与商城表情各半，且各自不止一种 —— 多样性 / 主情绪 /
    # 表情包出处才有可比的东西（全是一样的话熵恒为 0，测不出「算对了」）。
    faces = (("[微笑]", "1"), ("[大哭]", "2"), ("[微笑]", "1"))
    packs = (("[聪明]", 236627), ("[无语]", 236628), ("[聪明]", 236627))
    for i in range(12):
        if i % 2 == 0:
            name, face_id = faces[(i // 2) % 3]
            push(base + 30_000 + i * 60_000, smile, [face_element(face_id, name), text_element("哈")])
        else:
            name, package_id = packs[(i // 2) % 3]
            push(
                base + 30_000 + i * 60_000,
                smile,
                [market_face_element(name, "小黄脸", package_id), text_element("嘿")],
            )

    # 10005 贴图党：同一张贴纸反复用（md5 相同）；另加两张真图片 ——「image」
    # 元素在 subType=="sticker" 时归 sticker_count，否则归 image_count，两种都要
    # 有样本，imageHour / media 系列才算得出非零值。
    for i in range(12):
        push(base + 40_000 + i * 60_000, sticker, [image_element("sticker")])
    for i in range(2):
        push(base + 40_500 + i * 60_000, sticker, [image_element("photo")])

    # 10006 复读机：10 条同一句，另加 2 条别的（让「最常用那一句」有明确第一）。
    # 前 6 条轮流挂 😂/🐱/🌸（😂 占 4 条）—— emoji.mood 归「笑」，emoji.diversity
    # 的熵才是非零的；全挂同一个字形的话熵恒为 0，测不出到底算没算。
    emojis = ("😂", "😂", "🐱", "🌸")
    for i in range(10):
        if i < 6:
            body = "确实 " + emojis[i % 4]
        else:
            body = "确实"
        push(base + 50_000 + i * 60_000, echo, [text_element(body)])
    push(base + 55_000, echo, [text_element("有道理")])
    push(base + 56_000, echo, [text_element("说得好")])

    # 真实导出是按时间排好的，这里也排一遍并把 seq 重新编号：life.silence、
    # rel.intimate、hist.necro 这些「相邻两条 / 前因后果」的项才有真实口径的数据。
    messages.sort(key=lambda item: (int(item["timestamp"]), item["id"]))
    for position, item in enumerate(messages, start=1):
        item["seq"] = str(position)

    return messages


def pack_fixture() -> List[Dict[str, Any]]:
    """在 ``ledger_fixture`` 之上补「传播 + 跨月」，供 pack 四项的个人投影用。

    ``ledger_fixture`` 里只有 10005 一个人用表情包、且全部集中在 10 月 ——
    ``pack.spread``（第二个人跟用）与 ``pack.timeline``（两个月的趋势）都没样本。
    这里补三条：10006 跟用同一张；10005 在 32 天后又发一张新的 md5。
    """

    messages = ledger_fixture()
    base = TS_2026_10_27_0600Z
    day = 86_400_000
    echo = user("10006", "复读机")
    sticker = user("10005", "贴图党")
    counter = len(messages)

    def push(ts: int, sender: Dict[str, Any], elements: List[Dict[str, Any]]) -> None:
        nonlocal counter
        counter += 1
        messages.append(
            msg(msg_id="L%03d" % counter, seq=counter, ts=ts, sender=sender, elements=elements)
        )

    # 10006 在 10005 首用之后 10 分钟跟用同一张 —— 传播链有真实的一对。
    push(base + 52_000, echo, [image_element("sticker")])
    # 10005 在 32 天后发一张没出现过的贴纸 —— 月趋势有两个月，新增张数也非零。
    push(base + 32 * day, sticker, [image_element("sticker", md5="a" * 32)])

    messages.sort(key=lambda item: (int(item["timestamp"]), item["id"]))
    for position, item in enumerate(messages, start=1):
        item["seq"] = str(position)
    return messages


def meme_fixture() -> List[Dict[str, Any]]:
    """在 ``ledger_fixture`` 之上补「短梗 / 数字串 / 接龙」三类候选的原料。

    ``ledger_fixture`` 里没有重复的数字串、没有 5 个人接同一句、也没有
    「2–4 字高频短搭配」—— 短梗 / 数字串 / 接龙三项的个人投影都会退化成
    全 0，测不出到底算没算。这里补 2000 条太贵，改补「刚好够门槛」的量：
    同一句「好家伙」由五个人各发 6 条（接龙 30 条、够 min_participants=5），
    同一个数字「233」由三个人各发 6 条。
    """

    messages = ledger_fixture()
    base = TS_2026_10_27_0600Z
    day = 86_400_000
    people = (user("10001", "夜猫"), user("10002", "早起"), user("10003", "话痨"), user("10004", "表情帝"), user("10005", "贴图党"))
    counter = len(messages)

    def push(ts: int, sender: Dict[str, Any], elements: List[Dict[str, Any]]) -> None:
        nonlocal counter
        counter += 1
        messages.append(
            msg(msg_id="L%03d" % counter, seq=counter, ts=ts, sender=sender, elements=elements)
        )

    # 五个人轮流接「好家伙」：每 20 秒一条、共 30 条 —— 接龙整段落在两小时窗口内。
    for i in range(30):
        push(base + 700_000 + i * 20_000, people[i % 5], [text_element("好家伙")])
    # 三个人各发 6 条纯数字「233」——数字串通道有 occ=18 的候选。
    for i in range(18):
        push(base + 900_000 + i * 30_000, people[i % 3], [text_element("233")])
    # 三条「哈哈哈哈」：短梗通道的 2–4 字高频搭配（阈值放宽后才会命中）。
    for i in range(3):
        push(base + 1_400_000 + i * 60_000, people[i % 5], [text_element("哈哈哈哈")])

    _ = day
    messages.sort(key=lambda item: (int(item["timestamp"]), item["id"]))
    for position, item in enumerate(messages, start=1):
        item["seq"] = str(position)
    return messages


def system_fixture() -> List[Dict[str, Any]]:
    """在 ``ledger_fixture`` 之上补「系统消息」与「同秒多人」。

    ``hist.system`` 数的是系统事件，``rec.sameSecond`` 要同一秒里有不同发送者 ——
    两者在 ``ledger_fixture`` 里都没有样本（那个夹具的条数断言已经写死）。
    单独一份，每个测试各取所需。
    """

    messages = ledger_fixture()
    base = TS_2026_10_27_0600Z
    night = user("10001", "夜猫")
    chatty = user("10003", "话痨")
    counter = len(messages)

    def push(ts: int, sender: Dict[str, Any], elements: List[Dict[str, Any]], declared: str = "text", system: bool = False) -> None:
        nonlocal counter
        counter += 1
        messages.append(
            msg(
                msg_id="L%03d" % counter,
                seq=counter,
                ts=ts,
                sender=sender,
                elements=elements,
                declared_type=declared,
                system=system,
            )
        )

    #: 三条系统事件：夜猫撤回 1 次、话痨撤回 1 次 + 加群 1 次。
    push(base + 200_000, night, [system_element(1, "夜猫撤回了一条消息")], "system", True)
    push(base + 201_000, chatty, [system_element(4, "话痨加入群聊")], "system", True)
    push(base + 202_000, chatty, [system_element(1, "话痨撤回了一条消息")], "system", True)

    #: 同一秒里两个人各说一句 —— 同秒多人有真实样本（每人各算到自己头上）。
    push(base + 300_000, night, [text_element("同秒一句")])
    push(base + 300_000, chatty, [text_element("同秒另一句")])

    messages.sort(key=lambda item: (int(item["timestamp"]), item["id"]))
    for position, item in enumerate(messages, start=1):
        item["seq"] = str(position)
    return messages

def social_fixture() -> List[Dict[str, Any]]:
    """在 ``ledger_fixture`` 之上补「双向往来 + 互动动作」。

    ``social.balance`` 要一对双向都有量的关系，``social.interactVerbs`` 要
    ``subType=17`` 的互动动作 —— 两者都不该混进 ``ledger_fixture``（那批断言
    已经写死了条数），所以单独一份。
    """

    messages = interact_fixture()
    base = TS_2026_10_27_0600Z
    counter = len(messages)

    def push(ts: int, sender: Dict[str, Any], elements: List[Dict[str, Any]]) -> None:
        nonlocal counter
        counter += 1
        messages.append(msg(msg_id="S%03d" % counter, seq=counter, ts=ts, sender=sender, elements=elements))

    cat = user("10001", "夜猫")
    bird = user("10002", "早起")
    bird_first = next(item["id"] for item in messages if item["sender"]["uin"] == "10002")

    # 10001 连回 10002 三条：于是 10001 -> 10002 = 3、10002 -> 10001 = 1，
    # 对等度 = 1/3，且总量 4 —— 双向都有量、又不是满分，断言才分得出对错。
    for i in range(3):
        push(base + 70_000 + i * 60_000, cat, [reply_element(bird_first, "10002", "早起"), text_element("回你第 %d 条" % i)])
    # 一段四人复读：同一句话连着刷 4 条，于是 social.repeatFaction 里
    # 三个复读者各「参与 1 段」，起头的是 10004。
    for who, ts in (
        (user("10004", "表情帝"), base + 80_000),
        (user("10005", "贴图党"), base + 81_000),
        (user("10006", "复读机"), base + 82_000),
        (user("10004", "表情帝"), base + 83_000),
    ):
        push(ts, who, [text_element("确实是这样")])

    messages.sort(key=lambda item: (int(item["timestamp"]), item["id"]))
    for position, item in enumerate(messages, start=1):
        item["seq"] = str(position)
    return messages

def interact_fixture() -> List[Dict[str, Any]]:
    """在 ``ledger_fixture`` 之上补三条互动动作（戳一戳 / 拍了拍）。

    互动动作是 ``subType=17`` 的 system 消息：它们会进 ``messages``，但**不该**
    混进别人的发言条数里 —— 所以单独一份夹具，别去污染 ``ledger_fixture``
    那批已经写好实测断言的数字。
    """

    messages = ledger_fixture()
    base = TS_2026_10_27_0600Z
    counter = len(messages)

    def push(ts: int, sender: Dict[str, Any], elements: List[Dict[str, Any]]) -> None:
        nonlocal counter
        counter += 1
        messages.append(msg(msg_id="I%03d" % counter, seq=counter, ts=ts, sender=sender, elements=elements))

    push(base + 60_000, user("10003", "话痨"), [interact_element("拍了拍", "10003", "话痨", "10001", "夜猫")])
    push(base + 61_000, user("10003", "话痨"), [interact_element("踢了踢", "10003", "话痨", "10001", "夜猫")])
    push(base + 62_000, user("10001", "夜猫"), [interact_element("戳了戳", "10001", "夜猫", "10003", "话痨")])

    messages.sort(key=lambda item: (int(item["timestamp"]), item["id"]))
    for position, item in enumerate(messages, start=1):
        item["seq"] = str(position)
    return messages


def media_fixture() -> List[Dict[str, Any]]:
    """在 ``ledger_fixture`` 之上补一批「有体积、有扩展名、有域名」的资源。

    ``ledger_fixture`` 里的图片统一是同一张 1234 字节的 a.jpg、链接只有卡片里的
    那一个「仓库」，media 六项个人投影里有一半（最大图 / 月趋势 / 文件类型谱）
    根本凑不出差异 —— 所以单独一份夹具，不去污染已经写死数字的那批断言。

    加料清单（全部挂在 10005 贴图党与 10002 早起身上）：

    * 10005 两张同名不同 md5 的图（一张 3 MB 的 png、一张 512 KB 的 gif），
      再补一张与已有 sticker 同 md5 的第二张 —— 让「同图反复发」也有非零值；
    * 10005 一个 8 MB 的 zip 文件（体积之王、走「其他」以外的扩展名分支）；
    * 10002 一条带外链的图片（example.com 域名，media.links 的第二档）。
    """

    messages = ledger_fixture()
    base = TS_2026_10_27_0600Z
    counter = len(messages)

    def push(ts: int, sender: Dict[str, Any], elements: List[Dict[str, Any]]) -> None:
        nonlocal counter
        counter += 1
        messages.append(msg(msg_id="M%03d" % counter, seq=counter, ts=ts, sender=sender, elements=elements))

    sticker = user("10005", "贴图党")
    early = user("10002", "早起")

    push(base + 50_000, sticker, [image_element(md5="big-png", size=3_145_728, filename="巨图.png")])
    push(base + 51_000, sticker, [image_element(md5="mid-gif", size=524_288, filename="动图.gif")])
    push(base + 52_000, sticker, [image_element(md5="d41d8cd98f00b204e9800998ecf8427e", filename="a.jpg")])
    push(base + 53_000, sticker, [file_element("归档.zip", 8_388_608)])
    push(base + 54_000, early, [image_element(md5="big-png", size=3_145_728, filename="巨图.png")])

    messages.sort(key=lambda item: (int(item["timestamp"]), item["id"]))
    for position, item in enumerate(messages, start=1):
        item["seq"] = str(position)
    return messages


def emoji_burst_fixture() -> List[Dict[str, Any]]:
    """在 ``ledger_fixture`` 之上补一个「一条里塞好几个 emoji」的人（20009 刷屏）。

    ``ledger_fixture`` 里每个人的 emoji 都是「一条一个」（例如「确实 😂」），
    ``emote.multi`` 的个人版永远算不出非零值 —— 补一个人不会动别人任何计数。
    """

    messages = ledger_fixture()
    base = TS_2026_10_27_0600Z
    counter = len(messages)
    burst = user("20009", "刷屏")

    texts = ("😂😂", "😂🐱🌸", "哈哈哈", "🐱🐱🐱")
    for index, text in enumerate(texts):
        counter += 1
        messages.append(
            msg(
                msg_id="E%03d" % counter,
                seq=counter,
                ts=base + 70_000 + index * 60_000,
                sender=burst,
                elements=[text_element(text)],
            )
        )

    messages.sort(key=lambda item: (int(item["timestamp"]), item["id"]))
    for position, item in enumerate(messages, start=1):
        item["seq"] = str(position)
    return messages


def site_scripts(path):
    """Read the script payload actually shipped in a static site ZIP."""
    import base64, gzip, json, zipfile
    with zipfile.ZipFile(path) as archive:
        names = sorted(name for name in archive.namelist() if name.startswith('report-') and name.endswith('.js'))
        chunks = [json.loads(archive.read(name).decode('ascii').split('=', 1)[1][:-1]) for name in names]
        return '\n'.join(json.loads(gzip.decompress(base64.b64decode(''.join(chunks))).decode('utf8')))
