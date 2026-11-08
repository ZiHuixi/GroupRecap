# -*- coding: utf-8 -*-
"""合成一份「什么都有一点」的 QQ 群聊导出，用来当主题开发的测试数据。

**这份数据从头到尾都是编的**：群名、群号、成员、每一句话都是这个脚本现造的，
没有一个字节来自真实的群。所以它天生就是去敏的 —— 不存在「先拿真数据再洗」
那一步，也就不会因为洗漏了某个字段而漏出真人的群名片。

为什么要有它：主题开发要看的是「数据长什么样、画出来什么效果」。拿真报告开发
有两个麻烦，一是真报告不能给外人，二是真报告里某些项恰好没数据、看不到效果。
这份语料按 207 个分析项的触发条件反推着造，覆盖率见 README。

用法（在 repo/ 下）：

    python templates/_toolkit/dataset/make_corpus.py            # 只造语料
    python templates/_toolkit/dataset/make_corpus.py --report    # 再跑一遍流水线出报告

报告默认按 **private（原样）** 生成 —— 主题作者要在这份数据上看到所有分支，
包括文件名、群名这些 `share` / `public` 档会抹掉的字段。想验脱敏后的样子：

    python templates/_toolkit/dataset/make_corpus.py --report --privacy share --out /tmp/x

产物：

    corpus.json   合成导出（QCE 格式，能直接喂给 app.pipeline.run_analysis）
    report.json   跑完流水线的报告（--report 才有）

两个文件都在 .gitignore 的例外里：templates/**/*.json 是放行的。
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

#: 固定种子。改这个数字等于换一份数据 —— 覆盖率的读数也就跟着变，别随手改。
SEED = 20261107

#: 群与身份。全部编造：群号用 100000000 起的整段，uin 用 20000000 起。
GROUP_NAME = "夜航船读书会"
GROUP_ID = "100086001"
PEER_UID = "926399373"

#: 成员表。字段与 QCE 导出的 sender 一致。
#: group_card 为空的那几个人是**故意的** —— qa.missingField 要统计「无群名片」。
MEMBERS: List[Dict[str, str]] = [
    {"uin": "20000001", "uid": "u_20000001", "name": "沈砚", "group_card": "沈砚", "title": "群主"},
    {"uin": "20000002", "uid": "u_20000002", "name": "林照", "group_card": "林照·夜班", "title": ""},
    {"uin": "20000003", "uid": "u_20000003", "name": "周迟", "group_card": "周迟", "title": "管理员"},
    {"uin": "20000004", "uid": "u_20000004", "name": "许知白", "group_card": "", "title": ""},
    {"uin": "20000005", "uid": "u_20000005", "name": "陆小满", "group_card": "小满", "title": ""},
    {"uin": "20000006", "uid": "u_20000006", "name": "苏未", "group_card": "苏未", "title": ""},
    {"uin": "20000007", "uid": "u_20000007", "name": "叶青梧", "group_card": "", "title": ""},
    {"uin": "20000008", "uid": "u_20000008", "name": "闻笛", "group_card": "闻笛（备考中）", "title": ""},
    {"uin": "20000009", "uid": "u_20000009", "name": "顾长风", "group_card": "顾长风", "title": ""},
    {"uin": "20000010", "uid": "u_20000010", "name": "白露", "group_card": "", "title": ""},
    {"uin": "20000011", "uid": "u_20000011", "name": "程一鸣", "group_card": "一鸣", "title": ""},
    {"uin": "20000012", "uid": "u_20000012", "name": "江宁", "group_card": "江宁", "title": ""},
    {"uin": "20000013", "uid": "u_20000013", "name": "秦望", "group_card": "秦望", "title": ""},
    {"uin": "20000014", "uid": "u_20000014", "name": "温叙", "group_card": "", "title": ""},
    {"uin": "20000015", "uid": "u_20000015", "name": "霜序", "group_card": "霜序", "title": ""},
    {"uin": "20000016", "uid": "u_20000016", "name": "陈默", "group_card": "陈默", "title": ""},
    #: 一个机器人：名字命中「管家」硬词，且正文里反复出现固定模板句。
    #: cross.botHuman 要看到它；同时 drop_bots=False 才不会被剔掉。
    {"uin": "20000099", "uid": "u_20000099", "name": "读书小管家", "group_card": "读书小管家", "title": ""},
    #: 空气人（person.air）：说过两句话就再没出现，也从没被谁 @ 或回复。
    {"uin": "20000017", "uid": "u_20000017", "name": "江雪", "group_card": "", "title": ""},
    #: 冷落者（rel.cold）：一个人说了一百多条，但没人接、没人 @。
    {"uin": "20000018", "uid": "u_20000018", "name": "孤舟", "group_card": "", "title": ""},
]

#: 时间轴：2026-05-01 00:00 +08 到 2026-10-27 23:59 +08。半年，够月度类分析项用。
BASE_MS = 1777564800000  # 2026-05-01T00:00:00+08:00
DAYS = 180
HOUR_MS = 3_600_000
DAY_MS = 86_400_000

#: 常用句子。刻意混了长句、短句、纯标点、颜文字、缩写、unicode emoji ——
#: 词云、字数分布、短句榜、颜文字榜、缩写榜分别要吃这些。
LINES = [
    "这本书第三卷的节奏太慢了，我看了三天还没走出去",
    "有人看过他早期的短篇吗，比长篇锋利得多",
    "今晚八点老地方读书会，来不来",
    "我先把上个月欠的书评补了",
    "这个译者换人了，语气完全不一样",
    "笑死",
    "确实",
    "好",
    "？",
    "……",
    "。。。",
    "(╯‵□′)╯",
    "yyds",
    "awsl",
    "xswl",
    "这本书我吹爆 😂😂",
    "读完了 🎉",
    "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
    "谁有那本绝版的电子版，求一个",
    "周五的场子我订了，老规矩靠窗那桌",
    "新来的朋友先做个自我介绍吧",
    "别卷了，十一点了都睡吧",
    "我承认我看不懂最后两章",
    "作者在后记里说这本书写了七年，难怪",
    "说句题外话，最近天气真的一秒入秋",
    "有没有人跟我一样，读着读着就开始发呆",
    "这段我要念给你听",
    "突然想起来，去年这个时候我们也在读这本",
    "打卡",
    "在的",
    "收到",
    "111",
    "啊这",
    "救命",
    "太真实了",
    "我先睡了，明天聊",
]

#: 长文（msg.longPost 要 200 字以上）。语料里放几条就够。
#: 注意：这个常量必须**明显超过** 200 字 —— 第一版写了 191 字，msg.longPost 一直是空的。
LONG_POST = (
    "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，"
    "其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者"
    "和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局"
    "但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道"
    "那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成"
    "宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。"
    "我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。"
    "我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。"
    "这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。"
)

#: 拼词建议（word.pairs）的核心短语：前后各挂一个轮换的词，两侧邻接熵才不塌。
#: 「读 + 绝版书」在 jieba 里是相邻的两个 token，正是要被建议合并成「读绝版书」的那一对。
PAIR_CORE = "读绝版书"

#: 机器人模板句：命中 filters.BOT_TEMPLATE_PATTERNS 里的固定推送文案。
BOT_LINES = [
    "欢迎大佬加入群聊",
    "UP主：夜航船 点赞：120 投币：30 收藏：45",
    "你是第 3 个起床的人",
    "欢迎新人积极水群",
    "思考中，请再等一会儿",
]

#: 表情包名字（market_face）。包名固定几个，pack.py 要靠包名归组。
MARKET_FACES = [
    ("[聪明]", "小黄脸"),
    ("[流泪]", "小黄脸"),
    ("[doge]", "doge"),
    ("[捂脸笑]", "小黄脸"),
    ("[吃瓜]", "吃瓜群众"),
    ("[打call]", "小黄脸"),
]

#: QQ 自带表情（face 元素）。
FACES = [("1", "[微笑]"), ("14", "[大哭]"), ("178", "[捂脸]"), ("13", "[呲牙]"), ("182", "[赞]")]

#: Unicode emoji。
EMOJIS = ["😂", "🎉", "👍", "🥲", "🔥", "📚"]

#: 卡片（json 元素）。域名要多样，topic.linkType 要分类型。
CARDS = [
    ("豆瓣读书 · 夜航船", "https://book.douban.com/subject/1234567/"),
    ("微信读书", "https://weread.qq.com/web/bookDetail/abc"),
    ("B 站 · 三小时讲完这本书", "https://www.bilibili.com/video/BV1xx411c7mD"),
    ("知乎 · 如何评价这本书", "https://www.zhihu.com/question/123456"),
    ("淘宝 · 精装版", "https://item.taobao.com/item.htm?id=123"),
    ("GitHub · 读书笔记仓库", "https://github.com/example/notes"),
]


# ---------------------------------------------------------------- 构造工具

def _text(text: str) -> Dict[str, Any]:
    return {"type": "text", "data": {"text": text}}


def _image(md5: str, size: int, filename: str, subtype: str = "photo") -> Dict[str, Any]:
    return {
        "type": "image",
        "data": {
            "filename": filename,
            "size": size,
            "width": 1280,
            "height": 720,
            "md5": md5,
            "url": "",
            "subType": subtype,
        },
    }


def _face(face_id: str, name: str) -> Dict[str, Any]:
    return {"type": "face", "data": {"id": face_id, "name": name, "faceType": 1}}


def _market(name: str, pack: str) -> Dict[str, Any]:
    #: 用 crc32 而不是内置 hash()：后者对字符串带 per-process 随机化（PYTHONHASHSEED），
    #: 同一份语料跑两遍会得到不同的 emojiId，corpus.json 的哈希就不稳定了。
    return {
        "type": "market_face",
        "data": {
            "name": name,
            "packName": pack,
            "emojiId": "e" + str(zlib.crc32(name.encode("utf-8")) % 100000),
            "emojiPackageId": zlib.crc32(pack.encode("utf-8")) % 1000,
            "url": "https://gxh.vip.qq.com/club/item/parcel/item/%s.png" % name,
        },
    }


def _uid(uin: str) -> str:
    """QCE 里的 uid 是 `u_` 加一串十六进制；这里按 uin 派生，稳定且不重复。"""

    return "u_" + uin


def _at(uin: str, name: str) -> Dict[str, Any]:
    return {"type": "at", "data": {"uid": _uid(uin), "uin": uin, "name": name, "atType": 2}}


def _reply(message_id: str, sender_uin: str, sender_name: str, preview: str) -> Dict[str, Any]:
    return {
        "type": "reply",
        "data": {
            "messageId": message_id,
            "senderUin": sender_uin,
            "senderName": sender_name,
            "content": preview,
            "timestamp": 0,
        },
    }


def _card(title: str, url: str) -> Dict[str, Any]:
    return {"type": "json", "data": {"title": title, "url": url, "preview": url, "app": "com.tencent.structmsg"}}


def _forward(count: int = 3) -> Dict[str, Any]:
    return {"type": "forward", "data": {"title": "群聊的聊天记录", "messageCount": count}}


def _video(name: str = "v.mp4", size: int = 3_145_728) -> Dict[str, Any]:
    #: 真实导出的 video 元素**没有 duration**，qa.videoDuration 就是量这件事的。
    return {"type": "video", "data": {"filename": name, "size": size, "md5": "v" * 32}}


def _audio(name: str = "a.amr", size: int = 24_576) -> Dict[str, Any]:
    return {"type": "audio", "data": {"filename": name, "size": size, "duration": "6"}}


def _file(name: str, size: int) -> Dict[str, Any]:
    return {"type": "file", "data": {"filename": name, "size": size, "md5": "f" * 32}}


def _wallet() -> Dict[str, Any]:
    return {"type": "wallet", "data": {"title": "红包"}}


def _system(subtype: int, text: str, items: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    data: Dict[str, Any] = {"subType": subtype, "text": text}
    if items is not None:
        data["items"] = items
    return {"type": "system", "data": data}


def _nudge_items(verb: str, from_name: str, from_uin: str, to_name: str, to_uin: str, tail: str = "") -> List[Dict[str, Any]]:
    """互动动作（拍一拍）的 items。

    elements.py 的判据是「必须有一个 type=img 且 src 含 nudgeaction 的项」，
    图标后面第一个 nor 是动词、前面最近的 qq 是发起者、后面最近的 qq 是受者。
    """

    items: List[Dict[str, Any]] = [
        {"type": "qq", "text": from_name, "uid": _uid(from_uin)},
        {"type": "img", "src": "https://gchat.qpic.cn/nudgeaction/nudge.png"},
        {"type": "nor", "text": verb},
        {"type": "qq", "text": to_name, "uid": _uid(to_uin)},
    ]
    if tail:
        items.append({"type": "nor", "text": tail})
    return items


class Corpus:
    """攒消息。seq 与 id 由这里统一发，免得手写重复。"""

    def __init__(self, seed: int = SEED) -> None:
        self.rng = random.Random(seed)
        self.rows: List[Dict[str, Any]] = []
        self.seq = 1000
        #: 记住最近若干条 (msg_id, ts, uin, name, text)，回复要用。
        self.recent: List[Dict[str, Any]] = []
        #: 故意跳号：每 37 条空出 1-2 个 seq（qa.seqGap 要看缺号）。
        self._gap_every = 37
        self._counter = 0

    def add(
        self,
        ts: int,
        member: Dict[str, str],
        elements: List[Dict[str, Any]],
        *,
        declared_type: str = "text",
        system: bool = False,
        recalled: bool = False,
        raw_text: str = "",
    ) -> str:
        self._counter += 1
        self.seq += 1
        if self._counter % self._gap_every == 0:
            self.seq += self.rng.choice((1, 2))
        msg_id = "m%06d" % self._counter
        row = {
            "id": msg_id,
            "seq": str(self.seq),
            "timestamp": ts,
            "time": "",
            #: member 里已经带 uid（QCE 的 sender.uid）。互动动作要靠它映射回人。
            "sender": dict(member),
            "type": declared_type,
            "content": {
                "text": raw_text,
                "html": "",
                "elements": elements,
                "resources": [],
                "mentions": [],
            },
            "recalled": recalled,
            "system": system,
        }
        self.rows.append(row)
        plain = raw_text or " ".join(
            str((e.get("data") or {}).get("text") or "") for e in elements if e.get("type") == "text"
        )
        record = {"id": msg_id, "ts": ts, "uin": member["uin"], "name": member["name"], "text": plain}
        self.recent.append(record)
        if len(self.recent) > 40:
            self.recent.pop(0)
        return msg_id

    def say(self, ts: int, member: Dict[str, str], text: str, extra: Optional[List[Dict[str, Any]]] = None) -> str:
        elements = [_text(text)]
        if extra:
            elements.extend(extra)
        return self.add(ts, member, elements, raw_text=text)

    def session(self, ts: int, members: List[Dict[str, str]], count: int, *, gap_ms: int = 45_000) -> int:
        """一段连续对话，返回结束时间。"""

        cursor = ts
        for _ in range(count):
            who = self.rng.choice(members)
            roll = self.rng.random()
            if roll < 0.68:
                self.say(cursor, who, self.rng.choice(LINES))
            elif roll < 0.76:
                self.say(cursor, who, self.rng.choice(LINES), [_face(*self.rng.choice(FACES))])
            elif roll < 0.82:
                self.say(cursor, who, "", [_market(*self.rng.choice(MARKET_FACES))])
            elif roll < 0.87:
                self.say(cursor, who, "", [_image("i" * 32, 240_000, "p%d.jpg" % self.rng.randint(1, 9))])
            elif roll < 0.90:
                self.say(cursor, who, "", [_image("s" * 32, 80_000, "sticker%d.gif" % self.rng.randint(1, 6), "sticker")])
            elif roll < 0.94 and self.recent:
                #: 同理，只回本场参与者说过的话 —— 回孤舟一句就给他记一次「被回复」，
                #: rel.cold 要的正是 replied=0。
                club = {m["uin"] for m in members}
                pool = [r for r in self.recent if r["uin"] in club] or self.recent
                target = self.rng.choice(pool)
                self.say(
                    cursor,
                    who,
                    "同意 " + self.rng.choice(LINES)[:6],
                    [_reply(target["id"], target["uin"], target["name"], target["text"][:20])],
                )
            elif roll < 0.97:
                #: 只在**本场参与者**里挑 @ 对象，不能从全局 MEMBERS 抽 ——
                #: 江雪(20000017) 要维持 at_received=0 才够得上「空气人」，
                #: 孤舟(20000018) 要维持 at_received=0 才够得上「冷落者」，
                #: 抽到他们就把这两项的极端形态打破了。
                other = self.rng.choice([m for m in members if m["uin"] != who["uin"]])
                self.say(cursor, who, "@" + other["name"] + " " + self.rng.choice(LINES), [_at(other["uin"], other["name"])])
            else:
                self.say(cursor, who, self.rng.choice(LINES) + self.rng.choice(EMOJIS))
            cursor += self.rng.randint(gap_ms // 4, gap_ms * 3)
        return cursor


# ---------------------------------------------------------------- 语料主体

def build(seed: int = SEED) -> List[Dict[str, Any]]:
    c = Corpus(seed)
    rng = c.rng
    members = MEMBERS

    # ---- 日常：每天 1-3 场，覆盖全天候
    for day in range(DAYS):
        day_start = BASE_MS + day * DAY_MS
        for _ in range(rng.randint(1, 3)):
            #: 时段刻意不均匀：晚上最多，凌晨其次，上午最少。
            slot = rng.choices(
                (0, 6, 9, 12, 15, 19, 20, 21, 22, 23),
                weights=(6, 3, 2, 5, 4, 9, 14, 16, 12, 8),
            )[0]
            ts = day_start + slot * HOUR_MS + rng.randint(0, 3300) * 1000
            #: 只从「正常成员」里抽。江雪(空气人)、孤舟(冷落者)、读书小管家(机器人)
            #: 各要维持零被 @ / 零被回复 / 纯模板句的极端形态，掺进随机场就废了。
            group = rng.sample(members[:14], rng.randint(2, 5))
            c.session(ts, group, rng.randint(3, 9))

    # ---- 特殊事件（都放在固定位置，保证每次都出现）

    base = BASE_MS + 40 * DAY_MS

    # 1) 刷屏：一个人连发 9 条，间隔 8 秒（msg.flood 要连续 >=5 条、间隔 <=30 秒）
    flood_ts = base + 20 * HOUR_MS
    for i in range(9):
        c.say(flood_ts + i * 8_000, members[0], "刷屏测试第 %d 条" % (i + 1))

    # 2) 冷场：说一句，隔 45 分钟才有人接（msg.deadAir 要 >=1800 秒）
    dead_ts = base + 2 * DAY_MS + 15 * HOUR_MS
    c.say(dead_ts, members[1], "有人在吗")
    c.say(dead_ts + 45 * 60_000, members[2], "刚看到")

    # 3) 图片轰炸：60 秒内发 6 张（rec.imageBurst 要 60 秒内 >=5 张）
    burst_ts = base + 3 * DAY_MS + 21 * HOUR_MS
    for i in range(6):
        c.say(burst_ts + i * 9_000, members[3], "", [_image("b%d" % i + "x" * 31, 300_000 + i, "burst%d.jpg" % i)])

    # 4) 同一秒与同一毫秒
    same_ts = base + 4 * DAY_MS + 20 * HOUR_MS
    c.say(same_ts, members[4], "同时发")
    c.say(same_ts, members[5], "同一秒")
    c.say(same_ts, members[6], "同一毫秒")
    c.say(same_ts, members[7], "还是同一毫秒")
    c.say(same_ts + 1, members[8], "晚一毫秒")

    # 5) 长文（msg.longPost 要 >=200 字）
    for i in range(4):
        c.say(base + (5 + i) * DAY_MS + 22 * HOUR_MS, members[i % 3], LONG_POST)

    # 6) 复制粘贴：同一段 40+ 字的话被 3 个人发
    copy_text = "这段话说得真好我抄下来了：一个人如果知道自己为什么而活，他就可以忍受任何一种生活。"
    for i in range(3):
        c.say(base + 8 * DAY_MS + (21 + i) * HOUR_MS, members[i + 2], copy_text)

    # 7) 复读：同一句短话 5 个人连着发
    for i in range(5):
        c.say(base + 9 * DAY_MS + 20 * HOUR_MS + i * 5_000, members[i], "读到哪了")

    # 8) 接龙：数字接龙
    for i in range(8):
        c.say(base + 10 * DAY_MS + 19 * HOUR_MS + i * 12_000, members[i % 6], str(i + 1))

    # 9) 隔很久才回复：回一条两个月前的话
    old_target = c.rows[5]
    necro_ts = BASE_MS + 70 * DAY_MS + 21 * HOUR_MS
    c.say(
        necro_ts,
        members[10],
        "翻到两个月前这条，突然有话说",
        [_reply(old_target["id"], old_target["sender"]["uin"], old_target["sender"]["name"], "两个月的旧话")],
    )

    # 10) 空引用回复：指向一个不存在的 id
    c.say(
        base + 12 * DAY_MS + 20 * HOUR_MS,
        members[11],
        "这条回的是已经被删的消息",
        [_reply("m999999", "29999999", "已退群的人", "看不见的内容")],
    )

    # 11) 卡片
    for i, (title, url) in enumerate(CARDS):
        c.say(base + (13 + i) * DAY_MS + 21 * HOUR_MS, members[i % 5], "", [_card(title, url)])
    #: 正文里带裸链接的（has_link，但 _clean 会把 URL 剥掉）
    c.say(base + 19 * DAY_MS + 20 * HOUR_MS, members[2], "这篇值得一看 https://example.com/article/42")

    # 12) 转发
    for i in range(3):
        c.say(base + (20 + i) * DAY_MS + 22 * HOUR_MS, members[i], "", [_forward(3 + i)])

    # 13) 视频 / 语音 / 文件 / 红包
    c.say(base + 24 * DAY_MS + 20 * HOUR_MS, members[3], "", [_video()])
    c.say(base + 24 * DAY_MS + 20 * HOUR_MS + 60_000, members[4], "", [_video("v2.mp4", 8_388_608)])
    c.say(base + 25 * DAY_MS + 21 * HOUR_MS, members[5], "", [_audio()])
    c.say(base + 25 * DAY_MS + 21 * HOUR_MS + 30_000, members[6], "", [_audio("a2.amr", 40_960)])
    for i, (name, size) in enumerate(
        [("读书笔记.pdf", 2_097_152), ("书单.xlsx", 45_056), ("封面.jpg", 800_000), ("存档.zip", 12_582_912)]
    ):
        c.say(base + (26 + i) * DAY_MS + 20 * HOUR_MS, members[i % 6], "", [_file(name, size)])
    c.say(base + 30 * DAY_MS + 20 * HOUR_MS, members[7], "", [_wallet()])

    # 14) 系统消息：各种 subType
    system_cases = [
        (1, "沈砚 邀请 白露 加入了群聊"),
        (2, "林照 退出了群聊"),
        (3, "许知白 被 沈砚 移出了群聊"),
        (4, "周迟 修改了群名"),
        (5, "苏未 上传了群文件"),
        (6, "沈砚 撤回了消息"),
        (8, "顾长风 设置了群公告"),
        (9, "叶青梧 获得了好友邀请"),
    ]
    for i, (subtype, text) in enumerate(system_cases):
        c.add(
            base + (31 + i) * DAY_MS + 20 * HOUR_MS,
            members[0],
            [_system(subtype, text)],
            declared_type="system",
            system=True,
            raw_text=text,
        )

    # 15) 互动动作（拍一拍）：subType=17 + nudgeaction 图标
    verbs = ["拍了拍", "揉了揉", "戳了戳", "踢了踢", "摸了摸"]
    for i in range(12):
        src = members[i % 8]
        dst = members[(i + 3) % 8]
        verb = verbs[i % len(verbs)]
        tail = " 的肚子，然后跑了" if i % 3 == 0 else ""
        c.add(
            base + (40 + i) * DAY_MS // 12 + 21 * HOUR_MS,
            src,
            [_system(17, "%s %s %s%s" % (src["name"], verb, dst["name"], tail),
                     _nudge_items(verb, src["name"], src["uin"], dst["name"], dst["uin"], tail))],
            declared_type="system",
            system=True,
        )

    # 16) 撤回
    for i in range(5):
        c.add(
            base + (50 + i) * DAY_MS + 21 * HOUR_MS,
            members[i],
            [_text("这条要说错话了")],
            recalled=True,
            raw_text="这条要说错话了",
        )

    # 17) 群名片改名：同一个人中途换名片
    changer = members[1]
    for i in range(30):
        member = dict(changer)
        member["group_card"] = "林照·夜班" if i < 15 else "林照·白班"
        c.say(base + (60 + i) * DAY_MS // 30 + 20 * HOUR_MS, member, "换了个名片")

    # 18) 昵称也换过的人
    nick_changer = dict(members[8])
    for i in range(20):
        member = dict(nick_changer)
        member["name"] = "顾长风" if i < 10 else "顾长风_改"
        c.say(base + (70 + i) * DAY_MS // 20 + 21 * HOUR_MS, member, "改个名")

    # 19) 长期不说话的人：白露只在最开始说过两句
    for i in range(2):
        c.say(BASE_MS + i * 60_000, members[9], "刚进群，大家好")

    # 20) 深夜党
    for i in range(20):
        c.say(BASE_MS + (80 + i) * DAY_MS // 20 + i % 4 * HOUR_MS, members[i % 4], "凌晨 %d 点还在" % (i % 4))

    # 21) 早起党
    for i in range(12):
        c.say(BASE_MS + (90 + i) * DAY_MS // 12 + 6 * HOUR_MS, members[(i + 2) % 6], "早安")

    # 22) 大量 emoji 消息
    for i in range(40):
        c.say(base + 100 * DAY_MS // 40 + 20 * HOUR_MS, members[i % 9], "".join(rng.choice(EMOJIS) for _ in range(rng.randint(1, 3))))

    # 23) 表情包：同 md5 跨人多发、跨月发、有人偏爱某个包
    for i in range(60):
        who = members[i % 10]
        name, pack = MARKET_FACES[i % len(MARKET_FACES)]
        c.say(base + 110 * DAY_MS * i // 60 + 20 * HOUR_MS, who, "", [_market(name, pack)])

    # 24) 自带表情
    for i in range(50):
        c.say(base + 120 * DAY_MS * i // 50 + 21 * HOUR_MS, members[i % 12], "", [_face(*FACES[i % len(FACES)])])

    # 25) 纯标点与颜文字
    for i in range(10):
        c.say(base + 130 * DAY_MS * i // 10 + 20 * HOUR_MS, members[i % 8], rng.choice(["。。。", "……", "？？？", "！！！"]))
    for i in range(8):
        c.say(base + 135 * DAY_MS * i // 8 + 21 * HOUR_MS, members[i % 7], rng.choice(["(╯‵□′)╯", "(￣▽￣)", "_(:з」∠)_"]))

    # 26) 缩写
    for i, word in enumerate(["yyds", "awsl", "xswl", "nsdd", "u1s1", "dddd"]):
        for j in range(4):
            c.say(base + 140 * DAY_MS // 6 + i * DAY_MS + j * 60_000, members[j], word)

    # 27) 提问与回答
    for i in range(25):
        asker = members[i % 6]
        answerer = members[(i + 2) % 6]
        ts = base + 150 * DAY_MS * i // 25 + 20 * HOUR_MS
        c.say(ts, asker, "有人知道这本书第 %d 章讲什么吗？" % (i + 1))
        if i % 4 != 3:
            c.say(ts + 90_000, answerer, "大概是说第 %d 章的事" % (i + 1))

    # ---- 关系网络：单箭头 / 追着回复 / 同好 / 冷落 / 被无视
    #: 这几项都要**明确的方向性**（A 老找 B、B 从不找 A），随机发消息凑不出来。
    #: 注意每条边的次数要过各自的阈值：social.arrow 要 10，rel.oneArrow 要 10，
    #: cross.replyBond 要 strength >= 20 —— 所以边必须**粗**，不能撒胡椒面。
    rel_base = base + 150 * DAY_MS
    #: 单箭头受体：只被找、从不主动找别人。叶青梧。
    ignored_one = members[6]
    arrow_sources = [members[2], members[3], members[4], members[5]]
    for i in range(48):
        who = arrow_sources[i % len(arrow_sources)]
        #: 每条边各 12 次，四条边 = 48 次，全都指向同一个人。
        ts = rel_base + i * 11 * 60_000
        if i % 3 == 2:
            anchor_msg = c.say(ts, ignored_one, "我先看会儿书")
            c.say(
                ts + 45_000,
                arrow_sources[(i + 1) % len(arrow_sources)],
                "我也这么觉得",
                [_reply(anchor_msg, ignored_one["uin"], ignored_one["name"], "我先看会儿书")],
            )
        else:
            c.say(
                ts,
                who,
                "@" + ignored_one["name"] + " 说说呗",
                [_at(ignored_one["uin"], ignored_one["name"])],
            )

    #: 被无视（rel.ignored）：@ 完半天不吭声。做法是把一串 @ 打在某人身上，
    #: 然后让他隔 40 分钟才出现一次 —— 每次 @ 都被记成一次「被无视」。
    silent_one = members[13]
    for i in range(16):
        ts = rel_base + 200 * 60_000 + i * 5 * 60_000
        c.say(ts, members[11], "@" + silent_one["name"] + " 在吗", [_at(silent_one["uin"], silent_one["name"])])
        #: 只隔 40 分钟回一句，剩下的 @ 全落在 30 分钟窗口之外。
        if i % 8 == 0:
            c.say(ts + 40 * 60_000, silent_one, "刚看到")

    #: 追着回复（rel.chain）：同一个人连着回同一个人 >=2 次。
    chain_base = base + 155 * DAY_MS
    chain_target = c.say(chain_base, members[7], "今晚谁来讲")
    for i in range(4):
        c.say(
            chain_base + (i + 1) * 40_000,
            members[8],
            "我来我来第 %d 次" % (i + 1),
            [_reply(chain_target, members[7]["uin"], members[7]["name"], "今晚谁来讲")],
        )

    #: 同好（rel.hobby）：两个人 @ 的对象集合高度重叠（共同 / 并集）。
    hobby_base = base + 158 * DAY_MS
    hobby_people = [members[9], members[10]]
    #: 每人至少 @ 6 个**不同**的人，才过 HOBBY_MIN_EDGES=5；两人集合重叠度高，
    #: 相似度（共同 ÷ 并集）才够看。
    hobby_targets = [members[0], members[1], members[2], members[3], members[4], members[5]]
    for i in range(36):
        who = hobby_people[i % 2]
        to = hobby_targets[i % len(hobby_targets)]
        c.say(hobby_base + i * 5 * 60_000, who, "@" + to["name"] + " 你觉得呢", [_at(to["uin"], to["name"])])

    #: 空气人（person.air）：发言 <= 30 条，且从没被回复、没被 @。
    #: 江雪只在开场说了两句，之后再没出现，也没进任何关系网络。
    for i in range(2):
        c.say(BASE_MS + i * 90_000, members[17], "刚进群，大家好")

    #: 装死者（person.ghost）：陈默每 40 天才冒一次泡。
    silence_base = BASE_MS + 20 * DAY_MS
    for i in range(4):
        c.say(silence_base + i * 40 * DAY_MS, members[15], "路过")

    #: 冷落者（rel.cold）：发言 >= 100 条、但从不被回复也不被 @。
    #: 必须和上面的单箭头受体、装死者都是**不同的人**（孤舟），否则两段互相打架。
    cold_person = members[18]
    cold_base = BASE_MS + 30 * DAY_MS
    for i in range(110):
        c.say(
            cold_base + i * 3 * HOUR_MS + 5 * 60_000,
            cold_person,
            "第 %d 条自言自语，没人理我" % (i + 1),
        )

    #: 机器人（cross.botHuman）：模板句占他自己发言的一半以上。
    bot = members[16]
    for i in range(12):
        c.say(BASE_MS + (i + 1) * 12 * DAY_MS + 8 * HOUR_MS, bot, BOT_LINES[i % len(BOT_LINES)])

    #: 独占表情包（pack.solo）：几张只有一个人用过的贴纸。
    for i in range(6):
        c.say(
            base + (172 + i) * DAY_MS + 20 * HOUR_MS,
            members[i % 3],
            "",
            [_image("solo%d" % i + "x" * 27, 60_000 + i, "solo%d.gif" % i, "sticker")],
        )

    #: 拼词建议（word.pairs）：要过三道闸门才有候选 ——
    #:   ① freq >= min_freq=20：同一对词得相邻出现 20 次以上；
    #:   ② PMI >= 3.0：这一对得比偶然更紧；
    #:   ③ 左右熵都 >= 0.8：**前后接的词得够杂**。
    #: 第 ③ 条最容易踩空 —— 把固定句式抄三十遍，左右邻居永远是同一个词，
    #: 熵恒为 0，score 上不去。所以每句都用「核心短语固定、前后缀轮换」的写法：
    #: 核心「下周读这本」前后各挂一个从池子里轮着取的词，邻居自然就散了。
    #: 前缀的**末 token** 必须两两不同，否则左邻接熵会被重复项拉低。
    pair_prefix = [
        "我想", "要不", "建议", "那就", "咱们", "觉得",
        "干脆", "还是", "不如", "或许", "最好", "准备",
    ]
    pair_suffix = ["吧", "呢", "啊", "好了", "行不行", "怎么样", "成吗", "可以吗"]
    #: 120 句：12 个前缀各 10 次、8 个后缀轮转 —— 两侧邻居都够散，熵能顶到 3.0；
    #: 次数过 min_freq=20 且 score 过 score_cutoff=4.5（两者都验算过）。
    for i in range(120):
        lead = pair_prefix[i % len(pair_prefix)]
        tail = pair_suffix[(i * 3) % len(pair_suffix)]
        sentence = lead + PAIR_CORE + tail
        c.say(base + 30 * DAY_MS + i * 90_000, members[i % 5], sentence)

    #: 情绪倾向（topic.sentiment）：正负词各造一批，按月分布。
    for i in range(30):
        c.say(base + (i * 5 % 150) * DAY_MS + 20 * HOUR_MS, members[i % 6], "今天心情很开心，真好")
        c.say(base + (i * 5 % 150) * DAY_MS + 20 * HOUR_MS + 60_000, members[(i + 1) % 6], "有点累，压力好大")

    #: 回复时延（msg.latency）：被回复者每人都要攒够 sample_min 条回复样本。
    #: 做法是轮流让人「发一句 → 另一个人引用回复」，间隔各不相同。
    latency_base = base + 60 * DAY_MS
    for i in range(120):
        asker = members[i % 12]
        answer = members[(i + 3) % 12]
        ts = latency_base + i * 7 * 60_000
        prompt = c.say(ts, asker, "第 %d 个问题：这段怎么理解" % (i + 1))
        c.say(
            ts + (20 + i % 15) * 60_000,
            answer,
            "我觉得是这样",
            [_reply(prompt, asker["uin"], asker["name"], "第 %d 个问题" % (i + 1))],
        )

    # ---- 让每个成员都够 sample_min：补一批零散的日常消息
    #: sample_min = max(5, 人均条数 × 0.10)。3000 多条 17 人时约 20 条，补到 40 条稳一点。
    filler_base = base + 178 * DAY_MS
    #: 只喂「正常成员」（前 16 位）。机器人、空气人、冷落者要维持各自的极端形态，
    #: 掺进 filler 就把 person.air / rel.cold 的条件破坏了。
    for round_index in range(40):
        for seat, who in enumerate(members[:16]):
            c.say(
                filler_base + round_index * 20 * 60_000 + seat * 20_000,
                who,
                LINES[(round_index + seat) % len(LINES)],
            )

    return c.rows


# ---------------------------------------------------------------- 落盘

def write_corpus(path: Path, messages: List[Dict[str, Any]]) -> None:
    payload = {
        "metadata": {
            "name": "QQChatExporter",
            "version": "0.1.0",
            "exportedAt": "2026-10-28T00:00:00Z",
            "note": "合成语料，由 templates/_toolkit/dataset/make_corpus.py 生成，不含任何真实群聊数据",
        },
        "chatInfo": {"name": GROUP_NAME, "peerUid": PEER_UID, "type": "group"},
        "statistics": {"senders": [], "messageCount": len(messages)},
        "messages": messages,
        "exportOptions": {"version": "6", "preferGroupMemberName": True},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build_report(corpus_path: Path, out_path: Path, privacy: str = "private") -> Dict[str, Any]:
    """跑真实流水线。这里**不复制任何逻辑** —— 报告长什么样由产品代码说了算。

    `privacy` 决定这份数据包走哪一档裁剪。**默认 private（原样）**，因为主题作者
    要在数据包上看到**所有**分支：`share` / `public` 档会把文件名抹成空串、把群名
    换成空值，作者照着这种数据写完主题，一上真实报告就发现「文件名那一行根本不显示」。
    想验脱敏后的样子，显式传 `--privacy share` / `--privacy public` 另存一份。
    """

    from app.pipeline import AnalyzeOptions, run_analysis

    options = AnalyzeOptions(
        #: 不联网：头像一律不取。主题画头像靠 QQ_STAGE.avatarUrl，没有就画首字，
        #: 开发主题时这正好能看出「没头像」这条分支对不对。
        with_avatars=False,
        avatar_source="none",
        #: 候选包是给「取舍页」用的，主题开发用不上，白造一份还占体积。
        with_candidates=False,
        with_wordpairs=True,
        with_memes=True,
        with_chains=True,
        with_short_memes=True,
        with_numeric=True,
        with_repeats=True,
        with_emoji=True,
        #: bot 识别开着但**不剔除**：cross.botHuman 要看到机器人才有数。
        drop_bots=False,
        privacy_mode=privacy,
        title=GROUP_NAME + " · 年度报告",
    )
    run_analysis(str(corpus_path), options=options, report_id="dataset01", output_path=str(out_path))
    report = json.loads(out_path.read_text(encoding="utf-8"))

    # ---- 去敏收尾：把可能带上「造这份数据那台机器」的字段抹掉。
    #: source_file 记的是语料文件的绝对路径，会漏出开发机的目录结构。
    meta = report.get("meta")
    if isinstance(meta, dict):
        meta["source_file"] = "corpus.json（合成语料）"
        meta["group_avatar"] = ""
        meta["group_id"] = GROUP_ID
        meta["group_name"] = GROUP_NAME
        meta["title"] = GROUP_NAME + " · 年度报告"
        #: timings 是真实耗时，每次跑都不一样；留着会让这份数据包逐字节不可复现，
        #: 也没人靠它读主题。清成空字典，一眼看出「这不是某次运行的成绩单」。
        meta["timings"] = {}
    out_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="生成主题开发用的合成语料与报告")
    parser.add_argument("--report", action="store_true", help="顺带跑一遍流水线生成 report.json")
    parser.add_argument("--out", default=str(HERE), help="产物目录，默认是本文件所在目录")
    parser.add_argument("--seed", type=int, default=SEED, help="随机种子，默认 %d" % SEED)
    parser.add_argument(
        "--privacy",
        default="private",
        choices=("private", "share", "public"),
        help="生成报告时按哪一档裁剪；默认 private（原样），"
        "想验脱敏后的样子显式传 share / public",
    )
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    messages = build(args.seed)
    corpus_path = out / "corpus.json"
    write_corpus(corpus_path, messages)
    print("语料 %d 条 -> %s（%d 字节）" % (len(messages), corpus_path.name, corpus_path.stat().st_size))

    if args.report:
        report_path = out / "report.json"
        report = build_report(corpus_path, report_path, args.privacy)
        items = report.get("blocks", {}).get("items", {})
        have = sum(1 for row in items.values() if isinstance(row.get("payload"), dict))
        print("报告 %d 字节，分析项有数据 %d / %d" % (report_path.stat().st_size, have, len(items)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())