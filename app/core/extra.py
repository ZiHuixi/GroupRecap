# -*- coding: utf-8 -*-
"""元数据榜：手滑榜（撤回）、文件大户、图片最多、单文件最大。

这 4 个榜和 14 个常规榜的区别是**数据来源不同**，所以单独放一个模块：

* 手滑榜统计的是**被过滤掉的系统消息**（撤回提示全是 system，条数 586）；
* 文件三榜统计的是 `content.resources` 里的**体积元数据**，与正文无关；
* 所以它们都不能只吃「过滤后的消息列表」：手滑榜要全量，文件榜要 kept。

单位统一用 MB（1 MB = 1048576 B），显示保留一位小数 —— 群聊文件从几十 KB
到 1.5 GB 都有，用 KB 会出现六位数，用 GB 又全是 0.0x。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Sequence, Tuple

from ..ingest.identity import IdentityIndex
from ..ingest.models import NormalizedMessage
from .stats import Leaderboard, LeaderboardEntry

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
            display = "%.1f MB" % value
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

    storage_board = Leaderboard(
        key="storage",
        title="文件大户",
        unit="MB",
        entries=_entries(
            [(value, key) for key, value in total_bytes.items()], identity, "MB", top_n=top_n
        ),
    )

    def _image_display(value: float, key: str) -> str:
        count = image_count.get(key, 0)
        return "%d 张 · %.1f MB" % (count, value)

    image_board = Leaderboard(
        key="image_count",
        title="图片最多",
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
    """手滑榜：谁撤回得最多。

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
        title="手滑榜",
        unit="次",
        entries=_entries(
            [(float(n), key) for key, n in counts.items()], identity, "次", top_n=top_n
        ),
    )
