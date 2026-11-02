# -*- coding: utf-8 -*-
"""按模板的 imagePlan 出 PNG 图片。

设计约束（docs/UX-UPGRADE-PLAN.md §1.11 与 §1.15.2 第 5 条）：

* 图片由**模板**定义，不是浏览器截图 —— 所以这里不启 Chromium、不做 DOM 度量，
  版式与取素材全部来自 manifest 的 imagePlan。
* 出几张图、每张什么版式、从哪些块取素材，全写在 manifest 里；这里再校验一遍。
* 数据一律取**取舍之后**的 report —— 调用方传进来之前已经过 apply_plan，所以这里
  不重新套 plan，只按「有没有数据」决定画不画。

三层：

    normalize_plan()   校验并归一 manifest 的 imagePlan（坏声明给能照做的报错）
    render_images()    逐张画，返回 [(文件名, PNG 字节)]
    PANEL_PAINTERS     面板注册表：一个块 id 对应一个画法
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from . import canvas as cv
from .canvas import Canvas, ImageError

#: 画布比例白名单（宽:高）。模板只能从这里面选，避免出现没人验证过的怪异尺寸。
RATIOS: Dict[str, Tuple[int, int]] = {
    "1:1": (1, 1),
    "4:5": (4, 5),
    "3:4": (3, 4),
    "2:3": (2, 3),
    "9:16": (9, 16),
    "16:9": (16, 9),
}

#: 默认画布宽（1080 是竖版长图的常见宽度，够清楚又不至于太大）。
DEFAULT_WIDTH = 1080
#: 一个模板最多出几张图。再多用户不会看，而且每张都是一次完整排版。
MAX_CARDS = 12
#: 一张图最多几个面板。超过就不是「一张卡片」而是一份小报告了。
MAX_BLOCKS_PER_CARD = 4

#: 版式白名单。cover / ending 自己排，其余都是「页眉 + 面板竖排」。
CARD_KINDS = (
    "cover", "feature", "boards", "stats", "bars", "heat",
    "chips", "people", "emoji", "ending",
)

#: 页边距（相对 1080 宽）：手机竖图留白太小会挤，太大又浪费版面。
MARGIN = 64.0
#: 面板之间的竖直间隙
GAP = 26.0
#: 页脚高度
FOOTER = 52.0

#: 星期名。**下标 0 = 周一**，与 app/core/stats.py:170 的 `weekdays[(day + 3) % 7]` 和
#: app/core/emoji.py:375 的 `weekday = (day + 3) % 7` 一致 —— 写成「周日」打头会让
#: 热力图与星期分布整体错一格。
_WEEKDAY_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _bad(message: str) -> ImageError:
    """统一的出图错误：文案要能直接给用户看。"""

    return ImageError(message)


# ------------------------------------------------------------------ 声明校验


def _as_int(value: Any, fallback: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _as_float(value: Any, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _clean_text(value: Any, limit: int = 60) -> str:
    """模板里的文案：去控制字符、压空白、截断。模板是人写的，但不能让坏文案毁掉一张图。"""

    text = str(value or "")
    text = "".join(ch for ch in text if ch >= " " or ch in (chr(9),))
    text = " ".join(text.split())
    return text[:limit]


def normalize_plan(manifest: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """把 manifest 的 imagePlan 校验并归一。没声明返回 None（这个模板不出图）。

    坏声明一律抛 ImageError 并说清改哪一处 —— 模板是给用户自己写的，报错必须
    能照着改。"""

    raw = (manifest or {}).get("imagePlan")
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise _bad("模板的 imagePlan 必须是一个对象（含 cards 数组）")
    cards_raw = raw.get("cards")
    if not isinstance(cards_raw, list) or not cards_raw:
        raise _bad("模板的 imagePlan.cards 必须是非空数组：每张图一条")
    if len(cards_raw) > MAX_CARDS:
        raise _bad("imagePlan.cards 最多 %d 张，模板声明了 %d 张" % (MAX_CARDS, len(cards_raw)))
    ratio = _clean_text(raw.get("ratio") or "3:4", 8)
    if ratio not in RATIOS:
        raise _bad("imagePlan.ratio 只能是 %s 之一，收到 %s" % (" / ".join(RATIOS), ratio))
    width = _as_int(raw.get("width"), DEFAULT_WIDTH)
    if width < 640 or width > 2160:
        raise _bad("imagePlan.width 要在 640-2160 之间，收到 %d" % width)
    supports = set(manifest.get("supports") or [])
    cards: List[Dict[str, Any]] = []
    seen: List[str] = []
    for index, item in enumerate(cards_raw, start=1):
        if not isinstance(item, dict):
            raise _bad("imagePlan.cards 第 %d 张必须是对象" % index)
        card_id = _clean_text(item.get("id"), 32)
        if not card_id:
            raise _bad("imagePlan.cards 第 %d 张缺 id" % index)
        if card_id in seen:
            raise _bad("imagePlan.cards 里 id 重复：%s" % card_id)
        seen.append(card_id)
        kind = _clean_text(item.get("kind") or "feature", 16)
        if kind not in CARD_KINDS:
            raise _bad("第 %d 张（%s）的 kind 只能是 %s 之一，收到 %s"
                       % (index, card_id, " / ".join(CARD_KINDS), kind))
        blocks = item.get("blocks")
        if not isinstance(blocks, list) or not blocks:
            raise _bad("第 %d 张（%s）的 blocks 必须是非空数组" % (index, card_id))
        if len(blocks) > MAX_BLOCKS_PER_CARD:
            raise _bad("第 %d 张（%s）最多 %d 个块，声明了 %d 个"
                       % (index, card_id, MAX_BLOCKS_PER_CARD, len(blocks)))
        clean_blocks: List[str] = []
        for block in blocks:
            block_id = _clean_text(block, 40)
            if not block_id:
                raise _bad("第 %d 张（%s）的 blocks 里有空项" % (index, card_id))
            if block_id not in supports:
                raise _bad("第 %d 张（%s）用了 %s，但模板的 supports 里没有它"
                           % (index, card_id, block_id))
            if block_id in clean_blocks:
                raise _bad("第 %d 张（%s）重复用了 %s" % (index, card_id, block_id))
            clean_blocks.append(block_id)
        cards.append(
            {
                "id": card_id,
                "kind": kind,
                "blocks": clean_blocks,
                "title": _clean_text(item.get("title"), 40),
                "label": _clean_text(item.get("label"), 20),
                "lede": _clean_text(item.get("lede"), 80),
                "glyph": _clean_text(item.get("glyph"), 8),
                "limit": max(0, _as_int(item.get("limit"), 0)),
            }
        )
    count = _as_int(raw.get("count"), len(cards))
    if count != len(cards):
        raise _bad("imagePlan.count 是 %d，但 cards 有 %d 张 —— 两者必须一致"
                   % (count, len(cards)))
    return {
        "count": count,
        "ratio": ratio,
        "width": width,
        "height": int(round(width * RATIOS[ratio][1] / RATIOS[ratio][0])),
        "cards": cards,
    }


def plan_for_api(manifest: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """给 GET /api/templates 用：只暴露「几张图、什么版式」，不带整份 manifest。"""

    try:
        plan = normalize_plan(manifest)
    except ImageError:
        return None
    if plan is None:
        return None
    return {
        "count": plan["count"],
        "ratio": plan["ratio"],
        "width": plan["width"],
        "height": plan["height"],
        "cards": [{"id": c["id"], "kind": c["kind"], "title": c["title"]} for c in plan["cards"]],
    }


# ------------------------------------------------------------------ 头像来源


class AvatarSource:
    """把 report["avatars"] 的一个值变成字节。三级回退与 util.js 的 avatarFile 同一条链。

    三种取值：data URI（zip 档内联）、文件名（候选包 avatars/ 下的 webp）、
    纯数字 uin（接口档）。接口档**不出网** —— 出图是离线动作，拿不到就画首字。
    """

    def __init__(self, avatars: Optional[Dict[str, Any]] = None,
                 avatars_dir: Optional[str] = None) -> None:
        self.map: Dict[str, Any] = dict(avatars or {})
        self.dir = avatars_dir or ""
        self._cache: Dict[str, Optional[bytes]] = {}

    def _resolve(self, value: Any) -> Optional[bytes]:
        if not value:
            return None
        text = str(value)
        if text in self._cache:
            return self._cache[text]
        data: Optional[bytes] = None
        if text.startswith("data:"):
            data = cv.decode_data_uri(text)
        elif self.dir and text.endswith(".webp"):
            path = os.path.join(self.dir, text)
            try:
                with open(path, "rb") as handle:
                    data = handle.read()
            except OSError:
                data = None
        self._cache[text] = data
        return data

    def bytes_for(self, row: Dict[str, Any]) -> Optional[bytes]:
        """按 uin -> sender_key -> name 找头像字节。"""

        if not row:
            return None
        for field in ("uin", "sender_key", "key", "name"):
            value = row.get(field)
            if not value:
                continue
            data = self._resolve(self.map.get(str(value)))
            if data:
                return data
        return None


# ------------------------------------------------------------------ 画图上下文


class Context:
    """一张图内所有面板共享的东西：主题色、头像源、当前卡片的条数上限。"""

    def __init__(self, canvas: Canvas, manifest: Dict[str, Any], report: Dict[str, Any],
                 avatars: AvatarSource, index: int, total: int,
                 card: Dict[str, Any]) -> None:
        self.c = canvas
        self.theme = manifest.get("theme") or {}
        self.report = report
        self.avatars = avatars
        self.index = index
        self.total = total
        self.card = card
        self.group_name = str(((report.get("meta") or {}).get("group_name")) or "本群")
        self.template_name = str(manifest.get("name") or "年度报告")

    def limit(self, dflt: int) -> int:
        """卡片声明的条数上限优先；0 表示「用默认」。"""

        value = int(self.card.get("limit") or 0)
        return value if value > 0 else dflt


# ------------------------------------------------------------------ 排版骨架


def _header(c: Canvas, ctx: Context) -> float:
    """画页眉，返回正文起始 y。页眉 = 序号标签 + 标题 + 可选副题。"""

    margin = c.px(MARGIN)
    width = c.w - margin * 2
    y = c.px(MARGIN)
    eyebrow = "%02d / %02d" % (ctx.index, ctx.total)
    # 页眉只放序号与小标签；标题在下一行单独画，不重复写两遍同一句话。
    label = str(ctx.card.get("label") or "")
    if label:
        eyebrow = eyebrow + "  ·  " + label
    c.draw_text(margin, y, eyebrow, 20, "bold", c.accent2)
    y = y + c.px(38)
    title = str(ctx.card.get("title") or ctx.template_name)
    size = c.fit_size(title, 56.0, width, "bold", floor=28)
    c.draw_text(margin, y, title, size, "bold", c.ink)
    y = y + c.px(size * 1.30)
    lede = str(ctx.card.get("lede") or "")
    if lede:
        y = c.text_block(margin, y, lede, 25, kind="regular", color=c.dim,
                         max_width=width, max_lines=2)
    return y + c.px(10)


def _footer(c: Canvas, ctx: Context) -> None:
    """页脚：群名 + 模板名 + 页码。用最淡的颜色，不抢正文。"""

    margin = c.px(MARGIN)
    y = c.h - c.px(MARGIN) - c.px(8)
    c.hline(margin, y - c.px(16), c.w - margin, alpha=70)
    right = "%s · %d / %d" % (ctx.template_name, ctx.index, ctx.total)
    right_w = c.measure(right, 18)
    left = c.ellipsize(ctx.group_name, 18, c.w - margin * 2 - right_w - c.px(20))
    c.draw_text(margin, y, left, 18, "regular", c.faint)
    c.draw_text(c.w - margin - right_w, y, right, 18, "regular", c.faint)


def _panel_boxes(c: Canvas, ctx: Context, top: float) -> List[Tuple[float, float, float, float]]:
    """把正文竖着切成若干面板盒子，**按各块的自然高度分配**。

    均分会让「四个数字块」各占 1/4 屏而每块只用到顶部三分之一 —— 实测版面浪费
    过半。这里先算每块想要多高（_natural_height），再按权重把可用高度分下去；
    权重有下限，免得某个只有一句话的块被压成一条缝。
    """

    margin = c.px(MARGIN)
    width = c.w - margin * 2
    bottom = c.h - c.px(MARGIN) - c.px(FOOTER)
    blocks = list(ctx.card.get("blocks") or [])
    count = max(1, len(blocks))
    gap = c.px(GAP)
    available = bottom - top - gap * (count - 1)
    if available <= c.px(60):
        return []
    weights: List[float] = []
    for block_id in blocks:
        natural = _natural_height(ctx, block_id, width)
        weights.append(max(natural, c.px(120)))
    total = sum(weights) or 1.0
    boxes: List[Tuple[float, float, float, float]] = []
    y = top
    for index in range(count):
        share = available * (weights[index] / total)
        boxes.append((margin, y, width, share))
        y = y + share + gap
    return boxes


#: 各域「一个面板至少要能画几行」的默认上限。卡片可以用 limit 覆盖。
_DEFAULT_LIMIT: Dict[str, int] = {
    "board.": 8,
    "word.": 12,
    "meme.": 9,
    "person.": 40,
}


def _natural_height(ctx: Context, block_id: str, width: float) -> float:
    """一块想要多高（画布像素）。只用来分配版面，不参与实际裁剪。

    数不准没关系 —— 分配是比例的，估大估小只会让某块略宽/略窄，不会越界。
    """

    c = ctx.c
    domain = block_id.split(".", 1)[0] + "."
    limit = ctx.limit(_DEFAULT_LIMIT.get(domain, 8))
    if block_id == "board.meme":
        limit = ctx.limit(_DEFAULT_LIMIT["meme."])
    if block_id.startswith("board."):
        rows = _rows(_board(ctx.report, block_id.split(".", 1)[1]))
        return c.px(44) + c.px(ROW) * min(max(1, len(rows)), limit)
    if block_id.startswith("word."):
        words = ctx.report.get("topWords") or []
        return c.px(44) + c.px(46) * min(max(1, len(words)), limit)
    if block_id.startswith("meme."):
        payload = _board(ctx.report, "meme") or {}
        key = {"meme.long": "items", "meme.short": "shortItems",
               "meme.numeric": "numericItems"}.get(block_id)
        if key:
            rows = [r for r in (payload.get(key) or []) if isinstance(r, dict)]
            return c.px(44) + c.px(50) * min(max(1, len(rows)), limit)
        return c.px(44) + c.px(160)
    if block_id.startswith("time."):
        return c.px(44) + c.px(26) + c.px(320)
    if block_id.startswith("emoji."):
        if block_id == "emoji.heat":
            return c.px(44) + c.px(7 * 46)
        if block_id == "emoji.overview":
            return c.px(126) + c.px(118) * 3
        if block_id == "emoji.ribbon":
            return c.px(44) + c.px(180)
        if block_id == "emoji.champion":
            return c.px(116) + c.px(ROW) * 6
        return c.px(44) + c.px(46) * 3
    if block_id.startswith("person."):
        senders = ctx.report.get("senders") or []
        per_row = 8
        cell = width / float(per_row)
        rows = -(-min(max(1, len(senders)), limit) // per_row)
        return c.px(44) + rows * (cell + c.px(10))
    if block_id.startswith("group."):
        return c.px(76) * 2 + c.px(12)
    return c.px(160)


def _panel_title(c: Canvas, x: float, y: float, width: float, text: str) -> float:
    """面板小标题（左侧一条强调色竖线 + 标题）。返回下一行 y。"""

    if not text:
        return y
    c.bar(x, y + c.px(6), x + c.px(5), y + c.px(30), c.accent2, 255, radius=2)
    c.draw_text(x + c.px(16), y, c.ellipsize(text, 26, width - c.px(16)), 26, "bold", c.ink)
    return y + c.px(44)


def _empty(c: Canvas, x: float, y: float, width: float, text: str) -> None:
    """面板没数据时画一句灰字 —— 空面板比「跳过」诚实，也方便模板作者调试。"""

    c.draw_text(x, y, c.ellipsize(text, 22, width), 22, "regular", c.faint)


def _num(value: Any) -> str:
    """千分位。与 util.js 的 U.num 口径一致（逗号分隔）。"""

    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return str(value)
    return format(number, ",")


def _board(data: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    """取一个榜单。没有就 None（模板声明了但这份报告没算出来）。"""

    boards = data.get("leaderboards") or {}
    board = boards.get(key)
    return board if isinstance(board, dict) else None


def _rows(board: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """榜单的行：entries 型与 items 型都摊平成行，字段各自保留。"""

    if not board:
        return []
    rows = board.get("entries")
    if not isinstance(rows, list) or not rows:
        rows = board.get("items")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]

# ------------------------------------------------------------------ 行与头像

#: 一行的基准高度（相对 1080 宽）。行高统一，图看起来才整齐。
ROW = 56.0


def _avatar_round(c: Canvas, ctx: Context, row: Dict[str, Any], x: float, y: float,
                  size: float) -> None:
    """画圆形头像；拿不到字节就画昵称首字，绝不画空白圆圈。"""

    data = ctx.avatars.bytes_for(row)
    if data and c.avatar(data, x, y, size):
        return
    c.initials_avatar(str(row.get("name") or ""), x, y, size)


def _rank_rows(c: Canvas, ctx: Context, x: float, y: float, w: float, h: float,
               rows: List[Dict[str, Any]], *, name_of, value_of, avatars: bool = True,
               row_h: float = ROW, top: int = 3) -> int:
    """竖排行列表：左序号/头像 + 中名字 + 右数值。返回实际画了几行（受 h 约束）。"""

    rh = c.px(row_h)
    if rh <= 0 or h < rh:
        return 0
    count = min(len(rows), int(h // rh))
    size = row_h * 0.62
    for index in range(count):
        row = rows[index]
        cy = y + index * rh
        color = c.accent2 if index < top else c.faint
        if avatars:
            box = c.px(size)
            _avatar_round(c, ctx, row, x, cy + (rh - box) / 2.0, size)
            nx = x + box + c.px(16)
        else:
            num = str(index + 1)
            nw = c.measure(num, 22, "bold")
            c.draw_text(x + (c.px(24) - nw) / 2.0, cy + c.px(13), num, 22, "bold", color)
            nx = x + c.px(34)
        value = str(value_of(row) or "")
        vw = c.measure(value, 24, "bold")
        name_w = max(c.px(40), w - (nx - x) - vw - c.px(24))
        name = c.ellipsize(str(name_of(row) or ""), 26, name_w, "bold")
        c.draw_text(nx, cy + c.px(11), name, 26, "bold", c.ink)
        c.draw_text(x + w - vw, cy + c.px(12), value, 24, "bold", color)
    return count


def _chip_flow(c: Canvas, ctx: Context, x: float, y: float, w: float, h: float,
               items: List[Tuple[str, str]], *, note: str = "") -> int:
    """胶囊流式排布（表情分类、零散词条用）。返回占了几行。"""

    pad = c.px(20)
    gap = c.px(10)
    chip_h = c.px(46)
    bottom = y + h
    cx = x
    cy = y
    if note:
        c.draw_text(x, y, c.ellipsize(note, 18, w), 18, "regular", c.faint)
        cy = cy + c.px(30)
    lines = 0
    for label, value in items:
        text = "%s %s" % (label, value) if value else label
        tw = c.measure(text, 23, "bold") + pad * 2
        if cx + tw > x + w and cx > x:
            cx = x
            cy = cy + chip_h + gap
        if cy + chip_h > bottom:
            break
        c.card_box(cx, cy, cx + tw, cy + chip_h, fill=c.card, radius=chip_h / 2.0,
                   outline=c.line)
        c.draw_text(cx + pad, cy + c.px(10), text, 23, "bold", c.ink)
        cx = cx + tw + gap
        lines = int((cy - y) // (chip_h + gap)) + 1
    return lines


# ------------------------------------------------------------------ 各域画法


def _p_board(ctx: Context, box, block_id: str) -> None:
    """榜单：标题 + 若干行。行取 display，值级改过的显示名已经生效。"""

    c = ctx.c
    x, y, w, h = box
    bottom = y + h
    board = _board(ctx.report, block_id.split(".", 1)[1])
    rows = _rows(board)
    y = _panel_title(c, x, y, w, str((board or {}).get("title") or block_id))
    if not rows:
        _empty(c, x, y, w, "这份报告没有这个榜单的数据")
        return
    value_of = lambda row: str(row.get("display") or row.get("value") or "")
    name_of = lambda row: str(row.get("name") or row.get("text") or "")
    _rank_rows(c, ctx, x, y, w, bottom - y, rows, name_of=name_of, value_of=value_of,
               avatars=True)


def _p_stats(ctx: Context, box, block_id: str) -> None:
    """数字块：把 meta 里的一小组数字摊成 2×N 的格子。"""

    c = ctx.c
    x, y, w, h = box
    bottom = y + h
    meta = ctx.report.get("meta") or {}
    f = meta.get("filter") or {}
    pairs: List[Tuple[str, str]] = []
    if block_id == "group.profile":
        pairs.append(("群名", str(meta.get("group_name") or "?")))
        if meta.get("group_id"):
            pairs.append(("群号", str(meta.get("group_id"))))
        if meta.get("exporter"):
            pairs.append(("导出", "%s %s" % (meta.get("exporter"), meta.get("qce_version") or "")))
    elif block_id == "group.span":
        tr = meta.get("time_range") or {}
        pairs.append(("起", str(tr.get("start") or "?")[:10]))
        pairs.append(("止", str(tr.get("end") or "?")[:10]))
        pairs.append(("跨度", "%s 天" % _num(meta.get("days"))))
    elif block_id == "group.volume":
        pairs.append(("进群消息", "%s 条" % _num(meta.get("total_messages"))))
        pairs.append(("纳入分析", "%s 条" % _num(meta.get("analyzed_messages"))))
        pairs.append(("剔除", "%s 条" % _num(f.get("droppedTotal"))))
        pairs.append(("源文件", "%s MB" % ("%.1f" % (float(meta.get("source_bytes") or 0) / 1048576.0))))
    elif block_id == "group.filter":
        dropped = f.get("dropped") or {}
        names = {"system": "系统", "recalled": "撤回", "bot": "机器人", "card": "卡片",
                 "forward": "合并转发", "pureImage": "纯图片", "sticker": "贴纸",
                 "excluded": "名单排除", "notOnly": "不在仅看", "short": "过短", "empty": "空"}
        for key, count in sorted(dropped.items(), key=lambda kv: -_as_float(kv[1], 0))[:8]:
            if _as_float(count, 0) <= 0:
                continue
            pairs.append((names.get(key, key), "%s 条" % _num(count)))
    elif block_id == "group.identity":
        ident = meta.get("identity") or {}
        pairs.append(("独立身份", _num(ident.get("senders"))))
        pairs.append(("多卡合并", _num(ident.get("multi_card_count"))))
        renamed = ident.get("renamed_nicknames") or []
        pairs.append(("改名过", "%s 人" % _num(len(renamed) if isinstance(renamed, list) else 0)))
        pairs.append(("无 QQ 号消息", _num(ident.get("null_uin_messages"))))
    elif block_id == "group.resources":
        rs = meta.get("resourceStats") or {}
        for key, item in rs.items():
            if not isinstance(item, dict):
                continue
            pairs.append((str(item.get("label") or key), "%s 个 · %s MB"
                          % (_num(item.get("count")), _num(item.get("mb")))))
    elif block_id == "group.notices":
        for line in (meta.get("warnings") or [])[:6]:
            pairs.append(("提示", str(line)))
    if not pairs:
        _empty(c, x, y, w, "这块没有可画的数据")
        return
    cols = 2
    cell_w = (w - c.px(GAP)) / cols
    cell_h = c.px(76)
    for index, (label, value) in enumerate(pairs):
        col = index % cols
        row = index // cols
        cx = x + col * (cell_w + c.px(GAP))
        cy = y + row * (cell_h + c.px(12))
        if cy + cell_h > bottom:
            break
        c.card_box(cx, cy, cx + cell_w, cy + cell_h, radius=18)
        c.draw_text(cx + c.px(18), cy + c.px(14), c.ellipsize(label, 20, cell_w - c.px(36)),
                    20, "regular", c.dim)
        c.draw_text(cx + c.px(18), cy + c.px(40),
                    c.ellipsize(value, 28, cell_w - c.px(36)), 28, "bold", c.ink)


def _p_bars(ctx: Context, box, block_id: str) -> None:
    """分布柱状图：小时 / 月份 / 星期。三种都用同一套画法，只是标签不同。"""

    c = ctx.c
    x, y, w, h = box
    bottom = y + h
    report = ctx.report
    labels: List[str] = []
    if block_id == "time.hour":
        values = [int(_as_float(v, 0)) for v in (report.get("hourDistribution") or [])]
        labels = [str(i) for i in range(len(values))]
        title = "按小时分布"
        note = "最热闹的是 %s 点" % _peak_label(values, labels)
    elif block_id == "time.month":
        values = [int(_as_float(v, 0)) for v in (report.get("monthDistribution") or [])]
        labels = ["%d 月" % (i + 1) for i in range(len(values))]
        title = "按月份分布"
        note = "最多的是 %s" % _peak_label(values, labels)
    elif block_id == "time.weekday":
        values = [int(_as_float(v, 0)) for v in (report.get("weekdayDistribution") or [])]
        labels = [name[-1] for name in _WEEKDAY_NAMES]
        title = "按星期分布"
        note = "最多的是 %s" % _peak_label(values, labels)
    elif block_id.startswith("emoji."):
        payload = report.get("emoji") or {}
        key = {"emoji.byHour": "byHour", "emoji.byMonth": "byMonth",
               "emoji.byWeek": "byWeek"}.get(block_id, "")
        values = [int(_as_float(v, 0)) for v in (payload.get(key) or [])]
        labels = ([str(i) for i in range(len(values))] if key != "byWeek"
                  else [n[-1] for n in _WEEKDAY_NAMES])
        title = "表情 · %s" % {"byHour": "按小时", "byMonth": "按月", "byWeek": "按星期"}.get(key, key)
        note = "最多的是 %s" % _peak_label(values, labels) if values else ""
    else:
        values = []
        title = block_id
        note = ""
    y = _panel_title(c, x, y, w, title)
    if not values or max(values) <= 0:
        _empty(c, x, y, w, "这块没有可画的数据")
        return
    if note:
        c.draw_text(x, y, note, 18, "regular", c.faint)
        y = y + c.px(26)
    peak = max(values)
    count = len(values)
    bar_gap = c.px(5)
    bar_w = (w - bar_gap * (count - 1)) / float(count)
    base = bottom - c.px(30)
    height_span = max(c.px(40), base - y)
    for index, value in enumerate(values):
        bx = x + index * (bar_w + bar_gap)
        bh = height_span * (value / float(peak))
        bh = max(c.px(3), bh)
        color = c.accent2 if value == peak else c.accent
        c.bar(bx, base - bh, bx + bar_w, base, color, 255, radius=min(6, bar_w / 2.0))
        if count <= 13 or index % 2 == 0:
            c.draw_text(bx, base + c.px(8), labels[index], 16, "regular", c.dim)


def _peak_label(values: List[int], labels: List[str]) -> str:
    """最大值的标签（并列时取最早一个）。"""

    if not values or not labels:
        return ""
    best = max(range(len(values)), key=lambda i: values[i])
    return labels[best] if best < len(labels) else str(best)


def _p_heat(ctx: Context, box, block_id: str) -> None:
    """表情热力：7×24 的方格矩阵。颜色越深出现越多。"""

    c = ctx.c
    x, y, w, h = box
    bottom = y + h
    payload = ctx.report.get("emoji") or {}
    rows_raw = payload.get("heat") or []
    if not rows_raw:
        _empty(c, x, y, w, "这份报告没有表情热力数据")
        return
    y = _panel_title(c, x, y, w, "表情热力 · 星期 × 小时")
    matrix = [[int(_as_float(v, 0)) for v in row] for row in rows_raw if isinstance(row, list)]
    if not matrix:
        return
    peak = max(max(row) for row in matrix) or 1
    cols = max(len(row) for row in matrix)
    label_w = c.px(30)
    avail_h = max(c.px(40), bottom - y - c.px(24))
    cell = min((w - label_w) / float(cols), avail_h / float(len(matrix)))
    cell = max(c.px(6), cell)
    rects = []
    for rindex, row in enumerate(matrix):
        cy = y + rindex * cell
        if cy + cell > bottom:
            break
        c.draw_text(x, cy + cell * 0.22, _WEEKDAY_NAMES[rindex][-1], 15, "regular", c.dim)
        for cindex, value in enumerate(row):
            if cindex >= cols:
                break
            cx = x + label_w + cindex * cell
            alpha = int(16 + 214 * (value / float(peak)))
            rects.append((cx + 1, cy + 1, cx + cell - 1, cy + cell - 1, c.accent2, alpha))
    c.rects(rects)
    # 小时刻度：只标 0/6/12/18，不然挤成一团
    axis_y = y + len(matrix) * cell + c.px(6)
    if axis_y < bottom:
        for hour in (0, 6, 12, 18):
            if hour >= cols:
                break
            hx = x + label_w + hour * cell
            c.draw_text(hx, axis_y, "%d 点" % hour, 15, "regular", c.faint)


def _p_emoji(ctx: Context, box, block_id: str) -> None:
    """表情块：总览 / 分类 / 裸发 / 独享 / 叠加 / 传染 / 王者 / 丝带。"""

    c = ctx.c
    x, y, w, h = box
    bottom = y + h
    payload = ctx.report.get("emoji") or {}
    if block_id == "emoji.overview":
        over = payload.get("overview") or {}
        if not over:
            _empty(c, x, y, w, "这份报告没有表情统计")
            return
        top = over.get("all") or []
        occ = _num(over.get("occ"))
        people = _num(over.get("people"))
        pct = ("%.2f" % _as_float(over.get("pct"), 0)).rstrip("0").rstrip(".")
        c.draw_text(x, y, "%s 次表情" % occ, 58, "bold", c.ink)
        c.draw_text(x, y + c.px(74), "%s 人用过 · 占全部消息的 %s%% · 共 %s 种"
                    % (people, pct, _num(over.get("distinct"))), 23, "regular", c.dim)
        ty = y + c.px(126)
        per_row = 6
        cell = w / float(per_row)
        cell_h = min(c.px(118), (bottom - ty) / 3.0)
        for index, item in enumerate(top[:18]):
            if not isinstance(item, (list, tuple)) or not item:
                continue
            col = index % per_row
            row = index // per_row
            cx = x + col * cell
            cy = ty + row * cell_h
            if cy + cell_h > bottom:
                break
            c.draw_text(cx, cy, str(item[0]), 44, "regular", c.ink)
            c.draw_text(cx, cy + c.px(58), "%s 次" % _num(item[1] if len(item) > 1 else 0),
                        18, "regular", c.dim)
        return
    if block_id == "emoji.cats":
        cats = payload.get("cats") or {}
        if not cats:
            _empty(c, x, y, w, "这份报告没有表情分类")
            return
        y = _panel_title(c, x, y, w, "按情绪分类")
        items = [(str(k), "%s 次" % _num(v)) for k, v in
                 sorted(cats.items(), key=lambda kv: -_as_float(kv[1], 0))]
        _chip_flow(c, ctx, x, y, w, bottom - y, items)
        return
    if block_id in ("emoji.bare", "emoji.solo", "emoji.multi"):
        key = {"emoji.bare": "bare", "emoji.solo": "solo", "emoji.multi": "multi"}[block_id]
        data = payload.get(key) or {}
        if not isinstance(data, dict):
            data = {}
        items: List[Tuple[str, str]] = []
        note = ""
        if block_id == "emoji.bare":
            for pair in (data.get("items") or [])[:14]:
                if isinstance(pair, (list, tuple)) and pair:
                    items.append((str(pair[0]), "%s 次" % _num(pair[1] if len(pair) > 1 else 0)))
            note = "%s 人一共裸发 %s 次" % (_num(data.get("people")), _num(data.get("total")))
        elif block_id == "emoji.solo":
            for item in (data.get("solo") or [])[:12]:
                if isinstance(item, dict):
                    items.append((str(item.get("e") or ""), "%s 次" % _num(item.get("n"))))
            who = [str(item.get("who") or "") for item in (data.get("solo") or [])[:1]
                   if isinstance(item, dict)]
            note = "只有 %s 在用的表情" % (who[0] if who else "一个人")
        else:
            for item in (data.get("repeatTop") or [])[:12]:
                if isinstance(item, (list, tuple)) and item:
                    items.append((str(item[0]), "%s 次" % _num(item[1] if len(item) > 1 else 0)))
            note = "连续叠发 %s 次 · 混搭 %s 次" % (_num(data.get("repeatCount")), _num(data.get("mixCount")))
        if not items:
            _empty(c, x, y, w, "这块没有可画的数据")
            return
        titles = {"emoji.bare": "裸发表情", "emoji.solo": "一个人在用",
                  "emoji.multi": "连续叠加"}
        y = _panel_title(c, x, y, w, titles[block_id])
        _chip_flow(c, ctx, x, y, w, bottom - y, items, note=note)
        return
    if block_id == "emoji.champion":
        champ = payload.get("champion") or {}
        if not champ:
            _empty(c, x, y, w, "这份报告没有表情王者")
            return
        c.draw_text(x, y, str(champ.get("e") or ""), 86, "regular", c.ink)
        c.draw_text(x + c.px(124), y + c.px(8), "%s 次" % _num(champ.get("n")), 42, "bold", c.ink)
        c.draw_text(x + c.px(124), y + c.px(62), "%s 人用过 · %s → %s"
                    % (_num(champ.get("p")), str(champ.get("first") or "?"),
                       str(champ.get("last") or "?")), 22, "regular", c.dim)
        users = [u for u in (champ.get("users") or []) if isinstance(u, dict)]
        if users:
            rows = [{"name": u.get("name"), "display": "%s 次" % _num(u.get("n"))} for u in users]
            _rank_rows(c, ctx, x, y + c.px(116), w, bottom - (y + c.px(116)), rows,
                       name_of=lambda r: str(r.get("name") or ""),
                       value_of=lambda r: str(r.get("display") or ""), avatars=True)
        return
    if block_id == "emoji.ribbon":
        day = [int(_as_float(v, 0)) for v in (payload.get("ribbon") or {}).get("day") or []]
        if not day:
            _empty(c, x, y, w, "这份报告没有表情丝带")
            return
        y = _panel_title(c, x, y, w, "表情丝带 · 全年每天")
        peak = max(day) or 1
        count = len(day)
        bw = w / float(count)
        base = bottom - c.px(20)
        span = max(c.px(30), base - y)
        rects = []
        for index, value in enumerate(day):
            bh = span * (value / float(peak))
            bh = max(c.px(2), bh)
            rects.append((x + index * bw, base - bh, x + index * bw + max(2.0, bw - c.px(1)),
                          base, c.accent, 230))
        c.rects(rects)
        return
    if block_id == "emoji.contagion":
        items = [i for i in (payload.get("contagion") or []) if isinstance(i, dict)]
        if not items:
            _empty(c, x, y, w, "这份报告没有表情传染")
            return
        y = _panel_title(c, x, y, w, "表情传染 · 谁学了谁")
        rh = c.px(52)
        for index, item in enumerate(items):
            cy = y + index * rh
            if cy + rh > bottom:
                break
            head = "%s  " % str(item.get("e") or "")
            body = "%s → %s（%s 次）" % (str(item.get("from") or "?"),
                                        str(item.get("to") or "?"), _num(item.get("n")))
            c.draw_text(x, cy + c.px(10), c.ellipsize(body, 21, w - c.px(40)), 21, "regular", c.ink)
            c.draw_text(x + c.px(30), cy + c.px(8), head, 21, "regular", c.ink)
        return
    _empty(c, x, y, w, "这块还没有图片画法")


def _p_word(ctx: Context, box, block_id: str) -> None:
    """热词：按频次画横条。名字压在条上，所以条要有底色。"""

    c = ctx.c
    x, y, w, h = box
    bottom = y + h
    words = [w0 for w0 in (ctx.report.get("topWords") or []) if isinstance(w0, dict)]
    if not words:
        _empty(c, x, y, w, "这份报告没有热词数据")
        return
    y = _panel_title(c, x, y, w, "热词")
    peak = _as_float(words[0].get("freq"), 1) or 1
    rh = c.px(46)
    bar_h = c.px(30)
    count = min(len(words), int((bottom - y) // rh))
    rects = []
    for index in range(count):
        freq = _as_float(words[index].get("freq"), 0)
        cy = y + index * rh
        rects.append((x, cy + c.px(6), x + w * (freq / peak), cy + c.px(6) + bar_h,
                      c.accent, 46))
    c.rects(rects)
    for index in range(count):
        row = words[index]
        cy = y + index * rh
        c.draw_text(x + c.px(12), cy + c.px(10), str(row.get("word") or ""), 23, "bold", c.ink)
        vw = c.measure(_num(row.get("freq")), 20, "regular")
        c.draw_text(x + w - vw, cy + c.px(12), _num(row.get("freq")), 20, "regular", c.dim)


def _p_meme(ctx: Context, box, block_id: str) -> None:
    """梗：长梗 / 短梗 / 数字串按文本行画，统计类画成格子。"""

    c = ctx.c
    x, y, w, h = box
    bottom = y + h
    payload = _board(ctx.report, "meme") or {}
    if block_id in ("meme.long", "meme.short", "meme.numeric"):
        key = {"meme.long": "items", "meme.short": "shortItems",
               "meme.numeric": "numericItems"}[block_id]
        rows = payload.get(key) or []
        rows = [r for r in rows if isinstance(r, dict)]
        if not rows:
            _empty(c, x, y, w, "这块没有可画的数据")
            return
        titles = {"meme.long": "长梗", "meme.short": "短梗", "meme.numeric": "数字梗"}
        y = _panel_title(c, x, y, w, titles[block_id])
        rh = c.px(50)
        for index, row in enumerate(rows):
            cy = y + index * rh
            if cy + rh > bottom:
                break
            text = str(row.get("text") or "")
            text = c.ellipsize(text, 25, w - c.px(130), "bold")
            c.draw_text(x, cy + c.px(8), text, 25, "bold", c.ink)
            count = row.get("count") if row.get("count") is not None else row.get("occ")
            value = "%s 次" % _num(count)
            vw = c.measure(value, 19, "regular")
            c.draw_text(x + w - vw, cy + c.px(11), value, 19, "regular", c.dim)
        return
    if block_id in ("meme.stats", "meme.shortStats", "meme.numericStats"):
        key = {"meme.stats": "stats", "meme.shortStats": "shortStats",
               "meme.numericStats": "numericStats"}[block_id]
        data = payload.get(key) or {}
        if not isinstance(data, dict) or not data:
            _empty(c, x, y, w, "这块没有可画的数据")
            return
        titles = {"meme.stats": "梗的总体", "meme.shortStats": "短梗总体",
                  "meme.numericStats": "数字梗总体"}
        y = _panel_title(c, x, y, w, titles[block_id])
        pairs = [(str(k), _num(v)) for k, v in data.items()
                 if isinstance(v, (int, float)) and not isinstance(v, bool)][:8]
        cell_w = (w - c.px(GAP)) / 2.0
        cell_h = c.px(64)
        for index, (label, value) in enumerate(pairs):
            cx = x + (index % 2) * (cell_w + c.px(GAP))
            cy = y + (index // 2) * (cell_h + c.px(10))
            if cy + cell_h > bottom:
                break
            c.draw_text(cx, cy + c.px(4), _LABELS.get(label, label), 19, "regular", c.dim)
            c.draw_text(cx, cy + c.px(28), value, 30, "bold", c.ink)
        return
    if block_id == "meme.verdicts":
        verdicts = payload.get("verdicts") or {}
        if not isinstance(verdicts, dict) or not verdicts:
            _empty(c, x, y, w, "这块没有可画的数据")
            return
        y = _panel_title(c, x, y, w, "判梗结果")
        items = [(str(k), "%s 条" % _num(v)) for k, v in verdicts.items()]
        _chip_flow(c, ctx, x, y, w, bottom - y, items)
        return
    _empty(c, x, y, w, "这块还没有图片画法")


#: 统计键的中文名。键来自 app/core/*.py 的 stats 字典，图上直接写英文键不好看。
_LABELS: Dict[str, str] = {
    "texts": "扫过的文本",
    "vocabulary": "词表",
    "scannedSpans": "扫过的片段",
    "passed": "过闸门",
    "kept": "最后保留",
    "inDict": "在词典里",
    "distinct": "去重后",
    "candidates": "候选",
    "suppressed": "被子串抑制",
    "documents": "文档数",
    "stageA1": "A1 候选",
    "stageA2": "A2 候选",
}


def _p_person(ctx: Context, box, block_id: str) -> None:
    """人物：花名册头像墙。"""

    c = ctx.c
    x, y, w, h = box
    bottom = y + h
    senders = [s for s in (ctx.report.get("senders") or []) if isinstance(s, dict)]
    if not senders:
        _empty(c, x, y, w, "这份报告没有成员数据")
        return
    y = _panel_title(c, x, y, w, "成员")
    per_row = 8
    cell = w / float(per_row)
    rows = int((bottom - y) // (cell + c.px(10)))
    limit = max(0, rows * per_row)
    limit = ctx.limit(limit) if ctx.limit(limit) else limit
    for index, sender in enumerate(senders[:limit]):
        cx = x + (index % per_row) * cell
        cy = y + (index // per_row) * (cell + c.px(10))
        size = cell * 0.62
        _avatar_round(c, ctx, sender, cx + (cell - c.px(size)) / 2.0, cy, size)
        label = c.ellipsize(str(sender.get("name") or ""), 17, cell, "regular")
        lw = c.measure(label, 17, "regular")
        c.draw_text(cx + (cell - lw) / 2.0, cy + c.px(size) + c.px(6), label, 17,
                    "regular", c.dim)


#: 块 id -> 画法。分域注册，方便新增块时一眼看到「这块有没有图」。
PANEL_PAINTERS: Dict[str, Any] = {}


def _register(prefixes: Tuple[str, ...], painter) -> None:
    """按前缀批量注册：块 id 的域前缀决定用哪个画法。"""

    for prefix in prefixes:
        PANEL_PAINTERS[prefix] = painter


_register(("board.",), _p_board)
_register(("group.",), _p_stats)
_register(("time.",), _p_bars)
_register(("emoji.heat",), _p_heat)
_register(("emoji.",), _p_emoji)
_register(("word.",), _p_word)
_register(("meme.",), _p_meme)
_register(("person.",), _p_person)


def _painter_for(block_id: str) -> Any:
    """精确匹配优先（emoji.heat 会被 emoji. 覆盖），所以先查全长键。"""

    exact = PANEL_PAINTERS.get(block_id)
    if exact is not None:
        return exact
    domain = block_id.split(".", 1)[0] + "."
    return PANEL_PAINTERS.get(domain)


def _paint_panel(c: Canvas, ctx: Context, block_id: str, box) -> None:
    """画一个面板。没注册画法的块如实说「没有画法」，不静默画空。"""

    painter = _painter_for(block_id)
    if painter is None:
        x, y, w, h = box
        _panel_title(c, x, y, w, block_id)
        _empty(c, x, y + c.px(44), w, "这块还没有图片画法")
        return
    painter(ctx, box, block_id)


# ------------------------------------------------------------------ 版式


def _card_feature(c: Canvas, ctx: Context) -> None:
    """通用版式：页眉 + 竖排面板 + 页脚。绝大多数卡片都是它。"""

    top = _header(c, ctx)
    boxes = _panel_boxes(c, ctx, top)
    for block_id, box in zip(ctx.card.get("blocks") or [], boxes):
        _paint_panel(c, ctx, block_id, box)
    _footer(c, ctx)


def _card_cover(c: Canvas, ctx: Context) -> None:
    """封面：大字 + 群名 + 一句话 + 一个超大表情底纹。"""

    c = ctx.c
    margin = c.px(MARGIN)
    c.blob(c.w * 0.86, c.h * 0.14, c.w * 0.32, c.w * 0.32, c.accent, 34)
    c.blob(c.w * 0.06, c.h * 0.94, c.w * 0.28, c.w * 0.28, c.accent2, 26)
    title = str(ctx.card.get("title") or ctx.group_name)
    glyph = str(ctx.card.get("glyph") or "")
    if glyph:
        gsize = c.fit_size(glyph, 220.0, c.w * 0.30, "regular", floor=90)
        gw = c.measure(glyph, gsize, "regular")
        c.draw_text(c.w - margin - gw, c.h * 0.20, glyph, gsize, "regular", c.ink, 70)
    y = c.h * 0.34
    size = c.fit_size(title, 96.0, c.w - margin * 2, "bold", floor=36)
    lines = c.wrap(title, size, c.w - margin * 2, "bold", max_lines=3)
    for index, line in enumerate(lines):
        c.draw_text(margin, y + index * c.px(size * 1.28), line, size, "bold", c.ink)
    y = y + len(lines) * c.px(size * 1.28) + c.px(28)
    lede = str(ctx.card.get("lede") or "")
    if lede:
        y = c.text_block(margin, y, lede, 30, kind="regular", color=c.dim,
                         max_width=c.w - margin * 2, max_lines=3)
        y = y + c.px(26)
    c.draw_text(margin, y, ctx.group_name, 26, "bold", c.accent2)
    meta = ctx.report.get("meta") or {}
    tr = meta.get("time_range") or {}
    foot = "%s → %s · %s 条消息" % (str(tr.get("start") or "?")[:10],
                                 str(tr.get("end") or "?")[:10],
                                 _num(meta.get("analyzed_messages")))
    c.draw_text(margin, c.h - c.px(MARGIN) - c.px(64), foot, 22, "regular", c.faint)
    _footer(c, ctx)


def _card_ending(c: Canvas, ctx: Context) -> None:
    """尾页：一句收束 + 模板署名。"""

    c = ctx.c
    margin = c.px(MARGIN)
    c.blob(c.w * 0.5, c.h * 0.42, c.w * 0.44, c.w * 0.44, c.accent, 24)
    title = str(ctx.card.get("title") or "就到这里")
    size = c.fit_size(title, 88.0, c.w - margin * 2, "bold", floor=36)
    lines = c.wrap(title, size, c.w - margin * 2, "bold", max_lines=2)
    ty = c.h * 0.38
    for index, line in enumerate(lines):
        lw = c.measure(line, size, "bold")
        c.draw_text((c.w - lw) / 2.0, ty + index * c.px(size * 1.26), line, size, "bold", c.ink)
    ty = ty + len(lines) * c.px(size * 1.26) + c.px(24)
    lede = str(ctx.card.get("lede") or "")
    if lede:
        ty = c.text_block(margin, ty, lede, 26, kind="regular", color=c.dim,
                         max_width=c.w - margin * 2, max_lines=3)
    sign = "%s · %s" % (ctx.template_name, ctx.group_name)
    sw = c.measure(sign, 20, "regular")
    c.draw_text((c.w - sw) / 2.0, c.h - c.px(MARGIN) - c.px(30), sign, 20, "regular", c.faint)


_CARD_PAINTERS = {
    "cover": _card_cover,
    "ending": _card_ending,
}


# ------------------------------------------------------------------ 对外


def render_images(manifest: Dict[str, Any], report: Dict[str, Any], *,
                  avatars_dir: Optional[str] = None,
                  avatars: Optional[Dict[str, Any]] = None) -> List[Tuple[str, bytes]]:
    """按模板的 imagePlan 出图，返回 [(文件名, PNG 字节)]。

    report 必须是**取舍之后**的版本（调用方在 apply_plan 之后再传进来），这里不再套 plan。
    模板没声明 imagePlan 时返回空列表 —— 不是错误，是这个模板不出图。
    """

    plan = normalize_plan(manifest)
    if not plan:
        return []
    theme = (manifest.get("theme") or {})
    colors = {
        "paper": theme.get("paper"),
        "ink": theme.get("ink"),
        "accent": theme.get("accent"),
        "accent2": theme.get("accent2"),
    }
    source = AvatarSource(avatars if avatars is not None else (report.get("avatars") or {}),
                         avatars_dir)
    cards = plan["cards"]
    total = len(cards)
    out: List[Tuple[str, bytes]] = []
    for index, card in enumerate(cards, start=1):
        c = Canvas(plan["width"], plan["height"], colors)
        ctx = Context(c, manifest, report, source, index, total, card)
        painter = _CARD_PAINTERS.get(card["kind"], _card_feature)
        painter(c, ctx)
        out.append((card["id"] + ".png", c.png_bytes()))
    return out
