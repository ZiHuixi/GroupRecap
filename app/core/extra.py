# -*- coding: utf-8 -*-
"""元数据榜：撤回次数、按文件体积、按图片张数、单文件最大。

这一组榜和 `stats.py` 的 13 个常规榜的区别是**数据来源不同**，所以单独放一个模块：

* 撤回榜与互动榜统计的是**被过滤掉的系统消息**（撤回提示全是 system；
  互动动作是 subType=17 的 system 消息）；
* 文件三榜统计的是 `content.resources` 里的**体积元数据**，与正文无关；
* 所以它们都不能只吃「过滤后的消息列表」：撤回榜与互动榜要全量，文件榜要 kept。

复读两个个人榜（复读者 / 首发者）也在这里，因为它们同样是「复用别处算好的
聚合结果，只负责转成榜单行」——原料来自 `app/core/repeat.py`。

所有 title 都是**中性 label**（「按撤回次数」而不是「手滑榜」）：趣味名是
模板层的事，存在前端 `web/src/store.ts` 的 `BOARD_ORDER` 里。

单位统一用 MB（1 MB = 1048576 B），显示保留一位小数 —— 群聊文件从几十 KB
到 1.5 GB 都有，用 KB 会出现六位数，用 GB 又全是 0.0x。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Dict, FrozenSet, List, Sequence, Tuple

from ..ingest.identity import IdentityIndex
from ..ingest.models import NormalizedMessage
from .stats import Leaderboard, LeaderboardEntry

if TYPE_CHECKING:  # pragma: no cover - 只为类型检查，运行期不导入
    from .repeat import RepeatResult

#: 1 MB 按 1024*1024 算（与资源管理器一致，不跟硬盘厂商的 1000 走）
MB = 1024.0 * 1024.0

#: 资源类型的中文名（报告里直接展示）
RESOURCE_LABELS: Dict[str, str] = {
    "image": "图片",
    "video": "视频",
    "file": "文件",
    "audio": "语音",
}


@dataclass(slots=True)
class ExtraBoards:
    """三个「entries 型」榜 + 一个「items 型」榜 + 一份资源总账。"""

    leaderboards: Dict[str, Leaderboard] = field(default_factory=dict)
    biggest_file: List[Dict[str, object]] = field(default_factory=list)
    resource_stats: Dict[str, Dict[str, object]] = field(default_factory=dict)


def _mb(size: int) -> float:
    return round(size / MB, 1)


def _size_text(size: float) -> str:
    """字节 → 人读的大小，单位自适应。

    小于 1 MB 一律走 KB，小于 1 KB 走 B。
    """

    if size >= MB:
        return "%.1f MB" % (size / MB)
    if size >= 1024.0:
        # 保留一位小数：取整会让 1,048,575 字节显示成「1024 KB」，
        # 看着像已经进了 MB 档。
        return "%.1f KB" % (size / 1024.0)
    return "%d B" % int(size)


def _entries(
    scored: Sequence[Tuple[float, str]],
    identity: IdentityIndex,
    unit: str,
    *,
    display_of=None,
    top_n: int = 10,
) -> Tuple[LeaderboardEntry, ...]:
    """把 (值, key) 排好序转成榜单行。

    排序规则与 stats._build_entries 保持一致：值降序，同值按 uin 升序，
    这样同一个群跑两次结果完全一样。
    """

    ordered = sorted(scored, key=lambda item: (-item[0], identity.sort_key(item[1])))
    rows: List[LeaderboardEntry] = []
    for rank, (value, key) in enumerate(ordered[:top_n], start=1):
        sender = identity.senders.get(key)
        name = sender.display_name if sender else key
        uin = sender.uin if sender else None
        if display_of is not None:
            display = display_of(value, key)
        elif unit == "MB":
            # unit="MB" 的榜传进来的 value 一律是**字节**（排序用原值，
            # 保证 1,048,575 与 1,048,576 字节不会因为四舍五入并列），
            # 只在这里换算成人读的大小。
            display = _size_text(value)
        else:
            display = "%d %s" % (int(value), unit)
        rows.append(
            LeaderboardEntry(
                rank=rank,
                sender_key=key,
                uin=uin,
                name=name,
                value=value,
                display=display,
                message_count=sender.message_count if sender else 0,
            )
        )
    return tuple(rows)


def compute_resource_boards(
    messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
    *,
    top_n: int = 10,
    exclude_keys: FrozenSet[str] = frozenset(),
) -> Tuple[Leaderboard, Leaderboard, List[Dict[str, object]], Dict[str, Dict[str, object]]]:
    """文件大户 / 图片最多 / 单文件最大 + 资源总账。

    messages 传**过滤后**的消息：机器人的大文件不该上榜，系统消息也没有资源。
    """

    total_bytes: Dict[str, float] = {}
    image_bytes: Dict[str, float] = {}
    image_count: Dict[str, int] = {}
    biggest: List[Tuple[int, int, str, str, str]] = []
    stats: Dict[str, Dict[str, object]] = {}

    for msg in messages:
        if not msg.resources:
            continue
        key = identity.key_of(msg.sender)
        if not key or key in exclude_keys:
            continue
        for res in msg.resources:
            size = int(res.size or 0)
            kind = res.kind or "file"
            bucket = stats.setdefault(kind, {"count": 0, "bytes": 0})
            bucket["count"] = int(bucket["count"]) + 1
            bucket["bytes"] = int(bucket["bytes"]) + size
            if size > 0:
                total_bytes[key] = total_bytes.get(key, 0.0) + size
            if kind == "image":
                image_count[key] = image_count.get(key, 0) + 1
                image_bytes[key] = image_bytes.get(key, 0.0) + size
            if size > 0 and res.filename:
                sender = identity.senders.get(key)
                name = sender.display_name if sender else key
                uin = sender.uin if sender and sender.uin else ""
                biggest.append((size, msg.timestamp_ms, name, res.filename, uin))

    # total_bytes 里累计的是**字节**，直接交给 _entries：unit="MB" 的格式化
    # 分支会自己换算。早先这里把字节原样传进去、分支又不换算，真实数据里
    # 2,356,911,371 字节被印成「2356911371.0 MB」（正确值 2247.7 MB）。
    storage_board = Leaderboard(
        key="storage",
        title="按文件体积",
        unit="MB",
        entries=_entries(
            [(value, key) for key, value in total_bytes.items()], identity, "MB", top_n=top_n
        ),
    )

    def _image_display(value: float, key: str) -> str:
        # value 是**张数**（这个榜按张数排序），体积要另取 image_bytes。
        # 早先写成 "%.1f MB" % value 会把张数当体积，输出「2527 张 · 2527.0 MB」。
        count = int(image_count.get(key, 0))
        total = image_bytes.get(key, 0.0)
        if total <= 0:            # 上游没给 size 的图，宁可不写体积
            return "%d 张" % count
        return "%d 张 · %s" % (count, _size_text(total))

    image_board = Leaderboard(
        key="image_count",
        title="按图片张数",
        unit="张",
        entries=_entries(
            [(float(count), key) for key, count in image_count.items()],
            identity,
            "张",
            display_of=_image_display,
            top_n=top_n,
        ),
    )

    biggest.sort(key=lambda row: (-row[0], row[1]))
    biggest_rows: List[Dict[str, object]] = []
    for size, ts, name, filename, uin in biggest[:top_n]:
        biggest_rows.append(
            {"name": name, "uin": uin, "filename": filename, "mb": _mb(size), "ts": ts}
        )

    summary: Dict[str, Dict[str, object]] = {}
    for kind, bucket in stats.items():
        summary[kind] = {
            "label": RESOURCE_LABELS.get(kind, kind),
            "count": int(bucket["count"]),
            "mb": _mb(int(bucket["bytes"])),
        }
    return storage_board, image_board, biggest_rows, summary


def compute_recall_board(
    all_messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
    *,
    top_n: int = 10,
    exclude_keys: FrozenSet[str] = frozenset(),
) -> Leaderboard:
    """撤回次数：谁撤回得最多。

    all_messages 必须是**全量**消息 —— 撤回提示在 QCE 里是 system 消息，
    默认过滤规则会把它们丢掉，所以这个榜不能吃 kept 列表。

    「撤回了什么」QCE 导出里确实没有（content 已被替换成系统文案），
    所以文案上不要暗示能看到原文。
    """

    counts: Dict[str, int] = {}
    for msg in all_messages:
        if not msg.is_recalled:
            continue
        key = identity.key_of(msg.sender)
        if not key or key in exclude_keys:
            continue
        counts[key] = counts.get(key, 0) + 1
    return Leaderboard(
        key="recall",
        title="按撤回次数",
        unit="次",
        entries=_entries(
            [(float(n), key) for key, n in counts.items()], identity, "次", top_n=top_n
        ),
    )


# ------------------------------------------------------------------ 互动动作


@dataclass(slots=True)
class InteractBoards:
    """互动动作（拍一拍 / 踢了踢 / 戳了戳 …）的两张榜 + 动词分布。"""

    sent: Leaderboard
    received: Leaderboard
    #: 动词 -> 次数。「名字用最多的那个」由前端按这个分布拼榜名
    verbs: Dict[str, int] = field(default_factory=dict)
    total: int = 0
    #: uid 在身份表里查不到的对数
    unmapped: int = 0


def compute_interact_boards(
    all_messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
    *,
    top_n: int = 10,
    exclude_keys: FrozenSet[str] = frozenset(),
) -> InteractBoards:
    """互动动作两榜：谁最爱动手 / 谁最常被动手。

    和撤回榜一样必须吃**全量**消息：互动动作在 QCE 里是 subType=17 的
    system 消息，默认过滤规则会把它们整条丢掉，kept 列表里一条都没有。

    数据来自 ingest 层的 `NormalizedMessage.interact`：动词、发起者 uid、
    受者 uid 都从 `content.elements.items` 里按类型定位，不按下标 ——
    真实导出里 items 有 3 项 / 4 项 / 5 项 / 7 项四种长度，按下标必然错位。
    """

    sent: Dict[str, int] = {}
    received: Dict[str, int] = {}
    verbs: Dict[str, int] = {}
    total = 0
    unmapped = 0

    for msg in all_messages:
        act = getattr(msg, "interact", None)
        if act is None:
            continue
        total += 1
        if act.verb:
            verbs[act.verb] = verbs.get(act.verb, 0) + 1
        from_key = identity.uid_to_key.get(act.from_uid) if act.from_uid else None
        to_key = identity.uid_to_key.get(act.to_uid) if act.to_uid else None
        if from_key is None or to_key is None:
            unmapped += 1
            continue
        if from_key not in exclude_keys:
            sent[from_key] = sent.get(from_key, 0) + 1
        if to_key not in exclude_keys:
            received[to_key] = received.get(to_key, 0) + 1

    return InteractBoards(
        sent=Leaderboard(
            key="interact_sent",
            title="按发出互动次数",
            unit="次",
            entries=_entries(
                [(float(n), key) for key, n in sent.items()], identity, "次", top_n=top_n
            ),
        ),
        received=Leaderboard(
            key="interact_recv",
            title="按被互动次数",
            unit="次",
            entries=_entries(
                [(float(n), key) for key, n in received.items()], identity, "次", top_n=top_n
            ),
        ),
        verbs=verbs,
        total=total,
        unmapped=unmapped,
    )


# ------------------------------------------------------------------ 复读


def build_repeat_boards(
    result: "RepeatResult",
    identity: IdentityIndex,
    *,
    top_n: int = 10,
    exclude_keys: FrozenSet[str] = frozenset(),
) -> Dict[str, Leaderboard]:
    """复读三榜里的两个「entries 型」：复读者 / 首发者。

    第三个（复读事件）是 items 型，在 `render/report.py` 里组装。

    复读者统计的是**每被跟一次记 1**，包含只有两个人那种 —— 这正是用户
    要的「一个人重复另一个人说的话，构不成事件但也该算进个人次数」。
    """

    def _board(key: str, title: str, counts: Dict[str, int]) -> Leaderboard:
        return Leaderboard(
            key=key,
            title=title,
            unit="次",
            entries=_entries(
                [(float(n), who) for who, n in counts.items() if who not in exclude_keys],
                identity,
                "次",
                top_n=top_n,
            ),
        )

    return {
        "repeat_followers": _board("repeat_followers", "按被复读次数", result.followers),
        "repeat_initiators": _board("repeat_initiators", "按首发次数", result.initiators),
    }

