"""Generate the public analysis catalog or detailed synthetic output examples."""

import argparse
from collections import Counter
import csv
import inspect
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.declare.metrics import METRICS
from app.declare.recipes import RECIPES
from app.declare.registry import BY_DOMAIN, DOMAIN_NAMES, ITEMS, OUTPUTS_BY_REF
from app.declare.sources import effective_keys
from app.measure.metrics import METRIC_EVALUATORS
from app.measure.runtime import validate_runtime


CATALOG = ROOT / "docs/ANALYSIS_CATALOG.md"
DOMAIN_SUMMARIES = {
    "group": "交代群身份、统计范围与整体体量，并记录输入筛选、身份归并和数据提示。发言人数按报告范围计算，成员总数取决于采集来源。",
    "time": "按北京时间观察发言节奏。日期、星期和小时分布反映消息记录，作息标签描述发言时段。",
    "msg": "从消息条数、字数、连续发送及等待间隔观察发言方式。每项采用相应的消息或正文样本。",
    "social": "用可解析的 @、引用回复、合并转发与互动事件描述成员之间的往来。计数、方向和对象都有各自的读数。",
    "rel": "从具体互动事件看搭档、集中程度、方向差和后续发言。结果适用于报告范围内可观测的互动。",
    "word": "通过分词、词频和文字规则观察用词与写法。词云和校对入口沿用各项的质量筛选与样本要求。",
    "topic": "按词语共现、时间突增、问句规则与分享来源观察话题线索。结论受词表、时间范围和输入字段影响。",
    "media": "按图片、语音、通话、文件、链接和分享卡片统计出现次数、时长、来源与体积。体积和时长读数以资源自带的元数据为基础。",
    "share": "按语义归类统计小程序、视频动态与直播、文章与公众号等结构化分享的来源、次数和参与成员。",
    "emote": "把平台自带表情、商城表情、自定义表情包和正文 Unicode emoji 的出现次数汇总，可按时间或成员查看。",
    "face": "统计当前数据源平台自带表情的使用次数及常见表情，尽量保留原来的标识和名称。",
    "market": "单独查看商城表情的发送情况，以消息中识别出的商城表情元素为样本。",
    "pack": "观察自定义表情包的使用、库存和复用。图片身份优先使用 MD5，缺少 MD5 时采用可用的完整地址。",
    "emoji": "按正文 emoji 字形识别与归类，组合字形以簇为单位。分类标签描述可识别的符号。",
    "meme": "从连续原文、复读段和数字表达中寻找可回顾的候选。候选命中和复读事件各有计数规则，审核可查看命中的证据。",
    "person": "提供报告成员的名册、别名、头像映射和可比行为读数，让个人页面使用统一的成员身份。",
    "life": "从消息日历和入群事件观察活跃范围、参与集中度、沉默与回归。新成员读数取决于能否取得入群证据。",
    "rec": "寻找所选期间内的消息、图片与时间纪录。每项说明时间分桶或滑动窗口，以及个人结果的归属。",
    "cmp": "比较不同日期、月份或成员的表现。前后半段按报告区间计算，月度项目按自然年月统计。",
    "play": "用统计规则把群聊行为做成可阅读的趣味比较，适用于当前群和所选期间。",
    "struct": "用成员参与份额概括群体结构，并保留参与人数等解释该比例所需的分母。",
    "hist": "从旧消息被引用、消息类型与系统事件回顾群内历史。结果依赖消息和事件在采集范围内可定位。",
    "cross": "把消息类别、发言量或复读参与与成员读数对照。先看分组方式，再解释结果。",
    "qa": "以采集到的原始消息检查序号、引用、解析字段和可用性。质量提示用于定位问题，观测范围仍由来源决定。",
}
OUTPUT_SUBJECTS = {"group": "群聊", "person": "按成员"}
OUTPUT_SHAPES = {
    "rank": "排行", "pairs": "配对", "dist": "分布", "person": "个人读数",
    "stat": "汇总", "record": "纪录", "series": "时间序列", "compare": "对照",
    "meta": "信息与诊断", "graph": "网络", "cloud": "词云", "calendar": "日历",
}


def read_methods():
    with (ROOT / "tools/analysis_methods.tsv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    methods = {row["id"]: row["calculation"].strip() for row in rows}
    if len(methods) != len(rows) or methods.keys() != {item.id for item in ITEMS}:
        raise ValueError("Analysis methods must cover each registered item exactly once")
    if not all(methods.values()):
        raise ValueError("Each analysis item needs a calculation description")
    return methods


def render_catalog(methods):
    boundaries = Counter(RECIPES[item.id].boundary for item in ITEMS)
    lines = [
        "# 分析项目录",
        "",
        f"当前注册表包含 **{len(BY_DOMAIN)} 个域、{len(ITEMS)} 个分析项、"
        f"{len(OUTPUTS_BY_REF)} 个具名输出**。每项说明统计方法和输出形态。"
        "「按成员」表示结果以成员为统计对象，可以用于群聊排行或个人回顾。",
        "",
        "消息日期按北京时间理解。报告范围、来源字段、样本、主题和分享隐私共同决定实际展示。"
        "解读结果时请区分有效的零值、样本不足、未计算和不适用。"
        "[项目流程与架构](ANALYSIS_ARCHITECTURE.md)",
        "",
        "## 按域查找",
        "",
        "| 分析域 | 项数 |",
        "| --- | ---: |",
    ]
    for domain, items in BY_DOMAIN.items():
        lines.append(f"| [{DOMAIN_NAMES[domain]}](#domain-{domain}) · `{domain}` | {len(items)} |")
    for domain, items in BY_DOMAIN.items():
        lines += [
            "",
            f'<a name="domain-{domain}"></a>',
            "",
            f"## {DOMAIN_NAMES[domain]} · {domain}",
            "",
            DOMAIN_SUMMARIES[domain],
        ]
        for item in items:
            method = methods[item.id].replace("；", "。")
            boundary = RECIPES[item.id].boundary
            outputs = "、".join(
                f"`{name}`（{OUTPUT_SUBJECTS[output.subject]} · {OUTPUT_SHAPES[output.prim]}）"
                for name, output in item.outputs.items()
            )
            lines += [
                "",
                f'<a name="item-{item.id.lower().replace(".", "-")}"></a>',
                "",
                f"### {item.name} · `{item.id}`",
                "",
                method,
            ]
            if boundary and boundaries[boundary] == 1 and boundary not in methods[item.id]:
                lines += ["", boundary.replace("；", "。")]
            lines += ["", f"输出为 {outputs}。"]
    lines += [
        "",
        "## 查看字段和公式",
        "",
        "在仓库根目录执行 `python tools/theme.py catalog --item time.hour,play.mbti` 可查询"
        "输出字段、参数和合成样例。`python tools/build_analysis_methods.py` 生成含源码位置和样例的完整公式参考。",
        "",
        "本文由 `python tools/build_analysis_methods.py --catalog` 从注册表、配方和方法表生成。"
        "[方法表](../tools/analysis_methods.tsv)",
        "",
    ]
    return "\n".join(lines)


def main():
    validate_runtime()
    methods = read_methods()
    snapshot = json.loads(
        (ROOT / "templates/_toolkit/dataset/analysis.json").read_text(encoding="utf-8")
    )
    lines = [
        "# 当前配方、公式与合成输出示例",
        "",
        f"当前 {len(ITEMS)} 个解读配方、{len(METRICS)} 个共享指标、"
        f"{sum(len(item.outputs) for item in ITEMS)} 个具名输出。全部由数据集 → 指标 → 配方执行。",
        "",
        "本文件由 `python tools/build_analysis_methods.py` 生成；逐项方法的人工说明保存在 "
        "`tools/analysis_methods.tsv`，绑定、边界、源码和示例读取当前运行目录。示例只来自公开合成语料，"
        "用于检查输出格式与统计口径。",
        "",
        "消息范围与成员筛选由整份报告统一设置，算法和预处理参数按项独立。自然日采用东八区。"
        "默认样本门槛为 `max(5, min(200, round(人均发言量 × 0.1)))`；某些指标另用回复数、"
        "资源次数或最低峰值作为样本，须查看输出的 `n / minN / state`。0 和不可用状态含义不同。",
        "",
        "指标定义拥有公式，配方拥有指标实参、群级与个人投影。下列“共享公式”可以包含多项读数；"
        "“本项计算”解释选择了其中哪些读数。完整投影和字段用 `theme.py catalog --item <id>` 查询。",
        "",
    ]
    for index, item in enumerate(ITEMS, 1):
        recipe = RECIPES[item.id]
        metric = METRICS[recipe.metric]
        fn = METRIC_EVALUATORS[metric.id]
        source = Path(inspect.getsourcefile(fn)).resolve().relative_to(ROOT).as_posix()
        line = inspect.getsourcelines(fn)[1]
        args = json.dumps(dict(recipe.arguments), ensure_ascii=False)
        examples = {}
        for name, output in item.outputs.items():
            measure = snapshot["measures"].get(item.id, {}).get(name, {})
            cells = measure.get("rows", {})
            key = next((k for k, cell in cells.items() if cell.get("state", "ok") == "ok"), None)
            if key is None:
                key = next(iter(cells), None)
            examples[name] = {"subject": output.subject, "shape": output.prim}
            if key is not None:
                examples[name]["row"] = {key: cells[key]}
            if measure.get("facts"):
                examples[name]["facts"] = measure["facts"]
            if measure.get("detail"):
                examples[name]["detail"] = measure["detail"][:3]
            edges = measure.get("edges", {})
            if edges:
                examples[name]["edge"] = edges[0]
        lines += [
            f"## {index:03} · {item.id} · {item.name}",
            "",
            f"本项计算：{methods[item.id]}",
            "",
            f"共享数据：`{metric.dataset}`；指标：`{metric.id}`；指标读数单位：{metric.unit}。",
            "",
            f"共享公式：{metric.formula}",
            "",
            f"配方操作：`{recipe.operation}`；实参绑定：`{args}`。",
            "",
            f"解读：{recipe.explanation} 边界：{recipe.boundary}",
            "",
            "可调参数：" + ("、".join(f"`{key}`" for key in effective_keys(item)) or "无") + "。",
            "",
            f"指标实现：[{source}:{line}](../../../{source}#L{line})；"
            "配方声明：[recipes.py](../../../app/declare/recipes.py)。",
            "",
            "合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：",
            "",
            "```json",
            json.dumps(examples, ensure_ascii=False, indent=2),
            "```",
            "",
        ]
    target = ROOT / "tools/out/analysis-architecture/ANALYSIS_METHODS.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated {len(ITEMS)} recipe methods: {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--catalog", action="store_true", help="Update docs/ANALYSIS_CATALOG.md")
    mode.add_argument("--check-catalog", action="store_true", help="Check that the public catalog is current")
    args = parser.parse_args()
    if args.catalog or args.check_catalog:
        catalog = render_catalog(read_methods())
        if args.catalog:
            CATALOG.write_text(catalog, encoding="utf-8", newline="\n")
            print(f"Generated {len(ITEMS)} catalog entries: {CATALOG}")
        elif not CATALOG.is_file() or CATALOG.read_text(encoding="utf-8") != catalog:
            parser.exit(1, "Analysis catalog is stale. Run with --catalog to regenerate it.\n")
    else:
        main()
