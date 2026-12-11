"""Threaded task state and lifecycle, independent of calculations and HTTP."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .log import get as task_logger
from .diagnostics import DiagnosticError, error_evidence, format_summary, merge_evidence, operation_id, record

_LOG = task_logger("tasks")

@dataclass(slots=True)
class Job:
    """一次分析的运行状态。SSE 直接从 events 里读增量。"""

    analysis_id: str
    stage: str = "queued"
    message: str = "排队中"
    progress: float = 0.0
    done: bool = False
    error: str = ""
    #: 已完成的 Analysis 结果
    result: Optional[Dict[str, Any]] = None
    #: 事件流：[(event_name, payload_dict)]，SSE 用它补齐错过的中间状态
    events: List[Any] = field(default_factory=list)
    event_base: int = 0
    persist: Optional[Callable] = field(default=None,repr=False)
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0
    seconds: float = 0.0
    progress_detail: Dict[str, Any] = field(default_factory=dict)
    revision: int = 0
    json_path: str = ""
    json_bytes: int = 0
    #: Cancellation is checked between computations.
    cancel_flag: threading.Event = field(default_factory=threading.Event, repr=False)
    #: 已经确认停下（线程走完了取消分支）。取消请求刚发出时这里是 False。
    cancelled: bool = False
    cleanup_pending: bool = False
    operation_id: str = field(default_factory=operation_id)
    diagnostic: dict | None = None
    def request_cancel(self) -> None:
        self.cancel_flag.set()
        if self.persist:
            self.persist(self)

    @property
    def cancelling(self) -> bool:
        """已请求取消但还没停：前端用它把按钮换成「正在取消…」。"""

        return self.cancel_flag.is_set() and not self.done

    _logged_stage: str = field(default="", repr=False)
    _logged_at: float = field(default=0.0, repr=False)
    _logged_percent: int = field(default=-1, repr=False)

    def push(self, event: str, payload: Dict[str, Any]) -> None:
        self.revision += 1
        self.events.append((event, dict(payload, revision=self.revision)))
        if len(self.events)>256:
            removed = len(self.events)-256
            del self.events[:removed]
            self.event_base += removed
        if self.persist:
            self.persist(self)
        now = time.monotonic()
        percent = min(100, max(0, round(self.progress * 100)))
        terminal = self.done or event in ("error", "cancelled", "done")
        if terminal or self.stage != self._logged_stage or now - self._logged_at >= 4 or percent >= self._logged_percent + 10:
            # Log status labels only; payloads may contain original chat text.
            label = {"queued": "排队", "load": "读取消息", "measure": "分析统计", "publish": "校验并保存",
                     "done": "完成", "cancelled": "已取消", "error": "失败"}.get(self.stage, "处理中")
            message = self.message if self.stage == "measure" and self.message.startswith("正在分析：") else label
            log = _LOG.error if self.stage == "error" else _LOG.info
            log("任务 %s · %s · %d%%%s", self.analysis_id[-8:], message, percent,
                " · 用时 %.1f 秒" % self.seconds if terminal else "")
            self._logged_stage, self._logged_at, self._logged_percent = self.stage, now, percent

    def snapshot(self) -> Dict[str, Any]:
        """给 /status 用的完整快照。"""

        data: Dict[str, Any] = {
            "analysisId": self.analysis_id,
            "stage": self.stage,
            "message": self.message,
            "progress": round(self.progress, 4),
            "done": self.done,
            "seconds": round(self.seconds, 2),
            "startedAt": self.started_at,
            "revision": self.revision,
            "elapsedSeconds": round(self.seconds if self.done else
                max(0, time.time() - self.started_at) if self.stage != 'queued' else 0, 2),
            "json_bytes": self.json_bytes,
            "operationId": self.operation_id,
        }
        if not self.done:
            data.update(self.progress_detail)
        if self.error:
            data["error"] = self.error
        if self.diagnostic:
            data["diagnostic"] = self.diagnostic
        if self.cleanup_pending:
            data['cleanupPending'] = True
        if self.cancelled or self.cancelling:
            data["cancelled"] = self.cancelled
            data["cancelling"] = self.cancelling
        return data


class JobRegistry:
    """线程安全的任务表。"""

    __slots__ = ("_lock", "_jobs", "_max")

    def __init__(self, max_jobs: int = 32) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, Job] = {}
        #: 只保留最近 N 个，避免长期运行后内存里堆满旧报告
        self._max = max_jobs

    def create(self, analysis_id: str) -> Job:
        job = Job(analysis_id=analysis_id)
        self.put(job)
        return job

    def get(self, analysis_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(analysis_id)

    def put(self, job: Job) -> None:
        with self._lock:
            self._jobs[job.analysis_id] = job
            completed = sorted((value for value in self._jobs.values() if value.done),key=lambda value:value.started_at)
            for expired in completed[:max(0,len(self._jobs)-self._max)]:
                self._jobs.pop(expired.analysis_id,None)

    def all(self) -> List[Job]:
        with self._lock:
            return list(self._jobs.values())

    def discard(self, job_id: str) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)




class TaskFailure(Exception):
    """A task failure whose message can be displayed without exposing inputs."""


def start_task(registry: JobRegistry, job_id: str, work: Callable[[Job], Any], *, label: str,
               root=None, component='api', stage='start', provider=None, on_finish=None) -> Job:
    """Run caller-supplied work; only the caller knows its input/output schema."""
    job = registry.create(job_id)
    job.stage = stage
    _LOG.info("%s %s · 开始", label, job_id[-8:])

    def worker():
        try:
            job.result = work(job)
            job.stage, job.message, job.progress = "done", label + "完成", 1.0
        except InterruptedError:
            job.cancelled = True
            job.stage, job.message = "cancelled", "已取消"
        except Exception as error:
            if isinstance(error, DiagnosticError):
                job.diagnostic = record(root, error.code, error.component, error.stage,
                    recovery=error.recovery, provider=error.provider or provider,
                    evidence=merge_evidence(error.evidence, error_evidence(error)),
                    operation=job.operation_id)
                _LOG.error("%s %s · 诊断 · %s", label, job_id[-8:], format_summary(job.diagnostic))
            else:
                job.diagnostic = record(root, 'operation.failed', component, job.stage,
                    provider=provider, evidence=error_evidence(error), operation=job.operation_id)
                if isinstance(error, TaskFailure):
                    _LOG.warning("%s %s · 诊断 · %s", label, job_id[-8:], format_summary(job.diagnostic))
                else:
                    logging.getLogger(__name__).exception("%s %s · 失败 · %s", label, job_id[-8:],
                                                           format_summary(job.diagnostic))
            job.stage = "error"
            job.error = job.message = str(error) if isinstance(error, (TaskFailure, DiagnosticError)) else label + "未完成"
        finally:
            try:
                job.finished_at = time.time()
                job.seconds = job.finished_at - job.started_at
                job.done = True
                job.push(job.stage, job.snapshot())
                message = job.message
                if isinstance(job.result, dict) and "ready" in job.result:
                    message += " · %d / %d 张" % (job.result["ready"], job.result["requested"])
                _LOG.info("%s %s · %s · %.1f 秒", label, job_id[-8:], message, job.seconds)
            finally:
                if on_finish is not None:
                    on_finish()

    thread = threading.Thread(target=worker, name="task-" + job_id, daemon=True)
    try:
        thread.start()
    except RuntimeError:
        registry.discard(job_id)
        raise
    return job
