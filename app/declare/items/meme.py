"""梗文化：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(id='meme.hot', computeRevision=6, name='热门表达', desc='通过独立支持筛选的表达候选，按命中消息数排；不自动判定为梗', domain='meme', grade='一档', cost='实测 2.11s（阶段1）＋ 1.0–4.9s（阶段2）', layer='stats', sources=('messages', 'memes', 'meme_facts'), params=(), outputs={'main': OutputDecl(subject='group', prim='rank', schema='meme.hot/main', schemaRevision=4, format={'unit': '次', 'details': (('senders', {'unit': ' 人用过'}),)}, rule={'rank': 'desc', 'filter': 'nonzero'}), 'personal': OutputDecl(subject='person', prim='person', schema='meme.hot/personal', schemaRevision=4, format={'unit': '次'}, rule={'rank': 'desc', 'filter': 'all'})}),
    ItemDecl(
        computeRevision=2,
        id="meme.repeat",
        name="复读榜",
        desc="被复读最多的那句话",
        domain="meme",
        grade="一档",
        cost="实测 0.219s",
        layer="stats",
        sources=("messages", "repeats", "repeat_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="rank",
                schema="meme.repeat/main",
                schemaRevision=3,
                format={
                    "unit": "条",
                    "references": (("initiator", "initiatorName"),),
                    "details": (
                        ("senders", {"unit": " 人"}),
                        ("initiatorName", {"prefix": "起头的是 "}),
                    ),
                },
                rule={"rank": "desc", "filter": "nonzero"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="meme.repeat/personal",
                schemaRevision=3,
                format={"unit": "段"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="meme.numeric",
        name="纯数字串",
        desc="666/233/799 这类数字梗，裸发率多少",
        domain="meme",
        grade="二档",
        cost="实测 0.063s",
        layer="stats",
        sources=("messages", "numerics", "numeric_facts", "message_facts"),
        params=(),
        computeRevision=3,
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="rank",
                schema="meme.numeric/main",
                schemaRevision=3,
                format={
                    "unit": "次",
                    "details": (
                        ("senders", {"unit": " 人"}),
                        ("bareRatio", {"style": "percent", "prefix": "裸发 "}),
                    ),
                },
                rule={"rank": "desc", "filter": "nonzero", "top": 30},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="meme.numeric/personal",
                schemaRevision=3,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(id='meme.verdicts', name='表达使用概况', desc='多人、跨日、多轮与字面变体的候选种数；维度非互斥，不可相加', domain='meme', grade='二档', cost='<10ms', layer='stats', sources=('messages', 'memes', 'meme_facts'), params=(), outputs={'main': OutputDecl(subject='group', prim='rank', schema='meme.verdicts/main', schemaRevision=4, format={'unit': '种'}, rule={'rank': 'desc', 'filter': 'all'}), 'personal': OutputDecl(subject='person', prim='person', schema='meme.verdicts/personal', schemaRevision=4, format={'unit': '种'}, rule={'rank': 'desc', 'filter': 'all'})}, computeRevision=3),
    ItemDecl(id='meme.stats', name='表达候选统计', desc='候选数、保留数、抑制数与可核对的使用证据', domain='meme', grade='二档', cost='<1ms', layer='stats', sources=('messages', 'memes', 'meme_facts'), params=(), outputs={'main': OutputDecl(subject='group', prim='meta', schema='meme.stats/main', schemaRevision=4, format={'unit': '', 'omitFacts': ('allCandidates', 'suppressedCandidates', 'families')}, rule={'rank': 'none', 'filter': 'all'})}, computeRevision=3),
    ItemDecl(
        id="meme.repeatFollowers",
        name="接着复读的次数",
        desc="按本人跟随发送次数计，包含两条形成的跟随和同人重复",
        computeRevision=2,
        domain="meme",
        grade="二档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "repeats", "repeat_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="meme.repeatFollowers/main",
                schemaRevision=3,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="meme.repeatInitiators",
        name="复读起头段数",
        desc="按本人起头且达到门槛的复读段数计，不证明原创",
        computeRevision=2,
        domain="meme",
        grade="二档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "repeats", "repeat_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="meme.repeatInitiators/main",
                schemaRevision=3,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="meme.shortStats",
        computeRevision=3,
        name="短梗统计",
        desc="短梗通道的统计明细",
        domain="meme",
        grade="三档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "short_memes", "short_meme_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="meme.shortStats/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="meme.numericStats",
        name="数字串统计",
        desc="数字串的统计明细",
        domain="meme",
        grade="三档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "numerics", "numeric_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="meta",
                schema="meme.numericStats/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
)
