"""群史考古：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="hist.necro",
        name="化石级消息",
        desc="隔了很久才被回复的老消息（实测最长 22.0 天）",
        domain="hist",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "relation_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="record",
                schema="hist.necro/main",
                schemaRevision=2,
                format={"unit": "天", "replyAfter": "replyPid"},
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="hist.necro/personal",
                schemaRevision=2,
                format={"unit": "天"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="hist.types",
        computeRevision=2,
        name="消息类型演化",
        desc="文字/图片/表情/卡片的比例怎么变的",
        domain="hist",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "event_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="series",
                schema="hist.types/main",
                schemaRevision=2,
                format={"unit": "条"},
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="hist.types/personal",
                schemaRevision=2,
                format={"unit": "条"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="hist.system",
        name="系统消息史",
        desc="撤回/戳一戳/加群这些系统事件的历史",
        domain="hist",
        grade="二档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "event_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="dist",
                schema="hist.system/main",
                schemaRevision=2,
                format={"unit": "次", "share": True},
                rule={"rank": "desc", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="hist.system/personal",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
)
