"""跨维度：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="cross.cardCrowd",
        name="卡片×人群",
        desc="爱发卡片的是哪类人",
        domain="cross",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "resource_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="pairs",
                schema="cross.cardCrowd/main",
                schemaRevision=2,
                format={
                    "unit": "条",
                    "countTo": True,
                    "references": (("from", "fromName"),),
                    "details": (("share", {"unit": "%", "prefix": "占他发言 "}),),
                },
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="cross.cardCrowd/personal",
                schemaRevision=2,
                format={"unit": "条"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="cross.lengthCrowd",
        computeRevision=2,
        name="长度×人群",
        desc="活跃的人说话更长还是更短",
        domain="cross",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "member_facts"),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="compare",
                schema="cross.lengthCrowd/main",
                schemaRevision=2,
                format={
                    "unit": "字/条",
                    "details": (("people", {"unit": "人"}), ("messages", {"unit": "条"})),
                },
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="cross.lengthCrowd/personal",
                schemaRevision=2,
                format={"unit": "字"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="cross.botHuman",
        computeRevision=2,
        name="机器人×人类",
        desc="机器人和人各占多少条",
        domain="cross",
        grade="二档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "bot_population"),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="compare",
                schema="cross.botHuman/main",
                schemaRevision=2,
                format={
                    "unit": "条",
                    "details": (("people", {"unit": "人"}), ("share", {"style": "percent"})),
                },
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="cross.botHuman/personal",
                schemaRevision=2,
                format={"unit": "%"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="cross.repeatNet",
        name="复读×人群",
        desc="复读网络里的圈子",
        domain="cross",
        grade="二档",
        cost="<10ms",
        layer="stats",
        computeRevision=2,
        sources=("messages", "repeats", "repeat_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="graph",
                schema="cross.repeatNet/main",
                schemaRevision=2,
                format={"unit": "", "nodes": "person"},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
)
