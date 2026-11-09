# -*- coding: utf-8 -*-
"""资源总账：图片 / 视频 / 文件 / 语音各占多少体积。

**旧版这里还有一组「元数据榜」**（撤回次数、按文件体积、按图片张数、
单文件最大、互动两榜、复读两榜），已随 PLAN-207 整体删除。同一批口径现在
由分析项直接产出，而且更准：

* `msg.recall` —— 撤回次数（直接读 `ctx.scoped`，自己处理时间窗与剔除名单）；
* `social.interactSent` / `social.interactRecv` / `social.interactVerbs` ——
  互动动作（直接读 `msg.interact`）；
* `media.fileSize` / `media.biggest` / `media.fileTypes` —— 文件体积与最大文件；
* `meme.repeatFollowers` / `meme.repeatInitiators` —— 复读者 / 首发者。

所以这个模块现在只剩一件事：把 `content.resources` 里的体积元数据汇总成
一张 `{kind: {label, count, mb}}` 的总账，交给 `group.resources` 分析项排版。
它统计的是**过滤后**的消息（`kept`）：机器人的大文件不该算进群资产。

单位统一用 MB（1 MB = 1048576 B），显示保留一位小数 —— 群聊文件从几十 KB
到 1.5 GB 都有，用 KB 会出现六位数，用 GB 又全是 0.0x。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Sequence

from app.ingest.models import NormalizedMessage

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
    """资源总账。字段名保留 `resource_stats`，因为分析项按这个名字读。"""

    resource_stats: Dict[str, Dict[str, object]] = field(default_factory=dict)


def _mb(size: int) -> float:
    return round(size / MB, 1)


def compute_resource_stats(
    messages: Sequence[NormalizedMessage],
) -> Dict[str, Dict[str, object]]:
    """按资源类型汇总数量与体积。

    messages 传**过滤后**的消息（`kept`）：机器人的大文件不该进群资产，
    系统消息也没有资源。调用方不用再传排除名单 —— 被剔除的人本就不在 kept 里。
    """

    stats: Dict[str, Dict[str, object]] = {}
    for msg in messages:
        if not msg.resources:
            continue
        for res in msg.resources:
            kind = res.kind or "file"
            bucket = stats.setdefault(kind, {"count": 0, "bytes": 0})
            bucket["count"] = int(bucket["count"]) + 1
            bucket["bytes"] = int(bucket["bytes"]) + int(res.size or 0)

    summary: Dict[str, Dict[str, object]] = {}
    for kind, bucket in stats.items():
        summary[kind] = {
            "label": RESOURCE_LABELS.get(kind, kind),
            "count": int(bucket["count"]),
            "mb": _mb(int(bucket["bytes"])),
        }
    return summary
