"""Assemble the HTML document used by report previews and site packaging."""

from __future__ import annotations

import base64
from collections import Counter
import json
from copy import deepcopy
from functools import lru_cache
import mimetypes
import re
import stat
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

#: 主题 id 的形状。它会被拼进文件路径，必须比任何用户输入都严格。
TEMPLATE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

#: 主题根目录的名字（与 web/dist 同级，由打包脚本拷到 exe 旁边）。
TEMPLATES_DIRNAME = "templates"

#: 主题目录里的固定文件名。只有清单与共享层目录是固定的 —— 入口 HTML 与
#: 样式/脚本文件名由清单的 entry 声明，见 resolve_entry()。
MANIFEST_NAME = "manifest.json"
SHARED_DIRNAME = "_shared"

#: HTML 里必须原样出现的四个锚点。前三个是位置标记（填什么由平台决定），
#: 后两个里 STYLE_ANCHOR / APP_ANCHOR 是**槽位**：主题写哪个文件都行，
#: 平台把 entry.styles / entry.scripts 全部拼好后填进来。
#: 共享层按**出现顺序**收集，不排序。
STYLE_ANCHOR = '<link rel="stylesheet" href="./style.css">'
DATA_ANCHOR = '<script src="./data.js"></script>'
LAYOUT_ANCHOR = '<script src="./layout.js"></script>'
APP_ANCHOR = '<script src="./renderers.js"></script>'

#: 共享层的引用形状。主题只能引 ../_shared/ 下的文件 —— 引外部 URL 会在最后
#: 的外链兜底检查里被拒（单文件拷出去就散架）。
_SHARED_REF = re.compile(r'<script src="\.\./_shared/([A-Za-z0-9_.-]+\.js)"></script>')
READER_ROOT = re.compile(r'<html\b[^>]*\sdata-report-reader(?=\s|=|>)', re.IGNORECASE)

#: 脚本应直接内联。链接允许使用 data: URI，例如报告图标和许可证。
_EXTERNAL_REF = re.compile(
    r"""<script\b[^<>]*?\ssrc\s*=|<link\b[^<>]*?\shref\s*=(?!\s*['"]?data:)""",
    re.IGNORECASE,
)

#: 启动块的标记名。按它定位整块 script 并替换。
_BOOT_MARK = "__REPORT_BOOT_MANUAL__"

#: CSS / HTML 里引用包内资源的形状：url(./assets/x.png)、src="./assets/x.png" 等。
#: 单文件成品不能有外部引用，所以这些都要换成 data: URI。
_CSS_URL = re.compile(r"""url\(\s*(['"]?)([^'")]+)\1\s*\)""")
_HTML_ATTR = re.compile(r"""\b(src|href)\s*=\s*(['"])([^'"]+)\2""")

#: 资源内联上限。超了直接报错而不是悄悄跳过 —— 单文件成品里留一个坏链接
#: 比报错难查得多（要用户自己打开控制台才会发现图没了）。
ASSET_MAX_BYTES = 8 * 1024 * 1024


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
    if not TEMPLATE_ID_RE.fullmatch(name):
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
    if not (resolved / MANIFEST_NAME).is_file():
        raise TemplateError("主题 %s 缺 %s" % (name, MANIFEST_NAME))
    return target


def resolve_entry(base: Path, manifest: Mapping[str, Any]) -> Tuple[Path, List[Path], List[Path]]:
    """Resolve the declared document and its ordered styles and scripts."""
    entry = manifest.get("entry")
    if not isinstance(entry, Mapping):
        raise TemplateError("主题必须声明 entry")
    document = entry.get("document")
    if not isinstance(document, str) or not document.strip():
        raise TemplateError("entry.document 必须是包内文档路径")

    def files(key: str) -> List[Path]:
        raw = entry.get(key)
        if not isinstance(raw, list) or any(not isinstance(item, str) or not item.strip() for item in raw):
            raise TemplateError("entry.%s 必须是文件路径数组" % key)
        return [_safe_member(base, item.strip(), "entry.%s" % key) for item in raw]

    return _safe_member(base, document.strip(), "entry.document"), files("styles"), files("scripts")


def _safe_member(base: Path, path: object, what: str) -> Path:
    """把清单里的包内相对路径变成绝对路径，并确认它没跑出主题目录。"""

    text = str(path or "").strip()
    if not text:
        raise TemplateError("%s 里有空路径" % what)
    raw = Path(text)
    if raw.is_absolute() or any(part == ".." for part in raw.parts):
        raise TemplateError("%s 必须是包内相对路径: %s" % (what, text))
    target = base / raw
    try:
        resolved = target.resolve()
        base_resolved = base.resolve()
    except OSError as exc:  # pragma: no cover - 极端文件系统错误
        raise TemplateError("%s 读不出来: %s" % (what, text)) from exc
    if resolved != base_resolved and base_resolved not in resolved.parents:
        raise TemplateError("%s 跑出了主题目录: %s" % (what, text))
    return target


# ------------------------------------------------------------------ 清单


def read_manifest(base: Path) -> Dict[str, Any]:
    """读 manifest.json。坏 JSON 与缺文件都算主题损坏，不吞。"""

    path = _safe_member(base, MANIFEST_NAME, "模板清单")
    return deepcopy(_read_manifest_revision(path, base.name, _manifest_stamp(path)))


def _manifest_stamp(path: Path) -> tuple[int, int, int]:
    try:
        info = path.stat()
    except OSError as exc:
        raise TemplateError("主题缺 %s：%s" % (MANIFEST_NAME, path)) from exc
    return info.st_mtime_ns, info.st_ctime_ns, info.st_size


@lru_cache(maxsize=4)
def _read_manifest_revision(path: Path, template_id: str, _revision: tuple[int, int, int]) -> Dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeError as exc:
        raise TemplateError("模板清单必须使用 UTF-8：" + template_id) from exc
    except OSError as exc:
        raise TemplateError("主题缺 %s：%s" % (MANIFEST_NAME, path)) from exc
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TemplateError("%s 不是合法 JSON：%s" % (MANIFEST_NAME, exc)) from exc
    if not isinstance(manifest, dict):
        raise TemplateError("%s 必须是一个 JSON 对象" % MANIFEST_NAME)
    if manifest.get("id") != template_id:
        raise TemplateError("模板标识必须与目录名一致：" + template_id)
    from ..compose.manifest import LayoutError, normalize_manifest
    try:
        return normalize_manifest(manifest)
    except LayoutError as error:
        raise TemplateError(str(error)) from None


def _runtime_files(base: Path, manifest: Mapping[str, Any]) -> tuple[Path, ...]:
    document, styles, scripts = resolve_entry(base, manifest)
    assets = [_safe_member(base, asset["path"], "assets") for asset in manifest.get("assets", [])]
    return document, *styles, *scripts, *assets


def runtime_revision(base: Path, manifest: Mapping[str, Any]):
    files = _runtime_files(base, manifest)
    # Shared scripts, styles and catalogs can also change the exported site.
    shared = sorted(path for path in (base.parent / SHARED_DIRNAME).rglob("*") if path.is_file())
    return [(str(path), _manifest_stamp(path)) for path in (*files, *shared)]


def _require_runtime_files(base: Path, files: tuple[Path, ...]) -> None:
    for path in files:
        if not path.is_file():
            raise TemplateError("模板缺少文件：" + path.relative_to(base).as_posix())


def installed_manifest(base: Path) -> Dict[str, Any]:
    """Read a theme package whose declared runtime files are present."""
    manifest = read_manifest(base)
    _require_runtime_files(base, _runtime_files(base, manifest))
    return manifest


def _theme_colors(manifest: Mapping[str, Any]) -> Dict[str, str]:
    """前端选主题时只认这两个色 —— 有就用，没有就是空串。"""

    theme = manifest.get("theme")
    theme = theme if isinstance(theme, Mapping) else {}
    return {
        "accent": str(theme.get("accent") or ""),
        "accent2": str(theme.get("accent2") or ""),
    }


def count_scenes(manifest: Mapping[str, Any], plan: str = "defaultPlan") -> int:
    """默认版式一共几屏。只数结构，不解析数据 —— 主题没有任何数据时也是这个数。

    屏的定义见 templates/_toolkit/CONTRACT.md：一个 full 内容模块就是一屏；一个背景模块
    （half 开两槽 / third 开三槽）也是一屏。子组原地展开，不额外占屏。

    只读结构不读数据，所以这里不需要 items —— 主题列表页要显示的「屏数」
    在报告还没生成时也得有值。
    """

    groups = manifest.get("groups")
    groups = groups if isinstance(groups, Mapping) else {}
    roots = manifest.get(plan)
    if not isinstance(roots, list):
        return 0
    def count(nodes, stack=()):
        if len(stack) > 8:
            return 0
        total = 0
        for node in nodes:
            if not isinstance(node, Mapping):
                continue
            if "items" in node:
                total += count(node["items"], stack)
            elif node.get("group"):
                group_id = node["group"]
                if group_id not in stack:
                    total += count(groups.get(group_id, {}).get("items", []), stack + (group_id,))
            else:
                total += 1
        return total
    return count(roots)


def _module_row(module_id: str, spec: Any) -> Dict[str, Any]:
    """一个模板模块的声明。"""

    spec = spec if isinstance(spec, Mapping) else {}
    accepts = spec.get("accepts")
    accepts = list(accepts) if isinstance(accepts, list) else []
    accepts = [name for name in accepts if name]
    inputs = spec.get("inputs")
    inputs = dict(inputs) if isinstance(inputs, Mapping) else {}
    inputs = {key: value for key, value in inputs.items() if value}
    options = spec.get("options")
    options = options if isinstance(options, Mapping) else {}
    data = spec.get("data")
    data = data if isinstance(data, Mapping) else {}
    return {
        "id": module_id,
        "tier": str(spec.get("tier") or ""),
        "label": str(spec.get("name", spec.get("label")) or ""),
        "renderer": str(spec.get("renderer") or ""),
        "scope": spec.get("scope", "group"),
        "review": spec.get("review", "primary"),
        "inputs": inputs,
        "optionalInputs": list(spec.get("optionalInputs") or ()),
        "accepts": accepts,
        "options": {
            str(key): dict(value)
            for key, value in options.items()
            if isinstance(value, Mapping)
        },
        "data": {str(key): value for key, value in data.items()},
        "dataControls": list(spec.get("dataControls", [])),
    }


def _slot_module_row(background_id: str, spec: Any) -> Dict[str, Any]:
    """一个整页槽位结构模块及其有序行槽。"""

    spec = spec if isinstance(spec, Mapping) else {}
    return {
        "id": background_id,
        "tier": str(spec.get("tier") or ""),
        "label": str(spec.get("name", spec.get("label")) or ""),
        "renderer": str(spec.get("renderer") or ""),
        "slots": [str(slot) for slot in spec.get("slots", []) if isinstance(slot, str)],
    }


def _group_row(group_id: str, spec: Any) -> Dict[str, Any]:
    """一个模块组：它自己的动效声明，以及条目清单。"""

    spec = spec if isinstance(spec, Mapping) else {}
    return {
        "scope": spec.get("scope", "group"),
        "id": group_id,
        "name": str(spec.get("name") or group_id),
        "motion": spec.get("motion"),
        "items": [dict(item) for item in spec.get("items", []) if isinstance(item, Mapping)],
    }


def template_preview(base: Path) -> Path | None:
    """Resolve the template picker's local cover image."""

    try:
        path = _safe_member(base, "preview.webp", "模板预览")
        return path if path.is_file() else None
    except (TemplateError, OSError):
        return None


def _content_examples(nodes, groups, modules) -> list[str]:
    """Give the picker a few chapter or data page names from the default layout."""
    examples: list[str] = []

    def collect(items):
        for node in items:
            if len(examples) == 3:
                return
            if node.get("hidden"):
                continue
            if "items" in node:
                collect(node["items"])
            elif node.get("group"):
                add_name(groups.get(node["group"], {}))
            else:
                for slot in node.get("modules", [node]):
                    if not slot.get("hidden"):
                        entry = modules.get(slot.get("module"), {})
                        if entry.get("inputs") or entry.get("accepts"):
                            add_name(entry)

    def add_name(entry):
        name = entry.get("name") or entry.get("label")
        if len(examples) < 3 and isinstance(name, str):
            name = name.strip()
            if name and name not in examples:
                examples.append(name)

    collect(nodes)
    return examples


def _facade(base: Path, manifest: Mapping[str, Any]) -> Dict[str, Any]:
    """一份主题的门面字段。列表与详情共用，免得两处漂。"""

    from ..compose.coverage import gallery_coverage
    from .analysis import PROJECT_NAME

    modules = manifest.get("modules")
    modules = modules if isinstance(modules, Mapping) else {}
    slot_modules = manifest.get("slotModules")
    slot_modules = slot_modules if isinstance(slot_modules, Mapping) else {}
    groups = manifest.get("groups")
    groups = groups if isinstance(groups, Mapping) else {}
    author = manifest.get("author", {})
    row: Dict[str, Any] = {
        "id": base.name,
        "name": str(manifest.get("name") or base.name),
        "default": bool(manifest.get("default")),
        "tagline": str(manifest.get("tagline") or ""),
        "description": str(manifest.get("description") or ""),
        "author": author.get("name", PROJECT_NAME),
        "updatedAt": manifest.get("updatedAt", ""),
        "coverage": gallery_coverage(manifest),
        "scenes": count_scenes(manifest),
        "personalScenes": count_scenes(manifest, "personalPlan"),
        "contentExamples": _content_examples(manifest.get("defaultPlan", []), groups, modules),
        "posterScopes": list(manifest.get("posterScopes", [])),
        "modules": len(modules),
        "slotModules": len(slot_modules),
        "groups": len(groups),
    }
    if "url" in author:
        row["authorUrl"] = author["url"]
    row["version"] = manifest["version"]
    row.update(_theme_colors(manifest))
    return row


@lru_cache(maxsize=32)
def _catalogue_revision(base: Path, path: Path, revision: tuple[int, int, int]):
    # The catalogue borrows the normalized manifest read-only.
    manifest = _read_manifest_revision(path, base.name, revision)
    files = (*_runtime_files(base, manifest), path)
    directories = {base}
    for member in files:
        directories.update(parent for parent in member.parents if parent.is_relative_to(base))
    return _facade(base, manifest), files, tuple(directories)


def _plain_member(path: Path, predicate) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    # Linked paths need full containment checks on every lookup.
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return predicate(info.st_mode) and not reparse


def template_summary(template_id: object, root: Optional[Path] = None) -> Dict[str, Any]:
    """Read card metadata and check that the declared files still exist."""
    base = template_dir(template_id, root)
    path = _safe_member(base, MANIFEST_NAME, "模板清单")
    row, files, directories = _catalogue_revision(base, path, _manifest_stamp(path))
    if not all(_plain_member(directory, stat.S_ISDIR) for directory in directories) or not all(
        _plain_member(member, stat.S_ISREG) for member in files
    ):
        row = _facade(base, installed_manifest(base))
    return {
        **row, "contentExamples": row["contentExamples"].copy(), "posterScopes": row["posterScopes"].copy(),
        "coverage": row["coverage"].copy(),
        "hasPreview": template_preview(base) is not None,
    }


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
            if not TEMPLATE_ID_RE.fullmatch(entry.name):
                continue
            rows.append(template_summary(entry.name, base))
        except (TemplateError, OSError):
            continue
    #: 默认主题排第一，其余按目录名。reverse=True 是为了让 True 排在 False 前面：
    #: 这里用同一趟排序，不先分桶再拼 —— 两趟拼会丢掉同档内的名字序。
    rows.sort(key=lambda row: (not row.get("default"), str(row.get("id") or "")))
    return rows


def template_detail(template_id: object, root: Optional[Path] = None) -> Dict[str, Any]:
    """单个主题的门面字段 + 素材库（模块 / 槽位模块 / 模块组 / 动效名）。

    编辑器用它画左栏「素材库」。这里**不解析版式** —— 版式要靠数据才能解析
    （哪个模块画哪一项、有没有这一项的数据），那是 layout.build 的事，
    由预览接口按需算。
    """

    base = template_dir(template_id, root)
    manifest = installed_manifest(base)
    row = _facade(base, manifest)
    row["hasPreview"] = template_preview(base) is not None

    modules = manifest.get("modules")
    modules = modules if isinstance(modules, Mapping) else {}
    slot_modules = manifest.get("slotModules")
    slot_modules = slot_modules if isinstance(slot_modules, Mapping) else {}
    groups = manifest.get("groups")
    groups = groups if isinstance(groups, Mapping) else {}
    motions = manifest.get("motions")
    motions = motions if isinstance(motions, Mapping) else {}

    row["catalog"] = {
        "modules": [_module_row(str(key), value) for key, value in modules.items()],
        "slotModules": [
            _slot_module_row(str(key), value) for key, value in slot_modules.items()
        ],
        "groups": [_group_row(str(key), value) for key, value in groups.items()],
        "motions": [str(key) for key in motions.keys()],
        "defaultMotion": str(manifest.get("defaultMotion") or ""),
        "defaultPlan": manifest.get("defaultPlan") or [],
        "personalPlan": manifest.get("personalPlan") or [],
        "page": dict(manifest.get("page") or {}),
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

    三个必须挡的东西：

    * 字符串里的 </script> 会提前结束脚本块 —— 把 </ 转义成 <\\/；
    * 其余 < 转成 \\u003c：数据里的 HTML 文本（例如聊天原文里的 <link ...>）
      不会被单文件兜底检查误认成真实外链；
    * U+2028 / U+2029 在 JS 字符串字面量里是非法的行终止符（JSON 允许），
      不转义会让整段脚本语法错误。

    ensure_ascii=False 是为了让中文在源码里可读 —— 排查问题时省一步解码。
    """

    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = re.sub(r"<(?!\/)", r"\\u003c", text)
    text = text.replace("</", "<\\/")
    return text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _asset_assignment(assets: Mapping[str, str], url_prefix=None, *, manifest_paths=False) -> str:
    """Keep the public resource table, sharing preview URL prefixes on the wire."""
    if url_prefix is not None:
        paths = ("(window.__REPORT_TEMPLATE__.assets||[]).map(function(asset){"
                 "return asset.path.replace(/^[./]+/,'');})") if manifest_paths else _embed(list(assets))
        # Match urllib.parse.quote(..., safe='/'), including unusual declared paths.
        return ("window.__REPORT_ASSETS__ = Object.fromEntries(%s.map(function(path){"
                "return [path,%s+encodeURIComponent(path).replace(/[!'()*]/g,function(c){"
                "return '%%'+c.charCodeAt(0).toString(16).toUpperCase();}).replace(/%%2F/g,'/')];}));\n"
                % (paths, _embed(url_prefix)))
    return "window.__REPORT_ASSETS__ = %s;\n" % _embed(dict(assets))


def _manifest_expression(manifest: Mapping[str, Any]) -> str:
    """Share repeated metadata strings on the wire, restoring the exact public object."""
    counts = Counter()

    def visit(value):
        if isinstance(value, str):
            counts[value] += 1
        elif isinstance(value, Mapping):
            for child in value.values():
                visit(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                visit(child)

    visit(manifest)
    plain = _embed(dict(manifest))
    # Prefer a one-byte marker, reserving it only if no authored string uses it.
    marker = next((prefix for prefix in ('~', '\0')
                   if not any(value.startswith(prefix) for value in counts)), None)
    if marker is None:
        return plain
    strings = []
    indexes = {}
    for value in sorted(counts, key=counts.get, reverse=True):
        count = counts[value]
        if count < 2:
            break
        reference = marker + str(len(strings))
        value_size = len(_embed(value).encode('utf8'))
        reference_size = len(_embed(reference).encode('utf8'))
        if (value_size - reference_size) * count > value_size + 1:
            indexes[value] = reference
            strings.append(value)

    def packed(value):
        if isinstance(value, str):
            return indexes.get(value, value)
        if isinstance(value, Mapping):
            return {key: packed(child) for key, child in value.items()}
        if isinstance(value, (list, tuple)):
            return [packed(child) for child in value]
        return value

    expression = ("(function(){var strings=%s;function restore(value){"
                  "if(typeof value==='string'&&value.charAt(0)===%s)return strings[Number(value.slice(1))];"
                  "if(Array.isArray(value))return value.map(restore);"
                  "if(value&&typeof value==='object')Object.keys(value).forEach(function(key){value[key]=restore(value[key]);});"
                  "return value;}return restore(%s);})()"
                  % (_embed(strings), _embed(marker), _embed(packed(manifest))))
    return expression if len(plain.encode('utf8')) - len(expression.encode('utf8')) >= 2048 else plain


def _style_block(style: str, assets: Mapping[str, str]) -> Tuple[str, bool]:
    """Share large CSS resources with the JS table instead of embedding them twice.

    The style is installed synchronously in the head, before report rendering. Static
    site packaging carries this script through the same offline script transport.
    Small styles retain their readable, ordinary style element.
    """
    shared = {value: key for key, value in assets.items()
              if len(value) >= 65_536 and value.startswith("data:") and value in style}
    if not shared:
        return "<style>\n%s\n</style>" % style, False
    chunks = [(False, style)]
    for value, key in shared.items():
        replaced = []
        for reference, chunk in chunks:
            if reference:
                replaced.append((reference, chunk))
                continue
            for index, literal in enumerate(chunk.split(value)):
                if index:
                    replaced.append((True, key))
                replaced.append((False, literal))
        chunks = replaced
    parts = ["window.__REPORT_ASSETS__[%s]" % _embed(chunk) if reference else _embed(chunk)
             for reference, chunk in chunks]
    return ("<script>\n" + _asset_assignment(assets) +
            "(function(){var style=document.createElement('style');style.textContent=" +
            "+".join(parts) + ";document.head.appendChild(style);})();\n</script>", True)


def _boot_block(manifest: Mapping[str, Any], assets: Optional[Mapping[str, str]] = None,
                *, assets_ready=False, asset_url_prefix=None) -> str:
    """启动块的正文。

    写入 `__REPORT_BOOT_MANUAL__ = true`、内联的 `__REPORT_TEMPLATE__`，以及
    主题声明的资源表 `__REPORT_ASSETS__`（包内路径 → data: URI）。真正开演
    由主题自己的脚本负责：它检查这个标志，然后调 `QQ_STAGE.start()` 一次。
    舞台自身没有任何自动 boot 逻辑，所以这里是唯一的一次启动。
    """

    parts = [
        "<script>\n",
        "window.__REPORT_BOOT_MANUAL__ = true;\n",
        "window.__REPORT_TEMPLATE__ = %s;\n" % _manifest_expression(manifest),
        "" if assets_ready else _asset_assignment(assets or {}, asset_url_prefix, manifest_paths=True),
        "</script>",
    ]
    return "".join(parts)


def _replace_boot_block(
    html: str,
    manifest: Mapping[str, Any],
    assets: Optional[Mapping[str, str]] = None,
    *, assets_ready=False, asset_url_prefix=None,
) -> str:
    """把主题里那个占位启动块整块换成真的启动块。

    定位方式是按标记名找：先找到 __REPORT_BOOT_MANUAL__ 出现的位置，再从那里
    向左找最近的 script 开标签、向右找最近的收尾标签。这样主题的入口 HTML
    里写什么占位内容都不影响。
    """

    at = html.find(_BOOT_MARK)
    if at < 0:
        raise TemplateError("主题的 entry.document 里没有启动块（缺 %s）" % _BOOT_MARK)
    head = html.rfind("<script>", 0, at)
    if head < 0:
        raise TemplateError("启动块不在 <script> 里")
    tail = html.find("</script>", at)
    if tail < 0:
        raise TemplateError("启动块没有收尾标签")
    return html[:head] + _boot_block(manifest, assets, assets_ready=assets_ready,
                                    asset_url_prefix=asset_url_prefix) + html[tail + len("</script>"):]


#: 向上找共享层目录时最多爬几层。正式主题是 `<root>/<id>/`（一层），开发工作区是
#: `<root>/_workshop/<id>/`（两层），再厚的嵌套就是写错了，不该无限往上爬。
_SHARED_MAX_DEPTH = 4


def _find_shared(base: Path, name: str, *, directory=False) -> Path:
    """从主题目录往上找 `_shared/<name>`。

    共享层不在主题目录里面，而在它的**祖先**目录里：正式主题是
    `templates/<id>/` → `templates/_shared/`，开发工作区是
    `templates/_workshop/<id>/` → `templates/_shared/`。所以这里一层层往上爬，
    找到哪个祖先目录里有这个文件就用哪个 —— 主题写的一律是
    `../_shared/xxx.js`，位置由平台负责解析，工作区与正式主题共用同一套写法，
    发布时一行都不用改。
    """

    current = base.parent
    for _ in range(_SHARED_MAX_DEPTH):
        candidate = current / SHARED_DIRNAME / name
        if (candidate.is_dir() if directory else candidate.is_file()):
            return candidate
        if current.parent == current:  #: 到盘符根了，再往上没意义
            break
        current = current.parent
    raise TemplateError(
        "主题引用了不存在的共享层文件：%s（从 %s 往上找了 %d 层都没有 %s/%s）"
        % (name, base, _SHARED_MAX_DEPTH, SHARED_DIRNAME, name)
    )


def _inline_shared(html: str, base: Path) -> str:
    """按 index.html 里的**出现顺序**把共享层逐个内联。

    顺序即依赖：舞台必须在主题的 app.js 之前加载完。所以这里照抄出现顺序，
    不排序。**同一份共享层只允许被引一次** —— 每替换一个就把那一行标签换掉，
    所以引两次时第二次再也找不到那行标签，_swap 会抛「锚点不存在」。
    同一份被引两次本来就是主题写错了：脚本会执行两遍，注册表被覆盖第二次。
    """

    for name in _SHARED_REF.findall(html):
        path = _find_shared(base, name)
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


def _read_text(path: Path, what: str) -> str:
    """读一份主题文件。读不出来就报错并说出是哪个声明项 —— 缺文件不该表现为白屏。"""

    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateError("%s 读不出来：%s（%s）" % (what, path.name, exc)) from exc


def _join_files(chunks: List[Tuple[str, str]], kind: str) -> str:
    """把若干份样式/脚本拼成一段。

    拼之前加一行来源注释，成品里出问题能一眼看出是哪一份文件写的。样式按
    CSS 注释、脚本按 JS 注释，各自合法。
    """

    if not chunks:
        return ""
    if kind == "css":
        return "\n\n".join("/* %s */\n%s" % (name, body) for name, body in chunks)
    return "\n\n".join("/* %s */\n%s" % (name, body) for name, body in chunks)


def asset_media_type(path: Path) -> str:
    # Older Windows MIME tables do not know WebP or WOFF2.
    explicit = {'.webp': 'image/webp', '.woff2': 'font/woff2'}
    return explicit.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or 'application/octet-stream'


def _asset_table(base: Path, manifest: Mapping[str, Any], url_prefix=None) -> Dict[str, str]:
    """把清单声明的 assets 读成 data: URI，返回「包内路径 → data URI」。

    `assets` 以前只有校验器检查形状、没有任何代码读它 —— 作者照标准声明了
    图片，成品里却只有一个指向包内的相对链接（单文件拷出去就 404）。这里补上
    真正的读取与内联。上限见 ASSET_MAX_BYTES：超了直接报错，不悄悄跳过。
    """

    raw = manifest.get("assets")
    if not isinstance(raw, list) or not raw:
        return {}
    table: Dict[str, str] = {}
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        asset_id = str(item.get("id") or "").strip()
        declared = str(item.get("path") or "").strip()
        if not declared:
            continue
        path = _safe_member(base, declared, "assets.%s.path" % (asset_id or declared))
        if url_prefix is not None:
            from urllib.parse import quote
            table[declared.lstrip("./")] = url_prefix + quote(declared.lstrip("./"), safe="/")
            continue
        try:
            payload = path.read_bytes()
        except OSError as exc:
            raise TemplateError("资源读不出来：%s（%s）" % (declared, exc)) from exc
        if len(payload) > ASSET_MAX_BYTES:
            raise TemplateError(
                "资源 %s 有 %d 字节，超过内联上限 %d —— 单文件成品不能带这么大的资源"
                % (declared, len(payload), ASSET_MAX_BYTES)
            )
        mime = asset_media_type(path)
        encoded = base64.b64encode(payload).decode("ascii")
        table[declared.lstrip("./")] = "data:%s;base64,%s" % (mime, encoded)
    return table


def _resolve_member_ref(ref: str) -> str:
    """把 text 里出现的引用规范化成「包内路径」，好和 assets 表对上。

    只认 `./xxx` 与 `xxx` 这种相对写法；绝对路径、协议头、`#hash`、绝对 URL
    一律原样返回（不去碰它，外链会在最后被兜底检查抓到）。
    """

    text = ref.strip()
    if not text or text.startswith(("#", "/", "data:", "blob:")):
        return ""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", text):
        return ""
    while text.startswith("./"):
        text = text[2:]
    return text


def _inline_assets_in_css(css: str, table: Mapping[str, str]) -> str:
    """把 CSS 里 url(...) 引用到的已声明资源换成 data: URI。"""

    if not table:
        return css

    def swap(match: "re.Match[str]") -> str:
        key = _resolve_member_ref(match.group(2))
        if key and key in table:
            return 'url("%s")' % table[key]
        return match.group(0)

    return _CSS_URL.sub(swap, css)


def _inline_assets_in_html(html: str, table: Mapping[str, str]) -> str:
    """把 HTML 里 src/href 指向已声明资源的属性换成 data: URI。"""

    if not table:
        return html

    def swap(match: "re.Match[str]") -> str:
        key = _resolve_member_ref(match.group(3))
        if key and key in table:
            return '%s="%s"' % (match.group(1), table[key])
        return match.group(0)

    return _HTML_ATTR.sub(swap, html)


def render(
    template_id: object,
    data: Mapping[str, Any],
    layout: Mapping[str, Any],
    root: Optional[Path] = None,
    *, asset_url_prefix=None, deferred_scenes=False,
) -> str:
    """把一份报告 + 一棵解析好的版式树，渲染成一个自包含的 HTML 字符串。

    layout 是 layout.build() 的返回值（含 scenes / issues / motion）。
    **必须由调用方算好**：同一个主题、同一份数据，「默认版式」与「用户自定义
    版式」算出来的屏树不同，渲染层不该重新猜一遍。

    依次做七件事：读入口与 entry 声明的文件 → 内联资源 → 填样式槽 →
    内联共享层 → 内联数据 → 内联版式 → 填脚本槽 → 换启动块。最后兜底检查
    有没有漏掉的外部引用。
    """

    base = template_dir(template_id, root)
    manifest = read_manifest(base)
    html_path, style_paths, script_paths = resolve_entry(base, manifest)

    html = _read_text(html_path, "entry.document")
    html = html.replace("</head>", '<meta name="referrer" content="no-referrer"></head>', 1)
    styles = [(path.name, _read_text(path, "entry.styles")) for path in style_paths]
    if READER_ROOT.search(html):
        shared_reader = _find_shared(base, "reader.css")
        styles.insert(0, (shared_reader.name, _read_text(shared_reader, "shared reader")))
    scripts = [(path.name, _read_text(path, "entry.scripts")) for path in script_paths]

    from .shared_assets import prepare as prepare_shared

    shared = prepare_shared(_find_shared(base, 'assets', directory=True).parent.parent, manifest, data, layout,
                            preview=asset_url_prefix is not None, deferred_scenes=deferred_scenes) if (
        manifest.get('sharedAssets') or any(m.get('sharedAssets') for m in manifest.get('modules', {}).values())
    ) else {}
    if shared:
        data = {**data, 'sharedAssets': shared}
    assets = _asset_table(base, manifest, asset_url_prefix)
    html = _inline_assets_in_html(html, assets)
    style = _inline_assets_in_css(_join_files(styles, "css"), assets)
    app = _join_files(scripts, "js")

    style_block, assets_ready = _style_block(style, assets)
    html = _swap(html, STYLE_ANCHOR, style_block)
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
    html = _replace_boot_block(html, manifest, assets, assets_ready=assets_ready,
                               asset_url_prefix=asset_url_prefix)

    preview = asset_url_prefix is not None
    document = _report_head(html, data, assets, preview=preview)
    # Preview metadata can link to assets served by the local app.
    leftover = _EXTERNAL_REF.search(html if preview else document)
    if leftover:
        raise TemplateError("单文件版里还有外部引用没内联掉：%s" % leftover.group(0))
    return document


def _report_head(document, data, assets, *, preview):
    """Resolve opt-in metadata in the HTML itself for readers without JavaScript."""
    from html import escape

    marker = '<!-- report-share-identity -->'
    if marker in document:
        group = data.get('group', {})
        hidden = set(data.get('privacy', {}).get('hide', []))
        name = ' '.join(str(group.get('name') or '').split())
        if name and 'group_name' not in hidden:
            title = escape(f'{name} · 群聊回顾', quote=True)
            document = re.sub(r'<title>[^<]*</title>', lambda _: f'<title>{title}</title>', document, count=1)
            document = re.sub(r'(<meta property="og:title" content=")[^"]*',
                              lambda match: match[1] + title, document, count=1)
        icon = assets.get('assets/emoji/trophy.png')
        if not preview and not hidden.intersection({'group_name', 'group_id', 'avatar'}):
            local_icon = group.get('avatarUrl') if isinstance(group.get('avatarUrl'), str) and group['avatarUrl'].startswith('data:image/') else None
            if local_icon:
                icon = local_icon
            else:
                from .raster_avatars import group_avatar
                icon = group_avatar(str(group.get('id') or '')) or icon
        document = document.replace(marker, f'<link rel="icon" href="{escape(icon)}">' if icon else '', 1)

    def license_link(match):
        asset = assets.get(match[1])
        return f'<link rel="license" href="{escape(asset)}">' if asset else ''

    return re.sub(r'<!-- report-license ([^ ]+) -->', license_link, document)
