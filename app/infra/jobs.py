"""Threaded task state and lifecycle, independent of calculations and HTTP."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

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
    cache: Optional[Any] = None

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

    def discard(self, job_id: str) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)


REGISTRY = JobRegistry()


def start_task(registry: JobRegistry, job_id: str, work: Callable[[Job], Any]) -> Job:
    """Run caller-supplied work; only the caller knows its input/output schema."""
    job = registry.create(job_id)

    def worker():
        try:
            job.report = work(job)
            job.stage, job.message, job.progress = "done", "分析已完成", 1.0
        except InterruptedError:
            job.cancelled = True
            job.stage, job.message = "cancelled", "已取消"
        except Exception:
            logging.getLogger(__name__).exception("Analysis task failed")
            job.stage = "error"
            job.error = job.message = "分析未完成，请检查导出文件与参数"
        finally:
            job.finished_at = time.time()
            job.seconds = job.finished_at - job.started_at
            job.done = True
            job.push(job.stage, job.snapshot())

    threading.Thread(target=worker, name="analysis-" + job_id, daemon=True).start()
    return job
