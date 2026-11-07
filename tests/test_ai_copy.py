# -*- coding: utf-8 -*-
"""AI 文案（app/render/ai.py + POST /api/ai/copy）的回归测试。

这个文件是补票：在这之前 ai.py **一条单测都没有**，所以里面那段「按榜逐个点评」
的死分支（读 `report["leaderboards"]`，而报告顶层早就不再有这个键）活了很久没人
发现。教训是——没人跑的代码不会被发现是死的。

两条边界必须守住（模块 docstring 写过，这里逐条验）：

* 送给模型的上下文只包含群名 / 消息量 / 时间跨度 / 高频词，**不把整份名单发出去**；
* 没有 key 就优雅降级，不报错；

**不联网**：下面用假的 `openai` 模块替掉真包，只观察我们发出去的消息内容。
"""

from __future__ import annotations

import sys
import types
from typing import Any, Dict, List, Optional

import pytest

from app.render import ai as ai_module

#: `api` 夹具定义在 test_api.py 里（不在 conftest），导入即等于在本模块重新注册。
from tests.test_api import api as api  # noqa: F401  (夹具靠导入注册)


class _FakeMessage:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeChoice:
    def __init__(self, content: str) -> None:
        self.message = _FakeMessage(content)


class _FakeResp:
    def __init__(self, content: str) -> None:
        self.choices = [_FakeChoice(content)]


class _FakeCompletions:
    """记录每次调用收到的 messages，返回固定文案。"""

    def __init__(self, reply: str = "  这是模型写的文案  ") -> None:
        self.reply = reply
        self.calls: List[Dict[str, Any]] = []

    def create(self, **kwargs: Any) -> _FakeResp:
        self.calls.append(kwargs)
        return _FakeResp(self.reply)


class _FakeChat:
    def __init__(self, completions: _FakeCompletions) -> None:
        self.completions = completions


class _FakeClient:
    def __init__(self, completions: _FakeCompletions, **kwargs: Any) -> None:
        self.chat = _FakeChat(completions)
        self.init_kwargs = kwargs


@pytest.fixture()
def fake_openai(monkeypatch: pytest.MonkeyPatch) -> _FakeCompletions:
    """把 `from openai import OpenAI` 换成一个假实现，返回那个记录器。"""

    completions = _FakeCompletions()
    module = types.ModuleType("openai")

    def _factory(**kwargs: Any) -> _FakeClient:
        return _FakeClient(completions, **kwargs)

    module.OpenAI = _factory  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "openai", module)
    return completions


#: 一份形状接近真实报告的样本。故意塞一个人名进来，验它不会被发给模型。
SAMPLE_REPORT: Dict[str, Any] = {
    "meta": {
        "group_name": "夜航船读书会",
        "total_messages": 3823,
        "analyzed_messages": 3798,
        "days": 218.5,
    },
    "topWords": [{"word": "绝版书"}, {"word": "下周"}, {"word": "读"}],
    "senders": [{"uin": "20000001", "name": "沈砚", "message_count": 400}],
    "blocks": {"items": {"msg.count": {"payload": {"rows": [{"name": "沈砚", "value": 400}]}}}},
}


# --------------------------------------------------------------- 纯函数层


def test_摘要只带四个口径和高频词(fake_openai: _FakeCompletions) -> None:
    """摘要里出现的必须只有这几类，且不能把人名或榜单明细带出去。"""

    text = ai_module._summarize(SAMPLE_REPORT)
    assert "夜航船读书会" in text
    assert "3823" in text
    assert "3798" in text
    assert "218.5" in text
    assert "绝版书" in text
    #: 名单与榜单明细不该进模型上下文
    assert "沈砚" not in text
    assert "榜单" not in text


def test_摘要取前十二个高频词() -> None:
    report = {"topWords": [{"word": "词%d" % i} for i in range(30)]}
    text = ai_module._summarize(report)
    assert "词11" in text
    assert "词12" not in text


def test_没有高频词也能出摘要() -> None:
    """topWords 缺失是常态（老报告、或用户把词云关掉了），不能因此报错。"""

    text = ai_module._summarize({"meta": {}})
    assert "（未命名）" in text
    assert "高频词" not in text


# --------------------------------------------------------------- 调用层


def test_没有_key_直接抛_value_error(fake_openai: _FakeCompletions) -> None:
    with pytest.raises(ValueError, match="没有 API Key"):
        ai_module.compose_copy(SAMPLE_REPORT, api_key="")
    assert fake_openai.calls == []


def test_模型返回的文案去掉首尾空白(fake_openai: _FakeCompletions) -> None:
    text = ai_module.compose_copy(SAMPLE_REPORT, api_key="sk-test")
    assert text == "这是模型写的文案"


def test_额外要求拼进系统指令而不是用户消息(fake_openai: _FakeCompletions) -> None:
    ai_module.compose_copy(SAMPLE_REPORT, api_key="sk-test", prompt="  再短一点  ")
    call = fake_openai.calls[0]
    system = call["messages"][0]["content"]
    user = call["messages"][1]["content"]
    assert "额外要求：再短一点" in system
    assert "再短一点" not in user


def test_只发一条总览指令(fake_openai: _FakeCompletions) -> None:
    """scope 这一档已经删了：报告顶层不再分条列榜单，按榜点评无数据可依。

    万一有人把「按榜逐个点评」加回来，这条会挂——那时必须同时把
    `report["leaderboards"]` 这个数据源也加回来，两件事不能只做一半。
    """

    ai_module.compose_copy(SAMPLE_REPORT, api_key="sk-test")
    system = fake_openai.calls[0]["messages"][0]["content"]
    assert "总览" in system
    assert "榜单" not in system


# --------------------------------------------------------------- HTTP 层


def test_接口层传_scope_也不生效(api, fake_openai: _FakeCompletions) -> None:
    """老客户端还会在 body 里塞 `scope`，服务端不读它、也不因此报错。"""

    report_id = _make_report(api)
    resp = api.client.post(
        "/api/ai/copy",
        json={"report_id": report_id, "scope": "boards"},
        headers={"X-API-Key": "sk-test"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["text"] == "这是模型写的文案"
    assert "榜单" not in fake_openai.calls[0]["messages"][0]["content"]


def test_上游失败时是_502_不是_500(api, monkeypatch: pytest.MonkeyPatch) -> None:
    """compose_copy 的约定是「任何失败都抛 ValueError」，接口层必须接住。

    不接的后果实测过：用户点「重试」拿到的是 500 + 一句 Internal Server Error，
    看不出是 key 错了、网关断了，还是程序自己崩了。
    """

    from app.render import ai as ai_mod

    def _boom(*args: Any, **kwargs: Any) -> str:
        raise ValueError("调用模型失败: connection refused")

    monkeypatch.setattr(ai_mod, "compose_copy", _boom)
    report_id = _make_report(api)
    resp = api.client.post(
        "/api/ai/copy",
        json={"report_id": report_id},
        headers={"X-API-Key": "sk-test"},
    )
    assert resp.status_code == 502, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert "connection refused" in body["message"]


def _make_report(api) -> str:
    """同步跑完一次分析，返回 report_id。"""

    from tests._helpers import leaderboard_fixture, write_export

    path = write_export(api.src, leaderboard_fixture())
    resp = api.client.post(
        "/api/report/sync",
        files={"file": ("export.json", path.read_bytes(), "application/json")},
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["report_id"])
