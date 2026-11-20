"""群级元信息：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="group.profile",
        name="群身份",
        desc="群名、群号、群主、成员总数——这份报告讲的是哪个群",
        domain="group",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "report_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="group.profile/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="group.span",
        name="时间跨度",
        desc="第一条到最后一条隔了多少天、中间断没断",
        domain="group",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "report_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="group.span/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="group.volume",
        name="体量",
        desc="总条数、总字数、参与人数、日均条数",
        domain="group",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "report_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="group.volume/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="group.filter",
        name="剔除明细",
        desc="剔掉了多少条、为什么剔（机器人/系统/空消息）",
        domain="group",
        grade="一档",
        cost="<1ms",
        layer="stats",
        computeRevision=2,
        sources=("messages", "report_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="group.filter/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="group.identity",
        name="身份合并",
        desc="同一个人换了号或改了名，合并成了几条",
        domain="group",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "report_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="group.identity/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="group.resources",
        name="资源体积",
        desc="图片/视频/文件各占多少 MB",
        domain="group",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "report_facts", "resource_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="group.resources/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="group.notices",
        name="分析提示",
        desc="数据本身有什么毛病（缺字段、解析失败、时长全 0）",
        domain="group",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "report_quality"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="group.notices/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
)
