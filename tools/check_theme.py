# -*- coding: utf-8 -*-
"""主题合规校验（契约真相：`docs/CONTRACT-MOTION-V4.md`，字段名以它为准）。

跑法：

    python tools/check_theme.py                 # 校验 templates/ 下的全部主题
    python tools/check_theme.py templates/ring  # 只校验一份

不合规退出码 1；WARN 只提示，不影响退出码。

## 为什么整体重写

旧版只认旧运行时（`transitions` 数组、`uses` 池子、`backgrounds`），规则码 A1–A14
全部针对已经被删掉的东西。实测它对契约 v4 关键字段的检查次数：`defaultPlan` 0 次、
`assets` 0 次、`accepts` 1 次、`inputs` 1 次 —— 也就是说它跑出「全部通过」并不能
证明主题符合新标准，而这正是要修的核心问题。

最要命的是 `motions`：旧实现把数组静默当成空字典，作者照旧标准里的数组示例写，
动画会全部消失且没有任何提示。所以这里的第一条规则（M1）就是「`motions` 必须是
对象」，数组 / 字符串 / null 一律 FAIL。

## 两类检查

1. **跑一遍真解析器**（P2/P3/P4）：把清单当成「用户什么都没改」交给
   `layout.build()`，把它的 issues 原样报出来，再校验每屏的 `motion` 与
   `groupBoundary`。布局引擎已经实现了一遍模块档位、槽位数、组嵌套、动效解析，
   校验器再抄一遍，两边迟早会漂。`build()` 是纯函数：不碰磁盘、不起服务。
2. **静态检查**（T / M / G / S / D / X / A）：`build()` 按设计不管的文件与源码约定
   —— 文件是否齐全、HTML 注入锚点、共享层加载顺序、清单各字段的形状，以及
   **废止字段出现即报错**。

## 规则码

| 码 | 查什么 |
|---|---|
| T1 | `manifest.json` 存在（入口 / 样式 / 脚本的真实文件名由 `entry` 决定，逐个查存在性） |
| T2 | manifest.json 是合法 JSON 对象 |
| T3 | `id` 形状合法且与目录名一致 |
| T4 | `formatVersion` 是整数 `1` |
| T5 | `page` 只声明 `width` / `height`，且都是正数 |
| T6 | `name` / `version` / `description` 非空且不超长 |
| T7 | `theme` 四个色值键非空 |
| T8 | `entry` 声明（document / styles / scripts），且声明的每份文件都存在 |
| T9 | `assets` 声明（数组、id 唯一、路径在包内、文件存在、单件不超 8 MB） |
| M1 | `motions` 必须存在、必须是对象、键与值都是非空字符串 |
| M2 | `motions` 至少有一条映射到 `"none"`（`defaultMotion` 的兜底） |
| M3 | `defaultMotion` 必须存在且是 `motions` 的键 |
| M4 | 根级 `motion.driver` 只认 `"scroll"` / `"theme"`，且只允许这一个键 |
| G1 | `groups` 结构（对象、`kind: "group"`、`items` 非空数组） |
| G2 | `groups.*.motion` 的形状与取值（简写或 `{name, sequence, params}`） |
| G3 | 组引用不悬空、不成环 |
| S1 | `slotModules` 结构（`tier` 只 half/third、`renderer` 非空） |
| S2 | `slots` 是非空字符串数组、无重复、无空串 |
| S3 | 槽数与档位匹配（half 恰 2、third 恰 3） |
| D1 | `modules` 结构 |
| D2 | `kind` 只允许 `template` / `compatible` |
| D3 | `template` 的 `inputs`（装饰型例外，见下方缺口 1） |
| D4 | `compatible` 的 `accepts` 非空且不悬空 |
| D5 | `tier` 必填且只允许 full/half/third |
| D6 | `renderer` 必填且非空 |
| D7 | `options` 形状（七种类型、`select` 必有 `choices`、`default` / `label` 必填） |
| D8 | `data` 里的默认值必须能被 `values.sanitize` 认下 |
| D9 | `inputs` 的别名与值（值必须是注册表里的分析项 id） |
| P1 | `defaultPlan` / `groups.*.items` 的节点结构（kind、引用、`contents` 槽位） |
| P2 | `layout.build()` 能解析出屏 |
| P3 | `build()` 报出的 issues 逐条上报 |
| P4 | 每屏的 `motion`（name / css / params）与 `groupBoundary` 符合契约 §1.4 |
| X1 | 根级废止字段：`transitions` / `defaultTransition` / `uses` / `backgrounds` |
| X2 | `groups.*` 废止字段：`transition` / `transitionOptions` |
| X3 | `modules.*` / `slotModules.*` 废止字段：`uses` |
| X4 | `defaultPlan` 与 `groups.*.items` 节点里的 `transition` / `transitionOptions` |
| A1 | HTML 四件注入锚点各出现恰好一次 + 启动块标记 |
| A2 | 共享层三件齐全、按 util → primitives → stage 加载，且 renderers.js 在后 |
| A3 | 外链数量与锚点数一致（WARN） |
| A4 | `renderers.js` 零 `innerHTML`，且写过 `data-scene` / `data-mod` / `data-bg` |
| A5 | `data-share` 的 key 静态唯一（硬编码字面量重复即 FAIL） |

## 契约缺口（校验器已知、契约本身没写全的地方）

1. ~~装饰型 template 模块没有正式写法~~ —— **已收口**（契约 §1.6）：`kind == "template"`
   且 `inputs` 为空或缺失即装饰型；装饰型**必须**至少声明一个 `options`，且若同时写了
   `"decorative": true` 又给非空 `inputs` 属自相矛盾要报错。D3 按这条判。
2. **`data-share` 的屏内唯一性只能部分静态判定。** stage 的 `measureShared(key)`
   在运行时按 DOM 里 `data-share` 的 key 配对；key 若由渲染器按实例拼出来，静态文本
   看不出两个实例会不会撞。校验器查两件可判定的：**硬编码字面量 key 在同一文件
   里重复**（必然撞，FAIL），以及 **CSS 有选择器但 JS 从不产出**（WARN）。
   拼出来的 key 交给运行时的 `stage.js indexShares()` 兜底：同一屏里同 key 出现
   两次会 `console.warn` 点名屏号与 key（`dup-share:<屏序>:<key>` 去重，不会刷屏），
   所以作者打开自己的主题就会看见，不必等到接力珠子飞错位置。
3. ~~清单根级 `motion.driver`（契约 §2.3）不判~~ —— **已收口**（规则 M4）：它确实不由
   `layout.build()` 读，但 `templates/_shared/stage.js` 的 `resolveDriver()` 会读它，
   而整份 manifest 会内联进页面，所以主题侧看得到。M4 校验取值只能是 `scroll` / `theme`，
   并拒绝 `motion` 里多出来的键（没有任何代码会读它们）。
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.render import layout as layout_module  # noqa: E402
from app.render import values as values_module  # noqa: E402

#: 主题 id 的形状（与 app/render/templates.py 的 TEMPLATE_ID_RE 一致）。
RE_ID = re.compile(r"^[a-z][a-z0-9-]{1,31}$")

#: 主题包唯一必需的文件。入口 HTML、样式、脚本的真实文件名由清单的 `entry` 声明，
#: 不再写死 —— 写死过一版，结果是作者把入口改名后主题在定位阶段就消失了，
#: 而清单里明明写着新名字。
REQUIRED_FILES = ("manifest.json",)

#: 清单没写 entry 时的缺省入口（与 app/render/templates.py 的三个 DEFAULT_* 一致）。
DEFAULT_DOCUMENT = "index.html"
DEFAULT_STYLES = ("style.css",)
DEFAULT_SCRIPTS = ("renderers.js",)

#: 后端 `_swap()` 认的四个锚点，每个必须**恰好出现一次**。
#: 它们是**槽位名**，不是文件名：样式槽接收 entry.styles 全部拼接结果，
#: 脚本槽接收 entry.scripts 全部拼接结果。
ANCHORS = (
    ('<link rel="stylesheet" href="./style.css">', "样式"),
    ('<script src="./data.js"></script>', "数据"),
    ('<script src="./layout.js"></script>', "屏树"),
    ('<script src="./renderers.js"></script>', "主题渲染器"),
)

#: 资源内联上限（与 app/render/templates.py 的 ASSET_MAX_BYTES 一致）。
ASSET_MAX_BYTES = 8 * 1024 * 1024

#: 启动块的标记，后端靠它定位。
BOOT_MARK = "__REPORT_BOOT_MANUAL__"

#: 共享层的依赖顺序。stage.js 依赖 util + primitives，所以必须排在它们之后。
SHARED_ORDER = ("util.js", "primitives.js", "stage.js")

#: manifest 的四个色值键。
COLOR_KEYS = ("accent", "accent2", "paper", "ink")

#: modules 的两种 kind（契约 §1.1 / 标准 §6.3）。
MODULE_KINDS = ("template", "compatible")

#: modules 的档位。
TIERS = ("full", "half", "third")

#: slotModules 只可能是分槽页，所以档位只有这两档，且槽数与档位一一对应。
SLOT_TIERS = {"half": 2, "third": 3}

#: options 的七种类型（REPORT-TEMPLATE-EDITOR-STANDARD §6.3）。
OPTION_TYPES = ("text", "longtext", "number", "range", "bool", "select", "color")

#: 三个编辑器定位属性（REPORT-TEMPLATE-EDITOR-STANDARD §6.4）。
DATA_ATTRS = ("data-scene", "data-mod", "data-bg")

#: 契约 §3 批 C 点名的废止字段。
LEGACY_ROOT = {
    "transitions": "改名为 motions，且必须是对象（语义名 → CSS 动效名）",
    "defaultTransition": "改名为 defaultMotion",
    "uses": "改用 accepts（兼容模块）或 inputs（模板模块）",
    "backgrounds": "改名为 slotModules",
}
LEGACY_GROUP = {
    "transition": "改名为 motion（字符串简写或 {name, sequence, params}）",
    "transitionOptions": "已删除；动效参数写进 motion.params",
}
LEGACY_MODULE = {
    "uses": "改用 accepts（兼容模块）或 inputs（模板模块）",
}
LEGACY_PLAN = {
    "transition": "分段动效写在节点的 motion 上",
    "transitionOptions": "已删除；动效参数写进 motion.params",
}

#: 契约 §1.4 的 groupBoundary 取值。
GROUP_BOUNDARIES = ("start", "inside", "end", "cut")

#: 契约 §2.3 的舞台推进模式。键在清单根级 `motion.driver`，由 stage.js 读。
DRIVERS = ("scroll", "theme")

#: P3 最多原样列出多少条 build() 的 issue（其余只报个数）。一个根因常常牵出十几条
#: 下游症状，全列出来会把真正的那一条淹掉。
P3_LIMIT = 8

#: data-share 的几种写法。key 由代码拼出来时静态看不出重复，只能跳过。
RE_SHARE_SETATTR = re.compile(r"""setAttribute\(\s*(['"])data-share\1\s*,\s*([^)]*)\)""")
RE_SHARE_DATASET = re.compile(r"""dataset\.share\s*=\s*([^;\n]+)""")
RE_SHARE_ATTR = re.compile(r"""data-share\s*=\s*(['"])(.*?)\1""")
RE_SHARE_CSS = re.compile(
    r"""\[\s*data-share\s*=\s*(?:['"](?P<quoted>[^'"]*)['"]|(?P<bare>[^\s\]]+))\s*\]"""
)

#: 装饰型的判定与「显式契约字段」的名字。见文件头「契约缺口 1」。
DECORATIVE_FLAG = "decorative"


class Report:
    """一次校验的收集器。FAIL 让退出码变 1，WARN 只提示，INFO 是读数。"""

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


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _read_manifest(root: str, report: Report) -> Optional[Dict[str, Any]]:
    path = os.path.join(root, "manifest.json")
    if not os.path.isfile(path):
        report.f("T1", "缺 manifest.json")
        return None
    try:
        data = json.loads(_read_text(path))
    except Exception as err:
        report.f("T2", "manifest.json 不是合法 JSON：%s" % err)
        return None
    if not isinstance(data, dict):
        report.f("T2", "manifest.json 的顶层必须是对象，现在是 %s" % type(data).__name__)
        return None
    return data


# --------------------------------------------------------------------------
# 注册表（惰性拿，拿不到也不能让校验器自己崩）
# --------------------------------------------------------------------------

_REGISTRY_CACHE: Optional[Dict[str, Any]] = None
_REGISTRY_TRIED = False


def registry_context() -> Optional[Dict[str, Any]]:
    """返回 {prims: set, items: dict}；注册表不可用时返回 None。

    校验器是开发期工具，注册表坏了它自己也不该抛异常 —— 降级成「跳过悬空检查」，
    并在 INFO 里说清楚，比整个工具跑不起来有用。
    """
    global _REGISTRY_CACHE, _REGISTRY_TRIED
    if _REGISTRY_TRIED:
        return _REGISTRY_CACHE
    _REGISTRY_TRIED = True
    try:
        from app.core.insights import registry

        _REGISTRY_CACHE = {
            "prims": set(registry.PRIMITIVES),
            "items": registry.ITEM_BY_ID,
        }
    except Exception:
        _REGISTRY_CACHE = None
    return _REGISTRY_CACHE


# --------------------------------------------------------------------------
# T 组：主题包与清单身份
# --------------------------------------------------------------------------


def _entry_paths(root: str, manifest: Dict[str, Any]) -> Tuple[str, List[str], List[str]]:
    """按清单的 entry 解析出入口 HTML、样式文件们、脚本文件们（都是绝对路径）。

    形状不合法时退回缺省名 —— 形状问题由 T8 单独报，这里只管取路径，
    免得一个字段写错就让 A1/A4 连带刷一串「文件不存在」。

    刻意**不 import 生产代码的 resolve_entry**：校验器的职责之一是发现生产代码
    漏掉的东西，两边共用一套解析就会一起漏。
    """

    entry = manifest.get("entry")
    entry = entry if isinstance(entry, dict) else {}

    document = entry.get("document")
    document = document.strip() if isinstance(document, str) else ""
    html_path = os.path.join(root, document or DEFAULT_DOCUMENT)

    def files(key: str, defaults: Tuple[str, ...]) -> List[str]:
        raw = entry.get(key)
        if isinstance(raw, list):
            names = [item.strip() for item in raw if isinstance(item, str) and item.strip()]
        else:
            names = list(defaults)
        return [os.path.join(root, name) for name in names]

    return html_path, files("styles", DEFAULT_STYLES), files("scripts", DEFAULT_SCRIPTS)


def check_files(root: str, manifest: Optional[Dict[str, Any]], report: Report) -> None:
    """T1：清单在，且 entry 声明的每一份文件都真的存在。

    「声明了却没用」是这个契约以前最大的坑：entry 里写三个样式文件，成品里只有
    第一个生效，而且没有任何提示。现在声明即生效，所以文件缺一个就得立刻报错。
    """

    if not os.path.isfile(os.path.join(root, "manifest.json")):
        report.f("T1", "缺 manifest.json（没有清单就不是主题）")
        return
    if manifest is None:
        return                      # T2 已经报过 JSON 坏了
    html_path, styles, scripts = _entry_paths(root, manifest)
    missing = [path for path in [html_path, *styles, *scripts] if not os.path.isfile(path)]
    for path in missing:
        report.f(
            "T1",
            "entry 声明了 %s，但文件不存在" % os.path.relpath(path, root).replace(os.sep, "/"),
        )


def check_top(root: str, manifest: Dict[str, Any], dirname: str, report: Report) -> None:
    """T3–T9：身份、版本、页面规格、文案、配色、入口、素材。

    `root` 是主题目录 —— T9 要按 `assets.*.path` 去磁盘上量文件大小。
    这里曾经漏了这个参数：`ring` 的 `assets` 是空数组，那段循环一次都没进过，
    所以「任何声明了 assets 的主题一跑就 NameError」这个洞一直没暴露。
    """

    theme_id = manifest.get("id")
    if not isinstance(theme_id, str) or not RE_ID.match(theme_id):
        report.f("T3", "id %r 不匹配 ^[a-z][a-z0-9-]{1,31}$" % (theme_id,))
    elif theme_id != dirname:
        report.f(
            "T3",
            "id %r 与目录名 %r 不一致（加载器按目录名找，这里写错会被静默跳过）"
            % (theme_id, dirname),
        )

    standard = manifest.get("formatVersion")
    if isinstance(standard, bool) or standard != 1:
        report.f(
            "T4",
            "formatVersion 必须是整数 1，现在是 %r（字符串 \"1\" 会在 layout 的清单规整阶段抛错）"
            % (standard,),
        )

    page = manifest.get("page")
    if not isinstance(page, dict):
        report.f("T5", "page 必须是对象（含 width / height）")
    else:
        for key in ("width", "height"):
            value = page.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                report.f("T5", "page.%s 必须是正数，现在是 %r" % (key, value))
        stray = sorted(set(page) - {"width", "height"})
        if stray:
            report.f(
                "T5",
                "page 只认 width / height，多出的 %s 没有任何代码会读"
                "（曾经写过 unit / mobileFirst / desktop，它们从来没被实现过，已从契约删除）"
                % "、".join(stray),
            )

    for key, cap in (("name", 12), ("version", 32), ("description", 80)):
        value = manifest.get(key)
        if not isinstance(value, str) or not value.strip():
            report.f("T6", "%s 必须是非空字符串" % key)
        elif len(value) > cap:
            report.f("T6", "%s 超过 %d 字（现在 %d 字）：%r" % (key, cap, len(value), value))

    theme = manifest.get("theme")
    if not isinstance(theme, dict):
        report.f("T7", "theme 必须是对象")
    else:
        for key in COLOR_KEYS:
            value = theme.get(key)
            if not isinstance(value, str) or not value.strip():
                report.f("T7", "theme.%s 必须是非空色值字符串" % key)

    entry = manifest.get("entry")
    if not isinstance(entry, dict):
        report.f("T8", "entry 必须是对象（含 document / styles / scripts）")
    else:
        document = entry.get("document")
        if not isinstance(document, str) or not document.strip():
            report.f("T8", "entry.document 必须是非空字符串")
        for key in ("styles", "scripts"):
            value = entry.get(key)
            if not isinstance(value, list):
                report.f("T8", "entry.%s 必须是数组（没有时写 []）" % key)
            elif not all(isinstance(item, str) and item.strip() for item in value):
                report.f("T8", "entry.%s 里每一项都必须是非空字符串路径" % key)

    assets = manifest.get("assets")
    if not isinstance(assets, list):
        report.f("T9", "assets 必须是数组（没有资源时写 []），现在是 %s" % type(assets).__name__)
    else:
        seen: Set[str] = set()
        for index, asset in enumerate(assets):
            if not isinstance(asset, dict):
                report.f("T9", "assets[%d] 必须是对象" % index)
                continue
            asset_id = asset.get("id")
            if not isinstance(asset_id, str) or not asset_id.strip():
                report.f("T9", "assets[%d] 缺非空 id" % index)
                continue
            if asset_id in seen:
                report.f("T9", "assets 里 id %r 重复" % asset_id)
            seen.add(asset_id)
            path = asset.get("path")
            if not isinstance(path, str) or not path.strip():
                report.f("T9", "assets.%s 缺非空 path" % asset_id)
                continue
            if os.path.isabs(path) or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", path):
                report.f("T9", "assets.%s 的 path %r 不是包内相对路径" % (asset_id, path))
                continue
            if ".." in path.replace("\\", "/").split("/"):
                report.f("T9", "assets.%s 的 path %r 跑出了主题目录" % (asset_id, path))
                continue
            full = os.path.join(root, path)
            if not os.path.isfile(full):
                report.f("T9", "assets.%s 声明了 %s，但文件不存在" % (asset_id, path))
                continue
            size = os.path.getsize(full)
            if size > ASSET_MAX_BYTES:
                report.f(
                    "T9",
                    "assets.%s 有 %d 字节，超过内联上限 %d —— 单文件成品带不了这么大的资源"
                    % (asset_id, size, ASSET_MAX_BYTES),
                )


# --------------------------------------------------------------------------
# M 组：motions / defaultMotion（契约 §1.2）
# --------------------------------------------------------------------------


def check_motions(manifest: Dict[str, Any], report: Report) -> Tuple[Dict[str, str], bool]:
    """M1：`motions` 必须存在、必须是对象、键与值都是非空字符串。

    **这是最要紧的一条。** 旧实现把数组静默当成空字典，于是作者照旧标准里的
    数组示例写 `"transitions": ["none", "veil"]`，动画全部消失且没有任何提示。
    所以只要形状不对就 FAIL，并把「数组写法会静默丢动画」这个后果写进文案。

    返回 (可用的表, 是否可用)。后续规则共用这张表，表不可用时它们跳过取值检查，
    免得同一个根因刷出一串重复报错。
    """
    if "motions" not in manifest:
        report.f(
            "M1",
            "清单缺 motions。契约 v4 要求它存在且是对象：{\"语义名\": \"CSS 动效名\"}，"
            "例如 {\"rise\": \"fade-up\", \"cut\": \"none\"}",
        )
        return {}, False

    raw = manifest["motions"]
    if not isinstance(raw, dict):
        hint = ""
        if isinstance(raw, list):
            hint = (
                "。数组写法是废止契约的写法 —— 旧实现会把它静默当成空字典，"
                "主题的全部动画消失且没有任何提示"
            )
        report.f(
            "M1",
            "motions 必须是对象（语义名 → CSS 动效名），现在是 %s%s"
            % (type(raw).__name__, hint),
        )
        return {}, False

    table: Dict[str, str] = {}
    usable = True
    if not raw:
        report.f(
            "M1",
            "motions 是空对象：至少要映射出一个动效名，并且必须含一条映射到 \"none\" 的项",
        )
        usable = False

    for key, value in raw.items():
        if not isinstance(key, str) or not key.strip():
            report.f("M1", "motions 有一个键不是非空字符串：%r" % (key,))
            usable = False
            continue
        if not isinstance(value, str) or not value.strip():
            report.f(
                "M1",
                "motions.%s 必须是非空的 CSS 动效名字符串，现在是 %r（layout.motions_of 会把它丢掉，"
                "这一项等于白写）" % (key, value),
            )
            usable = False
            continue
        table[key] = value
    return table, usable


def check_motions_none(table: Dict[str, str], usable: bool, report: Report) -> None:
    """M2：`motions` 必须至少含一条映射到 `"none"` 的项（契约 §1.2）。

    `defaultMotion` 需要一个「不动」的兜底：分段交界处要「翻一章」，落到的就是它。
    没有 none 兜底时，作者只能把某个语义名指向一个真动效，交界处就会继续动。
    """
    if not usable:
        return
    if not any(value == "none" for value in table.values()):
        report.f(
            "M2",
            "motions 里没有任何一项映射到 \"none\" —— defaultMotion 需要一个「不动」的兜底"
            "（契约 §1.2：必须至少含一个把某语义名映射到 \"none\" 的项）",
        )


def check_default_motion(
    manifest: Dict[str, Any], table: Dict[str, str], usable: bool, report: Report
) -> None:
    """M3：`defaultMotion` 必须存在，且必须是 `motions` 的键。

    它是根分段与分段交界处的兜底动效。`layout.default_motion()` 在它缺失时会
    「取 motions 的第一个键」—— 那是给运行时的宽容，不是给作者的：默认动效悄悄
    变成表里第一条，主题的表现就不再由作者决定。所以校验器要求显式声明。
    """
    if "defaultMotion" not in manifest:
        report.f(
            "M3",
            "清单缺 defaultMotion。它是根分段与分段交界的兜底动效，必须显式声明"
            "（`layout.default_motion()` 虽然会退化成 motions 的第一个键，但那样主题的表现"
            "就不由作者决定了）",
        )
        return
    name = manifest["defaultMotion"]
    if not isinstance(name, str) or not name.strip():
        report.f("M3", "defaultMotion 必须是非空字符串（motions 的键），现在是 %r" % (name,))
        return
    if not usable:
        return
    if name not in table:
        report.f(
            "M3",
            "defaultMotion %r 不在 motions 的键里（有：%s）"
            % (name, ", ".join(sorted(table)) or "无"),
        )


def check_driver(manifest: Dict[str, Any], report: Report) -> None:
    """M4：根级 `motion.driver`（契约 §2.3）只认 `"scroll"` / `"theme"`。

    这个字段不由 `layout.build()` 读，而是由 `templates/_shared/stage.js` 的
    `resolveDriver()` 读（整份 manifest 会内联进页面，主题侧看得到根级 `motion`）。
    写别的值时 stage 会静默退回 `scroll` —— 作者以为接管了翻页，实际没有。所以这里要报错。

    与 `motions` 是两个不同的字段：`motions` 是名→CSS 动效名的表，`motion` 是舞台推进配置。
    """

    raw = manifest.get("motion")
    if raw is None:
        return  # 缺省即 scroll，不强制声明
    if not isinstance(raw, dict):
        report.f(
            "M4",
            "根级 motion 必须是对象（如 {\"driver\": \"scroll\"}），现在是 %s。"
            "注意它与 motions 是两个字段：motions 是动效名表，motion 是舞台推进配置"
            % type(raw).__name__,
        )
        return
    extra = [key for key in raw if key != "driver"]
    if extra:
        report.f(
            "M4",
            "根级 motion 只认一个键 driver，多出的 %s 没有任何代码会读"
            % ", ".join(sorted(str(key) for key in extra)),
        )
    if "driver" not in raw:
        return
    driver = raw["driver"]
    if driver not in DRIVERS:
        report.f(
            "M4",
            "motion.driver 只能是 %s，现在是 %r（stage 会静默退回 scroll，主题以为接管了翻页其实没有）"
            % (" / ".join('"%s"' % item for item in DRIVERS), driver),
        )


# --------------------------------------------------------------------------
# G 组：groups 与分段动效（契约 §1.3）
# --------------------------------------------------------------------------


def check_groups(manifest: Dict[str, Any], report: Report) -> Dict[str, Dict[str, Any]]:
    """G1：`groups` 必须是对象；每个组声明 `kind: "group"` 且 `items` 非空。"""
    raw = manifest.get("groups")
    if not isinstance(raw, dict):
        report.f("G1", "groups 必须是对象（没有分段时写 {}），现在是 %s" % type(raw).__name__)
        return {}

    out: Dict[str, Dict[str, Any]] = {}
    for group_id, definition in raw.items():
        where = "groups.%s" % group_id
        if not isinstance(group_id, str) or not group_id.strip():
            report.f("G1", "groups 有一个键不是非空字符串：%r" % (group_id,))
            continue
        if not isinstance(definition, dict):
            report.f("G1", "%s 必须是对象" % where)
            continue
        #  先登记再看 items：分段名本身是存在的，items 坏了只是它自己的问题。
        #  不登记的话 G3 会把它报成「引用了不存在的分段」，把一条错误变成两条。
        out[group_id] = definition

        kind = definition.get("kind")
        if kind is None:
            report.w("G1", "%s 没写 kind（标准 §6.3 要求分段声明 kind: \"group\"）" % where)
        elif kind != "group":
            report.f("G1", "%s.kind 只能是 \"group\"，现在是 %r" % (where, kind))
        items = definition.get("items")
        if not isinstance(items, list) or not items:
            report.f(
                "G1",
                "%s.items 必须是非空数组（空分段在 _default_tree 里会被整组跳过，"
                "最终可能让默认版式一屏都解析不出来）" % where,
            )
    return out


def _check_group_motion_value(
    where: str, spec: Dict[str, Any], table: Dict[str, str], usable: bool, report: Report
) -> None:
    """G2 的单值检查：一个 {name, sequence, params} 对象的取值合法性。"""
    name = spec.get("name")
    if not isinstance(name, str) or not name.strip():
        report.f("G2", "%s 缺非空 name（它是分段未写 sequence 位置时的兜底）" % where)
    elif usable and name not in table:
        report.f(
            "G2",
            "%s.name %r 不在 motions 的键里（有：%s）"
            % (where, name, ", ".join(sorted(table)) or "无"),
        )

    sequence = spec.get("sequence")
    if sequence is not None:
        if not isinstance(sequence, list):
            report.f("G2", "%s.sequence 必须是字符串数组，现在是 %s" % (where, type(sequence).__name__))
        else:
            for index, entry in enumerate(sequence):
                if not isinstance(entry, str) or not entry.strip():
                    report.f("G2", "%s.sequence[%d] 必须是非空字符串，现在是 %r" % (where, index, entry))
                elif usable and entry not in table:
                    report.f(
                        "G2",
                        "%s.sequence[%d] 是 %r，不在 motions 的键里（有：%s）"
                        % (where, index, entry, ", ".join(sorted(table)) or "无"),
                    )

    params = spec.get("params")
    if params is not None:
        if not isinstance(params, dict):
            report.f(
                "G2",
                "%s.params 必须是对象（后端原样透传到 scene.motion.params），现在是 %s"
                % (where, type(params).__name__),
            )
        else:
            try:
                #  allow_nan=False：JSON 解析器默认接受 NaN / Infinity，可它们序列化回去
                #  就不是合法 JSON 了 —— 那种 params 到了前端会炸。
                json.dumps(params, allow_nan=False)
            except (TypeError, ValueError) as err:
                report.f("G2", "%s.params 不能序列化成合法 JSON：%s" % (where, err))

    extra = [key for key in spec if key not in ("name", "sequence", "params")]
    if extra:
        report.w(
            "G2",
            "%s 里有契约没定义的键：%s（layout.motion_spec 只认 name / sequence / params，"
            "写了不生效）" % (where, ", ".join(sorted(str(key) for key in extra))),
        )


def check_group_motion(
    groups: Dict[str, Dict[str, Any]], table: Dict[str, str], usable: bool, report: Report
) -> None:
    """G2：`groups.*.motion` 要么是字符串简写，要么是 `{name, sequence, params}`。

    - `name` 必须是 `motions` 的键（分段内没写 sequence 时按它兜底）；
    - `sequence` 每一项都必须是 `motions` 的键（按分段内屏序号取，越界回退 name）；
    - `params` 必须能 `json.dumps`（后端原样透传，不解释）。
    """
    for group_id, definition in groups.items():
        where = "groups.%s.motion" % group_id
        if "motion" not in definition:
            continue                # 缺省合法：继承父段；根段回退 defaultMotion
        raw = definition["motion"]

        if isinstance(raw, str):
            if not raw.strip():
                report.f(
                    "G2",
                    "%s 是空字符串。要么省掉 motion（继承父段），要么写一个 motions 的键" % where,
                )
            elif usable and raw not in table:
                report.f(
                    "G2",
                    "%s 是字符串简写 %r，但它不在 motions 的键里（有：%s）"
                    % (where, raw, ", ".join(sorted(table)) or "无"),
                )
            continue

        if not isinstance(raw, dict):
            report.f(
                "G2",
                "%s 必须是字符串简写（\"rise\"）或对象（{name, sequence, params}），现在是 %s"
                % (where, type(raw).__name__),
            )
            continue

        _check_group_motion_value(where, raw, table, usable, report)


def check_group_refs(
    manifest: Dict[str, Any], groups: Dict[str, Dict[str, Any]], report: Report
) -> None:
    """G3：`group` 引用不悬空、不成环。

    悬空引用在 `_default_tree` 里只是一条 issue，最后表现为「这一屏没了」；
    成环则会一路递归到 MAX_DEPTH 才停 —— 两种都该在开发期就报出来。
    """
    known = set(groups)

    def scan(nodes: Any, where: str) -> List[str]:
        refs: List[str] = []
        if not isinstance(nodes, list):
            return refs
        for index, node in enumerate(nodes):
            here = "%s.%d" % (where, index)
            if not isinstance(node, dict):
                report.f("G3", "%s 必须是对象" % here)
                continue
            if node.get("kind") != "group":
                continue
            ref = node.get("group")
            if not isinstance(ref, str) or not ref.strip():
                report.f("G3", "%s 是 kind=group 但没写非空 group 引用" % here)
                continue
            if ref not in known:
                report.f(
                    "G3",
                    "%s 引用了不存在的分段 %r（groups 里有：%s）"
                    % (here, ref, ", ".join(sorted(known)) or "无"),
                )
                continue
            refs.append(ref)
        return refs

    edges: Dict[str, List[str]] = {}
    for group_id, definition in groups.items():
        edges[group_id] = scan(definition.get("items"), "groups.%s.items" % group_id)
    for ref in scan(manifest.get("defaultPlan"), "defaultPlan"):
        edges.setdefault("", []).append(ref)

    #  三色 DFS 找环：白=未访、灰=在栈上、黑=已完结。环只在灰节点上出现。
    state: Dict[str, int] = {}

    def walk(node: str, stack: List[str]) -> None:
        state[node] = 1
        for child in edges.get(node, ()):
            if state.get(child) == 1:
                cycle = " → ".join(stack[stack.index(child):] + [child]) if child in stack else child
                report.f("G3", "分段引用成环：%s（分段不能直接或间接引用自己）" % cycle)
            elif state.get(child, 0) == 0:
                walk(child, stack + [child])
        state[node] = 2

    for group_id in edges:
        if state.get(group_id, 0) == 0:
            walk(group_id, [group_id])


# --------------------------------------------------------------------------
# S 组：slotModules（契约 §1.1 / 标准 §6.3）
# --------------------------------------------------------------------------


def check_slot_modules(manifest: Dict[str, Any], report: Report) -> None:
    """S1–S3：槽位模块的档位、槽 ID 与槽数。

    槽位模块定义的就是一张分槽页，所以档位只有 half / third（没有 full）。
    half 必须恰有 2 个唯一槽、third 必须恰有 3 个，顺序即从上到下的顺序；
    `contents` 的键要与 `slots` 一一对应（P1 查）。
    """
    raw = manifest.get("slotModules")
    if not isinstance(raw, dict):
        report.f(
            "S1", "slotModules 必须是对象（没有槽位模块时写 {}），现在是 %s" % type(raw).__name__
        )
        return

    for name, definition in raw.items():
        where = "slotModules.%s" % name
        if not isinstance(definition, dict):
            report.f("S1", "%s 必须是对象" % where)
            continue

        tier = definition.get("tier")
        if tier not in SLOT_TIERS:
            report.f(
                "S1",
                "%s.tier 只能是 half / third（槽位模块就是分槽页，没有 full），现在是 %r"
                % (where, tier),
            )

        renderer = definition.get("renderer")
        if not isinstance(renderer, str) or not renderer.strip():
            report.f("S1", "%s.renderer 必须是非空字符串（renderers.js 按它注册实现）" % where)

        slots = definition.get("slots")
        if not isinstance(slots, list) or not slots:
            report.f(
                "S2",
                "%s.slots 必须是非空数组（槽 ID，按从上到下的顺序），现在是 %r"
                % (where, slots),
            )
            continue

        seen: List[str] = []
        broken = False
        for index, slot in enumerate(slots):
            if not isinstance(slot, str) or not slot.strip():
                report.f("S2", "%s.slots[%d] 必须是非空字符串，现在是 %r" % (where, index, slot))
                broken = True
                continue
            if slot in seen:
                report.f("S2", "%s.slots 里槽 ID %r 重复（每槽只能有一个）" % (where, slot))
                broken = True
            seen.append(slot)

        if broken or tier not in SLOT_TIERS:
            continue
        expected = SLOT_TIERS[tier]
        if len(seen) != expected:
            report.f(
                "S3",
                "%s 是 %s 档，必须恰好 %d 个槽，现在 %d 个（%s）"
                % (where, tier, expected, len(seen), " / ".join(seen)),
            )


# --------------------------------------------------------------------------
# D 组：modules 声明
# --------------------------------------------------------------------------


def _check_template_inputs(
    module_id: str,
    definition: Dict[str, Any],
    report: Report,
    known: Optional[Dict[str, Any]],
    decorative: List[str],
) -> None:
    """D3 / D9：模板模块的 `inputs`，以及「装饰型」的判定。

    契约 §1.6 把装饰型定成正式类别（不再是缺口）：

        kind == "template" 且 inputs 缺失或为 {}  →  装饰型

    装饰型必须声明至少一个 options —— 它不读任何数据，若连一个可调项都没有，
    用户在编辑器里只会看到一个毫无意义的空模块。若作者显式写了
    "decorative": true 却又给了非空 inputs，那是自相矛盾，报错。
    """
    where = "modules.%s" % module_id

    flag = definition.get(DECORATIVE_FLAG)
    if flag is not None and not isinstance(flag, bool):
        report.f(
            "D3",
            "%s.%s 必须是布尔值，现在是 %r" % (where, DECORATIVE_FLAG, flag),
        )

    raw = definition.get("inputs")
    if raw is None or (isinstance(raw, dict) and not raw):
        decorative.append(module_id)
        options = definition.get("options")
        if not isinstance(options, dict) or not options:
            report.f(
                "D3",
                "%s 是装饰型（没有 data 输入），必须至少声明一个 options —— "
                "否则它在编辑器里没有任何可调项，只是一块空白" % where,
            )
        return

    if not isinstance(raw, dict):
        report.f(
            "D3",
            "%s.inputs 必须是对象（别名 → 分析项 ID），现在是 %s"
            % (where, type(raw).__name__),
        )
        return

    if flag is True:
        report.f(
            "D3",
            "%s 同时声明了 %s=true 与非空 inputs —— 装饰型不该有数据输入，两者只能留一个"
            % (where, DECORATIVE_FLAG),
        )

    for alias, item_id in raw.items():
        if not isinstance(alias, str) or not alias.strip():
            report.f("D9", "%s.inputs 有一个别名不是非空字符串：%r" % (where, alias))
            continue
        if not isinstance(item_id, str) or not item_id.strip():
            report.f(
                "D9",
                "%s.inputs.%s 必须是非空的分析项 ID，现在是 %r" % (where, alias, item_id),
            )
            continue
        if known is None:
            continue
        if item_id.startswith(layout_module.PRIM_PREFIX):
            report.f(
                "D9",
                "%s.inputs.%s 写的是 %r —— inputs 只收具体分析项 ID，不认 prim: 前缀"
                "（prim: 是 accepts 的写法）" % (where, alias, item_id),
            )
        elif item_id not in known["items"]:
            report.f(
                "D9",
                "%s.inputs.%s 指向 %r，注册表里没有这个分析项 ID"
                % (where, alias, item_id),
            )


def _check_compatible_accepts(
    module_id: str,
    definition: Dict[str, Any],
    report: Report,
    known: Optional[Dict[str, Any]],
) -> None:
    """D4：兼容模块必须声明非空 `accepts`，且每项不悬空。

    `accepts` 是「这个模块能承接哪些分析项」的白名单，空了好比一个不接受任何数据的
    容器 —— 编辑器里拖不进任何东西。写错 id 则表现为「能承接的都没有数据」，
    旧版会把它当数据问题悄悄降级，这里直接报。
    """
    where = "modules.%s" % module_id
    raw = definition.get("accepts")
    if not isinstance(raw, list) or not raw:
        report.f(
            "D4",
            "%s 是 compatible 模块，必须声明非空 accepts（它能承接哪些分析项），现在是 %r"
            % (where, raw),
        )
        return

    for index, rule in enumerate(raw):
        if not isinstance(rule, str) or not rule.strip():
            report.f("D4", "%s.accepts[%d] 必须是非空字符串，现在是 %r" % (where, index, rule))
            continue
        if known is None:
            continue
        if rule.startswith(layout_module.PRIM_PREFIX):
            prim = rule[len(layout_module.PRIM_PREFIX):]
            if prim not in known["prims"]:
                report.f(
                    "D4",
                    "%s.accepts[%d] 是 %r，但原语 %r 不在注册表里（有：%s）"
                    % (where, index, rule, prim, ", ".join(sorted(known["prims"]))),
                )
        elif rule not in known["items"]:
            report.f(
                "D4",
                "%s.accepts[%d] 是 %r，注册表里没有这个分析项 ID"
                "（想按原语匹配请写 \"prim:<原语>\"）" % (where, index, rule),
            )


def check_modules(
    manifest: Dict[str, Any], report: Report, known: Optional[Dict[str, Any]]
) -> None:
    """D1–D6：模块定义表的结构与每条声明的必备字段。"""
    raw = manifest.get("modules")
    if not isinstance(raw, dict):
        report.f("D1", "modules 必须是对象（没有模块时写 {}），现在是 %s" % type(raw).__name__)
        return

    decorative: List[str] = []
    count = 0
    for module_id, definition in raw.items():
        where = "modules.%s" % module_id
        if not isinstance(module_id, str) or not module_id.strip():
            report.f("D1", "modules 有一个键不是非空字符串：%r" % (module_id,))
            continue
        if not isinstance(definition, dict):
            report.f("D1", "%s 必须是对象" % where)
            continue
        count += 1

        kind = definition.get("kind")
        if kind not in MODULE_KINDS:
            report.f(
                "D2", "%s.kind 只能是 \"template\" 或 \"compatible\"，现在是 %r" % (where, kind)
            )

        tier = definition.get("tier")
        if tier not in TIERS:
            report.f(
                "D5",
                "%s.tier 只能是 full / half / third，现在是 %r（布局引擎靠它决定能放进哪种屏）"
                % (where, tier),
            )

        renderer = definition.get("renderer")
        if not isinstance(renderer, str) or not renderer.strip():
            report.f("D6", "%s.renderer 必须是非空字符串（renderers.js 按它注册实现）" % where)

        if kind == "template":
            _check_template_inputs(module_id, definition, report, known, decorative)
        elif kind == "compatible":
            _check_compatible_accepts(module_id, definition, report, known)

    if decorative:
        report.i(
            "D3",
            "%d 个装饰型 module（template + 空 inputs，契约 §1.6）：%s"
            % (len(decorative), " / ".join(decorative)),
        )
    report.i("D1", "modules 声明了 %d 个模块" % count)


def check_options(manifest: Dict[str, Any], report: Report) -> None:
    """D7：`options` 是编辑器渲染表单的唯一依据，形状错了表单就渲染不出来。

    只认七种类型；`default` 与 `label` 必填（缺 default 编辑器没有初始值，
    缺 label 用户看到空标题）；`select` 必须有非空 `choices`。
    """
    for table_name in ("modules", "slotModules"):
        table = manifest.get(table_name)
        if not isinstance(table, dict):
            continue
        for name, definition in table.items():
            if not isinstance(definition, dict):
                continue
            options = definition.get("options")
            if options is None:
                continue
            if not isinstance(options, dict):
                report.f(
                    "D7", "%s.%s.options 必须是对象（没有选项时写 {}）" % (table_name, name)
                )
                continue
            for key, spec in options.items():
                where = "%s.%s.options.%s" % (table_name, name, key)
                if not isinstance(spec, dict):
                    report.f("D7", "%s 必须是对象" % where)
                    continue
                kind = spec.get("type")
                if kind not in OPTION_TYPES:
                    report.f(
                        "D7",
                        "%s.type 是 %r，只允许 %s"
                        % (where, kind, " / ".join(OPTION_TYPES)),
                    )
                if "default" not in spec:
                    report.f("D7", "%s 缺 default（编辑器初始值靠它）" % where)
                if not spec.get("label"):
                    report.f("D7", "%s 缺 label（编辑器靠它显示）" % where)
                if kind == "select":
                    choices = spec.get("choices")
                    if not isinstance(choices, list) or not choices:
                        report.f("D7", "%s 是 select，必须声明非空 choices" % where)
                if kind in ("number", "range"):
                    for bound in ("min", "max", "step"):
                        if bound not in spec:
                            continue
                        value = spec[bound]
                        if isinstance(value, bool) or not isinstance(value, (int, float)):
                            report.f("D7", "%s.%s 必须是数" % (where, bound))


def check_data(manifest: Dict[str, Any], report: Report) -> None:
    """D8：模块声明的 `data` 默认值必须过得了 `values.sanitize`。

    `sanitize` 只认 unit / note / limit / drop / rename，其余键静默丢弃 ——
    写了不认的键等于白写，作者还会以为默认值生效了。
    """
    for table_name in ("modules", "slotModules"):
        table = manifest.get(table_name)
        if not isinstance(table, dict):
            continue
        for name, definition in table.items():
            if not isinstance(definition, dict):
                continue
            raw = definition.get("data")
            if raw is None:
                continue
            if not isinstance(raw, dict):
                report.f("D8", "%s.%s.data 必须是对象" % (table_name, name))
                continue
            kept = values_module.sanitize(raw)
            dropped = [key for key in raw if key not in kept]
            if dropped:
                report.f(
                    "D8",
                    "%s.%s.data 里有 values.sanitize 认不出的键：%s"
                    "（只认 unit / note / limit / drop / rename）"
                    % (
                        table_name,
                        name,
                        ", ".join(sorted(str(key) for key in dropped)),
                    ),
                )


# --------------------------------------------------------------------------
# P 组：defaultPlan 与版式解析
# --------------------------------------------------------------------------


def check_nodes(manifest: Dict[str, Any], report: Report) -> None:
    """P1：`defaultPlan` 与 `groups.*.items` 里的节点结构。

    节点只有三种：`module` / `slot-page` / `group`。引用必须落在清单里，
    槽页的 `contents` 必须覆盖槽位模块声明的全部槽 ID。这些错误 `build()` 也会报，
    但它报的是「档位只能是 full / half / third，现在是空」这类下游症状 ——
    在这里先报一遍，作者才能一眼看到是哪个引用写错了。
    """
    modules = manifest.get("modules") if isinstance(manifest.get("modules"), dict) else {}
    slot_modules = (
        manifest.get("slotModules") if isinstance(manifest.get("slotModules"), dict) else {}
    )
    groups = manifest.get("groups") if isinstance(manifest.get("groups"), dict) else {}

    def scan(nodes: Any, where: str, depth: int) -> None:
        if not isinstance(nodes, list):
            return
        for index, node in enumerate(nodes):
            here = "%s.%d" % (where, index)
            if not isinstance(node, dict):
                report.f("P1", "%s 必须是对象" % here)
                continue
            kind = node.get("kind")
            if kind == "group":
                ref = node.get("group")
                if not isinstance(ref, str) or not ref.strip():
                    report.f("P1", "%s 是 kind=group 但没写非空 group 引用" % here)
                inner = node.get("items")
                if isinstance(inner, list) and inner:
                    report.w(
                        "P1",
                        "%s 的 kind=group 节点带了内联 items，但清单里的组节点只认 group 引用"
                        "（_theme_node_to_runtime 会丢掉这里的内联内容）" % here,
                    )
                continue
            if kind == "module":
                module_id = node.get("module")
                if not isinstance(module_id, str) or module_id not in modules:
                    report.f("P1", "%s 引用了不存在的模块 %r" % (here, module_id))
                continue
            if kind == "slot-page":
                slot_id = node.get("slotModule")
                definition = slot_modules.get(slot_id) if isinstance(slot_id, str) else None
                if not isinstance(definition, dict):
                    report.f("P1", "%s 引用了不存在的槽位模块 %r" % (here, slot_id))
                    continue
                slots = definition.get("slots") if isinstance(definition.get("slots"), list) else []
                contents = node.get("contents")
                if not isinstance(contents, dict):
                    report.f("P1", "%s 的 contents 必须是对象（键是槽 ID）" % here)
                    continue
                slot_names = [slot for slot in slots if isinstance(slot, str)]
                for slot in slot_names:
                    if slot not in contents:
                        report.f(
                            "P1",
                            "%s.contents 缺槽 %r（槽位模块 %r 声明了 %s）"
                            % (here, slot, slot_id, " / ".join(slot_names)),
                        )
                        continue
                    entry = contents.get(slot)
                    if entry is None:
                        continue
                    if not isinstance(entry, dict):
                        report.f("P1", "%s.contents.%s 必须是对象或 null" % (here, slot))
                        continue
                    module_id = entry.get("module")
                    if isinstance(module_id, str) and module_id and module_id not in modules:
                        report.f(
                            "P1",
                            "%s.contents.%s 引用了不存在的模块 %r" % (here, slot, module_id),
                        )
                extra = [key for key in contents if key not in slot_names]
                if extra:
                    report.f(
                        "P1",
                        "%s.contents 里有槽位模块没声明的槽：%s"
                        % (here, ", ".join(sorted(str(key) for key in extra))),
                    )
                continue
            report.f(
                "P1",
                "%s 的 kind 只能是 module / slot-page / group，现在是 %r" % (here, kind),
            )

    plan = manifest.get("defaultPlan")
    if not isinstance(plan, list):
        report.f("P1", "defaultPlan 必须是数组（没有默认版式时写 []），现在是 %s" % type(plan).__name__)
    elif not plan:
        report.f(
            "P1",
            "defaultPlan 是空数组：主题至少要有一屏默认版式，否则 build() 会直接抛 "
            "LayoutError（表单里没有可用的屏）",
        )
    else:
        scan(plan, "defaultPlan", 0)

    for group_id, definition in groups.items():
        if isinstance(definition, dict):
            scan(definition.get("items"), "groups.%s.items" % group_id, 0)


def check_layout(
    manifest: Dict[str, Any],
    motions: Dict[str, str],
    motions_usable: bool,
    report: Report,
    known: Optional[Dict[str, Any]],
) -> None:
    """P2–P4：跑一遍真解析器，再校验它吐出来的屏。

    `build()` 是纯函数：`build(manifest)` 就还一棵屏树 + 一串 issue，不碰磁盘、
    不起服务。所以这里不需要造报告、不需要真实数据 —— 造一份按清单自己声明的
    假数据，让解析走得动就行。
    """
    if not motions_usable:
        report.i("P2", "motions 形状不合法，跳过版式解析（M1 已报）")
        return
    if not isinstance(manifest.get("defaultPlan"), list):
        report.i("P2", "defaultPlan 形状不合法，跳过版式解析（P1 已报）")
        return
    standard = manifest.get("formatVersion")
    if isinstance(standard, bool) or standard != 1:
        report.i("P2", "formatVersion 不合法，跳过版式解析（T4 已报，build() 只会重复报同一条）")
        return

    fixture = build_items(manifest, known)
    try:
        result = layout_module.build(manifest, None, fixture["items"], fixture["order"])
    except layout_module.LayoutError as err:
        report.f("P2", "版式解析不出来：%s" % err)
        return
    except Exception as err:                    # 解析器崩了本身就是缺陷
        report.f("P2", "版式解析炸了（%s）：%s" % (type(err).__name__, err))
        return

    scenes = result.get("scenes") or []
    if not scenes:
        report.f("P2", "默认版式一屏都解析不出来")
        return
    report.i(
        "P2",
        "默认版式解析出 %d 屏（%s 模式，LAYOUT_VERSION=%s）"
        % (len(scenes), result.get("mode"), getattr(layout_module, "LAYOUT_VERSION", "?")),
    )

    #  下游症状会刷屏：一个槽位模块档位写错，能牵连出十几条「清单里没有 X 这个模块」。
    #  根因已经在 S1 / D5 / P1 报过了，这里只留前几条，并说清被截掉多少。
    issues = result.get("issues") or []
    for issue in issues[:P3_LIMIT]:
        report.f(
            "P3",
            "[%s/%s] %s"
            % (issue.get("where") or "?", issue.get("code") or "?", issue.get("message") or ""),
        )
    if len(issues) > P3_LIMIT:
        report.i(
            "P3", "另有 %d 条 issue 未列出（共 %d 条，多为同一根因的下游症状）"
            % (len(issues) - P3_LIMIT, len(issues)),
        )

    for scene in scenes:
        scene_id = scene.get("id") or scene.get("no") or "?"
        motion = scene.get("motion")
        if not isinstance(motion, dict):
            report.f(
                "P4",
                "屏 %s 没有 motion 对象（契约 §1.4 要求每屏带 {name, css, params}）" % scene_id,
            )
            continue
        name = motion.get("name")
        css = motion.get("css")
        params = motion.get("params")
        if not isinstance(name, str) or not name:
            report.f("P4", "屏 %s 的 motion.name 必须是非空字符串，现在是 %r" % (scene_id, name))
        elif name not in motions:
            report.f(
                "P4",
                "屏 %s 的动效 %r 不在 motions 的键里（有：%s）"
                % (scene_id, name, ", ".join(sorted(motions)) or "无"),
            )
        elif css != motions[name]:
            report.f(
                "P4",
                "屏 %s 的 motion.css 是 %r，但 motions.%s 写的是 %r —— 后端没有按表翻出来"
                % (scene_id, css, name, motions[name]),
            )
        if not isinstance(params, dict):
            report.f(
                "P4",
                "屏 %s 的 motion.params 必须是对象，现在是 %s"
                % (scene_id, type(params).__name__),
            )
        boundary = scene.get("groupBoundary")
        if boundary not in GROUP_BOUNDARIES:
            report.f(
                "P4",
                "屏 %s 的 groupBoundary 是 %r，只能是 %s"
                % (scene_id, boundary, " / ".join(GROUP_BOUNDARIES)),
            )


def _declared_item_ids(manifest: Dict[str, Any]) -> List[str]:
    """清单自己声明过的所有数据依赖：`accepts` 里的规则与 `inputs` 的值。"""
    seen: List[str] = []
    for table_name in ("modules", "slotModules"):
        table = manifest.get(table_name)
        if not isinstance(table, dict):
            continue
        for definition in table.values():
            if not isinstance(definition, dict):
                continue
            names: List[Any] = []
            accepts = definition.get("accepts")
            if isinstance(accepts, list):
                names.extend(accepts)
            inputs = definition.get("inputs")
            if isinstance(inputs, dict):
                names.extend(inputs.values())
            for name in names:
                if isinstance(name, str) and name not in seen:
                    seen.append(name)
    return seen


def build_items(manifest: Dict[str, Any], known: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """给 `build()` 造一份假数据，让默认版式解析得动。

    早期这里图省事造了「每个原语一项」的假数据，结果 ring 的 34 个具体项 id 全部
    报「数据里没有这一项」，34 条 FAIL 全是假的。所以现在按清单自己的声明收集 id，
    再从注册表查真实原语。

    与旧版的另一个区别：旧版遇到清单里写错的 id 会「按原语名猜」，把悬空声明
    悄悄放过。现在悬空由 D4 / D9 明确报错，这里只造注册表认得的项 ——
    校验器不该替作者猜。
    """
    items: Dict[str, Any] = {}
    order: List[str] = []
    prims: Set[str] = known["prims"] if known else set()
    index = known["items"] if known else {}

    def add(item_id: str, prim: str) -> None:
        if not prim or item_id in items:
            return
        items[item_id] = {"id": item_id, "prim": prim, "payload": {"prim": prim}}
        order.append(item_id)

    for name in _declared_item_ids(manifest):
        if name.startswith(layout_module.PRIM_PREFIX):
            prim = name[len(layout_module.PRIM_PREFIX):]
            if prim in prims:
                add("check." + prim, prim)
            continue
        declared = index.get(name)
        if declared is not None and declared.prim:
            add(name, declared.prim)

    if not items:
        #  纯装饰主题：清单没声明任何数据依赖，给一组兜底项让默认版式仍能解析。
        for prim in sorted(prims):
            add("check." + prim, prim)

    return {"items": items, "order": order}


# --------------------------------------------------------------------------
# X 组：废止字段（契约 §1.1 / §3 批 C：出现即报错）
# --------------------------------------------------------------------------


def check_legacy(manifest: Dict[str, Any], report: Report) -> None:
    """X1–X4：契约 v4 删掉的字段，出现即 FAIL。

    这些字段现在**不是「还能用但不推荐」**：`layout.py` 里的
    `transitions_of` / `default_transition` / `uses_of` / `backgrounds_of` 已经全部
    删除，写旧字段的结果是「作者以为设置了，运行时一行不读」。所以必须报错，而不是提示。
    """
    #  X1：根级
    if "transitions" in manifest:
        raw = manifest["transitions"]
        shape = (
            "数组（%d 项）" % len(raw) if isinstance(raw, list) else "%s %r" % (type(raw).__name__, raw)
        )
        report.f(
            "X1",
            "根级 transitions 是废止字段：%s。契约 v4 改名为 motions 且必须是对象 "
            "{\"语义名\": \"CSS 动效名\"}；数组写法在旧实现里会被静默当成空字典，"
            "动画全部消失且没有任何提示" % shape,
        )
    for key in ("defaultTransition", "uses", "backgrounds"):
        if key in manifest:
            report.f(
                "X1",
                "根级 %s 是废止字段（%s）；现在是 %r"
                % (key, LEGACY_ROOT[key], manifest[key]),
            )

    #  X2：groups.*
    groups = manifest.get("groups")
    if isinstance(groups, dict):
        for group_id, definition in groups.items():
            if not isinstance(definition, dict):
                continue
            for key, hint in LEGACY_GROUP.items():
                if key in definition:
                    report.f(
                        "X2",
                        "groups.%s.%s 是废止字段（%s）；现在是 %r"
                        % (group_id, key, hint, definition[key]),
                    )

    #  X3：modules.* / slotModules.*
    for table_name in ("modules", "slotModules"):
        table = manifest.get(table_name)
        if not isinstance(table, dict):
            continue
        for module_id, definition in table.items():
            if not isinstance(definition, dict):
                continue
            for key, hint in LEGACY_MODULE.items():
                if key in definition:
                    report.f(
                        "X3",
                        "%s.%s.%s 是废止字段（%s）；现在是 %r"
                        % (table_name, module_id, key, hint, definition[key]),
                    )

    #  X4：版面树节点
    def scan(nodes: Any, where: str) -> None:
        if not isinstance(nodes, list):
            return
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                continue
            here = "%s.%d" % (where, index)
            for key, hint in LEGACY_PLAN.items():
                if key in node:
                    report.f(
                        "X4",
                        "%s.%s 是废止字段（%s）；现在是 %r"
                        % (here, key, hint, node[key]),
                    )
            scan(node.get("items"), here)

    scan(manifest.get("defaultPlan"), "defaultPlan")
    if isinstance(groups, dict):
        for group_id, definition in groups.items():
            if isinstance(definition, dict):
                scan(definition.get("items"), "groups.%s.items" % group_id)


# --------------------------------------------------------------------------
# A 组：运行时属性（index.html / renderers.js / style.css）
# --------------------------------------------------------------------------


def check_html(root: str, manifest: Optional[Dict[str, Any]], report: Report) -> None:
    """A1–A3：注入锚点、共享层加载顺序、外链数量。

    A1 是后端 `_swap()` 的硬要求：四个锚点各出现**恰好一次**，后端才找得到该替换的
    位置。多写一次会让替换错位，少写一次主题永远拿不到数据 / 屏树。

    四个锚点是**槽位名**，不是文件名：样式槽接收 entry.styles 的拼接结果、
    脚本槽接收 entry.scripts 的拼接结果。所以这里只查锚点，不查 index.html /
    style.css / renderers.js 这几个名字 —— 名字由清单声明（见 T1）。
    """
    if manifest is None:
        return                      # T1/T2 已经报过
    html_path, _, _ = _entry_paths(root, manifest)
    if not os.path.isfile(html_path):
        return                      # T1 已经报过，不重复

    html = _read_text(html_path)
    where = os.path.relpath(html_path, root).replace(os.sep, "/")

    for anchor, label in ANCHORS:
        count = html.count(anchor)
        if count == 0:
            report.f("A1", "%s 里找不到%s锚点：%s" % (where, label, anchor))
        elif count > 1:
            report.f(
                "A1", "%s 里%s锚点出现 %d 次（必须恰好一次）：%s" % (where, label, count, anchor)
            )

    if BOOT_MARK not in html:
        report.f("A1", "%s 里找不到启动块标记 %s" % (where, BOOT_MARK))

    found: List[Tuple[int, str]] = []
    for name in SHARED_ORDER:
        at = html.find("../_shared/" + name)
        if at >= 0:
            found.append((at, name))
        else:
            report.f(
                "A2",
                "%s 里没引入共享层 %s（三件都要：%s）"
                % (where, name, " / ".join(SHARED_ORDER)),
            )
    ordered = [name for _, name in sorted(found)]
    if ordered and ordered != [name for name in SHARED_ORDER if name in ordered]:
        report.f(
            "A2",
            "共享层的引入顺序不对，现在是 %s，应当是 %s"
            % (" → ".join(ordered), " → ".join(SHARED_ORDER)),
        )

    app_at = html.find('src="./renderers.js"')
    stage_at = html.find("../_shared/stage.js")
    if app_at >= 0 and stage_at >= 0 and app_at < stage_at:
        report.f(
            "A2",
            "脚本槽必须排在 stage.js 之后 —— stage 一加载就把舞台对象挂上，"
            "反了主题拿不到舞台",
        )

    external = re.findall(r'<script\s[^>]*\bsrc=|<link\b[^>]*\bhref=', html)
    expected = 4 + sum(1 for _ in re.finditer(r'<script src="\.\./_shared/', html))
    if len(external) != expected:
        report.w(
            "A3",
            "%s 里有 %d 处外链，按四个锚点 + 共享层数量应当是 %d 处；"
            "多出来的应当是清单 assets 里声明过的资源（会被内联成 data: URI）"
            % (where, len(external), expected),
        )


def check_js(root: str, manifest: Optional[Dict[str, Any]], report: Report) -> None:
    """A4：脚本里零 `innerHTML`，且写过三个编辑器定位属性。

    第 9 条（`innerHTML`）是真 FAIL：群名/昵称/梗文本全是用户原话，拼进 HTML 就是
    XSS。`data-*` 三条也是 FAIL（除 data-bg 是 WARN）—— 编辑器靠它们定位，
    缺了对应位置点不开。

    查的是 entry.scripts 声明的**全部**脚本按顺序拼接后的文本：拆成几份是作者
    的自由，但整份脚本合计必须满足这些约定。
    """
    if manifest is None:
        return
    _, _, scripts = _entry_paths(root, manifest)
    present = [path for path in scripts if os.path.isfile(path)]
    if not present:
        return
    js = "\n".join(_read_text(path) for path in present)

    if "innerHTML" in js:
        report.f(
            "A4",
            "脚本里出现 innerHTML —— 群名/昵称/梗文本全是用户原话，"
            "拼进 HTML 就是 XSS",
        )

    for attr in DATA_ATTRS:
        if attr in js:
            continue
        if attr == "data-bg":
            report.w(
                "A4",
                "脚本里没出现 data-bg：如果这份主题有 half / third 屏，"
                "换背景与删整屏在编辑器里做不了",
            )
        else:
            report.f(
                "A4",
                "脚本里没出现 %s：编辑器靠它定位，缺了对应位置点不开" % attr,
            )


def _literal_key(expr: str) -> Optional[str]:
    """从一段 JS 表达式里取出纯字符串字面量；拼了变量就返回 None（静态判不了）。"""
    text = expr.strip().rstrip(";,).").strip()
    match = re.match(r"""^(['"])(.*)\1$""", text, re.S)
    return match.group(2) if match else None


def check_share_keys(root: str, manifest: Optional[Dict[str, Any]], report: Report) -> None:
    """A5：`data-share` 的 key 静态唯一。

    契约 §2.4：元素标 `data-share="key"`，stage 在 `settle()` 时建立 key → 元素 索引，
    `measureShared(key)` 只在同一分段内配对。同一屏里出现两个同 key 的元素，
    索引就只剩最后一个 —— 跨屏接力会接到错误的目标。

    **静态只能查到这里**（见文件头「契约缺口 2」）：
    - 硬编码字面量 key 在同一文件里重复 → 必然撞车，FAIL；
    - key 由代码拼出来（含实例 id）→ 静态看不出重复，只记一条 INFO；
    - CSS 里有 `[data-share="k"]` 选择器但 JS 从不产出 → 样式永远不生效，WARN。
    """
    static: List[Tuple[str, str, int]] = []
    dynamic = 0

    _, _, scripts = _entry_paths(root, manifest or {})
    present = [path for path in scripts if os.path.isfile(path)]
    js = "\n".join(_read_text(path) for path in present)
    if js:
        for regex in (RE_SHARE_SETATTR, RE_SHARE_DATASET):
            for match in regex.finditer(js):
                expr = match.group(match.lastindex)
                key = _literal_key(expr)
                line = _line_of(js, match.start())
                if key is None:
                    dynamic += 1
                else:
                    static.append((key, "属性赋值", line))
        for match in RE_SHARE_ATTR.finditer(js):
            static.append((match.group(2), "字面量", _line_of(js, match.start())))

    seen: Dict[str, List[Tuple[str, int]]] = {}
    for key, kind, line in static:
        if not key.strip():
            report.f(
                "A5",
                "renderers.js:%d 用 data-share 写了一个空 key —— stage 只按 key 建索引，"
                "空 key 会把所有空值串成同一组" % line,
            )
            continue
        seen.setdefault(key, []).append((kind, line))

    for key, hits in seen.items():
        if len(hits) > 1:
            report.f(
                "A5",
                "脚本里 data-share 的 key %r 被硬编码了 %d 次（%s）—— "
                "硬编码 key 不随实例变化，同一屏出现两个实例时必然撞车"
                % (key, len(hits), "、".join("%s:%d" % (kind, line) for kind, line in hits)),
            )

    if dynamic:
        report.i(
            "A5",
            "脚本里有 %d 处 data-share 的 key 由代码拼出，静态无法判重"
            "（契约缺口，见文件头「契约缺口 2」）" % dynamic,
        )

    css_path = os.path.join(root, "style.css")
    if not os.path.isfile(css_path):
        return
    css = _read_text(css_path)
    css_keys = set()
    for match in RE_SHARE_CSS.finditer(css):
        key = match.group("quoted") if match.group("quoted") is not None else match.group("bare")
        if key:
            css_keys.add(key)
    if not css_keys:
        return

    if not static and not dynamic:
        report.w(
            "A5",
            "style.css 里有 data-share 选择器（%s），但脚本从不产出 data-share "
            "属性 —— 这段样式永远不生效" % ", ".join(sorted(css_keys)),
        )
    elif dynamic == 0:
        orphan = sorted(key for key in css_keys if key not in seen)
        if orphan:
            report.w(
                "A5",
                "style.css 里这些 data-share 选择器在脚本的硬编码 key 里找不到对应：%s"
                "（key 是拼出来的就忽略这条）" % ", ".join(orphan),
            )


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------


def check_one(root: str) -> Tuple[int, int]:
    dirname = os.path.basename(os.path.normpath(root))
    report = Report()

    #: 清单要先读出来 —— 入口 HTML / 样式 / 脚本的真实文件名全由 entry 声明，
    #: 后面的 A 组检查都按它找文件，不能再写死 index.html / style.css。
    manifest = _read_manifest(root, report)

    check_files(root, manifest, report)
    check_html(root, manifest, report)
    check_js(root, manifest, report)
    check_share_keys(root, manifest, report)

    if manifest is not None:
        check_top(root, manifest, dirname, report)
        check_legacy(manifest, report)

        motions, motions_usable = check_motions(manifest, report)
        check_motions_none(motions, motions_usable, report)
        check_default_motion(manifest, motions, motions_usable, report)
        check_driver(manifest, report)

        groups = check_groups(manifest, report)
        check_group_motion(groups, motions, motions_usable, report)
        check_group_refs(manifest, groups, report)

        check_slot_modules(manifest, report)

        known = registry_context()
        if known is None:
            report.i("D4", "注册表不可用，跳过悬空 ID 检查（accepts / inputs）")
        check_modules(manifest, report, known)
        check_options(manifest, report)
        check_data(manifest, report)

        check_nodes(manifest, report)
        check_layout(manifest, motions, motions_usable, report, known)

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
        base = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates"
        )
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
        print(
            "不合规：%d 条 FAIL / %d 条提示（共 %d 份主题）"
            % (total_fail, total_warn, len(targets))
        )
        return 1
    print("全部通过：%d 份主题，%d 条提示" % (len(targets), total_warn))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
