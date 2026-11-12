"""Generate current recipe contracts and public synthetic examples from the runtime."""

import csv
import inspect
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.declare.metrics import METRICS
from app.declare.recipes import RECIPES
from app.declare.registry import ITEMS
from app.declare.sources import effective_keys
from app.measure.metrics import METRIC_EVALUATORS
from app.measure.runtime import validate_runtime


def main():
    validate_runtime()
    methods = {
        row["id"]: row["calculation"]
        for row in csv.DictReader(
            (ROOT / "tools/analysis_methods.tsv").open(encoding="utf-8"), delimiter="\t"
        )
    }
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
        "不是现实群聊结论。完整可交互目录见 [迁移地图](audit/analysis-architecture/migration.html)。",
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
            f"指标实现：[{source}:{line}](../{source}#L{line})；"
            "配方声明：[recipes.py](../app/declare/recipes.py)。",
            "",
            "合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：",
            "",
            "```json",
            json.dumps(examples, ensure_ascii=False, indent=2),
            "```",
            "",
        ]
    target = ROOT / "docs/ANALYSIS_METHODS.md"
    target.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated {len(ITEMS)} recipe methods: {target}")


if __name__ == "__main__":
    main()
