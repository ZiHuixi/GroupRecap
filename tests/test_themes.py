# -*- coding: utf-8 -*-
"""主题系统测试：4 套内置主题的完整性 + 用户主题的容错。

主题是「一组 CSS 变量」，前端把变量直接写到 :root 上。所以这里守两件事：
* 变量清单（THEME_VARS）与内置主题必须**永远齐全**——少一个变量，页面上
  就会有一块文字用默认黑字压在深色底上，肉眼立刻可见；
* 用户放进去的 JSON **再烂也不能把整页带崩**——一个手滑的文件只该被跳过。

与内置主题有关的一条用例刻意不断言「改副本不会影响原件」：内置主题用的是
浅拷贝，builtin_themes()[1]["vars"] 与 BUILTIN 是同一个 dict，改了会污染后续
用例。这里改为断言这个**已知的共享行为**，并在注释里说明（详见
tests/BUGS-FOUND.md 的 meme-lab 节 #3）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.render.themes import (
    BUILTIN,
    THEME_VARS,
    _normalize,
    builtin_themes,
    user_themes,
)

COLOR_VARS = tuple(name for name in THEME_VARS if name not in ("--radius", "--font"))


def _theme_payload(theme_id: str = "mine", **overrides):
    """一份完整的合法用户主题。"""

    variables = {name: "#123456" for name in THEME_VARS}
    variables["--radius"] = "10px"
    variables["--font"] = "system-ui, sans-serif"
    payload = {"id": theme_id, "name": "我的主题", "description": "测试用", "vars": variables}
    payload.update(overrides)
    return payload


def _write(folder: Path, name: str, payload) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(
        payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


# ------------------------------------------------------------- 变量清单


def test_theme_vars_are_exactly_eleven() -> None:
    """变量清单是判据不是建议：数量与顺序都必须稳定（前端按它生成 CSS）。"""

    assert isinstance(THEME_VARS, tuple)
    assert len(THEME_VARS) == 11
    assert THEME_VARS[:3] == ("--bg", "--bg-soft", "--panel")
    assert THEME_VARS[-2:] == ("--radius", "--font")
    assert len(set(THEME_VARS)) == len(THEME_VARS)


# ------------------------------------------------------------- 内置主题


def test_builtin_has_four_themes_with_unique_ids() -> None:
    assert len(BUILTIN) == 4
    ids = [theme["id"] for theme in BUILTIN]
    assert ids == ["classic", "cyber", "paper", "vivid"]
    assert len(set(ids)) == 4


def test_every_builtin_theme_has_all_variables() -> None:
    """少一个变量 = 页面某处颜色不生效，这是最贵的一类 bug。"""

    for theme in BUILTIN:
        assert set(theme) == {"id", "name", "description", "builtin", "vars"}
        assert theme["builtin"] is True
        missing = [name for name in THEME_VARS if name not in theme["vars"]]
        assert not missing, "%s 缺少 %s" % (theme["id"], missing)
        extra = [name for name in theme["vars"] if name not in THEME_VARS]
        assert not extra, "%s 多了未知变量 %s" % (theme["id"], extra)


def test_builtin_color_variables_are_hex() -> None:
    """颜色必须是井号加六位十六进制；写成 rgb() 或三位简写会让透明度叠加算错。"""

    for theme in BUILTIN:
        for name in COLOR_VARS:
            value = theme["vars"][name]
            assert value.startswith("#") and len(value) == 7, (theme["id"], name, value)
            int(value[1:], 16)  # 不是合法十六进制就会抛 ValueError


def test_builtin_radius_is_css_length() -> None:
    for theme in BUILTIN:
        radius = theme["vars"]["--radius"]
        assert radius.endswith("px")
        assert radius[:-2].isdigit()


def test_builtin_font_mentions_a_fallback() -> None:
    """font 变量必须带兜底字体族，否则某些机器上会退化成衬线。"""

    for theme in BUILTIN:
        font = theme["vars"]["--font"]
        assert "," in font, "%s 的 --font 没有兜底" % theme["id"]
        assert font.strip()


def test_builtin_themes_returns_equal_copy() -> None:
    """返回值与模块级 BUILTIN 等值（是副本，不是同一个 list）。"""

    themes = builtin_themes()
    assert themes == BUILTIN
    assert themes is not BUILTIN
    assert themes[0] is not BUILTIN[0]


def test_builtin_themes_copy_should_not_share_nested_vars() -> None:
    """docstring 承诺的「防止调用方改到模块级数据」必须对 vars 也成立。"""

    themes = builtin_themes()
    original = BUILTIN[1]["vars"]["--fg"]
    try:
        themes[1]["vars"]["--fg"] = "#000000"
        assert BUILTIN[1]["vars"]["--fg"] == original, "改副本污染了模块级 BUILTIN"
    finally:
        # 无论断言成败都要复原：模块级数据被污染会让后续用例读到脏值
        BUILTIN[1]["vars"]["--fg"] = original


# ------------------------------------------------------------- 归一化


def test_normalize_fills_defaults() -> None:
    theme = _normalize({"id": "  mine  ", "vars": _theme_payload()["vars"]}, source="a.json")
    assert theme["id"] == "mine"                 # id 会 strip
    assert theme["name"] == "mine"               # name 缺省回落成 id
    assert theme["description"] == ""
    assert theme["builtin"] is False
    assert list(theme["vars"]) == list(THEME_VARS)   # 输出顺序即展示顺序


def test_normalize_stringifies_ids_and_names() -> None:
    theme = _normalize({"id": 123, "name": None, "vars": _theme_payload()["vars"]}, source="a.json")
    assert theme["id"] == "123"
    assert theme["name"] == "123"


def test_normalize_rejects_missing_id() -> None:
    with pytest.raises(ValueError) as excinfo:
        _normalize({"vars": _theme_payload()["vars"]}, source="f.json")
    assert "f.json" in str(excinfo.value)
    assert "id" in str(excinfo.value)


def test_normalize_rejects_missing_variables() -> None:
    """缺变量时一次性报全（不是遇到第一个就停），用户能一次改完。"""

    payload = _theme_payload()
    del payload["vars"]["--accent"]
    del payload["vars"]["--font"]
    with pytest.raises(ValueError) as excinfo:
        _normalize(payload, source="f.json")
    message = str(excinfo.value)
    assert "缺少主题变量" in message
    assert "--accent" in message and "--font" in message


def test_normalize_ignores_unknown_extra_keys() -> None:
    theme = _normalize(_theme_payload(unknown="x", vars={**_theme_payload()["vars"]}), source="a.json")
    assert "unknown" not in theme
    assert set(theme) == {"id", "name", "description", "builtin", "vars"}


def test_normalize_quotes_no_keyword_source() -> None:
    """source 是关键字参数（不是位置参数），调用约定不能悄悄变。"""

    with pytest.raises(TypeError):
        _normalize({"id": "x", "vars": _theme_payload()["vars"]}, "a.json")  # type: ignore[misc]


def test_normalize_should_reject_none_variable_value() -> None:
    """变量值是 None 时应当是「缺变量」，而不是落库成字符串 None。"""

    payload = _theme_payload()
    payload["vars"]["--bg"] = None
    with pytest.raises(ValueError):
        _normalize(payload, source="f.json")


# ------------------------------------------------------------- 用户主题目录


def test_user_themes_missing_folder_returns_empty(tmp_path: Path) -> None:
    assert user_themes(tmp_path / "nope") == []


def test_user_themes_reads_valid_files_in_name_order(tmp_path: Path) -> None:
    _write(tmp_path, "b.json", _theme_payload("second"))
    _write(tmp_path, "a.json", _theme_payload("first"))
    themes = user_themes(tmp_path)
    assert [theme["id"] for theme in themes] == ["first", "second"]
    assert all(theme["builtin"] is False for theme in themes)


def test_user_themes_skips_broken_json(tmp_path: Path) -> None:
    _write(tmp_path, "bad.json", "{ not json")
    _write(tmp_path, "good.json", _theme_payload("good"))
    assert [theme["id"] for theme in user_themes(tmp_path)] == ["good"]


def test_user_themes_skips_missing_variables(tmp_path: Path) -> None:
    """半个主题比没有还糟：缺变量整份拒绝，但不影响同目录其它主题。"""

    payload = _theme_payload("half")
    del payload["vars"]["--border"]
    _write(tmp_path, "half.json", payload)
    _write(tmp_path, "good.json", _theme_payload("good"))
    ids = [theme["id"] for theme in user_themes(tmp_path)]
    assert ids == ["good"]


def test_user_themes_ignores_non_json_files_and_subfolders(tmp_path: Path) -> None:
    _write(tmp_path, "good.json", _theme_payload("good"))
    _write(tmp_path, "note.txt", "这不是主题")
    (tmp_path / "sub").mkdir()
    _write(tmp_path / "sub", "inner.json", _theme_payload("inner"))
    assert [theme["id"] for theme in user_themes(tmp_path)] == ["good"]


def test_user_themes_empty_folder(tmp_path: Path) -> None:
    assert user_themes(tmp_path) == []


def test_user_themes_survives_non_dict_json(tmp_path: Path) -> None:
    """一个内容为 1,2,3 的 JSON 数组文件不该让整个目录读取失败。"""

    _write(tmp_path, "list.json", [1, 2, 3])
    _write(tmp_path, "good.json", _theme_payload("good"))
    themes = user_themes(tmp_path)
    assert [theme["id"] for theme in themes] == ["good"]


def test_user_themes_skips_nested_vars_list(tmp_path: Path) -> None:
    """vars 写成 list 时抛的是 ValueError（缺变量），会被静默跳过。"""

    _write(tmp_path, "listvars.json", {"id": "x", "vars": ["--bg"]})
    _write(tmp_path, "good.json", _theme_payload("good"))
    assert [theme["id"] for theme in user_themes(tmp_path)] == ["good"]
