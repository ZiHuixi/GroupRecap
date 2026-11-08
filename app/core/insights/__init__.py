# -*- coding: utf-8 -*-
"""分析项（insight）包：12 原语 + 207 项。

各域模块只声明「怎么算」，元数据（名称 / 原语 / 一句话 / 档位 / 设计单元）
统一放在 ``registry.py`` 的一张表里。导入这个包即完成注册 —— 域模块必须全部 import，否则对应
的分析项不会出现在报告里（``tests/test_units.py`` 会钉住项数齐全）。
"""

from .base import (  # noqa: F401
    PRIMITIVES,
    LAYERS,
    TIERS,
    InsightSpec,
    InsightContext,
    InsightsResult,
    REGISTRY,
    build_insights,
    register_item,
    spec_of,
    all_specs,
    sample_min,
    top_people,
)
from .registry import (  # noqa: F401
    DOMAIN_IDS,
    DOMAIN_NAMES,
    ITEMS,
    ITEM_META,
    PERSON_IDS,
    SORTS,
    ItemDecl,
    check,
    decl_of,
    ids,
)

#: 23 个域模块。**必须全部 import**，注册靠的是 import 副作用。
from . import (  # noqa: F401, E402
    cmp,
    cross,
    emote,
    emoji,
    face,
    group,
    hist,
    life,
    market,
    media,
    meme,
    msg,
    pack,
    person,
    play,
    qa,
    rec,
    rel,
    social,
    struct,
    time,
    topic,
    word,
)
