# -*- coding: utf-8 -*-
"""Render current Analysis facts with a template into a standalone HTML.

    python tools/preview.py --analysis templates/_toolkit/dataset/analysis.json
    python tools/preview.py --theme standard --page 7 --open

Without --analysis, uses the newest snapshot under data/analyses.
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

from app.compose import expand as layout_module  # noqa: E402
from app.deliver import html as templates_module  # noqa: E402

#: 产物目录。跟 tools/ 一起在 .gitignore 里。
OUT = ROOT / "tools" / "out"


def newest_analysis() -> Optional[Path]:
    """数据目录里最新的一份报告 JSON。"""

    base = ROOT / "data" / "analyses"
    if not base.is_dir():
        return None
    rows = sorted(
        (p for p in base.glob("*.json") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return rows[0] if rows else None


def load_analysis(path: Path) -> Dict[str, Any]:
    """读报告 JSON。**不做任何补全** —— 缺什么就让主题画不出来，那正是要看见的。"""

    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise SystemExit("报告 JSON 的顶层不是对象：%s" % path)
    return data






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
    parser.add_argument("--analysis", default="", help="报告 JSON 路径；不给就用 data/analyses 下最新的一份")
    parser.add_argument("--page", type=int, default=0, help="只渲染第 N 屏（从 1 数）；不给就全渲染")
    parser.add_argument("--out", default="", help="产物路径；不给就落到 tools/out/ 下")
    parser.add_argument("--open", action="store_true", help="渲染完用默认浏览器打开")
    parser.add_argument("--list", action="store_true", help="只列出可用主题与报告，不渲染")
    args = parser.parse_args(argv[1:])

    if args.list:
        print("主题：")
        for row in templates_module.list_templates():
            print("  %-10s %s（%d 屏 / %d 模块）" % (row["id"], row.get("name") or "", row.get("scenes") or 0, row.get("modules") or 0))
        print("报告（data/analyses，按新到旧）：")
        base = ROOT / "data" / "analyses"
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

    report_path = Path(args.analysis) if args.analysis else newest_analysis()
    if not report_path or not report_path.is_file():
        raise SystemExit(
            "找不到报告 JSON。先用程序跑一份（或 --analysis 指一个）。\n"
            "数据目录在 %s" % (ROOT / "data" / "analyses")
        )
    report = load_analysis(report_path)

    try:
        resolved = layout_module.expand(manifest, report)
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
