# -*- coding: utf-8 -*-
"""AI 文案：拿用户自己填的 key 生成一小段人话。

三条边界，必须守住：

1. **只写文案，不做计算**。榜单数字、排名、词频全部来自本地算法，
   模型只负责「把这份结果写成一段有趣的话」。这样模型胡说也不会让报告数据错。
2. **没有 key 就优雅降级**，不报错、不弹窗，前端那段位置直接不显示。
3. **不内置 key、不偷偷上传**。请求只发往用户填的 base_url。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

#: 默认走 OpenAI 兼容接口；用户可以在设置里改成任意兼容网关
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"

#: 送给模型的上下文只包含这些字段：够写文案，又不至于把整份名单发出去
_SCOPE_PROMPT = {
    "overview": (
        "你是一个擅长写群聊年度报告文案的编辑。根据下面的数据，写一段 120 字以内的"
        "总览，语气轻松、有梗但不刻薄，不要编造数据里没有的数字。直接输出正文，不要标题。"
    ),
    "boards": (
        "你是一个擅长写群聊年度报告文案的编辑。根据下面的榜单数据，给每个榜写一句"
        "15 字以内的点评，格式为「榜单名：点评」，一行一个，不要编造数字。"
    ),
}


def _summarize(report: Dict[str, Any], scope: str) -> str:
    """把 report 压成一段给模型看的摘要。"""

    meta = report.get("meta") or {}
    lines = [
        "群名: %s" % (meta.get("group_name") or "（未命名）"),
        "消息总数: %s" % meta.get("total_messages", 0),
        "参与分析: %s" % meta.get("analyzed_messages", 0),
        "时间跨度: %s 天" % (meta.get("days") or 0),
    ]
    boards = report.get("leaderboards") or {}
    if scope == "boards":
        for key, board in boards.items():
            entries = board.get("entries") or []
            if not entries:
                continue
            top = entries[0]
            lines.append(
                "榜单 %s: 第一名 %s（%s）"
                % (board.get("title") or key, top.get("name") or "?", top.get("display") or top.get("value"))
            )
    else:
        words = report.get("topWords") or []
        if words:
            lines.append("高频词: %s" % "、".join(str(w.get("word")) for w in words[:12]))
    return "\n".join(lines)


def compose_copy(
    report: Dict[str, Any],
    *,
    scope: str = "overview",
    prompt: str = "",
    api_key: str = "",
    base_url: str = "",
    model: str = "",
    timeout: float = 30.0,
) -> str:
    """调一次模型拿文案。任何失败都抛 ValueError，由接口层转成 400/502。"""

    if not api_key:
        raise ValueError("没有 API Key")
    instruction = _SCOPE_PROMPT.get(scope) or _SCOPE_PROMPT["overview"]
    if prompt.strip():
        instruction += "\n额外要求：" + prompt.strip()
    payload = _summarize(report, scope)

    try:
        from openai import OpenAI
    except ImportError as exc:  # pragma: no cover - 只有精简安装才会遇到
        raise ValueError("没有安装 openai 包，无法使用 AI 文案") from exc

    client = OpenAI(api_key=api_key, base_url=base_url or DEFAULT_BASE_URL, timeout=timeout)
    try:
        resp = client.chat.completions.create(
            model=model or DEFAULT_MODEL,
            messages=[
                {"role": "system", "content": instruction},
                {"role": "user", "content": payload},
            ],
            temperature=0.8,
        )
    except Exception as exc:  # noqa: BLE001 - 网关错误五花八门，统一转成人话
        raise ValueError("调用模型失败: %s" % exc) from exc
    choice: Optional[Any] = (resp.choices or [None])[0]
    text = getattr(getattr(choice, "message", None), "content", "") or ""
    return text.strip()
