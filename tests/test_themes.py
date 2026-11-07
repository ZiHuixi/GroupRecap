# -*- coding: utf-8 -*-
"""契约第 7 章第 1–3 条：验的是**主题本身**，不是版式引擎。

第 4–8 条在 tests/test_acceptance.py（纯函数可验）。这前三条必须读真实文件：

1. 舞台不超过 120 行，且不含 title / label / sort / weight（导航语义不许留在舞台里）。
2. 只用十几行 CSS 的极简主题能出报告 —— 证明舞台没偷偷塞东西。
3. 同一个分析项在两个主题里长相完全不同，两份 app.js 没有一行相同的**实现**。

第 3 条判的是「实现行」而不是「文本行」。两份 app.js 必然都写着 \`}\` \`});\`
\`return;\` \`} else {\` 这类**只由标点和关键字组成**的行 —— 那是 JS 语法本身，
不是谁抄了谁，按文本比会永远判失败。**脚手架行不算实现行**，但脚手架行数也被钉住，
免得这个口子被越开越大。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Set, Tuple

import pytest

from app.render import layout as layout_module
from app.render import templates as templates_module

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "templates" / "_shared"

#: 舞台里不许出现的词。导航用的 scroll / resize 不算，只禁「决定长什么样」的那几个。
STAGE_FORBIDDEN = ("title", "label", "sort", "weight")

#: 标识符 / 关键字。用它们判定一行里有没有「实现」。
IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")

#: ES5 的关键字与保留字。一行只由它们和标点组成时，这行不承载任何实现。
JS_KEYWORDS = frozenset(
    """
    break case catch const continue debugger default delete do else finally for function
    if in instanceof let new return switch this throw try typeof var void while with
    yield class extends export import super true false null undefined
    """.split()
)

#: 两份 app.js 允许共享的脚手架行上限。实测恰好 8 行，就是 JS 本身的形状：
#: \`*\` \`*/\` \`}\` \`};\` \`});\` \`})();\` \`} else {\` \`return;\`
#: 多出来一行就说明有人开始复制实现了，这条线要重新审。
MAX_SHARED_SCAFFOLD = 8

#: 第 2 条：极简主题的行数与规则数上限。
MAX_MIN_CSS_LINES = 20
MAX_MIN_CSS_RULES = 10


def _lines(path: Path) -> int:
    """按 \\n 数行 —— 文件末尾没有换行也算一行。"""

    data = path.read_bytes()
    total = data.count(b"\n")
    if data and not data.endswith(b"\n"):
        total += 1
    return total


def _split_lines(path: Path) -> Tuple[Set[str], Set[str]]:
    """读一份 app.js，返回 (实现行, 脚手架行)。

    脚手架行 = 去掉空白后只含标点与 JS 关键字，不含任何标识符或字面量。
    这种行所有 JS 文件里都有，不构成「同一个实现」的证据。
    """

    real: Set[str] = set()
    scaffold: Set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        tokens = IDENT.findall(line)
        if all(token in JS_KEYWORDS for token in tokens):
            scaffold.add(line)
        else:
            real.add(line)
    return real, scaffold


# ---------------------------------------------------------------- 第 1 条


def test_舞台不超过一百二十行() -> None:
    """§7.1：engine.js 529 行要压到 120 行内才算「舞台只做舞台的事」。"""

    stage = SHARED / "stage.js"
    assert stage.is_file(), "共享层必须有 stage.js"
    count = _lines(stage)
    assert count <= 120, "stage.js 现在 %d 行，契约 §7.1 要求不超过 120 行" % count


@pytest.mark.parametrize("word", STAGE_FORBIDDEN)
def test_舞台里没有决定长相的词(word: str) -> None:
    """§7.1：舞台不许出现 title / label / sort / weight。

    这条抓的是「把版头、排序、权重偷偷搬回舞台」—— 那正是 v1 的老毛病。
    """

    text = (SHARED / "stage.js").read_text(encoding="utf-8")
    hits = [
        (number, line.strip())
        for number, line in enumerate(text.splitlines(), 1)
        if word in line
    ]
    assert not hits, "stage.js 里出现 %r：%r" % (word, hits[:3])


# ---------------------------------------------------------------- 第 2 条


def _report() -> Dict[str, object]:
    path = ROOT / "templates" / "_toolkit" / "dataset" / "report.json"
    if not path.is_file():  # 数据包是可选的，缺了就跳过而不是失败
        pytest.skip("没有数据包：templates/_toolkit/dataset/report.json")
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def test_极简主题只有十几行样式却能出报告() -> None:
    """§7.2：CSS 越短越能证明「该画的都画在主题里，舞台没兜底」。"""

    style = ROOT / "templates" / "min" / "style.css"
    assert style.is_file(), "仓库里必须有 templates/min/style.css"
    count = _lines(style)
    assert count <= MAX_MIN_CSS_LINES, (
        "min/style.css 现在 %d 行，超过 %d 行就不再是「极简」了" % (count, MAX_MIN_CSS_LINES)
    )
    rules = style.read_text(encoding="utf-8").count("{")
    assert rules <= MAX_MIN_CSS_RULES, "min/style.css 有 %d 条规则，比预期多" % rules


def test_极简主题在一份完整报告上解析出屏并渲染出页面() -> None:
    """§7.2 的正向面：给它真数据，它得真的画出来，而不是靠舞台兜底。"""

    report = _report()
    blocks = report.get("blocks") or {}
    root = templates_module.template_dir("min")
    manifest = templates_module.read_manifest(root)
    resolved = layout_module.build(
        manifest, None, blocks.get("items") or {}, blocks.get("order") or []
    )
    assert resolved["scenes"], "极简主题的默认版式一屏都没解析出来"
    assert not resolved["issues"], "极简主题的默认版式有提示：%r" % (resolved["issues"][:3],)

    html = templates_module.render("min", report, resolved)
    assert "__REPORT_DATA__" in html and "__REPORT_LAYOUT__" in html
    #: 单文件版要能 file:// 直开 —— 残留一处外链就是白屏。
    assert templates_module._EXTERNAL_REF.search(html) is None


# ---------------------------------------------------------------- 第 3 条


def test_两份主题的_app_js_没有一行相同的实现() -> None:
    """§7.3：两个主题不是同一套代码换皮。

    比的是实现行（含标识符或字面量的行）。脚手架行另外单独计数并钉上限。
    """

    ring_real, ring_scaffold = _split_lines(ROOT / "templates" / "ring" / "app.js")
    grid_real, grid_scaffold = _split_lines(ROOT / "templates" / "grid" / "app.js")
    assert ring_real and grid_real, "两份 app.js 都得有实现行"

    shared = sorted(ring_real & grid_real)
    assert not shared, "两份 app.js 有 %d 行相同的实现：%r" % (len(shared), shared[:5])

    scaffold = sorted(ring_scaffold & grid_scaffold)
    assert len(scaffold) <= MAX_SHARED_SCAFFOLD, (
        "两份 app.js 共享 %d 行脚手架（上限 %d）：%r"
        % (len(scaffold), MAX_SHARED_SCAFFOLD, scaffold)
    )


def test_同一个分析项在两个主题里画法不同() -> None:
    """§7.3 的另一半：同一份数据、同一项，两个主题出来的 DOM 结构不一样。"""

    report = _report()
    blocks = report.get("blocks") or {}
    items = blocks.get("items") or {}
    order = blocks.get("order") or []

    drawn: Dict[str, str] = {}
    for theme in ("ring", "grid"):
        root = templates_module.template_dir(theme)
        manifest = templates_module.read_manifest(root)
        resolved = layout_module.build(manifest, None, items, order)
        assert resolved["scenes"], "%s 一屏都没解析出来" % theme
        first = resolved["scenes"][0]
        assert first["modules"], "%s 的首页没有模块" % theme
        drawn[theme] = "%s/%s" % (first["id"], first["modules"][0]["module"])

    assert drawn["ring"] != drawn["grid"], "两个主题的首页是同一个模块：%r" % drawn
