# -*- coding: utf-8 -*-
"""桌面壳的行为约束：默认浏览器、独立 profile、以及「窗口没了就退出」。

这个模块的每一行都对应一次真实事故（见 launcher.py 的 docstring），所以这
里用假进程 + 假时钟把判据钉死，不依赖真的能起浏览器。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app import launcher
from app.infra import heartbeat


class _Proc:
    """假浏览器进程：poll() 返回 None 表示还活着。"""

    def __init__(self, alive: bool = True) -> None:
        self.alive = alive
        self.pid = 4321

    def poll(self):
        return None if self.alive else 0

    @property
    def returncode(self):
        return None if self.alive else 0


@pytest.fixture(autouse=True)
def _clean_heartbeat():
    heartbeat.reset()
    yield
    heartbeat.reset()


# ------------------------------------------------------------------ 浏览器选择


def test_default_browser_returns_existing_path_or_empty():
    """读注册表失败要静默返回空串，绝不能抛 —— 它只是「优先项」。"""

    found = launcher.default_browser()
    assert isinstance(found, str)
    if found:
        assert Path(found).exists()
        assert launcher.is_chromium(found)


def test_is_chromium_matches_known_exes_and_rejects_firefox():
    assert launcher.is_chromium(r"C:\x\chrome.exe")
    assert launcher.is_chromium(r"C:\x\MSEDGE.EXE")  # 大小写无关
    assert launcher.is_chromium(r"C:\x\brave.exe")
    assert not launcher.is_chromium(r"C:\x\firefox.exe")
    assert not launcher.is_chromium("")


def test_browser_candidates_puts_default_first_and_dedupes():
    candidates = launcher._browser_candidates()
    assert all(len(item) == 2 for item in candidates)
    exes = [exe for _name, exe in candidates]
    # 同一个 exe 不能出现两次（默认浏览器与已知位置会重合）
    assert len(exes) == len({exe.lower() for exe in exes})
    head = launcher.default_browser()
    if head and launcher.is_chromium(head):
        assert exes and exes[0].lower() == head.lower()


def test_profile_is_per_browser_not_shared(tmp_path: Path):
    """两个浏览器不能共用一个 profile 目录。

    共用会互相污染：实测 Edge 会把登录态（signin.allowed / sync 字段）写进
    Preferences，之后 Chrome 复用同一目录就会带着别人的偏好启动。
    """

    chrome = launcher._profile_for(tmp_path, r"C:\x\chrome.exe")
    edge = launcher._profile_for(tmp_path, r"C:\x\msedge.exe")
    assert chrome != edge
    assert chrome.parent == tmp_path and edge.parent == tmp_path
    assert chrome.name == "chrome" and edge.name == "msedge"


def test_build_args_carries_app_mode_profile_and_suppression_flags(tmp_path: Path):
    args = launcher._build_args(r"C:\x\msedge.exe", "http://127.0.0.1:8765", tmp_path)
    assert args[0].endswith("msedge.exe")
    assert "--app=http://127.0.0.1:8765" in args
    assert any(a.startswith("--user-data-dir=") for a in args)
    # 这几条是「白屏事故」的直接解药，不能被人删掉
    assert "--disable-sync" in args
    assert "--no-first-run" in args
    assert "--no-default-browser-check" in args
    # Edge 专有：关掉同步确认页，它会顶掉 --app 窗口变成纯白空窗
    joined = " ".join(args)
    assert "EdgeSyncConfirmation" in joined


def test_build_args_adds_no_sandbox_only_when_asked(tmp_path: Path):
    """--no-sandbox 是真实的安全降级，不能默认带上。"""

    plain = launcher._build_args(r"C:\x\chrome.exe", "http://127.0.0.1:8765", tmp_path)
    assert "--no-sandbox" not in plain
    downgraded = launcher._build_args(
        r"C:\x\chrome.exe", "http://127.0.0.1:8765", tmp_path, no_sandbox=True
    )
    assert downgraded[-1] == "--no-sandbox"
    assert downgraded[:-1] == plain

def test_common_flags_里带着_test_type(tmp_path: Path):
    """--test-type 治的是 --no-sandbox 引发的顶部黄色警告条。

    冻结环境里 Chrome 必须 --no-sandbox 才起得来（见模块 docstring），而 Chrome
    一旦看到 --no-sandbox 就会在窗口顶上挂一条「您使用的是不受支持的命令行标记」，
    把 --app 窗口压得很难看。--test-type 让 Chrome 按测试模式放行这类提示。

    实测（PrintWindow 逐像素对比）：只有 --no-sandbox 时顶部 20 行差异，
    再加 --test-type 后与「没有任何降级标记」的基线 diff_rows=0；单独加
    --test-type 没有任何视觉变化，所以可以无条件常带。

    必须挂在 _COMMON_FLAGS 里而不是 _build_args 末尾：上面那条用例钉住了
    downgraded[-1] == "--no-sandbox"，追加到末尾会直接破它。
    """

    assert "--test-type" in launcher._COMMON_FLAGS
    for name in ("chrome.exe", "msedge.exe"):
        args = launcher._build_args(name, "http://127.0.0.1:8765", tmp_path)
        assert "--test-type" in args
        #: 降级后它仍然在 --no-sandbox 之前
        downgraded = launcher._build_args(name, "http://127.0.0.1:8765", tmp_path, no_sandbox=True)
        assert downgraded[-1] == "--no-sandbox"
        assert downgraded.index("--test-type") < len(downgraded) - 1


def test_seed_profile_prefs_writes_only_when_missing(tmp_path: Path):
    launcher._seed_profile_prefs(tmp_path)
    prefs = tmp_path / "Default" / "Preferences"
    assert prefs.is_file()
    import json

    data = json.loads(prefs.read_text(encoding="utf-8"))
    assert data["signin"]["allowed"] is False
    assert data["sync"]["suppress_start"] is True

    # 已有 Preferences 时必须原样保留（用户可能在里面存了别的东西）
    prefs.write_text('{"keep": 1}', encoding="utf-8")
    launcher._seed_profile_prefs(tmp_path)
    assert json.loads(prefs.read_text(encoding="utf-8")) == {"keep": 1}


# ------------------------------------------------- 起窗口时的候选降级（真实事故）


def test_open_window_gives_a_candidate_time_before_falling_back(tmp_path: Path, monkeypatch):
    """进程刚起来就退出 → 换下一个候选，而不是当场断言「浏览器都在」。

    真实事故：打包成 exe（--windowed、没有控制台）后，默认浏览器明明是
    Chrome，窗口却由 Edge 打开。原因是判定窗口只有 0.25 秒，而 Chrome 在
    那个环境里会先起一个引导进程再自己退掉，父进程的 poll() 立刻就有值，
    于是被误判成「这台机器上的 Chrome 不接受 --app」，直接降级到 Edge。
    这里把「等够时间再看」这个判据钉死。
    """

    started: list[str] = []

    def _popen(args, **_kwargs):
        started.append(args[0])
        return _Proc(alive=len(started) > 1)  # 第一个（chrome）立刻退出

    monkeypatch.setattr(launcher.subprocess, "Popen", _popen)
    monkeypatch.setattr(launcher, "_seed_profile_prefs", lambda _p: None)
    monkeypatch.setattr(
        launcher,
        "_browser_candidates",
        lambda: [("chrome", r"C:\x\chrome.exe"), ("edge", r"C:\x\msedge.exe")],
    )
    now = [0.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(launcher.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    logs = _capture_logs()

    proc = launcher.open_window("http://127.0.0.1:1", tmp_path, logger=logs)

    assert proc is not None and proc.poll() is None
    assert [Path(p).name for p in started] == ["chrome.exe", "msedge.exe"]
    assert "窗口进程立刻退出了" in logs.text
    # 第一个候选必须真的被等过：不能是 0 秒就下结论
    assert now[0] >= launcher._WINDOW_SETTLE_SECONDS


def test_open_window_keeps_the_first_candidate_that_survives(tmp_path: Path, monkeypatch):
    """第一个候选立住了就不再往下试（否则会开出两个窗口）。"""

    started: list[str] = []

    def _popen(args, **_kwargs):
        started.append(args[0])
        return _Proc(alive=True)

    monkeypatch.setattr(launcher.subprocess, "Popen", _popen)
    monkeypatch.setattr(launcher, "_seed_profile_prefs", lambda _p: None)
    monkeypatch.setattr(
        launcher,
        "_browser_candidates",
        lambda: [("chrome", r"C:\x\chrome.exe"), ("edge", r"C:\x\msedge.exe")],
    )
    now = [0.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(launcher.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    logs = _capture_logs()

    proc = launcher.open_window("http://127.0.0.1:1", tmp_path, logger=logs)

    assert proc is not None and proc.poll() is None
    assert [Path(p).name for p in started] == ["chrome.exe"]
    assert "窗口已打开" in logs.text


def test_open_window_retries_with_no_sandbox_only_when_frozen(tmp_path: Path, monkeypatch):
    """打包后的 exe 里 chrome 会以 0x80000003 死掉，唯一解是 --no-sandbox 重试。

    真实事故：Chrome 明明是默认浏览器，打出来的 QQReport.exe 却总用 Edge 开窗。
    日志里是 exit=2147483651（0x80000003 / STATUS_BREAKPOINT），profile 目录只
    落了 7 个文件 —— chrome 死在进 main 之前。四组独立实验（同参数同 profile、
    干净环境变量、chrome 自己写 --log-file、换工作目录）都只有 --no-sandbox 能
    把它翻成活，且同一个 profile 目录直接重试就成功，不用换目录。
    """

    calls: list[list[str]] = []

    def _popen(args, **_kwargs):
        calls.append(list(args))
        # 第一次（不带 --no-sandbox）立刻死，带上了就立住
        return _Proc(alive="--no-sandbox" in args)

    monkeypatch.setattr(launcher.subprocess, "Popen", _popen)
    monkeypatch.setattr(launcher, "_seed_profile_prefs", lambda _p: None)
    monkeypatch.setattr(launcher, "_browser_candidates", lambda: [("chrome", r"C:\x\chrome.exe")])
    monkeypatch.setattr(launcher, "_is_frozen", lambda: True)
    now = [0.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(launcher.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    logs = _capture_logs()

    proc = launcher.open_window("http://127.0.0.1:1", tmp_path, logger=logs)

    assert proc is not None and proc.poll() is None
    assert len(calls) == 2
    assert "--no-sandbox" not in calls[0]
    assert "--no-sandbox" in calls[1]
    assert "已降级沙箱" in logs.text
    # 两次的 --user-data-dir 必须一致：实测同一个 profile 可以直接重试成功，
    # 换目录反而会多留一份垃圾 profile
    dirs = [a for a in calls[0] if a.startswith("--user-data-dir=")]
    dirs2 = [a for a in calls[1] if a.startswith("--user-data-dir=")]
    assert dirs and dirs == dirs2


def test_open_window_never_adds_no_sandbox_when_not_frozen(tmp_path: Path, monkeypatch):
    """开发态（python 直接跑）本来就没有这个毛病，不该无谓降级沙箱。"""

    calls: list[list[str]] = []

    def _popen(args, **_kwargs):
        calls.append(list(args))
        return _Proc(alive=False)

    monkeypatch.setattr(launcher.subprocess, "Popen", _popen)
    monkeypatch.setattr(launcher, "_seed_profile_prefs", lambda _p: None)
    monkeypatch.setattr(launcher, "_browser_candidates", lambda: [("chrome", r"C:\x\chrome.exe")])
    monkeypatch.setattr(launcher, "_is_frozen", lambda: False)
    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    opened: list[str] = []
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: opened.append(url))
    logs = _capture_logs()

    proc = launcher.open_window("http://127.0.0.1:1", tmp_path, logger=logs)

    assert proc is None
    assert len(calls) == 1
    assert "--no-sandbox" not in calls[0]
    assert opened == ["http://127.0.0.1:1"]


def test_open_window_falls_back_to_plain_tab_when_nothing_works(tmp_path: Path, monkeypatch):
    """一个都起不来 → 退回系统默认浏览器的普通标签页（有总比没有强）。"""

    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *a, **k: _Proc(alive=False))
    monkeypatch.setattr(launcher, "_seed_profile_prefs", lambda _p: None)
    monkeypatch.setattr(launcher, "_browser_candidates", lambda: [("chrome", r"C:\x\chrome.exe")])
    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    opened: list[str] = []
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: opened.append(url))
    logs = _capture_logs()

    proc = launcher.open_window("http://127.0.0.1:1", tmp_path, logger=logs)

    assert proc is None
    assert opened == ["http://127.0.0.1:1"]
    assert "降级到系统默认的普通标签页" in logs.text


# ------------------------------------------------------------------ 退出判据


def test_wait_for_window_returns_when_process_exits(monkeypatch):
    """--app 模式：进程退出立刻返回，不等心跳。"""

    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    logs = _capture_logs()

    proc = _Proc(alive=False)
    launcher._wait_for_window(proc, logs, alive=lambda: True)
    assert "浏览器窗口已关闭" in logs.text


def test_wait_for_window_returns_when_heartbeat_silent(monkeypatch):
    """进程赖着不走时，靠心跳静默收尸。"""

    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    # 假时钟：每拍前进 100 秒，心跳只敲过一次
    now = [1000.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(heartbeat, "last", lambda: 1000.0)
    logs = _capture_logs()

    def _tick(_seconds):
        now[0] += 100.0

    monkeypatch.setattr(launcher.time, "sleep", _tick)
    proc = _Proc(alive=True)  # 进程一直活着
    launcher._wait_for_window(proc, logs, alive=lambda: True, silence=300.0)
    assert "心跳已停" in logs.text


def test_wait_for_window_gives_up_without_process_or_heartbeat(monkeypatch):
    """既没有进程可等、又从来没心跳（普通标签页里 JS 没跑）→ 有限宽限后退出。"""

    now = [1000.0]
    monkeypatch.setattr(launcher.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(heartbeat, "last", lambda: 0.0)
    logs = _capture_logs()

    def _tick(_seconds):
        now[0] += 50.0

    monkeypatch.setattr(launcher.time, "sleep", _tick)
    launcher._wait_for_window(None, logs, alive=lambda: True, grace=90.0)
    assert "没有心跳" in logs.text


def test_wait_for_window_returns_when_service_thread_dies(monkeypatch):
    monkeypatch.setattr(launcher.time, "sleep", lambda _s: None)
    logs = _capture_logs()
    launcher._wait_for_window(_Proc(alive=True), logs, alive=lambda: False)
    assert "服务线程已结束" in logs.text


def test_wait_for_window_keeps_waiting_while_process_alive_and_heartbeat_fresh(monkeypatch):
    """进程活着 + 心跳新鲜 → 不能退出（否则用户刚打开就被关掉）。"""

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
        launcher._wait_for_window(_Proc(alive=True), logs, alive=lambda: True)
    assert calls["n"] == 5
    assert "服务退出" not in logs.text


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


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 专属的事件循环修复")
def test_use_stable_event_loop_sets_selector_policy():
    """Proactor 下 uvicorn 跑在后台线程里会让每个请求超时（WinError 64）。"""

    import asyncio

    launcher._use_stable_event_loop()
    policy = asyncio.get_event_loop_policy()
    assert isinstance(policy, asyncio.WindowsSelectorEventLoopPolicy)
