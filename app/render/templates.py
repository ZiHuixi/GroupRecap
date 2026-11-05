# -*- coding: utf-8 -*-
"""模板渲染：把「报告 JSON + 模板目录」拼成一份可离线打开的单文件 HTML。

为什么由后端拼，而不是让浏览器拼
--------------------------------
模板是纯静态的（index.html + style.css + 若干 js + manifest.json）。用户点导出
时如果让前端去 fetch 五六个脚本再拼字符串，任何一次 fetch 失败都会变成一个
「只有半份内容」的 HTML —— 而半份 HTML 打开是白屏，用户根本不知道断在哪。
后端拼是一次确定性的字符串替换：读不到模板就直接报错，绝不会写出一个看起来
正常其实是空壳的文件。而且 data/exports 本来就是后端写的（见 exports.py 的
模块注释：浏览器落盘在受限环境里会被拒）。

为什么用「锚点替换」而不是模板引擎
--------------------------------
模板里的锚点是固定的几类：

    <link rel="stylesheet" href="./style.css">
    <script src="../_shared/<name>.js"></script>
    <script src="./data.js"></script>
    <script src="./plan.js"></script>
    <script src="./app.js"></script>
    一个设置 __REPORT_BOOT_MANUAL__ 的 <script> 块

这里按「锚点存在且唯一」做字符串替换（indexOf + 切片），**不是 replace()**：
payload 是 JSON，里面会出现 $&、$' 这类字符，Python 的 str.replace 虽然不吃
替换模式，但正则替换（re.sub）会 —— 仓库里已经因为这件事踩过一次坑
（_archive/old-trees/design/build-single.js 的注释）。所以这里一律切片拼接，不用正则做替换。

单文件版与网页版的唯一差别
--------------------------
网页版 manifest.json 走 XHR；单文件版内联成 window.__REPORT_TEMPLATE__，并把
__REPORT_BOOT_MANUAL__ 保持为 true，只让模板自己的 app.js 启动一次 —— 否则
engine.js 的自动 boot 与 app.js 的 boot 会渲染两遍，屏幕上出现两份封面。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

#: 模板 id 的形状。它会被拼进文件路径，必须比任何用户输入都严格。
TEMPLATE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

#: 模板根目录的名字（与 web/dist 同级，由打包脚本拷到 exe 旁边）。
TEMPLATES_DIRNAME = "templates"

#: 模板目录里的固定文件名。
INDEX_NAME = "index.html"
STYLE_NAME = "style.css"
APP_NAME = "app.js"
MANIFEST_NAME = "manifest.json"
SHARED_DIRNAME = "_shared"

#: index.html 里共享层的引用形状。顺序即依赖（util → catalog → manifest →
#: blocks → engine），所以这里按**出现顺序**收集，不排序。
_SHARED_REF = re.compile(r'<script src="\.\./_shared/([A-Za-z0-9_.-]+\.js)"></script>')

#: 组装完之后还残留这些，说明有一处锚点没换掉 —— 单文件打开会是半截页面。
_EXTERNAL_REF = re.compile(r'<script\s[^>]*\bsrc=|<link\b[^>]*\bhref=')


class TemplateError(Exception):
    """模板缺失、损坏或锚点对不上。接口层把它翻成 503 / 500。"""


# ------------------------------------------------------------------ 定位


def template_root() -> Path:
    """模板根目录：打包后是 exe 同级的 templates/，源码运行时是仓库的 templates/。

    刻意与 web/dist 同一种摆法（见 tools/build.py 的模块注释）：PyInstaller 6.x
    的 onedir 会把 --add-data 塞进 _internal/，而 program_dir() 返回的是 exe
    目录，所以数据目录一律由构建脚本额外拷一份到 exe 同级。
    """

    from ..infra import paths as paths_module

    return paths_module.program_dir() / TEMPLATES_DIRNAME


def template_dir(template_id: object, root: Optional[Path] = None) -> Path:
    """把模板 id 变成一个目录，并确认它仍在模板根目录之内。"""

    name = str(template_id or "")
    if not TEMPLATE_ID_RE.match(name):
        raise TemplateError("没有这个模板: %s" % name)
    base = Path(root or template_root())
    target = base / name
    try:
        resolved = target.resolve()
        root_resolved = base.resolve()
    except OSError as exc:  # pragma: no cover - 极端文件系统错误
        raise TemplateError("模板目录读不出来: %s" % name) from exc
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise TemplateError("没有这个模板: %s" % name)
    if not (resolved / INDEX_NAME).is_file():
        raise TemplateError("模板 %s 缺 %s" % (name, INDEX_NAME))
    return target


# ------------------------------------------------------------------ 清单


def read_manifest(base: Path) -> Dict[str, Any]:
    """读 manifest.json。坏 JSON 与缺文件都算模板损坏，不吞。"""

    path = base / MANIFEST_NAME
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateError("模板缺 %s：%s" % (MANIFEST_NAME, path)) from exc
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TemplateError("%s 不是合法 JSON：%s" % (MANIFEST_NAME, exc)) from exc
    if not isinstance(manifest, dict):
        raise TemplateError("%s 必须是一个 JSON 对象" % MANIFEST_NAME)
    return manifest


def list_templates(root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """列出可用的模板（按目录名排序）。

    只读 manifest 的几个门面字段：前端用它们画「选模板」的下拉，不该为了这
    件事把 30 屏的 layout 全传过去。读不出 manifest 的目录直接跳过 —— 一个坏
    模板不该让整个模板列表 500。
    """

    base = Path(root or template_root())
    if not base.is_dir():
        return []
    rows: List[Dict[str, Any]] = []
    try:
        entries = sorted(base.iterdir())
    except OSError:  # pragma: no cover - 极端文件系统错误
        return []
    for entry in entries:
        try:
            if not entry.is_dir() or entry.name.startswith(("_", ".")):
                continue
            if not TEMPLATE_ID_RE.match(entry.name):
                continue
            if not (entry / INDEX_NAME).is_file():
                continue
            manifest = read_manifest(entry)
        except (TemplateError, OSError):
            continue
        theme = manifest.get("theme") if isinstance(manifest.get("theme"), dict) else {}
        layout = manifest.get("layout") if isinstance(manifest.get("layout"), list) else []
        supports = manifest.get("supports") if isinstance(manifest.get("supports"), list) else []
        #: 设计单元层面的兼容声明（§9.5.4）：featured = 单独设计过，accepts = 接受。
        #: 没声明的模板（老模板）按「全都不接受」处理 —— 取舍页据此把分析项置灰，
        #: 而不是让用户勾了一堆、导出时才发现模板画不出来。
        featured = _unit_list(manifest.get("featured"))
        accepts = _unit_list(manifest.get("accepts"))
        rows.append(
            {
                "id": entry.name,
                "name": str(manifest.get("name") or entry.name),
                "tagline": str(manifest.get("tagline") or ""),
                "version": str(manifest.get("version") or ""),
                "standard": str(manifest.get("standard") or ""),
                "scenes": len(layout),
                "supports": len(supports),
                "accent": str(theme.get("accent") or ""),
                "accent2": str(theme.get("accent2") or ""),
                "featured": featured,
                "accepts": accepts,
                "images": _image_summary(manifest),
            }
        )
    return rows


def _unit_list(value: Any) -> List[str]:
    """把 manifest 里的 featured / accepts 收成去重后的设计单元 id 列表。

    只做形状收敛，不做语义校验：认不出来的 id 在引擎侧 `validate` 里报，
    这里静默保留 —— 列模板这件事不该因为一个拼错的单元名就 500。
    """

    if not isinstance(value, list):
        return []
    out: List[str] = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def _image_summary(manifest: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """模板声明的出图计划（几张、什么比例）。没声明就是 None —— 这个模板不出图。

    惰性导入 images：它会拖进 canvas（进而拖进 Pillow 的惰性导入），而「列模板」
    这件事不该为了一个下拉框把出图那套东西全拉起来。
    """

    try:
        from . import images as images_module
    except Exception:  # noqa: BLE001 - 出图模块有问题不该拖垮模板列表
        return None
    try:
        return images_module.plan_for_api(manifest)
    except Exception:  # noqa: BLE001 - 坏声明在出图那一刻再报，列表里如实给 None
        return None


def _id_list(value: Any) -> List[str]:
    """把白名单表收成去重后的 id 列表。元素可以是 id 字符串，也可以是带 id 的对象。

    与引擎侧 manifest.js 的 tableIds() 同一套收敛规则：只做形状，不做语义校验。
    """

    if not isinstance(value, list):
        return []
    out: List[str] = []
    for item in value:
        if isinstance(item, str):
            text = item.strip()
        elif isinstance(item, Mapping):
            text = str(item.get("id") or "").strip()
        else:
            text = ""
        if text and text not in out:
            out.append(text)
    return out


def whitelist(manifest: Mapping[str, Any]) -> Dict[str, Any]:
    """把 manifest 的三张白名单表 + 兜底声明收成取舍页能直接用的形状。

    §5.1 的白名单式契约：模板只写它**特别对待**的项，没提到的项走 fallback。
    所以这里**不返回「全集」**，只返回模板点过名的那些 —— 取舍页据此决定
    「标准模式包含哪些项」，没被点名的项一律视为「不在标准模式里」。

    返回 ``{"standard_items", "adapted", "unsupported", "fallback", "future"}``：

    * standard_items  标准模式的项集合（顺序即模板给的推荐顺序）
    * adapted         常见项的单独适配，语义是「默认关」
    * unsupported     明确不支持的项（取舍页要置灰，不许勾）
    * fallback        兜底设计的原语清单（模板自己定义了哪几种）
    * future          后来新增的项是否自动可选（accept / reject / ask）
    """

    future = str(manifest.get("future") or "ask").strip().lower()
    if future not in ("accept", "reject", "ask"):
        future = "ask"
    unsupported = _id_list(manifest.get("unsupported"))
    #: unsupported 的元素在引擎侧是 {block, reason}，这里统一按 id 取。
    if not unsupported and isinstance(manifest.get("unsupported"), list):
        unsupported = [
            str(item.get("block") or "").strip()
            for item in manifest["unsupported"]
            if isinstance(item, Mapping) and str(item.get("block") or "").strip()
        ]
    fallback = manifest.get("fallback")
    fallback_keys: List[str] = []
    if isinstance(fallback, Mapping):
        fallback_keys = [str(key) for key in fallback.keys()]
    return {
        "standard_items": _id_list(manifest.get("standard_items")),
        "adapted": _id_list(manifest.get("adapted")),
        "unsupported": unsupported,
        "fallback": fallback_keys,
        "future": future,
    }


def template_detail(template_id: object, root: Optional[Path] = None) -> Dict[str, Any]:
    """单个模板的门面字段 + 白名单三表。取舍页「选模板 → 选模式」用它。

    与 list_templates 的区别：那边只给下拉框要的十几个字段，这边多给
    standard_items / unsupported 这些决定「标准模式装了什么」的东西。
    """

    base = template_dir(template_id, root)
    manifest = read_manifest(base)
    theme = manifest.get("theme") if isinstance(manifest.get("theme"), dict) else {}
    layout = manifest.get("layout") if isinstance(manifest.get("layout"), list) else []
    row: Dict[str, Any] = {
        "id": str(template_id),
        "name": str(manifest.get("name") or template_id),
        "tagline": str(manifest.get("tagline") or ""),
        "version": str(manifest.get("version") or ""),
        "standard": str(manifest.get("standard") or ""),
        "scenes": len(layout),
        "accent": str(theme.get("accent") or ""),
        "accent2": str(theme.get("accent2") or ""),
        "featured": _unit_list(manifest.get("featured")),
        "accepts": _unit_list(manifest.get("accepts")),
        "images": _image_summary(manifest),
    }
    row.update(whitelist(manifest))
    row["pages"] = template_pages(template_id, root)
    return row

#: 一屏能装几个块。与 templates/_shared/manifest.js 的 columns 校验同一口径。
MAX_COLUMNS = 4

#: 逐模块配置（specs）里单条文本的上限。与 templates/_shared/manifest.js 的
#: MAX_TITLE（60）同口径 —— specs 的 unit / title 都是短文本。
MAX_SPEC_CHARS = 60

#: 逐模块配置认这两个字段。渲染端目前只消费 unit（primitives.js 的 unitOf），
#: title 一起带着是为了免于将来再加一次契约；多出来的字段一律丢。
SPEC_FIELDS = ("unit", "title")


def clip_specs(raw: object, blocks: List[str]) -> Dict[str, Dict[str, str]]:
    """把一屏的 specs 裁成 {块 id: {"unit": str, "title": str}}。

    这是 Python 侧**唯一一份**口径：_scene_row（manifest.layout → 编辑器）与
    plans.py 的 plan_pages（plan.pages → 落盘）都调它，所以模板声明的逐模块配置
    与用户存下来的逐模块配置不可能走样。前端镜像在 web/src/lib/plan.ts 的
    normalizeSpecs，改这里必须同时改那边。

    规则：

    * 只认 Mapping —— 数组 / 字符串 / None 一律当没写；
    * key 必须真的在这一屏的 blocks 里 —— 不在的丢掉（块被删了，配置自然失效）；
    * 每条只留 SPEC_FIELDS 里**非空字符串**的字段（收首尾空白），超过
      MAX_SPEC_CHARS 的截断；数字 / 布尔 / None 都不当字符串；
    * 一条裁完一个字段都不剩就**整条丢掉**。

    裁完什么都不剩就返回空 dict，调用方据此**不写**这个键 ——
    没有 specs 的老 plan / 老模板输出必须逐字节不变。

    放在 templates.py 而不是 plans.py，是因为 plans.py 已经 import 了本模块；
    反过来 import 会成环。两边共用这一份，比各写一份再对齐可靠。
    """

    if not isinstance(raw, Mapping):
        return {}
    allowed = set(blocks)
    out: Dict[str, Dict[str, str]] = {}
    for key, value in raw.items():
        block_id = str(key or "").strip()
        if not block_id or block_id not in allowed:
            continue
        if not isinstance(value, Mapping):
            continue
        entry: Dict[str, str] = {}
        for field in SPEC_FIELDS:
            text = value.get(field)
            if not isinstance(text, str):
                continue
            text = text.strip()
            if text:
                entry[field] = text[:MAX_SPEC_CHARS]
        if entry:
            out[block_id] = entry
    return out


def clip_spans(raw: object, blocks: List[str], columns: object) -> Dict[str, int]:
    """把一屏的 ``spans`` 裁成 {块 id: 跨几列}。

    与 ``clip_specs`` 同一个理由放在这儿：_scene_row（manifest.layout → 编辑器）
    与 plans.py 的 plan_pages（plan.pages → 落盘）必须用同一份口径，而 plans.py
    已经 import 本模块，反向会成环。前端镜像在 web/src/lib/plan.ts 的
    ``normalizeSpans``，改这里必须同时改那边。

    三条规矩：

    * 只认 Mapping —— 数组 / 字符串 / None 一律当没写；
    * key 必须真的在这一屏的 blocks 里 —— 不在的丢掉（块被删了，占比自然失效）；
    * 值必须是 int（**bool 不算**：Python 里 True 就是 1）且落在 1..columns。

    裁完什么都不剩就返回空 dict，调用方据此**不写**这个键 —— 没有 spans 的
    老 plan / 老模板输出必须逐字节不变。
    """

    if not isinstance(raw, Mapping):
        return {}
    allowed = set(blocks)
    limit = columns if isinstance(columns, int) and not isinstance(columns, bool) else 1
    out: Dict[str, int] = {}
    for key, value in raw.items():
        block_id = str(key or "").strip()
        if not block_id or block_id not in allowed:
            continue
        if not isinstance(value, int) or isinstance(value, bool):
            continue
        if value < 1 or value > limit:
            continue
        out[block_id] = value
    return out


def _scene_row(scene: Mapping[str, Any], index: int) -> Dict[str, Any]:
    """把 manifest 里的一屏裁成前端编辑器认的形状。

    只取画得出东西的字段：屏 id / 标签 / 标题 / 副题 / 图标 / 配色 / 权重 /
    列数 / 块清单 / 限额 / 占比 / 逐模块配置。manifest 里其余字段（比如模板自己
    塞的私有键）一律不透传 —— 编辑器不该看到它画不出来的东西。

    ``spans`` 是 PLAN-SELECT §2.2 的占比契约（屏内每块跨几列），与 ``specs``
    同样**可选**：manifest 没写就一个字节都不多。

    ``specs`` 是 PLAN-SELECT §2.3 的逐模块配置：`{ "<blockId>": {...} }`，
    由 ``clip_specs`` 裁形后交给前端编辑器，再经 plan 回到 ``engine.js`` 的
    ``scene.specs``。它是**可选**键，manifest 没写就一个字节都不多 ——
    老模板的形状不变。
    """

    blocks = [str(item) for item in scene.get("blocks") or [] if isinstance(item, str)]
    columns = scene.get("columns")
    limits = scene.get("limits") if isinstance(scene.get("limits"), dict) else {}
    row = {
        "id": str(scene.get("id") or ("scene-%d" % (index + 1))),
        "label": str(scene.get("label") or ""),
        "title": str(scene.get("title") or ""),
        "lede": str(scene.get("lede") or ""),
        "glyph": str(scene.get("glyph") or ""),
        "accent": str(scene.get("accent") or ""),
        "weight": int(scene["weight"]) if isinstance(scene.get("weight"), (int, float)) else 50,
        "columns": int(columns) if isinstance(columns, int) and 1 <= columns <= MAX_COLUMNS else 1,
        "blocks": blocks,
        "limits": {str(k): v for k, v in limits.items()},
    }
    #: 逐模块配置（§2.3）：走 clip_specs，与 plans.py 的 plan_pages 同一份口径 ——
    #: key 必须在这屏的 blocks 里、每条只留 unit/title 的非空字符串。裁空不落键。
    specs = clip_specs(scene.get("specs"), blocks)
    if specs:
        row["specs"] = specs
    #: 占比（§2.2）：同样走共用口径。列数不合法时按 1 列算 —— 那时 span 只能是 1，
    #: 等于没写，整键不落。
    spans = clip_spans(scene.get("spans"), blocks, row["columns"])
    if spans:
        row["spans"] = spans
    return row


def template_pages(template_id: object, root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """模板自己的分屏（manifest.layout）—— 模块化编辑器的初始页。

    §5.3 的编辑器是「左半屏模块库、右半屏成品页预览」：右半屏一开始就得是
    模板推荐的那一套，所以这里把 layout 按引擎认的形状交出去。
    """

    base = template_dir(template_id, root)
    manifest = read_manifest(base)
    layout = manifest.get("layout") if isinstance(manifest.get("layout"), list) else []
    return [
        _scene_row(scene, index)
        for index, scene in enumerate(layout)
        if isinstance(scene, Mapping)
    ]


def default_template(root: Optional[Path] = None) -> str:
    """没指定模板时用哪个：列表里第一个。一个都没有就抛，让接口层报 503。"""

    rows = list_templates(root)
    if not rows:
        raise TemplateError(
            "一个模板都没找到（模板目录里需要有 <id>/index.html 与 manifest.json）"
        )
    return str(rows[0]["id"])


# ------------------------------------------------------------------ 组装


def _swap(source: str, needle: str, payload: str) -> str:
    """把 needle 换成 payload，且要求 needle **恰好出现一次**。

    出现零次 = 模板被改过、锚点对不上，必须立刻报错而不是安静地少内联一段
    代码（那种失败只会在用户打开文件时表现为「某个块没渲染」）。
    出现两次以上 = 没法判断该换哪一处，同样报错。
    """

    at = source.find(needle)
    if at < 0:
        raise TemplateError("模板里找不到锚点: %s" % needle[:60])
    if source.find(needle, at + 1) >= 0:
        raise TemplateError("模板里锚点不唯一: %s" % needle[:60])
    return source[:at] + payload + source[at + len(needle):]


def _embed(value: object) -> str:
    """把一个 Python 对象变成能安全塞进 <script> 里的 JSON 字面量。

    三件事：
      1. </ 必须转成 <\\/ —— 否则数据里出现 "</script>" 会把页面当场截断
         （用户群名、文件名里真的可能带斜杠）。
      2. U+2028 / U+2029 是 JS 里的换行符，裸着出现在字符串字面量里会让整段
         脚本解析失败，转成 \\u2028 更稳。
      3. 不转义非 ASCII（ensure_ascii=False）：中文群名在内联后仍然是中文，
         否则一份报告会凭空胖出三分之一。
    """

    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("</", "<\\/")
    return text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _boot_block(manifest: Mapping[str, Any]) -> str:
    """单文件版的启动块：内联 manifest，并保持「手动启动」。

    必须保持 __REPORT_BOOT_MANUAL__ = true：engine.js 看到它就不会自己 boot，
    只剩模板的 app.js 会 boot 一次。若置 false，两份 boot 会渲染两遍封面。

    __REPORT_STANDALONE__ = true 告诉 engine.js：这是导出的单文件 HTML，可能被放到
    任何地方、后面没有本机后端。头像因此不能再拼 /api/avatar（会 404）：裸 uin 直接
    取腾讯接口，候选包里的 a0001.webp 则退成昵称首字占位。
    """

    return (
        "<script>\n"
        "  window.__REPORT_BOOT_MANUAL__ = true;\n"
        "  window.__REPORT_STANDALONE__ = true;\n"
        "  window.__REPORT_TEMPLATE__ = %s;\n"
        "</script>" % _embed(manifest)
    )


def _replace_boot_block(html: str, manifest: Mapping[str, Any]) -> str:
    """把 index.html 里那个设置 __REPORT_BOOT_MANUAL__ 的 <script> 块整块换掉。

    锚点用「标记名」而不是注释文本：注释会被模板作者顺手改，标记名是引擎的
    契约（engine.js 真的读它），改不动。
    """

    marker = "__REPORT_BOOT_MANUAL__"
    at = html.find(marker)
    if at < 0:
        raise TemplateError("模板里找不到 %s 启动块" % marker)
    start = html.rfind("<script>", 0, at)
    if start < 0:
        raise TemplateError("%s 不在任何 <script> 里" % marker)
    end = html.find("</script>", at)
    if end < 0:
        raise TemplateError("%s 所在的 <script> 没有闭合" % marker)
    return html[:start] + _boot_block(manifest) + html[end + len("</script>"):]


def render(
    template_id: object,
    data: Mapping[str, Any],
    *,
    plan: Optional[Mapping[str, Any]] = None,
    root: Optional[Path] = None,
) -> str:
    """把报告数据 + 模板拼成一份自包含 HTML（头像走 data URI，可 file:// 直开）。

    data 必须是**已经过隐私裁剪、已经套过 plan**的最终报告：模板只负责呈现，
    它不认得 privacy，也不该知道哪些昵称被换成了假名。
    """

    base = template_dir(template_id, root)
    try:
        html = (base / INDEX_NAME).read_text(encoding="utf-8")
        style = (base / STYLE_NAME).read_text(encoding="utf-8")
        app = (base / APP_NAME).read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateError("模板文件读不出来: %s" % exc) from exc
    manifest = read_manifest(base)

    html = _swap(
        html,
        '<link rel="stylesheet" href="./%s">' % STYLE_NAME,
        "<style>\n%s\n</style>" % style,
    )

    #: 共享层按 index.html 里的书写顺序内联（顺序即依赖，不能重排）
    for name in _SHARED_REF.findall(html):
        path = base.parent / SHARED_DIRNAME / name
        try:
            source = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise TemplateError("共享层缺文件: %s" % path) from exc
        html = _swap(
            html,
            '<script src="../_shared/%s"></script>' % name,
            "<script>\n%s\n</script>" % source,
        )

    html = _swap(
        html,
        '<script src="./data.js"></script>',
        "<script>\n  window.__REPORT_DATA__ = %s;\n</script>" % _embed(data),
    )
    html = _swap(
        html,
        '<script src="./plan.js"></script>',
        "<script>\n  window.__REPORT_PLAN__ = %s;\n</script>"
        % ("null" if plan is None else _embed(plan)),
    )
    html = _swap(html, '<script src="./%s"></script>' % APP_NAME, "<script>\n%s\n</script>" % app)
    html = _replace_boot_block(html, manifest)

    if _EXTERNAL_REF.search(html):
        leftover = _EXTERNAL_REF.search(html)
        raise TemplateError(
            "单文件版里还有外部引用没内联掉：%s" % (leftover.group(0) if leftover else "")
        )
    return html
