# -*- coding: utf-8 -*-
"""桌面壳的行为约束：默认浏览器普通标签页、以及「用户不要了就退出」。

2026-11-02 起 launcher 不再用 Chromium 的 --app 无边框窗口（依据见
docs/UX-UPGRADE-PLAN.md §1.11 第 7 条），所以这里钉的不再是「候选浏览器
降级链 / 独立 profile / --no-sandbox」，而是两条退出判据：

1. 页面上点「退出程序」-> POST /api/shutdown -> 进程内 Event -> 秒退；
2. 前端心跳停了 -> 静默超时退出（用户直接关掉标签页的唯一判据）。

每一条都对应一次真实场景，所以用假时钟把判据钉死，不依赖真的能起浏览器。
"""

from __future__ import annotations

import sys

import pytest

from app import launcher
from app.infra import heartbeat
from app.infra import lifecycle


@pytest.fixture(autouse=True)
def _clean_signals():
    heartbeat.reset()
    lifecycle.reset()
    yield
    heartbeat.reset()
    lifecycle.reset()


# ------------------------------------------------------------------ 开页面


def test_open_page_uses_webbrowser(monkeypatch):
    """普通标签页：把 URL 交给操作系统，不拼任何浏览器参数。"""

    opened: list[str] = []
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: opened.append(url) or True)
    logs = _capture_logs()

    assert launcher.open_page("http://127.0.0.1:8765", logs) is True
    assert opened == ["http://127.0.0.1:8765"]
    assert "已在默认浏览器打开" in logs.text


def test_open_page_swallows_webbrowser_errors(monkeypatch):
    """浏览器注册表坏掉也不能让程序起不来 —— 地址会写进日志。"""

    def _boom(_url):
        raise OSError("no browser")

    monkeypatch.setattr(launcher.webbrowser, "open", _boom)
    logs = _capture_logs()

    assert launcher.open_page("http://127.0.0.1:8765", logs) is False
    assert "没能自动打开浏览器" in logs.text
    assert "http://127.0.0.1:8765" in logs.text


def test_open_page_reports_false_when_no_browser_registered(monkeypatch):
    monkeypatch.setattr(launcher.webbrowser, "open", lambda _url: False)
    logs = _capture_logs()
    assert launcher.open_page("http://127.0.0.1:8765", logs) is False
    assert "请手动访问" in logs.text


def test_launcher_has_no_app_window_machinery():
    """--app 那套机器（候选浏览器 / 独立 profile / --no-sandbox）必须删干净。

    它们每一个都是真实事故换来的补丁（0x80000003、黄色警告条、Edge 同步确认
    页、抢单实例锁），但普通标签页把它们全部抹平了。留着它们等于留着四条
    没人走的死代码路径，还会让后来的人以为「窗口模式还在」。
    """

    for gone in (
        "open_window",
        "_build_args",
        "_browser_candidates",
        "_profile_for",
        "_seed_profile_prefs",
        "_is_frozen",
        "_CHROMIUM_EXES",
        "_COMMON_FLAGS",
        "_EXTRA_FLAGS",
        "_WINDOW_SETTLE_SECONDS",
        "_CHROME_BREAKPOINT_EXIT",
    ):
        assert not hasattr(launcher, gone), "%s 应该已经删掉了" % gone


def test_free_port_returns_bindable_port():
    port = launcher._free_port()
    assert launcher.BASE_PORT <= port < launcher.BASE_PORT + launcher.PORT_PROBES


# ------------------------------------------------------------------ 退出判据


def test_wait_for_exit_returns_when_shutdown_requested(monkeypatch):
    """页面上点「退出程序」-> 秒退，不等心跳静默。"""

    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    lifecycle.request_shutdown()
    logs = _capture_logs()

    launcher._wait_for_exit(logs, alive=lambda: True)
    assert "收到退出请求" in logs.text


def test_wait_for_exit_returns_when_heartbeat_silent(monkeypatch):
    """用户直接把标签页关掉 -> 心跳停下 -> 静默超时收尸。"""

    now = [1000.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(heartbeat, "last", lambda: 1000.0)
    logs = _capture_logs()

    def _tick(_seconds):
        now[0] += 100.0

    monkeypatch.setattr(launcher.time, "sleep", _tick)
    launcher._wait_for_exit(logs, alive=lambda: True, silence=300.0)
    assert "心跳已停" in logs.text


def test_wait_for_exit_gives_up_without_any_heartbeat(monkeypatch):
    """一次心跳都没收到（浏览器没起来 / 页面没加载）-> 有限宽限后退出。"""

    now = [1000.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(heartbeat, "last", lambda: 0.0)
    logs = _capture_logs()

    def _tick(_seconds):
        now[0] += 50.0

    monkeypatch.setattr(launcher.time, "sleep", _tick)
    launcher._wait_for_exit(logs, alive=lambda: True, grace=180.0)
    assert "没有心跳" in logs.text


def test_wait_for_exit_returns_when_service_thread_dies(monkeypatch):
    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    logs = _capture_logs()
    launcher._wait_for_exit(logs, alive=lambda: False)
    assert "服务线程已结束" in logs.text


def test_wait_for_exit_keeps_waiting_while_heartbeat_fresh(monkeypatch):
    """心跳新鲜 -> 不能退出（否则用户刚打开就被关掉）。"""

    calls = {"n": 0}
    now = [1000.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(heartbeat, "last", lambda: now[0])
    logs = _capture_logs()

    def _tick(_seconds):
        calls["n"] += 1
        now[0] += 10.0
        if calls["n"] >= 5:
            raise KeyboardInterrupt  # 用中断结束这个死循环

    monkeypatch.setattr(launcher.time, "sleep", _tick)
    with pytest.raises(KeyboardInterrupt):
        launcher._wait_for_exit(logs, alive=lambda: True)
    assert calls["n"] == 5
    assert "服务退出" not in logs.text


def test_shutdown_has_priority_over_heartbeat(monkeypatch):
    """两条判据同时成立时，「用户明确点了退出」优先，日志要说得清楚。"""

    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    monkeypatch.setattr(heartbeat, "last", lambda: 0.0)
    lifecycle.request_shutdown()
    logs = _capture_logs()

    launcher._wait_for_exit(logs, alive=lambda: True)
    assert "收到退出请求" in logs.text
    assert "心跳已停" not in logs.text


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 专属的事件循环修复")
def test_use_stable_event_loop_sets_selector_policy():
    """Proactor 下 uvicorn 跑在后台线程里会让每个请求超时（WinError 64）。"""

    import asyncio

    launcher._use_stable_event_loop()
    policy = asyncio.get_event_loop_policy()
    assert isinstance(policy, asyncio.WindowsSelectorEventLoopPolicy)


class _Logs:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def info(self, fmt, *args):
        self.lines.append(fmt % args if args else fmt)

    def warning(self, fmt, *args):
        self.lines.append(fmt % args if args else fmt)

    def error(self, fmt, *args):
        self.lines.append(fmt % args if args else fmt)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def _capture_logs() -> _Logs:
    return _Logs()
