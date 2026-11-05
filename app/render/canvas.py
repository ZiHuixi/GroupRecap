# -*- coding: utf-8 -*-
"""出图用的画布：字体挑选、文字度量、自动折行、圆头像、半透明图层。

这一层只负责「画」，不认识任何业务数据 —— 业务块由 app/render/images.py 组装成卡片后
交给它。分开的理由是可测试：画布能喂任意假数据断言排版不越界，不用造一份候选包。

Pillow 是可选依赖（pyproject 的 avatars 组），所以这里不在模块层 import：没装时抛
ImageError，接口层翻成 503 并给出能照做的安装提示。
"""

from __future__ import annotations

import base64
import io
import os
import re
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple


class ImageError(Exception):
    """出图失败。文案要能直接给用户看，不许只写「渲染失败」。"""


def pil_modules():
    """惰性导入 Pillow。没装时给一句能照做的提示，而不是一屏 ImportError 栈。"""

    try:
        from PIL import Image, ImageDraw, ImageFont, ImageOps
    except Exception as exc:  # noqa: BLE001 - 没装或装坏了都走这条
        raise ImageError(
            "导出图片需要 Pillow：pip install pillow（打包版已内置，源码运行需自行安装）"
        ) from exc
    return Image, ImageDraw, ImageFont, ImageOps


# ------------------------------------------------------------------ 字体

_FONT_FILES: Dict[str, Tuple[str, ...]] = {
    "bold": (
        "msyhbd.ttc", "msyhbd.ttf", "simhei.ttf", "Dengb.ttf",
        "SourceHanSansSC-Bold.otf", "NotoSansCJKsc-Bold.otf", "NotoSansCJK-Bold.ttc",
        "DejaVuSans-Bold.ttf", "arialbd.ttf", "LiberationSans-Bold.ttf",
    ),
    "regular": (
        "msyh.ttc", "msyh.ttf", "simsun.ttc", "Deng.ttf",
        "SourceHanSansSC-Regular.otf", "NotoSansCJKsc-Regular.otf", "NotoSansCJK-Regular.ttc",
        "DejaVuSans.ttf", "arial.ttf", "LiberationSans-Regular.ttf",
    ),
    "emoji": (
        "seguiemj.ttf", "NotoColorEmoji.ttf", "AppleColorEmoji.ttc",
    ),
}

#: 字体搜索目录。GROUPREPORT_FONT_DIR 给打包版与用户自备字体留一个入口。
_FONT_DIRS: Tuple[str, ...] = (
    os.environ.get("GROUPREPORT_FONT_DIR", ""),
    os.path.join(os.environ.get("WINDIR") or os.path.join("C:", "Windows"), "Fonts"),
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    os.path.expanduser("~/.fonts"),
    os.path.expanduser("~/Library/Fonts"),
    "/System/Library/Fonts",
)


def _find_font_file(kind: str) -> Optional[str]:
    """按候选名单找第一个存在的字体文件。找不到返回 None（退化到 Pillow 默认字体）。"""

    names = _FONT_FILES.get(kind, ())
    for raw in _FONT_DIRS:
        if not raw:
            continue
        base = os.path.abspath(raw)
        if not os.path.isdir(base):
            continue
        for name in names:
            direct = os.path.join(base, name)
            if os.path.isfile(direct):
                return direct
        # Linux 的字体常在子目录里；只往下找一层，不做全盘扫描
        try:
            entries = os.listdir(base)
        except OSError:
            continue
        for entry in entries:
            sub = os.path.join(base, entry)
            if not os.path.isdir(sub):
                continue
            for name in names:
                candidate = os.path.join(sub, name)
                if os.path.isfile(candidate):
                    return candidate
    return None


@lru_cache(maxsize=128)
def _font(kind: str, size: int):
    """取一个字体对象。同 (kind, size) 复用 —— 一张海报要画上千段文字。"""

    _Image, _ImageDraw, ImageFont, _ImageOps = pil_modules()
    size = max(1, int(size))
    path = _find_font_file(kind)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:  # noqa: BLE001 - 坏字体文件不能拖垮整张图
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1 的 load_default 不收 size
        return ImageFont.load_default()


def available_fonts() -> Dict[str, str]:
    """自检用：这台机器上实际会用哪几个字体文件（空串 = 退化到默认字体）。"""

    return {kind: (_find_font_file(kind) or "") for kind in _FONT_FILES}


# ------------------------------------------------------------------ 颜色

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def parse_color(value: Any, fallback: Tuple[int, int, int] = (0, 0, 0)) -> Tuple[int, int, int]:
    """#rgb / #rrggbb -> (r, g, b)。认不出来用兜底色 —— 一个错色值不该让整张图崩掉。"""

    match = _HEX_RE.match(str(value or "").strip())
    if not match:
        return fallback
    text = match.group(1)
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def mix(a: Tuple[int, int, int], b: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    """线性混色：t=0 得 a、t=1 得 b。"""

    t = max(0.0, min(1.0, float(t)))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


def luma(color: Tuple[int, int, int]) -> float:
    """感知亮度（0–255）。用来判断「纸是深的还是浅的」。"""

    return 0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]


def _rgba(color: Tuple[int, int, int], alpha: int = 255) -> Tuple[int, int, int, int]:
    return (color[0], color[1], color[2], max(0, min(255, int(alpha))))


# ------------------------------------------------------------------ 表情切段

#: 会被 QQ / 微信渲染成彩色图的码位段。判定只影响挑哪个字体，不影响语义。
_EMOJI_RANGES: Tuple[Tuple[int, int], ...] = (
    (0x1F000, 0x1FAFF),
    (0x2600, 0x27BF),
    (0x2B00, 0x2BFF),
    (0x1F1E6, 0x1F1FF),
    (0x2190, 0x21FF),
    (0x2900, 0x297F),
)
#: 表情组合符（变体选择符与零宽连接符），跟随前一个字符走
_EMOJI_JOINERS = frozenset([chr(0xFE0F), chr(0xFE0E), chr(0x200D)])


def is_emoji(ch: str) -> bool:
    code = ord(ch)
    for low, high in _EMOJI_RANGES:
        if low <= code <= high:
            return True
    return False


def runs(text: str) -> List[Tuple[bool, str]]:
    """把字符串切成「表情 / 非表情」的连续段，好分别挑字体。"""

    out: List[Tuple[bool, str]] = []
    buf: List[str] = []
    current = False
    for ch in str(text or ""):
        if ch in _EMOJI_JOINERS and buf:
            buf.append(ch)
            continue
        emoji = is_emoji(ch)
        if buf and emoji != current:
            out.append((current, "".join(buf)))
            buf = []
        buf.append(ch)
        current = emoji
    if buf:
        out.append((current, "".join(buf)))
    return out


#: 折行切分：ASCII 词（含数字与常见标点）成块，CJK 逐字，空白单独成块。
_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_'.,:;!?%+-]*|\s+|.", re.S)
#: 不许落在行首的标点
_NO_LINE_START = frozenset("，。、；：！？）》」』%.,;:!?)]}")


# ------------------------------------------------------------------ 画布


class Canvas:
    """一块画布 + 一组排版小工具。所有尺寸都走 self.u，换画布不换比例。"""

    def __init__(self, width: int, height: int, colors: Dict[str, Any]):
        Image, ImageDraw, _F, _O = pil_modules()
        self.Image = Image
        self.ImageDraw = ImageDraw
        self.w = int(width)
        self.h = int(height)
        #: 基准宽度 1080：所有字号与间距都按它定标，再乘 u
        self.u = self.w / 1080.0
        self.paper = parse_color(colors.get("paper"), (243, 239, 230))
        self.ink = parse_color(colors.get("ink"), (7, 7, 11))
        self.accent = parse_color(colors.get("accent"), (255, 210, 74))
        self.accent2 = parse_color(colors.get("accent2"), (255, 111, 94))
        dark = luma(self.paper) < 128
        if dark:
            # 深色纸：卡片比纸亮一点，文字用纸的反相，弱化层级靠透明度
            self.card = mix(self.paper, (255, 255, 255), 0.10)
            self.dim = mix(self.ink, (255, 255, 255), 0.55)
            self.faint = mix(self.ink, (255, 255, 255), 0.70)
            self.line = mix(self.paper, (255, 255, 255), 0.22)
        else:
            self.card = mix(self.paper, (255, 255, 255), 0.55)
            self.dim = mix(self.ink, self.paper, 0.42)
            self.faint = mix(self.ink, self.paper, 0.62)
            self.line = mix(self.ink, self.paper, 0.86)
        self.img = Image.new("RGBA", (self.w, self.h), _rgba(self.paper))
        self.draw = ImageDraw.Draw(self.img)

    # -- 基础图元 ---------------------------------------------------

    def px(self, value: float) -> int:
        """按基准宽度换算成像素（字号、间距、圆角都走这里）。"""

        return int(round(float(value) * self.u))

    def layer(self, painter) -> None:
        """半透明元素画在独立图层上再合成 —— ImageDraw 直接画 RGBA 是覆盖不是混合。"""

        layer = self.Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        painter(self.ImageDraw.Draw(layer))
        self.img = self.Image.alpha_composite(self.img, layer)
        self.draw = self.ImageDraw.Draw(self.img)

    def blob(self, cx: float, cy: float, rx: float, ry: float, color, alpha: int) -> None:
        """一个半透明椭圆。封面与卡片底纹用它做呼吸感，不引入随机。"""

        fill = _rgba(color, alpha)
        self.layer(lambda d: d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=fill))

    def card_box(self, x0: float, y0: float, x1: float, y1: float, fill=None,
                 radius: float = 26, outline=None) -> None:
        self.draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=self.px(radius),
            fill=_rgba(fill if fill is not None else self.card),
            outline=_rgba(outline) if outline is not None else None,
        )

    def bar(self, x0: float, y0: float, x1: float, y1: float, color, alpha: int = 255,
            radius: float = 8) -> None:
        """一个圆角条。alpha<255 时走独立图层 —— 直接画是覆盖不是混合，半透明会变成满色。"""

        if x1 <= x0 or y1 <= y0:
            return
        fill = _rgba(color, alpha)
        radius_px = self.px(radius)
        box = [x0, y0, x1, y1]
        if alpha >= 255:
            self.draw.rounded_rectangle(box, radius=radius_px, fill=fill)
            return
        self.layer(lambda d: d.rounded_rectangle(box, radius=radius_px, fill=fill))

    def rects(self, items) -> None:
        """批量画矩形（热力图、丝带这类一次几十上百个小块）。一次合成，省掉逐块建图层。"""

        rects = [((x0, y0, x1, y1), _rgba(color, alpha)) for x0, y0, x1, y1, color, alpha in items]
        if not rects:
            return

        def paint(d) -> None:
            for box, fill in rects:
                d.rectangle(box, fill=fill)

        self.layer(paint)

    def hline(self, x0: float, y: float, x1: float, alpha: int = 90) -> None:
        if x1 <= x0:
            return
        fill = _rgba(self.line, alpha)
        coords = [x0, y, x1, y]
        width = max(1, self.px(1))
        if alpha >= 255:
            self.draw.line(coords, fill=fill, width=width)
            return
        self.layer(lambda d: d.line(coords, fill=fill, width=width))

    # -- 文本 -------------------------------------------------------

    def measure(self, text: str, size: float, kind: str = "regular") -> float:
        """量一段文字的宽度。表情段走 emoji 字体，其余走正文/标题字体。"""

        if not text:
            return 0.0
        regular = _font(kind, self.px(size))
        emoji = _font("emoji", self.px(size))
        total = 0.0
        for is_em, run in runs(text):
            font = emoji if is_em else regular
            try:
                total += float(font.getlength(run))
            except Exception:  # noqa: BLE001 - 某些字体不给长度，退回估算
                total += len(run) * self.px(size) * 0.6
        return total

    def draw_text(self, x: float, y: float, text: str, size: float, kind: str = "regular",
                  color=None, alpha: int = 255) -> None:
        """逐段绘制：表情段必须走 embedded_color=True 才会出彩色。"""

        if not text:
            return
        regular = _font(kind, self.px(size))
        emoji = _font("emoji", self.px(size))
        fill = _rgba(color if color is not None else self.ink, alpha)
        cursor = x
        for is_em, run in runs(text):
            if is_em:
                try:
                    self.draw.text((cursor, y), run, font=emoji, embedded_color=True)
                except Exception:  # noqa: BLE001 - 字体不支持彩色就退回普通绘制
                    self.draw.text((cursor, y), run, font=emoji, fill=fill)
                try:
                    cursor += float(emoji.getlength(run))
                except Exception:  # noqa: BLE001
                    cursor += len(run) * self.px(size) * 0.9
            else:
                self.draw.text((cursor, y), run, font=regular, fill=fill)
                cursor += float(regular.getlength(run))

    def wrap(self, text: str, size: float, max_width: float, kind: str = "regular",
             max_lines: int = 0) -> List[str]:
        """贪心折行。CJK 逐字断、ASCII 按词断，标点尽量不落在行首。"""

        text = str(text or "").replace(chr(13), " ").replace(chr(10), " ").strip()
        if not text:
            return []
        lines: List[str] = []
        current = ""
        for token in _TOKEN_RE.findall(text):
            if token.isspace():
                if current:
                    current += " "
                continue
            if not current and token[0] in _NO_LINE_START and lines:
                # 行首标点：并回上一行（宽度允许就并，不允许就留着）
                merged = lines[-1] + token
                if self.measure(merged, size, kind) <= max_width:
                    lines[-1] = merged
                    continue
            candidate = current + token
            if not current or self.measure(candidate, size, kind) <= max_width:
                current = candidate
                continue
            lines.append(current.rstrip())
            current = token
            if max_lines and len(lines) >= max_lines:
                break
        if current.strip() and (not max_lines or len(lines) < max_lines):
            lines.append(current.rstrip())
        if max_lines and len(lines) > max_lines:
            lines = lines[:max_lines]
        if max_lines and len(lines) >= max_lines:
            joined = "".join(lines).replace(" ", "")
            if len(joined) < len(text.replace(" ", "")):
                # 末行还有没画下的内容：加省略号，并且别把省略号顶出边界
                last = lines[-1]
                while last and self.measure(last + "…", size, kind) > max_width:
                    last = last[:-1]
                lines[-1] = last + "…"
        return lines

    def text_block(self, x: float, y: float, text: str, size: float, *,
                   kind: str = "regular", color=None, max_width: float,
                   max_lines: int = 0, line_gap: float = 1.42,
                   alpha: int = 255) -> float:
        """画一段自动折行的文字，返回下一行的 y。"""

        lines = self.wrap(text, size, max_width, kind, max_lines)
        step = self.px(size) * line_gap
        for index, line in enumerate(lines):
            self.draw_text(x, y + index * step, line, size, kind, color, alpha)
        return y + (len(lines) * step if lines else 0)

    def fit_size(self, text: str, size: float, max_width: float, kind: str = "bold",
                 floor: float = 12) -> float:
        """把字号缩到能塞进一行（标题、人名用）。"""

        current = float(size)
        while current > floor and self.measure(text, current, kind) > max_width:
            current -= 1.0
        return max(floor, current)

    def ellipsize(self, text: str, size: float, max_width: float,
                  kind: str = "regular") -> str:
        """硬截断到 max_width，末尾补省略号。名字超长时用，宁可截也不缩到看不清。"""

        text = str(text or "")
        if self.measure(text, size, kind) <= max_width:
            return text
        while text and self.measure(text + "…", size, kind) > max_width:
            text = text[:-1]
        return (text + "…") if text else "…"

    # -- 头像 -------------------------------------------------------

    def avatar(self, data: Optional[bytes], x: float, y: float, size: float) -> bool:
        """圆形头像。透明底铺白，和浅色卡片不打架。失败返回 False，由调用方画首字。"""

        if not data:
            return False
        try:
            with self.Image.open(io.BytesIO(data)) as raw:
                raw = raw.convert("RGB")
                side = min(raw.width, raw.height)
                left = (raw.width - side) // 2
                top = (raw.height - side) // 2
                square = raw.crop((left, top, left + side, top + side))
                box = max(8, self.px(size))
                square = square.resize((box, box), self.Image.LANCZOS)
        except Exception:  # noqa: BLE001 - 单张坏图不能中断整张海报
            return False
        mask = self.Image.new("L", (box, box), 0)
        self.ImageDraw.Draw(mask).ellipse([0, 0, box - 1, box - 1], fill=255)
        self.img.paste(square, (int(x), int(y)), mask)
        self.draw = self.ImageDraw.Draw(self.img)
        return True

    def initials_avatar(self, name: str, x: float, y: float, size: float) -> None:
        """没头像时画昵称首字：圆底用强调色的低透明度，字用强调色。"""

        box = self.px(size)
        self.blob(x + box / 2.0, y + box / 2.0, box / 2.0, box / 2.0, self.accent, 46)
        initial = initials(name)
        width = self.measure(initial, size * 0.52, "bold")
        self.draw_text(x + (box - width) / 2.0, y + box * 0.22, initial, size * 0.52,
                       "bold", self.accent)

    # -- 输出 -------------------------------------------------------

    def png_bytes(self) -> bytes:
        """转成 RGB 再存 PNG：透明通道在分享场景里只会变成黑底。"""

        buffer = io.BytesIO()
        self.img.convert("RGB").save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()


def initials(name: str) -> str:
    """昵称首字：跳过空白与不可见字符；全是空白就画问号。"""

    for ch in str(name or ""):
        if ch.strip():
            return ch
    return "?"


def decode_data_uri(uri: str) -> Optional[bytes]:
    """data:image/...;base64,... -> 原始字节。不是 base64 data URI 一律 None。"""

    text = str(uri or "")
    if not text.startswith("data:"):
        return None
    head, _, payload = text.partition(",")
    if ";base64" not in head:
        return None
    try:
        return base64.b64decode(payload, validate=True)
    except Exception:  # noqa: BLE001 - 坏 base64 当「没有头像」处理
        return None


def human_size(count: int) -> str:
    """字节数 -> 人读的体积。只用于页脚与提示，不参与排版计算。"""

    value = float(count)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024.0 or unit == "GB":
            if unit == "B":
                return "%d B" % int(value)
            return "%.1f %s" % (value, unit)
        value /= 1024.0
    return "%.1f GB" % value
