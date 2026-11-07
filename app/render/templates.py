# -*- coding: utf-8 -*-
"""模板渲染：把「报告 JSON + 解析好的版式 + 主题目录」拼成一份可离线打开的单文件 HTML。

为什么由后端拼，而不是让浏览器拼
--------------------------------
主题是纯静态的（index.html + style.css + 若干 js + manifest.json）。用户点导出
时如果让前端去 fetch 五六个脚本再拼字符串，任何一次 fetch 失败都会变成一个
「只有半份内容」的 HTML —— 而半份 HTML 打开是白屏，用户根本不知道断在哪。
后端拼是一次确定性的字符串替换：读不到主题就直接报错，绝不会写出一个看起来
正常其实是空壳的文件。而且 data/exports 本来就是后端写的（见 exports.py 的
模块注释：浏览器落盘在受限环境里会被拒）。

版式为什么也在后端解析
----------------------
屏树（哪一屏、什么档位、背景模块开几个槽、每个槽放哪个模块、这个模块画哪一项、
过渡动画用哪个）由 layout.py 解析完再内联进页面。前端不再写第二份解析器 ——
两份解析器一定会漂，以前 specs / spans / plan_pages 三份镜像就是这么坏的。

为什么用「锚点替换」而不是模板引擎
---------------------------------
主题里的锚点是固定的六类：样式表 link、共享层 script、数据 script、
版式 script、主题脚本 script、以及一个设置 __REPORT_BOOT_MANUAL__ 的 script 块。

这里按「锚点存在且唯一」做字符串替换（indexOf + 切片），不用 replace()：
payload 是 JSON，里面会出现替换模式字符，正则替换会吃它们 —— 仓库里已经因为
这件事踩过一次坑。所以这里一律切片拼接。

单文件版与网页版的唯一差别
-------------------------
网页版 manifest.json 走 XHR；单文件版内联成 window.__REPORT_TEMPLATE__，并把
__REPORT_BOOT_MANUAL__ 保持为 true，只让主题自己的 app.js 启动一次 —— 否则
舞台的自动 boot 与 app.js 的 boot 会各渲染一遍，屏幕上出现两份封面。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

#: 主题 id 的形状。它会被拼进文件路径，必须比任何用户输入都严格。
TEMPLATE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

#: 主题根目录的名字（与 web/dist 同级，由打包脚本拷到 exe 旁边）。
TEMPLATES_DIRNAME = "templates"

#: 主题目录里的固定文件名。
INDEX_NAME = "index.html"
STYLE_NAME = "style.css"
APP_NAME = "app.js"
MANIFEST_NAME = "manifest.json"
SHARED_DIRNAME = "_shared"

#: index.html 里必须原样出现的四个锚点。共享层按**出现顺序**收集，不排序。
STYLE_ANCHOR = '<link rel="stylesheet" href="./style.css">'
DATA_ANCHOR = '<script src="./data.js"></script>'
LAYOUT_ANCHOR = '<script src="./layout.js"></script>'
APP_ANCHOR = '<script src="./app.js"></script>'

#: 共享层的引用形状。主题只能引 ../_shared/ 下的文件 —— 引外部 URL 会在最后
#: 的外链兜底检查里被拒（单文件拷出去就散架）。
_SHARED_REF = re.compile(r'<script src="\.\./_shared/([A-Za-z0-9_.-]+\.js)"></script>')

#: 组装完之后还残留这些，说明有一处锚点没换掉 —— 单文件打开会是半截页面。
_EXTERNAL_REF = re.compile(r'<script\s[^>]*\bsrc=|<link\b[^>]*\bhref=')

#: 启动块的标记名。按它定位整块 script 并替换。
_BOOT_MARK = "__REPORT_BOOT_MANUAL__"


class TemplateError(Exception):
    """主题缺失、损坏或锚点对不上。接口层把它翻成 503 / 500。"""


# ------------------------------------------------------------------ 定位


def template_root() -> Path:
    """主题根目录：打包后是 exe 同级的 templates/，源码运行时是仓库的 templates/。

    刻意与 web/dist 同一种摆法（见 tools/build.py 的模块注释）：PyInstaller 6.x
    的 onedir 会把 --add-data 塞进 _internal/，而 program_dir() 返回的是 exe
    目录，所以数据目录一律由构建脚本额外拷一份到 exe 同级。
    """

    from ..infra import paths as paths_module

    return paths_module.program_dir() / TEMPLATES_DIRNAME


def template_dir(template_id: object, root: Optional[Path] = None) -> Path:
    """把主题 id 变成一个目录，并确认它仍在主题根目录之内。"""

    name = str(template_id or "")
    if not TEMPLATE_ID_RE.match(name):
        raise TemplateError("没有这个主题: %s" % name)
    base = Path(root or template_root())
    target = base / name
    try:
        resolved = target.resolve()
        root_resolved = base.resolve()
    except OSError as exc:  # pragma: no cover - 极端文件系统错误
        raise TemplateError("主题目录读不出来: %s" % name) from exc
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise TemplateError("没有这个主题: %s" % name)
    if not (resolved / INDEX_NAME).is_file():
        raise TemplateError("主题 %s 缺 %s" % (name, INDEX_NAME))
    return target


# ------------------------------------------------------------------ 清单


def read_manifest(base: Path) -> Dict[str, Any]:
    """读 manifest.json。坏 JSON 与缺文件都算主题损坏，不吞。"""

    path = base / MANIFEST_NAME
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateError("主题缺 %s：%s" % (MANIFEST_NAME, path)) from exc
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TemplateError("%s 不是合法 JSON：%s" % (MANIFEST_NAME, exc)) from exc
    if not isinstance(manifest, dict):
        raise TemplateError("%s 必须是一个 JSON 对象" % MANIFEST_NAME)
    return manifest


def _theme_colors(manifest: Mapping[str, Any]) -> Dict[str, str]:
    """前端选主题时只认这两个色 —— 有就用，没有就是空串。"""

    theme = manifest.get("theme")
    theme = theme if isinstance(theme, Mapping) else {}
    return {
        "accent": str(theme.get("accent") or ""),
        "accent2": str(theme.get("accent2") or ""),
    }


def count_scenes(manifest: Mapping[str, Any]) -> int:
    """默认版式一共几屏。只数结构，不解析数据 —— 主题没有任何数据时也是这个数。

    屏的定义（THEME-CONTRACT 第 1 节）：一个 full 内容模块就是一屏；一个背景模块
    （half 开两槽 / third 开三槽）也是一屏。子组原地展开，不额外占屏。

    只读结构不读数据，所以这里不需要 items —— 主题列表页要显示的「屏数」
    在报告还没生成时也得有值。
    """

    groups = manifest.get("groups")
    if not isinstance(groups, Mapping):
        return 0
    layout = manifest.get("layout")
    root = groups.get(str(layout or ""))
    if not isinstance(root, Mapping):
        return 0
    seen: set = set()

    def walk(group_id: str, depth: int) -> int:
        if depth > 8 or group_id in seen:
            return 0
        seen.add(group_id)
        group = groups.get(group_id)
        if not isinstance(group, Mapping):
            return 0
        items = group.get("items")
        if not isinstance(items, list):
            return 0
        total = 0
        for item in items:
            if not isinstance(item, Mapping):
                continue
            child = item.get("group")
            if isinstance(child, str) and child:
                total += walk(child, depth + 1)
            else:
                total += 1
        return total

    return walk(str(layout), 0)


def _module_row(module_id: str, spec: Any) -> Dict[str, Any]:
    """一个内容模块在素材库里的样子：档位 + 能承接哪些分析项 + 自定义选项。"""

    spec = spec if isinstance(spec, Mapping) else {}
    uses = spec.get("uses")
    uses = [str(name) for name in uses if isinstance(name, str)] if isinstance(uses, list) else []
    options = spec.get("options")
    options = options if isinstance(options, Mapping) else {}
    data = spec.get("data")
    data = data if isinstance(data, Mapping) else {}
    return {
        "id": module_id,
        "tier": str(spec.get("tier") or ""),
        "label": str(spec.get("label") or ""),
        "uses": uses,
        "options": {
            str(key): dict(value)
            for key, value in options.items()
            if isinstance(value, Mapping)
        },
        "data": {str(key): value for key, value in data.items()},
    }


def _background_row(background_id: str, spec: Any) -> Dict[str, Any]:
    """一个背景模块：档位决定它开几个槽，没有别的门面字段。"""

    spec = spec if isinstance(spec, Mapping) else {}
    return {
        "id": background_id,
        "tier": str(spec.get("tier") or ""),
        "label": str(spec.get("label") or ""),
    }


def _group_row(group_id: str, spec: Any) -> Dict[str, Any]:
    """一个模块组：它自己的过渡、以及是否允许编辑器改组过渡。"""

    spec = spec if isinstance(spec, Mapping) else {}
    return {
        "id": group_id,
        "transition": str(spec.get("transition") or ""),
        "transitionOptions": bool(spec.get("transitionOptions")),
    }


def _facade(template_id: str, manifest: Mapping[str, Any]) -> Dict[str, Any]:
    """一份主题的门面字段。列表与详情共用，免得两处漂。"""

    modules = manifest.get("modules")
    modules = modules if isinstance(modules, Mapping) else {}
    backgrounds = manifest.get("backgrounds")
    backgrounds = backgrounds if isinstance(backgrounds, Mapping) else {}
    groups = manifest.get("groups")
    groups = groups if isinstance(groups, Mapping) else {}
    row: Dict[str, Any] = {
        "id": template_id,
        "name": str(manifest.get("name") or template_id),
        #: 是不是默认主题。前端拿它把「内置」那一个标出来，缺省 False。
        "default": bool(manifest.get("default")),
        "tagline": str(manifest.get("tagline") or ""),
        "version": str(manifest.get("version") or ""),
        "standard": str(manifest.get("standard") or ""),
        "scenes": count_scenes(manifest),
        "modules": len(modules),
        "backgrounds": len(backgrounds),
        "groups": len(groups),
    }
    row.update(_theme_colors(manifest))
    return row


def list_templates(root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """列出可用的主题（默认主题排第一，其余按目录名排序）。

    只读 manifest 的几个门面字段：前端用它们画「选主题」的下拉，不该为了这
    件事把整份版式全传过去。读不出 manifest 的目录直接跳过 —— 一个坏主题
    不该让整个主题列表 500。

    **默认主题由清单自己声明**（manifest 里写 ``"default": true``），不靠目录名
    排序撞。撞字母序是很脆的约定：后装的主题只要名字靠前就会悄悄变成默认，
    用户的报告一夜之间换了长相，而没有任何一处代码或配置表达过这个意图。
    声明了多个就把它们按名字排在前面，第一个仍是 ``default_template``。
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
        rows.append(_facade(entry.name, manifest))
    #: 默认主题排第一，其余按目录名。reverse=True 是为了让 True 排在 False 前面：
    #: 这里用同一趟排序，不先分桶再拼 —— 两趟拼会丢掉同档内的名字序。
    rows.sort(key=lambda row: (not row.get("default"), str(row.get("id") or "")))
    return rows


def template_detail(template_id: object, root: Optional[Path] = None) -> Dict[str, Any]:
    """单个主题的门面字段 + 素材库（模块 / 背景 / 模块组 / 过渡名）。

    编辑器用它画左栏「素材库」。这里**不解析版式** —— 版式要靠数据才能解析
    （哪个模块画哪一项、有没有这一项的数据），那是 layout.build 的事，
    由预览接口按需算。
    """

    base = template_dir(template_id, root)
    manifest = read_manifest(base)
    row = _facade(str(template_id), manifest)

    modules = manifest.get("modules")
    modules = modules if isinstance(modules, Mapping) else {}
    backgrounds = manifest.get("backgrounds")
    backgrounds = backgrounds if isinstance(backgrounds, Mapping) else {}
    groups = manifest.get("groups")
    groups = groups if isinstance(groups, Mapping) else {}
    transitions = manifest.get("transitions")
    transitions = transitions if isinstance(transitions, Mapping) else {}

    row["catalog"] = {
        "modules": [_module_row(str(key), value) for key, value in modules.items()],
        "backgrounds": [
            _background_row(str(key), value) for key, value in backgrounds.items()
        ],
        "groups": [_group_row(str(key), value) for key, value in groups.items()],
        "transitions": [str(key) for key in transitions.keys()],
        "defaultTransition": str(manifest.get("defaultTransition") or ""),
        "layout": str(manifest.get("layout") or ""),
    }
    return row


def default_template(root: Optional[Path] = None) -> str:
    """没指定主题时用哪个：列表里第一个。一个都没有就抛，让接口层报 503。"""

    rows = list_templates(root)
    if not rows:
        raise TemplateError(
            "一个主题都没找到（主题目录里需要有 <id>/index.html 与 manifest.json）"
        )
    return str(rows[0]["id"])


# ------------------------------------------------------------------ 组装


def _swap(source: str, needle: str, payload: str) -> str:
    """把 needle 换成 payload，且要求 needle **恰好出现一次**。

    出现零次 = 主题被改过、锚点对不上，必须立刻报错而不是安静地少内联一段
    代码（那种失败只会在用户打开文件时表现为「某个块没渲染」）。
    出现两次以上 = 没法判断该换哪一处，同样报错。
    """

    at = source.find(needle)
    if at < 0:
        raise TemplateError("主题里找不到锚点: %s" % needle)
    if source.find(needle, at + 1) >= 0:
        raise TemplateError("主题里锚点不唯一: %s" % needle)
    return source[:at] + payload + source[at + len(needle):]


def _embed(value: Any) -> str:
    """把任意 JSON 值塞进 script 标签里而不破坏标签。

    两个必须挡的东西：

    * 字符串里的 </script> 会提前结束脚本块 —— 把 </ 转义成 <\\/；
    * U+2028 / U+2029 在 JS 字符串字面量里是非法的行终止符（JSON 允许），
      不转义会让整段脚本语法错误。

    ensure_ascii=False 是为了让中文在源码里可读 —— 排查问题时省一步解码。
    """

    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("</", "<\\/")
    return text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _boot_block(manifest: Mapping[str, Any]) -> str:
    """启动块的正文。

    __REPORT_BOOT_MANUAL__ = true 是硬约定：舞台看到它为 true 就不会自动 boot，
    由主题自己的 app.js 调 QQ_STAGE.start() 一次。为 false 时舞台自动 boot、
    app.js 再 boot 一次 —— 屏幕上会出现两份封面。
    """

    return (
        "<script>\n"
        "window.__REPORT_BOOT_MANUAL__ = true;\n"
        "window.__REPORT_STANDALONE__ = true;\n"
        "window.__REPORT_TEMPLATE__ = %s;\n"
        "</script>" % _embed(dict(manifest))
    )


def _replace_boot_block(html: str, manifest: Mapping[str, Any]) -> str:
    """把主题里那个占位启动块整块换成真的启动块。

    定位方式是按标记名找：先找到 __REPORT_BOOT_MANUAL__ 出现的位置，再从那里
    向左找最近的 script 开标签、向右找最近的收尾标签。这样主题的 index.html
    里写什么占位内容都不影响。
    """

    at = html.find(_BOOT_MARK)
    if at < 0:
        raise TemplateError("主题的 index.html 里没有启动块（缺 %s）" % _BOOT_MARK)
    head = html.rfind("<script>", 0, at)
    if head < 0:
        raise TemplateError("启动块不在 <script> 里")
    tail = html.find("</script>", at)
    if tail < 0:
        raise TemplateError("启动块没有收尾标签")
    return html[:head] + _boot_block(manifest) + html[tail + len("</script>"):]


def _inline_shared(html: str, base: Path) -> str:
    """按 index.html 里的**出现顺序**把共享层逐个内联。

    顺序即依赖：舞台必须在主题的 app.js 之前加载完。所以这里照抄出现顺序，
    不排序。**同一份共享层只允许被引一次** —— 每替换一个就把那一行标签换掉，
    所以引两次时第二次再也找不到那行标签，_swap 会抛「锚点不存在」。
    同一份被引两次本来就是主题写错了：脚本会执行两遍，注册表被覆盖第二次。
    """

    shared_dir = base.parent / SHARED_DIRNAME
    for name in _SHARED_REF.findall(html):
        path = shared_dir / name
        try:
            code = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise TemplateError("主题引用了不存在的共享层文件：%s" % name) from exc
        html = _swap(
            html,
            '<script src="../_shared/%s"></script>' % name,
            "<script>\n%s\n</script>" % code,
        )
    return html


def render(
    template_id: object,
    data: Mapping[str, Any],
    layout: Mapping[str, Any],
    root: Optional[Path] = None,
) -> str:
    """把一份报告 + 一棵解析好的版式树，渲染成一个自包含的 HTML 字符串。

    layout 是 layout.build() 的返回值（含 scenes / issues / transition）。
    **必须由调用方算好**：同一个主题、同一份数据，「默认版式」与「用户自定义
    版式」算出来的屏树不同，渲染层不该重新猜一遍。

    依次做六件事：换样式 → 内联共享层 → 内联数据 → 内联版式 → 内联主题脚本 →
    换启动块。最后兜底检查有没有漏掉的外部引用。
    """

    base = template_dir(template_id, root)
    manifest = read_manifest(base)

    try:
        html = (base / INDEX_NAME).read_text(encoding="utf-8")
        style = (base / STYLE_NAME).read_text(encoding="utf-8")
        app = (base / APP_NAME).read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateError("主题文件读不出来: %s" % exc) from exc

    html = _swap(html, STYLE_ANCHOR, "<style>\n%s\n</style>" % style)
    html = _inline_shared(html, base)
    html = _swap(
        html, DATA_ANCHOR,
        "<script>\nwindow.__REPORT_DATA__ = %s;\n</script>" % _embed(dict(data)),
    )
    html = _swap(
        html, LAYOUT_ANCHOR,
        "<script>\nwindow.__REPORT_LAYOUT__ = %s;\n</script>" % _embed(dict(layout)),
    )
    html = _swap(html, APP_ANCHOR, "<script>\n%s\n</script>" % app)
    html = _replace_boot_block(html, manifest)

    leftover = _EXTERNAL_REF.search(html)
    if leftover:
        raise TemplateError("单文件版里还有外部引用没内联掉：%s" % leftover.group(0))
    return html
