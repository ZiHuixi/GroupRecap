# -*- coding: utf-8 -*-
"""后台任务登记表：一次上传对应一个 job，SSE 与轮询都读它。

为什么不用 Celery / Redis：这是**单机单用户**的桌面程序，一个进程里同时最多
跑一两个分析。用线程 + 一个字典足够，还能避免「用户双击两次生成两个后台服务」
这种更麻烦的问题。
"""

from __future__ import annotations

import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from ..pipeline import AnalysisCancelled, AnalyzeOptions, RunCache, run_analysis


@dataclass(slots=True)
class Job:
    """一次分析的运行状态。SSE 直接从 events 里读增量。"""

    report_id: str
    stage: str = "queued"
    message: str = "排队中"
    progress: float = 0.0
    done: bool = False
    error: str = ""
    #: 已完成的分析结果（report 字典）
    report: Optional[Dict[str, Any]] = None
    #: 事件流：[(event_name, payload_dict)]，SSE 用它补齐错过的中间状态
    events: List[Any] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0
    seconds: float = 0.0
    json_path: str = ""
    json_bytes: int = 0
    #: 拼词建议（前端「拼词微调」面板读它）
    word_pairs: List[Dict[str, Any]] = field(default_factory=list)
    #: 用户点了取消。流水线在**段边界**读它（见 pipeline._Progress），
    #: 所以从「点取消」到「真的停下」最多差一段（实测最长一段约 2.2 秒）。
    cancel_flag: threading.Event = field(default_factory=threading.Event, repr=False)
    #: 已经确认停下（线程走完了取消分支）。取消请求刚发出时这里是 False。
    cancelled: bool = False
    #: 这一轮真重算了哪几层（重新分析时前端要显示「只跑了 2 层」）。
    layers: List[str] = field(default_factory=list)
    #: 分析完把中间结果留在缓存里，下一次「重新分析」就能直接复用。
    #: 只有单用户桌面程序才敢这么干（一份 8 万条导出约 54 MB）。
    cache: Optional[RunCache] = None

    def request_cancel(self) -> None:
        self.cancel_flag.set()

    @property
    def cancelling(self) -> bool:
        """已请求取消但还没停：前端用它把按钮换成「正在取消…」。"""

        return self.cancel_flag.is_set() and not self.done

    def push(self, event: str, payload: Dict[str, Any]) -> None:
        self.events.append((event, payload))

    def snapshot(self) -> Dict[str, Any]:
        """给 /status 用的完整快照。"""

        data: Dict[str, Any] = {
            "report_id": self.report_id,
            "stage": self.stage,
            "message": self.message,
            "progress": round(self.progress, 4),
            "done": self.done,
            "seconds": round(self.seconds, 2),
            "json_bytes": self.json_bytes,
        }
        if self.error:
            data["error"] = self.error
        if self.cancelled or self.cancelling:
            data["cancelled"] = self.cancelled
            data["cancelling"] = self.cancelling
        if self.layers:
            data["layers"] = list(self.layers)
        return data


class JobRegistry:
    """线程安全的任务表。"""

    __slots__ = ("_lock", "_jobs", "_max")

    def __init__(self, max_jobs: int = 32) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, Job] = {}
        #: 只保留最近 N 个，避免长期运行后内存里堆满旧报告
        self._max = max_jobs

    def create(self, report_id: str) -> Job:
        job = Job(report_id=report_id)
        with self._lock:
            self._jobs[report_id] = job
            if len(self._jobs) > self._max:
                for key in sorted(self._jobs, key=lambda k: self._jobs[k].started_at)[
                    : len(self._jobs) - self._max
                ]:
                    if self._jobs[key].done or self._jobs[key].error:
                        self._jobs.pop(key, None)
        return job

    def get(self, report_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(report_id)

    def put(self, job: Job) -> None:
        with self._lock:
            self._jobs[job.report_id] = job

    def all(self) -> List[Job]:
        with self._lock:
            return list(self._jobs.values())


REGISTRY = JobRegistry()


def start_job(
    report_id: str,
    export_path: str,
    options: AnalyzeOptions,
    output_path: str,
    on_success: Optional[Callable[[Any], None]] = None,
    plan: Optional[Dict[str, Any]] = None,
    cache: Optional[RunCache] = None,
    job: Optional[Job] = None,
) -> Job:
    """起一个后台线程跑分析，立刻返回 job 供 SSE 订阅。

    on_success 在分析成功后、线程内调用（参数是 AnalysisResult）。它用来把报告
    写进 SQLite 索引 —— 写库是「锦上添花」的旁路，所以这里刻意用 try/except 兜住：
    索引写失败不能把一次成功的分析变成失败任务。

    plan 是取舍偏好（重新分析时把用户在取舍页改的那份带上，让流水线直出成品）；
    cache 是上一轮的中间结果，配合 ``RunCache.prepare()`` 只重跑真正变了的那几层。
    job 传进来就复用它（重新分析沿用同一个 job，SSE 不用重连）。
    """

    if job is None:
        job = REGISTRY.create(report_id)
    else:
        REGISTRY.put(job)
        job.stage = "queued"
        job.message = "排队中"
        job.done = False
        job.error = ""
        job.cancelled = False
        job.progress = 0.0
        job.cancel_flag.clear()

    def on_progress(stage: str, message: str, ratio: float) -> None:
        job.stage = stage
        job.message = message
        job.progress = ratio
        job.push("progress", {"stage": stage, "message": message, "progress": round(ratio, 4)})

    def worker() -> None:
        try:
            result = run_analysis(
                export_path,
                options=options,
                report_id=report_id,
                output_path=output_path,
                progress=on_progress,
                should_stop=job.cancel_flag.is_set,
                plan=plan,
                cache=cache,
            )
            job.report = result.report
            job.json_path = str(result.json_path)
            job.json_bytes = result.json_bytes
            job.word_pairs = list(result.word_pairs)
            job.seconds = result.seconds
            job.layers = list(result.layers)
            if on_success is not None:
                try:
                    on_success(result)
                except Exception:  # noqa: BLE001 - 索引失败不影响报告本身
                    traceback.print_exc()
            job.progress = 1.0
            job.stage = "done"
            job.message = "报告已生成"
            job.done = True
            job.finished_at = time.time()
            job.push("done", job.snapshot())
        except AnalysisCancelled:
            #: 取消不是错误：stage 用 cancelled 而不是 error，前端据此显示灰条
            #: 而不是红色报错。磁盘上此时没有报告文件（落盘是最后一段）。
            job.cancelled = True
            job.stage = "cancelled"
            job.message = "已取消"
            job.done = True
            job.finished_at = time.time()
            job.push("cancelled", {"report_id": report_id})
        except Exception as exc:  # noqa: BLE001 - 后台线程必须自己兜住所有异常
            job.error = "%s: %s" % (type(exc).__name__, exc)
            job.message = job.error
            job.stage = "error"
            job.done = True
            job.finished_at = time.time()
            job.push("error", {"message": job.error, "traceback": traceback.format_exc()})

    thread = threading.Thread(target=worker, name="groupreport-" + report_id, daemon=True)
    thread.start()
    return job
