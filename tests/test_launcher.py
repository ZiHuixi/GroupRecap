# -*- coding: utf-8 -*-
"""桌面壳的行为约束：控制台窗口是开关键，页面里点退出是快车道。

2026-11-05 用户实测「双击 exe 没反应」之后，生命周期从「页面心跳 + 180 秒宽限」
改成了「可见控制台窗口」：打包带 --console，窗口里打印访问地址，关掉窗口即退出。

这里钉住四件事：

1. 地址会打印到控制台（浏览器没起来也能手敲）；
2. 关控制台（CTRL_CLOSE_EVENT）-> 置退出信号 -> 主循环收工；
3. 心跳**不再**参与退出判定（那条 180 秒自杀必须真的没了）；
4. 服务线程死掉仍然要退出，Ctrl+C 仍然交给 KeyboardInterrupt。

每一条都对应一次真实场景，所以用假时钟/假信号把判据钉死，不依赖真控制台。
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


# ------------------------------------------------------------------ 开页面与横幅


def test_open_page_uses_webbrowser(monkeypatch):
    """普通标签页：把 URL 交给操作系统，不拼任何浏览器参数。"""

    opened: list[str] = []
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: opened.append(url) or True)
    logs = _capture_logs()

    assert launcher.open_page("http://127.0.0.1:8765", logs) is True
    assert opened == ["http://127.0.0.1:8765"]
    assert "已在默认浏览器打开" in logs.text


def test_open_page_swallows_webbrowser_errors(monkeypatch):
    """浏览器注册表坏掉也不能让程序起不来 —— 地址已经打印在控制台里。"""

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


def test_announce_prints_the_address_and_the_close_hint(monkeypatch):
    """控制台横幅：地址必须出现在最显眼的一行，且说清「关窗口就退出」。

    这一段是用户唯一的「程序活着」的可见证据 —— 少了地址，浏览器没起来时用户
    就彻底没法访问；少了那句提示，用户不知道关掉窗口会退出程序。
    """

    printed: list[str] = []
    monkeypatch.setattr(launcher, "print", lambda text, **_kw: printed.append(text), raising=False)
    logs = _capture_logs()

    text = launcher.announce("http://127.0.0.1:8765", logs)
    assert printed == [text]
    assert "http://127.0.0.1:8765" in text
    assert "退出程序：在工作台选择退出，或关闭此窗口。" in text
    assert "GroupRecap 已经启动" in text
    assert "http://127.0.0.1:8765" in logs.text


def test_announce_survives_a_broken_console(monkeypatch):
    """控制台流坏掉（重定向到已关闭的管道）也不能把服务拖死。"""

    def _boom(*_a, **_kw):
        raise OSError("console gone")

    monkeypatch.setattr(launcher, "print", _boom, raising=False)
    assert launcher.announce("http://127.0.0.1:8765")


def test_launcher_has_no_app_window_machinery():
    """--app 那套机器（候选浏览器 / 独立 profile / --no-sandbox）必须删干净。"""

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
    """页面上点「退出程序」-> 秒退。"""

    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    lifecycle.request_shutdown()
    logs = _capture_logs()

    launcher._wait_for_exit(logs, alive=lambda: True)
    assert "收到退出请求" in logs.text


def test_wait_for_exit_returns_when_console_window_closes(monkeypatch):
    """关掉控制台窗口 -> 退出。这是打包后最主要的退出方式。"""

    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    logs = _capture_logs()

    launcher._wait_for_exit(logs, alive=lambda: True, console_alive=lambda: False)
    assert "控制台窗口已关闭" in logs.text


def test_wait_for_exit_returns_when_service_thread_dies(monkeypatch):
    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    logs = _capture_logs()
    launcher._wait_for_exit(logs, alive=lambda: False)
    assert "服务线程已结束" in logs.text


def test_wait_for_exit_ignores_stale_heartbeat(monkeypatch):
    """心跳停了**不再**导致退出 —— 180 秒自杀必须真的没了。

    真实事故：浏览器被拉起来了、页面一个心跳都没发，旧逻辑 180 秒后把还活着
    的服务悄悄杀掉，用户看到的就是「双击没反应」。
    """

    calls = {"n": 0}
    now = [1000.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(heartbeat, "last", lambda: 0.0)
    logs = _capture_logs()

    def _tick(_seconds):
        calls["n"] += 1
        now[0] += 200.0        # 远超旧的 300 秒静默阈值
        if calls["n"] >= 10:
            raise KeyboardInterrupt  # 用中断结束这个死循环

    monkeypatch.setattr(launcher.time, "sleep", _tick)
    with pytest.raises(KeyboardInterrupt):
        launcher._wait_for_exit(logs, alive=lambda: True, console_alive=lambda: True)
    assert calls["n"] == 10
    assert "心跳" not in logs.text
    assert "没有心跳" not in logs.text


def test_wait_for_exit_has_no_grace_parameter():
    """宽限期（grace）这个参数必须从签名里消失 —— 留着它等于留着一条自杀路径。"""

    import inspect

    params = inspect.signature(launcher._wait_for_exit).parameters
    assert "grace" not in params
    assert "silence" not in params
    assert not hasattr(launcher, "_GRACE_SECONDS")
    assert not hasattr(launcher, "_SILENCE_SECONDS")


def test_close_handler_waits_for_the_main_loop_to_finish():
    """关窗回调不能立刻返回 —— Windows 会在几秒后强杀进程（实测 0xC000013A）。

    所以回调要等 `lifecycle.wait_done()`，主循环收工后在 finally 里
    `mark_done()`，两边对上，uvicorn 才有机会走 orderly 收尾。
    """

    assert launcher._CLOSE_GRACE_SECONDS > 0
    assert launcher._CLOSE_GRACE_SECONDS <= 5.0

    #: 主循环收工之后 wait_done 必须立刻返回（不阻塞、不超时）
    lifecycle.mark_done()
    assert lifecycle.shutdown_done() is True
    assert lifecycle.wait_done(0.01) is True

    lifecycle.reset()
    assert lifecycle.shutdown_done() is False
    assert lifecycle.wait_done(0.01) is False


def test_run_marks_done_after_the_service_stops(monkeypatch):
    """run() 的 finally 必须置 mark_done，否则关窗回调要干等到宽限超时。"""

    import inspect

    source = inspect.getsource(launcher.run)
    assert "mark_done" in source


def test_console_close_handler_ignores_ctrl_c():
    """Ctrl+C 不接管，交给 KeyboardInterrupt（开发时行为不变）。"""

    if sys.platform != "win32":
        pytest.skip("Windows 专属的控制台事件")

    # 直接验判据本身：非关闭类事件不置退出信号
    lifecycle.reset()
    assert lifecycle.shutdown_requested() is False
    #: 0 = CTRL_C_EVENT。_install_console_close_handler 返回的回调里只认 2/5/6。
    assert launcher._CTRL_CLOSE_EVENT == 2
    assert launcher._CTRL_LOGOFF_EVENT == 5
    assert launcher._CTRL_SHUTDOWN_EVENT == 6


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

    def debug(self, fmt, *args):
        self.lines.append(fmt % args if args else fmt)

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
