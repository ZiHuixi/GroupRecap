"""数据质量：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="qa.seqGap",
        name="seq 缺口",
        desc="导出数据里序号跳过了多少条（实测 21.8%）",
        domain="qa",
        grade="三档",
        cost="<1ms",
        layer="l1",
        sources=("messages", "report_quality"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="qa.seqGap/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="qa.emptyRef",
        name="空引用",
        desc="回复目标找不到对应消息的有多少条",
        domain="qa",
        grade="三档",
        cost="<1ms",
        layer="l1",
        sources=("messages", "report_quality"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="qa.emptyRef/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="qa.cardParse",
        name="卡片解析失败",
        desc="卡片消息里解析不出字段的比例",
        domain="qa",
        grade="三档",
        cost="<1ms",
        layer="l1",
        sources=("messages", "report_quality"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="qa.cardParse/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="qa.missingField",
        name="字段缺失",
        desc="哪些字段整列为空",
        domain="qa",
        grade="三档",
        cost="<1ms",
        layer="l1",
        sources=("messages", "report_quality"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="qa.missingField/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="qa.videoDuration",
        name="视频时长全 0",
        desc="视频消息的时长字段全为 0，不可用",
        domain="qa",
        grade="三档",
        cost="<1ms",
        layer="l1",
        sources=("messages", "report_quality"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="qa.videoDuration/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="qa.systemShare",
        name="系统消息占比",
        desc="系统消息占全部消息的比例（实测 5.5%）",
        domain="qa",
        grade="三档",
        cost="<1ms",
        layer="l1",
        sources=("messages", "report_quality"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="qa.systemShare/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
)
