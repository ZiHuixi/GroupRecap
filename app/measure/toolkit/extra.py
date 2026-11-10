# -*- coding: utf-8 -*-
"""资源总账：图片 / 视频 / 文件 / 语音各占多少体积。

汇总过滤后的消息中 content.resources 的体积元数据，
生成 {kind: {label, count, mb}}，供 group.resources 分析项使用。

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
