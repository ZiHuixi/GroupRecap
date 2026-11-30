"""语言文本：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

WORD_CLOUD_LATIN_BOUNDARIES_REVISION = 5

ITEMS = (
    ItemDecl(
        id="word.density",
        computeRevision=3,
        name="分词率实验",
        desc="非标点分词数除以汉字数，不是实词占比",
        domain="word",
        grade="一档",
        cost="分词前置 8.4s",
        layer="mining",
        sources=("messages", "texts", "tokens", "language_facts"),
        params=("threshold.word.density_min_chars",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="word.density/main",
                schemaRevision=3,
                format={"unit": ""},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="word.repeatInMsg",
        computeRevision=3,
        name="单条内词重复",
        desc="同一条消息里同一个词说了几遍",
        domain="word",
        grade="一档",
        cost="分词前置 8.4s",
        layer="mining",
        sources=("messages", "tokens", "language_facts"),
        params=("threshold.word.repeat_in_msg_min",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="word.repeatInMsg/main",
                schemaRevision=3,
                format={"unit": "条"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="word.punctOnly",
        computeRevision=2,
        name="纯标点消息",
        desc="只发「？？？」「……」的消息有多少条",
        domain="word",
        grade="一档",
        cost="<10ms",
        layer="mining",
        sources=("messages", "texts", "language_facts"),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="word.punctOnly/main",
                schemaRevision=2,
                format={"unit": "条"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="word.cloud",
        name="关键词云",
        desc="全群最常出现的词",
        computeRevision=WORD_CLOUD_LATIN_BOUNDARIES_REVISION,
        domain="word",
        grade="一档",
        cost="分词前置 8.4s",
        layer="mining",
        sources=("word_freq", "message_facts"),
        params=("topWords.keep",),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="cloud",
                schema="word.cloud/main",
                schemaRevision=4,
                format={"unit": "", "omitFacts": ("discoveryEvidence",)},
                rule={"rank": "desc", "filter": "nonzero", "top": 150},
            ),
            "dedup": OutputDecl(
                subject="group",
                prim="cloud",
                schema="word.cloud/dedup",
                schemaRevision=4,
                format={"unit": "", "omitFacts": ("discoveryEvidence",)},
                rule={"rank": "desc", "filter": "nonzero", "top": 150},
                enabledWhen="analyze.collapse_repeats",
            ),
        },
    ),
    ItemDecl(
        computeRevision=2,
        id="word.abbrev",
        name="缩写候选",
        desc="过滤链接和路径后的全大写字母候选，不自动认定为黑话",
        domain="word",
        grade="一档",
        cost="分词前置 8.4s",
        layer="mining",
        sources=("messages", "texts", "language_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="cloud",
                schema="word.abbrev/main",
                schemaRevision=3,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero", "top": 80},
            )
        },
    ),
    ItemDecl(
        id="word.habit",
        computeRevision=3,
        name="常用与特色词",
        desc="跨日重复出现的词，结合平滑后的个人相对偏好",
        domain="word",
        grade="二档",
        cost="分词前置 8.4s",
        layer="mining",
        sources=("messages", "word_freq", "language_facts"),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="person",
                schema="word.habit/main",
                schemaRevision=3,
                format={"unit": "", "wordsTop": 3},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="word.punctPersona",
        computeRevision=3,
        name="标点人格",
        desc="用不用句号、几个感叹号，分成几种人",
        domain="word",
        grade="二档",
        cost="<10ms",
        layer="mining",
        sources=("messages", "texts", "language_facts"),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="person",
                schema="word.punctPersona/main",
                schemaRevision=3,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="word.pairs",
        computeRevision=3,
        name="拼词建议",
        desc="哪两个词老挨在一起，建议合成一个词",
        domain="word",
        grade="二档",
        cost="实测 4.15s",
        layer="stats",
        sources=("messages", "word_pairs", "language_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="pairs",
                schema="word.pairs/main",
                schemaRevision=3,
                format={
                    "unit": "次",
                    "details": (
                        ("pmi", {"prefix": "PMI ", "digits": 2}),
                        ("ab", {"prefix": "合并后「", "suffix": "」"}),
                    ),
                },
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="word.pairs/personal",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="word.kaomoji",
        computeRevision=3,
        name="颜文字",
        desc="(╯°□°)╯ 这类颜文字谁在用",
        domain="word",
        grade="三档",
        cost="<10ms",
        layer="mining",
        sources=("messages", "texts", "language_facts", "message_facts"),
        params=("threshold.word.kaomoji_max_chars",),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="cloud",
                schema="word.kaomoji/main",
                schemaRevision=3,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero", "top": 60},
            )
        },
    ),
)
