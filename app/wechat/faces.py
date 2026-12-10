"""Standard WeChat built-in face (小黄脸) catalog and fast text extractor.

WeChat encodes its built-in expressions inline in message text as `[微笑]`, `[捂脸]`, etc.
Labels and IDs align directly with `templates/_shared/assets/wechat-faces/index.json`
(matching the same shared-asset contract QQ uses for `qq-faces`), while falling back to the
bundled label table if asset files are absent.
"""
from __future__ import annotations

from functools import lru_cache
import re

from ..ingest.models import Face

COLLECTION = "wechat-faces"

#: Fallback canonical WeChat built-in face labels when the shared asset index is unavailable.
_FALLBACK_FACES: tuple[str, ...] = (
    "微笑", "撇嘴", "色", "发呆", "得意", "流泪", "害羞", "闭嘴", "睡", "大哭",
    "尴尬", "发怒", "调皮", "呲牙", "惊讶", "难过", "囧", "抓狂", "吐", "偷笑",
    "愉快", "白眼", "傲慢", "困", "惊恐", "憨笑", "悠闲", "咒骂", "疑问", "嘘",
    "晕", "衰", "骷髅", "敲打", "再见", "擦汗", "抠鼻", "鼓掌", "坏笑", "右哼哼",
    "鄙视", "委屈", "快哭了", "阴险", "亲亲", "可怜", "笑脸", "生病", "脸红", "破涕为笑",
    "恐惧", "失望", "无语", "嘿哈", "捂脸", "奸笑", "机智", "皱眉", "耶", "吃瓜",
    "加油", "汗", "天啊", "emm", "社会社会", "旺柴", "好的", "打脸", "哇", "翻白眼",
    "666", "让我看看", "叹气", "苦涩", "裂开", "嘴唇", "爱心", "心碎", "拥抱", "强",
    "弱", "握手", "胜利", "抱拳", "勾引", "拳头", "OK", "合十", "啤酒", "咖啡",
    "蛋糕", "玫瑰", "凋谢", "菜刀", "炸弹", "便便", "月亮", "太阳", "庆祝", "礼物",
    "红包", "發", "福", "烟花", "爆竹", "猪头", "跳跳", "发抖", "转圈", "吐舌",
    "加油加油",
)

_TOKEN_RE = re.compile(r"\[([^\[\]\r\n]{1,12})\]")


@lru_cache(maxsize=1)
def _face_lookup() -> dict[str, tuple[str, str]]:
    """Map lowercased label -> (canonical_label, face_id) from wechat-faces/index.json."""
    mapping: dict[str, tuple[str, str]] = {}
    try:
        from ..deliver.html import template_root
        from ..deliver.shared_assets import catalog

        rows = catalog(template_root(), COLLECTION)
    except Exception:
        rows = {}
    if rows:
        for face_id, row in rows.items():
            label = str(row.get("label") or "").strip()
            if label:
                mapping[label.lower()] = (label, str(face_id))
    else:
        for index, label in enumerate(_FALLBACK_FACES, 1):
            mapping[label.lower()] = (label, str(index))
    return mapping


def extract_faces(text: str) -> tuple[Face, ...]:
    """Return every standard WeChat built-in face occurring in `text`, in order."""
    if not text or "[" not in text:
        return ()
    lookup = _face_lookup()
    found = []
    for match in _TOKEN_RE.finditer(text):
        entry = lookup.get(match.group(1).lower())
        if entry:
            canonical, face_id = entry
            found.append(Face(name=canonical, face_id=face_id, collection=COLLECTION))
    return tuple(found)
