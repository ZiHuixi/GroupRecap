# -*- coding: utf-8 -*-
"""把某一份报告 + 某个主题渲染成一个**能直接双击打开的 HTML**，用来盯 CSS。

用法（在 repo/ 下执行）：

    python tools/preview.py                                   # 默认主题 + 最新一份报告
    python tools/preview.py --theme min                       # 换主题
    python tools/preview.py --page 7                          # 只渲染第 7 屏（改一屏的样式时快得多）
    python tools/preview.py --report path/to/report.json      # 指定报告 JSON
    python tools/preview.py --open                            # 渲染完顺手用浏览器打开

为什么不走 HTTP：改一次 CSS 要刷新一次页面，起了服务还得记端口、还得管进程。
这里直接调 `app.render.templates.render()` —— 它本来就是纯函数，
给主题名、报告数据、屏树就还一段 HTML。产物落在 `tools/out/<主题>-<报告 id>.html`，
在 .gitignore 里。

三条约束（都是真踩过的）：

1. **报告里必须有头像**：主题画头像靠 `QQ_STAGE.avatarUrl`，数据里没有它就只能画首字。
   这里的报告来自 `reports/<id>.json`，那是流水线落盘的最终形态，头像已内联。
2. **--page 只截一屏时，屏号仍是原来的**：主题画的 `no` 来自屏树，不是数组下标。
   所以第 7 屏单独渲染出来还是写着 07，不会变成 01 —— 这正好能看出屏号是对的不对。
3. **产物不做隐私裁剪**：这是给你自己看样子的。要给别人看用程序里的导出。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.render import layout as layout_module  # noqa: E402
from app.render import templates as templates_module  # noqa: E402

#: 产物目录。跟 tools/ 一起在 .gitignore 里。
OUT = ROOT / "tools" / "out"


def newest_report() -> Optional[Path]:
    """数据目录里最新的一份报告 JSON。"""

    base = ROOT / "data" / "reports"
    if not base.is_dir():
        return None
    rows = sorted(
        (p for p in base.glob("*.json") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return rows[0] if rows else None


def load_report(path: Path) -> Dict[str, Any]:
    """读报告 JSON。**不做任何补全** —— 缺什么就让主题画不出来，那正是要看见的。"""

    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise SystemExit("报告 JSON 的顶层不是对象：%s" % path)
    return data


def items_of(report: Dict[str, Any]) -> Dict[str, Any]:
    """报告里 blocks.items 那一层（布局引擎要的 item 表）。"""

    blocks = report.get("blocks") if isinstance(report.get("blocks"), dict) else {}
    items = blocks.get("items") if isinstance(blocks.get("items"), dict) else {}
    return items


def order_of(report: Dict[str, Any]) -> List[str]:
    """数据层的顺序。resolve_source 对 "prim:xxx" 就是按它取第一个有数据的。"""

    blocks = report.get("blocks") if isinstance(report.get("blocks"), dict) else {}
    order = blocks.get("order")
    if isinstance(order, list):
        return [str(x) for x in order]
    #: 老报告没有 order 时退回 items 的键序 —— 字典序会变，但总比空着强。
    return list(items_of(report).keys())


def pick_scene(layout: Dict[str, Any], page: int) -> Dict[str, Any]:
    """把屏树裁成只剩一屏（page 从 1 数）。屏号 no 保留原值。"""

    scenes = layout.get("scenes") or []
    if page < 1 or page > len(scenes):
        raise SystemExit("这份版式共 %d 屏，--page %d 越界" % (len(scenes), page))
    only = scenes[page - 1]
    trimmed = dict(layout)
    trimmed["scenes"] = [only]
    return trimmed


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(add_help=True, description="渲染一份报告到一个能双击打开的 HTML")
    parser.add_argument("--theme", default="", help="主题 id；不给就用默认主题")
    parser.add_argument("--report", default="", help="报告 JSON 路径；不给就用 data/reports 下最新的一份")
    parser.add_argument("--page", type=int, default=0, help="只渲染第 N 屏（从 1 数）；不给就全渲染")
    parser.add_argument("--out", default="", help="产物路径；不给就落到 tools/out/ 下")
    parser.add_argument("--open", action="store_true", help="渲染完用默认浏览器打开")
    parser.add_argument("--list", action="store_true", help="只列出可用主题与报告，不渲染")
    args = parser.parse_args(argv[1:])

    if args.list:
        print("主题：")
        for row in templates_module.list_templates():
            print("  %-10s %s（%d 屏 / %d 模块）" % (row["id"], row.get("name") or "", row.get("scenes") or 0, row.get("modules") or 0))
        print("报告（data/reports，按新到旧）：")
        base = ROOT / "data" / "reports"
        rows = sorted(base.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:10] if base.is_dir() else []
        if not rows:
            print("  （一份都没有）")
        for path in rows:
            print("  %s  %.1f KB" % (path.name, path.stat().st_size / 1024.0))
        return 0

    theme = (args.theme or "").strip()
    try:
        if not theme:
            theme = templates_module.default_template()
        root = templates_module.template_dir(theme)
        manifest = templates_module.read_manifest(root)
    except templates_module.TemplateError as err:
        raise SystemExit("主题 %r 打不开：%s" % (theme, err))

    report_path = Path(args.report) if args.report else newest_report()
    if not report_path or not report_path.is_file():
        raise SystemExit(
            "找不到报告 JSON。先用程序跑一份（或 --report 指一个）。\n"
            "数据目录在 %s" % (ROOT / "data" / "reports")
        )
    report = load_report(report_path)

    try:
        resolved = layout_module.build(manifest, None, items_of(report), order_of(report))
    except layout_module.LayoutError as err:
        raise SystemExit("版式解析不出来：%s" % err)

    scenes = resolved.get("scenes") or []
    print("主题 %s / 报告 %s" % (theme, report_path.name))
    print("  默认版式 %d 屏" % len(scenes))
    issues = resolved.get("issues") or []
    if issues:
        print("  %d 条提示（前 8 条）：" % len(issues))
        for issue in issues[:8]:
            print("    [%s] %s" % (issue.get("where") or "?", issue.get("message") or ""))

    if args.page:
        resolved = pick_scene(resolved, args.page)
        print("  只渲染第 %d 屏（%s）" % (args.page, (resolved.get("scenes") or [{}])[0].get("id") or "?"))

    try:
        html = templates_module.render(theme, report, resolved)
    except templates_module.TemplateError as err:
        raise SystemExit("渲染不出来：%s" % err)

    OUT.mkdir(parents=True, exist_ok=True)
    stem = "%s-%s" % (theme, report_path.stem)
    if args.page:
        stem += "-p%02d" % args.page
    target = Path(args.out) if args.out else (OUT / (stem + ".html"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    print("  -> %s（%.0f KB）" % (target, len(html.encode("utf-8")) / 1024.0))

    if args.open:
        webbrowser.open(target.resolve().as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))