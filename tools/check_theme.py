# -*- coding: utf-8 -*-
"""主题合规校验（`docs/THEME-CONTRACT.md` §3 / §7）。

跑法：`python tools/check_theme.py templates/<id>`，不合规退出码 1。
不带参数时校验 `templates/` 下的全部主题。

**为什么是「跑一遍真解析器」而不是「照着规范再写一遍规则」**：
规范里每一条约束，布局引擎（`app/render/layout.py`）都已经实现了一遍——
模块档位、`uses` 池子、槽位数、组嵌套深度、过渡解析、默认版式是否可解析。
校验器再抄一遍，两边迟早会漂。所以这里只做一件事：

    把 manifest 当成「用户什么都没改」交给 build()，把 issues 原样报出来。

build() 是纯函数：给 manifest + items 就还一棵屏树 + 一串 issue，不碰磁盘、不起服务。
所以校验器不需要造报告、不需要真实数据。

另外查九件 build() 管不到的事（它按设计不管这些）：

1. 四件文件齐不齐（`index.html` / `style.css` / `app.js` / `manifest.json`）；
2. `index.html` 的五个注入锚点各出现**恰好一次**（后端 `_swap` 的硬要求）；
3. `_shared` 的三件按 util → primitives → stage 的依赖顺序引入，且 `stage.js` 在 `app.js` 之前；
4. 主题 id 与目录名一致、匹配 `^[a-z][a-z0-9-]{1,31}$`；
5. `theme` 的四个色值键（accent / accent2 / paper / ink）非空；
6. `name` ≤ 12 字、`tagline` ≤ 24 字（摘要卡片装得下）；
7. `options` 只允许七种类型，且 `select` 必须有 `choices`；
8. `data` 里的默认值必须能被 `values.sanitize` 认下（写了不认的键等于白写）；
9. 主题 JS 里零 `innerHTML`、且至少写过一次三个 `data-*` 属性（§3.8.1 的硬要求）。

第 9 条用文本扫描，不做 AST —— 这是**提示性**检查，不判 FAIL：JS 里拼字符串绕过
`innerHTML` 的写法扫不出来，真要靠 code review。
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.insights import registry  # noqa: E402
from app.render import layout as layout_module  # noqa: E402
from app.render import values as values_module  # noqa: E402

#: 主题 id 的形状（与 app/render/templates.py 的 TEMPLATE_ID_RE 一致）。
RE_ID = re.compile(r"^[a-z][a-z0-9-]{1,31}$")

#: 五件文件，缺一件主题就跑不起来。
REQUIRED_FILES = ("manifest.json", "index.html", "style.css", "app.js")

#: 后端 `_swap()` 认的四个锚点，每个必须**恰好出现一次**。
ANCHORS = (
    ('<link rel="stylesheet" href="./style.css">', "样式"),
    ('<script src="./data.js"></script>', "数据"),
    ('<script src="./layout.js"></script>', "屏树"),
    ('<script src="./app.js"></script>', "主题脚本"),
)

#: 启动块的标记，后端靠它定位。
BOOT_MARK = "__REPORT_BOOT_MANUAL__"

#: 共享层的依赖顺序。stage.js 依赖 util + primitives，所以必须排在它们之后。
SHARED_ORDER = ("util.js", "primitives.js", "stage.js")

#: manifest 的四个色值键。
COLOR_KEYS = ("accent", "accent2", "paper", "ink")

#: options 的七种类型（§3.5）。
OPTION_TYPES = ("text", "longtext", "number", "range", "bool", "select", "color")

#: 三个编辑器定位属性（§3.8.1）。
DATA_ATTRS = ("data-scene", "data-mod", "data-bg")


class Report:
    """一次校验的收集器。FAIL 让退出码变 1，WARN 只提示。"""

    def __init__(self) -> None:
        self.fail: List[str] = []
        self.warn: List[str] = []
        self.info: List[str] = []

    def f(self, rule: str, msg: str) -> None:
        self.fail.append("%-6s %s" % (rule, msg))

    def w(self, rule: str, msg: str) -> None:
        self.warn.append("%-6s %s" % (rule, msg))

    def i(self, rule: str, msg: str) -> None:
        self.info.append("%-6s %s" % (rule, msg))


# --------------------------------------------------------------------------
# 读文件
# --------------------------------------------------------------------------


def _read_text(path: str) -> str:
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _read_manifest(root: str, report: Report) -> Optional[Dict[str, Any]]:
    path = os.path.join(root, "manifest.json")
    if not os.path.isfile(path):
        report.f("A1", "缺 manifest.json")
        return None
    try:
        data = json.loads(_read_text(path))
    except Exception as err:
        report.f("A1", "manifest.json 不是合法 JSON：%s" % err)
        return None
    if not isinstance(data, dict):
        report.f("A1", "manifest.json 的顶层必须是对象")
        return None
    return data


# --------------------------------------------------------------------------
# 第 1–8 条：文件与清单的形状
# --------------------------------------------------------------------------


def check_files(root: str, report: Report) -> None:
    for name in REQUIRED_FILES:
        if not os.path.isfile(os.path.join(root, name)):
            report.f("A1", "缺 %s" % name)


def check_html(root: str, report: Report) -> None:
    path = os.path.join(root, "index.html")
    if not os.path.isfile(path):
        return                      # A1 已经报过，不重复
    html = _read_text(path)

    for anchor, label in ANCHORS:
        count = html.count(anchor)
        if count == 0:
            report.f("A2", "index.html 里找不到%s锚点：%s" % (label, anchor))
        elif count > 1:
            report.f("A2", "index.html 里%s锚点出现 %d 次（必须恰好一次）：%s" % (label, count, anchor))

    if BOOT_MARK not in html:
        report.f("A2", "index.html 里找不到启动块标记 %s" % BOOT_MARK)

    # 共享层的引入顺序
    found: List[Tuple[int, str]] = []
    for name in SHARED_ORDER:
        at = html.find("../_shared/" + name)
        if at >= 0:
            found.append((at, name))
        else:
            report.f("A3", "index.html 里没引入共享层 %s（三个都要：%s）" % (name, " / ".join(SHARED_ORDER)))
    ordered = [name for _, name in sorted(found)]
    if ordered and ordered != [n for n in SHARED_ORDER if n in ordered]:
        report.f("A3", "共享层的引入顺序不对，现在是 %s，应当是 %s" % (" → ".join(ordered), " → ".join(SHARED_ORDER)))

    app_at = html.find('src="./app.js"')
    stage_at = html.find("../_shared/stage.js")
    if app_at >= 0 and stage_at >= 0 and app_at < stage_at:
        report.f("A3", "app.js 必须排在 stage.js 之后 —— stage 一加载就把 QQ_STAGE 挂上，反了主题拿不到舞台")

    # 残留的外链（后端 render() 会兜底检查，这里提前报）
    external = re.findall(r'<script\s[^>]*\bsrc=|<link\b[^>]*\bhref=', html)
    expected = 4 + sum(1 for _ in re.finditer(r'<script src="\.\./_shared/', html))
    if len(external) != expected:
        report.w(
            "A4",
            "index.html 里有 %d 处外链，按四个锚点 + 共享层数量应当是 %d 处；"
            "多出来的是主题自己引的外部资源，单文件导出时会把它剔掉" % (len(external), expected),
        )


def check_top(manifest: Dict[str, Any], dirname: str, report: Report) -> None:
    theme_id = manifest.get("id")
    if not isinstance(theme_id, str) or not RE_ID.match(theme_id):
        report.f("A5", "id %r 不匹配 ^[a-z][a-z0-9-]{1,31}$" % (theme_id,))
    elif theme_id != dirname:
        report.f("A5", "id %r 与目录名 %r 不一致（加载器按目录名找，这里写错会被静默跳过）" % (theme_id, dirname))

    standard = manifest.get("standard")
    if standard not in (1, "1"):
        report.f("A5", "standard 必须是 1，现在是 %r" % (standard,))

    for key, cap in (("name", 12), ("tagline", 24)):
        value = manifest.get(key)
        if not isinstance(value, str) or not value.strip():
            report.f("A6", "%s 不能为空" % key)
        elif len(value) > cap:
            report.f("A6", "%s 超过 %d 字（现在 %d 字）：%r" % (key, cap, len(value), value))

    theme = manifest.get("theme")
    if not isinstance(theme, dict):
        report.f("A7", "theme 必须是对象")
    else:
        for key in COLOR_KEYS:
            value = theme.get(key)
            if not isinstance(value, str) or not value.strip():
                report.f("A7", "theme.%s 必须是非空色值字符串" % key)


def check_options(manifest: Dict[str, Any], report: Report) -> None:
    for group, table in (("modules", manifest.get("modules")), ("backgrounds", manifest.get("backgrounds"))):
        if not isinstance(table, dict):
            continue
        for name, definition in table.items():
            if not isinstance(definition, dict):
                continue
            options = definition.get("options")
            if options is None:
                continue
            if not isinstance(options, dict):
                report.f("A8", "%s.%s 的 options 必须是对象" % (group, name))
                continue
            for key, spec in options.items():
                where = "%s.%s.options.%s" % (group, name, key)
                if not isinstance(spec, dict):
                    report.f("A8", "%s 必须是对象" % where)
                    continue
                kind = spec.get("type")
                if kind not in OPTION_TYPES:
                    report.f("A8", "%s 的 type %r 不在七种之内（%s）" % (where, kind, " / ".join(OPTION_TYPES)))
                if "default" not in spec:
                    report.f("A8", "%s 缺 default（必填）" % where)
                if not spec.get("label"):
                    report.f("A8", "%s 缺 label（编辑器靠它显示）" % where)
                if kind == "select":
                    choices = spec.get("choices")
                    if not isinstance(choices, list) or not choices:
                        report.f("A8", "%s 是 select，必须有非空 choices" % where)
                if kind in ("number", "range"):
                    for bound in ("min", "max"):
                        if bound in spec and not isinstance(spec[bound], (int, float)):
                            report.f("A8", "%s 的 %s 必须是数" % (where, bound))


def check_data(manifest: Dict[str, Any], report: Report) -> None:
    """模块声明的 data 默认值必须过得了 values.sanitize（写了不认的键等于白写）。"""

    for group, table in (("modules", manifest.get("modules")), ("backgrounds", manifest.get("backgrounds"))):
        if not isinstance(table, dict):
            continue
        for name, definition in table.items():
            if not isinstance(definition, dict):
                continue
            raw = definition.get("data")
            if raw is None:
                continue
            if not isinstance(raw, dict):
                report.f("A9", "%s.%s 的 data 必须是对象" % (group, name))
                continue
            kept = values_module.sanitize(raw)
            dropped = [key for key in raw if key not in kept]
            if dropped:
                report.f(
                    "A9",
                    "%s.%s 的 data 里有认不出的键：%s（只认 unit / note / limit / drop / rename）"
                    % (group, name, ", ".join(sorted(dropped))),
                )


# --------------------------------------------------------------------------
# 第 9 条：主题 JS 的静态扫描（提示性）
# --------------------------------------------------------------------------


def check_js(root: str, report: Report) -> None:
    path = os.path.join(root, "app.js")
    if not os.path.isfile(path):
        return
    js = _read_text(path)

    if "innerHTML" in js:
        report.f("A10", "app.js 里出现 innerHTML —— 群名/昵称/梗文本全是用户原话，拼进 HTML 就是 XSS")

    for attr in DATA_ATTRS:
        if attr not in js:
            if attr == "data-bg":
                report.w("A11", "%s 没出现：如果这份主题有二分/三分背景，换背景与删整屏在编辑器里做不了" % attr)
            else:
                report.f("A11", "%s 没出现：编辑器靠它定位，缺了对应位置点不开（§3.8.1）" % attr)


# --------------------------------------------------------------------------
# 主校验：跑一遍真解析器
# --------------------------------------------------------------------------


def wanted_sources(manifest: Dict[str, Any]) -> List[str]:
    """清单里所有模块声明的 uses 摊平后的去重清单（prim:<原语> 前缀去掉）。"""

    seen: List[str] = []
    for group in ("modules", "backgrounds"):
        table = manifest.get(group)
        if not isinstance(table, dict):
            continue
        for definition in table.values():
            if not isinstance(definition, dict):
                continue
            for name in definition.get("uses") or []:
                if not isinstance(name, str):
                    continue
                if name.startswith("prim:"):
                    name = name[len("prim:"):]
                if name and name not in seen:
                    seen.append(name)
    return seen


def build_items(manifest: Dict[str, Any], report: Report) -> Dict[str, Any]:
    """给清单里每一个 uses 造一条假数据，让 build() 解析得动。

    早期这里图省事造了 12 个「每个原语一项」的假数据（check.rank 之类），
    结果 ring 的 34 个具体项 id 全部「数据里没有这一项」，34 条 FAIL 全是假的。
    所以现在按清单自己的 uses 收集 id，再从注册表查真实原语 —— 顺带就能查出
    清单里写错的分析项 id（A14）。
    """

    prims = set(registry.PRIMITIVES)
    items: Dict[str, Any] = {}
    order: List[str] = []

    for item_id in wanted_sources(manifest):
        declared = registry.ITEM_BY_ID.get(item_id)
        if declared is not None and declared.prim in prims:
            prim = declared.prim
        elif item_id in prims:
            # uses 里的 "prim:rank" 已被去掉前缀，就是原语名本身
            prim = item_id
        else:
            report.w("A14", "uses 里的「%s」不是注册表里的分析项 id，只能按原语名猜" % item_id)
            continue
        items[item_id] = {"id": item_id, "prim": prim, "payload": {"prim": prim}}
        order.append(item_id)

    if not items:
        # 清单没声明任何 uses（纯装饰主题）时，给一组兜底数据让默认版式仍能解析。
        for prim in sorted(prims):
            item_id = "check." + prim
            items[item_id] = {"id": item_id, "prim": prim, "payload": {"prim": prim}}
            order.append(item_id)

    return {"items": items, "order": order}


def check_layout(manifest: Dict[str, Any], report: Report) -> None:
    fixture = build_items(manifest, report)
    try:
        result = layout_module.build(manifest, None, fixture["items"], fixture["order"])
    except layout_module.LayoutError as err:
        report.f("A12", "版式解析不出来：%s" % err)
        return
    except Exception as err:                    # 解析器崩了本身就是缺陷
        report.f("A12", "版式解析炸了（%s）：%s" % (type(err).__name__, err))
        return

    scenes = result.get("scenes") or []
    if not scenes:
        report.f("A12", "默认版式一屏都解析不出来")
        return
    report.i("A12", "默认版式解析出 %d 屏" % len(scenes))

    for issue in result.get("issues") or []:
        where = issue.get("where") or "?"
        code = issue.get("code") or "?"
        message = issue.get("message") or ""
        # 数据源类 issue 可能是假数据不合形状造成的，降级为 WARN
        if code in ("source", "background", "slots", "group", "depth", "tier"):
            report.f("A12", "[%s] %s" % (where, message))
        else:
            report.w("A12", "[%s] %s" % (where, message))

    # 过渡名必须在 transitions 表里
    table = manifest.get("transitions")
    known = set(table.keys()) if isinstance(table, dict) else set()
    fallback = layout_module.default_transition(manifest)
    for scene in scenes:
        name = scene.get("transition") or ""
        if name and name != fallback and known and name not in known:
            report.f("A13", "屏 %s 用的过渡 %r 不在 transitions 表里（有：%s）" % (scene.get("id"), name, ", ".join(sorted(known))))
        gname = scene.get("groupTransition") or ""
        if gname and known and gname not in known:
            report.f("A13", "屏 %s 的组过渡 %r 不在 transitions 表里" % (scene.get("id"), gname))


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------


def check_one(root: str) -> Tuple[int, int]:
    dirname = os.path.basename(os.path.normpath(root))
    report = Report()

    check_files(root, report)
    check_html(root, report)
    check_js(root, report)

    manifest = _read_manifest(root, report)
    if manifest is not None:
        check_top(manifest, dirname, report)
        check_options(manifest, report)
        check_data(manifest, report)
        check_layout(manifest, report)

    print("")
    print("== %s ==" % dirname)
    for line in report.fail:
        print("  FAIL " + line)
    for line in report.warn:
        print("  WARN " + line)
    if not report.fail and not report.warn:
        print("  OK —— 全部通过")
    elif not report.fail:
        print("  OK —— 没有 FAIL，%d 条提示" % len(report.warn))
    for line in report.info:              # 读数放最后，不打断结论
        print("       %s" % line)
    return len(report.fail), len(report.warn)


def main(argv: List[str]) -> int:
    targets = argv[1:]
    if not targets:
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")
        targets = sorted(
            os.path.join(base, name)
            for name in (os.listdir(base) if os.path.isdir(base) else [])
            if not name.startswith(("_", ".")) and os.path.isdir(os.path.join(base, name))
        )
    if not targets:
        print("没找到任何主题目录")
        return 1

    total_fail = 0
    total_warn = 0
    for root in targets:
        fails, warns = check_one(root)
        total_fail += fails
        total_warn += warns

    print("")
    if total_fail:
        print("不合规：%d 条 FAIL / %d 条提示（共 %d 份主题）" % (total_fail, total_warn, len(targets)))
        return 1
    print("全部通过：%d 份主题，%d 条提示" % (len(targets), total_warn))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
