# -*- coding: utf-8 -*-
"""出图层测试：imagePlan 的校验口径 + 面板注册表 + 最小渲染冒烟。

这组用例守护三件事：

1. **坏声明要在声明处报错**。模板是给用户自己写的，报错必须说清改哪一处；
   不能等画到一半才 TypeError。
2. **图片由模板定义，不是截图**。所以 normalize_plan 只认白名单里的比例/版式/块，
   任何越界都必须在这里被拦住。
3. **没数据的面板不许画成空框**。空面板画一句灰字，比静默跳过诚实。

所有数据都是合成夹具，绝不读 data/candidates 下的真实候选包；Pillow 没装时
渲染类用例整体 skip —— 出图是可选能力，不该让源码运行的人整套测试变红。
"""

from __future__ import annotations

import pytest

from app.render import images
from app.render.canvas import ImageError


def _manifest(**overrides) -> dict:
    """一份最小的合法 manifest：两个块、一张封面。"""

    base = {
        "id": "fake",
        "name": "测试模板",
        "theme": {"accent": "#ffd24a", "accent2": "#ff6f5e",
                  "paper": "#f3efe6", "ink": "#07070b"},
        "supports": ["group.profile", "board.talkative", "emoji.overview"],
        "imagePlan": {
            "ratio": "3:4",
            "width": 1080,
            "count": 1,
            "cards": [{"id": "cover", "kind": "cover", "title": "年度报告",
                       "blocks": ["group.profile"]}],
        },
    }
    base.update(overrides)
    return base


def _report() -> dict:
    """一份最小的候选包形状（取舍之后）：只有一个榜单与一个人。"""

    return {
        "meta": {"group_name": "测试群", "group_id": "123456",
                 "total_messages": 1000, "analyzed_messages": 900,
                 "days": 365, "time_range": {"start": "2025-01-01", "end": "2025-12-31"},
                 "filter": {"droppedTotal": 100, "dropped": {"system": 50, "recalled": 50}},
                 "identity": {"senders": 10, "multi_card_count": 2,
                              "renamed_nicknames": [], "null_uin_messages": 0},
                 "warnings": [], "top_n": 10},
        "leaderboards": {
            "talkative": {
                "title": "按消息条数", "unit": "条",
                "entries": [{"rank": 1, "name": "甲", "uin": "1", "sender_key": "1",
                             "value": 10, "display": "10 条", "message_count": 10}],
            }
        },
        "topWords": [{"rank": 1, "word": "一个", "freq": 5}],
        "hourDistribution": [1] * 24,
        "monthDistribution": [1] * 12,
        "weekdayDistribution": [1] * 7,
        "avatars": {},
        "senders": [{"key": "1", "uin": "1", "name": "甲"}],
        "emoji": {"overview": {"occ": 10, "people": 2, "pct": 1.5, "distinct": 3,
                               "all": [["😭", 5, 1]]}},
    }


# ------------------------------------------------------------------ 声明校验


def test_没有声明就返回_None():
    """模板不出图是合法状态，不是错误。"""

    assert images.normalize_plan({"supports": []}) is None
    assert images.normalize_plan({}) is None


def test_空_cards_报错():
    """声明了 imagePlan 却一张图都没有 —— 用户看不出哪里错，必须明说。"""

    manifest = _manifest(imagePlan={"cards": []})
    with pytest.raises(ImageError) as caught:
        images.normalize_plan(manifest)
    assert "cards" in str(caught.value)


def test_比例不在白名单报错():
    manifest = _manifest()
    manifest["imagePlan"]["ratio"] = "5:7"
    with pytest.raises(ImageError) as caught:
        images.normalize_plan(manifest)
    assert "5:7" in str(caught.value)


def test_宽度越界报错():
    manifest = _manifest()
    manifest["imagePlan"]["width"] = 100
    with pytest.raises(ImageError) as caught:
        images.normalize_plan(manifest)
    assert "640" in str(caught.value)


def test_count_与_cards_数量不一致报错():
    manifest = _manifest()
    manifest["imagePlan"]["count"] = 2
    with pytest.raises(ImageError) as caught:
        images.normalize_plan(manifest)
    assert "count" in str(caught.value)


def test_块不在_supports_里报错():
    manifest = _manifest()
    manifest["imagePlan"]["cards"][0]["blocks"] = ["person.persona"]
    with pytest.raises(ImageError) as caught:
        images.normalize_plan(manifest)
    assert "person.persona" in str(caught.value)


def test_同一张图里重复用块报错():
    manifest = _manifest()
    manifest["imagePlan"]["cards"][0]["blocks"] = ["group.profile", "group.profile"]
    with pytest.raises(ImageError) as caught:
        images.normalize_plan(manifest)
    assert "重复" in str(caught.value)


def test_卡片_id_重复报错():
    manifest = _manifest()
    card = dict(manifest["imagePlan"]["cards"][0])
    manifest["imagePlan"]["cards"].append(card)
    manifest["imagePlan"]["count"] = 2
    with pytest.raises(ImageError) as caught:
        images.normalize_plan(manifest)
    assert "重复" in str(caught.value)


def test_版式不在白名单报错():
    manifest = _manifest()
    manifest["imagePlan"]["cards"][0]["kind"] = "poster"
    with pytest.raises(ImageError) as caught:
        images.normalize_plan(manifest)
    assert "poster" in str(caught.value)


def test_正常声明归一成_画布尺寸():
    """3:4 的 1080 宽必须算出 1440 高 —— 画布尺寸由比例推，不由模板自己写。"""

    plan = images.normalize_plan(_manifest())
    assert plan is not None
    assert plan["width"] == 1080
    assert plan["height"] == 1440
    assert plan["count"] == 1
    assert plan["cards"][0]["kind"] == "cover"


def test_plan_for_api_不带整份_manifest():
    plan = images.plan_for_api(_manifest())
    assert plan is not None
    assert set(plan) == {"count", "ratio", "width", "height", "cards"}
    assert set(plan["cards"][0]) == {"id", "kind", "title"}


def test_坏声明时_plan_for_api_给_None():
    """列模板时坏声明不该 500，只该「这个模板不出图」。"""

    manifest = _manifest(imagePlan={"cards": [{"id": "x", "kind": "nope", "blocks": ["group.profile"]}]})
    assert images.plan_for_api(manifest) is None


# ------------------------------------------------------------------ 面板注册表


def test_每个_supports_里的域都有画法():
    """块 id 的域前缀决定画法；漏一个域，那类块会全画成「没有画法」。"""

    for block_id in (
        "group.profile", "board.talkative", "time.hour", "word.frequency",
        "meme.long", "person.roster", "emoji.overview", "emoji.heat",
    ):
        assert images._painter_for(block_id) is not None, block_id


def test_emoji_heat_用精确匹配优先():
    """emoji. 前缀会盖掉 emoji.heat，所以查表必须先查全长键。"""

    assert images._painter_for("emoji.heat") is images._p_heat
    assert images._painter_for("emoji.cats") is images._p_emoji


def test_没注册的块如实说没有画法():
    """宁可画一句「还没有画法」，也不能静默画个空框让模板作者以为生效了。"""

    assert images._painter_for("extra.timeline") is None


# ------------------------------------------------------------------ 渲染冒烟


def _pil_or_skip():
    try:
        from app.render import canvas
        canvas.pil_modules()
    except ImageError:
        pytest.skip("没装 Pillow，跳过渲染用例")


def test_渲染封面出_PNG_字节():
    _pil_or_skip()
    files = images.render_images(_manifest(), _report())
    assert len(files) == 1
    name, data = files[0]
    assert name == "cover.png"
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(data) > 1000


def test_没声明_imagePlan_时不出图():
    _pil_or_skip()
    assert images.render_images({}, _report()) == []


def test_渲染多块卡片不报错():
    _pil_or_skip()
    manifest = _manifest()
    manifest["imagePlan"]["cards"] = [{
        "id": "all", "kind": "feature", "title": "全部",
        "blocks": ["group.profile", "board.talkative", "emoji.overview"],
    }]
    files = images.render_images(manifest, _report())
    assert len(files) == 1
    assert files[0][1][:4] == b"\x89PNG"
