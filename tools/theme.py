# -*- coding: utf-8 -*-
"""主题开发工作台：把「在 _workshop 里写主题」的全流程收成一条命令。

用法（在 repo/ 下执行）：

    python tools/theme.py list
    python tools/theme.py new  my-theme
    python tools/theme.py refs my-theme
    python tools/theme.py render my-theme --pages 1,2,3
    python tools/theme.py shoot  my-theme --pages 1,3
    python tools/theme.py shoot  my-theme --variant 暖调=variants/warm.css
    python tools/theme.py check  my-theme
    python tools/theme.py publish my-theme

三条产线（谁写谁，见 ../docs/PLAN-THEME-STUDIO.md §1，与 _toolkit/AGENT.md 同口径）：

    templates/_toolkit/            套件本体：手册、规则、数据集 —— **只读**
    templates/_workshop/<id>/      开发工作区：主题文件 + .devlog + shots —— agent 可写
    templates/_workshop/refs/<id>/ 参考投放区：用户把参考图 / 文案丢这里 —— agent 只读
    templates/<id>/                正式主题：只有 publish 会写，运行时才加载

为什么工作区主题能被渲染：`app.render.templates._inline_shared()` 现在会从主题目录
**向上**找 `_shared/`（最多 4 层）。所以 `templates/_workshop/<id>/index.html` 里写的
`<script src="../_shared/stage.js"></script>` 与正式主题完全一样，发布时一个字都不用改。

为什么不复用 `tools/preview.py`：它只会渲染 `templates/` 下的正式主题（没有 root 参数）。
这里直接调 `templates.render(..., root=WORKSHOP)`，走同一份渲染代码，只是换个根目录。

`shoot` 是本工具里唯一的重活：它要真的开一个浏览器把成品画出来再截图。playwright
**不是**本项目的运行期依赖（它是可选的开发工具），没装就给一句人话，不要让作者对着
一坨 ImportError 猜。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.render import layout as layout_module  # noqa: E402
from app.render import templates as templates_module  # noqa: E402

#: 主题目录（正式主题住在这里）。
THEMES = ROOT / "templates"
#: 开发工作区。`_` 开头 ⇒ list_templates() 不当主题、构建包不带出去。
WORKSHOP = THEMES / "_workshop"
#: 参考投放区。用户往这里丢图，agent 只读。
REFS = WORKSHOP / "refs"
#: 套件本体（只读）。
TOOLKIT = THEMES / "_toolkit"
#: 套件自带的数据包：每次渲染都拿同一份数据，改样式才看得出差别。
DATASET = TOOLKIT / "dataset" / "report.json"

#: 与 check_theme.py 的 T3 同一条正则 —— 脚手架不能生下就 FAIL。
ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
#: manifest.json 里 entry 的缺省三件（与 app/render/templates.py 一致）。
ENTRY_FILES = ("manifest.json",)


# --------------------------------------------------------------------------- 基础


def die(message: str) -> "NoReturn":  # noqa: F821
    raise SystemExit(message)


def require_id(raw: str) -> str:
    """卡主题 id 的形状。做在入口，是为了不让作者先建目录再吃 T3。"""

    theme_id = (raw or "").strip()
    if not ID_RE.match(theme_id):
        die(
            "主题 id 不合法：%r\n"
            "规则：小写字母开头，只含小写字母 / 数字 / 连字符，长度 2–32。\n"
            "例：my-theme、night-run、paper-02" % raw
        )
    return theme_id


def workshop_dir(theme_id: str) -> Path:
    return WORKSHOP / theme_id


def refs_dir(theme_id: str) -> Path:
    return REFS / theme_id


def published_dir(theme_id: str) -> Path:
    return THEMES / theme_id


def theme_source(raw: str) -> Path:
    """`--from` 指向的主题目录：先看工作区，再看正式主题。

    两边同名时**先工作区** —— 作者通常是想「照着手上这一版再开一份」，
    而不是照着已经发布出去、可能更旧的那一份。
    """

    theme_id = require_id(raw)
    for folder in (workshop_dir(theme_id), published_dir(theme_id)):
        if (folder / "manifest.json").is_file():
            return folder
    die(
        "`--from %s` 找不到这个主题。\n"
        "工作区里没有 %s，templates/%s/ 里也没有。\n"
        "跑 `python tools/theme.py list` 看现在有哪些。" % (raw, theme_id, theme_id)
    )


def require_workshop(theme_id: str) -> Path:
    """取工作区主题目录；不存在就先把话说明白，别让后面报 FileNotFoundError。"""

    folder = workshop_dir(theme_id)
    if not (folder / "manifest.json").is_file():
        extra = ""
        if published_dir(theme_id).is_dir():
            extra = (
                "\n注意：templates/%s/ 里有一份**已发布**的同名主题。工作区改它没用 —— "
                "publish 之后正式主题是独立的一份拷贝，二次开发要先 "
                "`python tools/theme.py new %s`（或在工作区里接着改再 publish --force）。"
                % (theme_id, theme_id)
            )
        die(
            "工作区里没有主题 %r（找的是 %s）。\n先跑 `python tools/theme.py new %s`。%s"
            % (theme_id, folder, theme_id, extra)
        )
    return folder


def entry_files(folder: Path, manifest: Dict[str, Any]) -> Tuple[Path, List[Path], List[Path]]:
    """entry 声明的入口 + 样式 + 脚本（与产品代码同一套解析，不重复实现）。"""

    return templates_module.resolve_entry(folder, manifest)


def read_theme(theme_id: str) -> Tuple[Path, Dict[str, Any]]:
    folder = require_workshop(theme_id)
    return folder, templates_module.read_manifest(folder)


def load_report(path: Path) -> Dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        die("报告 JSON 的顶层不是对象：%s" % path)
    return data


def items_of(report: Dict[str, Any]) -> Dict[str, Any]:
    blocks = report.get("blocks") if isinstance(report.get("blocks"), dict) else {}
    items = blocks.get("items") if isinstance(blocks.get("items"), dict) else {}
    return items


def order_of(report: Dict[str, Any]) -> List[str]:
    blocks = report.get("blocks") if isinstance(report.get("blocks"), dict) else {}
    order = blocks.get("order")
    if isinstance(order, list):
        return [str(x) for x in order]
    return list(items_of(report).keys())


def resolve_report(raw: str) -> Path:
    """不给就用套件数据集 —— 同一份数据、同一批屏，改样式才有可比性。"""

    if raw:
        path = Path(raw)
    else:
        path = DATASET
        if not path.is_file():
            die(
                "找不到套件数据集 %s。\n"
                "先把数据包生成出来：python templates/_toolkit/dataset/make_corpus.py --report"
                % path
            )
    if not path.is_file():
        die("报告 JSON 不存在：%s" % path)
    return path


def parse_pages(raw: str, total: int) -> List[int]:
    """把 `1,3,5` 解析成屏号列表；越界的直接裁掉并说一声。"""

    if not raw:
        wanted = [1, 2, 3]
    else:
        wanted = []
        for chunk in str(raw).replace("，", ",").split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            try:
                index = int(chunk)
            except ValueError:
                die("--pages 里有个不是数字的项：%r（写成 1,3,5 这种）" % chunk)
            wanted.append(index)
    pages = [index for index in wanted if 1 <= index <= total]
    dropped = [index for index in wanted if index not in pages]
    if dropped:
        print("  跳过越界屏 %s（这份版式共 %d 屏）" % (", ".join(str(x) for x in dropped), total))
    if not pages:
        die("--pages 一个能用的都没有（这份版式共 %d 屏）" % total)
    return pages


def pick_scene(layout: Dict[str, Any], page: int) -> Dict[str, Any]:
    """裁成单屏。屏号 no 保留原值 —— 主题画的 07 不该变成 01。"""

    scenes = layout.get("scenes") or []
    trimmed = dict(layout)
    trimmed["scenes"] = [scenes[page - 1]]
    return trimmed


def build_layout(folder: Path, manifest: Dict[str, Any], report: Dict[str, Any]) -> Dict[str, Any]:
    try:
        return layout_module.build(manifest, None, items_of(report), order_of(report))
    except layout_module.LayoutError as err:
        die("版式解析不出来：%s\n先跑 `python tools/theme.py check` 看是哪条清单写错了。" % err)


def render_html(
    theme_id: str,
    folder: Path,
    manifest: Dict[str, Any],
    report: Dict[str, Any],
    layout: Dict[str, Any],
    root: Optional[Path] = None,
) -> str:
    try:
        return templates_module.render(theme_id, report, layout, root=root or WORKSHOP)
    except templates_module.TemplateError as err:
        die("渲染不出来：%s" % err)


def stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


# --------------------------------------------------------------------------- 子命令


def cmd_list(args: argparse.Namespace) -> int:
    print("工作区（templates/_workshop/，可写）：")
    rows = sorted(p for p in WORKSHOP.glob("*") if p.is_dir() and (p / "manifest.json").is_file())
    if not rows:
        print("  （空的，`python tools/theme.py new 我的主题id` 开一份）")
    for folder in rows:
        refs = refs_dir(folder.name)
        has_refs = refs.is_dir() and any(refs.iterdir())
        shots = folder / "shots"
        counts = len(list(shots.glob("*.png"))) if shots.is_dir() else 0
        print(
            "  %-16s 参考 %s / 截图 %d 张"
            % (folder.name, "有" if has_refs else "无", counts)
        )

    print("正式主题（templates/，运行时加载）：")
    try:
        published = templates_module.list_templates()
    except templates_module.TemplateError as err:
        print("  （读不出来：%s）" % err)
        published = []
    if not published:
        print("  （一份都没有）")
    for row in published:
        print(
            "  %-16s %s（%s 屏 / %s 模块%s）"
            % (
                row.get("id"),
                row.get("name") or "",
                row.get("scenes") or 0,
                row.get("modules") or 0,
                " · 默认" if row.get("default") else "",
            )
        )
    return 0


def cmd_refs(args: argparse.Namespace) -> int:
    theme_id = require_id(args.id)
    folder = refs_dir(theme_id)
    folder.mkdir(parents=True, exist_ok=True)
    readme = folder / "README.md"
    if not readme.is_file():
        readme.write_text(REFS_README.replace("__THEME_ID__", theme_id), encoding="utf-8")
    rows = sorted(p for p in folder.iterdir() if p.name != "README.md")
    print("参考投放区：%s" % folder)
    if not rows:
        print("  （空的）告诉用户把参考图 / 参考文案 / 截图复制到这个目录，然后重新跑这条命令。")
    for path in rows:
        size = path.stat().st_size
        print("  %-40s %8.1f KB" % (path.name, size / 1024.0))
    return 0


def cmd_new(args: argparse.Namespace) -> int:
    theme_id = require_id(args.id)
    folder = workshop_dir(theme_id)
    if folder.exists() and not args.force:
        die(
            "工作区里已经有 %s 了。\n"
            "继续改它就直接编辑；想推倒重来加 --force（会删掉这个目录，"
            "包括 .devlog 与 shots）。" % folder
        )
    source = theme_source(args.from_theme) if args.from_theme else None
    if source is not None and source.resolve() == folder.resolve():
        die("`--from %s` 指的就是要新建的这一份，换一个来源。" % theme_id)
    if folder.exists():
        shutil.rmtree(folder)

    folder.mkdir(parents=True)
    (folder / "variants").mkdir()
    (folder / ".devlog").mkdir()
    (folder / "shots").mkdir()

    if source is None:
        manifest = scaffold_manifest(theme_id, args.name)
        (folder / "index.html").write_text(SCAFFOLD_HTML, encoding="utf-8")
        (folder / "style.css").write_text(SCAFFOLD_CSS, encoding="utf-8")
        (folder / "renderers.js").write_text(SCAFFOLD_JS, encoding="utf-8")
    else:
        manifest = copied_manifest(source, theme_id, args.name)
        copied = copy_theme_payload(source, folder)
        print("从 %s 抄了一份（%d 个文件）：" % (source, len(copied)))
        for relative in copied:
            print("  + %s" % relative)

    (folder / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (folder / ".devlog" / "DECISIONS.md").write_text(
        DECISIONS_HEAD.replace("__THEME_ID__", theme_id), encoding="utf-8"
    )
    (folder / ".devlog" / "ROUNDS.md").write_text(
        ROUNDS_HEAD.replace("__THEME_ID__", theme_id), encoding="utf-8"
    )
    (folder / "variants" / "README.md").write_text(VARIANTS_README, encoding="utf-8")

    refs = refs_dir(theme_id)
    refs.mkdir(parents=True, exist_ok=True)
    if not (refs / "README.md").is_file():
        (refs / "README.md").write_text(
            REFS_README.replace("__THEME_ID__", theme_id), encoding="utf-8"
        )

    print("工作区主题已建好：%s" % folder)
    print("  参考投放区：%s" % refs)
    print("")
    print("下一步（按 AGENT.md 的八步流程）：")
    print("  1. 让用户把参考图 / 参考文案放进上面那个目录，然后跑：")
    print("     python tools/theme.py refs %s" % theme_id)
    print("  2. 按 QUESTIONING.md 问清细节（至少 3 轮，每轮 ≥3 问）")
    print("  3. 拿方案给用户看之前，**必须**先出图：")
    print("     python tools/theme.py shoot %s --pages 1,3" % theme_id)
    print("  4. 改完自检：python tools/theme.py check %s" % theme_id)
    print("  5. 发布：     python tools/theme.py publish %s" % theme_id)
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    theme_id = require_id(args.id)
    folder, manifest = read_theme(theme_id)
    report_path = resolve_report(args.report)
    report = load_report(report_path)
    resolved = build_layout(folder, manifest, report)

    scenes = resolved.get("scenes") or []
    pages = parse_pages(args.pages, len(scenes)) if args.pages else []
    print("主题 %s / 报告 %s" % (theme_id, report_path.name))
    print("  默认版式 %d 屏" % len(scenes))
    issues = resolved.get("issues") or []
    if issues:
        print("  %d 条提示（前 6 条）：" % len(issues))
        for issue in issues[:6]:
            print("    [%s] %s" % (issue.get("where") or "?", issue.get("message") or ""))

    html = render_html(
        theme_id,
        folder,
        manifest,
        report,
        pick_scene(resolved, pages[0]) if len(pages) == 1 else resolved,
    )
    out_dir = folder / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = "-p%02d" % pages[0] if len(pages) == 1 else ""
    target = Path(args.out) if args.out else (out_dir / ("%s%s.html" % (stamp(), suffix)))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    print("  -> %s（%.0f KB）" % (target, len(html.encode("utf-8")) / 1024.0))
    print("     直接双击就能看；要给别人看方案请用 shoot 出 PNG。")
    return 0


def _load_playwright() -> Any:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        die(
            "出图需要 playwright（本项目只把它当可选的开发工具，不是运行期依赖）。\n"
            "装一次就好：\n"
            "    pip install playwright\n"
            "    python -m playwright install chromium\n"
            "不想装也没关系：用 `python tools/theme.py render` 出 HTML，自己双击看。\n"
            "但给用户看的**方案图**必须有，没有图的方案按 AGENT.md 算没做完。"
        )
    from playwright.sync_api import sync_playwright

    return sync_playwright


def _shoot_one(
    page: Any,
    html: str,
    target: Path,
    width: int,
    height: int,
    full: bool,
    scale: int,
) -> Path:
    """把一段 HTML 写进临时文件、开浏览器、截图。"""

    tmp = target.with_suffix(".html")
    tmp.write_text(html, encoding="utf-8")
    page.goto(tmp.as_uri())
    page.wait_for_timeout(420)
    target.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(target), full_page=full)
    return target


def _font(size: int) -> Any:
    """对比图上的中文标签。找不到微软雅黑就退回 PIL 自带的位图字体。"""

    from PIL import ImageFont

    for name in ("msyh.ttc", "simhei.ttf", "segoeui.ttf"):
        path = Path("C:/Windows/Fonts") / name
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _contact_sheet(rows: List[Tuple[str, List[Tuple[str, Path]]]], out: Path) -> Path:
    """rows = [(屏号, [(变体名, 图片), …]), …] —— 横排变体、纵排屏。"""

    from PIL import Image, ImageDraw

    if not rows:
        die("对比图为空")
    label_w = 132
    pad = 12
    images = [[(name, Image.open(path)) for name, path in row[1]] for row in rows]
    col_w = max(image.width for row in images for _, image in row)
    row_h = max(image.height for row in images for _, image in row)
    cols = max(len(row) for row in images)
    width = label_w + cols * (col_w + pad) + pad
    height = len(images) * (row_h + pad + 22) + pad
    sheet = Image.new("RGB", (width, height), (24, 22, 20))
    draw = ImageDraw.Draw(sheet)
    font = _font(15)
    small = _font(13)
    for r, row in enumerate(images):
        top = pad + r * (row_h + pad + 22)
        draw.text((pad, top), rows[r][0], fill=(214, 205, 188), font=font)
        for c, (name, image) in enumerate(row):
            left = label_w + c * (col_w + pad)
            sheet.paste(image, (left, top + 22))
            draw.text((left, top + 4), name, fill=(150, 142, 128), font=small)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def cmd_shoot(args: argparse.Namespace) -> int:
    theme_id = require_id(args.id)
    folder, manifest = read_theme(theme_id)
    report_path = resolve_report(args.report)
    report = load_report(report_path)

    page_spec = manifest.get("page") if isinstance(manifest.get("page"), dict) else {}
    width = int(page_spec.get("width") or 390)
    height = int(page_spec.get("height") or 844)

    variants: List[Tuple[str, Optional[Path], Optional[Path]]] = [("基准", None, None)]
    for raw in args.variant or []:
        if "=" not in raw:
            die("--variant 要写成 名字=路径，例如 --variant 暖调=variants/warm.css（现在是 %r）" % raw)
        name, _, value = raw.partition("=")
        name = name.strip() or "变体"
        target = Path(value.strip())
        if not target.is_absolute():
            target = folder / target
        if target.is_dir():
            if not (target / "manifest.json").is_file():
                die("--variant %s 指向的目录里没有 manifest.json：%s" % (name, target))
            variants.append((name, target, None))
            continue
        if not target.is_file():
            die("--variant %s 的样式文件不存在：%s" % (name, target))
        variants.append((name, None, target))

    resolved = build_layout(folder, manifest, report)
    scenes = resolved.get("scenes") or []
    pages = parse_pages(args.pages, len(scenes))

    shots_dir = folder / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    run_stamp = stamp()

    sync_playwright = _load_playwright()
    made: List[Tuple[str, List[Tuple[str, Path]]]] = []
    with sync_playwright() as play:
        browser = play.chromium.launch()
        context = browser.new_context(
            viewport={"width": width, "height": height},
            device_scale_factor=max(1, int(args.scale or 2)),
        )
        page = context.new_page()
        page.set_default_timeout(20000)
        try:
            for number in pages:
                row: List[Tuple[str, Path]] = []
                for position, (label, theme_folder, css_file) in enumerate(variants):
                    if theme_folder is not None:
                        other_manifest = templates_module.read_manifest(theme_folder)
                        other_id = str(other_manifest.get("id") or theme_folder.name)
                        other_layout = build_layout(theme_folder, other_manifest, report)
                        if number > len(other_layout.get("scenes") or []):
                            print("  跳过 %s 第 %d 屏（那份主题只有 %d 屏）"
                                  % (label, number, len(other_layout.get("scenes") or [])))
                            continue
                        html = render_html(
                            other_id,
                            theme_folder,
                            other_manifest,
                            report,
                            pick_scene(other_layout, number),
                        )
                    else:
                        html = render_html(
                            theme_id, folder, manifest, report, pick_scene(resolved, number)
                        )
                    if css_file is not None:
                        extra = css_file.read_text(encoding="utf-8")
                        html = html.replace(
                            "</head>", "<style>\n%s\n</style>\n</head>" % extra, 1
                        )
                    #: 文件名里只留 ASCII：中文变体名（「深色」「圆角版」）整串被替换
                    #: 成连字符会让两个变体撞名，所以剥完后空就用它在命令里的序号。
                    slug = "base" if label == "基准" else re.sub(r"[^A-Za-z0-9_-]+", "-", label).strip("-")
                    if not slug:
                        slug = "v%02d" % position
                    target = shots_dir / ("%s-p%02d-%s.png" % (run_stamp, number, slug))
                    _shoot_one(page, html, target, width, height, bool(args.full), int(args.scale or 2))
                    row.append((label, target))
                    print("  %d 屏 / %s -> %s" % (number, label, target))
                made.append(("第 %02d 屏" % number, row))
        finally:
            context.close()
            browser.close()

    if len(variants) > 1:
        for label, row in made:
            if len(row) < 2:
                continue
            sheet = shots_dir / ("%s-%s-对比.png" % (run_stamp, label.replace(" ", "")))
            _contact_sheet([(label, row)], sheet)
            print("  对比图 -> %s" % sheet)

    print("")
    print("把绝对路径直接贴给用户（Markdown 图片语法），**不要只说颜色和风格**：")
    for label, row in made:
        for name, path in row:
            print("  ![%s %s](%s)" % (label, name, path.resolve()))
    return 0


def copy_theme_payload(source: Path, target: Path) -> List[Path]:
    """把一份主题的 entry 声明的文件 + assets 抄进 target，返回抄过去的相对路径。

    `publish` 与 `new --from` 共用这一段：两边要抄的东西是同一个集合，
    抄法也必须一样，否则「照抄一份来改」和「发布出去」会得到不一样的目录。
    """

    manifest = templates_module.read_manifest(source)
    html_path, styles, scripts = entry_files(source, manifest)
    payload: List[Path] = [source / "manifest.json", html_path, *styles, *scripts]
    assets_dir = first_asset_dir(source, manifest)

    copied: List[Path] = []
    for item in payload:
        if not item.is_file():
            continue
        relative = item.relative_to(source)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, destination)
        copied.append(relative)
    if assets_dir is not None and assets_dir.is_dir():
        shutil.copytree(assets_dir, target / assets_dir.name)
        copied.append(Path(assets_dir.name) / "")
    return copied


def first_asset_dir(folder: Path, manifest: Dict[str, Any]) -> Optional[Path]:
    """`assets` 声明里第一个路径的首段目录 —— 发布时整棵抄过去。"""

    assets = manifest.get("assets")
    if isinstance(assets, list):
        for row in assets:
            if isinstance(row, dict) and isinstance(row.get("path"), str):
                parts = Path(row["path"]).parts
                first = parts[0] if parts else ""
                if first and first not in (".", ""):
                    return folder / first
    return None


def cmd_check(args: argparse.Namespace) -> int:
    theme_id = require_id(args.id)
    folder = require_workshop(theme_id)
    script = ROOT / "tools" / "check_theme.py"
    print("校验 %s" % folder)
    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(script), str(folder)],
        cwd=str(ROOT),
    )
    return result.returncode


def cmd_publish(args: argparse.Namespace) -> int:
    theme_id = require_id(args.id)
    folder, manifest = read_theme(theme_id)
    target = published_dir(theme_id)
    if target.exists() and not args.force:
        die(
            "templates/%s/ 已经存在。\n"
            "覆盖会丢掉线上那一份，加 --force 才会动它。\n"
            "（覆盖前建议先 git status 看一眼那份是不是有人正在用。）" % theme_id
        )

    print("先自检一遍再发布：")
    code = cmd_check(args)
    if code != 0:
        die("校验没过，不发布（上面的 FAIL 就是原因）。")

    html_path, styles, scripts = entry_files(folder, manifest)
    payload = [manifest_path_placeholder := (folder / "manifest.json"), html_path, *styles, *scripts]

    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)

    copied: List[Path] = []
    for source in payload:
        if not source.is_file():
            continue
        relative = source.relative_to(folder)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        copied.append(relative)
    assets_dir = first_asset_dir(folder, manifest)
    if assets_dir is not None and assets_dir.is_dir():
        shutil.copytree(assets_dir, target / assets_dir.name)
        copied.append(Path(assets_dir.name) / "")

    print("已发布到 %s" % target)
    for relative in copied:
        print("  + %s" % relative)

    print("再校验一次已发布的这一份：")
    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(ROOT / "tools" / "check_theme.py"), str(target)],
        cwd=str(ROOT),
    )
    if result.returncode != 0:
        die("发布出去的这一份没过校验 —— 上面有 FAIL。修好后重新 publish --force。")

    print("")
    print("试用：python tools/preview.py --theme %s" % theme_id)
    print("      （工作区那份是源，templates/%s/ 是发布产物；后续改动请回到工作区。）" % theme_id)
    return 0


# --------------------------------------------------------------------------- 脚手架内容

SCAFFOLD_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__THEME_ID__</title>
<link rel="stylesheet" href="./style.css">
</head>
<body>
<div id="deck" class="deck"></div>

<!-- 共享层：顺序固定 util -> primitives -> stage，stage 必须最后。 -->
<script src="../_shared/util.js"></script>
<script src="../_shared/primitives.js"></script>
<script src="../_shared/stage.js"></script>

<!-- 数据槽 / 屏树槽：平台会把这两个标签换成就地数据，文件不用你自己建。 -->
<script src="./data.js"></script>
<script src="./layout.js"></script>

<!-- 启动块：平台会把这一整块换成真正的启动块（主题清单、资源表等）。 -->
<script>window.__REPORT_BOOT_MANUAL__ = true;</script>

<script src="./renderers.js"></script>
</body>
</html>
"""

SCAFFOLD_CSS = """/* __THEME_ID__ —— 脚手架样式。
 *
 * 这几条约定是平台与主题之间的接口，改之前先读 templates/_toolkit/GUIDE.md：
 *
 *   舞台只往每一屏上挂三个类：.is-before / .is-active / .is-after，
 *   另外主题自己要给进场的屏加 .is-in（本文件的 renderers.js 里有 watch()）。
 *   屏上还挂着 data-scene / data-tier / data-m（动效 CSS 名）/ data-gb（段位置）/ data-group。
 *
 *   data-gb 的四个值：start（段首）/ inside（段中）/ end（段末）/ cut（独立一屏）。
 *   动效的写法统一是「:not(.is-in) 时给初始姿态，.is-in 收口到终态」。
 */

:root {
  --accent: #2f6f6b;
  --accent2: #b8543a;
  --paper: #f6f3ec;
  --ink: #1d1b17;
  --dim: #6b6459;
  --line: rgba(29, 27, 23, 0.12);
  --pad: clamp(22px, 6vw, 40px);
  --m-dur: 700ms;
  --m-stagger: 80ms;
}

* { box-sizing: border-box; }

html, body {
  margin: 0;
  padding: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
  -webkit-font-smoothing: antialiased;
}

.deck { width: 100%; }

.sc {
  position: relative;
  height: 100vh;
  height: 100svh;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: var(--pad);
  overflow: hidden;
  container-type: inline-size;
  scroll-snap-align: start;
  scroll-snap-stop: always;
}

body { scroll-snap-type: y mandatory; overflow-x: hidden; }

.sc-inner { display: flex; flex-direction: column; gap: 18px; max-height: 100%; }

/* ---- 块：所有内容的统一外壳。动效只作用在 .blk 上。 ---- */
.blk {
  opacity: 0;
  transform: translateY(18px);
  transition:
    opacity var(--m-dur) cubic-bezier(0.2, 0.8, 0.2, 1),
    transform var(--m-dur) cubic-bezier(0.2, 0.8, 0.2, 1);
  transition-delay: calc(var(--m-stagger) * var(--i, 0));
}

.sc.is-in .blk { opacity: 1; transform: none; }

/* 段首起势大一点、段末收一点 —— 只改初始姿态，终态由 .is-in 收口。 */
.sc[data-gb="start"]:not(.is-in) .blk,
.sc[data-gb="cut"]:not(.is-in) .blk { transform: translateY(26px); }
.sc[data-gb="end"]:not(.is-in) .blk { transform: translateY(10px); }

/* 按动效名分派：data-m 的值来自清单 motions 里映射到的 CSS 名。 */
.sc[data-m="fade-up"]:not(.is-in) .blk { transform: translateY(14px); }
.sc[data-m="slide-left"]:not(.is-in) .blk { transform: translateX(24px); }
.sc[data-m="none"] .blk { transition-duration: 0.01s; }

@media (prefers-reduced-motion: reduce) {
  .sc[data-m] .blk { opacity: 1; transform: none; transition: none; }
}

/* ---- 具体模块 ---- */
.cover-kicker {
  margin: 0;
  font-size: 3.4cqw;
  letter-spacing: 0.22em;
  text-transform: uppercase;
  color: var(--accent);
}

.cover-title {
  margin: 0;
  font-size: 13cqw;
  line-height: 1.06;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.cover-note { margin: 0; font-size: 4.2cqw; color: var(--dim); }

.stat-head { font-size: 3.6cqw; letter-spacing: 0.16em; color: var(--dim); }

.sc-fail { padding: 40px; color: var(--accent2); font-size: 16px; }
"""

SCAFFOLD_JS = """/* __THEME_ID__ —— 脚手架渲染器。
 *
 * 只做一件事：按 layout.scenes 逐屏建 DOM，然后交给舞台。
 * 铁律：不许把字符串拼成标记塞进页面（校验器 A4 会扫这个词，直接 FAIL），
 *       建节点一律用 window.QQ_UTIL.el / add。
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var PRIM = window.QQ_PRIM || {};

  var data = null;
  var manifest = null;
  var layout = null;
  var ctx = {};
  var observer = null;

  function definition(moduleId) {
    var modules = (manifest && manifest.modules) || {};
    return modules[moduleId] || {};
  }

  /** 按清单里的 options schema 取「用户给的」或「默认的」。 */
  function optionsOf(instance) {
    var schema = definition(instance && instance.module).options || {};
    var given = (instance && instance.options) || {};
    var out = {};
    Object.keys(schema).forEach(function (key) {
      var spec = schema[key] || {};
      out[key] = Object.prototype.hasOwnProperty.call(given, key) ? given[key] : spec["default"];
    });
    return out;
  }

  function itemOf(instance) {
    var items = (data && data.blocks && data.blocks.items) || {};
    return items[(instance && instance.source) || ""] || null;
  }

  function payloadOf(instance) {
    var item = itemOf(instance);
    return (item && item.payload) || (instance && instance.payload) || {};
  }

  function blk(className) {
    return U.el("div", "blk" + (className ? " " + className : ""));
  }

  function primCtx() {
    return {
      avatarUrl: function (who) {
        return window.QQ_STAGE && window.QQ_STAGE.avatarUrl
          ? window.QQ_STAGE.avatarUrl(who)
          : "";
      },
      avatars: (data && data.avatars) || {},
      accent: ctx.accent || ""
    };
  }

  // ---- 模块画法：一个模块一个函数，函数里只管画，不管外层状态 ----

  function drawCover(instance) {
    var options = optionsOf(instance);
    var box = blk("cover");
    U.add(box, U.el("p", "cover-kicker", U.s(options.kicker)));
    U.add(box, U.el("h1", "cover-title", U.s(data.meta && data.meta.group_name)));
    U.add(box, U.el("p", "cover-note", U.s(options.note)));
    if (options.showNote === false) {
      U.clear(box);
      U.add(box, U.el("h1", "cover-title", U.s(data.meta && data.meta.group_name)));
    }
    return box;
  }

  function drawStat(instance) {
    var payload = payloadOf(instance);
    var box = blk("stat");
    U.add(box, U.el("p", "stat-head", "这一组数字"));
    // 复用共享层的 meta 原语：它能画的东西，主题不用再画一遍。
    if (typeof PRIM.meta === "function") {
      U.add(box, PRIM.meta(payload, primCtx()));
    }
    return box;
  }

  var DRAW = { cover: drawCover, stat: drawStat };

  function drawModule(instance) {
    var moduleId = (instance && instance.module) || "";
    var draw = DRAW[moduleId];
    var box = draw ? draw(instance) : blk();
    box.setAttribute("data-mod", moduleId);
    return box;
  }

  // ---- 屏 ----

  var SLOT_COUNT = { full: 1, half: 2, third: 3 };

  function buildScene(scene) {
    var section = U.el("section", "sc");
    var tier = U.s(scene.tier) || "full";
    section.setAttribute("data-scene", U.s(scene.id));
    section.setAttribute("data-tier", tier);
    section.setAttribute("data-m", U.s(scene.motion && scene.motion.css) || "none");
    section.setAttribute("data-gb", U.s(scene.groupBoundary));
    section.setAttribute("data-group", U.s(scene.group));

    var modules = Array.isArray(scene.modules) ? scene.modules : [];

    // ---- 槽页（half / third）：背景一层 + 每槽一格 ----
    if (scene.background && scene.background.module) {
      var layer = U.el("div", "sc-bg");
      //: 背景模块的 id 写在这里：编辑器靠它在画布上定位「换背景」的落点。
      layer.setAttribute("data-bg", U.s(scene.background.module));
      var slots = U.el("div", "bg-slots");
      var count = SLOT_COUNT[tier] || 1;
      for (var i = 0; i < count; i += 1) {
        var cell = U.el("div", "slot");
        cell.setAttribute("data-slot", String(i));
        var instance = modules[i];
        //: 空槽保留一格占位 —— 编辑器要能往空槽里拖模块。
        if (instance && instance.module) {
          var box = drawModule(instance);
          box.style.setProperty("--i", String(i));
          U.add(cell, box);
        }
        U.add(slots, cell);
      }
      U.add(layer, slots);
      U.add(section, layer);
      return section;
    }

    // ---- 整屏（full）：一层块 ----
    var inner = U.el("div", "sc-inner");
    var index = 0;
    modules.forEach(function (instance) {
      if (!instance || !instance.module) return;
      var box = drawModule(instance);
      box.style.setProperty("--i", String(index));
      index += 1;
      U.add(inner, box);
    });
    if (!index) U.add(inner, U.el("p", "cover-note", "这一屏还没有内容模块"));
    U.add(section, inner);
    return section;
  }

  /** 进场：IntersectionObserver 加 .is-in（舞台不管这件事，动效的收口在主题这边）。 */
  function watch(nodes) {
    if (observer) observer.disconnect();
    if (typeof window.IntersectionObserver !== "function") {
      nodes.forEach(function (node) { node.classList.add("is-in"); });
      return;
    }
    observer = new window.IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) entry.target.classList.add("is-in");
        });
      },
      { threshold: 0.25 }
    );
    nodes.forEach(function (node) { observer.observe(node); });
  }

  function render(reportData, reportManifest, reportLayout) {
    data = reportData || {};
    manifest = reportManifest || {};
    layout = reportLayout || {};
    ctx.accent = U.s((manifest.theme || {}).accent);

    var deck = document.getElementById("deck");
    if (!deck) return;
    U.clear(deck);

    var scenes = Array.isArray(layout.scenes) ? layout.scenes : [];
    var built = scenes.map(function (scene) {
      var section = buildScene(scene);
      U.add(deck, section);
      return section;
    });
    watch(built);
  }

  function destroy() {
    if (observer) { observer.disconnect(); observer = null; }
    var deck = document.getElementById("deck");
    if (deck) U.clear(deck);
  }

  window.QQ_THEME = { render: render, destroy: destroy };

  if (window.__REPORT_BOOT_MANUAL__ && window.QQ_STAGE && window.QQ_STAGE.start) {
    window.QQ_STAGE.start();
  }
})();
"""

SCAFFOLD_MANIFEST = {
    "formatVersion": 1,
    "id": "__THEME_ID__",
    "name": "__THEME_NAME__",
    "version": "0.1.0",
    "description": "在 templates/_workshop 里开发的主题；publish 只会带上 entry 声明的文件。",
    "default": False,
    "theme": {
        "accent": "#2f6f6b",
        "accent2": "#b8543a",
        "paper": "#f6f3ec",
        "ink": "#1d1b17",
    },
    "entry": {"document": "index.html", "styles": ["style.css"], "scripts": ["renderers.js"]},
    "page": {"width": 390, "height": 844},
    "assets": [],
    "modules": {
        "cover": {
            "kind": "template",
            "tier": "full",
            "renderer": "cover",
            "inputs": {"profile": "group.profile"},
            "options": {
                "kicker": {"type": "text", "label": "眉标", "default": "年度报告"},
                "note": {"type": "longtext", "label": "副标题", "default": "这一年，我们一起说过的话"},
                "showNote": {"type": "bool", "label": "显示副标题", "default": True},
            },
        },
        "stat": {
            "kind": "compatible",
            "tier": "full",
            "renderer": "stat",
            "accepts": ["group.volume", "group.identity"],
        },
    },
    "slotModules": {},
    "groups": {
        "book": {
            "kind": "group",
            "motion": "rise",
            "items": [
                {"kind": "module", "id": "cover", "module": "cover"},
                {"kind": "module", "id": "stat", "module": "stat", "source": "group.volume"},
            ],
        }
    },
    "defaultPlan": [{"kind": "group", "group": "book"}],
    "motions": {"rise": "fade-up", "veil": "veil", "cut": "none"},
    "defaultMotion": "cut",
}

DECISIONS_HEAD = """# 决定记录 —— __THEME_ID__

> 每做一个**用户没明说**的判断，就在这里加一条：为什么会这么定、有没有别的选择。
> 这是二次开发时唯一能还原「当时为什么这么做」的东西。
> 用户说「你定」也算一条决定，要写进去 —— 那是授权，不是你偷懒。

| # | 决定 | 为什么 | 备选 / 代价 |
| --- | --- | --- | --- |
| 1 | 脚手架默认用「暖纸 + 青绿」，不是最终配色 | 配色必须由第 1–2 轮提问定 | 先问再改，不猜 |
"""

ROUNDS_HEAD = """# 开发轮次 —— __THEME_ID__

> 每一轮开发追加一节。publish 之后回到工作区继续改，就在这里接着记。
> 写清楚三件事：这一轮改了什么、用户提了什么、还欠什么。

## 第 1 轮

- 起点：`python tools/theme.py new __THEME_ID__` 脚手架
- 用户提的要求：（待填 —— 先按 QUESTIONING.md 问）
- 这一轮做完的：
- 还欠的：
"""

VARIANTS_README = """# variants/ —— 方案对照用

给用户看方案时，简单的差异（配色、圆角、字号、密度）用一份 CSS 叠加层就够：

    python tools/theme.py shoot my-theme \
      --variant 暖调=variants/warm.css \
      --variant 冷调=variants/cool.css \
      --pages 1,3

每个 `.css` 会被内联到成品 `<head>` 里，只覆盖想改的那几条变量。
差异大到要换结构时，复制整个工作区目录当另一个变体：

    cp -r templates/_workshop/my-theme templates/_workshop/my-theme-b
    python tools/theme.py shoot my-theme --variant 方案B=../my-theme-b

（`shoot` 会自动拼一张对比图。没有图的方案，按 AGENT.md 算没做完。）
"""

REFS_README = """# 参考投放区 —— __THEME_ID__

把**参考图 / 参考文案 / 截图 / 竞品链接导出的图片**复制到这个目录，然后告诉 agent
「参考已经放好了」。agent 会跑：

    python tools/theme.py refs __THEME_ID__

列出这里有什么。支持：

- 图片：`.png` `.jpg` `.jpeg` `.webp` `.gif`（配色、版式、字体气质）
- 文本：`.md` `.txt`（想要的感觉、文案、要避开的风格）
- 其他：PDF / 截图导出的文件夹 —— 只要是能看的，都行

约定：**这里只由用户写**。agent 读，不删不改。
"""


def scaffold_manifest(theme_id: str, name: str) -> Dict[str, Any]:
    manifest = json.loads(json.dumps(SCAFFOLD_MANIFEST))
    manifest["id"] = theme_id
    #: T6 卡 12 个字；给个能过的缺省名，作者想改自己在清单里改。
    manifest["name"] = (name or theme_id)[:12]
    return manifest


def copied_manifest(source: Path, theme_id: str, name: str) -> Dict[str, Any]:
    """照抄一份清单：只换成自己的身份，其余原样（那正是「抄一份来改」的意思）。

    `default` 一定要落成 False —— 照抄的是 ring 的话，抄出来那份会声称自己也是
    默认主题，两份都标默认，后端选谁就变成了目录序。
    """

    manifest = templates_module.read_manifest(source)
    manifest["id"] = theme_id
    manifest["name"] = (name or theme_id)[:12]
    manifest["default"] = False
    return manifest


# --------------------------------------------------------------------------- 入口


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="theme.py",
        description="主题开发工作台：工作区里写主题、出图给用户看、校验、发布",
    )
    subs = parser.add_subparsers(dest="command")

    p_list = subs.add_parser("list", help="列出工作区与正式主题")
    p_list.set_defaults(func=cmd_list)

    p_new = subs.add_parser("new", help="在工作区脚手架一份最小可跑的主题")
    p_new.add_argument("id", help="主题 id（小写字母开头，只含小写字母 / 数字 / 连字符）")
    p_new.add_argument("--name", default="", help="显示名，缺省用 id（清单里 T6 卡 12 个字）")
    p_new.add_argument(
        "--from",
        dest="from_theme",
        default="",
        metavar="主题ID",
        help="照抄另一份主题（工作区优先，其次 templates/<id>/）；缺省用内置脚手架",
    )
    p_new.add_argument("--force", action="store_true", help="目录已存在时推倒重来")
    p_new.set_defaults(func=cmd_new)

    p_refs = subs.add_parser("refs", help="建/看参考投放区")
    p_refs.add_argument("id", help="主题 id")
    p_refs.set_defaults(func=cmd_refs)

    for name, handler, help_text in (
        ("render", cmd_render, "渲染成单文件 HTML（不需要 playwright）"),
        ("shoot", cmd_shoot, "出 PNG 截图 / 方案对比图（需要 playwright）"),
    ):
        sub = subs.add_parser(name, help=help_text)
        sub.add_argument("id", help="主题 id")
        sub.add_argument("--pages", default="", help="屏号，逗号分隔（缺省 1,2,3）")
        sub.add_argument("--report", default="", help="报告 JSON；缺省用套件数据集")
        sub.add_argument("--out", default="", help="只对 render 有效：产物路径")
        if name == "shoot":
            sub.add_argument(
                "--variant",
                action="append",
                default=[],
                help="方案变体：名字=相对 css 路径，或 名字=另一个主题目录（可重复）",
            )
            sub.add_argument("--full", action="store_true", help="整页长图（默认只截当前屏）")
            sub.add_argument("--scale", type=int, default=2, help="像素倍率，默认 2")
        sub.set_defaults(func=handler)

    p_check = subs.add_parser("check", help="用 check_theme.py 校验工作区主题")
    p_check.add_argument("id", help="主题 id")
    p_check.set_defaults(func=cmd_check)

    p_pub = subs.add_parser("publish", help="把 entry 声明的文件拷进 templates/<id>/ 并再校验一次")
    p_pub.add_argument("id", help="主题 id")
    p_pub.add_argument("--force", action="store_true", help="覆盖已存在的正式主题")
    p_pub.set_defaults(func=cmd_publish)

    args = parser.parse_args(argv[1:])
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
