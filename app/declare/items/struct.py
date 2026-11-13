"""结构统计：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="struct.pareto",
        name="二八分布",
        desc="前 20% 的人占了多少条（实测 87.7%）",
        domain="struct",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "temporal"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="stat",
                schema="struct.pareto/main",
                schemaRevision=2,
                format={"unit": "%"},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
)
